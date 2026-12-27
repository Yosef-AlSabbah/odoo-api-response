"""Shared helpers of the HTTP tests."""

from odoo.http.requestlib import Request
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
        return Request.csrf_token(_FakeRequest(self))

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


class _FakeRequest:
    """The two attributes ``Request.csrf_token`` needs."""

    def __init__(self, case):
        self.session = case.session
        self.env = case.env
