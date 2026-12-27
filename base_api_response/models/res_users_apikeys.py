"""Let users limit an API key to one scope, as Odoo 20 does.

Odoo 18 and 19 store and check the scope of a key, but every key created on the
screen has full access. The names here are those of Odoo 20, so that a module
declares its scopes in the same way on every version.
"""

from odoo import api, fields, models

from odoo.addons.base.models.res_users import check_identity

from ..http.authentication import GLOBAL_SCOPE

SCOPE_KEY = "base_api_response_scope"


class ResUsersApikeys(models.Model):
    """Create keys with the scope chosen on the screen."""

    _inherit = "res.users.apikeys"

    def _generate(self, scope, name, expiration_date):
        """Use the scope of the context when the caller names none.

        This can only narrow a key: without it the key would have full access.
        """
        return super()._generate(scope or self.env.context.get(SCOPE_KEY), name, expiration_date)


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
        """Pass the chosen scope on to the new key."""
        scope = None if self.scope == GLOBAL_SCOPE else self.scope
        return super(ResUsersApikeysDescription, self.with_context(**{SCOPE_KEY: scope})).make_key()
