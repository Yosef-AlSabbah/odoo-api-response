"""Shared helpers of the HTTP tests."""

from odoo.tests import HttpCase, new_test_user

from ..controllers.main import CALLS


class ApiCase(HttpCase):
    """Send requests to the test routes and check the common shape."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Item = cls.env["test.api.response.item"]
        cls.user = new_test_user(cls.env, "sr_user", groups="base.group_user", password="sr_user_password")

    def setUp(self):
        super().setUp()
        CALLS.clear()

    def login(self):
        """Open a session as an ordinary internal user."""
        self.authenticate("sr_user", "sr_user_password")

    def call(self, method, url, **options):
        """Send a request, without following redirects.

        :param str method: the HTTP method.
        :param str url: the path.
        :param options: the options of ``requests.Session.request``.
        :rtype: requests.Response
        """
        options.setdefault("allow_redirects", False)
        options.setdefault("timeout", 30)
        return self.opener.request(method, self.base_url() + url, **options)

    def csrf_token(self):
        """Return a CSRF token for the current session."""
        return http.Request.csrf_token(_FakeRequest(self))

    @mute_logger("odoo.http")
    def test_options_does_not_run_the_controller(self):
        response = self.call("OPTIONS", "/test_api/no_csrf")
        self.assertError(response, 405, "Method not allowed")
        self.assertEqual(response.headers["Allow"], "POST")

    @mute_logger("odoo.http")
    def test_cors(self):
        """A browser only shows the error to the page if the header is there."""
        preflight = self.call("OPTIONS", "/test_api/cors")
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], "*")
        response = self.call("GET", "/test_api/cors")
        self.assertError(response, 401, "Authentication required")
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "*")
        self.login()
        response = self.call("GET", "/test_api/cors")
        self.assertSuccess(response, "ok")
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "*")
        self.assertNotIn("Access-Control-Allow-Origin", self.call("GET", "/test_api/data").headers)

    @mute_logger("odoo.http", "odoo.addons.base_api_response.http.dispatcher")
    def test_request_id(self):
        for url in (
            "/test_api/data",
            "/test_api/raise/unexpected",
            "/test_api/raise/user",
            "/test_api/file",
        ):
            generated = self.call("GET", url).headers["X-Request-ID"]
            self.assertRegex(generated, r"^[0-9a-f]{32}$")
            given = self.call("GET", url, headers={"X-Request-ID": "trace:1/a+b="})
            self.assertEqual(given.headers["X-Request-ID"], "trace:1/a+b=")
            unsafe = self.call("GET", url, headers={"X-Request-ID": "a b"})
            self.assertRegex(unsafe.headers["X-Request-ID"], r"^[0-9a-f]{32}$")

    @mute_logger("odoo.http")
    def test_language(self):
        """The message follows the client, or the user who is logged in."""
        self.env["res.lang"]._activate_lang("ar_001")
        arabic = {"Accept-Language": "ar-001"}
        response = self.call("GET", "/test_api/data", headers=arabic)
        self.assertSuccess(response, {"answer": 42}, "تمت العملية بنجاح")
        self.assertIn("تمت", response.content.decode(), "The text must be sent as UTF-8, not as escapes")
        self.assertError(self.call("GET", "/test_api/raise/not_found", headers=arabic), 404, "غير موجود")
        self.assertSuccess(self.call("GET", "/test_api/data", headers={"Accept-Language": "fr"}), {"answer": 42})

        self.user.lang = "ar_001"
        self.login()
        self.assertSuccess(self.call("GET", "/test_api/user"), "sr_user", "تمت العملية بنجاح")

    def assertSuccess(self, response, data, message="Operation successful", status=200):
        """Check a complete success body that has no ``meta``."""
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(response.json(), {"success": True, "message": message, "data": data})

    def assertError(self, response, status, message, errors=None, code=None):
        """Check a complete error body."""
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.headers["Content-Type"], "application/json; charset=utf-8")
        body = {"success": False, "message": message, "data": {}}
        if code:
            body["code"] = code
        if errors:
            body["errors"] = errors
        self.assertEqual(response.json(), body)
