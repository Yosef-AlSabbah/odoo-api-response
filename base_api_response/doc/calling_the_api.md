# Calling the API

For people who write a program that reads or sends data to this Odoo system. You need no knowledge of Odoo.

The addresses in this guide are examples. The person who runs the system tells you:

- the address of the system, here `https://odoo.example.com`;
- the paths you can call, and the fields they take and return, here `/api/contacts`;
- whether requests must be signed.

## 1. Get an API key

A key belongs to a user, and your program can see and do what that user can.

1. Log in to Odoo and open your user preferences, then **Security**.
2. Click the button that adds an API key (its name depends on the version of Odoo), and confirm your password.
3. Enter what the key is for and how long it is valid. If there is a choice of access, take the one for this API.
4. Copy the key. If a **signing secret** is shown, copy it too. Neither is shown again.

Keep both like passwords: on your server, never in a web page, a mobile app or a repository. To stop a key, delete it on
the same screen.

## 2. Get data

Send the key with every request:

```bash
curl -H "X-API-Key: $API_KEY" "https://odoo.example.com/api/contacts?page_size=2"
```

`Authorization: Bearer $API_KEY` works as well. A read-only key of Odoo 20 must be sent that way.

If the system has several databases, you may also need the header `X-Odoo-Database: name`. Ask for the name.

## 3. Send data

Send JSON, and say so in `Content-Type`:

```bash
curl -X POST -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
    -d '{"name": "Azure"}' https://odoo.example.com/api/contacts
```

## 4. Read the answer

Every answer is JSON and has the same keys. Look at `success`, or at the HTTP status: they always agree.

```json
{"success": true, "message": "Contact created", "data": {"id": 7, "name": "Azure"}}
```

```json
{
  "success": false,
  "message": "Validation failed",
  "data": {},
  "errors": {"name": ["This field is required."]}
}
```

| Key | Content |
| --- | --- |
| `success` | `true` or `false` |
| `message` | a sentence for people; it can change and depends on the language |
| `data` | what you asked for; `{}` when there is nothing |
| `meta` | more information, such as the pages of a list; not always there |
| `errors` | what is wrong, by field name; not always there |
| `code` | a fixed name of the error for your program; not always there |

Dates look like `2025-01-31`, and times like `2025-01-31T08:30:00Z`, always in UTC. An empty field is `null`. New keys can
be added later, so ignore the ones you do not know.

### Lists

A list comes in pages. Follow `meta.pagination.next` until it is `null`:

```json
"meta": {
  "pagination": {
    "count": 25, "next": "https://odoo.example.com/api/contacts?page=3", "previous": "https://odoo.example.com/api/contacts",
    "total_pages": 3, "current_page": 2, "page_size": 10
  }
}
```

Choose the size with `?page_size=50`. The system has a maximum, usually 100.

### Errors

| Status | Meaning | What to do |
| --- | --- | --- |
| 400 | the request is not right | read `errors` and correct it |
| 401 | the key or the signature is missing or not valid | check the key, its expiry date and the signature |
| 403 | the user of the key may not do this | ask for the right |
| 404 | there is no such record or page | |
| 405 | the path does not take this method | see the `Allow` header |
| 409, 422 | the request is clear, but not possible now | show `message` to a person |
| 429 | too many requests | wait, then try again |
| 500 | a fault in the system | report it with the request id |
| 503 | the system is busy | try again after a few seconds |

Nothing is saved when the answer is an error. If you get no answer at all, for example after a time-out, the data may have
been saved: check before you send it again.

Every answer has the header `X-Request-ID`. Quote it when you report a problem. You can also send your own.

## 5. Sign requests, if the system asks for it

The signature proves that the request comes from you and was not changed on the way. Without one, a path that needs it
answers status 401 with `"code": "signature_required"`.

Send two more headers, next to the key:

| Header | Value |
| --- | --- |
| `X-Signature-Timestamp` | the time now, in seconds since 1970 |
| `X-Signature` | the HMAC-SHA256 of the text below in hexadecimal, with the signing secret as the key |

The text has four lines, joined by a line feed (`\n`), without one at the end:

1. the same time as in the header;
2. the method in capitals, such as `POST`;
3. the path with the query string, exactly as you send it, such as `/api/contacts?page=2`, without `https://` and the host;
4. the SHA-256 of the body in hexadecimal. For a request without a body, use the SHA-256 of an empty text.

### Python

```python
import hashlib, hmac, json, time
import requests

HOST = "https://odoo.example.com"


def call(method, path, data=None):
    body = json.dumps(data).encode() if data is not None else b""
    timestamp = str(int(time.time()))
    text = "\n".join([timestamp, method, path, hashlib.sha256(body).hexdigest()])
    headers = {
        "X-API-Key": API_KEY,
        "X-Signature-Timestamp": timestamp,
        "X-Signature": hmac.new(SIGNING_SECRET.encode(), text.encode(), hashlib.sha256).hexdigest(),
        "Content-Type": "application/json",
    }
    return requests.request(method, HOST + path, data=body, headers=headers, timeout=30).json()


call("POST", "/api/contacts", {"name": "Azure"})
```

### JavaScript (Node.js)

```js
import { createHash, createHmac } from "node:crypto";

async function call(method, path, data) {
  const body = data === undefined ? "" : JSON.stringify(data);
  const timestamp = String(Math.floor(Date.now() / 1000));
  const text = [timestamp, method, path, createHash("sha256").update(body).digest("hex")].join("\n");
  const response = await fetch("https://odoo.example.com" + path, {
    method,
    body: body || undefined,
    headers: {
      "X-API-Key": API_KEY,
      "X-Signature-Timestamp": timestamp,
      "X-Signature": createHmac("sha256", SIGNING_SECRET).update(text).digest("hex"),
      "Content-Type": "application/json",
    },
  });
  return response.json();
}
```

### Shell

```bash
body='{"name": "Azure"}'
timestamp=$(date +%s)
hash=$(printf '%s' "$body" | openssl dgst -sha256 -r | cut -d' ' -f1)
signature=$(printf '%s\n%s\n%s\n%s' "$timestamp" POST /api/contacts "$hash" |
    openssl dgst -sha256 -hmac "$SIGNING_SECRET" -r | cut -d' ' -f1)
curl -X POST -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
    -H "X-Signature-Timestamp: $timestamp" -H "X-Signature: $signature" \
    -d "$body" https://odoo.example.com/api/contacts
```

### Check your code

With these values:

| | |
| --- | --- |
| signing secret | `my-signing-secret` |
| time | `1800000000` |
| method and path | `POST` `/api/contacts?a=1` |
| body | `{"name": "Azure"}` |

the signature must be `23818dd7c0994a783943bebb19bf3b13e9e1d2a8d436f83f40c1e5fe8fb5100a`.

### When it is refused

| `code` | Reason |
| --- | --- |
| `signature_required` | one of the two headers is missing |
| `signature_expired` | the time differs too much from the clock of the system, usually by more than five minutes; sign again for every attempt, and check your clock |
| `signature_invalid` | the text or the secret is not the same. Most often the body was formatted again after it was signed, or the query string was written differently |
