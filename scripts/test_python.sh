#!/bin/sh
# Run the Python benchmark tooling tests with bounded workers.
set -eu
cd "$(dirname "$0")/.."
export GOMAXPROCS="${GOMAXPROCS:-4}"
python3 bench/test_report.py
python3 bench/test_tools.py
