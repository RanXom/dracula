---
title: Examples
description: Runnable Dracula examples, what each demonstrates and how the system suite covers them.
---

Build any example with `blood build <entry> --release -o /tmp/<name>` and run it from a directory containing any files it expects (for example `public/` for `static` or `ops.conf` for `ops`). `python3 tests/system/run.py` builds every tracked example and runs its real-binary scenario; `blood test .` runs all in-memory and socket tests. See [Testing](/guides/testing/) for the helper APIs.

| Example | Entry | What it demonstrates | Tests / system scenario |
|---|---|---|---|
| `examples/hello/hello.blood` | `example.hello.main` | Minimal pure `App<State>` with shared state, route params and graceful shutdown | Unit tests in `hello_tests.blood`; base binary for wire limits, drain, concurrency, Expect/HEAD, startup/restart, SIGINT and short soak scenarios |
| `examples/notes/notes.blood` | `example.notes.main` | Pure JSON CRUD in one `/notes` group with named routes, grouped/custom errors, body limits and OpenAPI annotations | `notes_tests.blood` including OpenAPI-vs-hand-written table; `scenario_notes` and body-limit checks |
| `examples/notes_effect/notes_effect.blood` | `example.notes_effect.main` | Effectful `@derive(http.Api)` service with `NoteStore` layer, `http.Status` mapping, file-backed store, auth wrapper layer, generated client/contract typing | `notes_effect_tests.blood` (mock store, MemFs, typed client over `Call.Loopback`, contract test); `scenario_notes_effect` |
| `examples/auth/auth.blood` | `example.auth.main` | Group-scoped bearer-token `App.use` middleware and `Allow` behavior | `auth_tests.blood`; `scenario_auth` |
| `examples/streaming/streaming.blood` | `example.streaming.main` | `http.Exchange` bridge with `/api` group, auth layer, chunked Pull, live SSE fan-out/overflow, WebSocket handshake/echo | `streaming_tests.blood`; `scenario_streaming` (SSE, slow client RSS, WS 101/echo, SIGHUP, drain) |
| `examples/workers/workers.blood` | `example.workers.main` | Worker lane helpers: blocking `/api/work` worker, inline reactor route, queue shedding `503` + `Retry-After`, body cap, `serve_workers_observed` + `/api/metrics` | `workers_tests.blood`; `scenario_workers` (inline latency during block, queue depth, overload drops, drain) |
| `examples/shards/shards.blood` | `example.shards.main` | Four per-shard `App<ShardState>` instances behind one `SO_REUSEPORT` port | `shards_tests.blood`; `scenario_shards` |
| `examples/ops/ops.blood` | `example.ops.main` | Operations server: file-backed readiness, structured access logs, request IDs, forwarded trust reload, `/healthz`/`/readyz`/`/metrics`, cooperative timeout | `ops_tests.blood`; `scenario_ops` (health transitions, reload keep-alive, bad config, load metrics, drain/restart, redaction, timeout 504) |
| `examples/static/static.blood` | `example.static.main` | Static file serving over `StaticFiles` with `public/` root, index/HEAD/range/304/412/405, cache headers and traversal/symlink refusal | `static_tests.blood`; `scenario_static` |
| `examples/uploads/uploads.blood` | `example.uploads.main` | Multipart parsing under `MultipartLimits`, `TempUpload` spool/cleanup, malformed 400 and oversized 413 responses | `uploads_tests.blood`; `scenario_uploads` (temp directory empty after success and errors) |
| `examples/supervisor/` (`supervisor.blood`, `server.blood`) | `example.supervisor.main`, `example.supervisor_server.main` | Process supervisor with pid-probe readiness, crash restart backoff, SIGHUP rolling replacement, SIGTERM cleanup and `SO_REUSEPORT` workers | `supervisor_tests.blood`; `scenario_supervisor` (crash/rolling probes, fd stability, child reap) |
| `examples/capped/capped.blood` | `example.capped.main` | One-connection cap for overload/connection-limit behavior | `scenario_connection_cap` |

## Which example should I read?

- New to Dracula: `hello` → `notes` → `auth` → `ops`.
- Service-backed handlers and typed clients/contracts: `notes` then `notes_effect` (and `docs/migration.md`).
- Streaming/SSE/WebSocket: `streaming`.
- Blocking work and multi-core: `workers`, `shards`, `supervisor`.
- Static assets and uploads: `static`, `uploads`.
- Production observability: `ops`, then `docs/public-api.md` operations section.

## Running checks

```sh
source /tmp/opencode/bloodenv.sh   # if the toolchain is not already on PATH
blood check .
blood test .
blood lint .
./scripts/audit.sh
./scripts/system.sh
./scripts/release_check.sh
```

The system harness builds release binaries into a temporary directory and runs each scenario on `127.0.0.1:8080`; `scenario_supervisor` and `scenario_connection_cap` cover process and socket limits, while short soak checks memory stability. See `docs/testing.md` for the in-memory helpers used by the unit suites.
