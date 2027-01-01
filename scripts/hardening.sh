#!/bin/sh
# Run seeded property tests and a short fuzz pass with bounded worker counts.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
./scripts/audit.sh
blood test . --seeds 0:32
blood test src/tests/app/property_tests.blood --fuzz 2s
