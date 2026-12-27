"""Routes for the tests: one per behaviour."""

import hmac

from werkzeug.exceptions import Conflict, InternalServerError, NotFound, TooManyRequests

from odoo import exceptions, http
from odoo.exceptions import AccessDenied, AccessError, MissingError, RedirectWarning, UserError, ValidationError
from odoo.http import request

from odoo.addons.base_api_response import (
    ApiError,
    StandardResponse,
    api_route,
    paginate,
    resolve_page,
    serialize,
)

SECRET = "secret-detail"

# Counts the calls of a route within one request, which Odoo may run more than once.
CALLS = []


class OutOfStock(ApiError):
    """An error class like the ones an API would define."""

    status_code = 409
    default_message = "Out of stock"
    code = "out_of_stock"


class CustomUserError(UserError):
    """A user error that chooses its own status."""

    http_status = 418


def make_error(name):
    """Return the exception a test asks for by name.

    :param str name: a key of the dictionary below.
    :rtype: Exception
    """
    return {
        "api": lambda: ApiError("Custom", {"field": ["Bad."]}, 409, [("Retry-After", "7")]),
        "api_subclass": OutOfStock,
        "api_code": lambda: ApiError("Closed", status_code=410, code="shop_closed"),
        "sql": lambda: request.env.cr.execute("SELECT 1 / 0"),
        "api_503": lambda: ApiError("Maintenance", status_code=503),
        "access_denied": AccessDenied,
        "access_denied_text": lambda: AccessDenied("Too many attempts"),
        "access_error": lambda: AccessError(f"{SECRET} res.partner"),
        "missing": lambda: MissingError(f"{SECRET} res.partner(5,)"),
        "validation": lambda: ValidationError("Bad value"),
        "user": lambda: UserError("Not now"),
        "user_custom": lambda: CustomUserError("Teapot"),
        "redirect": lambda: RedirectWarning("Configure it first", 42, SECRET),
        "not_found": NotFound,
        "conflict_text": lambda: Conflict("Already open"),
        "too_many": lambda: TooManyRequests(retry_after=30),
        "http_500": lambda: InternalServerError(SECRET),
        "unexpected": lambda: ZeroDivisionError(SECRET),
    }[name]()


def webhook_is_signed(request):
    """Check the signature of a sender that has its own way.

    :param odoo.http.Request request: the current request.
    :rtype: bool
    """
    expected = hmac.new(b"webhook-secret", request.httprequest.get_data(), "sha256").hexdigest()
    return hmac.compare_digest(expected, request.httprequest.headers.get("X-Hub-Signature", ""))


class TestApi(http.Controller):
    """Routes that opted in, and ordinary ones to compare with."""

    # Results

    @api_route("/test_api/data", auth="public", methods=["GET"])
    def data(self):
        return {"answer": 42}

    @api_route("/test_api/none", auth="public", methods=["GET"])
    def none(self):
        return None

    @api_route("/test_api/text", auth="public", methods=["GET"])
    def text(self):
        return "<b>plain</b>"

    @api_route("/test_api/created", auth="public", methods=["GET"])
    def created(self):
        return StandardResponse.success({"id": 1}, "Created", {"extra": 1}, 201, [("Location", "/x")])

    @api_route("/test_api/file", auth="public", methods=["GET"])
    def file(self):
        return request.make_response("a,b", headers=[("Content-Type", "text/csv")])

    @api_route("/test_api/recordset", auth="public", methods=["GET"])
    def recordset(self):
        return request.env["test.api.response.item"]

    # Arguments

    @api_route("/test_api/echo/<int:number>", auth="public", methods=["GET", "POST"])
    def echo(self, number, **params):
        return {"number": number, **params}

    @api_route("/test_api/body", auth="public", methods=["POST"])
    def body(self):
        return request.get_json_data()

    @api_route("/test_api/required", auth="public", methods=["GET", "POST"])
    def required(self, first, *, second, third=None):
        return [first, second, third]

    @api_route("/test_api/no_csrf", auth="public", methods=["POST"], csrf=False)
    def no_csrf(self, name=None):
        return name

    # Errors

    @api_route("/test_api/raise/<string:name>", auth="public", methods=["GET"])
    def raise_error(self, name):
        raise make_error(name)

    @api_route("/test_api/return_exception", auth="public", methods=["GET"])
    def return_exception(self):
        return request.not_found()

    @api_route("/test_api/user", auth="user", methods=["GET"])
    def user(self):
        return request.env.user.login

    @api_route("/test_api/bearer", auth="bearer", bearer_scope="rpc", methods=["GET", "POST"])
    def bearer(self):
        return request.env.user.login

    @api_route("/test_api/bearer/tags", auth="bearer", bearer_scope="rpc", methods=["POST"])
    def create_tag(self, name):
        return request.env["test.api.response.tag"].create({"name": name}).name

    @api_route("/test_api/key", auth="api_key", methods=["GET", "POST"], cors="*")
    def key(self):
        return request.env.user.login

    @api_route("/test_api/key/scoped", auth="api_key", bearer_scope="test_api", methods=["GET"])
    def key_scoped(self):
        return request.env.user.login

    @api_route("/test_api/key/tags", auth="api_key", methods=["POST"])
    def key_create_tag(self, name):
        return request.env["test.api.response.tag"].create({"name": name}).name

    @api_route("/test_api/signed", auth="api_key", methods=["GET", "POST"], signed=True)
    def signed(self, **params):
        return params

    @api_route("/test_api/signed/public", auth="public", methods=["GET"], signed=True)
    def signed_public(self):
        return "never"

    @api_route("/test_api/signed/webhook", auth="public", methods=["POST"], signed=webhook_is_signed)
    def signed_webhook(self, **params):
        return params

    @http.route("/test_api/key/plain", type="http", auth="api_key", bearer_scope="test_api", methods=["GET"])
    def key_plain(self):
        return "never"

    @api_route("/test_api/cors", auth="user", methods=["GET"], cors="*")
    def cors(self):
        return "ok"

    @api_route("/test_api/item/<model('test.api.response.item'):item>", auth="user", methods=["GET"])
    def item_from_path(self, item):
        return serialize(item, ["name"])[0]

    # Database

    @api_route("/test_api/items", auth="user", methods=["GET"])
    def items(self):
        return paginate(request.env["test.api.response.item"], [], ["id", "name"])

    @api_route("/test_api/items/limited", auth="user", methods=["GET"])
    def items_limited(self):
        return paginate(
            request.env["test.api.response.item"],
            [("sequence", ">=", 0)],
            lambda items: items.mapped("name"),
            order="name desc",
            page_size=2,
            max_page_size=3,
            message="Items",
            meta={"extra": True},
        )

    @api_route("/test_api/numbers", auth="public", methods=["GET"])
    def numbers(self):
        numbers = list(range(25))
        page = resolve_page(len(numbers))
        return StandardResponse.paginated(numbers[page.offset : page.offset + page.size], page)

    @api_route("/test_api/items/<int:item_id>", auth="user", methods=["GET"])
    def read_item(self, item_id, fields="name"):
        return serialize(request.env["test.api.response.item"].browse(item_id), fields.split(","))[0]

    @api_route("/test_api/items", auth="user", methods=["POST"])
    def create_item(self, name=None, fail=None, **values):
        item = request.env["test.api.response.item"].create({"name": name, **values})
        if fail == "return":
            return StandardResponse.error("Refused after writing")
        if fail == "return_plain":
            return request.make_response("nope", status=409)
        if fail == "serialize":
            return {"item": item}
        if fail:
            raise make_error(fail)
        return StandardResponse.success(serialize(item, ["id", "name"])[0], status_code=201)

    @api_route("/test_api/items/<int:item_id>", auth="user", methods=["DELETE"])
    def delete_item(self, item_id):
        request.env["test.api.response.item"].browse(item_id).unlink()

    @api_route("/test_api/retry", auth="user", methods=["POST"])
    def retry(self, failures, name, odoo_error=False):
        """Write, then fail like a transaction that lost against another one."""
        CALLS.append(name)
        request.env["test.api.response.item"].create({"name": name})
        if len(CALLS) <= failures:
            if odoo_error:
                raise exceptions.ConcurrencyError("Lost against another transaction")
            request.env.cr.execute("DO $$ BEGIN RAISE EXCEPTION USING ERRCODE = 'serialization_failure'; END $$")
        return len(CALLS)

    @api_route("/test_api/readonly", auth="user", methods=["GET"], readonly=True)
    def write_in_readonly(self, name):
        CALLS.append(name)
        request.env["test.api.response.item"].create({"name": name})
        return len(CALLS)

    # Idempotency keys

    @api_route("/test_api/once/<string:kind>", auth="user", methods=["GET", "POST", "PUT"])
    def once(self, kind, **params):
        """Answer in different ways, with the number of calls."""
        CALLS.append(kind)
        if kind == "headers":
            response = StandardResponse.success(len(CALLS), "Made", status_code=201, headers=[("Location", "/x")])
            response.set_cookie("test_cookie", "secret")
            return response
        if kind == "stream":
            return request.make_response(iter([b"a", b"b"]))
        if kind == "binary":
            return request.make_response(b"\x00\xff", headers=[("Content-Type", "application/x-test")])
        if kind == "upload":
            return [len(CALLS), params["file"].read().decode()]
        return len(CALLS)

    @api_route("/test_api/once/required", auth="user", methods=["GET", "POST"], idempotency="required")
    def once_required(self):
        CALLS.append("required")
        return len(CALLS)

    @api_route("/test_api/once/off", auth="user", methods=["POST"], idempotency="off", cors="*")
    def once_off(self):
        CALLS.append("off")
        return len(CALLS)

    @api_route("/test_api/once/public", auth="public", methods=["POST"], csrf=False)
    def once_public(self):
        CALLS.append("public")
        return len(CALLS)

    @api_route("/test_api/once/public/optional", auth="public", methods=["POST"], idempotency="optional", csrf=False)
    def once_public_optional(self):
        CALLS.append("public")
        return len(CALLS)

    # Inheritance, see override.py

    @api_route("/test_api/inherited", auth="public", methods=["GET"])
    def inherited(self):
        return {"base": True}

    # Mixed: one path, two kinds of routes

    @api_route("/test_api/mixed", auth="public", methods=["GET"])
    def mixed_api(self):
        return "api"

    @http.route("/test_api/mixed", type="http", auth="public", methods=["POST"], csrf=False)
    def mixed_plain(self):
        return "plain"

    # Ordinary routes

    @http.route("/test_api/plain", type="http", auth="public", methods=["GET"])
    def plain(self, error=None):
        if error:
            raise make_error(error)
        return "<p>plain</p>"

    @http.route("/test_api/plain_user", type="http", auth="user", methods=["GET"])
    def plain_user(self):
        return "ok"

    @http.route("/test_api/rpc", type="jsonrpc", auth="public")
    def rpc(self, error=None):
        if error:
            raise make_error(error)
        return {"answer": 42}
