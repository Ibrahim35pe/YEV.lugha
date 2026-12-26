#!/usr/bin/env python3
"""Closure batch 18 track C checks (stages 4-7 remainders).

- SQLite window functions in subqueries/trigger SELECTs/
  views: ranking, ntile, lag/lead, first/last/nth_value,
  aggregate window functions with FILTER, PARTITION BY,
  ROWS/RANGE/GROUPS frames with EXCLUDE, named WINDOW
  definitions, window in ORDER BY, DISTINCT and GROUP BY
  interaction. Every success value and every error
  message is cross-checked against Python sqlite3 on
  the same rows.
- SQLite dbstat rows computed from the page image,
  compared row-for-row with Python sqlite3's dbstat on
  the same file, in both directions (YEV-created and
  Python-created databases, interior pages, index
  pages and overflow chains included).
- Contracts: `yevc check --prove-contracts` through the
  product/division relaxation (square, product signs,
  remainder bounds, quotient bounds, compound
  assignment), with relaxation-undecided clauses
  reported unproven, never refuted.
- Inheritance: abstract associated (virtual associated)
  methods -- obligation, override marking, dispatch by
  subclass name, abstract-call refusal.
- Example: examples/closure18_c.yev end to end.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
Sequential by design (one check at a time); scratch
space lives under target/ on disk, not /tmp.
"""
import os
import re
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


# ------------------------------------------------------------ SQLite windows

# Each query returns (id, v) rows; the harness wraps it
# in group_concat(... ORDER BY id) so one text value
# captures the whole result deterministically.
WINDOW_QUERIES = [
    ("row_number_rank",
     "SELECT id, row_number() OVER (PARTITION BY g "
     "ORDER BY x) || ',' || rank() OVER (ORDER BY x) "
     "|| ',' || dense_rank() OVER (ORDER BY x) AS v "
     "FROM t"),
    ("percent_cume",
     "SELECT id, round(percent_rank() OVER "
     "(ORDER BY x), 4) || ',' || round(cume_dist() "
     "OVER (ORDER BY x), 4) AS v "
     "FROM t"),
    ("ntile",
     "SELECT id, ntile(2) OVER (ORDER BY x) || ',' "
     "|| ntile(10) OVER (ORDER BY x) AS v FROM t"),
    ("lag_lead",
     "SELECT id, coalesce(cast(lag(x) OVER "
     "(ORDER BY x) AS TEXT), '~') || ',' "
     "|| coalesce(cast(lead(x, 2, 999) OVER "
     "(ORDER BY x) AS TEXT), '~') || ',' "
     "|| coalesce(cast(lag(x, -1) OVER (ORDER BY x) "
     "AS TEXT), '~') AS v FROM t"),
    ("lag_offset_expr",
     "SELECT id, coalesce(cast(lag(x, g) OVER "
     "(ORDER BY id) AS TEXT), '~') AS v FROM t"),
    ("first_last_nth",
     "SELECT id, coalesce(cast(first_value(x) OVER "
     "(PARTITION BY g ORDER BY x) AS TEXT), '~') "
     "|| ',' || coalesce(cast(last_value(x) OVER "
     "(PARTITION BY g ORDER BY x ROWS BETWEEN "
     "UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) "
     "AS TEXT), '~') || ',' "
     "|| coalesce(cast(nth_value(x, 2) OVER "
     "(PARTITION BY g ORDER BY x ROWS BETWEEN "
     "UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) "
     "AS TEXT), '~') AS v FROM t"),
    ("agg_partition",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(PARTITION BY g) AS TEXT), '~') || ',' "
     "|| count(*) OVER (PARTITION BY g) || ',' "
     "|| count(x) OVER (PARTITION BY g) || ',' "
     "|| coalesce(cast(round(avg(x) OVER "
     "(PARTITION BY g), 4) AS TEXT), '~') "
     "AS v FROM t"),
    ("agg_running_peers",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(PARTITION BY g ORDER BY x) AS TEXT), '~') "
     "AS v FROM t"),
    ("agg_min_max_concat",
     "SELECT id, coalesce(cast(min(x) OVER "
     "(PARTITION BY g) AS TEXT), '~') || ',' "
     "|| coalesce(cast(max(x) OVER (PARTITION BY g) "
     "AS TEXT), '~') || ',' "
     "|| coalesce(group_concat(x, '-') OVER "
     "(PARTITION BY g ORDER BY x), '~') || ',' "
     "|| coalesce(string_agg(x, '+') OVER "
     "(PARTITION BY g), '~') || ',' "
     "|| total(x) OVER (PARTITION BY g) AS v FROM t"),
    ("agg_filter",
     "SELECT id, count(*) FILTER (WHERE x > 10) OVER "
     "(PARTITION BY g) || ',' "
     "|| coalesce(cast(sum(x) FILTER (WHERE x > 10) "
     "OVER () AS TEXT), '~') AS v FROM t"),
    ("frame_rows",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(ORDER BY x ROWS BETWEEN 1 PRECEDING AND "
     "1 FOLLOWING) AS TEXT), '~') AS v FROM t"),
    ("frame_rows_shorthand",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(PARTITION BY g ORDER BY x ROWS 1 PRECEDING) "
     "AS TEXT), '~') AS v FROM t"),
    ("frame_range_offset",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(ORDER BY x RANGE BETWEEN 5 PRECEDING AND "
     "5 FOLLOWING) AS TEXT), '~') || ',' "
     "|| count(*) OVER (ORDER BY x RANGE BETWEEN "
     "5 PRECEDING AND 5 FOLLOWING) AS v FROM t"),
    ("frame_range_desc",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(ORDER BY x DESC RANGE BETWEEN 5 PRECEDING "
     "AND CURRENT ROW) AS TEXT), '~') AS v FROM t"),
    ("frame_groups",
     "SELECT id, count(*) OVER (ORDER BY x GROUPS "
     "BETWEEN 1 PRECEDING AND 1 FOLLOWING) AS v "
     "FROM t"),
    ("frame_exclude_current",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING "
     "AND UNBOUNDED FOLLOWING EXCLUDE CURRENT ROW) "
     "AS TEXT), '~') AS v FROM t"),
    ("frame_exclude_group_ties",
     "SELECT id, coalesce(cast(sum(x) OVER "
     "(ORDER BY x RANGE BETWEEN UNBOUNDED PRECEDING "
     "AND UNBOUNDED FOLLOWING EXCLUDE GROUP) "
     "AS TEXT), '~') || ',' "
     "|| coalesce(cast(sum(x) OVER (ORDER BY x "
     "RANGE BETWEEN UNBOUNDED PRECEDING AND "
     "UNBOUNDED FOLLOWING EXCLUDE TIES) AS TEXT), "
     "'~') AS v FROM t"),
    ("named_window",
     "SELECT id, coalesce(cast(sum(x) OVER w "
     "AS TEXT), '~') || ',' || rank() OVER "
     "(w ORDER BY x) AS v FROM t "
     "WINDOW w AS (PARTITION BY g)"),
    ("named_window_of_window",
     "SELECT id, coalesce(cast(sum(x) OVER w2 "
     "AS TEXT), '~') AS v FROM t "
     "WINDOW w AS (PARTITION BY g), "
     "w2 AS (w ORDER BY x)"),
    ("window_no_from",
     "SELECT 1 AS id, row_number() OVER () AS v"),
    ("window_scalar_expr",
     "SELECT id, abs(rank() OVER (ORDER BY x)) "
     "+ coalesce(sum(x) OVER (PARTITION BY g), 0) "
     "AS v FROM t"),
    ("window_distinct",
     "SELECT g * 100 + rn AS id, rn AS v FROM "
     "(SELECT DISTINCT g, row_number() OVER "
     "(PARTITION BY g) AS rn FROM t)"),
    ("window_group_by",
     "SELECT g AS id, sum(sum(x)) OVER () || ',' "
     "|| rank() OVER (ORDER BY sum(x)) AS v "
     "FROM t GROUP BY g"),
    ("window_group_bare",
     "SELECT g AS id, sum(x) OVER () AS v "
     "FROM t GROUP BY g"),
    ("window_having",
     "SELECT g AS id, row_number() OVER "
     "(ORDER BY g) AS v FROM t GROUP BY g "
     "HAVING sum(x) > 10"),
    ("window_join",
     "SELECT a.id AS id, row_number() OVER "
     "(PARTITION BY a.g ORDER BY b.x) AS v "
     "FROM t a JOIN t b ON a.id = b.id"),
    ("window_view",
     "SELECT id, rn || ',' "
     "|| coalesce(cast(s AS TEXT), '~') AS v "
     "FROM win_v"),
    ("window_order_by_only",
     "SELECT id, x AS v FROM t ORDER BY "
     "row_number() OVER (PARTITION BY g "
     "ORDER BY x DESC), id"),
]

WINDOW_ERRORS = [
    ("misuse_where",
     "SELECT id, x AS v FROM t WHERE "
     "row_number() OVER () > 1"),
    ("misuse_group",
     "SELECT g AS id, x AS v FROM t GROUP BY "
     "row_number() OVER ()"),
    ("misuse_having",
     "SELECT g AS id, x AS v FROM t GROUP BY g "
     "HAVING row_number() OVER () > 1"),
    ("misuse_aggregate",
     "SELECT 1 AS id, sum(row_number() OVER ()) "
     "AS v FROM t"),
    ("misuse_nested",
     "SELECT id, lag(row_number() OVER ()) OVER () "
     "AS v FROM t"),
    ("misuse_no_over",
     "SELECT id, lag(x) AS v FROM t"),
    ("distinct_window_agg",
     "SELECT id, sum(DISTINCT x) OVER "
     "(PARTITION BY g) AS v FROM t"),
    ("agg_order_window",
     "SELECT id, group_concat(x ORDER BY x) OVER "
     "(PARTITION BY g) AS v FROM t"),
    ("filter_non_agg",
     "SELECT id, row_number() FILTER "
     "(WHERE x > 10) OVER () AS v FROM t"),
    ("no_such_window",
     "SELECT id, sum(x) OVER nosuch AS v FROM t"),
    ("override_partition",
     "SELECT id, sum(x) OVER (w PARTITION BY x) "
     "AS v FROM t WINDOW w AS (PARTITION BY g)"),
    ("override_order",
     "SELECT id, sum(x) OVER (w ORDER BY x) "
     "AS v FROM t WINDOW w AS (ORDER BY g)"),
    ("override_frame",
     "SELECT id, sum(x) OVER (w ROWS BETWEEN "
     "1 PRECEDING AND CURRENT ROW) AS v FROM t "
     "WINDOW w AS (PARTITION BY g ROWS BETWEEN "
     "CURRENT ROW AND 1 FOLLOWING)"),
    ("frame_unsupported",
     "SELECT id, sum(x) OVER (ORDER BY x ROWS "
     "BETWEEN CURRENT ROW AND 1 PRECEDING) AS v "
     "FROM t"),
    ("range_multi_order",
     "SELECT id, sum(x) OVER (ORDER BY x, g RANGE "
     "BETWEEN 5 PRECEDING AND CURRENT ROW) AS v "
     "FROM t"),
    ("ntile_zero",
     "SELECT id, ntile(0) OVER () AS v FROM t"),
    ("nth_zero",
     "SELECT id, nth_value(x, 0) OVER () AS v "
     "FROM t"),
    ("row_number_arg",
     "SELECT id, row_number(1) OVER () AS v FROM t"),
    ("unknown_window_fn",
     "SELECT id, foo(x) OVER () AS v FROM t"),
    ("min_two_args_window",
     "SELECT id, min(x, 1) OVER () AS v FROM t"),
    ("frame_offset_negative",
     "SELECT id, sum(x) OVER (ORDER BY x RANGE "
     "BETWEEN -5 PRECEDING AND CURRENT ROW) AS v "
     "FROM t"),
    ("frame_offset_column",
     "SELECT id, sum(x) OVER (ORDER BY x ROWS "
     "BETWEEN g PRECEDING AND CURRENT ROW) AS v "
     "FROM t"),
    ("compound_order_window",
     "SELECT id, x AS v FROM t UNION SELECT id, x "
     "FROM t ORDER BY row_number() OVER ()"),
]

SQLITE_YEV = r'''
__IMPORT__
fn cols3(a: &String, b: &String, c: &String)
        -> List<SqliteWColumn> {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(a, &"INTEGER"));
    cols.push(sqlitew_column(b, &"INTEGER"));
    cols.push(sqlitew_column(c, &"INTEGER"));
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
            + ", (SELECT group_concat(id || '=' || "
            + "coalesce(cast(v AS TEXT), '~'), ',' "
            + "ORDER BY id) FROM (" + select_sql
            + ")))"));
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 4096);
    if !db.ok { println(db.error); return 1; }
    var pk: List<String> = [];
    pk.push("id");
    var no_pk: List<String> = [];
    var ok = sqlitew_create_table(&mut db, &"t",
            cols3(&"id", &"g", &"x"), no_pk);
    var rows: List<List<SqliteValue>> = [];
    rows.push([sqlitew_int(1), sqlitew_int(1),
        sqlitew_int(10)]);
    rows.push([sqlitew_int(2), sqlitew_int(1),
        sqlitew_int(20)]);
    rows.push([sqlitew_int(3), sqlitew_int(1),
        sqlitew_int(20)]);
    rows.push([sqlitew_int(4), sqlitew_int(2),
        sqlitew_int(5)]);
    rows.push([sqlitew_int(5), sqlitew_int(2),
        sqlitew_null()]);
    rows.push([sqlitew_int(6), sqlitew_int(3),
        sqlitew_int(7)]);
    ok = ok && sqlitew_insert_many(
        &mut db, &"t", rows).ok;
    var ocols: List<SqliteWColumn> = [];
    ocols.push(sqlitew_column(&"id", &"INTEGER"));
    ocols.push(sqlitew_column(&"msg", &"TEXT"));
    ok = ok && sqlitew_create_table(&mut db, &"out",
            ocols, sqlitew_copy_strings(&pk));
    var tcols: List<SqliteWColumn> = [];
    tcols.push(sqlitew_column(&"id", &"INTEGER"));
    tcols.push(sqlitew_column(&"z", &"INTEGER"));
    ok = ok && sqlitew_create_table(&mut db, &"trig",
            tcols, pk);
    ok = ok && sqlitew_create_view(&mut db,
        &"CREATE VIEW win_v AS SELECT id, row_number() OVER (PARTITION BY g ORDER BY x) AS rn, sum(x) OVER (PARTITION BY g ORDER BY x) AS s FROM t");
    if !ok {
        println("setup failed: " + db.error);
        return 1;
    }
__ATTEMPTS__
    let closed = sqlitew_close(&mut db);
    println("close " + to_string(closed));
    return 0;
}
'''


def sqlite_window_checks(tmp):
    attempts = ""
    queries = WINDOW_QUERIES + WINDOW_ERRORS
    for idx, (label, sql) in enumerate(queries, start=1):
        esc = sql.replace("\\", "\\\\").replace('"', '\\"')
        attempts += (
            f'    attempt_select(&mut db, {idx}, '
            f'&"{label}", &"{esc}");\n')
    # ORDER BY window sequence: ids in window order.
    attempts += (
        '    attempt(&mut db, 900, &"window_order_seq",\n'
        '        &"INSERT INTO out VALUES (900, (SELECT '
        'group_concat(id, \',\') FROM (SELECT id FROM t '
        'ORDER BY row_number() OVER (PARTITION BY g '
        'ORDER BY x DESC), id)))");\n')
    source = SQLITE_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev"))
    source = source.replace("__ATTEMPTS__", attempts)
    exe = build(source, tmp, "sqlite18")
    db_path = tmp / "window.db"
    result = run(exe, [db_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite window run",
          out[-2000:])
    markers(out, ["close true"], "sqlite window")

    # Independent oracle: same rows in Python sqlite3.
    oracle = sqlite3.connect(":memory:")
    oracle.execute("CREATE TABLE t(id, g, x)")
    oracle.executemany(
        "INSERT INTO t VALUES (?, ?, ?)",
        [(1, 1, 10), (2, 1, 20), (3, 1, 20),
         (4, 2, 5), (5, 2, None), (6, 3, 7)])
    oracle.execute(
        "CREATE VIEW win_v AS SELECT id, "
        "row_number() OVER (PARTITION BY g ORDER BY x) "
        "AS rn, sum(x) OVER (PARTITION BY g ORDER BY x) "
        "AS s FROM t")
    conn = sqlite3.connect(db_path)
    check(conn.execute(
        "PRAGMA integrity_check").fetchone() == ("ok",),
        "sqlite window integrity")
    got = dict(conn.execute("SELECT id, msg FROM out"))
    for idx, (label, sql) in enumerate(
            WINDOW_QUERIES, start=1):
        wrapped = (
            "SELECT group_concat(id || '=' || "
            "coalesce(cast(v AS TEXT), '~'), ',' "
            f"ORDER BY id) FROM ({sql})")
        expected = oracle.execute(wrapped).fetchone()[0]
        check(got.get(idx) == expected,
              f"window {label} matches sqlite3",
              f"yev={got.get(idx)!r} py={expected!r}")
        check(f"{label} ok=true" in out,
              f"window {label} fired", out[-1000:])
    base = len(WINDOW_QUERIES)
    for j, (label, sql) in enumerate(WINDOW_ERRORS):
        idx = base + j + 1
        try:
            oracle.execute(
                "SELECT group_concat(id || '=' || "
                "coalesce(cast(v AS TEXT), '~'), ',' "
                f"ORDER BY id) FROM ({sql})").fetchall()
            py_error = ""
        except sqlite3.Error as exc:
            py_error = str(exc)
        check(py_error != "",
              f"window error {label} is an error in sqlite3",
              sql)
        line = next(
            (ln for ln in out.splitlines()
             if ln.startswith(label + " ")), "")
        check("ok=false" in line or "create=false" in line,
              f"window error {label} refused", line)
        check(py_error in line,
              f"window error {label} message matches",
              f"py={py_error!r} yev={line!r}")
        check(idx not in got,
              f"window error {label} wrote nothing")
    expected_seq = oracle.execute(
        "SELECT group_concat(id, ',') FROM "
        "(SELECT id FROM t ORDER BY row_number() OVER "
        "(PARTITION BY g ORDER BY x DESC), id)"
    ).fetchone()[0]
    check(got.get(900) == expected_seq,
          "window ORDER BY sequence matches sqlite3",
          f"yev={got.get(900)!r} py={expected_seq!r}")
    conn.close()
    oracle.close()


# ------------------------------------------------------------ dbstat

DBSTAT_YEV = r'''
__IMPORT__
fn print_stat(db: &mut SqliteWDb, table: &String)
        -> Unit {
    let rows = sqlitew_rows(db, table);
    println("stat_err=" + db.error);
    var i = 0;
    while i < rows.len() {
        let v = &rows[i].record.values;
        println("stat " + v[0].s + "|" + v[1].s + "|"
            + to_string(v[2].i) + "|" + v[3].s + "|"
            + to_string(v[4].i) + "|"
            + to_string(v[5].i) + "|"
            + to_string(v[6].i) + "|"
            + to_string(v[7].i) + "|"
            + to_string(v[8].i) + "|"
            + to_string(v[9].i));
        i = i + 1;
    }
}
fn main() -> Int {
    if arg(2) == "create" {
        var db = sqlitew_create(&arg(1), 512);
        if !db.ok { println(db.error); return 1; }
        var cols: List<SqliteWColumn> = [];
        cols.push(sqlitew_column(&"a", &"INTEGER"));
        cols.push(sqlitew_column(&"b", &"TEXT"));
        var no_pk: List<String> = [];
        var ok = sqlitew_create_table(&mut db, &"t",
            cols, sqlitew_copy_strings(&no_pk));
        var rows: List<List<SqliteValue>> = [];
        var i = 0;
        while i < 200 {
            var text = "";
            var k = 0;
            while k < 100 {
                text += "x";
                k = k + 1;
            }
            rows.push([sqlitew_int(i),
                sqlitew_text(&text)]);
            i = i + 1;
        }
        var big = "";
        var k2 = 0;
        while k2 < 5000 {
            big += "y";
            k2 = k2 + 1;
        }
        rows.push([sqlitew_int(999),
            sqlitew_text(&big)]);
        ok = ok && sqlitew_insert_many(
            &mut db, &"t", rows).ok;
        var icols: List<SqliteWIndexCol> = [];
        icols.push(sqlitew_index_col(&"a"));
        ok = ok && sqlitew_create_index(
            &mut db, &"ti", &"t", icols, false);
        var ucols: List<SqliteWColumn> = [];
        ucols.push(sqlitew_column(&"z", &"INTEGER"));
        ok = ok && sqlitew_create_table(&mut db, &"u",
            ucols, no_pk);
        ok = ok && sqlitew_create_virtual_table(
            &mut db, &"st", &"dbstat", &"");
        if !ok {
            println("setup " + db.error);
            return 1;
        }
        print_stat(&mut db, &"st");
        println("close "
            + to_string(sqlitew_close(&mut db)));
        return 0;
    }
    var db = sqlitew_open(&arg(1));
    if !db.ok { println(db.error); return 1; }
    print_stat(&mut db, &"st");
    println("close " + to_string(sqlitew_close(&mut db)));
    return 0;
}
'''


def parse_stat(out):
    rows = []
    for line in out.splitlines():
        if line.startswith("stat "):
            parts = line[5:].split("|")
            rows.append((
                parts[0], parts[1], int(parts[2]),
                parts[3], int(parts[4]), int(parts[5]),
                int(parts[6]), int(parts[7]),
                int(parts[8]), int(parts[9])))
    return rows


def dbstat_checks(tmp):
    source = DBSTAT_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev"))
    exe = build(source, tmp, "dbstat18")
    # YEV creates; YEV rows vs Python dbstat same file.
    db_path = tmp / "stat_yev.db"
    result = run(exe, [db_path, "create"])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "dbstat yev create run",
          out[-2000:])
    check("stat_err=\n" in out, "dbstat yev no error", out)
    yev_rows = parse_stat(out)
    conn = sqlite3.connect(db_path)
    py_rows = conn.execute(
        "SELECT name, path, pageno, pagetype, ncell, "
        "payload, unused, mx_payload, pgoffset, pgsize "
        "FROM st").fetchall()
    check(sorted(yev_rows) == sorted(py_rows),
          "dbstat rows match sqlite3 (yev-created)",
          f"yev {len(yev_rows)} rows, py {len(py_rows)}; "
          f"first diff "
          f"{next((r for r in sorted(yev_rows) if r not in py_rows), None)}")
    check(any(r[3] == "internal" for r in yev_rows),
          "dbstat interior pages present")
    check(any(r[3] == "overflow" for r in yev_rows),
          "dbstat overflow pages present")
    check(any(r[0] == "ti" for r in yev_rows),
          "dbstat index pages present")
    check(conn.execute(
        "PRAGMA integrity_check").fetchone() == ("ok",),
        "dbstat yev-created integrity")
    conn.close()
    # Python creates; YEV reads the same rows.
    py_path = tmp / "stat_py.db"
    conn = sqlite3.connect(py_path)
    conn.execute("PRAGMA page_size=512")
    conn.execute("CREATE TABLE t(a, b)")
    conn.executemany(
        "INSERT INTO t VALUES (?, ?)",
        [(i, "x" * 100) for i in range(200)])
    conn.execute("INSERT INTO t VALUES (999, ?)",
                 ("y" * 5000,))
    conn.execute("CREATE INDEX ti ON t(a)")
    conn.execute("CREATE TABLE u(z)")
    conn.executemany("INSERT INTO u VALUES (?)",
                     [(i,) for i in range(200)])
    conn.commit()
    conn.execute("DELETE FROM u")
    conn.commit()
    conn.execute("CREATE VIRTUAL TABLE st USING dbstat")
    conn.commit()
    py_rows = conn.execute(
        "SELECT name, path, pageno, pagetype, ncell, "
        "payload, unused, mx_payload, pgoffset, pgsize "
        "FROM st").fetchall()
    conn.close()
    result = run(exe, [py_path, "open"])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "dbstat yev open run",
          out[-2000:])
    yev_rows = parse_stat(out)
    check(sorted(yev_rows) == sorted(py_rows),
          "dbstat rows match sqlite3 (python-created)",
          f"yev {len(yev_rows)} rows, py {len(py_rows)}; "
          f"first diff "
          f"{next((r for r in sorted(yev_rows) if r not in py_rows), None)}")
    check(not any(r[0] == "st" for r in yev_rows),
          "dbstat has no row for itself")


# ------------------------------------------------------------ contracts

def contracts_checks(tmp):
    cases = [
        ("relaxation_proven", """
fn square(x: Int) -> Int
    ensures result >= 0
{ return x * x; }
fn product(x: Int, y: Int) -> Int
    requires x >= 0
    requires y >= 0
    ensures result >= 0
{ return x * y; }
fn remainder(x: Int) -> Int
    requires x >= 0
    ensures result >= 0
    ensures result <= 1
{ return x % 2; }
fn half(x: Int) -> Int
    requires x >= 0
    ensures result >= 0
    ensures result * 2 <= x
{ return x / 2; }
fn compound(x: Int) -> Int
    ensures result >= 0
{
    var y = x;
    y *= y;
    return y;
}
fn main() -> Int {
    return square(1) + product(2, 3) + remainder(4)
        + half(5) + compound(6);
}
""", 0, ["prove: square ensures[0] proven",
         "prove: product ensures[0] proven",
         "prove: remainder ensures[0] proven",
         "prove: remainder ensures[1] proven",
         "prove: half ensures[0] proven",
         "prove: half ensures[1] proven",
         "prove: compound ensures[0] proven",
         "contracts: 7 proven, 0 refuted, 0 unproven"]),
        ("relaxation_undecided", """
fn f(x: Int) -> Int
    requires x > 1
    ensures result > x + 1
{ return x * x; }
fn main() -> Int { return f(2); }
""", 0, ["prove: f ensures[0] unproven "
         "(non-linear/division relaxation does not "
         "decide this clause)",
         "contracts: 0 proven, 0 refuted, 1 unproven"]),
        ("still_refuted", """
fn f(x: Int) -> Int
    requires x > 0
    ensures result < x
{ return x + 1; }
fn main() -> Int { return f(1); }
""", 1, ["prove: f ensures[0] refuted",
         "contracts: 0 proven, 1 refuted, 0 unproven"]),
    ]
    for label, source, exit_code, expected in cases:
        src = tmp / f"contracts_{label}.yev"
        src.write_text(source)
        result = subprocess.run(
            [str(YEVC), "check", "--prove-contracts",
             str(src)],
            capture_output=True, text=True, timeout=120)
        out = result.stdout + result.stderr
        check(result.returncode == exit_code,
              f"contracts {label} exit",
              f"{result.returncode} != {exit_code}: {out}")
        markers(out, expected, f"contracts {label}")


# ------------------------------------------------------------ inheritance

INHERITANCE_YEV = r'''
abstract class Shape {
    pub abstract fn make() -> Shape;
    pub abstract fn area(self: &Self) -> Int;
}
class Circle extends Shape {
    pub r: Int,
    pub init(r: Int) { return Circle { r: r }; }
    pub override fn make() -> Circle {
        return Circle { r: 2 };
    }
    pub override fn area(self: &Self) -> Int {
        return self.r * self.r * 3;
    }
}
abstract class Polygon extends Shape {
    pub abstract fn sides(self: &Self) -> Int;
}
class Square extends Polygon {
    pub s: Int,
    pub init(s: Int) { return Square { s: s }; }
    pub override fn make() -> Square {
        return Square { s: 3 };
    }
    pub override fn area(self: &Self) -> Int {
        return self.s * self.s;
    }
    pub override fn sides(self: &Self) -> Int {
        return 4;
    }
}
fn main() -> Int {
    println("circle " + to_string(Circle::make().area()));
    println("square " + to_string(Square::make().area())
        + " sides " + to_string(Square::make().sides()));
    let shape: Shape = Square::make();
    println("as shape " + to_string(shape.area()));
    return 0;
}
'''

INHERITANCE_ERRORS = [
    ("missing_impl", """
abstract class Shape {
    pub abstract fn make() -> Shape;
    pub abstract fn area(self: &Self) -> Int;
}
class Square extends Shape {
    pub s: Int,
    pub init(s: Int) { return Square { s: s }; }
    pub override fn area(self: &Self) -> Int {
        return self.s * self.s;
    }
}
fn main() -> Int { return 0; }
""", "does not implement abstract method `make`"),
    ("no_override_mark", """
abstract class Shape {
    pub abstract fn make() -> Shape;
    pub abstract fn area(self: &Self) -> Int;
}
class Circle extends Shape {
    pub r: Int,
    pub init(r: Int) { return Circle { r: r }; }
    pub fn make() -> Circle { return Circle { r: 1 }; }
    pub override fn area(self: &Self) -> Int {
        return self.r * 3;
    }
}
fn main() -> Int { return Circle::make().area(); }
""", "mark it `override`"),
    ("abstract_call", """
abstract class Shape {
    pub abstract fn make() -> Shape;
    pub abstract fn area(self: &Self) -> Int;
}
class Circle extends Shape {
    pub r: Int,
    pub init(r: Int) { return Circle { r: r }; }
    pub override fn make() -> Circle {
        return Circle { r: 1 };
    }
    pub override fn area(self: &Self) -> Int {
        return self.r * 3;
    }
}
fn main() -> Int { return Shape::make().area(); }
""", "cannot call abstract associated function "
     "`Shape::make`"),
    ("bad_return", """
abstract class Shape {
    pub abstract fn make() -> Shape;
    pub abstract fn area(self: &Self) -> Int;
}
class Circle extends Shape {
    pub r: Int,
    pub init(r: Int) { return Circle { r: r }; }
    pub override fn make() -> Int { return 1; }
    pub override fn area(self: &Self) -> Int {
        return self.r * 3;
    }
}
fn main() -> Int { return 0; }
""", "is not a subtype of"),
]


def inheritance_checks(tmp):
    exe = build(INHERITANCE_YEV, tmp, "inheritance18")
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "inheritance run", out)
    markers(out, ["circle 12", "square 9 sides 4",
                  "as shape 9"], "inheritance")
    for label, source, expected in INHERITANCE_ERRORS:
        src = tmp / f"inh_{label}.yev"
        src.write_text(source)
        result = subprocess.run(
            [str(YEVC), "check", str(src)],
            capture_output=True, text=True, timeout=120)
        out = result.stdout + result.stderr
        check(result.returncode != 0,
              f"inheritance {label} refused", out)
        check(expected in out,
              f"inheritance {label} message", out)


# ------------------------------------------------------------ example

def example_checks(tmp):
    exe = tmp / "closure18_c"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure18_c.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    db_path = tmp / "example.db"
    result = run(exe, [db_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "example runs", out)
    markers(out, [
        "circle area 12",
        "square area 9",
        "square_nonneg(-7) 49",
        "remainder_bit(41) 1",
        "half_at_most(41) 20",
        "window fired=true",
        "dbstat rows 6",
        "dbstat t / page 2 leaf ncell 5",
        "close true",
    ], "example")
    conn = sqlite3.connect(db_path)
    check(conn.execute("SELECT msg FROM out").fetchall()
          == [("1:1:10:3,2:2:50:4,3:3:50:4,4:1:5:2,"
               "5:2:~:1",)],
          "example window result in sqlite3")
    check(conn.execute(
        "PRAGMA integrity_check").fetchone() == ("ok",),
        "example integrity")
    conn.close()
    result = subprocess.run(
        [str(YEVC), "check", "--prove-contracts",
         str(ROOT / "examples" / "closure18_c.yev")],
        capture_output=True, text=True, timeout=120)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "example prove exit", out)
    markers(out, [
        "contracts: 5 proven, 0 refuted, 0 unproven",
    ], "example prove")


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        sqlite_window_checks(tmp)
        dbstat_checks(tmp)
        contracts_checks(tmp)
        inheritance_checks(tmp)
        example_checks(tmp)
    print(f"closure18 stage47: "
          f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
