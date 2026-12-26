#!/usr/bin/env python3
"""Closure batch 20 track B checks (stages 4-7 remainders).

- Geo (stage 4): complete GeoJSON (RFC 7946) and WKT
  (ISO 19125) geometry types -- MultiPoint,
  MultiLineString, MultiPolygon, GeometryCollection,
  Feature, FeatureCollection, WKT EMPTY forms -- plus
  contains (holes, boundary, antimeridian), spherical
  area (exterior minus holes) and perimeter over sets.
  Python json / a from-formula spherical area are the
  independent references.
- Game (stage 4): STUN Binding client (RFC 5389) --
  request encoding, XOR-MAPPED-ADDRESS IPv4/IPv6,
  MAPPED fallback, ERROR-CODE, FINGERPRINT verification,
  transaction-id matching, unknown-attribute refusal,
  and a live retransmitting query against a from-spec
  Python STUN server on loopback (first request dropped
  to prove retransmission with the same transaction id).
- Graphics3d (stage 7): shared-depth scene/graph
  rendering -- cross-mesh occlusion independent of
  insertion order, transparent material pass (blend,
  depth test without write, back-to-front), material
  opacity/roughness consumed, legacy entry points
  unchanged.
- Plugin (stage 7): sandbox audit refuses assert* and
  async/actor/await (host panic / quota escape), still
  allows granted-permission code.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
Sequential by design; scratch under target/.
"""
import binascii
import ipaddress
import json
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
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
        capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=180):
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout)


def imp(tmp, *units):
    out = ""
    for unit in units:
        rel = os.path.relpath(ROOT / "std" / unit, tmp)
        out += f'import "{rel}";\n'
    return out


def kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


# ------------------------------------------------------------ geo

def ring_area_km2(ring):
    # Spherical excess area, independent implementation.
    total = 0.0
    radius = 6371.0088
    for i in range(len(ring)):
        lon1, lat1 = ring[i]
        lon2, lat2 = ring[(i + 1) % len(ring)]
        dlon = math.radians((lon2 - lon1 + 540) % 360 - 180)
        total += dlon * (2 + math.sin(math.radians(lat1))
                         + math.sin(math.radians(lat2)))
    return abs(total) * radius * radius / 2


GEO_SRC = r'''
fn show(label: &String, s: &GeoGeometrySet) -> Unit {
    println(label + "_ok=" + to_string(s.ok));
    println(label + "_kind=" + s.kind);
    println(label + "_parts=" + to_string(s.geometries.len()));
    println(label + "_sets=" + to_string(s.sets.len()));
    println(label + "_error=" + s.error);
    println(label + "_geojson=" + geo_geojson_geometry_set(s));
    println(label + "_wkt=" + geo_wkt_geometry_set(s));
}
fn main() -> Int {
    let mp = geo_geojson_parse_any(&"{\"type\":\"MultiPolygon\",\"coordinates\":[[[[0,0],[10,0],[10,10],[0,10],[0,0]],[[2,2],[4,2],[4,4],[2,4],[2,2]]],[[[20,20],[30,20],[30,30],[20,30],[20,20]]]]}");
    show(&"mp", &mp);
    println("mp_area=" + to_string(geo_geometry_set_area_km2(&mp)));
    println("mp_perim=" + to_string(geo_geometry_set_perimeter_km(&mp)));
    let body = geo_point(1.0, 1.0);
    let hole = geo_point(3.0, 3.0);
    let hole_edge = geo_point(2.0, 3.0);
    let second = geo_point(25.0, 25.0);
    let outside = geo_point(15.0, 15.0);
    println("contains_body=" + to_string(geo_geometry_set_contains_point(&mp, &body)));
    println("contains_hole=" + to_string(geo_geometry_set_contains_point(&mp, &hole)));
    println("contains_hole_edge=" + to_string(geo_geometry_set_contains_point(&mp, &hole_edge)));
    println("contains_second=" + to_string(geo_geometry_set_contains_point(&mp, &second)));
    println("contains_outside=" + to_string(geo_geometry_set_contains_point(&mp, &outside)));
    // Antimeridian polygon: lon 170..-170.
    let anti = geo_wkt_parse_any(&"POLYGON((170 -10, -170 -10, -170 10, 170 10, 170 -10))");
    let anti_in = geo_point(0.0, 180.0);
    let anti_out = geo_point(0.0, 0.0);
    println("anti_in=" + to_string(geo_geometry_set_contains_point(&anti, &anti_in)));
    println("anti_out=" + to_string(geo_geometry_set_contains_point(&anti, &anti_out)));
    let mpt = geo_geojson_parse_any(&"{\"type\":\"MultiPoint\",\"coordinates\":[[1,2],[3,4]]}");
    show(&"mpt", &mpt);
    let mls = geo_wkt_parse_any(&"MULTILINESTRING((0 0, 1 1),(2 2, 3 3, 4 4))");
    show(&"mls", &mls);
    let mpt_wkt = geo_wkt_parse_any(&"MULTIPOINT(1 2, 3 4)");
    show(&"mptw", &mpt_wkt);
    let gc = geo_wkt_parse_any(&"GEOMETRYCOLLECTION(POINT(1 2), GEOMETRYCOLLECTION(LINESTRING(0 0, 1 1)), MULTIPOINT EMPTY)");
    show(&"gc", &gc);
    let fc = geo_geojson_parse_any(&"{\"type\":\"FeatureCollection\",\"features\":[{\"type\":\"Feature\",\"geometry\":{\"type\":\"MultiPoint\",\"coordinates\":[[1,2]]},\"properties\":{\"type\":\"Polygon\",\"coordinates\":[[9,9]]}},{\"type\":\"Feature\",\"geometry\":null,\"properties\":{}}]}");
    show(&"fc", &fc);
    let empty_mp = geo_geojson_parse_any(&"{\"type\":\"MultiPolygon\",\"coordinates\":[]}");
    show(&"emptymp", &empty_mp);
    let empty_wkt = geo_wkt_parse_any(&"MULTIPOLYGON EMPTY");
    show(&"emptywkt", &empty_wkt);
    // Errors, refused by name.
    let alt = geo_geojson_parse_any(&"{\"type\":\"MultiPoint\",\"coordinates\":[[1,2,3]]}");
    println("alt_ok=" + to_string(alt.ok));
    println("alt_error=" + alt.error);
    let unknown = geo_geojson_parse_any(&"{\"type\":\"Circle\",\"coordinates\":[[0,0]]}");
    println("unknown_ok=" + to_string(unknown.ok));
    let bad_fc = geo_geojson_parse_any(&"{\"type\":\"FeatureCollection\",\"features\":[{\"type\":\"Point\",\"coordinates\":[1,2]}]}");
    println("badfc_ok=" + to_string(bad_fc.ok));
    println("badfc_error=" + bad_fc.error);
    let short_ring = geo_wkt_parse_any(&"MULTIPOLYGON(((0 0, 1 0, 1 1)))");
    println("shortring_ok=" + to_string(short_ring.ok));
    let oor = geo_geojson_parse_any(&"{\"type\":\"MultiPoint\",\"coordinates\":[[200,2]]}");
    println("oor_ok=" + to_string(oor.ok));
    let gc_feature = geo_geojson_parse_any(&"{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"Feature\",\"geometry\":null,\"properties\":{}}]}");
    println("gcfeature_ok=" + to_string(gc_feature.ok));
    // Original parser still refuses Multi* by name.
    let orig = geo_geojson_parse(&"{\"type\":\"MultiPoint\",\"coordinates\":[[1,2]]}");
    println("orig_ok=" + to_string(orig.ok));
    return 0;
}
'''


def geo_checks(tmp):
    exe = build(imp(tmp, "geo.yev") + GEO_SRC, tmp, "geo20")
    result = run(exe)
    check(result.returncode == 0, "geo program runs",
          result.stderr)
    out = kv(result.stdout)
    check(out.get("mp_ok") == "true"
          and out.get("mp_kind") == "MultiPolygon"
          and out.get("mp_parts") == "2",
          "geo MultiPolygon parses with 2 parts", str(out))
    parsed = json.loads(out["mp_geojson"])
    check(parsed["type"] == "MultiPolygon"
          and parsed["coordinates"][0][1][0] == [2.0, 2.0]
          and parsed["coordinates"][1][0][2] == [30.0, 30.0],
          "geo MultiPolygon GeoJSON round-trips (python json)")
    check(out["mp_wkt"].startswith("MULTIPOLYGON(((")
          and "(2.000000 2.000000" in out["mp_wkt"],
          "geo MultiPolygon WKT serializes with hole")
    outer = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    hole = [(2, 2), (4, 2), (4, 4), (2, 4), (2, 2)]
    second = [(20, 20), (30, 20), (30, 30), (20, 30),
              (20, 20)]
    want_area = (ring_area_km2(outer) - ring_area_km2(hole)
                 + ring_area_km2(second))
    got_area = float(out["mp_area"])
    check(abs(got_area - want_area) / want_area < 1e-9,
          "geo area = exterior - hole + second",
          f"{got_area} vs {want_area}")
    check(float(out["mp_perim"]) > 0,
          "geo perimeter positive")
    check(out["contains_body"] == "true"
          and out["contains_hole"] == "false"
          and out["contains_hole_edge"] == "true"
          and out["contains_second"] == "true"
          and out["contains_outside"] == "false",
          "geo contains: body/hole/hole-edge/second/outside")
    check(out["anti_in"] == "true"
          and out["anti_out"] == "false",
          "geo contains across antimeridian")
    check(out["mpt_parts"] == "2"
          and json.loads(out["mpt_geojson"])["coordinates"]
          == [[1.0, 2.0], [3.0, 4.0]],
          "geo MultiPoint round-trips")
    check(out["mls_kind"] == "MultiLineString"
          and out["mls_parts"] == "2"
          and json.loads(out["mls_geojson"])["type"]
          == "MultiLineString",
          "geo WKT MULTILINESTRING parses + GeoJSON out")
    check(out["mptw_parts"] == "2",
          "geo WKT MULTIPOINT(1 2, 3 4) spelling parses")
    check(out["gc_sets"] == "3"
          and "GEOMETRYCOLLECTION(LINESTRING" in out["gc_wkt"]
          and "MULTIPOINT EMPTY" in out["gc_wkt"],
          "geo nested GEOMETRYCOLLECTION + EMPTY member")
    fc = json.loads(out["fc_geojson"])
    check(fc["type"] == "FeatureCollection"
          and fc["features"][0]["geometry"]["type"]
          == "MultiPoint"
          and fc["features"][1]["geometry"] is None,
          "geo FeatureCollection (properties type ignored, "
          "null geometry kept)")
    check(out["emptymp_ok"] == "true"
          and out["emptymp_parts"] == "0"
          and out["emptywkt_wkt"] == "MULTIPOLYGON EMPTY",
          "geo empty MultiPolygon / MULTIPOLYGON EMPTY")
    check(out["alt_ok"] == "false"
          and "altitude" in out["alt_error"],
          "geo altitude position refused by name")
    check(out["unknown_ok"] == "false",
          "geo unknown GeoJSON type refused")
    check(out["badfc_ok"] == "false"
          and "Feature" in out["badfc_error"],
          "geo FeatureCollection non-Feature refused")
    check(out["shortring_ok"] == "false",
          "geo short polygon ring refused")
    check(out["oor_ok"] == "false",
          "geo out-of-range coordinate refused")
    check(out["gcfeature_ok"] == "false",
          "geo GeometryCollection Feature member refused")
    check(out["orig_ok"] == "false",
          "geo original parser still refuses MultiPoint")


# ------------------------------------------------------------ STUN

TXID = bytes.fromhex("b7e7a701bc34d686fa87dfae")


def stun_attr(attr_type, value):
    pad = (4 - len(value) % 4) % 4
    return (struct.pack(">HH", attr_type, len(value))
            + value + b"\x00" * pad)


def stun_msg(msg_type, attrs, txid=TXID, fingerprint=True):
    body = b"".join(attrs)
    length = len(body) + (8 if fingerprint else 0)
    head = struct.pack(">HHI", msg_type, length,
                       0x2112A442) + txid
    if not fingerprint:
        return head + body
    crc = (binascii.crc32(head + body) ^ 0x5354554E) \
        & 0xFFFFFFFF
    return head + body + stun_attr(
        0x8028, struct.pack(">I", crc))


def xor_mapped_v4(ip, port):
    raw = socket.inet_aton(ip)
    xored = bytes(a ^ b for a, b in zip(
        raw, struct.pack(">I", 0x2112A442)))
    return stun_attr(0x0020, b"\x00\x01"
                     + struct.pack(">H", port ^ 0x2112)
                     + xored)


def xor_mapped_v6(ip, port):
    raw = ipaddress.IPv6Address(ip).packed
    mask = struct.pack(">I", 0x2112A442) + TXID
    xored = bytes(a ^ b for a, b in zip(raw, mask))
    return stun_attr(0x0020, b"\x00\x02"
                     + struct.pack(">H", port ^ 0x2112)
                     + xored)


STUN_SRC = r'''
fn hex_bytes(hex: &String) -> String {
    var out = "";
    var i = 0;
    while i + 1 < hex.len() {
        var hi = hex.byte_at(i);
        var lo = hex.byte_at(i + 1);
        if hi >= 97 { hi = hi - 87; }
        else if hi >= 65 { hi = hi - 55; }
        else { hi = hi - 48; }
        if lo >= 97 { lo = lo - 87; }
        else if lo >= 65 { lo = lo - 55; }
        else { lo = lo - 48; }
        out += byte_string(hi * 16 + lo);
        i = i + 2;
    }
    return out;
}
fn to_hex(data: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < data.len() {
        let b = data.byte_at(i);
        out += digits.slice(b / 16, b / 16 + 1);
        out += digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn show(label: &String, r: &GameStunResult) -> Unit {
    println(label + "_ok=" + to_string(r.ok));
    println(label + "_host=" + r.mapped_host);
    println(label + "_port=" + to_string(r.mapped_port));
    println(label + "_family=" + to_string(r.family));
    println(label + "_code=" + to_string(r.error_code));
    println(label + "_error=" + r.error);
    println(label + "_software=" + r.software);
}
fn main() -> Int {
    let txid = hex_bytes(&"__TXID__");
    println("request=" + to_hex(&game_stun_binding_request(&txid)));
    println("bad_txid_len=" + to_string(game_stun_binding_request(&"short").len()));
    show(&"v4", &game_stun_parse_response(&hex_bytes(&"__V4__"), &txid));
    show(&"v6", &game_stun_parse_response(&hex_bytes(&"__V6__"), &txid));
    show(&"mapped_only", &game_stun_parse_response(&hex_bytes(&"__MAPPED__"), &txid));
    show(&"err", &game_stun_parse_response(&hex_bytes(&"__ERR__"), &txid));
    show(&"badfp", &game_stun_parse_response(&hex_bytes(&"__BADFP__"), &txid));
    show(&"wrongtx", &game_stun_parse_response(&hex_bytes(&"__V4__"), &hex_bytes(&"000000000000000000000001")));
    show(&"unknown_req", &game_stun_parse_response(&hex_bytes(&"__UNKNOWN__"), &txid));
    show(&"unknown_opt", &game_stun_parse_response(&hex_bytes(&"__UNKNOWN_OPT__"), &txid));
    // Live query: arg(1) = server port. First request is
    // dropped by the server to prove retransmission.
    let port_text = arg(1);
    var port = 0;
    var i = 0;
    while i < port_text.len() {
        port = port * 10 + (port_text.byte_at(i) - 48);
        i = i + 1;
    }
    var transport = game_net_udp_bind(0);
    println("local_port=" + to_string(transport.local_port));
    let live = game_stun_query(&transport, &"127.0.0.1", port, &txid, 300, 5);
    show(&"live", &live);
    game_net_udp_close(&mut transport);
    return 0;
}
'''


def stun_checks(tmp):
    software = stun_attr(0x8022, b"test vector")
    v4 = stun_msg(0x0101, [software,
                           xor_mapped_v4("192.0.2.1", 32853)])
    v6 = stun_msg(0x0101, [software, xor_mapped_v6(
        "2001:db8:1234:5678:11:2233:4455:6677", 32853)])
    mapped_only = stun_msg(0x0101, [stun_attr(
        0x0001, b"\x00\x01" + struct.pack(">H", 1234)
        + socket.inet_aton("203.0.113.7"))])
    err = stun_msg(0x0111, [stun_attr(
        0x0009, b"\x00\x00\x04\x01Unauthorized")])
    badfp = bytearray(v4)
    badfp[-1] ^= 0xFF
    unknown = stun_msg(0x0101, [
        stun_attr(0x0019, b"abcd"),
        xor_mapped_v4("192.0.2.1", 32853)])
    unknown_opt = stun_msg(0x0101, [
        stun_attr(0x8029, b"abcd"),
        xor_mapped_v4("192.0.2.1", 32853)])
    source = (imp(tmp, "game.yev") + STUN_SRC
              .replace("__TXID__", TXID.hex())
              .replace("__V4__", v4.hex())
              .replace("__V6__", v6.hex())
              .replace("__MAPPED__", mapped_only.hex())
              .replace("__ERR__", err.hex())
              .replace("__BADFP__", bytes(badfp).hex())
              .replace("__UNKNOWN__", unknown.hex())
              .replace("__UNKNOWN_OPT__", unknown_opt.hex()))

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_port = server.getsockname()[1]
    seen = []

    def serve():
        server.settimeout(10)
        try:
            while len(seen) < 2:
                data, addr = server.recvfrom(2048)
                seen.append((data, addr))
                if len(seen) == 1:
                    continue  # drop: force retransmit
                reply = stun_msg(0x0101, [xor_mapped_v4(
                    addr[0], addr[1])], txid=data[8:20])
                # sendto() is EPERM in this environment;
                # a connected UDP socket sends fine.
                server.connect(addr)
                server.send(reply)
        except socket.timeout:
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    exe = build(source, tmp, "stun20")
    result = run(exe, [server_port], timeout=60)
    thread.join(timeout=5)
    server.close()
    check(result.returncode == 0, "stun program runs",
          result.stderr)
    out = kv(result.stdout)
    want_request = (struct.pack(">HHI", 1, 0, 0x2112A442)
                    + TXID).hex()
    check(out.get("request") == want_request,
          "stun binding request bytes exact")
    check(out["bad_txid_len"] == "0",
          "stun bad transaction id length refused")
    check(out["v4_ok"] == "true"
          and out["v4_host"] == "192.0.2.1"
          and out["v4_port"] == "32853"
          and out["v4_family"] == "1"
          and out["v4_software"] == "test vector",
          "stun XOR-MAPPED IPv4 + SOFTWARE + fingerprint")
    check(out["v6_ok"] == "true"
          and out["v6_host"]
          == "2001:db8:1234:5678:11:2233:4455:6677"
          and out["v6_port"] == "32853"
          and out["v6_family"] == "2",
          "stun XOR-MAPPED IPv6")
    check(out["mapped_only_host"] == "203.0.113.7"
          and out["mapped_only_port"] == "1234",
          "stun MAPPED-ADDRESS fallback")
    check(out["err_ok"] == "false"
          and out["err_code"] == "401"
          and "Unauthorized" in out["err_error"],
          "stun ERROR-CODE 401 parsed")
    check(out["badfp_ok"] == "false"
          and "FINGERPRINT" in out["badfp_error"],
          "stun bad fingerprint refused")
    check(out["wrongtx_ok"] == "false"
          and "transaction" in out["wrongtx_error"],
          "stun transaction id mismatch refused")
    check(out["unknown_req_ok"] == "false",
          "stun unknown comprehension-required refused")
    check(out["unknown_opt_ok"] == "true",
          "stun unknown comprehension-optional ignored")
    check(len(seen) == 2
          and seen[0][0] == seen[1][0],
          "stun retransmits identical request after drop",
          f"seen={len(seen)}")
    check(out["live_ok"] == "true"
          and out["live_host"] == "127.0.0.1"
          and out["live_port"] == out["local_port"],
          "stun live query mapped = socket address",
          str(out))


# ------------------------------------------------------------ graphics

GFX_SRC = r'''
fn quad(z: Float, half: Float, color: Int) -> G3Mesh {
    var m = g3_mesh_new();
    g3_mesh_add_vertex(&mut m, g3_vec(0.0 - half, 0.0 - half, z));
    g3_mesh_add_vertex(&mut m, g3_vec(half, 0.0 - half, z));
    g3_mesh_add_vertex(&mut m, g3_vec(half, half, z));
    g3_mesh_add_vertex(&mut m, g3_vec(0.0 - half, half, z));
    g3_mesh_add_triangle(&mut m, 0, 1, 2, color);
    g3_mesh_add_triangle(&mut m, 0, 2, 3, color);
    return m;
}
fn channels(label: &String, pixel: Int) -> Unit {
    println(label + "_r=" + to_string(pixel >> 16 & 255));
    println(label + "_g=" + to_string(pixel >> 8 & 255));
    println(label + "_b=" + to_string(pixel & 255));
}
fn main() -> Int {
    let camera = g3_camera_new(g3_vec(0.0, 0.0, 5.0), g3_vec(0.0, 0.0, 0.0));
    let light = g3_vec(0.0, 0.0, 1.0);
    var red = g3_material_new(16711680);
    red.roughness_mille = 1000;
    var green = g3_material_new(65280);
    green.roughness_mille = 1000;
    // Near red added BEFORE far green.
    var scene = g3_scene_new(camera, light, 0);
    g3_scene_add(&mut scene, quad(1.0, 0.5, 16711680), red);
    g3_scene_add(&mut scene, quad(0.0 - 1.0, 2.0, 65280), green);
    var canvas = gfx_canvas_new(41, 41, 0);
    println("depth_drawn=" + to_string(g3_scene_render_depth(&mut canvas, &scene)));
    channels(&"depth_centre", canvas.get_pixel(20, 20));
    channels(&"depth_side", canvas.get_pixel(10, 20));
    // Reverse insertion order: same centre.
    var scene_rev = g3_scene_new(camera, light, 0);
    g3_scene_add(&mut scene_rev, quad(0.0 - 1.0, 2.0, 65280), green);
    g3_scene_add(&mut scene_rev, quad(1.0, 0.5, 16711680), red);
    var canvas_rev = gfx_canvas_new(41, 41, 0);
    g3_scene_render_depth(&mut canvas_rev, &scene_rev);
    channels(&"depth_rev_centre", canvas_rev.get_pixel(20, 20));
    // Painter scene unchanged: draw order wins there.
    var canvas_painter = gfx_canvas_new(41, 41, 0);
    g3_scene_render(&mut canvas_painter, &scene, false);
    channels(&"painter_centre", canvas_painter.get_pixel(20, 20));
    // Transparent blue in front of opaque green, added first.
    var blue = g3_material_new(255);
    blue.opacity = 128;
    blue.roughness_mille = 1000;
    var scene_t = g3_scene_new(camera, light, 0);
    g3_scene_add(&mut scene_t, quad(1.0, 0.5, 255), blue);
    g3_scene_add(&mut scene_t, quad(0.0 - 1.0, 2.0, 65280), green);
    var canvas_t = gfx_canvas_new(41, 41, 0);
    g3_scene_render_depth(&mut canvas_t, &scene_t);
    channels(&"blend_centre", canvas_t.get_pixel(20, 20));
    channels(&"blend_side", canvas_t.get_pixel(10, 20));
    // Fully transparent material draws nothing.
    var invisible = g3_material_new(16711680);
    invisible.opacity = 0;
    var scene_i = g3_scene_new(camera, light, 0);
    g3_scene_add(&mut scene_i, quad(1.0, 0.5, 16711680), invisible);
    g3_scene_add(&mut scene_i, quad(0.0 - 1.0, 2.0, 65280), green);
    var canvas_i = gfx_canvas_new(41, 41, 0);
    g3_scene_render_depth(&mut canvas_i, &scene_i);
    channels(&"invisible_centre", canvas_i.get_pixel(20, 20));
    // Graph: near node added before far node.
    var graph = g3_graph_new();
    let near_node = g3_graph_add_node(&mut graph, &"near", 0 - 1, g3_vec(0.0, 0.0, 1.0), g3_vec_zero(), g3_vec(1.0, 1.0, 1.0));
    g3_graph_attach(&mut graph, near_node, quad(0.0, 0.5, 16711680), red);
    let far_node = g3_graph_add_node(&mut graph, &"far", 0 - 1, g3_vec(0.0, 0.0, 0.0 - 1.0), g3_vec_zero(), g3_vec(1.0, 1.0, 1.0));
    g3_graph_attach(&mut graph, far_node, quad(0.0, 2.0, 65280), green);
    var canvas_g = gfx_canvas_new(41, 41, 0);
    println("graph_drawn=" + to_string(g3_graph_render_depth(&mut canvas_g, &graph, &camera, &light, 0)));
    channels(&"graph_centre", canvas_g.get_pixel(20, 20));
    // Legacy single-mesh depth entry point unchanged.
    var canvas_l = gfx_canvas_new(41, 41, 0);
    println("legacy_drawn=" + to_string(g3_render_depth(&mut canvas_l, &quad(0.0, 1.0, 16711680), &camera, &light, true)));
    channels(&"legacy_centre", canvas_l.get_pixel(20, 20));
    // AA depth variant renders.
    var canvas_aa = gfx_canvas_new(41, 41, 0);
    g3_scene_render_depth_aa(&mut canvas_aa, &scene);
    channels(&"aa_centre", canvas_aa.get_pixel(20, 20));
    return 0;
}
'''


def gfx_checks(tmp):
    exe = build(imp(tmp, "graphics3d.yev") + GFX_SRC,
                tmp, "gfx20")
    result = run(exe)
    check(result.returncode == 0, "graphics program runs",
          result.stderr)
    out = kv(result.stdout)

    def chan(label):
        return tuple(int(out[f"{label}_{c}"])
                     for c in "rgb")

    check(out["depth_drawn"] == "4",
          "graphics depth scene draws 4 triangles")
    r, g, b = chan("depth_centre")
    check(r > 200 and g < 60,
          "graphics near red occludes far green "
          "(added first)", f"{r},{g},{b}")
    r, g, b = chan("depth_side")
    check(g > 200 and r < 60,
          "graphics far green visible beside near quad",
          f"{r},{g},{b}")
    check(chan("depth_rev_centre") == chan("depth_centre"),
          "graphics occlusion independent of insertion order")
    r, g, b = chan("painter_centre")
    check(g > r,
          "graphics painter scene unchanged (draw order)",
          f"{r},{g},{b}")
    r, g, b = chan("blend_centre")
    check(80 < g < 200 and b > 80,
          "graphics transparent blue blends over green",
          f"{r},{g},{b}")
    r, g, b = chan("blend_side")
    check(g > 200 and b < 60,
          "graphics opaque green unblended beside quad")
    r, g, b = chan("invisible_centre")
    check(g > 200 and r < 60,
          "graphics opacity 0 draws nothing")
    r, g, b = chan("graph_centre")
    check(out["graph_drawn"] == "4" and r > 200 and g < 60,
          "graphics graph shared depth occludes across nodes")
    check(out["legacy_drawn"] == "2"
          and chan("legacy_centre") == (255, 0, 0),
          "graphics legacy g3_render_depth unchanged")
    r, g, b = chan("aa_centre")
    check(r > 200 and g < 60,
          "graphics depth AA centre stays red")


# ------------------------------------------------------------ plugin

PLUGIN_SRC = r'''
fn audit(label: &String, source: &String) -> Unit {
    var granted: List<String> = ["log"];
    let report = plugin_sandbox_audit(source, &granted);
    println(label + "_ok=" + to_string(report.ok));
    println(label + "_violations=" + to_string(report.violations.len()));
}
fn main() -> Int {
    audit(&"async", &"async fn go() -> Int { return 0; }");
    audit(&"actor", &"actor Store { }");
    audit(&"await", &"fn go() -> Int { return await f(); }");
    audit(&"assert", &"fn go() -> Int { assert(1 == 1); return 0; }");
    audit(&"assert_eq", &"fn go() -> Int { assert_eq(1, 1); return 0; }");
    audit(&"plain", &"fn go() -> Int { println(\"hi\"); return 0; }");
    audit(&"mention", &"// async assert actor\nfn go() -> Int { return 0; }");
    audit(&"ungranted", &"fn go() -> String { return read_file(&\"x\"); }");
    return 0;
}
'''


def plugin_checks(tmp):
    exe = build(imp(tmp, "plugin.yev") + PLUGIN_SRC,
                tmp, "plugin20")
    result = run(exe)
    check(result.returncode == 0, "plugin program runs",
          result.stderr)
    out = kv(result.stdout)
    for label in ("async", "actor", "await", "assert",
                  "assert_eq", "ungranted"):
        check(out[f"{label}_ok"] == "false",
              f"plugin sandbox refuses {label}")
    check(out["plain_ok"] == "true",
          "plugin sandbox allows granted log code")
    check(out["mention_ok"] == "true",
          "plugin sandbox comment mention is not a use")


def example_check(tmp):
    exe = tmp / "closure20_b_example"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure20_b.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    ran = run(exe)
    check(ran.returncode == 0
          and "stun ok=true mapped=192.0.2.1:32853"
          in ran.stdout
          and "contains body=true hole=false" in ran.stdout,
          "example runs with expected output", ran.stdout)


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as name:
        tmp = Path(name)
        geo_checks(tmp)
        stun_checks(tmp)
        gfx_checks(tmp)
        plugin_checks(tmp)
        example_check(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
