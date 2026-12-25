# Security

## Supported versions

| Branch | Security fixes |
| --- | --- |
| `20.0` | yes |
| `19.0` | yes |
| `18.0` | yes |

Only the latest version of each branch gets fixes.

## Report a problem

Please do not open a public issue. Use the
[private report form](https://github.com/Yosef-AlSabbah/odoo-standardized-responses/security/advisories/new). Only the
maintainers can read it.

Include the versions of Odoo and of the module, a small controller that shows the problem, the request and the answer.
Remove real data and API keys.

## What happens next

This project is maintained in spare time. The aim is to:

- answer within 7 days;
- say within 14 days whether it is a security problem, and what the plan is;
- publish a fix and an advisory within 90 days, and earlier for serious problems.

You are named in the advisory if you wish. Please keep the problem private until the fix is out.

## Scope

In scope is everything in the `base_api_response` module, for example:

- answers that show tracebacks, model names, record ids or other internal details that the controller did not send;
- records or fields that are sent although the user may not read them;
- database changes that stay after an answer with an error status;
- a way around the CSRF check;
- an effect on routes that do not use the module.

Out of scope:

- problems of Odoo itself: [report them to Odoo](https://www.odoo.com/security-report);
- controllers of other modules, for example ones that pass on a search domain from the client;
- `base_api_response_example` and `test_base_api_response`, which are not for production.
