"""Take requests from a user, a contact, a device and a webhook."""

import hmac

from odoo import http

from odoo.addons.base_api_response import api_route, get_caller, paginate, serialize, set_caller


def is_from_shop(request):
    """Check the signature of the shop, and say who the shop is in Odoo."""
    secret = request.env["ir.config_parameter"].sudo().get_param("my_module.shop_secret")
    given = request.httprequest.headers.get("X-Shop-Signature", "")
    if not secret:
        return False
    expected = hmac.new(secret.encode(), request.httprequest.get_data(), "sha256").hexdigest()
    if not hmac.compare_digest(expected.encode(), given.encode(errors="replace")):
        return False
    set_caller(request.env.ref("base.main_partner"))
    return True


class CallerApi(http.Controller):
    """One route for each kind of caller."""

    @api_route("/api/me", auth="api_key", methods=["GET"])
    def user(self):
        """Answer a user. The access rights of Odoo apply."""
        return serialize(get_caller(), ["id", "name"])[0]

    @api_route("/api/addresses", auth="caller_key", callers=["res.partner"], methods=["GET"])
    def contact(self):
        """Answer a contact. sudo() sees everything, so the domain names the caller."""
        addresses = http.request.env["res.partner"].sudo()
        return paginate(addresses, [("parent_id", "=", get_caller().id)], ["id", "name", "city"])

    @api_route("/api/temperature", auth="caller_key", callers=["my.device"], methods=["POST"])
    def device(self, celsius):
        """Save what a device measured, on that device and no other."""
        get_caller().sudo().celsius = celsius

    @api_route("/api/shop/orders", auth="public", signed=is_from_shop, methods=["POST"])
    def webhook(self, number):
        """Take an order from the shop. An Idempotency-Key belongs to the shop."""
        return {"number": number, "from": get_caller().sudo().name}
