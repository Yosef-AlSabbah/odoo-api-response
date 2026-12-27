"""Carry out a request once, also when the client sends it several times.

A client that gets no answer cannot know whether its request was carried out.
With an ``Idempotency-Key`` it can send the request again: the second one gets
the answer of the first, and the controller does not run.
"""

import base64
import hashlib
import json
import re

from odoo.http import Response, request
from odoo.tools.translate import LazyTranslate

from ..tools.settings import idempotency_required
from .caller import USER_MODEL, get_caller
from .exceptions import ApiError

_lt = LazyTranslate(__name__)

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
REPLAYED_HEADER = "Idempotency-Replayed"

OPTIONAL = "optional"
REQUIRED = "required"
OFF = "off"
IDEMPOTENCY_MODES = (OPTIONAL, REQUIRED, OFF)
"""Values of ``idempotency`` in :func:`~.routing.api_route`."""

FORM_MIMETYPES = ("application/x-www-form-urlencoded", "multipart/form-data")

# They belong to one answer, or to the connection. A cookie could even log in someone else.
HEADERS_NOT_KEPT = ("content-length", "set-cookie", "x-request-id")

KEY_REQUIRED = _lt("An idempotency key is required")
KEY_INVALID = _lt("The idempotency key is not valid")
KEY_REUSED = _lt("The idempotency key was already used for another request")
IN_PROGRESS = _lt("A request with the same idempotency key is still running")
NOT_REPEATABLE = _lt("The request was already carried out, but its answer cannot be repeated")


def find_or_register(routing, body):
    """Look up the idempotency key of the current request, or write it down.

    :param dict routing: the options of the route.
    :param body: the decoded JSON body, or ``None``.
    :return: the record of the key, or ``None`` if the request has none. When the
        record has a ``response``, the request was carried out before.
    :rtype: odoo.addons.base_api_response.models.api_response_idempotency.ApiResponseIdempotency or None
    :raise ApiError: 400 if the key is missing or not valid, 409 if the first
        request still runs or its answer was not kept, 422 if the key belongs to
        another request.
    :raise RuntimeError: if the route asks for keys and there is no database.
    """
    mode = routing.get("idempotency")
    if mode == OFF or (mode is None and (request.env is None or get_caller() is None)):
        return None
    if request.env is None:
        raise RuntimeError("Idempotency keys need a database.")
    key = request.httprequest.headers.get(IDEMPOTENCY_KEY_HEADER)
    if key is None:
        if mode == REQUIRED or idempotency_required():
            raise ApiError(KEY_REQUIRED, code="idempotency_key_required")
        return None
    if not re.fullmatch(r"[\x21-\x7e]{1,255}", key):
        raise ApiError(KEY_INVALID, code="idempotency_key_invalid")

    requests = request.env(su=True)["api.response.idempotency"]
    digest = hashlib.sha256(f"{_owner()}\n{key}".encode()).hexdigest()
    fingerprint = _fingerprint(body)
    if not requests._try_lock(digest):
        raise ApiError(IN_PROGRESS, status_code=409, headers=[("Retry-After", "1")], code="idempotency_in_progress")
    known = requests._find(digest)
    if not known:
        return requests._remember(digest, fingerprint)
    if known.fingerprint != fingerprint:
        raise ApiError(KEY_REUSED, status_code=422, code="idempotency_key_reused")
    if not known.response:
        raise ApiError(NOT_REPEATABLE, status_code=409, code="idempotency_not_repeatable")
    return known


def dump_response(response):
    """Convert an answer to text, to send it again later.

    :param odoo.http.Response response: the answer.
    :return: the text, or ``None`` for a file or a stream, which is not kept.
    :rtype: str or None
    """
    if response.direct_passthrough or response.is_streamed:
        return None
    return json.dumps(
        {
            "status": response.status_code,
            "headers": [item for item in response.headers.items() if item[0].lower() not in HEADERS_NOT_KEPT],
            "body": base64.b64encode(response.get_data()).decode(),
        }
    )


def load_response(text):
    """Build the answer that :func:`dump_response` converted.

    :param str text: the text.
    :rtype: odoo.http.Response
    """
    kept = json.loads(text)
    response = Response(
        base64.b64decode(kept["body"]),
        status=kept["status"],
        headers=[tuple(item) for item in kept["headers"]],
    )
    response.headers[REPLAYED_HEADER] = "true"
    return response


def _owner():
    """Return the text that tells the keys of one caller from those of others.

    Users have only their id. That was the format before there were other
    callers, and the keys kept from then stay valid. All anonymous requests share
    one owner: someone who guesses a key would get the answer of someone else, so
    a route has to ask for their keys itself.

    :rtype: str
    """
    caller = get_caller()
    if caller is None:
        return str(request.env.uid)
    return str(caller.id) if caller._name == USER_MODEL else f"{caller._name},{caller.id}"


def _fingerprint(body):
    """Return a hash that is the same when a client repeats its request.

    A client may write the same JSON in another order, and always separates the
    parts of a form differently. Those are compared by their content.

    :param body: the decoded JSON body, or ``None``.
    :rtype: str
    """
    httprequest = request.httprequest
    if body is not None:
        content = json.dumps(body, sort_keys=True).encode()
    elif httprequest.mimetype in FORM_MIMETYPES:
        # The CSRF token is another one each time.
        values = [item for item in httprequest.form.items(multi=True) if item[0] != "csrf_token"]
        files = [(name, file.filename, _hash_file(file)) for name, file in httprequest.files.items(multi=True)]
        content = json.dumps([values, files]).encode()
    else:
        content = httprequest.get_data()
    address = json.dumps([httprequest.method, httprequest.path, httprequest.query_string.decode("latin-1")])
    return hashlib.sha256(address.encode() + b"\n" + content).hexdigest()


def _hash_file(file):
    """Hash an uploaded file and leave it as it was.

    :param werkzeug.datastructures.FileStorage file: the file.
    :rtype: str
    """
    digest = hashlib.sha256()
    while chunk := file.read(1 << 20):
        digest.update(chunk)
    file.seek(0)
    return digest.hexdigest()
