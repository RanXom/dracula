#!/bin/sh
# Optional developer watch loop outside the runtime package: rerun check and tests when sources change.
set -eu
cd "$(dirname "$0")/.."
export BLOOD_JOBS="${BLOOD_JOBS:-4}"
export BLOOD_THREADS="${BLOOD_THREADS:-4}"
export MAKEFLAGS="${MAKEFLAGS:--j4}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export GOMAXPROCS="${GOMAXPROCS:-4}"
stamp="$(mktemp "${TMPDIR:-/tmp}/dracula-dev.XXXXXX")"
trap 'rm -f "$stamp"' EXIT HUP INT TERM
while :; do
    touch "$stamp"
    if blood check . && blood test .; then
        printf '\n[dev] green; waiting for changes\n'
    else
        printf '\n[dev] check/test failed; waiting for changes\n' >&2
    fi
    while :; do
        if find src examples tests package.blood package.lock -newer "$stamp" -print -quit 2>/dev/null | grep -q .; then
            break
        fi
        sleep 1
    done
done
