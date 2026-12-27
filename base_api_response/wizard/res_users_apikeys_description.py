"""Ask for the scope of a new API key, and show its signing secret.

Odoo 18 and 19 store and check the scope of a key, but every key created on the
screen has full access. The names here are those of Odoo 20, so that a module
declares its scopes in the same way on every version.
"""

from odoo import api, fields, models

from odoo.addons.base.models.res_users import check_identity

from ..http.authentication import GLOBAL_SCOPE
from ..models.res_users_apikeys import SCOPE_KEY


class ResUsersApikeysDescription(models.TransientModel):
    """Ask for the scope of a new key.

    A module adds its own scopes with ``selection_add``.
    """

    _inherit = "res.users.apikeys.description"

    scope = fields.Selection(
        [(GLOBAL_SCOPE, "Full access")],
        help="A key with a scope works only on the routes that ask for that scope, and nowhere else.",
        required=True,
        default=GLOBAL_SCOPE,
    )
    available_scopes_count = fields.Integer(compute="_compute_available_scopes_count")

    @api.depends("scope")
    def _compute_available_scopes_count(self):
        """Count the scopes, to hide the choice when there is only one."""
        self.available_scopes_count = len(self._fields["scope"].get_values(self.env))

    # Odoo repeats the call after the password was confirmed, and only accepts a method with this decorator.
    @check_identity
    def make_key(self):
        """Pass the chosen scope on to the new key, and show its signing secret."""
        scope = None if self.scope == GLOBAL_SCOPE else self.scope
        action = super(ResUsersApikeysDescription, self.with_context(**{SCOPE_KEY: scope})).make_key()
        key = action.get("context", {}).get("default_key")
        if key and self.env["ir.http"]._has_signed_routes():
            action["context"]["default_signing_secret"] = self.env["res.users.apikeys"]._signing_secret(key)
        return action


class ResUsersApikeysShow(models.AbstractModel):
    """Show the signing secret next to the new key."""

    _inherit = "res.users.apikeys.show"

    signing_secret = fields.Char(readonly=True)
