"""Serve the routes that opted in to the standard format.

Odoo picks a dispatcher by the ``type`` of the matched route. Adding a type, as
opposed to changing the existing ones, leaves every other route untouched.
"""

import contextlib
import inspect
import json
import logging
import re
import uuid

import psycopg2
import werkzeug.exceptions
from werkzeug.exceptions import HTTPException, MethodNotAllowed

from odoo.http import Response
from odoo.http.dispatcher import Dispatcher
from odoo.http.router import root
from odoo.tools.translate import LazyTranslate

from ..tools.translation import translate
from .authentication import API_KEY_AUTH, API_KEY_HEADER
from .caller import check_caller, is_identified_by_header
from .exceptions import VALIDATION_FAILED, ApiError, describe_exception
from .idempotency import IDEMPOTENCY_KEY_HEADER, OFF, dump_response, find_or_register, load_response
from .pagination import PAGE_PARAM, PAGE_SIZE_PARAM
from .responses import StandardResponse
from .signature import check_signature

_lt = LazyTranslate(__name__)
_logger = logging.getLogger(__name__)

ROUTE_TYPE = "standardized"
"""Value of ``type`` in :func:`odoo.http.route` for routes that opt in."""

REQUEST_ID_HEADER = "X-Request-ID"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")

INVALID_JSON = _lt("The request body is not valid JSON")
INVALID_CSRF = _lt("The CSRF token is missing or not valid")
REQUIRED = _lt("This field is required.")


class StandardizedDispatcher(Dispatcher):
    """Dispatch requests to routes of type ``standardized``.

    :param odoo.http.Request request: the current request.
    """

    routing_type = ROUTE_TYPE

    def __init__(self, request):
        super().__init__(request)
        self.request_id = self._get_request_id()

    @classmethod
    def is_compatible_with(cls, request):
        """Tell whether this dispatcher can serve the request.

        Odoo also calls this for requests to other routes, to list the possible
        types in an error message. Answering no keeps that message unchanged.

        :param odoo.http.Request request: the current request.
        :rtype: bool
        """
        return not request.db or bool(getattr(request, "standardized_routing", None))

    def pre_dispatch(self, rule, args):
        """Add the request id to the headers that Odoo puts on the response.

        :param werkzeug.routing.Rule rule: the matched rule.
        :param dict args: the arguments found in the path.
        """
        # Before super(), which ends the request here for a CORS preflight.
        headers = self.request.future_response.headers
        headers.set(REQUEST_ID_HEADER, self.request_id)
        try:
            return super().pre_dispatch(rule, args)
        finally:
            allowed = headers.get("Access-Control-Allow-Headers")
            if allowed:
                routing = rule.endpoint.routing
                if routing["auth"] == API_KEY_AUTH:
                    allowed += f", {API_KEY_HEADER}"
                if routing.get("idempotency") != OFF:
                    allowed += f", {IDEMPOTENCY_KEY_HEADER}"
                headers.set("Access-Control-Allow-Headers", allowed)

    def dispatch(self, endpoint, args):
        """Collect the arguments, call the controller and format its result.

        Exceptions are left alone on purpose: Odoo needs them to roll back, to
        retry after a serialization failure and to switch to a read/write cursor.

        :param endpoint: the controller method.
        :param dict args: the arguments found in the path.
        :rtype: odoo.http.Response
        :raise ApiError: if the signature, the caller, the body, the CSRF token, an argument
            or the idempotency key is not valid.
        :raise werkzeug.exceptions.HTTPException: if the response has an error
            status, to discard the changes in the database, unless it keeps them.
        """
        self._check_options(endpoint)
        check_signature(endpoint.routing)
        # After the signature, because the function that checks it can name the caller.
        check_caller(endpoint.routing)
        body = self._parse_json_body()
        params = self.request.get_http_params()
        if isinstance(body, dict):
            params.update(body)
        params.update(args)
        # Python itself passes this argument. A client that sends one would crash the call.
        params.pop("self", None)
        self._check_csrf(endpoint, params)
        self._check_arguments(endpoint, params)
        self.request.params = params
        known = None
        if self.request.httprequest.method not in SAFE_METHODS:
            known = find_or_register(endpoint.routing, body)
            if known and known.response:
                return load_response(known.response)

        if self.request.db:
            result = self.request.registry["ir.http"]._dispatch(endpoint)
        else:
            result = endpoint(**params)

        response = self._to_response(result)
        if response.status_code >= 400 and not getattr(response, "keep_changes", False):
            # Returning would commit. Aborting with a response rolls back and still sends it.
            werkzeug.exceptions.abort(response)
        if known:
            # In the same transaction as the changes: both are kept, or neither.
            known.response = dump_response(response)
        return response

    def handle_error(self, exc):
        """Turn the exception that ended the request into an error response.

        The traceback is logged by Odoo. This only adds the request id to the
        log, so that the two can be matched.

        :param Exception exc: the exception.
        :return: a WSGI application.
        """
        if isinstance(exc, HTTPException) and (exc.response is not None or not exc.code or exc.code < 400):
            # A redirect or a response the controller built itself.
            return exc
        self._discard_transaction()
        details = describe_exception(exc)
        response = StandardResponse.error(**details._asdict())
        if response.status_code >= 500:
            # %r, because a decoded path can hold line breaks that would look like other log lines.
            _logger.warning(
                "Request %s to %r failed with status %s (%s).",
                self.request_id,
                self.request.httprequest.path,
                response.status_code,
                type(exc).__name__,
            )
        response.headers[REQUEST_ID_HEADER] = self.request_id
        # Browsers hide a response without this header, and the ones Odoo prepared are only for successful requests.
        if cors := (getattr(self.request, "standardized_routing", None) or {}).get("cors"):
            response.headers["Access-Control-Allow-Origin"] = cors
        root.set_csp(response)
        return response

    def _discard_transaction(self):
        """Roll back, so that the error answer can read settings and translations.

        A failed SQL statement leaves the transaction unusable. Odoo discards it
        after an error in any case.
        """
        env = self.request.env
        if env is not None and not env.cr.closed:
            with contextlib.suppress(psycopg2.Error):
                env.cr.rollback()

    def _get_request_id(self):
        """Take over the request id of the client or a proxy, or create one.

        :return: an id that is safe to write to a header and to the log.
        :rtype: str
        """
        given = self.request.httprequest.headers.get(REQUEST_ID_HEADER, "")
        return given if re.fullmatch(r"[A-Za-z0-9._:/+=-]{1,128}", given) else uuid.uuid4().hex

    def _is_json(self):
        """Tell whether the body is declared as JSON, by any of its media types.

        :rtype: bool
        """
        mimetype = self.request.httprequest.mimetype
        return mimetype == "application/json" or (mimetype.startswith("application/") and mimetype.endswith("+json"))

    def _parse_json_body(self):
        """Decode a JSON body.

        A body that is not an object cannot be passed as arguments. The
        controller gets it with ``request.get_json_data()``.

        :return: the decoded body, or ``None`` if there is none.
        :raise ApiError: 400 if it is not valid JSON.
        """
        if not self._is_json():
            return None
        raw = self.request.httprequest.get_data()
        if not raw:
            return None
        try:
            return json.loads(raw, parse_constant=_refuse_constant)
        except (ValueError, RecursionError) as exc:
            raise ApiError(INVALID_JSON) from exc

    def _check_options(self, endpoint):
        """Refuse OPTIONS on routes that do not declare it.

        Odoo adds OPTIONS to every route for CORS. Without CORS the request
        would run the controller, and without a CSRF check.

        :param endpoint: the controller method.
        :raise werkzeug.exceptions.MethodNotAllowed: if it is refused.
        """
        methods = endpoint.routing.get("methods")
        if self.request.httprequest.method == "OPTIONS" and methods and "OPTIONS" not in methods:
            raise MethodNotAllowed(valid_methods=methods)

    def _check_csrf(self, endpoint, params):
        """Refuse a request that another website could have made the browser send.

        A browser asks for permission (CORS) before it sends JSON, an
        ``Authorization`` or an ``X-API-Key`` header to another website, so
        those need no token. It cannot sign a request either. An authentication
        method of another module says it with ``set_caller(..., from_header=True)``.

        :param endpoint: the controller method.
        :param dict params: the arguments. The token is removed from them.
        :raise ApiError: 403 if a token is needed and is not valid.
        """
        token = params.pop("csrf_token", None)
        routing = endpoint.routing
        if (
            self.request.httprequest.method in SAFE_METHODS
            or not routing.get("csrf", True)
            or routing["auth"] in ("bearer", API_KEY_AUTH)
            or routing.get("signed")
            or self._is_json()
            or is_identified_by_header()
        ):
            return
        if not self.request.db or not self.request.validate_csrf(token):
            raise ApiError(INVALID_CSRF, status_code=403)

    def _check_arguments(self, endpoint, params):
        """Compare the arguments with the ones the controller declares.

        :param endpoint: the controller method.
        :param dict params: the arguments to pass. ``page`` and ``page_size``
            are removed when the controller does not declare them.
        :raise ApiError: 400 that names every missing argument.
        """
        declared = inspect.signature(endpoint).parameters
        if not any(parameter.kind is parameter.VAR_KEYWORD for parameter in declared.values()):
            # paginate() reads them from the URL. Odoo would log a warning about each of them on every request.
            for name in {PAGE_PARAM, PAGE_SIZE_PARAM} - declared.keys():
                params.pop(name, None)
        missing = [
            name
            for name, parameter in declared.items()
            if parameter.default is parameter.empty
            and parameter.kind in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY)
            and name not in params
        ]
        if missing:
            raise ApiError(VALIDATION_FAILED, errors={name: [translate(REQUIRED)] for name in missing})

    @staticmethod
    def _to_response(result):
        """Format what the controller returned.

        :param result: a response, which is kept, or the data of a success.
        :rtype: odoo.http.Response
        :raise werkzeug.exceptions.HTTPException: if the controller returned one
            instead of raising it.
        :raise TypeError: if the data has no predictable JSON form.
        """
        if isinstance(result, HTTPException):
            raise result
        if isinstance(result, (Response, werkzeug.wrappers.Response)):
            return Response.load(result)
        return StandardResponse.success(result)


def _refuse_constant(name):
    """Refuse ``NaN`` and ``Infinity``, which Python accepts but JSON does not.

    :param str name: the constant found in the text.
    :raise ValueError: always.
    """
    raise ValueError(f"{name} is not valid JSON")
