import hashlib
import hmac
import time

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.base_api_response import sign_request

from .common import ApiCase

DISPATCHER_LOGGER = "odoo.addons.base_api_response.http.dispatcher"
INVALID = (401, "The signature is not valid", None, "signature_invalid")
REQUIRED = (401, "A signature is required", None, "signature_required")
EXPIRED = (
    401,
    "The time of the signature is too far from the time of the server",
    None,
    "signature_expired",
)


@tagged("post_install", "-at_install")
class TestSignature(ApiCase):
    """Routes with ``signed``."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        keys = cls.env["res.users.apikeys"].with_user(cls.user).sudo()
        cls.key, cls.other_key = (keys._generate("rpc", name, None) for name in ("one", "two"))
        cls.secret, cls.other_secret = (keys._signing_secret(key) for key in (cls.key, cls.other_key))

    def signed(self, method, url, body=b"", *, secret=None, sent=None, headers=None, **options):
        """Sign a request and send it.

        :param sent: what to send in place of the signed method, url or body.
        :param headers: extra headers.
        :param options: other arguments of ``sign_request``.
        """
        signature = sign_request(secret or self.secret, method, url, body, **options)
        sent = {"method": method, "url": url, "data": body, **(sent or {})}
        headers = {"X-API-Key": self.key, **signature, **(headers or {})}
        return self.call(sent.pop("method"), sent.pop("url"), headers=headers, **sent)

    def test_documented_example(self):
        """The guide for API users shows these values."""
        self.assertEqual(
            sign_request("my-signing-secret", "POST", "/api/contacts?a=1", b'{"name": "Azure"}', 1800000000),
            {
                "X-Signature-Timestamp": "1800000000",
                "X-Signature": "23818dd7c0994a783943bebb19bf3b13e9e1d2a8d436f83f40c1e5fe8fb5100a",
            },
        )

    def test_signed(self):
        self.assertSuccess(self.signed("GET", "/test_api/signed"), {})
        self.assertSuccess(self.signed("GET", "/test_api/signed?b=%C3%A9+x&a=1%2F2"), {"b": "é x", "a": "1/2"})
        json_type = {"Content-Type": "application/json"}
        self.assertSuccess(self.signed("POST", "/test_api/signed", b'{"a": [1]}', headers=json_type), {"a": [1]})

    def test_signed_form(self):
        """A form can still be read after its body was hashed, and needs no CSRF token."""
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        self.assertSuccess(self.signed("POST", "/test_api/signed", b"a=1&b=2", headers=form), {"a": "1", "b": "2"})

    @mute_logger("odoo.http")
    def test_missing(self):
        headers = {"X-API-Key": self.key}
        self.assertError(self.call("GET", "/test_api/signed", headers=headers), *REQUIRED)
        self.assertError(self.call("GET", "/test_api/signed", headers={**headers, "X-Signature": "a"}), *REQUIRED)

    @mute_logger("odoo.http")
    def test_changed_request(self):
        for sent in (
            {"method": "POST"},
            {"url": "/test_api/signed?a=2"},
            {"url": "/test_api/signed?a=1&b=1"},
            {"data": b"changed"},
        ):
            with self.subTest(sent):
                self.assertError(self.signed("GET", "/test_api/signed?a=1", sent=sent), *INVALID)

    @mute_logger("odoo.http")
    def test_wrong_signature(self):
        self.assertError(self.signed("GET", "/test_api/signed", secret=self.other_secret), *INVALID)
        # The key is sent with every request, so it must not work as the secret.
        self.assertError(self.signed("GET", "/test_api/signed", secret=self.key), *INVALID)
        for headers in ({"X-Signature": "é".encode()}, {"X-Signature-Timestamp": "soon"}):
            with self.subTest(headers):
                self.assertError(self.signed("GET", "/test_api/signed", headers=headers), *INVALID)
        changed_time = {"X-Signature-Timestamp": str(int(time.time()) - 5)}
        self.assertError(self.signed("GET", "/test_api/signed", headers=changed_time), *INVALID)

    @mute_logger("odoo.http")
    def test_time_window(self):
        now = int(time.time())
        self.assertSuccess(self.signed("GET", "/test_api/signed", timestamp=now - 200), {})
        for timestamp in (now - 400, now + 400):
            with self.subTest(timestamp):
                self.assertError(self.signed("GET", "/test_api/signed", timestamp=timestamp), *EXPIRED)
        self.env["ir.config_parameter"].sudo().set_param("base_api_response.signature_max_age", "60")
        self.assertError(self.signed("GET", "/test_api/signed", timestamp=now - 200), *EXPIRED)

    @mute_logger("odoo.http")
    def test_signature_does_not_replace_the_key(self):
        response = self.signed("GET", "/test_api/signed", headers={"X-API-Key": "wrong"})
        self.assertError(response, 401, "The API key is not valid")

    @mute_logger("odoo.http", DISPATCHER_LOGGER)
    def test_needs_an_api_key_route(self):
        """A route that is declared wrongly stays closed."""
        self.assertError(self.signed("GET", "/test_api/signed/public"), 500, "Internal server error")

    @mute_logger("odoo.http")
    def test_own_check(self):
        """A webhook whose sender signs in its own way."""
        signature = hmac.new(b"webhook-secret", b"a=1", hashlib.sha256).hexdigest()
        headers = {"Content-Type": "application/x-www-form-urlencoded", "X-Hub-Signature": signature}
        self.assertSuccess(self.call("POST", "/test_api/signed/webhook", data=b"a=1", headers=headers), {"a": "1"})
        self.assertError(self.call("POST", "/test_api/signed/webhook", data=b"a=2", headers=headers), *INVALID)
