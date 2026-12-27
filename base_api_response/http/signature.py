"""Check the signature of requests to routes declared with ``signed``."""

import hmac
import re
import time

from odoo.http import request
from odoo.tools.translate import LazyTranslate

from ..tools.settings import DEFAULT_SIGNATURE_MAX_AGE, SIGNATURE_MAX_AGE, get_positive_int
from ..tools.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign_request
from .exceptions import ApiError

_lt = LazyTranslate(__name__)

SIGNATURE_REQUIRED = _lt("A signature is required")
SIGNATURE_EXPIRED = _lt("The time of the signature is too far from the time of the server")
SIGNATURE_INVALID = _lt("The signature is not valid")


def check_signature(routing):
    """Refuse a request that is not signed as the route asks.

    :param dict routing: the options of the route. ``signed`` is ``True`` for the
        signature of this module, or a function that receives the request and
        tells whether it is signed, for senders that have their own way.
    :raise ApiError: 401 if the signature is missing, old or wrong.
    :raise RuntimeError: if ``signed=True`` is used with an ``auth`` that has no
        signing secret.
    """
    signed = routing.get("signed")
    if not signed:
        return
    if callable(signed):
        if not signed(request):
            raise _refused(SIGNATURE_INVALID, "signature_invalid")
        return
    secret = request.env["ir.http"]._get_signing_secret(routing)
    if not secret:
        raise RuntimeError(f'signed=True needs an API key, and auth="{routing["auth"]}" has none.')
    _check_own_signature(secret)


def _check_own_signature(secret):
    """Check the signature that :func:`~..tools.signing.sign_request` makes.

    :param str secret: the signing secret of the API key.
    :raise ApiError: 401 if it is missing, old or wrong.
    """
    httprequest = request.httprequest
    given = httprequest.headers.get(SIGNATURE_HEADER)
    timestamp = httprequest.headers.get(TIMESTAMP_HEADER)
    if not given or not timestamp:
        raise _refused(SIGNATURE_REQUIRED, "signature_required")
    if not re.fullmatch(r"[0-9]{1,12}", timestamp):
        raise _refused(SIGNATURE_INVALID, "signature_invalid")
    if abs(time.time() - int(timestamp)) > get_positive_int(SIGNATURE_MAX_AGE, DEFAULT_SIGNATURE_MAX_AGE):
        raise _refused(SIGNATURE_EXPIRED, "signature_expired")
    expected = sign_request(secret, httprequest.method, _request_target(), httprequest.get_data(), timestamp)
    if not hmac.compare_digest(expected[SIGNATURE_HEADER].encode(), given.encode(errors="replace")):
        raise _refused(SIGNATURE_INVALID, "signature_invalid")


def _request_target():
    """Return the path and the query string as the client sent them.

    :rtype: str
    """
    environ = request.httprequest.environ
    # Odoo keeps the original in REQUEST_URI when it rewrites the path. Some servers only have RAW_URI.
    target = environ.get("REQUEST_URI") or environ["RAW_URI"]
    return re.sub(r"^https?://[^/?]*", "", target, flags=re.IGNORECASE)


def _refused(message, code):
    """Return the error for a request that is not signed correctly.

    :param odoo.tools.translate.LazyGettext message: the text for the client.
    :param str code: the name of the error.
    :rtype: ApiError
    """
    return ApiError(message, status_code=401, headers=[("WWW-Authenticate", "Bearer")], code=code)
