<div align="center">
  <img src="site/src/assets/logo.svg" alt="Dracula" width="112" height="112">
  <h1>Dracula</h1>
  <p>A small, fast Express/Hono-style web framework for Blood, built on <code>pkg/http</code>.</p>
  <p>
    <a href="https://github.com/RanXom/dracula/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/RanXom/dracula/ci.yml?branch=main&amp;label=ci&amp;style=flat-square&amp;color=b91c1c" alt="CI status"></a>
    <a href="https://github.com/RanXom/dracula/releases"><img src="https://img.shields.io/github/v/tag/RanXom/dracula?sort=semver&amp;label=release&amp;style=flat-square&amp;color=b91c1c" alt="Latest release"></a>
    <a href="package.blood"><img src="https://img.shields.io/badge/Blood-0.0.23-b91c1c?style=flat-square" alt="Blood 0.0.23"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-b91c1c?style=flat-square" alt="MIT license"></a>
    <a href="https://dracula-docs.shizain.me"><img src="https://img.shields.io/badge/docs-online-b91c1c?style=flat-square" alt="Documentation"></a>
  </p>
  <p><a href="https://dracula-docs.shizain.me">Documentation</a> · <a href="https://dracula-docs.shizain.me/getting-started/">Getting started</a> · <a href="https://dracula-docs.shizain.me/guides/examples/">Examples</a> · <a href="https://dracula-docs.shizain.me/reference/api/">API reference</a></p>
</div>

Dracula gives small services the ergonomics of route tables, handlers, middleware, JSON helpers, shared state and graceful shutdown while keeping the framework surface small and bounded. Parsing, deadlines, body limits, framing and drain stay in `pkg/http`.

## Highlights

- `dracula.App<S>` with `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `route`, `use`, `finish`, `call` and `close`.
- Linear `App<S>` owning one `Shared<Mutex<S>>`, so state sharing is explicit and shutdown releases it once.
- Onion middleware `fn(mut Ctx<S>, move Next<S>)`: 16 global, 8 group-scoped and 8 route-scoped slots, composed into a bounded 32-slot chain with no per-request allocation.
- Ctx request readers for params, query strings, headers, bearer tokens, bodies and JSON, plus response writers for text, HTML, JSON, bytes, empty, redirects and validated headers.
- `Ctx.wrap` maps `Result<(), E>` failures to HTTP statuses through `dracula.ToStatus`.
- Route groups with prefixes and scoped middleware, custom 404/405/500 handlers on app or group, and named routes with `App.url(name, params)` reverse lookup.
- `serve`, `serve_with` and `serve_on` with SIGINT/SIGTERM drain, scoped cancellation, loopback default bind and configurable limits.
- Pooled request buffers capped at 64 buffers x 8 KiB; larger uploads are freed instead of retained.
- Prebuilt router matching and dispatch with zero steady-state heap allocations once buffers are pooled.
- Effectful bridge for `pkg/http` `http.App` services derived with `@derive(http.Api)` or written as layers: `serve_effectful`, `serve_effectful_on` and `call_effectful` share Dracula `Config`, SIGINT/SIGTERM drain, statistics-friendly `TestResponse` and mock-service tests.
- Streaming bridge over `pkg/http` `http.Exchange`: `serve_streaming`/`serve_streaming_on`/`call_streaming` with chunked Pull responses, bounded live SSE queues (`sse_config`), SSE retry formatting, WebSocket 101 handshake helper (`websocket_accept`) and upgrade handoff.
- Bounded worker lane helpers over `pkg/http` `WorkerPool`: `WorkerConfig`, `open_worker_pool`, `serve_workers` and `serve_workers_on` with queue caps, `503` shedding + `Retry-After`, response-size caps and shared-state rules.
- In-process `SO_REUSEPORT` shards for pure `App<S>` via `serve_shards`, `serve_shards_until` and `serve_shards_on`, `Config.shards` validation and per-shard state factories.
- Process-supervisor example with pre-bind readiness probes, crash restart with exponential backoff, SIGHUP rolling restart and SIGTERM cleanup.
- Operations server `serve_ops`/`serve_ops_on`: reserved `/healthz`, `/readyz` and `/metrics`, pluggable `HealthCheck`, bounded structured access logs, request IDs, explicit forwarded-header trust, cooperative per-route timeouts and a validated SIGHUP-reloadable settings file.
- Metrics hooks and text exposition: `Metrics` service (`Metrics.Memory`/`Metrics.Null`), `MetricsSnapshot`, fixed-bucket latency histogram, worker queue/overload counters and `ObservedExchange`/`MeteredWorkerLane`/`serve_workers_observed` wrappers for `http.Exchange`/worker paths.
- Static file serving through the `StaticFiles` Exchange layer and `static_file` helper: `pkg/http` traversal/symlink checks, ranges, conditional GET, HEAD/308, content sniffing, 16 MiB configurable cap and cache header sanitization.
- Pure cookie, form and multipart helpers on `Ctx`: `cookie`/`set_cookie`/`clear_cookie`, `form`/`multipart` with bounded field/part/file limits, plus a linear `TempUpload` for explicit disk/temp cleanup and an injectable `CookieSigner` service seam.
- Conditional and cache helpers: `CacheControl`, `Ctx.set_etag`, `Ctx.set_last_modified`, `Ctx.set_cache_control`, `Ctx.set_cache_policy`, `Ctx.not_modified` and `Ctx.apply_conditional`.
- OpenAPI bridge for pure `App<S>` route tables (`App.route_summary`, `App.route_status`, `App.endpoints`, `App.openapi`) reusing `pkg/http.Endpoint`/`http.openapi`, plus compiler-generated typed contracts/clients (`Service.Http.contract()`, `Service.Http.Client`, `Service.Http.Url`) for `@derive(http.Api)` services.
- Expanded test helpers: `TestRequest`/`App.call_request`; `TestResponse.headers`, `is_ok` and `assert_*`; linear cookie-preserving `TestSession`; `socket_exchange` raw socket fixtures; `LogCapture.Memory` service mock layer. Migration, testing and example gallery guides in `docs/`.

## Quick start

Build and run the hello example from a checkout:

```sh
blood build example.hello.main -o hello
./hello
```

Then request `http://127.0.0.1:8080/`. The handler increments shared state and returns `hello 1`, `hello 2`, and so on.

A minimal app looks like this:

```blood
namespace hello

@derive(Copy)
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

`package.blood` declares the `dracula` package, its capabilities and the `http` dependency. Other examples:

- `examples/notes/notes.blood` - in-memory JSON notes CRUD in one `/notes` group with named routes and validation plus 400/404/405/422 outcomes.
- `examples/notes_effect/notes_effect.blood` - file-backed JSON notes using `@derive(http.Api)`, a `NoteStore` service layer needing `std.sys.Fs`, a mock layer test and a wrapping auth layer.
- `examples/auth/auth.blood` - group-scoped bearer-token middleware on the `/secret` group (routes plus unmatched paths under that prefix).
- `examples/streaming/streaming.blood` - `/api` group with auth wrapper layer, chunked Pull `/chunks`, live SSE `/events` + `/notify`, slow-client overflow, and WebSocket handshake/echo `/ws`.
- `examples/workers/workers.blood` - blocking `/api/work` worker route beside inline `/api/inline`, shared `WorkStats` service state, `503` + `Retry-After` queue shedding and body caps.
- `examples/shards/shards.blood` - four per-shard `App<ShardState>` instances behind one `SO_REUSEPORT` port.
- `examples/supervisor/` - supervisor + `SO_REUSEPORT` worker server binaries demonstrating crash restart and rolling replacement.
- `examples/ops/ops.blood` - pure operations server with file-backed readiness, structured access logs, request IDs, forwarded-header trust reload, `/metrics` and a cooperative timeout route.
- `examples/static/static.blood` - static file server using the `StaticFiles` Exchange layer with cache headers, ranges and conditional requests.
- `examples/uploads/uploads.blood` - multipart uploads with bounded parsing, `TempUpload` files and cleanup after each request.
- `examples/capped/capped.blood` - a one-connection cap used by the overload test.

### Route groups and named routes

```blood
let app = dracula.App.new(State { notes: [] })
app.group("/api", { mut g => {
    g.use(require_token)
    g.not_found(api_missing)
    g.method_not_allowed(api_method)
    g.error(api_error)
    g.get_named("api.notes", "/notes/{id}", show_note)
}})
app.get("/secret", secret)
app.use_route(.Get, "/secret", audit)     // one route-scoped middleware
let link = app.url("api.notes", ["42"])   // Some("/api/notes/42")
```

Group prefixes join like `pkg/http` mount prefixes; group middleware wraps group routes and unmatched paths under the prefix; custom handlers fall back from group to app. See [docs/public-api.md](docs/public-api.md#route-groups-named-routes-and-custom-handlers-v03).

### Streaming and real-time

Streaming is an opt-in bridge over `pkg/http`'s `http.Exchange` service; pure `App<S>` and its Dispatch stay unchanged. Give Dracula an Exchange layer (groups via `b.push_prefix`, `b.add_stream` for SSE, `RouteKind.Upgrade` for WebSocket) plus `Ticker`/`SseHub`/`WorkerLane`/`PipeLane` providers:

```blood
provide {
    std.sys.Host,
    http.SseHub.MemoryWithKey(key, http.SseHubConfig {}),
    http.Ticker.None, http.WorkerLane.None, http.PipeLane.None,
    StreamingExample, StreamAuth,
} {
    dracula.serve_streaming()?
}
```

- `serve_streaming(cfg)` binds with Dracula `Config` and drains on SIGINT/SIGTERM; `serve_streaming_on(listener, cfg)` serves a caller-owned listener until scope cancellation.
- `call_streaming(TestReq, cfg)` answers single-shot buffered/Pull requests in memory and maps route conflicts to `BuildError`.
- `dracula.sse_config(max_queue_bytes, heartbeat_ms, write_timeout_ms)` builds bounded `http.SseConfig` (256 KiB, 15 s keep-alive, 30 s write timeout defaults); `dracula.sse_retry(ms)` formats `retry: N` for raw/Pull SSE producers.
- `dracula.websocket_accept(req) -> Option<http.ResponseHead>` validates the RFC 6455 handshake and builds the 101 head; handoff uses `Outcome.Upgrade` + `on_upgrade` with `pkg/http` `DetachedConn`/`Duplex`/frame codec.
- Slow SSE clients overflow at the per-stream queue bound and are unsubscribed/closed; `on_close` and `SseHub` cleanup release state. See [docs/public-api.md](docs/public-api.md#streaming-and-real-time-v04) for the exact responsibilities and limits.

### Workers and multi-core serving

Worker offload is opt-in on the `pkg/http` `Exchange` path. The pure `App<S>` dispatch path stays single-threaded per shard.

```blood
pub fn main() fails { std.sys.IoError, dracula.BuildError } {
    provide {
        std.sys.Host,
        std.tasks.Tasks = std.tasks.PoolTasks,
        http.Ticker.None, http.SseHub.None, http.PipeLane.None,
        WorkStatsMem, WorkHandler, WorkExchange,
    } {
        dracula.serve_workers(dracula.Config {}, dracula.WorkerConfig {
            workers: 1,
            max_in_flight: 1,
            retry_after_secs: Option.Some(3),
            max_response_bytes: 4096,
        })?
    }
}
```

- `WorkerConfig` maps to `http.WorkerConfig`: `workers: 0` lets pkg/http choose `min(max_in_flight, 4)` bounded by `WorkerPool.max_workers()`; explicit counts above that limit fail `BuildError.WorkerLimitExceeded`. `max_in_flight` caps admitted worker jobs (`0` sheds every worker request with `503`); `retry_after_secs` adds `Retry-After`; `max_response_bytes: 0` uses pkg/http's 16 MiB default.
- `open_worker_pool(worker)` creates and maps the bounded pool; `serve_workers(cfg, worker)` owns pool startup/close/join around `serve_streaming`, and `serve_workers_on(listener, cfg, worker)` serves a caller-owned listener until scope cancellation. Routes declare `http.BodyPlan.Worker { max_bytes: ... }`; queue-full responses are `503 Service Unavailable` with the configured `Retry-After`.
- State rules: `http.WorkerHandler` is `shareable` and runs concurrently on worker tasks. Shared mutable state must live behind an explicit synchronized service (`std.sync.Mutex`/`Atomic`/`Shared`), as `WorkStatsMem` does; request locals are per-job. `http.Exchange` hooks (`check_head`, `handle`, `on_send`, `pull`, `on_close`) stay on the reactor thread and `WorkerHandler` must not capture or mutate reactor-owned state.
- pkg/http currently has no per-response worker timeout or cancellation of a running `WorkerHandler.handle`; `WorkerPool.close` cancels queued jobs and drains started ones. Dracula does not fake this layer; use handler-level timeouts until pkg/http exposes cancellation.
- In-process shards for pure apps: `serve_shards(cfg, make_app)` binds `cfg.shards` `SO_REUSEPORT` listeners, calls `make_app(shard_id)` and `App.finish()` on each shard task, and stops on SIGINT/SIGTERM. `serve_shards_until(cfg, stop, make_app)` and `serve_shards_on(listeners, stop, make_app, cfg)` expose the same loop for embedding/tests. Each shard is a separate `App<S>` with isolated state; `Config.shards == 0` fails `BuildError.InvalidConfig` before binding.
- Pure shards have no graceful drain or reload handle (`serve_sharded_until` closes sockets on stop) and cannot use `SseHub`/`WorkerLane`/`Ticker`/`PipeLane`. For multi-core effectful/streaming servers, run multiple processes on one port with `reuseport: true` under a supervisor. `examples/supervisor` shows the POSIX process model: it spawns N workers, waits until each new pid answers `/` before treating it as ready, restarts crashed children with exponential backoff (100 ms doubling to 5 s), rolls all children on SIGHUP (start replacement, verify pid, then SIGTERM old), and terminates children on SIGINT/SIGTERM. `SO_REUSEPORT` is POSIX-only; Windows cannot use this multi-process model.

### Operations and observability

`dracula.serve_ops` serves a pure `App<S>` with health probes, metrics, structured access logs, request IDs, forwarded-header trust and a reloadable policy file, without requiring pure handlers to carry IO services:

```blood
provide {
    std.sys.Host,
    dracula.HealthCheck.Default,  // or a custom HealthCheck layer (files, state, backing services)
    std.Log.Null,                 // replace with a std.Log layer to ship access events
} {
    let app = dracula.App.new(State { hits: 0 })
    app.get("/", home)
    app.route_timeout(.Get, "/slow", 50)  // cooperative budget in milliseconds
    dracula.serve_ops(app, dracula.Config {}, dracula.OpsConfig {
        settings_path: Option.Some("ops.conf"),
    })?
}
```

- Reserved paths (`/healthz`, `/readyz`, `/metrics`) are answered outside the app, accept `GET`/`HEAD` (other methods get `405` with `Allow: GET, HEAD`), add `Cache-Control: no-store`, and are excluded from request metrics and access logs. Draining flips `/readyz` to `503` while `/healthz` stays live.
- `HealthCheck` is a provided service (`check(HealthKind.Live|Ready) -> HealthStatus.Healthy|Unhealthy`). `serve_ops` evaluates checks at startup and every `OpsConfig.health_interval_ms` (`10..60000`, default `250`) outside handler dispatch, caching only the flags; probe responses stay generic (`ok`, `unhealthy`, `not ready`, `not ready (draining)`).
- `OpsRuntime` (`access_log`, `request_id`, `metrics`, `trusted_forwarded_hops` 0..8) is parsed from a bounded `key=value` file (`std.text`/lines limits: 4 KiB, 32 lines, known keys only, duplicates and malformed booleans rejected). `serve_ops` reads it at startup (`BuildError.InvalidConfig` rejects bad config before serving) and re-reads it on `SIGHUP`; invalid reloads are logged and counted, keeping the previous policy. Listener, limits, `health_interval_ms` and `settings_path` are startup-only and need a restart.
- Request IDs: `serve_ops` echoes a validated client `X-Request-Id` (1..128 visible ASCII bytes) or generates `rq-N`, adds the header when enabled and exposes it through `Ctx.request_id()`. Forwarded metadata (`Ctx.client_ip()`, `Ctx.forwarded_proto()`, `Ctx.forwarded_host()`) comes only from validated `Forwarded`/`X-Forwarded-*` headers when `trusted_forwarded_hops` is non-zero; `0` ignores them and `>8` is rejected. Hop selection walks trusted entries from the right; header bytes/elements are capped (2 KiB/16). This is explicit deployment trust, not peer-IP verification: `pkg/http` exposes no peer address.
- Access logs are structured `std.Log` events (`target = "dracula.access"`, message `"request"`, fields `method`, `path` (capped 200 bytes), `status`, `bytes`, `duration_ms`, `request_id`, `client_ip`). `serve_ops` queues at most 64 events per turn and flushes after each reactor turn; drops increment `dracula_log_records_dropped_total`. Bodies, query strings and `Authorization` headers are never logged.
- Metrics cover request totals, response status classes (`1xx`..`5xx`), a 13-bucket cumulative latency histogram (`1..10000` ms and `+Inf`), in-flight gauge, worker queue depth, worker overload drops, optional connection count, log drops and config reload success/failure. `Metrics.Memory`/`Metrics.Null` implement the shareable `Metrics` service; `MetricsState` provides the same single-threaded accumulator, snapshot and Prometheus-style text exposition. `MetricsSnapshot.connections` stays `.None` unless a hook calls `Metrics.set_connections` (`pkg/http` exposes no active connection count).
- Per-route timeouts are cooperative, not preemptive: `App.route_timeout(method, pattern, ms)` sets a budget and dispatch returns `504 Gateway Timeout` after the handler/chain returns if the budget elapsed; handlers can stop early with `Ctx.timed_out()`, `Ctx.deadline_ms()` or `Ctx.timeout_ms()`. `pkg/http` cannot cancel a running handler.
- Exchange/worker paths get observation layers: `ObservedExchange` records response metrics and reduced access events on `on_send`; `MeteredWorkerLane` updates queue depth and overload drop counts; `serve_workers_observed` wraps `serve_workers` with both. Parser, body and header refusals handled before Exchange hooks are not counted.
- `examples/ops` demonstrates these features over real sockets; `examples/workers` uses `serve_workers_observed` and exposes `/api/metrics`.

See [docs/public-api.md](docs/public-api.md#operations-and-observability-v06) for the full contracts and limits.

### Web platform features

v0.7 adds static files, cookies, forms/multipart, conditional requests and caching helpers while keeping pure `App<S>` handlers free of IO services. TLS and server response compression are intentionally proxy-only (see limits below).

**Static files** need `std.sys.Fs`, so they run on the `http.Exchange` bridge rather than inside pure `App<S>` handlers:

```blood
let root = std.path.OsPath.from_str("public")
provide {
    std.sys.Host,
    http.Ticker.None, http.SseHub.None, http.WorkerLane.None, http.PipeLane.None,
    dracula.StaticFiles(move root, dracula.StaticOptions {
        cache_control: Option.Some("public, max-age=60"),
        max_file_bytes: 16_777_216u64,  // default 16 MiB
        symlinks: dracula.StaticSymlinks.Forbid,
    }),
} {
    dracula.serve_streaming()?
}
```

- `StaticFiles` registers `GET /` and `GET /*path` (HEAD fallback and 405 Allow come from `pkg/http`). `StaticOptions` maps `index` (default `index.html`), `cache_control`, `symlinks` (`Forbid` default or `WithinRoot`), `redirect_trailing_slash`, `max_file_bytes` (413 above cap), `nosniff` and `sniff_content_type`.
- `static_file(root, relative_path, req, options)` wraps `pkg/http`'s `serve_file` for custom Exchange layers and URL prefixes; see `examples/static`.
- Files serve with ETag/Last-Modified, byte ranges (`206`/`416`), `If-Match`/`If-None-Match`/`If-Modified-Since` (`304`/`412`), HEAD and `Cache-Control`; CR/LF in `cache_control` is dropped by `pkg/http`.
- Traversal, encoded dots/slashes, NUL/control bytes, bad index names and symlink escapes are rejected (404) after testing against seeded paths. `root` must be a trusted directory tree: `std.sys.Fs` lacks handle-relative `open_at`, so symlink policies cannot defeat concurrent directory swaps by untrusted writers.

**Cookies, forms and multipart** are pure `Ctx` helpers:

- `c.cookie(name) -> Option<str>` reads the first RFC 6265 pair; malformed cookies never trap and return `None`.
- `c.set_cookie(name, value, CookieOptions { http_only=true, secure=true, same_site=SameSite.Lax, path="/", max_age=None }) -> bool` appends a validated `Set-Cookie` header (multiple calls preserve order). `c.clear_cookie(name, path = "/") -> bool` sets `Max-Age=0`. Names/values/paths are capped (64/4096/512 bytes) and CR/LF/`;`/`SameSite=None` without `Secure` are rejected.
- `c.form(FormLimits { max_fields=128, max_field_bytes=16384, max_body_bytes=1048576 }) -> FormData fails { FormError }` decodes `application/x-www-form-urlencoded` with first-wins `get`/`get_all`. `c.multipart(MultipartLimits { max_parts=32, max_headers=16, max_header_bytes=4096, max_field_bytes=16384, max_file_bytes=1048576, max_body_bytes=1048576, max_filename_bytes=255 }) -> MultipartForm fails { FormError }` parses strict `multipart/form-data` into fields and in-memory `UploadFile` parts (`field`, `filename`, `content_type`, `bytes`).
- `FormError` maps malformed syntax/UTF-8 to 400, wrong `Content-Type` to 415 and over-limit bodies/fields/parts to 413. Malformed boundaries, folded headers, duplicate headers, path separators/control bytes in filenames and truncated bodies are rejected; multipart parts never create temp files in the pure path.
- For disk spooling, `TempUpload.create(dir, name, bytes)` writes a new exclusive file (`O_EXCL`) and returns a linear handle that must be consumed with `TempUpload.cleanup(move handle)`, which closes and removes it; use `defer TempUpload.cleanup(move handle) ?? ()`. `examples/uploads` parses multipart, spools through `TempUpload`, cleans up and returns a summary.
- Signed/encrypted cookies are not built in because Blood's crypto is pre-alpha and unaudited; an injectable `CookieSigner` service (`sign`/`verify`) marks the seam for effectful layers or a trusted proxy, as in `docs/public-api.md`.

**Conditional requests and caching** for dynamic responses:

- `c.set_etag(tag)`, `c.set_last_modified(ts)`, `c.set_cache_control(value)` and `c.set_cache_policy(CacheControl { ... })` validate and set pending headers; `CacheControl.format()` builds `public`/`private`/`no-store`/`no-cache`/`must-revalidate`/`immutable`/`max-age`/`s-maxage`.
- `c.not_modified(etag, modified = None) -> bool` evaluates `If-None-Match`/`If-Modified-Since`; `c.apply_conditional(etag, modified = None) -> bool` sets validators and answers `304`/`412` (GET/HEAD rules from `pkg/http`), leaving pending headers intact. Static files keep pkg/http's stronger full precondition/range handling.

**Not shipped in v0.7:** server response compression, built-in cookie crypto, TLS/HTTP2 listeners, and per-route body limits on pure `App<S>`. `pkg/http` provides only client decompression (no tested server compression codec), its TLS/`std.crypto` packages are pre-alpha/unaudited, and pure router routes do not attach `BodyPlan` policies; terminate TLS, HTTP/2 and compression at a reverse proxy and use global `Config.max_body`, or use `pkg/http` directly for Exchange `BodyPlan`/TLS experiments. See [docs/public-api.md](docs/public-api.md#web-platform-features-v07).

### Contracts, client typing and testing

- Pure route contract: annotate routes with `app.route_summary(method, pattern, summary)` and `app.route_status(method, pattern, status)` (full pattern including group prefix), then call `app.endpoints() -> Vec<http.Endpoint>` or `app.openapi() -> str`. `App.openapi()` delegates to `pkg/http.openapi` over `http.Endpoint` rows, giving the same OpenAPI 3.1 summary document as a hand-written endpoint table; tests compare both (`src/app/openapi_tests.blood`, `examples/notes/notes_tests.blood`). Route compilation is not run by `openapi`; call `finish`/`serve` when validation is needed.
- Effectful contract and typed client: `@derive(http.Api)` generates `Service.Http.contract() -> http.ApiContract`, `contract.openapi()`, `Service.Http.Client { base }` with typed operations, `Service.Http.Url {}` reverse URL builders, `Service.Http.Route`, `Service.Http.App`/`handle`, and typed error/status mapping. The compiler owns codegen; Dracula documents and tests this path rather than shipping a separate generator. Serve with `serve_effectful`; test clients in memory with `provide { http.Call.Loopback }` (`examples/notes_effect/notes_effect_tests.blood`).
- In-memory helpers: `TestRequest` (fluent headers, bearer, cookies, JSON, form/body, expect-continue) with `App.call_request`; `TestResponse.headers(name)` for repeated headers; assertion methods `assert_status`, `assert_text`, `assert_text_contains`, `assert_header`, `assert_header_absent` (provided `std.test.Asserts` in tests); linear `TestSession<S>` that replays `Set-Cookie` cookies across requests (64-cookie cap) and clears on empty/`Max-Age=0`; `socket_connect`/`socket_exchange`/`socket_exchange_bytes` raw socket fixtures (1 MiB response cap); `LogCapture.Memory` mock layer implementing `std.Log` + `LogCapture` with bounded `LogRecord` capture (256 records).
- Guides: [docs/testing.md](docs/testing.md), [docs/migration.md](docs/migration.md) (pure → effectful → direct `pkg/http`, Express/Hono mapping, escape-hatch answers), [docs/examples.md](docs/examples.md) (example gallery), [docs/public-api.md](docs/public-api.md#contracts-and-tooling-v08).

### Effectful handlers

Effectful endpoints keep using `pkg/http`'s service/layer model so handlers can access files, clocks, databases or outbound clients through `needs`. Dracula keeps the pure `App<S>` unchanged and adds a small bridge for serving and testing those `http.App` services:

```blood
@derive(http.Api)
service NotesApi {
    @http.get(path: "/notes/{id}")
    fn get(id: u64) -> Note fails { std.NotFound }
}

pub fn main() fails { std.sys.IoError, dracula.BuildError } {
    provide { std.sys.Host, NoteStoreFile, NotesApiLive, NotesApi.Http.App } {
        dracula.serve_effectful()?
    }
}
```

- `dracula.serve_effectful(cfg)` binds with Dracula `Config` and drains on SIGINT/SIGTERM; route conflicts surface as `dracula.BuildError` before the listener opens.
- `dracula.serve_effectful_on(listener, cfg)` serves a caller-owned listener until scope cancellation for tests and embedding.
- `dracula.call_effectful(method, target, headers, body)` returns `TestResponse` for in-memory tests with mock `provide` layers.
- Middleware is a wrapping `layer Name: http.App needs { http.App }`; pure `App.use` middleware remains the pure-App path.
- Responses use `http.Response`, failures use the layer's `fails` row with `impl http.Status`, and `Ctx`/`ToStatus` still belong to pure `App<S>`. See [docs/public-api.md](docs/public-api.md#effectful-handlers-v02).

## Repository layout

- `src/app/`, `src/request/`, `src/effectful/`, `src/streaming/`, `src/workers/`, `src/ops/` and `src/static/` - library modules, with sibling tests beside them.
- `src/tests/app/` and `src/tests/socket/` - cross-cutting, property and socket test suites.
- `examples/<name>/` - runnable examples and their tests.
- `bench/fixtures/` - Blood microbenchmarks and server fixtures; `bench/loadgen/` - Go load generator; `bench/*.py` and `bench/*.sh` - runners and report tools.
- `scripts/` - check, hardening, system, audit, benchmark and release gates plus optional `scripts/dev.sh` polling loop; `tests/system/run.py` - real-binary system suite; `bench/longrun.py` - pinned-host idle/soak/overload checks.
- `docs/public-api.md`, `docs/testing.md`, `docs/migration.md`, `docs/examples.md`, `CHANGELOG.md`, `LICENSE` - repository-facing docs.
- `site/` - static documentation website (Astro + Starlight, built with Bun) with landing page, guides, API reference, Pagefind search, a Blood syntax grammar, generated `/llms.txt`/`/llms-full.txt`/raw Markdown for agents, internal link checker, Dockerfile and Coolify deployment notes.
- `.github/workflows/` - CI (Blood check/tests/lint/audit, real-binary system suite, Python/Go tests, docs site build/link check/container smoke, PR summary bot) and release gate (`scripts/release_check.sh` on tags/manual dispatch).

## Verification

The scripts keep compiler, test and benchmark workers bounded to four:

```sh
blood check .
blood test .
blood lint .
./scripts/audit.sh
./scripts/hardening.sh
./scripts/system.sh
./scripts/bench.sh
./scripts/release_check.sh
```

`scripts/release_check.sh` runs the full gate: check, lint, static audit, Blood tests, seeded hardening, fuzz targets, real-binary system scenarios, Go loadgen tests, Python tooling tests, microbenchmarks and a load smoke run.

Docs site checks use Bun 1.5+ (no Node required):

```sh
cd site
bun install --frozen-lockfile
bun run build
bun run check-links
```

## Performance snapshot

Measured on the release host (16 vCPU, shared by server and load generator, 2 s cells, 500 ms warmup):

- Closed-loop keep-alive plain text at concurrency 16: 107,103 goodput/s in the comparison run (106,835 in the suite run), p50 0.120 ms.
- Raw `pkg/http` Handler baseline: 128,088 goodput/s; `pkg/http` App serving 121,886. Dracula reaches about 83.6% of raw Handler goodput and about 87.9% of `pkg/http` App serving in this run.
- Open-loop offered rates of 20k, 40k, 60k and 75k req/s all delivered with zero errors and zero overload drops.
- In-memory plain dispatch: 1,475 ns median. Router match: 6.15 ns static, 23.65 ns parameter, 59.55 ns wildcard, 12.96 ns miss.
- v0.5 pinned-host long-run evidence (not re-run for v0.6-v0.8): 1,000 idle connections at RSS 2,888 KiB/fds 6 -> 1,006 -> 6; 10-minute soak delivered 13,816,016 of 13,829,663 iterations (99.90%, 13,647 client-side scheduler drops); 120% overload recovered to 101.0% of baseline.

The 90% raw-goodput and 2 us p50-delta targets were missed; see the release notes and full benchmark report in the project docs for the breakdown and open follow-ups.

## Known limits

- Handlers are pure function pointers and cannot call Blood services directly. Prepare data in `main` or state, or use `pkg/http` layers for effectful work.
- v0.8 serves cleartext HTTP/1.1 with one reactor thread per process or shard. TLS/HTTP/2 termination, server response compression, per-route body limits on pure `App<S>` and persistent WebSocket sessions remain out of scope (see below).
- Worker routes need the `Exchange` path; pure `App<S>` has no worker offload. pkg/http exposes no response timeout or running-handler cancellation yet.
- Pure `App<S>` shards have per-shard state and no drain/reload handle; multi-core effectful/streaming serving uses separate processes with `reuseport: true` (POSIX only).
- One global `max_body` applies on the raw handler path; per-route body limits are not available.
- Runtime traps exit with status 101 and skip drain; run servers under a supervisor (see `examples/supervisor`).
- `Next.run` is one-shot by convention; calling it twice runs the rest of the chain twice.
- Route timeouts are cooperative only: dispatch checks the elapsed budget after the handler returns and `Ctx.timed_out()` lets handlers stop early; pkg/http cannot preempt a running handler. Worker response timeout/cancellation is still an upstream gap.
- Forwarded-header trust is a static trusted-hop count from explicit config, not peer-IP verification; pkg/http exposes no peer address or TLS/scheme data. Parser/body/accept refusals never reach Exchange hooks, so access logs and metrics count only dispatched/exchange-produced responses. Connection count is unset unless supplied with `Metrics.set_connections`.
- `/metrics` is a small bounded text exposition only; no hosted dashboard or OpenTelemetry SDK ships. `serve_ops` is separate from `serve`/`serve_effectful`/`serve_streaming`; reload applies only `OpsRuntime` settings, not listener/limit/health-interval changes.
- Static files require the `http.Exchange` bridge (`StaticFiles`/`static_file`) because pure handlers cannot call `std.sys.Fs`; `root` must be trusted and pkg/http's documented TOCTOU caveat for intermediate directory symlink swaps remains until `std.sys.Fs` exposes handle-relative opens.
- Signed/encrypted cookies have no built-in crypto (`CookieSigner` is an injected seam); TLS/HTTP2 listeners are proxy-only because pkg/http's TLS and Blood crypto are pre-alpha/unaudited; server response compression is not shipped because pkg/http has no tested server codec.
- Multipart parsing is in-memory under `Config.max_body` plus `MultipartLimits`; the pure parser creates no temp files. `TempUpload` provides explicit linear disk spooling/cleanup when an application needs files, but pkg/http `BodyPlan.Spool` is not yet produced. Per-route body limits remain unavailable on pure `App<S>`; use global `Config.max_body` or `pkg/http` Exchange `RouterBuilder` body plans.
- Pure-route OpenAPI is summary-level only (method/path/summary/status and pkg/http-derived operationId; no per-route request/response schemas or custom operation IDs); rich typed contracts come from `@derive(http.Api)` services. `App.openapi` does not compile/validate routes. Test assertion helpers need `std.test.Asserts` (auto-provided in tests). `scripts/dev.sh` is an optional mtime polling loop, not a compiler watch server.
- `App` is linear. In tests, place `defer App.close(move app)` right after `App.new` so early `?` returns release state.

## Documentation

- [Documentation site](https://dracula-docs.shizain.me) - hosted docs with guides, API reference, raw Markdown copy controls and `/llms.txt` for agents; source lives in `site/` (Astro + Starlight, Bun). Local dev: `cd site && bun run dev`; deploy via `site/Dockerfile` on Coolify (see [site/README.md](site/README.md)).
- [docs/public-api.md](docs/public-api.md) - routes, handlers, middleware, request/response helpers, config, contracts, testing and escape hatches.
- [docs/testing.md](docs/testing.md) - in-memory requests/sessions, assertions, socket fixtures, service mocks and contract tests.
- [docs/migration.md](docs/migration.md) - pure to effectful to direct `pkg/http`, Express/Hono mapping and escape-hatch answers.
- [docs/examples.md](docs/examples.md) - runnable example gallery and system coverage.
- [CHANGELOG.md](CHANGELOG.md) - release notes, verification and measured results.
- [AGENTS.md](AGENTS.md) - repository layout, tooling and workflow notes for agents.

## License

MIT. See [LICENSE](LICENSE).
