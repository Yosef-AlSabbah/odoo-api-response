# Changelog

The changes users will notice, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions start with the Odoo version, for example `19.0.1.0.0`, and the rest follows
[Semantic Versioning](https://semver.org).

## Unreleased

The next release works for any kind of caller, not only for users. Routes for users need no change.

### Added

- `set_caller` and `get_caller`: a contact, a device or any other record can be the caller of a request, without a user account.
- `callers` on a route, and **Accepted callers** in the settings, to accept only some kinds of callers.
- `StandardResponse.error(..., keep_changes=True)` to save changes together with an error, such as a failed attempt.
- `base_api_response_key`, a separate and optional module: API keys for any record, with `auth="caller_key"`.

### Changed

- An idempotency key belongs to the caller, not only to the user. The keys of users stay valid.
- Uploads and forms need no CSRF token when `set_caller(..., from_header=True)` was used.

### Fixed

- Callers without a user account no longer share their idempotency keys, once `set_caller` names them. With
  `idempotency="optional"`, one could get the answer of another.
- An `ApiError` in an authentication method of another module reaches the client with its own message, status, code and
  headers. It was answered with "Access denied".
- The signing secret of a new key is shown in full on a phone.

## 19.0.1.2.0 - 2026-12-27

### Added

- Idempotency keys. A client that sends an `Idempotency-Key` header can repeat a request that changes data: it is carried
  out once, and the repetition gets the first answer.
- `idempotency="required"` to refuse requests without a key on a route, and `idempotency="off"` to ignore the header.
- **Settings > API**: every option of the module on one screen, in English and Arabic. The system parameters stay the same.
- Options to require idempotency keys on all routes, and to choose how long they are kept.

### Changed

- Update the module after you get the new code (`-u base_api_response`), because it has a new table.
- Routes with a user now act on an `Idempotency-Key` that clients already send. Use `idempotency="off"` where you handle
  this header yourself.

## 19.0.1.1.0 - 2026-12-27

### Added

- `auth="api_key"` for routes that need an Odoo API key, in `Authorization: Bearer` or `X-API-Key`. A browser session is
  not accepted.
- `bearer_scope` to limit a route to keys made for it, and the choice of a scope when a user creates a key.
- `signed=True` to accept only signed requests, `sign_request` to make them, and `signed=function` for webhooks.
- A guide for the people who call your API.

### Changed

- The repository holds one module, `base_api_response`. The example moved to the README, and the tests to `.github`.
- The internal files are grouped in `http` and `tools`. Imports from `odoo.addons.base_api_response` stay the same.
- The app is published by Sudoo.sh, with support at support@sudoo.sh.

## 19.0.1.0.0 - 2026-12-25

The first release.

### Added

- `api_route` to declare routes whose answers have the standard format.
- `StandardResponse` and `ApiError` to choose messages, statuses, headers and error details.
- Error answers for the exceptions of Odoo and Werkzeug, without internal details.
- `paginate` and `resolve_page`, with a page size limit that can be set in the system parameters.
- `serialize` to convert records, including related ones, to dictionaries of named fields.
- JSON request bodies as arguments, and an error that names missing arguments.
- Optional error codes for programs.
- `X-Request-ID` header on every answer.
- Arabic translation.
- `base_api_response_example`, a small contacts API.
