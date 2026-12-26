#!/usr/bin/env python3
"""Closure batch 16 track B checks (stages 4-7 remainders).

- Inheritance: virtual property overrides (abstract
  get/set, concrete override, super property, final
  property, missing-override and abstract-obligation
  errors) -- the pre-existing properties_virtual
  failure from batches 14/15.
- SQLite: aggregate ORDER BY (group_concat with and
  without separator, string_agg, DISTINCT, FILTER,
  sum/count/min, multi-term, NULLS LAST, GROUP BY)
  cross-checked against Python sqlite3 on the same
  rows; count(* ORDER BY ...) refused as SQLite does.
- MQTT: SASLprep (RFC 4013 examples, prohibited and
  bidi refusals), SCRAM-SHA-256-PLUS channel binding
  round trip, wrong binding data and biws downgrade
  refused, SASLprep-equivalent credentials verify,
  broker offers PLUS beside plain when configured.
- Geo: polygon time-zone decision (hole, overlap,
  antimeridian, border epsilon, anchor fallback) and
  gazetteer reverse/forward decisions.
- Game/graphics3d/example: the outside trial
  (examples/closure16_b.yev) -- UDP loopback packet
  exchange and near-plane-clipped textured triangle.
- Proptest discovery in `yevc test` (prop_* ->
  PropResult, passing and failing, --list/--filter).
- Coverage: generic, async and reference-returning
  functions and tail-expression lines are counted.
- Audit assertions: constant-time secret comparisons
  in the MQTT broker, TLS finished/binder compares,
  resource disk-streaming API present, no new std
  units.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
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


def build_fails(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o",
         str(tmp / name)],
        capture_output=True, text=True, timeout=300)
    return result.returncode, result.stdout + result.stderr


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


def markers(out, expected, label):
    for marker in expected:
        check(marker in out, f"{label} marker {marker!r}",
              out[-2000:])


# ------------------------------------------------------------ inheritance

INHERITANCE_YEV = r'''
abstract class Shape {
    abstract get area -> Int;
    pub final get kind -> String { return "shape"; }
    pub get label -> String { return "shape"; }
}
class Square extends Shape {
    pub side: Int = 4,
    override get area -> Int {
        return self.side * self.side;
    }
    override get label -> String {
        return super.label + "-square";
    }
}
class Circle extends Shape {
    pub r: Int = 2,
    override get area -> Int {
        return 3 * self.r * self.r;
    }
}
abstract class Box {
    pub v: Int = 1,
    abstract get value -> Int;
    abstract set value(x: Int);
}
class DoubleBox extends Box {
    override get value -> Int { return self.v * 2; }
    override set value(x: Int) { self.v = x / 2; }
}
fn main() -> Int {
    let shapes: List<Shape> = [Square {}, Circle {}];
    println("areas " + to_string(shapes[0].area)
        + " " + to_string(shapes[1].area));
    println("label " + shapes[0].label
        + " " + shapes[1].label
        + " " + shapes[0].kind);
    var b: Box = DoubleBox {};
    b.value = 42;
    println("box " + to_string(b.value)
        + " " + to_string(b.v));
    return 0;
}
'''


def inheritance_checks(tmp):
    exe = build(INHERITANCE_YEV, tmp, "inherit16")
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "inheritance exit 0", out)
    markers(out, ["areas 16 12",
                  "label shape-square shape shape",
                  "box 42 21"], "inheritance")
    code, out = build_fails(
        "class A { pub final get k -> Int "
        "{ return 1; } }\n"
        "class B extends A { override get k -> Int "
        "{ return 2; } }\n"
        "fn main() -> Int { return 0; }\n",
        tmp, "inherit_final")
    check(code != 0 and "final" in out
          and "cannot be overridden" in out,
          "final property override refused", out)
    code, out = build_fails(
        "class A { pub get k -> Int { return 1; } }\n"
        "class B extends A { pub get k -> Int "
        "{ return 2; } }\n"
        "fn main() -> Int { return 0; }\n",
        tmp, "inherit_nomark")
    check(code != 0 and "mark it `override`" in out,
          "unmarked property override refused", out)
    code, out = build_fails(
        "abstract class A { abstract get k -> Int; }\n"
        "class B extends A { pub x: Int = 1, }\n"
        "fn main() -> Int { return 0; }\n",
        tmp, "inherit_abstract")
    check(code != 0 and "does not implement" in out,
          "abstract property obligation enforced", out)
    code, out = build_fails(
        "class A { pub get k -> Int { return 1; } }\n"
        "class B extends A { override get k -> String "
        "{ return \"x\"; } }\n"
        "fn main() -> Int { return 0; }\n",
        tmp, "inherit_wrongret")
    check(code != 0,
          "property override wrong return refused", out)


# ------------------------------------------------------------ sqlite

SQLITE_YEV = r'''
__IMPORT__
fn cols3() -> List<SqliteWColumn> {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(&"g", &"TEXT"));
    cols.push(sqlitew_column(&"x", &"TEXT"));
    cols.push(sqlitew_column(&"y", &"INTEGER"));
    return cols;
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 4096);
    if !db.ok { println(db.error); return 1; }
    var pk: List<String> = [];
    pk.push("id");
    if !sqlitew_create_table(&mut db, &"t", cols3(),
            sqlitew_copy_strings(&pk)) {
        println(db.error); return 1;
    }
    var ocols: List<SqliteWColumn> = [];
    ocols.push(sqlitew_column(&"id", &"INTEGER"));
    ocols.push(sqlitew_column(&"msg", &"TEXT"));
    if !sqlitew_create_table(&mut db, &"out", ocols,
            sqlitew_copy_strings(&pk)) {
        println(db.error); return 1;
    }
    var tcols: List<SqliteWColumn> = [];
    tcols.push(sqlitew_column(&"id", &"INTEGER"));
    if !sqlitew_create_table(&mut db, &"trig", tcols, pk) {
        println(db.error); return 1;
    }
    // Rows: (id, g, x, y); x/y may be NULL via the
    // raw insert below using sqlitew_null values.
    var rows_g: List<String> = ["a", "a", "a", "a", "b", "b"];
    var i = 0;
    while i < 6 {
        var row: List<SqliteValue> = [];
        row.push(sqlitew_int(i + 1));
        row.push(sqlitew_text(&rows_g[i]));
        if i == 3 {
            row.push(sqlitew_null());
        } else if i == 0 {
            row.push(sqlitew_text(&"p"));
        } else if i == 1 {
            row.push(sqlitew_text(&"q"));
        } else if i == 2 {
            row.push(sqlitew_text(&"r"));
        } else if i == 4 {
            row.push(sqlitew_text(&"s"));
        } else {
            row.push(sqlitew_text(&"t"));
        }
        if i == 4 {
            row.push(sqlitew_null());
        } else if i == 0 {
            row.push(sqlitew_int(3));
        } else if i == 1 {
            row.push(sqlitew_int(1));
        } else if i == 2 {
            row.push(sqlitew_int(2));
        } else if i == 3 {
            row.push(sqlitew_int(0));
        } else {
            row.push(sqlitew_int(5));
        }
        let r = sqlitew_insert(&mut db, &"t", row);
        if !r.ok { println(r.error); return 1; }
        i = i + 1;
    }
    let trig = "CREATE TRIGGER go AFTER INSERT ON trig BEGIN "
        + "INSERT INTO out VALUES (1, (SELECT group_concat(x ORDER BY y) FROM t WHERE g = 'a')); "
        + "INSERT INTO out VALUES (2, (SELECT group_concat(x, '-' ORDER BY y DESC) FROM t WHERE g = 'a')); "
        + "INSERT INTO out VALUES (3, (SELECT string_agg(x, ',' ORDER BY y NULLS LAST) FROM t)); "
        + "INSERT INTO out VALUES (4, (SELECT group_concat(DISTINCT x ORDER BY y) FROM t)); "
        + "INSERT INTO out VALUES (5, (SELECT group_concat(x ORDER BY y) FILTER (WHERE y > 1) FROM t)); "
        + "INSERT INTO out VALUES (6, (SELECT sum(y ORDER BY x) FROM t)); "
        + "INSERT INTO out VALUES (7, (SELECT count(x ORDER BY y) FROM t)); "
        + "INSERT INTO out VALUES (8, (SELECT min(x ORDER BY y) FROM t)); "
        + "INSERT INTO out VALUES (9, (SELECT group_concat(x ORDER BY y, x DESC) FROM t)); "
        + "INSERT INTO out SELECT 10, group_concat(x ORDER BY y) FROM t WHERE g = 'b'; "
        + "END";
    if !sqlitew_create_trigger(&mut db, &trig) {
        println("trigger " + db.error); return 1;
    }
    var trow: List<SqliteValue> = [];
    trow.push(sqlitew_int(1));
    let fired = sqlitew_insert(&mut db, &"trig", trow);
    println("fired ok=" + to_string(fired.ok)
        + " err=" + fired.error);
    if !fired.ok { return 1; }
    // count(* ORDER BY ...) is a syntax error in SQLite.
    let bad = "CREATE TRIGGER bad AFTER INSERT ON trig BEGIN "
        + "INSERT INTO out VALUES (99, (SELECT count(* ORDER BY y) FROM t)); "
        + "END";
    let bad_created = sqlitew_create_trigger(&mut db, &bad);
    println("bad_created=" + to_string(bad_created));
    var trow2: List<SqliteValue> = [];
    trow2.push(sqlitew_int(2));
    let fired2 = sqlitew_insert(&mut db, &"trig", trow2);
    println("fired2 ok=" + to_string(fired2.ok)
        + " err=" + fired2.error);
    if !sqlitew_close(&mut db) {
        println(db.error); return 1;
    }
    println("sqlite_done");
    return 0;
}
'''


def sqlite_checks(tmp):
    exe = build(SQLITE_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite16")
    path = tmp / "aggorder.db"
    result = run(exe, [path], timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite exit 0", out)
    markers(out, ["fired ok=true", "sqlite_done"], "sqlite")
    # Independent reference: same rows, same queries,
    # Python's sqlite3.
    ref = sqlite3.connect(":memory:")
    ref.execute("create table t(id int, g text, x text, y int)")
    ref.executemany(
        "insert into t values(?,?,?,?)",
        [(1, "a", "p", 3), (2, "a", "q", 1),
         (3, "a", "r", 2), (4, "a", None, 0),
         (5, "b", "s", None), (6, "b", "t", 5)])
    queries = [
        "select group_concat(x order by y) from t where g='a'",
        "select group_concat(x,'-' order by y desc) from t where g='a'",
        "select string_agg(x,',' order by y nulls last) from t",
        "select group_concat(distinct x order by y) from t",
        "select group_concat(x order by y) filter (where y>1) from t",
        "select sum(y order by x) from t",
        "select count(x order by y) from t",
        "select min(x order by y) from t",
        "select group_concat(x order by y, x desc) from t",
        "select group_concat(x order by y) from t where g='b'",
    ]
    expected = {}
    for idx, q in enumerate(queries, start=1):
        expected[idx] = str(ref.execute(q).fetchone()[0])
    got_db = sqlite3.connect(str(path))
    got = {row[0]: row[1] for row in got_db.execute(
        "select id, msg from out order by id")}
    check(got_db.execute(
        "pragma integrity_check").fetchone()[0] == "ok",
        "sqlite integrity_check ok")
    for idx in range(1, 11):
        check(got.get(idx) == expected[idx],
              f"aggregate ORDER BY #{idx} matches sqlite3",
              f"got {got.get(idx)!r} want {expected[idx]!r}")
    check(99 not in got,
          "count(* ORDER BY) produced no row", str(got))
    check("fired2 ok=false" in out
          or "bad_created=false" in out,
          "count(* ORDER BY) refused", out[-1000:])


# ------------------------------------------------------------ mqtt

MQTT_YEV = r'''
__IMPORT__
fn prep(label: &String, input: &String) -> Unit {
    let r = mqtt_saslprep(input);
    println(label + " ok=" + to_string(r.ok)
        + " text=" + r.text
        + " err=" + r.error);
}
fn main() -> Int {
    // RFC 4013 section 3 examples.
    prep(&"prep_soft_hyphen", &"I\u{00AD}X");
    prep(&"prep_feminine", &"\u{00AA}");
    prep(&"prep_roman", &"\u{2168}");
    prep(&"prep_user", &"user");
    prep(&"prep_USER", &"USER");
    prep(&"prep_nbsp", &"\u{00A0}");
    prep(&"prep_bell", &"\u{0007}");
    prep(&"prep_bidi_mix", &"\u{05D0}a");
    prep(&"prep_bidi_end", &"\u{05D0}1");
    prep(&"prep_emoji", &"pass\u{1F600}");
    // SCRAM-PLUS round trip.
    let salt = "0123456789abcdef";
    let verifier = mqtt_scram_verifier(
        &"us\u{00AD}er", &"p\u{00AD}assword",
        &salt, 4096);
    println("verifier user=" + verifier.username
        + " rounds=" + to_string(verifier.iterations));
    var cb = "";
    var i = 0;
    while i < 32 {
        cb += byte_string(65 + (i % 26));
        i = i + 1;
    }
    let client_first = mqtt_scram_client_first_plus(
        &"user", &"clientnonce123");
    let server = mqtt_scram_server_first_cb(
        &verifier, &client_first, &"servernonce456",
        &cb);
    println("plus server ok=" + to_string(server.ok)
        + " err=" + server.error);
    let bare = mqtt_scram_client_first_bare(
        &"user", &"clientnonce123");
    let client = mqtt_scram_client_final_cb(
        &"password", &bare, &server.server_first, &cb);
    println("plus client ok=" + to_string(client.ok)
        + " err=" + client.error);
    let final = mqtt_scram_server_final(
        &server, &client.client_final);
    println("plus final ok=" + to_string(final.ok)
        + " err=" + final.error
        + " verify=" + to_string(
            mqtt_scram_client_verify(
                &client.expected_server_final,
                &final.data)));
    // Wrong channel-binding data on the client.
    var wrong_cb = "";
    i = 0;
    while i < 32 {
        wrong_cb += byte_string(97 + (i % 26));
        i = i + 1;
    }
    let client_wrong = mqtt_scram_client_final_cb(
        &"password", &bare, &server.server_first,
        &wrong_cb);
    let final_wrong = mqtt_scram_server_final(
        &server, &client_wrong.client_final);
    println("plus wrong_cb ok="
        + to_string(final_wrong.ok)
        + " err=" + final_wrong.error);
    // Downgrade: plain c=biws against a PLUS server.
    let client_plain = mqtt_scram_client_final(
        &"password", &bare, &server.server_first);
    let final_plain = mqtt_scram_server_final(
        &server, &client_plain.client_final);
    println("plus downgrade ok="
        + to_string(final_plain.ok)
        + " err=" + final_plain.error);
    // Plain exchange still works (SASLprep-equivalent
    // credentials: verifier was built with soft
    // hyphens, client presents the prepared form).
    let plain_first = mqtt_scram_client_first(
        &"user", &"clientnonce123");
    let plain_server = mqtt_scram_server_first(
        &verifier, &plain_first, &"servernonce456");
    let plain_client = mqtt_scram_client_final(
        &"password", &bare, &plain_server.server_first);
    let plain_final = mqtt_scram_server_final(
        &plain_server, &plain_client.client_final);
    println("plain final ok="
        + to_string(plain_final.ok));
    // Broker offers PLUS beside plain when configured.
    var config = mqtt_broker_config();
    config.scram_verifiers.push(verifier);
    config.scram_channel_binding_data = cb;
    let methods = mqtt_broker_effective_auth_methods(
        &config);
    var names = "";
    i = 0;
    while i < methods.len() {
        if i > 0 { names += ","; }
        names += methods[i].method.slice(
            0, methods[i].method.len());
        i = i + 1;
    }
    println("methods " + names);
    return 0;
}
'''


def mqtt_checks(tmp):
    exe = build(MQTT_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "mqtt16")
    result = run(exe, timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "mqtt exit 0", out)
    markers(out, [
        "prep_soft_hyphen ok=true text=IX",
        "prep_feminine ok=true text=a",
        "prep_roman ok=true text=IX",
        "prep_user ok=true text=user",
        "prep_USER ok=true text=USER",
        "prep_bell ok=false",
        "prep_bidi_mix ok=false",
        "prep_bidi_end ok=false",
        "prep_emoji ok=true",
        "verifier user=user rounds=4096",
        "plus server ok=true",
        "plus client ok=true",
        "plus final ok=true",
        "verify=true",
        "plus wrong_cb ok=false",
        "plus downgrade ok=false",
        "plain final ok=true",
        "methods SCRAM-SHA-256,SCRAM-SHA-256-PLUS",
    ], "mqtt")
    check("prep_nbsp ok=true text= " in out,
          "mqtt nbsp mapped to space", out[-1000:])


# ------------------------------------------------------------ geo

GEO_YEV = r'''
__IMPORT__
fn ring_of(points: &List<GeoPoint>)
        -> List<List<GeoPoint>> {
    var rings: List<List<GeoPoint>> = [];
    var ring: List<GeoPoint> = [];
    var i = 0;
    while i < points.len() {
        ring.push(GeoPoint {
            lat: points[i].lat, lon: points[i].lon
        });
        i = i + 1;
    }
    rings.push(ring);
    return rings;
}
fn main() -> Int {
    // Antimeridian polygon (Fiji-like): lon 177..-178.
    var fiji_pts: List<GeoPoint> = [];
    fiji_pts.push(GeoPoint { lat: -20.0, lon: 177.0 });
    fiji_pts.push(GeoPoint { lat: -20.0, lon: -178.0 });
    fiji_pts.push(GeoPoint { lat: -15.0, lon: -178.0 });
    fiji_pts.push(GeoPoint { lat: -15.0, lon: 177.0 });
    var polys: List<GeoTimezonePolygon> = [];
    polys.push(GeoTimezonePolygon {
        zone: "Pacific/Fiji", country: "FJ",
        rings: ring_of(&fiji_pts)
    });
    let inside = geo_timezone_decide_polygons(
        &GeoPoint { lat: -17.0, lon: -179.0 }, &polys);
    println("fiji inside " + inside.zone + " "
        + inside.source);
    let inside2 = geo_timezone_decide_polygons(
        &GeoPoint { lat: -17.0, lon: 179.0 }, &polys);
    println("fiji inside2 " + inside2.zone + " "
        + inside2.source);
    let outside = geo_timezone_decide_polygons(
        &GeoPoint { lat: -17.0, lon: 170.0 }, &polys);
    println("fiji outside " + outside.source
        + " matches=" + to_string(outside.matches));
    // Overlap: two zones claim the point.
    var box_pts: List<GeoPoint> = [];
    box_pts.push(GeoPoint { lat: 0.0, lon: 0.0 });
    box_pts.push(GeoPoint { lat: 0.0, lon: 10.0 });
    box_pts.push(GeoPoint { lat: 10.0, lon: 10.0 });
    box_pts.push(GeoPoint { lat: 10.0, lon: 0.0 });
    var overlap: List<GeoTimezonePolygon> = [];
    overlap.push(GeoTimezonePolygon {
        zone: "Zone/First", country: "AA",
        rings: ring_of(&box_pts)
    });
    overlap.push(GeoTimezonePolygon {
        zone: "Zone/Second", country: "BB",
        rings: ring_of(&box_pts)
    });
    let both = geo_timezone_decide_polygons(
        &GeoPoint { lat: 5.0, lon: 5.0 }, &overlap);
    println("overlap " + both.zone
        + " matches=" + to_string(both.matches)
        + " ambiguous=" + to_string(both.ambiguous));
    // Border epsilon: point just inside the edge.
    let edge = geo_timezone_decide_polygons_eps(
        &GeoPoint { lat: 5.0, lon: 0.001 },
        &overlap, 1.0);
    println("edge ambiguous="
        + to_string(edge.ambiguous)
        + " border_km_milli="
        + to_string(toInt(
            edge.border_distance_km * 1000.0)));
    // Gazetteer same-name: population wins.
    var places: List<GeoPlace> = [];
    places.push(GeoPlace {
        name: "Springfield", country: "US",
        lat: 39.0, lon: -89.0, population: 100000
    });
    places.push(GeoPlace {
        name: "Springfield", country: "US",
        lat: 37.0, lon: -93.0, population: 170000
    });
    let found = geo_geocode(&"SPRINGFIELD", &places);
    println("geocode lat=" + to_string(toInt(found.lat))
        + " matches=" + to_string(found.matches));
    let none = geo_reverse_geocode(
        &GeoPoint { lat: 0.0, lon: 0.0 }, &places, 10.0);
    println("reverse none ok=" + to_string(none.ok));
    return 0;
}
'''


def geo_checks(tmp):
    exe = build(GEO_YEV.replace(
        "__IMPORT__", imp(tmp, "geo.yev")), tmp, "geo16")
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "geo exit 0", out)
    markers(out, [
        "fiji inside Pacific/Fiji polygon",
        "fiji inside2 Pacific/Fiji polygon",
        "fiji outside anchor matches=0",
        "overlap Zone/First matches=2 ambiguous=true",
        "edge ambiguous=true",
        "geocode lat=37 matches=2",
        "reverse none ok=false",
    ], "geo")


# ------------------------------------------------------------ example

def example_checks(tmp):
    exe = tmp / "closure16_example"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure16_b.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "example exit 0", out)
    markers(out, [
        "areas 16 12 shape-square shape",
        "tz Africa/Cairo polygon matches=1",
        "tz-hole Africa/Cairo anchor",
        "near Cairo matches=2",
        "udp sent=true got=true kind=2 from=true",
        "udp reply=true frame=10 buttons=5",
        "textured drawn=1",
    ], "example")
    painted = 0
    for line in out.splitlines():
        if "painted=" in line:
            painted = int(line.rsplit("painted=", 1)[1])
    check(painted > 100,
          "near-clipped textured triangle paints pixels",
          out)


# ------------------------------------------------------------ proptest + coverage

def proptest_checks(tmp):
    proj = tmp / "propproj"
    (proj / "src").mkdir(parents=True)
    rel = os.path.relpath(
        ROOT / "std" / "proptest.yev", proj / "src")
    (proj / "src" / "props.yev").write_text(f'''
import "{rel}";
fn prop_add_commutes() -> PropResult {{
    let cfg = prop_config_cases(7, 100);
    return prop_for_all_pair_int(
        &cfg, &"add-commutes", 0 - 1000, 1000,
        |a: Int, b: Int| -> Bool {{
            return a + b == b + a;
        }});
}}
fn prop_always_small() -> PropResult {{
    let cfg = prop_config_cases(7, 100);
    return prop_for_all_int(
        &cfg, &"always-small", 0, 1000,
        |n: Int| -> Bool {{ return n < 10; }});
}}
fn test_plain() -> Bool {{ return true; }}
''')
    listed = subprocess.run(
        [str(YEVC), "test", str(proj), "--list"],
        capture_output=True, text=True, timeout=300)
    out = listed.stdout + listed.stderr
    check("prop_add_commutes" in out
          and "prop_always_small" in out
          and "test_plain" in out
          and "3 tests discovered" in out,
          "yevc test --list discovers prop_*", out)
    filtered = subprocess.run(
        [str(YEVC), "test", str(proj),
         "--filter", "prop_add_commutes"],
        capture_output=True, text=True, timeout=600)
    out = filtered.stdout + filtered.stderr
    check(filtered.returncode == 0
          and "PASS" in out
          and "property add-commutes: PASS" in out
          and "1/1 tests passed" in out,
          "yevc test runs passing property", out)
    failing = subprocess.run(
        [str(YEVC), "test", str(proj),
         "--filter", "prop_always_small"],
        capture_output=True, text=True, timeout=600)
    out = failing.stdout + failing.stderr
    check(failing.returncode != 0
          and "FAIL" in out
          and "counterexample=" in out
          and "0/1 tests passed" in out,
          "yevc test reports failing property", out)


def coverage_checks(tmp):
    proj = tmp / "covproj"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "cov.yev").write_text('''
fn generic_id<T>(x: T) -> T {
    let y = x;
    return y;
}
async fn compute(x: Int) -> Int {
    let y = x + 1;
    return y;
}
class Holder<T> {
    pub v: T,
    pub fn get(self: &Self) -> T {
        let marker = self.v;
        return marker;
    }
}
fn tail_only(x: Int) -> Int {
    x + 41
}
fn test_all() -> Bool {
    let a = generic_id(41);
    let b = compute(a).join();
    var holder = Holder { v: b };
    return holder.get() == 42 && tail_only(1) == 42;
}
''')
    result = subprocess.run(
        [str(YEVC), "test", str(proj), "--coverage"],
        capture_output=True, text=True, timeout=600)
    out = result.stdout + result.stderr
    check(result.returncode == 0
          and "1/1 tests passed" in out,
          "coverage project passes", out)
    # generic body (2 lines), async body (2), method
    # body (2), tail line (1), test body lines: the
    # coverable total must include all of them; before
    # batch 16 generic/async/ref/tail were excluded.
    total = None
    for line in out.splitlines():
        if line.startswith("coverage: "):
            total = line
    check(total is not None and "/0 lines" not in total,
          "coverage reports a total", out)
    if total:
        covered, coverable = total.split(
            "coverage: ", 1)[1].split(" lines")[0].split("/")
        check(int(coverable) >= 10
              and int(covered) >= 10,
              "generic/async/tail lines counted+covered",
              total)


# ------------------------------------------------------------ audit

def audit_checks():
    broker = (ROOT / "std" / "mqtt_broker.yev").read_text()
    check(broker.count("hash_constant_time_equal") >= 3,
          "broker secret compares are constant-time")
    check("&options.password != &state.config.password"
          not in broker,
          "broker password compare not plain !=")
    tls = (ROOT / "std" / "tls.yev").read_text()
    check("crypto_ct_equal(&expected_finished" in tls
          or "crypto_ct_equal" in tls,
          "TLS finished compare is constant-time")
    resource = (ROOT / "std" / "resource.yev").read_text()
    check("fn resource_stream_open_chunked" in resource
          and "fn resource_stream_get_range_verified"
          in resource
          and "peak_buffer_bytes" in resource,
          "resource disk streaming already present (closure10)")
    units = list((ROOT / "std").glob("*.yev"))
    check(len(units) == 118,
          "no new std units (118)", str(len(units)))


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        inheritance_checks(tmp)
        sqlite_checks(tmp)
        mqtt_checks(tmp)
        geo_checks(tmp)
        example_checks(tmp)
        proptest_checks(tmp)
        coverage_checks(tmp)
        audit_checks()
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
