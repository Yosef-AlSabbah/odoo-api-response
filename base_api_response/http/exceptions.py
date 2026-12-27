"""Decide what the client learns about each exception.

Exceptions are never caught inside the controller. They reach Odoo first, which
rolls back the transaction or retries the request, and are described here only
when Odoo asks for the final error response.
"""

import contextlib
import logging
from typing import NamedTuple

import psycopg2
from werkzeug.exceptions import HTTPException

from odoo.exceptions import (
    AccessDenied,
    AccessError,
    ConcurrencyError,
    MissingError,
    RedirectWarning,
    UserError,
    ValidationError,
)
from odoo.http import request
from odoo.http.session import SessionExpiredException
from odoo.sql_db import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools.translate import LazyTranslate

from .responses import DEFAULT_ERROR_MESSAGE

_lt = LazyTranslate(__name__)

# The key Django REST Framework uses for errors that belong to no single field.
NON_FIELD_ERRORS = "non_field_errors"

# What Odoo raises when it gives up retrying.
CONCURRENCY_ERRORS = (*PG_CONCURRENCY_EXCEPTIONS_TO_RETRY, ConcurrencyError)

VALIDATION_FAILED = _lt("Validation failed")
ACCESS_DENIED = _lt("Access denied")

STATUS_MESSAGES = {
    400: _lt("Bad request"),
    401: _lt("Authentication required"),
    403: _lt("You do not have permission to perform this action"),
    404: _lt("Not found"),
    405: _lt("Method not allowed"),
    409: _lt("The request conflicts with the current state"),
    413: _lt("The request body is too large"),
    415: _lt("Unsupported media type"),
    429: _lt("Too many requests"),
    500: _lt("Internal server error"),
    503: _lt("Service temporarily unavailable, please try again"),
}

INTEGRITY_MESSAGES = (
    (psycopg2.errors.UniqueViolation, _lt("A record with the same values already exists.")),
    (psycopg2.errors.NotNullViolation, _lt("A required value is missing.")),
    (psycopg2.errors.ForeignKeyViolation, _lt("The record is linked to other records.")),
    (psycopg2.errors.RestrictViolation, _lt("The record is linked to other records.")),
)
DEFAULT_INTEGRITY_MESSAGE = _lt("The values are not allowed.")


class ApiError(Exception):
    """An error a controller raises on purpose, with a message for the client.

    Raising it stops the request and rolls back its database changes. Subclass
    it to name the errors of an API: ``status_code``, ``default_message`` and
    ``code`` are the defaults of the class.

    :param message: a text for people. It is sent to the client as it is.
    :type message: str or None
    :param errors: details, usually lists of texts by field name.
    :type errors: dict or list or None
    :param status_code: an HTTP status from 400 to 599.
    :type status_code: int or None
    :param headers: extra HTTP headers as ``(name, value)`` pairs.
    :type headers: list[tuple[str, str]] or None
    :param code: a short name of the error for programs, see
        :meth:`.responses.StandardResponse.error`.
    :type code: str or None
    :raise ValueError: if the status is not an error status.

    Example::

        class OutOfStock(ApiError):
            status_code = 409
            default_message = "This product is out of stock"
            code = "out_of_stock"

        raise OutOfStock(errors={"product_id": ["No units left."]})
    """

    status_code = 400
    default_message = DEFAULT_ERROR_MESSAGE
    code = None

    def __init__(self, message=None, errors=None, status_code=None, headers=None, code=None):
        self.message = message or self.default_message
        self.errors = errors
        if status_code is not None:
            self.status_code = status_code
        if not 400 <= self.status_code <= 599:
            raise ValueError(f"{self.status_code} is not an error status.")
        self.headers = headers
        if code is not None:
            self.code = code
        super().__init__(self.message)

    @property
    def loglevel(self):
        """Level at which Odoo logs the error, without a traceback."""
        return logging.WARNING if self.status_code >= 500 else logging.INFO


class ErrorDetails(NamedTuple):
    """What the client is told about an exception.

    The fields are the arguments of :meth:`.responses.StandardResponse.error`.
    """

    message: object
    errors: object = None
    status_code: int = 400
    headers: object = None
    code: str | None = None


def describe_exception(exc):
    """Choose the status, message and details for an exception.

    ==============================  ======  ===================================
    Exception                       Status  Message
    ==============================  ======  ===================================
    ``ApiError``                    its own its own
    ``SessionExpiredException``     401     generic
    ``AccessDenied``                401     its own, unless it is the default
    ``AccessError``                 403     generic
    ``MissingError``                404     generic
    ``ValidationError``             400     "Validation failed" and the text
                                            under ``non_field_errors``
    ``UserError``                   422     its own (a subclass can set another
                                            status in ``http_status``)
    ``RedirectWarning``             422     its own, without the action
    werkzeug ``HTTPException``      its own its own, unless it is the default
    database concurrency failure    503     generic
    write with a read-only API key  403     generic
    anything else                   500     generic
    ==============================  ======  ===================================

    The texts of ``AccessError`` and ``MissingError`` are replaced because Odoo
    puts model names, record ids and user names in them.

    :param Exception exc: the exception that ended the request.
    :rtype: ErrorDetails
    """
    match exc:
        case ApiError():
            return ErrorDetails(exc.message, exc.errors, exc.status_code, exc.headers, exc.code)
        case SessionExpiredException():
            return _generic(401)
        case AccessDenied():
            text = str(exc.args[0])
            return ErrorDetails(ACCESS_DENIED if text == str(AccessDenied()) else text, status_code=401)
        case AccessError():
            return _generic(403)
        case MissingError():
            return _generic(404)
        case ValidationError():
            return ErrorDetails(VALIDATION_FAILED, {NON_FIELD_ERRORS: [_validation_text(exc)]}, 400)
        case UserError():
            return ErrorDetails(str(exc.args[0]), status_code=getattr(exc, "http_status", 422))
        case RedirectWarning():
            return ErrorDetails(str(exc.args[0]), status_code=422)
        case HTTPException():
            return _describe_http_exception(exc)
        case _ if isinstance(exc, CONCURRENCY_ERRORS):
            return _generic(503)
        case psycopg2.errors.ReadOnlySqlTransaction() if request.bearer_readonly:
            # With other keys this is a fault of the server, such as a database that is in recovery.
            return _generic(403)
    return _generic(500)


def _generic(status_code, headers=None):
    """Return the details of an error that only says what its status says.

    :param int status_code: a key of ``STATUS_MESSAGES``.
    :param headers: extra headers or ``None``.
    :rtype: ErrorDetails
    """
    return ErrorDetails(STATUS_MESSAGES[status_code], status_code=status_code, headers=headers)


def _describe_http_exception(exc):
    """Describe a werkzeug exception, keeping headers such as ``Allow``.

    :param werkzeug.exceptions.HTTPException exc: an exception with an error
        status and no ready-made response.
    :rtype: ErrorDetails
    """
    headers = [(name, value) for name, value in exc.get_headers() if name.lower() != "content-type"]
    default = type(exc).description
    # Some werkzeug classes compute the description. Those texts are not written for API clients.
    is_custom = (default is None or isinstance(default, str)) and exc.description != default
    if is_custom and exc.code != 500:
        message = str(exc.description)
    else:
        message = STATUS_MESSAGES.get(exc.code, exc.name)
    return ErrorDetails(message, status_code=exc.code, headers=headers)


def _validation_text(exc):
    """Return the text of a validation error that is safe for the client.

    Odoo turns a violated database constraint into a ``ValidationError`` whose
    text names the model, the column and sometimes the conflicting value. Only
    the message declared on the constraint is kept from it.

    :param odoo.exceptions.ValidationError exc: the error.
    :rtype: str or odoo.tools.translate.LazyGettext
    """
    cause = exc.__cause__
    if not isinstance(cause, psycopg2.IntegrityError):
        return str(exc.args[0])
    if declared := _declared_constraint_message(cause.diag.constraint_name):
        return declared
    return next((text for cls, text in INTEGRITY_MESSAGES if isinstance(cause, cls)), DEFAULT_INTEGRITY_MESSAGE)


def _declared_constraint_message(constraint_name):
    """Look up the message a model declares for an SQL constraint.

    :param constraint_name: the name of the constraint in PostgreSQL.
    :type constraint_name: str or None
    :return: the translated message, or ``None`` if there is none.
    :rtype: str or None
    """
    if not constraint_name:
        return None
    # The error answer must not depend on the database still being reachable.
    with contextlib.suppress(psycopg2.Error):
        constraint = request.env["ir.model.constraint"].sudo().search([("name", "=", constraint_name)], limit=1)
        return constraint.message or None
    return None
