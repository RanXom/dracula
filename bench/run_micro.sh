#!/bin/sh
# Run all Dracula microbenchmarks and save the table.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
samples="${SAMPLES:-3}"
out="${1:-/tmp/dracula-microbench.txt}"
blood bench -k bench_ --samples "$samples" | tee "$out"
