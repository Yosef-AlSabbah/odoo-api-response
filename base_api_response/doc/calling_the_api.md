# Calling the API

For people who write a program that reads or sends data to this Odoo system. You need no knowledge of Odoo.

The addresses in this guide are examples. The person who runs the system tells you:

- the address of the system, here `https://odoo.example.com`;
- the paths you can call, and the fields they take and return, here `/api/contacts`;
- whether requests need an idempotency key, or must be signed.

## 1. Get an API key

There are two kinds of keys, and you use them in the same way:

- **A key of a user.** Your program can see and do what that user can. You make it yourself, as below.
- **A key of something else**, such as a customer, a vehicle or a device. It needs no user account and only opens some
  paths. The person who runs the system gives it to you, or your app gets it when you log in there.

To make a key of a user:

1. Log in to Odoo and open your user preferences, then **Security**.
2. Click the button that adds an API key (its name depends on the version of Odoo), and confirm your password.
3. Enter what the key is for and how long it is valid. If there is a choice of access, take the one for this API.
4. Copy the key. If a **signing secret** is shown, copy it too. Neither is shown again.

Keep both like passwords: on your server, never in a web page, a mobile app or a repository. Only a key that belongs to
one customer or device may be stored on that phone or device. To stop a key of a user, delete it on the same screen. To
stop another one, ask the person who runs the system.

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

### Send it again safely

If you get no answer, for example after a time-out, you cannot know whether your data was saved. Give each request that
changes data a key of its own, and you can send it again without doing it twice:

```bash
curl -X POST -H "X-API-Key: $API_KEY" -H "Idempotency-Key: 0b6e6c0e-6f0a-4d0c-9f43-5b1a4c1f2a77" \
    -H "Content-Type: application/json" -d '{"name": "Azure"}' https://odoo.example.com/api/contacts
```

1. Make a new random key for each new thing you want to do, such as a UUID, and save it with your data.
2. If there is no answer, send the same request with the **same key**.
3. You get the answer of the first request. The header `Idempotency-Replayed: true` tells you that it is a repetition.

```python
import time, uuid
import requests


def create_contact(data, key, attempts=5):
    headers = {"X-API-Key": API_KEY, "Idempotency-Key": key}
    for attempt in range(attempts):
        try:
            response = requests.post("https://odoo.example.com/api/contacts", json=data, headers=headers, timeout=30)
            if response.status_code != 503 and response.json().get("code") != "idempotency_in_progress":
                return response.json()
        except requests.RequestException:
            pass
        time.sleep(2**attempt)
    raise RuntimeError("No answer. Try again later with the same key.")


key = str(uuid.uuid4())  # save it before you call
create_contact({"name": "Azure"}, key)
```

A key works for one day, unless the system has another limit. It has up to 255 letters, digits and signs, without spaces.
After an error you can correct the request and use the key again. If the answer has `Idempotency-Replayed: true`, the
error itself was saved, for example a wrong code that counts as an attempt: use a new key to try again. Some paths refuse requests without a key, and a path that
needs no login may ignore it: ask the person who runs the system.

| `code` | Meaning | What to do |
| --- | --- | --- |
| `idempotency_key_required` | the path needs a key | send one |
| `idempotency_key_invalid` | the key is empty, too long or has other characters | use a UUID |
| `idempotency_in_progress` | your first request still runs | wait a second, then send it again |
| `idempotency_key_reused` | you used the key for a different request | use a new key |
| `idempotency_not_repeatable` | the request was carried out, but its answer was not kept | read the data to see the result |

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
| 403 | the owner of the key may not do this, or is of a kind that the path does not accept | ask for the right |
| 404 | there is no such record or page | |
| 405 | the path does not take this method | see the `Allow` header |
| 409, 422 | the request is clear, but not possible now | show `message` to a person |
| 429 | too many requests | wait, then try again |
| 500 | a fault in the system | report it with the request id |
| 503 | the system is busy | try again after a few seconds |

What you sent is not saved when the answer is an error. If you get no answer at all, for example after a time-out, the data may have
been saved: send the request again with the same [idempotency key](#send-it-again-safely), or check first.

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
