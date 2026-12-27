from datetime import timedelta

from odoo import fields
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import ApiCase

IR_HTTP_LOGGER = "odoo.addons.base.models.ir_http"
INVALID = (401, "The API key is not valid")
REQUIRED = (401, "An API key is required")


@tagged("post_install", "-at_install")
class TestAuthentication(ApiCase):
    """Routes with ``auth="api_key"``, and the screen that creates the keys."""

    def make_key(self, scope=None, user=None, expires=None, **options):
        """Create a key without the screen.

        :param scope: the scope, or ``None`` for ``rpc``.
        :param user: the owner, by default the ordinary user.
        :param expires: the expiry date or ``None``.
        :rtype: str
        """
        keys = self.env["res.users.apikeys"].with_user(user or self.user).sudo()
        return keys._generate(scope or "rpc", "test", expires, **options)

    def get(self, url, key, header="Authorization", **options):
        """Call a route with a key in one of the two headers."""
        value = f"Bearer {key}" if header == "Authorization" else key
        return self.call("GET", url, headers={header: value}, **options)

    def test_both_headers(self):
        key = self.make_key()
        for header in ("Authorization", "X-API-Key"):
            with self.subTest(header):
                self.assertSuccess(self.get("/test_api/key", key, header), "sr_user")

    def test_no_session_is_opened(self):
        response = self.get("/test_api/key", self.make_key())
        self.assertNotIn("session_id", response.cookies)

    def test_no_csrf_token_is_needed(self):
        response = self.call("POST", "/test_api/key", data={"a": 1}, headers={"X-API-Key": self.make_key()})
        self.assertSuccess(response, "sr_user")

    @mute_logger("odoo.http")
    def test_missing_key(self):
        for headers in ({}, {"X-API-Key": ""}, {"Authorization": "Basic YTpi"}, {"Authorization": "Bearer"}):
            with self.subTest(headers):
                response = self.call("GET", "/test_api/key", headers=headers)
                self.assertError(response, *REQUIRED)
                self.assertEqual(response.headers["WWW-Authenticate"].lower().split()[0], "bearer")

    @mute_logger("odoo.http")
    def test_session_is_not_enough(self):
        """Otherwise another website could use the session of a visitor."""
        self.login()
        self.assertError(self.call("GET", "/test_api/key"), *REQUIRED)
        browser = {
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        }
        self.assertError(self.call("GET", "/test_api/key", headers=browser), *REQUIRED)

    @mute_logger("odoo.http")
    def test_session_of_another_user(self):
        other = new_test_user(self.env, "sr_other", groups="base.group_user")
        self.login()
        self.assertError(self.get("/test_api/key", self.make_key(user=other)), 401, "Access denied")
        self.assertSuccess(self.get("/test_api/key", self.make_key()), "sr_user")

    @mute_logger("odoo.http")
    def test_invalid_keys(self):
        """The answer is the same for all of them."""
        key = self.make_key()
        expired = self.make_key(expires=fields.Datetime.now() + timedelta(days=1))
        self.env.cr.execute(
            "UPDATE res_users_apikeys SET expiration_date = now() - interval '1 day' WHERE index = %s", [expired[:8]]
        )
        for wrong in ("wrong", key[:-1], key[:8], expired, "é" * 9, "x" * 5000):
            with self.subTest(wrong[:20]):
                self.assertError(self.get("/test_api/key", wrong.encode(), "X-API-Key"), *INVALID)

    @mute_logger("odoo.http")
    def test_archived_owner(self):
        key = self.make_key()
        self.user.active = False
        self.assertError(self.get("/test_api/key", key), *INVALID)

    @mute_logger("odoo.http")
    def test_authorization_wins(self):
        headers = {"Authorization": "Bearer wrong", "X-API-Key": self.make_key()}
        self.assertError(self.call("GET", "/test_api/key", headers=headers), *INVALID)

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_scope(self):
        """A key with a scope opens the routes of its scope, and nothing else."""
        key = self.make_key("test_api")
        self.assertSuccess(self.get("/test_api/key/scoped", key), "sr_user")
        self.assertError(self.get("/test_api/key", key), *INVALID)
        self.assertEqual(self.get("/test_api/bearer", key).status_code, 401)
        self.assertError(self.get("/test_api/key/scoped", self.make_key("other")), *INVALID)
        self.assertError(self.get("/test_api/key/scoped", self.make_key()), *INVALID)

    @mute_logger("odoo.http", "odoo.sql_db")
    def test_readonly_key(self):
        """It must not be able to write by coming in the other header."""
        key = self.make_key(readonly=True)
        self.assertSuccess(self.get("/test_api/key", key), "sr_user")
        denied = (403, "You do not have permission to perform this action")
        write = {"json": {"name": "x"}}
        self.assertError(
            self.call("POST", "/test_api/key/tags", headers={"Authorization": f"Bearer {key}"}, **write), *denied
        )
        response = self.call("POST", "/test_api/key/tags", headers={"X-API-Key": key}, **write)
        self.assertError(response, 401, "Send a read-only API key in the Authorization header")
        self.assertFalse(self.env["test.api.response.tag"].search([("name", "=", "x")]))

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_only_for_api_routes(self):
        """On an ordinary route nothing would check the scope."""
        self.assertNotEqual(self.get("/test_api/key/plain", self.make_key("test_api")).status_code, 200)

    @mute_logger("odoo.http")
    def test_cors(self):
        preflight = self.call("OPTIONS", "/test_api/key")
        self.assertEqual(preflight.status_code, 204)
        self.assertIn("X-API-Key", preflight.headers["Access-Control-Allow-Headers"])
        self.assertIn("Authorization", preflight.headers["Access-Control-Allow-Headers"])
        self.assertNotIn("X-API-Key", self.call("OPTIONS", "/test_api/cors").headers["Access-Control-Allow-Headers"])
        self.assertEqual(self.call("GET", "/test_api/key").headers["Access-Control-Allow-Origin"], "*")

    # The screen

    def rpc(self, model, method, args, context=None):
        """Call a method like the web client does, and return its result."""
        params = {"model": model, "method": method, "args": args, "kwargs": {"context": context or {}}}
        body = {"jsonrpc": "2.0", "method": "call", "params": params}
        answer = self.call("POST", f"/web/dataset/call_kw/{model}/{method}", json=body).json()
        self.assertNotIn("error", answer)
        return answer["result"]

    def create_key_on_screen(self, scope):
        """Fill in the form, confirm the password and return the key."""
        self.login()
        wizard_id = self.rpc("res.users.apikeys.description", "create", [{"name": scope, "scope": scope}])
        action = self.rpc("res.users.apikeys.description", "make_key", [[wizard_id]])
        self.assertEqual(action["res_model"], "res.users.identitycheck")
        check = [action["res_id"]]
        action = self.rpc("res.users.identitycheck", "run_check", [check], {"password": "sr_user_password"})
        self.logout()
        key = action["context"]["default_key"]
        secret = self.env["res.users.apikeys"]._signing_secret(key)
        self.assertEqual(action["context"]["default_signing_secret"], secret)
        return key

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_screen_limits_the_key(self):
        key = self.create_key_on_screen("test_api")
        self.assertSuccess(self.get("/test_api/key/scoped", key), "sr_user")
        self.assertError(self.get("/test_api/key", key), *INVALID)

    def test_screen_default_scope(self):
        key = self.create_key_on_screen("rpc")
        self.assertEqual(self.user.api_key_ids.scope, "rpc")
        self.assertSuccess(self.get("/test_api/bearer", key), "sr_user")

    def test_screen_offers_the_scopes(self):
        wizard = self.env["res.users.apikeys.description"].create({"name": "x"})
        self.assertEqual((wizard.scope, wizard.available_scopes_count), ("rpc", 2))
