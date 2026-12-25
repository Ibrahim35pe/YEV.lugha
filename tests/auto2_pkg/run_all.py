#!/usr/bin/env python3
"""auto2_pkg driver: real-socket and cross-tool checks for the
mqtt / smtp / zip-deflate / jpeg / websocket-extension wave.

1. auto2_pkg_test.yev - unit checks in one program.
2. mqtt_client.yev    - YEV MQTT client vs a fake Python
   broker: CONNECT (will/auth verified), SUBSCRIBE, QoS 0/1/2
   publish flows, inbound QoS 1 (PUBACK) and QoS 2
   (PUBREC/PUBREL/PUBCOMP), PINGREQ, UNSUBSCRIBE, DISCONNECT.
3. smtp_client.yev    - YEV SMTP client vs a fake Python
   server (AUTH PLAIN and, second run, AUTH LOGIN): EHLO
   extensions, STARTTLS refusal, MIME message with attachment
   parsed back with Python email, dot-unstuffing, one
   accepted + one rejected recipient, NOOP/RSET/QUIT.
4. ws_ex_server.yev   - raw Python WebSocket client offering
   subprotocols + permessage-deflate; sends an RSV1-compressed
   masked message, expects a compressed echo.
5. ws_ex_client.yev   - YEV client vs raw Python server:
   negotiation verified, client message must arrive
   RSV1-compressed and inflate to the payload, compressed
   reply delivered.
6. zip_tool2.yev      - YEV deflated archive verified by
   Python zipfile (methods, CRC, contents); Python deflated
   archive (with comment) read by YEV zip_parse_full; a
   corrupted deflated archive refused.
7. jpeg_tool.yev      - YEV colour/gray JPEGs decoded by
   Pillow (size, mode, pixel colours within JPEG tolerance);
   Pillow-written JPEG (incl. progressive) described by YEV
   media_jpeg_info.

Usage: python3 tests/auto2_pkg/run_all.py   (from repo root)
Uses ./target/debug/yevc; set YEVC to override.
"""
import base64
import email
import hashlib
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import zlib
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


# ---- MQTT fake broker ----

def mqtt_read_packet(conn, buf):
    while len(buf) < 2:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("eof in mqtt header")
        buf += chunk
    # remaining length varint
    pos = 1
    remaining = 0
    multiplier = 1
    while True:
        while len(buf) <= pos:
            buf += conn.recv(65536)
        digit = buf[pos]
        pos += 1
        remaining += (digit & 0x7F) * multiplier
        multiplier *= 128
        if not digit & 0x80:
            break
    while len(buf) < pos + remaining:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("eof in mqtt body")
        buf += chunk
    packet_type = buf[0] >> 4
    flags = buf[0] & 0x0F
    body = buf[pos:pos + remaining]
    return packet_type, flags, body, buf[pos + remaining:]


def mqtt_packet(packet_type, flags, body=b""):
    remaining = len(body)
    encoded = b""
    while True:
        digit = remaining % 128
        remaining //= 128
        if remaining:
            digit |= 0x80
        encoded += bytes([digit])
        if not remaining:
            break
    return bytes([(packet_type << 4) | flags]) + encoded + body


def mqtt_utf8(text):
    raw = text.encode()
    return struct.pack(">H", len(raw)) + raw


def mqtt_read_utf8(body, pos):
    length = struct.unpack(">H", body[pos:pos + 2])[0]
    return body[pos + 2:pos + 2 + length].decode(), pos + 2 + length


def test_mqtt_client(exe):
    errors = []
    seen = []

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19301))
                srv.listen(1)
                srv.settimeout(30)
                conn, _ = srv.accept()
                with conn:
                    buf = b""
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 1, ptype  # CONNECT
                    proto, pos = mqtt_read_utf8(body, 0)
                    assert proto == "MQTT", proto
                    level, cflags = body[pos], body[pos + 1]
                    keep_alive = struct.unpack(
                        ">H", body[pos + 2:pos + 4])[0]
                    assert level == 4 and keep_alive == 30
                    # user+pass+will-retain+will-qos1+will+clean
                    assert cflags == 0x80 | 0x40 | 0x20 | 0x08 \
                        | 0x04 | 0x02, hex(cflags)
                    pos += 4
                    client_id, pos = mqtt_read_utf8(body, pos)
                    will_topic, pos = mqtt_read_utf8(body, pos)
                    will_payload, pos = mqtt_read_utf8(body, pos)
                    username, pos = mqtt_read_utf8(body, pos)
                    password, pos = mqtt_read_utf8(body, pos)
                    assert client_id == "yev-test-client"
                    assert will_topic == \
                        "clients/yev-test-client/status"
                    assert will_payload == "offline"
                    assert (username, password) == ("yev", "s3cret")
                    seen.append("connect")
                    # CONNACK, session present
                    conn.sendall(mqtt_packet(2, 0, b"\x01\x00"))

                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 8 and flags == 2  # SUBSCRIBE
                    packet_id = struct.unpack(">H", body[:2])[0]
                    topic_filter, pos = mqtt_read_utf8(body, 2)
                    assert topic_filter == "sensors/#"
                    assert body[pos] == 1  # requested QoS
                    seen.append("subscribe")
                    conn.sendall(mqtt_packet(
                        9, 0, struct.pack(">H", packet_id) + b"\x01"))

                    # QoS 0 publish
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 3 and flags == 0, (ptype, flags)
                    topic, pos = mqtt_read_utf8(body, 0)
                    assert (topic, body[pos:]) == \
                        ("sensors/temp", b"21.5")
                    seen.append("publish-qos0")

                    # QoS 1 publish, retained -> PUBACK
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 3 and flags == 0x03, flags
                    topic, pos = mqtt_read_utf8(body, 0)
                    packet_id = struct.unpack(
                        ">H", body[pos:pos + 2])[0]
                    assert body[pos + 2:] == b"22.0"
                    seen.append("publish-qos1")
                    conn.sendall(mqtt_packet(
                        4, 0, struct.pack(">H", packet_id)))

                    # QoS 2 publish -> PUBREC, expect PUBREL,
                    # answer PUBCOMP
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 3 and flags == 0x04, flags
                    topic, pos = mqtt_read_utf8(body, 0)
                    packet_id = struct.unpack(
                        ">H", body[pos:pos + 2])[0]
                    assert (topic, body[pos + 2:]) == \
                        ("sensors/humidity", b"40")
                    seen.append("publish-qos2")
                    conn.sendall(mqtt_packet(
                        5, 0, struct.pack(">H", packet_id)))
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 6 and flags == 2, (ptype, flags)
                    assert struct.unpack(">H", body)[0] == packet_id
                    seen.append("pubrel")
                    conn.sendall(mqtt_packet(
                        7, 0, struct.pack(">H", packet_id)))

                    # Push QoS 1 message, expect PUBACK
                    conn.sendall(mqtt_packet(
                        3, 0x02,
                        mqtt_utf8("sensors/alert")
                        + struct.pack(">H", 77) + b"hot"))
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 4, ptype
                    assert struct.unpack(">H", body)[0] == 77
                    seen.append("inbound-qos1-acked")

                    # Push QoS 2 message: expect PUBREC, send
                    # PUBREL, expect PUBCOMP
                    conn.sendall(mqtt_packet(
                        3, 0x04,
                        mqtt_utf8("sensors/alert")
                        + struct.pack(">H", 78) + b"very hot"))
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 5, ptype
                    assert struct.unpack(">H", body)[0] == 78
                    seen.append("inbound-qos2-pubrec")
                    conn.sendall(mqtt_packet(
                        6, 2, struct.pack(">H", 78)))
                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 7, ptype
                    assert struct.unpack(">H", body)[0] == 78
                    seen.append("inbound-qos2-pubcomp")

                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 12 and body == b""  # PINGREQ
                    seen.append("ping")
                    conn.sendall(mqtt_packet(13, 0))

                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 10 and flags == 2
                    packet_id = struct.unpack(">H", body[:2])[0]
                    topic_filter, pos = mqtt_read_utf8(body, 2)
                    assert topic_filter == "sensors/#"
                    seen.append("unsubscribe")
                    conn.sendall(mqtt_packet(
                        11, 0, struct.pack(">H", packet_id)))

                    ptype, flags, body, buf = mqtt_read_packet(
                        conn, buf)
                    assert ptype == 14 and body == b""
                    seen.append("disconnect")
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    r = run(exe)
    thread.join(timeout=10)
    check("mqtt client exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    for marker in ["connected session_present=1",
                   "subscribed granted=1", "published qos0",
                   "published qos1", "published qos2",
                   "received qos1 sensors/alert=hot",
                   "received qos2 sensors/alert=very hot",
                   "ping ok", "unsubscribed", "MQTT CLIENT OK"]:
        check(f"mqtt marker {marker!r}", marker in r.stdout,
              r.stdout)
    check("mqtt broker saw full flow",
          seen == ["connect", "subscribe", "publish-qos0",
                   "publish-qos1", "publish-qos2", "pubrel",
                   "inbound-qos1-acked", "inbound-qos2-pubrec",
                   "inbound-qos2-pubcomp", "ping", "unsubscribe",
                   "disconnect"], repr(seen))
    check("mqtt broker assertions", not errors, "; ".join(errors))


# ---- SMTP fake server ----

def smtp_read_line(conn, buf):
    while b"\n" not in buf:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("eof in smtp line")
        buf += chunk
    line, buf = buf.split(b"\n", 1)
    return line.rstrip(b"\r").decode("utf-8", "replace"), buf


def test_smtp_client(exe, mode):
    errors = []
    captured = {}

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19302))
                srv.listen(1)
                srv.settimeout(30)
                conn, _ = srv.accept()
                with conn:
                    buf = b""
                    conn.sendall(b"220 mail.example ESMTP ready\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "EHLO client.example", line
                    conn.sendall(
                        b"250-mail.example greets client.example\r\n"
                        b"250-STARTTLS\r\n"
                        b"250-AUTH PLAIN LOGIN\r\n"
                        b"250-SIZE 1048576\r\n"
                        b"250-8BITMIME\r\n"
                        b"250 ENHANCEDSTATUSCODES\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    if mode == "plain":
                        assert line.startswith("AUTH PLAIN "), line
                        material = base64.b64decode(
                            line.split(" ", 2)[2])
                        assert material == b"\x00yev\x00s3cret", \
                            material
                    else:
                        assert line == "AUTH LOGIN", line
                        conn.sendall(b"334 VXNlcm5hbWU6\r\n")
                        line, buf = smtp_read_line(conn, buf)
                        assert base64.b64decode(line) == b"yev"
                        conn.sendall(b"334 UGFzc3dvcmQ6\r\n")
                        line, buf = smtp_read_line(conn, buf)
                        assert base64.b64decode(line) == b"s3cret"
                    conn.sendall(b"235 2.7.0 Authentication "
                                 b"successful\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line.startswith(
                        "MAIL FROM:<sender@example.com>"), line
                    assert "SIZE=" in line, line
                    assert "BODY=8BITMIME" in line, line
                    captured["mail_from"] = line
                    conn.sendall(b"250 2.1.0 Ok\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "RCPT TO:<rcpt@example.com>", \
                        line
                    conn.sendall(b"250 2.1.5 Ok\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "RCPT TO:<ghost@example.com>", \
                        line
                    conn.sendall(b"550 5.1.1 User unknown\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "DATA", line
                    conn.sendall(b"354 End data with "
                                 b"<CR><LF>.<CR><LF>\r\n")
                    raw = b""
                    while not raw.endswith(b"\r\n.\r\n"):
                        chunk = conn.recv(65536)
                        if not chunk:
                            raise ConnectionError("eof in DATA")
                        raw += chunk
                    # Dot-unstuff.
                    lines = raw[:-5].split(b"\r\n")
                    unstuffed = b"\r\n".join(
                        line[1:] if line.startswith(b"..")
                        else line for line in lines) + b"\r\n"
                    captured["message"] = unstuffed
                    conn.sendall(b"250 2.0.0 Ok: queued as "
                                 b"ABC123\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "NOOP", line
                    conn.sendall(b"250 2.0.0 Ok\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "RSET", line
                    conn.sendall(b"250 2.0.0 Ok\r\n")
                    line, buf = smtp_read_line(conn, buf)
                    assert line == "QUIT", line
                    conn.sendall(b"221 2.0.0 Bye\r\n")
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    r = run(exe, mode)
    thread.join(timeout=10)
    check(f"smtp client ({mode}) exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    for marker in ["starttls advertised", "starttls refused:",
                   f"auth ok {mode}", "sent accepted=1 rejected=1",
                   "noop ok", "rset ok", "SMTP CLIENT OK"]:
        check(f"smtp ({mode}) marker {marker!r}",
              marker in r.stdout, r.stdout)
    check(f"smtp ({mode}) server assertions", not errors,
          "; ".join(errors))
    if "message" in captured:
        msg = email.message_from_bytes(captured["message"])
        check(f"smtp ({mode}) mime from",
              msg["From"] == "sender@example.com", str(msg["From"]))
        subject = str(email.header.make_header(
            email.header.decode_header(msg["Subject"])))
        check(f"smtp ({mode}) mime subject arabic",
              subject == "تقرير اليوم", subject)
        check(f"smtp ({mode}) mime multipart",
              msg.get_content_type() == "multipart/mixed",
              msg.get_content_type())
        parts = {part.get_content_type(): part
                 for part in msg.walk()}
        check(f"smtp ({mode}) mime alternative",
              "multipart/alternative" in parts, repr(parts.keys()))
        text = parts["text/plain"].get_payload(decode=True)
        check(f"smtp ({mode}) mime text dot line restored",
              b".hidden line" in text, repr(text))
        attachment = parts["application/octet-stream"]
        check(f"smtp ({mode}) mime attachment name",
              attachment.get_filename() == "data.bin",
              repr(attachment.get_filename()))
        check(f"smtp ({mode}) mime attachment bytes",
              attachment.get_payload(decode=True)
              == b"binary-ish attachment payload")


# ---- WebSocket extension checks ----

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def ws_accept(key):
    digest = hashlib.sha1((key + WS_GUID).encode()).digest()
    return base64.b64encode(digest).decode()


def ws_frame(opcode, payload, mask=None, fin=True, rsv1=False):
    b0 = (0x80 if fin else 0) | (0x40 if rsv1 else 0) | opcode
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
    while len(buf) < 2:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("eof in frame header")
        buf += chunk
    b0, b1 = buf[0], buf[1]
    fin = bool(b0 & 0x80)
    rsv1 = bool(b0 & 0x40)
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
    return fin, rsv1, opcode, payload, masked, rest


def pmd_compress(payload):
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = compressor.compress(payload) + compressor.flush(
        zlib.Z_SYNC_FLUSH)
    assert raw.endswith(b"\x00\x00\xff\xff")
    return raw[:-4]


def pmd_decompress(payload):
    # RFC 7692 receiver: append the empty stored block tail.
    # The stream is deliberately non-final, so use
    # decompressobj rather than one-shot decompress.
    decompressor = zlib.decompressobj(-15)
    out = decompressor.decompress(payload + b"\x00\x00\xff\xff")
    out += decompressor.flush()
    assert decompressor.unused_data == b"", \
        decompressor.unused_data
    return out


def recv_until(sock, marker):
    data = b""
    while marker not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    return data


def test_ws_ex_server(exe):
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        with connect_retry(19303) as sock:
            key = base64.b64encode(b"0123456789abcdef").decode()
            sock.sendall((
                "GET /chat HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "Sec-WebSocket-Protocol: chat, superchat\r\n"
                "Sec-WebSocket-Extensions: permessage-deflate; "
                "client_no_context_takeover\r\n\r\n").encode())
            resp = recv_until(sock, b"\r\n\r\n")
            head, _, rest = resp.partition(b"\r\n\r\n")
            check("ws ex server 101", b"101" in head.splitlines()[0],
                  head[:200])
            check("ws ex server subprotocol selected",
                  b"Sec-WebSocket-Protocol: superchat" in head,
                  head[:400])
            check("ws ex server pmd negotiated",
                  b"permessage-deflate" in head, head[:400])
            message = b"hello compressed world " * 20
            mask = b"\x11\x22\x33\x44"
            sock.sendall(ws_frame(1, pmd_compress(message), mask,
                                  rsv1=True))
            fin, rsv1, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws ex server echo compressed rsv1",
                  op == 1 and rsv1 and not masked,
                  f"op={op} rsv1={rsv1} masked={masked}")
            check("ws ex server echo content",
                  pmd_decompress(payload) == b"echo:" + message,
                  repr(payload[:60]))
            sock.sendall(ws_frame(
                8, struct.pack(">H", 1000) + b"bye", mask))
            fin, rsv1, op, payload, masked, rest = ws_read_frame(
                sock, rest)
            check("ws ex server close echo", op == 8,
                  f"op={op} {payload}")
        out, _ = proc.communicate(timeout=30)
        check("ws ex server exit 0", proc.returncode == 0, out)
        check("ws ex server markers",
              "subprotocol superchat" in out
              and "permessage_deflate 1" in out
              and "WS EX SERVER OK" in out, out)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_ws_ex_client(exe):
    errors = []

    def serve():
        try:
            with socket.socket() as srv:
                srv.setsockopt(socket.SOL_SOCKET,
                               socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", 19304))
                srv.listen(1)
                srv.settimeout(30)
                conn, _ = srv.accept()
                with conn:
                    data = recv_until(conn, b"\r\n\r\n")
                    head, _, rest = data.partition(b"\r\n\r\n")
                    assert b"Sec-WebSocket-Protocol: chat, " \
                        b"superchat" in head, head
                    assert b"permessage-deflate" in head, head
                    conn.sendall((
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        "Sec-WebSocket-Accept: "
                        + ws_accept("dGhlIHNhbXBsZSBub25jZQ==")
                        + "\r\nSec-WebSocket-Protocol: superchat\r\n"
                        "Sec-WebSocket-Extensions: "
                        "permessage-deflate; "
                        "server_no_context_takeover\r\n\r\n"
                    ).encode())
                    fin, rsv1, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert masked, "client frame was not masked"
                    assert rsv1, "client message was not compressed"
                    assert op == 1, op
                    plain = pmd_decompress(payload)
                    assert plain == \
                        b"compressible websocket payload " * 40, \
                        plain[:80]
                    assert len(payload) < len(plain)
                    reply = b"reply reply reply reply reply"
                    conn.sendall(ws_frame(
                        1, pmd_compress(reply), rsv1=True))
                    fin, rsv1, op, payload, masked, rest = \
                        ws_read_frame(conn, rest)
                    assert op == 8, (op, payload)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    time.sleep(0.2)
    r = run(exe)
    thread.join(timeout=10)
    check("ws ex client exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    for marker in ["subprotocol superchat",
                   "permessage_deflate 1", "sent compressible",
                   "got compressed reply", "WS EX CLIENT OK"]:
        check(f"ws ex client marker {marker!r}",
              marker in r.stdout, r.stdout)
    check("ws ex client server assertions", not errors,
          "; ".join(errors))


# ---- ZIP DEFLATE cross-tool ----

def test_zip_deflate(exe, tmp):
    archive = tmp / "yev-deflated.zip"
    r = run(exe, "write", str(archive))
    check("zip deflated write exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    fox = b"the quick brown fox jumps over the lazy dog. " * 60
    with zipfile.ZipFile(archive) as zf:
        check("zip deflated python testzip", zf.testzip() is None)
        check("zip deflated python names",
              zf.namelist() == ["fox.txt", "dir/",
                                "dir/all-bytes.bin", "empty.txt"],
              repr(zf.namelist()))
        info = zf.getinfo("fox.txt")
        check("zip deflated python method 8",
              info.compress_type == zipfile.ZIP_DEFLATED,
              repr(info.compress_type))
        check("zip deflated python actually smaller",
              info.compress_size < info.file_size // 4,
              f"{info.compress_size} vs {info.file_size}")
        check("zip deflated python fox content",
              zf.read("fox.txt") == fox)
        check("zip deflated python binary content",
              zf.read("dir/all-bytes.bin") == bytes(range(256)))
        check("zip deflated python empty content",
              zf.read("empty.txt") == b"")

    python_archive = tmp / "python-deflated.zip"
    with zipfile.ZipFile(python_archive, "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("fox.txt", fox)
        zf.writestr("hello.txt", "hello from python deflate")
        zf.comment = b"deflated by python"
    r = run(exe, "read", str(python_archive))
    check("zip read python deflated exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    check("zip read python deflated entries",
          "entries 2" in r.stdout, r.stdout)
    check("zip read python deflated comment",
          "comment deflated by python" in r.stdout, r.stdout)
    check("zip read python deflated method",
          "entry fox.txt method=8" in r.stdout, r.stdout)
    check("zip read python deflated fox length",
          f"fox_len {len(fox)}" in r.stdout, r.stdout)
    check("zip read python deflated hello",
          "hello.txt=hello from python deflate" in r.stdout,
          r.stdout)

    corrupted = tmp / "corrupted.zip"
    data = bytearray(python_archive.read_bytes())
    data[60] ^= 0xFF
    corrupted.write_bytes(bytes(data))
    r = run(exe, "read", str(corrupted))
    check("zip corrupted deflated refused",
          r.returncode == 1 and "parse error" in r.stdout,
          r.stdout + r.stderr)


# ---- JPEG cross-tool ----

def test_jpeg(exe, tmp):
    try:
        from PIL import Image
    except ImportError:
        check("jpeg pillow available", False,
              "Pillow not installed; JPEG cross-check skipped")
        return
    color = tmp / "yev-color.jpg"
    gray = tmp / "yev-gray.jpg"
    r = run(exe, "write", str(color), str(gray))
    check("jpeg write exit 0", r.returncode == 0,
          r.stdout + r.stderr)

    image = Image.open(color)
    image.load()
    check("jpeg pillow format", image.format == "JPEG",
          repr(image.format))
    check("jpeg pillow size", image.size == (64, 48),
          repr(image.size))
    check("jpeg pillow mode", image.mode == "RGB",
          repr(image.mode))

    def close(pixel, want, tolerance=24):
        return all(abs(a - b) <= tolerance
                   for a, b in zip(pixel, want))

    # Solid blocks: red top-right, green bottom-left.
    check("jpeg pillow red block",
          close(image.getpixel((48, 12)), (230, 30, 30)),
          repr(image.getpixel((48, 12))))
    check("jpeg pillow green block",
          close(image.getpixel((16, 36)), (30, 200, 60)),
          repr(image.getpixel((16, 36))))
    # Gradient corner: x=4,y=4 -> (16,20,128) approx.
    check("jpeg pillow gradient pixel",
          close(image.getpixel((4, 4)), (16, 20, 128), 32),
          repr(image.getpixel((4, 4))))

    gray_image = Image.open(gray)
    gray_image.load()
    check("jpeg pillow gray mode", gray_image.mode == "L",
          repr(gray_image.mode))
    check("jpeg pillow gray size", gray_image.size == (64, 48),
          repr(gray_image.size))
    # Red block luminance ~0.299*230+0.587*30+0.114*30 = 90.
    check("jpeg pillow gray red luminance",
          abs(gray_image.getpixel((48, 12)) - 90) <= 16,
          repr(gray_image.getpixel((48, 12))))

    # Pillow-written files described by YEV.
    pillow_jpeg = tmp / "pillow.jpg"
    Image.new("RGB", (37, 23), (12, 34, 56)).save(
        pillow_jpeg, quality=88)
    r = run(exe, "info", str(pillow_jpeg))
    check("jpeg info pillow exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    for marker in ["width 37", "height 23", "components 3",
                   "precision 8", "progressive 0", "jfif 1",
                   "JPEG INFO OK"]:
        check(f"jpeg info marker {marker!r}", marker in r.stdout,
              r.stdout)

    progressive = tmp / "pillow-progressive.jpg"
    Image.new("RGB", (20, 10), (200, 100, 50)).save(
        progressive, quality=85, progressive=True)
    r = run(exe, "info", str(progressive))
    check("jpeg info progressive exit 0", r.returncode == 0,
          r.stdout + r.stderr)
    check("jpeg info progressive flagged",
          "progressive 1" in r.stdout, r.stdout)


def main():
    if not Path(YEVC).exists():
        print(f"yevc not found at {YEVC}; run `cargo build` first")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        exe = tmp / "auto2_pkg_test"
        if build(HERE / "auto2_pkg_test.yev", exe):
            r = run(exe, timeout=120)
            print(r.stdout.strip())
            check("auto2_pkg_test exit 0", r.returncode == 0,
                  r.stderr[:500])
            check("auto2_pkg_test all passed",
                  "ALL CHECKS PASSED" in r.stdout
                  and "failed: 0" in r.stdout)
        programs = {}
        for name in ["mqtt_client", "smtp_client", "ws_ex_server",
                     "ws_ex_client", "zip_tool2", "jpeg_tool"]:
            out = tmp / name
            if build(HERE / f"{name}.yev", out):
                programs[name] = out
        if "mqtt_client" in programs:
            test_mqtt_client(programs["mqtt_client"])
        if "smtp_client" in programs:
            test_smtp_client(programs["smtp_client"], "plain")
            test_smtp_client(programs["smtp_client"], "login")
        if "ws_ex_server" in programs:
            test_ws_ex_server(programs["ws_ex_server"])
        if "ws_ex_client" in programs:
            test_ws_ex_client(programs["ws_ex_client"])
        if "zip_tool2" in programs:
            test_zip_deflate(programs["zip_tool2"], tmp)
        if "jpeg_tool" in programs:
            test_jpeg(programs["jpeg_tool"], tmp)
    if failures:
        print(f"{len(failures)} auto2_pkg check(s) failed")
        return 1
    print("all auto2_pkg checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
