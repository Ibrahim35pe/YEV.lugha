#!/usr/bin/env python3
"""Closure batch 28 track D checks: Stage 4 remainders.

GeoJSON Feature properties/id/foreign members; stable
separately-compiled class ids; SQLite FTS5/FTS4/FTS3
index DML verified against Python sqlite3 (MATCH,
integrity-check, further DML both directions);
recursive-CTE cap opt-in; demand-driven snapshot
materialisation; changed-page persists; big-endian
-shm wal-index maintained in place; reader-handle
read-mark registration; writer-flock busy-timeout
retry; MQTT clustering (2- and 3-node mesh, retained,
offline session resume, takeover); bridge
SCRAM-SHA-256-PLUS binding auto-derivation (broker and
bridge, no operator hash bytes); game TURN client
against a from-spec Python TURN server on loopback;
UDP hole-punch orchestration between two YEV peers.

Blocked tracks (yev.net UTS #46/DNSSEC, yev.device /
yev.media, Stage 1 self-host incl. inheritance
self-host parity) are not attempted. Loopback/headless
proof only; no phone proof. Sequential by design;
scratch under target/.
"""
import fcntl
import hashlib
import hmac
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure28-d"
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


def run(exe, args=(), timeout=240):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout,
        env=env)


def imp(*units):
    out = ""
    for unit in units:
        rel = os.path.relpath(ROOT / "std" / unit, TMP)
        out += f'import "{rel}";\n'
    return out


def kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def markers(out, wanted, label):
    for marker in wanted:
        check(marker in out, f"{label}: {marker}",
              out[-2500:])


# ------------------------------------------------------------ geo + class ids

GEO_SRC = r'''
fn show(label: &String, text: &String) -> Unit {
    let parsed = geo_geojson_parse_any(text);
    println(label + "_ok=" + to_string(parsed.ok));
    println(label + "_error=" + parsed.error);
    println(label + "_props=" + parsed.properties_json);
    println(label + "_id=" + parsed.id_json);
    println(label + "_foreign=" + parsed.foreign_json);
    println(label + "_json="
        + geo_geojson_geometry_set(&parsed));
}
fn main() -> Int {
    show(&"feat",
        &"{\"type\":\"Feature\",\"id\":\"a-1\",\"bbox\":[0,0,2,2],\"source\":\"s\",\"geometry\":{\"type\":\"Point\",\"coordinates\":[1,2],\"note\":\"g\"},\"properties\":{\"name\":\"x\",\"type\":\"Polygon\",\"coordinates\":[[9,9]],\"nested\":{\"id\":3}}}");
    show(&"nullfeat",
        &"{\"type\":\"Feature\",\"geometry\":null,\"properties\":null,\"id\":7}");
    show(&"fc",
        &"{\"type\":\"FeatureCollection\",\"bbox\":[0,0,1,1],\"features\":[{\"type\":\"Feature\",\"geometry\":{\"type\":\"Point\",\"coordinates\":[1,2]},\"properties\":{\"n\":1},\"extra\":true},{\"type\":\"Feature\",\"geometry\":null,\"properties\":{}}]}");
    show(&"gc",
        &"{\"type\":\"GeometryCollection\",\"geometries\":[{\"type\":\"Point\",\"coordinates\":[1,2],\"tag\":\"p\"}],\"meta\":1}");
    show(&"badprops",
        &"{\"type\":\"Feature\",\"geometry\":null,\"properties\":[1]}");
    show(&"badid",
        &"{\"type\":\"Feature\",\"geometry\":null,\"properties\":{},\"id\":true}");
    return 0;
}
'''

CLASS_A = r'''
abstract class Animal {
    pub name: String,
    pub abstract fn speak(self: &Self) -> String;
}
class Dog extends Animal {
    pub init(name: String) {
        return Dog { name: name };
    }
    pub override fn speak(self: &Self) -> String {
        return "woof";
    }
}
final class Cat extends Animal {
    pub init(name: String) {
        return Cat { name: name };
    }
    pub override fn speak(self: &Self) -> String {
        return "meow";
    }
}
fn main() -> Int {
    let rex: Animal = Dog::new("rex");
    let tom: Animal = Cat::new("tom");
    println("speak=" + rex.speak() + "/" + tom.speak());
    println("dog=" + to_string(class_id(&rex)));
    println("cat=" + to_string(class_id(&tom)));
    println("animal=" + to_string(class_id(&rex)));
    return 0;
}
'''

# Same hierarchy, opposite declaration order plus an
# unrelated hierarchy first: ids must not move.
CLASS_B = r'''
class Unrelated {
    pub x: Int,
    pub init(x: Int) { return Unrelated { x: x }; }
    pub fn get(self: &Self) -> Int { return self.x; }
}
class Extra extends Unrelated {
    pub init(x: Int) { return Extra { x: x }; }
}
final class Cat extends Animal {
    pub init(name: String) {
        return Cat { name: name };
    }
    pub override fn speak(self: &Self) -> String {
        return "meow";
    }
}
class Dog extends Animal {
    pub init(name: String) {
        return Dog { name: name };
    }
    pub override fn speak(self: &Self) -> String {
        return "woof";
    }
}
abstract class Animal {
    pub name: String,
    pub abstract fn speak(self: &Self) -> String;
}
fn main() -> Int {
    let rex: Animal = Dog::new("rex");
    let tom: Animal = Cat::new("tom");
    println("speak=" + rex.speak() + "/" + tom.speak());
    println("dog=" + to_string(class_id(&rex)));
    println("cat=" + to_string(class_id(&tom)));
    return 0;
}
'''


def stable_class_id(name):
    # Documented ABI v1 formula, recomputed in Python.
    h = 14695981039346656037
    for b in b"yev-class-v1\0" + name.encode():
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    folded = h & 0x7FFFFFFFFFFFFFFF
    return folded if folded else 1


def geo_class_checks():
    exe = build(imp("geo.yev") + GEO_SRC, "geo28")
    result = run(exe)
    out = kv(result.stdout)
    check(result.returncode == 0, "geo program runs",
          result.stderr)
    feat = json.loads(out["feat_json"])
    check(out["feat_ok"] == "true"
          and feat["properties"] == {
              "name": "x", "type": "Polygon",
              "coordinates": [[9, 9]],
              "nested": {"id": 3}}
          and feat["id"] == "a-1"
          and feat["bbox"] == [0, 0, 2, 2]
          and feat["source"] == "s"
          and feat["geometry"]["note"] == "g",
          "geo Feature properties/id/bbox/foreign "
          "round-trip (python json)", str(feat))
    nullfeat = json.loads(out["nullfeat_json"])
    check(nullfeat["geometry"] is None
          and nullfeat["properties"] is None
          and nullfeat["id"] == 7,
          "geo null geometry + null properties + id",
          str(nullfeat))
    fc = json.loads(out["fc_json"])
    check(fc["bbox"] == [0, 0, 1, 1]
          and fc["features"][0]["properties"] == {"n": 1}
          and fc["features"][0]["extra"] is True
          and fc["features"][1]["properties"] == {},
          "geo FeatureCollection per-feature properties "
          "+ foreign", str(fc))
    gc = json.loads(out["gc_json"])
    check(gc["meta"] == 1
          and gc["geometries"][0]["tag"] == "p",
          "geo GeometryCollection foreign members",
          str(gc))
    check(out["badprops_ok"] == "false"
          and "properties" in out["badprops_error"],
          "geo invalid properties refused by name",
          str(out))
    check(out["badid_ok"] == "false"
          and "id" in out["badid_error"],
          "geo invalid id refused by name", str(out))

    ids = []
    for name, src in (("class_a", CLASS_A),
                      ("class_b", CLASS_B)):
        exe = build(src, name)
        result = run(exe)
        got = kv(result.stdout)
        check(result.returncode == 0
              and got.get("speak") == "woof/meow",
              f"{name} virtual dispatch", result.stderr)
        ids.append(got)
    check(ids[0]["dog"] == ids[1]["dog"]
          and ids[0]["cat"] == ids[1]["cat"]
          and ids[0]["dog"] != ids[0]["cat"],
          "class ids stable across declaration order "
          "+ unrelated classes", str(ids))
    check(int(ids[0]["dog"]) == stable_class_id("Dog")
          and int(ids[0]["cat"])
          == stable_class_id("Cat"),
          "class ids match documented FNV-1a formula",
          str(ids))


# ------------------------------------------------------------ SQLite FTS

FTS_YEV = r'''
fn mark(label: &String, ok: Bool, error: &String) -> Unit {
    println(label + "=" + to_string(ok) + " " + error);
}
fn cols2() -> List<SqliteWColumn> {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(&"body", &"TEXT"));
    return cols;
}
fn main() -> Int {
    let dir = arg(1);
    // FTS5 normal: insert_many, update, delete, dup.
    var db = sqlitew_create(&(dir + "/fts5.db"), 4096);
    var ok = db.ok && sqlitew_create_virtual_table(
        &mut db, &"f", &"fts5", &"title, body");
    var rows: List<List<SqliteValue>> = [];
    rows.push([sqlitew_text(&"cat care"),
        sqlitew_text(&"the cat sleeps soundly")]);
    rows.push([sqlitew_text(&"dog care"),
        sqlitew_text(&"the dog runs")]);
    rows.push([sqlitew_text(&"cafe notes"),
        sqlitew_text(&"CAFÉ naïve résumé")]);
    var r = sqlitew_insert_many(&mut db, &"f", rows);
    ok = ok && r.ok;
    r = sqlitew_update_where(&mut db, &"f", &"rowid",
        DB_OP_EQ, sqlitew_int(2), ["body"],
        [sqlitew_text(&"the wolf runs")]);
    ok = ok && r.ok;
    r = sqlitew_insert_cols(&mut db, &"f",
        ["rowid", "title", "body"],
        [sqlitew_int(9), sqlitew_text(&"zebra"),
         sqlitew_text(&"stripes")]);
    ok = ok && r.ok;
    r = sqlitew_delete_rowid(&mut db, &"f", 9);
    ok = ok && r.ok && r.changes == 1;
    let dup = sqlitew_insert_cols(&mut db, &"f",
        ["rowid", "title", "body"],
        [sqlitew_int(1), sqlitew_text(&"x"),
         sqlitew_text(&"y")]);
    println("fts5_dup_ok=" + to_string(dup.ok));
    println("fts5_dup_error=" + dup.error);
    mark(&"fts5", ok && sqlitew_close(&mut db), &db.error);

    // FTS5 detail/prefix/columnsize/unindexed variants.
    var db2 = sqlitew_create(&(dir + "/fts5v.db"), 4096);
    ok = db2.ok
        && sqlitew_create_virtual_table(&mut db2,
            &"dn", &"fts5", &"a, b, detail=none")
        && sqlitew_create_virtual_table(&mut db2,
            &"dc", &"fts5", &"a, b, detail=column")
        && sqlitew_create_virtual_table(&mut db2,
            &"pf", &"fts5", &"a, prefix='2 3'")
        && sqlitew_create_virtual_table(&mut db2,
            &"cs", &"fts5", &"a, columnsize=0")
        && sqlitew_create_virtual_table(&mut db2,
            &"un", &"fts5", &"a, b UNINDEXED")
        && sqlitew_create_virtual_table(&mut db2,
            &"pt", &"fts5",
            &"a, tokenize='porter unicode61'")
        && sqlitew_create_virtual_table(&mut db2,
            &"tg", &"fts5", &"a, tokenize='trigram'");
    var two: List<List<SqliteValue>> = [];
    two.push([sqlitew_text(&"cat dog"),
        sqlitew_text(&"fox")]);
    two.push([sqlitew_text(&"cat"),
        sqlitew_text(&"dog fox")]);
    var two_b: List<List<SqliteValue>> = [];
    two_b.push([sqlitew_text(&"cat dog"),
        sqlitew_text(&"fox")]);
    two_b.push([sqlitew_text(&"cat"),
        sqlitew_text(&"dog fox")]);
    ok = ok && sqlitew_insert_many(&mut db2, &"dn", two).ok
        && sqlitew_insert_many(&mut db2, &"dc", two_b).ok;
    var one: List<List<SqliteValue>> = [];
    one.push([sqlitew_text(&"catalog cats")]);
    var one_b: List<List<SqliteValue>> = [];
    one_b.push([sqlitew_text(&"catalog cats")]);
    ok = ok && sqlitew_insert_many(&mut db2, &"pf", one).ok
        && sqlitew_insert_many(&mut db2, &"cs", one_b).ok;
    var un_rows: List<List<SqliteValue>> = [];
    un_rows.push([sqlitew_text(&"alpha"),
        sqlitew_text(&"beta")]);
    ok = ok && sqlitew_insert_many(
        &mut db2, &"un", un_rows).ok;
    var pt_rows: List<List<SqliteValue>> = [];
    pt_rows.push([sqlitew_text(&"running relational")]);
    ok = ok && sqlitew_insert_many(
        &mut db2, &"pt", pt_rows).ok;
    var tg_rows: List<List<SqliteValue>> = [];
    tg_rows.push([sqlitew_text(&"abcdef")]);
    ok = ok && sqlitew_insert_many(
        &mut db2, &"tg", tg_rows).ok;
    mark(&"fts5_variants",
        ok && sqlitew_close(&mut db2), &db2.error);

    // FTS5 external content + contentless.
    var db3 = sqlitew_create(&(dir + "/fts5ext.db"), 4096);
    var pk: List<String> = ["id"];
    ok = db3.ok && sqlitew_create_table(
        &mut db3, &"t", cols2(), pk);
    var trows: List<List<SqliteValue>> = [];
    trows.push([sqlitew_int(1),
        sqlitew_text(&"cat fox")]);
    trows.push([sqlitew_int(2),
        sqlitew_text(&"dog owl")]);
    ok = ok && sqlitew_insert_many(&mut db3, &"t", trows).ok
        && sqlitew_create_virtual_table(&mut db3,
            &"f", &"fts5",
            &"body, content='t', content_rowid='id'")
        && sqlitew_create_virtual_table(&mut db3,
            &"cl", &"fts5", &"a, content=''");
    // Index starts empty (external); DML appends.
    r = sqlitew_insert_cols(&mut db3, &"f",
        ["rowid", "body"],
        [sqlitew_int(3), sqlitew_text(&"zebra yak")]);
    ok = ok && r.ok;
    // Updating a diverged index row (not in content)
    // changes nothing, exactly as in SQLite.
    r = sqlitew_update_where(&mut db3, &"f", &"rowid",
        DB_OP_EQ, sqlitew_int(3), ["body"],
        [sqlitew_text(&"giraffe")]);
    ok = ok && r.ok && r.changes == 0;
    // Index the content rows, then update/delete them
    // through the FTS table (content stays untouched).
    r = sqlitew_insert_cols(&mut db3, &"f",
        ["rowid", "body"],
        [sqlitew_int(1), sqlitew_text(&"cat fox")]);
    ok = ok && r.ok;
    r = sqlitew_insert_cols(&mut db3, &"f",
        ["rowid", "body"],
        [sqlitew_int(2), sqlitew_text(&"dog owl")]);
    ok = ok && r.ok;
    r = sqlitew_update_where(&mut db3, &"f", &"rowid",
        DB_OP_EQ, sqlitew_int(1), ["body"],
        [sqlitew_text(&"wolf")]);
    ok = ok && r.ok && r.changes == 1;
    r = sqlitew_delete_rowid(&mut db3, &"f", 2);
    ok = ok && r.ok && r.changes == 1;
    r = sqlitew_insert_cols(&mut db3, &"cl",
        ["a"], [sqlitew_text(&"cat dog")]);
    ok = ok && r.ok;
    let cl_upd = sqlitew_update_where(&mut db3, &"cl",
        &"rowid", DB_OP_EQ, sqlitew_int(1), ["a"],
        [sqlitew_text(&"wolf")]);
    println("contentless_update_ok="
        + to_string(cl_upd.ok));
    println("contentless_update_error=" + cl_upd.error);
    let cl_del = sqlitew_delete_rowid(&mut db3, &"cl", 1);
    println("contentless_delete_ok="
        + to_string(cl_del.ok));
    println("contentless_delete_error=" + cl_del.error);
    mark(&"fts5_external",
        ok && sqlitew_close(&mut db3), &db3.error);

    // FTS4 + FTS3 normal, FTS4 prefix/matchinfo/porter,
    // FTS4 external.
    var db4 = sqlitew_create(&(dir + "/fts4.db"), 4096);
    ok = db4.ok
        && sqlitew_create_virtual_table(&mut db4,
            &"f4", &"fts4", &"title, body")
        && sqlitew_create_virtual_table(&mut db4,
            &"f3", &"fts3", &"title, body")
        && sqlitew_create_virtual_table(&mut db4,
            &"pf", &"fts4", &"a, prefix='2,3'")
        && sqlitew_create_virtual_table(&mut db4,
            &"mi", &"fts4", &"a, matchinfo=fts3")
        && sqlitew_create_virtual_table(&mut db4,
            &"pt", &"fts4", &"a, tokenize=porter")
        && sqlitew_create_table(&mut db4, &"t", cols2(),
            ["id"])
        && sqlitew_create_virtual_table(&mut db4,
            &"ext", &"fts4", &"body, content='t'");
    var docs: List<List<SqliteValue>> = [];
    docs.push([sqlitew_text(&"cat care"),
        sqlitew_text(&"the cat sleeps")]);
    docs.push([sqlitew_text(&"dog care"),
        sqlitew_text(&"the dog runs")]);
    var docs_b: List<List<SqliteValue>> = [];
    docs_b.push([sqlitew_text(&"cat care"),
        sqlitew_text(&"the cat sleeps")]);
    docs_b.push([sqlitew_text(&"dog care"),
        sqlitew_text(&"the dog runs")]);
    ok = ok && sqlitew_insert_many(&mut db4, &"f4", docs).ok
        && sqlitew_insert_many(&mut db4, &"f3", docs_b).ok;
    r = sqlitew_update_rowid(&mut db4, &"f4", 2,
        ["body"], [sqlitew_text(&"the wolf runs")]);
    ok = ok && r.ok;
    r = sqlitew_delete_where(&mut db4, &"f3", &"rowid",
        DB_OP_EQ, sqlitew_int(2));
    ok = ok && r.ok;
    var arows: List<List<SqliteValue>> = [];
    arows.push([sqlitew_text(&"catalog running")]);
    var arows_b: List<List<SqliteValue>> = [];
    arows_b.push([sqlitew_text(&"catalog running")]);
    var arows_c: List<List<SqliteValue>> = [];
    arows_c.push([sqlitew_text(&"catalog running")]);
    ok = ok && sqlitew_insert_many(&mut db4, &"pf", arows).ok
        && sqlitew_insert_many(&mut db4, &"mi", arows_b).ok
        && sqlitew_insert_many(&mut db4, &"pt", arows_c).ok;
    var t4: List<List<SqliteValue>> = [];
    t4.push([sqlitew_int(1), sqlitew_text(&"cat")]);
    ok = ok && sqlitew_insert_many(&mut db4, &"t", t4).ok;
    r = sqlitew_insert_cols(&mut db4, &"ext",
        ["rowid", "body"],
        [sqlitew_int(5), sqlitew_text(&"zebra")]);
    ok = ok && r.ok;
    mark(&"fts4", ok && sqlitew_close(&mut db4), &db4.error);

    // Large: one term in many docs (segment split) and
    // many distinct terms.
    var db5 = sqlitew_create(&(dir + "/ftsbig.db"), 4096);
    ok = db5.ok && sqlitew_create_virtual_table(
        &mut db5, &"f", &"fts5", &"a");
    var big: List<List<SqliteValue>> = [];
    var i = 0;
    while i < 3000 {
        big.push([sqlitew_text(
            &("common term" + to_string(i)))]);
        i = i + 1;
    }
    ok = ok && sqlitew_insert_many(&mut db5, &"f", big).ok;
    mark(&"fts_big", ok && sqlitew_close(&mut db5),
        &db5.error);
    return 0;
}
'''

FTS_MODIFY_YEV = r'''
fn main() -> Int {
    var db = sqlitew_open(&arg(1));
    if !db.ok {
        println("open_ok=false error=" + db.error);
        return 1;
    }
    var ok = true;
    var r = sqlitew_insert_cols(&mut db, &"f",
        ["title", "body"],
        [sqlitew_text(&"new"), sqlitew_text(&"zebra")]);
    ok = ok && r.ok;
    r = sqlitew_update_where(&mut db, &"f", &"rowid",
        DB_OP_EQ, sqlitew_int(1), ["body"],
        [sqlitew_text(&"wolf")]);
    ok = ok && r.ok;
    r = sqlitew_delete_rowid(&mut db, &"f", 2);
    ok = ok && r.ok;
    r = sqlitew_insert_cols(&mut db, &"g",
        ["title", "body"],
        [sqlitew_text(&"g1"), sqlitew_text(&"yak")]);
    ok = ok && r.ok;
    println("modify_ok=" + to_string(
        ok && sqlitew_close(&mut db)));
    println("error=" + db.error);
    return if ok { 0 } else { 1 };
}
'''


def match_ids(conn, table, query):
    return [row[0] for row in conn.execute(
        f"SELECT rowid FROM {table} WHERE {table} MATCH ?"
        " ORDER BY rowid", (query,))]


def fts_integrity(conn, table):
    conn.execute(
        f"INSERT INTO {table}({table})"
        " VALUES('integrity-check')")


def fts_checks():
    exe = build(imp("sqlite_write.yev") + FTS_YEV, "fts28")
    result = run(exe, [TMP], timeout=600)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "fts program runs", out)
    markers(out, ["fts5=true", "fts5_variants=true",
                  "fts5_external=true", "fts4=true",
                  "fts_big=true",
                  "fts5_dup_ok=false",
                  "contentless_update_ok=false",
                  "contentless_delete_ok=false"],
            "fts yev")
    check("constraint" in out, "fts dup constraint named",
          out)
    check("contentless" in out,
          "contentless refusal named", out)

    conn = sqlite3.connect(str(TMP / "fts5.db"))
    check(match_ids(conn, "f", "cat") == [1]
          and match_ids(conn, "f", "wolf") == [2]
          and match_ids(conn, "f", "zebra") == []
          and match_ids(conn, "f", '"cat sleeps"') == [1]
          and match_ids(conn, "f", "title:dog") == [2]
          and match_ids(conn, "f", "cafe") == [3]
          and match_ids(conn, "f", "naive") == [3],
          "fts5 MATCH after YEV DML (python sqlite3)")
    fts_integrity(conn, "f")
    conn.execute(
        "INSERT INTO f(rowid,title,body)"
        " VALUES(4,'yak','yak runs')")
    conn.commit()
    check(match_ids(conn, "f", "yak") == [4]
          and conn.execute(
              "PRAGMA integrity_check").fetchone()[0]
          == "ok",
          "fts5 further DML by sqlite3 after YEV")
    conn.close()

    conn = sqlite3.connect(str(TMP / "fts5v.db"))
    check(match_ids(conn, "dn", "cat") == [1, 2]
          and match_ids(conn, "dc", "fox") == [1, 2]
          and match_ids(conn, "pf", "ca*") == [1]
          and match_ids(conn, "cs", "catalog") == [1]
          and match_ids(conn, "un", "alpha") == [1]
          and match_ids(conn, "un", "beta") == []
          and match_ids(conn, "pt", "run") == [1]
          and match_ids(conn, "pt", "relat") == [1]
          and match_ids(conn, "tg", "bcd") == [1],
          "fts5 detail/prefix/columnsize/unindexed/"
          "porter/trigram MATCH")
    for table in ("dn", "dc", "pf", "cs", "un", "pt",
                  "tg"):
        fts_integrity(conn, table)
    shadows = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema"
        " WHERE name LIKE 'cs\\_%' ESCAPE '\\'")}
    check("cs_docsize" not in shadows,
          "fts5 columnsize=0 has no _docsize shadow",
          str(shadows))
    conn.close()

    conn = sqlite3.connect(str(TMP / "fts5ext.db"))
    check(match_ids(conn, "f", "giraffe") == []
          and match_ids(conn, "f", "zebra") == [3]
          and match_ids(conn, "f", "wolf") == [1]
          and match_ids(conn, "f", "cat") == []
          and match_ids(conn, "f", "dog") == []
          and conn.execute(
              "SELECT count(*) FROM t").fetchone()[0] == 2
          and match_ids(conn, "cl", "cat") == [1],
          "fts5 external divergence + contentless insert")
    fts_integrity(conn, "f")
    fts_integrity(conn, "cl")
    conn.close()

    conn = sqlite3.connect(str(TMP / "fts4.db"))
    check(match_ids(conn, "f4", "cat") == [1]
          and match_ids(conn, "f4", "wolf") == [2]
          and match_ids(conn, "f3", "cat") == [1]
          and match_ids(conn, "f3", "dog") == []
          and match_ids(conn, "pf", "ca*") == [1]
          and match_ids(conn, "mi", "catalog") == [1]
          and match_ids(conn, "pt", "run") == [1]
          and match_ids(conn, "ext", "zebra") == [5]
          and match_ids(conn, "ext", "cat") == [],
          "fts4/fts3 MATCH after YEV DML")
    # ext is diverged from its content table on
    # purpose; SQLite's own integrity-check rejects a
    # diverged external index, so it is excluded here.
    for table in ("f4", "f3", "pf", "mi", "pt"):
        fts_integrity(conn, table)
    shadows = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_schema"
        " WHERE name LIKE 'mi\\_%' ESCAPE '\\'")}
    check("mi_docsize" not in shadows,
          "fts4 matchinfo=fts3 has no _docsize shadow",
          str(shadows))
    conn.execute(
        "INSERT INTO f4(rowid,title,body)"
        " VALUES(3,'yak','yak')")
    conn.commit()
    check(match_ids(conn, "f4", "yak") == [3],
          "fts4 further DML by sqlite3 after YEV")
    conn.close()

    conn = sqlite3.connect(str(TMP / "ftsbig.db"))
    check(len(match_ids(conn, "f", "common")) == 3000
          and match_ids(conn, "f", "term2999") == [3000],
          "fts5 large index MATCH (segment split)")
    fts_integrity(conn, "f")
    conn.close()

    # Reverse direction: Python creates/inserts, YEV
    # modifies, Python MATCHes.
    path = TMP / "fts_py.db"
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE VIRTUAL TABLE f USING fts5(title, body)")
    conn.execute(
        "CREATE VIRTUAL TABLE g USING fts4(title, body)")
    conn.executemany(
        "INSERT INTO f(rowid,title,body) VALUES(?,?,?)",
        [(1, "cat", "cat sleeps"), (2, "dog", "dog runs")])
    conn.commit()
    conn.close()
    exe = build(imp("sqlite_write.yev") + FTS_MODIFY_YEV,
                "fts28mod")
    result = run(exe, [path], timeout=600)
    out = result.stdout + result.stderr
    check(result.returncode == 0
          and "modify_ok=true" in out,
          "fts modify python-created DB", out)
    conn = sqlite3.connect(str(path))
    check(match_ids(conn, "f", "wolf") == [1]
          and match_ids(conn, "f", "dog") == []
          and match_ids(conn, "f", "zebra") == [3]
          and match_ids(conn, "g", "yak") == [1],
          "fts MATCH after YEV modifies python DB")
    fts_integrity(conn, "f")
    fts_integrity(conn, "g")
    conn.close()


# ------------------------------------------------------------ SQLite misc

SQLITE_MISC_YEV = r'''
fn parse_num28(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn cols_id_msg() -> List<SqliteWColumn> {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(&"msg", &"TEXT"));
    return cols;
}
fn repeat_x(n: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out += "x";
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let mode = arg(2);
    let path = arg(1);
    if &mode == &"cte" {
        var db = sqlitew_create(&path, 4096);
        var pk: List<String> = ["id"];
        var trig_cols: List<SqliteWColumn> = [];
        trig_cols.push(sqlitew_column(&"id", &"INTEGER"));
        var ok = db.ok
            && sqlitew_create_table(&mut db, &"out",
                cols_id_msg(), sqlitew_copy_strings(&pk))
            && sqlitew_create_table(&mut db, &"trig",
                trig_cols, sqlitew_copy_strings(&pk))
            && sqlitew_create_view(&mut db,
                &"CREATE VIEW rec AS WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 2000) SELECT max(n) AS m FROM t")
            && sqlitew_create_trigger(&mut db,
                &"CREATE TRIGGER go AFTER INSERT ON trig BEGIN INSERT INTO out VALUES (NEW.id, (SELECT m FROM rec)); END");
        println("cte_setup=" + to_string(ok));
        println("cte_default_limit="
            + to_string(sqlitew_recursive_cte_limit(&db)));
        var r = sqlitew_insert_cols(&mut db, &"trig",
            ["id"], [sqlitew_int(1)]);
        println("cte_unlimited_ok=" + to_string(r.ok));
        println("cte_unlimited_error=" + r.error);
        println("cte_set_limit=" + to_string(
            sqlitew_set_recursive_cte_limit(&mut db, 10)));
        r = sqlitew_insert_cols(&mut db, &"trig",
            ["id"], [sqlitew_int(2)]);
        println("cte_capped_ok=" + to_string(r.ok));
        println("cte_capped_error=" + r.error);
        println("cte_negative_ok=" + to_string(
            sqlitew_set_recursive_cte_limit(
                &mut db, 0 - 1)));
        println("cte_negative_error=" + db.error);
        println("close_ok="
            + to_string(sqlitew_close(&mut db)));
        return 0;
    }
    if &mode == &"snapshot" {
        var db = sqlitew_create(&path, 4096);
        var pk: List<String> = ["id"];
        var ok = db.ok
            && sqlitew_create_table(&mut db, &"a",
                cols_id_msg(), sqlitew_copy_strings(&pk))
            && sqlitew_create_table(&mut db, &"my table",
                cols_id_msg(), sqlitew_copy_strings(&pk));
        var rows: List<List<SqliteValue>> = [];
        rows.push([sqlitew_int(1), sqlitew_text(&"one")]);
        var rows_b: List<List<SqliteValue>> = [];
        rows_b.push([sqlitew_int(1),
            sqlitew_text(&"one")]);
        ok = ok && sqlitew_insert_many(&mut db, &"a", rows).ok
            && sqlitew_insert_many(
                &mut db, &"my table", rows_b).ok
            && sqlitew_create_view(&mut db,
                &"CREATE VIEW good AS SELECT msg FROM a")
            && sqlitew_create_view(&mut db,
                &"CREATE VIEW quoted AS SELECT msg FROM \"my table\"")
            && sqlitew_create_view(&mut db,
                &"CREATE VIEW broken AS SELECT msg FROM missing_table_xyz")
            && sqlitew_create_table(&mut db, &"out",
                cols_id_msg(), sqlitew_copy_strings(&pk));
        var trig_cols: List<SqliteWColumn> = [];
        trig_cols.push(sqlitew_column(&"id", &"INTEGER"));
        ok = ok && sqlitew_create_table(&mut db, &"trig",
                trig_cols, sqlitew_copy_strings(&pk))
            && sqlitew_create_trigger(&mut db,
                &"CREATE TRIGGER go AFTER INSERT ON trig BEGIN INSERT INTO out VALUES (1, (SELECT msg FROM good)); INSERT INTO out VALUES (2, (SELECT msg FROM quoted)); END");
        println("snapshot_setup=" + to_string(ok));
        println("snapshot_setup_error=" + db.error);
        let r = sqlitew_insert_cols(&mut db, &"trig",
            ["id"], [sqlitew_int(1)]);
        println("snapshot_fire_ok=" + to_string(r.ok));
        println("snapshot_fire_error=" + r.error);
        println("close_ok="
            + to_string(sqlitew_close(&mut db)));
        return 0;
    }
    if &mode == &"incremental" {
        var db = sqlitew_create(&path, 4096);
        var pk: List<String> = ["id"];
        var ok = db.ok && sqlitew_create_table(
            &mut db, &"t", cols_id_msg(), pk);
        var rows: List<List<SqliteValue>> = [];
        var i = 1;
        while i <= 2000 {
            rows.push([sqlitew_int(i),
                sqlitew_text(&repeat_x(200))]);
            i = i + 1;
        }
        ok = ok && sqlitew_insert_many(&mut db, &"t", rows).ok;
        println("bulk_pages="
            + to_string(sqlitew_last_persist_pages(&db)));
        let r = sqlitew_update_where(&mut db, &"t",
            &"id", DB_OP_EQ, sqlitew_int(1000),
            ["msg"], [sqlitew_text(&"changed")]);
        println("update_ok=" + to_string(ok && r.ok));
        println("update_pages="
            + to_string(sqlitew_last_persist_pages(&db)));
        println("update_bytes="
            + to_string(sqlitew_last_persist_bytes(&db)));
        // WAL checkpoint changed pages only.
        println("wal_ok=" + to_string(
            sqlitew_set_journal_mode(&mut db, &"WAL")));
        let r2 = sqlitew_update_where(&mut db, &"t",
            &"id", DB_OP_EQ, sqlitew_int(1001),
            ["msg"], [sqlitew_text(&"wal-changed")]);
        println("wal_update_ok=" + to_string(r2.ok));
        let ckpt = sqlitew_wal_checkpoint_mode(
            &mut db, &"FULL");
        println("ckpt_busy=" + to_string(ckpt.busy));
        println("ckpt_error=" + ckpt.error);
        println("ckpt_pages="
            + to_string(sqlitew_last_persist_pages(&db)));
        println("close_ok="
            + to_string(sqlitew_close(&mut db)));
        return 0;
    }
    if &mode == &"reader_hold" {
        var db = sqlitew_open_reader(&path, 5000);
        println("reader_ok=" + to_string(db.ok));
        println("reader_error=" + db.error);
        println("reader_slot="
            + to_string(sqlitew_reader_slot(&db)));
        if !db.ok {
            return 1;
        }
        sleep_ms(parse_num28(&arg(3)));
        println("close_ok="
            + to_string(sqlitew_close(&mut db)));
        return 0;
    }
    if &mode == &"busy_insert" {
        let started_open = time_ms();
        var db = sqlitew_open_busy(
            &path, parse_num28(&arg(4)));
        if !db.ok {
            println("open_ok=false error=" + db.error);
            println("elapsed_ms="
                + to_string(time_ms() - started_open));
            return 1;
        }
        let started = started_open;
        let r = sqlitew_insert_cols(&mut db, &"t",
            ["v"], [sqlitew_text(&arg(3))]);
        println("insert_ok=" + to_string(r.ok));
        println("insert_error=" + r.error);
        println("elapsed_ms="
            + to_string(time_ms() - started));
        return if r.ok { 0 } else { 1 };
    }
    if &mode == &"be_commit" {
        var db = sqlitew_open(&path);
        if !db.ok {
            println("open_ok=false error=" + db.error);
            return 1;
        }
        let r = sqlitew_insert_cols(&mut db, &"t",
            ["v"], [sqlitew_text(&"be-row")]);
        println("insert_ok=" + to_string(r.ok));
        println("insert_error=" + r.error);
        // No close: closing may remove -wal/-shm; the
        // check inspects the index bytes first.
        return if r.ok { 0 } else { 1 };
    }
    println("error=unknown mode");
    return 1;
}
'''


def sqlite_misc_checks():
    exe = build(imp("sqlite_write.yev") + SQLITE_MISC_YEV,
                "sqlite28")

    path = TMP / "cte.db"
    result = run(exe, [path, "cte"], timeout=600)
    out = kv(result.stdout)
    check(result.returncode == 0
          and out.get("cte_setup") == "true"
          and out.get("cte_default_limit") == "0"
          and out.get("cte_unlimited_ok") == "true"
          and out.get("cte_capped_ok") == "false"
          and "10" in out.get("cte_capped_error", "")
          and out.get("cte_negative_ok") == "false",
          "recursive CTE unlimited default + opt-in cap",
          result.stdout + result.stderr)
    conn = sqlite3.connect(str(path))
    check(conn.execute(
        "SELECT msg FROM out ORDER BY id").fetchall()
        == [("2000",)]
        and conn.execute(
            "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL"
            " SELECT n+1 FROM t WHERE n<2000)"
            " SELECT max(n) FROM t").fetchone()[0] == 2000,
        "recursive CTE value matches python sqlite3")
    conn.close()

    path = TMP / "snapshot.db"
    result = run(exe, [path, "snapshot"], timeout=600)
    out = kv(result.stdout)
    check(result.returncode == 0
          and out.get("snapshot_setup") == "true"
          and out.get("snapshot_fire_ok") == "true",
          "demand-driven snapshot ignores broken "
          "unreferenced view", result.stdout
          + result.stderr)
    conn = sqlite3.connect(str(path))
    check(conn.execute(
        "SELECT msg FROM out ORDER BY id").fetchall()
        == [("one",), ("one",)],
        "snapshot referenced + quoted-identifier views")
    conn.close()

    path = TMP / "incremental.db"
    result = run(exe, [path, "incremental"], timeout=600)
    out = kv(result.stdout)
    file_pages = path.stat().st_size // 4096
    check(result.returncode == 0
          and out.get("update_ok") == "true"
          and 0 < int(out.get("update_pages", "9999")) <= 8
          and int(out.get("update_pages", "9999"))
          < file_pages // 4
          and out.get("wal_ok") == "true"
          and out.get("ckpt_busy") == "0"
          and 0 < int(out.get("ckpt_pages", "9999")) <= 8,
          "changed-page persist + WAL checkpoint "
          f"(file {file_pages} pages)",
          result.stdout + result.stderr)
    conn = sqlite3.connect(str(path))
    check(conn.execute(
        "SELECT msg FROM t WHERE id=1000").fetchone()[0]
        == "changed"
        and conn.execute(
            "SELECT msg FROM t WHERE id=1001")
        .fetchone()[0] == "wal-changed"
        and conn.execute(
            "PRAGMA integrity_check").fetchone()[0]
        == "ok",
        "incremental persist data + integrity")
    conn.close()

    # Reader handle auto-registers its read mark: a
    # foreign TRUNCATE checkpoint is busy while held.
    path = TMP / "reader.db"
    conn = sqlite3.connect(str(path), timeout=0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t(v TEXT)")
    conn.execute("INSERT INTO t VALUES('a')")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    proc = subprocess.Popen(
        [str(exe), str(path), "reader_hold", "4000"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    time.sleep(1.5)
    conn.execute("INSERT INTO t VALUES('b')")
    conn.commit()
    busy = conn.execute(
        "PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    check(busy is not None and busy[0] == 1,
          "reader handle mark blocks foreign TRUNCATE",
          repr(busy))
    out_text, _ = proc.communicate(timeout=60)
    check("reader_ok=true" in out_text
          and "reader_slot=" in out_text
          and "reader_slot=-1" not in out_text,
          "reader handle registered a slot", out_text)
    done = conn.execute(
        "PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    check(done is not None and done[0] == 0,
          "TRUNCATE succeeds after reader close",
          repr(done))
    conn.close()

    # Writer flock busy-timeout retry.
    path = TMP / "busy.db"
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE t(v TEXT)")
    conn.commit()
    conn.close()
    lock_path = Path(str(path) + "-yevlock")
    lock_file = open(lock_path, "a+")
    fcntl.flock(lock_file, fcntl.LOCK_EX)
    result = run(exe, [path, "busy_insert", "nope", "0"],
                 timeout=120)
    check("insert_ok=false" in result.stdout
          or "open_ok=false" in result.stdout,
          "writer flock zero timeout refuses",
          result.stdout + result.stderr)
    proc = subprocess.Popen(
        [str(exe), str(path), "busy_insert", "waited",
         "8000"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    time.sleep(1.2)
    fcntl.flock(lock_file, fcntl.LOCK_UN)
    lock_file.close()
    out_text, _ = proc.communicate(timeout=60)
    got = kv(out_text)
    check(got.get("insert_ok") == "true"
          and int(got.get("elapsed_ms", "0")) >= 800,
          "writer flock busy-timeout waits then succeeds",
          out_text)
    conn = sqlite3.connect(str(path))
    check(conn.execute("SELECT v FROM t").fetchall()
          == [("waited",)], "busy-timeout row visible")
    conn.close()

    # Big-endian wal-index maintained in place: build a
    # WAL database, copy db/-wal/-shm while live, byte-
    # swap the index to big-endian (foreign-file-state
    # fixture; this machine's SQLite is little-endian),
    # then YEV commits into it and the index must stay
    # big-endian with the new frame indexed.
    src = TMP / "be_src.db"
    conn = sqlite3.connect(str(src))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t(v TEXT)")
    conn.execute("INSERT INTO t VALUES('seed')")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("INSERT INTO t VALUES('wal-row')")
    conn.commit()
    path = TMP / "be.db"
    for suffix in ("", "-wal", "-shm"):
        shutil.copyfile(str(src) + suffix,
                        str(path) + suffix)
    conn.close()

    def wal_checksum(data, big_endian, s1=0, s2=0):
        for i in range(0, len(data), 8):
            fmt = ">II" if big_endian else "<II"
            x, y = struct.unpack_from(fmt, data, i)
            s1 = (s1 + x + s2) & 0xFFFFFFFF
            s2 = (s2 + y + s1) & 0xFFFFFFFF
        return s1, s2

    shm = bytearray(Path(str(path) + "-shm").read_bytes())
    mx_frame = struct.unpack_from("<I", shm, 16)[0]
    check(mx_frame >= 1, "be fixture has WAL frames",
          str(mx_frame))
    # Header copies at 0 and 48 (48 bytes each): swap
    # u32 fields except the isInit/bigFileCkpt/szPage
    # bytes at 12..15 (szPage u16 at 14), recompute the
    # header checksum in big-endian.
    for base in (0, 48):
        for off in (0, 4, 8, 16, 20, 24, 28, 32, 36):
            value = struct.unpack_from(
                "<I", shm, base + off)[0]
            struct.pack_into(">I", shm, base + off, value)
        sz_page = struct.unpack_from(
            "<H", shm, base + 14)[0]
        struct.pack_into(">H", shm, base + 14, sz_page)
        s1, s2 = wal_checksum(
            bytes(shm[base:base + 40]), True)
        struct.pack_into(">II", shm, base + 40, s1, s2)
    # Marks at 96..119 and the u32 mirror at 128.
    for off in range(96, 120, 4):
        value = struct.unpack_from("<I", shm, off)[0]
        struct.pack_into(">I", shm, off, value)
    value = struct.unpack_from("<I", shm, 128)[0]
    struct.pack_into(">I", shm, 128, value)
    # aPgno u32 at 136, aHash u16 at 16384 (region 0).
    for i in range(mx_frame):
        off = 136 + 4 * i
        value = struct.unpack_from("<I", shm, off)[0]
        struct.pack_into(">I", shm, off, value)
    for i in range(8192):
        off = 16384 + 2 * i
        value = struct.unpack_from("<H", shm, off)[0]
        if value:
            struct.pack_into(">H", shm, off, value)
    Path(str(path) + "-shm").write_bytes(bytes(shm))

    result = run(exe, [path, "be_commit"], timeout=300)
    check(result.returncode == 0
          and "insert_ok=true" in result.stdout,
          "yev commits into big-endian wal-index",
          result.stdout + result.stderr)
    shm = Path(str(path) + "-shm").read_bytes()
    version_be = struct.unpack_from(">I", shm, 0)[0]
    mx_after = struct.unpack_from(">I", shm, 16)[0]
    ck_stored = struct.unpack_from(">II", shm, 40)
    ck_want = wal_checksum(shm[0:40], True)
    check(version_be == 3007000
          and mx_after > mx_frame
          and ck_stored == ck_want,
          "wal-index stayed big-endian, header checksum "
          f"valid (mx {mx_frame}->{mx_after})",
          f"version={version_be} ck={ck_stored}/{ck_want}")
    # SQLite (little-endian) recovers/rebuilds as needed
    # and sees every row.
    conn = sqlite3.connect(str(path))
    rows = [r[0] for r in conn.execute(
        "SELECT v FROM t ORDER BY rowid")]
    check(rows == ["seed", "wal-row", "be-row"]
          and conn.execute(
              "PRAGMA integrity_check").fetchone()[0]
          == "ok",
          "sqlite reads DB after BE-index YEV commit",
          repr(rows))
    conn.close()


# ------------------------------------------------------------ TURN + hole punch

TURN_YEV = r'''
fn parse_num28(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn main() -> Int {
    let port = parse_num28(&arg(1));
    let peer_port = parse_num28(&arg(2));
    var transport = game_net_udp_bind(0);
    let tid = "turntid12345";
    let alloc = game_turn_allocate(&mut transport,
        &"127.0.0.1", port, &"turn-user", &"turn-pass",
        600, &tid, 2000, 3);
    println("alloc_ok=" + to_string(alloc.ok));
    println("alloc_error=" + alloc.error);
    println("relayed=" + alloc.relayed_host + ":"
        + to_string(alloc.relayed_port));
    println("mapped=" + alloc.mapped_host + ":"
        + to_string(alloc.mapped_port));
    println("lifetime=" + to_string(alloc.lifetime));
    println("realm=" + alloc.realm);
    if !alloc.ok {
        return 1;
    }
    var r = game_turn_create_permission(&transport,
        &alloc, &"turn-pass", &"127.0.0.1", peer_port,
        &"turntid12346", 2000, 3);
    println("permission_ok=" + to_string(r.ok));
    println("permission_error=" + r.error);
    println("send_indication=" + to_string(
        game_turn_send_indication(&transport,
            &"127.0.0.1", peer_port, &"hello-peer",
            &"turntid12347")));
    r = game_turn_recv(&transport, 5000);
    println("data_ok=" + to_string(r.ok));
    println("data_error=" + r.error);
    println("data_peer=" + r.peer_host + ":"
        + to_string(r.peer_port));
    println("data=" + r.data);
    r = game_turn_channel_bind(&transport, &alloc,
        &"turn-pass", 16384, &"127.0.0.1", peer_port,
        &"turntid12348", 2000, 3);
    println("channel_bind_ok=" + to_string(r.ok));
    println("channel_bind_error=" + r.error);
    println("send_channel=" + to_string(
        game_turn_send_channel(&transport, 16384,
            &"via-channel")));
    r = game_turn_recv(&transport, 5000);
    println("channel_ok=" + to_string(r.ok));
    println("channel=" + to_string(r.channel));
    println("channel_data=" + r.data);
    r = game_turn_refresh(&transport, &alloc,
        &"turn-pass", 600, &"turntid12349", 2000, 3);
    println("refresh_ok=" + to_string(r.ok));
    println("refresh_lifetime=" + to_string(r.lifetime));
    r = game_turn_refresh(&transport, &alloc,
        &"turn-pass", 0, &"turntid12350", 2000, 3);
    println("delete_ok=" + to_string(r.ok));
    println("delete_lifetime=" + to_string(r.lifetime));
    return 0;
}
'''

PUNCH_YEV = r'''
fn parse_num28(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn main() -> Int {
    // punch <bind_port> <peer_port> <token>
    // candidates <bind_port> <dead_port> <peer_port>
    let mode = arg(1);
    var transport = game_net_udp_bind(
        parse_num28(&arg(2)));
    println("local_port="
        + to_string(transport.local_port));
    var result = game_punch_error(&"not run");
    if &mode == &"punch" {
        result = game_hole_punch(&mut transport,
            &"127.0.0.1", parse_num28(&arg(3)), &arg(4),
            200, 25);
    } else if &mode == &"candidates" {
        var hosts: List<String> = ["127.0.0.1",
            "127.0.0.1"];
        var ports: List<Int> = [parse_num28(&arg(3)),
            parse_num28(&arg(4))];
        result = game_hole_punch_candidates(
            &mut transport, &hosts, &ports, &arg(5),
            200, 25);
    } else if &mode == &"timeout" {
        result = game_hole_punch(&mut transport,
            &"127.0.0.1", parse_num28(&arg(3)), &arg(4),
            100, 3);
    }
    println("punch_ok=" + to_string(result.ok));
    println("punch_error=" + result.error);
    println("peer=" + result.peer_host + ":"
        + to_string(result.peer_port));
    println("rounds=" + to_string(result.rounds));
    println("probes=" + to_string(result.probes_sent));
    return if result.ok { 0 } else { 1 };
}
'''


def turn_msg_type(method, msg_class):
    return ((method & 15) + ((msg_class & 1) << 4)
            + ((method & 112) << 1)
            + ((msg_class & 2) << 7)
            + ((method & 3968) << 2))


def turn_attr(attr_type, value):
    pad = (-len(value)) % 4
    return (struct.pack(">HH", attr_type, len(value))
            + value + b"\0" * pad)


def turn_xor_addr(host, port, tid):
    cookie = 0x2112A442
    ip = struct.unpack(">I", socket.inet_aton(host))[0]
    return (b"\0\x01"
            + struct.pack(">H", port ^ (cookie >> 16))
            + struct.pack(">I", ip ^ cookie))


def turn_build(method, msg_class, tid, attrs, key=None):
    body = b"".join(attrs)
    if key is not None:
        length = len(body) + 24
        header = struct.pack(
            ">HHI", turn_msg_type(method, msg_class),
            length, 0x2112A442) + tid
        mac = hmac.new(key, header + body,
                       hashlib.sha1).digest()
        body += turn_attr(8, mac)
    length = len(body) + 8
    header = struct.pack(
        ">HHI", turn_msg_type(method, msg_class), length,
        0x2112A442) + tid
    import binascii
    crc = (binascii.crc32(header + body) & 0xFFFFFFFF) \
        ^ 0x5354554E
    body += turn_attr(0x8028, struct.pack(">I", crc))
    return header + body


def turn_parse(data):
    msg_type, length, cookie = struct.unpack_from(
        ">HHI", data, 0)
    tid = data[8:20]
    attrs = {}
    order = []
    pos = 20
    end = 20 + length
    while pos + 4 <= end:
        attr_type, attr_len = struct.unpack_from(
            ">HH", data, pos)
        value = data[pos + 4:pos + 4 + attr_len]
        attrs.setdefault(attr_type, []).append(
            (pos, value))
        order.append(attr_type)
        pos += 4 + ((attr_len + 3) // 4) * 4
    return msg_type, tid, attrs, order


def turn_unxor(value):
    cookie = 0x2112A442
    port = struct.unpack_from(">H", value, 2)[0] \
        ^ (cookie >> 16)
    ip = struct.unpack_from(">I", value, 4)[0] ^ cookie
    return socket.inet_ntoa(struct.pack(">I", ip)), port


class TurnServer(threading.Thread):
    """From-spec TURN server on loopback. Explicit-
    destination sendto() is EPERM in this sandbox, so
    every socket here sends connected (as the STUN
    check in closure20_b does): server->client,
    relay->peer, peer->relay."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET,
                                  socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.relay = socket.socket(socket.AF_INET,
                                   socket.SOCK_DGRAM)
        self.relay.bind(("127.0.0.1", 0))
        self.relay_port = self.relay.getsockname()[1]
        self.peer = socket.socket(socket.AF_INET,
                                  socket.SOCK_DGRAM)
        self.peer.bind(("127.0.0.1", 0))
        self.peer_port = self.peer.getsockname()[1]
        self.key = hashlib.md5(
            b"turn-user:yev.test:turn-pass").digest()
        self.seen = []
        self.mi_ok = []
        self.client = None
        self.relay_connected = False
        self.peer_connected = False
        self.stop_flag = False

    def verify_mi(self, data, attrs):
        if 8 not in attrs:
            return False
        pos, mac = attrs[8][0]
        header = bytearray(data[:20])
        struct.pack_into(">H", header, 2, pos - 20 + 24)
        want = hmac.new(self.key,
                        bytes(header) + data[20:pos],
                        hashlib.sha1).digest()
        return hmac.compare_digest(mac, want)

    def run(self):
        import select
        socks = [self.sock, self.relay, self.peer]
        while not self.stop_flag:
            ready, _, _ = select.select(socks, [], [], 0.2)
            for sock in ready:
                try:
                    data, addr = sock.recvfrom(65535)
                except OSError:
                    return
                if sock is self.peer:
                    # External peer: record and reply to
                    # the relayed address.
                    self.seen.append(("peer", data))
                    if not self.peer_connected:
                        self.peer.connect(
                            ("127.0.0.1",
                             self.relay_port))
                        self.peer_connected = True
                    if data == b"hello-peer":
                        self.peer.send(b"reply-data")
                    elif data == b"via-channel":
                        self.peer.send(b"reply-channel")
                    continue
                if sock is self.relay:
                    # Peer reply arriving at the relay:
                    # forward to the client as a Data
                    # indication or ChannelData.
                    if self.client is None:
                        continue
                    if data == b"reply-data":
                        tid = b"servertid123"
                        msg = turn_build(7, 1, tid, [
                            turn_attr(18, turn_xor_addr(
                                "127.0.0.1",
                                self.peer_port, tid)),
                            turn_attr(19, data)])
                        self.sock.send(msg)
                    elif data == b"reply-channel":
                        self.sock.send(
                            struct.pack(">HH", 16384,
                                        len(data)) + data)
                    continue
                # Client -> server.
                if len(data) >= 4 and 16384 <= \
                        struct.unpack_from(
                            ">H", data, 0)[0] <= 32767:
                    length = struct.unpack_from(
                        ">H", data, 2)[0]
                    self.seen.append(
                        ("channel", data[4:4 + length]))
                    if not self.relay_connected:
                        self.relay.connect(
                            ("127.0.0.1",
                             self.peer_port))
                        self.relay_connected = True
                    self.relay.send(data[4:4 + length])
                    continue
                msg_type, tid, attrs, order = \
                    turn_parse(data)
                method = (msg_type & 15) \
                    + ((msg_type >> 1) & 112) \
                    + ((msg_type >> 2) & 3968)
                msg_class = ((msg_type >> 4) & 1) \
                    + ((msg_type >> 7) & 2)
                if self.client is None:
                    self.client = addr
                    self.sock.connect(addr)
                self.seen.append((method, msg_class))
                authed = 6 in attrs
                if authed:
                    self.mi_ok.append(
                        self.verify_mi(data, attrs))
                if method == 3 and not authed:
                    error = b"\0\0\x04\x01Unauthorized"
                    self.sock.send(turn_build(3, 3, tid, [
                        turn_attr(9, error),
                        turn_attr(20, b"yev.test"),
                        turn_attr(21, b"nonce123")]))
                elif method == 3:
                    self.sock.send(turn_build(3, 2, tid, [
                        turn_attr(22, turn_xor_addr(
                            "127.0.0.1", self.relay_port,
                            tid)),
                        turn_attr(32, turn_xor_addr(
                            addr[0], addr[1], tid)),
                        turn_attr(13,
                                  struct.pack(">I", 600))],
                        key=self.key))
                elif method == 8:
                    host, port = turn_unxor(attrs[18][0][1])
                    self.seen.append(
                        ("permission", host, port))
                    self.sock.send(turn_build(
                        8, 2, tid, [], key=self.key))
                elif method == 6:
                    host, port = turn_unxor(attrs[18][0][1])
                    payload = attrs[19][0][1]
                    self.seen.append(
                        ("send", host, port, payload))
                    if not self.relay_connected:
                        self.relay.connect((host, port))
                        self.relay_connected = True
                    self.relay.send(payload)
                elif method == 9:
                    channel = struct.unpack_from(
                        ">H", attrs[12][0][1], 0)[0]
                    host, port = turn_unxor(attrs[18][0][1])
                    self.seen.append(
                        ("bind", channel, host, port))
                    self.sock.send(turn_build(
                        9, 2, tid, [], key=self.key))
                elif method == 4:
                    lifetime = struct.unpack(
                        ">I", attrs[13][0][1])[0]
                    self.seen.append(
                        ("refresh", lifetime))
                    self.sock.send(turn_build(4, 2, tid, [
                        turn_attr(13, struct.pack(
                            ">I", lifetime))],
                        key=self.key))


def turn_punch_checks():
    server = TurnServer()
    server.start()
    exe = build(imp("game.yev") + TURN_YEV, "turn28")
    result = run(exe, [server.port, server.peer_port],
                 timeout=120)
    out = kv(result.stdout)
    check(result.returncode == 0
          and out.get("alloc_ok") == "true"
          and out.get("relayed")
          == f"127.0.0.1:{server.relay_port}"
          and out.get("lifetime") == "600"
          and out.get("realm") == "yev.test"
          and out.get("permission_ok") == "true"
          and out.get("send_indication") == "true"
          and out.get("data") == "reply-data"
          and out.get("channel_bind_ok") == "true"
          and out.get("send_channel") == "true"
          and out.get("channel") == "16384"
          and out.get("channel_data") == "reply-channel"
          and out.get("refresh_ok") == "true"
          and out.get("delete_ok") == "true"
          and out.get("delete_lifetime") == "0",
          "TURN allocate/permission/send/data/channel/"
          "refresh/delete live loopback",
          result.stdout + result.stderr)
    check(server.mi_ok and all(server.mi_ok),
          "TURN MESSAGE-INTEGRITY verified by server",
          repr(server.mi_ok))
    check(("send", "127.0.0.1", server.peer_port,
           b"hello-peer") in server.seen
          and ("channel", b"via-channel") in server.seen
          and ("refresh", 0) in server.seen,
          "TURN server saw send/channel/delete",
          repr(server.seen))
    server.stop_flag = True

    exe = build(imp("game.yev") + PUNCH_YEV, "punch28")
    port_a, port_b = free_port(), free_port()
    proc_a = subprocess.Popen(
        [str(exe), "punch", str(port_a), str(port_b),
         "tok-28"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    proc_b = subprocess.Popen(
        [str(exe), "punch", str(port_b), str(port_a),
         "tok-28"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    out_a, _ = proc_a.communicate(timeout=60)
    out_b, _ = proc_b.communicate(timeout=60)
    check("punch_ok=true" in out_a
          and f"peer=127.0.0.1:{port_b}" in out_a
          and "punch_ok=true" in out_b
          and f"peer=127.0.0.1:{port_a}" in out_b,
          "hole punch simultaneous both directions",
          out_a + out_b)

    # Candidates: first dead, second answers (python
    # peer also sends a wrong-token datagram first).
    peer = socket.socket(socket.AF_INET,
                         socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer_port = peer.getsockname()[1]
    bind_port = free_port()
    dead_port = free_port()
    proc = subprocess.Popen(
        [str(exe), "candidates", str(bind_port),
         str(dead_port), str(peer_port), "tok-29"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    peer.settimeout(10)
    data, addr = peer.recvfrom(4096)
    peer.connect(addr)
    peer.send(b"YEVPUNCH1 wrong-token 0")
    time.sleep(0.3)
    peer.send(b"YEVPUNCH1-ACK tok-29 0")
    out_text, _ = proc.communicate(timeout=60)
    check(data.startswith(b"YEVPUNCH1 tok-29")
          and "punch_ok=true" in out_text
          and f"peer=127.0.0.1:{peer_port}" in out_text,
          "hole punch candidates + wrong token ignored",
          out_text)
    peer.close()

    result = run(exe, ["timeout", free_port(),
                       free_port(), "tok-30"], timeout=60)
    check(result.returncode != 0
          and "punch_ok=false" in result.stdout
          and "timed out" in result.stdout,
          "hole punch timeout named",
          result.stdout + result.stderr)


# ------------------------------------------------------------ MQTT clustering

CLUSTER_YEV = r'''
fn parse_num28(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn node_config(id: &String, peer1: Int, peer2: Int)
        -> MqttBrokerConfig {
    var config = mqtt_broker_config();
    config.sys_interval_ms = 0;
    config.cluster_node_id = id.slice(0, id.len());
    config.cluster_peers.push(
        "127.0.0.1:" + to_string(peer1));
    config.cluster_peers.push(
        "127.0.0.1:" + to_string(peer2));
    return config;
}
fn connect_client(port: Int, id: &String)
        -> Mqtt5ConnectResult {
    return mqtt5_connect(&"127.0.0.1", port,
        &mqtt5_connect_options(id));
}
fn try_recv(conn: &mut Mqtt5Conn, wait_ms: Int)
        -> Mqtt5RecvResult {
    if conn.inbox.len() == 0
            && sock_poll(conn.fd, 1, wait_ms) == 0 {
        return Mqtt5RecvResult {
            ok: false, error: "timeout",
            message: mqtt5_empty_message()
        };
    }
    return mqtt5_recv_message(conn);
}
fn main() -> Int {
    let p1 = parse_num28(&arg(1));
    let p2 = parse_num28(&arg(2));
    let p3 = parse_num28(&arg(3));
    let cfg1 = node_config(&"node-a", p2, p3);
    spawn(|| -> Int {
        return mqtt_broker_serve(p1, &cfg1);
    });
    let cfg2 = node_config(&"node-b", p1, p3);
    spawn(|| -> Int {
        return mqtt_broker_serve(p2, &cfg2);
    });
    let cfg3 = node_config(&"node-c", p1, p2);
    spawn(|| -> Int {
        return mqtt_broker_serve(p3, &cfg3);
    });
    sleep_ms(4000);

    var sub_b = connect_client(p2, &"sub-b");
    var sub_c = connect_client(p3, &"sub-c");
    println("subs_ok=" + to_string(
        sub_b.ok && sub_c.ok));
    mqtt5_subscribe(&mut sub_b.conn, &"cluster/test", 1);
    mqtt5_subscribe(&mut sub_c.conn, &"cluster/test", 1);
    sleep_ms(500);
    var pub_a = connect_client(p1, &"pub-a");
    println("pub_ok=" + to_string(pub_a.ok));
    mqtt5_publish_simple(&mut pub_a.conn,
        &"cluster/test", &"hello-cluster", 1, false);
    var got_b = try_recv(&mut sub_b.conn, 5000);
    var got_c = try_recv(&mut sub_c.conn, 5000);
    println("got_b=" + got_b.message.topic + "="
        + got_b.message.payload);
    println("got_c=" + got_c.message.topic + "="
        + got_c.message.payload);
    let dup_b = try_recv(&mut sub_b.conn, 700);
    let dup_c = try_recv(&mut sub_c.conn, 700);
    println("dup_b=" + to_string(dup_b.ok));
    println("dup_c=" + to_string(dup_c.ok));

    // Retained replicates; clearing replicates too.
    mqtt5_publish_simple(&mut pub_a.conn,
        &"cluster/retained", &"R1", 1, true);
    sleep_ms(1000);
    var sub_ret = connect_client(p3, &"sub-ret");
    mqtt5_subscribe(&mut sub_ret.conn,
        &"cluster/retained", 1);
    let got_ret = try_recv(&mut sub_ret.conn, 5000);
    println("retained=" + got_ret.message.payload);
    mqtt5_publish_simple(&mut pub_a.conn,
        &"cluster/retained", &"", 1, true);
    sleep_ms(1000);
    var sub_ret2 = connect_client(p2, &"sub-ret2");
    mqtt5_subscribe(&mut sub_ret2.conn,
        &"cluster/retained", 1);
    let got_ret2 = try_recv(&mut sub_ret2.conn, 900);
    println("retained_cleared="
        + to_string(!got_ret2.ok));

    // Persistent session resumes on another node with
    // its offline queue.
    var sess_opts = mqtt5_connect_options(&"sess-1");
    sess_opts.clean_start = false;
    sess_opts.session_expiry = 3600;
    var sess = mqtt5_connect(&"127.0.0.1", p1,
        &sess_opts);
    println("sess_ok=" + to_string(sess.ok));
    mqtt5_subscribe(&mut sess.conn, &"cluster/off", 1);
    sleep_ms(700);
    mqtt5_disconnect(&mut sess.conn);
    sleep_ms(700);
    var pub_b = connect_client(p2, &"pub-b");
    mqtt5_publish_simple(&mut pub_b.conn,
        &"cluster/off", &"offline-1", 1, false);
    sleep_ms(1500);
    var sess2_opts = mqtt5_connect_options(&"sess-1");
    sess2_opts.clean_start = false;
    sess2_opts.session_expiry = 3600;
    var sess2 = mqtt5_connect(&"127.0.0.1", p2,
        &sess2_opts);
    println("sess_resume_ok=" + to_string(sess2.ok));
    println("sess_present="
        + to_string(sess2.conn.session_present));
    let got_off = try_recv(&mut sess2.conn, 5000);
    println("offline=" + got_off.message.topic + "="
        + got_off.message.payload);
    let dup_off = try_recv(&mut sess2.conn, 700);
    println("offline_dup=" + to_string(dup_off.ok));

    // Takeover: same client id on node B disconnects
    // the live connection on node A.
    var take_a = connect_client(p1, &"take-1");
    mqtt5_subscribe(&mut take_a.conn, &"cluster/take", 1);
    sleep_ms(500);
    var take_b = connect_client(p2, &"take-1");
    println("take_b_ok=" + to_string(take_b.ok));
    let kicked = try_recv(&mut take_a.conn, 5000);
    println("take_kicked_ok=" + to_string(kicked.ok));
    println("take_kicked_error=" + kicked.error);
    println("take_reason="
        + to_string(take_a.conn.server_disconnect_reason));
    sleep_ms(500);
    return 0;
}
'''


def cluster_checks():
    exe = build(imp("mqtt_broker.yev") + CLUSTER_YEV,
                "cluster28")
    result = run(exe, [free_port(), free_port(),
                       free_port()], timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "cluster program runs",
          out[-3000:])
    markers(out, [
        "subs_ok=true", "pub_ok=true",
        "got_b=cluster/test=hello-cluster",
        "got_c=cluster/test=hello-cluster",
        "dup_b=false", "dup_c=false",
        "retained=R1", "retained_cleared=true",
        "sess_ok=true", "sess_resume_ok=true",
        "sess_present=true",
        "offline=cluster/off=offline-1",
        "offline_dup=false", "take_b_ok=true",
        "take_kicked_ok=false",
    ], "cluster")
    check("take_reason=142" in out
          or "taken" in out.lower()
          or "disconnect" in out.lower(),
          "cluster takeover disconnect reason", out[-2000:])


# ------------------------------------------------------------ bridge PLUS auto

BRIDGE_YEV = r'''
fn parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return value;
}
fn read(path: &String) -> String {
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    let local_port = parse_port(&arg(1));
    let remote_port = parse_port(&arg(2));
    let ca = read(&arg(3));
    let chain = read(&arg(4));
    let key = read(&arg(5));
    // Validation: PLUS + TLS + empty binding is the
    // auto-derive shape now.
    var probe = mqtt_bridge_config(&"probe",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    probe.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    probe.has_remote_credentials = true;
    probe.remote_username = "bridge-user";
    probe.remote_password = "bridge-pass";
    probe.remote_auth_method = "SCRAM-SHA-256-PLUS";
    println("validate_no_tls=["
        + mqtt_bridge_validate(&probe) + "]");
    probe.remote_tls_ca_pem = ca.slice(0, ca.len());
    println("validate_auto_binding=["
        + mqtt_bridge_validate(&probe) + "]");
    probe.remote_auth_method = "SCRAM-SHA-256";
    probe.remote_scram_channel_binding_data = "hash";
    println("validate_binding_without_plus=["
        + mqtt_bridge_validate(&probe) + "]");

    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        return mqtt_broker_serve(local_port, &config);
    });
    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        config.scram_verifiers.push(
            mqtt_scram_verifier(
                &"bridge-user", &"bridge-pass",
                &"fedcba9876543210", 4096));
        config.scram_verifiers.push(
            mqtt_scram_verifier(
                &"remote-user", &"remote-pass",
                &"0123456789abcdef", 4096));
        // No operator binding: broker auto-derives
        // from its serving certificate.
        var tls_config = tls_server_config(
            &chain, &key, &"mqtt");
        return mqtt_broker_serve_tls(
            remote_port, &config, &tls_config);
    });
    sleep_ms(3000);
    var bridge = mqtt_bridge_config(&"live28",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.has_remote_credentials = true;
    bridge.remote_username = "bridge-user";
    bridge.remote_password = "bridge-pass";
    bridge.remote_auth_method = "SCRAM-SHA-256-PLUS";
    bridge.remote_tls_ca_pem = ca.slice(0, ca.len());
    bridge.remote_tls_server_name = "localhost";
    // remote_scram_channel_binding_data stays empty:
    // derived from the presented certificate.
    bridge.reconnect_attempts = 20;
    bridge.base_delay_ms = 500;
    bridge.max_delay_ms = 2000;
    println("bridge_validate=["
        + mqtt_bridge_validate(&bridge) + "]");
    let bridge_cfg = mqtt_bridge_clone_config(&bridge);
    spawn(|| -> Int {
        let stats = mqtt_bridge_run_n(
            &bridge_cfg, 2, 60000);
        println("bridge_stats ok=" + to_string(stats.ok)
            + " in=" + to_string(stats.forwarded_in)
            + " out=" + to_string(stats.forwarded_out)
            + " err=" + stats.error);
        return 0;
    });
    sleep_ms(6000);
    var local = mqtt5_connect(
        &"127.0.0.1", local_port,
        &mqtt5_connect_options(&"check-local28"));
    println("local_ok " + to_string(local.ok)
        + " err=" + local.error);
    mqtt5_subscribe(&mut local.conn, &"local/hum", 1);
    // Plain SCRAM over TLS still works beside PLUS.
    var remote_opts = mqtt5_connect_options(
        &"check-remote28");
    remote_opts.username = "remote-user";
    remote_opts.password = "remote-pass";
    remote_opts.has_password = true;
    remote_opts.auth_method = "SCRAM-SHA-256";
    let bare = mqtt_scram_client_first_bare(
        &"remote-user", &"bridgeClientNonce28");
    remote_opts.auth_data = "n,," + bare;
    remote_opts.has_auth_data = true;
    var tls_client = tls_client_config(&ca, &"mqtt");
    var remote = mqtt5_connect_tls_with_auth(
        &"127.0.0.1", remote_port, &"localhost",
        &tls_client, &remote_opts,
        |method: String, challenge: String| -> String {
            let answer = mqtt_scram_client_final(
                &"remote-pass", &bare, &challenge);
            if answer.ok {
                return answer.client_final;
            }
            return "";
        });
    println("remote_ok " + to_string(remote.ok)
        + " err=" + remote.error);
    mqtt5_subscribe(&mut remote.conn, &"remote/temp", 1);
    sleep_ms(1000);
    mqtt5_publish_simple(&mut local.conn,
        &"local/temp", &"21", 1, false);
    let got_remote = mqtt5_recv_message(&mut remote.conn);
    println("got_remote " + got_remote.message.topic
        + "=" + got_remote.message.payload);
    mqtt5_publish_simple(&mut remote.conn,
        &"remote/hum", &"40", 1, false);
    let got_local = mqtt5_recv_message(&mut local.conn);
    println("got_local " + got_local.message.topic
        + "=" + got_local.message.payload);
    sleep_ms(1000);
    return 0;
}
'''


def openssl(*args, inp=None):
    result = subprocess.run(
        ["openssl", *args], capture_output=True, text=True,
        input=inp, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(
            f"openssl {args} failed:\n"
            f"{result.stdout}{result.stderr}")


def make_certs():
    ca_key, ca = TMP / "ca.key", TMP / "ca.pem"
    openssl("req", "-x509", "-newkey", "rsa:2048",
            "-nodes", "-keyout", str(ca_key),
            "-out", str(ca), "-days", "2",
            "-subj", "/CN=YEV Test CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign")
    key, csr, cert = (TMP / "server.key",
                      TMP / "server.csr",
                      TMP / "server.pem")
    openssl("req", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(csr),
            "-subj", "/CN=localhost")
    openssl("x509", "-req", "-in", str(csr), "-CA",
            str(ca), "-CAkey", str(ca_key),
            "-set_serial", "0x2801", "-days", "2",
            "-out", str(cert), "-extfile", "/dev/stdin",
            inp="subjectAltName=DNS:localhost,"
                "IP:127.0.0.1\n"
                "extendedKeyUsage=serverAuth\n")
    chain = TMP / "chain.pem"
    chain.write_text(cert.read_text() + ca.read_text())
    return ca, chain, key


def bridge_checks():
    if shutil.which("openssl") is None:
        check(False, "openssl available for bridge TLS")
        return
    ca, chain, key = make_certs()
    exe = build(imp("mqtt_broker.yev") + BRIDGE_YEV,
                "bridge28")
    result = run(exe, [free_port(), free_port(), ca,
                       chain, key], timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "bridge program runs",
          out[-3000:])
    markers(out, [
        "validate_auto_binding=[]",
        "bridge_validate=[]",
        "local_ok true",
        "remote_ok true",
        "got_remote remote/temp=21",
        "got_local local/hum=40",
        "bridge_stats ok=true in=1 out=1 err=",
    ], "bridge plus auto")
    check("validate_no_tls=[bridge remote SCRAM-PLUS"
          " needs TLS" in out,
          "bridge PLUS still needs TLS", out[-2000:])
    check("validate_binding_without_plus=[bridge remote"
          " channel binding data needs SCRAM-PLUS]"
          in out,
          "bridge binding without PLUS refused",
          out[-2000:])


# ------------------------------------------------------------ example + main


def example_checks():
    src = ROOT / "examples" / "closure28_d.yev"
    exe = TMP / "example28"
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900,
        env=env)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    db = TMP / "example28.db"
    result = run(exe, [db], timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "example runs", out)
    markers(out, [
        "feature_ok=true", "speak=woof/meow",
        "class_ids_differ=true", "plus_auto_binding=[]",
        "fts_ok=true", "cte_max=2000", "close_ok=true",
    ], "example")
    conn = sqlite3.connect(str(db))
    check(match_ids(conn, "docs", "wolf") == [2]
          and match_ids(conn, "docs", "cat") == [1],
          "example FTS MATCH in python sqlite3")
    conn.close()


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    for child in TMP.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    geo_class_checks()
    fts_checks()
    sqlite_misc_checks()
    turn_punch_checks()
    cluster_checks()
    bridge_checks()
    example_checks()
    print(f"closure28-d: {CHECKS - len(FAILURES)}/"
          f"{CHECKS} checks passed")
    if FAILURES:
        print("failures: " + ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
