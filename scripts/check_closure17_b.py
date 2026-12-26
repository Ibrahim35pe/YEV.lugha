#!/usr/bin/env python3
"""Closure batch 17 track B checks (stages 4-7 remainders).

- SQLite: ambiguous unqualified join columns (SQLite's
  error, also on empty joins), USING/NATURAL coalescing
  and star hiding, subqueries over views (view-on-view,
  explicit columns, WITH/VALUES bodies, circular and
  missing-table views), subqueries over readable virtual
  tables (rtree/FTS5; contentless FTS refused), recursive
  CTEs (UNION/UNION ALL, VALUES anchor, tree walk, error
  forms), VALUES selects, rowid pseudo-column rules.
  Success values cross-checked against Python sqlite3.
- MQTT: bridge SCRAM-SHA-256-PLUS validation and a live
  bridge whose remote side is TLS + PLUS with the real
  tls-server-end-point certificate hash, forwarding both
  ways.
- Contracts: `yevc check --prove-contracts` proven /
  refuted / unproven verdicts.
- Inheritance: downcast struct-pattern let-else.
- Example: examples/closure17_b.yev end to end.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
Sequential by design (one check at a time).
"""
import hashlib
import os
import socket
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


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# ------------------------------------------------------------ SQLite

SQLITE_YEV = r'''
__IMPORT__
fn cols2(a: &String, b: &String, b_type: &String)
        -> List<SqliteWColumn> {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(a, &"INTEGER"));
    cols.push(sqlitew_column(b, b_type));
    return cols;
}
fn ins(db: &mut SqliteWDb, table: &String,
       x: Int, y: Int) -> Bool {
    var row: List<SqliteValue> = [];
    row.push(sqlitew_int(x));
    row.push(sqlitew_int(y));
    return sqlitew_insert(db, table, row).ok;
}
fn attempt(db: &mut SqliteWDb, id: Int,
           label: &String, stmt: &String) -> Unit {
    let trig = "CREATE TRIGGER go" + to_string(id)
        + " AFTER INSERT ON trig BEGIN " + stmt
        + "; END";
    if !sqlitew_create_trigger(db, &trig) {
        println(label + " create=false err=" + db.error);
        return;
    }
    let fired = ins(db, &"trig", id, 0);
    println(label + " ok=" + to_string(fired)
        + " err=" + db.error);
    let dropped = sqlitew_drop_trigger(
        db, &("go" + to_string(id)));
    if !dropped {
        println(label + " drop=false err=" + db.error);
    }
}
fn attempt_select(db: &mut SqliteWDb, id: Int,
                  label: &String,
                  select_sql: &String) -> Unit {
    attempt(db, id, label,
        &("INSERT INTO out VALUES (" + to_string(id)
            + ", (" + select_sql + "))"));
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 4096);
    if !db.ok { println(db.error); return 1; }
    var pk: List<String> = [];
    pk.push("id");
    var ok = sqlitew_create_table(&mut db, &"a",
            cols2(&"id", &"x", &"INTEGER"),
            sqlitew_copy_strings(&pk))
        && sqlitew_create_table(&mut db, &"b",
            cols2(&"id", &"y", &"INTEGER"),
            sqlitew_copy_strings(&pk))
        && sqlitew_create_table(&mut db, &"e1",
            cols2(&"id", &"x", &"INTEGER"),
            sqlitew_copy_strings(&pk))
        && sqlitew_create_table(&mut db, &"e2",
            cols2(&"id", &"y", &"INTEGER"),
            sqlitew_copy_strings(&pk))
        && sqlitew_create_table(&mut db, &"out",
            cols2(&"id", &"msg", &"TEXT"),
            sqlitew_copy_strings(&pk))
        && sqlitew_create_table(&mut db, &"trig",
            cols2(&"id", &"z", &"INTEGER"), pk)
        && ins(&mut db, &"a", 1, 10)
        && ins(&mut db, &"a", 2, 20)
        && ins(&mut db, &"b", 1, 100)
        && ins(&mut db, &"b", 3, 300);
    // Tree for the recursive walk: 1 -> 2 -> 4, 1 -> 3.
    var ncols: List<SqliteWColumn> = [];
    ncols.push(sqlitew_column(&"id", &"INTEGER"));
    ncols.push(sqlitew_column(&"parent", &"INTEGER"));
    ncols.push(sqlitew_column(&"name", &"TEXT"));
    var npk: List<String> = [];
    npk.push("id");
    ok = ok && sqlitew_create_table(&mut db, &"nodes",
        ncols, npk);
    var node_rows: List<List<SqliteValue>> = [];
    node_rows.push([sqlitew_int(1), sqlitew_int(0),
        sqlitew_text(&"root")]);
    node_rows.push([sqlitew_int(2), sqlitew_int(1),
        sqlitew_text(&"left")]);
    node_rows.push([sqlitew_int(3), sqlitew_int(1),
        sqlitew_text(&"right")]);
    node_rows.push([sqlitew_int(4), sqlitew_int(2),
        sqlitew_text(&"leaf")]);
    ok = ok && sqlitew_insert_many(
        &mut db, &"nodes", node_rows).ok;
    // External-content FTS5: FTS index DML is a named
    // remainder, so readable FTS rows come from the
    // content table (as with a SQLite-built database).
    var dcols: List<SqliteWColumn> = [];
    dcols.push(sqlitew_column(&"id", &"INTEGER"));
    dcols.push(sqlitew_column(&"title", &"TEXT"));
    dcols.push(sqlitew_column(&"body", &"TEXT"));
    var dpk: List<String> = [];
    dpk.push("id");
    ok = ok && sqlitew_create_table(&mut db, &"docs_src",
        dcols, dpk);
    var doc_rows: List<List<SqliteValue>> = [];
    doc_rows.push([sqlitew_int(1),
        sqlitew_text(&"hello"),
        sqlitew_text(&"world of yev")]);
    doc_rows.push([sqlitew_int(2),
        sqlitew_text(&"other"),
        sqlitew_text(&"nothing here")]);
    ok = ok && sqlitew_insert_many(
        &mut db, &"docs_src", doc_rows).ok;
    ok = ok && sqlitew_create_view(&mut db,
        &"CREATE VIEW v AS SELECT a.id AS id, x, y FROM a JOIN b ON a.id = b.id")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW v2 AS SELECT id, y * 2 AS yy FROM v")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW w(p, q) AS SELECT id, x FROM a")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW circ1 AS SELECT * FROM circ2")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW circ2 AS SELECT * FROM circ1")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW missing_v AS SELECT * FROM nope_table")
        && sqlitew_create_view(&mut db,
            &"CREATE VIEW rec_v AS WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 4) SELECT n FROM t")
        && sqlitew_create_virtual_table(&mut db,
            &"places", &"rtree",
            &"id, x0, x1, y0, y1, +label")
        && sqlitew_create_virtual_table(&mut db,
            &"docs", &"fts5",
            &"title, body, content=docs_src, content_rowid=id")
        && sqlitew_create_virtual_table(&mut db,
            &"docs_cl", &"fts5",
            &"title, content=''");
    if !ok {
        println("setup failed: " + db.error);
        return 1;
    }
    var places: List<List<SqliteValue>> = [];
    places.push([sqlitew_int(1), sqlitew_real(31.0),
        sqlitew_real(31.5), sqlitew_real(30.0),
        sqlitew_real(30.5), sqlitew_text(&"cairo")]);
    places.push([sqlitew_int(2), sqlitew_real(-0.5),
        sqlitew_real(0.0), sqlitew_real(51.0),
        sqlitew_real(51.5), sqlitew_text(&"london")]);
    let places_inserted = sqlitew_insert_many(
        &mut db, &"places", places);
    if !places_inserted.ok {
        println("vtab insert failed: "
            + places_inserted.error);
        return 1;
    }
    attempt_select(&mut db, 1, &"using_id",
        &"SELECT id FROM a JOIN b USING (id)");
    attempt_select(&mut db, 2, &"ambiguous",
        &"SELECT id FROM a JOIN b ON a.id = b.id");
    attempt_select(&mut db, 3, &"ambiguous_empty",
        &"SELECT id FROM e1 JOIN e2 ON e1.id = e2.id");
    attempt_select(&mut db, 4, &"ambiguous_rowid",
        &"SELECT rowid FROM a JOIN b USING (id)");
    attempt(&mut db, 5, &"star_using",
        &"INSERT INTO out SELECT 5, group_concat(id || ':' || x || ':' || y) FROM (SELECT * FROM a JOIN b USING (id))");
    attempt_select(&mut db, 6, &"natural_left",
        &"SELECT group_concat(id) FROM a NATURAL LEFT JOIN b");
    attempt_select(&mut db, 7, &"right_using",
        &"SELECT group_concat(id) FROM a RIGHT JOIN b USING (id)");
    attempt_select(&mut db, 8, &"view",
        &"SELECT group_concat(id || ':' || x || ':' || y) FROM v");
    attempt_select(&mut db, 9, &"view_on_view",
        &"SELECT yy FROM v2");
    attempt_select(&mut db, 10, &"view_cols",
        &"SELECT group_concat(p || ':' || q) FROM w");
    attempt_select(&mut db, 11, &"view_circular",
        &"SELECT count(*) FROM circ1");
    attempt_select(&mut db, 12, &"view_missing",
        &"SELECT count(*) FROM missing_v");
    attempt_select(&mut db, 13, &"view_recursive",
        &"SELECT sum(n) FROM rec_v");
    attempt_select(&mut db, 14, &"rtree_subquery",
        &"SELECT group_concat(label) FROM places WHERE x0 > 0");
    attempt_select(&mut db, 15, &"fts_subquery",
        &"SELECT title FROM docs WHERE body LIKE '%yev%'");
    attempt_select(&mut db, 16, &"fts_contentless",
        &"SELECT count(*) FROM docs_cl");
    attempt_select(&mut db, 17, &"recursive_sum",
        &"WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 5) SELECT sum(n) FROM t");
    attempt_select(&mut db, 18, &"recursive_union",
        &"WITH RECURSIVE t(n) AS (SELECT 1 UNION SELECT n + 1 FROM t WHERE n < 3) SELECT group_concat(n) FROM t");
    attempt_select(&mut db, 19, &"recursive_multi",
        &"WITH RECURSIVE t(n, m) AS (SELECT 1, 2 UNION ALL SELECT n + 1, m + 2 FROM t WHERE n < 3) SELECT group_concat(n || ':' || m) FROM t");
    attempt_select(&mut db, 20, &"recursive_values",
        &"WITH RECURSIVE t(n) AS (VALUES (1), (2) UNION ALL SELECT n + 1 FROM t WHERE n < 4) SELECT group_concat(n) FROM t");
    attempt_select(&mut db, 21, &"recursive_no_keyword",
        &"WITH t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 3) SELECT group_concat(n) FROM t");
    attempt_select(&mut db, 22, &"recursive_tree",
        &"WITH RECURSIVE walk(id, path) AS (SELECT id, name FROM nodes WHERE parent = 0 UNION ALL SELECT nodes.id, walk.path || '/' || nodes.name FROM nodes JOIN walk ON nodes.parent = walk.id) SELECT group_concat(path, ';') FROM walk");
    attempt_select(&mut db, 23, &"recursive_circular",
        &"WITH RECURSIVE t(n) AS (SELECT n FROM t UNION ALL SELECT 1) SELECT count(*) FROM t");
    attempt_select(&mut db, 24, &"recursive_multiple",
        &"WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT (SELECT max(n) FROM t) + 1 FROM t) SELECT count(*) FROM t");
    attempt_select(&mut db, 25, &"recursive_aggregate",
        &"WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT max(n) + 1 FROM t) SELECT count(*) FROM t");
    attempt_select(&mut db, 26, &"recursive_colcount",
        &"WITH RECURSIVE t(n) AS (SELECT 1, 2 UNION ALL SELECT n + 1 FROM t) SELECT count(*) FROM t");
    attempt_select(&mut db, 27, &"values_in",
        &"SELECT count(*) FROM a WHERE id IN (VALUES (1), (3))");
    attempt_select(&mut db, 28, &"values_union",
        &"SELECT group_concat(column1) FROM (VALUES (1), (2) UNION ALL VALUES (3))");
    attempt_select(&mut db, 29, &"qualified_wrong",
        &"SELECT a.y FROM a JOIN b ON a.id = b.id");
    attempt_select(&mut db, 30, &"qualified_right",
        &"SELECT b.y FROM a JOIN b ON a.id = b.id");
    attempt_select(&mut db, 31, &"view_rowid_null",
        &"SELECT rowid IS NULL FROM v");
    attempt_select(&mut db, 32, &"cte_rowid",
        &"WITH t AS (SELECT id FROM a) SELECT rowid FROM t");
    attempt_select(&mut db, 33, &"correlated",
        &"SELECT group_concat(x) FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.id = a.id)");
    attempt_select(&mut db, 34, &"ambiguous_where",
        &"SELECT x FROM a JOIN b ON a.id = b.id WHERE id = 1");
    attempt_select(&mut db, 35, &"natural_on",
        &"SELECT count(*) FROM a NATURAL JOIN b ON a.id = b.id");
    attempt_select(&mut db, 36, &"recursive_earlier_cte",
        &"WITH RECURSIVE base(n) AS (SELECT 10), t(n) AS (SELECT n FROM base UNION ALL SELECT n + 1 FROM t WHERE n < 12) SELECT group_concat(n) FROM t");
    if !sqlitew_close(&mut db) {
        println("close failed: " + db.error);
        return 1;
    }
    println("sqlite_done");
    return 0;
}
'''

# id -> (label, reference SQL or None, expected error or None)
SQLITE_CASES = [
    (1, "using_id", "SELECT id FROM a JOIN b USING (id)", None),
    (2, "ambiguous",
     "SELECT id FROM a JOIN b ON a.id = b.id",
     "ambiguous column name: id"),
    (3, "ambiguous_empty",
     "SELECT id FROM e1 JOIN e2 ON e1.id = e2.id",
     "ambiguous column name: id"),
    (4, "ambiguous_rowid",
     "SELECT rowid FROM a JOIN b USING (id)",
     "ambiguous column name: rowid"),
    (6, "natural_left",
     "SELECT group_concat(id) FROM a NATURAL LEFT JOIN b",
     None),
    (7, "right_using",
     "SELECT group_concat(id) FROM a RIGHT JOIN b USING (id)",
     None),
    (8, "view",
     "SELECT group_concat(id || ':' || x || ':' || y) FROM v",
     None),
    (9, "view_on_view", "SELECT yy FROM v2", None),
    (10, "view_cols",
     "SELECT group_concat(p || ':' || q) FROM w", None),
    (11, "view_circular", "SELECT count(*) FROM circ1",
     "view circ1 is circularly defined"),
    (13, "view_recursive", "SELECT sum(n) FROM rec_v", None),
    (14, "rtree_subquery",
     "SELECT group_concat(label) FROM places WHERE x0 > 0",
     None),
    (15, "fts_subquery",
     "SELECT title FROM docs WHERE body LIKE '%yev%'", None),
    (17, "recursive_sum",
     "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 5) SELECT sum(n) FROM t",
     None),
    (18, "recursive_union",
     "WITH RECURSIVE t(n) AS (SELECT 1 UNION SELECT n + 1 FROM t WHERE n < 3) SELECT group_concat(n) FROM t",
     None),
    (19, "recursive_multi",
     "WITH RECURSIVE t(n, m) AS (SELECT 1, 2 UNION ALL SELECT n + 1, m + 2 FROM t WHERE n < 3) SELECT group_concat(n || ':' || m) FROM t",
     None),
    (20, "recursive_values",
     "WITH RECURSIVE t(n) AS (VALUES (1), (2) UNION ALL SELECT n + 1 FROM t WHERE n < 4) SELECT group_concat(n) FROM t",
     None),
    (21, "recursive_no_keyword",
     "WITH t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 3) SELECT group_concat(n) FROM t",
     None),
    (22, "recursive_tree",
     "WITH RECURSIVE walk(id, path) AS (SELECT id, name FROM nodes WHERE parent = 0 UNION ALL SELECT nodes.id, walk.path || '/' || nodes.name FROM nodes JOIN walk ON nodes.parent = walk.id) SELECT group_concat(path, ';') FROM walk",
     None),
    (23, "recursive_circular",
     "WITH RECURSIVE t(n) AS (SELECT n FROM t UNION ALL SELECT 1) SELECT count(*) FROM t",
     "circular reference: t"),
    (24, "recursive_multiple",
     "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT (SELECT max(n) FROM t) + 1 FROM t) SELECT count(*) FROM t",
     "multiple recursive references: t"),
    (25, "recursive_aggregate",
     "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT max(n) + 1 FROM t) SELECT count(*) FROM t",
     "recursive aggregate queries not supported"),
    (26, "recursive_colcount",
     "WITH RECURSIVE t(n) AS (SELECT 1, 2 UNION ALL SELECT n + 1 FROM t) SELECT count(*) FROM t",
     "table t has 2 values for 1 columns"),
    (27, "values_in",
     "SELECT count(*) FROM a WHERE id IN (VALUES (1), (3))",
     None),
    (28, "values_union",
     "SELECT group_concat(column1) FROM (VALUES (1), (2) UNION ALL VALUES (3))",
     None),
    (29, "qualified_wrong",
     "SELECT a.y FROM a JOIN b ON a.id = b.id",
     "no such column: a.y"),
    (30, "qualified_right",
     "SELECT b.y FROM a JOIN b ON a.id = b.id", None),
    (31, "view_rowid_null", "SELECT rowid IS NULL FROM v", None),
    (32, "cte_rowid",
     "WITH t AS (SELECT id FROM a) SELECT rowid FROM t",
     "no such column: rowid"),
    (33, "correlated",
     "SELECT group_concat(x) FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.id = a.id)",
     None),
    (34, "ambiguous_where",
     "SELECT x FROM a JOIN b ON a.id = b.id WHERE id = 1",
     "ambiguous column name: id"),
    (36, "recursive_earlier_cte",
     "WITH RECURSIVE base(n) AS (SELECT 10), t(n) AS (SELECT n FROM base UNION ALL SELECT n + 1 FROM t WHERE n < 12) SELECT group_concat(n) FROM t",
     None),
]


def sqlite_reference():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE a(id INTEGER, x INTEGER);"
        "CREATE TABLE b(id INTEGER, y INTEGER);"
        "CREATE TABLE e1(id INTEGER, x INTEGER);"
        "CREATE TABLE e2(id INTEGER, y INTEGER);"
        "INSERT INTO a VALUES (1,10),(2,20);"
        "INSERT INTO b VALUES (1,100),(3,300);"
        "CREATE TABLE nodes(id INTEGER, parent INTEGER,"
        " name TEXT);"
        "INSERT INTO nodes VALUES (1,0,'root'),"
        "(2,1,'left'),(3,1,'right'),(4,2,'leaf');"
        "CREATE VIEW v AS SELECT a.id AS id, x, y"
        " FROM a JOIN b ON a.id = b.id;"
        "CREATE VIEW v2 AS SELECT id, y * 2 AS yy FROM v;"
        "CREATE VIEW w(p, q) AS SELECT id, x FROM a;"
        "CREATE VIEW circ1 AS SELECT * FROM circ2;"
        "CREATE VIEW circ2 AS SELECT * FROM circ1;"
        "CREATE VIEW rec_v AS WITH RECURSIVE t(n) AS"
        " (SELECT 1 UNION ALL SELECT n + 1 FROM t"
        " WHERE n < 4) SELECT n FROM t;"
        "CREATE VIRTUAL TABLE places USING rtree"
        "(id, x0, x1, y0, y1, +label);"
        "INSERT INTO places VALUES"
        " (1,31.0,31.5,30.0,30.5,'cairo'),"
        " (2,-0.5,0.0,51.0,51.5,'london');"
        "CREATE VIRTUAL TABLE docs USING fts5(title, body);"
        "INSERT INTO docs VALUES ('hello','world of yev'),"
        " ('other','nothing here');")
    return conn


def sqlite_checks(tmp):
    exe = build(SQLITE_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite17")
    path = tmp / "closure17.db"
    result = run(exe, [path], timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite exit 0", out)
    check("sqlite_done" in out, "sqlite done", out[-2000:])
    conn = sqlite3.connect(str(path))
    stored = dict(conn.execute(
        "SELECT id, msg FROM out").fetchall())
    check(conn.execute("PRAGMA integrity_check")
          .fetchone()[0] == "ok", "sqlite integrity")
    ref = sqlite_reference()
    for case_id, label, sql, error in SQLITE_CASES:
        if error is not None:
            check(f"{label} ok=false err={error}" in out,
                  f"sqlite {label} error", out[-3000:])
            check(case_id not in stored,
                  f"sqlite {label} stored nothing")
            try:
                ref.execute(sql).fetchall()
                ref_error = ""
            except sqlite3.Error as exc:
                ref_error = str(exc)
            check(ref_error == error,
                  f"sqlite {label} reference error",
                  ref_error)
        else:
            check(f"{label} ok=true" in out,
                  f"sqlite {label} ok", out[-3000:])
            expected = ref.execute(sql).fetchone()[0]
            check(stored.get(case_id) == str(expected),
                  f"sqlite {label} value",
                  f"stored={stored.get(case_id)!r} "
                  f"expected={expected!r}")
    # Cases without a direct reference query.
    check(stored.get(5) == "1:10:100",
          "sqlite star_using value", repr(stored.get(5)))
    check("view_missing ok=false err=no such table: "
          "nope_table" in out,
          "sqlite view_missing error", out[-3000:])
    check("fts_contentless ok=false" in out
          and "contentless" in out,
          "sqlite fts_contentless refused", out[-3000:])
    check("natural_on ok=false" in out,
          "sqlite natural_on refused", out[-3000:])


# ------------------------------------------------------------ MQTT bridge PLUS

MQTT_VALIDATE_YEV = r'''
__IMPORT__
fn main() -> Int {
    var bridge = mqtt_bridge_config(&"v",
        &"127.0.0.1", 1883, &"127.0.0.1", 8883);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.has_remote_credentials = true;
    bridge.remote_username = "u";
    bridge.remote_password = "p";
    bridge.remote_auth_method = "SCRAM-SHA-256-PLUS";
    println("no_tls [" + mqtt_bridge_validate(&bridge)
        + "]");
    bridge.remote_tls_ca_pem = "ca";
    println("no_binding ["
        + mqtt_bridge_validate(&bridge) + "]");
    bridge.remote_scram_channel_binding_data = "hash";
    println("configured ["
        + mqtt_bridge_validate(&bridge) + "]");
    let cloned = mqtt_bridge_clone_config(&bridge);
    println("clone_binding "
        + mqtt_bridge_side_channel_binding(
            &cloned, MQTT_BRIDGE_IN));
    bridge.remote_auth_method = "SCRAM-SHA-256";
    println("binding_without_plus ["
        + mqtt_bridge_validate(&bridge) + "]");
    bridge.remote_scram_channel_binding_data = "";
    println("plain_ok ["
        + mqtt_bridge_validate(&bridge) + "]");
    bridge.local_auth_method = "SCRAM-SHA-256-PLUS";
    println("local_no_creds ["
        + mqtt_bridge_validate(&bridge) + "]");
    return 0;
}
'''

BRIDGE_YEV = r'''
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
    let binding = match hex_decode(&arg(6)) {
        Some(bytes) => bytes, None => ""
    };
    let binding_broker = binding.slice(0, binding.len());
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
        config.scram_channel_binding_data =
            binding_broker.slice(
                0, binding_broker.len());
        var tls_config = tls_server_config(
            &chain, &key, &"mqtt");
        return mqtt_broker_serve_tls(
            remote_port, &config, &tls_config);
    });
    sleep_ms(3000);
    var bridge = mqtt_bridge_config(&"live17",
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
    bridge.remote_scram_channel_binding_data =
        binding.slice(0, binding.len());
    bridge.reconnect_attempts = 20;
    bridge.base_delay_ms = 500;
    bridge.max_delay_ms = 2000;
    println("bridge_validate=["
        + mqtt_bridge_validate(&bridge) + "]");
    let bridge_cfg = mqtt_bridge_clone_config(&bridge);
    spawn(|| -> Int {
        let stats = mqtt_bridge_run_n(
            &bridge_cfg, 2, 30000);
        println("bridge_stats ok=" + to_string(stats.ok)
            + " in=" + to_string(stats.forwarded_in)
            + " out=" + to_string(stats.forwarded_out)
            + " err=" + stats.error);
        return 0;
    });
    sleep_ms(5000);
    var local = mqtt5_connect(
        &"127.0.0.1", local_port,
        &mqtt5_connect_options(&"check-local"));
    println("local_ok " + to_string(local.ok)
        + " err=" + local.error);
    mqtt5_subscribe(&mut local.conn, &"local/hum", 1);
    var remote_opts = mqtt5_connect_options(
        &"check-remote");
    remote_opts.username = "remote-user";
    remote_opts.password = "remote-pass";
    remote_opts.has_password = true;
    remote_opts.auth_method = "SCRAM-SHA-256";
    let bare = mqtt_scram_client_first_bare(
        &"remote-user", &"bridgeClientNonce42");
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


def make_certs(tmp):
    ca_key, ca = tmp / "ca.key", tmp / "ca.pem"
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(ca_key), "-out", str(ca),
            "-days", "2", "-subj", "/CN=YEV Test CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    key, csr, cert = (tmp / "server.key",
                      tmp / "server.csr",
                      tmp / "server.pem")
    openssl("req", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(csr),
            "-subj", "/CN=localhost")
    openssl("x509", "-req", "-in", str(csr), "-CA", str(ca),
            "-CAkey", str(ca_key), "-set_serial", "0x2001",
            "-days", "2", "-out", str(cert),
            "-extfile", "/dev/stdin",
            inp="subjectAltName=DNS:localhost,IP:127.0.0.1\n"
                "extendedKeyUsage=serverAuth\n")
    chain = tmp / "chain.pem"
    chain.write_text(cert.read_text() + ca.read_text())
    der = subprocess.run(
        ["openssl", "x509", "-in", str(cert),
         "-outform", "DER"],
        capture_output=True, timeout=60, check=True).stdout
    binding = hashlib.sha256(der).hexdigest()
    return ca, chain, key, binding


def mqtt_checks(tmp):
    exe = build(MQTT_VALIDATE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "mqtt17validate")
    result = run(exe, timeout=120)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "mqtt validate exit 0", out)
    markers(out, [
        "no_tls [bridge remote SCRAM-PLUS needs TLS "
        "on that side]",
        "no_binding [bridge remote SCRAM-PLUS needs "
        "channel binding data]",
        "configured []",
        "clone_binding hash",
        "binding_without_plus [bridge remote "
        "SCRAM-PLUS needs channel binding data]",
        "plain_ok []",
        "local_no_creds [bridge local SCRAM needs "
        "username/password and no static auth data]",
    ], "mqtt validate")

    ca, chain, key, binding = make_certs(tmp)
    exe = build(BRIDGE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "bridge17")
    result = run(
        exe,
        [free_port(), free_port(), ca, chain, key,
         binding],
        timeout=240)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "bridge exit 0", out)
    markers(out, [
        "bridge_validate=[]",
        "local_ok true",
        "remote_ok true",
        "got_remote remote/temp=21",
        "got_local local/hum=40",
        "bridge_stats ok=true in=1 out=1 err=",
    ], "bridge")


# ------------------------------------------------------------ contracts

def contracts_checks(tmp):
    cases = [
        ("proven", """
__IMPORT__
fn clamp_lo(x: Int, lo: Int) -> Int
    requires lo >= 0
    ensures result >= lo
    ensures result >= x
{
    if x < lo { return lo; }
    return x;
}
fn twice(x: Int) -> Int
    requires x > 0 && x < 100
    ensures result == 2 * x
    ensures result > x
{
    let y = x + x;
    return y;
}
fn magnitude(x: Int) -> Int
    ensures result >= 0
    ensures result >= x
{
    return abs(x);
}
fn bounded(x: Int) -> Int
    ensures result >= 0
    ensures result <= 10
{
    return clamp(x, 0, 10);
}
fn main() -> Int { return clamp_lo(1, 2); }
""", 0, ["prove: clamp_lo ensures[0] proven",
         "prove: clamp_lo ensures[1] proven",
         "prove: twice ensures[0] proven",
         "prove: magnitude ensures[1] proven",
         "prove: bounded ensures[1] proven",
         "contracts: 8 proven, 0 refuted, 0 unproven"]),
        ("refuted", """
fn f(x: Int) -> Int
    requires x > 0
    ensures result < x
{
    return x + 1;
}
fn main() -> Int { return f(1); }
""", 1, ["prove: f ensures[0] refuted",
         "contracts: 0 proven, 1 refuted, 0 unproven"]),
        # Closure batch 18: a square is proven by the
        # product relaxation; this clause stays
        # undecided under it (unproven, never refuted).
        ("unproven", """
fn f(x: Int) -> Int
    requires x > 1
    ensures result > x + 1
{
    return x * x;
}
fn main() -> Int { return f(2); }
""", 0, ["prove: f ensures[0] unproven "
         "(non-linear/division relaxation does not "
         "decide this clause)",
         "contracts: 0 proven, 0 refuted, 1 unproven"]),
        ("old_and_guard", """
fn f(x: Int) -> Int
    requires x >= 0
    ensures result == old(x) + 1
{
    guard x >= 0 else { return 0; }
    return x + 1;
}
fn main() -> Int { return f(1); }
""", 0, ["prove: f ensures[0] proven"]),
    ]
    for name, source, expected_rc, expected in cases:
        src = tmp / f"contracts_{name}.yev"
        src.write_text(source.replace(
            "__IMPORT__", imp(tmp, "math.yev")))
        result = subprocess.run(
            [str(YEVC), "check", "--prove-contracts",
             str(src)],
            capture_output=True, text=True, timeout=300)
        out = result.stdout + result.stderr
        check(result.returncode == expected_rc,
              f"contracts {name} exit {expected_rc}", out)
        markers(out, expected, f"contracts {name}")
    # Plain check is unchanged; the flag is check-only.
    src = tmp / "contracts_proven.yev"
    result = subprocess.run(
        [str(YEVC), "check", str(src)],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 0
          and "prove:" not in result.stdout,
          "contracts plain check unchanged",
          result.stdout + result.stderr)
    result = subprocess.run(
        [str(YEVC), "build", "--prove-contracts", str(src),
         "-o", str(tmp / "nope")],
        capture_output=True, text=True, timeout=60)
    check(result.returncode != 0
          and "only valid with `check`"
          in result.stdout + result.stderr,
          "contracts flag is check-only",
          result.stdout + result.stderr)


# ------------------------------------------------------------ inheritance

INHERITANCE_YEV = r'''
abstract class Animal {
    pub name: String,
    pub abstract fn speak(self: &Self) -> String;
}
class Dog extends Animal {
    pub breed: String,
    pub init(name: String, breed: String) {
        return Dog { name: name, breed: breed };
    }
    pub override fn speak(self: &Self) -> String {
        return "woof";
    }
}
final class Cat extends Animal {
    pub lives: Int = 9,
    pub init(name: String) {
        return Cat { name: name };
    }
    pub override fn speak(self: &Self) -> String {
        return "meow";
    }
}
fn breed_of(a: Animal) -> String {
    let Dog { breed, .. } = a else {
        return "not-dog";
    };
    return breed;
}
fn main() -> Int {
    let rex: Animal = Dog::new("rex", "lab");
    println("breed " + breed_of(rex));
    let tom: Animal = Cat::new("tom");
    println("breed " + breed_of(tom));
    return 0;
}
'''

EXACT_STRUCT_YEV = r'''
struct Point { x: Int, y: Int }
fn main() -> Int {
    let p = Point { x: 3, y: 4 };
    let Point { x, y } = p else { return 0; };
    println(to_string(x + y));
    return 0;
}
'''


def inheritance_checks(tmp):
    exe = build(INHERITANCE_YEV, tmp, "inherit17")
    result = run(exe, timeout=120)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "inheritance exit 0", out)
    markers(out, ["breed lab", "breed not-dog"],
            "inheritance")
    src = tmp / "exact_struct.yev"
    src.write_text(EXACT_STRUCT_YEV)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o",
         str(tmp / "exact_struct")],
        capture_output=True, text=True, timeout=300)
    check(result.returncode != 0
          and "always matches" in result.stderr,
          "inheritance exact struct let-else refused",
          result.stdout + result.stderr)


# ------------------------------------------------------------ example + audit

def example_checks(tmp):
    example = ROOT / "examples" / "closure17_b.yev"
    result = subprocess.run(
        [str(YEVC), "check", "--prove-contracts",
         str(example)],
        capture_output=True, text=True, timeout=300)
    out = result.stdout + result.stderr
    check(result.returncode == 0,
          "example prove-contracts exit 0", out)
    markers(out, [
        "prove: clamp_at_least ensures[0] proven",
        "contracts: 2 proven, 0 refuted, 0 unproven",
    ], "example")
    exe = tmp / "closure17_b_example"
    result = subprocess.run(
        [str(YEVC), "build", str(example), "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    check(result.returncode == 0, "example build",
          result.stdout + result.stderr)
    db_path = tmp / "example.db"
    result = run(exe, [db_path], timeout=180)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "example exit 0", out)
    markers(out, [
        "breed lab / not-dog",
        "plus configured: []",
        "sqlite trigger ok",
    ], "example")
    conn = sqlite3.connect(str(db_path))
    stored = dict(conn.execute(
        "SELECT id, msg FROM out").fetchall())
    check(stored == {
        1: "1:10:100", 2: "cairo", 3: "15",
        4: "1", 5: "1,2",
    }, "example sqlite values", repr(stored))


def audit_checks():
    units = sorted((ROOT / "std").glob("*.yev"))
    check(len(units) == 118, "audit no new std units",
          f"{len(units)} units")


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        sqlite_checks(tmp)
        mqtt_checks(tmp)
        contracts_checks(tmp)
        inheritance_checks(tmp)
        example_checks(tmp)
        audit_checks()
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
