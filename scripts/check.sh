#!/bin/sh
# Run the inner-loop verification for the package.
# Worker counts default to 4 so builds and tests leave CPU for other work.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
blood check .
blood test .
if [ "${1:-}" = "--full" ]; then
    blood lint .
    python3 tests/system/run.py
fi
