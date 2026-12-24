from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ApiCase


@tagged("post_install", "-at_install")
class TestIsolation(ApiCase):
    """Routes that did not opt in behave as if the module were not there."""

    def test_plain_route(self):
        response = self.call("GET", "/test_api/plain")
        self.assertEqual((response.status_code, response.text), (200, "<p>plain</p>"))
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
        self.assertNotIn("X-Request-ID", response.headers)

    @mute_logger("odoo.http")
    def test_plain_route_errors(self):
        for error, status in {"not_found": 404, "access_error": 403, "unexpected": 500, "api": 500}.items():
            with self.subTest(error):
                response = self.call("GET", f"/test_api/plain?error={error}")
                self.assertEqual(response.status_code, status)
                self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
                self.assertNotIn("X-Request-ID", response.headers)

    def test_plain_route_redirects_to_login(self):
        response = self.call("GET", "/test_api/plain_user")
        self.assertEqual(response.status_code, 303)
        self.assertIn("/web/login", response.headers["Location"])

    @mute_logger("odoo.http")
    def test_json_rpc(self):
        def rpc(**params):
            response = self.call("POST", "/test_api/rpc", json={"jsonrpc": "2.0", "id": 7, "params": params})
            self.assertEqual(response.status_code, 200)
            return response.json()

        self.assertEqual(rpc(), {"jsonrpc": "2.0", "id": 7, "result": {"answer": 42}})
        error = rpc(error="access_error")["error"]
        self.assertEqual(error["message"], "Odoo Server Error")
        self.assertEqual(error["data"]["name"], "odoo.exceptions.AccessError")

    @mute_logger("odoo.http")
    def test_wrong_content_type_message(self):
        """Odoo lists the matching route types here. The new one is not among them."""
        response = self.call("GET", "/test_api/rpc")
        self.assertIn("Request inferred type is compatible with", response.text)
        self.assertNotIn("standardized", response.text)

    @mute_logger("odoo.http")
    def test_unknown_path(self):
        response = self.call("GET", "/test_api/unknown")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))

    @mute_logger("odoo.http")
    def test_method_not_allowed(self):
        """On a path that has an ordinary route, the answer stays the one of Odoo."""
        for url in ("/test_api/plain", "/test_api/mixed"):
            response = self.call("DELETE", url)
            self.assertEqual(response.status_code, 405)
            self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
        self.assertSuccess(self.call("GET", "/test_api/mixed"), "api")
        self.assertEqual(self.call("POST", "/test_api/mixed").text, "plain")

    def test_web_client(self):
        self.assertIn("<form", self.call("GET", "/web/login").text)
        self.login()
        response = self.call("POST", "/web/session/get_session_info", json={"jsonrpc": "2.0", "params": {}})
        self.assertEqual(response.json()["result"]["uid"], self.user.id)

    def assertPage(self, response, status=200):
        """Check that the answer is an ordinary HTML page."""
        self.assertEqual(response.status_code, status, response.text[:500])
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))
        self.assertIn("<html", response.text)
        self.assertNotIn("X-Request-ID", response.headers)

    @mute_logger("odoo.http")
    def test_report(self):
        self.authenticate("admin", "admin")
        module = self.env.ref("base.module_base")
        self.assertPage(self.call("GET", f"/report/html/base.report_irmodulereference/{module.id}"))
        response = self.call("GET", "/report/html/base.no_such_report/1")
        self.assertGreaterEqual(response.status_code, 400)
        self.assertTrue(response.headers["Content-Type"].startswith("text/html"))

    @mute_logger("odoo.http")
    def test_website_and_portal(self):
        """Website replaces error pages at the place where this module formats errors."""
        if self.env["ir.module.module"]._get("website").state != "installed":
            self.skipTest("Website is not installed")
        self.assertPage(self.call("GET", "/"))
        self.assertPage(self.call("GET", "/no-such-page"), 404)
        self.assertIn("/web/login", self.call("GET", "/my").headers["Location"])
        self.login()
        self.assertPage(self.call("GET", "/my"))
