# Dracula repository guide

Dracula is a small web framework written in Blood (`package.blood` + `.blood` files).
The plan, research and decision log live outside this repository in `/home/ranxom/dev/Projects/dracula-docs`.

## Language and tools

- Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for topics.
- `blood check .` and `blood test .` auto-sync disk edits. `blood lint .` runs the lint rules allowed by `blood-lint.json`.
- Keep compiler and test workers bounded: `BLOOD_JOBS=4 BLOOD_THREADS=4 MAKEFLAGS=-j4 GOMAXPROCS=4` (the scripts default to this).
- `blood test` targets that need sockets use `std.sys.Net.Live`/`PoolTasks`; see `src/socket_tests.blood`.

## Layout

- `src/` - library modules and sibling `*_tests.blood` files. Public API lives under namespace `dracula`.
- `examples/` - hello, notes, auth and capped examples. Each has a `main` entry (`example.<name>.main`).
- `bench/` - Blood microbenchmarks and fixtures, Go loadgen in `bench/loadgen`, Python runners (`run_case.py`, `run_suite.py`, `compare.py`, `report.py`).
- `tests/system/run.py` - builds examples and runs real-binary system scenarios.
- `scripts/check.sh`, `scripts/system.sh`, `scripts/hardening.sh`, `scripts/audit.sh`, `scripts/bench.sh`, `scripts/release_check.sh` - common gates.

## Workflow

- TDD: add a failing test, implement, run focused test, then `blood check .` and `blood test .` before committing.
- Branches are long-lived per feature, merged by PR, never deleted. Commit timestamps follow the approved schedule; use `dracula-docs` tooling for pacing.
- No prose documentation inside the repo; write it in `dracula-docs` instead. Code comments explain contracts in one or two sentences.
