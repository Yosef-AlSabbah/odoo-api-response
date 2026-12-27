"""Recognise and authenticate the requests to routes that opted in."""

from werkzeug.exceptions import MethodNotAllowed

from odoo import models
from odoo.exceptions import AccessDenied
from odoo.http import request

from ..http.authentication import API_KEY_AUTH, authenticate_api_key, read_api_key
from ..http.caller import forget_caller
from ..http.dispatcher import ROUTE_TYPE, StandardizedDispatcher
from ..http.exceptions import ApiError


class IrHttp(models.AbstractModel):
    """Extend URL matching. Requests to other routes are only passed on."""

    _inherit = "ir.http"

    @classmethod
    def _match(cls, path_info):
        """Match the URL and remember the route options when it opted in.

        ``request.standardized_routing`` holds those options, or ``None``.

        :param str path_info: the path of the request.
        :return: the matched rule and the arguments found in the path.
        :rtype: tuple[werkzeug.routing.Rule, dict]
        :raise werkzeug.exceptions.HTTPException: if nothing matches.
        """
        request.standardized_routing = None
        try:
            rule, args = super()._match(path_info)
        except MethodNotAllowed as exc:
            # No route is matched, so Odoo would answer with an HTML page.
            if routing := cls._standardized_routing_of_path(path_info, exc.valid_methods):
                request.standardized_routing = routing
                # The dispatcher keeps a weak reference, which the proxy itself does not allow.
                exc.error_response = StandardizedDispatcher(request._get_current_object()).handle_error(exc)
            raise
        if rule.endpoint.routing["type"] == ROUTE_TYPE:
            request.standardized_routing = rule.endpoint.routing
        return rule, args

    @classmethod
    def _authenticate(cls, endpoint):
        """Start without a caller, and let an ``ApiError`` reach the client.

        Odoo runs this again when it retries a request. It replaces every
        exception it does not know by ``AccessDenied``, which hides the message
        that an authentication method wrote for the client.

        :param endpoint: the controller method.
        :raise ApiError: if an authentication method raised it.
        :raise odoo.exceptions.AccessDenied: after any other unexpected error.
        """
        forget_caller()
        try:
            return super()._authenticate(endpoint)
        except AccessDenied as exc:
            replaced = exc.__context__
            if (
                endpoint.routing["type"] == ROUTE_TYPE
                and isinstance(replaced, ApiError)
                # A traceback begins where the exception was caught. Anyone else who caught it hides it on purpose.
                and replaced.__traceback__.tb_frame.f_code.co_name == "_authenticate_explicit"
            ):
                raise replaced from None
            raise

    @classmethod
    def _auth_method_api_key(cls, routing):
        """Authenticate routes with ``auth="api_key"``.

        :param dict routing: the options of the route.
        :raise werkzeug.exceptions.Unauthorized: if the key is missing or not valid.
        """
        authenticate_api_key()
        cls._authenticate_explicit(dict(routing, auth="user"))

    @classmethod
    def _get_signing_secret(cls, routing):
        """Return the secret that signs the current request, for ``signed=True``.

        A module with its own kind of API keys extends this for its ``auth``.

        :param dict routing: the options of the route.
        :return: the secret, or ``None`` if this ``auth`` has none.
        :rtype: str or None
        """
        if routing["auth"] != API_KEY_AUTH:
            return None
        return request.env["res.users.apikeys"]._signing_secret(read_api_key(request.httprequest.headers))

    def _has_signed_routes(self, auth=API_KEY_AUTH):
        """Tell whether a route needs the signature of this module.

        :param str auth: only look at routes with this value of ``auth``.
        :rtype: bool
        """
        routings = (rule.endpoint.routing for rule in self.routing_map().iter_rules())
        return any(routing.get("signed") is True and routing["auth"] == auth for routing in routings)

    @classmethod
    def _standardized_routing_of_path(cls, path_info, methods):
        """Return the options of a path if all its routes opted in.

        :param str path_info: the path of the request.
        :param methods: the HTTP methods the path accepts.
        :type methods: Iterable[str] or None
        :return: the options of one of the routes, or ``None``.
        :rtype: dict or None
        """
        router = request.env["ir.http"].routing_map().bind_to_environ(request.httprequest.environ)
        routings = [
            router.match(path_info=path_info, method=method, return_rule=True)[0].endpoint.routing
            for method in methods or ()
        ]
        if routings and all(routing["type"] == ROUTE_TYPE for routing in routings):
            return routings[0]
        return None
