from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.base_api_response import sign_request
from odoo.addons.test_base_api_response.tests.common import ApiCase

DEVICE = "test.api.response.device"
IR_HTTP_LOGGER = "odoo.addons.base.models.ir_http"
INVALID = (401, "The API key is not valid")
REQUIRED = (401, "An API key is required")
KEY_LOGGER = "odoo.addons.base_api_response_key.models.api_response_key"


class KeyCase(ApiCase):
    """Have a device and a contact with a key each."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Key = cls.env["api.response.key"]
        cls.device = cls.env[DEVICE].create({"name": "Gate", "key": "unused"})
        cls.contact = cls.env["res.partner"].create({"name": "Contact"})
        cls.public_uid = cls.env.ref("base.public_user").id
        cls.key = cls.Key._generate(cls.device, "Gate 3")
        cls.stored = cls.Key.search([])

    def get(self, url, key, **options):
        """Read a route with a key."""
        return self.call("GET", f"/test_key/{url}", headers={"Authorization": f"Bearer {key}"}, **options)


@tagged("post_install", "-at_install")
class TestKey(KeyCase):
    """Keys that open routes, and keys that do not."""

    def test_opens_the_route(self):
        self.assertSuccess(self.get("any", self.key), [DEVICE, self.device.id, self.public_uid, False, 1])
        response = self.call("GET", "/test_key/any", headers={"X-API-Key": self.key})
        self.assertSuccess(response, [DEVICE, self.device.id, self.public_uid, False, 2])
        self.assertNotIn("session_id", response.cookies)

    def test_form_needs_no_csrf_token(self):
        headers = {"Authorization": f"Bearer {self.key}"}
        for _session in ("without", "with"):
            response = self.call("POST", "/test_key/any", headers=headers, files={"file": ("a.txt", b"a")})
            self.assertEqual(response.status_code, 200, response.text)
            self.login()

    def test_key_counts_and_not_the_session(self):
        self.authenticate("admin", "admin")
        self.assertSuccess(self.get("any", self.key), [DEVICE, self.device.id, self.public_uid, False, 1])

    @mute_logger("odoo.http")
    def test_missing_or_wrong(self):
        self.assertError(self.call("GET", "/test_key/any"), *REQUIRED)
        self.login()
        self.assertError(self.call("GET", "/test_key/any"), *REQUIRED)
        for wrong in ("x", self.key[:-1], self.key[:8], self.key + "0", "x" * 5000):
            with self.subTest(wrong[:20]):
                response = self.get("any", wrong)
                self.assertError(response, *INVALID)
                self.assertEqual(response.headers["WWW-Authenticate"].lower().split()[0], "bearer")

    @mute_logger("odoo.http", KEY_LOGGER)
    def test_revoked(self):
        other = self.Key._generate(self.device, "Second")
        self.stored.action_revoke()
        self.assertError(self.get("any", self.key), *INVALID)
        self.assertEqual(self.get("any", other).status_code, 200)

    @mute_logger("odoo.http", KEY_LOGGER)
    def test_revoke_all_of_a_record(self):
        keys = [self.key, self.Key._generate(self.device, "Second")]
        contact_key = self.Key._generate(self.contact, "Phone")
        self.Key._keys_of(self.device)._revoke()
        for key in keys:
            self.assertError(self.get("any", key), *INVALID)
        self.assertEqual(self.get("any", contact_key).status_code, 200)

    @mute_logger("odoo.http")
    def test_expired(self):
        key = self.Key._generate(self.device, "x", expiration_date=fields.Datetime.now() + timedelta(days=1))
        self.assertEqual(self.get("any", key).status_code, 200)
        self.Key.search([], limit=1).sudo().expiration_date = fields.Datetime.now()
        self.env.flush_all()
        self.assertError(self.get("any", key), *INVALID)

    @mute_logger("odoo.http")
    def test_archived_owner(self):
        self.device.active = False
        self.assertError(self.get("any", self.key), *INVALID)
        self.device.active = True
        self.assertEqual(self.get("any", self.key).status_code, 200)

    @mute_logger("odoo.http")
    def test_deleted_owner(self):
        self.device.unlink()
        self.assertError(self.get("any", self.key), *INVALID)
        self.assertFalse(self.stored.web_read({"caller": {"fields": {}}, "name": {}})[0]["caller"])

    @mute_logger("odoo.http")
    def test_model_is_gone(self):
        """The module of the owner was uninstalled."""
        self.env.cr.execute("UPDATE api_response_key SET res_model = 'gone.model'")
        self.env.invalidate_all()
        self.assertError(self.get("any", self.key), *INVALID)
        self.assertFalse(self.stored.caller)
        self.Key._gc_useless()
        self.assertTrue(self.stored.exists())

    @mute_logger("odoo.http")
    def test_scope(self):
        scoped, other = (self.Key._generate(self.device, "x", scope=scope) for scope in ("gates", "other"))
        self.assertEqual(self.get("scoped", scoped).status_code, 200)
        self.assertEqual(self.get("scoped", self.key).status_code, 200)
        self.assertError(self.get("any", scoped), *INVALID)
        self.assertError(self.get("scoped", other), *INVALID)

    @mute_logger("odoo.http")
    def test_accepted_callers(self):
        self.assertEqual(self.get("contacts", self.key).status_code, 403)
        self.assertEqual(self.get("contacts", self.Key._generate(self.contact, "x")).status_code, 200)

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_works_nowhere_else(self):
        headers = {"Authorization": f"Bearer {self.key}"}
        for url in ("/test_api/key", "/test_api/bearer", "/test_key/plain"):
            with self.subTest(url):
                self.assertIn(self.call("GET", url, headers=headers).status_code, (401, 403))
        user_key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate(None, "x", None)
        self.assertError(self.get("any", user_key), *INVALID)

    def test_idempotency(self):
        """Two keys of one record are one caller."""
        contact_key = self.Key._generate(self.contact, "x")
        second = self.Key._generate(self.device, "x")
        calls = []
        for key in (self.key, second, contact_key):
            headers = {"Authorization": f"Bearer {key}", "Idempotency-Key": "same"}
            calls.append(self.call("POST", "/test_key/any", json={}, headers=headers).json()["data"][4])
        self.assertEqual(calls, [1, 1, 2])

    @mute_logger("odoo.http")
    def test_signed(self):
        secret = self.env["res.users.apikeys"]._signing_secret(self.key)
        headers = {"Authorization": f"Bearer {self.key}"}
        signed = {**headers, **sign_request(secret, "POST", "/test_key/signed", b"{}")}
        signed["Content-Type"] = "application/json"
        response = self.call("POST", "/test_key/signed", data=b"{}", headers=signed)
        self.assertSuccess(response, [DEVICE, self.device.id, self.public_uid, False])
        response = self.call("POST", "/test_key/signed", data=b"{ }", headers=signed)
        self.assertError(response, 401, "The signature is not valid", None, "signature_invalid")
        self.assertEqual(self.call("POST", "/test_key/signed", json={}, headers=headers).status_code, 401)

    def test_last_used(self):
        """It is written once an hour.

        In tests, all cursors share one connection, so a route that only reads
        cannot write the date here. It must answer all the same.
        """
        self.assertEqual(self.get("readonly", self.key).status_code, 200)
        self.assertFalse(self.stored.last_used)
        self.get("any", self.key)
        self.stored.invalidate_recordset()
        first = self.stored.last_used
        self.assertTrue(first)
        for minutes, written in {50: False, 70: True}.items():
            before = first - timedelta(minutes=minutes)
            self.stored.sudo().last_used = before
            self.env.flush_all()
            self.get("any", self.key)
            self.stored.invalidate_recordset()
            self.assertEqual(self.stored.last_used != before, written, minutes)


@tagged("post_install", "-at_install")
class TestKeyManagement(KeyCase):
    """Who can make keys, and what is kept."""

    def test_only_the_hash_is_kept(self):
        self.env.cr.execute("SELECT * FROM api_response_key")
        self.assertNotIn(self.key, str(self.env.cr.fetchall()))
        admin = self.stored.with_user(self.env.ref("base.user_admin"))
        self.assertNotIn("key_hash", admin.fields_get())
        with self.assertRaises(AccessError):
            admin.read(["key_hash"])

    def test_only_administrators(self):
        for method in (lambda keys: keys.read(["name"]), lambda keys: keys._revoke()):
            with self.assertRaises(AccessError):
                method(self.stored.with_user(self.user))
        with self.assertRaises(AccessError):
            self.Key.with_user(self.user)._generate(self.contact, "x")
        self.assertTrue(self.Key.with_user(self.user).sudo()._generate(self.contact, "x"))
        self.assertTrue(self.Key.with_user(self.env.ref("base.user_admin"))._generate(self.contact, "x"))

    def test_window_that_shows_the_key(self):
        """The browser asks for the values of a new record. Nothing is stored."""
        values = {"key": "the key", "signing_secret": "the secret"}
        context = {f"default_{name}": value for name, value in values.items()}
        window = self.env["api.response.key.show"].with_user(self.env.ref("base.user_admin")).with_context(**context)
        shown = window.onchange({}, [], {name: {} for name in values})["value"]
        self.assertEqual({name: shown[name] for name in values}, values)

    def test_kinds_to_choose_from(self):
        kinds = dict(self.env["api.response.key.create"]._selection_caller())
        self.assertLessEqual({DEVICE, "my.device", "res.partner", "res.users"}, kinds.keys())
        for internal in ("_unknown", "base", "ir.http", "ir.model", "ir.qweb.field.text", "api.response.key"):
            self.assertNotIn(internal, kinds)

    def test_keys_cannot_be_changed(self):
        admin = self.stored.with_user(self.env.ref("base.user_admin"))
        with self.assertRaises(AccessError):
            admin.write({"res_id": 1})
        with self.assertRaises(AccessError):
            admin.create({"name": "x", "res_model": DEVICE, "res_id": 1, "key_index": "x", "key_hash": "x"})

    def test_wrong_values(self):
        with self.assertRaises(ValidationError):
            self.Key._generate(self.device, "x", expiration_date=fields.Datetime.now() - timedelta(seconds=1))
        with self.assertRaises(ValueError):
            self.Key._generate(self.env[DEVICE], "x")
        with self.assertRaises(TypeError):
            self.Key._generate("device", "x")

    @mute_logger(KEY_LOGGER)
    def test_cleaning(self):
        self.Key._generate(self.contact, "kept", expiration_date=fields.Datetime.now() + timedelta(days=1))
        self.Key._generate(self.contact, "expired", expiration_date=fields.Datetime.now() + timedelta(days=1))
        self.Key.search([("name", "=", "expired")]).expiration_date = fields.Datetime.now() - timedelta(days=1)
        self.device.unlink()
        self.Key._gc_useless()
        self.assertEqual(self.Key.search([]).mapped("name"), ["kept"])

    # The screen

    def rpc(self, model, method, args, context=None):
        """Call a method like the web client does, and return its result."""
        params = {"model": model, "method": method, "args": args, "kwargs": {"context": context or {}}}
        body = {"jsonrpc": "2.0", "method": "call", "params": params}
        answer = self.call("POST", f"/web/dataset/call_kw/{model}/{method}", json=body).json()
        self.assertNotIn("error", answer)
        return answer["result"]

    def test_screen(self):
        """Fill in the form, confirm the password and use the key."""
        self.authenticate("admin", "admin")
        values = {"caller": f"{DEVICE},{self.device.id}", "name": "Screen", "scope": "gates"}
        wizard_id = self.rpc("api.response.key.create", "create", [values])
        action = self.rpc("api.response.key.create", "make_key", [[wizard_id]])
        self.assertEqual(action["res_model"], "res.users.identitycheck")
        check = [action["res_id"]]
        # Odoo 18 reads the password from the record, and Odoo 19 from the context.
        if "password" in self.env["res.users.identitycheck"]._fields:
            self.rpc("res.users.identitycheck", "write", [check, {"password": "admin"}])
        action = self.rpc("res.users.identitycheck", "run_check", [check], {"password": "admin"})
        self.assertEqual(action["res_model"], "api.response.key.show")
        key = action["context"]["default_key"]
        secret = self.env["res.users.apikeys"]._signing_secret(key)
        self.assertEqual(action["context"]["default_signing_secret"], secret)
        self.logout()
        self.assertSuccess(self.get("scoped", key), [DEVICE, self.device.id, self.public_uid, False])
        self.assertEqual(self.Key.search([], limit=1).caller, self.device)

    def test_arabic(self):
        """Every text of the screens is translated."""
        self.env["res.lang"]._activate_lang("ar_001")
        self.env["ir.module.module"].search([("name", "=", "base_api_response_key")])._update_translations(["ar_001"])
        views = self.env["ir.ui.view"].search([("model", "=like", "api.response.key%")])
        self.assertEqual(len(views), 4)
        for view in views:
            terms = view.get_field_translations("arch_db", ["ar_001"])[0]
            self.assertFalse([term["source"] for term in terms if term["value"] in ("", term["source"])])
