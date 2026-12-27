"""Routes that take the key of a record."""

from odoo import http

from odoo.addons.base_api_response import api_route
from odoo.addons.test_base_api_response.controllers.caller import describe_caller
from odoo.addons.test_base_api_response.controllers.main import CALLS


class TestKeyApi(http.Controller):
    """One route per option."""

    @api_route("/test_key/any", auth="caller_key", methods=["GET", "POST"], cors="*")
    def any(self, **params):
        CALLS.append("any")
        return [*describe_caller(), len(CALLS)]

    @api_route("/test_key/readonly", auth="caller_key", methods=["GET"], readonly=True)
    def readonly(self):
        return describe_caller()

    @api_route("/test_key/scoped", auth="caller_key", bearer_scope="gates", methods=["GET"])
    def scoped(self):
        return describe_caller()

    @api_route("/test_key/contacts", auth="caller_key", callers=["res.partner"], methods=["GET"])
    def contacts(self):
        return describe_caller()

    @api_route("/test_key/signed", auth="caller_key", signed=True, methods=["POST"])
    def signed(self):
        return describe_caller()

    @http.route("/test_key/plain", type="http", auth="caller_key", methods=["GET"])
    def plain(self):
        return "never"
