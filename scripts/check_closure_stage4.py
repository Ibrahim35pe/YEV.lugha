#!/usr/bin/env python3
"""Closure stage 4 independent reference checks.

Tracks (docs/CLOSURE_PASS.md stage 4 + DEEPEN4_WAVE /
INHERITANCE remaining lists): SQLite remainders (STORED/VIRTUAL
generated columns, DEFAULT expressions incl. CURRENT_*,
STRICT enforcement, trigger-body REPLACE / INSERT OR
<conflict> / INSERT ... SELECT / ON CONFLICT upsert),
MQTT remainders (client TLS, automatic reconnect with
resubscribe, disk-persisted offline queue, broker ACLs,
broker persistence, $SYS topics), geo (UTM, GeoJSON, WKT),
game (OBB rotation physics, distance joints, input
replay), server (concurrent serving, read timeout, gzip,
WebSocket upgrade/frames), inheritance (init initializer,
runtime reflection class_parent_name/class_ancestors).

References are independent of the implementation: Python
sqlite3 in both directions, a from-spec Python MQTT 5.0
peer (plain and over Python ssl), Python gzip/json, a
Python UTM series and SAT implementation, and the RFC
6455 accept-key example. TLS verification is mandatory:
a wrong CA must fail.
"""
import gzip
import json
import math
import os
import random
import re
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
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


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=60):
    result = subprocess.run(
        [str(exe), *args], capture_output=True, text=True,
        timeout=timeout)
    return result


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------------------------------------------------------- geo

def utm_reference(lat_deg, lon_deg):
    """Independent USGS UTM series (same published formulas,
    separate implementation)."""
    a = 6378137.0
    f = 1.0 / 298.257223563
    k0 = 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    zone = int((lon_deg + 180) // 6) + 1
    if 56 <= lat_deg < 64 and 3 <= lon_deg < 12:
        zone = 32
    if 72 <= lat_deg < 84:
        for lo, hi, z in [(0, 9, 31), (9, 21, 33),
                          (21, 33, 35), (33, 42, 37)]:
            if lo <= lon_deg < hi:
                zone = z
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat, tan_lat = (math.sin(lat), math.cos(lat),
                                 math.tan(lat))
    n = a / math.sqrt(1 - e2 * sin_lat ** 2)
    t = tan_lat ** 2
    c = ep2 * cos_lat ** 2
    aa = cos_lat * (lon - lon0)
    m = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64
              - 5 * e2 ** 3 / 256) * lat
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32
                + 45 * e2 ** 3 / 1024) * math.sin(2 * lat)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024)
             * math.sin(4 * lat)
             - (35 * e2 ** 3 / 3072) * math.sin(6 * lat))
    easting = k0 * n * (aa + (1 - t + c) * aa ** 3 / 6
                        + (5 - 18 * t + t ** 2 + 72 * c
                           - 58 * ep2) * aa ** 5 / 120) + 500000
    northing = k0 * (m + n * tan_lat * (
        aa ** 2 / 2
        + (5 - t + 9 * c + 4 * c ** 2) * aa ** 4 / 24
        + (61 - 58 * t + t ** 2 + 600 * c - 330 * ep2)
        * aa ** 6 / 720))
    if lat_deg < 0:
        northing += 10000000
    return zone, easting, northing


def check_geo(tmp):
    points = [(30.0444, 31.2357), (51.5074, -0.1278),
              (-33.8688, 151.2093), (64.1466, -21.9426),
              (35.6762, 139.6503), (-22.9068, -43.1729),
              (78.2232, 15.6267), (0.0, 0.0)]
    lines = []
    for lat, lon in points:
        lines.append(
            f'    if true {{ let u = geo_utm_from_point('
            f'&geo_point({lat}, {lon}));'
            f' println(to_string(u.zone) + " "'
            f' + to_string(u.easting_m) + " "'
            f' + to_string(u.northing_m) + " "'
            f' + to_string(u.north));'
            f' let back = geo_point_from_utm(u.zone, u.north,'
            f' u.easting_m, u.northing_m);'
            f' println(to_string(back.lat) + " "'
            f' + to_string(back.lon)); }}')
    source = imp(tmp, "geo.yev") + """
fn main() -> Int {
%s
    let cairo = geo_point(30.0444, 31.2357);
    println(geo_geojson_point(&cairo));
    var ring: List<GeoPoint> = [geo_point(30.0, 31.0),
        geo_point(30.0, 32.0), geo_point(31.0, 32.0)];
    var rings: List<List<GeoPoint> > = [ring];
    println(geo_geojson_polygon(&rings));
    println(geo_wkt_polygon(&rings));
    let parsed = geo_geojson_parse(
        &"{\\"type\\":\\"Feature\\",\\"geometry\\":{\\"type\\":\\"LineString\\",\\"coordinates\\":[[31.0,30.0],[32.5,31.25]]},\\"properties\\":{}}");
    println(parsed.kind + " " + to_string(parsed.points.len())
        + " " + to_string(parsed.points[1].lat));
    let bad = geo_geojson_parse(
        &"{\\"type\\":\\"Point\\",\\"coordinates\\":[31.0,30.0,5.0]}");
    println("bad " + to_string(bad.ok) + " " + bad.error);
    let wkt = geo_wkt_parse(
        &"POLYGON((31 30, 32 30, 32 31, 31 30),(31.2 30.2, 31.3 30.2, 31.3 30.3, 31.2 30.2))");
    println(wkt.kind + " " + to_string(wkt.points.len())
        + " " + to_string(wkt.ring_starts.len())
        + " " + to_string(wkt.ring_starts[1]));
    let polar = geo_utm_from_point(&geo_point(85.0, 0.0));
    println("polar " + to_string(polar.ok) + " " + polar.error);
    return 0;
}
""" % "\n".join(lines)
    exe = build(source, tmp, "geo_stage4")
    out = run(exe).stdout.strip().split("\n")
    for i, (lat, lon) in enumerate(points):
        zone, easting, northing = utm_reference(lat, lon)
        got = out[2 * i].split()
        check(int(got[0]) == zone
              and abs(float(got[1]) - easting) < 0.01
              and abs(float(got[2]) - northing) < 0.01,
              f"geo UTM forward {lat},{lon}",
              f"got {got} want {zone} {easting} {northing}")
        back = out[2 * i + 1].split()
        check(abs(float(back[0]) - lat) < 1e-6
              and abs(float(back[1]) - lon) < 1e-6,
              f"geo UTM roundtrip {lat},{lon}", str(back))
    rest = out[2 * len(points):]
    point = json.loads(rest[0])
    check(point == {"type": "Point",
                    "coordinates": [31.2357, 30.0444]},
          "geo GeoJSON point parses in Python", rest[0])
    polygon = json.loads(rest[1])
    ring = polygon["coordinates"][0]
    check(polygon["type"] == "Polygon" and len(ring) == 4
          and ring[0] == ring[-1],
          "geo GeoJSON polygon ring closed", rest[1])
    check(rest[2].startswith("POLYGON((31.000000 30.000000")
          and rest[2].rstrip().endswith("31.000000 30.000000))"),
          "geo WKT polygon closed", rest[2])
    check(rest[3] == "LineString 2 31.25",
          "geo GeoJSON Feature/LineString parse", rest[3])
    check(rest[4].startswith("bad false"),
          "geo GeoJSON altitude refused by name", rest[4])
    check(rest[5] == "Polygon 8 2 4",
          "geo WKT polygon with hole parse", rest[5])
    check(rest[6].startswith("polar false"),
          "geo UTM polar latitude refused", rest[6])


# ---------------------------------------------------------------- game

def sat_reference(a, b):
    def corners(o):
        cx, cy, hw, hh, deg = o
        rad = math.radians(deg)
        c, s = math.cos(rad), math.sin(rad)
        return [(cx + lx * c - ly * s, cy + lx * s + ly * c)
                for lx, ly in [(hw, hh), (-hw, hh),
                               (-hw, -hh), (hw, -hh)]]
    def axes(o):
        rad = math.radians(o[4])
        return [(math.cos(rad), math.sin(rad)),
                (-math.sin(rad), math.cos(rad))]
    best = None
    for axis in axes(a) + axes(b):
        pa = [x * axis[0] + y * axis[1] for x, y in corners(a)]
        pb = [x * axis[0] + y * axis[1] for x, y in corners(b)]
        # MTV penetration: projection radii sum minus centre
        # distance (correct also under containment).
        ra = (max(pa) - min(pa)) / 2
        rb = (max(pb) - min(pb)) / 2
        dist = abs((max(pa) + min(pa)) / 2
                   - (max(pb) + min(pb)) / 2)
        overlap = ra + rb - dist
        if overlap < 0:
            return False, 0.0
        if best is None or overlap < best:
            best = overlap
    return True, best


def check_game(tmp):
    rng = random.Random(20261226)
    cases = []
    for _ in range(40):
        a = (rng.uniform(-3, 3), rng.uniform(-3, 3),
             rng.uniform(0.3, 2), rng.uniform(0.3, 2),
             rng.uniform(0, 180))
        b = (rng.uniform(-3, 3), rng.uniform(-3, 3),
             rng.uniform(0.3, 2), rng.uniform(0.3, 2),
             rng.uniform(0, 180))
        cases.append((a, b))
    lines = []
    for a, b in cases:
        lines.append(
            "    if true { let s = game_obb_sat("
            f"&game_obb({a[0]!r}, {a[1]!r}, {a[2]!r}, {a[3]!r}, {a[4]!r}), "
            f"&game_obb({b[0]!r}, {b[1]!r}, {b[2]!r}, {b[3]!r}, {b[4]!r}));"
            " println(to_string(s.hit) + \" \""
            " + to_string(s.depth)); }")
    source = imp(tmp, "game.yev") + """
fn main() -> Int {
%s
    // Elastic head-on: velocities exchange, momentum kept.
    var bodies: List<GameBody> = [];
    var b1 = game_body_new(0.0, 0.0, 1.0, 1.0, 2.0);
    b1.vx = 3.0;
    b1.restitution = 1.0;
    b1.friction = 0.0;
    var b2 = game_body_new(4.0, 0.0, 1.0, 1.0, 2.0);
    b2.vx = 0.0 - 1.0;
    b2.restitution = 1.0;
    b2.friction = 0.0;
    bodies.push(b1);
    bodies.push(b2);
    var step = 0;
    while step < 120 {
        game_body_step(&mut bodies, 1.0 / 60.0, 0.0);
        step = step + 1;
    }
    println("elastic " + to_string(bodies[0].vx) + " "
        + to_string(bodies[1].vx));
    // Rotating box dropped on a floor settles flat.
    var drop: List<GameBody> = [];
    var box_body = game_body_new(0.0, 0.0, 1.0, 1.0, 1.0);
    box_body.angle_deg = 30.0;
    drop.push(box_body);
    var floor = game_body_new(0.0, 5.0, 20.0, 1.0, 100.0);
    floor.immovable = true;
    floor.friction = 0.9;
    drop.push(floor);
    step = 0;
    while step < 360 {
        game_body_step(&mut drop, 1.0 / 60.0, 9.8);
        step = step + 1;
    }
    println("settled " + to_string(drop[0].y) + " "
        + to_string(drop[0].angle_deg) + " "
        + to_string(drop[0].vy));
    // Distance joint: two bodies pulled to rest length.
    var jointed: List<GameBody> = [
        game_body_new(0.0, 0.0, 0.5, 0.5, 1.0),
        game_body_new(10.0, 0.0, 0.5, 0.5, 1.0)
    ];
    var joints: List<GameJoint> = [GameJoint {
        a: 0, b: 1, rest_length: 4.0, stiffness: 1.0
    }];
    let err = game_solve_distance_joints(
        &mut jointed, &joints, 10);
    println("joint " + to_string(err) + " "
        + to_string(jointed[1].x - jointed[0].x));
    // Input replay round-trip and just-pressed edge.
    var frames: List<GameInput> = [
        game_input_from_buttons(18),
        game_input_from_buttons(16),
        game_input_new()
    ];
    let back = game_replay_decode(&game_replay_encode(&frames));
    println("replay " + to_string(back.ok) + " "
        + to_string(back.frames.len()) + " "
        + to_string(back.frames[0].buttons) + " "
        + to_string(back.frames[0].axis_x) + " "
        + to_string(game_input_just_pressed(
            &frames[0], &frames[2], GAME_BUTTON_JUMP)));
    let bad = game_replay_decode(&"nope");
    println("replaybad " + to_string(bad.ok));
    return 0;
}
""" % "\n".join(lines)
    exe = build(source, tmp, "game_stage4")
    out = run(exe).stdout.strip().split("\n")
    sat_ok = True
    for i, (a, b) in enumerate(cases):
        hit, depth = sat_reference(a, b)
        got_hit, got_depth = out[i].split()
        if (got_hit == "true") != hit or (
                hit and abs(float(got_depth) - depth) > 1e-6):
            sat_ok = False
            print(f"  SAT mismatch case {i}: got {out[i]} "
                  f"want {hit} {depth}")
    check(sat_ok, "game OBB SAT vs Python reference (40 cases)")
    rest = out[len(cases):]
    elastic = rest[0].split()
    check(abs(float(elastic[1]) + 1.0) < 1e-6
          and abs(float(elastic[2]) - 3.0) < 1e-6,
          "game elastic collision exchanges velocities",
          rest[0])
    settled = rest[1].split()
    check(abs(float(settled[1]) - 3.0) < 0.05
          and abs(float(settled[2])) < 2.0
          and abs(float(settled[3])) < 0.5,
          "game rotating box settles flat on floor", rest[1])
    joint = rest[2].split()
    check(float(joint[1]) < 1e-9
          and abs(float(joint[2]) - 4.0) < 1e-9,
          "game distance joint reaches rest length", rest[2])
    check(rest[3] == "replay true 3 18 1 true",
          "game input replay round-trip", rest[3])
    check(rest[4] == "replaybad false",
          "game replay rejects bad header", rest[4])


# ---------------------------------------------------------------- server

def check_server(tmp):
    # gzip + websocket unit surface.
    source = imp(tmp, "server.yev") + """
fn main() -> Int {
    let payload = "hello stage4 hello stage4 hello stage4 "
        + "hello stage4 hello stage4 hello stage4 "
        + "hello stage4 hello stage4 hello stage4";
    if write_file(&"%s", &server_gzip(&payload)) {
        println("gz-ok");
    }
    println(server_websocket_accept(
        &"dGhlIHNhbXBsZSBub25jZQ=="));
    println(server_sha1_hex(&"abc"));
    // Masked client frame "Hi" (RFC 6455 example shape).
    var frame = byte_string(129) + byte_string(130)
        + byte_string(55) + byte_string(250)
        + byte_string(33) + byte_string(61)
        + byte_string(127) + byte_string(147);
    let decoded = server_websocket_decode(&frame);
    println("frame " + to_string(decoded.ok) + " "
        + to_string(decoded.opcode) + " " + decoded.payload
        + " " + to_string(decoded.consumed));
    let unmasked = server_websocket_decode(
        &server_websocket_frame(1, &"hi"));
    println("unmasked " + to_string(unmasked.ok) + " "
        + unmasked.error);
    let partial = server_websocket_decode(
        &frame.slice(0, 4));
    println("partial " + to_string(partial.complete));
    return 0;
}
""" % str(tmp / "stage4.gz")
    exe = build(source, tmp, "server_unit")
    out = run(exe).stdout.strip().split("\n")
    check(out[0] == "gz-ok", "server gzip written")
    with gzip.open(tmp / "stage4.gz", "rt") as fh:
        text = fh.read()
    check(text == "hello stage4 " * 8 + "hello stage4",
          "server gzip decompresses in Python", text[:40])
    check((tmp / "stage4.gz").stat().st_size < len(text),
          "server gzip actually compresses")
    check(out[1] == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=",
          "server WebSocket accept key (RFC 6455 vector)",
          out[1])
    check(out[2] == "a9993e364706816aba3e25717850c26c9cd0d89d",
          "server SHA-1 of abc", out[2])
    check(out[3] == "frame true 1 Hi 8",
          "server WebSocket masked frame decode", out[3])
    check(out[4].startswith("unmasked false"),
          "server WebSocket unmasked client frame refused",
          out[4])
    check(out[5] == "partial false",
          "server WebSocket partial frame waits", out[5])

    # Concurrent serving + read timeout over real sockets.
    port = free_port()
    source = imp(tmp, "server.yev") + """
fn slow(req: ServerRequest) -> ServerResponse {
    sleep_ms(400);
    return server_ok(&"slow");
}
fn fast(req: ServerRequest) -> ServerResponse {
    return server_ok(&"fast");
}
fn main() -> Int {
    var srv = server_new();
    server_get(&mut srv, &"/slow", slow);
    server_get(&mut srv, &"/fast", fast);
    var options = server_options();
    options.read_timeout_ms = 600;
    options.max_connections = 8;
    println("READY");
    let ok = server_serve_concurrent_n(
        &srv, %d, 5, &options);
    println("done " + to_string(ok));
    return 0;
}
""" % port
    exe = build(source, tmp, "server_concurrent")
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        check(proc.stdout.readline().strip() == "READY",
              "server concurrent listener ready")

        def connect_retry():
            # READY is printed before the listener binds.
            deadline = time.time() + 10
            while True:
                try:
                    return socket.create_connection(
                        ("127.0.0.1", port), timeout=10)
                except OSError:
                    if time.time() > deadline:
                        raise
                    time.sleep(0.05)

        def request(path):
            with connect_retry() as sock:
                sock.sendall(
                    f"GET {path} HTTP/1.1\r\nHost: x\r\n"
                    "Connection: close\r\n\r\n".encode())
                data = b""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                return data.decode(errors="replace")

        # A silent client must not block the others; it is
        # dropped by the read timeout.
        silent = connect_retry()
        start = time.time()
        threads = []
        results = []
        for _ in range(4):
            thread = threading.Thread(
                target=lambda: results.append(request("/slow")))
            thread.start()
            threads.append(thread)
        for thread in threads:
            thread.join(timeout=15)
        elapsed = time.time() - start
        check(len(results) == 4
              and all("slow" in r for r in results),
              "server concurrent slow requests all answered",
              str(results))
        check(elapsed < 1.2,
              "server concurrent is parallel, not sequential",
              f"{elapsed:.2f}s for 4x400ms")
        fast = request("/fast")
        check("fast" in fast,
              "server fast request after silent client", fast)
        silent.settimeout(5)
        try:
            dropped = silent.recv(1024)
        except socket.timeout:
            dropped = b"still-open"
        check(dropped == b"",
              "server silent client dropped by read timeout",
              repr(dropped))
        silent.close()
        out, _ = proc.communicate(timeout=15)
        check("done true" in out,
              "server concurrent serve_n returns", out)
    finally:
        if proc.poll() is None:
            proc.kill()


# ---------------------------------------------------------------- mqtt peer

def mqtt_packet(ptype, flags, body):
    remaining = len(body)
    encoded = b""
    while True:
        byte = remaining % 128
        remaining //= 128
        if remaining:
            byte |= 0x80
        encoded += bytes([byte])
        if not remaining:
            break
    return bytes([(ptype << 4) | flags]) + encoded + body


def mqtt_read_packet(conn):
    first = conn.recv(1)
    if not first:
        return None
    multiplier = 1
    remaining = 0
    while True:
        byte = conn.recv(1)[0]
        remaining += (byte & 0x7F) * multiplier
        multiplier *= 128
        if not byte & 0x80:
            break
    body = b""
    while len(body) < remaining:
        chunk = conn.recv(remaining - len(body))
        if not chunk:
            break
        body += chunk
    return first[0] >> 4, first[0] & 0x0F, body


def mqtt_utf8(text):
    data = text.encode()
    return struct.pack(">H", len(data)) + data


class MqttPeer:
    """Minimal independent MQTT 5.0 broker peer: CONNACK,
    SUBACK, PUBACK/PUBREC/PUBCOMP, records publishes, can
    push a publish to the client."""

    def __init__(self, port, tls_context=None):
        self.port = port
        self.tls_context = tls_context
        self.published = []
        self.subscribed = []
        self.connects = 0
        self.conn = None
        self.thread = None
        self.stop_flag = False
        self.push_queue = []

    def start(self):
        self.listener = socket.socket()
        self.listener.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", self.port))
        self.listener.listen(5)
        self.listener.settimeout(0.2)
        self.thread = threading.Thread(
            target=self._serve, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_flag = True
        try:
            if self.conn:
                self.conn.close()
        except OSError:
            pass
        try:
            self.listener.close()
        except OSError:
            pass
        if self.thread:
            self.thread.join(timeout=3)

    def _serve(self):
        while not self.stop_flag:
            try:
                raw, _ = self.listener.accept()
            except (socket.timeout, OSError):
                continue
            try:
                if self.tls_context:
                    raw = self.tls_context.wrap_socket(
                        raw, server_side=True)
            except (ssl.SSLError, OSError):
                continue
            self.conn = raw
            raw.settimeout(0.2)
            self._handle(raw)
            try:
                raw.close()
            except OSError:
                pass
            self.conn = None

    def _handle(self, conn):
        while not self.stop_flag:
            try:
                packet = mqtt_read_packet(conn)
            except (socket.timeout, OSError, IndexError):
                if self.push_queue:
                    topic, payload, qos = self.push_queue.pop(0)
                    body = mqtt_utf8(topic)
                    if qos:
                        body += struct.pack(">H", 77)
                    body += b"\x00" + payload.encode()
                    try:
                        conn.sendall(mqtt_packet(
                            3, qos << 1, body))
                    except OSError:
                        return
                continue
            if packet is None:
                return
            ptype, flags, body = packet
            if ptype == 1:  # CONNECT
                self.connects += 1
                conn.sendall(mqtt_packet(
                    2, 0, b"\x00\x00\x00"))
            elif ptype == 8:  # SUBSCRIBE
                packet_id = struct.unpack(">H", body[:2])[0]
                # properties length (varint, small here)
                pos = 2
                while body[pos] & 0x80:
                    pos += 1
                pos += 1
                reasons = b""
                while pos < len(body):
                    tlen = struct.unpack(
                        ">H", body[pos:pos + 2])[0]
                    topic = body[pos + 2:pos + 2 + tlen]
                    qos = body[pos + 2 + tlen] & 3
                    self.subscribed.append(
                        (topic.decode(), qos))
                    reasons += bytes([qos])
                    pos += 2 + tlen + 1
                conn.sendall(mqtt_packet(
                    9, 0, struct.pack(">H", packet_id)
                    + b"\x00" + reasons))
            elif ptype == 3:  # PUBLISH
                qos = (flags >> 1) & 3
                tlen = struct.unpack(">H", body[:2])[0]
                topic = body[2:2 + tlen].decode()
                pos = 2 + tlen
                packet_id = 0
                if qos:
                    packet_id = struct.unpack(
                        ">H", body[pos:pos + 2])[0]
                    pos += 2
                while body[pos] & 0x80:
                    pos += 1
                pos += 1
                payload = body[pos:].decode()
                self.published.append((topic, payload, qos))
                if qos == 1:
                    conn.sendall(mqtt_packet(
                        4, 0, struct.pack(">H", packet_id)
                        + b"\x00\x00"))
                elif qos == 2:
                    conn.sendall(mqtt_packet(
                        5, 0, struct.pack(">H", packet_id)
                        + b"\x00\x00"))
            elif ptype == 6:  # PUBREL
                packet_id = struct.unpack(">H", body[:2])[0]
                conn.sendall(mqtt_packet(
                    7, 0, struct.pack(">H", packet_id)
                    + b"\x00\x00"))
            elif ptype == 12:  # PINGREQ
                conn.sendall(mqtt_packet(13, 0, b""))
            elif ptype == 14:  # DISCONNECT
                return


def check_mqtt_session(tmp):
    port = free_port()
    queue = tmp / "outbox.bin"
    # Phase A: no broker -- publish queues to disk, process
    # exits. Phase B: broker up -- a fresh process loads the
    # queue, connects, resubscribes and flushes.
    source_a = imp(tmp, "mqtt5.yev") + """
fn main() -> Int {
    let options = mqtt5_connect_options(&"stage4-a");
    var session = mqtt5_session_new(
        &"127.0.0.1", %d, &options, &"%s");
    session.max_attempts = 1;
    println("connect " + to_string(
        mqtt5_session_connect(&mut session)));
    let sub = mqtt5_session_subscribe(
        &mut session, &"sensors/#", 1);
    println("subscribe-offline " + to_string(sub));
    let pub1 = mqtt5_session_publish(&mut session,
        &"sensors/temp", &"21.5", 1, false);
    println("queued " + to_string(pub1.ok) + " "
        + to_string(pub1.queued));
    let pub0 = mqtt5_session_publish(&mut session,
        &"sensors/temp", &"lost", 0, false);
    println("qos0 " + to_string(pub0.ok) + " " + pub0.error);
    return 0;
}
""" % (port, queue)
    exe_a = build(source_a, tmp, "mqtt_session_a")
    out_a = run(exe_a).stdout
    check("connect false" in out_a,
          "mqtt session connect fails without broker", out_a)
    check("subscribe-offline -2" in out_a,
          "mqtt session subscribe recorded offline", out_a)
    check("queued true true" in out_a,
          "mqtt session QoS1 queued offline", out_a)
    check("qos0 false" in out_a,
          "mqtt session QoS0 not silently queued", out_a)
    check(queue.exists() and queue.stat().st_size > 5,
          "mqtt offline queue persisted to disk")

    peer = MqttPeer(port)
    peer.start()
    try:
        source_b = imp(tmp, "mqtt5.yev") + """
fn main() -> Int {
    let options = mqtt5_connect_options(&"stage4-b");
    var session = mqtt5_session_new(
        &"127.0.0.1", %d, &options, &"%s");
    println("loaded " + to_string(session.outbox.len()));
    let sub = mqtt5_session_subscribe(
        &mut session, &"sensors/#", 1);
    println("subscribe-offline " + to_string(sub));
    println("connect " + to_string(
        mqtt5_session_connect(&mut session)));
    println("outbox " + to_string(session.outbox.len()));
    let pub1 = mqtt5_session_publish(&mut session,
        &"sensors/hum", &"40", 1, false);
    println("live " + to_string(pub1.ok) + " "
        + to_string(pub1.queued));
    mqtt5_session_disconnect(&mut session);
    return 0;
}
""" % (port, queue)
        exe_b = build(source_b, tmp, "mqtt_session_b")
        out_b = run(exe_b).stdout
        time.sleep(0.3)
        check("loaded 1" in out_b,
              "mqtt offline queue loaded by new process", out_b)
        check("connect true" in out_b
              and "outbox 0" in out_b,
              "mqtt reconnect flushes outbox", out_b)
        check(("sensors/temp", "21.5", 1) in peer.published,
              "mqtt queued publish delivered after reconnect",
              str(peer.published))
        check(("sensors/hum", "40", 1) in peer.published,
              "mqtt live publish after reconnect",
              str(peer.published))
        check(("sensors/#", 1) in peer.subscribed,
              "mqtt resubscribe on reconnect",
              str(peer.subscribed))
    finally:
        peer.stop()


def check_mqtt_tls(tmp):
    # Self-signed server cert for 127.0.0.1 via openssl.
    cert = tmp / "mqtt-cert.pem"
    key = tmp / "mqtt-key.pem"
    ca_cert = tmp / "mqtt-ca.pem"
    ca_key = tmp / "mqtt-ca-key.pem"
    csr = tmp / "mqtt.csr"
    ext = tmp / "mqtt-ext.cnf"
    ext.write_text(
        "subjectAltName=IP:127.0.0.1\n"
        "basicConstraints=CA:FALSE\n")
    result = subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048",
         "-keyout", str(ca_key), "-out", str(ca_cert),
         "-days", "2", "-nodes", "-subj", "/CN=stage4-ca"],
        capture_output=True, text=True, timeout=60)
    if result.returncode == 0:
        result = subprocess.run(
            ["openssl", "req", "-newkey", "rsa:2048",
             "-keyout", str(key), "-out", str(csr),
             "-nodes", "-subj", "/CN=127.0.0.1"],
            capture_output=True, text=True, timeout=60)
    if result.returncode == 0:
        result = subprocess.run(
            ["openssl", "x509", "-req", "-in", str(csr),
             "-CA", str(ca_cert), "-CAkey", str(ca_key),
             "-CAcreateserial", "-out", str(cert),
             "-days", "2", "-extfile", str(ext)],
            capture_output=True, text=True, timeout=60)
    check(result.returncode == 0,
          "mqtt TLS test certificate generated", result.stderr)
    if result.returncode != 0:
        return
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    chain = tmp / "mqtt-chain.pem"
    chain.write_text(cert.read_text()
                     + ca_cert.read_text())
    context.load_cert_chain(str(chain), str(key))
    port = free_port()
    peer = MqttPeer(port, tls_context=context)
    peer.start()
    peer.push_queue.append(("sensors/temp", "22.0", 1))
    try:
        source = imp(tmp, "mqtt5.yev") + """
fn main() -> Int {
    match read_file(&"%s") {
        Ok(ca) => {
            let options = mqtt5_connect_options(
                &"stage4-tls");
            var result = mqtt5_connect_tls(
                &"127.0.0.1", %d, &"127.0.0.1", &ca,
                &options);
            println("connect " + to_string(result.ok)
                + " " + result.error);
            if result.ok {
                println("subscribe " + to_string(
                    mqtt5_tls_subscribe(
                        &mut result.conn,
                        &"sensors/#", 1)));
                println("publish " + to_string(
                    mqtt5_tls_publish(&mut result.conn,
                        &"sensors/hum", &"41", 1, false)));
                let message = mqtt5_tls_recv_message(
                    &mut result.conn);
                println("recv " + to_string(message.ok)
                    + " " + message.message.topic + " "
                    + message.message.payload);
                println("ping " + to_string(
                    mqtt5_tls_ping(&mut result.conn)));
                mqtt5_tls_disconnect(&mut result.conn);
            }
            // Wrong CA must fail: verification is mandatory.
            var bad = mqtt5_connect_tls(
                &"127.0.0.1", %d, &"127.0.0.1",
                &"-----BEGIN CERTIFICATE-----\\ninvalid\\n-----END CERTIFICATE-----\\n",
                &options);
            println("wrong-ca " + to_string(bad.ok));
        },
        Err(message) => {
            println("ca-read-failed " + message);
        },
    };
    return 0;
}
""" % (ca_cert, port, port)
        exe = build(source, tmp, "mqtt_tls")
        out = run(exe, timeout=90).stdout
        time.sleep(0.3)
        check("connect true" in out,
              "mqtt TLS connect to Python ssl peer", out)
        check("subscribe 1" in out,
              "mqtt TLS subscribe granted", out)
        check("publish true" in out
              and ("sensors/hum", "41", 1) in peer.published,
              "mqtt TLS QoS1 publish reached peer",
              out + str(peer.published))
        check("recv true sensors/temp 22.0" in out,
              "mqtt TLS inbound publish received", out)
        check("ping true" in out, "mqtt TLS ping", out)
        check("wrong-ca false" in out,
              "mqtt TLS wrong CA refused (no skip-verify)", out)
    finally:
        peer.stop()


class RawMqttClient:
    def __init__(self, port, client_id, username="",
                 password="", session_expiry=None,
                 clean_start=True):
        self.sock = socket.create_connection(
            ("127.0.0.1", port), timeout=10)
        flags = 0
        if clean_start:
            flags |= 0x02
        if username:
            flags |= 0x80
        if password:
            flags |= 0x40
        props = b""
        if session_expiry is not None:
            props = bytes([17]) + struct.pack(
                ">I", session_expiry)
        body = (mqtt_utf8("MQTT") + bytes([5, flags])
                + struct.pack(">H", 60)
                + bytes([len(props)]) + props
                + mqtt_utf8(client_id))
        if username:
            body += mqtt_utf8(username)
        if password:
            body += mqtt_utf8(password)
        self.sock.sendall(mqtt_packet(1, 0, body))
        packet = mqtt_read_packet(self.sock)
        self.connack = packet

    def publish(self, topic, payload, qos=1, retain=False):
        body = mqtt_utf8(topic)
        if qos:
            body += struct.pack(">H", 42)
        body += b"\x00" + payload.encode()
        self.sock.sendall(mqtt_packet(
            3, (qos << 1) | (1 if retain else 0), body))
        if qos:
            return mqtt_read_packet(self.sock)
        return None

    def subscribe(self, topic_filter, qos=1):
        body = (struct.pack(">H", 43) + b"\x00"
                + mqtt_utf8(topic_filter) + bytes([qos]))
        self.sock.sendall(mqtt_packet(8, 2, body))
        return mqtt_read_packet(self.sock)

    def recv(self, timeout=5):
        self.sock.settimeout(timeout)
        return mqtt_read_packet(self.sock)

    def close(self, graceful=True):
        try:
            if graceful:
                self.sock.sendall(mqtt_packet(14, 0, b"\x00\x00"))
            self.sock.close()
        except OSError:
            pass


def ack_reason(packet):
    # PUBACK/PUBREC body: packet id, reason, props len.
    if packet is None or len(packet[2]) < 3:
        return None
    return packet[2][2]


def suback_reason(packet):
    if packet is None or len(packet[2]) < 4:
        return None
    return packet[2][3]


def check_broker(tmp):
    port = free_port()
    persist = tmp / "broker-state.bin"
    source = imp(tmp, "mqtt_broker.yev") + """
fn main() -> Int {
    var config = mqtt_broker_config();
    config.username = "alice";
    config.password = "secret";
    config.acl_rules.push("alice|sensors/#|both|allow");
    config.acl_rules.push("alice|$SYS/#|subscribe|allow");
    config.persistence_path = "%s";
    config.sys_interval_ms = 300;
    return mqtt_broker_serve(%d, &config);
}
""" % (persist, port)
    exe = build(source, tmp, "broker_stage4")

    def start_broker():
        proc = subprocess.Popen(
            [str(exe)], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        line = proc.stdout.readline()
        check("READY" in line, "broker ready", line)
        return proc

    proc = start_broker()
    try:
        alice = RawMqttClient(
            port, "alice-1", "alice", "secret",
            session_expiry=3600, clean_start=False)
        check(alice.connack[2][1] == 0,
              "broker alice CONNECT accepted")
        denied_pub = alice.publish("admin/cmd", "x", qos=1)
        check(ack_reason(denied_pub) == 135,
              "broker ACL denies publish (PUBACK 135)",
              str(denied_pub))
        allowed = alice.publish(
            "sensors/temp", "21.5", qos=1, retain=True)
        check(ack_reason(allowed) in (0, 16),
              "broker ACL allows sensors publish",
              str(allowed))
        denied_sub = alice.subscribe("admin/#")
        check(suback_reason(denied_sub) == 135,
              "broker ACL denies subscribe (SUBACK 135)",
              str(denied_sub))
        sys_sub = alice.subscribe("$SYS/#", qos=0)
        check(suback_reason(sys_sub) == 0,
              "broker $SYS subscribe allowed", str(sys_sub))
        # Retained sensors/temp may arrive first; read until
        # a $SYS topic shows up.
        saw_sys = False
        alice.sock.settimeout(5)
        for _ in range(20):
            packet = alice.recv()
            if packet is None:
                break
            if packet[0] == 3:
                tlen = struct.unpack(
                    ">H", packet[2][:2])[0]
                topic = packet[2][2:2 + tlen].decode()
                if topic.startswith("$SYS/"):
                    saw_sys = True
                    break
        check(saw_sys, "broker publishes $SYS topics")
        alice.close(graceful=False)
        time.sleep(0.5)
    finally:
        proc.kill()
        proc.wait(timeout=10)
    check(persist.exists() and persist.stat().st_size > 5,
          "broker persistence file written")

    # Restart: retained message and session survive.
    proc = start_broker()
    try:
        alice = RawMqttClient(
            port, "alice-1", "alice", "secret",
            session_expiry=3600, clean_start=False)
        check(alice.connack[2][0] & 1 == 1,
              "broker session present after restart",
              str(alice.connack))
        sub = alice.subscribe("sensors/#", qos=1)
        check(suback_reason(sub) == 1,
              "broker resubscribe after restart", str(sub))
        try:
            packet = alice.recv()
        except (socket.timeout, TimeoutError, OSError):
            packet = None
        retained_ok = False
        if packet and packet[0] == 3:
            tlen = struct.unpack(">H", packet[2][:2])[0]
            topic = packet[2][2:2 + tlen].decode()
            retained_ok = topic == "sensors/temp" \
                and packet[2].endswith(b"21.5")
        check(retained_ok,
              "broker retained message survives restart",
              str(packet))
        alice.close()
    finally:
        proc.kill()
        proc.wait(timeout=10)


# ---------------------------------------------------------------- sqlite

def check_sqlite(tmp):
    # Direction 1: Python creates STRICT/generated/default/
    # trigger schema; YEV writes; Python verifies.
    db_path = tmp / "stage4_py.db"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE g(a INT, b INT GENERATED ALWAYS AS
            (a + 1) STORED, c TEXT DEFAULT (upper('x')),
            ts TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE s(a INTEGER, b TEXT, c REAL, d BLOB)
            STRICT;
        CREATE TABLE src(id INTEGER PRIMARY KEY, v TEXT);
        INSERT INTO src VALUES(1, 'one'), (2, 'two');
        CREATE TABLE dst(id INTEGER PRIMARY KEY,
            v TEXT UNIQUE, n INT DEFAULT 0);
        INSERT INTO dst VALUES(1, 'one', 5);
        CREATE TABLE log(x TEXT);
        CREATE TRIGGER trg AFTER INSERT ON log BEGIN
            INSERT OR REPLACE INTO dst(id, v)
                VALUES(1, 'replaced');
            INSERT INTO dst(id, v)
                SELECT id + 10, v || '!' FROM src
                WHERE id = 2;
            INSERT INTO dst(id, v, n)
                VALUES(1, 'upserted', 9)
                ON CONFLICT(id) DO UPDATE
                SET v = excluded.v, n = dst.n + excluded.n;
            INSERT OR IGNORE INTO dst(id, v)
                VALUES(1, 'ignored');
            INSERT INTO dst(id, v) VALUES(2, 'two')
                ON CONFLICT DO NOTHING;
        END;
        CREATE TABLE virt(a INT, b INT GENERATED ALWAYS AS
            (a + 1) VIRTUAL);
    """)
    conn.commit()
    conn.close()

    source = imp(tmp, "sqlite_write.yev") + """
fn main() -> Int {
    var db = sqlitew_open(&"%s");
    println("open " + to_string(db.ok) + " " + db.error);
    var names: List<String> = ["a"];
    var vals: List<SqliteValue> = [sqlitew_int(41)];
    let r1 = sqlitew_insert_cols(&mut db, &"g", names, vals);
    println("gen-insert " + to_string(r1.ok) + " " + r1.error);
    var row: List<SqliteValue> = [
        sqlitew_int(1), sqlitew_text(&"t"),
        sqlitew_int(2), sqlitew_blob(&"b")];
    let r2 = sqlitew_insert(&mut db, &"s", row);
    println("strict-ok " + to_string(r2.ok) + " " + r2.error);
    var bad: List<SqliteValue> = [
        sqlitew_real(1.5), sqlitew_text(&"t"),
        sqlitew_real(2.0), sqlitew_blob(&"b")];
    let r3 = sqlitew_insert(&mut db, &"s", bad);
    println("strict-bad " + to_string(r3.ok) + " " + r3.error);
    var bad2: List<SqliteValue> = [
        sqlitew_int(1), sqlitew_text(&"t"),
        sqlitew_real(2.0), sqlitew_text(&"notblob")];
    let r4 = sqlitew_insert(&mut db, &"s", bad2);
    println("strict-blob " + to_string(r4.ok) + " " + r4.error);
    var log_names: List<String> = ["x"];
    var log_vals: List<SqliteValue> = [sqlitew_text(&"go")];
    let r5 = sqlitew_insert_cols(
        &mut db, &"log", log_names, log_vals);
    println("trigger " + to_string(r5.ok) + " " + r5.error);
    var virt_names: List<String> = ["a"];
    var virt_vals: List<SqliteValue> = [sqlitew_int(1)];
    let r6 = sqlitew_insert_cols(
        &mut db, &"virt", virt_names, virt_vals);
    println("virtual " + to_string(r6.ok) + " " + r6.error);
    var gen_names: List<String> = ["a", "b"];
    var gen_vals: List<SqliteValue> = [
        sqlitew_int(1), sqlitew_int(2)];
    let r7 = sqlitew_insert_cols(
        &mut db, &"g", gen_names, gen_vals);
    println("gen-explicit " + to_string(r7.ok) + " "
        + r7.error);
    println("close " + to_string(sqlitew_close(&mut db)));
    return 0;
}
""" % db_path
    exe = build(source, tmp, "sqlite_stage4")
    out = run(exe).stdout
    check("gen-insert true" in out,
          "sqlite YEV inserts into generated/default table",
          out)
    check("strict-ok true" in out,
          "sqlite YEV inserts into STRICT table", out)
    check("strict-bad false cannot store REAL value in "
          "INTEGER column s.a" in out,
          "sqlite STRICT rejects REAL in INTEGER", out)
    check("strict-blob false cannot store TEXT value in "
          "BLOB column s.d" in out,
          "sqlite STRICT rejects TEXT in BLOB", out)
    check("trigger true" in out,
          "sqlite trigger conflict/SELECT/upsert body runs",
          out)
    # Stage 6 superseded the stage-4 VIRTUAL refusal: VIRTUAL
    # generated columns are now computed (not stored).
    check("virtual true" in out,
          "sqlite VIRTUAL generated insert (stage 6)", out)
    check('gen-explicit false cannot INSERT into generated '
          'column "b"' in out,
          "sqlite explicit generated insert refused", out)

    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT a, b, c, ts FROM g").fetchall()
    check(len(rows) == 1 and rows[0][:3] == (41, 42, "X"),
          "sqlite generated + default expr values (Python)",
          str(rows))
    check(len(rows) == 1 and re.fullmatch(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}",
        rows[0][3] or "") is not None,
        "sqlite CURRENT_TIMESTAMP default format",
        str(rows))
    virt = conn.execute("SELECT a, b FROM virt").fetchall()
    check(virt == [(1, 2)],
          "sqlite VIRTUAL generated value (Python)",
          str(virt))
    strict = conn.execute(
        "SELECT a, typeof(a), c, typeof(c) FROM s").fetchall()
    check(strict == [(1, "integer", 2.0, "real")],
          "sqlite STRICT int->real conversion (Python)",
          str(strict))
    dst = conn.execute(
        "SELECT * FROM dst ORDER BY id").fetchall()
    check(dst == [(1, "upserted", 9), (2, "two", 0),
                  (12, "two!", 0)],
          "sqlite trigger REPLACE/SELECT/upsert/IGNORE "
          "final state (Python)", str(dst))
    check(conn.execute(
        "PRAGMA integrity_check").fetchone()[0] == "ok",
        "sqlite integrity_check after YEV writes")
    # Python updates a; generated b must follow (stored).
    conn.execute("UPDATE g SET a = 100")
    conn.commit()
    check(conn.execute("SELECT b FROM g").fetchone()[0] == 101,
          "sqlite Python update recomputes generated")
    conn.close()

    # Direction 2: YEV creates generated/default table;
    # Python inserts and reads.
    db2 = tmp / "stage4_yev.db"
    source = imp(tmp, "sqlite_write.yev") + """
fn main() -> Int {
    var db = sqlitew_open(&"%s");
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"a", &"INT"));
    cols.push(sqlitew_column_generated(
        &sqlitew_column(&"b", &"INT"), &"a * 2"));
    var stamp = sqlitew_column(&"created", &"TEXT");
    stamp.default_expr = "CURRENT_TIMESTAMP";
    cols.push(stamp);
    var no_pk: List<String> = [];
    println("create " + to_string(
        sqlitew_create_table(&mut db, &"t", cols, no_pk))
        + " " + db.error);
    var names: List<String> = ["a"];
    var vals: List<SqliteValue> = [sqlitew_int(21)];
    let r = sqlitew_insert_cols(&mut db, &"t", names, vals);
    println("insert " + to_string(r.ok) + " " + r.error);
    println("close " + to_string(sqlitew_close(&mut db)));
    return 0;
}
""" % db2
    exe = build(source, tmp, "sqlite_stage4_yev")
    out = run(exe).stdout
    check("create true" in out and "insert true" in out,
          "sqlite YEV creates generated/default table", out)
    conn = sqlite3.connect(db2)
    conn.execute("INSERT INTO t(a) VALUES(50)")
    conn.commit()
    rows = conn.execute(
        "SELECT a, b FROM t ORDER BY a").fetchall()
    check(rows == [(21, 42), (50, 100)],
          "sqlite Python inserts into YEV generated table",
          str(rows))
    check(conn.execute(
        "PRAGMA integrity_check").fetchone()[0] == "ok",
        "sqlite integrity_check YEV-created db")
    conn.close()


# ---------------------------------------------------------------- inheritance

def check_inheritance(tmp):
    source = """
class Animal {
    protected name: String,
    pub init(name: String) {
        return Animal { name: name };
    }
    pub fn speak(self: &Self) -> String { return "..."; }
    pub fn label(self: &Self) -> String {
        return self.name.slice(0, self.name.len());
    }
}
class Dog extends Animal {
    pub good: Bool = true,
    pub init(name: String) {
        super(name);
        return Dog {};
    }
    override fn speak(self: &Self) -> String {
        return "woof";
    }
}
class Puppy extends Dog {
    pub init(name: String) {
        super(name);
        return Puppy {};
    }
    override fn speak(self: &Self) -> String {
        return "yip";
    }
}
fn main() -> Int {
    let a: Animal = Puppy::new("rex");
    println(a.speak() + " " + a.label());
    println(class_name(&a));
    println(class_parent_name(&a));
    println(class_ancestors(&a));
    let d = Dog::new("fido");
    println(class_ancestors(&d));
    println("[" + class_parent_name(&a) + "]");
    let root = Animal::new("root");
    println("[" + class_parent_name(&root) + "] "
        + class_ancestors(&root));
    return 0;
}
"""
    exe = build(source, tmp, "inheritance_stage4")
    out = run(exe).stdout.strip().split("\n")
    check(out == ["yip rex", "Puppy", "Dog",
                  "Puppy,Dog,Animal", "Dog,Animal",
                  "[Dog]", "[] Animal"],
          "inheritance init chain + reflection", str(out))

    rejections = [
        ("init with self", """
class A {
    pub x: Int = 0,
    pub init(self: &Self) { return A {}; }
}
fn main() -> Int { return 0; }
""", "E002"),
        ("init wrong return", """
class A {
    pub x: Int = 0,
    pub init() -> Int { return 1; }
}
fn main() -> Int { return 0; }
""", "E002"),
        ("reflection on Int", """
fn main() -> Int {
    let x = 1;
    println(class_parent_name(&x));
    return 0;
}
""", "E102"),
        ("ancestors on String", """
fn main() -> Int {
    let s = "hi";
    println(class_ancestors(&s));
    return 0;
}
""", "E102"),
    ]
    for label, src, code in rejections:
        path = tmp / "reject.yev"
        path.write_text(src)
        result = subprocess.run(
            [str(YEVC), "check", str(path)],
            capture_output=True, text=True, timeout=120)
        check(result.returncode != 0
              and code in result.stderr,
              f"inheritance rejection: {label}",
              result.stderr[:200])

    generic = build("""
class Box<T> {
    pub value: T,
    pub init(value: T) { return Box { value: value }; }
}
fn main() -> Int {
    let b = Box::new(41);
    println(b.value + 1);
    return 0;
}
""", tmp, "inheritance_generic_init")
    check(run(generic).stdout.strip() == "42",
          "inheritance generic class init")

    # Formatter: init is preserved as written
    # (closure batch 12), idempotently.
    path = tmp / "fmt_init.yev"
    path.write_text(source)
    first = subprocess.run(
        [str(YEVC), "fmt", str(path)],
        capture_output=True, text=True, timeout=120)
    path.write_text(first.stdout)
    second = subprocess.run(
        [str(YEVC), "fmt", str(path)],
        capture_output=True, text=True, timeout=120)
    check(first.returncode == 0
          and "pub init(name: String)" in first.stdout
          and "fn new" not in first.stdout
          and first.stdout == second.stdout,
          "inheritance init formatter idempotent",
          first.stderr[:200])


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}")
        return 1
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        check_geo(tmp)
        check_game(tmp)
        check_server(tmp)
        check_mqtt_session(tmp)
        check_mqtt_tls(tmp)
        check_broker(tmp)
        check_sqlite(tmp)
        check_inheritance(tmp)
        # Outside-developer trial example.
        exe = build(
            (ROOT / "examples" / "stage4_closure.yev")
            .read_text()
            .replace('"../std/',
                     '"' + os.path.relpath(
                         ROOT / "std", tmp) + "/"),
            tmp, "stage4_example")
        db_path = tmp / "example.db"
        result = run(exe, [str(db_path)])
        check(result.returncode == 0
              and "sqlite insert true" in result.stdout
              and "woof rex Dog,Animal" in result.stdout,
              "outside trial examples/stage4_closure.yev",
              result.stdout + result.stderr)
        conn = sqlite3.connect(db_path)
        rows = conn.execute("SELECT a, b FROM t").fetchall()
        check(rows == [(21, 42)],
              "outside trial db verified by Python", str(rows))
        conn.close()
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
