---
title: Workers & shards
description: Offload blocking work with bounded worker lanes, shard pure apps over SO_REUSEPORT and supervise processes.
---

Flow: pure `App<S>` dispatch stays single-threaded per reactor. For blocking
handlers, use a worker lane on the `http.Exchange` path. For multi-core pure
apps, run in-process `SO_REUSEPORT` shards or a process supervisor.

## Bounded worker lane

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

- `WorkerConfig`: `workers: u64 = 0` (0 lets pkg/http choose
  `min(max_in_flight, 4)` bounded by `WorkerPool.max_workers()`),
  `max_in_flight: u64 = 64` (admission cap; `0` sheds every worker request),
  `retry_after_secs: Option<u64> = Some(1)` (added to queue-full `503 Service
  Unavailable`; `None` omits it), `max_response_bytes: u64 = 0` (0 uses
  pkg/http's 16 MiB default). `WorkerConfig.default()` and `.to_http()` expose
  the mapped values.
- `dracula.open_worker_pool(worker = WorkerConfig.default())` creates a pool
  and maps `http.WorkerLimitExceeded` to `BuildError.WorkerLimitExceeded
  { requested, limit }`. Callers own the pool lifecycle.
- `dracula.serve_workers(cfg, worker)` provides `http.Exchange`,
  `http.WorkerHandler`, `http.Ticker`, `http.SseHub`, `http.PipeLane`,
  `std.tasks.Tasks` (use `PoolTasks`) plus host services. It validates config,
  opens signals before worker tasks, owns pool startup/close/join and serves
  through `serve_streaming`.
- `dracula.serve_workers_on(listener, cfg, worker)` does the same on a
  caller-owned listener until scope cancellation or drain.
- Routes declare `http.BodyPlan.Worker { max_bytes: ... }` in the Exchange
  `routes` table. Queue-full responses are `503` with optional `Retry-After`;
  oversized responses fail according to `max_response_bytes`.

### State rules

`http.WorkerHandler` is `shareable` and runs concurrently on worker tasks.
Shared mutable state must be an explicit synchronized service (`std.sync.Mutex`,
`Atomic`, `Shared`) provided into the handler, as `WorkStatsMem` does in
`examples/workers`. Request bodies/locals are per-job.

Reactor-side hooks (`check_head`, `handle`, `on_send`, `pull`, `on_close`,
router/stateful layer fields) run on the single reactor thread and must not
capture or mutate reactor-owned state from a worker handler.
`WorkerLane.in_flight()` exposes the admitted count on the reactor side.

### Limits

- pkg/http has **no per-response worker timeout or cancellation** of a running
  `WorkerHandler.handle`. Dracula exposes no fake timeout; implement cooperative
  timeouts inside handlers until upstream supports cancellation.
- Pool close/drain cancels queued jobs and waits for started handlers.
- Worker pools are single reactor-owned (`WorkerPool.claim_reactor`); one pool
  cannot be shared by multiple shard reactors.

## In-process shards for pure apps

```blood
priv fn make_app(sid: u64) -> dracula.App<ShardState> {
    let app = dracula.App.new(ShardState { sid, hits: 0 })
    app.get("/", home)
    app
}

dracula.serve_shards(dracula.Config { shards: 4 }, make_app)?
```

- `dracula.serve_shards(cfg, make_app: fn(u64) -> App<S>)` binds `cfg.shards`
  `SO_REUSEPORT` listeners (or one plain listener for `shards == 1`), calls
  `make_app(shard_id)` and `App.finish()` per shard task, and runs one
  pkg/http reactor per shard. `shards == 0` fails `BuildError.InvalidConfig`
  before binding; route conflicts fail via a prevalidation pass.
- Each shard owns a separate `App<S>` and state, so state is per-shard and
  construction should be deterministic. Pure app shards cannot share `App<S>`
  state.
- `dracula.serve_shards_until(cfg, stop: std.sync.Atomic<bool>, make_app,
  idle_poll_ms = 25)` stops when `stop` is set, the scope is cancelled, or a
  shard fails; shards poll every `idle_poll_ms`.
- `dracula.serve_shards_on(listeners: http.ListenerShards, stop, make_app, cfg,
  idle_poll_ms = 25)` serves caller-owned sharded listeners; caller closes them
  (useful for tests and ephemeral port discovery via `listeners.port`).
- `serve_shards` opens signals before shard tasks and maps `SIGINT`/`SIGTERM`
  to the stop flag. `SIGHUP` is not a reload hook for pure shards.
- Pure shards have **no graceful drain or reload handle**: stopping closes
  accepted sockets immediately. They also cannot use `SseHub`, `WorkerLane`,
  `Ticker` or `PipeLane`; for multi-core effectful/streaming servers use
  multiple processes on one port with `reuseport: true` under a supervisor.

`examples/shards` demonstrates four independent shard apps behind one port.

## Supervisor process model

`examples/supervisor` contains two entries:

- `example.supervisor_server.main` — a pure app binding
  `Config { port, reuseport: true, drain_ms: 1000 }` and returning its pid.
- `example.supervisor.main` — the supervisor.

```sh
blood build example.supervisor_server.main --release -o worker
blood build example.supervisor.main --release -o supervisor
./supervisor ./worker 8080 2
```

- The supervisor opens signal watchers before spawning, starts 1–8 workers
  (default 2), and probes `GET /` on the shared port until each new child pid
  answers before treating it as ready — no ready-before-bind race. Children bind
  the shared port themselves with `reuseport: true`; listeners are not inherited
  across processes on Linux (`SOCK_CLOEXEC`).
- Crashed children are reaped and restarted with exponential backoff from
  100 ms to 5 s. `SIGHUP` performs a rolling restart: spawn a replacement, wait
  for the replacement pid to answer, then `SIGTERM` and reap the old child.
  `SIGINT`/`SIGTERM` sends `SIGTERM` to all children, waits up to 3 s, then
  aborts stragglers and exits 0.
- `SO_REUSEPORT` is POSIX-only (Windows fails with `ENOPROTOOPT`). The
  supervisor is a reference process pattern, not a Dracula library API.

## Long-run and overload checks

`bench/longrun.py` drives pinned-host checks with a release `bench.plain`
fixture and Go loadgen: 1,000 idle keep-alive connections for RSS/fd measurement,
a 10-minute below-capacity soak with per-second samples, and 120% offered-load
open-loop recovery. Server and client are pinned with `taskset` when available;
raw data lives in the repository benchmarks reports.
