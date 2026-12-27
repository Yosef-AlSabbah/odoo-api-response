# Contributing

Thank you for helping. This page says what to do before, during and after a change.

## Before you start

- Look for an [open issue](https://github.com/Yosef-AlSabbah/odoo-api-response/issues) about the same thing.
- For anything larger than a small fix, open an issue first, so that nobody works for nothing.
- By taking part you agree to the [Code of Conduct](.github/CODE_OF_CONDUCT.md).

| You want to | Do this |
| --- | --- |
| Ask a question | Read [SUPPORT.md](.github/SUPPORT.md) |
| Report a bug | Open a [bug report](https://github.com/Yosef-AlSabbah/odoo-api-response/issues/new?template=bug_report.yml) |
| Suggest a feature | Open a [feature request](https://github.com/Yosef-AlSabbah/odoo-api-response/issues/new?template=feature_request.yml) |
| Report a security problem | Do not open an issue. Read [SECURITY.md](.github/SECURITY.md) |
| Fix a bug or the documentation | Open a pull request to `19.0` |
| Add a translation | See [Translations](#translations) |

## Setup

You need Git, Python 3.12, PostgreSQL and the
[source code of Odoo](https://www.odoo.com/documentation/19.0/administration/on_premise/source.html).

```bash
git clone --branch 19.0 https://github.com/YOUR_NAME/odoo-api-response.git
cd odoo-api-response
pip install -r .github/requirements-dev.txt
pre-commit install
```

## Checks before pushing

```bash
pre-commit run --all-files
```

This runs ruff, `pylint-odoo` and a check that the examples in the README are the code of
`contacts.py` and `callers.py` in `.github/test_addons`. If you change one, copy it to the other place.

CI also runs CodeQL, a review of new dependencies and `pip-audit`. Do not write about a vulnerability in a public issue or
pull request: read [SECURITY.md](.github/SECURITY.md).

## Testing

Run this from the folder of Odoo, with a new database name:

```bash
./odoo-bin -d test_db \
    --addons-path=addons,/path/to/odoo-api-response,/path/to/odoo-api-response/.github/test_addons \
    -i test_base_api_response_key --test-tags /test_base_api_response,/test_base_api_response_key --stop-after-init
```

Each module has a test module of its own in `.github/test_addons`, because the tests need routes and models.
The tests of a behaviour go in its `tests` folder, and the routes they call in `controllers/main.py`. A bug fix needs a test that fails without it.

## Where things are

| Folder of `base_api_response` | Content |
| --- | --- |
| `__init__.py` | the public API: the only names other modules import |
| `http` | what happens to a request: declare the route, authenticate, call it, answer, describe errors, page through records |
| `tools` | helpers that know nothing about routes: convert values to JSON, read settings, translate |
| `models`, `wizard`, `views` | extensions of Odoo models and screens |
| `doc` | the guide for people who call an API |

`tools` never imports from `http`.

`base_api_response_key` is a separate, optional module with API keys for any record. `base_api_response` never depends on it.

## Rules of the code

- Routes that did not opt in must behave exactly as without the module. `test_isolation.py` checks it.
- Do not catch exceptions around the controller. Odoo needs them for the rollback and the retry.
- The format follows [drf-standardized-responses](https://github.com/Yosef-AlSabbah/drf-standardized-responses). Do not
  remove or rename a key. A new key must be optional.
- Never send the text of an unexpected error, a model name or a record id that the controller did not choose to send.
- Give every public module, class and function a docstring: what it does, the parameters, the return value, the
  exceptions, and an example where it helps. Comments say why, not what.
- Write messages for clients in English with `_lt("...")`, so that they can be translated.
- Copy no code from Odoo Enterprise or from modules whose licence does not allow it.
- Add a line to `CHANGELOG.md` under "Unreleased" when users will notice the change.

## Translations

The texts are in `base_api_response/i18n/base_api_response.pot`. Copy it to `xx.po`, where `xx` is the language
code, and fill in the `msgstr` lines. When a text in the code changes, export the template again on Odoo 19:

```bash
./odoo-bin i18n export -c odoo.conf -d test_db base_api_response
```

## Branches and versions

There is one branch per Odoo version, and `19.0` is the main one. Work on `19.0` first. A maintainer then applies the
change to `20.0` and `18.0`, or you can offer that in more pull requests.

The code of both modules is the same on `19.0` and `18.0`, apart from the version in the manifest and two details of the keys. The other
differences between those two are:

| | `19.0` | `18.0` |
| --- | --- | --- |
| Route type of JSON-RPC, in the tests | `type="jsonrpc"` | `type="json"` |
| SQL constraints, in the tests | `models.Constraint` | `_sql_constraints` |
| Index on the owner of a key | `models.Index` | `index=True` on `res_id` |
| Last use of a key, in tests of read-only routes | tried, and refused by Odoo | skipped, because Odoo would hang |
| Names of the Odoo version and of the API key button in the README | Odoo 19 | Odoo 18 |
| CI | Odoo 19.0 | Odoo 18.0, where `--without-demo` takes `all` and the module `auth_timeout` does not exist |

Odoo 20 changed what the module builds on, so `20.0` also differs in the code:

| | `20.0` | `19.0` |
| --- | --- | --- |
| Imports | `odoo.http.dispatcher`, `odoo.http.router`, `odoo.http.session`, `odoo.sql_db` | `odoo.http`, `odoo.service.model` |
| System parameters | `get_str()` | `get_param()` |
| Binary fields | `BinaryValue`, and a dictionary from `read()` | base64 text |
| `auth="bearer"` | needs `bearer_scope`, and API keys can be read-only | |
| Scope of an API key | chosen on the screen of Odoo | `wizard/res_users_apikeys_description.py` and its view add the choice |
| Access rights | `ir.access.csv` | `ir.model.access.csv` and record rules |
| Authentication methods | take `routing` | take no argument |
| Window that shows a new key | a `Model` without a table | an `AbstractModel` |
| New keys for records | `new_api_key()` | `secrets.token_hex()` |

Versions look like `19.0.1.2.3`: the Odoo version, then major, minor and patch. A change to the format that can break a
client is a major version.

## Pull requests

- Keep one subject per pull request, and explain why the change is needed.
- Sign off your commits with `git commit -s`. This certifies the
  [Developer Certificate of Origin](https://developercertificate.org): that you wrote the change or may submit it.
- All checks must pass. A maintainer reviews and merges.

## Releasing

For maintainers. Do this on `19.0` first, then on `20.0` and `18.0` with the version of that branch.

1. Run `pre-commit autoupdate`, merge the open Dependabot updates, and check that CI passes on the branch.
2. In a pull request, set the version in the `__manifest__.py` of each module that changed. In `CHANGELOG.md`, replace
   "Unreleased" with the version and the date, and remove the sentence about the coming release.
3. After the merge, tag the commit and push the tag:

   ```bash
   git switch 19.0 && git pull
   git tag -a 19.0.1.0.0 -m "19.0.1.0.0"
   git push origin 19.0.1.0.0
   ```

4. On GitHub, create a release from the tag and paste the section of the changelog.
5. On the Odoo Apps store, submit the repository with its branch. Publish only `base_api_response` and
   `base_api_response_key`: the test modules are for developers. Check the store pages, which come from
   `static/description/index.html` of each module.

## Licence of contributions

There is no contributor licence agreement. You keep the copyright of your work, and it is published under the licence of
the project, [LGPL-3.0](LICENSE).
