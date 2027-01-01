# Dracula

Dracula is a small Express/Hono-style web framework for Blood, built on `pkg/http`'s low-level HTTP/1.1 handler shell. Version `v0.1.0`.

It gives small services the ergonomics of route tables, handlers, middleware, JSON helpers, shared state and graceful shutdown while keeping the framework surface small and bounded. Parsing, deadlines, body limits, framing and drain stay in `pkg/http`.

## Highlights

- `dracula.App<S>` with `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `route`, `use`, `finish`, `call` and `close`.
- Linear `App<S>` owning one `Shared<Mutex<S>>`, so state sharing is explicit and shutdown releases it once.
- Onion middleware `fn(mut Ctx<S>, move Next<S>)` with a fixed cap of 16 and no per-request allocation.
- Ctx request readers for params, query strings, headers, bearer tokens, bodies and JSON, plus response writers for text, HTML, JSON, bytes, empty, redirects and validated headers.
- `Ctx.wrap` maps `Result<(), E>` failures to HTTP statuses through `dracula.ToStatus`.
- `serve`, `serve_with` and `serve_on` with SIGINT/SIGTERM drain, scoped cancellation, loopback default bind and configurable limits.
- Pooled request buffers capped at 64 buffers x 8 KiB; larger uploads are freed instead of retained.
- Prebuilt router matching and dispatch with zero steady-state heap allocations once buffers are pooled.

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

- `examples/notes/notes.blood` - in-memory JSON notes CRUD with validation and 400/404/405/422 outcomes.
- `examples/auth/auth.blood` - bearer-token middleware guarding every route.
- `examples/capped/capped.blood` - a one-connection cap used by the overload test.

## Repository layout

- `src/app/` and `src/request/` - library modules, with sibling tests beside them.
- `src/tests/app/` and `src/tests/socket/` - cross-cutting, property and socket test suites.
- `examples/<name>/` - runnable examples and their tests.
- `bench/fixtures/` - Blood microbenchmarks and server fixtures; `bench/loadgen/` - Go load generator; `bench/*.py` and `bench/*.sh` - runners and report tools.
- `scripts/` - check, hardening, system, audit, benchmark and release gates; `tests/system/run.py` - real-binary system suite.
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

- Closed-loop keep-alive plain text at concurrency 16: 91,044 req/s, p50 0.142 ms.
- Raw `pkg/http` Handler baseline: 108,082 req/s. Dracula reaches about 84% of raw Handler goodput and about 86% of `pkg/http` App serving.
- Open-loop offered rates of 20k, 40k, 60k and 75k req/s all delivered with zero errors and zero overload drops.
- In-memory plain dispatch: 1.42 us median. Router match: 6.2 ns static, 23.8 ns parameter, 60.5 ns wildcard.
- Release fixture binaries are 763 to 971 KiB; the hello example is 899 KiB.

The 90% raw-goodput and 2 us p50-delta targets were missed; see the release notes and full benchmark report in the project docs for the breakdown and open follow-ups.

## Known limits

- Handlers are pure function pointers and cannot call Blood services directly. Prepare data in `main` or state, or use `pkg/http` layers for effectful work.
- v0.1 serves cleartext HTTP/1.1 from one reactor thread per process. TLS, HTTP/2, SSE, WebSockets, streaming and static files stay outside.
- One global `max_body` applies on the raw handler path; per-route body limits are not available.
- Runtime traps exit with status 101 and skip drain; run servers under a supervisor.
- `Next.run` is one-shot by convention; calling it twice runs the rest of the chain twice.
- `App` is linear. In tests, place `defer App.close(move app)` right after `App.new` so early `?` returns release state.
- Route groups, cookies, custom 404/405 handlers and configuration reload are post-v0.1 work.

## Documentation

- [docs/public-api.md](docs/public-api.md) - routes, handlers, middleware, request/response helpers, config, testing and escape hatches.
- [CHANGELOG.md](CHANGELOG.md) - `v0.1.0` release notes, verification and measured results.
- [AGENTS.md](AGENTS.md) - repository layout, tooling and workflow notes for agents.

## License

MIT. See [LICENSE](LICENSE).
