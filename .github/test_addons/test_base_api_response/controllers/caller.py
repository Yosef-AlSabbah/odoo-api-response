"""Routes for callers of every kind."""

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.base_api_response import ApiError, StandardResponse, api_route, get_caller, set_caller

from .main import CALLS, webhook_is_signed

DEVICE = "test.api.response.device"


def describe_caller():
    """Return who calls and as which user the code runs."""
    caller = get_caller()
    return [caller and caller._name, caller and caller.id, request.env.uid, request.env.su]


def webhook_of_a_device(req):
    """Check the signature of a webhook, and say which device sent it."""
    if not webhook_is_signed(req):
        return False
    set_caller(req.env[DEVICE].sudo().search([], limit=1))
    return True


class TestCallerApi(http.Controller):
    """One route per kind of caller."""

    @api_route(
        ["/test_api/caller/device", "/test_api/caller/device/<string:kind>"],
        auth="test_device",
        methods=["GET", "POST"],
    )
    def device(self, kind=None, **params):
        CALLS.append("device")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_api/caller/optional", auth="test_device", methods=["POST"], idempotency="optional")
    def optional(self):
        CALLS.append("optional")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_api/caller/contact", auth="test_contact", methods=["GET", "POST"])
    def contact(self):
        CALLS.append("contact")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_api/caller/user", auth="user", methods=["GET", "POST"])
    def user(self):
        return describe_caller()

    @api_route("/test_api/caller/key", auth="api_key", methods=["GET"])
    def key(self):
        return describe_caller()

    @api_route("/test_api/caller/public", auth="public", methods=["GET", "POST"], csrf=False)
    def public(self):
        return describe_caller()

    @api_route("/test_api/caller/none", auth="none", methods=["GET"])
    def none(self):
        return describe_caller()

    @api_route("/test_api/caller/mixed", auth="test_user_or_device", methods=["GET", "POST"])
    def mixed(self, **params):
        CALLS.append("mixed")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_api/caller/cookie", auth="test_device_cookie", methods=["POST"])
    def cookie(self, **params):
        return describe_caller()

    @api_route("/test_api/caller/webhook", auth="public", methods=["POST"], signed=webhook_of_a_device)
    def webhook(self, **params):
        CALLS.append("webhook")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_api/caller/broken", auth="test_broken", methods=["GET", "POST"])
    def broken(self):
        if len(CALLS) == 1:
            request.env.cr.execute("DO $$ BEGIN RAISE EXCEPTION USING ERRCODE = 'serialization_failure'; END $$")
        return describe_caller()

    @api_route("/test_api/caller/only", auth="test_user_or_device", callers=["res.users"], methods=["GET"])
    def only_users(self):
        return describe_caller()

    @api_route("/test_api/caller/known", auth="public", callers={DEVICE, "res.users"}, methods=["GET"])
    def known(self):
        return describe_caller()

    @http.route("/test_api/caller/plain", type="http", auth="test_device", methods=["GET"])
    def plain(self):
        return str(describe_caller())

    # Changes that are kept with an error

    @api_route("/test_api/caller/attempt", auth="test_device", methods=["POST"])
    def attempt(self, end="keep", status=401):
        """Count a failed attempt, and end in different ways."""
        CALLS.append("attempt")
        device = get_caller().sudo()
        device.attempts += 1
        match end:
            case "keep":
                return StandardResponse.error("Wrong code", status_code=status, code="wrong_code", keep_changes=True)
            case "discard":
                return StandardResponse.error("Wrong code", status_code=status)
            case "api":
                raise ApiError("Wrong code")
            case "user":
                raise UserError(request.env._("Wrong code"))
            case "unexpected":
                raise RuntimeError("Wrong code")
            case "constraint":
                device.attempts = 9
                return StandardResponse.error("Wrong code", keep_changes=True)
        return device.attempts
