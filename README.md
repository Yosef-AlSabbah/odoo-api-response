# Odoo Standardized Responses

![Standardized API Responses: one JSON format for your Odoo routes](base_api_response/static/description/banner.png)

[![CI](https://github.com/Yosef-AlSabbah/odoo-api-response/actions/workflows/ci.yml/badge.svg?branch=20.0)](https://github.com/Yosef-AlSabbah/odoo-api-response/actions/workflows/ci.yml?query=branch%3A20.0)
[![Licence: LGPL-3](https://img.shields.io/badge/licence-LGPL--3-blue.svg)](LICENSE)

An Odoo module for developers who write HTTP API routes. Your controller returns plain data or raises an exception, and
the client always gets the same JSON shape, with a real HTTP status. Only the routes you choose are affected.

The format is the one of [drf-standardized-responses](https://github.com/Yosef-AlSabbah/drf-standardized-responses), so
one client can talk to Django and to Odoo.

This is an independent project. It is not affiliated with or endorsed by Odoo S.A.

## Before and after

An ordinary Odoo route:

```python
@http.route("/api/contacts/<int:contact_id>", type="http", auth="bearer", bearer_scope="rpc", methods=["GET"])
def get_contact(self, contact_id):
    contact = request.env["res.partner"].browse(contact_id)
    return request.make_json_response({"id": contact.id, "name": contact.name})
```

It answers JSON when all goes well, and an HTML page when it does not. For a contact that was deleted:

```html
<!doctype html>
<html lang=en>
<title>404 Not Found</title>
<h1>Not Found</h1>
<p>Record does not exist or has been deleted.<br>(Record: res.partner(99999,), User: 2)</p>
```

The same route with this module:

```python
@api_route("/api/contacts/<int:contact_id>", auth="bearer", bearer_scope="rpc", methods=["GET"])
def get_contact(self, contact_id):
    contact = request.env["res.partner"].browse(contact_id)
    return serialize(contact, ["id", "name"])[0]
```

It answers status 200:

```json
{"success": true, "message": "Operation successful", "data": {"id": 3, "name": "Administrator"}}
```

And status 404 for the deleted contact, without the model and the ids:

```json
{"success": false, "message": "Not found", "data": {}}
```

## Install

The module needs Odoo Community or Enterprise 18.0, 19.0 or 20.0, and no Python packages. Use the branch of your Odoo version.

1. Get the code:

   ```bash
   git clone --branch 20.0 https://github.com/Yosef-AlSabbah/odoo-api-response.git
   ```

2. Add the folder `odoo-api-response` to `addons_path` in your Odoo configuration.
3. Add `"base_api_response"` to `depends` in the manifest of the module that has your controllers. Odoo then
   installs it together with your module.

## A complete example

<!-- example: contacts.py -->
```python
"""List, read and create contacts. This is the example of the README."""

from odoo import http
from odoo.http import request

from odoo.addons.base_api_response import ApiError, StandardResponse, api_route, paginate, serialize

CONTACT_FIELDS = ["id", "name", "email", {"country_id": ["code", "name"]}]


class ContactApi(http.Controller):
    """Contacts, with the rights of the user who owns the API key."""

    @api_route("/api/contacts", auth="bearer", bearer_scope="rpc", methods=["GET"], readonly=True)
    def list_contacts(self):
        """Return one page of contacts: ``?page=2&page_size=20``."""
        return paginate(request.env["res.partner"], [], CONTACT_FIELDS)

    @api_route("/api/contacts/<int:contact_id>", auth="bearer", bearer_scope="rpc", methods=["GET"], readonly=True)
    def get_contact(self, contact_id):
        """Return one contact.

        Searching, unlike browsing, gives the same answer for a contact that
        does not exist and for one the user may not see.
        """
        contact = request.env["res.partner"].search([("id", "=", contact_id)])
        if not contact:
            raise ApiError("Contact not found", status_code=404)
        return serialize(contact, CONTACT_FIELDS)[0]

    @api_route("/api/contacts", auth="bearer", bearer_scope="rpc", methods=["POST"])
    def create_contact(self, name, email=None):
        """Create a contact from a JSON body such as ``{"name": "Azure"}``."""
        if email and "@" not in email:
            raise ApiError("Validation failed", errors={"email": ["Enter a valid e-mail address."]})
        contact = request.env["res.partner"].create({"name": name, "email": email})
        return StandardResponse.success(serialize(contact, CONTACT_FIELDS)[0], "Contact created", status_code=201)
```

To try it, put this controller in your module, create an API key in your user preferences (**Security**, then
**Create API Key**) and call the route:

```bash
curl -H "Authorization: Bearer YOUR_API_KEY" "http://localhost:8069/api/contacts?page_size=2"
```

If the server has several databases, Odoo must know which one to use: set `dbfilter`, or send the
`X-Odoo-Database` header.

## The format

| Key | When | Content |
| --- | --- | --- |
| `success` | always | `true` for status 2xx, `false` for 4xx and 5xx |
| `message` | always | a text for people, translated |
| `data` | always | the result; `{}` for errors and when there is nothing to return |
| `meta` | success, optional | extra information; lists have `meta.pagination` |
| `errors` | error, optional | details, usually lists of texts by field name |
| `code` | error, optional | a name for programs, such as `out_of_stock`, that stays the same when the text changes |

Every answer also has an `X-Request-ID` header. The module takes it over from the request, or creates one, and writes it
to the log next to errors with status 5xx.

### Error codes

Name a code when you raise or return an error, and it is sent:

```python
raise ApiError("This product is out of stock", status_code=409, code="out_of_stock")
```

```json
{"success": false, "message": "This product is out of stock", "code": "out_of_stock", "data": {}}
```

To have a code in every error, turn on **Error codes** in the settings. An error that names none then
gets one by its status, such as `not_found`, `permission_denied` or `server_error`, and `validation_error` for status 400
with `errors`.

### Differences from drf-standardized-responses

The keys are the same. This module differs in these points:

- An invalid `page_size` is answered with status 400. The Django package uses the default size.
- A dictionary that has the keys `success` and `message` is treated as data like any other. The Django package sends it
  as it is, unless `STRICT_ENVELOPE_DETECTION` is on.
- The request id is only in the header, never in `meta`.
- There are no `error_codes` for single fields, no problem details (RFC 9457), and no limit-offset or cursor pagination.
- The names of the keys cannot be changed.

This compares with version 0.1.4 and with the pull requests that were open there in December 2026.

## Public API

Import these from `odoo.addons.base_api_response`. The docstrings describe every argument.

| Name | Use |
| --- | --- |
| `api_route(url, **options)` | declare a route; takes the options of `http.route` except `type`, and adds `auth="api_key"`, `signed`, `callers` and `idempotency` |
| `StandardResponse.success(data, message, meta, status_code, headers)` | choose the message, status or headers |
| `StandardResponse.error(message, errors, status_code, headers, code, keep_changes)` | return an error |
| `ApiError(message, errors, status_code, headers, code)` | raise an error, from any depth; can be subclassed |
| `get_caller()` | the record that calls: a user or any other |
| `set_caller(record, from_header)` | name the caller in your own authentication method |
| `paginate(records, domain, fields, ...)` | search and return one page of records |
| `resolve_page(count, ...)`, `StandardResponse.paginated(data, page)` | page through anything else |
| `sign_request(secret, method, target, body)` | make the headers that sign a request |
| `serialize(records, fields)` | convert records to dictionaries, with only the fields you name |

A controller can return:

- plain data, which becomes `data`;
- a `StandardResponse`;
- any other Odoo response, such as a file, which is sent as it is.

### Arguments

The keys of a JSON object in the request body are passed as arguments, next to those of the query string and the path.
The path wins over the body, and the body wins over the query string. A missing required argument is answered with
status 400:

```json
{"success": false, "message": "Validation failed", "data": {}, "errors": {"name": ["This field is required."]}}
```

The module does not check the type of arguments. Values of the query string are always text.

### Values

| Odoo | JSON |
| --- | --- |
| datetime | `"2025-01-31T08:30:00Z"`, always UTC |
| date | `"2025-01-31"` |
| binary field | base64 text |
| many2one | id or `null`; with `{"country_id": ["code"]}` an object or `null` |
| one2many, many2many | list of ids; with named fields a list of objects |
| empty field | `null`, except boolean fields |
| `Decimal` | text |
| recordset, set, any other object | refused, answered with status 500 and explained in the log |

## Exceptions

Do not catch exceptions to format them. Let them reach Odoo, which rolls back the transaction first.

| Exception | Status | `message` |
| --- | --- | --- |
| `ApiError` | its own, 400 by default | its own |
| `ValidationError` | 400 | "Validation failed", with the text in `errors.non_field_errors` |
| Violated database constraint | 400 | the same, with the message declared on the constraint or a generic one |
| `SessionExpiredException` | 401 | "Authentication required" |
| `AccessDenied` | 401 | its own, or "Access denied" |
| `AccessError` | 403 | "You do not have permission to perform this action" |
| `MissingError` | 404 | "Not found" |
| `UserError`, `RedirectWarning` | 422 | its own |
| Werkzeug exceptions, such as `NotFound` or `Conflict` | their own | their own, or a generic one |
| A write with a read-only API key | 403 | "You do not have permission to perform this action" |
| Wrong HTTP method | 405 | "Method not allowed", with the `Allow` header |
| Concurrent updates, after the retries of Odoo | 503 | "Service temporarily unavailable, please try again" |
| Anything else | 500 | "Internal server error" |

- **What the client does not see.** Odoo writes model names, record ids and user names in the texts of `AccessError` and
  `MissingError`, so those are replaced. The original text and the traceback are in the Odoo log. The text of a
  `UserError` or `ValidationError` is meant for users and is sent as it is.
- **403 and 404 differ.** After `browse()`, a client can tell a hidden record (403) from one that does not exist (404).
  If that matters, search for the record as the example above does.
- **Rollback.** Every answer with an error status discards the database changes of the request, also when the controller
  returns `StandardResponse.error(...)` instead of raising.
- **Keep the changes.** To save something with an error, such as a failed attempt, return it with `keep_changes=True`:

  ```python
  account.failed_attempts += 1
  return StandardResponse.error("Wrong code", status_code=401, keep_changes=True)
  ```

  It has to be returned. An exception, also an `ApiError`, always discards everything.
- **Retry.** When two requests change the same record, Odoo runs the controller again, up to five times. Do not send
  e-mails or call other services before the end of the request.

## Pagination

`paginate()` reads `?page=` and `?page_size=` from the URL:

```json
{
  "success": true,
  "message": "Operation successful",
  "data": [{"id": 11, "name": "Azure Interior"}],
  "meta": {
    "pagination": {
      "count": 25,
      "next": "https://example.com/api/contacts?page=3",
      "previous": "https://example.com/api/contacts",
      "total_pages": 3,
      "current_page": 2,
      "page_size": 10
    }
  }
}
```

- `?page=last` gives the last page. A page that does not exist is answered with status 404.
- A `page_size` above the limit is lowered to the limit. One that is not a positive whole number is answered with
  status 400.
- Records the user may not see are neither listed nor counted.
- The id is added to the sort order, so a record never shows on two pages because of equal values.
- Build the domain in the controller. Never pass on a domain or a sort order that comes from the client.

Behind a proxy, set `proxy_mode = True` in the Odoo configuration so that the links have the public address.

## Choose who calls your API

A caller is any saved record of Odoo: a user, a contact, an employee, a vehicle, a device or a model of your own. It
needs no user account.

| Who calls | `auth` | You write |
| --- | --- | --- |
| a user of Odoo | `"api_key"`, `"bearer"` or `"user"` | nothing |
| a contact, a device or another record, with a key | `"caller_key"`, from the optional module `base_api_response_key` | nothing |
| the same, with your own way to log in | your own, with `set_caller()` | one method |
| a webhook | `"public"` with `signed=your_function` | one function |
| anyone | `"public"` | nothing |

If you only have users, skip this section: they are the caller without any code.

`get_caller()` returns the record, or `None` for an anonymous request. One route for each kind:

<!-- example: callers.py -->
```python
"""Take requests from a user, a contact, a device and a webhook."""

import hmac

from odoo import http

from odoo.addons.base_api_response import api_route, get_caller, paginate, serialize, set_caller


def is_from_shop(request):
    """Check the signature of the shop, and say who the shop is in Odoo."""
    secret = request.env["ir.config_parameter"].sudo().get_str("my_module.shop_secret")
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
```

> **Filter the records yourself.** The access rules of Odoo only know users. For any other caller the code runs as the
> public user, who may read almost nothing, so you need `sudo()`, and `sudo()` sees everything. Always put
> `get_caller()` in the domain, as `contact()` does above, also when the id of a record comes from the client:
>
> ```python
> order = request.env["sale.order"].sudo().search([("id", "=", order_id), ("partner_id", "=", get_caller().id)])
> if not order:
>     raise ApiError("Order not found", status_code=404)
> ```

### Keys for any record

![API keys for contacts, vehicles, devices and other records](base_api_response_key/static/description/banner.png)

The optional module `base_api_response_key` is in the same repository. Add it to `depends` to use `auth="caller_key"`.

- **Create a key** in **Settings > Users & Companies > API Keys of Records**, or in code. It is shown once, and only its
  hash is stored.

  ```python
  keys = env["api.response.key"].sudo()
  key = keys._generate(device, "Gate 3", scope="gates", expiration_date=date)  # scope and date are optional
  keys._keys_of(device)._revoke()  # all keys of the device
  ```

- **The client sends it** in `Authorization: Bearer`, or in `X-API-Key`, except from a page of another website.
- **A scope** limits a key to the routes with the same `bearer_scope`. A key without one opens all `"caller_key"` routes.
- **It stops working** when it is revoked or expires, or when its record is archived or deleted. If the record is taken out
  of the archive, the key works again, so revoke it to end it for good.
- **It opens nothing else in Odoo**, and only administrators manage keys. Code that creates one uses `sudo()`, so check first
  who asks.
- **Last use** is saved at most once an hour.
- `signed=True` works too. In code, the secret is `env["res.users.apikeys"]._signing_secret(key)`.

### Your own way to log in

Write a method of Odoo's usual kind, and name the caller in it:

```python
class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _auth_method_device(cls, routing):
        cls._auth_method_public(routing)
        device = find_device(request.httprequest.headers.get("Authorization"))
        if not device:
            raise ApiError("Signed out", status_code=401, code="signed_out")
        set_caller(device, from_header=True)

    @classmethod
    def _auth_method_user_or_device(cls, routing):
        if request.httprequest.headers.get("Authorization"):
            cls._auth_method_device(routing)
        else:
            cls._auth_method_user(routing)
```

Your routes then use `auth="device"`, or `auth="user_or_device"` to take both.

- `set_caller()` only says who calls. It changes neither the user, nor the company, nor the access rights.
- An `ApiError` reaches the client as you wrote it. Any other exception is answered with "Access denied".
- `from_header=True` says that the secret came in a header. Forms and uploads then need no CSRF token. Leave it out for a
  cookie or `Authorization: Basic`, which browsers send by themselves. A request that runs as the user of a browser
  session always needs the token.
- Store only a hash of a secret, and compare it in constant time. The key module does both.

### Accept only some kinds

Name the models on the route. Others get status 403, and an anonymous request 401:

```python
@api_route("/api/orders", auth="user_or_device", callers=["res.users"], methods=["GET"])
```

To choose once for a whole system, set **Accepted callers** in the settings, or put the value in a data file of your
module:

```xml
<record id="accepted_callers" model="ir.config_parameter">
    <field name="key">base_api_response.callers</field>
    <field name="value">res.users</field>
</record>
```

It applies to all routes that need a login and have no `callers` of their own.

## Settings

Everything works without configuration. To change a default, open **Settings > API** in Odoo. No code, file or restart is
needed, and each database has its own values.

| Option | Default | Meaning | System parameter |
| --- | --- | --- | --- |
| Items per page | 10 | page size when the client asks for none | `default_page_size` |
| Maximum items per page | 100 | largest page size a client can get | `max_page_size` |
| Error codes | off | add a `code` to every error | `error_codes` |
| Require idempotency keys | off | refuse requests that change data without an `Idempotency-Key` | `idempotency_required` |
| Keep idempotency keys | 24 hours | how long a key and its answer are kept | `idempotency_hours` |
| Accepted callers | all | models that can use the routes with a login, such as `res.users, res.partner` | `callers` |
| Maximum age of a signature | 300 seconds | how far the time of a signature may be from the clock of the server | `signature_max_age` |

To set them from a script, for example for a new database, use the system parameters. Their names start with
`base_api_response.`, and a switch takes the text `True`. A number that is not valid is ignored with a warning. The page
sizes you give to `paginate()` win over the settings.

## Authentication

Choose who can call a route with `auth`:

| `auth` | For | The client sends |
| --- | --- | --- |
| `"api_key"` | other systems | an Odoo API key; added by this module |
| `"bearer"` | other systems, and people who open the URL in their browser | an Odoo API key, or the session cookie; Odoo requires `bearer_scope` |
| `"caller_key"` | contacts, devices and other records | a key from the optional module, see [above](#keys-for-any-record) |
| `"user"` | pages of the same site | the session cookie |
| `"public"` | everyone | nothing; the request has the rights of the public user |

### API keys

```python
@api_route("/api/orders", auth="api_key", methods=["GET"])
def list_orders(self):
    return paginate(request.env["sale.order"], [], ["id", "name"])
```

The client sends the key in one of two headers. If both are there, `Authorization` counts.

```bash
curl -H "Authorization: Bearer YOUR_API_KEY" http://localhost:8069/api/orders
curl -H "X-API-Key: YOUR_API_KEY" http://localhost:8069/api/orders
```

The request runs as the owner of the key, with the access rights of that user. For another system, create a user with
only the rights it needs, and create the key as that user. A session cookie is never accepted in place of a key.

These are the API keys of Odoo itself: only their hash is stored, they can expire, and users delete them in their
preferences. A missing key and one that is not valid get status 401 and a `WWW-Authenticate` header:

```json
{"success": false, "message": "The API key is not valid", "data": {}}
```

### Keys for one purpose

An ordinary API key can do everything its owner can, also through the external API of Odoo. To limit a key to some of
your routes, name a scope on them:

```python
@api_route("/api/orders", auth="api_key", bearer_scope="orders", methods=["GET"])
```

Then add the scope to the screen that creates keys:

```python
class ResUsersApikeysDescription(models.TransientModel):
    _inherit = "res.users.apikeys.description"

    scope = fields.Selection(selection_add=[("orders", "Orders API")], ondelete={"orders": "cascade"})
```

Users now choose between **RPC** and **Orders API** when they create a key. A key for `orders` works only on routes with
that scope, and a key for `rpc` does not open them.

Odoo 18 and 19 do not have this choice. The module adds it there, so your code is the same on all three. On those
versions, keys with full access open the routes of every scope.

### Read-only keys

A read-only key gets status 403 when the controller writes. Send it in `Authorization`: in `X-API-Key` it is refused,
because Odoo would not notice that it is read-only.

### Signed requests

For sensitive routes, ask the client to sign each request as well:

```python
@api_route("/api/orders", auth="api_key", signed=True, methods=["POST"])
```

A request that was changed on the way, or that is more than five minutes old, gets status 401 and a `code` that says why:
`signature_required`, `signature_expired` or `signature_invalid`.

The client signs with a signing secret. Odoo shows it once, next to the new key, if a route with `signed=True` is
installed. It is computed from the key and the secret of the database, so it is not stored, someone who only finds the
key cannot sign, and deleting the key ends both. For a key you create in code, use
`env["res.users.apikeys"]._signing_secret(key)`. Signing secrets stop working in a copy of the database.

To call such a route from Python, for example from another Odoo:

```python
from odoo.addons.base_api_response import sign_request

headers = {"X-API-Key": key, **sign_request(secret, "POST", "/api/orders", body)}
```

The same request can be sent again within the five minutes. If that would do harm, take a unique reference in the body and
refuse one you already have. An `Idempotency-Key` does not replace this, because the signature does not cover it. Always use HTTPS: the signature does not hide anything.

A webhook usually has a signature of its own. Give a function that checks it. It receives the request, and works with any
`auth`:

```python
def is_from_shop(request):
    expected = hmac.new(SECRET, request.httprequest.get_data(), "sha256").hexdigest()
    return hmac.compare_digest(expected, request.httprequest.headers.get("X-Shop-Signature", ""))


@api_route("/api/shop/webhook", auth="public", signed=is_from_shop, methods=["POST"])
```

## Idempotency keys

When a request gets no answer, for example after a time-out, the client cannot know whether it was carried out. With an
`Idempotency-Key` it can simply send the request again:

```bash
curl -X POST -H "X-API-Key: YOUR_API_KEY" -H "Idempotency-Key: 0b6e6c0e-6f0a-4d0c-9f43-5b1a4c1f2a77" \
    -H "Content-Type: application/json" -d '{"name": "Azure"}' http://localhost:8069/api/contacts
```

The first request runs. Every repetition with the same key gets the same status and body, with the header
`Idempotency-Replayed: true`, and your controller does not run. The key is optional, and you can require it:

| `idempotency` | Effect |
| --- | --- |
| not given | clients can send a key; anonymous requests ignore it |
| `"optional"` | clients can send a key, also anonymous ones |
| `"required"` | a request without a key gets status 400 |
| `"off"` | the header is ignored |

```python
@api_route("/api/payments", auth="api_key", idempotency="required", methods=["POST"])
```

To require keys on all routes, turn on **Require idempotency keys** in the settings. Routes with `"off"` and
anonymous requests are left out, unless their route says `"optional"` or `"required"`.

- **Which requests.** All methods except `GET`, `HEAD`, `OPTIONS` and `TRACE`.
- **Whose key.** A key belongs to the [caller](#choose-who-calls-your-api), so a user and a device can use the same one.
  All anonymous requests share one owner, and could get the answer of someone else by guessing the key. Allow keys there
  only if the answer is no secret.
- **Errors free the key.** An error saves nothing, so the client can correct the request and use the key again.
- **Kept changes keep the key.** After an error with `keep_changes=True`, a repetition gets the same error and changes
  nothing: a failed attempt is counted once. A new attempt needs a new key.
- **Together or not at all.** The key is saved in the same transaction as your changes. This does not cover what leaves the
  database: an e-mail or a payment that was sent before an error is sent again with the next attempt.
- **Two at the same time.** The second gets status 409 while the first still runs.
- **Files and streams** are not kept. A repetition is not carried out, and gets status 409.
- **What is stored.** The answers are in the database until the key expires, and no user can read them there. The key itself is
  not stored. Use `"off"` for answers that must not be stored, such as passwords.

| Status | `code` | Reason |
| --- | --- | --- |
| 400 | `idempotency_key_required` | the route needs a key |
| 400 | `idempotency_key_invalid` | the key is empty, longer than 255 characters, or has spaces or other than ASCII characters |
| 409 | `idempotency_in_progress` | the first request still runs; see the `Retry-After` header |
| 409 | `idempotency_not_repeatable` | the request was carried out, but the answer was a file or a stream |
| 422 | `idempotency_key_reused` | the key belongs to a request with another method, address or content |

## A guide for the people who call your API

[Calling the API](base_api_response/doc/calling_the_api.md) explains how to get a key, send, repeat and sign requests, and
read answers and errors, with examples in Python, JavaScript and shell. Send it to them, or copy it and put in your own paths.

## CSRF, CORS and rate limits

A request that another website could make a browser send needs the CSRF token of Odoo in `csrf_token`. This concerns
forms and requests without a body or content type. JSON requests, `auth="bearer"`, `auth="api_key"`,
`auth="caller_key"`, signed requests and callers named with `from_header=True` need none.

`cors="*"` works as in any Odoo route, and error answers have the header as well. Set rate limits in your proxy.

## Companies and languages

The module never raises the rights of a request and never changes its company. Requests run with all the companies of the
user, as in any Odoo route. Use `records.with_company(company)` in the controller to choose one.

Messages follow the language Odoo picks: the one of the logged-in user, else the `Accept-Language` header, if that
language is installed. English and Arabic are included.

## Compatibility

| Odoo | Branch | Tested with |
| --- | --- | --- |
| 20.0 Community | `20.0` | Python 3.12, PostgreSQL 16 |
| 19.0 Community | `19.0` | Python 3.12, PostgreSQL 16 |
| 18.0 Community | `18.0` | Python 3.12, PostgreSQL 16 |

The answers are the same on all of them. The module uses nothing that is only in Enterprise.

## Limits

- Only `api_route` routes are formatted. A URL that matches no route gets the usual 404 page of Odoo.
- The module does not change JSON-RPC routes, the external API or the JSON-2 API of Odoo 19 and later.
- Streaming and files are sent as they are, without the format.
- It does not document your routes. There is no OpenAPI output yet.

## Testing

```bash
odoo-bin -d test_db \
    --addons-path=addons,/path/to/odoo-api-response,/path/to/odoo-api-response/.github/test_addons \
    -i test_base_api_response_key --test-tags /test_base_api_response,/test_base_api_response_key --stop-after-init
```

The tests need routes and models of their own, so they are in separate modules in `.github/test_addons`. They are not part
of the app.

CI runs these tests with and without Website, runs Odoo's own HTTP tests with the module installed, and then upgrades
and uninstalls it.

## Roadmap

Ideas, without dates:

- An OpenAPI description of the routes that use `api_route`.
- More languages.

## Contributing

Bug reports, translations and code are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). For questions see
[SUPPORT.md](.github/SUPPORT.md), and for security problems [SECURITY.md](.github/SECURITY.md). Changes are listed in
[CHANGELOG.md](CHANGELOG.md).

## Licence

[LGPL-3.0](LICENSE), which builds on the [GPL-3.0](COPYING). You can use the module from proprietary modules. If you
distribute a changed version of this module itself, share the changes under the same licence.

---

<sub>Copyright (c) 2026 Yousef M. Y. Al Sabbah, LGPL-3 licence. Published by <a href="https://sudoo.sh">Sudoo.sh</a>; support: <a href="mailto:support@sudoo.sh">support@sudoo.sh</a>. Odoo is a trademark of Odoo S.A.</sub>
