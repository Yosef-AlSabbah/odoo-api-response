from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestContacts(HttpCase):
    """The example of the README, with the answers the README shows."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = "base.group_user,base.group_partner_manager"
        user = new_test_user(cls.env, "sr_example", groups=groups)
        cls.key = cls.env["res.users.apikeys"].with_user(user).sudo()._generate("rpc", "test", None)
        cls.contact = cls.env["res.partner"].create(
            {"name": "Azure Interior", "email": "azure@example.com", "country_id": cls.env.ref("base.us").id}
        )

    def call(self, method, url, **options):
        """Send a request with the API key."""
        headers = {"Authorization": f"Bearer {self.key}"}
        return self.opener.request(method, self.base_url() + url, headers=headers, timeout=30, **options)

    def test_list(self):
        response = self.call("GET", "/api/contacts?page_size=2")
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(body["data"]), 2)
        self.assertEqual(body["meta"]["pagination"]["page_size"], 2)

    def test_get(self):
        response = self.call("GET", f"/api/contacts/{self.contact.id}")
        self.assertEqual(
            response.json(),
            {
                "success": True,
                "message": "Operation successful",
                "data": {
                    "id": self.contact.id,
                    "name": "Azure Interior",
                    "email": "azure@example.com",
                    "country_id": {"code": "US", "name": "United States"},
                },
            },
        )

    @mute_logger("odoo.http")
    def test_get_missing_or_hidden(self):
        """A hidden contact cannot be told apart from one that does not exist."""
        company = self.env["res.company"].create({"name": "Other"})
        hidden = self.env["res.partner"].create({"name": "Hidden", "company_id": company.id})
        for contact_id in (hidden.id, 999999999):
            response = self.call("GET", f"/api/contacts/{contact_id}")
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json(), {"success": False, "message": "Contact not found", "data": {}})

    def test_create(self):
        response = self.call("POST", "/api/contacts", json={"name": "New", "email": "new@example.com"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["message"], "Contact created")
        self.assertEqual(self.env["res.partner"].search_count([("email", "=", "new@example.com")]), 1)

    @mute_logger("odoo.http")
    def test_create_invalid(self):
        response = self.call("POST", "/api/contacts", json={"name": "New", "email": "nope"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "success": False,
                "message": "Validation failed",
                "data": {},
                "errors": {"email": ["Enter a valid e-mail address."]},
            },
        )
        response = self.call("POST", "/api/contacts", json={})
        self.assertEqual(response.json()["errors"], {"name": ["This field is required."]})
