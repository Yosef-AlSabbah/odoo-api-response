from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ApiCase

DEFAULTS = {
    "api_response_page_size": 10,
    "api_response_max_page_size": 100,
    "api_response_error_codes": False,
    "api_response_signature_max_age": 300,
    "api_response_idempotency_required": False,
    "api_response_idempotency_hours": 24,
}


@tagged("post_install", "-at_install")
class TestSettings(ApiCase):
    """The section API of the settings."""

    def values(self):
        """Return what the screen shows when it is opened."""
        return {name: self.env["res.config.settings"].create({})[name] for name in DEFAULTS}

    def save(self, **values):
        """Change options and save the screen."""
        self.env["res.config.settings"].create(values).execute()

    def test_defaults(self):
        self.assertEqual(self.values(), DEFAULTS)
        self.save()
        self.assertEqual(self.values(), DEFAULTS)

    def test_saved(self):
        changed = {name: not value if isinstance(value, bool) else value + 1 for name, value in DEFAULTS.items()}
        self.save(**changed)
        self.assertEqual(self.values(), changed)
        self.save(**DEFAULTS)
        self.assertEqual(self.values(), DEFAULTS)

    @mute_logger("odoo.http")
    def test_routes_follow_the_settings(self):
        self.login()
        self.assertEqual(self.call("POST", "/test_api/once/data", json={}).status_code, 200)
        self.save(
            api_response_page_size=3,
            api_response_max_page_size=5,
            api_response_error_codes=True,
            api_response_idempotency_required=True,
        )
        self.assertEqual(len(self.call("GET", "/test_api/numbers").json()["data"]), 3)
        self.assertEqual(len(self.call("GET", "/test_api/numbers?page_size=50").json()["data"]), 5)
        self.assertError(self.call("GET", "/test_api/raise/not_found"), 404, "Not found", code="not_found")
        self.assertEqual(self.call("POST", "/test_api/once/data", json={}).status_code, 400)

    def test_numbers_must_be_positive(self):
        for name, value in DEFAULTS.items():
            if not isinstance(value, bool):
                for wrong in (0, -1):
                    with self.subTest(name, value=wrong), self.assertRaises(ValidationError):
                        self.save(**{name: wrong})

    @mute_logger("odoo.addons.base.models.res_config", "odoo.addons.base_api_response.tools.settings")
    @mute_logger("odoo.addons.base.models.ir_config_parameter")
    def test_wrong_parameter(self):
        """It is ignored, and does not keep people from saving other settings."""
        for text, shown in {"many": 10, "-5": 10, "0": 10, "9" * 18: 2**31 - 1}.items():
            with self.subTest(text):
                self.env["ir.config_parameter"].sudo().set_param("base_api_response.default_page_size", text)
                self.assertEqual(self.values()["api_response_page_size"], shown)
                self.save(api_response_error_codes=True)

    def test_arabic(self):
        """Every text of the section is translated."""
        self.env["res.lang"]._activate_lang("ar_001")
        self.env["ir.module.module"].search([("name", "=", "base_api_response")])._update_translations(["ar_001"])
        view = self.env.ref("base_api_response.res_config_settings_view_form")
        terms = view.get_field_translations("arch_db", ["ar_001"])[0]
        self.assertTrue(terms)
        self.assertFalse([term["source"] for term in terms if term["value"] in ("", term["source"])])
