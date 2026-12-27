"""Create a key on the screen, and show it once."""

from odoo import api, fields, models
from odoo.tools import SQL

from odoo.addons.base.models.res_users import check_identity

from ..models.ir_http import CALLER_KEY_AUTH

INTERNAL_MODELS = ("ir.", "api.response.")


class ApiResponseKeyCreate(models.TransientModel):
    """Ask for the owner of a new key."""

    _name = "api.response.key.create"
    _description = "Create an API Key for a Record"

    caller = fields.Reference(selection="_selection_caller", string="Record", required=True)
    name = fields.Char("Description", required=True)
    scope = fields.Char()
    expiration_date = fields.Datetime()

    @api.model
    def _selection_caller(self):
        """Return the models to choose from: those that store records of a business.

        The internal models of Odoo would only make the list long. Code can
        still give any record a key.

        :rtype: list[tuple[str, str]]
        """
        return [
            (name, description)
            for name, description in self.env["api.response.key"]._selection_caller()
            if name in self.env and self.env[name]._auto and not name.startswith(INTERNAL_MODELS)
        ]

    # Odoo asks for the password first, as for the API keys of users.
    @check_identity
    def make_key(self):
        """Create the key and show it.

        The key goes to the browser in the context, so that it is not written to
        the database.

        :return: the action that opens the window.
        :rtype: dict
        """
        self.ensure_one()
        key = self.env["api.response.key"]._generate(self.caller, self.name, self.scope, self.expiration_date)
        context = {"default_key": key}
        if self.env["ir.http"]._has_signed_routes(CALLER_KEY_AUTH):
            context["default_signing_secret"] = self.env["res.users.apikeys"]._signing_secret(key)
        self.unlink()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("API Key Ready"),
            "res_model": "api.response.key.show",
            "views": [(False, "form")],
            "target": "new",
            "context": context,
        }


class ApiResponseKeyShow(models.Model):
    """Show a new key. It has no table, so the key cannot be stored."""

    _name = "api.response.key.show"
    _description = "Show an API Key of a Record"
    _auto = False
    _table_sql = SQL("(0)")

    # The form needs it to read the default values.
    id = fields.Id()
    key = fields.Char(readonly=True)
    signing_secret = fields.Char(readonly=True)
