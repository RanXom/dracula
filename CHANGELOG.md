# Dracula release notes

## v0.5.0 - 2027-01-02

### What changed

- Added `src/workers/workers.blood`: `WorkerConfig` (workers=0 auto, max_in_flight=64, retry_after_secs=Some(1), max_response_bytes=0 -> pkg/http 16 MiB), `WorkerConfig.default`/`to_http`, `open_worker_pool` mapping `WorkerLimitExceeded` to `BuildError.WorkerLimitExceeded`, plus `serve_workers`/`serve_workers_on` over `pkg/http` `Exchange`/`WorkerPool` with queue-cap `503 Service Unavailable` + optional `Retry-After`, `BodyPlan.Worker` routes, response byte caps, shared-state rules (`WorkerHandler` is `shareable`; shared mutable state uses explicit synchronized services; Exchange hooks stay on the reactor) and pool lifecycle/drain.
- Added `examples/workers`: blocking `/api/work` worker beside inline `/api/inline`, shared `WorkStats` service, `503` + `Retry-After: 3`, body cap 1024, response cap 4096, queue/overload/drain system coverage and tests.
- Added `Config.shards: u64 = 1` and `Config.validate` (`shards == 0` fails `BuildError.InvalidConfig`) on all serve entry points.
- Added `src/workers/shards.blood`: `serve_shards`, `serve_shards_until` and `serve_shards_on` over `pkg/http` `listen_shards`/`Reactor` with per-shard `App<S>` construction, route prevalidation before binding, SO_REUSEPORT listeners, shared stop flag, SIGINT/SIGTERM watcher polling and pre-task signal-mask inheritance; no drain/reload/readiness handle for pure shards and no generic sharded Exchange helper.
- Added `examples/shards`: four independent per-shard `App<ShardState>` apps behind one port plus system scenario and example test.
- Added `examples/supervisor`: `example.supervisor` process supervisor + `example.supervisor_server` SO_REUSEPORT worker server with pid-probe readiness (before bind/rolling), crash restart backoff 100 ms doubling to 5 s, SIGHUP rolling restart (start replacement, confirm pid, SIGTERM old), retire-set reap and SIGTERM cleanup; backoff unit test and system scenario (continuous probes during SIGKILL/SIGHUP, stable fds, all pids reaped, exit 0).
- Fixed streaming/worker signal watchers to include SIGHUP alongside SIGINT/SIGTERM so pkg/http `BoundServer` reload triggers instead of default SIGHUP termination; system streaming scenario verifies serving after SIGHUP.
- Added `bench/longrun.py`: pinned-host idle keep-alive, 10-minute soak with per-second RSS/fd sampling, and 120% offered-load recovery checks writing raw JSON.
- Added `.Env` capability to `package.blood` for supervisor/server argument reads; bumped version to `0.5.0`; updated README, `docs/public-api.md`, `AGENTS.md`.

### Verification

- `blood check .`, `blood test .` (**258 tests**, 10 new: config validation, worker pool lifecycle, 3 shard tests, shard example, supervisor backoff plus existing), `blood lint .` 0 findings, `scripts/audit.sh` clean.
- `scripts/release_check.sh` green: 32-seed hardening, tape fuzz seeds, Go loadgen tests, Python tooling tests, full system suite (workers inline `0.6 ms` + drain reply, shards 4 ids, supervisor fds=4/pids=5, streaming SIGHUP + drain, short soak 19,964 requests RSS 2,476->2,480 KiB), 15 microbenchmarks, smoke 70,497 requests/1 s zero errors RSS 2,344 KiB.
- Shared-host c=16 comparison: Dracula 89,713 goodput/s vs raw Handler 108,384 (82.8%) and pkg/http App 105,646; p50 0.143 ms vs raw 0.115 ms; p99 0.361 ms vs 0.249 ms. Open-loop 20k/40k/60k/75k offered all zero errors/overload drops. Microbench plain dispatch 1,434 ns; router static 6.15 ns, param 23.72 ns, wildcard 60.10 ns, miss 12.97 ns.
- Pinned host (server core 0, client core 2): 1,000 idle keep-alive RSS 2,888 KiB (baseline 2,464), fds 6->1,006->6 after close, flat over 15 s. 600 s soak at 70% of 32,928 pinned c16 peak (23,049 offered req/s): 13,816,016/13,829,663 delivered (99.90%), RSS 2,472-2,488 KiB, fds 6-70, server alive/exit 0; 13,647 (0.099%) client-side loadgen scheduler overload drops (strict zero-drop wording partial). 120% overload offered 44,512: delivered 32,375 goodput/s with 121,253 client overload drops, p99 13.327 ms; recovery 37,468 goodput/s (101.0% of 37,094 baseline), server alive/exit 0.
- Binary sizes: benchmark fixtures 780,640-993,632 bytes (763-970 KiB); examples 633,184-1,587,552 bytes; streaming example 1.51 MiB (about 14 KiB over 1.5 MiB target in this build).

### Known gaps recorded honestly

- pkg/http exposes no per-response worker timeout or cancellation of a running `WorkerHandler.handle`; pool close cancels queued jobs and waits for started handlers. Dracula deliberately ships no fake timeout/cancellation.
- Pure `App<S>` shards have no graceful drain, reload or readiness handle and cannot use `SseHub`/`WorkerLane`/`Ticker`/`PipeLane`; effectful/streaming multi-core serving uses separate processes. Blood services are monomorphic, so no generic sharded Exchange/http.App helper.
- Supervisor process model depends on POSIX `SO_REUSEPORT`; Windows is unsupported. Listener descriptors are `SOCK_CLOEXEC`, so children bind the same port themselves.
- Host `ulimit -n` is 4096; 10,000-connection checks are not runnable here. 30-minute soak and repeated pinned-core runs remain for v0.9. The 90% raw-goodput and 2 us p50-delta targets remain missed.
- Soak strict zero-error target partial due to 0.099% loadgen scheduler overload drops; all delivered server responses were 200 and RSS/fds stayed flat.

## v0.4.0 - 2026-12-31

### What changed

- Added streaming bridge helpers over `pkg/http` `http.Exchange`: `serve_streaming`, `serve_streaming_on` and `call_streaming` with Dracula `Config` mapping, SIGINT/SIGTERM drain, route-conflict mapping to `BuildError`, and loopback/reuseport bind.
- Added `sse_config` defaults (256 KiB queue, 15 s heartbeat, 30 s write timeout) and `sse_retry` formatting helper; documented live `Outcome.Sse` + `SseHub` fan-out, bounded queues, overflow close, and cleanup.
- Added `websocket_accept(req) -> Option<ResponseHead>` for RFC 6455 handshake validation and 101 head construction, using `Outcome.Upgrade` + `on_upgrade` handoff with pkg/http `DetachedConn`/`Duplex`/frame codec.
- Added `examples/streaming`: `/api` group, auth wrapper layer, chunked Pull `/chunks`, live SSE `/events` + `/notify`/`/notify-big`, subscriber cleanup, and WebSocket handshake/echo `/ws`.
- Added real-binary streaming system scenario: auth 401, chunked body, SSE event/id delivery + disconnect cleanup, slow-client queue overflow (`Request` queue 4 KiB vs 16 KiB frame; RSS 3,008 KiB), WebSocket 101/echo/unauthorized rejection, and SIGTERM drain with an open SSE stream.
- Added 7 tests (6 streaming helper tests + 1 streaming example in-memory test).

### Known gaps recorded honestly

- Live streaming request bodies remain blocked on pkg/http wiring `BodyPlan.Pipe`/live `BodyIO` above raw `Conn`; global `Config.max_body`/chunked caps still apply.
- `sse_retry` formatting exists, but pkg/http `SseFrame`/`SseWriter` expose no retry field; Exchange `Outcome.Sse` cannot emit `retry:` automatically yet.
- WebSocket delivery is handshake + detached frame handoff (example echoes one early frame); persistent session loop, fragmentation, client masking enforcement, ping/pong, close handshake and WS idle limits remain user code in v0.4.
- TLS upgrades return 501 in pkg/http Exchange; cleartext HTTP/1.1 only.

### Verification

- `blood check .`, `blood test .` (248 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go/Python tests, full system suite including streaming scenario, microbenchmarks, load smoke.

## v0.3.0 - 2026-12-28

### What changed

- Added route groups: `App.group(prefix, |mut g| ...)` with prefix joining, `Group` route helpers, group middleware, group `route_use`, group custom handlers and group named routes.
- Added route-scoped middleware via `App.use_route(method, full_pattern, mw)` and `Group.route_use(method, relative_pattern, mw)`, with bounds of 16 global + 8 group + 8 route (32-slot `Next` table).
- Added app- and group-level custom `not_found`, `method_not_allowed` and `error` handlers; defaults stay unchanged when unset, custom 405 keeps `Allow` and exposes `Ctx.allow()`, error handler runs once on final 500 after middleware.
- Added named routes (`route_named`/`get_named`/etc.) and reverse lookup `App.url(name, params)` with strict capture counts and percent-encoding; duplicate names fail with `BuildError.DuplicateRouteName`.
- Enriched route-conflict diagnostics with group prefix, method, full pattern and conflicting route pattern.
- Refactored `examples/notes/notes.blood` onto a `/notes` group with named routes and `examples/auth/auth.blood` onto a `/secret` group with group-scoped bearer middleware.
- Updated system auth scenario for group-scoped middleware and notes tests for named reverse lookup.

### Verification

- `blood check .`, `blood test .` (241 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go/Python tooling tests, full system suite including notes/auth/notes_effect, microbenchmarks and load smoke.

## v0.2.0 - 2026-12-25

### What changed

- Added `dracula.serve_effectful`, `dracula.serve_effectful_on` and `dracula.call_effectful` over `pkg/http` `http.App` services, preserving Dracula `Config`, SIGINT/SIGTERM drain, `BuildError` route-conflict mapping and `TestResponse`.
- Added the `examples/notes_effect` file-backed notes API using `@derive(http.Api)`, a `NoteStore` service layer with `needs { std.sys.Fs }`, a mock-store test, a MemFs persistence test and a wrapping auth `http.App` layer.
- Added route-conflict, malformed-target, real-socket cancellation and system scenarios for the effectful path.
- Reorganized the repository: `src/app/`, `src/request/`, `src/effectful/`, `src/tests/{app,socket}/`, `examples/<name>/`, `bench/fixtures/`.
- Kept the pure `App<S>` API and dispatch path unchanged.

### Verification

- `blood check .`, `blood test .` (221 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go loadgen tests, Python tooling tests, full system suite including `notes_effect` over real sockets, microbenchmarks and load smoke.
- `notes_effect` system scenario: empty list, create 201, fetch 200, missing 404, blank 400, bad JSON 422, method 405 with Allow, graceful SIGTERM exit 0.

## v0.1.0 - 2026-12-21

Tag: `v0.1.0` on `main`.
Repository: `git@git.shizain.me:dracula.git`.
Commit count: **190** (4 bootstrap + 12 core + 21 server + 35 ergonomics + 36 hardening + 42 benchmarks + 31 polish + 1 open-loop fix + 7 merges + 1 repository docs commit).

### What ships

Dracula is a small web framework for Blood built over `pkg/http`'s low-level HTTP/1.1 handler shell, router, request wrapper, response writer, deadlines and graceful drain.

Included:

- `dracula.App<S>` with `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `route`, `use`, `finish`, `call`, `close`.
- `dracula.Ctx<S>` request readers: `param`, `param_u64`, `query`, `query_u64`, `header`, `bearer`, `body_bytes`, `body_text`, `body_json`, `method`, `pattern`, `path`, `now_ms` and shared `state`.
- Response writers: `text`, `html`, `json`, `bytes`, `empty`, `no_content`, `redirect`, `redirect_permanent`, `set_header`, `add_header`, `wrap`.
- Onion middleware `fn(mut Ctx<S>, move Next<S>)`, fixed cap of 16, 404/405 wrapped by middleware.
- Shared state through `Shared<Mutex<S>>`; `Ctx.wrap(try helper(mut c))` error-to-status mapping with `ToStatus`.
- Pooled request buffers: 64 buffers max, 8 KiB pooled capacity cap, larger uploads freed.
- `serve`, `serve_with`, `serve_on` with signal drain, scoped cancellation, loopback default bind, reuseport option, configurable limits.
- Examples: hello, notes JSON CRUD, bearer auth, single-connection capped server; all covered by in-memory and system tests.
- `pkg/http` remains the documented path for effectful handlers, typed `@derive(http.Api)`, streaming, SSE, WebSockets, HTTP/2, TLS, worker offload and OpenAPI.

### Verification

Full gate at release (`scripts/release_check.sh` on `main`):

- `blood check .` passed.
- `blood lint .` clean under the documented allow list (`unwired_export`, `silent_catch`).
- `scripts/audit.sh` clean.
- `blood test .` 213 selected tests passed.
- Seeded hardening pass with 32 seeds passed.
- Tape fuzz target passed 11k+ generated cases in the check; separate fuzz runs executed 36k+ cases for loadgen parsing without failures.
- System suite passed: hello, notes CRUD, auth, raw wire limits, 5 s drain deadline, 640-request concurrency smoke, Expect/HEAD, startup failure and restart, connection cap, body limits, SIGINT, short soak (20,962 requests, RSS 2,324 KiB to 2,328 KiB).
- Go loadgen tests and fuzz seed corpus passed.
- Python tooling tests passed.
- Microbenchmark and smoke benchmark runs passed.

### Measured results (this host)

- Closed-loop c=16, 2 s, keep-alive, plaintext: Dracula 91,044 req/s, raw `pkg/http` Handler 108,082 req/s, `pkg/http` App serving 106,370 req/s. Dracula reached about 84% of raw Handler and about 86% of App serving.
- p50 at c=16: Dracula 0.142 ms, raw 0.115 ms, App 0.142 ms.
- Open-loop offered rates 20k, 40k, 60k, 75k req/s all achieved with zero errors and zero overload drops (75k achieved 74,989 goodput/s, p99 0.301 ms).
- Router match: 6.2 ns static, 23.8 ns param, 60.5 ns wildcard, 13.7 ns miss, 9.4 ns last of 20 static routes.
- Full in-memory plain dispatch: 1.42 us median. Steady-state dispatch performs zero heap allocations across 32 repeated calls once buffers are pooled.
- Release fixture binary sizes: 763 KiB (raw baseline) to 971 KiB (App baseline); hello example 899 KiB.
- Short soak: 19,361 to 20,962 keep-alive requests in 3 s, RSS flat within 4 KiB.

Targets missed or partial:

- 90% of raw Handler goodput missed (about 84% to 85% measured across runs).
- 2 us p50 overhead target missed under load because loopback scheduling and client work add roughly 27 us to p50; in-process dispatch total is 1.42 us.
- 1,000 idle connection RSS, 10-minute soak, and 120% overload host run were not executed as specified. The unit/system evidence covers smaller equivalents.

### Known limits

- Handlers are pure fn pointers and cannot call host services directly. Effectful work uses setup in `main`, state, or `pkg/http` layers.
- v0.1 serves cleartext HTTP/1.1 from one reactor thread per process. TLS and HTTP/2 stay outside.
- Per-route body limits are unavailable on the raw `Handler` path; one global `max_body` applies.
- Runtime traps exit status 101 and skip drain. Run the server under a supervisor.
- `Next.run` is one-shot by convention; calling it twice runs the tail twice.
- `App` is linear; use `defer App.close(move app)` in tests before calls that can fail, or pass it to `serve`.
- Custom 404/405 handlers, route groups, cookies, static files, SSE and reload wait for later releases.

### Migration and escape hatches

- Use `c.res = http.Response...` when adding the `http` dependency directly.
- Move to `@derive(http.Api)` when you need typed clients, OpenAPI, service-backed handlers, or streaming.
- Use `pkg/http`'s `BoundServer`, `Exchange`, `WorkerPool`, `SseHub`, or `H2Socket` for advanced lifecycle and protocol needs.

### Follow-ups

The next high-value items are an effectful handler bridge, worker/multi-process serving, custom error handlers and groups, then the unexecuted long-run measurements (1,000 idle connections, 10-minute soak, 120% overload) on a pinned 1 to 2 vCPU host.
