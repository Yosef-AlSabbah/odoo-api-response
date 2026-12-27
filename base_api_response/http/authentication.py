"""Authenticate requests with an API key: ``auth="api_key"``.

The keys are the API keys of Odoo. Odoo stores only their hash, lets users create
and delete them in their preferences, and checks their expiry date and scope.
"""

import re

from werkzeug.datastructures import WWWAuthenticate
from werkzeug.exceptions import Unauthorized

from odoo.exceptions import AccessDenied
from odoo.http import request
from odoo.tools.api_key import is_readonly_api_key
from odoo.tools.translate import LazyTranslate

from ..tools.translation import translate

_lt = LazyTranslate(__name__)

API_KEY_AUTH = "api_key"
"""Value of ``auth`` for routes that need an API key."""

API_KEY_HEADER = "X-API-Key"

DEFAULT_SCOPE = "rpc"
"""Scope of the keys that users create unless they choose another one."""

KEY_REQUIRED = _lt("An API key is required")
KEY_INVALID = _lt("The API key is not valid")
READONLY_KEY_HEADER = _lt("Send a read-only API key in the Authorization header")


def authenticate_api_key():
    """Run the current request as the owner of the API key it carries.

    Unlike ``auth="bearer"``, this never accepts the session of a browser in
    place of a key. That is why these routes need no CSRF token.

    :raise werkzeug.exceptions.Unauthorized: if there is no key, or if it is
        unknown, expired or made for another scope. The client cannot tell which. Also
        if a read-only key is not in the ``Authorization`` header.
    :raise odoo.exceptions.AccessDenied: if the request also has the session of
        another user.
    :raise RuntimeError: if the route was not declared with ``api_route``.
    """
    routing = request.standardized_routing
    if not routing:
        # The scope would be ignored. Odoo logs this and denies the access.
        raise RuntimeError('auth="api_key" is only for routes declared with api_route().')
    key = read_api_key(request.httprequest.headers)
    if not key:
        raise _unauthorized(KEY_REQUIRED)
    if is_readonly_api_key(key) and not request.bearer_readonly:
        # Odoo looks for such a key only in ``Authorization``. From another header it could write.
        raise _unauthorized(READONLY_KEY_HEADER)
    scope = routing.get("bearer_scope") or DEFAULT_SCOPE
    uid = request.env["res.users.apikeys"]._check_credentials(scope=scope, key=key)
    if not uid:
        raise _unauthorized(KEY_INVALID)
    if request.env.uid and request.env.uid != uid:
        raise AccessDenied()
    request.update_env(user=uid)
    request.session.can_save = False


def read_api_key(headers):
    """Return the key of the request. ``Authorization`` wins over ``X-API-Key``.

    :param headers: the headers of the request.
    :type headers: werkzeug.datastructures.EnvironHeaders
    :rtype: str or None
    """
    if match := re.fullmatch(r"bearer\s+(\S+)", headers.get("Authorization", ""), re.IGNORECASE):
        return match[1]
    return headers.get(API_KEY_HEADER)


def _unauthorized(message):
    """Return a 401 that names the expected scheme, as HTTP requires.

    :param odoo.tools.translate.LazyGettext message: the text for the client.
    :rtype: werkzeug.exceptions.Unauthorized
    """
    return Unauthorized(translate(message), www_authenticate=WWWAuthenticate("bearer"))
