"""Add a scope of its own to the screen that creates API keys."""

from odoo import fields, models


class ResUsersApikeysDescription(models.TransientModel):
    """Offer the scope of the test routes, as a module with its own API does."""

    _inherit = "res.users.apikeys.description"

    scope = fields.Selection(selection_add=[("test_api", "Test API")], ondelete={"test_api": "cascade"})
