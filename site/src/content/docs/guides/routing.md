---
title: Routing
description: Build an App, register routes, configure serving and handle errors.
---

A Dracula app is a linear `App<S>` value: it owns routes, middleware, named
routes and one shared state value. Handlers are `fn(mut Ctx<S>)` function
pointers; they cannot capture locals or declare `needs`/`fails`.

```blood
let app = dracula.App.new(State { ... })
app.get("/users/{id}", show_user)
app.post("/users", create_user)
app.group("/api", { mut g => {
    g.use(require_token)
    g.get_named("api.notes", "/notes/{id}", show_note)
}})
dracula.serve(app)?
```

`App.new(state)` requires `S: std.Portable`; use `()` for stateless apps.

## Registering routes

| Method | Purpose |
|---|---|
| `app.get/post/put/patch/delete/head/options(pattern, handler)` | Register a route for one HTTP method. |
| `app.route(method, pattern, handler)` | Register with an explicit `dracula.Method` (`Get`, `Head`, `Post`, `Put`, `Delete`, `Patch`, `Options`, `Trace`, `Query`). |
| `app.route_named(name, method, pattern, handler)` | Register and record a name for `App.url`. |
| `app.get_named/post_named/...` | Convenience named route registration. |
| `app.group(prefix, \|mut g\| { ... })` | Prefix routes and attach group middleware/handlers. See [Middleware & groups](/guides/middleware/). |
| `app.use_route(method, pattern, middleware)` | Attach middleware to an existing route (fails-free, returns `false` if no route matches). |
| `app.route_timeout(method, pattern, ms)` | Set a cooperative per-route timeout budget; `0` disables. |
| `app.route_summary(method, pattern, summary)` | Set OpenAPI summary metadata (full pattern including group prefix). |
| `app.route_status(method, pattern, status)` | Set OpenAPI success status (`100..599`). |
| `app.url(name, params)` | Reverse a named route; returns `Option<str>`. |
| `app.finish()?` | Validate and compile the app. Idempotent before `serve`. |
| `app.call(...)`, `app.call_request(...)` | Run an in-memory request; see [Testing](/guides/testing/). |
| `app.close()` | Release state without serving. |

## Patterns and precedence

Patterns use `pkg/http`'s router syntax:

- `{name}` captures one path segment, for example `/users/{id}`.
- Inline affixes work, for example `/files/{name}.json`.
- `*rest` captures the trailing path, for example `/assets/*path`.
- Static segments win over parameters, and parameters win over wildcards,
  regardless of registration order.
- `OPTIONS /known-path` returns `405` with `Allow` unless the app registers an
  explicit `OPTIONS` route for that path (this differs from Express's automatic
  OPTIONS response).

Register routes before the first `call` or `serve` in normal use. Adding a route
after compilation clears the compiled router; the next `call`, `finish`, or
`serve` recompiles it.

Duplicate or ambiguous patterns fail with `BuildError` in `finish`, `call`, or
`serve`, including group prefix context and normalized duplicates such as
`/api/users/{id}` and `/api/users/{name}`. Route registration itself is
fail-free so building an app reads like configuration.

## Handlers, state and errors

```blood
fn home(mut c: dracula.Ctx<State>) {
    let n = std.sync.Shared.with_mutex(c.state, { mut s => {
        s.hits += 1
        s.hits
    } })
    c.text(200, "hello $n\n")
}
```

- A handler that returns without writing a response leaves the initial
  `500 Internal Server Error`.
- `c.state` is a view of `Shared<Mutex<S>>`; mutate it with
  `std.sync.Shared.with_mutex`.
- Keep handlers short: they run on the reactor thread. Blocking work belongs on
  the worker lane ([Workers & shards](/guides/workers-shards/)) or should be
  done before serving.
- Handlers stay fail-free. Put fallible work in a helper with `fails { E }` and
  map it through `Ctx.wrap`:

```blood
@derive(Eq, std.Show)
struct MissingUser { id: u64 }

impl dracula.ToStatus for MissingUser {
    fn to_status(_e: MissingUser) -> u16 { 404 }
}

fn load_user(mut c: dracula.Ctx<State>) -> () fails { MissingUser } {
    let id = c.param_u64("id") ?? 0
    if !std.sync.Shared.with_mutex(c.state, { s => s.has(id) }) {
        fail MissingUser { id: id }
    }
    c.text(200, "found $id\n")
}

fn get_user(mut c: dracula.Ctx<State>) {
    c.wrap(try load_user(mut c))
}
```

`Ctx.wrap` accepts `Result<(), E>` where `E: dracula.ToStatus`. Built-in
mappings: `std.NotFound` 404, `std.Malformed` 400, `std.Overflow` 400,
`dracula.BadJson` 422, `std.json.Bad` 422, `std.sys.IoError` 500. A 500 body
stays generic so internal paths never leak. Custom app and group `error`
handlers see the final 500; see [Middleware & groups](/guides/middleware/).

## Default responses and errors

| Situation | Response |
|---|---|
| No route matches | `404 Not Found`, plain text; middleware still runs |
| Path matches, method does not | `405 Method Not Allowed` with `Allow`; middleware still runs |
| Handler leaves response untouched | `500 Internal Server Error`, or custom `error` handler |
| Body over `max_body` | `413` written by `pkg/http` before the handler |
| Header bytes over 8 KiB or more than 32 headers | `414` for oversized target, otherwise `431` |
| Malformed request / ambiguous framing | `400` and connection close, from `pkg/http` |
| `Ctx.wrap` mapped failure | Status from `ToStatus`, standard reason phrase |
| Cooperative route timeout elapsed | `504 Gateway Timeout` after the handler/chain returns |
| Runtime trap in a handler | Process exits `101`; run under a supervisor |

Custom 404/405/500 handlers are available on the app and on groups. JSON problem
envelopes and custom error-body formats remain application code.

## Serving and configuration

```blood
let cfg = dracula.Config {
    addr: dracula.ANY_ADDR,      // default dracula.LOOPBACK (127.0.0.1)
    port: 8080,
    max_conns: 10_000,
    max_body: 1_048_576,
    idle_ms: 60_000,
    write_ms: 30_000,
    drain_ms: 5_000,
    reuseport: false,
    shards: 1,                   // 1..MAX_SHARDS (64)
}

dracula.serve(app)?
dracula.serve_with(app, cfg)?
```

- `dracula.serve` uses default config, binds, watches `SIGINT`/`SIGTERM`, serves
  through `pkg/http`, drains for `drain_ms`, and releases state.
- `dracula.serve_on(listener, app, cfg)` serves a caller-owned listener until
  the task scope is cancelled. It needs `std.sys.Net`, `std.sys.Poll` and
  `std.sys.Clock`, but no signal service — ideal for deterministic tests.
- `Config.validate(cfg)` rejects `shards == 0`, `shards > MAX_SHARDS` and
  `max_conns == 0` with `BuildError.InvalidConfig`.
- `Config.max_body` is the only pre-body cap on the pure `App<S>` path. Per-route
  `BodyPlan` policies are not attached to pure routes; use a global cap or the
  Exchange path. See [Limits & compatibility](/reference/limits/).
- Fixed `pkg/http` limits stay in place: 8 KiB head, 32 header fields, 4 KiB
  read buffers, 256 KiB outbound pipeline, 5 s default drain, 2 s linger.
- `dracula.MAX_SHARDS` is `64`; `dracula.LOOPBACK` and `dracula.ANY_ADDR` are
  host-order IPv4 constants.

For production observability and reloadable settings, use `serve_ops` instead
of `serve_with`; see [Operations & observability](/guides/operations/).
