import hashlib
from datetime import timedelta

from psycopg2.errors import SerializationFailure

from odoo import SUPERUSER_ID, api, fields
from odoo.sql_db import db_connect
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.base_api_response import api_route

from ..controllers.main import CALLS
from .common import ApiCase

DISPATCHER_LOGGER = "odoo.addons.base_api_response.http.dispatcher"
REQUIRED = (400, "An idempotency key is required", None, "idempotency_key_required")
INVALID = (400, "The idempotency key is not valid", None, "idempotency_key_invalid")
REUSED = (422, "The idempotency key was already used for another request", None, "idempotency_key_reused")
RUNNING = (409, "A request with the same idempotency key is still running", None, "idempotency_in_progress")
NOT_REPEATABLE = (
    409,
    "The request was already carried out, but its answer cannot be repeated",
    None,
    "idempotency_not_repeatable",
)


@tagged("post_install", "-at_install")
class TestIdempotency(ApiCase):
    """Requests with an ``Idempotency-Key``."""

    def setUp(self):
        super().setUp()
        self.login()
        self.Request = self.env["api.response.idempotency"]

    def send(self, url, key="key-1", method="POST", headers=None, **options):
        """Send a request with an idempotency key."""
        if not options.keys() & {"json", "data", "files"}:
            options["json"] = {}
        return self.call(method, url, headers={"Idempotency-Key": key, **(headers or {})}, **options)

    def digest(self, key="key-1"):
        """Return the name under which the key of the test user is kept."""
        return hashlib.sha256(f"{self.user.id}\n{key}".encode()).hexdigest()

    def set_param(self, name, value):
        """Set a system parameter of the module."""
        self.env["ir.config_parameter"].sudo().set_param(f"base_api_response.{name}", value)

    def test_repeated(self):
        first = self.send("/test_api/items", json={"name": "Once"})
        second = self.send("/test_api/items", json={"name": "Once"})
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.Item.search_count([("name", "=", "Once")]), 1)
        self.assertNotIn("Idempotency-Replayed", first.headers)
        self.assertEqual(second.headers["Idempotency-Replayed"], "true")
        self.assertNotEqual(first.headers["X-Request-ID"], second.headers["X-Request-ID"])

    def test_another_key(self):
        self.assertSuccess(self.send("/test_api/once/data"), 1)
        self.assertSuccess(self.send("/test_api/once/data", "key-2"), 2)

    def test_optional(self):
        """Without a key, every request is carried out."""
        self.assertSuccess(self.call("POST", "/test_api/once/data", json={}), 1)
        self.assertSuccess(self.call("POST", "/test_api/once/data", json={}), 2)
        self.assertFalse(self.Request.search_count([]))

    def test_reading_ignores_the_key(self):
        for calls in (1, 2):
            self.assertSuccess(self.call("GET", "/test_api/once/data", headers={"Idempotency-Key": "a"}), calls)
        self.assertSuccess(self.call("GET", "/test_api/once/required"), 3)

    @mute_logger("odoo.http")
    def test_required_by_the_route(self):
        self.assertError(self.call("POST", "/test_api/once/required", json={}), *REQUIRED)
        self.assertFalse(CALLS)
        self.assertSuccess(self.send("/test_api/once/required"), 1)
        self.assertSuccess(self.send("/test_api/once/required"), 1)

    @mute_logger("odoo.http")
    def test_required_by_the_setting(self):
        self.set_param("idempotency_required", "True")
        self.assertError(self.call("POST", "/test_api/once/data", json={}), *REQUIRED)
        self.assertSuccess(self.send("/test_api/once/data"), 1)
        self.assertSuccess(self.call("GET", "/test_api/once/data"), 2)
        self.assertSuccess(self.call("POST", "/test_api/once/off", json={}), 3)

    def test_off(self):
        self.assertSuccess(self.send("/test_api/once/off"), 1)
        self.assertSuccess(self.send("/test_api/once/off"), 2)

    def test_anonymous(self):
        """Everyone shares the public user, so the route has to allow keys."""
        self.authenticate(None, None)
        self.assertSuccess(self.send("/test_api/once/public"), 1)
        self.assertSuccess(self.send("/test_api/once/public"), 2)
        self.assertSuccess(self.send("/test_api/once/public/optional"), 3)
        self.assertSuccess(self.send("/test_api/once/public/optional"), 3)
        self.set_param("idempotency_required", "True")
        self.assertSuccess(self.call("POST", "/test_api/once/public", json={}), 4)

    def test_wrong_declaration(self):
        with self.assertRaises(ValueError):
            api_route("/never", idempotency=True)

    @mute_logger("odoo.http")
    def test_invalid_key(self):
        for key in ("", "a b", "a" * 256, "é".encode()):
            with self.subTest(key):
                self.assertError(self.send("/test_api/once/data", key), *INVALID)
        self.assertSuccess(self.send("/test_api/once/data", "a" * 255), 1)

    @mute_logger("odoo.http")
    def test_another_request(self):
        self.assertSuccess(self.send("/test_api/once/data", json={"a": 1, "b": 2}), 1)
        self.assertError(self.send("/test_api/once/data", json={"a": 1, "b": 3}), *REUSED)
        self.assertError(self.send("/test_api/once/data?c=1", json={"a": 1, "b": 2}), *REUSED)
        self.assertError(self.send("/test_api/once/other", json={"a": 1, "b": 2}), *REUSED)
        self.assertError(self.send("/test_api/once/data", method="PUT", json={"a": 1, "b": 2}), *REUSED)
        # The same content in another order is the same request.
        self.assertSuccess(self.send("/test_api/once/data", json={"b": 2, "a": 1}), 1)

    @mute_logger("odoo.http")
    def test_text_body(self):
        """A body that is neither JSON nor a form."""
        options = {"headers": {"Content-Type": "text/plain"}}
        url = "/test_api/once/public/optional"
        self.assertSuccess(self.send(url, data=b"a", **options), 1)
        self.assertSuccess(self.send(url, data=b"a", **options), 1)
        self.assertError(self.send(url, data=b"b", **options), *REUSED)

    @mute_logger("odoo.http")
    def test_upload(self):
        """The separator of the parts and the CSRF token differ each time, and the controller can read the file."""

        def upload(content, token):
            data = {"csrf_token": token, "a": "1"}
            return self.send("/test_api/once/upload", data=data, files={"file": ("a.txt", content)})

        token = self.csrf_token()
        self.assertSuccess(upload(b"content", token), [1, "content"])
        self.assertSuccess(upload(b"content", self.csrf_token()), [1, "content"])
        self.assertError(upload(b"changed", token), *REUSED)

    def test_users_are_separate(self):
        new_test_user(self.env, "sr_other", groups="base.group_user", password="sr_other_password")
        self.assertSuccess(self.send("/test_api/once/data"), 1)
        self.authenticate("sr_other", "sr_other_password")
        self.assertSuccess(self.send("/test_api/once/data"), 2)

    @mute_logger("odoo.http", DISPATCHER_LOGGER)
    def test_failure_frees_the_key(self):
        """Nothing was saved, so the client can correct the request and use the key again."""
        for fail, status in {"return": 400, "user": 422, "unexpected": 500}.items():
            with self.subTest(fail):
                response = self.send("/test_api/items", json={"name": "Corrected", "fail": fail})
                self.assertEqual(response.status_code, status)
        self.assertEqual(self.send("/test_api/items", json={"name": "Corrected"}).status_code, 201)
        self.assertEqual(self.Item.search_count([("name", "=", "Corrected")]), 1)

    def test_headers(self):
        first = self.send("/test_api/once/headers")
        second = self.send("/test_api/once/headers")
        self.assertIn("test_cookie", first.headers["Set-Cookie"])
        self.assertNotIn("test_cookie", second.headers.get("Set-Cookie", ""))
        self.assertNotIn("test_cookie", self.Request.search([]).response)
        self.assertEqual(second.headers["Location"], "/x")
        self.assertSuccess(second, 1, "Made", 201)

    def test_binary_answer(self):
        for _attempt in range(2):
            response = self.send("/test_api/once/binary")
            self.assertEqual(response.content, b"\x00\xff")
            self.assertEqual(response.headers["Content-Type"], "application/x-test")
        self.assertEqual(len(CALLS), 1)

    @mute_logger("odoo.http")
    def test_stream(self):
        """A stream is not kept. The request is still carried out only once."""
        self.assertEqual(self.send("/test_api/once/stream").content, b"ab")
        self.assertError(self.send("/test_api/once/stream"), *NOT_REPEATABLE)
        self.assertEqual(len(CALLS), 1)

    def test_key_expires(self):
        self.assertSuccess(self.send("/test_api/once/data"), 1)
        self.Request.search([]).date = fields.Datetime.now() - timedelta(hours=23)
        self.env.flush_all()
        self.assertSuccess(self.send("/test_api/once/data"), 1)
        self.set_param("idempotency_max_age", "3600")
        self.assertSuccess(self.send("/test_api/once/data"), 2)
        self.assertSuccess(self.send("/test_api/once/data"), 2)

    def test_cleaning(self):
        for key in ("old", "new"):
            self.send("/test_api/once/data", key)
        old = self.Request.search([("digest", "=", self.digest("old"))])
        old.date = fields.Datetime.now() - timedelta(hours=25)
        self.env.flush_all()
        self.set_param("idempotency_max_age", str(26 * 3600))
        self.Request._gc_expired()
        self.assertEqual(self.Request.search_count([]), 2)
        self.set_param("idempotency_max_age", "9" * 18)
        self.Request._gc_expired()
        self.assertEqual(self.Request.search_count([]), 2)
        self.set_param("idempotency_max_age", "")
        self.Request._gc_expired()
        self.assertEqual(self.Request.search([]).digest, self.digest("new"))

    def test_nobody_reads_the_answers(self):
        self.assertFalse(self.Request.with_user(self.env.ref("base.user_admin")).has_access("read"))

    def test_cors(self):
        def allowed(url):
            return self.call("OPTIONS", url).headers["Access-Control-Allow-Headers"]

        self.assertIn("Idempotency-Key", allowed("/test_api/key"))
        self.assertNotIn("Idempotency-Key", allowed("/test_api/once/off"))

    @mute_logger("odoo.http")
    def test_first_request_still_runs(self):
        """Another connection to the database stands in for the other request."""
        with db_connect(self.env.cr.dbname).cursor() as other:
            other_env = api.Environment(other, SUPERUSER_ID, {})
            self.assertTrue(other_env["api.response.idempotency"]._try_lock(self.digest()))
            response = self.send("/test_api/once/data")
            self.assertError(response, *RUNNING)
            self.assertEqual(response.headers["Retry-After"], "1")
            self.assertFalse(CALLS)
            other.rollback()
        self.assertSuccess(self.send("/test_api/once/data"), 1)

    @mute_logger("odoo.sql_db")
    def test_first_request_ends_in_between(self):
        """The second request must not run. Odoo retries it after this error."""
        digest = self.digest("race")
        database = db_connect(self.env.cr.dbname)
        with database.cursor() as late, database.cursor() as early:
            late_requests, early_requests = (
                api.Environment(cr, SUPERUSER_ID, {})["api.response.idempotency"] for cr in (late, early)
            )
            try:
                self.assertFalse(late_requests._find(digest))
                early_requests._remember(digest, "a")
                early.commit()
                with self.assertRaises(SerializationFailure):
                    late_requests._remember(digest, "a")
                late.rollback()
                self.assertTrue(late_requests._find(digest))
            finally:
                late.rollback()
                early_requests._find(digest).unlink()
                early.commit()
