---
title: Migration & escape hatches
description: Choose pure handlers, effectful handlers or direct pkg/http, with an Express/Hono mental model.
---

Dracula is a small framework over `pkg/http`. Choose the smallest path that covers the work, and move one level down only when a service or protocol feature demands it. This guide answers the three escape-hatch questions: pure handlers, effectful handlers and direct `pkg/http`.

## 1. Start pure: `App<S>`

Tokens of the way the work fits:

- In-memory state, JSON/text/HTML responses, params/query/headers/body parsing, route groups, middleware, redirects, cookies, forms/multipart, conditional/cache helpers and cooperative timeouts.
- Handlers are plain function pointers `fn(mut Ctx<S>)`: they cannot declare `needs` or `fails`; do fallible work in a helper and map errors with `c.wrap(try helper(mut c))` and `ToStatus`.
- State is one `Shared<Mutex<S>>`; use `c.state` with `std.sync.Shared.with_mutex`.
- Serve with `serve`/`serve_with` (signals + drain) or `serve_on` (caller-owned listener, scope cancellation). Operations extras (`/healthz`, `/readyz`, `/metrics`, access logs, request IDs, trusted forwarded headers, settings reload) use `serve_ops`/`serve_ops_on`.
- Test with `App.call`, `TestRequest`/`App.call_request`, `TestResponse`, `TestSession` and assertion helpers; no sockets needed.

```blood
let app = dracula.App.new(NotesState { notes: [], next_id: 1 })
app.get("/notes", list_notes)
app.post("/notes", create_note)
dracula.serve_with(app, dracula.Config { port: 8080 })?
```

## 2. Move to effectful handlers: `@derive(http.Api)` + `serve_effectful`

Use this level when a handler must call services (database, filesystem, clock, outbound client), needs declared failures mapped by `http.Status`, or wants a generated typed contract and client.

| Pure (`App<S>`) | Effectful (`http.App` via `@derive(http.Api)`) |
|---|---|
| `fn handler(mut c: Ctx<S>)` | `service Api { @http.get(path: "/x") fn x(...) -> T fails { E } }` |
| `App.new(State { ... })` + `app.get(...)` | `@derive(http.Api) service` plus a `layer ApiLive: Api needs { Store }` |
| `c.body_json()` in handler | `@http.body(payload)` parameter decoded by pkg/http |
| `c.wrap(try helper(mut c))` + `ToStatus` | `fails { E }` row + `impl http.Status for E` |
| `Ctx.header/bearer/query` | `@http.headers`, `@http.cookies`, `@http.query_params`, `@http.query_struct` |
| `serve`/`serve_with`/`serve_on` | `serve_effectful`/`serve_effectful_on` (same `Config`, signals/drain) |
| `App.call` / `TestResponse` | `call_effectful` or `Service.Http.Client` + `http.Call.Loopback` |
| No generated contract | `Service.Http.contract()`, `contract.openapi()`, `Service.Http.Client`, `Service.Http.Url`, `Service.Http.Route` |
| No shared `http.App` middleware | Wrapping `layer Name: http.App needs { http.App }` (for example bearer auth) |

Comparison in the tree: [examples/notes](https://github.com/RanXom/dracula/tree/main/examples/notes) is a pure `App<NotesState>` API with hand-written JSON; [examples/notes_effect](https://github.com/RanXom/dracula/tree/main/examples/notes_effect) is the same notes domain as `@derive(http.Api)` service `NotesApi` with a `NoteStore` service layer (`NoteStoreFile`), `http.Status` error mapping, generated `NotesApi.Http.Client` and contract, and `serve_effectful`. Its tests replace the store with `NoteStoreMem` in `provide`, use `MemFs` for file persistence, wrap it in `RequireToken: http.App`, and test the typed client over `http.Call.Loopback`.

Migration steps:

1. Describe the endpoints as a `service` with typed parameters and return values and `@http.get/post/...` attributes. Mark request bodies with `@http.body`, forms with `@http.form`, cookies/headers/query with their markers.
2. Move side effects behind services (`needs { Fs }`, etc.) and implement the service with a `layer Name: Service needs { ... }`; keep the API layer thin (`layer ApiLive: Api needs { Store }`).
3. Replace status mapping with `impl http.Status for MyError` (or use `std.NotFound`, `std.Malformed`, `std.Overflow`, `std.sys.IoError`).
4. For middleware, write a wrapping `http.App` layer that forwards `routes` and wraps `handle`; `provide` the layers top-to-bottom.
5. Serve with `dracula.serve_effectful(cfg)`; test with `dracula.call_effectful(...)` or `Service.Http.Client { base }` under `provide { http.Call.Loopback }`.
6. Generate the OpenAPI summary with `Service.Http.contract().openapi()`. For pure routes use `app.route_summary`/`route_status` and `app.openapi()`; tests compare either against a hand-written `http.openapi([...])` table (`examples/notes/notes_tests.blood`, `examples/notes_effect/notes_effect_tests.blood`).

Trade-offs: effectful handlers follow pkg/http's `http.Request`/`http.Response`/`http.Status` types rather than `Ctx`/`ToStatus`, and pure `App.use` middleware does not run on `http.App` layers. Services are compile-time; each process composes one set of layers.

## 3. Go direct to `pkg/http` when its protocol surface is the product

`pkg/http` owns HTTP/1.1/HTTP/2 parsing, TLS 1.3, streaming, worker pools, static file resolution, compression client support and low-level socket lifecycle. Dracula bridges the common cases:

- `serve_streaming` / `serve_streaming_on` / `call_streaming` serve an `http.Exchange` layer (SSE, Pull chunks, WebSocket handoff, observed exchange wrappers, `StaticFiles` static layer, multipart upload example).
- `serve_workers` / `serve_workers_observed` wrap `http.WorkerLane` offload with queue/overload metrics.
- `serve_effectful` serves `http.App` services; `StaticFiles` wraps pkg/http static; `serve_ops` wraps pure `App<S>` with health/metrics/logs.

Use `pkg/http` directly (with Dracula still as a dependency if useful) when you need features not exposed by Dracula's bridge: HTTP/2 server composition, experimental TLS 1.3 (pre-alpha/unaudited - prefer a reverse proxy), custom `BodyPlan.Spool`/`Pipe`/`Worker` policies, incremental SSE/WebSocket sessions, or custom router/Exchange orchestration. You can also mix via `serve_effectful`/`serve_streaming` with hand-written `http.App`/`http.Exchange` layers (for example `examples/notes_effect` `RequireToken`, `examples/streaming` `StreamAuth`, `examples/static` `StaticFiles`).

## Express/Hono mental model

| Express / Hono concept | Dracula equivalent | Difference to keep in mind |
|---|---|---|
| `app.get(path, handler)` | `app.get(path, fn)` or `@http.get` on a service | Pure handlers are function pointers; effectful services use `@derive(http.Api)` and layers. |
| `app.use(middleware)` | `app.use(mw)` with `Next<S>`; group/route middleware via `group`/`use_route` | Caps: 16 global + 8 group + 8 route in a 32-slot chain; middleware cannot be mounted dynamically after `finish` except by current builder order. |
| `req.params`, `req.query`, `req.header` | `c.param`, `c.query`, `c.header`, `c.body_json` | All request bytes are bounded by `Config.max_body` and parsed by `pkg/http` before handlers. |
| `res.json`, `res.send`, `res.status` | `c.json`, `c.text`, `c.html`, `c.empty`, `c.bytes`, `c.redirect` | Response helpers set owned bodies; `c.res` is an `http.Response` escape hatch. |
| `app.locals` / closure state | `App.new(State)` + `Shared<Mutex<S>>` | No capturing closures: state is explicit and shared per app/shard. |
| Express error middleware | `c.wrap(try helper(mut c))` + `ToStatus`; custom `app.error` handler | Error handler runs once on final 500; effectful path uses `fails` + `http.Status`. |
| `cookie-parser` / `req.cookies` | `Ctx.cookie(name)`, `Ctx.set_cookie`/`Ctx.clear_cookie` | Signed cookies are not built in (pre-alpha crypto); use `CookieSigner` service seam or proxy. |
| `express.static` | `StaticFiles` Exchange layer / `static_file` | Static serving is on the `http.Exchange` bridge because pure handlers have no Fs service; `root` must be trusted. |
| `multer` / `formidable` | `Ctx.multipart()` + `MultipartLimits`; `TempUpload` for disk cleanup | In-memory bounded copies in pure path; no temp files unless you create `TempUpload` handles. |
| Express tests / supertest | `App.call`, `TestRequest`/`App.call_request`, `TestSession`, `socket_exchange` | In-memory calls run the real parser/dispatch path; socket fixtures cover wire behavior. |
| `express-openapi` | `App.route_summary`/`route_status`/`App.openapi()`; `Service.Http.contract().openapi()` | Summary-level OpenAPI from pkg/http `Endpoint` rows; rich schemas come from `@derive(http.Api)` services. |

## Escape-hatch questions

1. **Do I need effectful handlers?** Only when handlers must call services or use typed contracts/clients. If all work can run on request data, shared state and pure `Ctx` helpers, stay on `App<S>`: it is smaller, easier to test, and has no service wiring.
2. **Do I need direct `pkg/http`?** Use Dracula's bridges first for effectful `http.App`, streaming `Exchange`, workers, static files and operations. Drop to `pkg/http` directly for protocol/API surfaces Dracula intentionally does not wrap (HTTP/2/TLS composition, custom body plans, low-level Exchange sessions) or experimental features.
3. **Can I mix paths?** Yes, in one process by running separate servers/listeners, or by putting shared behavior in services/layers. Blood services are monomorphic, so generic sharded Exchange/App helpers are not provided; use the supervisor process model or hand-written layers when multi-core is needed.

For signatures and limits see the [API reference](/reference/api/); for testing recipes see [Testing](/guides/testing/); for runnable references see [Examples](/guides/examples/).
