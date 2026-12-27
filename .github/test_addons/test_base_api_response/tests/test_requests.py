import json

from odoo import http
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ApiCase


@tagged("post_install", "-at_install")
class TestRequests(ApiCase):
    """Return values, arguments, CSRF, CORS and request ids."""

    def test_return_values(self):
        self.assertSuccess(self.call("GET", "/test_api/data"), {"answer": 42})
        self.assertSuccess(self.call("GET", "/test_api/none"), {})
        self.assertSuccess(self.call("GET", "/test_api/text"), "<b>plain</b>")

    def test_explicit_response(self):
        response = self.call("GET", "/test_api/created")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.headers["Location"], "/x")
        self.assertEqual(response.json()["meta"], {"extra": 1})

    def test_file_is_untouched(self):
        response = self.call("GET", "/test_api/file")
        self.assertEqual((response.text, response.headers["Content-Type"]), ("a,b", "text/csv"))

    def test_override(self):
        self.assertSuccess(self.call("GET", "/test_api/inherited"), {"base": True, "override": True})

    def test_argument_precedence(self):
        response = self.call("POST", "/test_api/echo/5?number=1&a=query&b=query", json={"number": 2, "b": "body"})
        self.assertSuccess(response, {"number": 5, "a": "query", "b": "body"})

    def test_self_argument_is_ignored(self):
        self.assertSuccess(self.call("POST", "/test_api/echo/5", json={"self": 1}), {"number": 5})

    def test_other_json_media_type(self):
        response = self.call(
            "POST",
            "/test_api/echo/5",
            data='{"a": 1}',
            headers={"Content-Type": "application/merge-patch+json"},
        )
        self.assertSuccess(response, {"number": 5, "a": 1})

    def test_body_that_is_not_an_object(self):
        self.assertSuccess(self.call("POST", "/test_api/body", json=[1, 2]), [1, 2])

    def test_empty_json_body(self):
        response = self.call("POST", "/test_api/echo/5", headers={"Content-Type": "application/json"})
        self.assertSuccess(response, {"number": 5})

    @mute_logger("odoo.http")
    def test_invalid_json(self):
        for body in (b"{", b"NaN", b'{"a": Infinity}', b'"\xff"', b"[" * 200_000):
            response = self.call("POST", "/test_api/echo/5", data=body, headers={"Content-Type": "application/json"})
            self.assertError(response, 400, "The request body is not valid JSON")

    @mute_logger("odoo.http")
    def test_missing_arguments(self):
        required = ["This field is required."]
        response = self.call("GET", "/test_api/required")
        self.assertError(response, 400, "Validation failed", {"first": required, "second": required})
        self.assertSuccess(self.call("GET", "/test_api/required?first=1&second=2"), ["1", "2", None])

    @mute_logger("odoo.http")
    def test_csrf(self):
        """Whatever a page of another website can make a browser send needs a token."""
        invalid = (403, "The CSRF token is missing or not valid")
        self.assertError(self.call("POST", "/test_api/echo/5"), *invalid)
        self.assertError(self.call("POST", "/test_api/echo/5", data={"a": 1}), *invalid)
        self.assertError(self.call("POST", "/test_api/echo/5", data={"a": 1, "csrf_token": "x"}), *invalid)
        plain_text = {"Content-Type": "text/plain"}
        self.assertError(self.call("POST", "/test_api/echo/5", data='{"a": 1}', headers=plain_text), *invalid)

        self.assertSuccess(self.call("POST", "/test_api/no_csrf", data={"name": "x"}), "x")
        self.login()
        token = self.csrf_token()
        response = self.call("POST", "/test_api/echo/5", data={"a": "1", "csrf_token": token})
        self.assertSuccess(response, {"number": 5, "a": "1"})

    def test_translated_field(self):
        """Translated fields come in the same language as the message."""
        self.env["res.lang"]._activate_lang("ar_001")
        item = self.Item.create({"name": "Item", "label": "Label"})
        item.with_context(lang="ar_001").label = "تسمية"
        self.user.lang = "ar_001"
        self.login()
        response = self.call("GET", f"/test_api/items/{item.id}?fields=label")
        self.assertSuccess(response, {"label": "تسمية"}, "تمت العملية بنجاح")

    def test_response_is_json_bytes(self):
        response = self.call("GET", "/test_api/data")
        self.assertEqual(json.loads(response.content), response.json())
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")


class _FakeRequest:
    """The two attributes ``Request.csrf_token`` needs."""

    def __init__(self, case):
        self.session = case.session
        self.env = case.env
