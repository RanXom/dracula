---
title: Streaming & real-time
description: Serve chunked Pull responses, live SSE and WebSocket handoffs over pkg/http Exchange.
---

Streaming is an opt-in bridge over `pkg/http`'s `http.Exchange` service. Pure
`App<S>` and its `Ctx`/`Next` dispatch stay unchanged; a streaming service has
its own `Exchange` layer and listener. One process can run both only as separate
services/listeners.

## Server and test helpers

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

- `dracula.serve_streaming(cfg = Config.default())` precompiles routes, maps
  route conflicts to `BuildError` before binding, binds `cfg.addr:cfg.port` with
  `Config` limits/reuseport, watches `SIGINT`/`SIGTERM`/`SIGHUP` and drains with
  `cfg.drain_ms`. On `SIGHUP`, pkg/http recompiles routes against the same
  static tables.
- `dracula.serve_streaming_on(listener, cfg)` serves a caller-owned listener
  until scope cancellation or drain.
- `dracula.call_streaming(req: http.TestReq, cfg)` runs one synthetic request
  through pkg/http's single-shot exchange pipeline (buffered and one-pull
  streams). Live SSE/WebSocket loops need a real listener or `BoundServer`.

Register routes with `http.RouterBuilder`:

- `b.push_prefix("/api")` for a group prefix.
- `b.add(method, pattern, id)` for replies and Pull responses.
- `b.add_stream(method, pattern, id)` for SSE (`RouteKind.Sse`).
- `b.add(..., RoutePolicy { route_kind: RouteKind.Upgrade })` for upgrades.

Registration order is route order; prefix validation and conflict messages come
from pkg/http. Auth/middleware is a wrapping layer:

```blood
layer StreamAuth: http.Exchange needs { http.Exchange } {
    fn check_head(meta, req) {
        // validate auth before stream/upgrade entry
        ..
    }
}
```

`check_head` runs before stream/upgrade entry; `on_send` and `on_close` are
available for headers and cleanup. See `examples/streaming/streaming.blood`.

## Chunked Pull responses

`Outcome.Pull` with `Exchange.pull` writes explicit chunks and follows pkg/http
backpressure: high-water mark is 64 KiB, maximum queue 256 KiB. Slow consumers
overflow at the queue bound and are closed without unbounded memory growth.
`on_close` cleanup runs so subscriptions and per-stream state are released.

## Live SSE

```blood
let config = dracula.sse_config(
    262_144u64,  // max_queue_bytes (256 KiB default)
    15_000u64,   // heartbeat_ms (15 s default)
    30_000u64,   // write_timeout_ms (30 s default)
)
```

- `dracula.sse_config(...) -> http.SseConfig` builds bounded defaults with
  keep-alive comments and a write timeout.
- Use `Outcome.Sse { head: http.ResponseHead.sse(), config }` with
  `http.SseHub` topics and frames (`SseFrame { event, id, data }`). Subscribe in
  the handler; publish with `SseHub.publish`/`push_to`.
- Queue overflow closes only the slow client with `StreamCloseReason.Overflow`
  and fires `on_close`; pkg/http automatically unsubscribes closed or drained
  connections from `SseHub`. Other clients keep receiving.
- `dracula.sse_retry(ms) -> str` formats `retry: N\n\n`. pkg/http's live
  `SseFrame`/`SseWriter` do not expose a retry field yet, so `Outcome.Sse` cannot
  emit it automatically; use `sse_retry` with raw `SseWriter`/Pull producers
  until upstream supports it.

## WebSocket handoff

- `dracula.websocket_accept(req: http.Request) -> Option<http.ResponseHead>`
  validates `GET`, `Upgrade: websocket`, `Sec-WebSocket-Version: 13` and the key,
  then returns the `101` head with `Connection`, `Upgrade` and
  `Sec-WebSocket-Accept`.
- Return `Outcome.Upgrade { head, flight }`; pkg/http flushes `101` and calls
  `Exchange.on_upgrade(meta, flight, move detached)`.
- `DetachedConn` is linear. Consume it with `DetachedConn.close()`,
  `into_fd()`/`into_raw()` or `http.Duplex.from_detached(move detached)`.
  `http.ws_decode_frame` and `http.ws_encode_frame` validate and encode frames.
- Auth runs in `check_head`/`handle` before returning `Outcome.Upgrade`.

This bridge provides handshake validation and detached handoff, **not** a
persistent WebSocket server session. Fragmentation reassembly, client masking
enforcement, ping/pong, close handshake, idle timeouts and per-message queues
remain application code (the example echoes one early frame then closes). TLS
upgrades are rejected `501` by pkg/http's Exchange currently; cleartext HTTP/1.1
only.

## Current limits

- **No live request-body streaming.** pkg/http exposes incremental request reads
  only at the raw `http.Conn` shell (`begin_body_stream`/`take_body_chunk`);
  `BodyPlan.Pipe` and live `BodyIO` are not wired through `Handler`,
  `StreamHandler`, `StreamApp` or `Exchange`. `Config.max_body` and chunked wire
  caps still bound buffered request bodies before handlers.
- `pkg/http` keeps protocol responsibilities: HTTP/1.1 parsing, deadlines,
  head/body caps, `Expect: 100-continue`, keep-alive, Pull framing/backpressure,
  SSE headers/heartbeats/queues, `SseHub` cleanup, WebSocket upgrade validation,
  `DetachedConn` lifecycle and frame codec validation.

See the [examples](/guides/examples/) for the runnable streaming setup and its
system tests.
