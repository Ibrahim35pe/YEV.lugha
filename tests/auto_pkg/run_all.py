#!/usr/bin/env python3
"""auto_pkg driver: real-socket and cross-tool checks for the
websocket / dns / zip / http-chunked / sqlite / range deepening.

1. auto_pkg_test.yev  - 113 unit checks in one program.
2. ws_server.yev      - Python raw WebSocket client: handshake,
   masked text, fragmented message, ping->pong, binary echo,
   close; second run: unmasked client frame gets close 1002.
3. ws_client.yev      - YEV client against a raw Python server
   that verifies client masking and fragmented sends.
4. dns_client.yev     - YEV resolver against a fake DNS-over-TCP
   server (compression pointers, CNAME+A, NXDOMAIN+SOA).
5. http_chunked_server.yev - fragmented chunked POST with chunk
   extensions and a trailer; TE+Content-Length refused (400);
   Expect: 100-continue honoured.
6. http_chunked_client.yev - chunked response with trailer from
   a server that then holds the socket open: the client must
   finish on the terminating chunk, not EOF.
7. range_server.yev   - 206 slice, suffix range, 416, stale
   If-Range full body.
8. zip_tool.yev       - YEV-written archive verified by Python
   zipfile (incl. CRC); Python stored archive with comment read
   by YEV; Python deflated archive refused by name/method.
9. sqlite_read.yev    - database written by Python sqlite3
   (512-byte pages, interior b-tree, overflow text, float/null/
   blob) read back by YEV.

Usage: python3 tests/auto_pkg/run_all.py   (from repo root)
Uses ./target/debug/yevc; set YEVC to override.
"""
import base64
import hashlib
import os
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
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


def run(exe, *args, timeout=60):
    return subprocess.run([str(exe), *args], capture_output=True,
                          text=True, timeout=timeout)


def connect_retry(port, timeout=10):
    deadline = time.time() + timeout
    while True:
        try:
            return socket.create_connection(("127.0.0.1", port),
                                            timeout=10)
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.1)


def recv_until(sock, marker):
    data = b""
    while marker not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    return data


def recv_all(sock):
    chunks = []
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


# ---- websocket helpers (raw RFC 6455) ----

def ws_frame(opcode, payload, mask=None, fin=True):
    b0 = (0x80 if fin else 0) | opcode
    mask_bit = 0x80 if mask is not None else 0
    if len(payload) < 126:
        header = bytes([b0, mask_bit | len(payload)])
    elif len(payload) <= 65535:
        header = bytes([b0, mask_bit | 126]) + struct.pack(
            ">H", len(payload))
    else:
        header = bytes([b0, mask_bit | 127]) + struct.pack(
            ">Q", len(payload))
    if mask is None:
        return header + payload
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return header + mask + masked


def ws_read_frame(sock, buf):
    """Returns (fin, opcode, payload, masked, rest_buffer)."""
    while len(buf) < 2:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("eof in frame header")
        buf += chunk
    b0, b1 = buf[0], buf[1]
    fin = bool(b0 & 0x80)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    offset = 2
    if length == 126:
        while len(buf) < offset + 2:
            buf += sock.recv(65536)
        length = struct.unpack(">H", buf[offset:offset + 2])[0]
        offset += 2
    elif length == 127:
        while len(buf) < offset + 8:
            buf += sock.recv(65536)
        length = struct.unpack(">Q", buf[offset:offset + 8])[0]
        offset += 8
    mask = None
    if masked:
        while len(buf) < offset + 4:
            buf += sock.recv(65536)
        mask = buf[offset:offset + 4]
        offset += 4
    while len(buf) < offset + length:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("eof in frame payload")
        buf += chunk
    payload = buf[offset:offset + length]
    rest = buf[offset + length:]
    if mask is not None:
        payload = bytes(b ^ mask[i % 4]
                        for i, b in enumerate(payload))
    return fin, opcode, payload, masked, rest


WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def ws_accept(key):
    digest = hashlib.sha1((key + WS_GUID).encode()).digest()
    return base64.b64encode(digest).decode()


def test_ws_server(exe):
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        with connect_retry(19101) as sock:
            key = base64.b64encode(b"0123456789abcdef").decode()
            sock.sendall((
                "GET /chat HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            resp = recv_until(sock, b"\r\n\r\n")
            head, _, rest = resp.partition(b"\r\n\r\n")
            check("ws server 101", b"101" in head.splitlines()[0],
                  head[:200])
            check("ws server accept key",
                  f"Sec-WebSocket-Accept: {ws_accept(key)}".encode()
                  in head, head[:300])
            mask = b"\x11\x22\x33\x44"
            # Masked text, sent in two TCP pieces.
            frame = ws_frame(1, b"hello", mask)
            sock.sendall(frame[:3])
            time.sleep(0.05)
            sock.sendall(frame[3:])
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server echo text",
                  op == 1 and payload == b"echo:hello"
                  and not masked, f"{op} {payload} masked={masked}")
            # Fragmented message with an interleaved ping.
            sock.sendall(ws_frame(1, b"frag", mask, fin=False))
            sock.sendall(ws_frame(9, b"hb", mask))
            sock.sendall(ws_frame(0, b"mented", mask))
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server pong", op == 10 and payload == b"hb",
                  f"{op} {payload}")
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server reassembled",
                  op == 1 and payload == b"echo:fragmented",
                  f"{op} {payload}")
            # Binary echo with 16-bit length.
            blob = bytes(range(256)) * 2
            sock.sendall(ws_frame(2, blob, mask))
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server binary echo",
                  op == 2 and payload == blob,
                  f"{op} len={len(payload)}")
            # Close handshake.
            sock.sendall(ws_frame(8, struct.pack(">H", 1000)
                                  + b"bye", mask))
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server close echo",
                  op == 8 and payload[:2] == struct.pack(">H", 1000),
                  f"{op} {payload}")
        out, _ = proc.communicate(timeout=30)
        check("ws server exit 0", proc.returncode == 0, out)
    finally:
        if proc.poll() is None:
            proc.kill()

    # Unmasked client frame must fail the connection with 1002.
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        with connect_retry(19101) as sock:
            key = base64.b64encode(b"0123456789abcdef").decode()
            sock.sendall((
                "GET / HTTP/1.1\r\nHost: x\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            resp = recv_until(sock, b"\r\n\r\n")
            _, _, rest = resp.partition(b"\r\n\r\n")
            sock.sendall(ws_frame(1, b"unmasked", mask=None))
            fin, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws server rejects unmasked with 1002",
                  op == 8 and len(payload) >= 2
                  and struct.unpack(">H", payload[:2])[0] == 1002,
                  f"{op} {payload}")
        out, _ = proc.communicate(timeout=30)
        check("ws server exit 0 after protocol error",
              proc.returncode == 0, out)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_ws_client(exe):
    errors = []

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19102))
                srv.listen(1)
                srv.settimeout(30)
                conn, _ = srv.accept()
                with conn:
                    data = recv_until(conn, b"\r\n\r\n")
                    head, _, rest = data.partition(b"\r\n\r\n")
                    assert b"GET /chat HTTP/1.1" in head, head
                    assert b"Sec-WebSocket-Key: " \
                        b"dGhlIHNhbXBsZSBub25jZQ==" in head, head
                    conn.sendall((
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        "Sec-WebSocket-Accept: "
                        + ws_accept("dGhlIHNhbXBsZSBub25jZQ==")
                        + "\r\n\r\n").encode())
                    fin, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert masked, "client frame was not masked"
                    assert (op, payload) == (1, b"hello server"), \
                        (op, payload)
                    conn.sendall(ws_frame(1, b"hello client"))
                    fin, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert (op, payload) == (9, b"hb"), (op, payload)
                    conn.sendall(ws_frame(10, b"hb"))
                    conn.sendall(ws_frame(1, b"after ping"))
                    fin, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert not fin and payload == b"frag", \
                        (fin, payload)
                    fin, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert fin and op == 0 \
                        and payload == b"mented", (fin, op, payload)
                    conn.sendall(ws_frame(1, b"got fragmented"))
                    fin, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert op == 8, (op, payload)
                    assert struct.unpack(">H", payload[:2])[0] \
                        == 1000, payload
        except Exception as exc:  # noqa: BLE001 - reported below
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    r = run(exe)
    thread.join(timeout=10)
    check("ws client exit 0", r.returncode == 0, r.stdout + r.stderr)
    check("ws client ok marker", "WS CLIENT OK" in r.stdout,
          r.stdout)
    check("ws client server-side assertions", not errors,
          "; ".join(errors))


# ---- dns fake server ----

def dns_name_wire(name):
    out = b""
    for label in name.rstrip(".").split("."):
        out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def test_dns_client(exe):
    errors = []
    seen = []

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19103))
                srv.listen(2)
                srv.settimeout(30)
                for _ in range(2):
                    conn, _ = srv.accept()
                    with conn:
                        raw = b""
                        while len(raw) < 2:
                            raw += conn.recv(65536)
                        length = struct.unpack(">H", raw[:2])[0]
                        while len(raw) < 2 + length:
                            raw += conn.recv(65536)
                        query = raw[2:2 + length]
                        qid, flags, qd = struct.unpack(
                            ">HHH", query[:6])
                        assert qd == 1 and flags & 0x0100, query[:6]
                        # Question ends with qtype+qclass.
                        question = query[12:]
                        qname_wire = question[:-4]
                        qtype = struct.unpack(
                            ">H", question[-4:-2])[0]
                        seen.append((qid, qtype))
                        if qid == 4660:
                            header = struct.pack(
                                ">HHHHHH", qid, 0x8180, 1, 2, 0, 0)
                            answers = (
                                b"\xc0\x0c" + struct.pack(
                                    ">HHIH", 5, 1, 300,
                                    len(dns_name_wire(
                                        "example.com")))
                                + dns_name_wire("example.com")
                                + b"\xc0\x0c" + struct.pack(
                                    ">HHIH", 1, 1, 300, 4)
                                + bytes([93, 184, 216, 34]))
                            message = header + question + answers
                        else:
                            header = struct.pack(
                                ">HHHHHH", qid, 0x8183, 1, 0, 1, 0)
                            soa_rdata = (
                                dns_name_wire("ns.example.com")
                                + dns_name_wire(
                                    "hostmaster.example.com")
                                + struct.pack(">IIIII", 2026122501,
                                              7200, 3600, 1209600,
                                              300))
                            authority = (
                                b"\xc0\x0c" + struct.pack(
                                    ">HHIH", 6, 1, 300,
                                    len(soa_rdata)) + soa_rdata)
                            message = header + question + authority
                        conn.sendall(struct.pack(">H", len(message))
                                     + message)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    r = run(exe)
    thread.join(timeout=10)
    check("dns client exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    check("dns cname answer",
          "CNAME www.example.com example.com ttl=300" in r.stdout,
          r.stdout)
    check("dns a answer",
          "A www.example.com 93.184.216.34 ttl=300" in r.stdout,
          r.stdout)
    check("dns nxdomain", "missing rcode NXDOMAIN" in r.stdout,
          r.stdout)
    check("dns soa authority",
          "authority SOA ns.example.com "
          "hostmaster.example.com 2026122501" in r.stdout, r.stdout)
    check("dns server saw queries", seen == [(4660, 1), (4661, 1)],
          repr(seen))
    check("dns server assertions", not errors, "; ".join(errors))


# ---- http chunked ----

def decode_chunked(raw):
    body = b""
    pos = 0
    while True:
        eol = raw.index(b"\r\n", pos)
        size = int(raw[pos:eol].split(b";")[0], 16)
        pos = eol + 2
        if size == 0:
            break
        body += raw[pos:pos + size]
        pos += size + 2
    return body


def one_http_server_run(exe, send_fn):
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        with connect_retry(19104) as sock:
            response = send_fn(sock)
        out, _ = proc.communicate(timeout=30)
        check("http chunked server exit 0", proc.returncode == 0,
              out)
        return response
    finally:
        if proc.poll() is None:
            proc.kill()


def test_http_chunked_server(exe):
    def fragmented(sock):
        sock.sendall(b"POST /echo HTTP/1.1\r\nHost: x\r\n"
                     b"Transfer-Encoding: chunked\r\n\r\n")
        time.sleep(0.05)
        sock.sendall(b"5;foo=bar\r\nhello\r\n")
        time.sleep(0.05)
        sock.sendall(b"6\r\n world\r\n0\r\nX-T: 1\r\n\r\n")
        return recv_all(sock)

    resp = one_http_server_run(exe, fragmented)
    head, _, body = resp.partition(b"\r\n\r\n")
    check("http chunked 200", b"200" in head.splitlines()[0],
          head[:200])
    check("http chunked response is chunked",
          b"Transfer-Encoding: chunked" in head, head[:300])
    check("http chunked echo body",
          decode_chunked(body) == b"POST hello world", body[:200])

    def smuggling(sock):
        sock.sendall(b"POST / HTTP/1.1\r\nHost: x\r\n"
                     b"Content-Length: 4\r\n"
                     b"Transfer-Encoding: chunked\r\n\r\n"
                     b"0\r\n\r\n")
        return recv_all(sock)

    resp = one_http_server_run(exe, smuggling)
    check("http te+cl refused 400",
          b"400" in resp.splitlines()[0], resp[:200])

    def expect_continue(sock):
        sock.sendall(b"POST /echo HTTP/1.1\r\nHost: x\r\n"
                     b"Transfer-Encoding: chunked\r\n"
                     b"Expect: 100-continue\r\n\r\n")
        interim = recv_until(sock, b"\r\n\r\n")
        check("http 100 continue sent", b"100" in interim,
              interim[:200])
        sock.sendall(b"4\r\ndata\r\n0\r\n\r\n")
        return recv_all(sock)

    resp = one_http_server_run(exe, expect_continue)
    head, _, body = resp.partition(b"\r\n\r\n")
    check("http expect echo body",
          decode_chunked(body) == b"POST data", body[:200])


def test_http_chunked_client(exe):
    errors = []

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19105))
                srv.listen(1)
                srv.settimeout(30)
                conn, _ = srv.accept()
                with conn:
                    request = recv_until(conn, b"\r\n\r\n")
                    assert b"GET /stream HTTP/1.1" in request, \
                        request
                    conn.sendall(b"HTTP/1.1 200 OK\r\n"
                                 b"Transfer-Encoding: chunked\r\n"
                                 b"\r\n")
                    time.sleep(0.05)
                    conn.sendall(b"7\r\nchunked\r\n")
                    time.sleep(0.05)
                    conn.sendall(b"9\r\n response\r\n0\r\n"
                                 b"X-Checksum: abc\r\n\r\n")
                    # Hold the socket open: a client waiting for
                    # EOF would stall here for 3 seconds.
                    time.sleep(3)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    started = time.time()
    r = run(exe, timeout=30)
    elapsed = time.time() - started
    check("http chunked client exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    check("http chunked client body",
          "body chunked response" in r.stdout, r.stdout)
    check("http chunked client trailer",
          "X-Checksum: abc" in r.stdout, r.stdout)
    check("http chunked client did not wait for eof",
          elapsed < 2.5, f"{elapsed:.2f}s")
    thread.join(timeout=10)
    check("http chunked client server assertions", not errors,
          "; ".join(errors))


def test_range_server(exe):
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        def request(extra):
            with connect_retry(19106) as sock:
                sock.sendall(("GET /file HTTP/1.1\r\nHost: x\r\n"
                              + extra
                              + "Connection: close\r\n\r\n").encode())
                return recv_all(sock)

        resp = request("Range: bytes=2-5\r\n")
        head, _, body = resp.partition(b"\r\n\r\n")
        check("range 206", b"206" in head.splitlines()[0],
              head[:200])
        check("range content-range",
              b"Content-Range: bytes 2-5/36" in head, head[:400])
        check("range body slice", body == b"2345", body[:100])

        resp = request("Range: bytes=-4\r\n")
        head, _, body = resp.partition(b"\r\n\r\n")
        check("range suffix", body == b"wxyz", body[:100])

        resp = request("Range: bytes=100-200\r\n")
        head, _, body = resp.partition(b"\r\n\r\n")
        check("range 416", b"416" in head.splitlines()[0]
              and b"Content-Range: bytes */36" in head,
              head[:400])

        resp = request('Range: bytes=0-3\r\nIf-Range: "stale"\r\n')
        head, _, body = resp.partition(b"\r\n\r\n")
        check("range stale if-range full body",
              b"200" in head.splitlines()[0] and len(body) == 36,
              head[:200] + body[:100])
        out, _ = proc.communicate(timeout=30)
        check("range server exit 0", proc.returncode == 0, out)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_zip(exe, tmp):
    archive = tmp / "yev-made.zip"
    r = run(exe, "write", str(archive))
    check("zip write exit 0", r.returncode == 0, r.stdout + r.stderr)
    with zipfile.ZipFile(archive) as zf:
        check("zip python testzip crc", zf.testzip() is None)
        check("zip python names",
              zf.namelist() == ["hello.txt", "dir/",
                                "dir/all-bytes.bin"],
              repr(zf.namelist()))
        check("zip python hello content",
              zf.read("hello.txt") == b"hello from yev zip")
        check("zip python binary content",
              zf.read("dir/all-bytes.bin") == bytes(range(256)))
        info = zf.getinfo("hello.txt")
        check("zip python dos date",
              info.date_time == (2026, 12, 25, 12, 30, 0),
              repr(info.date_time))

    stored = tmp / "python-stored.zip"
    with zipfile.ZipFile(stored, "w",
                         compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("hello.txt", "hello from python")
        zf.writestr("other.txt", "second")
        zf.comment = b"made by python"
    r = run(exe, "read", str(stored))
    check("zip read stored exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    check("zip read stored entries", "entries 2" in r.stdout,
          r.stdout)
    check("zip read comment", "comment made by python" in r.stdout,
          r.stdout)
    check("zip read hello", "hello.txt=hello from python"
          in r.stdout, r.stdout)

    deflated = tmp / "python-deflated.zip"
    with zipfile.ZipFile(deflated, "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("hello.txt", "compressible " * 50)
    r = run(exe, "read", str(deflated))
    check("zip deflated refused", r.returncode == 1
          and "unsupported compression method 8" in r.stdout,
          r.stdout + r.stderr)


def test_sqlite(exe, tmp):
    db_path = tmp / "users.db"
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA page_size=512")
    conn.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, "
        "score REAL, data BLOB, note TEXT)")
    conn.execute("CREATE INDEX idx_users_name ON users(name)")
    rows = [(i, f"user-{i}", i * 0.5, bytes([i % 256]) * 3,
             None if i % 7 == 0 else f"note {i}")
            for i in range(1, 201)]
    conn.executemany("INSERT INTO users VALUES (?,?,?,?,?)", rows)
    # Overflow: 5000-char text on 512-byte pages; float 2.5 row
    # is id 5 above (5 * 0.5). Blob length 3.
    big = "A" + "x" * 4998 + "Z"
    conn.execute("INSERT INTO users VALUES (?,?,?,?,?)",
                 (201, big, 9.25, b"\x00\xff", None))
    conn.commit()
    conn.close()

    r = run(exe, str(db_path))
    check("sqlite read exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    for marker in ["page_size 512", "encoding utf-8",
                   "schema table users", "schema index "
                   "idx_users_name", "users_rows 201",
                   "ok_rows 201", "last_rowid 201",
                   "big_text_len 5000", "big_first_byte 65",
                   "big_last_byte 90", "float_seen true",
                   "null_seen true", "blob_len 3",
                   "first_name user-1", "first_rowid 1",
                   "SQLITE READ OK"]:
        check(f"sqlite marker {marker!r}", marker in r.stdout,
              r.stdout)


def main():
    if not Path(YEVC).exists():
        print(f"yevc not found at {YEVC}; run `cargo build` first")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        exe = tmp / "auto_pkg_test"
        if build(HERE / "auto_pkg_test.yev", exe):
            r = run(exe, timeout=120)
            print(r.stdout.strip())
            check("auto_pkg_test exit 0", r.returncode == 0,
                  r.stderr[:500])
            check("auto_pkg_test all passed",
                  "ALL CHECKS PASSED" in r.stdout
                  and "failed: 0" in r.stdout)
        programs = {}
        for name in ["ws_server", "ws_client", "dns_client",
                     "http_chunked_server", "http_chunked_client",
                     "range_server", "zip_tool", "sqlite_read"]:
            out = tmp / name
            if build(HERE / f"{name}.yev", out):
                programs[name] = out
        if "ws_server" in programs:
            test_ws_server(programs["ws_server"])
        if "ws_client" in programs:
            test_ws_client(programs["ws_client"])
        if "dns_client" in programs:
            test_dns_client(programs["dns_client"])
        if "http_chunked_server" in programs:
            test_http_chunked_server(programs["http_chunked_server"])
        if "http_chunked_client" in programs:
            test_http_chunked_client(programs["http_chunked_client"])
        if "range_server" in programs:
            test_range_server(programs["range_server"])
        if "zip_tool" in programs:
            test_zip(programs["zip_tool"], tmp)
        if "sqlite_read" in programs:
            test_sqlite(programs["sqlite_read"], tmp)
    if failures:
        print(f"{len(failures)} auto_pkg check(s) failed")
        return 1
    print("all auto_pkg checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
