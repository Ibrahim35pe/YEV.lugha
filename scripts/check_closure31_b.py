#!/usr/bin/env python3
"""Closure batch 31 track B checks: geo enumeration audit.

Closes the three closable-here gaps the enumeration
found in std/geo.yev (docs/closure31-b.md): GeoJSON
altitude for the full type set, WKT Z/M/ZM + EWKT SRID,
antimeridian bounding boxes. Verified against
independent Python oracles (json round-trip, brute-force
longitude arcs, known vectors); old parsers' refusals
asserted unchanged (additions only). Geo stays (3)
partial: external data/services + section 20.17 gates.
Blocked tracks untouched. Sequential; scratch under
target/check-tmp/closure31-b.
"""
import json
import math
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure31-b"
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


def build(source, name):
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    src = TMP / f"{name}.yev"
    src.write_text(source)
    exe = TMP / name
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900,
        env=env)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def imp(unit):
    rel = os.path.relpath(ROOT / "std" / unit, TMP)
    return f'import "{rel}";\n'


SRC = r'''
__IMPORT__
fn alts(r: &GeoGeometrySetAlt) -> String {
    var out = "";
    var i = 0;
    while i < r.altitudes_m.len() {
        if i > 0 { out += ","; }
        if geo_is_nan(r.altitudes_m[i]) {
            out += "nan";
        } else {
            out += geo_format_coord(r.altitudes_m[i]);
        }
        i = i + 1;
    }
    return out;
}
fn meas(r: &GeoGeometrySetAlt) -> String {
    var out = "";
    var i = 0;
    while i < r.measures.len() {
        if i > 0 { out += ","; }
        if geo_is_nan(r.measures[i]) {
            out += "nan";
        } else {
            out += geo_format_coord(r.measures[i]);
        }
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    // GeoJSON altitude, full type set.
    let mp = geo_geojson_parse_any_alt(
        &"{\"type\":\"MultiPoint\",\"coordinates\":[[31,30,10],[32,31]]}");
    println("mp_ok=" + to_string(mp.set.ok));
    println("mp_dim=" + mp.dimension);
    println("mp_alts=" + alts(&mp));
    println("mp_out=" + geo_geojson_geometry_set_alt(
        &mp.set, &mp.altitudes_m));
    let fc = geo_geojson_parse_any_alt(
        &"{\"type\":\"FeatureCollection\",\"features\":[{\"type\":\"Feature\",\"geometry\":{\"type\":\"Polygon\",\"coordinates\":[[[0,0,1],[10,0,2],[10,10,3],[0,10,4],[0,0,1]]] },\"properties\":{\"coordinates\":[9,9,9],\"name\":\"x\"},\"id\":7},{\"type\":\"Feature\",\"geometry\":null,\"properties\":null}]}");
    println("fc_ok=" + to_string(fc.set.ok));
    println("fc_alts=" + alts(&fc));
    println("fc_out=" + geo_geojson_geometry_set_alt(
        &fc.set, &fc.altitudes_m));
    let gc = geo_geojson_parse_any_alt(
        &"{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"Point\",\"coordinates\":[1,2,3]},{\"type\":\"MultiLineString\",\"coordinates\":[[[0,0,-5],[1,1,6.5]]]}]}");
    println("gc_ok=" + to_string(gc.set.ok));
    println("gc_alts=" + alts(&gc));
    println("gc_out=" + geo_geojson_geometry_set_alt(
        &gc.set, &gc.altitudes_m));
    let xy = geo_geojson_parse_any_alt(
        &"{\"type\":\"Point\",\"coordinates\":[31,30]}");
    println("xy_dim=" + xy.dimension);
    println("xy_alts=" + alts(&xy));
    let four = geo_geojson_parse_any_alt(
        &"{\"type\":\"Point\",\"coordinates\":[31,30,10,99]}");
    println("four_ok=" + to_string(four.set.ok));
    println("four_err=" + four.set.error);
    let one = geo_geojson_parse_any_alt(
        &"{\"type\":\"Point\",\"coordinates\":[31]}");
    println("one_ok=" + to_string(one.set.ok));
    // Old parser refusal unchanged (additions only).
    let old = geo_geojson_parse_any(
        &"{\"type\":\"MultiPoint\",\"coordinates\":[[31,30,10]]}");
    println("old_gj_ok=" + to_string(old.ok));

    // WKT Z / M / ZM / EWKT.
    let z = geo_wkt_parse_any_dim(
        &"SRID=4326;POINT Z (31 30 10.5)");
    println("z_ok=" + to_string(z.set.ok));
    println("z_dim=" + z.dimension);
    println("z_srid=" + to_string(z.srid));
    println("z_alts=" + alts(&z));
    println("z_out=" + geo_wkt_geometry_set_dim(
        &z.set, &z.altitudes_m, &z.measures,
        &z.dimension, z.srid));
    let m = geo_wkt_parse_any_dim(
        &"LINESTRING M (0 0 5, 1 1 6)");
    println("m_ok=" + to_string(m.set.ok));
    println("m_alts=" + alts(&m));
    println("m_meas=" + meas(&m));
    println("m_out=" + geo_wkt_geometry_set_dim(
        &m.set, &m.altitudes_m, &m.measures,
        &m.dimension, m.srid));
    let zm = geo_wkt_parse_any_dim(
        &"GEOMETRYCOLLECTION ZM (POINT ZM (1 2 3 4), MULTIPOLYGON ZM (((0 0 1 2, 10 0 1 2, 10 10 1 2, 0 0 1 2))))");
    println("zm_ok=" + to_string(zm.set.ok));
    println("zm_alts=" + alts(&zm));
    println("zm_meas=" + meas(&zm));
    println("zm_out=" + geo_wkt_geometry_set_dim(
        &zm.set, &zm.altitudes_m, &zm.measures,
        &zm.dimension, zm.srid));
    let attached = geo_wkt_parse_any_dim(
        &"pointz(31 30 7)");
    println("attached_ok=" + to_string(attached.set.ok));
    println("attached_alts=" + alts(&attached));
    let plain = geo_wkt_parse_any_dim(&"POINT(31 30)");
    println("plain_dim=" + plain.dimension);
    println("plain_out=" + geo_wkt_geometry_set_dim(
        &plain.set, &plain.altitudes_m, &plain.measures,
        &plain.dimension, plain.srid));
    let empty = geo_wkt_parse_any_dim(
        &"SRID=3857;POINT Z EMPTY");
    println("empty_ok=" + to_string(empty.set.ok));
    println("empty_out=" + geo_wkt_geometry_set_dim(
        &empty.set, &empty.altitudes_m, &empty.measures,
        &empty.dimension, empty.srid));
    let conflict = geo_wkt_parse_any_dim(
        &"GEOMETRYCOLLECTION Z (POINT M (1 2 3))");
    println("conflict_ok=" + to_string(conflict.set.ok));
    println("conflict_err=" + conflict.set.error);
    let short = geo_wkt_parse_any_dim(&"POINT Z (31 30)");
    println("short_ok=" + to_string(short.set.ok));
    let nomarker = geo_wkt_parse_any_dim(
        &"POINT (31 30 10)");
    println("nomarker_ok=" + to_string(nomarker.set.ok));
    let badsrid = geo_wkt_parse_any_dim(
        &"SRID=abc;POINT(31 30)");
    println("badsrid_ok=" + to_string(badsrid.set.ok));
    // Serializer must not invent a required ordinate.
    var nan_alts: List<Float> = [0.0 / 0.0];
    var nan_meas: List<Float> = [0.0 / 0.0];
    println("invent_out=[" + geo_wkt_geometry_set_dim(
        &plain.set, &nan_alts, &nan_meas, &"Z", 0) + "]");
    // Old WKT refusal unchanged.
    let oldw = geo_wkt_parse_any(&"POINT Z (31 30 10)");
    println("old_wkt_ok=" + to_string(oldw.ok));

    // Antimeridian bounding boxes.
    var pts: List<GeoPoint> = [
        geo_point(10.0, 170.0),
        geo_point(12.0, 0.0 - 170.0),
        geo_point(11.0, 175.0)];
    let box = geo_bbox_of_wrapped(&pts);
    println("box_min=" + geo_format_coord(box.min_lon));
    println("box_max=" + geo_format_coord(box.max_lon));
    println("box_width=" + geo_format_coord(
        geo_bbox_lon_width(&box)));
    println("box_contains_m175=" + to_string(
        geo_bbox_contains(&box, &geo_point(11.0, 0.0 - 175.0))));
    println("box_contains_0=" + to_string(
        geo_bbox_contains(&box, &geo_point(11.0, 0.0))));
    let crossing = GeoBBox {
        min_lat: 0.0, max_lat: 20.0,
        min_lon: 170.0, max_lon: 0.0 - 170.0 };
    let normal = GeoBBox {
        min_lat: 0.0, max_lat: 20.0,
        min_lon: 175.0, max_lon: 178.0 };
    let u = geo_bbox_union_wrapped(&crossing, &normal);
    println("union_min=" + geo_format_coord(u.min_lon));
    println("union_max=" + geo_format_coord(u.max_lon));
    println("union_contains_m175=" + to_string(
        geo_bbox_contains(&u, &geo_point(10.0, 0.0 - 175.0))));
    // Seeded random sets for the brute-force oracle:
    // printed as lon lists + resulting arc.
    var seed = 123456789;
    var trial = 0;
    while trial < 12 {
        var lons = "";
        var rpts: List<GeoPoint> = [];
        var k = 0;
        let count = 2 + trial;
        while k < count {
            seed = (seed * 1103515245 + 12345) % 2147483648;
            if seed < 0 { seed = 0 - seed; }
            let lon = toFloat(seed % 360000) / 1000.0
                - 180.0;
            if k > 0 { lons += ","; }
            lons += geo_format_coord(lon);
            rpts.push(geo_point(0.0, lon));
            k = k + 1;
        }
        let rbox = geo_bbox_of_wrapped(&rpts);
        println("rand" + to_string(trial) + "_lons=" + lons);
        println("rand" + to_string(trial) + "_min="
            + geo_format_coord(rbox.min_lon));
        println("rand" + to_string(trial) + "_max="
            + geo_format_coord(rbox.max_lon));
        trial = trial + 1;
    }
    // Known vectors (regression on the audited surface).
    println("geohash=" + geo_geohash_encode(
        &geo_point(57.64911, 10.40744), 11));
    println("haversine_km=" + geo_format_coord(
        geo_haversine_km(&geo_point(0.0, 0.0),
                         &geo_point(0.0, 1.0))));
    return 0;
}
'''


def kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def arc_width(min_lon, max_lon):
    if min_lon <= max_lon:
        return max_lon - min_lon
    return 360.0 - (min_lon - max_lon)


def brute_arc(lons):
    """Smallest covering longitude arc, brute force."""
    best = None
    for start in lons:
        width = max((lon - start) % 360.0 for lon in lons)
        if best is None or width < best[0]:
            best = (width, start)
    return best


def main():
    exe = build(SRC.replace("__IMPORT__", imp("geo.yev")),
                "geo31")
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run([str(exe)], capture_output=True,
                            text=True, timeout=240, env=env)
    check(result.returncode == 0, "geo program exits 0",
          result.stderr[:500])
    got = kv(result.stdout)

    # GeoJSON altitude vs json oracle.
    check(got.get("mp_ok") == "true", "MultiPoint alt parses")
    check(got.get("mp_dim") == "Z", "MultiPoint dim Z")
    check(got.get("mp_alts") == "10.000000,nan",
          "altitudes align, absent is NaN", got.get("mp_alts"))
    mp = json.loads(got["mp_out"])
    check(mp["coordinates"] == [[31.0, 30.0, 10.0],
                                [32.0, 31.0]],
          "MultiPoint alt round-trips via json", got["mp_out"])
    check(got.get("fc_ok") == "true",
          "FeatureCollection alt parses")
    check(got.get("fc_alts")
          == "1.000000,2.000000,3.000000,4.000000,1.000000",
          "polygon altitudes in document order",
          got.get("fc_alts"))
    fc = json.loads(got["fc_out"])
    feat = fc["features"][0]
    check(feat["properties"] == {"coordinates": [9, 9, 9],
                                 "name": "x"},
          "properties verbatim, not read as coordinates")
    check(feat["id"] == 7, "feature id preserved")
    check(feat["geometry"]["coordinates"][0][2]
          == [10.0, 10.0, 3.0],
          "polygon altitude round-trips")
    check(fc["features"][1]["geometry"] is None,
          "null geometry kept")
    check(got.get("gc_ok") == "true",
          "GeometryCollection alt parses")
    check(got.get("gc_alts") == "3.000000,-5.000000,6.500000",
          "collection altitudes flatten in order",
          got.get("gc_alts"))
    gc = json.loads(got["gc_out"])
    check(gc["geometries"][1]["coordinates"]
          == [[[0.0, 0.0, -5.0], [1.0, 1.0, 6.5]]],
          "MultiLineString altitude round-trips")
    check(got.get("xy_dim") == "XY"
          and got.get("xy_alts") == "nan",
          "2-element position is XY with NaN altitude")
    check(got.get("four_ok") == "false"
          and "more than 3" in got.get("four_err", ""),
          "4-element position refused by name")
    check(got.get("one_ok") == "false",
          "1-element position refused")
    check(got.get("old_gj_ok") == "false",
          "old parse_any still refuses altitude")

    # WKT dimension / EWKT vs hand-computed oracle.
    check(got.get("z_ok") == "true"
          and got.get("z_dim") == "Z"
          and got.get("z_srid") == "4326"
          and got.get("z_alts") == "10.500000",
          "EWKT POINT Z parses with SRID")
    check(got.get("z_out")
          == "SRID=4326;POINT Z(31.000000 30.000000 10.500000)",
          "EWKT round-trips", got.get("z_out"))
    check(got.get("m_ok") == "true"
          and got.get("m_alts") == "nan,nan"
          and got.get("m_meas") == "5.000000,6.000000",
          "M measures separate from altitudes")
    check(got.get("m_out") == "LINESTRING M(0.000000 "
          "0.000000 5.000000, 1.000000 1.000000 6.000000)",
          "LINESTRING M round-trips", got.get("m_out"))
    check(got.get("zm_ok") == "true"
          and got.get("zm_alts")
          == "3.000000,1.000000,1.000000,1.000000,1.000000"
          and got.get("zm_meas")
          == "4.000000,2.000000,2.000000,2.000000,2.000000",
          "ZM collection altitudes/measures align")
    check(got.get("zm_out", "").startswith(
        "GEOMETRYCOLLECTION ZM(POINT ZM(1.000000 2.000000 "
        "3.000000 4.000000), MULTIPOLYGON ZM("),
        "ZM collection round-trips", got.get("zm_out"))
    check(got.get("attached_ok") == "true"
          and got.get("attached_alts") == "7.000000",
          "attached POINTZ accepted")
    check(got.get("plain_dim") == "XY"
          and got.get("plain_out")
          == "POINT(31.000000 30.000000)",
          "plain WKT is XY")
    check(got.get("empty_ok") == "true"
          and got.get("empty_out")
          == "SRID=3857;POINT Z EMPTY",
          "EWKT EMPTY round-trips", got.get("empty_out"))
    check(got.get("conflict_ok") == "false"
          and "conflict" in got.get("conflict_err", ""),
          "conflicting markers refused by name")
    check(got.get("short_ok") == "false",
          "Z with 2 ordinates refused")
    check(got.get("nomarker_ok") == "false",
          "3 ordinates without marker refused")
    check(got.get("badsrid_ok") == "false",
          "malformed SRID refused")
    check(got.get("invent_out") == "[]",
          "serializer invents no required ordinate")
    check(got.get("old_wkt_ok") == "false",
          "old WKT parser still refuses POINT Z")

    # Antimeridian boxes vs brute-force oracle.
    check(got.get("box_min") == "170.000000"
          and got.get("box_max") == "-170.000000"
          and got.get("box_width") == "20.000000",
          "wrapped bbox is the 20-degree arc")
    check(got.get("box_contains_m175") == "true"
          and got.get("box_contains_0") == "false",
          "wrapped bbox containment")
    check(got.get("union_min") == "170.000000"
          and got.get("union_max") == "-170.000000"
          and got.get("union_contains_m175") == "true",
          "wrapped union keeps the wrapped part")
    for trial in range(12):
        lons = [float(v) for v in
                got[f"rand{trial}_lons"].split(",")]
        width, _ = brute_arc(lons)
        got_width = arc_width(float(got[f"rand{trial}_min"]),
                              float(got[f"rand{trial}_max"]))
        check(abs(got_width - width) < 1e-6,
              f"random arc {trial} is smallest "
              f"({got_width:.6f} vs brute {width:.6f})")

    # Known vectors.
    check(got.get("geohash") == "u4pruydqqvj",
          "geohash known vector", got.get("geohash"))
    expect_km = 6371.0088 * math.radians(1.0)
    check(abs(float(got["haversine_km"]) - expect_km) < 1e-4,
          "haversine equator degree vs oracle")

    # Enumeration document + surface assertions.
    doc = (ROOT / "docs" / "closure31-b.md").read_text()
    rows_a = len(re.findall(r"^\| A\d+ \|", doc, re.M))
    rows_b = len(re.findall(r"^\| B\d+ \|", doc, re.M))
    check(rows_a == 24 and rows_b == 23,
          f"enumeration is 24 document + 23 built rows "
          f"({rows_a}+{rows_b})")
    for needle in ["stays (3) partial",
                   "counter unchanged",
                   "118 std units",
                   "timezone boundary-polygon dataset",
                   "gazetteer dataset/service",
                   "20.17",
                   "closed-31"]:
        check(needle in doc, f"doc names: {needle}")
    geo = (ROOT / "std" / "geo.yev").read_text()
    for symbol in ["geo_geojson_parse_any_alt",
                   "geo_geojson_geometry_set_alt",
                   "geo_wkt_parse_any_dim",
                   "geo_wkt_geometry_set_dim",
                   "geo_bbox_of_wrapped",
                   "geo_bbox_union_wrapped",
                   "geo_karney_inverse",
                   "geo_timezone_decide_polygons",
                   "geo_reverse_geocode"]:
        check(f"fn {symbol}" in geo, f"geo has {symbol}")
    units = len(list((ROOT / "std").glob("*.yev")))
    check(units == 118, f"std units still 118 ({units})")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} passed")
    if FAILURES:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
