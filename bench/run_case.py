#!/usr/bin/env python3
"""Build a benchmark fixture, serve it, and drive loadgen against it.

Examples:
  bench/run_case.py --entry bench.plain.main --label plain --path /plain -- -mode closed -c 16 -duration 5s
  bench/run_case.py --entry bench.json.main --label json --path /json -- -mode open -rate 5000 -c 32 -duration 10s -json
Extra arguments after -- are passed to loadgen. The server is stopped with SIGTERM.
"""
import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def env_with_jobs():
    env = os.environ.copy()
    env.setdefault("BLOOD_JOBS", "4")
    env.setdefault("BLOOD_THREADS", "4")
    env.setdefault("MAKEFLAGS", "-j4")
    env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "4")
    env.setdefault("GOMAXPROCS", "4")
    return env


def build_loadgen(out):
    cmd = ["go", "build", "-o", str(out), "."]
    res = subprocess.run(cmd, cwd=ROOT / "bench" / "loadgen", env=env_with_jobs(), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"loadgen build failed:\n{res.stdout}\n{res.stderr}")


def build_fixture(entry, out):
    cmd = ["blood", "build", entry, "--release", "-o", str(out)]
    res = subprocess.run(cmd, cwd=ROOT, env=env_with_jobs(), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"fixture build failed for {entry}:\n{res.stdout}\n{res.stderr}")


def wait_port(port, proc, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate()
            raise RuntimeError(f"server exited early rc={proc.returncode}: {out} {err}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("server did not open its port in time")


def stop_server(proc, timeout=8.0):
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        raise RuntimeError("server did not stop after SIGTERM")
    return proc.returncode, out, err


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entry", default="", help="Blood entry, for example bench.plain.main")
    parser.add_argument("--label", required=True)
    parser.add_argument("--path", default="/plain", help="request path for the target URL")
    parser.add_argument("--url", default="", help="full URL; overrides --path")
    parser.add_argument("--port", type=int, default=8080, help="wait for this port before running")
    parser.add_argument("--bin-dir", default="", help="directory for built binaries (default: temp dir)")
    parser.add_argument("--loadgen", default="", help="existing loadgen binary to reuse")
    parser.add_argument("--fixture-bin", default="", help="existing fixture binary to reuse")
    parser.add_argument("--keep", action="store_true", help="keep built binaries in --bin-dir")
    args, extra = parser.parse_known_args()
    if extra and extra[0] == "--":
        extra = extra[1:]
    elif extra:
        parser.error(f"unexpected arguments: {extra}")

    bin_dir = Path(args.bin_dir) if args.bin_dir else Path(tempfile.mkdtemp(prefix="dracula-bench-"))
    bin_dir.mkdir(parents=True, exist_ok=True)
    cleanup = not args.keep
    try:
        loadgen = Path(args.loadgen) if args.loadgen else bin_dir / "loadgen"
        if not args.loadgen:
            build_loadgen(loadgen)
        if args.fixture_bin:
            fixture = Path(args.fixture_bin)
        else:
            if not args.entry:
                parser.error("--entry is required unless --fixture-bin is given")
            fixture = bin_dir / args.entry.replace(".", "-")
            build_fixture(args.entry, fixture)
        proc = subprocess.Popen([str(fixture)], cwd=bin_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            wait_port(args.port, proc)
            url = args.url or f"http://127.0.0.1:{args.port}{args.path}"
            cmd = [str(loadgen), "-url", url, "-label", args.label, "-pid", str(proc.pid)] + extra
            print("+", " ".join(cmd), file=sys.stderr)
            res = subprocess.run(cmd, env=env_with_jobs(), capture_output=True, text=True)
            if res.returncode != 0:
                _, err = stop_server(proc)
                raise RuntimeError(f"loadgen failed rc={res.returncode}:\n{res.stdout}\n{res.stderr}\nserver stderr:\n{err}")
            print(res.stdout, end="")
        finally:
            rc, out, err = stop_server(proc)
            if rc != 0:
                print(f"server exit rc={rc}: {out} {err}", file=sys.stderr)
    finally:
        if cleanup:
            shutil.rmtree(bin_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"run_case: {exc}", file=sys.stderr)
        sys.exit(1)
