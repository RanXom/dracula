# Dracula release notes

## v0.8.2 - 2027-01-09

### What changed

- Added **Copy Markdown** controls on every documentation page. `site/src/components/PageTitle.astro` overrides Starlight's page title to render a compact "Copy Markdown" button plus a raw-file link; the button fetches `/raw/<slug>.md` and copies clean Markdown (title, description, body; no frontmatter) with a clipboard fallback and "Copied"/"Copy failed" state.
- Added `site/src/pages/raw/[...slug].md.ts` static Markdown endpoints for all docs pages, generated from content-collection IDs at build time (also available in dev). `scripts/gen-llms.mjs` now verifies these `/raw/...md` files exist and no longer overwrites them; `llms.txt` raw links point at the same canonical Markdown.
- Reworked the landing page (`site/src/content/docs/index.mdx` + `site/src/styles/custom.css`): two-column hero with a syntax-highlighted `hello.blood` panel, quickstart strip, six-card feature grid with wipe-on-red accents, full server example, refined stats strip, guide links and principles. Removed the old staggered card layout and local `Inter` font reference in favor of a system UI stack.
- Added a minimalist Dracula logo: two slanted red eyes (with dark pupils and highlights) and two white fangs on a transparent background (`site/src/assets/logo.svg`; same mark as `site/public/favicon.svg`). Used as the site header logo, hero mark/panel image, favicon and README logo.
- Made the favicon use the logo everywhere: added `site/public/favicon.ico` (32x32 + 64x64 PNG entries) and `site/public/apple-touch-icon.png` (180x180 dark tile), and set cache-busted `<link>` tags for SVG, ICO alternate icon and Apple touch icon in `astro.config.mjs`.
- Rewrote landing copy with the stop-slop pass (removed em dashes and filler, shorter concrete feature text) and carried the landing aesthetic onto documentation pages: shared subtle crimson top tint, mono uppercase sidebar/TOC group labels, tinted active nav items, rounded bordered inline code/tables/blockquotes/link cards/Expressive Code frames, and matching header/search chrome.
- Fixed reported crossed-out homepage text: the deployed HTML/CSS never contained `line-through`, so `custom.css` now uses a robust system font stack instead of an unloaded local `Inter` reference and adds a structural `text-decoration: none` guard (restoring underlines only on inline documentation links). Hard-refresh or test in a clean profile if an old cached stylesheet/browser extension persists.
- Refreshed README top with centered logo, tagline, navigation links and flat-square status badges (CI, latest release, Blood 0.0.23, MIT license, docs online); removed inline version prose in favor of the live release badge and added the hosted docs URL. Updated `site/README.md` and `AGENTS.md` for raw endpoints, copy controls and logo assets.
- Bumped package version to `0.8.2`. No runtime library or public API changes; no new dependencies; 321 Blood tests unchanged.
- Rewrote the project timeline and cleaned branches (`D-043`): 242 commits and 10 annotated tags now run from 2026-12-24 19:52 +0530 through 2027-01-09. All commits and tags are SSH-signed; tag descriptions follow the Summary/Changes/New Features template. `feat/site` now holds all site work (including polish and copy controls), README/version bookkeeping lives on `chore/docs`, `fix/loadgen-open-loop` folded into `polish/v0.1`, and the redundant `feat/site-polish` and `fix/loadgen-open-loop` branches were removed.

### Verification

- `cd site && bun run build && bun run check-links`: 16 pages built, raw Markdown endpoints verified, zero broken internal links; `/favicon.svg`, `/favicon.ico` and `/apple-touch-icon.png` return 200 with correct content types on the preview server.
- Playwright headless browser checks: landing renders with no text decoration; docs page title shows the copy controls; clicking "Copy Markdown" copies the full clean Markdown (`# Testing`, 8,440 chars) and label changes to "Copied"; `/raw/guides/testing.md` serves Markdown.
- Workflow CI previously verified in v0.8.1; this release's push/tag reruns covered by the same CI and release-gate workflows.
- `scripts/release_check.sh` green; runtime paths unchanged from v0.8.0/v0.8.1.

## v0.8.1 - 2027-01-08

### What changed

- Added the static documentation website in `site/` using Astro 7.3.6 + Starlight 0.43.4, built and installed with Bun 1.5.0 (`site/bun.lock`, no `package-lock.json`). Pages cover Getting started, Routing, Middleware & groups, Requests & responses, Static files/cookies/forms, Streaming, Workers & shards, Operations, Effectful services & contracts, Testing, Migration & escape hatches, Examples, API reference and Limits & compatibility. Includes a custom Blood TextMate grammar for syntax highlighting, crimson light/dark theme, Pagefind search, generated `/llms.txt`, `/llms-full.txt` and raw Markdown pages for agents, and an internal link checker. Bun vs Node measurements for this site: production build ~1.83 s vs ~2.57 s median (~29% faster); warm clean install 0.125 s vs 2.87 s; cold install parity (~40 s both).
- Added `site/Dockerfile` (multi-stage `oven/bun:1.5.0-slim` build → `nginx:1.27-alpine` static runtime), `site/nginx.conf` (immutable `_astro/` caching, security headers, 404 page), `.dockerignore` and `site/README.md` with Coolify deployment steps (base directory `/site`, port 80, Coolify/Traefik handles TLS, optional `SITE_URL` build variable).
- Added GitHub Actions workflows pinned to commit SHAs:
  - `.github/workflows/ci.yml` on every push and PR: Blood `0.0.23` check/test/lint/audit job, real-binary `scripts/system.sh` job, Python tooling tests, Go loadgen tests, docs site Bun build/link check/Docker image build + container smoke test, and a PR summary bot that updates a single sticky comment with per-job results (fork PRs degrade gracefully when their token is read-only).
  - `.github/workflows/release.yml` on `v*` tags/manual dispatch: docs site build/link check plus full `scripts/release_check.sh`.
- Updated README and AGENTS for the site, Bun workflow, Docker/Coolify layout and CI; bumped package version to `0.8.1`. No runtime library or public API changes; no new runtime dependencies.
- 321 Blood tests unchanged; documentation site builds to 16 pages with zero broken internal links.

### Verification

- `blood check .`, `blood test . --timeout 120`, `blood lint .` (0 findings), `scripts/audit.sh` clean.
- `cd site && bun install --frozen-lockfile && bun run build && bun run check-links` green (16 pages, 15 llms entries).
- `scripts/release_check.sh` green (see release log); runtime paths unchanged from v0.8.0.
- Workflows validated with YAML parsing; live GitHub Actions run verification recorded in release notes (`dracula-docs/releases/v0.8.1.md`).

## v0.8.0 - 2027-01-07

### What changed

- Added pure OpenAPI bridge in `src/app/app.blood`: `Route` metadata (`summary`, `status`), `App.route_summary(method, pattern, summary) -> bool`, `App.route_status(method, pattern, status) -> bool` (100..599), `App.endpoints() -> Vec<http.Endpoint>` and `App.openapi() -> str`. Reuses `pkg/http` `Endpoint`/`http.openapi` schema types instead of duplicating them; annotations only affect generation. Tests compare generated OpenAPI with hand-written `http.openapi` tables (`src/app/openapi_tests.blood`, `examples/notes/notes_tests.blood`).
- Documented and tested the compiler-owned typed client/contract path for `@derive(http.Api)`: `Service.Http.contract() -> http.ApiContract`, `contract.openapi()`, typed `Service.Http.Client`, `Service.Http.Url` builders and `http.Call.Loopback` round trips (`examples/notes_effect/notes_effect_tests.blood`); contract-vs-hand-written-table agreement covered.
- Expanded test helpers:
  - `TestResponse.headers(name) -> Vec<str>` (wire order, repeated `Set-Cookie`), `TestResponse.is_ok()`, and assertion helpers `assert_status`, `assert_text`, `assert_text_contains`, `assert_header`, `assert_header_absent` (using `std.test.Asserts`, automatic in tests).
  - `TestRequest` fluent builder (`header`, `bearer`, `cookie`, `body_text`, `body_bytes`, `json`, `form_text`, `expect_continue`) with `App.call_request`; invalid input returns `400`; shares the 1 MiB in-memory body cap.
  - Linear `TestSession<S>` cookie jar: replays `Set-Cookie` across requests, replaces by name, removes on empty/`Max-Age=0`, capped at 64 cookies; `request`/`get`/`post_json`/`cookie`/`cookie_count`/`close`.
  - Raw socket fixtures `socket_connect`, `socket_exchange`, `socket_exchange_bytes` (1 MiB response cap) for wire tests.
  - `LogCapture.Memory` mock layer providing both `std.Log` and `LogCapture` with bounded `LogRecord` capture (256 records, fields accessible via `LogRecord.field`/`field_count`; spans accepted but not captured).
  - Unit tests in `src/testing_tests.blood`.
- Added documentation: `docs/testing.md` (in-memory helpers, sessions, socket fixtures, service mocks, contract tests), `docs/migration.md` (pure → effectful → direct pkg/http, Express/Hono mapping, escape-hatch Q&A), `docs/examples.md` (example gallery); updated README/public-api/AGENTS links and notes example OpenAPI annotations.
- Added optional `scripts/dev.sh` mtime polling loop (`blood check .` + `blood test .`) outside the runtime package.
- Bumped package version to `0.8.0`; added 12 tests (321 total).

### Verification

- `blood check .`, `blood test .` (**321 tests**: 2 OpenAPI, 1 notes OpenAPI agreement, 3 typed-client/contract/URL, 6 testing helpers), `blood lint .` 0 findings, `scripts/audit.sh` clean.
- `scripts/release_check.sh` green: 32-seed hardening (6 seeded tests), tape fuzz (15,143 and 33,726 cases), Go loadgen tests, Python tooling tests, full real-binary system suite (including static/uploads/ops), 15 microbenchmarks, smoke 78,838 requests/1 s with zero errors (peak RSS 2,568 KiB).
- Shared-host c=16 comparison: Dracula `107,103` goodput/s vs raw Handler `128,088` (83.6%) and pkg/http App `121,886`; p50 `0.120` ms vs raw `0.096` ms; p99 `0.265` vs `0.214` ms. Suite run: plain-c16 `106,835` req/s (83.6% of raw `127,715`); open-loop 20k/40k/60k/75k all zero errors/overload drops.
- Microbenchmarks (release, 5 samples): plain dispatch `1,475` ns, JSON `1,500` ns, 404 `1,441` ns; router static `6.15` ns, param `23.65` ns, wildcard `59.55` ns, miss `12.96` ns.

### Known gaps recorded honestly

- Pure `App<S>` OpenAPI is summary-level only: method/path/summary/success status and pkg/http-derived operationId (Dracula named routes are not custom operationIds; no request/response schemas or parameters inferred from pure handlers). `App.openapi` does not compile/validate routes; rich contracts come from `@derive(http.Api)`.
- Typed clients are compiler-generated by `@derive(http.Api)`; Dracula ships no separate generator CLI or schema runtime. Generated contract OpenAPI is summary-level via `pkg/http`.
- `TestSession` is a simple in-memory cookie jar (name/value, no domain/path/expiry parsing beyond empty/`Max-Age=0`, 64-cookie cap); `LogCapture` ignores spans and drops events past 256 records; socket fixture reads are truncated at 1 MiB and cover cleartext HTTP/1.1 only.
- Existing v0.7 gaps remain: static files Exchange-only with trusted-root TOCTOU caveat; no built-in cookie crypto (`CookieSigner` seam); TLS/HTTP2 proxy-only, no server response compression, deferred per-route body limits and pkg/http `BodyPlan.Spool`.
- cgit origin force-push from the D-033 history date shift remains pending while the Tailscale route is unavailable; GitHub mirror is current.

## v0.7.0 - 2027-01-06

### What changed

- Added `src/request/cookies.blood`: `SameSite`, `CookieOptions` defaults (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`), name/value/path caps (64/4096/512 bytes), `Ctx.cookie(name)`, `Ctx.set_cookie(name, value, options)` appending validated `Set-Cookie` headers, `Ctx.clear_cookie(name, path)`, and the injected `CookieSigner` service seam (`sign`/`verify`). No built-in crypto: Blood `std.crypto`, BLAKE3 and TLS remain pre-alpha/unaudited.
- Added `src/request/caching.blood`: `CacheControl` builder (`public`/`private`/`no-store`/`no-cache`/`must-revalidate`/`immutable`/`max-age`/`s-maxage`), `Ctx.set_etag`, `Ctx.set_last_modified`, `Ctx.set_cache_control`, `Ctx.set_cache_policy`, `Ctx.not_modified` and `Ctx.apply_conditional` (304/412 with pending headers preserved, invalid ETags rejected).
- Added `src/request/form.blood`: bounded `application/x-www-form-urlencoded` (`FormLimits`, `FormData`, `Ctx.form`, `parse_form_body`) and strict in-memory `multipart/form-data` parsing (`MultipartLimits`, `MultipartForm`, `UploadFile`, `Ctx.multipart`, `multipart_boundary`, `parse_multipart_body`, `FormError` with `message`/`ToStatus`). Caps cover fields, parts, headers, header bytes, filenames, per-part bytes and body bytes; malformed boundaries/folded/duplicate headers/filename traversal or header injection fail 400, wrong content type 415 and limits 413. The pure parser creates no temp files.
- Added `src/request/uploads.blood`: linear `TempUpload.create(dir, name, bytes)` with exclusive create (`ReadWriteCreateNew`), `path`, `len` and consuming `cleanup` (removes file; compiler rejects dropped handles) for explicit disk/temp cleanup.
- Added `src/static/static.blood`: `StaticOptions` (`index`, `cache_control`, `symlinks`, `redirect_trailing_slash`, `max_file_bytes` default 16 MiB, `nosniff`, `sniff_content_type`), `StaticSymlinks` (`Forbid`/`WithinRoot`), `static_file` helper and the `StaticFiles` `http.Exchange` layer over `pkg/http` static serving. Gives directory indexes/redirects, ETag/Last-Modified, ranges (206/416), conditional GET/HEAD (304/412), 405 Allow, content sniffing and sanitized cache headers; traversal/encoded dot-slash/NUL/bad-index/symlink escapes return 404.
- Added `examples/static` (StaticFiles server) and `examples/uploads` (multipart parsing + TempUpload spool/cleanup) with tests; extended system harness with `scenario_static` and `scenario_uploads` (including temp-directory emptiness after requests/errors).
- Documented proxy-only TLS/HTTP2 (pkg/http TLS and Blood crypto pre-alpha/unaudited), deferred server response compression (pkg/http has only client decompression/no tested server codec) and deferred per-route body limits on pure `App<S>` (global `Config.max_body` only; Exchange layers may use pkg/http BodyPlan).
- Bumped package version to `0.7.0`; updated README, `docs/public-api.md`, `AGENTS.md`; added 26 tests (309 total).

### Verification

- `blood check .`, `blood test .` (**309 tests**: 6 cookie, 5 caching, 7 form/multipart, 2 TempUpload, 4 static, 1 static example, 1 uploads example), `blood lint .` 0 findings, `scripts/audit.sh` clean.
- `scripts/release_check.sh` green: 32-seed hardening (6 seeded tests), tape fuzz (14,960 and 34,078 cases), Go loadgen tests, Python tooling tests, full real-binary system suite including static and uploads scenarios, 15 microbenchmarks, smoke 79,042 requests/1 s with zero errors (peak RSS 2,348 KiB).
- Shared-host c=16 comparison: Dracula `105,554` goodput/s vs raw Handler `126,540` (83.4%) and pkg/http App `123,034`; p50 `0.121` ms vs raw `0.097` ms; p99 `0.295` vs `0.249` ms. Suite run: plain-c16 `105,513` req/s (83.5% of raw `126,359`); open-loop 20k/40k/60k/75k all zero errors/overload drops.
- Microbenchmarks (release, 5 samples): plain dispatch `1,474` ns, JSON `1,483` ns, 404 `1,421` ns; router static `6.13` ns, param `23.68` ns, wildcard `62.83` ns, miss `12.96` ns.
- Security/limits tests cover static traversal/encoded slash/NUL/bad index/symlink escapes under both policies, file size cap 413, cache header injection, malformed multipart/boundary/folded headers/filename injection, cookie header CRLF/name/value/path injection and malformed-cookie safety, multipart field/header/part/file/body caps, and TempUpload exclusive-create/cleanup.

### Known gaps recorded honestly

- Static files run on the Exchange bridge (`StaticFiles`/`static_file`) because pure handlers cannot call `std.sys.Fs`; `root` must be trusted and pkg/http's documented TOCTOU window for concurrent intermediate-directory symlink swaps remains until `std.sys.Fs` adds handle-relative opens. Static files are buffered with a default 16 MiB cap (413 above it), not streamed.
- Signed/encrypted cookies have no built-in implementation (crypto/TLS pre-alpha, unaudited); `CookieSigner` is an injected service seam for effectful layers or a proxy. TLS/HTTP2 listeners are proxy-only; server response compression is not negotiated because pkg/http has no tested server codec.
- Pure multipart uploads stay in memory under `Config.max_body` + `MultipartLimits` and create no temp files; `TempUpload` provides explicit disk spooling with linear cleanup, but pkg/http `BodyPlan.Spool` does not yet produce `CompletedBody.Spooled`.
- Per-route body limits are not attached to pure `App<S>` routes; `Config.max_body` remains the only pre-body cap (Exchange routes can use pkg/http `RouterBuilder` BodyPlan directly).
- v0.5 pinned-host long-run checks were not re-run for v0.7; the 90% raw-goodput, 2 us p50-delta, 30-minute soak and 10,000-connection checks remain open.

## v0.6.0 - 2027-01-05

### What changed

- Added `src/ops/config.blood`: `OpsConfig` startup settings (`health_interval_ms` 10..60000 default 250, optional `settings_path`), reloadable `OpsRuntime` policy (`access_log`, `request_id`, `metrics`, `trusted_forwarded_hops` 0..8), strict validation (`BuildError.InvalidConfig` before binding), bounded `key=value` settings parser/loader (4 KiB, 32 lines, known keys only, duplicate/malformed values rejected).
- Added `src/ops/health.blood`: `HealthKind`/`HealthStatus` and pluggable `HealthCheck` service with `HealthCheck.Default`; checks run at startup and on `health_interval_ms`, caching generic `/healthz` and `/readyz` responses outside handler dispatch.
- Added `src/ops/metrics.blood`: bounded `MetricsState`/`MetricsSnapshot` (request total, status classes `1xx..5xx`, fixed 13-bucket cumulative latency histogram, in-flight, worker queue depth/overload drops, optional connections, log drops, reload success/failures), text exposition, and shareable `Metrics` service with `Metrics.Memory`/`Metrics.Null` layers.
- Added `src/ops/forwarded.blood`: explicit trusted-hop parsing for `Forwarded` and `X-Forwarded-For/Proto/Host` (combined duplicate headers, hop selection from the right, 2048-byte/16-element caps, strict token/IP/port/proto/host validation, malformed Forwarded values do not fall back). `0` hops ignores all forwarded headers; `pkg/http` exposes no peer address, so trust is static deployment configuration.
- Added `src/ops/serve.blood`: `serve_ops`/`serve_ops_on` over a `pkg/http` public `Reactor` for pure `App<S>`. Reserves `/healthz`, `/readyz` and `/metrics` (GET/HEAD only, `405` + `Allow`, `Cache-Control: no-store`, excluded from metrics/logs); draining flips `/readyz` to `503 not ready (draining)` while `/healthz` stays live; SIGHUP re-reads the settings file without replacing the listener or interrupting in-flight requests; invalid reload keeps the previous runtime, logs a warning and increments `dracula_config_reload_failures_total`; bounded 64-event access-log queue flushed each turn with drop counting; request IDs echo valid `X-Request-Id` or generate `rq-N`; forwarded metadata populated on `Ctx`.
- Added cooperative per-route timeouts: `Route.timeout_ms`, `App.route_timeout(method, pattern, ms) -> bool`, `Ctx.timeout_ms()`/`deadline_ms()`/`timed_out()`; dispatch returns `504 Gateway Timeout` after an overrun when the handler/chain returns. Timing uses one clock read per dispatch and saturating math. Not preemptive.
- Added `src/request/ctx.blood` request metadata readers (`request_id`, `client_ip`, `forwarded_proto`, `forwarded_host`) and timeout readers, populated by `serve_ops`; zero overhead values elsewhere.
- Tightened `Config.validate`: `shards` must be `1..MAX_SHARDS` (`64`) and `max_conns` at least 1.
- Added `src/ops/observed.blood`: `ObservedExchange` (response metrics + reduced access events on `on_send`), `MeteredWorkerLane` (worker queue depth and overload drop counts), and `serve_workers_observed`; `examples/workers` now uses it and exposes `/api/metrics`.
- Added `examples/ops` (file-backed readiness, structured console logs, request IDs, forwarded trust reload, `/metrics`, cooperative timeout) plus example and system coverage; extended workers system scenario with queue depth/drop/status metrics and added `scenario_ops` (startup bad-config rejection, invalid reload ignored, valid reload keeps keep-alive connection, health/readiness transitions, load counters, drain 503/200, restart, access-log redaction/bounds, timeout 504).
- Removed the `silent_catch` lint allowance and replaced all 79 catch-all arms (3 production arms in `src/streaming/websocket.blood` and test arms) with named failure types; `unwired_export` remains the only allowance (public API surface, documented in `AGENTS.md`).
- Bumped package version to `0.6.0`; updated `README.md`, `docs/public-api.md`, `AGENTS.md` and added 25 tests (283 total).

### Verification

- `blood check .`, `blood test .` (**283 tests**: 4 metrics, 5 ops config, 8 forwarded, 3 timeout/cooperative, 2 `serve_ops_on`, 2 ops example, 1 config bounds), `blood lint .` 0 findings, `scripts/audit.sh` clean.
- `scripts/release_check.sh` green: 32-seed hardening, tape fuzz targets (15,201 and 33,590 cases), Go loadgen tests, Python tooling tests, full real-binary system suite (including ops scenarios), 15 microbenchmarks, smoke 69,718 requests/1 s with zero errors.
- Shared-host c=16 comparison: Dracula `90,068` goodput/s vs raw Handler `107,542` (83.8%) and pkg/http App `105,731`; p50 `0.144` ms vs raw `0.115` ms; p99 `0.339` vs `0.270` ms. Suite run: plain-c16 `91,702` req/s (85.2% of raw `107,651`); open-loop 20k/40k/60k/75k all zero errors/overload drops.
- Microbenchmarks (release, 5 samples): plain dispatch `1,487` ns, JSON `1,500` ns, 404 `1,412` ns; router static `6.18` ns, param `24.38` ns, wildcard `63.12` ns, miss `13.15` ns. Release-gate microbench plain `1,470` ns within noise of v0.5 `1,434-1,453` ns.
- System ops evidence: initial health/ready 200, untrusted forwarded headers ignored, trusted hop selects `203.0.113.9`, request IDs echoed/generated, 24-request load counters exact (29 total / 27 2xx / 1 4xx / 1 5xx / histogram 29), readiness follows backing file while liveness stays 200, SIGHUP reload keeps slow in-flight request and keep-alive connection, invalid reload keeps previous policy and increments failure counter, drain serves `/readyz` 503 and `/healthz` 200 while slow request completes, restart healthy, bad startup config exits non-zero, access logs bounded and free of body/query/token secrets, timeout route 504.
- Pinned-host long-run numbers from v0.5 were not re-run for v0.6 (dispatch/serve path benchmark unchanged within noise); the 90% raw-goodput, 2 us p50-delta and 30-minute soak targets remain open.

### Known gaps recorded honestly

- Route timeouts are cooperative only: pkg/http has no running-handler cancellation or preemption, so a blocking handler still holds the reactor until it returns; worker response timeout/cancellation remains upstream.
- Forwarded trust is a configured hop count, not peer-IP verification; pkg/http exposes no peer address, TLS/scheme or public active-connection count, so `MetricsSnapshot.connections` stays unset unless a caller supplies it and forwarded headers from untrusted networks rely on `0` hops or external network restrictions.
- Parser/body/accept refusals handled before the handler or Exchange hook are invisible to Dracula metrics and access logs; logs/metrics cover dispatched/exchange-produced responses.
- Pure single-reactor `serve_ops` brackets dispatch with in-flight 1/0, so `/metrics` on the same reactor normally reports 0 in-flight; health checks run synchronously on the reactor turn and must stay bounded.
- Reload covers only `OpsRuntime` policy; listener, limits, health interval and settings path require restart. `serve_ops` is separate from `serve`/`serve_effectful`/`serve_streaming`, has no multi-process sharded ops mode, and ships text exposition only (no hosted dashboard or OpenTelemetry SDK).
- Host `ulimit -n` (4096) still blocks 10,000-connection checks; v0.5 pinned soak (`600 s`, RSS 2,472-2,488 KiB, fds 6-70) and 120% overload recovery (101.0% of baseline) remain the long-run reference. The 90% raw-goodput, 2 us p50-delta and 30-minute soak targets remain missed.

## v0.5.0 - 2027-01-04

### What changed

- Added `src/workers/workers.blood`: `WorkerConfig` (workers=0 auto, max_in_flight=64, retry_after_secs=Some(1), max_response_bytes=0 -> pkg/http 16 MiB), `WorkerConfig.default`/`to_http`, `open_worker_pool` mapping `WorkerLimitExceeded` to `BuildError.WorkerLimitExceeded`, plus `serve_workers`/`serve_workers_on` over `pkg/http` `Exchange`/`WorkerPool` with queue-cap `503 Service Unavailable` + optional `Retry-After`, `BodyPlan.Worker` routes, response byte caps, shared-state rules (`WorkerHandler` is `shareable`; shared mutable state uses explicit synchronized services; Exchange hooks stay on the reactor) and pool lifecycle/drain.
- Added `examples/workers`: blocking `/api/work` worker beside inline `/api/inline`, shared `WorkStats` service, `503` + `Retry-After: 3`, body cap 1024, response cap 4096, queue/overload/drain system coverage and tests.
- Added `Config.shards: u64 = 1` and `Config.validate` (`shards == 0` fails `BuildError.InvalidConfig`) on all serve entry points.
- Added `src/workers/shards.blood`: `serve_shards`, `serve_shards_until` and `serve_shards_on` over `pkg/http` `listen_shards`/`Reactor` with per-shard `App<S>` construction, route prevalidation before binding, SO_REUSEPORT listeners, shared stop flag, SIGINT/SIGTERM watcher polling and pre-task signal-mask inheritance; no drain/reload/readiness handle for pure shards and no generic sharded Exchange helper.
- Added `examples/shards`: four independent per-shard `App<ShardState>` apps behind one port plus system scenario and example test.
- Added `examples/supervisor`: `example.supervisor` process supervisor + `example.supervisor_server` SO_REUSEPORT worker server with pid-probe readiness (before bind/rolling), crash restart backoff 100 ms doubling to 5 s, SIGHUP rolling restart (start replacement, confirm pid, SIGTERM old), retire-set reap and SIGTERM cleanup; backoff unit test and system scenario (continuous probes during SIGKILL/SIGHUP, stable fds, all pids reaped, exit 0).
- Fixed streaming/worker signal watchers to include SIGHUP alongside SIGINT/SIGTERM so pkg/http `BoundServer` reload triggers instead of default SIGHUP termination; system streaming scenario verifies serving after SIGHUP.
- Added `bench/longrun.py`: pinned-host idle keep-alive, 10-minute soak with per-second RSS/fd sampling, and 120% offered-load recovery checks writing raw JSON.
- Added `.Env` capability to `package.blood` for supervisor/server argument reads; bumped version to `0.5.0`; updated README, `docs/public-api.md`, `AGENTS.md`.

### Verification

- `blood check .`, `blood test .` (**258 tests**, 10 new: config validation, worker pool lifecycle, 3 shard tests, shard example, supervisor backoff plus existing), `blood lint .` 0 findings, `scripts/audit.sh` clean.
- `scripts/release_check.sh` green: 32-seed hardening, tape fuzz seeds, Go loadgen tests, Python tooling tests, full system suite (workers inline `0.6 ms` + drain reply, shards 4 ids, supervisor fds=4/pids=5, streaming SIGHUP + drain, short soak 19,964 requests RSS 2,476->2,480 KiB), 15 microbenchmarks, smoke 70,497 requests/1 s zero errors RSS 2,344 KiB.
- Shared-host c=16 comparison: Dracula 89,713 goodput/s vs raw Handler 108,384 (82.8%) and pkg/http App 105,646; p50 0.143 ms vs raw 0.115 ms; p99 0.361 ms vs 0.249 ms. Open-loop 20k/40k/60k/75k offered all zero errors/overload drops. Microbench plain dispatch 1,434 ns; router static 6.15 ns, param 23.72 ns, wildcard 60.10 ns, miss 12.97 ns.
- Pinned host (server core 0, client core 2): 1,000 idle keep-alive RSS 2,888 KiB (baseline 2,464), fds 6->1,006->6 after close, flat over 15 s. 600 s soak at 70% of 32,928 pinned c16 peak (23,049 offered req/s): 13,816,016/13,829,663 delivered (99.90%), RSS 2,472-2,488 KiB, fds 6-70, server alive/exit 0; 13,647 (0.099%) client-side loadgen scheduler overload drops (strict zero-drop wording partial). 120% overload offered 44,512: delivered 32,375 goodput/s with 121,253 client overload drops, p99 13.327 ms; recovery 37,468 goodput/s (101.0% of 37,094 baseline), server alive/exit 0.
- Binary sizes: benchmark fixtures 780,640-993,632 bytes (763-970 KiB); examples 633,184-1,587,552 bytes; streaming example 1.51 MiB (about 14 KiB over 1.5 MiB target in this build).

### Known gaps recorded honestly

- pkg/http exposes no per-response worker timeout or cancellation of a running `WorkerHandler.handle`; pool close cancels queued jobs and waits for started handlers. Dracula deliberately ships no fake timeout/cancellation.
- Pure `App<S>` shards have no graceful drain, reload or readiness handle and cannot use `SseHub`/`WorkerLane`/`Ticker`/`PipeLane`; effectful/streaming multi-core serving uses separate processes. Blood services are monomorphic, so no generic sharded Exchange/http.App helper.
- Supervisor process model depends on POSIX `SO_REUSEPORT`; Windows is unsupported. Listener descriptors are `SOCK_CLOEXEC`, so children bind the same port themselves.
- Host `ulimit -n` is 4096; 10,000-connection checks are not runnable here. 30-minute soak and repeated pinned-core runs remain for v0.9. The 90% raw-goodput and 2 us p50-delta targets remain missed.
- Soak strict zero-error target partial due to 0.099% loadgen scheduler overload drops; all delivered server responses were 200 and RSS/fds stayed flat.

## v0.4.0 - 2027-01-03

### What changed

- Added streaming bridge helpers over `pkg/http` `http.Exchange`: `serve_streaming`, `serve_streaming_on` and `call_streaming` with Dracula `Config` mapping, SIGINT/SIGTERM drain, route-conflict mapping to `BuildError`, and loopback/reuseport bind.
- Added `sse_config` defaults (256 KiB queue, 15 s heartbeat, 30 s write timeout) and `sse_retry` formatting helper; documented live `Outcome.Sse` + `SseHub` fan-out, bounded queues, overflow close, and cleanup.
- Added `websocket_accept(req) -> Option<ResponseHead>` for RFC 6455 handshake validation and 101 head construction, using `Outcome.Upgrade` + `on_upgrade` handoff with pkg/http `DetachedConn`/`Duplex`/frame codec.
- Added `examples/streaming`: `/api` group, auth wrapper layer, chunked Pull `/chunks`, live SSE `/events` + `/notify`/`/notify-big`, subscriber cleanup, and WebSocket handshake/echo `/ws`.
- Added real-binary streaming system scenario: auth 401, chunked body, SSE event/id delivery + disconnect cleanup, slow-client queue overflow (`Request` queue 4 KiB vs 16 KiB frame; RSS 3,008 KiB), WebSocket 101/echo/unauthorized rejection, and SIGTERM drain with an open SSE stream.
- Added 7 tests (6 streaming helper tests + 1 streaming example in-memory test).

### Known gaps recorded honestly

- Live streaming request bodies remain blocked on pkg/http wiring `BodyPlan.Pipe`/live `BodyIO` above raw `Conn`; global `Config.max_body`/chunked caps still apply.
- `sse_retry` formatting exists, but pkg/http `SseFrame`/`SseWriter` expose no retry field; Exchange `Outcome.Sse` cannot emit `retry:` automatically yet.
- WebSocket delivery is handshake + detached frame handoff (example echoes one early frame); persistent session loop, fragmentation, client masking enforcement, ping/pong, close handshake and WS idle limits remain user code in v0.4.
- TLS upgrades return 501 in pkg/http Exchange; cleartext HTTP/1.1 only.

### Verification

- `blood check .`, `blood test .` (248 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go/Python tests, full system suite including streaming scenario, microbenchmarks, load smoke.

## v0.3.0 - 2027-01-02

### What changed

- Added route groups: `App.group(prefix, |mut g| ...)` with prefix joining, `Group` route helpers, group middleware, group `route_use`, group custom handlers and group named routes.
- Added route-scoped middleware via `App.use_route(method, full_pattern, mw)` and `Group.route_use(method, relative_pattern, mw)`, with bounds of 16 global + 8 group + 8 route (32-slot `Next` table).
- Added app- and group-level custom `not_found`, `method_not_allowed` and `error` handlers; defaults stay unchanged when unset, custom 405 keeps `Allow` and exposes `Ctx.allow()`, error handler runs once on final 500 after middleware.
- Added named routes (`route_named`/`get_named`/etc.) and reverse lookup `App.url(name, params)` with strict capture counts and percent-encoding; duplicate names fail with `BuildError.DuplicateRouteName`.
- Enriched route-conflict diagnostics with group prefix, method, full pattern and conflicting route pattern.
- Refactored `examples/notes/notes.blood` onto a `/notes` group with named routes and `examples/auth/auth.blood` onto a `/secret` group with group-scoped bearer middleware.
- Updated system auth scenario for group-scoped middleware and notes tests for named reverse lookup.

### Verification

- `blood check .`, `blood test .` (241 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go/Python tooling tests, full system suite including notes/auth/notes_effect, microbenchmarks and load smoke.

## v0.2.0 - 2027-01-01

### What changed

- Added `dracula.serve_effectful`, `dracula.serve_effectful_on` and `dracula.call_effectful` over `pkg/http` `http.App` services, preserving Dracula `Config`, SIGINT/SIGTERM drain, `BuildError` route-conflict mapping and `TestResponse`.
- Added the `examples/notes_effect` file-backed notes API using `@derive(http.Api)`, a `NoteStore` service layer with `needs { std.sys.Fs }`, a mock-store test, a MemFs persistence test and a wrapping auth `http.App` layer.
- Added route-conflict, malformed-target, real-socket cancellation and system scenarios for the effectful path.
- Reorganized the repository: `src/app/`, `src/request/`, `src/effectful/`, `src/tests/{app,socket}/`, `examples/<name>/`, `bench/fixtures/`.
- Kept the pure `App<S>` API and dispatch path unchanged.

### Verification

- `blood check .`, `blood test .` (221 tests), `blood lint .` (0 findings), `scripts/audit.sh`.
- `scripts/release_check.sh`: seeded hardening, fuzz seeds, Go loadgen tests, Python tooling tests, full system suite including `notes_effect` over real sockets, microbenchmarks and load smoke.
- `notes_effect` system scenario: empty list, create 201, fetch 200, missing 404, blank 400, bad JSON 422, method 405 with Allow, graceful SIGTERM exit 0.

## v0.1.0 - 2026-12-31

Tag: `v0.1.0` on `main`.
Repository: `git@git.shizain.me:dracula.git`.
Commit count: **190** (4 bootstrap + 12 core + 21 server + 35 ergonomics + 36 hardening + 42 benchmarks + 31 polish + 1 open-loop fix + 7 merges + 1 repository docs commit).

### What ships

Dracula is a small web framework for Blood built over `pkg/http`'s low-level HTTP/1.1 handler shell, router, request wrapper, response writer, deadlines and graceful drain.

Included:

- `dracula.App<S>` with `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `route`, `use`, `finish`, `call`, `close`.
- `dracula.Ctx<S>` request readers: `param`, `param_u64`, `query`, `query_u64`, `header`, `bearer`, `body_bytes`, `body_text`, `body_json`, `method`, `pattern`, `path`, `now_ms` and shared `state`.
- Response writers: `text`, `html`, `json`, `bytes`, `empty`, `no_content`, `redirect`, `redirect_permanent`, `set_header`, `add_header`, `wrap`.
- Onion middleware `fn(mut Ctx<S>, move Next<S>)`, fixed cap of 16, 404/405 wrapped by middleware.
- Shared state through `Shared<Mutex<S>>`; `Ctx.wrap(try helper(mut c))` error-to-status mapping with `ToStatus`.
- Pooled request buffers: 64 buffers max, 8 KiB pooled capacity cap, larger uploads freed.
- `serve`, `serve_with`, `serve_on` with signal drain, scoped cancellation, loopback default bind, reuseport option, configurable limits.
- Examples: hello, notes JSON CRUD, bearer auth, single-connection capped server; all covered by in-memory and system tests.
- `pkg/http` remains the documented path for effectful handlers, typed `@derive(http.Api)`, streaming, SSE, WebSockets, HTTP/2, TLS, worker offload and OpenAPI.

### Verification

Full gate at release (`scripts/release_check.sh` on `main`):

- `blood check .` passed.
- `blood lint .` clean under the documented allow list (`unwired_export`, `silent_catch`).
- `scripts/audit.sh` clean.
- `blood test .` 213 selected tests passed.
- Seeded hardening pass with 32 seeds passed.
- Tape fuzz target passed 11k+ generated cases in the check; separate fuzz runs executed 36k+ cases for loadgen parsing without failures.
- System suite passed: hello, notes CRUD, auth, raw wire limits, 5 s drain deadline, 640-request concurrency smoke, Expect/HEAD, startup failure and restart, connection cap, body limits, SIGINT, short soak (20,962 requests, RSS 2,324 KiB to 2,328 KiB).
- Go loadgen tests and fuzz seed corpus passed.
- Python tooling tests passed.
- Microbenchmark and smoke benchmark runs passed.

### Measured results (this host)

- Closed-loop c=16, 2 s, keep-alive, plaintext: Dracula 91,044 req/s, raw `pkg/http` Handler 108,082 req/s, `pkg/http` App serving 106,370 req/s. Dracula reached about 84% of raw Handler and about 86% of App serving.
- p50 at c=16: Dracula 0.142 ms, raw 0.115 ms, App 0.142 ms.
- Open-loop offered rates 20k, 40k, 60k, 75k req/s all achieved with zero errors and zero overload drops (75k achieved 74,989 goodput/s, p99 0.301 ms).
- Router match: 6.2 ns static, 23.8 ns param, 60.5 ns wildcard, 13.7 ns miss, 9.4 ns last of 20 static routes.
- Full in-memory plain dispatch: 1.42 us median. Steady-state dispatch performs zero heap allocations across 32 repeated calls once buffers are pooled.
- Release fixture binary sizes: 763 KiB (raw baseline) to 971 KiB (App baseline); hello example 899 KiB.
- Short soak: 19,361 to 20,962 keep-alive requests in 3 s, RSS flat within 4 KiB.

Targets missed or partial:

- 90% of raw Handler goodput missed (about 84% to 85% measured across runs).
- 2 us p50 overhead target missed under load because loopback scheduling and client work add roughly 27 us to p50; in-process dispatch total is 1.42 us.
- 1,000 idle connection RSS, 10-minute soak, and 120% overload host run were not executed as specified. The unit/system evidence covers smaller equivalents.

### Known limits

- Handlers are pure fn pointers and cannot call host services directly. Effectful work uses setup in `main`, state, or `pkg/http` layers.
- v0.1 serves cleartext HTTP/1.1 from one reactor thread per process. TLS and HTTP/2 stay outside.
- Per-route body limits are unavailable on the raw `Handler` path; one global `max_body` applies.
- Runtime traps exit status 101 and skip drain. Run the server under a supervisor.
- `Next.run` is one-shot by convention; calling it twice runs the tail twice.
- `App` is linear; use `defer App.close(move app)` in tests before calls that can fail, or pass it to `serve`.
- Custom 404/405 handlers, route groups, cookies, static files, SSE and reload wait for later releases.

### Migration and escape hatches

- Use `c.res = http.Response...` when adding the `http` dependency directly.
- Move to `@derive(http.Api)` when you need typed clients, OpenAPI, service-backed handlers, or streaming.
- Use `pkg/http`'s `BoundServer`, `Exchange`, `WorkerPool`, `SseHub`, or `H2Socket` for advanced lifecycle and protocol needs.

### Follow-ups

The next high-value items are an effectful handler bridge, worker/multi-process serving, custom error handlers and groups, then the unexecuted long-run measurements (1,000 idle connections, 10-minute soak, 120% overload) on a pinned 1 to 2 vCPU host.
