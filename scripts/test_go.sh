#!/bin/sh
# Run Go loadgen tests with bounded workers.
set -eu
cd "$(dirname "$0")/../bench/loadgen"
export GOMAXPROCS="${GOMAXPROCS:-4}"
go test ./...
