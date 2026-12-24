from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ApiCase


@tagged("post_install", "-at_install")
class TestIsolation(ApiCase):
    """Routes that did not opt in behave as if the module were not there."""

    def test_plain_route(self):
        response = self.call("GET", "/test_sr/plain")
        self.assertEqual((response.status_code, response.text), (200, "<p>plain</p>"))
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
        self.assertNotIn("X-Request-ID", response.headers)

    @mute_logger("odoo.http")
    def test_plain_route_errors(self):
        for error, status in {"not_found": 404, "access_error": 403, "unexpected": 500, "api": 500}.items():
            with self.subTest(error):
                response = self.call("GET", f"/test_sr/plain?error={error}")
                self.assertEqual(response.status_code, status)
                self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
                self.assertNotIn("X-Request-ID", response.headers)

    def test_plain_route_redirects_to_login(self):
        response = self.call("GET", "/test_sr/plain_user")
        self.assertEqual(response.status_code, 303)
        self.assertIn("/web/login", response.headers["Location"])

    @mute_logger("odoo.http")
    def test_json_rpc(self):
        def rpc(**params):
            response = self.call("POST", "/test_sr/rpc", json={"jsonrpc": "2.0", "id": 7, "params": params})
            self.assertEqual(response.status_code, 200)
            return response.json()

        self.assertEqual(rpc(), {"jsonrpc": "2.0", "id": 7, "result": {"answer": 42}})
        error = rpc(error="access_error")["error"]
        self.assertEqual(error["message"], "Odoo Server Error")
        self.assertEqual(error["data"]["name"], "odoo.exceptions.AccessError")

    @mute_logger("odoo.http")
    def test_wrong_content_type_message(self):
        """Odoo lists the matching route types here. The new one is not among them."""
        response = self.call("GET", "/test_sr/rpc")
        self.assertIn("Request inferred type is compatible with", response.text)
        self.assertNotIn("standardized", response.text)

    @mute_logger("odoo.http")
    def test_unknown_path(self):
        response = self.call("GET", "/test_sr/unknown")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))

    @mute_logger("odoo.http")
    def test_method_not_allowed(self):
        """On a path that has an ordinary route, the answer stays the one of Odoo."""
        for url in ("/test_sr/plain", "/test_sr/mixed"):
            response = self.call("DELETE", url)
            self.assertEqual(response.status_code, 405)
            self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
        self.assertSuccess(self.call("GET", "/test_sr/mixed"), "api")
        self.assertEqual(self.call("POST", "/test_sr/mixed").text, "plain")

    def test_web_client(self):
        self.assertIn("<form", self.call("GET", "/web/login").text)
        self.login()
        response = self.call("POST", "/web/session/get_session_info", json={"jsonrpc": "2.0", "params": {}})
        self.assertEqual(response.json()["result"]["uid"], self.user.id)
