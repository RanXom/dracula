#!/usr/bin/env python3
"""System tests for Dracula example servers.

Builds the tracked Blood examples in release mode, runs the resulting binaries
on 127.0.0.1:8080, and checks behavior over real sockets and signals.
"""
import http.client
import json
import concurrent.futures
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD_DIR = Path(tempfile.mkdtemp(prefix="dracula-system-"))
PORT = 8080


def blood_env():
    env = os.environ.copy()
    env.setdefault("BLOOD_JOBS", "4")
    env.setdefault("BLOOD_THREADS", "4")
    env.setdefault("MAKEFLAGS", "-j4")
    env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "4")
    env.setdefault("GOMAXPROCS", "4")
    return env


def build(entry, name):
    out = BUILD_DIR / name
    cmd = ["blood", "build", entry, "--release", "-o", str(out)]
    res = subprocess.run(cmd, cwd=ROOT, env=blood_env(), capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError(f"build failed for {entry}:\n{res.stdout}\n{res.stderr}")
    return out


class Server:
    def __init__(self, binary, port=PORT):
        self.binary = binary
        self.port = port
        self.proc = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            [str(self.binary)], cwd=BUILD_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if self.proc.poll() is not None:
                out, err = self.proc.communicate()
                raise AssertionError(f"server exited early rc={self.proc.returncode}: {out} {err}")
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    return self
            except OSError:
                time.sleep(0.05)
        self.stop(signal.SIGKILL)
        raise AssertionError("server did not start listening in time")

    def stop(self, sig=signal.SIGTERM, timeout=8.0):
        if self.proc is None:
            return None
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
        try:
            out, err = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, err = self.proc.communicate()
            raise AssertionError(f"server did not stop after {sig.name} within {timeout}s")
        return self.proc.returncode, out, err

    def __exit__(self, exc_type, exc, tb):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.stop()
            except AssertionError:
                self.proc.kill()
                self.proc.communicate()
        return False


def request(method, path, headers=None, body=None, timeout=3.0):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, dict(resp.getheaders()), data
    finally:
        conn.close()


def expect(cond, message):
    if not cond:
        raise AssertionError(message)


def metric_value(text, prefix):
    for line in text.splitlines():
        if line.startswith(prefix + " "):
            return int(line.split()[-1])
    raise AssertionError(f"metric {prefix!r} missing in {text[:400]!r}")


def raw_exchange(payload, timeout=3.0):
    with socket.create_connection(("127.0.0.1", PORT), timeout=timeout) as sock:
        sock.sendall(payload)
        sock.settimeout(timeout)
        chunks = []
        try:
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
        except (ConnectionResetError, socket.timeout):
            pass
        return b"".join(chunks)


def scenario_body_limits(binary):
    with Server(binary) as srv:
        ok_payload = json.dumps({"text": "x" * 200_000}).encode()
        status, _, body = request("POST", "/notes", {"Content-Type": "application/json"}, ok_payload, timeout=8.0)
        expect(status == 201, f"200k note status {status} {body[:80]!r}")
        big_payload = b'{"text":"' + b"x" * (1_048_576) + b'"}'
        status, _, _ = request("POST", "/notes", {"Content-Type": "application/json"}, big_payload, timeout=8.0)
        expect(status == 413, f"over-limit status {status}")
        status, _, _ = request("GET", "/notes")
        expect(status == 200, f"server unhealthy after limit refusal: {status}")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"body limits SIGTERM rc {rc}")


def scenario_concurrent(binary):
    with Server(binary) as srv:
        workers = 32
        per_worker = 20

        def worker(_index):
            conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5.0)
            try:
                for _ in range(per_worker):
                    conn.request("GET", "/")
                    resp = conn.getresponse()
                    body = resp.read()
                    if resp.status != 200 or not body.startswith(b"hello "):
                        return False
                return True
            finally:
                conn.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(worker, range(workers)))
        expect(all(results), f"concurrent requests failed: {results.count(False)} workers")
        rss_kb = 0
        try:
            with open(f"/proc/{srv.proc.pid}/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        rss_kb = int(line.split()[1])
        except OSError:
            pass
        expect(rss_kb < 102400, f"server RSS too high: {rss_kb} KiB")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"concurrent SIGTERM rc {rc}")
        print(f"system: {workers * per_worker} keep-alive requests ok, rss={rss_kb} KiB")


def scenario_connection_cap(binary):
    with Server(binary) as srv:
        # The readiness probe opens and closes one TCP connection. With max_conns=1 a
        # lingering probe FIN can race the first real connection, so retry briefly.
        first = None
        got = b""
        deadline = time.time() + 3.0
        while first is None and time.time() < deadline:
            sock = None
            try:
                sock = socket.create_connection(("127.0.0.1", PORT), timeout=1.0)
                sock.settimeout(1.0)
                sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
                chunk = sock.recv(4096)
                if chunk:
                    sock.settimeout(3.0)
                    first = sock
                    got = chunk
                    break
                sock.close()
            except OSError:
                if sock is not None:
                    sock.close()
            time.sleep(0.05)
        expect(first is not None, "first connection was reset after readiness probe")
        while b"capped\n" not in got:
            chunk = first.recv(4096)
            expect(chunk, "first connection closed early")
            got += chunk
        second = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        second.settimeout(0.5)
        second.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        try:
            early = second.recv(4096)
        except (socket.timeout, ConnectionResetError, BrokenPipeError):
            early = b""
        expect(early == b"", f"second connection answered while at the cap: {early[:60]!r}")
        second.close()
        first.close()
        time.sleep(0.15)
        third = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        third.settimeout(3.0)
        third.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        got2 = b""
        while True:
            try:
                chunk = third.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            got2 += chunk
            if b"capped\n" in got2:
                break
        third.close()
        expect(b"200 OK" in got2 and got2.endswith(b"capped\n"), f"third connection after slot release: {got2[:120]!r}")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"capped SIGTERM rc {rc}")


def scenario_startup_and_restart(binary):
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", PORT))
    blocker.listen(1)
    try:
        proc = subprocess.Popen([str(binary)], cwd=BUILD_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            out, err = proc.communicate(timeout=4.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            raise AssertionError("server did not fail when the port was busy")
        expect(proc.returncode != 0, f"busy port exit code {proc.returncode}")
        expect(len(out) + len(err) > 0, "busy port failure printed no diagnostic")
    finally:
        blocker.close()
    with Server(binary) as srv:
        status, _, body = request("GET", "/")
        expect(status == 200 and b"hello" in body, f"first start {status} {body!r}")
        os.kill(srv.proc.pid, signal.SIGKILL)
        srv.proc.wait(timeout=2.0)
    with Server(binary) as srv2:
        status, _, body = request("GET", "/")
        expect(status == 200 and b"hello 1" in body, f"restart after kill {status} {body!r}")
        rc, _, _ = srv2.stop(signal.SIGTERM)
        expect(rc == 0, f"restart SIGTERM rc {rc}")


def scenario_expect_and_head(binary):
    with Server(binary) as srv:
        with socket.create_connection(("127.0.0.1", PORT), timeout=3.0) as sock:
            sock.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 5\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n")
            sock.settimeout(3.0)
            interim = sock.recv(4096)
            expect(b"100 Continue" in interim, f"missing 100 Continue: {interim[:80]!r}")
            sock.sendall(b"hello")
            rest = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                rest += chunk
            expect(b"405 Method Not Allowed" in rest, f"POST / after continue: {rest[:80]!r}")
        reply = raw_exchange(b"HEAD / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        expect(b"200 OK" in reply, f"HEAD status {reply[:80]!r}")
        expect(b"Content-Length: 8" in reply, f"HEAD length {reply[:120]!r}")
        expect(reply.endswith(b"\r\n\r\n"), f"HEAD carried a body: {reply[-20:]!r}")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"expect/head SIGTERM rc {rc}")


def scenario_short_soak(binary):
    with Server(binary) as srv:
        def rss_kb():
            try:
                with open(f"/proc/{srv.proc.pid}/status", "r", encoding="utf-8") as fh:
                    for line in fh:
                        if line.startswith("VmRSS:"):
                            return int(line.split()[1])
            except OSError:
                pass
            return 0

        def worker(stop_at):
            conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3.0)
            count = 0
            try:
                while time.time() < stop_at:
                    conn.request("GET", "/")
                    resp = conn.getresponse()
                    resp.read()
                    if resp.status != 200:
                        return -1
                    count += 1
                return count
            finally:
                conn.close()

        warm = worker(time.time() + 0.5)
        expect(warm > 0, "soak warmup failed")
        before = rss_kb()
        stop_at = time.time() + 3.0
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            counts = list(pool.map(lambda _: worker(stop_at), range(8)))
        expect(all(c > 0 for c in counts), f"soak workers failed: {counts}")
        after = rss_kb()
        expect(before == 0 or after == 0 or after - before < 4096, f"RSS grew from {before} to {after} KiB")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"soak SIGTERM rc {rc}")
        print(f"system: soak requests={sum(counts)} rss_before={before} KiB rss_after={after} KiB")


def scenario_sigint(binary):
    with Server(binary) as srv:
        status, _, body = request("GET", "/")
        expect(status == 200 and b"hello 1" in body, f"sigint precheck {status} {body!r}")
        rc, _, err = srv.stop(signal.SIGINT)
        expect(rc == 0, f"SIGINT exit code {rc}, stderr={err!r}")


def scenario_drain(binary):
    srv = Server(binary)
    srv.__enter__()
    try:
        idle = socket.create_connection(("127.0.0.1", PORT), timeout=2.0)
        idle.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n")
        started = time.time()
        rc, out, err = srv.stop(signal.SIGTERM, timeout=9.0)
        elapsed = time.time() - started
        expect(rc == 0, f"drain exit code {rc} stderr={err!r}")
        expect(elapsed < 8.0, f"drain took too long: {elapsed:.2f}s")
        try:
            idle.settimeout(1.0)
            data = idle.recv(4096)
            expect(data == b"", f"draining server kept idle connection open: {data[:40]!r}")
        except (ConnectionResetError, BrokenPipeError, socket.timeout):
            pass
        finally:
            idle.close()
        print(f"system: drain exited in {elapsed:.2f}s")
    finally:
        if srv.proc is not None and srv.proc.poll() is None:
            srv.proc.kill()
            srv.proc.communicate()


def scenario_wire_limits(binary):
    with Server(binary) as srv:
        reply = raw_exchange(b"BADREQUEST\r\n\r\n")
        expect(b"400" in reply, f"malformed status {reply[:80]!r}")
        headers = "".join(f"X-H{i}: v\r\n" for i in range(33))
        reply = raw_exchange(("GET / HTTP/1.1\r\nHost: x\r\n" + headers + "Connection: close\r\n\r\n").encode())
        expect(b"431" in reply, f"header limit status {reply[:80]!r}")
        long_target = "/" + "a" * 9000
        reply = raw_exchange(f"GET {long_target} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode())
        expect(b"414" in reply, f"target limit status {reply[:80]!r}")
        reply = raw_exchange(
            b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 1048577\r\nConnection: close\r\n\r\n"
        )
        expect(b"413" in reply, f"body limit status {reply[:80]!r}")
        # The server still serves a valid request after refusals.
        status, _, body = request("GET", "/")
        expect(status == 200 and b"hello" in body, f"server unhealthy after refusals {status} {body!r}")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"wire SIGTERM rc {rc}")


def scenario_hello(binary):
    with Server(binary) as srv:
        status, headers, body = request("GET", "/")
        expect(status == 200, f"GET / status {status}")
        expect(body == b"hello 1\n", f"GET / body {body!r}")
        status2, _, body2 = request("GET", "/")
        expect(status2 == 200 and body2 == b"hello 2\n", f"second GET / {status2} {body2!r}")
        status3, _, _ = request("GET", "/missing")
        expect(status3 == 404, f"missing route status {status3}")
        status4, headers4, _ = request("POST", "/")
        expect(status4 == 405 and "GET" in headers4.get("Allow", ""), f"405 behavior {status4} {headers4}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"SIGTERM exit code {rc}, stderr={err!r}")


def scenario_notes(binary):
    with Server(binary) as srv:
        status, headers, body = request("GET", "/notes")
        expect(status == 200 and body == b"[]", f"empty notes {status} {body!r}")
        status, headers, body = request("POST", "/notes", {"Content-Type": "application/json"}, b'{"text":"alpha"}')
        expect(status == 201, f"create status {status} {body!r}")
        made = json.loads(body)
        expect(made == {"id": 1, "text": "alpha"}, f"create body {made!r}")
        status, _, body = request("POST", "/notes", {"Content-Type": "application/json"}, b'{"text":"beta"}')
        expect(status == 201, f"second create {status}")
        status, _, body = request("GET", "/notes/1")
        expect(status == 200 and json.loads(body)["text"] == "alpha", f"get note {status} {body!r}")
        status, _, _ = request("GET", "/notes/99")
        expect(status == 404, f"missing note {status}")
        status, _, body = request("PUT", "/notes/1", {"Content-Type": "application/json"}, b'{"text":"changed"}')
        expect(status == 200 and json.loads(body)["text"] == "changed", f"update {status} {body!r}")
        status, _, _ = request("DELETE", "/notes/1")
        expect(status == 204, f"delete {status}")
        status, _, _ = request("GET", "/notes/1")
        expect(status == 404, f"deleted note still present {status}")
        status, _, _ = request("POST", "/notes", {"Content-Type": "application/json"}, b"not-json")
        expect(status == 422, f"bad json status {status}")
        status, headers, _ = request("PATCH", "/notes")
        expect(status == 405 and "GET" in headers.get("Allow", ""), f"notes 405 {status} {headers}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"notes SIGTERM rc {rc} {err!r}")


def scenario_notes_effect(binary):
    with Server(binary) as srv:
        status, _, body = request("GET", "/notes")
        expect(status == 200 and body == b"[]", f"effectful empty notes {status} {body!r}")
        status, _, body = request("POST", "/notes", {"Content-Type": "application/json"}, b'{"text":"alpha"}')
        expect(status == 201, f"effectful create {status} {body!r}")
        made = json.loads(body)
        expect(made["id"] == 1 and made["text"] == "alpha", f"effectful note body {made!r}")
        status, _, body = request("GET", "/notes/1")
        expect(status == 200 and json.loads(body)["text"] == "alpha", f"effectful get {status} {body!r}")
        status, _, _ = request("GET", "/notes/99")
        expect(status == 404, f"effectful missing status {status}")
        status, _, _ = request("POST", "/notes", {"Content-Type": "application/json"}, b'{"text":"   "}')
        expect(status == 400, f"effectful blank status {status}")
        status, _, _ = request("POST", "/notes", {"Content-Type": "application/json"}, b"not json")
        expect(status == 422, f"effectful bad JSON status {status}")
        status, headers, _ = request("DELETE", "/notes/1")
        expect(status == 405 and "GET" in headers.get("Allow", ""), f"effectful 405 {status} {headers}")
        status, _, body = request("GET", "/notes")
        expect(status == 200 and b"alpha" in body, f"effectful list {status} {body!r}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"effectful SIGTERM rc {rc} {err!r}")
        print("system: notes_effect ok")


def scenario_auth(binary):
    with Server(binary) as srv:
        status, headers, body = request("GET", "/secret")
        expect(status == 401 and body == b"unauthorized\n", f"missing token {status} {body!r}")
        expect(headers.get("WWW-Authenticate") == "Bearer", f"auth header {headers}")
        status, _, _ = request("GET", "/secret", {"Authorization": "Bearer wrong"})
        expect(status == 401, f"wrong token {status}")
        status, headers, body = request("GET", "/secret", {"Authorization": "Bearer letmein"})
        expect(status == 200 and b"classified" in body, f"valid token {status} {body!r}")
        expect(headers.get("Content-Type") == "application/json", f"json type {headers}")
        status, headers, _ = request("GET", "/secret/unknown")
        expect(status == 401 and headers.get("WWW-Authenticate") == "Bearer", f"group-scoped unknown route {status} {headers}")
        status, _, _ = request("GET", "/elsewhere")
        expect(status == 404, f"unknown route outside group {status}")
        status, _, _ = request("GET", "/secret/unknown", {"Authorization": "Bearer letmein"})
        expect(status == 404, f"authed unknown group route {status}")
        rc, _, _ = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"auth SIGTERM rc {rc}")


def scenario_streaming(binary):
    with Server(binary) as srv:
        status, _, body = request("GET", "/api/chunks")
        expect(status == 401 and body == b"unauthorized\n", f"streaming unauth chunks {status} {body!r}")
        status, headers, body = request("GET", "/api/chunks", {"Authorization": "Bearer stream-secret"})
        expect(status == 200, f"streaming chunks status {status}")
        expect(body == b"chunk-one\nchunk-two\nchunk-three\n", f"streaming chunks body {body!r}")
        expect(headers.get("Transfer-Encoding", "").lower() == "chunked", f"streaming chunks TE {headers}")

        def open_sse():
            sock = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
            sock.settimeout(3.0)
            sock.sendall(
                b"GET /api/events HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer stream-secret\r\n\r\n"
            )
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                expect(chunk, "SSE closed before response headers")
                buf += chunk
            expect(b"HTTP/1.1 200 OK" in buf and b"text/event-stream" in buf, f"SSE head {buf[:180]!r}")
            return sock, buf

        sse, buf = open_sse()
        time.sleep(0.1)
        status, _, body = request("GET", "/api/notify", {"Authorization": "Bearer stream-secret"})
        expect(status == 200 and body == b"published 1\n", f"SSE publish {status} {body!r}")
        deadline = time.time() + 3.0
        while b"data: hello from streaming" not in buf and time.time() < deadline:
            chunk = sse.recv(4096)
            if not chunk:
                break
            buf += chunk
        expect(
            b"event: update\n" in buf and b"id: 1\n" in buf and b"data: hello from streaming\n\n" in buf,
            f"SSE event missing: {buf[-240:]!r}",
        )
        sse.close()
        time.sleep(0.15)
        status, _, body = request("GET", "/api/subscribers", {"Authorization": "Bearer stream-secret"})
        expect(status == 200 and body == b"subscribers 0\n", f"SSE cleanup subscribers {body!r}")

        # A stalled client with a frame larger than the 4 KiB queue is closed and unsubscribed.
        slow, _ = open_sse()
        status, _, body = request("GET", "/api/notify-big", {"Authorization": "Bearer stream-secret"})
        expect(status == 200, f"SSE big publish {status} {body!r}")
        deadline = time.time() + 2.0
        subs = b""
        while time.time() < deadline:
            _, _, subs = request("GET", "/api/subscribers", {"Authorization": "Bearer stream-secret"})
            if subs == b"subscribers 0\n":
                break
            time.sleep(0.05)
        expect(subs == b"subscribers 0\n", f"slow SSE subscriber not cleaned: {subs!r}")
        slow.close()
        status, _, _ = request("GET", "/api/chunks", {"Authorization": "Bearer stream-secret"})
        expect(status == 200, f"streaming server unhealthy after overflow {status}")
        rss_kb = 0
        try:
            with open(f"/proc/{srv.proc.pid}/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        rss_kb = int(line.split()[1])
        except OSError:
            pass
        expect(rss_kb < 102400, f"streaming RSS after slow-client overflow: {rss_kb} KiB")

        # WebSocket handshake with an early masked text frame is echoed through pkg/http's codec.
        key = "dGhlIHNhbXBsZSBub25jZQ=="
        payload = b"hello"
        mask = b"\x01\x02\x03\x04"
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        frame = bytes([0x81, 0x80 | len(payload)]) + mask + masked
        ws = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        ws.settimeout(3.0)
        ws.sendall(
            (
                "GET /api/ws HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer stream-secret\r\n"
                "Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\n"
                f"Sec-WebSocket-Key: {key}\r\n\r\n"
            ).encode()
            + frame
        )
        data = b""
        deadline = time.time() + 3.0
        while b"hello" not in data and time.time() < deadline:
            try:
                chunk = ws.recv(4096)
            except (ConnectionResetError, socket.timeout):
                break
            if not chunk:
                break
            data += chunk
        ws.close()
        expect(b"101 Switching Protocols" in data, f"WS 101 missing: {data[:200]!r}")
        expect(b"hello" in data, f"WS echo missing: {data[-200:]!r}")

        unauth_ws = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        unauth_ws.settimeout(3.0)
        unauth_ws.sendall(
            (
                "GET /api/ws HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                f"Sec-WebSocket-Key: {key}\r\n\r\n"
            ).encode()
        )
        denied = b""
        while b"\r\n\r\n" not in denied:
            chunk = unauth_ws.recv(4096)
            if not chunk:
                break
            denied += chunk
        unauth_ws.close()
        expect(b"HTTP/1.1 401 " in denied and b"101 Switching" not in denied, f"WS auth {denied[:180]!r}")

        # SIGHUP stays live through BoundServer's reload hook instead of killing the process.
        os.kill(srv.proc.pid, signal.SIGHUP)
        time.sleep(0.05)
        status, _, _ = request("GET", "/api/chunks", {"Authorization": "Bearer stream-secret"})
        expect(status == 200, f"streaming server unhealthy after SIGHUP {status}")

        # Drain with an open SSE stream: client gets closed and process exits 0 within drain.
        sse2, _ = open_sse()
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"streaming SIGTERM rc {rc} {err!r}")
        sse2.settimeout(1.0)
        try:
            while True:
                chunk = sse2.recv(4096)
                if not chunk:
                    break
        except (socket.timeout, ConnectionResetError):
            pass
        sse2.close()
        print(f"system: streaming ok, rss={rss_kb} KiB")


def scenario_workers(binary):
    with Server(binary) as srv:
        status, _, body = request("GET", "/api/stats")
        expect(status == 200 and body == b"started=0 completed=0\n", f"worker empty stats {status} {body!r}")

        first_result = {}

        def first_work():
            try:
                st, hd, bd = request("POST", "/api/work", body="alpha")
                first_result["status"] = st
                first_result["body"] = bd
            except Exception as exc:  # noqa: BLE001
                first_result["error"] = repr(exc)

        thread = threading.Thread(target=first_work)
        thread.start()
        deadline = time.time() + 2.0
        started = 0
        while time.time() < deadline:
            _, _, stats = request("GET", "/api/stats")
            if stats.startswith(b"started=1"):
                started = 1
                break
            time.sleep(0.01)
        expect(started == 1, "worker request did not start")

        t0 = time.time()
        status, _, body = request("GET", "/api/inline", timeout=1.0)
        inline_ms = (time.time() - t0) * 1000.0
        expect(status == 200 and body == b"inline\n", f"inline route during worker block {status} {body!r}")
        expect(inline_ms < 250.0, f"inline route stalled behind worker: {inline_ms:.1f} ms")

        status, _, metrics = request("GET", "/api/metrics")
        expect(status == 200 and b"# TYPE dracula_requests_total counter" in metrics, f"worker metrics missing {status} {metrics[:120]!r}")
        expect(metric_value(metrics.decode(), "dracula_worker_queue_depth") == 1, f"worker queue depth while blocked {metrics[:400]!r}")

        status, headers, body = request("POST", "/api/work", body="beta")
        expect(status == 503, f"queue-full worker status {status} {body!r}")
        expect(headers.get("Retry-After") == "3", f"queue-full Retry-After {headers}")
        expect(body == b"Service Unavailable", f"queue-full body {body!r}")
        status, _, metrics = request("GET", "/api/metrics")
        expect(status == 200, f"worker metrics after overload status {status}")
        mtext = metrics.decode()
        expect(metric_value(mtext, "dracula_worker_overload_drops_total") == 1, f"worker overload drop metric {mtext[:600]!r}")
        expect(metric_value(mtext, "dracula_responses_total{class=\"5xx\"}") >= 1, f"worker 5xx metric {mtext[:600]!r}")

        thread.join(timeout=3.0)
        expect(not thread.is_alive(), "blocking worker request did not finish")
        expect(first_result.get("status") == 200, f"first worker result {first_result}")
        expect(first_result.get("body") == b"worked alpha 1\n", f"first worker body {first_result}")

        status, _, body = request("GET", "/api/stats")
        expect(status == 200 and body == b"started=1 completed=1\n", f"worker stats after one {body!r}")
        deadline = time.time() + 1.0
        depth = 1
        while time.time() < deadline:
            _, _, metrics = request("GET", "/api/metrics")
            depth = metric_value(metrics.decode(), "dracula_worker_queue_depth")
            if depth == 0:
                break
            time.sleep(0.02)
        expect(depth == 0, f"worker queue depth did not return to zero: {depth}")

        status, _, body = request("POST", "/api/work", body="gamma")
        expect(status == 200 and body == b"worked gamma 2\n", f"second worker request {status} {body!r}")
        status, _, body = request("GET", "/api/stats")
        expect(body == b"started=2 completed=2\n", f"worker stats after two {body!r}")

        status, _, _ = request("POST", "/api/work", body="x" * 2048)
        expect(status == 413, f"worker route body cap status {status}")

        status, _, _ = request("GET", "/api/inline")
        expect(status == 200, f"worker server unhealthy after body cap {status}")

        # SIGTERM starts drain while a worker is blocked; the in-flight reply must still arrive.
        drain_result = {}

        def drain_work():
            try:
                st, _, bd = request("POST", "/api/work", body="delta")
                drain_result["status"] = st
                drain_result["body"] = bd
            except Exception as exc:  # noqa: BLE001
                drain_result["error"] = repr(exc)

        drain_thread = threading.Thread(target=drain_work)
        drain_thread.start()
        deadline = time.time() + 2.0
        drain_started = False
        while time.time() < deadline:
            _, _, stats = request("GET", "/api/stats")
            if stats.startswith(b"started=3 "):
                drain_started = True
                break
            time.sleep(0.01)
        expect(drain_started, "drain worker did not start")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"workers SIGTERM rc {rc} {err!r}")
        drain_thread.join(timeout=3.0)
        expect(not drain_thread.is_alive(), "in-flight worker request did not finish during drain")
        expect(
            drain_result.get("status") == 200 and drain_result.get("body") == b"worked delta 3\n",
            f"in-flight drain result {drain_result}",
        )
        print(f"system: workers ok, inline={inline_ms:.1f}ms")


def scenario_static(binary):
    public = BUILD_DIR / "public"
    if public.exists():
        shutil.rmtree(public)
    public.mkdir(parents=True)
    (public / "index.html").write_text("root index\n")
    (public / "hello.txt").write_text("hello static\n")
    (public / "sub").mkdir()
    (public / "sub" / "index.html").write_text("sub index\n")
    secret = BUILD_DIR / "secret.txt"
    secret.write_text("TOP-SECRET\n")
    escape = public / "escape.txt"
    if escape.exists() or escape.is_symlink():
        escape.unlink()
    os.symlink("../secret.txt", escape)
    with Server(binary) as srv:
        status, headers, body = request("GET", "/")
        expect(status == 200 and body == b"root index\n", f"static root index {status} {body!r}")
        expect(headers.get("Content-Type") == "text/html; charset=utf-8", f"static index type {headers}")
        expect(headers.get("Cache-Control") == "public, max-age=60", f"static cache header {headers}")
        expect(headers.get("ETag", "").startswith('W/"'), f"static etag {headers}")
        modified = headers.get("Last-Modified", "")
        expect(modified.endswith("GMT"), f"static last-modified {headers}")
        status, _, body = request("GET", "/sub/")
        expect(status == 200 and body == b"sub index\n", f"static sub index {status} {body!r}")
        status, headers, body = request("GET", "/sub")
        expect(status == 308 and headers.get("Location") == "/sub/", f"static redirect {status} {headers}")

        status, headers, body = request("GET", "/hello.txt")
        expect(status == 200 and body == b"hello static\n", f"static hello {status} {body!r}")
        expect(headers.get("Content-Type") == "text/plain; charset=utf-8", f"static hello type {headers}")
        expect(headers.get("Accept-Ranges") == "bytes", f"static accept-ranges {headers}")
        etag = headers.get("ETag", "")
        modified = headers.get("Last-Modified", "")

        status, headers, body = request("HEAD", "/hello.txt")
        expect(status == 200 and body == b"", f"static head {status} {body!r}")
        expect(headers.get("Content-Length") == "13", f"static head length {headers}")

        status, headers, body = request("GET", "/hello.txt", {"Range": "bytes=0-4"})
        expect(status == 206 and body == b"hello", f"static range {status} {body!r}")
        expect(headers.get("Content-Range") == "bytes 0-4/13", f"static content-range {headers}")
        status, headers, _ = request("GET", "/hello.txt", {"Range": "bytes=50-60"})
        expect(status == 416 and headers.get("Content-Range") == "bytes */13", f"static bad range {status} {headers}")

        status, headers, body = request("GET", "/hello.txt", {"If-None-Match": etag})
        expect(status == 304 and body == b"" and headers.get("ETag") == etag, f"static etag 304 {status} {headers} {body!r}")
        status, headers, body = request("GET", "/hello.txt", {"If-Modified-Since": modified})
        expect(status == 304 and body == b"", f"static ims 304 {status} {headers} {body!r}")
        status, headers, body = request("GET", "/hello.txt", {"If-Match": '"other"'})
        expect(status == 412 and b"Precondition Failed" in body, f"static if-match 412 {status} {body!r}")

        status, headers, body = request("POST", "/hello.txt")
        expect(status == 405 and headers.get("Allow") == "GET, HEAD", f"static post 405 {status} {headers}")

        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/sub/../../secret.txt"):
            raw = raw_exchange(
                f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode()
            )
            expect(b"TOP-SECRET" not in raw and b"200 OK" not in raw, f"static traversal leaked {path}: {raw[:200]!r}")
            expect(b" 404 " in raw or b" 400 " in raw, f"static traversal status {path}: {raw[:120]!r}")

        status, _, body = request("GET", "/escape.txt")
        expect(status == 404 and b"TOP-SECRET" not in body, f"static symlink escape {status} {body!r}")
        status, _, _ = request("GET", "/missing.txt")
        expect(status == 404, f"static missing {status}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"static SIGTERM rc {rc} {err!r}")
        print("system: static ok")


def scenario_uploads(binary):
    body = (
        b"--abc\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nHi\r\n"
        b"--abc\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.txt\"\r\n"
        b"Content-Type: text/plain\r\n\r\nhello\r\n--abc--\r\n"
    )
    with Server(binary) as srv:
        status, _, resp = request("POST", "/upload", {"Content-Type": "multipart/form-data; boundary=abc"}, body)
        expect(status == 200 and resp == b"fields=1 files=1 bytes=5 title=Hi\n", f"upload response {status} {resp!r}")
        leftovers = list((BUILD_DIR / "uploads.tmp").iterdir())
        expect(not leftovers, f"upload temp files leaked: {leftovers}")
        status, _, _ = request("POST", "/upload", {"Content-Type": "multipart/form-data; boundary=abc"}, b"--abc\r\nBad\r\n")
        expect(status == 400, f"malformed multipart status {status}")
        big = (
            b"--abc\r\nContent-Disposition: form-data; name=\"file\"; filename=\"big.bin\"\r\n"
            b"Content-Type: application/octet-stream\r\n\r\n" + b"x" * 1025 + b"\r\n--abc--\r\n"
        )
        status, _, _ = request("POST", "/upload", {"Content-Type": "multipart/form-data; boundary=abc"}, big)
        expect(status == 413, f"oversized upload status {status}")
        leftovers = list((BUILD_DIR / "uploads.tmp").iterdir())
        expect(not leftovers, f"upload temp files leaked after errors: {leftovers}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"uploads SIGTERM rc {rc} {err!r}")
        print("system: uploads ok, temp cleanup verified")


def scenario_ops(binary):
    ops_conf = BUILD_DIR / "ops.conf"
    ready = BUILD_DIR / "ready.flag"
    ops_conf.write_text("access_log=true\nrequest_id=true\nmetrics=true\ntrusted_forwarded_hops=0\n")
    ready.write_text("")

    with Server(binary) as srv:
        status, _, body = request("GET", "/healthz")
        expect(status == 200 and body == b"ok\n", f"initial health {status} {body!r}")
        status, _, body = request("GET", "/readyz")
        expect(status == 200 and body == b"ok\n", f"initial ready {status} {body!r}")

        status, headers, body = request(
            "GET",
            "/whoami",
            {
                "X-Request-Id": "abc",
                "X-Forwarded-For": "203.0.113.9",
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "app.test",
            },
        )
        expect(status == 200 and headers.get("X-Request-Id") == "abc", f"request-id echo {status} {headers}")
        expect(body == b"rid=abc ip=none proto=none host=none\n", f"untrusted forwarded view {body!r}")

        status, headers, body = request("GET", "/", {"X-Request-Id": "bad id"})
        expect(status == 200 and body == b"ops 1\n", f"invalid inbound id response {status} {body!r}")
        generated = headers.get("X-Request-Id", "")
        expect(generated.startswith("rq-") and " " not in generated, f"invalid request id not replaced: {generated!r}")

        status, _, body = request("POST", "/echo?token=SECRETQUERY", {"Authorization": "Bearer SECRETTOKEN"}, b"SECRETBODY")
        expect(status == 200 and body == b"echo 10\n", f"echo route {status} {body!r}")
        status, _, _ = request("GET", "/missing")
        expect(status == 404, f"missing route status {status}")
        status, _, body = request("GET", "/slow_timeout", timeout=3.0)
        expect(status == 504 and body == b"Gateway Timeout\n", f"route timeout {status} {body!r}")

        _, _, metrics_raw = request("GET", "/metrics")
        metrics = metrics_raw.decode()
        expect(metric_value(metrics, "dracula_requests_total") == 5, f"initial request count {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_responses_total{class=\"2xx\"}") == 3, f"initial 2xx {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_responses_total{class=\"4xx\"}") == 1, f"initial 4xx {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_responses_total{class=\"5xx\"}") == 1, f"initial 5xx {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_request_duration_ms_bucket{le=\"+Inf\"}") == 5, f"initial histogram {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_requests_in_flight") == 0, f"in-flight gauge {metrics[:400]!r}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(lambda _i: request("GET", "/")[0], range(24)))
        expect(all(st == 200 for st in statuses), f"ops concurrent load statuses {statuses}")
        _, _, metrics_raw = request("GET", "/metrics")
        metrics = metrics_raw.decode()
        expect(metric_value(metrics, "dracula_requests_total") == 29, f"request count under load {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_responses_total{class=\"2xx\"}") == 27, f"2xx under load {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_request_duration_ms_bucket{le=\"+Inf\"}") == 29, f"histogram under load {metrics[:600]!r}")
        status, _, body = request("GET", "/")
        expect(body == b"ops 26\n", f"state after load {body!r}")

        # Readiness follows a backing-service file check while liveness stays green.
        ready.unlink()
        deadline = time.time() + 2.0
        ready_status = 200
        while time.time() < deadline:
            ready_status, _, ready_body = request("GET", "/readyz")
            if ready_status == 503:
                break
            time.sleep(0.03)
        expect(ready_status == 503 and ready_body == b"not ready\n", f"not-ready probe {ready_status} {ready_body!r}")
        status, _, body = request("GET", "/healthz")
        expect(status == 200 and body == b"ok\n", f"liveness during failed check {status} {body!r}")
        ready.write_text("")
        deadline = time.time() + 2.0
        ready_status = 503
        while time.time() < deadline:
            ready_status, _, ready_body = request("GET", "/readyz")
            if ready_status == 200:
                break
            time.sleep(0.03)
        expect(ready_status == 200 and ready_body == b"ok\n", f"recovered ready probe {ready_status} {ready_body!r}")

        # Reload settings while a slow request is in flight on a keep-alive connection.
        ops_conf.write_text("access_log=true\nrequest_id=false\nmetrics=true\ntrusted_forwarded_hops=1\n")
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=4.0)
        slow = {}

        def slow_call():
            try:
                conn.request("GET", "/slow")
                resp = conn.getresponse()
                slow["status"] = resp.status
                slow["body"] = resp.read()
            except Exception as exc:  # noqa: BLE001
                slow["error"] = repr(exc)

        thread = threading.Thread(target=slow_call)
        thread.start()
        time.sleep(0.03)
        os.kill(srv.proc.pid, signal.SIGHUP)
        thread.join(timeout=4.0)
        expect(not thread.is_alive(), "slow reload request did not finish")
        expect(slow.get("status") == 200 and slow.get("body") == b"slow\n", f"in-flight reload request {slow}")
        conn.request(
            "GET",
            "/whoami",
            headers={
                "X-Request-Id": "should-drop",
                "X-Forwarded-For": "198.51.100.1, 203.0.113.9",
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "edge.test",
            },
        )
        resp = conn.getresponse()
        body = resp.read()
        headers = dict(resp.getheaders())
        expect(resp.status == 200 and "X-Request-Id" not in headers, f"reloaded request id state {resp.status} {headers}")
        expect(
            body == b"rid= ip=203.0.113.9 proto=https host=edge.test\n",
            f"reloaded forwarded trust {body!r}",
        )
        conn.close()

        # An invalid reload is rejected and leaves the previous runtime policy active.
        ops_conf.write_text("unknown_key=true\n")
        os.kill(srv.proc.pid, signal.SIGHUP)
        time.sleep(0.15)
        status, headers, body = request(
            "GET", "/whoami", {"X-Forwarded-For": "198.51.100.1, 203.0.113.9"}
        )
        expect(status == 200 and "X-Request-Id" not in headers, f"rejected reload changed policy {status} {headers}")
        expect(b"ip=203.0.113.9" in body, f"rejected reload lost old policy {body!r}")
        _, _, metrics_raw = request("GET", "/metrics")
        metrics = metrics_raw.decode()
        expect(metric_value(metrics, "dracula_config_reloads_total") >= 1, f"reload success metric {metrics[:600]!r}")
        expect(metric_value(metrics, "dracula_config_reload_failures_total") >= 1, f"reload failure metric {metrics[:600]!r}")

        ops_conf.write_text("access_log=true\nrequest_id=true\nmetrics=true\ntrusted_forwarded_hops=1\n")
        os.kill(srv.proc.pid, signal.SIGHUP)
        time.sleep(0.15)
        status, headers, body = request("GET", "/whoami", {"X-Request-Id": "echo-me"})
        expect(status == 200 and headers.get("X-Request-Id") == "echo-me", f"restored reload {status} {headers}")
        expect(body.startswith(b"rid=echo-me "), f"restored request id {body!r}")

        # Drain with an in-flight slow request: existing partial connections observe health.
        b_ready = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        c_health = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
        b_ready.sendall(b"GET /re")
        c_health.sendall(b"GET /he")
        time.sleep(0.08)
        drain_slow = {}

        def drain_slow_call():
            s = None
            try:
                s = socket.create_connection(("127.0.0.1", PORT), timeout=3.0)
                s.settimeout(4.0)
                s.sendall(b"GET /slow HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
                data = b""
                while True:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                drain_slow["data"] = data
            except Exception as exc:  # noqa: BLE001
                drain_slow["error"] = repr(exc)
            finally:
                if s is not None:
                    s.close()

        thread = threading.Thread(target=drain_slow_call)
        thread.start()
        time.sleep(0.03)
        os.kill(srv.proc.pid, signal.SIGTERM)
        time.sleep(0.02)
        b_ready.sendall(b"adyz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        c_health.sendall(b"althz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")

        def read_all(sock):
            sock.settimeout(4.0)
            data = b""
            try:
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            except (ConnectionResetError, socket.timeout):
                pass
            return data

        rb = read_all(b_ready)
        rh = read_all(c_health)
        b_ready.close()
        c_health.close()
        thread.join(timeout=4.0)
        expect(b"503 Service Unavailable" in rb and b"not ready (draining)" in rb, f"ready during drain {rb[:250]!r}")
        expect(b"200 OK" in rh and rh.endswith(b"ok\n"), f"health during drain {rh[:250]!r}")
        expect(not thread.is_alive(), "drain slow request did not finish")
        expect(b"200 OK" in drain_slow.get("data", b"") and drain_slow.get("data", b"").endswith(b"slow\n"), f"drain slow {drain_slow}")
        out, err = srv.proc.communicate(timeout=8.0)
        rc = srv.proc.returncode
        expect(rc == 0, f"ops SIGTERM rc {rc} {err!r}")
        expect("SECRETBODY" not in out and "SECRETQUERY" not in out and "SECRETTOKEN" not in out, "access log leaked request secrets")
        access_lines = [line for line in out.splitlines() if "target=dracula.access" in line]
        expect(any("path=/echo" in line and "method=POST" in line and "status=200" in line for line in access_lines), "access log missing echo")
        expect(any("status=504" in line for line in access_lines), "access log missing timeout status")
        expect(all(len(line) <= 512 for line in out.splitlines()), "access log line exceeded bound")
        expect("target=dracula.config" in out, "config reload log missing")

    with Server(binary) as srv2:
        status, _, body = request("GET", "/readyz")
        expect(status == 200 and body == b"ok\n", f"restarted readiness {status} {body!r}")
        status, _, body = request("GET", "/healthz")
        expect(status == 200 and body == b"ok\n", f"restarted liveness {status} {body!r}")
        rc, _, err = srv2.stop(signal.SIGTERM)
        expect(rc == 0, f"ops restart SIGTERM rc {rc} {err!r}")

    ops_conf.write_text("unknown_key=true\n")
    proc = subprocess.Popen([str(binary)], cwd=BUILD_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out, err = proc.communicate(timeout=5.0)
    expect(proc.returncode != 0, f"bad ops config was accepted: {out} {err}")
    print("system: ops ok, health=2xx/5xx, metrics=29, logs bounded")


def scenario_shards(binary):
    with Server(binary) as srv:
        seen = set()
        for _ in range(32):
            status, _, body = request("GET", "/", timeout=4.0)
            expect(status == 200, f"shard status {status} {body!r}")
            text = body.decode("utf-8", "replace")
            expect(text.startswith("shard ") and " hits " in text, f"shard body {body!r}")
            seen.add(text.split()[1])
        expect(len(seen) >= 2, f"only one shard answered: {seen}")
        expect(len(seen) <= 4, f"unknown shard ids: {seen}")
        rc, _, err = srv.stop(signal.SIGTERM)
        expect(rc == 0, f"shards SIGTERM rc {rc} {err!r}")
        print(f"system: shards ok, answering={sorted(seen)}")


def scenario_supervisor(supervisor_binary, worker_binary):
    def probe_pid():
        status, _, body = request("GET", "/", timeout=1.0)
        expect(status == 200 and body.startswith(b"pid "), f"supervisor probe {status} {body!r}")
        return int(body.split()[1])

    def collect_pids(deadline_s=3.0):
        seen = set()
        deadline = time.time() + deadline_s
        while time.time() < deadline:
            try:
                seen.add(probe_pid())
            except Exception:  # noqa: BLE001
                pass
            if len(seen) >= 2:
                return seen
            time.sleep(0.01)
        return seen

    def stable_fds(pid, settle=0.35):
        """Minimum fd count over a short settle window (ignores transient probe sockets)."""
        deadline = time.time() + settle
        low = 1 << 30
        while time.time() < deadline:
            try:
                low = min(low, len(os.listdir(f"/proc/{pid}/fd")))
            except OSError:
                return None
            time.sleep(0.01)
        return low

    sup = subprocess.Popen(
        [str(supervisor_binary), str(worker_binary), str(PORT), "2"],
        cwd=BUILD_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    observed = set()
    try:
        initial = set()
        deadline = time.time() + 6.0
        while time.time() < deadline and len(initial) < 2:
            expect(sup.poll() is None, f"supervisor exited early rc={sup.returncode}")
            try:
                initial.add(probe_pid())
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.02)
        expect(len(initial) == 2, f"supervisor did not start two workers: {initial}")
        observed |= initial
        fd_base = stable_fds(sup.pid)

        # Crash one child and verify the survivor keeps serving while a replacement binds.
        survivor = sorted(initial)[1]
        victim = sorted(initial)[0]
        os.kill(victim, signal.SIGKILL)
        failures = []
        stop_hammer = threading.Event()
        replaced = set()

        def hammer_crash():
            while not stop_hammer.is_set():
                try:
                    pid = probe_pid()
                    replaced.add(pid)
                    if pid == victim:
                        failures.append(f"dead pid answered {pid}")
                except Exception as exc:  # noqa: BLE001
                    failures.append(repr(exc))
                time.sleep(0.01)

        hunter = threading.Thread(target=hammer_crash)
        hunter.start()
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if replaced and any(pid != victim and pid != survivor for pid in replaced):
                break
            time.sleep(0.02)
        stop_hammer.set()
        hunter.join(timeout=2.0)
        expect(not failures, f"crash restart lost requests: {failures[:3]}")
        expect(any(pid != victim and pid != survivor for pid in replaced), f"no replacement pid: {replaced}")
        observed |= replaced

        # Wait for reap/close before sampling supervisor fds.
        time.sleep(0.1)
        fd_after_crash = stable_fds(sup.pid)
        expect(fd_after_crash == fd_base, f"supervisor fd leak after crash: {fd_base}->{fd_after_crash}")

        before_hup = collect_pids()
        expect(len(before_hup) == 2, f"expected two workers before HUP: {before_hup}")
        observed |= before_hup
        roll_failures = []
        roll_stop = threading.Event()
        roll_pids = set()

        def hammer_roll():
            while not roll_stop.is_set():
                try:
                    roll_pids.add(probe_pid())
                except Exception as exc:  # noqa: BLE001
                    roll_failures.append(repr(exc))
                time.sleep(0.01)

        roller = threading.Thread(target=hammer_roll)
        roller.start()
        os.kill(sup.pid, signal.SIGHUP)
        deadline = time.time() + 8.0
        new_pids = set()
        while time.time() < deadline:
            new_pids = {pid for pid in roll_pids if pid not in before_hup}
            if len(new_pids) >= 2:
                break
            time.sleep(0.02)
        roll_stop.set()
        roller.join(timeout=2.0)
        expect(len(new_pids) >= 2, f"rolling restart did not replace both workers: {roll_pids}")
        expect(not roll_failures, f"rolling restart lost requests: {roll_failures[:3]}")
        observed |= roll_pids

        # Retired workers are reaped and their listening sockets are gone.
        deadline = time.time() + 3.0
        while time.time() < deadline:
            alive_old = [pid for pid in before_hup if Path(f"/proc/{pid}").exists()]
            if not alive_old:
                break
            time.sleep(0.02)
        alive_old = [pid for pid in before_hup if Path(f"/proc/{pid}").exists()]
        expect(not alive_old, f"old workers still alive after rolling restart: {alive_old}")
        time.sleep(0.1)
        fd_after_roll = stable_fds(sup.pid)
        expect(fd_after_roll == fd_base, f"supervisor fd leak after rolling: {fd_base}->{fd_after_roll}")

        sup.send_signal(signal.SIGTERM)
        out, err = sup.communicate(timeout=10.0)
        expect(sup.returncode == 0, f"supervisor SIGTERM rc={sup.returncode} {out!r} {err!r}")
        deadline = time.time() + 2.0
        while time.time() < deadline:
            alive = [pid for pid in observed if Path(f"/proc/{pid}").exists()]
            if not alive:
                break
            time.sleep(0.02)
        alive = [pid for pid in observed if Path(f"/proc/{pid}").exists()]
        expect(not alive, f"child worker survived supervisor shutdown: {alive}")
        print(f"system: supervisor ok, fds={fd_base}, pids={len(observed)}")
    finally:
        if sup.poll() is None:
            try:
                sup.send_signal(signal.SIGTERM)
                sup.communicate(timeout=5.0)
            except Exception:  # noqa: BLE001
                sup.kill()
                sup.communicate()
        for pid in observed:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except OSError:
                pass


def main():
    hello = build("example.hello.main", "hello")
    scenario_hello(hello)
    print("system: hello ok")
    notes = build("example.notes.main", "notes")
    scenario_notes(notes)
    print("system: notes ok")
    notes_effect = build("example.notes_effect.main", "notes_effect")
    scenario_notes_effect(notes_effect)
    auth = build("example.auth.main", "auth")
    scenario_auth(auth)
    print("system: auth ok")
    static = build("example.static.main", "static")
    scenario_static(static)
    uploads = build("example.uploads.main", "uploads")
    scenario_uploads(uploads)
    streaming = build("example.streaming.main", "streaming")
    scenario_streaming(streaming)
    workers = build("example.workers.main", "workers")
    scenario_workers(workers)
    shards = build("example.shards.main", "shards")
    scenario_shards(shards)
    ops = build("example.ops.main", "ops")
    scenario_ops(ops)
    sup_worker = build("example.supervisor_server.main", "supervisor_server")
    sup = build("example.supervisor.main", "supervisor")
    scenario_supervisor(sup, sup_worker)
    scenario_wire_limits(hello)
    print("system: wire limits ok")
    scenario_drain(hello)
    print("system: drain ok")
    scenario_concurrent(hello)
    print("system: concurrency ok")
    scenario_expect_and_head(hello)
    print("system: expect and head ok")
    scenario_startup_and_restart(hello)
    print("system: startup and restart ok")
    capped = build("example.capped.main", "capped")
    scenario_connection_cap(capped)
    print("system: connection cap ok")
    scenario_body_limits(notes)
    print("system: body limits ok")
    scenario_sigint(hello)
    print("system: sigint ok")
    scenario_short_soak(hello)
    print("system: short soak ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
