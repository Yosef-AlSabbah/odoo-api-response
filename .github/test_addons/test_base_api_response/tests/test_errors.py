import logging

from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from ..controllers.main import SECRET
from .common import ApiCase

DISPATCHER_LOGGER = "odoo.addons.base_api_response.http.dispatcher"


@tagged("post_install", "-at_install")
class TestErrors(ApiCase):
    """The status and body of every kind of exception."""

    @mute_logger("odoo.http", DISPATCHER_LOGGER)
    def test_mapping(self):
        forbidden = "You do not have permission to perform this action"
        cases = {
            "api": (409, "Custom", {"field": ["Bad."]}),
            "api_subclass": (409, "Out of stock", None, "out_of_stock"),
            "api_code": (410, "Closed", None, "shop_closed"),
            "api_503": (503, "Maintenance"),
            "access_denied": (401, "Access denied"),
            "access_denied_text": (401, "Too many attempts"),
            "access_error": (403, forbidden),
            "missing": (404, "Not found"),
            "validation": (400, "Validation failed", {"non_field_errors": ["Bad value"]}),
            "user": (422, "Not now"),
            "user_custom": (418, "Teapot"),
            "redirect": (422, "Configure it first"),
            "not_found": (404, "Not found"),
            "conflict_text": (409, "Already open"),
            "too_many": (429, "Too many requests"),
            "http_500": (500, "Internal server error"),
            "unexpected": (500, "Internal server error"),
        }
        for name, expected in cases.items():
            with self.subTest(name):
                response = self.call("GET", f"/test_api/raise/{name}")
                self.assertError(response, *expected)
                self.assertNotIn(SECRET, response.text + str(response.headers))

    @mute_logger("odoo.http", "odoo.sql_db", DISPATCHER_LOGGER)
    def test_codes_for_every_error(self):
        """The setting adds codes. The last case leaves a transaction that cannot be read from."""
        self.env["ir.config_parameter"].sudo().set_str("base_api_response.error_codes", "True")
        cases = {
            "api_subclass": "out_of_stock",
            "api": "conflict",
            "access_denied": "not_authenticated",
            "access_error": "permission_denied",
            "missing": "not_found",
            "validation": "validation_error",
            "user": "unprocessable_content",
            "user_custom": "error",
            "too_many": "throttled",
            "unexpected": "server_error",
            "sql": "server_error",
        }
        for name, code in cases.items():
            with self.subTest(name):
                self.env.transaction.invalidate_ormcache()
                self.assertEqual(self.call("GET", f"/test_api/raise/{name}").json()["code"], code)
        self.assertEqual(self.call("DELETE", "/test_api/data").json()["code"], "method_not_allowed")
        self.assertEqual(self.call("GET", "/test_api/required").json()["code"], "validation_error")
        self.assertNotIn("code", self.call("GET", "/test_api/data").json())

    @mute_logger("odoo.http")
    def test_headers_are_kept(self):
        self.assertEqual(self.call("GET", "/test_api/raise/api").headers["Retry-After"], "7")
        self.assertEqual(self.call("GET", "/test_api/raise/too_many").headers["Retry-After"], "30")

    @mute_logger("odoo.http")
    def test_returned_exception(self):
        self.assertError(self.call("GET", "/test_api/return_exception"), 404, "Not found")

    def test_unexpected_error_is_logged(self):
        with (
            self.assertLogs("odoo.http", logging.ERROR) as http_log,
            self.assertLogs(DISPATCHER_LOGGER, logging.WARNING) as own_log,
        ):
            self.call("GET", "/test_api/raise/unexpected", headers={"X-Request-ID": "trace-9"})
        self.assertIn("Traceback", http_log.output[0])
        self.assertIn(SECRET, http_log.output[0])
        self.assertIn("trace-9", own_log.output[0])

    @mute_logger("odoo.http")
    def test_path_cannot_forge_log_lines(self):
        with self.assertLogs(DISPATCHER_LOGGER, logging.WARNING) as log:
            response = self.call("GET", "/test_api/raise/unknown%0Aforged%1B%5B31m")
        self.assertError(response, 500, "Internal server error")
        self.assertIn("forged", log.records[0].getMessage())
        self.assertTrue(log.records[0].getMessage().isprintable())

    def test_expected_error_is_not_logged_as_error(self):
        with self.assertLogs("odoo.http", logging.INFO) as log:
            self.call("GET", "/test_api/raise/api")
        self.assertEqual([record.levelname for record in log.records if record.name == "odoo.http"], ["INFO"])
        self.assertNotIn("Traceback", "".join(log.output))

    @mute_logger("odoo.http", DISPATCHER_LOGGER)
    def test_recordset_is_refused(self):
        response = self.call("GET", "/test_api/recordset")
        self.assertError(response, 500, "Internal server error")

    @mute_logger("odoo.http")
    def test_method_not_allowed(self):
        response = self.call("DELETE", "/test_api/data")
        self.assertError(response, 405, "Method not allowed")
        self.assertIn("GET", response.headers["Allow"])

    @mute_logger("odoo.http")
    def test_session_required(self):
        """An API client gets a status, not a redirect to the login page."""
        self.assertError(self.call("GET", "/test_api/user"), 401, "Authentication required")
        self.login()
        self.assertSuccess(self.call("GET", "/test_api/user"), "sr_user")

    @mute_logger("odoo.http", "odoo.addons.base.models.ir_http")
    def test_bearer(self):
        response = self.call("GET", "/test_api/bearer")
        self.assertEqual((response.status_code, response.json()["success"]), (401, False))
        self.assertEqual(response.headers["WWW-Authenticate"].lower().split()[0], "bearer")
        response = self.call("GET", "/test_api/bearer", headers={"Authorization": "Bearer wrong"})
        self.assertError(response, 401, "Invalid apikey")

        key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate("rpc", "test", None)
        headers = {"Authorization": f"Bearer {key}"}
        self.assertSuccess(self.call("GET", "/test_api/bearer", headers=headers), "sr_user")
        # No CSRF token is needed: another website cannot send this header.
        self.assertSuccess(self.call("POST", "/test_api/bearer", headers=headers), "sr_user")

    @mute_logger("odoo.http", "odoo.addons.base.models.ir_http")
    def test_bearer_scope(self):
        key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate("other", "test", None)
        response = self.call("GET", "/test_api/bearer", headers={"Authorization": f"Bearer {key}"})
        self.assertError(response, 401, "Invalid apikey")

    @mute_logger("odoo.http", "odoo.sql_db")
    def test_readonly_key(self):
        """The key can read, and a write is refused as a missing permission."""
        key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate("rpc", "test", None, readonly=True)
        headers = {"Authorization": f"Bearer {key}"}
        self.assertSuccess(self.call("GET", "/test_api/bearer", headers=headers), "sr_user")
        response = self.call("POST", "/test_api/bearer/tags", json={"name": "Dropped"}, headers=headers)
        self.assertError(response, 403, "You do not have permission to perform this action")
        self.assertFalse(self.env["test.api.response.tag"].search([("name", "=", "Dropped")]))

    @mute_logger("odoo.http", "odoo.addons.base.models.ir_access")
    def test_access_errors_do_not_leak(self):
        """Neither the model, the record nor the rule may show."""
        company = self.env["res.company"].create({"name": "Hidden company"})
        hidden = self.Item.create({"name": "Hidden item", "company_id": company.id, "secret": "x"})
        visible = self.Item.create({"name": "Visible item", "secret": "x"})
        forbidden = (403, "You do not have permission to perform this action")
        self.login()

        responses = [
            self.call("GET", f"/test_api/items/{hidden.id}"),
            self.call("GET", f"/test_api/items/{visible.id}?fields=name,secret"),
            self.call("GET", f"/test_api/item/{hidden.id}"),
            self.call("DELETE", f"/test_api/items/{hidden.id}", headers={"Content-Type": "application/json"}),
        ]
        for response in responses:
            self.assertError(response, *forbidden)
        new_test_user(self.env, "sr_portal", groups="base.group_portal", password="sr_portal_password")
        self.authenticate("sr_portal", "sr_portal_password")
        self.assertError(self.call("GET", "/test_api/items"), *forbidden)

    @mute_logger("odoo.http")
    def test_missing_record(self):
        item = self.Item.create({"name": "Gone"})
        item_id = item.id
        item.unlink()
        self.login()
        self.assertError(self.call("GET", f"/test_api/items/{item_id}"), 404, "Not found")
        self.assertError(self.call("GET", f"/test_api/item/{item_id}"), 404, "Not found")

    @mute_logger("odoo.http", "odoo.sql_db")
    def test_database_constraints(self):
        """The declared message is kept; names of tables and values are not."""
        self.Item.create({"name": "First", "code": "taken-code"})
        parent = self.Item.create({"name": "Parent"})
        self.Item.create({"name": "Child", "parent_id": parent.id})
        self.login()

        def check(response, text):
            self.assertError(response, 400, "Validation failed", {"non_field_errors": [text]})

        check(
            self.call("POST", "/test_api/items", json={"name": "Second", "code": "taken-code"}),
            "The code must be unique.",
        )
        check(self.call("POST", "/test_api/items", json={}), "A required value is missing.")
        check(
            self.call("DELETE", f"/test_api/items/{parent.id}", headers={"Content-Type": "application/json"}),
            "The record is linked to other records.",
        )
        check(
            self.call("POST", "/test_api/items", json={"name": "Cheap", "price": -1}),
            "The price cannot be negative.",
        )
