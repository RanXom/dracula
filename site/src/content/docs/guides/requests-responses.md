---
title: Requests & responses
description: Read params, query strings, headers, bodies and write text, JSON, HTML, redirects and headers.
---

`dracula.Ctx<S>` is the per-request view. It borrows the request, exposes shared
state and collects response status, body and pending headers. Parsing stays
bounded and lossy where needed — malformed input never traps.

## Request readers

| Method | Result | Notes |
|---|---|---|
| `c.method()` | `Method` | Parsed HTTP method. |
| `c.pattern()` | `str` | Matched route template, or `""` for unmatched. |
| `c.path()` | `str` | Raw path as lossy UTF-8. Do not use for access decisions. |
| `c.now_ms` | `u64` | Monotonic milliseconds captured at dispatch start. |
| `c.request_id()` | `str` | Request ID set by `serve_ops`; `""` otherwise. |
| `c.client_ip()` | `Option<str>` | Validated forwarded client IP under configured hop trust. |
| `c.forwarded_proto()` | `Option<str>` | Validated `"http"` or `"https"` under trust. |
| `c.forwarded_host()` | `Option<str>` | Validated forwarded host under trust. |
| `c.timeout_ms()` | `u64` | Cooperative route timeout budget; `0` means none. |
| `c.deadline_ms()` | `Option<u64>` | Monotonic deadline when a timeout is set. |
| `c.timed_out()` | `bool` | Whether the cooperative deadline has passed. |
| `c.param(name)` | `Option<str>` | Decoded path parameter. Invalid escapes/UTF-8 yield `None`. |
| `c.param_u64(name)` | `Option<u64>` | Decimal digits only; overflow or junk yields `None`. |
| `c.query(name)` | `Option<str>` | First matching query value; `%XX` and `+` decoded. |
| `c.query_u64(name)` | `Option<u64>` | Decimal parse of `c.query(name)`. |
| `c.header(name)` | `Option<str>` | First header, ASCII case-insensitive, trimmed, valid UTF-8. |
| `c.bearer()` | `Option<str>` | Token from `Authorization: Bearer ...`. |
| `c.cookie(name)` | `Option<str>` | First matching RFC 6265 cookie value. |
| `c.body_bytes()` | `[u8]` | Borrowed body view valid while `c` lives. |
| `c.body_text()` | `Option<str>` | Owned UTF-8 body; `None` for binary or invalid UTF-8. |
| `let v: T = c.body_json()?` | `T fails { BadJson }` | Decodes JSON with `std.Json`; annotate `T`. |
| `c.form(limits = FormLimits.default())` | `FormData fails { FormError }` | Bounded urlencoded form parser. |
| `c.multipart(limits = MultipartLimits.default())` | `MultipartForm fails { FormError }` | Strict bounded multipart parser. |
| `c.not_modified(etag, modified = None)` | `bool` | Conditional GET/HEAD check. |
| `c.apply_conditional(etag, modified = None)` | `bool` | Sets validators and answers `304`/`412`. |

Parsing rules:

- Parameters map names from the matched route pattern to `pkg/http`'s parameter
  slots; query parsing walks `&`-separated pairs on demand with no map
  allocation unless requested.
- Malformed `%` escapes and invalid UTF-8 are rejected, never trapped.
- `c.now_ms` uses one clock read per request. Use `std.perf.now_ns()` for later
  timestamps inside middleware.
- Body helpers operate on the request body already admitted under
  `Config.max_body` by `pkg/http` (default 1 MiB).

## Response writers

| Method | Effect |
|---|---|
| `c.text(status, move body)` | `text/plain; charset=utf-8` |
| `c.html(status, move body)` | `text/html; charset=utf-8` |
| `c.json<T: std.Json>(status, value)` | JSON body with `application/json` |
| `c.bytes(status, content_type, move body)` | Raw `Vec<u8>` body with the content type |
| `c.empty(status)` | Empty body, status line only where HTTP allows |
| `c.no_content()` | `204 No Content` |
| `c.redirect(location)` | `302 Found`, `Location`, empty body |
| `c.redirect_permanent(location)` | `308 Permanent Redirect`, `Location`, empty body |
| `c.set_header(name, value)` | Replace a validated header; returns `bool` |
| `c.add_header(name, value)` | Append a repeated header; returns `bool` |
| `c.set_cookie(name, value, options)` | Append validated `Set-Cookie`; returns `bool` |
| `c.clear_cookie(name, path = "/")` | Append expired `Set-Cookie`; returns `bool` |
| `c.set_etag(tag)` / `c.set_last_modified(ts)` | Validate and set validators; return `bool` |
| `c.set_cache_control(value)` / `c.set_cache_policy(cc)` | Validate and set `Cache-Control`; return `bool` |

Headers set before or after a body helper survive: `Ctx` collects pending
headers in a validated `http.HeaderBuf` and dispatch applies them to the final
response before serialization. Invalid names/values, framing headers and
hop-by-hop headers make the setter return `false` and leave the response
unchanged.

- An explicit `c.set_header("Content-Type", value)` wins over the body helper's
  default regardless of call order.
- `HEAD` runs the normal handler and serializes the headers only; `Content-Length`
  reflects what `GET` would send.
- `c.res` is the raw `http.Response` escape hatch for direct `pkg/http` users;
  reaching fields may require depending on `http` directly.
- Streaming responses, SSE and upgrades run on the Exchange bridge rather than
  through `Ctx`; see [Streaming & real-time](/guides/streaming/).

Cookies, forms, multipart uploads and conditional caching have their own limits
and helpers on [Static files, cookies & forms](/guides/web-platform/).
