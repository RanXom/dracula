#!/usr/bin/env python3
"""System tests for Dracula example servers.

Builds the tracked Blood examples in release mode, runs the resulting binaries
on 127.0.0.1:8080, and checks behavior over real sockets and signals.
"""
import http.client
import json
import concurrent.futures
import os
import signal
import socket
import subprocess
import sys
import tempfile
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
    streaming = build("example.streaming.main", "streaming")
    scenario_streaming(streaming)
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
