# Dracula repository guide

Dracula is a small web framework written in Blood (`package.blood` + `.blood` files).
The plan, research and decision log live outside this repository in `/home/ranxom/dev/Projects/dracula-docs`. Repository-facing documents live in `README.md`, `CHANGELOG.md`, `docs/public-api.md`, `docs/testing.md`, `docs/migration.md`, `docs/examples.md`, `site/` and `LICENSE`.

## Language and tools

- Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for topics.
- `blood check .` and `blood test .` auto-sync disk edits. `blood lint .` runs the lint rules allowed by `blood-lint.json`; only `unwired_export` remains allowed because the public framework API is intentionally exported even without in-repo callers. Catch arms must name failure types instead of using a catch-all.
- Keep compiler and test workers bounded: `BLOOD_JOBS=4 BLOOD_THREADS=4 MAKEFLAGS=-j4 GOMAXPROCS=4` (the scripts default to this).
- `blood test` targets that need sockets use `std.sys.Net.Live`/`PoolTasks`; see `src/tests/socket/socket_tests.blood`.
- Docs site (`site/`) uses Bun 1.5+: `cd site && bun install --frozen-lockfile && bun run build && bun run check-links` (no Node required; do not add `package-lock.json`).

## Layout

- `src/app/` - core app, dispatch, config, errors, next, adapter and serve modules with sibling `*_tests.blood` files.
- `src/testing.blood` + `src/test_response.blood` - test helpers: `TestRequest`/`App.call_request`, `TestSession`, `socket_exchange*`, `LogCapture.Memory`, and `TestResponse` assertions.
- `src/request/` - request context, decoding and query helpers with sibling tests.
- `src/test_response.blood` - in-memory response and `App.call` seam with its test file.
- `src/effectful/` - effectful bridge helpers (`serve_effectful`, `serve_effectful_on`, `call_effectful`) and tests over `pkg/http` `http.App` services.
- `src/streaming/` - streaming bridge helpers (`serve_streaming`, `serve_streaming_on`, `call_streaming`, `sse_config`, `sse_retry`, `websocket_accept`) and tests over `pkg/http` `http.Exchange` layers.
- `src/workers/` - bounded worker lane helpers (`WorkerConfig`, `open_worker_pool`, `serve_workers`, `serve_workers_on`) and pure `App<S>` shard helpers (`serve_shards`, `serve_shards_until`, `serve_shards_on`) with tests.
- `src/static/` - static file Exchange layer (`StaticFiles`), `StaticOptions`, and `static_file` helper over `pkg/http` static serving with sibling tests.
- `src/ops/` - operations config (`OpsConfig`, `OpsRuntime`, settings parsing/loading), `HealthCheck` service, `Metrics` service/snapshot/exposition, explicit forwarded-header trust, `serve_ops`/`serve_ops_on` reactor loop with reserved `/healthz`, `/readyz`, `/metrics`, bounded access logs and cooperative route timeouts, plus `ObservedExchange`/`MeteredWorkerLane`/`serve_workers_observed`; sibling tests cover caps and failure modes. `serve_ops` tests provide Net/Poll/Clock/Fs/Log/HealthCheck (and `serve_ops_on` omits Signals).
- `src/tests/app/` - cross-cutting unit, property, abuse and allocation tests.
- `src/tests/socket/` - socket tests and test-only socket helper.
- `examples/<name>/<name>.blood` - hello, notes, notes_effect, auth, streaming, workers, shards, ops, static, uploads, supervisor and capped examples. Each has a `main` entry (`example.<name>.main`, plus `example.supervisor_server.main`); tests stay beside their example.
- `bench/fixtures/` - Blood microbenchmarks and server fixture binaries (entries `bench.<name>.main` and `dracula.bench.*`).
- `bench/loadgen/` - Go loadgen module. `bench/*.py` and `bench/*.sh` are the runners and report tools; `bench/longrun.py` runs pinned-host idle, soak and overload checks.
- `tests/system/run.py` - builds examples and runs real-binary system scenarios.
- `scripts/check.sh`, `scripts/system.sh`, `scripts/hardening.sh`, `scripts/audit.sh`, `scripts/bench.sh`, `scripts/release_check.sh` - common gates; `scripts/dev.sh` is an optional file-change polling loop.
- `site/` - Astro 7 + Starlight documentation site: `src/content/docs/` pages, `src/blood-grammar.mjs` (Blood syntax highlighting), custom CSS, `src/components/PageTitle.astro` (Copy Markdown/raw controls), `src/pages/raw/[...slug].md.ts` (raw Markdown endpoints), `src/assets/logo.svg` + `public/favicon.svg`, `scripts/gen-llms.mjs` (`llms.txt`, `llms-full.txt`), `scripts/check-links.mjs`, `Dockerfile` + `nginx.conf` for Coolify/static hosting, and `README.md` deployment notes.
- `.github/workflows/ci.yml` - CI on every push/PR: Blood check/tests/lint/audit, real-binary system suite, Python/Go tooling tests, docs site build/link check/Docker smoke, and a PR summary comment bot. `.github/workflows/release.yml` - full `scripts/release_check.sh` + docs site checks on `v*` tags/manual dispatch. Actions are pinned to commit SHAs.

## Workflow

- TDD: add a failing test, implement, run focused test, then `blood check .` and `blood test .` before committing.
- Keep one branch per theme and merge it with `--no-ff`. Fold follow-up site polish and fixes into the existing theme branch instead of creating near-duplicate branches; put repository README/CHANGELOG/AGENTS/version bookkeeping on `chore/docs`. Keep distinct theme branches after merge and delete only redundant refs. Origin is the self-hosted cgit server (`git@git.shizain.me:dracula.git`), with GitHub kept as a mirror. Commit timestamps follow the approved schedule; use `dracula-docs` tooling for pacing.
- Commits and annotated tags are SSH-signed from the repository config (`gpg.format=ssh`, `user.signingkey` points at the SSH public key, `commit.gpgsign=true`, `tag.gpgsign=true`). Keep signing enabled; register the public key as a GitHub signing key so commits show Verified.
- Long-form design notes stay in `dracula-docs`. Keep repository-facing docs in `README.md`, `CHANGELOG.md`, `docs/public-api.md`, `docs/testing.md`, `docs/migration.md`, `docs/examples.md` and `site/`; code comments explain contracts in one or two sentences.
