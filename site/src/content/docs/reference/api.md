---
title: API reference
description: Complete Dracula public API, types, helpers, limits and escape hatches.
---

This reference covers the public surface through v0.8.0: the pure `App<S>` core, effectful `http.App` bridge, route composition, streaming bridge, worker/shard/supervisor helpers, operations server, web platform helpers and contracts/tooling. Names and signatures match the code at tag `v0.8.0`; compiler-driven spellings are noted inline (`body_json` inference and `defer App.close` in tests).

## Hello server

```blood
namespace hello

struct State { hits: u64 }

fn home(mut c: dracula.Ctx<State>) {
    let n = std.sync.Shared.with_mutex(c.state, { mut s => { s.hits += 1; s.hits } })
    c.text(200, "hello $n\n")
}

pub fn main() fails { std.sys.IoError, dracula.BuildError } {
    provide { std.sys.Host } {
        let app = dracula.App.new(State { hits: 0 })
        app.get("/", home)
        dracula.serve(app)?
    }
}
```

The user adds one dependency (`dracula`) and grants whatever its manifest asks for. The server binds `127.0.0.1:8080` by default and drains on SIGINT or SIGTERM.

## Core types

| Type | Purpose |
|---|---|
| `dracula.App<S>` | Route table, global middleware list, route groups, named routes, custom handlers, shared state, compiled router. Consumed by `serve` or `close`. |
| `dracula.Group<S>` | Scoped builder passed to `App.group`: prefixes routes, collects group middleware, named routes and custom handlers. |
| `dracula.Ctx<S>` | Per-request view: request readers, response writers, shared state handle. |
| `dracula.Next<S>` | Continuation passed to middleware; `next.run(mut c)` continues the chain. |
| `dracula.Config` | Server limits and binding options. |
| `dracula.Method` | Own method enum: `Get`, `Head`, `Post`, `Put`, `Delete`, `Patch`, `Options`, `Trace`, `Query`. `Connect` stays out because `pkg/http` refuses CONNECT with 501 before a handler runs. |
| `dracula.BuildError` | Route conflict (including group context), middleware limits for global/group/route layers, duplicate route name, or other startup validation failure. |
| `dracula.ToStatus` | Trait mapping an error value to an HTTP status code. |
| `dracula.BadJson` | Failure type for `Ctx.body_json<T>()` and `TestResponse.json<T>()`; maps to 422. |
| `dracula.TestResponse` | Owned response returned by `App.call`; status, headers, bytes, text, JSON decode. |
| `dracula.OpsConfig` | Startup-only operations settings (`health_interval_ms`, `settings_path`). |
| `dracula.OpsRuntime` | Reloadable operations policy (`access_log`, `request_id`, `metrics`, `trusted_forwarded_hops`). |
| `dracula.HealthCheck` | Pluggable liveness/readiness service (`check(HealthKind) -> HealthStatus`); `HealthCheck.Default` is always healthy. |
| `dracula.Metrics` | Shareable metrics sink service with `Metrics.Memory` and `Metrics.Null` layers; `MetricsSnapshot`/`MetricsState` hold bounded counters and exposition. |
| `dracula.StaticOptions`/`StaticSymlinks`/`StaticFiles` | `http.Exchange` static file layer/helper over pkg/http: trusted root, symlink policy, ranges, conditional GET, caps and cache headers. |
| `dracula.CookieOptions`/`SameSite`/`CookieSigner` | Pure cookie parse/format options and the injected signing service seam; no built-in crypto. |
| `dracula.FormData`/`FormLimits`/`FormError`/`MultipartForm`/`MultipartLimits`/`UploadFile` | Bounded urlencoded and multipart parsing types for pure handlers and effectful layers. |
| `dracula.TempUpload`/`CacheControl` | Linear temp-file handle for disk upload cleanup and `Cache-Control` directive builder. |

Users do not import `pkg/http` for the common path. The raw response field remains reachable for escape hatches, and that access requires adding `http` directly.

## Building an app

```blood
let app = dracula.App.new(move state)                         // App<S>
app.get(pattern, handler)                                      // also post, put, patch, delete, head, options
app.route(method, pattern, handler)                            // any dracula.Method
app.group(prefix, |mut g| { ... })                             // route group: prefix, middleware, handlers, names
app.use(middleware)                                            // global onion middleware, registration order
app.use_route(method, pattern, middleware)                     // one route-scoped middleware; route must exist
app.not_found(handler)                                         // also method_not_allowed, error
app.route_named(name, method, pattern, handler)                // named route for App.url
app.route_timeout(method, pattern, timeout_ms)                 // cooperative budget; 0 disables
app.url(name, params)?                                         // reverse a named route
app.finish()?                                                  // validate and compile; idempotent before serve
app.call(method, target, headers = "", body = "")?             // in-memory request, returns TestResponse
app.close()                                                    // release state without serving
dracula.serve(app)?                                            // default Config, signals and drain
dracula.serve_with(app, config)?                               // custom Config
dracula.serve_on(listener, app, config)?                       // serve a pre-bound listener until scope cancel
```

Rules:

- `App.new(state)` takes `S: std.Portable` (discardable and portable). `()` works for stateless apps.
- `app.get("/users/{id}", handler)` uses `pkg/http` router syntax: `{name}` captures one segment, inline affixes like `/{id}.json` work, and `*rest` captures the trailing path. Static segments win over params, params win over wildcards, regardless of registration order.
- Duplicate or ambiguous route patterns fail in `finish`, `call`, or `serve` with `BuildError`. Registration stays fail-free so building an app reads like configuration.
- Register routes before the first `call` or `serve` in normal use. Adding a route after compilation clears the compiled router; the next `call`, `finish`, or `serve` compiles again. Tests cover that invalidation.
- `app.use` accepts at most 16 global middleware. Each group accepts at most 8 (`MAX_GROUP_MIDDLEWARE`) and each route at most 8 (`MAX_ROUTE_MIDDLEWARE`), so an effective chain is bounded by 32 (`MAX_CHAIN_MIDDLEWARE`). Overflow fails in `finish` with `TooManyMiddleware`, `TooManyGroupMiddleware`, or `TooManyRouteMiddleware`; no allocation or recursion grows without a bound.
- `app.route_named`/`app.get_named` and group equivalents record a name; duplicate names fail in `finish` with `BuildError.DuplicateRouteName`.
- `dracula.serve` consumes the app, compiles it if needed, opens the listener (`SO_REUSEPORT` when configured), watches SIGINT and SIGTERM, serves with `pkg/http`'s handler shell, drains in-flight work for `drain_ms`, and releases state.
- `dracula.serve_on` serves a caller-owned listener with `http.serve_handler` and the limits in `config`. It stops when the enclosing task scope is cancelled, which makes real-socket tests deterministic. It needs `std.sys.Net`, `std.sys.Poll`, and `std.sys.Clock`, with no signal service. Pass `Config.default()` when defaults fit.

## Handlers

```blood
fn handler(mut c: dracula.Ctx<State>) { ... }
```

- A handler is a plain function pointer `fn(mut Ctx<S>)`. It cannot capture locals, declare `needs`, or name `fails`; that is a Blood rule for stored function pointers.
- A handler finishes by setting a response through `Ctx` methods. If it returns without setting one, the initial response stays `500 Internal Server Error`, which makes forgotten responses obvious in tests.
- Multiple handlers in one app share the same state type `S`. Use `()` when there is no state.
- Handlers run on the reactor thread. Keep them short: parse in memory, update state, build a response. Blocking calls and heavy CPU loops starve every connection on that reactor.

### State

```blood
let n = std.sync.Shared.with_mutex(c.state, { mut s => { s.hits += 1; s.hits } })
```

- `c.state` is `view std.sync.Shared<std.sync.Mutex<S>>`.
- Mutation goes through `std.sync.Shared.with_mutex`. The closure is an argument, so it can capture local variables, and `with_mutex` writes the value back and unlocks on failure.
- Read-only work still goes through the mutex in v0.1; a per-shard single-threaded read path without a mutex is future work.
- State setup that needs services happens in `main` before `App.new`, for example loading configuration from a file. Handlers see the pure result.
- `App.close` and `dracula.serve` release the `Shared` handle exactly once. The compiler enforces use of the linear handle. In tests, write `defer App.close(move app)` right after `App.new` so early `?` returns do not leak state.

### Fallible work

Handlers stay fail-free. Put the fallible part in a helper with `fails { E }`, convert it to a `Result` with `try`, and pass it to `Ctx.wrap`:

```blood
@derive(Eq, std.Show)
struct MissingUser { id: u64 }

impl dracula.ToStatus for MissingUser {
    fn to_status(_e: MissingUser) -> u16 { 404 }
}

fn load_user(mut c: dracula.Ctx<State>) -> () fails { MissingUser } {
    let id = c.param_u64("id") ?? 0
    let found = std.sync.Shared.with_mutex(c.state, { s => s.has(id) })
    if !found { fail MissingUser { id: id } }
    c.text(200, "found $id\n")
}

fn get_user(mut c: dracula.Ctx<State>) {
    c.wrap(try load_user(mut c))
}
```

`Ctx.wrap` accepts `Result<(), E>` where `E: dracula.ToStatus`, and writes a response with the mapped status and the standard reason phrase. Built-in mappings: `std.NotFound` 404, `std.Malformed` 400, `std.Overflow` 400, `dracula.BadJson` 422, `std.json.Bad` 422, `std.sys.IoError` 500. A 500 body stays generic so internal paths never leak.

This shape comes from a compiler limit: a generic function cannot catch an open callback failure row. Passing `try helper(mut c)` as a value works and compiles today.

## Middleware

```blood
fn require_token(mut c: dracula.Ctx<State>, move next: dracula.Next<State>) {
    if c.bearer() is .None {
        c.text(401, "missing bearer token\n")
    } else {
        next.run(mut c)
    }
}

app.use(require_token)
```

- Type: `fn(mut Ctx<S>, move Next<S>)`.
- `next.run(mut c)` runs the rest of the chain and the route handler. Code before the call runs on the way in; code after it runs on the way out.
- A middleware short-circuits by returning without calling `next.run`. Its response stands.
- Middleware also wraps `404` and `405` replies; security headers and logging see every outcome. Group middleware wraps routes in its group and unmatched paths under the group prefix; route middleware wraps only its route.
- Order is outermost to innermost: global `app.use` (registration order), group `g.use` (registration order), route middleware (`app.use_route`/`g.route_use` registration order), then the handler or custom 404/405 outcome. On the way out the order reverses.
- The chain stores function pointers in a fixed-size table; `Next` copies at most 32 pointers and one index, with no heap allocation.
- `Next.run` borrows `Next`, so the compiler does not block a second call. Calling it twice runs the rest of the chain twice. Treat it as one-shot; tests and docs state the rule.

## Route groups, named routes and custom handlers (v0.3)

```blood
app.group("/api", { mut g => {
    g.use(require_token)
    g.not_found(api_missing)
    g.method_not_allowed(api_method)
    g.error(api_error)
    g.get_named("api.notes.list", "/notes", list_notes)
    g.get_named("api.notes.show", "/notes/{id}", show_note)
    g.post_named("api.notes.create", "/notes", create_note)
}})

app.get("/secret", secret)
app.use_route(.Get, "/secret", audit)

app.get_named("home", "/", home)
let path = app.url("api.notes.show", ["7"])?   // Some("/api/notes/7")
app.not_found(app_missing)
app.method_not_allowed(app_method)
app.error(app_error)
```

### Groups

- `App.group(prefix, body)` runs `body` with a fresh `Group<S>`. `Group` exposes `route`, `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `use`, `route_use`, `route_named`/`*_named`, `not_found`, `method_not_allowed` and `error`. Patterns are relative to the group prefix and join like `pkg/http` mount prefixes: `"/api"` + `"/"` -> `"/api"`, `"/api/"` + `"/x"` -> `"/api/x"`, `"/"` + `"/x"` -> `"/x"`.
- Group routes keep full patterns in `c.pattern()` (for example `/api/notes/{id}`) and keep registration order as stable route ids. Group middleware runs for every route in the group and for unmatched paths under its prefix (segment boundary: `/api` matches `/api` and `/api/x`, not `/apix`). The longest matching group prefix selects the group for unmatched paths.
- Route middleware is attached after registration with `app.use_route(method, full_pattern, mw)` or `g.route_use(method, relative_pattern, mw)`. Both return `false` when no matching route exists. There is no stored-chain mutation after `finish`; add routes/middleware before the first call or serve.
- Group middleware accepts 8 functions, route middleware accepts 8, and global `app.use` accepts 16. Each layer reports its own `BuildError` variant and scope name when exceeded.
- Named routes use global names; group named routes store the full prefixed pattern. `App.url(name, params)` requires a `[str]` parameter slice, fills `{capture}` and `*rest` in pattern order, percent-encodes values (slash stays literal only for `*rest`), and returns `None` for unknown names or a mismatched capture count. Duplicate names fail in `finish`.
- `BuildError` route conflicts include the group prefix when present, method, full path and the conflicting route pattern (including normalized duplicate parameter patterns such as `/api/users/{id}` and `/api/users/{name}`).

### Custom outcomes and errors

- `app.not_found(handler)`, `method_not_allowed(handler)` and `error(handler)` set app-wide handlers; the same methods on a group override them for that group's routes and unmatched paths under its prefix. Without a custom handler, default `404 Not Found` / `405 Method Not Allowed` bodies and `Allow` header stay unchanged.
- Custom 404/405 handlers receive `Ctx` inside the middleware chain. For a custom 405 the `Allow` value is applied as a pending header and readable through `c.allow()`; the handler may replace status/body. Middleware wraps these outcomes like route responses.
- The error handler runs once after the middleware chain when the final status is `500`, including a handler that never wrote a response. It receives `Ctx` with the current 500 response and may replace it; it is not called recursively if it leaves 500. Group error handlers override app error handlers for their routes.
- Per-route body limits are not part of v0.3; use the global `Config.max_body` or `pkg/http` directly.

## Request readers on `Ctx`

| Method | Result | Notes |
|---|---|---|
| `c.method()` | `Method` | Parsed method. |
| `c.pattern()` | `str` | Matched route template, or `""` for unmatched. |
| `c.path()` | `str` | Raw path, converted to UTF-8 lossily for logs. Do not use it for access decisions. |
| `c.now_ms` | `u64` | Monotonic milliseconds captured when dispatch starts. Needs no service. Use `std.perf.now_ns()` for a later timestamp inside middleware. |
| `c.request_id()` | `str` | Request ID assigned/echoed by `serve_ops`; `""` on other servers or when disabled. |
| `c.client_ip()` | `Option<str>` | Validated forwarded client address under configured hop trust; `None` when untrusted/absent. |
| `c.forwarded_proto()` | `Option<str>` | Validated `"http"` or `"https"` under configured hop trust. |
| `c.forwarded_host()` | `Option<str>` | Validated forwarded host under configured hop trust. |
| `c.timeout_ms()` | `u64` | Cooperative route timeout budget in ms from `App.route_timeout`; `0` means none. |
| `c.deadline_ms()` | `Option<u64>` | Monotonic milliseconds deadline when a route timeout is set. |
| `c.timed_out()` | `bool` | Whether the cooperative timeout deadline has passed (`false` without a timeout). |
| `c.cookie(name)` | `Option<str>` | First matching RFC 6265 cookie value, trimmed/unquoted; malformed cookies never trap. |
| `c.form(limits = FormLimits.default())` | `FormData fails { FormError }` | Decodes `application/x-www-form-urlencoded` with field/body caps. |
| `c.multipart(limits = MultipartLimits.default())` | `MultipartForm fails { FormError }` | Strict bounded in-memory `multipart/form-data` fields and files. |
| `c.not_modified(etag, modified = None)` | `bool` | Request `If-None-Match`/`If-Modified-Since` selects `304` for GET/HEAD. |
| `c.apply_conditional(etag, modified = None)` | `bool` | Sets validators and answers `304`/`412`; returns `true` if answered. |
| `c.param(name)` | `Option<str>` | Decoded path parameter by name. Malformed escape or invalid UTF-8 gives `None`. |
| `c.param_u64(name)` | `Option<u64>` | Decimal digits only; overflow or junk gives `None`. |
| `c.query(name)` | `Option<str>` | First query pair with that name; `%XX` and `+` decode; malformed pair gives `None`. |
| `c.query_u64(name)` | `Option<u64>` | Decimal parse of `c.query(name)`. |
| `c.header(name)` | `Option<str>` | First header, case-insensitive name, trimmed value, valid UTF-8. |
| `c.bearer()` | `Option<str>` | Token from `Authorization: Bearer ...`. |
| `c.body_bytes()` | `[u8]` | Borrowed body view, valid while `c` lives. |
| `c.body_text()` | `Option<str>` | Owned UTF-8 body copy; `None` for binary or invalid UTF-8. |
| `let v: T = c.body_json()?` | `T fails { BadJson }` | Decodes the body with `std.Json`; empty or invalid input fails. Annotate the value type; an explicit turbofish also needs the hidden state type. |

Parsing details:

- Parameters search the matched route pattern for `{name}` or `*name` and map the name to its slot in `http.Request.params`. The lookup walks a short string and allocates one small result when the caller asks for a value.
- Query parsing walks `&`-separated pairs on demand. No query map is allocated unless the handler asks for a value.
- Query and path decoding reject malformed `%` escapes and invalid UTF-8. Decoders never trap on request bytes.
- `c.header` delegates to `pkg/http`'s bounded, case-insensitive header lookup.
- `c.now_ms` comes from `std.perf.now_ns() / 1_000_000` captured at request start. It takes no capability or service and costs one clock read per request.
- `OPTIONS /known-path` returns `405` with `Allow` unless the app registers an explicit `OPTIONS` route for that path. Auto-OPTIONS differs from Express; the docs state it.

## Response writers on `Ctx`

| Method | Effect |
|---|---|
| `c.text(status, move body)` | `text/plain; charset=utf-8` |
| `c.html(status, move body)` | `text/html; charset=utf-8` |
| `c.json<T: std.Json>(status, value)` | JSON body with `application/json` |
| `c.bytes(status, content_type, move body)` | Raw `Vec<u8>` body with the given content type |
| `c.empty(status)` | Empty body; status line only where HTTP allows |
| `c.no_content()` | `204 No Content` |
| `c.redirect(location)` | `302 Found` with `Location`, empty body |
| `c.redirect_permanent(location)` | `308 Permanent Redirect` with `Location`, empty body |
| `c.set_header(name, value)` | Replaces a header; validates token/value; rejects framing and hop-by-hop names; returns `bool` |
| `c.add_header(name, value)` | Appends a repeated header; same validation; returns `bool` |
| `c.set_cookie(name, value, options = CookieOptions {})` | Appends validated `Set-Cookie`; returns `bool` (caps: 64/4096/512 bytes) |
| `c.clear_cookie(name, path = "/")` | Appends `Set-Cookie` with empty value and `Max-Age=0`; returns `bool` |
| `c.set_etag(tag)` / `c.set_last_modified(ts)` | Validates and sets `ETag` / `Last-Modified`; returns `bool` |
| `c.set_cache_control(value)` / `c.set_cache_policy(cc)` | Validates and sets `Cache-Control` from text or `CacheControl`; returns `bool` |

Headers set before or after the body helper survive. `Ctx` stores pending headers in a validated `http.HeaderBuf`; dispatch applies them to the final response before serialization. Invalid headers make `set_header`/`add_header` return `false` and leave the response unchanged.

`Content-Type` precedence: an explicit `c.set_header("Content-Type", value)` wins over the body helper's default, regardless of call order. Pending headers apply after the body helper, so the explicit value replaces `text/plain`, `application/json`, or `text/html`. A test pins both orders. `c.add_header("Content-Type", value)` follows `HeaderBuf.push`: the last valid value wins and the header stays deduplicated.

`HEAD` requests run the normal handler and serialize only the headers. `Content-Length` reflects the body the `GET` response would send, which `pkg/http`'s `write_response` handles when the adapter selects `BodyMode.HeadOnly`.

Raw escape hatch: `c.res` is an `http.Response` for users who depend on `http` directly. `c.state` stays the shared state handle. Streaming responses, SSE, and protocol upgrades stay outside v0.1 because the pure `Handler` path buffers responses.

## Defaults and errors

| Situation | Response |
|---|---|
| No route matches | `404 Not Found`, plain text, still runs middleware |
| Path matches, method does not | `405 Method Not Allowed` with `Allow`, still runs middleware |
| Handler leaves response untouched | `500 Internal Server Error`, or custom `app.error`/group error handler if set |
| Body over `max_body` | `413` written by `pkg/http` before the handler runs |
| Header bytes over 8 KiB, or more than 32 headers | `414` for oversized target, otherwise `431`, from `pkg/http` |
| Malformed request or ambiguous framing | `400` and connection close, from `pkg/http` |
| Handler calls `wrap` with mapped failure | Status from `ToStatus`, standard reason phrase |
| Runtime trap in handler | Process exits 101; run under a supervisor |
| Cooperative route timeout budget elapsed | `504 Gateway Timeout`, plain text, after handler/chain returns; handlers may stop early via `Ctx.timed_out()` |
| `/healthz` live check fails; `/readyz` ready check fails or server draining | `503 Service Unavailable` (`unhealthy`, `not ready`, `not ready (draining)`) |
| Reserved path method other than `GET`/`HEAD` | `405 Method Not Allowed` with `Allow: GET, HEAD` and `Cache-Control: no-store` |
| `Ctx.form`/`Ctx.multipart` malformed syntax or invalid UTF-8 | `400` (`FormError.InvalidUtf8`/`InvalidBoundary`/`MalformedMultipart`) |
| `Ctx.form`/`Ctx.multipart` wrong media type | `415` (`FormError.WrongContentType`) |
| `Ctx.form`/`Ctx.multipart` over field/part/body caps | `413` (`FormError.TooManyFields`/`FieldTooLarge`/`BodyTooLarge`/`TooManyParts`/`HeadersTooLarge`/`PartTooLarge`) |
| Static file traversal/symlink escape/missing | `404`; bad method `405` with `Allow: GET, HEAD`; over `max_file_bytes` `413`; bad range `416`; failed `If-Match`/`If-None-Match` on non-GET `412` |

Custom 404/405/error handlers are available on apps and route groups (v0.3). JSON problem envelopes and custom error-body formats remain user code or a future release.

## Server configuration

```blood
let cfg = dracula.Config {
    addr: dracula.ANY_ADDR,      // default dracula.LOOPBACK
    port: 8080,
    max_conns: 10_000,
    max_body: 1_048_576,
    idle_ms: 60_000,
    write_ms: 30_000,
    drain_ms: 5_000,
    reuseport: false,
    shards: 1,                   // serve_shards listeners; 1..MAX_SHARDS (64), 0 or >64 fails BuildError.InvalidConfig
}
dracula.serve_with(app, cfg)?
```

Constants: `dracula.LOOPBACK` (`127.0.0.1` as host-order IPv4 `u32`), `dracula.ANY_ADDR` (`0.0.0.0`) and `dracula.MAX_SHARDS` (`64`). Defaults match `pkg/http` where one exists. `reuseport` maps to `SO_REUSEPORT` listener configuration. `Config.validate(cfg)` rejects `shards == 0`, `shards > MAX_SHARDS` and `max_conns == 0` with `BuildError.InvalidConfig { message }`; all Dracula serve entry points call it before binding. `shards` is consumed by `serve_shards`/`serve_shards_until` (and is ignored by the caller-owned `serve_shards_on`). `queue_at_cap` stays out until benchmarks compare close-on-cap with accept pause. `Config.max_body` is the only pre-body cap on the pure `App<S>` path; per-route `BodyPlan` policies are not attached to Dracula routes in v0.7 (exchange layers can use `http.RouterBuilder.add_with_plan` directly).

Hard limits from `pkg/http` that stay fixed: 8 KiB head, 32 header fields, 4 KiB pooled read buffers, 256 KiB outbound pipeline buffer, 5 s default drain, and 2 s linger. Raising head limits means using `pkg/http` directly.

## In-memory tests

```blood
test "counter increments" {
    let app = dracula.App.new(State { hits: 0 })
    defer App.close(move app)
    app.get("/", home)
    let first = app.call(.Get, "/")?
    assert first.status() == 200
    assert first.text() == "hello 1\n"
    let second = app.call(.Get, "/")?
    assert second.text() == "hello 2\n"
}
```

- `App.call` builds a real HTTP/1.1 request byte string, parses it with `pkg/http.next_request` under the default 1 MiB body cap, runs the same dispatch path, and pools the request buffer. Tests for custom `max_body` values run over real sockets with `Config.max_body`.
- `headers` uses CRLF-separated lines such as `"Authorization: Bearer x\r\n"`; missing trailing CRLF is normalized. `body` adds `Content-Length`.
- `TestResponse` methods: `status() -> u16`, `text() -> str`, `bytes() -> [u8]`, `header(name) -> Option<str>`, `headers(name) -> Vec<str>` (wire order, repeated `Set-Cookie`), `is_ok() -> bool` (2xx), `json<T: std.Json>() -> T fails { BadJson }`; assertion helpers `assert_status(want)`, `assert_text(want)`, `assert_text_contains(needle)`, `assert_header(name, want)`, `assert_header_absent(name)` require `std.test.Asserts` (provided by tests). `App.call_request(move req: TestRequest)` drives the same seam from a fluent builder; see [Contracts and tooling (v0.8)](#contracts-and-tooling-v08).
- `App.call` never opens a socket. Use it for unit and integration tests. Real-socket tests use `serve_on(listener, app, config)` with an ephemeral listener.

## Effectful handlers (v0.2)

Pure handlers remain `fn(mut Ctx<S>)` on `App<S>`. For effectful work, use `pkg/http` services with `@derive(http.Api)` or hand-written `http.App` layers and pass them through Dracula's bridge:

```blood
@derive(http.Api)
service NotesApi {
    @http.get(path: "/notes/{id}")
    fn get(id: u64) -> Note fails { std.NotFound }
}

layer NotesApiLive: NotesApi needs { NoteStore } {
    fn get(id: u64) -> Note fails { std.NotFound } {
        NoteStore.get(id)?
    }
}

pub fn main() fails { std.sys.IoError, dracula.BuildError } {
    provide { std.sys.Host, NoteStoreFile, NotesApiLive, NotesApi.Http.App } {
        dracula.serve_effectful()?
    }
}
```

- `dracula.serve_effectful(cfg = Config.default()) -> () needs { http.App, std.sys.Net, std.sys.Poll, std.sys.Clock, std.sys.Signals } fails { BuildError, std.sys.IoError }` binds `cfg.addr:cfg.port`, uses `max_conns`, `max_body`, `idle_ms`, `write_ms`, `drain_ms` and `reuseport`, and watches SIGINT/SIGTERM. Route conflicts become `BuildError` before the listener opens; the listener and signal watcher close on exit.
- `dracula.serve_effectful_on(listener, cfg = Config.default()) -> () needs { http.App, std.sys.Net, std.sys.Poll, std.sys.Clock } fails { BuildError, std.sys.IoError }` serves a caller-owned listener until scope cancellation or drain.
- `dracula.call_effectful(method, target, headers = "", body = "") -> TestResponse needs { http.App } fails { BuildError }` runs a synthetic HTTP/1.1 request in memory and returns the existing `TestResponse` shape.
- The `http.App` routes may be generated by `@derive(http.Api)` (typed params/body/status/client) or written as a `layer ...: http.App` with `routes` and `handle`.
- Effectful middleware is a wrapping `layer Name: http.App needs { http.App }` that forwards `routes` and wraps `handle`; `provide` stacks it above the base app. Pure `App.use` middleware is fixed to the pure `App<S>` chain and is not called by `http.App`.
- Services and layers declare `needs` for files, clocks, databases and other effects. Responses are `http.Response`; declared failures map through `impl http.Status` (not `dracula.ToStatus`). JSON decode failures from `@derive(http.Api)` return a 422 problem response with pkg/http's format rather than Dracula's plain 422 body.
- In-memory tests provide a mock layer, `std.sys.MemFs` or `std.sys.Clock.Fixed` and the generated `*.Http.App`, then call `dracula.call_effectful`. Real-socket tests use `serve_effectful_on` with an ephemeral listener.
- Complete example: `examples/notes_effect/notes_effect.blood` with `notes_effect_tests.blood` (mock store, MemFs persistence, wrapping auth layer) and a system scenario in `tests/system/run.py`.

## Streaming and real-time (v0.4)

Streaming uses `pkg/http`'s `http.Exchange` service because Blood services are monomorphic and cannot be implemented generically for `App<S>` state. The pure `App<S>` route table and `Ctx`/`Next` dispatch are unchanged; a streaming service is served by its own `Exchange` layer and server, not mixed into the same `App<S>` router. A single process can run both only as separate services/listeners.

### Server and test helpers

```blood
provide {
    std.sys.Host,
    http.SseHub.MemoryWithKey(key, http.SseHubConfig { max_pending_per_conn: 64 }),
    http.Ticker.None, http.WorkerLane.None, http.PipeLane.None,
    StreamingExample, StreamAuth,
} {
    dracula.serve_streaming()?
}
```

- `dracula.serve_streaming(cfg = Config.default()) -> () needs { http.Exchange, http.Ticker, http.SseHub, http.WorkerLane, http.PipeLane, std.sys.Net, std.sys.Poll, std.sys.Clock, std.sys.Signals } fails { BuildError, std.sys.IoError }` precompiles routes, maps `RouteConflict` to `BuildError` before binding, binds `Config.addr:port` (reuseport and limits mapped), watches SIGINT/SIGTERM/SIGHUP and drains with `Config.drain_ms`; SIGHUP is passed to pkg/http's `BoundServer` reload hook (routes recompile against the same static tables).
- `dracula.serve_streaming_on(listener, cfg = Config.default()) -> () needs { http.Exchange, http.Ticker, http.SseHub, http.WorkerLane, http.PipeLane, std.sys.Net, std.sys.Poll, std.sys.Clock } fails { BuildError, std.sys.IoError }` serves a caller-owned listener until scope cancellation or drain.
- `dracula.call_streaming(req: http.TestReq, cfg = Config.default()) -> http.TestRes needs { http.Exchange } fails { BuildError }` answers one synthetic request through pkg/http's single-shot exchange pipeline (buffered and one-pull streams); live SSE/WebSocket loops need a real listener or `BoundServer`.
- Routes are registered on `http.RouterBuilder`: `b.push_prefix("/api")` for a group prefix, `b.add(method, pattern, id)` for replies and Pull, `b.add_stream(method, pattern, id)` for SSE (`RouteKind.Sse`), and `b.add(..., RoutePolicy { route_kind: RouteKind.Upgrade })` for upgrades. Registration order is the route order; prefix validation and route conflict messages are pkg/http's.
- Auth/middleware as a wrapping layer: `layer StreamAuth: http.Exchange needs { http.Exchange } { fn check_head(meta, req) ... }` with `..` forwarding the rest; `check_head` runs before stream/upgrade entry, and `on_send`/`on_close` are available for headers and cleanup. `examples/streaming/streaming.blood` demonstrates an auth wrapper and `/api` group.

### SSE and slow clients

- `dracula.sse_config(max_queue_bytes = 262_144, heartbeat_ms = 15_000, write_timeout_ms = 30_000) -> http.SseConfig` returns bounded streaming defaults with keep-alive comments (heartbeat) and a write timeout.
- Live SSE uses `Outcome.Sse { head: http.ResponseHead.sse(), config: ... }` and `http.SseHub` topics/frames (`SseFrame { event, id, data }`). `SseHub.subscribe` in the handler; `SseHub.publish`/`push_to` deliver events; `Outcome.Sse` enters pkg/http's bounded per-stream queue.
- Queue overflow closes only the slow client with `StreamCloseReason.Overflow` and `on_close` fires; `Exchange` automatically unsubscribes connections from `SseHub` on close/drain. The server keeps serving other clients.
- `dracula.sse_retry(ms) -> str` formats `retry: N

`. pkg/http's live `SseFrame`/`SseWriter` do not expose a retry field yet, so Exchange `Outcome.Sse` cannot emit it automatically; use the helper with raw `SseWriter`/Pull producers until upstream supports it.
- Pull responses (`Outcome.Pull` + `Exchange.pull`) write explicit chunks and follow pkg/http backpressure (`EXCHANGE_PULL_HIGH_WATER` 64 KiB, max queue 256 KiB).

### WebSocket handoff

- `dracula.websocket_accept(req: http.Request) -> Option<http.ResponseHead>` validates GET, `Upgrade: websocket`, `Sec-WebSocket-Version: 13`, key and builds the `101` response head with `Connection`, `Upgrade` and `Sec-WebSocket-Accept`. Return `Outcome.Upgrade { head, flight }`; pkg/http flushes 101 and calls `Exchange.on_upgrade(meta, flight, move detached)`.
- `DetachedConn` is linear; consume it with `DetachedConn.close()`, `into_fd()`/`into_raw()` or `http.Duplex.from_detached(move detached)`. `http.ws_decode_frame` / `http.ws_encode_frame` provide frame validation and encoding. Auth runs in `check_head`/`handle` before returning `Outcome.Upgrade`.
- v0.4 supplies handshake validation and detached handoff, not a persistent WebSocket server session: fragmentation reassembly, enforcing client-to-server masking, ping/pong, close handshake, idle timeouts and per-message queue limits remain user code (the example echoes one early frame then closes). TLS upgrades are rejected `501` by pkg/http's Exchange currently; cleartext HTTP/1.1 only.

### Not in v0.4: live request-body streaming

pkg/http exposes incremental request reads only at the raw `http.Conn` shell (`begin_body_stream`/`take_body_chunk`); `BodyPlan.Pipe` and live `BodyIO` are not wired through `Handler`, `StreamHandler`, `StreamApp` or `Exchange`. Dracula does not own a separate reactor/framer, so `Config.max_body` and chunked wire caps still bound buffered request bodies before handlers; live request streaming is deferred until pkg/http exposes that hook.

### Wire responsibilities kept in pkg/http

- HTTP/1.1 parsing, deadlines, body/head caps, `Expect: 100-continue`, keep-alive/persistence and connection close.
- Pull response framing/backpressure queues, SSE headers, event/data sanitization, heartbeat comments, queue bounds and close reasons, `SseHub` storage/wake/cleanup, drain and listener ownership.
- WebSocket upgrade request validation, 101 flush, `DetachedConn` lifecycle, frame codec validation/encoding; TLS/H2 endpoints remain pkg/http.

## Workers and multi-core serving (v0.5)

v0.5 adds bounded worker offload on the `http.Exchange` path, in-process `SO_REUSEPORT` shards for pure `App<S>`, and a runnable process-supervisor example. The pure `App<S>` dispatch and `Ctx`/`Next` model are unchanged.

### Worker lane

```blood
dracula.serve_workers(
    dracula.Config.default(),
    dracula.WorkerConfig {
        workers: 2,
        max_in_flight: 8,
        retry_after_secs: Option.Some(3),
        max_response_bytes: 4096,
    },
)?
```

- `dracula.WorkerConfig` fields: `workers: u64 = 0` (0 lets pkg/http choose min(max_in_flight, 4) bounded by `WorkerPool.max_workers()`), `max_in_flight: u64 = 64` (admission cap; 0 sheds every worker request), `retry_after_secs: Option<u64> = Option.Some(1)` (header on queue-full `503 Service Unavailable`; `.None` omits it), `max_response_bytes: u64 = 0` (0 uses pkg/http's 16 MiB default). `WorkerConfig.default()` and `WorkerConfig.to_http()` expose the mapped defaults.
- `dracula.open_worker_pool(worker = WorkerConfig.default()) -> http.WorkerPool needs { std.tasks.Tasks } fails { BuildError }` creates a pool and maps `http.WorkerLimitExceeded` to `BuildError.WorkerLimitExceeded { requested, limit }`; callers own the pool lifecycle (share/release, run in a task, close before joining).
- `dracula.serve_workers(cfg = Config.default(), worker = WorkerConfig.default()) -> ()` requires the caller to provide `http.Exchange`, `http.WorkerHandler`, `http.Ticker`, `http.SseHub`, `http.PipeLane`, `std.tasks.Tasks` (use `PoolTasks`) and host Net/Poll/Clock/Signals services. It validates `Config`, opens signals before worker tasks, owns pool startup/close/join, and serves through `serve_streaming`; SIGHUP reload, route-conflict mapping, drain and bind semantics match `serve_streaming`.
- `dracula.serve_workers_on(listener, cfg = Config.default(), worker = WorkerConfig.default()) -> ()` does the same on a caller-owned listener until scope cancellation or drain; the caller keeps and closes `listener`.
- Worker routes use `http.BodyPlan.Worker { max_bytes: ... }` in an `http.Exchange` `routes` table. Queue-full responses are `503` with optional `Retry-After`; `max_response_bytes` rejects oversized serialized replies. Worker outcomes follow pkg/http rules (`Reply` may keep-alive; `Sse`/`Pull`/`Pipe` close or stream; `Upgrade` is 501).
- State sharing: `http.WorkerHandler` is `shareable` and runs concurrently on worker tasks. Shared mutable state must be an explicit synchronized service (`std.sync.Mutex`, `std.sync.Atomic`, `std.sync.Shared`) provided into the handler, as in `examples/workers` `WorkStatsMem`; request bodies/locals are per-job. `http.Exchange` hooks (`check_head`, `handle`, `on_send`, `pull`, `on_close`, router/stateful layer fields) run on the single reactor thread and must stay off `WorkerHandler`; do not capture or mutate reactor-owned state from a worker handler. `WorkerLane.in_flight()` exposes the current admitted count on the reactor side.
- Limits: pkg/http has no per-response worker timeout or cancellation of a running `WorkerHandler.handle`; pool close/drain cancels queued jobs and waits for started handlers. Dracula exposes no fake timeout; implement cooperative timeouts inside handlers until pkg/http supports cancellation. Pool workers are single reactor-owned (`WorkerPool.claim_reactor`), so one pool cannot be shared by multiple shard reactors.

### In-process shards for pure apps

```blood
priv fn make_app(sid: u64) -> dracula.App<ShardState> {
    let app = dracula.App.new(ShardState { sid, hits: 0 })
    app.get("/", home)
    app
}

dracula.serve_shards(dracula.Config { shards: 4 }, make_app)?
```

- `dracula.serve_shards(cfg, make_app: fn(u64) -> App<S>) -> ()` binds `cfg.shards` `SO_REUSEPORT` listeners (or one plain listener when `shards == 1`), calls `make_app(shard_id)` and `App.finish()` on each shard task, and runs one `pkg/http` reactor per shard. `Config.shards == 0` fails `BuildError.InvalidConfig` before binding; route conflicts fail before binding via a prevalidation `App` pass. Each shard owns a separate `App<S>` and state, so state is per-shard and construction should be deterministic (state cannot be shared across pure `App` shards through `App<S>`).
- `dracula.serve_shards_until(cfg, stop: std.sync.Atomic<bool>, make_app, idle_poll_ms = 25) -> () fails { BuildError, std.sys.IoError }` stops when `stop` is set, the enclosing task scope is cancelled, or a shard fails; each shard checks every `idle_poll_ms`.
- `dracula.serve_shards_on(listeners: http.ListenerShards, stop, make_app, cfg = Config.default(), idle_poll_ms = 25) -> ()` serves caller-owned sharded listeners and leaves `listeners.close()` to the caller (useful for embedding/tests and ephemeral port discovery via `listeners.port`).
- `serve_shards` opens the signal watcher before shard tasks, polls its descriptor in a watcher task, and maps SIGINT/SIGTERM to the shared stop flag; SIGHUP is not a reload hook for pure shards. Pure shards have no graceful drain or reload handle: stopping closes accepted sockets immediately. They also cannot carry `SseHub`, `WorkerLane`, `Ticker` or `PipeLane`; use `http.Exchange`/`serve_streaming`/`serve_workers` or multiple processes when those are needed.
- The pure shard state is isolated even when one state type has counters: each shard has its own `Shared<Mutex<S>>`. `examples/shards` demonstrates four independent shard apps behind one port.

### Supervisor process model

`examples/supervisor` contains two entries: `example.supervisor_server.main` (a pure `App<()>` server binding `Config { port, reuseport: true, drain_ms: 1000 }` and returning its pid) and `example.supervisor.main` (the supervisor). Build and run:

```sh
blood build example.supervisor_server.main --release -o worker
blood build example.supervisor.main --release -o supervisor
./supervisor ./worker 8080 2
```

- The supervisor opens SIGINT/SIGTERM/SIGHUP before spawning, starts the requested workers (1 to 8; default 2), and probes `GET /` on the shared port until each new child pid answers before considering it ready (no ready-before-bind race). Children bind the shared port themselves with `reuseport: true`; Linux `SOCK_CLOEXEC` listeners are not inherited across processes.
- Crashed children are reaped/closed and restarted with exponential backoff starting at 100 ms and capping at 5 s. SIGHUP performs a rolling restart: for each running child, spawn a replacement, wait until the replacement pid answers, then SIGTERM the old child and reap it. SIGINT/SIGTERM sends SIGTERM to all children, waits up to 3 s, then aborts any straggler and exits 0.
- `SO_REUSEPORT` is POSIX-only (Windows fails with `ENOPROTOOPT`); the supervisor example is not a Windows multi-process model. This is a reference process pattern, not a library API; application wiring stays in the child binary (examples/workers or a custom Exchange server).

### Long-run and overload checks

`bench/longrun.py` drives the pinned-host checks with a release `bench.plain` fixture and Go loadgen: 1,000 idle keep-alive connections for RSS/fd measurement, a ten-minute below-capacity soak with per-second RSS/fd samples, and a 120% offered-load open-loop window followed by closed-loop recovery. Server and client are pinned to separate cores with `taskset` when available; raw JSON samples live under `dracula-docs/benchmarks/raw/v0.5.0` and the release report records the measured values and misses. Windows/POSIX host differences and fd limits (`ulimit -n`) are recorded with the run.

## Operations and observability (v0.6)

`serve_ops` adds an operations-aware server loop for pure `App<S>` while leaving pure handlers free of IO services. It reserves `/healthz`, `/readyz` and `/metrics`, evaluates pluggable health checks outside dispatch, assigns/echoes request IDs, resolves explicitly trusted forwarded headers, records bounded metrics and structured access logs, and optionally reloads a small policy file on SIGHUP.

```blood
provide {
    std.sys.Host,
    dracula.HealthCheck.Default,  // or custom layer Health: dracula.HealthCheck needs { std.sys.Fs }
    std.Log.Null,                 // or a structured std.Log layer; access events use target "dracula.access"
} {
    let app = dracula.App.new(State { hits: 0 })
    app.get("/", home)
    app.route_timeout(.Get, "/slow", 50)  // cooperative route budget in ms
    dracula.serve_ops(app, dracula.Config {}, dracula.OpsConfig {
        health_interval_ms: 250,
        settings_path: Option.Some("ops.conf"),
    })?
}
```

- `dracula.serve_ops(move app, cfg = Config.default(), ops_cfg = OpsConfig.default()) -> () needs { std.sys.Net, std.sys.Poll, std.sys.Clock, std.sys.Signals, std.sys.Fs, std.Log, HealthCheck } fails { BuildError, std.sys.IoError }` validates `Config` and `OpsConfig`, reads `settings_path` when set (invalid files fail startup before binding), finishes the app, binds `cfg.addr:cfg.port` with `cfg.max_conns`/limits, watches SIGINT/SIGTERM for drain and SIGHUP for settings reload. It opens a `pkg/http` `Reactor` with a non-blocking listener and does not close/replace the listener on SIGHUP; in-flight requests finish while draining. On exit it closes sockets and app state.
- `dracula.serve_ops_on(listener, move app, cfg = Config.default(), ops_cfg = OpsConfig.default()) -> () needs { std.sys.Net, std.sys.Poll, std.sys.Clock, std.sys.Fs, std.Log, HealthCheck } fails { BuildError, std.sys.IoError }` serves a caller-owned listener until scope cancellation; it has no signal drain or SIGHUP reload and leaves closing `listener` to the caller (for tests and embedding).
- Reserved paths are handled before app dispatch and excluded from request metrics and access logs. `GET`/`HEAD` are accepted; other methods answer `405` with `Allow: GET, HEAD`. Every reserved response includes `Cache-Control: no-store` and uses generic bodies: `/healthz` returns `200 ok` or `503 unhealthy`; `/readyz` returns `200 ok`, `503 not ready` or `503 not ready (draining)`; `/metrics` returns `200` with the text exposition below. Health checks run at startup and every `health_interval_ms` (`10..60000`, default `250`) outside request handling; cached flags keep probe latency off backing services. When draining, `/readyz` always returns `503` while `/healthz` reflects the live check.
- `dracula.OpsConfig { health_interval_ms: u64 = 250, settings_path: Option<str> = Option.None }`; `OpsConfig.default()`/`OpsConfig.validate(cfg)` fail `BuildError.InvalidConfig` when `health_interval_ms` is out of range or `settings_path` is empty, longer than 1024 bytes or contains control bytes. These fields are startup-only.
- `dracula.OpsRuntime { access_log: bool = true, request_id: bool = true, metrics: bool = true, trusted_forwarded_hops: u64 = 0 }` is the reloadable policy. `OpsRuntime.default()`/`OpsRuntime.validate(rt)` reject `trusted_forwarded_hops > 8`. `parse_ops_settings(text) -> OpsRuntime fails { BuildError }` and `load_ops_settings(path) -> OpsRuntime needs { std.sys.Fs } fails { BuildError }` parse a bounded `key=value` file: at most `MAX_OPS_SETTINGS_BYTES` (4096) bytes and `MAX_OPS_SETTINGS_LINES` (32) lines, `#` comments and blank lines ignored, only the four keys above, duplicate/unknown keys and non-`true`/`false` booleans rejected, hop values decimal `0..8`. On SIGHUP only this runtime policy is reloaded; an invalid file increments `dracula_config_reload_failures_total`, logs a warning and keeps the previous policy. Listener, limits, health interval and settings path require restart.
- Request IDs: when `runtime.request_id` is true, `serve_ops` accepts an inbound `X-Request-Id` value of 1..128 visible ASCII bytes (0x21..0x7e) or generates `rq-N` (monotonic per server), echoes it as `X-Request-Id` and exposes it via `Ctx.request_id()`; otherwise the header is not echoed and `Ctx.request_id()` is `""`. Generation order is per handled app request.
- Forwarded trust: `resolve_forwarded(req, rx, trusted_hops)` validates `Forwarded` (RFC 7239-style `for`/`proto`/`host`; duplicate header lines fold comma-separated) and `X-Forwarded-For`/`-Proto`/`-Host` only when `trusted_hops` is `1..8`; `0` ignores every forwarded header. Multi-hop lists choose the `trusted_hops`-th entry from the right (skipping untrusted left entries). Parsing caps combined header text at 2048 bytes and 16 elements, rejects malformed quotes/tokens/non-IP `for` values/ports that are not decimal and invalid protocols; proto accepts only `http`/`https`, host accepts bounded host characters (including bracketed IPv6). Results populate `Ctx.client_ip()`, `Ctx.forwarded_proto()` and `Ctx.forwarded_host()`. `pkg/http` exposes no peer address or TLS scheme, so this is explicit proxy-chain trust, not peer-IP verification; implement network-level restrictions yourself.
- Access logs: each handled app request queues one structured `std.Log` event (`target = "dracula.access"`, message `"request"`, `.Info`) with 7 fields: `method`, `path` (raw path capped to 200 bytes, UTF-8 lossy), `status`, `bytes` (wire response bytes), `duration_ms`, `request_id`, `client_ip` (`""` without trusted trust). Bodies, query strings and headers such as `Authorization` are never emitted. At most `ACCESS_QUEUE_CAP` (64) events are held per reactor turn and flushed after dispatch; overflow increments `log_drops` (`dracula_log_records_dropped_total`) instead of growing memory. Reserved paths are not logged. `examples/ops` provides a console access-log layer and system tests verify no request body/query/token appears in output.
- Metrics state and exposition: `MetricsState.new()`, `record_response(status, duration_ns)`, `set_in_flight(n)`, `record_worker_overload_drop()`, `set_worker_queue_depth(depth)`, `set_connections(count)`, `record_log_drop(n)`, `record_reload_success()`/`record_reload_failure()`, `snapshot() -> MetricsSnapshot` and `exposition() -> str` form the single-threaded accumulator used by `serve_ops`. `MetricsSnapshot` fields: `requests`, `status_1xx`..`status_5xx`, `latency_buckets: [u64; 13]` (cumulative bounds 1,5,10,25,50,100,250,500,1000,2500,5000,10000 ms and `+Inf`), `in_flight`, `worker_queue_depth`, `worker_overload_drops`, `connections: Option<u64>`, `log_drops`, `config_reloads`, `config_reload_failures`. Text exposition emits `# TYPE` lines and these metric names: `dracula_requests_total`, `dracula_responses_total{class="1xx".."5xx"}`, `dracula_request_duration_ms_bucket{le="..."}`, `dracula_requests_in_flight`, `dracula_worker_queue_depth`, `dracula_worker_overload_drops_total`, `dracula_connections` (only when set), `dracula_log_records_dropped_total`, `dracula_config_reloads_total`, `dracula_config_reload_failures_total`. Requests that fail parsing, body caps or acceptance before reaching the handler/Exchange hook are not counted; there is no hosted dashboard or OpenTelemetry SDK.
- `Metrics` is a shareable service with `record_response`, `set_in_flight`, `record_worker_overload_drop`, `set_worker_queue_depth`, `set_connections`, `record_log_drop`, `record_reload_success`, `record_reload_failure`, `snapshot()` and `exposition()`. `Metrics.Memory` guards one `MetricsData` behind `std.sync.Mutex`; `Metrics.Null` is a zero-cost sink. In single-threaded pure `serve_ops`, the in-flight gauge is set to 1 around app dispatch and 0 before returning, so `/metrics` on the same reactor normally reports 0; adapters/sinks can call `set_in_flight` to publish their own count. `connections` stays `.None` in shipped adapters unless a caller supplies `Metrics.set_connections`.
- Cooperative route timeouts: `App.route_timeout(method, pattern, timeout_ms) -> bool` sets `Route.timeout_ms` on an existing route (full pattern including group prefix; returns `false` when no route matches; `0` disables). At dispatch, the budget starts when `respond` starts; `Ctx.timeout_ms()`, `Ctx.deadline_ms()` (`Option<u64>`) and `Ctx.timed_out()` expose it. After the handler/chain returns, if a positive budget elapsed, dispatch replaces the response with `504 Gateway Timeout` (`Gateway Timeout\n`); a custom 500 error handler runs first only when status remained 500 within budget. Sub-millisecond and overflowing budgets saturate safely. The timeout is cooperative only: pkg/http cannot cancel or preempt a synchronous handler, and a route timeout never applies to reserved paths.
- Exchange and worker observation layers: `ObservedExchange: http.Exchange needs { http.Exchange, Metrics, std.Log }` wraps `on_send` to record response status/latency metrics and a reduced access event (`request_id` = pkg/http session sequence, `route_id`, `conn_id`, `status`, `duration_ms`; no method/path/bytes). `MeteredWorkerLane: http.WorkerLane needs { http.WorkerLane, Metrics }` forwards lane operations and updates `worker_queue_depth` from `in_flight` and counts `try_submit` overload rejections. `serve_workers_observed(cfg = Config.default(), worker = WorkerConfig.default()) -> ()` wraps `serve_workers` with both layers and requires the caller to provide `Metrics` and `std.Log` plus the usual worker/streaming services. Parser/body/accept refusals that never reach Exchange hooks are not observed.
- Limits: `serve_ops` health checks run on the reactor task between turns, so custom check layers should stay fast/bounded; forwarded trust is static hop configuration without peer verification; timeout cancellation is cooperative; metrics exposition is fixed-size text. `pkg/http` provides no public active-connection count or running-handler cancellation.

## Web platform features (v0.7)

v0.7 adds static files, cookies, forms/multipart parsing and conditional/cache helpers. IO-backed static serving lives on the `http.Exchange` bridge; cookie/form/multipart/cache helpers are pure `Ctx` functions so pure handlers keep no IO services. TLS and server response compression are documented proxy-only below.

### Static files (`StaticFiles` Exchange layer)

```blood
let root = std.path.OsPath.from_str("public")
provide {
    std.sys.Host,
    http.Ticker.None, http.SseHub.None, http.WorkerLane.None, http.PipeLane.None,
    dracula.StaticFiles(move root, dracula.StaticOptions {
        cache_control: Option.Some("public, max-age=60"),
    }),
} {
    dracula.serve_streaming()?
}
```

- `dracula.StaticFiles(root: std.path.OsPath, options: StaticOptions): http.Exchange needs { std.sys.Fs }` registers `GET /` and `GET /*path` (pkg/http adds HEAD fallback and 405 `Allow`), captures `root`/`options`, and delegates every matched request to `http.serve_file`. Static files cannot run inside pure `App<S>` handlers because stored handler function pointers cannot declare `needs { std.sys.Fs }`; use `StaticFiles` or a custom Exchange layer.
- `dracula.StaticOptions { index: Option<str> = Some("index.html"), cache_control: Option<str> = None, symlinks: StaticSymlinks = Forbid, redirect_trailing_slash: bool = true, max_file_bytes: u64 = 16_777_216, nosniff: bool = true, sniff_content_type: bool = true }`; `StaticOptions.default()` yields those values. `StaticSymlinks.Forbid` rejects symlinks at root/intermediate/leaf; `.WithinRoot` follows only links whose resolved target stays beneath canonical root. `max_file_bytes` maps to `http.FileOptions.max_buffered_bytes` on both GET and HEAD and answers `413 Content Too Large` above it.
- `dracula.static_file(root, relative_path, req, options = StaticOptions.default()) -> http.Response needs { std.sys.Fs }` is the helper for custom Exchange layers and URL prefixes (pass the raw path suffix below the mount prefix; see `AssetMount` in `src/static/static_tests.blood`). `pkg/http` handles: RFC 9110 conditional requests (`If-Match`, `If-None-Match`, `If-Modified-Since`, `If-Unmodified-Since`, `If-Range`), single byte ranges (`206`, `416` with `Content-Range`), weak ETag/Last-Modified, trailing-slash `308` redirects, safe MIME sniffing, `nosniff`, HEAD, method 405 and sanitized `Cache-Control` values (CR/LF/OWS dropped).
- Path security: encoded/raw traversal (`..`, `%2e%2e`), encoded slashes/backslashes, NUL/control bytes, Windows device names/relative forms, bad index names, non-regular files and symlink escapes return `404` after checking seeded targets so missing-file behavior cannot mask a bypass. **Trusted-root precondition:** `root` must be a directory tree whose intermediate directories cannot be concurrently swapped by untrusted writers; `std.sys.Fs` lacks `open_at`/`O_NOFOLLOW` directory traversal, so `SymlinkPolicy` cannot close that TOCTOU window yet. Default max is 16 MiB and files are buffered into an `http.Response`.
- `examples/static` and the `static` system scenario exercise directory index, redirect, HEAD, range/416, ETag/Last-Modified `304`, `If-Match` 412, 405, traversal and symlink escape refusal.

### Cookies

- `dracula.CookieOptions { http_only: bool = true, secure: bool = true, same_site: SameSite = SameSite.Lax, path: str = "/", max_age: Option<u64> = Option.None }`; `CookieOptions.default()`; `SameSite` is `Strict`, `Lax` or `None`.
- `Ctx.cookie(name) -> Option<str>` reads the first matching RFC 6265 pair from the request `Cookie` header (first header line, trimmed/unquoted); malformed cookies return `None` and never trap.
- `Ctx.set_cookie(name, value, options = CookieOptions {}) -> bool` validates through `pkg/http.Cookie.format` and appends `Set-Cookie` (multiple calls preserve order). Dracula caps name/value/path at `64`/`4096`/`512` bytes; invalid token names, CR/LF/control/`;` in values, non-absolute or control paths, and `SameSite=None` without `Secure` return `false` without changing headers. `Ctx.clear_cookie(name, path = "/") -> bool` appends an empty value with `Max-Age=0`.
- Signed/encrypted cookie helpers are **not shipped**: Blood `std.crypto`, BLAKE3 and TLS are explicitly pre-alpha/unaudited in the toolchain and pkg/http README. `dracula.CookieSigner` is an injected service seam:
  ```blood
  pub shareable service CookieSigner {
      fn sign(payload: str) -> Option<str>;
      fn verify(token: str) -> Option<str>;
  }
  ```
  Provide a layer backed by an audited signing service (or terminate session signing at a trusted proxy) and use it from effectful `http.App`/`http.Exchange` middleware; pure `App<S>` handlers cannot call services. Do not use `http.Cookie.sign`/`verify` in production until Blood crypto is audited.

### Forms and multipart

- `dracula.FormLimits { max_fields: u64 = 128, max_field_bytes: u64 = 16384, max_body_bytes: u64 = 1_048_576 }`; `FormLimits.default()`. `Ctx.form(limits = FormLimits.default()) -> FormData fails { FormError }` requires `Content-Type: application/x-www-form-urlencoded` (media type case-insensitive, parameters allowed), decodes UTF-8 body with `http.Form.parse` (malformed escapes kept as sent), enforces counts and lengths. `FormData.len()`, `is_empty()`, `get(name)` (first value) and `get_all(name)` (insertion order) return owned copies. `parse_form_body(body, limits)` is the pure body-only helper for effectful layers.
- `dracula.MultipartLimits { max_parts: 32, max_headers: 16, max_header_bytes: 4096, max_field_bytes: 16384, max_file_bytes: 1_048_576, max_body_bytes: 1_048_576, max_filename_bytes: 255 }`; `MultipartLimits.default()`. `Ctx.multipart(limits = MultipartLimits.default()) -> MultipartForm fails { FormError }` requires `multipart/form-data` with a validated boundary (1..70 visible ASCII bytes, no quotes/backslash, duplicates rejected) and parses strict CRLF-delimited parts into `fields` and in-memory `UploadFile { field, filename, content_type, bytes }`. `MultipartForm` exposes `len()`, `field_count()`, `file_count()`, `get(name)` and `files() -> [UploadFile]` (borrowed wire order). `multipart_boundary(content_type) -> Option<str>` and `parse_multipart_body(body, boundary, limits)` expose the same parser to effectful `http.Exchange` layers.
- Security and caps: malformed boundaries, bare LF/folded headers, duplicate `Content-Disposition`/`Content-Type`, invalid header names/values, missing/duplicate `name`, path separators or control bytes in `filename`, truncated/extra epilogue data and non-UTF-8 field values fail `FormError.MalformedMultipart`/`InvalidUtf8` (400). Wrong media type is `415`. Field/part/header/body/file limits fail `413`. `FormError.message()` returns a short plain-text body; `ToStatus` maps as listed in Defaults and errors. The pure parser creates **no temp files**; all upload bytes stay in memory bounded by `Config.max_body` (pre-body shell cap) and `MultipartLimits`.
- `dracula.TempUpload` is a **linear** handle for applications that need disk-spooled upload files: `TempUpload.create(dir, name, bytes) -> TempUpload needs { std.sys.Fs } fails { std.sys.IoError }` creates a new file exclusively (`ReadWriteCreateNew`, no overwrite/symlink follow), writes and closes it; `TempUpload.path(handle)`, `TempUpload.len(handle)`; `TempUpload.cleanup(move handle) needs { std.sys.Fs } fails { std.sys.IoError }` removes the file and consumes the handle. The compiler rejects dropping a `TempUpload`; use `defer TempUpload.cleanup(move handle) ?? ()` or clean before returning. `examples/uploads` parses multipart in an Exchange layer, writes files through `TempUpload`, cleans up and returns a summary; its unit/system checks assert the temp directory is empty even after malformed/oversized requests. `pkg/http.BodyPlan.Spool` (no temp-file runtime lane yet) remains an upstream gap.

### Conditional requests and caching

- `dracula.CacheControl { public, private, no_cache, no_store, must_revalidate, immutable, max_age: Option<u64>, s_maxage: Option<u64> }`; `CacheControl.default()`; `CacheControl.format()` emits directives in deterministic order (`public, private, no-store, no-cache, must-revalidate, immutable, max-age=N, s-maxage=N`) and returns `""` when `public && private` or empty. `MAX_ETAG_BYTES = 128`, `MAX_CACHE_CONTROL_BYTES = 256`.
- `Ctx.set_etag(tag) -> bool` accepts a well-formed weak/strong quoted ETag (etagc bytes, no controls/quotes inside); `Ctx.set_last_modified(ts) -> bool` formats IMF-fixdate via `http.format_date`; `Ctx.set_cache_control(value) -> bool` accepts 1..256 visible bytes and rejects CR/LF/control/DEL; `Ctx.set_cache_policy(cc) -> bool` formats `cc`.
- `Ctx.not_modified(etag, modified = None) -> bool` evaluates the request's `If-None-Match`/`If-Modified-Since` with `http.check_conditions` (GET/HEAD only, weak comparison for `If-None-Match`, floor-second IMS). `Ctx.apply_conditional(etag, modified = None) -> bool` sets valid `ETag`/`Last-Modified` pending headers, then for `304`/`412` replaces `c.res` with an empty-body response (keeping pending headers such as `Cache-Control`) and returns `true`; invalid `etag` leaves it inactive and returns `false`. Handlers can also read `c.header("If-None-Match")` directly.
- Static files use pkg/http's full precondition/range engine rather than these dynamic helpers (including strong `If-Match` and `If-Range` fallback).

### Compression, TLS/HTTP2 and per-route body limits

- **Server response compression is not shipped.** `pkg/http` has only client decompression (`client/decompress.blood`) and no tested server response compression/negotiation helper; `std.compress.gzip` exists, but v0.7 scope gates negotiation on a pkg/http codec. Compress at a reverse proxy (and never negotiate compression on already-compressed content). Revisit when pkg/http adds a bounded server codec.
- **TLS and HTTP/2 are documented proxy-only.** `pkg/http` exposes experimental `BoundServer.run_tls*`/H2 server shells, but the pkg/http README and Blood package guide mark `std.crypto`, BLAKE3, TLS and anything built on them as early pre-alpha and unaudited, so v0.7 does not add a TLS listener or HTTP/2 composition path to core Dracula. Terminate TLS/HTTP2 at a reverse proxy and forward cleartext HTTP/1.1 to Dracula/Exchange; experimental users can compose `pkg/http` directly behind the documented escape hatch.
- **Per-route body limits remain deferred.** Pure `App<S>` uses Dracula's own router and only passes global `Config.max_body` to pkg/http; attaching `http.BodyPlan` caps would require route-policy wiring into the pure router, and post-buffer checks would not prevent memory growth. Exchange layers can call `http.RouterBuilder.add_with_plan` with `BodyPlan.Buffer { max_bytes }` directly; pure apps use global `Config.max_body` until tightly integrated.

## Contracts and tooling (v0.8)

v0.8 makes contracts and tests cheap without adding a runtime generator or dependency. OpenAPI documents reuse `pkg/http`'s `Endpoint`/`openapi` schema code; typed clients and rich contracts come from the compiler-owned `@derive(http.Api)` derive already used by effectful services.

### OpenAPI bridge

- Pure `App<S>`:
  - `App.route_summary(method, pattern, summary) -> bool` sets the OpenAPI summary on an existing route; `pattern` is the full pattern including any group prefix. `App.route_status(method, pattern, status) -> bool` sets the recorded success status (`100..599`); out-of-range values or unknown routes return `false`. These annotations only affect OpenAPI generation, never dispatch.
  - `App.endpoints() -> Vec<http.Endpoint>` projects routes in registration order to `pkg/http` `Endpoint { method, path, summary, status, max_body: None }` rows (no route compilation). `App.openapi() -> str` calls `pkg/http.openapi` on those rows, producing an OpenAPI 3.1 JSON document with one path per pattern, one operation per method, summaries, success status reasons (`201`/`204`/...), and `operationId` derived by pkg/http's `http.derive.name_of` naming convention. Dracula named-route names are not emitted as custom operation IDs and no request/response schemas are inferred from pure handlers; use an effectful service for richer contracts. `App.openapi` does not validate/compile the route table (`finish`/`serve`/`call` do).
  - Contract tests compare `app.openapi()` with `http.openapi([...])` over a hand-written `Vec<http.Endpoint>` table (`src/app/openapi_tests.blood`, `examples/notes/notes_tests.blood`).
- Effectful `@derive(http.Api)`:
  - `service Api` generates `Api.Http.contract() -> http.ApiContract` with `EndpointContract` rows (operation, method, path, status, summary, params, body plan, errors, response type) and `contract.openapi() -> str` (delegates to `http.openapi` via `ApiContract.to_endpoints`; summary-level OpenAPI today).
  - Contract equality tests compare `contract.openapi()` with `http.openapi([...])` hand-written rows (`examples/notes_effect/notes_effect_tests.blood`).
- Reuse rule: `Endpoint`, `EndpointContract`, `ApiContract`, `ParamIn`, `ParamContract` and `http.openapi` come from `pkg/http`; Dracula does not duplicate their schema types or JSON serializer.

### Typed client path

- The compiler owns codegen through `@derive(http.Api)`, so no separate Dracula generator CLI is shipped. For a service `NotesApi`, the derive emits `NotesApi.Http.Client { base: str }` with one typed method per operation (`fails { http.ClientError }`), `NotesApi.Http.Url {}` reverse builders, `NotesApi.Http.Route`, `NotesApi.Http.contract()`, `NotesApi.Http.App`/`handle`.
- Serve the API through `dracula.serve_effectful`/`serve_effectful_on` and test generated clients in memory by providing `NotesApi.Http.App` and `http.Call.Loopback` (or point `base` at a live server). Success responses return typed values or `http.With<T>` (status/headers/body); non-2xx answers fail `http.ClientError.Response { status, .. }`.
- See `examples/notes_effect/notes_effect_tests.blood` for typed client round trips, URL builder assertions and contract agreement.

### Testing helpers

- `TestRequest` + `App.call_request`:
  - `TestRequest.new(method: Method, target: str)`, `get`, `post`, `put`, `patch`, `delete`, `head`, `options`.
  - `header(name, value)` appends a validated header (`http.is_valid_header`), `bearer(token)` replaces `Authorization`, `cookie(name, value)` validates via RFC 6265 format and merges pairs into one `Cookie` header, `body_text(text)`, `body_bytes(bytes)`, `json(value)` (encodes and replaces `Content-Type: application/json`), `form_text(body)` (replaces `Content-Type: application/x-www-form-urlencoded`), `expect_continue()` (replaces `Expect: 100-continue`).
  - `App.call_request(move req) -> TestResponse fails { BuildError }` shares `App.call`'s 1 MiB `CALL_MAX_BODY` limit and parser seam; invalid builder input (bad target/header/Bearer/cookie) yields a plain `400` `TestResponse`.
- `TestResponse.headers(name) -> Vec<str>` returns all values in wire order (the first `content-type` comes from the body helper field); `is_ok()` checks 2xx; `assert_status`, `assert_text`, `assert_text_contains`, `assert_header`, `assert_header_absent` require `std.test.Asserts` (automatically provided inside `test` blocks). Existing `TestResponse` methods are unchanged.
- `TestSession<S>`: linear session wrapping `App<S>`; `new(move app)`, `request(move req)`, `get(target)`, `post_json(value)`, `cookie(name) -> Option<str>`, `cookie_count()`, `close(move session)`. It attaches stored cookies (max `MAX_SESSION_COOKIES = 64`), updates from `Set-Cookie` response headers (replace by name, ignore new entries at cap), and removes cookies with empty value or `Max-Age=0`. `Set-Cookie` with multiple values is read through `TestResponse.headers`.
- Socket fixtures: `socket_connect(port) -> std.os.Fd needs { std.sys.Net } fails { std.sys.IoError }`; `socket_exchange(port, request: str) -> str` and `socket_exchange_bytes(port, request: [u8]) -> str` send raw bytes to `127.0.0.1:port`, read until EOF and return UTF-8-lossy text, stopping at `MAX_TEST_SOCKET_RESPONSE_BYTES = 1_048_576`. Compose with `serve_on`/`serve_*_on` in a task scope; close connected descriptors with `std.sys.Net.close_quiet`.
- Service mocks: `provide` + layers is the mock seam; `LogCapture.Memory` implements both `std.Log` and `LogCapture` with bounded `LogRecord { level, target, message, fields }` storage (`MAX_CAPTURED_LOG_RECORDS = 256`; extra records dropped; spans accepted but not captured). `LogCapture.records()`, `count()`, `clear()`, `LogRecord.field(key)`/`field_count()` let tests assert structured logs without stdout parsing. Std layers (`MemFs`, `Clock.Test`, `Env.Test`, `Stdio.Capture`, `Test.TempDir`) cover common host mocks.
- Docs: [Testing](/guides/testing/) gives recipes; [Migration](/guides/migration/) answers pure/effectful/direct-pkg/http escape-hatch questions with an Express/Hono mapping; [Examples](/guides/examples/) catalogs every runnable example and its system coverage.
- Optional developer loop: `scripts/dev.sh` watches source mtimes with `find -newer` and reruns `blood check .` + `blood test .`; it is outside the runtime package and adds no dependency.

## Escape hatches and limits

### Service-backed handlers (database, files, clock, outbound HTTP)

Blood services are compile-time interfaces. A stored function pointer cannot name `needs`, so a Dracula pure handler cannot call `sql.Db`, `std.sys.Fs`, `std.sys.Clock`, or an HTTP client. This is a language rule that Dracula cannot remove with a wrapper.

Three supported paths cover effectful work:

1. **Setup before serving.** Open files, load config, run migrations, and build pure state in `main` where `needs` and `provide` work. Handlers then use the prepared state.
2. **Effectful bridge (`v0.2`).** Use `@derive(http.Api)` or hand-written `http.App` layers with `needs`, then serve and test them through `dracula.serve_effectful`, `dracula.serve_effectful_on` and `dracula.call_effectful`. The bridge keeps Dracula `Config`, drain and `TestResponse`, while services, layers, middleware wrappers and error mapping follow `pkg/http`. See [Effectful handlers (v0.2)](#effectful-handlers-v02) and `examples/notes_effect`.
3. **Direct `pkg/http` services.** Use `pkg/http`'s service/layer model directly when you need streaming, WebSockets, SSE, typed clients, OpenAPI or advanced lifecycle. Dracula remains a dependency and a small pure layer over it.

This boundary is a v0.2 product decision, not an oversight.

### When to use `pkg/http` directly

- HTTP/2, TLS 1.3, SSE, WebSockets, request streaming, response streaming, large upload spooling.
- Typed `@derive(http.Api)` services, OpenAPI, typed clients.
- Custom sharded `http.Exchange`/`http.App` layouts (services are monomorphic; Dracula's built-in shards cover pure `App<S>` and the supervisor example covers process-per-shard Exchange servers).
- Preemptive handler timeouts, worker response timeouts or cancellation of running worker handlers (pkg/http has no hook yet); Dracula route timeouts are cooperative.
- Peer addresses, TLS scheme or connection counts from the transport (pkg/http exposes none; forwarded trust is explicit hop config and `Metrics.set_connections` is caller-supplied).
- Per-route body limits and custom body plans.

Dracula v0.8 covers the pure route table, effectful `http.App` bridge, `http.Exchange` streaming bridge, bounded worker lane wrappers, pure `App<S>` shards, a supervisor example, the operations server (`serve_ops`), web platform helpers (static files, cookies, forms/multipart, conditional/cache helpers, linear temp uploads) and contracts/tooling (pure/effectful OpenAPI summaries, compiler-generated typed clients, expanded test helpers and migration/example/testing guides). Live request-body streaming, persistent WebSocket sessions, built-in cookie crypto, compressed/TLS/HTTP2 listeners, preemptive/worker timeouts, per-route body limits, sharded Exchange helpers and broader protocol features remain follow-ups.

## Naming and style

- Package and namespace: `dracula`.
- Types: UpperCamelCase (`App`, `Ctx`, `Next`, `Config`, `Method`, `BuildError`, `ToStatus`, `BadJson`, `TestResponse`).
- Functions and methods: snake_case; constructors `Type.new`, `Type.default`.
- Response builders put the status first and take owned bodies, so moves stay visible: `c.text(201, move body)`.
- Request readers borrow or copy and return `Option` / `Result`; they never trap on malformed input.
- No abbreviations beyond `Ctx` (established by the design draft) and `Config`. `Context` and `Response` names are too close to `http.Request`/`http.Response` and add noise in handler signatures.
