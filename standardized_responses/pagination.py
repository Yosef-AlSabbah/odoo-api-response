"""Page through records or lists with a bounded page size.

The query parameters and the ``pagination`` block follow
``drf-standardized-responses``: ``?page=2&page_size=20``, and ``?page=last``.
"""

import logging
import math
import re
from typing import NamedTuple
from urllib.parse import urlencode

from odoo.http import request
from odoo.tools.translate import LazyTranslate

from .exceptions import VALIDATION_FAILED, ApiError
from .responses import StandardResponse
from .serialization import serialize
from .translation import translate

_lt = LazyTranslate(__name__)
_logger = logging.getLogger(__name__)

PAGE_PARAM = "page"
PAGE_SIZE_PARAM = "page_size"

DEFAULT_PAGE_SIZE = 10
DEFAULT_MAX_PAGE_SIZE = 100

# System parameters an administrator can create to change the defaults above.
PAGE_SIZE_SETTING = "standardized_responses.default_page_size"
MAX_PAGE_SIZE_SETTING = "standardized_responses.max_page_size"

INVALID_PAGE = _lt("Invalid page")
INVALID_PAGE_SIZE = _lt("Enter a whole number greater than zero.")


class Page(NamedTuple):
    """One page of a list, already checked against the number of items."""

    number: int
    """Page number, starting at 1."""
    size: int
    """Largest number of items on a page."""
    count: int
    """Number of items on all pages together."""

    @property
    def offset(self):
        """Number of items on the pages before this one."""
        return (self.number - 1) * self.size

    @property
    def total_pages(self):
        """Number of pages. An empty list has one empty page."""
        return max(1, math.ceil(self.count / self.size))

    def to_meta(self):
        """Return the ``pagination`` block of the format.

        :rtype: dict
        """
        return {
            "count": self.count,
            "next": self._link(self.number + 1) if self.number < self.total_pages else None,
            "previous": self._link(self.number - 1) if self.number > 1 else None,
            "total_pages": self.total_pages,
            "current_page": self.number,
            "page_size": self.size,
        }

    @staticmethod
    def _link(number):
        """Return the current URL, pointing to another page.

        :param int number: the page to link to. The first page is linked without
            the parameter.
        :rtype: str
        """
        query = [(key, value) for key, value in request.httprequest.args.items(multi=True) if key != PAGE_PARAM]
        if number > 1:
            query.append((PAGE_PARAM, number))
        base_url = request.httprequest.base_url
        return f"{base_url}?{urlencode(query)}" if query else base_url


def resolve_page(count, page_size=None, max_page_size=None):
    """Read the requested page from the query string and check it.

    A page size above the limit is lowered to the limit, not refused.

    :param int count: number of items on all pages together.
    :param page_size: size to use when the client asks for none. Defaults to the
        system parameter ``standardized_responses.default_page_size``, or 10.
    :type page_size: int or None
    :param max_page_size: largest size a client can ask for. Defaults to the
        system parameter ``standardized_responses.max_page_size``, or 100.
    :type max_page_size: int or None
    :rtype: Page
    :raise ApiError: 400 if ``page_size`` is not a positive whole number, 404 if
        the page does not exist.

    Example::

        page = resolve_page(len(rows), max_page_size=50)
        rows[page.offset : page.offset + page.size]
    """
    size = _requested_page_size(page_size, max_page_size)
    page = Page(1, size, count)
    requested = request.httprequest.args.get(PAGE_PARAM, "1")
    number = page.total_pages if requested == "last" else _positive_int(requested)
    if number is None or number > page.total_pages:
        raise ApiError(INVALID_PAGE, status_code=404)
    return page._replace(number=number)


def paginate(
    records,
    domain,
    fields,
    *,
    order=None,
    page_size=None,
    max_page_size=None,
    message=None,
    meta=None,
):
    """Search records and return the requested page as a standard response.

    The search runs with the rights and companies of the environment of
    ``records``, so records the user may not see are neither listed nor counted.

    :param records: the model to search, for example ``request.env["res.partner"]``.
    :type records: odoo.models.BaseModel
    :param domain: the search domain. Build it in the controller: never pass on
        a domain sent by the client.
    :type domain: list or odoo.fields.Domain
    :param fields: what to expose of each record, as in
        :func:`~.serialization.serialize`. Can also be a function that receives
        the records of the page and returns a list.
    :type fields: list or Callable[[odoo.models.BaseModel], list]
    :param order: the sort order, by default the one of the model. The id is
        added at the end so that pages never overlap.
    :type order: str or None
    :param page_size: see :func:`resolve_page`.
    :param max_page_size: see :func:`resolve_page`.
    :param message: see :meth:`.responses.StandardResponse.success`.
    :param meta: extra information, placed next to ``pagination``.
    :rtype: odoo.http.Response
    :raise ApiError: see :func:`resolve_page`.
    :raise odoo.exceptions.AccessError: if the user may not read the model or a
        field.

    Example::

        return paginate(request.env["res.partner"], [("is_company", "=", True)], ["id", "name"])
    """
    page = resolve_page(records.search_count(domain), page_size, max_page_size)
    found = records.search(domain, offset=page.offset, limit=page.size, order=_stable_order(records, order))
    data = fields(found) if callable(fields) else serialize(found, fields)
    return StandardResponse.paginated(data, page, message, meta)


def _stable_order(records, order):
    """Add the id to a sort order that does not have it.

    :param records: the model that is searched.
    :param order: the requested order or ``None`` for the one of the model.
    :type order: str or None
    :rtype: str
    """
    order = order or records._order
    terms = [term.split()[0] for term in order.split(",") if term.strip()]
    return order if "id" in terms else f"{order}, id"


def _requested_page_size(page_size, max_page_size):
    """Work out the page size from the route, the settings and the client.

    :param page_size: size set by the route or ``None``.
    :param max_page_size: limit set by the route or ``None``.
    :rtype: int
    :raise ApiError: 400 if the client sent something else than a positive whole
        number.
    """
    limit = max_page_size or _setting(MAX_PAGE_SIZE_SETTING, DEFAULT_MAX_PAGE_SIZE)
    requested = request.httprequest.args.get(PAGE_SIZE_PARAM)
    if requested is None:
        size = page_size or _setting(PAGE_SIZE_SETTING, DEFAULT_PAGE_SIZE)
    else:
        size = _positive_int(requested)
        if size is None:
            raise ApiError(VALIDATION_FAILED, errors={PAGE_SIZE_PARAM: [translate(INVALID_PAGE_SIZE)]})
    return min(size, limit)


def _setting(key, default):
    """Read a positive whole number from the system parameters.

    :param str key: the name of the system parameter.
    :param int default: the value to use when it is missing or not valid, so
        that a typing mistake in the settings does not take the API down.
    :rtype: int
    """
    if request.env is None:
        return default
    raw = request.env["ir.config_parameter"].sudo().get_param(key)
    if not raw:
        return default
    value = _positive_int(raw.strip())
    if value is None:
        _logger.warning("Ignoring the system parameter %s: %r is not a positive whole number.", key, raw)
        return default
    return value


def _positive_int(text):
    """Parse a positive whole number written in plain digits.

    ``int()`` alone would also accept signs, spaces, underscores and digits of
    other scripts, and it is slow on very long texts.

    :param str text: the text to parse.
    :return: the number, or ``None`` if the text is anything else.
    :rtype: int or None
    """
    return int(text) if re.fullmatch(r"0*[1-9][0-9]{0,17}", text) else None
