"""Show the signing secret of a new API key."""

from odoo import fields, models

from odoo.addons.base.models.res_users import check_identity


class ResUsersApikeysDescription(models.TransientModel):
    """Compute the signing secret when the key is created."""

    _inherit = "res.users.apikeys.description"

    # Odoo repeats the call after the password was confirmed, and only accepts a method with this decorator.
    @check_identity
    def make_key(self):
        """Pass the signing secret on to the screen that shows the key."""
        action = super().make_key()
        key = action.get("context", {}).get("default_key")
        if key and self.env["ir.http"]._has_signed_routes():
            action["context"]["default_signing_secret"] = self.env["res.users.apikeys"]._signing_secret(key)
        return action


class ResUsersApikeysShow(models.AbstractModel):
    """Show the signing secret next to the new key."""

    _inherit = "res.users.apikeys.show"

    signing_secret = fields.Char(readonly=True)
