---
title: Effectful services & contracts
description: Use http.App services, @derive(http.Api), typed clients, OpenAPI and loopback tests.
---

Pure `App<S>` handlers cannot call services (`std.sys.Fs`, clocks, databases,
outbound clients) because stored function pointers cannot declare `needs`.
Dracula keeps the pure path unchanged and bridges `pkg/http`'s service/layer
model for effectful work.

## Running an http.App service

```blood
@derive(http.Api)
service NotesApi {
    @http.get(path: "/notes/{id}")
    fn get(id: u64) -> Note fails { std.NotFound }
}

layer NotesApiLive: NotesApi needs { NoteStore } {
    fn get(id: u64) -> Note fails { std.NotFound } {
        NoteStore.get(id)?
    }
}

pub fn main() fails { std.sys.IoError, dracula.BuildError } {
    provide { std.sys.Host, NoteStoreFile, NotesApiLive, NotesApi.Http.App } {
        dracula.serve_effectful()?
    }
}
```

- `@derive(http.Api)` generates a typed service, `NotesApi.Http.App`, a
  `handle` entry, and a typed contract/client surface (below). You can also
  write a `layer Name: http.App` manually with `routes` and `handle`.
- `dracula.serve_effectful(cfg = Config.default())` binds `cfg.addr:cfg.port`,
  applies `max_conns`, `max_body`, `idle_ms`, `write_ms`, `drain_ms` and
  `reuseport`, watches `SIGINT`/`SIGTERM`, maps route conflicts to `BuildError`
  before binding, and closes the listener/signal watcher on exit.
- `dracula.serve_effectful_on(listener, cfg = Config.default())` serves a
  caller-owned listener until scope cancellation or drain.
- `dracula.call_effectful(method, target, headers = "", body = "")` runs a
  synthetic HTTP/1.1 request in memory and returns `TestResponse` (requires
  `http.App`).
- Responses are `http.Response`; declared failures map through
  `impl http.Status`, not `dracula.ToStatus`. JSON decode failures from the
  derive return a 422 problem response in pkg/http's format.
- Effectful middleware is a wrapping layer:

```blood
layer RequireToken: http.App needs { http.App } {
    // forward routes; wrap handle to enforce bearer auth
}
```

Provide layers top-to-bottom so the wrapper sits above the base app. Pure
`App.use` middleware is fixed to the pure chain and is not called by `http.App`.
Services and layers declare `needs` for files, clocks, databases and other
effects; tests swap in mocks with `provide` (for example `MemFs`, `Clock.Fixed`
or an in-memory store layer).

Complete example: `examples/notes_effect` with a file-backed `NoteStore`, mock
store tests, `MemFs` persistence tests, a wrapping auth layer and a system
scenario.

## OpenAPI from pure routes

Pure `App<S>` exposes metadata without duplicating pkg/http schema types:

```blood
app.route_summary(.Get, "/notes/{id}", "Fetch a note")
app.route_status(.Post, "/notes", 201u16)

let endpoints: Vec<http.Endpoint> = app.endpoints()
let doc: str = app.openapi()
```

- `app.route_summary(method, pattern, summary) -> bool` sets the OpenAPI summary
  on an existing route. `pattern` is the full pattern including group prefix.
- `app.route_status(method, pattern, status) -> bool` sets the recorded success
  status (`100..599`); out-of-range values or unknown routes return `false`.
- Annotations only affect OpenAPI generation, never dispatch.
- `App.endpoints() -> Vec<http.Endpoint>` projects routes in registration order
  to `pkg/http` `Endpoint { method, path, summary, status, max_body: None }`
  rows without compiling routes.
- `App.openapi() -> str` calls `pkg/http.openapi` on those rows, producing an
  OpenAPI 3.1 document with paths, methods, summaries, success status reasons
  (`201`/`204`/...), and `operationId`s derived by pkg/http's naming convention.
- Dracula named-route names are **not** custom operation IDs, and no
  request/response schemas are inferred from pure handlers. `App.openapi` does
  not validate or compile the route table.
- Tests compare `app.openapi()` with `http.openapi([...])` over a hand-written
  `Vec<http.Endpoint>` table; see `examples/notes/notes_tests.blood`.

## Effectful contracts and typed clients

`@derive(http.Api)` owns codegen — no separate Dracula generator CLI is
shipped. For a service `NotesApi`, the derive emits:

- `NotesApi.Http.contract() -> http.ApiContract` with `EndpointContract` rows
  (operation, method, path, status, summary, params, body plan, errors,
  response type); `contract.openapi() -> str` delegates to `http.openapi` via
  `ApiContract.to_endpoints` (summary-level today).
- `NotesApi.Http.Client { base: str }` with one typed method per operation
  (`fails { http.ClientError }`). Success responses return typed values or
  `http.With<T>` (status/headers/body); non-2xx answers fail
  `http.ClientError.Response { status, .. }`.
- `NotesApi.Http.Url {}` reverse builders, `NotesApi.Http.Route`,
  `NotesApi.Http.App` and `handle`.

Test generated clients in memory by providing the service app and
`http.Call.Loopback`:

```blood
provide { NotesApi.Http.App, http.Call.Loopback } {
    let client = NotesApi.Http.Client { base: "http://local" }
    let notes = client.list()?
}
```

See `examples/notes_effect/notes_effect_tests.blood` for round trips, URL
builder assertions, and contract/all-endpoint-table agreement tests. The
underlying schema types (`Endpoint`, `EndpointContract`, `ApiContract`,
`ParamIn`, `ParamContract`, `http.openapi`) come from `pkg/http`.

## Escape hatches

Three supported levels:

1. **Setup before serving** — load files/config/migrations in `main` where
   `needs`/`provide` work, store pure results in state.
2. **Effectful bridge** — `@derive(http.Api)` or hand-written `http.App` layers
   served by `serve_effectful`.
3. **Direct `pkg/http`** — use pkg/http services/layers directly when you need
   custom sharded Exchange/App layouts, experimental TLS/HTTP/2, or features
   Dracula does not wrap.

See [Migration & escape hatches](/guides/migration/) for the comparison table
and guidance.
