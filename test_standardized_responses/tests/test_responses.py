from odoo.tests import TransactionCase, tagged

from odoo.addons.standardized_responses import ApiError, StandardResponse, api_route


@tagged("post_install", "-at_install")
class TestStandardResponse(TransactionCase):
    """The helpers, used outside a request."""

    def test_success(self):
        response = StandardResponse.success([1], "Done", {"a": 1}, 202, [("X-Test", "yes")])
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.headers["X-Test"], "yes")
        self.assertEqual(response.json, {"success": True, "message": "Done", "data": [1], "meta": {"a": 1}})

    def test_success_defaults(self):
        body = {"success": True, "message": "Operation successful", "data": {}}
        self.assertEqual(StandardResponse.success().json, body)
        self.assertEqual(StandardResponse.success(meta={}).json, body)

    def test_empty_values_are_kept(self):
        for data in ([], "", 0, False):
            self.assertEqual(StandardResponse.success(data).json["data"], data)

    def test_error(self):
        response = StandardResponse.error("No", {"name": ["Bad."]}, 409)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json, {"success": False, "message": "No", "data": {}, "errors": {"name": ["Bad."]}})

    def test_error_defaults(self):
        response = StandardResponse.error()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json, {"success": False, "message": "An error occurred", "data": {}})

    def test_status_must_match(self):
        for status in (199, 204, 205, 302, 400):
            with self.assertRaises(ValueError):
                StandardResponse.success(status_code=status)
        for status in (200, 302, 600):
            with self.assertRaises(ValueError):
                StandardResponse.error(status_code=status)
            with self.assertRaises(ValueError):
                ApiError(status_code=status)

    def test_type_cannot_be_overridden(self):
        with self.assertRaises(TypeError):
            api_route("/x", type="http")
