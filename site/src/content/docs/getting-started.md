---
title: Getting started
description: Install the Blood toolchain, write a Dracula app, serve it and run tests.
---

Dracula is a Blood package built on `pkg/http`. This guide builds a small app,
runs it over HTTP and tests it in memory.

## Requirements

- Blood compiler (`0.0.23` is the version these docs were verified against).
  The compiler is pre-alpha; install it from the Blood releases and keep the
  version pinned in CI. `blood guide` shows syntax and `blood guide std` shows
  standard-library signatures.
- A C toolchain for native builds (Clang 16+ on Linux x86-64, glibc 2.27+).
- On Linux, install Node 24+ only if you want to build this documentation site.

## Add Dracula to a project

Dracula is a library package. In a Blood project, add it as a dependency from
its Git repository tag:

```sh
blood pkg add github:RanXom/dracula@v0.8.0
blood pkg lock
```

Or in `package.blood`:

```blood
Package {
    name: "hello"
    deps: [
        Dep {
            name: "dracula"
            source: .Git { url: "https://github.com/RanXom/dracula.git", tag: "v0.8.0" }
            caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler, .Stdio]
        }
    ]
    grants: [
        Grant { via: ["dracula", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Grant { via: ["dracula", "http", "schedule"], caps: [.Clock] }
        Grant { via: ["dracula", "http", "tls"], caps: [.Fs] }
        Grant { via: ["dracula", "http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

`blood pkg lock` validates the capability edges and prints the exact `Dep.caps`
and `Grant` lines if anything is missing. Working from a checkout works too —
`blood check .` and `blood test .` run against the repository examples.

## Your first server

```blood
namespace hello

@derive(Copy)
struct State { hits: u64 }

fn home(mut c: dracula.Ctx<State>) {
    let n = std.sync.Shared.with_mutex(c.state, { mut s => {
        s.hits += 1
        s.hits
    } })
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

Run it with `blood run hello.main` (or `blood build hello.main --release -o hello`).
The default bind is `127.0.0.1:8080`; `curl http://127.0.0.1:8080/` returns
`hello 1`, then `hello 2`, and so on. `SIGINT`/`SIGTERM` drain in-flight requests
and release shared state.

Highlights of this shape:

- A handler is a plain function pointer `fn(mut Ctx<S>)`; it cannot capture
  locals or declare `needs`/`fails`.
- State is one `Shared<Mutex<S>>` exposed through `c.state`; use
  `std.sync.Shared.with_mutex` to mutate it.
- `App<S>` is linear: `serve` or `App.close(move app)` consumes it. In tests,
  write `defer App.close(move app)` right after `App.new`.

## Test it in memory

```blood
test "counter increments" {
    let app = dracula.App.new(State { hits: 0 })
    defer dracula.App.close(move app)
    app.get("/", home)
    let first = app.call(.Get, "/")?
    assert first.status() == 200u16
    assert first.text() == "hello 1\n"
    assert (app.call(.Get, "/")?).text() == "hello 2\n"
}
```

`App.call` builds a real HTTP/1.1 request, parses it with `pkg/http.next_request`,
and runs the same dispatch path as a live server — no socket needed. See
[Testing](/guides/testing/) for `TestRequest`, `TestSession`, assertions and
socket fixtures.

## Pick your path

- **Pure handlers** — request parsing, shared state and responses: start with
  [Routing](/guides/routing/), [Middleware & groups](/guides/middleware/) and
  [Requests & responses](/guides/requests-responses/).
- **Web features** — static files, cookies, forms, multipart uploads and caching:
  [Static files, cookies & forms](/guides/web-platform/).
- **Streaming** — chunked Pull responses, SSE and WebSocket handshake:
  [Streaming & real-time](/guides/streaming/).
- **Multi-core** — worker lanes, `SO_REUSEPORT` shards and process supervision:
  [Workers & shards](/guides/workers-shards/).
- **Production** — health, metrics and logs:
  [Operations & observability](/guides/operations/).
- **Services and typed clients** — `@derive(http.Api)`, OpenAPI:
  [Effectful services & contracts](/guides/effectful/).
- **Escape hatches** — [Migration & escape hatches](/guides/migration/).

For the complete signatures and caps, see the [API reference](/reference/api/)
and [Limits & compatibility](/reference/limits/).
