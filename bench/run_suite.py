#!/usr/bin/env python3
"""Run a matrix of Dracula benchmark cases and save raw JSON summaries.

Usage:
  bench/run_suite.py --out-dir /tmp/dracula-bench-raw --duration 2s --warmup 500ms
  bench/report.py --title "Dracula benchmark" /tmp/dracula-bench-raw/*.json > report.md
The suite builds all fixtures and loadgen once into --bin-dir, then runs them one at a time on 127.0.0.1:8080.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FIXTURES = {
    "bench.plain": "bench.plain",
    "bench.json": "bench.json",
    "bench.param": "bench.param",
    "bench.mw": "bench.mw",
    "bench.large": "bench.large",
    "bench.raw": "bench.raw",
    "bench.appa": "bench.appa",
}

CLOSED_CASES = [
    ("plain-c16", "bench.plain", "/plain"),
    ("plain-c1", "bench.plain", "/plain"),
    ("plain-c64", "bench.plain", "/plain"),
    ("raw-c16", "bench.raw", "/plain"),
    ("appa-c16", "bench.appa", "/plain"),
    ("json-c16", "bench.json", "/json"),
    ("param-c16", "bench.param", "/users/42"),
    ("mw-c16", "bench.mw", "/plain"),
    ("large4k-c16", "bench.large", "/4k"),
    ("large64k-c16", "bench.large", "/64k"),
    ("notfound-c16", "bench.plain", "/missing"),
]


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
        raise RuntimeError(f"command failed: {' '.join(map(str, cmd))}\n{res.stdout}\n{res.stderr}")
    return res


def build_all(bin_dir):
    bin_dir.mkdir(parents=True, exist_ok=True)
    loadgen = bin_dir / "loadgen"
    run_checked(["go", "build", "-o", str(loadgen), "."], cwd=ROOT / "bench" / "loadgen")
    bins = {}
    for entry, name in FIXTURES.items():
        out = bin_dir / name
        run_checked(["blood", "build", entry + ".main", "--release", "-o", str(out)])
        bins[entry] = out
    return loadgen, bins


def concurrency_for(label):
    if label.endswith("-c1"):
        return 1
    if label.endswith("-c64"):
        return 64
    return 16


def run_closed(out_dir, loadgen, bins, duration, warmup):
    results = []
    for label, entry, path in CLOSED_CASES:
        out_file = out_dir / f"{label}.json"
        extra = ["-mode", "closed", "-c", str(concurrency_for(label)), "-duration", duration, "-warmup", warmup, "-json"]
        cmd = [sys.executable, str(ROOT / "bench" / "run_case.py"), "--label", label,
               "--fixture-bin", str(bins[entry]), "--loadgen", str(loadgen), "--path", path, "--"] + extra
        res = run_checked(cmd)
        out_file.write_text(res.stdout, encoding="utf-8")
        data = json.loads(res.stdout)
        print(f"{label}: rps={data['rps']:.0f} goodput={data['goodput']} errors={data['errors']} p99_ms={data['p99_ns']/1e6:.3f}")
        results.append(out_file)
    return results


def run_open(out_dir, loadgen, bins, duration, warmup, rates):
    results = []
    for rate in rates:
        label = f"plain-open-r{rate}"
        out_file = out_dir / f"{label}.json"
        extra = ["-mode", "open", "-rate", str(rate), "-c", "64", "-duration", duration, "-warmup", warmup, "-json"]
        cmd = [sys.executable, str(ROOT / "bench" / "run_case.py"), "--label", label,
               "--fixture-bin", str(bins["bench.plain"]), "--loadgen", str(loadgen), "--path", "/plain", "--"] + extra
        res = run_checked(cmd)
        out_file.write_text(res.stdout, encoding="utf-8")
        data = json.loads(res.stdout)
        print(f"{label}: goodput_rps={data['goodput_rps']:.0f} errors={data['errors']} overload={data.get('error_classes', {}).get('overload', 0)} p99_ms={data['p99_ns']/1e6:.3f}")
        results.append(out_file)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--bin-dir", default="")
    parser.add_argument("--duration", default="2s")
    parser.add_argument("--warmup", default="500ms")
    parser.add_argument("--rates", default="20000,40000,60000", help="comma-separated open-loop rates")
    parser.add_argument("--closed-only", action="store_true")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = Path(args.bin_dir) if args.bin_dir else out_dir / "bin"
    loadgen, bins = build_all(bin_dir)
    files = run_closed(out_dir, loadgen, bins, args.duration, args.warmup)
    if not args.closed_only:
        rates = [int(r) for r in args.rates.split(",") if r]
        files += run_open(out_dir, loadgen, bins, args.duration, args.warmup, rates)
    print(f"wrote {len(files)} summaries to {out_dir}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"run_suite: {exc}", file=sys.stderr)
        sys.exit(1)
