#!/usr/bin/env python3
"""deepen_pkg driver: builds and runs, with the current yevc,

1. deepen_pkg_test.yev - 197 self-checks over the new APIs in
   26 std packages (all imported into one program), real kv
   file I/O, real /proc reads. Must print ALL CHECKS PASSED.
2. socket_server.yev   - real TCP server on 18947, driven with
   raw sockets: 302 redirect, 200+ETag+Set-Cookie+CORS, then a
   conditional request with that ETag expecting 304.
3. socket_client.yev   - real TCP client (http_client_roundtrip)
   against a one-shot Python server on 18948; verifies the
   request line carries the percent-encoded query.

Usage: python3 tests/deepen_pkg/run_all.py   (from repo root)
Uses ./target/debug/yevc; set YEVC to override.
"""
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
YEVC = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))

failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


def build(src, out):
    r = subprocess.run([YEVC, "build", str(src), "-o", str(out)],
                       capture_output=True, text=True, timeout=300)
    check(f"build {src.name}", r.returncode == 0,
          (r.stdout + r.stderr)[:2000])
    return r.returncode == 0


def raw_request(port, request):
    with socket.create_connection(("127.0.0.1", port),
                                  timeout=10) as sock:
        sock.sendall(request.encode())
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    return b"".join(chunks).decode(errors="replace")



def main():
    if not Path(YEVC).exists():
        print(f"yevc not found at {YEVC}; run `cargo build` first")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        # 1. self-checking program
        exe = tmp / "deepen_pkg_test"
        if build(HERE / "deepen_pkg_test.yev", exe):
            r = subprocess.run([str(exe)], capture_output=True,
                               text=True, timeout=120)
            print(r.stdout.strip())
            check("deepen_pkg_test exit 0", r.returncode == 0,
                  r.stderr[:500])
            check("deepen_pkg_test all passed",
                  "ALL CHECKS PASSED" in r.stdout
                  and "failed: 0" in r.stdout)

        # 2. YEV server over a real socket
        server_exe = tmp / "socket_server"
        if build(HERE / "socket_server.yev", server_exe):
            proc = subprocess.Popen(
                [str(server_exe)], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            try:
                # Retry the first request until the listener is up.
                resp1 = ""
                for _ in range(50):
                    try:
                        resp1 = raw_request(
                            18947,
                            "GET /old HTTP/1.1\r\n"
                            "Host: x\r\nConnection: close\r\n\r\n")
                        break
                    except OSError:
                        time.sleep(0.1)
                check("server 302 redirect",
                      "302" in resp1.splitlines()[0]
                      and "Location: /item" in resp1, resp1[:300])
                resp2 = raw_request(
                    18947,
                    "GET /item HTTP/1.1\r\nHost: x\r\n"
                    "Connection: close\r\n\r\n")
                check("server 200 payload",
                      "200" in resp2.splitlines()[0]
                      and "deepen-payload" in resp2, resp2[:300])
                check("server set-cookie",
                      "Set-Cookie: sid=xyz" in resp2
                      and "HttpOnly" in resp2
                      and "SameSite=Strict" in resp2, resp2[:500])
                check("server cors",
                      "Access-Control-Allow-Origin: "
                      "https://app.example" in resp2, resp2[:500])
                m = re.search(r"ETag: (\S+)", resp2)
                check("server etag present", m is not None,
                      resp2[:500])
                etag = m.group(1) if m else '""'
                resp3 = raw_request(
                    18947,
                    "GET /item HTTP/1.1\r\nHost: x\r\n"
                    f"If-None-Match: {etag}\r\n"
                    "Connection: close\r\n\r\n")
                check("server 304 conditional",
                      "304" in resp3.splitlines()[0], resp3[:300])
                out, _ = proc.communicate(timeout=30)
                check("server exit 0", proc.returncode == 0, out)
            finally:
                if proc.poll() is None:
                    proc.kill()

        # 3. YEV client against a Python server
        client_exe = tmp / "socket_client"
        if build(HERE / "socket_client.yev", client_exe):
            received = {}

            def serve_once():
                with socket.socket() as srv:
                    srv.setsockopt(socket.SOL_SOCKET,
                                   socket.SO_REUSEADDR, 1)
                    srv.bind(("127.0.0.1", 18948))
                    srv.listen(1)
                    srv.settimeout(30)
                    conn, _ = srv.accept()
                    with conn:
                        data = b""
                        while b"\r\n\r\n" not in data:
                            chunk = conn.recv(65536)
                            if not chunk:
                                break
                            data += chunk
                        received["request"] = data.decode(
                            errors="replace")
                        body = "pong-deepened"
                        conn.sendall(
                            ("HTTP/1.1 200 OK\r\n"
                             f"Content-Length: {len(body)}\r\n"
                             "Connection: close\r\n\r\n"
                             + body).encode())

            thread = threading.Thread(target=serve_once,
                                      daemon=True)
            thread.start()
            time.sleep(0.2)
            r = subprocess.run([str(client_exe)],
                               capture_output=True, text=True,
                               timeout=60)
            thread.join(timeout=10)
            check("client exit 0", r.returncode == 0,
                  r.stdout + r.stderr)
            check("client saw response",
                  "CLIENT OK" in r.stdout, r.stdout)
            check("client encoded query",
                  "GET /search?q=yev%20lang%26co HTTP/1.1"
                  in received.get("request", ""),
                  received.get("request", "")[:300])

    if failures:
        print(f"{len(failures)} deepen_pkg check(s) failed")
        return 1
    print("all deepen_pkg checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
