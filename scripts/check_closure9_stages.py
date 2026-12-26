#!/usr/bin/env python3
"""Closure batch 9 checks: earliest-stage remainders.

Stage 2 generators (async generator combinators over
Stream), stage 4 geo (UPS, GeoJSON altitude, WKT EMPTY),
game (ECS), server (long-lived WebSocket serving loop),
MQTT broker (bounded offline queue, YEVB2 persisted
message properties + YEVB1 load compatibility).
References independent of the implementation: Snyder UPS
series in Python, RFC 6455 masked frames from a raw
socket, from-spec MQTT 5 packets from a raw socket.
Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import base64
import hashlib
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def ups_reference(lat_deg, lon_deg):
    a = 6378137.0
    f = 1 / 298.257223563
    e = math.sqrt(f * (2 - f))
    k0 = 0.994
    north = lat_deg >= 0
    phi = math.radians(abs(lat_deg))
    lam = math.radians(lon_deg)
    t = math.tan(math.pi / 4 - phi / 2) / (
        ((1 - e * math.sin(phi))
         / (1 + e * math.sin(phi))) ** (e / 2))
    rho = a * k0 * 2 * t / math.sqrt(
        (1 + e) ** (1 + e) * (1 - e) ** (1 - e))
    x = 2000000 + rho * math.sin(lam)
    y = 2000000 + (-rho if north else rho) * math.cos(lam)
    return x, y


def check_probe(tmp):
    source = (imp(tmp, "geo.yev") + imp(tmp, "generator.yev")
              + imp(tmp, "game.yev") + r'''
fn dbl(x: Int) -> Int { return x * 2; }
fn even(x: &Int) -> Bool { return x % 2 == 0; }
fn main() -> Int {
    let pts: List<GeoPoint> = [
        geo_point(85.0, -30.0), geo_point(80.0, 45.0),
        geo_point(0.0 - 82.5, 120.0),
        geo_point(0.0 - 90.0, 0.0), geo_point(90.0, 0.0)];
    var i = 0;
    while i < pts.len() {
        let u = geo_ups_from_point(&pts[i]);
        let back = geo_point_from_ups(
            u.north, u.easting_m, u.northing_m);
        println("ups " + to_string(toInt(u.easting_m * 1000.0))
            + " " + to_string(toInt(u.northing_m * 1000.0))
            + " " + geo_format_coord(back.lat)
            + " " + geo_format_coord(back.lon));
        i = i + 1;
    }
    let poly_text = "{\"type\":\"Polygon\",\"coordinates\":"
        + "[[[0,80,10],[1,80],[1,81,30],[0,80,10]],"
        + "[[0.2,80.2,5],[0.3,80.2],[0.3,80.3],"
        + "[0.2,80.2,5]]]}";
    let poly = geo_geojson_parse_alt(&poly_text);
    println("poly " + to_string(poly.geometry.ok)
        + " " + to_string(poly.geometry.points.len())
        + " " + to_string(poly.geometry.ring_starts.len())
        + " " + to_string(poly.geometry.ring_starts[1])
        + " " + geo_format_coord(poly.altitudes_m[2])
        + " " + to_string(poly.altitudes_m[1]
            != poly.altitudes_m[1]));
    let bad_text = "{\"type\":\"Point\",\"coordinates\":"
        + "[1,2,3,4]}";
    let bad = geo_geojson_parse_alt(&bad_text);
    println("bad4 " + to_string(bad.geometry.ok));
    let e1 = geo_wkt_parse_empty(&"linestring empty");
    let e2 = geo_wkt_parse_empty(&"POINT(1 2)");
    let e3 = geo_wkt_parse_empty(&"POINT EMPTY(1 2)");
    println("wkt " + to_string(e1.ok) + " " + e1.kind
        + " " + to_string(e2.ok)
        + " " + to_string(e2.points.len())
        + " " + to_string(e3.ok));
    let token = cancel_token();
    let vals = gen_async_collect(gen_async_take(
        gen_async_map(gen_async_filter(
            gen_async_range(0, 100, 3, 0, 2, token),
            even, 2, token), dbl, 2, token), 4, 2, token));
    var line = "async";
    i = 0;
    while i < vals.len() {
        line = line + " " + to_string(vals[i]);
        i = i + 1;
    }
    println(line);
    var world = game_ecs_world_new();
    var pos = game_ecs_store_new::<Int>();
    var hp = game_ecs_store_new::<Int>();
    let a = game_ecs_spawn(&mut world);
    let b = game_ecs_spawn(&mut world);
    let c = game_ecs_spawn(&mut world);
    game_ecs_set(&mut pos, a, 1);
    game_ecs_set(&mut pos, b, 2);
    game_ecs_set(&mut pos, c, 3);
    game_ecs_set(&mut pos, b, 22);
    game_ecs_set(&mut hp, b, 7);
    game_ecs_set(&mut hp, c, 8);
    println("ecs " + to_string(game_ecs_join(&pos, &hp).len())
        + " " + to_string(pos.values[
            game_ecs_store_index(&pos, b)])
        + " " + to_string(game_ecs_remove(&mut pos, a))
        + " " + to_string(game_ecs_has(&pos, a))
        + " " + to_string(game_ecs_has(&pos, c)));
    game_ecs_despawn(&mut world, b);
    let d = game_ecs_spawn(&mut world);
    println("ecs2 " + to_string(game_ecs_alive(&world, b))
        + " " + to_string(game_ecs_alive(&world, d))
        + " " + to_string(game_ecs_count(&world)));
    return 0;
}
''')
    exe = build(source, tmp, "probe9")
    out = subprocess.run([str(exe)], capture_output=True,
                         text=True, timeout=60)
    check(out.returncode == 0, "probe runs", out.stderr)
    lines = out.stdout.strip().splitlines()
    cases = [(85.0, -30.0), (80.0, 45.0), (-82.5, 120.0),
             (-90.0, 0.0), (90.0, 0.0)]
    for idx, (lat, lon) in enumerate(cases):
        parts = lines[idx].split()
        ex, ey = ups_reference(lat, lon)
        check(abs(int(parts[1]) / 1000 - ex) < 0.01
              and abs(int(parts[2]) / 1000 - ey) < 0.01,
              f"UPS forward {lat},{lon} vs Snyder reference",
              lines[idx])
        if abs(lat) < 90:
            check(abs(float(parts[3]) - lat) < 1e-5
                  and abs(float(parts[4]) - lon) < 1e-5,
                  f"UPS inverse round-trip {lat},{lon}",
                  lines[idx])
        else:
            check(abs(float(parts[3]) - lat) < 1e-5,
                  f"UPS pole inverse {lat}", lines[idx])
    rest = lines[5:]
    check(rest[0] == "poly true 8 2 4 30.000000 true",
          "GeoJSON polygon altitude + NaN for missing",
          rest[0])
    check(rest[1] == "bad4 false",
          "GeoJSON 4-element position refused", rest[1])
    check(rest[2] == "wkt true LineString true 1 false",
          "WKT EMPTY / delegate / EMPTY-with-coords refused",
          rest[2])
    check(rest[3] == "async 0 12 24 36",
          "async generator range/filter/map/take", rest[3])
    check(rest[4] == "ecs 2 22 true false true",
          "ECS join/set-replace/remove", rest[4])
    check(rest[5] == "ecs2 false true 3",
          "ECS generation stale handle + recycle", rest[5])


def ws_frame(opcode, payload, fin=True):
    mask = b"\x01\x02\x03\x04"
    head = bytes([(0x80 if fin else 0) | opcode])
    if len(payload) < 126:
        head += bytes([0x80 | len(payload)])
    elif len(payload) <= 65535:
        head += bytes([0x80 | 126]) + struct.pack(
            ">H", len(payload))
    else:
        head += bytes([0x80 | 127]) + struct.pack(
            ">Q", len(payload))
    masked = bytes(b ^ mask[i % 4]
                   for i, b in enumerate(payload))
    return head + mask + masked


def ws_recv(sock, buf):
    while len(buf) < 2:
        chunk = sock.recv(4096)
        if not chunk:
            return None, buf
        buf += chunk
    length = buf[1] & 127
    pos = 2
    if length == 126:
        while len(buf) < pos + 2:
            buf += sock.recv(4096)
        length = struct.unpack(">H", buf[pos:pos + 2])[0]
        pos += 2
    elif length == 127:
        while len(buf) < pos + 8:
            buf += sock.recv(4096)
        length = struct.unpack(">Q", buf[pos:pos + 8])[0]
        pos += 8
    while len(buf) < pos + length:
        chunk = sock.recv(4096)
        if not chunk:
            return None, buf
        buf += chunk
    return (buf[0] & 15, buf[pos:pos + length]), buf[pos + length:]


def check_websocket(tmp):
    port = free_port()
    source = imp(tmp, "server.yev") + r'''
fn echo(payload: &String) -> Option<String> {
    if payload == &"drop" {
        return Option::None;
    }
    return Option::Some("echo:" + payload);
}
fn main() -> Int {
    let handled = server_serve_websocket_n(
        %d, 4, 5000, echo);
    println("handled " + to_string(handled));
    return 0;
}
''' % port
    exe = build(source, tmp, "ws9")
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        key = base64.b64encode(b"0123456789abcdef").decode()
        sock = None
        for _ in range(50):
            try:
                sock = socket.create_connection(
                    ("127.0.0.1", port), timeout=5)
                break
            except OSError:
                time.sleep(0.1)
        check(sock is not None, "websocket server accepts")
        sock.sendall((
            "GET /chat HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += sock.recv(4096)
        head, buf = buf.split(b"\r\n\r\n", 1)
        expect_accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-"
             "C5AB0DC85B11").encode()).digest()).decode()
        check(b"101" in head.splitlines()[0]
              and expect_accept.encode() in head,
              "websocket handshake 101 + accept key",
              head.decode(errors="replace"))
        sock.sendall(ws_frame(1, b"hello"))
        frame, buf = ws_recv(sock, buf)
        check(frame == (1, b"echo:hello"),
              "websocket text echo", str(frame))
        sock.sendall(ws_frame(9, b"pingdata"))
        frame, buf = ws_recv(sock, buf)
        check(frame == (10, b"pingdata"),
              "websocket ping answered pong", str(frame))
        # Fragmented text message.
        sock.sendall(ws_frame(1, b"frag", fin=False)
                     + ws_frame(0, b"mented"))
        frame, buf = ws_recv(sock, buf)
        check(frame == (1, b"echo:fragmented"),
              "websocket fragmentation reassembled",
              str(frame))
        sock.sendall(ws_frame(1, b"drop"))
        sock.sendall(ws_frame(8, struct.pack(">H", 1000)))
        frame, buf = ws_recv(sock, buf)
        check(frame is not None and frame[0] == 8,
              "websocket close echoed", str(frame))
        sock.close()
        out, _ = proc.communicate(timeout=15)
        check("handled 3" in out,
              "websocket loop handled 3 data messages", out)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


# ---- minimal MQTT 5 raw client (from spec) ----

def mqtt_varint(n):
    out = b""
    while True:
        digit = n % 128
        n //= 128
        if n:
            digit |= 128
        out += bytes([digit])
        if not n:
            return out


def mqtt_packet(ptype, flags, body):
    return bytes([(ptype << 4) | flags]) \
        + mqtt_varint(len(body)) + body


def mqtt_utf8(text):
    raw = text.encode()
    return struct.pack(">H", len(raw)) + raw


class MqttClient:
    def __init__(self, port, client_id, session_expiry=0,
                 clean_start=True):
        self.sock = socket.create_connection(
            ("127.0.0.1", port), timeout=5)
        self.buf = b""
        props = b""
        if session_expiry:
            props += b"\x11" + struct.pack(
                ">I", session_expiry)
        connect_flags = 0x02 if clean_start else 0x00
        body = (mqtt_utf8("MQTT") + bytes([5, connect_flags])
                + struct.pack(">H", 60)
                + mqtt_varint(len(props)) + props
                + mqtt_utf8(client_id))
        self.sock.sendall(mqtt_packet(1, 0, body))
        self.connack = self.recv()

    def recv(self):
        while len(self.buf) < 2:
            chunk = self.sock.recv(4096)
            if not chunk:
                return None
            self.buf += chunk
        multiplier = 1
        length = 0
        pos = 1
        while True:
            while len(self.buf) <= pos:
                self.buf += self.sock.recv(4096)
            digit = self.buf[pos]
            pos += 1
            length += (digit & 127) * multiplier
            multiplier *= 128
            if not digit & 128:
                break
        while len(self.buf) < pos + length:
            chunk = self.sock.recv(4096)
            if not chunk:
                return None
            self.buf += chunk
        packet = (self.buf[0] >> 4, self.buf[0] & 15,
                  self.buf[pos:pos + length])
        self.buf = self.buf[pos + length:]
        return packet

    def publish(self, topic, payload, qos=1, retain=False,
                props=b"", packet_id=7):
        flags = (qos << 1) | (1 if retain else 0)
        body = mqtt_utf8(topic)
        if qos:
            body += struct.pack(">H", packet_id)
        body += mqtt_varint(len(props)) + props
        body += payload.encode()
        self.sock.sendall(mqtt_packet(3, flags, body))
        if qos:
            return self.recv()
        return None

    def subscribe(self, topic_filter, qos=1, packet_id=9):
        body = (struct.pack(">H", packet_id)
                + b"\x00" + mqtt_utf8(topic_filter)
                + bytes([qos]))
        self.sock.sendall(mqtt_packet(8, 2, body))
        return self.recv()

    def close(self, graceful=True):
        try:
            if graceful:
                self.sock.sendall(
                    mqtt_packet(14, 0, b"\x00\x00"))
            self.sock.close()
        except OSError:
            pass


def publish_parts(packet):
    body = packet[2]
    tlen = struct.unpack(">H", body[:2])[0]
    topic = body[2:2 + tlen].decode()
    pos = 2 + tlen
    qos = (packet[1] >> 1) & 3
    if qos:
        pos += 2
    # property block varint
    multiplier = 1
    length = 0
    while True:
        digit = body[pos]
        pos += 1
        length += (digit & 127) * multiplier
        multiplier *= 128
        if not digit & 128:
            break
    props = body[pos:pos + length]
    payload = body[pos + length:]
    return topic, props, payload


def check_broker(tmp):
    port = free_port()
    persist = tmp / "broker9.bin"
    source = imp(tmp, "mqtt_broker.yev") + r'''
fn main() -> Int {
    var config = mqtt_broker_config();
    config.persistence_path = "%s";
    config.offline_queue_max = 2;
    config.sys_interval_ms = 0;
    return mqtt_broker_serve(%d, &config);
}
''' % (persist, port)
    exe = build(source, tmp, "broker9")

    def start():
        proc = subprocess.Popen(
            [str(exe)], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        line = proc.stdout.readline()
        check("READY" in line, "broker9 ready", line)
        return proc

    # content-type (3) + user property (38) properties.
    props = (b"\x03" + mqtt_utf8("text/plain")
             + b"\x26" + mqtt_utf8("origin")
             + mqtt_utf8("closure9"))
    proc = start()
    try:
        sub = MqttClient(port, "sub9", session_expiry=3600,
                         clean_start=False)
        check(sub.connack[2][1] == 0, "broker9 sub connect")
        sub.subscribe("sensors/#", qos=1)
        sub.close(graceful=False)
        time.sleep(0.4)
        pub = MqttClient(port, "pub9")
        pub.publish("sensors/temp", "21.5", qos=1,
                    retain=True, props=props, packet_id=1)
        for i in range(5):
            pub.publish("sensors/queue", f"m{i}", qos=1,
                        packet_id=10 + i)
        pub.close()
        time.sleep(0.4)
    finally:
        proc.kill()
        proc.wait(timeout=10)
    data = persist.read_bytes()
    check(data[:5] == b"YEVB2",
          "broker persistence written as YEVB2",
          data[:5].decode(errors="replace"))

    proc = start()
    try:
        sub = MqttClient(port, "sub9", session_expiry=3600,
                         clean_start=False)
        check(sub.connack[2][0] & 1 == 1,
              "broker9 session present after restart")
        # Offline queue was bounded to 2 (drop-oldest):
        # retained temp was queued first, then m0..m4; only
        # the last two survive.
        got = []
        sub.sock.settimeout(3)
        try:
            while len(got) < 4:
                packet = sub.recv()
                if packet is None:
                    break
                if packet[0] == 3:
                    topic, pprops, payload = \
                        publish_parts(packet)
                    got.append((topic, pprops, payload))
                    # PUBACK QoS 1 deliveries.
                    body = packet[2]
                    tlen = struct.unpack(
                        ">H", body[:2])[0]
                    pid = body[2 + tlen:4 + tlen]
                    sub.sock.sendall(mqtt_packet(
                        4, 0, pid + b"\x00\x00"))
        except (socket.timeout, TimeoutError, OSError):
            pass
        payloads = [g[2] for g in got]
        check(payloads == [b"m3", b"m4"],
              "offline queue bounded drop-oldest (2 kept)",
              str(payloads))
        # Retained message with properties after restart.
        sub.subscribe("sensors/temp", qos=1, packet_id=21)
        retained = None
        try:
            for _ in range(6):
                packet = sub.recv()
                if packet and packet[0] == 3:
                    retained = publish_parts(packet)
                    break
        except (socket.timeout, TimeoutError, OSError):
            pass
        check(retained is not None
              and retained[2] == b"21.5"
              and b"text/plain" in retained[1]
              and b"closure9" in retained[1],
              "retained properties survive restart (YEVB2)",
              str(retained))
        sub.close()
    finally:
        proc.kill()
        proc.wait(timeout=10)

    # YEVB1 compatibility: hand-write a v1 file with one
    # retained message, broker must load and deliver it.
    def field(raw):
        if isinstance(raw, str):
            raw = raw.encode()
        return struct.pack(">I", len(raw)) + raw
    v1 = b"YEVB1" + struct.pack(">I", 1)
    v1 += bytes([1]) + struct.pack(">I", 0)  # qos, no expiry
    v1 += field("legacy/topic") + field("old") + field("pub0")
    v1 += struct.pack(">I", 0)  # no sessions
    persist.write_bytes(v1)
    proc = start()
    try:
        client = MqttClient(port, "legacy9")
        client.subscribe("legacy/#", qos=1)
        packet = None
        try:
            for _ in range(6):
                got_packet = client.recv()
                if got_packet and got_packet[0] == 3:
                    packet = publish_parts(got_packet)
                    break
        except (socket.timeout, TimeoutError, OSError):
            pass
        check(packet is not None and packet[2] == b"old",
              "YEVB1 persistence file still loads",
              str(packet))
        client.close()
    finally:
        proc.kill()
        proc.wait(timeout=10)


def main():
    if not YEVC.exists():
        print("yevc missing; build first", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp:
        tmp = Path(tmp)
        check_probe(tmp)
        check_websocket(tmp)
        check_broker(tmp)
        example = build(
            (ROOT / "examples" / "closure9_stages.yev")
            .read_text().replace(
                '"../std/', '"' + str(ROOT / "std") + "/"),
            tmp, "example9")
        out = subprocess.run([str(example)],
                             capture_output=True, text=True,
                             timeout=60)
        check(out.returncode == 0
              and "async 0 4 8" in out.stdout
              and "POINT EMPTY" in out.stdout,
              "outside-developer example runs", out.stdout)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
