"""Translate the messages of this addon in and out of a request."""

from odoo.http import request
from odoo.tools.translate import LazyGettext


def translate(text):
    """Return ``text`` as a string in the language of the current request.

    :param text: a plain string, returned unchanged, or a term declared with
        :class:`odoo.tools.translate.LazyTranslate`.
    :type text: str or odoo.tools.translate.LazyGettext
    :return: the translated text, or the English source when there is no
        request or no database.
    :rtype: str

    Example::

        _lt = LazyTranslate(__name__)
        NOT_FOUND = _lt("Not found")
        translate(NOT_FOUND)
    """
    if not isinstance(text, LazyGettext):
        return str(text)
    if request and request.env is not None:
        return request.env._(text)
    return text._translate("en_US")
