#!/usr/bin/env python3
"""MQTT 5.0 check for YEV (wave 4, track 3).

Completion criteria (declared before implementation, from
OASIS MQTT 5.0 + competitor parity -- paho-mqtt/MQTT.js/
HiveMQ client, Mosquitto/HiveMQ/EMQX broker): properties
with context validation on every packet, reason codes,
user properties, topic alias both directions, session and
message expiry, will delay, shared subscriptions,
subscription identifiers, No Local / Retain As Published /
Retain Handling, request/response, enhanced AUTH
(challenge + re-authentication), receive-maximum /
maximum-packet-size / maximum-QoS / retain / wildcard /
shared / subscription-id availability negotiation, server
keep-alive, assigned client identifier, response
information, QoS 0/1/2, retained, offline queueing,
takeover, keep-alive enforcement, MQTT 3.1.1 preserved on
the same broker.

Verification layers:
  1. Spec-derived byte vectors: tests/mqtt5/unit.yev prints
     packet hex; this script independently encodes the same
     packets from the spec and compares byte for byte.
  2. YEV client <-> YEV broker over real sockets
     (scenario_basic / scenario_profiles /
     scenario_lifecycle).
  3. Independent raw-socket Python MQTT 5 client against
     the YEV broker, and raw-socket Python fake broker
     asserting the YEV client's wire bytes.
  4. Existing MQTT check (tests/auto2_pkg/run_all.py, the
     MQTT 3.1.1 client against a fake Python broker).
No mosquitto or paho-mqtt is installed in this
environment (checked below), so layers 1+3 are the
external verification; if either appears, this script
reports it but does not silently skip layers 1-4.
"""
import os
import shutil
import socket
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


# ---------- independent MQTT 5 encoding (from the spec) ----------

def varint(value):
    out = bytearray()
    while True:
        digit = value % 128
        value //= 128
        if value:
            digit |= 0x80
        out.append(digit)
        if not value:
            return bytes(out)


def utf8(text):
    data = text.encode()
    return len(data).to_bytes(2, "big") + data


def binary(data):
    if isinstance(data, str):
        data = data.encode()
    return len(data).to_bytes(2, "big") + data


def packet(ptype, flags, body=b""):
    return bytes([(ptype << 4) | flags]) + varint(len(body)) + body


def props(*items):
    body = b"".join(items)
    return varint(len(body)) + body


def p_byte(pid, value):
    return bytes([pid, value])


def p_u16(pid, value):
    return bytes([pid]) + value.to_bytes(2, "big")


def p_u32(pid, value):
    return bytes([pid]) + value.to_bytes(4, "big")


def p_utf8(pid, text):
    return bytes([pid]) + utf8(text)


def p_bin(pid, data):
    return bytes([pid]) + binary(data)


def p_user(key, value):
    return bytes([38]) + utf8(key) + utf8(value)


def p_varint(pid, value):
    return bytes([pid]) + varint(value)


def expected_vectors():
    v = {}
    # CONNECT yev5, clean start, keep-alive 60, session
    # expiry 3600, receive maximum 10, topic alias max 5,
    # user property k=v. Property order follows the YEV
    # encoder (the spec allows any order).
    body = utf8("MQTT") + bytes([5, 0x02]) + (60).to_bytes(2, "big")
    body += props(p_u32(17, 3600), p_u16(33, 10), p_u16(34, 5),
                  p_user("k", "v"))
    body += utf8("yev5")
    v["connect_basic"] = packet(1, 0, body)
    # CONNECT empty id, no clean start, will + auth + user/pass.
    flags = 0x80 | 0x40 | 0x20 | (1 << 3) | 0x04
    body = utf8("MQTT") + bytes([5, flags]) + (30).to_bytes(2, "big")
    body += props(p_utf8(21, "m"), p_bin(22, "d"), p_byte(23, 0),
                  p_byte(25, 1), p_u32(39, 1048576))
    body += utf8("")
    body += props(p_utf8(3, "text/plain"), p_u32(24, 30))
    body += utf8("w/t") + binary("bye") + utf8("u") + binary("p")
    v["connect_full"] = packet(1, 0, body)
    body = bytes([1, 0]) + props(
        p_utf8(18, "yev-1"), p_u16(19, 45),
        p_utf8(26, "resp/"), p_u16(33, 20), p_u16(34, 32),
        p_user("server", "yev"), p_u32(39, 16777216))
    v["connack"] = packet(2, 0, body)
    body = utf8("a/b") + (7).to_bytes(2, "big") + props(
        p_byte(1, 1), p_u32(2, 60), p_utf8(3, "text/plain"),
        p_utf8(8, "r/t"), p_bin(9, "c1"), p_u16(35, 3),
        p_user("x", "y")) + b"hi"
    v["publish_props"] = packet(3, 0x03, body)  # QoS1 + retain
    body = utf8("") + props(p_u16(35, 3)) + b"z"
    v["publish_alias"] = packet(3, 0, body)
    body = (9).to_bytes(2, "big") + props(p_varint(11, 42),
                                          p_user("u", "1"))
    body += utf8("sensors/#") + bytes([1 | 4 | 8 | (1 << 4)])
    body += utf8("$share/g/jobs/+") + bytes([2])
    v["subscribe"] = packet(8, 2, body)
    body = (9).to_bytes(2, "big") + props(p_user("u", "2"))
    body += bytes([1, 2, 162])
    v["suback"] = packet(9, 0, body)
    body = (10).to_bytes(2, "big") + props(p_user("u", "3"))
    body += utf8("sensors/#") + utf8("$share/g/jobs/+")
    v["unsubscribe"] = packet(10, 2, body)
    body = (10).to_bytes(2, "big") + props() + bytes([0, 17])
    v["unsuback"] = packet(11, 0, body)
    body = (7).to_bytes(2, "big") + bytes([16]) + props(
        p_utf8(31, "none"), p_user("u", "4"))
    v["puback"] = packet(4, 0, body)
    v["pubrec"] = packet(5, 0, (8).to_bytes(2, "big"))
    body = (8).to_bytes(2, "big") + bytes([146]) + props()
    v["pubrel"] = packet(6, 2, body)
    v["pubcomp"] = packet(7, 0, (8).to_bytes(2, "big"))
    body = bytes([4]) + props(p_u32(17, 0),
                              p_utf8(28, "mqtt://x"),
                              p_utf8(31, "bye"), p_user("u", "5"))
    v["disconnect"] = packet(14, 0, body)
    v["disconnect_empty"] = packet(14, 0, b"")
    body = bytes([24]) + props(p_utf8(21, "m"),
                               p_bin(22, "challenge"),
                               p_utf8(31, "prove it"))
    v["auth"] = packet(15, 0, body)
    body = bytes([25]) + props(p_utf8(21, "m"),
                               p_bin(22, "response"))
    v["auth_reauth"] = packet(15, 0, body)
    return v


# ---------- raw packet IO + property parsing ----------

class RawConn:
    def __init__(self, sock):
        self.sock = sock
        self.buf = b""

    def send(self, data):
        self.sock.sendall(data)

    def recv_packet(self, timeout=10):
        self.sock.settimeout(timeout)
        while True:
            if len(self.buf) >= 2:
                # decode remaining length
                value = 0
                mult = 1
                pos = 1
                complete = False
                while pos < len(self.buf) and pos <= 4:
                    digit = self.buf[pos]
                    value += (digit & 0x7F) * mult
                    pos += 1
                    if not digit & 0x80:
                        complete = True
                        break
                    mult *= 128
                if complete and len(self.buf) >= pos + value:
                    raw = self.buf[:pos + value]
                    self.buf = self.buf[pos + value:]
                    return raw[0] >> 4, raw[0] & 0x0F, raw[pos:]
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("eof")
            self.buf += chunk


def parse_props(body, pos):
    length, pos = read_varint(body, pos)
    end = pos + length
    out = {}
    user = []
    sub_ids = []
    while pos < end:
        pid, pos = read_varint(body, pos)
        if pid in (1, 23, 25, 36, 37, 40, 41, 42):
            out[pid] = body[pos]
            pos += 1
        elif pid in (2, 17, 24, 39):
            out[pid] = int.from_bytes(body[pos:pos + 4], "big")
            pos += 4
        elif pid in (19, 33, 34, 35):
            out[pid] = int.from_bytes(body[pos:pos + 2], "big")
            pos += 2
        elif pid == 11:
            value, pos = read_varint(body, pos)
            sub_ids.append(value)
        elif pid in (9, 22):
            n = int.from_bytes(body[pos:pos + 2], "big")
            out[pid] = body[pos + 2:pos + 2 + n]
            pos += 2 + n
        elif pid == 38:
            key, pos = read_utf8(body, pos)
            value, pos = read_utf8(body, pos)
            user.append((key, value))
        else:
            value, pos = read_utf8(body, pos)
            out[pid] = value
    out["user"] = user
    out["sub_ids"] = sub_ids
    return out, end


def read_varint(body, pos):
    value = 0
    mult = 1
    while True:
        digit = body[pos]
        pos += 1
        value += (digit & 0x7F) * mult
        if not digit & 0x80:
            return value, pos
        mult *= 128


def read_utf8(body, pos):
    n = int.from_bytes(body[pos:pos + 2], "big")
    return body[pos + 2:pos + 2 + n].decode(), pos + 2 + n


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def build_programs(tmp):
    if not Path(YEVC).exists():
        env = dict(os.environ)
        env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
        r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
                           capture_output=True, text=True, timeout=600)
        check("cargo build yevc", r.returncode == 0,
              (r.stdout + r.stderr)[-1000:])
    exes = {}
    for name in ("unit", "broker_main", "scenario_basic",
                 "scenario_profiles", "scenario_lifecycle",
                 "client_vs_raw"):
        out = tmp / name
        r = subprocess.run(
            [YEVC, "build", str(ROOT / "tests" / "mqtt5" / f"{name}.yev"),
             "-o", str(out)], capture_output=True, text=True,
            timeout=300)
        check(f"build {name}", r.returncode == 0,
              (r.stdout + r.stderr)[:2000])
        exes[name] = out
    return exes


def run_broker_scenario(exes, profile, scenario, *extra):
    port = free_port()
    broker = subprocess.Popen(
        [str(exes["broker_main"]), str(port), profile],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        ready = broker.stdout.readline()
        check(f"broker ready ({profile})",
              "MQTT BROKER READY" in ready, ready)
        r = subprocess.run([str(exes[scenario]), str(port), *extra],
                           capture_output=True, text=True, timeout=120)
        ok_lines = r.stdout.count("\nok ") + r.stdout.startswith("ok ")
        print(r.stdout, end="")
        if r.stderr:
            print(r.stderr, end="")
        check(f"{scenario} {profile} rc", r.returncode == 0,
              f"rc={r.returncode}")
        return port, ok_lines
    finally:
        broker.terminate()
        try:
            broker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            broker.kill()


def raw_client_vs_broker(exes):
    """Independent Python MQTT 5 client against the YEV broker."""
    port = free_port()
    broker = subprocess.Popen(
        [str(exes["broker_main"]), str(port), "default"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        broker.stdout.readline()
        sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        c = RawConn(sock)
        body = utf8("MQTT") + bytes([5, 0x02]) + (60).to_bytes(2, "big")
        body += props(p_u32(17, 120), p_u16(34, 4),
                      p_user("py", "raw"))
        body += utf8("py-raw-client")
        c.send(packet(1, 0, body))
        ptype, _, body = c.recv_packet()
        check("raw connack type", ptype == 2)
        check("raw connack reason", body[1] == 0, body.hex())
        cprops, _ = parse_props(body, 2)
        check("raw connack receive maximum", cprops.get(33) == 20,
              str(cprops))
        check("raw connack topic alias maximum",
              cprops.get(34) == 32, str(cprops))
        check("raw connack maximum packet size",
              cprops.get(39) == 16777216, str(cprops))
        # SUBSCRIBE rawpy/# QoS 2 with subscription id 3.
        body = (1).to_bytes(2, "big") + props(p_varint(11, 3))
        body += utf8("rawpy/#") + bytes([2])
        c.send(packet(8, 2, body))
        ptype, _, body = c.recv_packet()
        check("raw suback", ptype == 9 and body[-1] == 2, body.hex())
        # PUBLISH QoS 1 with alias + content type; delivery
        # first (broker routes, then acks), then PUBACK.
        body = utf8("rawpy/x") + (2).to_bytes(2, "big") + props(
            p_utf8(3, "text/plain"), p_u16(35, 1)) + b"py1"
        c.send(packet(3, 0x02, body))
        ptype, flags, body = c.recv_packet()
        check("raw delivery qos1", ptype == 3 and (flags >> 1) & 3 == 1)
        topic, pos = read_utf8(body, 0)
        delivery_id = int.from_bytes(body[pos:pos + 2], "big")
        dprops, pos = parse_props(body, pos + 2)
        check("raw delivery topic/payload",
              topic == "rawpy/x" and body[pos:] == b"py1",
              f"{topic} {body[pos:]}")
        check("raw delivery subscription id",
              dprops["sub_ids"] == [3], str(dprops))
        check("raw delivery content type",
              dprops.get(3) == "text/plain", str(dprops))
        ptype, _, body = c.recv_packet()
        check("raw puback", ptype == 4
              and int.from_bytes(body[:2], "big") == 2, body.hex())
        c.send(packet(4, 0, delivery_id.to_bytes(2, "big")))
        # PUBLISH via alias, empty topic, QoS 0.
        body = utf8("") + props(p_u16(35, 1)) + b"py2"
        c.send(packet(3, 0, body))
        ptype, flags, body = c.recv_packet()
        topic, pos = read_utf8(body, 0)
        dprops, pos = parse_props(body, pos)
        check("raw alias delivery",
              ptype == 3 and body[pos:] == b"py2"
              and (topic == "rawpy/x" or dprops.get(35)),
              f"{topic} {dprops} {body[pos:]}")
        # QoS 2 publish: delivery (QoS 2), PUBREC, then
        # PUBREC->PUBREL and PUBREL->PUBCOMP.
        body = utf8("rawpy/y") + (3).to_bytes(2, "big") + props() + b"py3"
        c.send(packet(3, 0x04, body))
        ptype, flags, body = c.recv_packet()
        check("raw delivery qos2", ptype == 3 and (flags >> 1) & 3 == 2)
        topic, pos = read_utf8(body, 0)
        delivery_id = int.from_bytes(body[pos:pos + 2], "big")
        dprops, pos = parse_props(body, pos + 2)
        check("raw qos2 payload", body[pos:] == b"py3")
        ptype, _, body = c.recv_packet()
        check("raw pubrec", ptype == 5
              and int.from_bytes(body[:2], "big") == 3, body.hex())
        c.send(packet(5, 0, delivery_id.to_bytes(2, "big")))
        ptype, _, body = c.recv_packet()
        check("raw pubrel for delivery", ptype == 6
              and int.from_bytes(body[:2], "big") == delivery_id,
              body.hex())
        c.send(packet(7, 0, delivery_id.to_bytes(2, "big")))
        c.send(packet(6, 2, (3).to_bytes(2, "big")))
        ptype, _, body = c.recv_packet()
        check("raw pubcomp", ptype == 7
              and int.from_bytes(body[:2], "big") == 3, body.hex())
        # DISCONNECT with user property.
        c.send(packet(14, 0, bytes([0]) + props(p_user("bye", "py"))))
        sock.close()

        # Protocol errors on fresh connections.
        def fresh_connect(cid):
            s = socket.create_connection(("127.0.0.1", port),
                                         timeout=10)
            cc = RawConn(s)
            b = utf8("MQTT") + bytes([5, 0x02]) \
                + (60).to_bytes(2, "big") + props() + utf8(cid)
            cc.send(packet(1, 0, b))
            t, _, resp = cc.recv_packet()
            assert t == 2 and resp[1] == 0, resp.hex()
            return s, cc

        s, cc = fresh_connect("py-second-connect")
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props() + utf8("again")
        cc.send(packet(1, 0, b))
        ptype, _, body = cc.recv_packet()
        check("second CONNECT disconnect 130",
              ptype == 14 and body[0] == 130, body.hex())
        s.close()

        s, cc = fresh_connect("py-sub-id-publish")
        body = utf8("x/y") + props(p_varint(11, 1)) + b"boom"
        cc.send(packet(3, 0, body))
        ptype, _, body = cc.recv_packet()
        check("publish with subscription id disconnect 130",
              ptype == 14 and body[0] == 130, body.hex())
        s.close()

        # Unsupported protocol level -> CONNACK 132.
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        cc = RawConn(s)
        b = utf8("MQTT") + bytes([6, 0x02]) \
            + (60).to_bytes(2, "big") + props() + utf8("future")
        cc.send(packet(1, 0, b))
        ptype, _, body = cc.recv_packet()
        check("unsupported level connack 132",
              ptype == 2 and body[1] == 132, body.hex())
        s.close()

        # Duplicate CONNECT property -> connection closed,
        # no CONNACK.
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        cc = RawConn(s)
        dup = props(p_u16(33, 10), p_u16(33, 11))
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + dup + utf8("dup")
        cc.send(packet(1, 0, b))
        try:
            ptype, _, body = cc.recv_packet(timeout=5)
            check("duplicate property refused", False,
                  f"got packet type {ptype}")
        except (ConnectionError, socket.timeout, OSError):
            check("duplicate property refused", True)
        s.close()

        # Request Problem Information = 0: server DISCONNECT
        # carries no reason string.
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        cc = RawConn(s)
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props(p_byte(23, 0)) \
            + utf8("py-no-problem-info")
        cc.send(packet(1, 0, b))
        t, _, resp = cc.recv_packet()
        assert t == 2 and resp[1] == 0, resp.hex()
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props() + utf8("again")
        cc.send(packet(1, 0, b))
        ptype, _, body = cc.recv_packet()
        dprops, _ = parse_props(body, 1)
        check("request problem info 0 omits reason string",
              ptype == 14 and body[0] == 130
              and 31 not in dprops, body.hex())
        s.close()

        # Broker respects subscriber receive maximum = 1:
        # three QoS 1 deliveries arrive one ack at a time.
        s_sub = socket.create_connection(("127.0.0.1", port),
                                         timeout=10)
        sub = RawConn(s_sub)
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props(p_u16(33, 1)) \
            + utf8("py-window-sub")
        sub.send(packet(1, 0, b))
        t, _, resp = sub.recv_packet()
        assert t == 2 and resp[1] == 0, resp.hex()
        body = (1).to_bytes(2, "big") + props() \
            + utf8("window/#") + bytes([1])
        sub.send(packet(8, 2, body))
        t, _, resp = sub.recv_packet()
        assert t == 9 and resp[-1] == 1, resp.hex()
        s_pub, pub = fresh_connect("py-window-pub")
        for n in (1, 2, 3):
            body = utf8("window/x") + (n).to_bytes(2, "big") \
                + props() + f"w{n}".encode()
            pub.send(packet(3, 0x02, body))
            t, _, resp = pub.recv_packet()
            assert t == 4, resp.hex()
        received = []
        for _ in range(3):
            ptype, flags, body = sub.recv_packet()
            topic, pos = read_utf8(body, 0)
            did = int.from_bytes(body[pos:pos + 2], "big")
            _, pos = parse_props(body, pos + 2)
            received.append(body[pos:].decode())
            sub.send(packet(4, 0, did.to_bytes(2, "big")))
        check("broker receive-maximum window deliveries",
              received == ["w1", "w2", "w3"], str(received))
        s_sub.close()
        s_pub.close()

        # QoS 2 duplicate suppression: same packet id
        # republished before PUBREL is delivered once.
        s_sub = socket.create_connection(("127.0.0.1", port),
                                         timeout=10)
        sub = RawConn(s_sub)
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props() \
            + utf8("py-qos2-sub")
        sub.send(packet(1, 0, b))
        t, _, resp = sub.recv_packet()
        assert t == 2 and resp[1] == 0, resp.hex()
        body = (1).to_bytes(2, "big") + props() \
            + utf8("dup/#") + bytes([2])
        sub.send(packet(8, 2, body))
        t, _, resp = sub.recv_packet()
        assert t == 9 and resp[-1] == 2, resp.hex()
        s_pub, pub = fresh_connect("py-qos2-pub")
        body = utf8("dup/x") + (9).to_bytes(2, "big") \
            + props() + b"once"
        pub.send(packet(3, 0x04, body))
        t, _, resp = pub.recv_packet()
        check("qos2 first pubrec", t == 5
              and int.from_bytes(resp[:2], "big") == 9,
              resp.hex())
        pub.send(packet(3, 0x0C, body))  # DUP + QoS 2
        t, _, resp = pub.recv_packet()
        check("qos2 duplicate pubrec", t == 5
              and int.from_bytes(resp[:2], "big") == 9,
              resp.hex())
        pub.send(packet(6, 2, (9).to_bytes(2, "big")))
        t, _, resp = pub.recv_packet()
        check("qos2 pubcomp", t == 7
              and int.from_bytes(resp[:2], "big") == 9,
              resp.hex())
        ptype, flags, body = sub.recv_packet()
        topic, pos = read_utf8(body, 0)
        did = int.from_bytes(body[pos:pos + 2], "big")
        _, pos = parse_props(body, pos + 2)
        check("qos2 delivered once payload",
              body[pos:] == b"once", body.hex())
        sub.send(packet(5, 0, did.to_bytes(2, "big")))
        ptype, _, body = sub.recv_packet()
        check("qos2 delivery pubrel", ptype == 6, body.hex())
        sub.send(packet(7, 0, did.to_bytes(2, "big")))
        # Marker proves no second copy was queued.
        body = utf8("dup/x") + (10).to_bytes(2, "big") \
            + props() + b"marker"
        pub.send(packet(3, 0x02, body))
        t, _, resp = pub.recv_packet()
        assert t == 4, resp.hex()
        ptype, flags, body = sub.recv_packet()
        topic, pos = read_utf8(body, 0)
        did = int.from_bytes(body[pos:pos + 2], "big")
        _, pos = parse_props(body, pos + 2)
        check("qos2 duplicate not redelivered",
              body[pos:] == b"marker", body.hex())
        sub.send(packet(4, 0, did.to_bytes(2, "big")))
        s_sub.close()
        s_pub.close()
    finally:
        broker.terminate()
        try:
            broker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            broker.kill()


def raw_smallpacket_broker(exes):
    """Broker maximum packet size enforcement (DISCONNECT 149)."""
    port = free_port()
    broker = subprocess.Popen(
        [str(exes["broker_main"]), str(port), "smallpacket"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        broker.stdout.readline()
        sock = socket.create_connection(("127.0.0.1", port),
                                        timeout=10)
        c = RawConn(sock)
        b = utf8("MQTT") + bytes([5, 0x02]) \
            + (60).to_bytes(2, "big") + props() + utf8("py-small")
        c.send(packet(1, 0, b))
        ptype, _, body = c.recv_packet()
        cprops, _ = parse_props(body, 2)
        check("smallpacket connack maximum packet size",
              ptype == 2 and cprops.get(39) == 64, str(cprops))
        body = utf8("big/topic") + props() + b"x" * 100
        c.send(packet(3, 0, body))
        ptype, _, body = c.recv_packet()
        check("broker disconnect packet too large 149",
              ptype == 14 and body[0] == 149, body.hex())
        sock.close()
    finally:
        broker.terminate()
        try:
            broker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            broker.kill()


def raw_broker_vs_client(exes):
    """Independent Python fake broker asserting YEV client bytes."""
    port = free_port()
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(1)
    client = subprocess.Popen(
        [str(exes["client_vs_raw"]), str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        listener.settimeout(15)
        sock, _ = listener.accept()
        c = RawConn(sock)
        ptype, _, body = c.recv_packet()
        check("yev CONNECT type", ptype == 1)
        name, pos = read_utf8(body, 0)
        check("yev CONNECT protocol", name == "MQTT"
              and body[pos] == 5, body.hex())
        flags = body[pos + 1]
        check("yev CONNECT clean start", flags & 0x02 == 0x02)
        cprops, pos = parse_props(body, pos + 4)
        check("yev CONNECT session expiry", cprops.get(17) == 600,
              str(cprops))
        check("yev CONNECT topic alias maximum",
              cprops.get(34) == 8, str(cprops))
        check("yev CONNECT request response info",
              cprops.get(25) == 1, str(cprops))
        check("yev CONNECT user property",
              cprops["user"] == [("client", "yev")], str(cprops))
        check("yev CONNECT maximum packet size",
              cprops.get(39) == 128, str(cprops))
        client_id, pos = read_utf8(body, pos)
        check("yev CONNECT client id", client_id == "yev5-raw")
        # CONNACK with negotiated limits.
        body = bytes([0, 0]) + props(
            p_u16(33, 5), p_u16(34, 4),
            p_utf8(26, "raw-response/"), p_u32(39, 1048576))
        c.send(packet(2, 0, body))
        ptype, _, body = c.recv_packet()
        check("yev SUBSCRIBE type", ptype == 8)
        sub_id_packet = int.from_bytes(body[:2], "big")
        sprops, pos = parse_props(body, 2)
        check("yev SUBSCRIBE subscription id",
              sprops["sub_ids"] == [9], str(sprops))
        filt, pos = read_utf8(body, pos)
        check("yev SUBSCRIBE filter/options",
              filt == "raw/topic" and body[pos] == 1,
              f"{filt} {body[pos]}")
        body = sub_id_packet.to_bytes(2, "big") + props() + bytes([1])
        c.send(packet(9, 0, body))
        ptype, flags, body = c.recv_packet()
        check("yev PUBLISH qos1", ptype == 3
              and (flags >> 1) & 3 == 1)
        topic, pos = read_utf8(body, 0)
        pub_id = int.from_bytes(body[pos:pos + 2], "big")
        pprops, pos = parse_props(body, pos + 2)
        check("yev PUBLISH topic/payload",
              topic == "raw/topic" and body[pos:] == b"from-yev")
        check("yev PUBLISH properties",
              pprops.get(3) == "text/plain"
              and pprops.get(35) == 2, str(pprops))
        c.send(packet(4, 0, pub_id.to_bytes(2, "big")))
        # Deliver with alias registration, then empty-topic alias.
        body = utf8("raw/topic") + (50).to_bytes(2, "big") + props(
            p_varint(11, 9), p_u16(35, 1)) + b"from-raw"
        c.send(packet(3, 0x02, body))
        ptype, _, body = c.recv_packet()
        check("yev PUBACK for delivery", ptype == 4
              and int.from_bytes(body[:2], "big") == 50, body.hex())
        body = utf8("") + props(p_u16(35, 1)) + b"alias-raw"
        c.send(packet(3, 0, body))
        ptype, flags, body = c.recv_packet()
        topic, pos = read_utf8(body, 0)
        pub_id = int.from_bytes(body[pos:pos + 2], "big")
        pprops, pos = parse_props(body, pos + 2)
        check("yev PUBLISH via alias empty topic",
              ptype == 3 and topic == "" and pprops.get(35) == 2
              and body[pos:] == b"alias-yev",
              f"{topic} {pprops} {body[pos:]}")
        c.send(packet(4, 0, pub_id.to_bytes(2, "big")))
        ptype, _, body = c.recv_packet()
        check("yev PINGREQ", ptype == 12 and body == b"")
        c.send(packet(13, 0, b""))
        # Oversized publish (> client's advertised 128):
        # client must DISCONNECT with reason 149.
        body = utf8("raw/topic") + props() + b"x" * 200
        c.send(packet(3, 0, body))
        ptype, _, body = c.recv_packet()
        check("yev DISCONNECT packet too large 149",
              ptype == 14 and body[0] == 149, body.hex())
        sock.close()
        out, _ = client.communicate(timeout=30)
        print(out, end="")
        check("client_vs_raw rc", client.returncode == 0
              and "CLIENT VS RAW OK" in out)
    finally:
        listener.close()
        if client.poll() is None:
            client.kill()


def main():
    mosquitto = shutil.which("mosquitto")
    try:
        import paho.mqtt.client  # noqa: F401
        paho = True
    except ImportError:
        paho = False
    print(f"external broker/library availability: "
          f"mosquitto={mosquitto} paho={paho}")
    if not mosquitto and not paho:
        print("note: no real broker or paho locally; verifying "
              "with spec byte vectors + independent raw-socket "
              "Python peer + YEV client<->YEV broker")

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        exes = build_programs(Path(tmp))
        # 1. Byte vectors.
        r = subprocess.run([str(exes["unit"])], capture_output=True,
                           text=True, timeout=60)
        print(r.stdout, end="")
        check("unit rc", r.returncode == 0 and "UNIT OK" in r.stdout)
        got = {}
        for line in r.stdout.splitlines():
            parts = line.split(" ", 1)
            if len(parts) == 2 and all(
                    ch in "0123456789abcdef" for ch in parts[1]):
                got[parts[0]] = bytes.fromhex(parts[1])
        for name, expected in expected_vectors().items():
            check(f"byte vector {name}", got.get(name) == expected,
                  f"got {got.get(name, b'').hex()} "
                  f"want {expected.hex()}")
        # 2. YEV client <-> YEV broker scenarios.
        run_broker_scenario(exes, "default", "scenario_basic")
        run_broker_scenario(exes, "auth", "scenario_profiles", "auth")
        run_broker_scenario(exes, "limited", "scenario_profiles",
                            "limited")
        run_broker_scenario(exes, "password", "scenario_profiles",
                            "password")
        run_broker_scenario(exes, "default", "scenario_lifecycle")
        # 3. Independent raw-socket peer, both directions.
        raw_client_vs_broker(exes)
        raw_smallpacket_broker(exes)
        raw_broker_vs_client(exes)
    # 4. Existing MQTT 3.1.1 check.
    r = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "auto2_pkg" / "run_all.py")],
        cwd=ROOT, capture_output=True, text=True, timeout=900)
    print(r.stdout[-4000:], end="")
    if r.returncode != 0:
        print(r.stderr[-2000:], end="")
    check("existing auto2_pkg (mqtt 3.1.1) check",
          r.returncode == 0, f"rc={r.returncode}")

    print(f"MQTT5 CHECKS {checks} FAILURES {len(failures)}")
    if failures:
        print("CHECK MQTT5 FAILED:", ", ".join(failures))
        return 1
    print("CHECK MQTT5 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
