import hashlib
import hmac

from odoo import SUPERUSER_ID, api
from odoo.exceptions import ValidationError
from odoo.sql_db import db_connect
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.base_api_response import api_route, get_caller, set_caller

from ..controllers.main import CALLS
from .common import ApiCase

DEVICE = "test.api.response.device"
DISPATCHER_LOGGER = "odoo.addons.base_api_response.http.dispatcher"
IR_HTTP_LOGGER = "odoo.addons.base.models.ir_http"
INVALID_CSRF = (403, "The CSRF token is missing or not valid")
SIGNED_OUT = (401, "Signed out", None, "signed_out")
WRONG_CODE = (401, "Wrong code", None, "wrong_code")


class CallerCase(ApiCase):
    """Have two devices and a contact that call the API."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.device, cls.other = cls.env[DEVICE].create([{"name": "A", "key": "key-a"}, {"name": "B", "key": "key-b"}])
        cls.contact = cls.env["res.partner"].create({"name": "Contact", "ref": "key-c"})
        cls.public_uid = cls.env.ref("base.public_user").id

    def send(self, url, key="key-a", once=None, method="POST", headers=None, **options):
        """Send a request as a device or a contact.

        :param url: the end of the path.
        :param key: the key of the caller, or ``None``.
        :param once: the idempotency key, or ``None``.
        """
        headers = dict(headers or {})
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if once:
            headers["Idempotency-Key"] = once
        if method != "GET" and not options.keys() & {"json", "data", "files"}:
            options["json"] = {}
        return self.call(method, f"/test_api/caller/{url}", headers=headers, **options)


@tagged("post_install", "-at_install")
class TestCaller(CallerCase):
    """Who calls, and what that changes."""

    def test_user(self):
        """Nobody has to name a user."""
        self.login()
        for method in ("GET", "POST"):
            answer = self.send("user", None, method=method)
            self.assertSuccess(answer, ["res.users", self.user.id, self.user.id, False])

    def test_user_with_api_key(self):
        key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate(None, "test", None)
        self.assertSuccess(self.send("key", key, method="GET"), ["res.users", self.user.id, self.user.id, False])

    def test_contact(self):
        expected = ["res.partner", self.contact.id, self.public_uid, False, 1]
        self.assertSuccess(self.send("contact", "key-c", method="GET"), expected)

    def test_device(self):
        """The code keeps the rights of the public user."""
        self.assertSuccess(self.send("device", method="GET"), [DEVICE, self.device.id, self.public_uid, False, 1])

    def test_webhook(self):
        signature = hmac.new(b"webhook-secret", b"a=1", "sha256").hexdigest()
        options = {"data": b"a=1", "headers": {"Content-Type": "application/x-www-form-urlencoded"}}
        options["headers"]["X-Hub-Signature"] = signature
        expected = [DEVICE, self.device.id, self.public_uid, False, 1]
        for _attempt in range(2):
            self.assertSuccess(self.send("webhook", None, "event-1", **options), expected)
        with mute_logger("odoo.http"):
            options["headers"]["X-Hub-Signature"] = "wrong"
            self.assertEqual(self.send("webhook", None, "event-1", **options).status_code, 401)

    def test_nobody(self):
        self.assertSuccess(self.send("public", None), [None, None, self.public_uid, False])
        self.assertSuccess(self.send("none", None, method="GET"), [None, None, None, False])

    @mute_logger("odoo.http")
    def test_mixed_route(self):
        self.assertSuccess(self.send("mixed"), [DEVICE, self.device.id, self.public_uid, False, 1])
        self.assertError(self.send("mixed", "wrong"), *SIGNED_OUT)
        self.assertEqual(self.send("mixed", None).status_code, 401)
        self.login()
        self.assertSuccess(self.send("mixed", None), ["res.users", self.user.id, self.user.id, False, 2])

    def test_does_not_leak(self):
        """The connection and the thread of the server are used again."""
        for _attempt in range(3):
            self.assertEqual(self.send("device", method="GET").json()["data"][1], self.device.id)
            self.assertSuccess(self.send("public", None), [None, None, self.public_uid, False])
            self.assertEqual(self.send("device", "key-b", method="GET").json()["data"][1], self.other.id)

    @mute_logger("odoo.service.model", "odoo.http")
    def test_forgotten_before_a_retry(self):
        """The first try names a caller, and the second one does not."""
        answer = self.send("broken", None, headers={"X-Test-Failure": "lost"})
        self.assertEqual(CALLS, ["lost", "lost"])
        self.assertSuccess(answer, [None, None, self.public_uid, False])

    def test_ordinary_route(self):
        response = self.send("plain", method="GET")
        self.assertEqual(response.text, str([DEVICE, self.device.id, self.public_uid, False]))

    def test_refused_records(self):
        partners = self.env["res.partner"]
        wrong = {
            "empty": partners,
            "several": self.device + self.other,
            "unsaved": partners.new({"name": "x"}),
            "public": self.env.ref("base.public_user"),
        }
        for name, record in wrong.items():
            with self.subTest(name), self.assertRaises(ValueError):
                set_caller(record)
        for value in (None, 5, "res.partner"):
            with self.subTest(value), self.assertRaises(TypeError):
                set_caller(value)

    def test_outside_a_request(self):
        with self.assertRaises(RuntimeError):
            set_caller(self.device)
        with self.assertRaises(RuntimeError):
            get_caller()


@tagged("post_install", "-at_install")
class TestAcceptedCallers(CallerCase):
    """The kinds of callers that a route, or a module, chooses."""

    FORBIDDEN = (403, "You do not have permission to perform this action")

    def accept(self, names):
        """Do what the data file of a module does."""
        self.env["ir.config_parameter"].sudo().set_param("base_api_response.callers", names)

    @mute_logger("odoo.http")
    def test_chosen_by_the_route(self):
        self.assertError(self.send("only", method="GET"), *self.FORBIDDEN)
        self.assertError(self.send("known", None, method="GET"), 401, "Authentication required")
        self.login()
        for url in ("only", "known"):
            self.assertSuccess(self.send(url, None, method="GET"), ["res.users", self.user.id, self.user.id, False])

    @mute_logger("odoo.http")
    def test_chosen_for_all_routes(self):
        self.accept("res.users")
        self.assertError(self.send("device"), *self.FORBIDDEN)
        self.accept(f"res.users,\n {DEVICE}")
        self.assertEqual(self.send("device").status_code, 200)
        self.assertError(self.send("contact", "key-c"), *self.FORBIDDEN)

    @mute_logger("odoo.http")
    def test_route_wins(self):
        self.accept(DEVICE)
        self.login()
        self.assertEqual(self.send("only", None, method="GET").status_code, 200)
        self.assertError(self.send("user", None, method="GET"), *self.FORBIDDEN)

    def test_routes_without_login_stay_open(self):
        self.accept(DEVICE)
        for _attempt in ("anonymous", "logged in"):
            self.assertEqual(self.send("public", None).status_code, 200)
            self.login()

    def test_settings_screen(self):
        Settings = self.env["res.config.settings"]
        Settings.create({"api_response_callers": "res.users, res.partner"}).execute()
        self.assertEqual(Settings.create({}).api_response_callers, "res.users, res.partner")
        with self.assertRaises(ValidationError):
            Settings.create({"api_response_callers": "res.users, no.such.model"})

    def test_wrong_declaration(self):
        for wrong in ("res.users", [], [None], None):
            with self.subTest(wrong), self.assertRaises(TypeError):
                api_route("/never", callers=wrong)


@tagged("post_install", "-at_install")
class TestCallerAuthentication(CallerCase):
    """Errors and CSRF tokens with authentication methods of a developer."""

    @mute_logger("odoo.http")
    def test_error_reaches_the_client(self):
        self.assertError(self.send("device", "wrong", method="GET"), *SIGNED_OUT)
        response = self.send("broken", None, method="GET", headers={"X-Test-Failure": "headers"})
        self.assertError(response, 429, "Wait", {"key": ["Used up."]}, "slow_down")
        self.assertEqual(response.headers["Retry-After"], "9")

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_other_errors_stay_hidden(self):
        for failure in ("unexpected", "chained", "hidden", "none"):
            with self.subTest(failure):
                response = self.send("broken", None, method="GET", headers={"X-Test-Failure": failure})
                self.assertError(response, 401, "Access denied")

    @mute_logger("odoo.http", IR_HTTP_LOGGER)
    def test_ordinary_route_is_unchanged(self):
        response = self.send("plain", "wrong", method="GET")
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("Signed out", response.text)

    def test_upload_with_header(self):
        response = self.send("device", files={"file": ("a.txt", b"content")})
        self.assertSuccess(response, [DEVICE, self.device.id, self.public_uid, False, 1])

    @mute_logger("odoo.http")
    def test_upload_with_cookie(self):
        """A browser sends a cookie for any website, so a token is needed."""
        self.opener.cookies["device"] = "key-a"
        self.assertError(self.send("cookie", None, files={"file": ("a.txt", b"content")}), *INVALID_CSRF)
        self.assertSuccess(self.send("cookie", None), [DEVICE, self.device.id, self.public_uid, False])

    @mute_logger("odoo.http")
    def test_upload_on_mixed_route(self):
        """The same route needs a token for the session, and none for the header."""
        upload = {"files": {"file": ("a.txt", b"content")}}
        self.assertEqual(self.send("mixed", **upload).status_code, 200)
        self.login()
        self.assertError(self.send("mixed", None, **upload), *INVALID_CSRF)
        self.assertEqual(self.send("mixed", None, data={"csrf_token": self.csrf_token()}, **upload).status_code, 200)
        # With both, the code runs with the rights of the session.
        self.assertError(self.send("mixed", **upload), *INVALID_CSRF)


@tagged("post_install", "-at_install")
class TestCallerIdempotency(CallerCase):
    """An idempotency key belongs to one caller."""

    def calls(self, url, key="key-a", once="key-1", **options):
        """Send a request and return how often the controller ran until then."""
        response = self.send(url, key, once, **options)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["data"][4]

    def test_repeated(self):
        self.assertEqual([self.calls("device"), self.calls("device")], [1, 1])
        self.assertEqual(self.calls("device", once="key-2"), 2)

    def test_callers_are_separate(self):
        self.assertSuccess(self.send("device", "key-a", "same"), [DEVICE, self.device.id, self.public_uid, False, 1])
        self.assertSuccess(self.send("device", "key-b", "same"), [DEVICE, self.other.id, self.public_uid, False, 2])

    def test_callers_are_separate_with_optional_keys(self):
        """The second device must not get the answer of the first."""
        for calls, (key, device) in enumerate({"key-a": self.device, "key-b": self.other}.items(), 1):
            answer = self.send("optional", key, "same")
            self.assertSuccess(answer, [DEVICE, device.id, self.public_uid, False, calls])

    def test_same_id_in_two_models(self):
        def give_the_id_of(record):
            self.env.cr.execute("UPDATE test_api_response_device SET id = %s WHERE key = 'key-a'", [record.id])
            self.env.invalidate_all()

        give_the_id_of(self.contact)
        self.assertSuccess(self.send("device", once="a"), [DEVICE, self.contact.id, self.public_uid, False, 1])
        answer = self.send("contact", "key-c", "a")
        self.assertSuccess(answer, ["res.partner", self.contact.id, self.public_uid, False, 2])
        give_the_id_of(self.user)
        self.assertSuccess(self.send("mixed", once="b"), [DEVICE, self.user.id, self.public_uid, False, 3])
        self.login()
        self.assertSuccess(self.send("mixed", None, "b"), ["res.users", self.user.id, self.user.id, False, 4])

    def test_keys_of_users_stay_valid(self):
        """The hash is the one of version 1.2."""
        self.login()
        self.calls("mixed", None, "kept")
        digest = hashlib.sha256(f"{self.user.id}\nkept".encode()).hexdigest()
        self.assertEqual(self.env["api.response.idempotency"].search([]).digest, digest)

    @mute_logger("odoo.http")
    def test_required_by_the_setting(self):
        self.env["ir.config_parameter"].sudo().set_param("base_api_response.idempotency_required", "True")
        self.assertEqual(self.send("device").json()["code"], "idempotency_key_required")
        self.assertEqual(self.send("public", None).status_code, 200)

    @mute_logger("odoo.http")
    def test_two_at_the_same_time(self):
        """Another connection stands in for the other request of the device."""
        digest = hashlib.sha256(f"{DEVICE},{self.device.id}\nkey-1".encode()).hexdigest()
        with db_connect(self.env.cr.dbname).cursor() as other:
            other_env = api.Environment(other, SUPERUSER_ID, {})
            self.assertTrue(other_env["api.response.idempotency"]._try_lock(digest))
            self.assertEqual(self.send("device", once="key-1").json()["code"], "idempotency_in_progress")
            self.assertEqual(self.calls("device", "key-b"), 1)
            other.rollback()
        self.assertEqual(self.calls("device"), 2)


@tagged("post_install", "-at_install")
class TestKeptChanges(CallerCase):
    """Errors that keep what the request changed."""

    def attempts(self):
        """Return the failed attempts that were saved."""
        self.device.invalidate_recordset()
        return self.device.attempts

    @mute_logger("odoo.http")
    def test_kept(self):
        for count in (1, 2):
            self.assertError(self.send("attempt"), *WRONG_CODE)
            self.assertEqual(self.attempts(), count)

    @mute_logger("odoo.http", "odoo.sql_db", DISPATCHER_LOGGER)
    def test_discarded(self):
        for end, status in {"discard": 401, "api": 400, "user": 422, "unexpected": 500, "constraint": 400}.items():
            with self.subTest(end):
                self.assertEqual(self.send("attempt", json={"end": end}).status_code, status)
                self.assertEqual(self.attempts(), 0)

    @mute_logger("odoo.http")
    def test_kept_with_idempotency_key(self):
        """The attempt was counted, so a repetition must not count it again."""
        first, second = (self.send("attempt", once="try-1") for _attempt in range(2))
        self.assertError(first, *WRONG_CODE)
        self.assertError(second, *WRONG_CODE)
        self.assertNotIn("Idempotency-Replayed", first.headers)
        self.assertEqual(second.headers["Idempotency-Replayed"], "true")
        self.assertEqual(self.attempts(), 1)
        self.send("attempt", once="try-2")
        self.assertEqual(self.attempts(), 2)

    @mute_logger("odoo.http")
    def test_discarded_with_idempotency_key(self):
        """Nothing happened, so the key is free again."""
        self.send("attempt", once="try-1", json={"end": "discard"})
        self.assertEqual(len(CALLS), 1)
        self.assertError(self.send("attempt", once="try-1"), *WRONG_CODE)
        self.assertEqual(self.attempts(), 1)

    def test_kept_server_error(self):
        with mute_logger("odoo.http", DISPATCHER_LOGGER):
            self.assertEqual(self.send("attempt", json={"status": 503}).status_code, 503)
        self.assertEqual(self.attempts(), 1)
