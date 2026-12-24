"""One consistent JSON format for custom HTTP API routes.

The names below are the public API. Import them from the package itself::

    from odoo.addons.standardized_responses import StandardResponse, api_route

Everything else in this addon is internal and may change between releases.
"""

from . import models
from .dispatcher import ROUTE_TYPE
from .exceptions import ApiError
from .pagination import Page, paginate, resolve_page
from .responses import StandardResponse
from .routing import api_route
from .serialization import serialize

__all__ = [
    "ROUTE_TYPE",
    "ApiError",
    "Page",
    "StandardResponse",
    "api_route",
    "paginate",
    "resolve_page",
    "serialize",
]
