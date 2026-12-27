"""One consistent JSON format for custom HTTP API routes.

The names below are the public API. Import them from the package itself::

    from odoo.addons.base_api_response import StandardResponse, api_route

Everything else in this addon is internal and may change between releases.
"""

from . import models, wizard
from .http.caller import get_caller, set_caller
from .http.dispatcher import ROUTE_TYPE
from .http.exceptions import ApiError
from .http.pagination import Page, paginate, resolve_page
from .http.responses import StandardResponse
from .http.routing import api_route
from .tools.serialization import serialize
from .tools.signing import sign_request

__all__ = [
    "ROUTE_TYPE",
    "ApiError",
    "Page",
    "StandardResponse",
    "api_route",
    "get_caller",
    "paginate",
    "resolve_page",
    "serialize",
    "set_caller",
    "sign_request",
]
