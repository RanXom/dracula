---
title: Limits & compatibility
description: Bounded guarantees, known gaps and where to use pkg/http or a reverse proxy.
---

Dracula is intentionally small: it wraps `pkg/http` and keeps its own surface
bounded. This page records the guarantees and the gaps that belong to upstream.

## Verified surface

- **Version:** docs and signatures match tag `v0.8.0` (`package.blood` version
  `0.8.0`). Blood compiler verification uses `0.0.23` (`#304e45c1`).
- **HTTP:** cleartext HTTP/1.1; one reactor thread per process or shard.
- **Runtime dependencies:** one (`pkg/http`); no new runtime dependencies were
  added for OpenAPI, test helpers or docs.
- **Delivery gate:** `blood check .`, `blood test .` (321 tests at v0.8.0),
  `blood lint .` (0 findings), `scripts/audit.sh`, seeded hardening, fuzz targets,
  real-binary system suite, 15 microbenchmarks and smoke load run.

Measured release-host snapshot at v0.8.0 (shared 16-vCPU host, 2 s cells, 500 ms
warmup): 107,103 goodput req/s at c=16, 87.9% of `pkg/http` App and 83.6% of raw
`pkg/http` Handler; p50 0.120 ms vs raw 0.096 ms; open-loop 20k–75k req/s with
zero errors/overload drops. The roadmap targets at least 95% of App goodput and
at least 90% of raw Handler goodput in pinned repeated runs before v1.0. If a
target needs duplicating pkg/http internals, the measured ceiling is documented
rather than weakening correctness.

## Fixed caps

| Structure | Cap / behavior |
|---|---|
| Request body on pure path | `Config.max_body` (default 1 MiB), enforced before handlers |
| Request head / headers | 8 KiB head, 32 header fields (pkg/http) |
| Request buffer pool | 64 buffers × ≤8 KiB; larger uploads freed |
| Middleware chain | 16 global + 8 group + 8 route = 32 slots |
| `Ctx.set_cookie` fields | name 64, value 4096, path 512 bytes |
| Form parsing | 128 fields, 16 KiB/field, 1 MiB/body defaults |
| Multipart | 32 parts, 16 headers/part, 4 KiB header bytes, 16 KiB/field, 1 MiB/file, 1 MiB/body, 255-byte filename defaults |
| Static files | 16 MiB default `max_file_bytes`; buffered response |
| SSE | 256 KiB per-stream queue, 15 s heartbeat, 30 s write timeout defaults |
| Pull responses | 64 KiB high-water mark, 256 KiB max queue (pkg/http) |
| Ops settings file | 4096 bytes, 32 lines, 4 known keys, 0..8 forwarded hops |
| Access log queue | 64 events per reactor turn; overflow counted |
| Metrics | Fixed counters + 13-bucket latency histogram |
| `TestSession` cookie jar | 64 cookies |
| `LogCapture.Memory` | 256 records; spans accepted but not captured |
| Socket fixture responses | 1,048,576 bytes; UTF-8-lossy text |
| Pure shards | 1..64 (`MAX_SHARDS`) |
| Pure in-memory test body | 1 MiB (`CALL_MAX_BODY`) |

Each cap has tests for its boundary and failure mode.

## Not shipped in v0.8

- **TLS/HTTP/2 listeners** — documented proxy-only. `pkg/http` exposes
  experimental shells, but Blood's `std.crypto`, BLAKE3 and TLS are marked
  pre-alpha and unaudited. Terminate TLS/HTTP2 at a reverse proxy and forward
  cleartext HTTP/1.1.
- **Server response compression** — `pkg/http` has only client decompression
  and no tested server response codec. Compress at a reverse proxy and never
  negotiate on already-compressed content.
- **Built-in cookie crypto** — no signing/encryption in core. `CookieSigner` is
  an injected service seam; sign in an audited effectful layer or at a trusted
  proxy. Do not use `http.Cookie.sign`/`verify` in production until crypto is
  audited.
- **Per-route body limits on pure `App<S>`** — only global `Config.max_body` on
  the pure path; Exchange layers can use
  `http.RouterBuilder.add_with_plan(BodyPlan.Buffer { max_bytes })`.
- **Disk upload spooling via pkg/http** — `BodyPlan.Spool` is not produced.
  Pure multipart stays in memory; use the linear `TempUpload` handle for
  explicit disk spooling/cleanup.
- **Live request-body streaming** — pkg/http incremental reads exist only at
  raw `http.Conn`; `BodyPlan.Pipe`/live `BodyIO` are not wired through
  Handler/Exchange.
- **Persistent WebSocket sessions** — Dracula supplies handshake validation and
  detached handoff; fragmentation, masking enforcement, ping/pong, close
  handshake and idle limits remain application code. TLS upgrades are rejected
  `501` by pkg/http Exchange.
- **Preemptive timeouts / running-handler cancellation** — `App.route_timeout`
  is cooperative only; pkg/http cannot cancel a running handler.
- **Worker timeout/cancellation** — no per-response worker timeout or cancel of
  a running `WorkerHandler.handle`; pool close cancels queued jobs.
- **Peer address, TLS scheme, active connection count** — pkg/http exposes none;
  forwarded trust is explicit hop configuration and `Metrics.connections`
  stays `None` unless supplied.
- **Sharded Exchange/`http.App` helpers** — Blood services are monomorphic;
  pure shards cover `App<S>`, and the supervisor example covers process-per-shard
  Exchange servers.
- **Static trusted-root TOCTOU** — `std.sys.Fs` lacks handle-relative
  `open_at`/`O_NOFOLLOW`; `root` must be a trusted directory tree.
- **Rich pure OpenAPI** — pure `App<S>` OpenAPI is summary-level (method, path,
  summary, success status, pkg/http-derived operationId). No inferred
  request/response schemas, parameters or custom operation IDs; use
  `@derive(http.Api)` for richer contracts. `App.openapi` does not
  compile/validate the route table.
- **Separate client generator** — typed clients are compiler-owned via
  `@derive(http.Api)`; no Dracula CLI generator.
- **Pinned-host long-run evidence** — the 1,000-idle-connection, 10-minute soak
  and 120% overload recovery measurements are v0.5; 30-minute soak and
  10,000-connection runs await a host with a higher `ulimit -n`.

## Escape hatches

Use [Effectful services & contracts](/guides/effectful/) for service-backed
handlers, or use `pkg/http` directly for custom protocol/body-plan/lifecycle
work. `dracula.serve_streaming`, `serve_workers`, `serve_effectful` and
`serve_ops` compose with hand-written `pkg/http` layers when a feature sits
between pure and direct.
