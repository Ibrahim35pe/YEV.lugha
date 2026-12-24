#!/usr/bin/env python3
"""Chapter 20.17 packages test driver.

Builds and runs:
  1. packages2.yev      - self-checking db/geo/game/audio/vision/
                          server-dispatch program; stdout must match
                          packages2.expected exactly, exit 0.
  1b. all_std.yev       - all pre-existing std packages + the six
                          new ones in one program (name collisions).
  2. server_socket.yev  - real TCP server on port 18931, driven
                          with raw sockets below (6 requests:
                          param route, middleware 401, fragmented
                          POST echo, 404, 405, public route).
Also verifies the WAV file the YEV program wrote with Python's
wave module, and the PGM header bytes.

Usage: python3 tests/packages2/run_tests.py   (from repo root)
"""
import pathlib
import socket
import subprocess
import sys
import time
import wave

ROOT = pathlib.Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = pathlib.Path("/tmp/yev-packages2-bin")
TMP.mkdir(exist_ok=True)

failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


def build(src, out):
    r = subprocess.run([str(YEVC), "build", str(src), "-o", str(out)],
                       capture_output=True, text=True, cwd=ROOT)
    check(f"build {src.name}", r.returncode == 0, r.stderr.strip())
    return r.returncode == 0


def main():
    if not YEVC.exists():
        print("yevc not built; run `cargo build` first", file=sys.stderr)
        return 2

    # --- 1. self-checking packages program ---
    exe = TMP / "packages2"
    if build(ROOT / "tests/packages2/packages2.yev", exe):
        r = subprocess.run([str(exe)], capture_output=True, text=True,
                           timeout=60)
        expected = (ROOT / "tests/packages2/packages2.expected") \
            .read_text()
        print(r.stdout, end="")
        check("packages2 exit 0", r.returncode == 0,
              f"exit={r.returncode} stderr={r.stderr.strip()}")
        check("packages2 stdout == packages2.expected",
              r.stdout == expected,
              "diff:\n--- got ---\n" + r.stdout +
              "--- want ---\n" + expected)
        # WAV written by YEV must be a real WAV to Python.
        with wave.open("/tmp/yev-packages2.wav") as w:
            check("wav params (1ch/16bit/8000Hz/2000 frames)",
                  (w.getnchannels(), w.getsampwidth(),
                   w.getframerate(), w.getnframes()) == (1, 2, 8000, 2000),
                  str(w.getparams()))
        pgm = pathlib.Path("/tmp/yev-packages2.pgm").read_bytes()
        check("pgm header + raster size",
              pgm.startswith(b"P5\n5 5\n255\n") and len(pgm) == 11 + 25,
              repr(pgm[:20]))

    # --- 1b. coexistence with every pre-existing std package ---
    exe_all = TMP / "all_std"
    if build(ROOT / "tests/packages2/all_std.yev", exe_all):
        r = subprocess.run([str(exe_all)], capture_output=True,
                           text=True, timeout=60)
        check("all std packages coexist",
              r.returncode == 0
              and "all std packages coexist" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")

    # --- 2. real socket server ---
    exe2 = TMP / "server_socket"
    if build(ROOT / "tests/packages2/server_socket.yev", exe2):
        proc = subprocess.Popen([str(exe2)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)

        def request(raw_parts, wait=0.0):
            """Send raw request (optionally fragmented), read reply."""
            for _ in range(100):
                try:
                    s = socket.create_connection(("127.0.0.1", 18931),
                                                 timeout=5)
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("server never listened")
            for part in raw_parts:
                s.sendall(part)
                if wait:
                    time.sleep(wait)
            chunks = []
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data)
            s.close()
            return b"".join(chunks).decode("utf-8", "replace")

        try:
            r = request([b"GET /hello/ibrahim HTTP/1.1\r\nHost: x\r\n"
                         b"X-Token: secret\r\n\r\n"])
            check("socket param route 200 hello ibrahim",
                  r.startswith("HTTP/1.1 200") and r.endswith("hello ibrahim"), r)

            r = request([b"GET /hello/ibrahim HTTP/1.1\r\nHost: x\r\n\r\n"])
            check("socket middleware 401",
                  r.startswith("HTTP/1.1 401") and "unauthorized" in r, r)

            body = b'{"msg":"fragmented body works"}'
            head = (b"POST /echo HTTP/1.1\r\nHost: x\r\nX-Token: secret\r\n"
                    b"Content-Type: application/json\r\nContent-Length: "
                    + str(len(body)).encode() + b"\r\n\r\n")
            # Fragment head and body into small pieces with delays.
            parts = [head[i:i + 7] for i in range(0, len(head), 7)] + \
                    [body[i:i + 5] for i in range(0, len(body), 5)]
            r = request(parts, wait=0.01)
            check("socket fragmented POST echo 201",
                  r.startswith("HTTP/1.1 201")
                  and r.endswith('{"echo":"' + body.decode() + '"}'), r)

            r = request([b"GET /missing HTTP/1.1\r\nX-Token: secret\r\n\r\n"])
            check("socket 404", r.startswith("HTTP/1.1 404"), r)

            r = request([b"DELETE /echo HTTP/1.1\r\nX-Token: secret\r\n\r\n"])
            check("socket 405", r.startswith("HTTP/1.1 405"), r)

            r = request([b"GET /public HTTP/1.1\r\nHost: x\r\n\r\n"])
            check("socket public no-auth 200",
                  r.startswith("HTTP/1.1 200") and r.endswith("public"), r)
        finally:
            try:
                out, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
                check("server exited after 6 requests", False, out)
            else:
                check("server exited 0 after 6 requests",
                      proc.returncode == 0 and "served 6 requests" in out,
                      f"exit={proc.returncode} out={out!r}")

    if failures:
        print(f"\n{len(failures)} FAILURE(S): {failures}")
        return 1
    print("\nALL PACKAGE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
