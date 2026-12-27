"""Declare the routes that use the standard format."""

from odoo.http import route

from .authentication import API_KEY_AUTH, GLOBAL_SCOPE
from .dispatcher import ROUTE_TYPE
from .idempotency import IDEMPOTENCY_MODES


def api_route(url=None, **routing):
    """Declare a controller method whose answers use the standard format.

    It is ``@http.route(type="standardized")`` and accepts the same options,
    except ``type``. What changes compared with ``type="http"``:

    * The method returns plain data, which becomes the ``data`` of a success
      response. It can also return a :class:`~.responses.StandardResponse` or
      any other response, for example a file, which is sent as it is.
    * Exceptions become error responses, see
      :func:`~.exceptions.describe_exception`.
    * The keys of a JSON object in the request body are passed as arguments,
      next to those of the query string and the path. The path wins over the
      body, and the body wins over the query string.
    * A missing required argument is answered with status 400.
    * A response with an error status rolls back the changes in the database,
      unless it has ``keep_changes``.
    * No CSRF token is needed for a JSON body or with ``auth="bearer"`` or
      ``auth="api_key"``, which other websites cannot send, nor for a caller
      identified by a header. Forms need one unless ``csrf=False``.

    ``auth="api_key"`` is an addition to the values of Odoo. The client sends an
    API key of Odoo in ``Authorization: Bearer`` or ``X-API-Key``, and the
    request runs as the owner of the key. A browser session is not accepted.
    With ``bearer_scope="orders"`` the route takes keys made for the scope
    ``orders``; without it, keys with full access.

    ``signed=True`` also asks for the signature that
    :func:`~..tools.signing.sign_request` makes. For senders that sign in their
    own way, such as webhooks, give a function that receives the request and
    returns whether the signature is right. It works with any ``auth``.

    ``callers=["res.users"]`` names the kinds of callers the route accepts, by
    their models. Others get status 403. Without it, every kind that ``auth`` lets
    in is accepted, unless the settings of Odoo name some.

    A client can send an ``Idempotency-Key`` header with a request that changes
    data. When it repeats the request with the same key, it gets the first
    answer again and the method does not run. ``idempotency="required"`` refuses
    requests without a key, and ``idempotency="off"`` ignores the header.
    Requests from nobody in particular, as with ``auth="public"``, ignore it too, unless the
    route has ``idempotency="optional"`` or ``"required"``.

    A module that extends the controller overrides the method in the usual way.
    ``super()`` returns the plain data, not a response.

    :param url: one or several paths. Leave it out when overriding a method.
    :type url: str or list[str] or None
    :param routing: the options of :func:`odoo.http.route`, such as ``auth``,
        ``methods``, ``cors``, ``csrf``, ``readonly``,
        ``bearer_scope``, ``signed``, ``callers`` and ``idempotency``.
    :return: the decorator.
    :raise TypeError: if ``type`` is given, a scope that Odoo would ignore, or
        ``callers`` that are not names of models.
    :raise ValueError: if ``idempotency`` has another value.

    Example::

        class PartnerApi(http.Controller):
            @api_route("/api/ping", auth="public", methods=["GET"])
            def ping(self):
                return {"pong": True}
    """
    if "type" in routing:
        raise TypeError("api_route() sets the route type itself.")
    if routing.get("idempotency", IDEMPOTENCY_MODES[0]) not in IDEMPOTENCY_MODES:
        raise ValueError(f"idempotency must be one of {', '.join(IDEMPOTENCY_MODES)}.")
    if "callers" in routing:
        routing["callers"] = _check_callers(routing["callers"])
    if routing.get("auth") == API_KEY_AUTH:
        routing.setdefault("save_session", False)
    elif routing.get("auth") == "bearer" and routing.get("bearer_scope", GLOBAL_SCOPE) != GLOBAL_SCOPE:
        # Before version 20, Odoo ignores the scope there and accepts only keys with full access.
        raise TypeError('Use auth="api_key" with bearer_scope: auth="bearer" ignores it.')
    return route(url, type=ROUTE_TYPE, **routing)


def _check_callers(callers):
    """Check the option ``callers``, which decides who gets in.

    :param callers: the names of the models.
    :type callers: Iterable[str]
    :rtype: tuple[str, ...]
    :raise TypeError: if there is none, or if one is not a text.
    """
    if isinstance(callers, (list, tuple, set)) and callers and all(isinstance(name, str) for name in callers):
        return tuple(callers)
    raise TypeError('callers must be a list of model names, such as ["res.users"].')
