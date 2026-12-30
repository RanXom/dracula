#!/bin/sh
# Build loadgen and the plain fixture, then run one short closed-loop smoke case.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
tmp="${TMPDIR:-/tmp}/dracula-bench-smoke"
mkdir -p "$tmp"
blood build bench.plain.main --release -o "$tmp/plain" >/dev/null
(cd bench/loadgen && go build -o "$tmp/loadgen" .)
python3 bench/run_case.py --label smoke --fixture-bin "$tmp/plain" --loadgen "$tmp/loadgen" --path /plain -- -mode closed -c 4 -duration 1s -warmup 200ms
