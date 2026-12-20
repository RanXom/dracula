#!/bin/sh
# Run the benchmark smoke checks with bounded workers. Full suites use bench/run_suite.py.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
./bench/run_micro.sh /tmp/dracula-microbench.txt
./bench/smoke.sh
