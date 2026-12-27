"""Authentication methods like the ones the developer of an API would write."""

import re

from odoo import models
from odoo.exceptions import AccessDenied
from odoo.http import request

from odoo.addons.base_api_response import ApiError, set_caller

from ..controllers.main import CALLS

SECRET = "secret-detail"


class IrHttp(models.AbstractModel):
    """Identify devices and contacts, which have no user account."""

    _inherit = "ir.http"

    @classmethod
    def _auth_method_test_device(cls, routing):
        """Identify a device by the key in a header.

        :raise ApiError: 401 if no device has the key.
        """
        cls._auth_method_public(routing)
        set_caller(cls._test_device(), from_header=True)

    @classmethod
    def _auth_method_test_device_cookie(cls, routing):
        """Identify a device by a cookie, which browsers send by themselves."""
        cls._auth_method_public(routing)
        key = request.httprequest.cookies.get("device")
        set_caller(request.env["test.api.response.device"].sudo().search([("key", "=", key)]))

    @classmethod
    def _auth_method_test_contact(cls, routing):
        """Identify a contact. The key is its reference."""
        cls._auth_method_public(routing)
        contact = request.env["res.partner"].sudo().search([("ref", "=", cls._test_key())])
        if not contact:
            raise ApiError("Signed out", status_code=401, code="signed_out")
        set_caller(contact, from_header=True)

    @classmethod
    def _auth_method_test_user_or_device(cls, routing):
        """Accept the session of a user, or the key of a device."""
        if request.httprequest.headers.get("Authorization"):
            cls._auth_method_test_device(routing)
        else:
            cls._auth_method_user(routing)

    @classmethod
    def _auth_method_test_broken(cls, routing):
        """Fail in the way the request asks for."""
        cls._auth_method_public(routing)
        match request.httprequest.headers["X-Test-Failure"]:
            case "headers":
                raise ApiError("Wait", {"key": ["Used up."]}, 429, [("Retry-After", "9")], "slow_down")
            case "unexpected":
                raise RuntimeError(SECRET)
            case "chained":
                try:
                    raise ApiError(SECRET)
                except ApiError as exc:
                    raise RuntimeError(SECRET) from exc
            case "hidden":
                try:
                    raise ApiError(SECRET)
                except ApiError:
                    raise AccessDenied() from None
            case "none":
                set_caller(request.env["res.partner"])
            case "lost":
                CALLS.append("lost")
                if len(CALLS) == 1:
                    set_caller(request.env["test.api.response.device"].sudo().search([], limit=1))

    @classmethod
    def _test_device(cls):
        """Return the device whose key the request carries.

        :raise ApiError: 401 if there is none.
        """
        device = request.env["test.api.response.device"].sudo().search([("key", "=", cls._test_key())])
        if not device:
            raise ApiError("Signed out", status_code=401, code="signed_out")
        return device

    @staticmethod
    def _test_key():
        """Return the key in ``Authorization``, or an empty text."""
        return re.sub(r"^Bearer ", "", request.httprequest.headers.get("Authorization", ""))
