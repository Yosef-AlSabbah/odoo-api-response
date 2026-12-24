"""Build HTTP responses in the standard format."""

from odoo.http import Response
from odoo.tools.translate import LazyTranslate

from .serialization import dumps
from .translation import translate

_lt = LazyTranslate(__name__)

DEFAULT_SUCCESS_MESSAGE = _lt("Operation successful")
DEFAULT_ERROR_MESSAGE = _lt("An error occurred")

# These statuses forbid a response body, so they cannot carry the format.
BODYLESS_STATUS_CODES = (204, 205)


class StandardResponse:
    """Build success, error and paginated responses.

    The names and arguments follow ``StandardResponse`` of the Python package
    ``drf-standardized-responses``.
    """

    @staticmethod
    def success(data=None, message=None, meta=None, status_code=200, headers=None):
        """Build a success response.

        :param data: the payload. ``None`` becomes ``{}``.
        :param message: a text for people. Defaults to a translated
            "Operation successful".
        :type message: str or None
        :param meta: extra information, left out of the body when empty.
        :type meta: dict or None
        :param int status_code: an HTTP status from 200 to 299, except 204 and
            205, which forbid a body.
        :param headers: extra HTTP headers as ``(name, value)`` pairs.
        :type headers: list[tuple[str, str]] or None
        :rtype: odoo.http.Response
        :raise ValueError: if ``status_code`` is out of range.
        :raise TypeError: if ``data`` holds a value that has no predictable JSON
            form, such as a recordset.

        Example::

            return StandardResponse.success({"id": 7}, message="Created", status_code=201)
        """
        if not 200 <= status_code <= 299 or status_code in BODYLESS_STATUS_CODES:
            raise ValueError(f"{status_code} is not a success status that allows a body.")
        body = {
            "success": True,
            "message": translate(message or DEFAULT_SUCCESS_MESSAGE),
            "data": {} if data is None else data,
        }
        if meta:
            body["meta"] = meta
        return _json_response(body, status_code, headers)

    @staticmethod
    def error(message=None, errors=None, status_code=400, headers=None):
        """Build an error response.

        Returning it from an :func:`~.routing.api_route` rolls back what the
        request changed in the database, exactly as raising
        :class:`~.exceptions.ApiError` does.

        :param message: a text for people. Defaults to a translated
            "An error occurred".
        :type message: str or None
        :param errors: details, usually lists of texts by field name. Left out
            of the body when empty.
        :type errors: dict or list or None
        :param int status_code: an HTTP status from 400 to 599.
        :param headers: extra HTTP headers as ``(name, value)`` pairs.
        :type headers: list[tuple[str, str]] or None
        :rtype: odoo.http.Response
        :raise ValueError: if ``status_code`` is out of range.

        Example::

            return StandardResponse.error("Validation failed", {"email": ["Already in use."]})
        """
        if not 400 <= status_code <= 599:
            raise ValueError(f"{status_code} is not an error status.")
        body = {
            "success": False,
            "message": translate(message or DEFAULT_ERROR_MESSAGE),
            "data": {},
        }
        if errors:
            body["errors"] = errors
        return _json_response(body, status_code, headers)

    @staticmethod
    def paginated(data, page, message=None, meta=None):
        """Build a success response for one page of a list.

        Use :func:`~.pagination.paginate` for records. This method is for lists
        that come from somewhere else.

        :param list data: the items of this page only.
        :param page: the page, from :func:`~.pagination.resolve_page`.
        :type page: odoo.addons.standardized_responses.pagination.Page
        :param message: see :meth:`success`.
        :param meta: extra information, placed next to ``pagination``.
        :type meta: dict or None
        :rtype: odoo.http.Response

        Example::

            page = resolve_page(len(rows))
            return StandardResponse.paginated(rows[page.offset : page.offset + page.size], page)
        """
        return StandardResponse.success(data, message, {**(meta or {}), "pagination": page.to_meta()})


def _json_response(body, status_code, headers):
    """Encode ``body`` and wrap it in an Odoo response.

    :param dict body: the complete body.
    :param int status_code: the HTTP status.
    :param headers: extra headers or ``None``.
    :rtype: odoo.http.Response
    """
    return Response(
        dumps(body),
        status=status_code,
        headers=list(headers or []),
        content_type="application/json; charset=utf-8",
    )
