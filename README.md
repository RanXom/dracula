# Dracula

Dracula is a small Express/Hono-style web framework for Blood, built on `pkg/http`'s low-level HTTP/1.1 handler shell. Version `v0.5.0`.

It gives small services the ergonomics of route tables, handlers, middleware, JSON helpers, shared state and graceful shutdown while keeping the framework surface small and bounded. Parsing, deadlines, body limits, framing and drain stay in `pkg/http`.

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

- `src/app/`, `src/request/`, `src/effectful/`, `src/streaming/` and `src/workers/` - library modules, with sibling tests beside them.
- `src/tests/app/` and `src/tests/socket/` - cross-cutting, property and socket test suites.
- `examples/<name>/` - runnable examples and their tests.
- `bench/fixtures/` - Blood microbenchmarks and server fixtures; `bench/loadgen/` - Go load generator; `bench/*.py` and `bench/*.sh` - runners and report tools.
- `scripts/` - check, hardening, system, audit, benchmark and release gates; `tests/system/run.py` - real-binary system suite; `bench/longrun.py` - pinned-host idle/soak/overload checks.
- `docs/public-api.md`, `CHANGELOG.md`, `LICENSE` - repository-facing docs.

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

## Performance snapshot

Measured on the release host (16 vCPU, shared by server and load generator, 2 s cells, 500 ms warmup):

- Closed-loop keep-alive plain text at concurrency 16: 89,713 req/s, p50 0.143 ms.
- Raw `pkg/http` Handler baseline: 108,384 req/s; `pkg/http` App serving 105,646 req/s. Dracula reaches about 82.8% of raw Handler goodput and about 84.9% of `pkg/http` App serving in this run.
- Open-loop offered rates of 20k, 40k, 60k and 75k req/s all delivered with zero errors and zero overload drops.
- In-memory plain dispatch: 1,434 ns median. Router match: 6.15 ns static, 23.72 ns parameter, 60.10 ns wildcard, 12.97 ns miss.
- Benchmark fixture binaries are 763 to 970 KiB; the streaming example is 1.51 MiB and the workers example 1.31 MiB.
- Pinned 1-core server (loadgen on a separate core): 1,000 idle keep-alive connections held at RSS 2,888 KiB with fds returning 6 -> 1,006 -> 6; 10-minute soak at 70% of measured peak delivered 13,816,016 of 13,829,663 iterations (99.90%, RSS 2,472-2,488 KiB, fds 6-70, 13,647 client-side scheduler overload drops); 120% offered load recovered to 101.0% of baseline closed-loop goodput with the server alive.

The 90% raw-goodput and 2 us p50-delta targets were missed; see the release notes and full benchmark report in the project docs for the breakdown and open follow-ups.

## Known limits

- Handlers are pure function pointers and cannot call Blood services directly. Prepare data in `main` or state, or use `pkg/http` layers for effectful work.
- v0.5 serves cleartext HTTP/1.1 with one reactor thread per process or shard. TLS, HTTP/2, static files and persistent WebSocket sessions remain out of scope.
- Worker routes need the `Exchange` path; pure `App<S>` has no worker offload. pkg/http exposes no response timeout or running-handler cancellation yet.
- Pure `App<S>` shards have per-shard state and no drain/reload handle; multi-core effectful/streaming serving uses separate processes with `reuseport: true` (POSIX only).
- One global `max_body` applies on the raw handler path; per-route body limits are not available.
- Runtime traps exit with status 101 and skip drain; run servers under a supervisor (see `examples/supervisor`).
- `Next.run` is one-shot by convention; calling it twice runs the rest of the chain twice.
- `App` is linear. In tests, place `defer App.close(move app)` right after `App.new` so early `?` returns release state.
- Route groups, cookies, custom 404/405 handlers and configuration reload are post-v0.1 work.

## Documentation

- [docs/public-api.md](docs/public-api.md) - routes, handlers, middleware, request/response helpers, config, testing and escape hatches.
- [CHANGELOG.md](CHANGELOG.md) - `v0.1.0` release notes, verification and measured results.
- [AGENTS.md](AGENTS.md) - repository layout, tooling and workflow notes for agents.

## License

MIT. See [LICENSE](LICENSE).
