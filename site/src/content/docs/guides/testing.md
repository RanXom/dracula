---
title: Testing
description: In-memory requests, sessions, assertions, socket fixtures, service mocks and contract tests.
---

Dracula keeps tests in-memory by default and reserves real sockets for protocol, signal and system checks. Every helper here is part of the `dracula` package; `std.test` layers provide clocks, files, environment and stdio for tests without host services.

## In-memory calls

`App.call(method, target, headers = "", body = "") -> TestResponse fails { BuildError }` builds a real HTTP/1.1 request byte string under a 1 MiB body cap, parses it through `pkg/http.next_request`, runs the same dispatch/middleware path as a live server, and returns an owned `TestResponse`.

```blood
test "creating a note" {
    let app = build_app()
    defer dracula.App.close(move app)
    let res = app.call(.Post, "/notes", "Content-Type: application/json\r\n", r#"{"text":"first"}"#)?
    res.assert_status(201u16)
    res.assert_header("Content-Type", "application/json")
    res.assert_text_contains("first")
}
```

- `headers` uses CRLF-separated lines; a missing trailing CRLF is normalized. `body` adds `Content-Length` when non-empty. `headers` or `target` containing blank-line/control issues returns a `400` `TestResponse`; route build failures still fail with `BuildError`.
- Readers: `status() -> u16` (raw handler status before wire clamping), `header(name) -> Option<str>` (first value, ASCII case-insensitive), `headers(name) -> Vec<str>` (all values in wire order, including repeated `Set-Cookie`; `Content-Type` reads the body helper field), `text() -> str` (UTF-8 lossy), `bytes() -> [u8]`, `json<T: std.Json>() -> T fails { BadJson }`, `is_ok() -> bool` (2xx).
- Assertions need `std.test.Asserts`, which tests receive automatically; in non-test code provide `std.test.Asserts` or call the plain readers. `TestResponse.assert_status(want)`, `assert_text(want)`, `assert_text_contains(needle)`, `assert_header(name, want)` and `assert_header_absent(name)` fail at the call site with `std.test.assert_*`.

## Request builder

`TestRequest` is a fluent builder over the same in-memory seam; `App.call_request(mut a, move req)` validates the request and returns a `400` for invalid targets, header names/values, Bearer tokens or cookies.

```blood
let res = app.call_request(
    TestRequest.post("/echo")
        .header("X-Tag", "blue")
        .cookie("sid", "abc")
        .bearer("token")
        .json(NewNote { text: "hi" }),
)?
```

- Methods: `new(method, target)`; `get`, `post`, `put`, `patch`, `delete`, `head`, `options`; `header(name, value)` appends a validated header; `bearer(token)` replaces `Authorization: Bearer <token>`; `cookie(name, value)` adds a validated pair and merges all `.cookie` pairs into one `Cookie` header; `body_text`, `body_bytes`, `json(value)` (replaces `Content-Type: application/json`), `form_text(body)` (replaces `Content-Type: application/x-www-form-urlencoded`), `expect_continue()` (replaces `Expect: 100-continue`).
- Invalid builder input sets invalid state and `App.call_request` returns a plain `400` response; body sizing still uses the same 1 MiB `CALL_MAX_BODY` cap as `App.call`.

## Multi-request sessions

`TestSession<S>` owns a pure `App<S>` and a bounded cookie jar (`MAX_SESSION_COOKIES = 64`). It is linear; close with `TestSession.close(move session)`.

```blood
let app = build_app()
let session = TestSession.new(move app)
defer TestSession.close(move session)
let _ = session.get("/login")?
assert session.cookie("sid") == Option.Some("abc")
let me = session.get("/me")?
assert me.text() == "sid=abc\n"
let posted = session.post_json("/echo", 7u64)?
```

- `request(move req)` attaches every stored cookie to the request, updates the jar from `Set-Cookie` response headers, and returns the `TestResponse`.
- Empty cookie values or `Max-Age=0` remove a stored cookie; replacing a cookie name overwrites its value; beyond 64 cookies new entries are ignored.
- `cookie(name) -> Option<str>` and `cookie_count() -> u64` inspect the jar; `get(target)` and `post_json<T: std.Json>(target, value)` are conveniences over `request`.

## Socket fixtures

Real-socket tests use `serve_on(listener, app, cfg)` in a task scope and close the server through scope cancellation. `socket_exchange` / `socket_exchange_bytes` send one raw request to `127.0.0.1:port`, read until EOF and return UTF-8-lossy response text capped at `MAX_TEST_SOCKET_RESPONSE_BYTES = 1_048_576` bytes. `socket_connect(port)` returns a raw blocking `std.os.Fd` for partial-read or pipelining tests; callers close it with `std.sys.Net.close_quiet`.

```blood
@timeout(ms: 5000)
test "raw socket fixture" {
    provide { std.sys.Net.Live, std.sys.Poll.Live, std.sys.Clock.Live, std.tasks.Tasks = std.tasks.PoolTasks } {
        let listener = http.listen(0u16)?
        defer std.sys.Net.close_quiet(move listener)
        let port: u16 = std.sys.Net.local_port(listener)?
        scope {
            let tok = std.tasks.scope_token()
            let child_tok: std.tasks.CancelToken = tok
            let worker: std.tasks.Task<(), std.sys.IoError> = fork {
                let text: str = socket_exchange(port, "GET /ping HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")?
                assert text.contains("HTTP/1.1 200 OK")
                std.tasks.CancelToken.cancel(child_tok)
            }
            // start serve_on(listener, app, Config { max_body: 1024 }) and join worker
            let joined = std.tasks.Task.join<(), std.sys.IoError>(move worker)
            joined?
        }
    }
}
```

The full harness `tests/system/run.py` builds release examples and runs real-binary scenarios (`scripts/system.sh`); it is the reference for startup, signal drain, restart, cap and concurrency checks.

## Service mocks and std test layers

Services are compile-time interfaces (`shareable service` or plain service). A mock is a `layer` implementing the interface in `provide`; no dynamic framework is needed. `examples/notes_effect/notes_effect_tests.blood` replaces `NoteStoreFile` with `NoteStoreMem` (a `Shared<Mutex<...>>` layer) and wraps `http.App` with `RequireToken`.

- Std test layers: `std.sys.MemFs()` (fresh in-memory filesystem per `provide`), `std.sys.Clock.Test` with `std.test.clock_test_*` controls, `std.sys.Env.Test`, `std.sys.Stdio.Capture`, `std.sys.Random.Fixed`; `std.r#test.TempDir` gives a linear temp directory for production-fs tests. `std.sys.Clock.Fixed`/`Fs.Empty` are stateless fakes.
- `LogCapture.Memory` supplies both `std.Log` and the `LogCapture` control service. It records structured events in `LogRecord { level, target, message, fields }` (bounded to `MAX_CAPTURED_LOG_RECORDS = 256`; extra events are dropped). `LogCapture.records()`, `count()`, `clear()`, `LogRecord.field(key)`, `field_count()` let tests assert access-log or config-reload fields without parsing stdout. Spans are accepted but not captured (`begin_span` returns `None`).

```blood
provide { LogCapture.Memory } {
    std.Log.log(.Info, "test.target", "first", [std.log.Field.Str("k", "v")])
    assert LogCapture.count() == 1u64
    let records = LogCapture.records()
    assert LogRecord.field(records[0], "k") == Option.Some("v")
}
```

## Contract and typed-client tests

- Pure `App<S>`: annotate routes with `app.route_summary(method, pattern, summary)` and `app.route_status(method, pattern, status)` (full pattern including group prefix), then call `app.endpoints()` or `app.openapi()`. `App.openapi()` delegates to `http.openapi` over `http.Endpoint` rows; tests compare the generated JSON with a hand-written `http.openapi([...])` table (see `examples/notes/notes_tests.blood` and `src/app/openapi_tests.blood`).
- Effectful `@derive(http.Api)`: `Service.Http.contract() -> http.ApiContract`, `contract.openapi()` gives the same summary-level OpenAPI document; `Service.Http.Client { base: "http://local" }` and `Service.Http.Url {}` are compiler-generated typed clients/builders. Test clients in memory with `provide { Service.Http.App } { provide { http.Call.Loopback } { client.list()? } }`, and compare `contract.openapi()` with a hand-written endpoint table (see `examples/notes_effect/notes_effect_tests.blood`).
- `http.TestServer`/`call_exchange` cover Exchange streams; `dracula.call_streaming` covers Dracula Exchange layers; `dracula.serve_on`/`serve_streaming_on`/`serve_ops_on` cover real listeners. See [API reference](/reference/api/) for signatures and limits.
