#!/usr/bin/env python3
"""Closure batch 10 stage 4 independent reference checks.

SQLite: WITHOUT ROWID, INSTEAD OF triggers, expression /
partial index maintenance and auto/incremental vacuum,
verified with Python sqlite3 in both directions (YEV writes
/ Python verifies, Python writes / YEV modifies / Python
verifies), including integrity_check, page/freelist counts
and the auto_vacuum pragma. MQTT: broker TLS listener and
dual plain+TLS listeners sharing one core, raw MQTT packets
from Python over ssl with an openssl-generated CA. Geo:
Karney geodesic inverse/direct against an independent
mpmath high-precision implementation of the auxiliary-sphere
integrals, including antipodal cases.

Usage: python3 scripts/check_closure10_stage4.py
Uses ./target/release/yevc (build it first).
"""
import math
import os
import random
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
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


def run(exe, args=(), timeout=120):
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout)


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def integrity(conn, label):
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    check(rows == [("ok",)], f"{label} integrity_check ok",
          str(rows))
    rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    check(rows == [], f"{label} foreign_key_check empty",
          str(rows))


def markers(out, expected, label):
    for marker in expected:
        check(marker in out, f"{label} marker {marker!r}", out)


# ---------------------------------------------------------------- sqlite

SQLITE_YEV_CREATED = r'''
__IMPORT__
fn mark(name: &String, ok: Bool, err: &String) -> Int {
    println(name + " " + to_string(ok) + " " + err);
    return 0;
}
fn repeat_x(n: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out = out + "x";
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 512);
    mark(&"open", db.ok, &db.error);
    mark(&"create_w", sqlitew_create_table_without_rowid(
        &mut db, &"w",
        [sqlitew_column(&"a", &"TEXT"),
         sqlitew_column(&"b", &"INTEGER"),
         sqlitew_column(&"c", &"TEXT")],
        ["b", "a"], false), &db.error);
    var rows: List<List<SqliteValue>> = [];
    var i = 0;
    while i < 300 {
        rows.push([sqlitew_text(&("K" + to_string(i))),
                   sqlitew_int(i),
                   sqlitew_text(&repeat_x(80))]);
        i = i + 1;
    }
    var r = sqlitew_insert_many(&mut db, &"w", rows);
    mark(&"insert_many", r.ok, &r.error);
    println("w_count " + to_string(sqlitew_count(&mut db, &"w")));
    mark(&"expr_partial_index", sqlitew_create_index_expr(
        &mut db, &"w_lower", &"w",
        [sqlitew_index_expr(&"lower(a)")], true, &"b > 0"),
        &db.error);
    r = sqlitew_insert(&mut db, &"w",
        [sqlitew_text(&"k1"), sqlitew_int(1000),
         sqlitew_text(&"dup")]);
    mark(&"dup_lower_rejected", !r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"w",
        [sqlitew_text(&"k1"), sqlitew_int(0 - 1),
         sqlitew_text(&"neg")]);
    mark(&"partial_excluded_ok", r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"w",
        [sqlitew_text(&"K5"), sqlitew_int(5),
         sqlitew_text(&"duppk")]);
    mark(&"dup_pk_rejected", !r.ok, &r.error);
    r = sqlitew_insert_cols(&mut db, &"w", ["a", "c"],
        [sqlitew_text(&"nob"), sqlitew_text(&"x")]);
    mark(&"null_pk_rejected", !r.ok, &r.error);
    r = sqlitew_insert_cols(&mut db, &"w",
        ["rowid", "a", "b"],
        [sqlitew_int(1), sqlitew_text(&"r"), sqlitew_int(7)]);
    mark(&"rowid_rejected", !r.ok, &r.error);
    r = sqlitew_update_where(&mut db, &"w", &"b", DB_OP_EQ,
        sqlitew_int(10), ["b"], [sqlitew_int(10000)]);
    mark(&"update_pk", r.ok && r.changes == 1, &r.error);
    r = sqlitew_delete_where(&mut db, &"w", &"b", DB_OP_EQ,
        sqlitew_int(150));
    mark(&"delete_interior", r.ok && r.changes == 1, &r.error);
    mark(&"create_base", sqlitew_create_table(
        &mut db, &"base",
        [sqlitew_column(&"id", &"INTEGER"),
         sqlitew_column(&"name", &"TEXT"),
         sqlitew_column(&"val", &"INTEGER")],
        ["id"]), &db.error);
    r = sqlitew_insert(&mut db, &"base",
        [sqlitew_int(1), sqlitew_text(&"a"), sqlitew_int(5)]);
    mark(&"base_insert1", r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"base",
        [sqlitew_int(2), sqlitew_text(&"b"), sqlitew_int(7)]);
    mark(&"base_insert2", r.ok, &r.error);
    mark(&"create_view", sqlitew_create_view(&mut db,
        &"CREATE VIEW v AS SELECT id, name, val * 2 AS doubled FROM base WHERE val > 0"),
        &db.error);
    mark(&"trg_ins", sqlitew_create_trigger(&mut db,
        &"CREATE TRIGGER v_ins INSTEAD OF INSERT ON v BEGIN INSERT INTO base(id, name, val) VALUES (NEW.id, NEW.name, NEW.doubled / 2); END"),
        &db.error);
    mark(&"trg_upd", sqlitew_create_trigger(&mut db,
        &"CREATE TRIGGER v_upd INSTEAD OF UPDATE OF doubled ON v BEGIN UPDATE base SET val = NEW.doubled / 2 WHERE id = OLD.id; END"),
        &db.error);
    mark(&"trg_del", sqlitew_create_trigger(&mut db,
        &"CREATE TRIGGER v_del INSTEAD OF DELETE ON v BEGIN DELETE FROM base WHERE id = OLD.id; END"),
        &db.error);
    mark(&"before_on_view_rejected", !sqlitew_create_trigger(
        &mut db,
        &"CREATE TRIGGER bad1 BEFORE INSERT ON v BEGIN SELECT 1; END"),
        &db.error);
    mark(&"instead_on_table_rejected", !sqlitew_create_trigger(
        &mut db,
        &"CREATE TRIGGER bad2 INSTEAD OF INSERT ON base BEGIN SELECT 1; END"),
        &db.error);
    r = sqlitew_insert(&mut db, &"v",
        [sqlitew_int(3), sqlitew_text(&"c"), sqlitew_int(30)]);
    mark(&"view_insert", r.ok && r.changes == 0, &r.error);
    r = sqlitew_update_where(&mut db, &"v", &"id", DB_OP_EQ,
        sqlitew_int(1), ["doubled"], [sqlitew_int(20)]);
    mark(&"view_update", r.ok && r.changes == 0, &r.error);
    r = sqlitew_delete_where(&mut db, &"v", &"id", DB_OP_EQ,
        sqlitew_int(2));
    mark(&"view_delete", r.ok && r.changes == 0, &r.error);
    mark(&"vacuum", sqlitew_vacuum(&mut db), &db.error);
    var dcol = sqlitew_column(&"d", &"INTEGER");
    dcol.has_default = true;
    dcol.default_value = sqlitew_int(7);
    mark(&"alter_add", sqlitew_add_column(&mut db, &"w", dcol),
        &db.error);
    mark(&"alter_rename_col", sqlitew_rename_column(
        &mut db, &"w", &"a", &"name"), &db.error);
    mark(&"alter_rename_table", sqlitew_rename_table(
        &mut db, &"w", &"w2"), &db.error);
    mark(&"alter_drop_col", sqlitew_drop_column(
        &mut db, &"w2", &"c"), &db.error);
    r = sqlitew_insert_cols(&mut db, &"w2", ["name", "b", "d"],
        [sqlitew_text(&"K2"), sqlitew_int(10001),
         sqlitew_int(1)]);
    mark(&"dup_lower_after_alter_rejected", !r.ok, &r.error);
    r = sqlitew_insert_cols(&mut db, &"w2", ["name", "b", "d"],
        [sqlitew_text(&"new"), sqlitew_int(10002),
         sqlitew_int(9)]);
    mark(&"insert_after_alter", r.ok, &r.error);
    println("w2_count "
        + to_string(sqlitew_count(&mut db, &"w2")));
    mark(&"close", sqlitew_close(&mut db), &db.error);
    return 0;
}
'''

SQLITE_PY_MODIFY = r'''
__IMPORT__
fn mark(name: &String, ok: Bool, err: &String) -> Int {
    println(name + " " + to_string(ok) + " " + err);
    return 0;
}
fn main() -> Int {
    var db = sqlitew_open(&arg(1));
    mark(&"open", db.ok, &db.error);
    mark(&"fk_on", sqlitew_set_foreign_keys(&mut db, true),
        &db.error);
    var r = sqlitew_insert_cols(&mut db, &"wr_desc",
        ["a", "b", "c"],
        [sqlitew_text(&"Delta"), sqlitew_int(4),
         sqlitew_text(&"x")]);
    mark(&"wr_desc_insert", r.ok, &r.error);
    r = sqlitew_update_where(&mut db, &"parent", &"id",
        DB_OP_EQ, sqlitew_int(1), ["id"], [sqlitew_int(10)]);
    mark(&"fk_update_cascade", r.ok && r.changes == 1,
        &r.error);
    r = sqlitew_delete_where(&mut db, &"parent", &"id",
        DB_OP_EQ, sqlitew_int(2));
    mark(&"fk_delete_cascade", r.ok && r.changes == 1,
        &r.error);
    r = sqlitew_insert(&mut db, &"base",
        [sqlitew_int(10), sqlitew_text(&"New"),
         sqlitew_int(3)]);
    mark(&"base_insert_trigger", r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"base",
        [sqlitew_int(11), sqlitew_text(&"new"),
         sqlitew_int(4)]);
    mark(&"expr_unique_rejected", !r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"v",
        [sqlitew_int(12), sqlitew_text(&"viewed"),
         sqlitew_int(30)]);
    mark(&"view_insert", r.ok && r.changes == 0, &r.error);
    r = sqlitew_update_where(&mut db, &"v", &"id", DB_OP_EQ,
        sqlitew_int(1), ["doubled"], [sqlitew_int(20)]);
    mark(&"view_update", r.ok && r.changes == 0, &r.error);
    r = sqlitew_delete_where(&mut db, &"v", &"id", DB_OP_EQ,
        sqlitew_int(2));
    mark(&"view_delete", r.ok && r.changes == 0, &r.error);
    r = sqlitew_insert(&mut db, &"cv",
        [sqlitew_int(20), sqlitew_int(5)]);
    mark(&"complex_view_insert", r.ok && r.changes == 0,
        &r.error);
    r = sqlitew_update_where(&mut db, &"cv", &"id", DB_OP_EQ,
        sqlitew_int(20), ["val"], [sqlitew_int(6)]);
    mark(&"complex_view_update_refused", !r.ok, &r.error);
    mark(&"vacuum", sqlitew_vacuum(&mut db), &db.error);
    mark(&"close", sqlitew_close(&mut db), &db.error);
    return 0;
}
'''

SQLITE_AUTO = r'''
__IMPORT__
fn mark(name: &String, ok: Bool, err: &String) -> Int {
    println(name + " " + to_string(ok) + " " + err);
    return 0;
}
fn repeat_x(n: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out = out + "x";
        i = i + 1;
    }
    return out;
}
fn fill_and_delete(db: &mut SqliteWDb, label: &String) -> Int {
    mark(&(label + "_create"), sqlitew_create_table(
        db, &"t",
        [sqlitew_column(&"id", &"INTEGER"),
         sqlitew_column(&"payload", &"TEXT")],
        ["id"]), &db.error);
    var rows: List<List<SqliteValue>> = [];
    var i = 0;
    while i < 200 {
        rows.push([sqlitew_int(i),
                   sqlitew_text(&repeat_x(200))]);
        i = i + 1;
    }
    var r = sqlitew_insert_many(db, &"t", rows);
    mark(&(label + "_fill"), r.ok, &r.error);
    println(label + "_filled pages=" + to_string(db.pages.len())
        + " free=" + to_string(db.freelist_count));
    r = sqlitew_delete_where(db, &"t", &"id", DB_OP_GE,
        sqlitew_int(2));
    mark(&(label + "_delete"), r.ok, &r.error);
    println(label + "_deleted pages=" + to_string(db.pages.len())
        + " free=" + to_string(db.freelist_count)
        + " mode=" + to_string(sqlitew_auto_vacuum(db)));
    return 0;
}
fn main() -> Int {
    var full = sqlitew_create_auto_vacuum(&arg(1), 512, 1);
    mark(&"full_open", full.ok, &full.error);
    fill_and_delete(&mut full, &"full");
    mark(&"full_close", sqlitew_close(&mut full), &full.error);
    var inc = sqlitew_create_auto_vacuum(&arg(2), 512, 2);
    mark(&"inc_open", inc.ok, &inc.error);
    fill_and_delete(&mut inc, &"inc");
    let removed5 = sqlitew_incremental_vacuum(&mut inc, 5);
    println("inc_vacuum5 removed=" + to_string(removed5)
        + " pages=" + to_string(inc.pages.len())
        + " free=" + to_string(inc.freelist_count));
    let removed0 = sqlitew_incremental_vacuum(&mut inc, 0);
    println("inc_vacuum0 removed=" + to_string(removed0)
        + " pages=" + to_string(inc.pages.len())
        + " free=" + to_string(inc.freelist_count));
    mark(&"inc_close", sqlitew_close(&mut inc), &inc.error);
    var wal = sqlitew_create_auto_vacuum(&arg(3), 512, 1);
    mark(&"wal_open", wal.ok, &wal.error);
    mark(&"wal_mode", sqlitew_set_journal_mode(&mut wal, &"wal"),
        &wal.error);
    fill_and_delete(&mut wal, &"wal");
    println("wal_checkpoint "
        + to_string(sqlitew_wal_checkpoint(&mut wal)));
    mark(&"wal_close", sqlitew_close(&mut wal), &wal.error);
    var mode = sqlitew_create(&arg(4), 512);
    mark(&"mode_open", mode.ok, &mode.error);
    mark(&"mode_create", sqlitew_create_table(
        &mut mode, &"t",
        [sqlitew_column(&"id", &"INTEGER"),
         sqlitew_column(&"v", &"TEXT")], ["id"]), &mode.error);
    var r = sqlitew_insert(&mut mode, &"t",
        [sqlitew_int(1), sqlitew_text(&"one")]);
    mark(&"mode_insert", r.ok, &r.error);
    mark(&"mode_set1", sqlitew_set_auto_vacuum(&mut mode, 1),
        &mode.error);
    println("mode_now " + to_string(sqlitew_auto_vacuum(&mode)));
    mark(&"mode_set2", sqlitew_set_auto_vacuum(&mut mode, 2),
        &mode.error);
    println("mode_now " + to_string(sqlitew_auto_vacuum(&mode)));
    mark(&"mode_set0", sqlitew_set_auto_vacuum(&mut mode, 0),
        &mode.error);
    println("mode_now " + to_string(sqlitew_auto_vacuum(&mode)));
    mark(&"mode_close", sqlitew_close(&mut mode), &mode.error);
    var empty = sqlitew_create_auto_vacuum(&arg(5), 512, 2);
    mark(&"empty_open", empty.ok, &empty.error);
    mark(&"empty_create", sqlitew_create_table(
        &mut empty, &"e",
        [sqlitew_column(&"x", &"INTEGER")], []), &empty.error);
    println("empty pages=" + to_string(empty.pages.len())
        + " mode=" + to_string(sqlitew_auto_vacuum(&empty)));
    mark(&"empty_close", sqlitew_close(&mut empty), &empty.error);
    var pyfull = sqlitew_open(&arg(6));
    mark(&"pyfull_open", pyfull.ok, &pyfull.error);
    println("pyfull mode="
        + to_string(sqlitew_auto_vacuum(&pyfull))
        + " pages=" + to_string(pyfull.pages.len()));
    r = sqlitew_delete_where(&mut pyfull, &"t", &"id", DB_OP_GE,
        sqlitew_int(2));
    mark(&"pyfull_delete", r.ok, &r.error);
    println("pyfull_deleted pages="
        + to_string(pyfull.pages.len())
        + " free=" + to_string(pyfull.freelist_count));
    mark(&"pyfull_close", sqlitew_close(&mut pyfull),
        &pyfull.error);
    var pyinc = sqlitew_open(&arg(7));
    mark(&"pyinc_open", pyinc.ok, &pyinc.error);
    println("pyinc mode="
        + to_string(sqlitew_auto_vacuum(&pyinc))
        + " pages=" + to_string(pyinc.pages.len()));
    r = sqlitew_delete_where(&mut pyinc, &"t", &"id", DB_OP_GE,
        sqlitew_int(2));
    mark(&"pyinc_delete", r.ok, &r.error);
    let pyremoved = sqlitew_incremental_vacuum(&mut pyinc, 0);
    println("pyinc_vacuum removed=" + to_string(pyremoved)
        + " pages=" + to_string(pyinc.pages.len())
        + " free=" + to_string(pyinc.freelist_count));
    mark(&"pyinc_close", sqlitew_close(&mut pyinc),
        &pyinc.error);
    return 0;
}
'''

READER = r'''
__IMPORT__
fn parse_int(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return value;
}
fn show(cell: &SqliteCell) -> String {
    var out = "";
    var i = 0;
    while i < cell.record.values.len() {
        if i > 0 {
            out = out + ",";
        }
        let v = &cell.record.values[i];
        if v.kind == "int" {
            out = out + to_string(v.i);
        } else if v.kind == "text" {
            out = out + v.s;
        } else {
            out = out + v.kind;
        }
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let data = match read_file(&arg(1)) {
        Ok(c) => c,
        Err(e) => ""
    };
    let rows = sqlite_index_rows(&data, parse_int(&arg(2)));
    println("index_rows " + to_string(rows.len()));
    if rows.len() > 0 {
        println("first " + show(&rows[0]));
        println("last " + show(&rows[rows.len() - 1]));
    }
    return 0;
}
'''


def sqlite_checks(tmp):
    # YEV-created database, Python verifies.
    db_path = tmp / "yev_created.db"
    exe = build(SQLITE_YEV_CREATED.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite_yev_created")
    result = run(exe, [db_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite yev-created exit 0", out)
    markers(out, [
        "create_w true", "insert_many true", "w_count 300",
        "expr_partial_index true", "dup_lower_rejected true",
        "partial_excluded_ok true", "dup_pk_rejected true",
        "null_pk_rejected true", "rowid_rejected true",
        "update_pk true", "delete_interior true",
        "create_view true", "trg_ins true", "trg_upd true",
        "trg_del true", "before_on_view_rejected true",
        "instead_on_table_rejected true", "view_insert true",
        "view_update true", "view_delete true", "vacuum true",
        "alter_add true", "alter_rename_col true",
        "alter_rename_table true", "alter_drop_col true",
        "dup_lower_after_alter_rejected true",
        "insert_after_alter true", "w2_count 301",
    ], "sqlite yev-created")
    check("UNIQUE constraint failed: index 'w_lower'" in out,
          "sqlite expr unique message matches SQLite", out)
    conn = sqlite3.connect(db_path)
    integrity(conn, "yev-created")
    check(conn.execute("SELECT count(*) FROM w2").fetchone()
          == (301,), "yev-created w2 count")
    check(conn.execute(
        "SELECT name, d FROM w2 WHERE b=10000").fetchall()
        == [("K10", 7)], "yev-created updated PK row")
    check(conn.execute(
        "SELECT count(*) FROM w2 WHERE b IN (10, 150)").fetchone()
        == (0,), "yev-created deleted/moved rows absent")
    check(conn.execute(
        "SELECT name, d FROM w2 WHERE b=10002").fetchall()
        == [("new", 9)], "yev-created post-alter insert")
    check(conn.execute(
        "SELECT id, name, val FROM base ORDER BY id").fetchall()
        == [(1, "a", 10), (3, "c", 15)],
        "yev-created base after view DML")
    check(conn.execute(
        "SELECT id, name, doubled FROM v ORDER BY id").fetchall()
        == [(1, "a", 20), (3, "c", 30)],
        "yev-created view readable by Python")
    schema = dict(conn.execute(
        "SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL"))
    check("WITHOUT ROWID" in schema.get("w2", "").upper(),
          "yev-created w2 schema WITHOUT ROWID", str(schema))
    check("lower" in schema.get("w_lower", "")
          and "name" in schema.get("w_lower", "")
          and "WHERE" in schema.get("w_lower", "").upper(),
          "yev-created expr/partial index schema rewritten",
          schema.get("w_lower", ""))
    rootpage = conn.execute(
        "SELECT rootpage FROM sqlite_schema WHERE name='w2'"
    ).fetchone()[0]
    conn.close()
    # Python modifies the YEV-created WITHOUT ROWID table.
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO w2(name, b, d) VALUES ('py', 20000, 1)")
    conn.execute("DELETE FROM w2 WHERE b=10002")
    conn.commit()
    integrity(conn, "yev-created python-modified")
    check(conn.execute("SELECT count(*) FROM w2").fetchone()
          == (301,), "python modifies YEV WITHOUT ROWID table")
    conn.close()
    # Reader: raw index-b-tree order for WITHOUT ROWID table
    # (PK columns b, name first, then remaining stored d).
    reader = build(READER.replace(
        "__IMPORT__", imp(tmp, "db.yev")), tmp, "reader")
    result = run(reader, [db_path, rootpage])
    out = result.stdout + result.stderr
    check("index_rows 301" in out, "reader WR row count", out)
    check("first -1,k1,7" in out,
          "reader WR raw record order (PK first)", out)

    # Python-created database, YEV modifies, Python verifies.
    py_path = tmp / "py_created.db"
    conn = sqlite3.connect(py_path)
    conn.execute("PRAGMA page_size=512")
    conn.executescript("""
        CREATE TABLE wr_desc (
            a TEXT COLLATE NOCASE, b INTEGER, c TEXT,
            g INTEGER GENERATED ALWAYS AS (b + 1) STORED,
            h INTEGER GENERATED ALWAYS AS (b + 2) VIRTUAL,
            PRIMARY KEY (a DESC, b)) WITHOUT ROWID, STRICT;
        INSERT INTO wr_desc(a, b, c) VALUES
            ('Alpha', 1, 'x'), ('beta', 2, 'y'),
            ('Gamma', 3, 'z');
        CREATE TABLE parent (
            id INTEGER, name TEXT, PRIMARY KEY (id))
            WITHOUT ROWID;
        CREATE TABLE child (
            cid INTEGER,
            pid INTEGER REFERENCES parent(id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            PRIMARY KEY (cid)) WITHOUT ROWID;
        INSERT INTO parent VALUES (1, 'p1'), (2, 'p2');
        INSERT INTO child VALUES (1, 1), (2, 2), (3, 1);
        CREATE TABLE mirror (
            k TEXT, v INTEGER, PRIMARY KEY (k)) WITHOUT ROWID;
        CREATE TABLE base (
            id INTEGER PRIMARY KEY, name TEXT, val INTEGER);
        INSERT INTO base VALUES (1, 'a', 5), (2, 'b', 7);
        CREATE UNIQUE INDEX base_lower ON base (lower(name))
            WHERE val > 0;
        CREATE TRIGGER base_mirror AFTER INSERT ON base BEGIN
            INSERT OR REPLACE INTO mirror VALUES (NEW.name, NEW.val);
            INSERT INTO mirror VALUES (NEW.name, NEW.val)
                ON CONFLICT(k) DO UPDATE SET v = excluded.v;
        END;
        CREATE VIEW v AS
            SELECT id, name, val * 2 AS doubled FROM base
            WHERE val > 0;
        CREATE TRIGGER v_ins INSTEAD OF INSERT ON v BEGIN
            INSERT INTO base(id, name, val)
            VALUES (NEW.id, NEW.name, NEW.doubled / 2);
        END;
        CREATE TRIGGER v_upd INSTEAD OF UPDATE OF doubled ON v
        BEGIN
            UPDATE base SET val = NEW.doubled / 2
            WHERE id = OLD.id;
        END;
        CREATE TRIGGER v_del INSTEAD OF DELETE ON v BEGIN
            DELETE FROM base WHERE id = OLD.id;
        END;
        CREATE VIEW cv AS
            SELECT id, val FROM base
            UNION ALL SELECT id, val FROM base;
        CREATE TRIGGER cv_ins INSTEAD OF INSERT ON cv BEGIN
            INSERT INTO base(id, name, val)
            VALUES (NEW.id, 'complex', NEW.val);
        END;
        CREATE TRIGGER cv_upd INSTEAD OF UPDATE ON cv BEGIN
            UPDATE base SET val = NEW.val WHERE id = OLD.id;
        END;
    """)
    conn.commit()
    conn.close()
    exe = build(SQLITE_PY_MODIFY.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite_py_modify")
    result = run(exe, [py_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite py-modify exit 0", out)
    markers(out, [
        "wr_desc_insert true", "fk_update_cascade true",
        "fk_delete_cascade true", "base_insert_trigger true",
        "expr_unique_rejected true", "view_insert true",
        "view_update true", "view_delete true",
        "complex_view_insert true",
        "complex_view_update_refused true", "vacuum true",
    ], "sqlite py-modify")
    conn = sqlite3.connect(py_path)
    integrity(conn, "py-created yev-modified")
    check(conn.execute(
        "SELECT a, b, g, h FROM wr_desc ORDER BY b").fetchall()
        == [("Alpha", 1, 2, 3), ("beta", 2, 3, 4),
            ("Gamma", 3, 4, 5), ("Delta", 4, 5, 6)],
        "py-created STRICT WR generated columns")
    check(conn.execute(
        "SELECT cid, pid FROM child ORDER BY cid").fetchall()
        == [(1, 10), (3, 10)], "py-created FK cascade WR child")
    check(conn.execute(
        "SELECT id, name, val FROM base ORDER BY id").fetchall()
        == [(1, "a", 10), (10, "New", 3),
            (12, "viewed", 15), (20, "complex", 5)],
        "py-created base after view/trigger DML")
    mirror = dict(conn.execute("SELECT k, v FROM mirror"))
    check(mirror.get("New") == 3 and mirror.get("viewed") == 15
          and mirror.get("complex") == 5,
          "trigger REPLACE/upsert into WR mirror", str(mirror))
    conn.close()

    # Auto/incremental vacuum, both directions.
    paths = [tmp / name for name in (
        "full.db", "inc.db", "wal.db", "mode.db", "empty.db",
        "pyfull.db", "pyinc.db")]
    for path, mode in ((paths[5], 1), (paths[6], 2)):
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA page_size=512")
        conn.execute(f"PRAGMA auto_vacuum={mode}")
        conn.execute(
            "CREATE TABLE t (id INTEGER PRIMARY KEY, payload TEXT)")
        conn.executemany(
            "INSERT INTO t VALUES (?, ?)",
            [(i, "x" * 200) for i in range(200)])
        conn.commit()
        conn.close()
    exe = build(SQLITE_AUTO.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite_auto")
    result = run(exe, paths)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite auto exit 0", out)
    markers(out, [
        "full_fill true", "full_delete true", "inc_fill true",
        "inc_delete true", "wal_mode true", "wal_delete true",
        "mode_set1 true", "mode_set2 true", "mode_set0 true",
        "empty_create true", "pyfull_delete true",
        "pyinc_delete true",
    ], "sqlite auto")
    for label, path, mode in (
            ("full", paths[0], 1), ("inc", paths[1], 2),
            ("wal", paths[2], 1), ("mode", paths[3], 0),
            ("empty", paths[4], 2), ("pyfull", paths[5], 1),
            ("pyinc", paths[6], 2)):
        conn = sqlite3.connect(path)
        integrity(conn, f"auto {label}")
        got_mode = conn.execute("PRAGMA auto_vacuum").fetchone()[0]
        pages = conn.execute("PRAGMA page_count").fetchone()[0]
        free = conn.execute("PRAGMA freelist_count").fetchone()[0]
        check(got_mode == mode, f"auto {label} pragma mode",
              f"{got_mode} != {mode}")
        check(free == 0, f"auto {label} freelist empty",
              f"free={free} pages={pages}")
        if label in ("full", "inc", "wal", "pyfull", "pyinc"):
            check(conn.execute(
                "SELECT count(*) FROM t").fetchone() == (2,),
                f"auto {label} rows survive")
            check(pages < 20, f"auto {label} file shrunk",
                  f"pages={pages}")
        if label == "empty":
            root = conn.execute(
                "SELECT rootpage FROM sqlite_schema "
                "WHERE name='e'").fetchone()[0]
            check(root == 3,
                  "auto empty first root page is 3 (pointer map)",
                  f"root={root}")
        conn.close()


# ---------------------------------------------------------------- mqtt

BROKER = r'''
__IMPORT__
fn parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return value;
}
fn main() -> Int {
    var config = mqtt_broker_config();
    config.sys_interval_ms = 0;
    let cert = match read_file(&arg(3)) {
        Ok(c) => c, Err(e) => ""
    };
    let key = match read_file(&arg(4)) {
        Ok(c) => c, Err(e) => ""
    };
    var tls_config = tls_server_config(&cert, &key, &"");
    return mqtt_broker_serve_dual(
        parse_port(&arg(1)), parse_port(&arg(2)),
        &config, &tls_config);
}
'''


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def mqtt_checks(tmp):
    cert_dir = tmp / "mqtttls"
    cert_dir.mkdir()
    def openssl(*args):
        result = subprocess.run(
            ["openssl", *args], cwd=cert_dir,
            capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(
                f"openssl {args} failed: {result.stderr}")
    openssl("req", "-x509", "-newkey", "rsa:2048",
            "-keyout", "ca.key", "-out", "ca.crt", "-days", "2",
            "-nodes", "-subj", "/CN=YEV Test CA")
    openssl("req", "-newkey", "rsa:2048", "-keyout", "server.key",
            "-out", "server.csr", "-nodes", "-subj", "/CN=localhost")
    (cert_dir / "ext.txt").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.crt",
            "-CAkey", "ca.key", "-CAcreateserial", "-out",
            "server.crt", "-days", "2", "-extfile", "ext.txt")
    exe = build(BROKER.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")), tmp, "broker")
    plain_port, tls_port = free_port(), free_port()
    proc = subprocess.Popen(
        [str(exe), str(plain_port), str(tls_port),
         str(cert_dir / "server.crt"),
         str(cert_dir / "server.key")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def enc_len(n):
        out = b""
        while True:
            digit = n % 128
            n //= 128
            if n:
                digit |= 128
            out += bytes([digit])
            if not n:
                return out

    def pkt(kind, body):
        return bytes([kind]) + enc_len(len(body)) + body

    def utf(text):
        data = text.encode()
        return len(data).to_bytes(2, "big") + data

    def connect(cid):
        return pkt(0x10, utf("MQTT") + bytes([4, 2, 0, 60])
                   + utf(cid))

    def subscribe(mid, topic, qos=1):
        return pkt(0x82, mid.to_bytes(2, "big") + utf(topic)
                   + bytes([qos]))

    def publish(topic, payload, qos=0, mid=1):
        body = utf(topic)
        if qos:
            body += mid.to_bytes(2, "big")
        return pkt(0x30 | (qos << 1), body + payload)

    def read_pkt(sock):
        first = sock.recv(1)
        if not first:
            raise EOFError("eof")
        mult, length = 1, 0
        while True:
            byte = sock.recv(1)
            if not byte:
                raise EOFError("eof length")
            length += (byte[0] & 127) * mult
            mult *= 128
            if not byte[0] & 128:
                break
        body = b""
        while len(body) < length:
            chunk = sock.recv(length - len(body))
            if not chunk:
                raise EOFError("eof body")
            body += chunk
        return first[0], body

    try:
        deadline = time.time() + 30
        while True:
            try:
                probe = socket.create_connection(
                    ("127.0.0.1", plain_port), timeout=0.2)
                probe.close()
                break
            except OSError:
                if time.time() > deadline:
                    raise RuntimeError("broker did not start")
                time.sleep(0.1)
        time.sleep(0.5)
        ctx = ssl.create_default_context(
            cafile=str(cert_dir / "ca.crt"))
        ctx.set_alpn_protocols(["mqtt"])
        tls = ctx.wrap_socket(
            socket.create_connection(
                ("127.0.0.1", tls_port), timeout=5),
            server_hostname="localhost")
        check(tls.selected_alpn_protocol() == "mqtt",
              "mqtt TLS ALPN defaults to mqtt",
              str(tls.selected_alpn_protocol()))
        tls.sendall(connect("tls-client"))
        check(read_pkt(tls) == (32, b"\x00\x00"),
              "mqtt TLS CONNECT/CONNACK")
        tls.sendall(subscribe(7, "cross/topic", 1))
        check(read_pkt(tls)[0] == 144, "mqtt TLS SUBACK")
        plain = socket.create_connection(
            ("127.0.0.1", plain_port), timeout=5)
        plain.sendall(connect("plain-client"))
        check(read_pkt(plain) == (32, b"\x00\x00"),
              "mqtt plain CONNECT/CONNACK (dual listener)")
        plain.sendall(publish("cross/topic", b"hello-tls",
                              qos=1, mid=9))
        check(read_pkt(plain)[0] == 64, "mqtt plain PUBACK")
        kind, body = read_pkt(tls)
        check(kind >> 4 == 3 and b"hello-tls" in body,
              "mqtt plain->TLS delivery (shared core)",
              f"{kind} {body!r}")
        plain.sendall(subscribe(8, "back/topic", 0))
        check(read_pkt(plain)[0] == 144, "mqtt plain SUBACK")
        tls.sendall(publish("back/topic", b"hello-plain"))
        kind, body = read_pkt(plain)
        check(kind >> 4 == 3 and b"hello-plain" in body,
              "mqtt TLS->plain delivery (shared core)",
              f"{kind} {body!r}")
        tls.sendall(pkt(0xC0, b""))
        check(read_pkt(tls)[0] == 208, "mqtt TLS PINGRESP")
        # Plain MQTT bytes to the TLS port: handshake cannot
        # complete; broker must keep serving afterwards.
        bad = socket.create_connection(
            ("127.0.0.1", tls_port), timeout=5)
        bad.sendall(connect("bad"))
        bad.close()
        time.sleep(0.3)
        tls.sendall(pkt(0xC0, b""))
        check(read_pkt(tls)[0] == 208,
              "mqtt broker survives plain-to-TLS garbage")
        # Wrong CA must fail verification.
        wrong = ssl.create_default_context()
        try:
            wrong.wrap_socket(
                socket.create_connection(
                    ("127.0.0.1", tls_port), timeout=5),
                server_hostname="localhost")
            check(False, "mqtt TLS wrong CA rejected")
        except (ssl.SSLError, TimeoutError,
                ConnectionResetError, EOFError):
            check(True, "mqtt TLS wrong CA rejected")
        tls.sendall(pkt(0xE0, b""))
        plain.sendall(pkt(0xE0, b""))
        tls.close()
        plain.close()
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
    check("MQTT BROKER READY" in out
          and "MQTT BROKER TLS READY" in out,
          "mqtt dual ready lines", out)


# ---------------------------------------------------------------- geo

GEO = r'''
__IMPORT__
fn show_inv(name: &String, a: &GeoPoint, b: &GeoPoint) -> Int {
    let r = geo_karney_inverse(a, b);
    println(name + " " + to_string(r.distance_m) + " "
        + to_string(r.initial_bearing_deg) + " "
        + to_string(r.final_bearing_deg) + " "
        + to_string(r.converged));
    return 0;
}
fn show_dir(name: &String, a: &GeoPoint, bearing: Float,
            dist: Float) -> Int {
    let r = geo_karney_direct(a, bearing, dist);
    println(name + " " + to_string(r.lat) + " "
        + to_string(r.lon) + " "
        + to_string(r.final_bearing_deg) + " "
        + to_string(r.converged));
    return 0;
}
fn main() -> Int {
__CASES__
    return 0;
}
'''


def geo_reference():
    """Independent mpmath implementation of Karney's
    auxiliary-sphere integrals at 40-digit precision."""
    import mpmath as mp
    mp.mp.dps = 30
    a_m = mp.mpf(6378137)
    f = mp.mpf("0.0033528106647474805")
    b_m = a_m * (1 - f)
    ep2 = f * (2 - f) / (1 - f) ** 2

    gl_nodes = [mp.mpf(v) for v in (
        "-0.9739065285171717", "-0.8650633666889845",
        "-0.6794095682990244", "-0.4333953941292472",
        "-0.14887433898163122", "0.14887433898163122",
        "0.4333953941292472", "0.6794095682990244",
        "0.8650633666889845", "0.9739065285171717")]
    gl_weights = [mp.mpf(v) for v in (
        "0.06667134430868807", "0.14945134915058036",
        "0.219086362515982", "0.2692667193099965",
        "0.295524224714753", "0.295524224714753",
        "0.2692667193099965", "0.219086362515982",
        "0.14945134915058036", "0.06667134430868807")]

    def quad_gl(fn, a, b):
        # 10-point Gauss-Legendre on panels of at most
        # 0.25 rad, in 30-digit arithmetic. mp.quad is far
        # slower on these periodic integrands and no more
        # accurate at the tolerances checked here.
        if a == b:
            return mp.mpf(0)
        panels = max(1, int(mp.ceil(abs(b - a) / mp.mpf("0.25"))))
        total = mp.mpf(0)
        for panel in range(panels):
            lo = a + (b - a) * panel / panels
            hi = a + (b - a) * (panel + 1) / panels
            mid, half = (lo + hi) / 2, (hi - lo) / 2
            total += half * sum(
                w * fn(mid + half * x)
                for x, w in zip(gl_nodes, gl_weights))
        return total

    def wrap_pi(x):
        while x > mp.pi:
            x -= 2 * mp.pi
        while x <= -mp.pi:
            x += 2 * mp.pi
        return x

    def omega12(sin_alpha0, s1, s2):
        points = [s1]
        k = int(mp.floor((min(s1, s2) - mp.pi / 2) / mp.pi)) + 1
        while True:
            crossing = mp.pi / 2 + k * mp.pi
            if crossing >= max(s1, s2):
                break
            if crossing > min(s1, s2):
                points.append(crossing)
            k += 1
        points.append(s2)
        if s2 < s1:
            points = sorted(points, reverse=True)
        total = mp.mpf(0)
        for x, y in zip(points, points[1:]):
            total += wrap_pi(
                mp.atan2(sin_alpha0 * mp.sin(y), mp.cos(y))
                - mp.atan2(sin_alpha0 * mp.sin(x), mp.cos(x)))
        return total

    def evaluate(lat1, alpha1, sigma12):
        if abs(lat1) > mp.pi / 2 - mp.mpf("1e-12"):
            # Snap an exact pole (float radians(90) is not
            # exactly pi/2 in 30-digit arithmetic).
            lat1 = mp.pi / 2 if lat1 > 0 else -mp.pi / 2
        if abs(lat1) == mp.pi / 2:
            # Exact pole: auxiliary longitude origin is
            # undefined; the alpha1 correction below defines
            # the destination meridian.
            beta1 = lat1
            sin_alpha0 = mp.mpf(0)
            sigma1 = lat1
        else:
            beta1 = mp.atan2((1 - f) * mp.sin(lat1),
                             mp.cos(lat1))
            sin_alpha0 = mp.sin(alpha1) * mp.cos(beta1)
            sigma1 = mp.atan2(mp.sin(beta1),
                              mp.cos(beta1) * mp.cos(alpha1))
        cos_alpha0 = mp.sqrt(max(mp.mpf(0), 1 - sin_alpha0 ** 2))
        sigma2 = sigma1 + sigma12
        k2 = ep2 * cos_alpha0 ** 2
        distance = b_m * quad_gl(
            lambda s: mp.sqrt(1 + k2 * mp.sin(s) ** 2),
            sigma1, sigma2)
        lam = omega12(sin_alpha0, sigma1, sigma2) - f * sin_alpha0 \
            * quad_gl(
                lambda s: (2 - f)
                / (1 + (1 - f)
                   * mp.sqrt(1 + k2 * mp.sin(s) ** 2)),
                sigma1, sigma2)
        if lat1 > mp.pi / 2 - mp.mpf("1e-12"):
            lam -= alpha1
        elif lat1 < -mp.pi / 2 + mp.mpf("1e-12"):
            lam += alpha1
        beta2 = mp.asin(max(mp.mpf(-1), min(
            mp.mpf(1), cos_alpha0 * mp.sin(sigma2))))
        alpha2 = mp.atan2(sin_alpha0,
                          cos_alpha0 * mp.cos(sigma2))
        return distance, beta2, lam, alpha2

    def direct(lat1, lon1, alpha1, distance):
        beta1 = mp.atan2((1 - f) * mp.sin(lat1), mp.cos(lat1))
        sin_alpha0 = mp.sin(alpha1) * mp.cos(beta1)
        cos_alpha0 = mp.sqrt(max(mp.mpf(0), 1 - sin_alpha0 ** 2))
        sigma1 = mp.atan2(mp.sin(beta1),
                          mp.cos(beta1) * mp.cos(alpha1))
        k2 = ep2 * cos_alpha0 ** 2
        sigma12 = distance / b_m
        for _ in range(30):
            current = b_m * quad_gl(
                lambda s: mp.sqrt(1 + k2 * mp.sin(s) ** 2),
                sigma1, sigma1 + sigma12)
            deriv = b_m * mp.sqrt(
                1 + k2 * mp.sin(sigma1 + sigma12) ** 2)
            step = (distance - current) / deriv
            sigma12 += step
            if abs(step) < mp.mpf("1e-35"):
                break
        _, beta2, lam, alpha2 = evaluate(lat1, alpha1, sigma12)
        phi2 = mp.atan2(mp.sin(beta2), (1 - f) * mp.cos(beta2))
        return phi2, lon1 + lam, alpha2

    def inverse(lat1, lon1, lat2, lon2):
        lam12 = wrap_pi(lon2 - lon1)
        beta1 = mp.atan2((1 - f) * mp.sin(lat1), mp.cos(lat1))
        beta2t = mp.atan2((1 - f) * mp.sin(lat2), mp.cos(lat2))
        if abs(lat1) > mp.pi / 2 - mp.mpf("1e-12"):
            sigma12 = abs(beta1 - beta2t)
            alpha1 = (mp.pi - lam12) if lat1 > 0 else lam12
            dist, _, _, alpha2 = evaluate(lat1, alpha1, sigma12)
            return dist, alpha1, alpha2
        if abs(lat2) > mp.pi / 2 - mp.mpf("1e-12"):
            # Meridian geodesic to the pole; beta residual is
            # singular there, so solve it directly.
            alpha1 = mp.mpf(0) if lat2 > 0 else mp.pi
            sigma12 = abs(beta2t - beta1)
            dist, _, _, alpha2 = evaluate(lat1, alpha1, sigma12)
            return dist, alpha1, alpha2
        y = mp.sin(lam12) * mp.cos(beta2t)
        x = (mp.cos(beta1) * mp.sin(beta2t)
             - mp.sin(beta1) * mp.cos(beta2t) * mp.cos(lam12))
        cos_sigma = max(mp.mpf(-1), min(mp.mpf(1),
                        mp.sin(beta1) * mp.sin(beta2t)
                        + mp.cos(beta1) * mp.cos(beta2t)
                        * mp.cos(lam12)))
        sigma_guess = mp.acos(cos_sigma)
        guesses = [mp.atan2(y, x)]
        if sigma_guess > mp.mpf("2.8"):
            guesses += [mp.mpf(0), mp.pi, mp.pi / 2, -mp.pi / 2]
        solutions = []
        for guess in guesses:
            alpha1, sigma12 = guess, sigma_guess
            if sigma12 == 0:
                sigma12 = mp.mpf("1e-6")
            for _ in range(40):
                dist, beta2, lam, alpha2 = evaluate(
                    lat1, alpha1, sigma12)
                r_beta = beta2 - beta2t
                r_lam = wrap_pi(lam - lam12)
                if abs(r_beta) < mp.mpf("1e-18") \
                        and abs(r_lam) < mp.mpf("1e-18"):
                    solutions.append((dist, alpha1, alpha2))
                    break
                h = mp.mpf("1e-9")
                _, beta_a, lam_a, _ = evaluate(
                    lat1, alpha1 + h, sigma12)
                _, beta_s, lam_s, _ = evaluate(
                    lat1, alpha1, sigma12 + h)
                j11 = (beta_a - beta2) / h
                j21 = wrap_pi(lam_a - lam) / h
                j12 = (beta_s - beta2) / h
                j22 = wrap_pi(lam_s - lam) / h
                det = j11 * j22 - j12 * j21
                if det == 0:
                    break
                d_alpha = (-r_beta * j22 + r_lam * j12) / det
                d_sigma = (-j11 * r_lam + j21 * r_beta) / det
                scale = mp.mpf(1)
                if abs(d_alpha) > mp.mpf("0.5"):
                    scale = mp.mpf("0.5") / abs(d_alpha)
                if abs(d_sigma) * scale > mp.mpf("0.5"):
                    scale = mp.mpf("0.5") / abs(d_sigma)
                alpha1 = wrap_pi(alpha1 + d_alpha * scale)
                sigma12 += d_sigma * scale
                if sigma12 < 0:
                    sigma12 = -sigma12
                    alpha1 = wrap_pi(alpha1 + mp.pi)
        if not solutions:
            return None
        solutions.sort(key=lambda item: item[0])
        return solutions[0]

    return inverse, direct


def geo_checks(tmp):
    inv_cases = [
        ("quarter_meridian", 0.0, 0.0, 90.0, 0.0),
        ("equator_antipode", 0.0, 0.0, 0.0, 180.0),
        ("equator_quadrant", 0.0, 0.0, 0.0, 90.0),
        ("near_antipode", 0.0, 0.0, 0.1, 179.9),
        ("near_antipode2", 45.0, 0.0, -45.0, 179.999),
        ("cairo_london", 30.0444, 31.2357, 51.5074, -0.1278),
        ("pole_start", 90.0, 10.0, 45.0, 40.0),
        ("south_pole_start", -90.0, 10.0, -45.0, 40.0),
        ("pole_to_pole", 90.0, 0.0, -90.0, 30.0),
        ("short_leg", 30.0, 31.0, 30.001, 31.001),
        ("meridian", -30.0, 10.0, 40.0, 10.0),
        ("antimeridian", 10.0, 179.0, 12.0, -179.0),
    ]
    rng = random.Random(20261226)
    for index in range(24):
        inv_cases.append((
            f"random_{index}",
            rng.uniform(-89, 89), rng.uniform(-180, 180),
            rng.uniform(-89, 89), rng.uniform(-180, 180)))
    dir_cases = [
        ("dir_equator", 0.0, 0.0, 90.0, 10018754.171394622),
        ("dir_pole", 90.0, 10.0, 30.0, 1000000.0),
        ("dir_south_pole", -90.0, 10.0, 30.0, 1000000.0),
        ("dir_cairo", 30.0444, 31.2357, 321.68, 3513994.696),
        ("dir_antipode", 0.0, 0.0, 0.0, 20003931.458625),
        ("dir_negative", 10.0, 20.0, 45.0, -500000.0),
    ]
    lines = []
    for name, lat1, lon1, lat2, lon2 in inv_cases:
        lines.append(
            f'    show_inv(&"{name}", '
            f'&geo_point({lat1!r}, {lon1!r}), '
            f'&geo_point({lat2!r}, {lon2!r}));')
    for name, lat1, lon1, bearing, dist in dir_cases:
        lines.append(
            f'    show_dir(&"{name}", '
            f'&geo_point({lat1!r}, {lon1!r}), '
            f'{bearing!r}, {dist!r});')
    source = GEO.replace("__IMPORT__", imp(tmp, "geo.yev")) \
        .replace("__CASES__", "\n".join(lines))
    exe = build(source, tmp, "geo_karney")
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "geo exit 0", out)
    got = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 5:
            got[parts[0]] = parts[1:]
    ref_inverse, ref_direct = geo_reference()
    max_dist_err = 0.0
    max_bearing_err = 0.0
    for name, lat1, lon1, lat2, lon2 in inv_cases:
        ref = ref_inverse(
            math.radians(lat1), math.radians(lon1),
            math.radians(lat2), math.radians(lon2))
        check(ref is not None, f"geo {name} reference solved")
        if ref is None or name not in got:
            check(False, f"geo {name} present", out)
            continue
        dist, azi1, azi2, converged = got[name]
        check(converged == "true", f"geo {name} converged", out)
        dist_err = abs(float(dist) - float(ref[0]))
        max_dist_err = max(max_dist_err, dist_err)
        check(dist_err < 0.01, f"geo {name} distance vs mpmath",
              f"err={dist_err} m")
        # Exact antipodes have two equal shortest geodesics;
        # azimuths may legitimately differ by the tie.
        if name not in ("equator_antipode", "pole_to_pole"):
            for label, value, ref_value in (
                    ("azi1", azi1, ref[1]), ("azi2", azi2, ref[2])):
                ref_deg = math.degrees(float(ref_value)) % 360
                err = abs((float(value) - ref_deg + 180) % 360 - 180)
                max_bearing_err = max(max_bearing_err, err)
                check(err < 0.001,
                      f"geo {name} {label} vs mpmath",
                      f"err={err} deg")
    for name, lat1, lon1, bearing, dist in dir_cases:
        ref = ref_direct(
            math.radians(lat1), math.radians(lon1),
            math.radians(bearing), dist)
        if name not in got:
            check(False, f"geo {name} present", out)
            continue
        lat, lon, azi2, converged = got[name]
        check(converged == "true", f"geo {name} converged", out)
        ref_lat = math.degrees(float(ref[0]))
        ref_lon = (math.degrees(float(ref[1])) + 180) % 360 - 180
        lat_err = abs(float(lat) - ref_lat)
        lon_err = abs((float(lon) - ref_lon + 180) % 360 - 180)
        check(lat_err < 0.00001 and lon_err < 0.00001,
              f"geo {name} endpoint vs mpmath",
              f"lat_err={lat_err} lon_err={lon_err}")
    print(f"geo max distance error vs mpmath: "
          f"{max_dist_err:.6f} m; max bearing error: "
          f"{max_bearing_err:.8f} deg")


def main():
    if not YEVC.exists():
        print(f"yevc missing at {YEVC}; build release first")
        return 1
    with tempfile.TemporaryDirectory(
            dir=_check_tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        sqlite_checks(tmp)
        mqtt_checks(tmp)
        geo_checks(tmp)
    print(f"closure10 stage4 checks={CHECKS} "
          f"failures={len(FAILURES)}")
    if FAILURES:
        print("failed:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
