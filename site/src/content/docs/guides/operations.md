---
title: Operations & observability
description: Health checks, metrics, structured access logs, request IDs, forwarded trust, cooperative timeouts and reloadable settings.
---

`dracula.serve_ops` serves a pure `App<S>` with production operations hooks
while keeping pure handlers free of IO services. It reserves `/healthz`,
`/readyz` and `/metrics`, evaluates pluggable health checks outside dispatch,
assigns/echoes request IDs, resolves explicitly trusted forwarded headers,
records bounded metrics and structured access logs, and optionally reloads a
small policy file on `SIGHUP`.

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

- `dracula.serve_ops(move app, cfg = Config.default(), ops_cfg = OpsConfig.default())`
  validates `Config`/`OpsConfig`, reads `settings_path` when set (invalid files
  fail startup before binding), finishes the app, binds with `Config` limits,
  watches `SIGINT`/`SIGTERM` for drain and `SIGHUP` for settings reload. It opens
  a `pkg/http` `Reactor` with a non-blocking listener and keeps the same
  listener across reload; in-flight requests finish while draining.
- `dracula.serve_ops_on(listener, move app, cfg, ops_cfg)` serves a caller-owned
  listener until scope cancellation. It has no signal drain or reload and leaves
  closing `listener` to the caller (useful for tests/embedding).

## Reserved endpoints

Reserved paths are handled before app dispatch and excluded from request metrics
and access logs. They accept `GET`/`HEAD`; other methods get `405` with
`Allow: GET, HEAD`. Every reserved response has `Cache-Control: no-store` and a
generic body:

| Path | Responses |
|---|---|
| `/healthz` | `200 ok` or `503 unhealthy` |
| `/readyz` | `200 ok`, `503 not ready`, or `503 not ready (draining)` |
| `/metrics` | `200` with Prometheus-style text exposition |

- `OpsConfig { health_interval_ms: u64 = 250, settings_path: Option<str> = None }`.
  `health_interval_ms` must be `10..60000`; `settings_path` is at most 1024
  bytes, non-empty and without control bytes. These fields are startup-only.
- `HealthCheck` is a provided service:
  `check(HealthKind.Live|Ready) -> HealthStatus.Healthy|Unhealthy`. Checks run
  at startup and every `health_interval_ms` outside request handling, caching
  only the flags so probe latency stays off backing services. Keep custom checks
  fast and bounded; they run on the reactor task between turns.
- While draining, `/readyz` returns `503` while `/healthz` keeps reflecting the
  live check.

## Reloadable settings

`OpsRuntime` is the reloadable policy:

```blood
dracula.OpsRuntime {
    access_log: true,
    request_id: true,
    metrics: true,
    trusted_forwarded_hops: 0,
}
```

`parse_ops_settings(text)` and `load_ops_settings(path)` read a bounded
`key=value` file:

- At most `MAX_OPS_SETTINGS_BYTES` (4096) bytes and `MAX_OPS_SETTINGS_LINES`
  (32) lines; `#` comments and blank lines are ignored.
- Only the four keys above are accepted; duplicates and unknown keys fail, and
  booleans must be `true`/`false`; `trusted_forwarded_hops` is decimal `0..8`.
- On `SIGHUP`, only `OpsRuntime` reloads. An invalid reload increments
  `dracula_config_reload_failures_total`, logs a warning and keeps the previous
  policy. Listener, limits, health interval and settings path require restart.
- Invalid startup settings fail `BuildError.InvalidConfig` before binding.

## Request IDs and forwarded trust

- When `request_id` is enabled, `serve_ops` echoes a valid inbound
  `X-Request-Id` (1..128 visible ASCII bytes `0x21..0x7e`) or generates `rq-N`
  (monotonic per server). It adds the response header and exposes the value
  through `Ctx.request_id()`. When disabled, the header is not echoed and
  `Ctx.request_id()` is `""`.
- Forwarded trust uses explicit hop count `trusted_forwarded_hops` (`0..8`):
  `0` ignores all forwarded headers; `1..8` parses `Forwarded` (RFC 7239-style
  `for`/`proto`/`host`; duplicate lines fold comma-separated) and
  `X-Forwarded-For`/`-Proto`/`-Host`. Multi-hop lists pick the configured entry
  from the right. Combined header text is capped at 2048 bytes and 16 elements;
  malformed quotes/tokens/non-IP `for` values/ports and invalid protocols are
  rejected; `proto` accepts only `http`/`https`.
- Results populate `Ctx.client_ip()`, `Ctx.forwarded_proto()` and
  `Ctx.forwarded_host()`.
- This is **explicit proxy-chain trust**, not peer-IP verification: pkg/http
  exposes no peer address or TLS scheme. Restrict network access to your proxy
  yourself.

## Structured access logs

Every handled app request queues one `std.Log` event at `.Info`:

- `target = "dracula.access"`, message `"request"`.
- Fields: `method`, `path` (raw path capped to 200 bytes, UTF-8 lossy), `status`,
  `bytes` (wire response bytes), `duration_ms`, `request_id`, `client_ip`
  (`""` without trusted forwarding).
- Bodies, query strings and headers such as `Authorization` are never emitted.
- At most `ACCESS_QUEUE_CAP` (64) events are held per reactor turn and flushed
  after dispatch; overflow increments `dracula_log_records_dropped_total`
  instead of growing memory. Reserved paths are not logged.

`examples/ops` provides a console access-log layer; system tests verify no
request body, query string or token leaks into output.

## Metrics

`MetricsState`, `MetricsSnapshot` and `Metrics` cover request counts, status
classes, latency buckets, in-flight gauge, worker queue depth/overload drops,
optional connection count, log drops and config reloads.

- **`MetricsState` (single-threaded accumulator):** `MetricsState.new()`,
  `record_response(status, duration_ns)`, `set_in_flight(n)`,
  `record_worker_overload_drop()`, `set_worker_queue_depth(depth)`,
  `set_connections(count)`, `record_log_drop(n)`,
  `record_reload_success()`/`record_reload_failure()`, `snapshot() -> MetricsSnapshot`,
  `exposition() -> str`.
- **`MetricsSnapshot` fields:** `requests`, `status_1xx`..`status_5xx`,
  `latency_buckets: [u64; 13]` (cumulative bounds 1, 5, 10, 25, 50, 100, 250,
  500, 1000, 2500, 5000, 10000 ms and `+Inf`), `in_flight`, `worker_queue_depth`,
  `worker_overload_drops`, `connections: Option<u64>`, `log_drops`,
  `config_reloads`, `config_reload_failures`.
- **Exposition names:** `dracula_requests_total`,
  `dracula_responses_total{class="1xx".."5xx"}`,
  `dracula_request_duration_ms_bucket{le="..."}`,
  `dracula_requests_in_flight`, `dracula_worker_queue_depth`,
  `dracula_worker_overload_drops_total`, `dracula_connections` (only when set),
  `dracula_log_records_dropped_total`, `dracula_config_reloads_total`,
  `dracula_config_reload_failures_total`.
- **`Metrics` service:** shareable with `Metrics.Memory` (guards one
  `MetricsData` behind a mutex) and `Metrics.Null` (zero-cost sink). It exposes
  the same record/set/snapshot/exposition methods as `MetricsState`.
- In single-threaded pure `serve_ops`, the in-flight gauge is 1 around app
  dispatch and 0 before returning, so `/metrics` on the same reactor normally
  reports 0. Call `set_in_flight` from adapters/sinks to publish a meaningful
  gauge.
- `connections` stays `None` in shipped adapters unless a caller supplies
  `Metrics.set_connections` (`pkg/http` exposes no public active-connection
  count).
- Requests refused during parsing, body caps or acceptance before reaching the
  handler/Exchange hook are not counted.

## Cooperative route timeouts

`App.route_timeout(method, pattern, timeout_ms) -> bool` sets the budget on an
existing route (full pattern including group prefix; returns `false` when no
route matches; `0` disables). At dispatch:

- The budget starts when `respond` starts.
- `Ctx.timeout_ms()`, `Ctx.deadline_ms()` (`Option<u64>`) and
  `Ctx.timed_out()` expose the budget/deadline.
- After the handler/chain returns, if a positive budget elapsed, dispatch
  replaces the response with `504 Gateway Timeout` (`Gateway Timeout\n`). A
  custom `500` error handler runs first only when status remained 500 within
  budget. Sub-millisecond and overflowing budgets saturate safely.
- Timeouts are **cooperative only**: pkg/http cannot cancel or preempt a
  synchronous handler. Handlers should check `Ctx.timed_out()` and return early.
  Route timeouts never apply to reserved paths.

## Exchange and worker observation layers

- `ObservedExchange: http.Exchange needs { http.Exchange, Metrics, std.Log }`
  wraps `on_send` to record status/latency metrics and a reduced access event
  (`request_id` = pkg/http session sequence, `route_id`, `conn_id`, `status`,
  `duration_ms`; no method/path/bytes).
- `MeteredWorkerLane: http.WorkerLane needs { http.WorkerLane, Metrics }`
  forwards lane operations, updates `worker_queue_depth` from `in_flight` and
  counts `try_submit` overload rejections.
- `serve_workers_observed(cfg = Config.default(), worker = WorkerConfig.default())`
  wraps `serve_workers` with both layers and requires `Metrics` and `std.Log`
  plus the usual worker/streaming services.
- Parser/body/accept refusals that never reach Exchange hooks are not observed.

See [API reference](/reference/api/) for exact signatures and `examples/ops` for
a runnable server.
