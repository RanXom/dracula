#!/bin/sh
# Run the inner-loop verification for the package.
set -eu
cd "$(dirname "$0")/.."
blood check .
blood test .
if [ "${1:-}" = "--full" ]; then
    blood lint .
fi
