"""Read the system parameters of this addon.

An administrator creates them only to change a default, so a missing parameter is
the normal case, and one that is not valid must not take the API down.
"""

import contextlib
import logging
import re

import psycopg2

from odoo.http import request
from odoo.tools import str2bool

_logger = logging.getLogger(__name__)

PAGE_SIZE = "base_api_response.default_page_size"
MAX_PAGE_SIZE = "base_api_response.max_page_size"
SIGNATURE_MAX_AGE = "base_api_response.signature_max_age"
ERROR_CODES = "base_api_response.error_codes"


def positive_int(text):
    """Parse a positive whole number written in plain digits.

    ``int()`` alone would also accept signs, spaces, underscores and digits of
    other scripts, and it is slow on very long texts.

    :param str text: the text to parse.
    :return: the number, or ``None`` if the text is anything else.
    :rtype: int or None
    """
    return int(text) if re.fullmatch(r"0*[1-9][0-9]{0,17}", text) else None


def get_positive_int(key, default):
    """Return a positive whole number from the system parameters.

    :param str key: the name of the system parameter.
    :param int default: the value to use when it is missing or not valid.
    :rtype: int
    """
    raw = _get_param(key)
    if not raw:
        return default
    value = positive_int(raw.strip())
    if value is None:
        _logger.warning("Ignoring the system parameter %s: %r is not a positive whole number.", key, raw)
        return default
    return value


def error_codes_enabled():
    """Tell whether every error has to carry a code.

    This runs while an error is answered, so it does not fail if the database is
    out of reach.

    :rtype: bool
    """
    with contextlib.suppress(psycopg2.Error):
        return str2bool(_get_param(ERROR_CODES) or "", False)
    return False


def _get_param(key):
    """Return the text of a system parameter.

    :param str key: the name of the system parameter.
    :return: the text, or ``None`` outside a request or without a database.
    :rtype: str or None
    """
    if not request or request.env is None:
        return None
    return request.env["ir.config_parameter"].sudo().get_param(key) or None
