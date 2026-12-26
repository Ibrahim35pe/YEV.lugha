#!/usr/bin/env python3
"""HTTP/2 check for YEV (wave 5, track 2).

Completion criteria (declared before implementation, from
RFC 9113 + RFC 7541 + competitor parity -- Go net/http +
x/net/http2, Rust h2/hyper, nghttp2): frame layer for all
ten frame types incl. padding and CONTINUATION, HPACK
with static + dynamic tables, Huffman, table-size updates
and never-indexed sensitive fields, stream multiplexing
with the full state machine, connection + stream flow
control in both directions (incl. INITIAL_WINDOW_SIZE
changes), SETTINGS validation/ACK, PING/GOAWAY/RST/
PRIORITY, header validation (pseudo-headers, lowercase,
connection-specific fields, content-length vs DATA),
connection errors as GOAWAY and stream errors as
RST_STREAM, h2c prior-knowledge and TLS ALPN "h2"
client + server. Named gaps: no server push, no
HTTP/1.1 Upgrade, PRIORITY recorded not scheduled, no
background reader/timeouts (sync event pump).

Verification layers:
  1. RFC 7541 Appendix C: tests/http2/unit.yev encodes
     C.2.3/C.3/C.4/C.5.1-2/C.6.1-2 byte for byte and
     decodes C.2/C.3/C.4/C.5/C.6 with dynamic-table
     sizes; Huffman all-bytes round trip cross-checked
     against libnghttp2's inflater when available.
  2. YEV client <-> YEV server over real sockets: fetch,
     100000-byte echo upload, 200000-byte download,
     3-stream multiplexing, PING, sequential requests,
     small-window flow control.
  3. Real external peer: curl (nghttp2) as client against
     the YEV server, h2c prior knowledge and TLS ALPN,
     GET/POST/big; Python ssl with ALPN h2 both ways.
  4. Independent raw-socket Python HTTP/2 peer (frame
     layer written from RFC 9113; HPACK via libnghttp2
     deflate/inflate when available) against the YEV
     server and as a server for the YEV client:
     multiplexing, flow-control enforcement and
     replenishment, header-table-size shrink, GOAWAY/RST
     handling, and a malformed-frame battery (bad
     preface, first frame not SETTINGS, invalid SETTINGS
     values, bad PING/RST/WINDOW_UPDATE lengths and
     increments, DATA on idle stream, uppercase header,
     interleaved CONTINUATION, PUSH_PROMISE, oversized
     frame, HPACK errors, flow-control overflow).
"""
import ctypes
import hashlib
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))
PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"

failures = []
checks = 0


def check(name, cond, detail=""):
    global checks
    checks += 1
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------- libnghttp2 HPACK (real external codec) ----------

class _NV(ctypes.Structure):
    _fields_ = [("name", ctypes.POINTER(ctypes.c_uint8)),
                ("value", ctypes.POINTER(ctypes.c_uint8)),
                ("namelen", ctypes.c_size_t),
                ("valuelen", ctypes.c_size_t),
                ("flags", ctypes.c_uint8)]


def load_nghttp2():
    for name in ("libnghttp2.so.14", "libnghttp2.so"):
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


NG = load_nghttp2()


class Hpack:
    """HPACK encode/decode via libnghttp2 when available;
    otherwise a minimal literal-only encoder and no decoder
    (header-content checks are then reported as skipped)."""

    def __init__(self, table_size=4096):
        self.deflater = None
        self.inflater = None
        if NG is not None:
            self.deflater = ctypes.c_void_p()
            assert NG.nghttp2_hd_deflate_new(
                ctypes.byref(self.deflater), table_size) == 0
            self.inflater = ctypes.c_void_p()
            assert NG.nghttp2_hd_inflate_new(
                ctypes.byref(self.inflater), table_size) == 0

    def encode(self, headers):
        if NG is None:
            out = bytearray()
            for name, value in headers:
                out.append(0x00)
                out.append(len(name))
                out += name.encode()
                out.append(len(value))
                out += value.encode()
            return bytes(out)
        nvs = []
        keep = []
        for name, value in headers:
            nb = (ctypes.c_uint8 * len(name)).from_buffer_copy(
                name.encode())
            vb = (ctypes.c_uint8 * len(value)).from_buffer_copy(
                value.encode())
            keep += [nb, vb]
            nvs.append(_NV(nb, vb, len(name), len(value), 0))
        array = (_NV * len(nvs))(*nvs)
        bound = NG.nghttp2_hd_deflate_bound(
            self.deflater, array, len(nvs))
        buf = (ctypes.c_uint8 * bound)()
        n = NG.nghttp2_hd_deflate_hd(
            self.deflater, buf, bound, array, len(nvs))
        assert n > 0, n
        return bytes(buf[:n])

    def decode(self, block):
        if NG is None:
            return None
        out = []
        pos = 0
        while pos < len(block):
            nv = _NV()
            flags = ctypes.c_int(0)
            buf = (ctypes.c_uint8 * (len(block) - pos)
                   ).from_buffer_copy(block[pos:])
            n = NG.nghttp2_hd_inflate_hd2(
                self.inflater, ctypes.byref(nv),
                ctypes.byref(flags), buf, len(block) - pos, 1)
            assert n >= 0, n
            pos += n
            if flags.value & 2:  # EMIT
                out.append((bytes(nv.name[:nv.namelen]).decode("latin1"),
                            bytes(nv.value[:nv.valuelen]).decode("latin1")))
            if n == 0:
                break
        NG.nghttp2_hd_inflate_end_headers(self.inflater)
        return out

    def set_decode_table_size(self, size):
        if NG is not None:
            NG.nghttp2_hd_inflate_change_table_size(
                self.inflater, size)

    def dynamic_table_size(self):
        if NG is None:
            return -1
        return NG.nghttp2_hd_inflate_get_dynamic_table_size(
            self.inflater)


# ---------- raw HTTP/2 peer (RFC 9113 frame layer) ----------

def frame(ftype, flags, stream_id, payload=b""):
    return (len(payload).to_bytes(3, "big")
            + bytes([ftype, flags])
            + (stream_id & 0x7FFFFFFF).to_bytes(4, "big")
            + payload)


def settings_payload(pairs):
    out = bytearray()
    for ident, value in pairs:
        out += ident.to_bytes(2, "big")
        out += value.to_bytes(4, "big")
    return bytes(out)


class RawPeer:
    def __init__(self, sock):
        self.sock = sock
        self.sock.settimeout(10)
        self.buf = b""
        self.hpack = Hpack()
        self.log = []

    def send(self, data):
        self.sock.sendall(data)

    def send_frame(self, ftype, flags, stream_id, payload=b""):
        self.send(frame(ftype, flags, stream_id, payload))

    def _fill(self, need):
        while len(self.buf) < need:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("peer closed")
            self.buf += chunk

    def recv_exact(self, count):
        self._fill(count)
        out, self.buf = self.buf[:count], self.buf[count:]
        return out

    def recv_frame(self):
        header = self.recv_exact(9)
        length = int.from_bytes(header[0:3], "big")
        ftype, flags = header[3], header[4]
        stream_id = int.from_bytes(header[5:9], "big") & 0x7FFFFFFF
        payload = self.recv_exact(length) if length else b""
        self.log.append((ftype, flags, stream_id, payload))
        return ftype, flags, stream_id, payload

    def recv_until(self, predicate, limit=200):
        """Read frames until predicate(frame) is true;
        returns the list of frames read (last one matches)."""
        got = []
        for _ in range(limit):
            item = self.recv_frame()
            got.append(item)
            if predicate(item):
                return got
        raise AssertionError(f"predicate not met; got {got}")

    def client_handshake(self, settings=((3, 100), (4, 65535))):
        self.send(PREFACE)
        self.send_frame(4, 0, 0, settings_payload(settings))
        # Server SETTINGS (+ WINDOW_UPDATE), then ACK of ours.
        seen_settings = seen_ack = False
        for _ in range(20):
            ftype, flags, sid, payload = self.recv_frame()
            if ftype == 4 and not flags & 1:
                seen_settings = True
                self.send_frame(4, 1, 0)
            elif ftype == 4 and flags & 1:
                seen_ack = True
            if seen_settings and seen_ack:
                return
        raise AssertionError("handshake incomplete")

    def headers_block(self, stream_id, headers, end_stream=True,
                      extra_flags=0, fragment_at=None):
        block = self.hpack.encode(headers)
        flags = 0x4 | extra_flags
        if end_stream:
            flags |= 0x1
        if fragment_at is not None:
            self.send_frame(1, flags & ~0x4, stream_id,
                            block[:fragment_at])
            rest = block[fragment_at:]
            while rest:
                take = min(16384, len(rest))
                last = take == len(rest)
                self.send_frame(9, 0x4 if last else 0,
                                stream_id, rest[:take])
                rest = rest[take:]
        elif len(block) <= 16384:
            self.send_frame(1, flags, stream_id, block)
        else:
            self.send_frame(1, flags & ~0x4, stream_id,
                            block[:16384])
            rest = block[16384:]
            while rest:
                take = min(16384, len(rest))
                last = take == len(rest)
                self.send_frame(9, 0x4 if last else 0,
                                stream_id, rest[:take])
                rest = rest[take:]
        return block

    def read_response(self, stream_id):
        """Collect headers/data/trailers for one stream,
        answering PINGs and ACKing SETTINGS on the way."""
        headers, trailers, body = None, None, bytearray()
        frag = None
        while True:
            ftype, flags, sid, payload = self.recv_frame()
            if ftype == 4 and not flags & 1:
                self.send_frame(4, 1, 0)
                continue
            if ftype == 6 and not flags & 1:
                self.send_frame(6, 1, 0, payload)
                continue
            if sid != stream_id:
                continue
            if ftype == 1:
                block = payload
                if flags & 0x8:
                    block = block[1:len(block) - payload[0]]
                if flags & 0x20:
                    block = block[5:]
                if flags & 0x4:
                    decoded = self.hpack.decode(block)
                    if headers is None:
                        headers = decoded
                    else:
                        trailers = decoded
                else:
                    frag = block
                if flags & 0x1 and headers is not None:
                    return headers, bytes(body), trailers
            elif ftype == 9:
                frag += payload
                if flags & 0x4:
                    decoded = self.hpack.decode(frag)
                    if headers is None:
                        headers = decoded
                    else:
                        trailers = decoded
                    frag = None
            elif ftype == 0:
                data = payload
                if flags & 0x8:
                    data = data[1:len(data) - payload[0]]
                body += data
                if flags & 0x1:
                    return headers, bytes(body), trailers
            elif ftype == 3:
                raise AssertionError(
                    f"RST_STREAM {int.from_bytes(payload, 'big')}")
            elif ftype == 7:
                raise AssertionError(f"GOAWAY {payload.hex()}")


def start_server(exes, profile="default", extra=()):
    port = free_port()
    proc = subprocess.Popen(
        [str(exes["server_main"]), str(port), profile, *extra],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    ready = proc.stdout.readline()
    assert "READY" in ready, ready
    return proc, port


def finish_server(proc):
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        out += "\n<TIMEOUT KILLED>"
    return out


def connect_raw(port):
    return RawPeer(socket.create_connection(("127.0.0.1", port)))


REQ_HELLO = [(":method", "GET"), (":scheme", "http"),
             (":path", "/hello"), (":authority", "localhost")]



# ---------- 1. RFC 7541 Appendix C vectors ----------

RFC_VECTORS = {
    "c2_3_encode": "100870617373776f726406736563726574",
    "c3_1": "828684410f7777772e6578616d706c652e636f6d",
    "c3_2": "828684be58086e6f2d6361636865",
    "c3_3": "828785bf400a637573746f6d2d6b65790c637573746f6d2d76616c7565",
    "c4_1": "828684418cf1e3c2e5f23a6ba0ab90f4ff",
    "c4_2": "828684be5886a8eb10649cbf",
    "c4_3": "828785bf408825a849e95ba97d7f8925a849e95bb8e8b4bf",
    "c5_1": ("4803333032580770726976617465611d4d6f6e2c203231204f6374"
             "20323031332032303a31333a323120474d546e1768747470733a2f"
             "2f7777772e6578616d706c652e636f6d"),
    "c5_2": "4803333037c1c0bf",
    "c6_1": ("488264025885aec3771a4b6196d07abe941054d444a8200595040"
             "b8166e082a62d1bff6e919d29ad171863c78f0b97c8e9ae82ae43d3"),
    "c6_2": "4883640effc1c0bf",
    "int_10_prefix5": "0a",
    "int_1337_prefix5": "1f9a0a",
    "int_42_prefix8": "2a",
    "frame_settings_ack": "000000040100000000",
    "frame_ping": "0000080600000000003132333435363738",
    "frame_goaway": "00000b0700000000000000000500000000627965",
    "frame_window_update": "00000408000000000300000400",
    "frame_priority": "000005020000000005800000030f",
    "frame_rst": "00000403000000000700000008",
}


def run_unit(exes):
    result = subprocess.run([str(exes["unit"])],
                            capture_output=True, text=True,
                            timeout=120)
    print(result.stdout, end="")
    check("unit rc", result.returncode == 0
          and "UNIT OK" in result.stdout)
    got = {}
    for line in result.stdout.splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2 and all(
                ch in "0123456789abcdef" for ch in parts[1]):
            got[parts[0]] = parts[1]
    for name, expected in RFC_VECTORS.items():
        check(f"RFC vector {name}", got.get(name) == expected,
              f"got {got.get(name)} want {expected}")
    # Huffman all-bytes: inflate a literal whose name is the
    # YEV Huffman encoding of bytes 0..255 with nghttp2.
    if NG is not None and "huffman_all_bytes" in got:
        encoded = bytes.fromhex(got["huffman_all_bytes"])
        block = b"\x40" + bytes([0x80 | len(encoded)]) \
            if len(encoded) < 127 else None
        if block is None:
            # 7-bit prefix integer for the string length.
            rest = len(encoded) - 127
            tail = bytearray()
            while rest >= 128:
                tail.append(rest % 128 + 128)
                rest //= 128
            tail.append(rest)
            block = b"\x40" + bytes([0xFF]) + bytes(tail)
        block += encoded + b"\x00"
        decoded = Hpack().decode(block)
        check("nghttp2 inflates YEV Huffman all-bytes",
              decoded is not None and len(decoded) == 1
              and decoded[0][0].encode(
                  "latin1") == bytes(range(256)),
              str(decoded)[:120])
    else:
        print("note: libnghttp2 unavailable; Huffman "
              "cross-check skipped (YEV round trip ran)")


# ---------- 2. YEV client <-> YEV server ----------

def run_yev_pair(exes, mode, profile="default"):
    proc, port = start_server(exes, profile)
    try:
        result = subprocess.run(
            [str(exes["client_main"]), str(port), mode],
            capture_output=True, text=True, timeout=60)
        print(result.stdout, end="")
        check(f"yev {mode} ({profile}) client",
              result.returncode == 0
              and "CLIENT OK" in result.stdout,
              result.stderr[-500:])
    finally:
        out = finish_server(proc)
    check(f"yev {mode} ({profile}) server",
          "SERVER OK" in out, out[-500:])


# ---------- 3. curl (nghttp2) against the YEV server ----------

def run_curl(exes, tmp):
    curl = shutil.which("curl")
    if not curl:
        print("note: curl unavailable; nghttp2 client "
              "check skipped")
        return
    env = dict(os.environ)
    env["no_proxy"] = "*"
    proc, port = start_server(exes)
    try:
        result = subprocess.run(
            [curl, "-sS", "--noproxy", "*",
             "--http2-prior-knowledge",
             f"http://127.0.0.1:{port}/hello"],
            capture_output=True, text=True, timeout=30, env=env)
        check("curl h2c GET /hello",
              result.returncode == 0
              and result.stdout == "hello from yev http2\n",
              result.stderr[-300:])
    finally:
        finish_server(proc)

    proc, port = start_server(exes)
    try:
        payload = bytes(97 + (i % 26) for i in range(100000))
        upload = Path(tmp) / "upload.bin"
        upload.write_bytes(payload)
        result = subprocess.run(
            [curl, "-sS", "--noproxy", "*",
             "--http2-prior-knowledge", "-D", "-",
             "--data-binary", f"@{upload}",
             f"http://127.0.0.1:{port}/echo"],
            capture_output=True, timeout=30, env=env)
        head, _, body = result.stdout.partition(b"\r\n\r\n")
        check("curl h2c POST /echo 100000 bytes",
              result.returncode == 0 and body == payload
              and b"x-echo-method: post" in head.lower(),
              result.stderr[-300:].decode(errors="replace"))
    finally:
        finish_server(proc)

    proc, port = start_server(exes)
    try:
        result = subprocess.run(
            [curl, "-sS", "--noproxy", "*",
             "--http2-prior-knowledge",
             f"http://127.0.0.1:{port}/big"],
            capture_output=True, timeout=30, env=env)
        expected = bytes(65 + (i % 26) for i in range(200000))
        check("curl h2c GET /big 200000 bytes",
              result.returncode == 0
              and hashlib.sha256(result.stdout).hexdigest()
              == hashlib.sha256(expected).hexdigest(),
              result.stderr[-300:].decode(errors="replace"))
    finally:
        finish_server(proc)


def run_curl_more(exes):
    curl = shutil.which("curl")
    if not curl:
        return
    env = dict(os.environ)
    env["no_proxy"] = "*"
    for args, name, want in [
            (["-I"], "curl h2c HEAD", b"content-length: 21"),
            ([], "curl h2c 204", None)]:
        proc, port = start_server(exes)
        try:
            path = "/hello" if args else "/status204"
            result = subprocess.run(
                [curl, "-sS", "--noproxy", "*",
                 "--http2-prior-knowledge", *args,
                 f"http://127.0.0.1:{port}{path}"],
                capture_output=True, timeout=30, env=env)
            if want is not None:
                ok = result.returncode == 0 \
                    and want in result.stdout.lower() \
                    and b"hello from" not in result.stdout
            else:
                ok = result.returncode == 0 \
                    and result.stdout == b""
            check(name, ok,
                  result.stderr[-300:].decode(
                      errors="replace"))
        finally:
            finish_server(proc)


# ---------- 4. raw Python peer vs YEV server ----------

def raw_basic(exes):
    proc, port = start_server(exes)
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        # PING -> ACK with same payload.
        peer.send_frame(6, 0, 0, b"pingdata")
        frames = peer.recv_until(lambda f: f[0] == 6)
        check("raw: PING ACK payload",
              frames[-1][1] & 1 and frames[-1][3] == b"pingdata")
        # Unknown frame type is ignored.
        peer.send_frame(0xF0, 0, 0, b"whatever")
        peer.headers_block(1, REQ_HELLO)
        headers, body, _ = peer.read_response(1)
        if headers is not None:
            check("raw: GET /hello status",
                  (":status", "200") in headers, str(headers))
        check("raw: GET /hello body",
              body == b"hello from yev http2\n", repr(body))
        # Second request reuses HPACK dynamic table.
        peer.headers_block(3, REQ_HELLO)
        headers, body, _ = peer.read_response(3)
        check("raw: second request on same connection",
              body == b"hello from yev http2\n")
        # GOAWAY from peer ends the server cleanly.
        peer.send_frame(7, 0, 0,
                        (3).to_bytes(4, "big")
                        + (0).to_bytes(4, "big"))
        peer.sock.close()
    finally:
        out = finish_server(proc)
    check("raw: server clean after GOAWAY",
          "SERVER OK" in out, out[-300:])


def raw_multiplex(exes):
    proc, port = start_server(exes)
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        bodies = {}
        for index, stream_id in enumerate((1, 3, 5)):
            body = bytes([97 + index]) * (4000 + index * 3000)
            bodies[stream_id] = body
            peer.headers_block(stream_id, [
                (":method", "POST"), (":scheme", "http"),
                (":path", "/echo"),
                (":authority", "localhost"),
                ("content-length", str(len(body)))],
                end_stream=False)
        # Interleave DATA across streams.
        offsets = {sid: 0 for sid in bodies}
        while any(offsets[sid] < len(bodies[sid])
                  for sid in bodies):
            for sid, body in bodies.items():
                if offsets[sid] >= len(body):
                    continue
                take = min(2500, len(body) - offsets[sid])
                last = offsets[sid] + take == len(body)
                peer.send_frame(0, 1 if last else 0, sid,
                                body[offsets[sid]:
                                     offsets[sid] + take])
                offsets[sid] += take
        for sid, body in bodies.items():
            headers, got, trailers = peer.read_response(sid)
            check(f"raw multiplex stream {sid} echo",
                  got == body, f"{len(got)} vs {len(body)}")
            if trailers is not None:
                check(f"raw multiplex stream {sid} trailer",
                      ("x-checksum", "ok") in trailers,
                      str(trailers))
        peer.sock.close()
    finally:
        out = finish_server(proc)
    check("raw multiplex server clean", "SERVER OK" in out,
          out[-300:])


def raw_continuation_and_padding(exes):
    proc, port = start_server(exes)
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        # HEADERS split into HEADERS + CONTINUATION.
        peer.headers_block(1, REQ_HELLO, fragment_at=3)
        _, body, _ = peer.read_response(1)
        check("raw: CONTINUATION header block",
              body == b"hello from yev http2\n")
        # Padded HEADERS with priority fields.
        block = peer.hpack.encode(REQ_HELLO)
        priority = (0).to_bytes(4, "big") + bytes([15])
        payload = bytes([4]) + priority + block + b"\0" * 4
        peer.send_frame(1, 0x1 | 0x4 | 0x8 | 0x20, 3, payload)
        _, body, _ = peer.read_response(3)
        check("raw: padded HEADERS with priority",
              body == b"hello from yev http2\n")
        # PRIORITY frame for a future stream, then use it.
        peer.send_frame(2, 0, 5,
                        (1).to_bytes(4, "big") + bytes([7]))
        peer.headers_block(5, REQ_HELLO)
        _, body, _ = peer.read_response(5)
        check("raw: PRIORITY then HEADERS",
              body == b"hello from yev http2\n")
        peer.sock.close()
    finally:
        finish_server(proc)


def raw_flow_control(exes):
    # Server advertises a 1024-byte stream window; upload
    # 20000 bytes respecting it and expect WINDOW_UPDATEs
    # to keep it moving.
    proc, port = start_server(exes, "smallwindow")
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        body = b"z" * 20000
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", str(len(body)))],
            end_stream=False)
        window = 1024
        sent = 0
        updates = 0
        peer.sock.settimeout(2)
        while sent < len(body):
            if window > 0:
                take = min(window, len(body) - sent)
                last = sent + take == len(body)
                peer.send_frame(0, 1 if last else 0, 1,
                                body[sent:sent + take])
                sent += take
                window -= take
            else:
                ftype, flags, sid, payload = peer.recv_frame()
                if ftype == 8 and sid == 1:
                    window += int.from_bytes(payload, "big") \
                        & 0x7FFFFFFF
                    updates += 1
                elif ftype == 4 and not flags & 1:
                    peer.send_frame(4, 1, 0)
        check("raw flow: server replenishes stream window",
              updates >= 5, f"updates={updates}")
        peer.sock.settimeout(10)
        _, got, _ = peer.read_response(1)
        check("raw flow: echo body complete", got == body)
        peer.sock.close()
    finally:
        finish_server(proc)


def raw_max_concurrent(exes):
    proc, port = start_server(exes, "maxstreams1")
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "4")], end_stream=False)
        peer.headers_block(3, REQ_HELLO)
        frames = peer.recv_until(
            lambda f: f[0] == 3 and f[2] == 3)
        code = int.from_bytes(frames[-1][3], "big")
        check("raw: stream over MAX_CONCURRENT refused",
              code == 7, f"code={code}")  # REFUSED_STREAM
        peer.send_frame(0, 1, 1, b"data")
        _, body, _ = peer.read_response(1)
        check("raw: first stream still completes",
              body == b"data")
        peer.sock.close()
    finally:
        finish_server(proc)




def raw_more(exes):
    proc, port = start_server(exes)
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        # Request with trailers.
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "4")], end_stream=False)
        peer.send_frame(0, 0, 1, b"data")
        peer.headers_block(1, [("x-trailer", "yes")],
                           end_stream=True)
        _, body, _ = peer.read_response(1)
        check("raw: request trailers accepted", body == b"data")
        # Padded DATA.
        peer.headers_block(3, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "4")], end_stream=False)
        peer.send_frame(0, 0x8 | 0x1, 3,
                        bytes([6]) + b"data" + b"\0" * 6)
        _, body, _ = peer.read_response(3)
        check("raw: padded DATA", body == b"data")
        # RST mid-upload, then a fresh request still works.
        peer.headers_block(5, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "100")], end_stream=False)
        peer.send_frame(0, 0, 5, b"partial")
        peer.send_frame(3, 0, 5, (8).to_bytes(4, "big"))
        peer.headers_block(7, REQ_HELLO)
        _, body, _ = peer.read_response(7)
        check("raw: request after RST cancel",
              body == b"hello from yev http2\n")
        # Classic CONNECT is a valid request shape (the
        # handler 404s it; it must not be RST as malformed).
        peer.headers_block(9, [(":method", "CONNECT"),
                               (":authority",
                                "example.com:443")])
        headers, _, _ = peer.read_response(9)
        if headers is not None:
            check("raw: CONNECT not malformed",
                  (":status", "404") in headers, str(headers))
        # Large header value: request fragmented into
        # CONTINUATION by us, response fragmented by YEV.
        big_value = "v" * 40000
        peer.headers_block(11, [
            (":method", "GET"), (":scheme", "http"),
            (":path", "/headers"),
            (":authority", "localhost"),
            ("x-test", big_value)])
        headers, body, _ = peer.read_response(11)
        if headers is not None:
            check("raw: large header both directions",
                  ("x-test-echo", big_value) in headers)
        peer.sock.close()
    finally:
        out = finish_server(proc)
    check("raw more: server clean", "SERVER OK" in out,
          out[-300:])


def raw_server_more(exes):
    # 103 informational, then the final response.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        server.handshake()
        server.read_request(1)
        peer.headers_block(1, [(":status", "103"),
                               ("link", "</style.css>")],
                           end_stream=False)
        server.respond(1)
        out, _ = client.communicate(timeout=10)
        check("raw server: 103 then final response",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    # GOAWAY whose horizon includes our stream: the
    # in-flight response still completes.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        server.handshake()
        server.read_request(1)
        peer.send_frame(7, 0, 0, (1).to_bytes(4, "big")
                        + (0).to_bytes(4, "big"))
        server.respond(1)
        out, _ = client.communicate(timeout=10)
        check("raw server: GOAWAY in-flight completes",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    # Peer MAX_CONCURRENT_STREAMS=1 is respected locally.
    server = RawServer()
    client = run_client(exes, server.port, "multiplex")
    try:
        peer = server.accept()
        server.handshake(settings=((3, 1), (4, 65535)))
        out, _ = client.communicate(timeout=10)
        check("raw server: client respects max concurrent",
              client.returncode != 0
              and "MAX_CONCURRENT" in out, out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


def expect_goaway_or_rst(exes, name, actions, want):
    """want: ('goaway', code) or ('rst', stream, code)."""
    proc, port = start_server(exes)
    peer = connect_raw(port)
    try:
        actions(peer)
        frames = []
        try:
            frames = peer.recv_until(
                lambda f: f[0] in (3, 7), limit=50)
        except (ConnectionError, socket.timeout) as exc:
            check(f"malformed: {name}", False,
                  f"no GOAWAY/RST ({exc})")
            return
        ftype, _, sid, payload = frames[-1]
        if want[0] == "goaway":
            code = int.from_bytes(payload[4:8], "big") \
                if len(payload) >= 8 else -1
            check(f"malformed: {name}",
                  ftype == 7 and code == want[1],
                  f"type={ftype} code={code}")
        else:
            code = int.from_bytes(payload, "big") \
                if len(payload) == 4 else -1
            check(f"malformed: {name}",
                  ftype == 3 and sid == want[1]
                  and code == want[2],
                  f"type={ftype} sid={sid} code={code}")
        peer.sock.close()
    finally:
        finish_server(proc)


def raw_malformed(exes):
    def bad_preface(peer):
        peer.send(b"GET / HTTP/1.1\r\n\r\n" + b" " * 8)

    def first_not_settings(peer):
        peer.send(PREFACE)
        peer.send_frame(6, 0, 0, b"12345678")

    def settings_enable_push_2(peer):
        peer.send(PREFACE)
        peer.send_frame(4, 0, 0, settings_payload([(2, 2)]))

    def settings_window_too_big(peer):
        peer.send(PREFACE)
        peer.send_frame(4, 0, 0,
                        settings_payload([(4, 0x80000000)]))

    def settings_bad_frame_size(peer):
        peer.send(PREFACE)
        peer.send_frame(4, 0, 0, settings_payload([(5, 100)]))

    def settings_ack_payload(peer):
        peer.client_handshake()
        peer.send_frame(4, 1, 0, b"123456")

    def ping_wrong_length(peer):
        peer.client_handshake()
        peer.send_frame(6, 0, 0, b"1234567")

    def ping_on_stream(peer):
        peer.client_handshake()
        peer.send_frame(6, 0, 1, b"12345678")

    def data_on_idle(peer):
        peer.client_handshake()
        peer.send_frame(0, 0, 1, b"hello")

    def window_update_zero_conn(peer):
        peer.client_handshake()
        peer.send_frame(8, 0, 0, (0).to_bytes(4, "big"))

    def window_update_bad_length(peer):
        peer.client_handshake()
        peer.send_frame(8, 0, 0, b"123")

    def rst_bad_length(peer):
        peer.client_handshake()
        peer.headers_block(1, REQ_HELLO, end_stream=False)
        peer.send_frame(3, 0, 1, b"123")

    def push_promise(peer):
        peer.client_handshake()
        peer.headers_block(1, REQ_HELLO, end_stream=False)
        peer.send_frame(5, 0x4, 1,
                        (2).to_bytes(4, "big") + b"\x82")

    def oversized_frame(peer):
        peer.client_handshake()
        # Header claims 16385 payload bytes (> our max).
        peer.send((16385).to_bytes(3, "big")
                  + bytes([0, 0]) + (1).to_bytes(4, "big"))

    def hpack_index_zero(peer):
        peer.client_handshake()
        peer.send_frame(1, 0x5, 1, b"\x80")

    def hpack_bad_index(peer):
        peer.client_handshake()
        peer.send_frame(1, 0x5, 1, b"\xff\x00")

    def interleaved_continuation(peer):
        peer.client_handshake()
        block = peer.hpack.encode(REQ_HELLO)
        peer.send_frame(1, 0x1, 1, block[:3])  # no END_HEADERS
        peer.send_frame(6, 0, 0, b"12345678")

    def continuation_without_headers(peer):
        peer.client_handshake()
        peer.send_frame(9, 0x4, 1, b"\x82")

    cases = [
        ("bad preface", bad_preface, ("goaway", 1)),
        ("first frame not SETTINGS", first_not_settings,
         ("goaway", 1)),
        ("SETTINGS_ENABLE_PUSH=2", settings_enable_push_2,
         ("goaway", 1)),
        ("INITIAL_WINDOW_SIZE too big",
         settings_window_too_big, ("goaway", 3)),
        ("MAX_FRAME_SIZE too small",
         settings_bad_frame_size, ("goaway", 1)),
        ("SETTINGS ACK with payload", settings_ack_payload,
         ("goaway", 6)),
        ("PING length 7", ping_wrong_length, ("goaway", 6)),
        ("PING on stream", ping_on_stream, ("goaway", 1)),
        ("DATA on idle stream", data_on_idle, ("goaway", 1)),
        ("WINDOW_UPDATE 0 on connection",
         window_update_zero_conn, ("goaway", 1)),
        ("WINDOW_UPDATE bad length",
         window_update_bad_length, ("goaway", 6)),
        ("RST bad length", rst_bad_length, ("goaway", 6)),
        ("PUSH_PROMISE (push disabled)", push_promise,
         ("goaway", 1)),
        ("oversized frame", oversized_frame, ("goaway", 6)),
        ("HPACK index 0", hpack_index_zero, ("goaway", 9)),
        ("HPACK index out of range", hpack_bad_index,
         ("goaway", 9)),
        ("frame inside header block",
         interleaved_continuation, ("goaway", 1)),
        ("CONTINUATION without HEADERS",
         continuation_without_headers, ("goaway", 1)),
    ]
    for name, actions, want in cases:
        expect_goaway_or_rst(exes, name, actions, want)

    # Stream errors (RST), connection stays usable.
    def uppercase_header(peer):
        peer.client_handshake()
        peer.headers_block(1, REQ_HELLO + [("X-Upper", "1")])

    def missing_path(peer):
        peer.client_handshake()
        peer.headers_block(1, [(":method", "GET"),
                               (":scheme", "http")])

    def connection_header(peer):
        peer.client_handshake()
        peer.headers_block(1, REQ_HELLO
                           + [("connection", "close")])

    def priority_self_dep(peer):
        peer.client_handshake()
        peer.send_frame(2, 0, 1,
                        (1).to_bytes(4, "big") + bytes([15]))

    def window_update_zero_stream(peer):
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "4")], end_stream=False)
        peer.send_frame(8, 0, 1, (0).to_bytes(4, "big"))

    def window_overflow(peer):
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "4")], end_stream=False)
        peer.send_frame(8, 0, 1,
                        (0x7FFFFFFF).to_bytes(4, "big"))

    def content_length_mismatch(peer):
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "10")], end_stream=False)
        peer.send_frame(0, 1, 1, b"short")

    for name, actions, want in [
            ("uppercase header name", uppercase_header,
             ("rst", 1, 1)),
            ("missing :path", missing_path, ("rst", 1, 1)),
            ("connection-specific header",
             connection_header, ("rst", 1, 1)),
            ("PRIORITY self-dependency", priority_self_dep,
             ("rst", 1, 1)),
            ("WINDOW_UPDATE 0 on stream",
             window_update_zero_stream, ("rst", 1, 1)),
            ("content-length mismatch",
             content_length_mismatch, ("rst", 1, 1)),
            ("WINDOW_UPDATE overflow", window_overflow,
             ("rst", 1, 3))]:
        expect_goaway_or_rst(exes, name, actions, want)


def raw_flow_overflow(exes):
    # Small-window server: a single DATA frame larger than
    # the 1024-byte stream window is a FLOW_CONTROL_ERROR
    # connection error.
    proc, port = start_server(exes, "smallwindow")
    peer = connect_raw(port)
    try:
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "POST"), (":scheme", "http"),
            (":path", "/echo"), (":authority", "localhost"),
            ("content-length", "99999")], end_stream=False)
        peer.send_frame(0, 0, 1, b"x" * 4096)
        frames = peer.recv_until(lambda f: f[0] == 7)
        code = int.from_bytes(frames[-1][3][4:8], "big")
        check("malformed: DATA exceeds flow window",
              code == 3, f"code={code}")
        peer.sock.close()
    finally:
        finish_server(proc)



# ---------- 5. raw Python server vs YEV client ----------

class RawServer:
    def __init__(self, wrap=None):
        self.listener = socket.socket()
        self.listener.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.wrap = wrap

    def accept(self):
        sock, _ = self.listener.accept()
        if self.wrap is not None:
            sock = self.wrap(sock)
        self.peer = RawPeer(sock)
        return self.peer

    def handshake(self, settings=((3, 100), (4, 65535))):
        peer = self.peer
        preface = peer.recv_exact(len(PREFACE))
        assert preface == PREFACE, preface
        ftype, flags, sid, payload = peer.recv_frame()
        assert ftype == 4 and not flags & 1, (ftype, flags)
        client_settings = {}
        for at in range(0, len(payload), 6):
            ident = int.from_bytes(payload[at:at + 2], "big")
            value = int.from_bytes(payload[at + 2:at + 6],
                                   "big")
            client_settings[ident] = value
        peer.send_frame(4, 0, 0, settings_payload(settings))
        peer.send_frame(4, 1, 0)  # ACK client's SETTINGS
        return client_settings

    def read_request(self, stream_id=1, body_len=None):
        """Read one request; returns (headers, body).
        ACKs SETTINGS, answers PINGs, replenishes the
        stream window as DATA arrives."""
        peer = self.peer
        headers, body, frag = None, bytearray(), None
        while True:
            ftype, flags, sid, payload = peer.recv_frame()
            if ftype == 4 and not flags & 1:
                peer.send_frame(4, 1, 0)
                continue
            if ftype == 6 and not flags & 1:
                peer.send_frame(6, 1, 0, payload)
                continue
            if sid != stream_id:
                continue
            if ftype == 1:
                if flags & 0x4:
                    headers = peer.hpack.decode(payload)
                else:
                    frag = payload
                if flags & 0x1:
                    return headers, bytes(body)
            elif ftype == 9:
                frag += payload
                if flags & 0x4:
                    headers = peer.hpack.decode(frag)
                    frag = None
            elif ftype == 0:
                body += payload
                if payload:
                    peer.send_frame(
                        8, 0, stream_id,
                        len(payload).to_bytes(4, "big"))
                    peer.send_frame(
                        8, 0, 0,
                        len(payload).to_bytes(4, "big"))
                if flags & 0x1:
                    return headers, bytes(body)

    def respond(self, stream_id, body=b"raw hello\n",
                status="200", trailers=None):
        peer = self.peer
        headers = [(":status", status),
                   ("content-type", "text/plain"),
                   ("content-length", str(len(body)))]
        peer.headers_block(stream_id, headers,
                           end_stream=not body and not trailers)
        at = 0
        while at < len(body):
            take = min(16384, len(body) - at)
            last = at + take == len(body)
            peer.send_frame(
                0, 1 if last and not trailers else 0,
                stream_id, body[at:at + take])
            at += take
        if trailers:
            peer.headers_block(stream_id, trailers,
                               end_stream=True)

    def close(self):
        try:
            self.peer.sock.close()
        except Exception:
            pass
        self.listener.close()


def run_client(exes, port, mode, extra=()):
    return subprocess.Popen(
        [str(exes["client_main"]), str(port), mode, *extra],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)


def raw_server_basic(exes):
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        client_settings = server.handshake()
        check("raw server: client disables push",
              client_settings.get(2) == 0, str(client_settings))
        check("raw server: client settings present",
              3 in client_settings and 4 in client_settings
              and 5 in client_settings, str(client_settings))
        headers, _ = server.read_request(1)
        if headers is not None:
            check("raw server: request pseudo-headers",
                  (":method", "GET") in headers
                  and (":path", "/hello") in headers
                  and (":authority", "localhost") in headers,
                  str(headers))
        server.respond(1, trailers=[("x-raw", "yes")])
        # Client should ACK our SETTINGS and send GOAWAY
        # when it closes.
        frames = peer.recv_until(lambda f: f[0] == 7)
        check("raw server: client GOAWAY on close",
              frames[-1][0] == 7)
        out, _ = client.communicate(timeout=10)
        check("raw server: yev client fetch ok",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


def raw_server_flow_and_table(exes):
    # Small initial window (1024) + small header table
    # (256): the 100000-byte upload must respect the
    # window, and after we shrink the table to 0 the
    # second request must start with a size update.
    server = RawServer()
    client = run_client(exes, server.port, "echo")
    try:
        peer = server.accept()
        server.handshake(settings=((3, 100), (4, 1024),
                                   (1, 256)))
        headers, body = server.read_request(1)
        check("raw server flow: upload complete",
              len(body) == 100000, str(len(body)))
        server.respond(1, body=body,
                       trailers=[("x-checksum", "ok")])
        out, _ = client.communicate(timeout=30)
        check("raw server flow: yev client echo ok",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    server = RawServer()
    client = run_client(exes, server.port, "second")
    try:
        peer = server.accept()
        server.handshake(settings=((3, 100), (4, 65535),
                                   (1, 4096)))
        headers, _ = server.read_request(1)
        server.respond(1)
        # Shrink the client's encoder table to 0.
        peer.send_frame(4, 0, 0, settings_payload([(1, 0)]))
        peer.hpack.set_decode_table_size(0)
        # Read frames until the second HEADERS; inspect the
        # raw block's first byte for the size update (0x20).
        block = None
        for _ in range(50):
            ftype, flags, sid, payload = peer.recv_frame()
            if ftype == 4 and not flags & 1:
                peer.send_frame(4, 1, 0)
            elif ftype == 6 and not flags & 1:
                peer.send_frame(6, 1, 0, payload)
            elif ftype == 1 and sid == 3:
                block = payload
                break
        check("raw server: HPACK size update emitted",
              block is not None and block[0] == 0x20,
              block.hex() if block else "none")
        if block is not None:
            decoded = peer.hpack.decode(block)
            if decoded is not None:
                check("raw server: second request decodes",
                      (":path", "/hello") in decoded,
                      str(decoded))
        server.respond(3)
        out, _ = client.communicate(timeout=10)
        check("raw server: second request ok",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


def raw_server_rejections(exes):
    # GOAWAY with last-stream-id 0 refuses the request.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        server.handshake()
        peer.send_frame(7, 0, 0, (0).to_bytes(4, "big")
                        + (0).to_bytes(4, "big"))
        out, _ = client.communicate(timeout=10)
        check("raw server: GOAWAY refusal reported",
              client.returncode != 0
              and "refused by GOAWAY" in out, out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    # RST_STREAM CANCEL on the request stream.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        server.handshake()
        headers, _ = server.read_request(1)
        peer.send_frame(3, 0, 1, (8).to_bytes(4, "big"))
        out, _ = client.communicate(timeout=10)
        check("raw server: RST reported to client",
              client.returncode != 0 and "CANCEL" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    # DATA before response headers -> client RSTs stream.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        server.handshake()
        headers, _ = server.read_request(1)
        peer.send_frame(0, 0, 1, b"premature")
        frames = peer.recv_until(lambda f: f[0] == 3)
        code = int.from_bytes(frames[-1][3], "big")
        check("raw server: DATA before headers RST",
              frames[-1][2] == 1 and code == 1,
              f"sid={frames[-1][2]} code={code}")
        peer.sock.close()
        out, _ = client.communicate(timeout=10)
        check("raw server: client fails after bad DATA",
              client.returncode != 0, out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()

    # Invalid SETTINGS from server -> client GOAWAY.
    server = RawServer()
    client = run_client(exes, server.port, "fetch")
    try:
        peer = server.accept()
        preface = peer.recv_exact(len(PREFACE))
        peer.recv_frame()  # client SETTINGS
        peer.send_frame(4, 0, 0,
                        settings_payload([(5, 100)]))
        frames = peer.recv_until(lambda f: f[0] == 7)
        code = int.from_bytes(frames[-1][3][4:8], "big")
        check("raw server: bad SETTINGS gets GOAWAY",
              code == 1, f"code={code}")
        peer.sock.close()
        client.communicate(timeout=10)
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


# ---------- 6. TLS ALPN ----------

def run_tls(exes, tmp):
    openssl = shutil.which("openssl")
    curl = shutil.which("curl")
    if not openssl:
        print("note: openssl unavailable; TLS checks skipped")
        return
    # A real CA + leaf chain: the YEV verifier (correctly)
    # rejects a CA certificate presented as the leaf.
    def run_openssl(*args):
        return subprocess.run(
            [openssl, *args], cwd=tmp, capture_output=True,
            text=True, timeout=60)
    ca = Path(tmp) / "ca.pem"
    cert = Path(tmp) / "leaf-chain.pem"
    key = Path(tmp) / "leaf.key"
    steps = [
        ("req", "-x509", "-newkey", "rsa:2048", "-keyout",
         "ca.key", "-out", "ca.pem", "-days", "2", "-nodes",
         "-subj", "/CN=YEV HTTP2 Test CA",
         "-addext", "basicConstraints=critical,CA:TRUE",
         "-addext",
         "keyUsage=critical,keyCertSign,cRLSign"),
        ("req", "-newkey", "rsa:2048", "-keyout", "leaf.key",
         "-out", "leaf.csr", "-nodes", "-subj",
         "/CN=localhost"),
    ]
    (Path(tmp) / "leaf.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\n")
    steps.append(
        ("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem",
         "-CAkey", "ca.key", "-CAcreateserial", "-out",
         "leaf.pem", "-days", "2", "-extfile", "leaf.ext"))
    ok = True
    for step in steps:
        result = run_openssl(*step)
        if result.returncode != 0:
            ok = False
            print(result.stderr[-500:])
    if ok:
        cert.write_text(
            (Path(tmp) / "leaf.pem").read_text()
            + ca.read_text())
    check("tls: certificate generated", ok)
    if not ok:
        return

    # YEV TLS server + YEV TLS client.
    proc, port = start_server(exes, "tls",
                              extra=(str(cert), str(key)))
    try:
        result = subprocess.run(
            [str(exes["client_main"]), str(port), "tls",
             str(ca)],
            capture_output=True, text=True, timeout=30)
        print(result.stdout, end="")
        check("tls: yev client <-> yev server",
              result.returncode == 0
              and "CLIENT OK" in result.stdout,
              result.stderr[-300:])
    finally:
        out = finish_server(proc)
    check("tls: yev server clean", "SERVER OK" in out,
          out[-300:])

    # YEV TLS server + curl --http2 (ALPN).
    if curl:
        env = dict(os.environ)
        env["no_proxy"] = "*"
        proc, port = start_server(exes, "tls",
                                  extra=(str(cert), str(key)))
        try:
            result = subprocess.run(
                [curl, "-sS", "--noproxy", "*", "--http2",
                 "--cacert", str(ca),
                 "--resolve", f"localhost:{port}:127.0.0.1",
                 f"https://localhost:{port}/hello"],
                capture_output=True, text=True, timeout=30,
                env=env)
            check("tls: curl --http2 ALPN GET",
                  result.returncode == 0
                  and result.stdout
                  == "hello from yev http2\n",
                  result.stderr[-300:])
        finally:
            finish_server(proc)
        # HTTP/1.1-only ALPN must be refused.
        proc, port = start_server(exes, "tls",
                                  extra=(str(cert), str(key)))
        try:
            result = subprocess.run(
                [curl, "-sS", "--noproxy", "*", "--http1.1",
                 "--cacert", str(ca),
                 "--resolve", f"localhost:{port}:127.0.0.1",
                 f"https://localhost:{port}/hello"],
                capture_output=True, text=True, timeout=30,
                env=env)
            check("tls: http/1.1 ALPN refused",
                  result.returncode != 0,
                  result.stdout[-200:])
        finally:
            finish_server(proc)

    # YEV TLS server + Python ssl ALPN client (raw frames).
    proc, port = start_server(exes, "tls",
                              extra=(str(cert), str(key)))
    try:
        context = ssl.create_default_context(
            cafile=str(ca))
        context.set_alpn_protocols(["h2"])
        raw_sock = socket.create_connection(
            ("127.0.0.1", port))
        tls_sock = context.wrap_socket(
            raw_sock, server_hostname="localhost")
        check("tls: python ssl negotiated h2",
              tls_sock.selected_alpn_protocol() == "h2",
              str(tls_sock.selected_alpn_protocol()))
        peer = RawPeer(tls_sock)
        peer.client_handshake()
        peer.headers_block(1, [
            (":method", "GET"), (":scheme", "https"),
            (":path", "/hello"),
            (":authority", "localhost")])
        _, body, _ = peer.read_response(1)
        check("tls: python ssl raw GET",
              body == b"hello from yev http2\n")
        tls_sock.close()
    finally:
        finish_server(proc)

    # Python ssl ALPN server + YEV TLS client.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(key))
    context.set_alpn_protocols(["h2"])
    server = RawServer(
        wrap=lambda sock: context.wrap_socket(
            sock, server_side=True))
    client = run_client(exes, server.port, "tls",
                        extra=(str(ca),))
    try:
        peer = server.accept()
        check("tls: python server negotiated h2",
              peer.sock.selected_alpn_protocol() == "h2",
              str(peer.sock.selected_alpn_protocol()))
        server.handshake()
        headers, _ = server.read_request(1)
        if headers is not None:
            check("tls: yev client request over TLS",
                  (":scheme", "https") in headers
                  and (":path", "/hello") in headers,
                  str(headers))
        server.respond(1)
        out, _ = client.communicate(timeout=15)
        check("tls: yev client vs python ssl server",
              client.returncode == 0 and "CLIENT OK" in out,
              out[-300:])
    finally:
        if client.poll() is None:
            client.kill()
        server.close()


# ---------- build + main ----------

def build_programs(tmp):
    if not Path(YEVC).exists():
        env = dict(os.environ)
        env["PATH"] = str(Path.home() / ".cargo" / "bin") \
            + ":" + env["PATH"]
        result = subprocess.run(
            ["cargo", "build"], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=900)
        check("cargo build yevc", result.returncode == 0,
              (result.stdout + result.stderr)[-1000:])
    exes = {}
    for name in ("unit", "server_main", "client_main"):
        out = Path(tmp) / name
        result = subprocess.run(
            [YEVC, "build",
             str(ROOT / "tests" / "http2" / f"{name}.yev"),
             "-o", str(out)],
            capture_output=True, text=True, timeout=300)
        check(f"build {name}", result.returncode == 0,
              (result.stdout + result.stderr)[:2000])
        exes[name] = out
    return exes


def main():
    curl = shutil.which("curl")
    print(f"external peer availability: curl={curl} "
          f"libnghttp2={'yes' if NG else 'no'} "
          f"openssl={shutil.which('openssl')}")
    if not curl and NG is None:
        print("note: no curl/libnghttp2 locally; verifying "
              "with RFC vectors + independent raw-socket "
              "Python peer + YEV client<->YEV server")
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        exes = build_programs(tmp)
        run_unit(exes)
        for mode, profile in [
                ("fetch", "default"), ("echo", "default"),
                ("big", "default"), ("multiplex", "default"),
                ("ping", "default"), ("second", "default"),
                ("echo", "smallwindow"),
                ("multiplex", "smallwindow")]:
            run_yev_pair(exes, mode, profile)
        run_curl(exes, tmp)
        run_curl_more(exes)
        raw_basic(exes)
        raw_multiplex(exes)
        raw_continuation_and_padding(exes)
        raw_flow_control(exes)
        raw_max_concurrent(exes)
        raw_more(exes)
        raw_malformed(exes)
        raw_flow_overflow(exes)
        raw_server_basic(exes)
        raw_server_flow_and_table(exes)
        raw_server_rejections(exes)
        raw_server_more(exes)
        run_tls(exes, tmp)
    print(f"HTTP2 CHECKS {checks} FAILURES {len(failures)}")
    if failures:
        print("CHECK HTTP2 FAILED:", ", ".join(failures))
        return 1
    print("CHECK HTTP2 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
