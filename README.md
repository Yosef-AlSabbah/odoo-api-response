# Odoo Standardized Responses

[![CI](https://github.com/Yosef-AlSabbah/odoo-standardized-responses/actions/workflows/ci.yml/badge.svg?branch=20.0)](https://github.com/Yosef-AlSabbah/odoo-standardized-responses/actions/workflows/ci.yml?query=branch%3A20.0)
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
   git clone --branch 20.0 https://github.com/Yosef-AlSabbah/odoo-standardized-responses.git
   ```

2. Add the folder `odoo-standardized-responses` to `addons_path` in your Odoo configuration.
3. Add `"base_api_response"` to `depends` in the manifest of the module that has your controllers. Odoo then
   installs it together with your module.

The repository also has `base_api_response_example`, which is the example below, and
`test_base_api_response`, which holds the tests. Do not install those two in production.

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

To try it, install `base_api_response_example`, create an API key in your user preferences (**Security**, then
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

To have a code in every error, turn on the setting `base_api_response.error_codes`. An error that names none then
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
| `api_route(url, **options)` | declare a route; takes the options of `http.route` except `type` |
| `StandardResponse.success(data, message, meta, status_code, headers)` | choose the message, status or headers |
| `StandardResponse.error(message, errors, status_code, headers, code)` | return an error |
| `ApiError(message, errors, status_code, headers, code)` | raise an error, from any depth; can be subclassed |
| `paginate(records, domain, fields, ...)` | search and return one page of records |
| `resolve_page(count, ...)`, `StandardResponse.paginated(data, page)` | page through anything else |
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

## Settings

There is nothing to configure. To change a default, turn on the developer mode and create these under
**Settings > Technical > System Parameters**. An argument of `paginate()` wins over the page sizes, and a page size that is not valid is ignored with a warning.

| System parameter | Default | Meaning |
| --- | --- | --- |
| `base_api_response.default_page_size` | 10 | page size when the client asks for none |
| `base_api_response.max_page_size` | 100 | largest page size a client can get |
| `base_api_response.error_codes` | off | `True` adds a `code` to every error |

## Authentication, CSRF, CORS and rate limits

The module adds no login method. Use what Odoo offers in `auth`:

- `auth="bearer"` for other systems: the client sends an Odoo API key, and the request runs as the owner of the key.
  Odoo 20 requires `bearer_scope` as well. `"rpc"` accepts the keys that users create in their preferences. A read-only key
  gets status 403 when the controller writes.
- `auth="user"` for pages of the same site, with the session cookie.
- `auth="public"` for everyone, with the rights of the public user.

A request that another website could make a browser send needs the CSRF token of Odoo in `csrf_token`. This concerns
forms and requests without a body or content type. JSON requests and `auth="bearer"` need none. For a webhook that sends
a form, set `csrf=False` and check the signature of the sender yourself.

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

The answers are the same on all of them. The module uses nothing that is only in Enterprise, and has not been tested with it.

## Limits

- Only `api_route` routes are formatted. A URL that matches no route gets the usual 404 page of Odoo.
- The module does not change JSON-RPC routes, the external API or the JSON-2 API of Odoo 19 and later.
- Streaming and files are sent as they are, without the format.
- It does not document your routes. There is no OpenAPI output yet.

## Testing

```bash
odoo-bin -d test_db --addons-path=addons,/path/to/odoo-standardized-responses \
    -i test_base_api_response,base_api_response_example \
    --test-tags /test_base_api_response,/base_api_response_example --stop-after-init
```

CI runs these tests with and without Website, runs Odoo's own HTTP tests with the module installed, and then upgrades
and uninstalls it.

## Roadmap

Ideas, without dates:

- An OpenAPI description of the routes that use `api_route`.
- More languages.

## Contributing

Bug reports, translations and code are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). For questions see
[SUPPORT.md](SUPPORT.md), and for security problems [SECURITY.md](SECURITY.md). Changes are listed in
[CHANGELOG.md](CHANGELOG.md).

## Licence

[LGPL-3.0](LICENSE), which builds on the [GPL-3.0](COPYING). You can use the module from proprietary modules. If you
distribute a changed version of this module itself, share the changes under the same licence.
