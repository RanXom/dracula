#!/bin/sh
# Static guards for risky patterns in shipped Blood sources.
set -eu
cd "$(dirname "$0")/.."
fail=0
if grep -RInE '\bdbg\(' src examples --include='*.blood'; then
    echo "audit: dbg() found in shipped sources" >&2
    fail=1
fi
if grep -RInE '\bstd\.Map\b|\bstd\.Set\b|\bMap\.new\b|\bSet\.new\b' src examples --include='*.blood'; then
    echo "audit: unseeded Map or Set found in shipped sources" >&2
    fail=1
fi
if grep -RInE 'TODO|FIXME|HACK' src examples --include='*.blood'; then
    echo "audit: unresolved marker found in shipped sources" >&2
    fail=1
fi
if [ "$fail" -ne 0 ]; then
    exit 1
fi
echo "audit: clean"
