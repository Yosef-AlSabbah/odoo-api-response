"""Know who sent the request, also when it is not a user of Odoo.

The caller is any saved record: a user, a contact, a vehicle, a device. Nobody
has to name it on routes for users. An authentication method that recognises
something else names it with :func:`set_caller`.
"""

from odoo.http import request
from odoo.models import BaseModel

from ..tools.settings import accepted_callers
from .exceptions import STATUS_MESSAGES, ApiError

USER_MODEL = "res.users"

ANONYMOUS_AUTHS = ("public", "none")
"""Values of ``auth`` for routes that need no login."""


def set_caller(record, from_header=False):
    """Name the record that sent the current request.

    Call it in the authentication method of the route, after the credentials
    were checked. Idempotency keys then belong to this record, and
    :func:`get_caller` returns it.

    This does not log anyone in. The user, the company and the access rights
    stay as they are.

    :param odoo.models.BaseModel record: one saved record of any model.
    :param bool from_header: whether the credentials came in a header that a
        browser never sends by itself. Forms then need no CSRF token. Leave it
        out for a cookie, and for a header that browsers repeat, as they do with
        ``Authorization: Basic``.
    :raise TypeError: if it is not a record.
    :raise ValueError: if it is not exactly one saved record, or if it is the
        public user, which stands for everyone.
    :raise RuntimeError: outside a request.

    Example::

        class IrHttp(models.AbstractModel):
            _inherit = "ir.http"

            @classmethod
            def _auth_method_device(cls, routing):
                cls._auth_method_public(routing)
                device = find_device(request.httprequest.headers)
                if not device:
                    raise ApiError("Signed out", status_code=401, code="signed_out")
                set_caller(device, from_header=True)
    """
    check_record(record)
    _check_request()
    # Not the record itself: its environment can have more rights, and ends when Odoo retries the request.
    request.standardized_caller = (record._name, record.id, from_header)


def get_caller():
    """Return the record that sent the current request.

    It has the access rights of the request, not those that were needed to find
    it. For a caller who is not a user, that means the rights of the public
    user, so use ``sudo()`` and return only the records of this caller.

    :return: the record given to :func:`set_caller`, otherwise the user who is
        logged in, or ``None`` if nobody is.
    :rtype: odoo.models.BaseModel or None
    :raise RuntimeError: outside a request.

    Example::

        orders = request.env["sale.order"].sudo().search([("partner_id", "=", get_caller().id)])
    """
    _check_request()
    if named := getattr(request, "standardized_caller", None):
        model, record_id, _from_header = named
        return request.env[model].browse(record_id)
    if request.env is None or not request.env.uid or request.env.user._is_public():
        return None
    return request.env[USER_MODEL].browse(request.env.uid)


def check_record(record):
    """Refuse anything that cannot be a caller.

    :param record: the value to check.
    :raise TypeError: if it is not a record.
    :raise ValueError: if it is not exactly one saved record, or if it is the
        public user, which stands for everyone.
    """
    if not isinstance(record, BaseModel):
        raise TypeError(f"The caller must be a record, not {type(record).__name__}.")
    if len(record) != 1 or not isinstance(record.id, int):
        raise ValueError(f"The caller must be one saved record, not {record!r}.")
    if record._name == USER_MODEL and record.sudo()._is_public():
        raise ValueError("The public user stands for everyone, so it cannot be the caller.")


def forget_caller():
    """Forget the caller, before the request is authenticated once more."""
    request.standardized_caller = None


def is_identified_by_header():
    """Tell whether another website could not have sent this request.

    A request with the rights of the session is never safe, because the browser
    sends the cookie of the session for any website.

    :rtype: bool
    """
    named = getattr(request, "standardized_caller", None)
    if not named or not named[2]:
        return False
    return not request.session.uid or request.session.uid != request.env.uid


def check_caller(routing):
    """Refuse a caller of a kind that the route does not accept.

    :param dict routing: the options of the route. ``callers`` has the names of
        the models. Without it, the system parameter decides for the routes that
        need a login.
    :raise ApiError: 401 if nobody is known, 403 if it is another kind.
    """
    accepted = routing.get("callers")
    if not accepted and routing["auth"] not in ANONYMOUS_AUTHS:
        accepted = accepted_callers()
    if not accepted:
        return
    caller = get_caller()
    if caller is None:
        raise ApiError(STATUS_MESSAGES[401], status_code=401)
    if caller._name not in accepted:
        raise ApiError(STATUS_MESSAGES[403], status_code=403)


def _check_request():
    """Refuse to work outside a request.

    :raise RuntimeError: if there is none.
    """
    if not request:
        raise RuntimeError("Only a request has a caller.")
