#!/usr/bin/env python3
"""Pinned-host long-run checks for v0.5: idle keep-alive RSS, soak with fd sampling,
and 120% offered-load recovery.

The bench.plain fixture binds 127.0.0.1:8080. Server runs on --server-core; loadgen runs on
--client-core with taskset when available. Raw samples and loadgen summaries are written to
--out-dir.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 8080
URL = f"http://{HOST}:{PORT}/plain"


def env_with_jobs():
    env = os.environ.copy()
    env.setdefault("BLOOD_JOBS", "4")
    env.setdefault("BLOOD_THREADS", "4")
    env.setdefault("MAKEFLAGS", "-j4")
    env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "4")
    env.setdefault("GOMAXPROCS", "4")
    return env


def run_checked(cmd, cwd=ROOT, timeout=120):
    res = subprocess.run(cmd, cwd=cwd, env=env_with_jobs(), capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"command failed ({res.returncode}): {' '.join(map(str, cmd))}\n{res.stdout}\n{res.stderr}")
    return res


def build_bins(bin_dir):
    bin_dir.mkdir(parents=True, exist_ok=True)
    plain = bin_dir / "plain"
    loadgen = bin_dir / "loadgen"
    if not plain.exists():
        run_checked(["blood", "build", "bench.plain.main", "--release", "-o", str(plain)])
    if not loadgen.exists():
        run_checked(["go", "build", "-o", str(loadgen), "."], cwd=ROOT / "bench" / "loadgen")
    return plain, loadgen


def pinned(core, argv):
    if shutil.which("taskset"):
        return ["taskset", "-c", str(core)] + argv
    return argv


def proc_sample(pid):
    out = {"rss_kb": None, "fds": None}
    try:
        out["fds"] = len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    out["rss_kb"] = int(line.split()[1])
                    break
    except OSError:
        pass
    return out


def wait_listening(timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.2):
                return
        except OSError:
            time.sleep(0.02)
    raise RuntimeError("server did not start listening")


class Server:
    def __init__(self, binary, out_dir, core, log_name):
        self.binary = binary
        self.out_dir = out_dir
        self.core = core
        self.log_name = log_name
        self.proc = None
        self.log = None

    def __enter__(self):
        self.log = open(self.out_dir / self.log_name, "ab")
        self.proc = subprocess.Popen(
            pinned(self.core, [str(self.binary)]),
            cwd=ROOT,
            env=env_with_jobs(),
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        wait_listening()
        return self

    def stop(self):
        if self.proc is None:
            return None
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5.0)
        rc = self.proc.returncode
        if self.log is not None:
            self.log.close()
            self.log = None
        return rc

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        return False


def idle_request(sock):
    sock.sendall(b"GET /plain HTTP/1.1\r\nHost: bench\r\n\r\n")
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            raise RuntimeError("idle response closed before headers")
        data += chunk
    head, body = data.split(b"\r\n\r\n", 1)
    content_length = 0
    for line in head.split(b"\r\n")[1:]:
        if line.lower().startswith(b"content-length:"):
            content_length = int(line.split(b":", 1)[1].strip())
            break
    while len(body) < content_length:
        chunk = sock.recv(4096)
        if not chunk:
            break
        body += chunk
    if content_length and not body.startswith(b"hello"):
        raise RuntimeError(f"unexpected idle response body: {body[:32]!r}")


def phase_idle(plain, out_dir, core, hold):
    sockets = []
    with Server(plain, out_dir, core, "idle_server.log") as srv:
        base = proc_sample(srv.proc.pid)
        try:
            for _ in range(1000):
                sock = socket.create_connection((HOST, PORT), timeout=5.0)
                sock.settimeout(5.0)
                idle_request(sock)
                sockets.append(sock)
            opened = proc_sample(srv.proc.pid)
            time.sleep(hold)
            held = proc_sample(srv.proc.pid)
        finally:
            for sock in sockets:
                try:
                    sock.close()
                except OSError:
                    pass
            sockets.clear()
        deadline = time.time() + 3.0
        after = proc_sample(srv.proc.pid)
        while time.time() < deadline and after["fds"] > base["fds"]:
            time.sleep(0.05)
            after = proc_sample(srv.proc.pid)
        rc = srv.stop()
    data = {
        "connections": 1000,
        "hold_seconds": hold,
        "baseline": base,
        "after_open": opened,
        "after_hold": held,
        "after_close": after,
        "server_exit": rc,
    }
    (out_dir / "idle.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"idle: baseline={base} open={opened} held={held} close={after} rc={rc}")
    return data


def parse_loadgen(stdout):
    text = stdout.strip()
    if not text:
        raise RuntimeError("loadgen printed no JSON")
    return json.loads(text)


def run_loadgen(loadgen, core, args, save_path):
    cmd = pinned(core, [str(loadgen), "-url", URL] + args + ["-json"])
    res = subprocess.run(cmd, cwd=ROOT, env=env_with_jobs(), capture_output=True, text=True, timeout=1800)
    save_path.write_text(res.stdout, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"loadgen failed ({res.returncode}): {' '.join(args)}\n{res.stdout}\n{res.stderr}")
    return parse_loadgen(res.stdout)


def phase_soak(plain, loadgen, out_dir, server_core, client_core, soak_seconds, soak_percent):
    samples = []
    with Server(plain, out_dir, server_core, "soak_server.log") as srv:
        base = proc_sample(srv.proc.pid)
        peak_args = ["-mode", "closed", "-c", "16", "-duration", "2s", "-warmup", "500ms"]
        peak = run_loadgen(loadgen, client_core, peak_args, out_dir / "soak_peak.json")
        rate = int(peak["goodput_rps"] * soak_percent / 100.0)
        cmd = pinned(client_core, [
            str(loadgen), "-url", URL, "-mode", "open", "-rate", str(rate), "-c", "64",
            "-duration", f"{soak_seconds}s", "-warmup", "2s", "-json",
        ])
        started = time.monotonic()
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env_with_jobs(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        while proc.poll() is None:
            elapsed = time.monotonic() - started
            sample = proc_sample(srv.proc.pid)
            sample["t"] = round(elapsed, 3)
            samples.append(sample)
            time.sleep(1.0)
        stdout, stderr = proc.communicate()
        (out_dir / "soak_loadgen.json").write_text(stdout, encoding="utf-8")
        if proc.returncode != 0:
            raise RuntimeError(f"soak loadgen failed ({proc.returncode}): {stderr}")
        soak = parse_loadgen(stdout)
        end = proc_sample(srv.proc.pid)
        alive = srv.proc.poll() is None
        rc = srv.stop()
    (out_dir / "soak_samples.json").write_text(json.dumps(samples, indent=2) + "\n", encoding="utf-8")
    data = {
        "baseline": base,
        "peak_closed": peak,
        "soak_rate": rate,
        "soak_percent": soak_percent,
        "soak_seconds": soak_seconds,
        "samples": len(samples),
        "first_sample": samples[0] if samples else None,
        "last_sample": samples[-1] if samples else None,
        "end": end,
        "server_alive": alive,
        "server_exit": rc,
        "loadgen": soak,
    }
    (out_dir / "soak.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"soak: peak={peak['goodput_rps']:.0f} rate={rate} seconds={soak_seconds} samples={len(samples)} alive={alive} rc={rc}")
    return data


def phase_overload(plain, loadgen, out_dir, server_core, client_core, overload_seconds):
    with Server(plain, out_dir, server_core, "overload_server.log") as srv:
        base = proc_sample(srv.proc.pid)
        closed = ["-mode", "closed", "-c", "16", "-duration", "3s", "-warmup", "1s"]
        before = run_loadgen(loadgen, client_core, closed, out_dir / "overload_before.json")
        offered = int(before["goodput_rps"] * 1.2)
        overload_args = [
            "-mode", "open", "-rate", str(offered), "-c", "64",
            "-duration", f"{overload_seconds}s", "-warmup", "1s",
        ]
        overload = run_loadgen(loadgen, client_core, overload_args, out_dir / "overload_120.json")
        after_proc = proc_sample(srv.proc.pid)
        after = run_loadgen(loadgen, client_core, closed, out_dir / "overload_recovery.json")
        alive = srv.proc.poll() is None
        rc = srv.stop()
    data = {
        "baseline": base,
        "closed_before": before,
        "offered_rate": offered,
        "overload_seconds": overload_seconds,
        "overload": overload,
        "after_proc": after_proc,
        "closed_recovery": after,
        "server_alive": alive,
        "server_exit": rc,
    }
    (out_dir / "overload.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(
        f"overload: before={before['goodput_rps']:.0f} offered={offered} "
        f"open_goodput={overload['goodput_rps']:.0f} errors={overload['errors']} "
        f"recovery={after['goodput_rps']:.0f} alive={alive} rc={rc}"
    )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--bin-dir", default="")
    parser.add_argument("--phase", choices=["all", "idle", "soak", "overload"], default="all")
    parser.add_argument("--idle-hold", type=float, default=15.0)
    parser.add_argument("--soak-seconds", type=int, default=600)
    parser.add_argument("--soak-percent", type=float, default=70.0)
    parser.add_argument("--overload-seconds", type=int, default=10)
    parser.add_argument("--server-core", type=int, default=0)
    parser.add_argument("--client-core", type=int, default=2)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = Path(args.bin_dir) if args.bin_dir else out_dir / "bin"
    plain, loadgen = build_bins(bin_dir)
    if args.phase in ("all", "idle"):
        phase_idle(plain, out_dir, args.server_core, args.idle_hold)
    if args.phase in ("all", "soak"):
        phase_soak(plain, loadgen, out_dir, args.server_core, args.client_core, args.soak_seconds, args.soak_percent)
    if args.phase in ("all", "overload"):
        phase_overload(plain, loadgen, out_dir, args.server_core, args.client_core, args.overload_seconds)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"longrun: {exc}", file=sys.stderr)
        sys.exit(1)
