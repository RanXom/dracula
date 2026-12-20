#!/usr/bin/env python3
"""Compare Dracula, raw pkg/http Handler and pkg/http App serving under one load.

Example:
  bench/compare.py --duration 2s --warmup 500ms --concurrency 16
It builds the three fixtures and loadgen, runs each in turn on 127.0.0.1:8080,
and prints goodput ratios against the raw Handler baseline.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = [("dracula", "bench.plain", "/plain"), ("raw", "bench.raw", "/plain"), ("appa", "bench.appa", "/plain")]


def env_with_jobs():
    env = os.environ.copy()
    env.setdefault("BLOOD_JOBS", "4")
    env.setdefault("BLOOD_THREADS", "4")
    env.setdefault("MAKEFLAGS", "-j4")
    env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "4")
    env.setdefault("GOMAXPROCS", "4")
    return env


def run_checked(cmd, cwd=ROOT):
    res = subprocess.run(cmd, cwd=cwd, env=env_with_jobs(), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{res.stdout}\n{res.stderr}")
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duration", default="2s")
    ap.add_argument("--warmup", default="500ms")
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--bin-dir", default="")
    args = ap.parse_args()
    bin_dir = Path(args.bin_dir) if args.bin_dir else Path(tempfile.mkdtemp(prefix="dracula-compare-"))
    bin_dir.mkdir(parents=True, exist_ok=True)
    loadgen = bin_dir / "loadgen"
    run_checked(["go", "build", "-o", str(loadgen), "."], cwd=ROOT / "bench" / "loadgen")
    results = {}
    for label, entry, path in CASES:
        fixture = bin_dir / entry.replace(".", "-")
        run_checked(["blood", "build", entry + ".main", "--release", "-o", str(fixture)])
        cmd = [sys.executable, str(ROOT / "bench" / "run_case.py"), "--label", label,
               "--fixture-bin", str(fixture), "--loadgen", str(loadgen), "--path", path, "--",
               "-mode", "closed", "-c", str(args.concurrency), "-duration", args.duration,
               "-warmup", args.warmup, "-json"]
        res = run_checked(cmd)
        results[label] = json.loads(res.stdout)
    raw_rps = results["raw"]["goodput_rps"] or 1.0
    print(f"{'case':<8} {'goodput_rps':>12} {'vs_raw':>8} {'p50_ms':>8} {'p99_ms':>8} {'errors':>7}")
    for label, _, _ in CASES:
        d = results[label]
        print(f"{label:<8} {d['goodput_rps']:>12.0f} {d['goodput_rps'] / raw_rps:>8.3f} {d['p50_ns']/1e6:>8.3f} {d['p99_ns']/1e6:>8.3f} {d['errors']:>7}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"compare: {exc}", file=sys.stderr)
        sys.exit(1)
