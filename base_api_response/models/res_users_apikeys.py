"""Give the API keys of Odoo a signing secret."""

from odoo import api, models
from odoo.tools import hmac


class ResUsersApikeys(models.Model):
    """Compute the secret that belongs to a key."""

    _inherit = "res.users.apikeys"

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
