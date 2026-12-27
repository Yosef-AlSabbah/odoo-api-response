from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ApiCase


@tagged("post_install", "-at_install")
class TestPagination(ApiCase):
    """Pages of records and of lists."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Item.search([]).unlink()
        cls.items = cls.Item.create([{"name": f"Item {number:02}"} for number in range(25)])

    def setUp(self):
        super().setUp()
        self.login()

    def pagination(self, response):
        """Return the pagination block of a successful response."""
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["meta"]["pagination"]

    def test_first_page(self):
        response = self.call("GET", "/test_api/items")
        self.assertEqual(
            response.json(),
            {
                "success": True,
                "message": "Operation successful",
                "data": [{"id": item.id, "name": item.name} for item in self.items[:10]],
                "meta": {
                    "pagination": {
                        "count": 25,
                        "next": f"{self.base_url()}/test_api/items?page=2",
                        "previous": None,
                        "total_pages": 3,
                        "current_page": 1,
                        "page_size": 10,
                    }
                },
            },
        )

    def test_parameters_are_not_reported_as_ignored(self):
        with self.assertNoLogs("odoo.http", "WARNING"):
            self.call("GET", "/test_api/items?page=1&page_size=5")
        response = self.call("GET", "/test_api/echo/1?page=1")
        self.assertSuccess(response, {"number": 1, "page": "1"})

    @mute_logger("odoo.http")
    def test_links(self):
        """The links keep the other parameters, encoded, and lead to every record once."""
        url, names = "/test_api/items?page_size=10&q=a%26b&q=%D8%B9", []
        while url:
            body = self.call("GET", url).json()
            names += [row["name"] for row in body["data"]]
            link = body["meta"]["pagination"]["next"]
            if link:
                self.assertIn("q=a%26b&q=%D8%B9", link)
            url = link and link.removeprefix(self.base_url())
        self.assertEqual(names, self.items.mapped("name"))
        last = self.pagination(self.call("GET", "/test_api/items?page=last"))
        self.assertEqual((last["current_page"], last["next"]), (3, None))
        self.assertTrue(last["previous"].endswith("?page=2"))
        second = self.pagination(self.call("GET", "/test_api/items?page=2"))
        self.assertEqual(second["previous"], f"{self.base_url()}/test_api/items")

    def test_order_is_stable(self):
        """All the items have the same sequence, so the id decides."""
        ids = [
            row["id"] for page in (1, 2, 3) for row in self.call("GET", f"/test_api/items?page={page}").json()["data"]
        ]
        self.assertEqual(ids, self.items.ids)

    def test_route_options(self):
        response = self.call("GET", "/test_api/items/limited")
        self.assertEqual(response.json()["message"], "Items")
        self.assertEqual(response.json()["data"], ["Item 24", "Item 23"])
        self.assertIs(response.json()["meta"]["extra"], True)
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items/limited?page_size=50"))["page_size"], 3)

    def test_page_size_limit(self):
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items?page_size=5"))["page_size"], 5)
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items?page_size=9999"))["page_size"], 100)

    def test_settings(self):
        parameters = self.env["ir.config_parameter"].sudo()
        parameters.set_param("base_api_response.default_page_size", "4")
        parameters.set_param("base_api_response.max_page_size", "6")
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items"))["page_size"], 4)
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items?page_size=50"))["page_size"], 6)

    def test_invalid_settings_are_ignored(self):
        parameters = self.env["ir.config_parameter"].sudo()
        parameters.set_param("base_api_response.default_page_size", "many")
        with self.assertLogs("odoo.addons.base_api_response.tools.settings", "WARNING"):
            pagination = self.pagination(self.call("GET", "/test_api/items"))
        self.assertEqual(pagination["page_size"], 10)

    @mute_logger("odoo.http")
    def test_invalid_page_size(self):
        errors = {"page_size": ["Enter a whole number greater than zero."]}
        for value in ("0", "-1", "ten", "", "1_0", "%D9%A5", "9" * 5000):
            with self.subTest(value[:10]):
                response = self.call("GET", f"/test_api/items?page_size={value}")
                self.assertError(response, 400, "Validation failed", errors)

    @mute_logger("odoo.http")
    def test_invalid_page(self):
        for value in ("0", "-1", "two", "", "4", "9" * 18, "9" * 5000):
            with self.subTest(value[:10]):
                self.assertError(self.call("GET", f"/test_api/items?page={value}"), 404, "Invalid page")

    def test_empty_list(self):
        self.items.unlink()
        response = self.call("GET", "/test_api/items")
        self.assertEqual(response.json()["data"], [])
        self.assertEqual(
            self.pagination(response),
            {"count": 0, "next": None, "previous": None, "total_pages": 1, "current_page": 1, "page_size": 10},
        )

    def test_list_without_records(self):
        response = self.call("GET", "/test_api/numbers?page=3")
        self.assertEqual(response.json()["data"], [20, 21, 22, 23, 24])
        self.assertEqual(self.pagination(response)["count"], 25)

    def test_companies(self):
        """Records of a company the user does not belong to are not even counted."""
        other = self.env["res.company"].create({"name": "Other"})
        self.items[:5].company_id = other
        self.items[5:10].company_id = self.user.company_id
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items"))["count"], 20)
        self.user.company_ids += other
        self.assertEqual(self.pagination(self.call("GET", "/test_api/items"))["count"], 25)
