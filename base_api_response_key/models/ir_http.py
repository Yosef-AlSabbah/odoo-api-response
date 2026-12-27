"""Authenticate requests with the key of a record: ``auth="caller_key"``."""

from odoo import api, models
from odoo.http import request

from odoo.addons.base_api_response import set_caller
from odoo.addons.base_api_response.http.authentication import (
    KEY_INVALID,
    KEY_REQUIRED,
    read_api_key,
    unauthorized,
)

CALLER_KEY_AUTH = "caller_key"
"""Value of ``auth`` for routes that need the key of a record."""


class IrHttp(models.AbstractModel):
    """Add ``auth="caller_key"``."""

    _inherit = "ir.http"

    @classmethod
    def _auth_method_caller_key(cls, routing):
        """Make the owner of the key the caller of the request.

        The code runs as the public user, also in a browser where somebody is
        logged in: the key counts, not the session.

        :param dict routing: the options of the route.
        :raise werkzeug.exceptions.Unauthorized: if there is no key, or if it is
            not valid. The client cannot tell why.
        :raise RuntimeError: if the route was not declared with ``api_route``.
        """
        if not request.standardized_routing:
            # The scope would be ignored. Odoo logs this and denies the access.
            raise RuntimeError('auth="caller_key" is only for routes declared with api_route().')
        key = read_api_key(request.httprequest.headers)
        if not key:
            raise unauthorized(KEY_REQUIRED)
        stored = request.env["api.response.key"]._check_key(key, routing.get("bearer_scope"))
        if not stored:
            raise unauthorized(KEY_INVALID)
        stored._note_use()
        request.env = api.Environment(request.env.cr, None, request.session.context)
        cls._auth_method_public(routing)
        request.session.can_save = False
        set_caller(stored._get_record(), from_header=True)

    @classmethod
    def _get_signing_secret(cls, routing):
        """Let ``signed=True`` work with these keys too."""
        if routing["auth"] == CALLER_KEY_AUTH:
            return request.env["res.users.apikeys"]._signing_secret(read_api_key(request.httprequest.headers))
        return super()._get_signing_secret(routing)
