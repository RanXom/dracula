#!/bin/sh
# Full pre-release gate: static checks, tests, hardening, system, tools and benchmark smoke.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
blood check .
blood lint .
./scripts/audit.sh
blood test .
./scripts/hardening.sh
./scripts/system.sh
./scripts/test_go.sh
./scripts/test_python.sh
./scripts/bench.sh
