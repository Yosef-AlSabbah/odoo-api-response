"""Give the API keys of Odoo a scope from the screen, and a signing secret."""

from odoo import api, models
from odoo.tools import hmac

SCOPE_KEY = "base_api_response_scope"


class ResUsersApikeys(models.Model):
    """Create keys with the scope chosen on the screen."""

    _inherit = "res.users.apikeys"

    def _generate(self, scope, name, expiration_date):
        """Use the scope of the context when the caller names none.

        This can only narrow a key: without it the key would have full access.
        """
        return super()._generate(scope or self.env.context.get(SCOPE_KEY), name, expiration_date)

    @api.model
    def _signing_secret(self, key):
        """Return the secret that signs requests made with an API key.

        It is computed from the key and the secret of the database, so nothing
        is stored, and it is useless once the key is deleted. Who only finds the
        key cannot compute it. Do not call this for a key that was not checked.

        :param str key: the API key.
        :rtype: str
        """
        return hmac(self.env(su=True), "base_api_response.signing", key)
