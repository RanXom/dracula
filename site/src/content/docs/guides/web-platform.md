---
title: Static files, cookies & forms
description: StaticFiles, cookie helpers, bounded forms/multipart, temp uploads and conditional caching.
---

The web platform helpers cover static assets and the common request/response
features of small web apps while keeping IO out of pure `App<S>` handlers.
TLS, HTTP/2 and server response compression are intentionally proxy-only; see
[Limits & compatibility](/reference/limits/).

## Static files

Static serving needs `std.sys.Fs`, so it runs on the `http.Exchange` streaming
bridge rather than inside pure `App<S>` handlers. Register `StaticFiles` as an
Exchange layer and provide the streaming services:

```blood
let root = std.path.OsPath.from_str("public")
provide {
    std.sys.Host,
    http.Ticker.None, http.SseHub.None, http.WorkerLane.None, http.PipeLane.None,
    dracula.StaticFiles(move root, dracula.StaticOptions {
        cache_control: Option.Some("public, max-age=60"),
        max_file_bytes: 16_777_216u64,
        symlinks: dracula.StaticSymlinks.Forbid,
    }),
} {
    dracula.serve_streaming()?
}
```

- `StaticFiles` registers `GET /` and `GET /*path`; HEAD fallback and 405 `Allow`
  come from `pkg/http`.
- `StaticOptions` maps `index` (default `index.html`), `cache_control`,
  `symlinks` (`Forbid` default or `WithinRoot`), `redirect_trailing_slash`,
  `max_file_bytes` (16 MiB default, `413` above), `nosniff` and
  `sniff_content_type`.
- `dracula.static_file(root, relative_path, req, options)` wraps `pkg/http`'s
  `serve_file` for custom Exchange layers and URL prefixes.
- Files serve with ETag/Last-Modified, byte ranges (`206`/`416`),
  `If-Match`/`If-None-Match`/`If-Modified-Since` (`304`/`412`), HEAD and
  `Cache-Control`; CR/LF in `cache_control` is dropped by `pkg/http`.
- Traversal, encoded dots/slashes, NUL/control bytes, bad index names and symlink
  escapes return `404`. `root` must be a trusted directory tree: `std.sys.Fs`
  lacks handle-relative `open_at`, so symlink policies cannot defeat a concurrent
  directory swap by an untrusted writer.

## Cookies

Pure `Ctx` helpers parse and emit cookies; nothing is written to disk or traps on
malformed input.

- `c.cookie(name) -> Option<str>` returns the first RFC 6265 pair.
- `c.set_cookie(name, value, CookieOptions { http_only=true, secure=true,
  same_site=SameSite.Lax, path="/", max_age=None }) -> bool` appends a validated
  `Set-Cookie`; repeated calls preserve order.
- `c.clear_cookie(name, path = "/") -> bool` appends an expired cookie
  (`Max-Age=0`).
- Limits: name 64 bytes, value 4096, path 512. CR/LF/control bytes and `;` are
  rejected; `SameSite=None` requires `Secure`.
- Signed/encrypted cookies are not built in because Blood's crypto is pre-alpha
  and unaudited. Inject a `CookieSigner` service (`sign`/`verify`) in an
  effectful layer or sign at a trusted proxy.

## Forms and multipart

Both parsers are bounded and in-memory; malformed input maps to `FormError`.

```blood
let form = c.form(dracula.FormLimits.default())?
let upload = c.multipart(dracula.MultipartLimits {
    max_parts: 32, max_headers: 16, max_header_bytes: 4096,
    max_field_bytes: 16_384, max_file_bytes: 1_048_576,
    max_body_bytes: 1_048_576, max_filename_bytes: 255,
})?
```

- `FormLimits`: `max_fields=128`, `max_field_bytes=16_384`,
  `max_body_bytes=1_048_576`. `FormData` uses first-wins lookup with
  `get`/`get_all`.
- `MultipartLimits` defaults match the example above. `MultipartForm` returns
  `fields` and `UploadFile` parts (`field`, `filename`, `content_type`, `bytes`).
- `FormError` maps malformed syntax/invalid UTF-8 to `400`, wrong media type to
  `415`, and field/part/body limit overflows to `413`.
- Strict multipart parsing rejects malformed boundaries, folded or duplicate
  headers, path separators/control bytes in filenames and truncated bodies.
- The pure parser creates **no temp files**. For disk spooling, use the linear
  `TempUpload` handle:

```blood
let handle = dracula.TempUpload.create(dir, name, bytes)?
defer dracula.TempUpload.cleanup(move handle) ?? ()
```

`TempUpload.create` writes a new exclusive file (`O_EXCL`); `cleanup` closes and
removes it. The compiler requires consuming the linear handle. `pkg/http`'s
`BodyPlan.Spool` is not produced yet; applications choose explicit spooling when
needed.

## Conditional requests and caching

Pure `Ctx` helpers set validated cache headers and answer conditional requests:

```blood
c.set_etag("\"v1\"")
c.set_last_modified(1_700_000_000u64)
c.set_cache_control("public, max-age=60")
if c.apply_conditional("\"v1\"") { return }
c.text(200, "body\n")
```

- `c.set_etag(tag)`, `c.set_last_modified(ts)`, `c.set_cache_control(value)`
  and `c.set_cache_policy(CacheControl { ... })` validate and set pending
  headers.
- `CacheControl.format()` builds `public`/`private`/`no-store`/`no-cache`/
  `must-revalidate`/`immutable`/`max-age`/`s-maxage` directives.
- `c.not_modified(etag, modified = None) -> bool` evaluates
  `If-None-Match`/`If-Modified-Since`.
- `c.apply_conditional(etag, modified = None) -> bool` sets validators and
  answers `304`/`412` using `pkg/http` rules for GET/HEAD, leaving pending
  headers intact. Returns `true` when it answered the request.
- Static files keep `pkg/http`'s stronger full precondition/range handling.
