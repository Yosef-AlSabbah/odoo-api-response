"""Compute the signature of a request. The client and the server do the same."""

import hashlib
import hmac
import time

SIGNATURE_HEADER = "X-Signature"
TIMESTAMP_HEADER = "X-Signature-Timestamp"


def sign_request(secret, method, target, body=b"", timestamp=None):
    """Return the headers that sign a request.

    The signature is the HMAC-SHA256, in hexadecimal, of these four lines joined
    by a line feed, with the signing secret as the key:

    1. the time in seconds since 1970, as in ``X-Signature-Timestamp``;
    2. the HTTP method in capitals;
    3. the path and the query string, exactly as sent;
    4. the SHA-256 of the body in hexadecimal, also when the body is empty.

    :param str secret: the signing secret that belongs to the API key.
    :param str method: the HTTP method.
    :param str target: for example ``/api/orders?page=2``.
    :param bytes body: the body, exactly as sent.
    :param timestamp: the time of the request, by default now.
    :type timestamp: int or None
    :rtype: dict[str, str]

    Example::

        body = json.dumps({"name": "Azure"}).encode()
        headers = sign_request(secret, "POST", "/api/contacts", body)
    """
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    text = "\n".join([timestamp, method.upper(), target, hashlib.sha256(body).hexdigest()])
    signature = hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()
    return {TIMESTAMP_HEADER: timestamp, SIGNATURE_HEADER: signature}
