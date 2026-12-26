#!/usr/bin/env python3
"""Closure batch 19 track B checks (stages 4-7 remainders).

- SQLite (stage 4/6): INSERT OR / REPLACE / UPDATE OR
  into views and tables with SQLite's statement-global
  conflict algorithm (an explicit clause governs its
  trigger subprogram, overriding trigger-body clauses;
  an inner upsert tail still applies), ON CONFLICT into
  a view refused as "cannot UPSERT a view", BEFORE
  triggers firing for rows a constraint then rejects,
  and complex-view OLD-row enumeration (join, grouping,
  ordering/limit, compound, WITH, VALUES, subquery,
  view-on-view) for UPDATE/DELETE through INSTEAD OF
  triggers. Every scenario runs the same statement in
  Python sqlite3 (the independent oracle) and through
  the YEV writer on an identical database file, then
  compares the outcome (ok / exact error) and the full
  contents of the named tables; the YEV-written file
  must also pass sqlite3 integrity_check.
- Graphics3d (stage 7): the painter renderer clips
  triangles crossing the near/far planes instead of
  dropping them whole (filled and wireframe), counts
  source triangles with a visible part, and still
  culls backfaces / fully-behind geometry.
- Inheritance (stage 4/5): compile-time reflection
  (field_names!/field_count!/has_field!/variant_names!/
  type_name!) sees imported struct/enum/class types,
  a local subclass of an imported parent flattens
  root-to-leaf, and names/transitive imports resolve.
- Contracts (stage 7): `yevc check --prove-contracts`
  proves imported files too (owner reported as
  file::name), product magnitudes, and variable-divisor
  division/remainder bounds; relaxation-undecided
  clauses stay unproven, never refuted.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
Sequential by design; scratch under target/.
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


# ------------------------------------------------------------ SQLite

# (label, setup SQL, statement, tables to compare)
VIEW = (
    "create table t(a int primary key, b text"
    " check(b <> 'bad'));"
    "create table log(x);"
    "create view v as select a, b from t;"
    "create trigger ti instead of insert on v begin"
    " insert into log values('pre');"
    " insert into t values(new.a, new.b);"
    " insert into log values('post'); end;"
    "insert into t values(1, 'x');")
SCENARIOS = [
    ("view_insert_or_ignore_dup", VIEW,
     "insert or ignore into v values(1, 'y')", ["t", "log"]),
    ("view_insert_or_ignore_check", VIEW,
     "insert or ignore into v values(2, 'bad')", ["t", "log"]),
    ("view_insert_or_replace", VIEW,
     "insert or replace into v values(1, 'z')", ["t", "log"]),
    ("view_replace_verb", VIEW,
     "replace into v values(1, 'w')", ["t", "log"]),
    ("view_insert_or_abort", VIEW,
     "insert or abort into v values(1, 'q')", ["t", "log"]),
    ("view_insert_or_fail", VIEW,
     "insert or fail into v values(1, 'q')", ["t", "log"]),
    ("view_insert_or_rollback", VIEW,
     "insert or rollback into v values(1, 'q')", ["t", "log"]),
    ("view_insert_plain_dup", VIEW,
     "insert into v values(1, 'q')", ["t", "log"]),
    ("view_upsert_refused", VIEW,
     "insert into v values(1, 'y')"
     " on conflict(a) do update set b = excluded.b",
     ["t", "log"]),
    ("view_upsert_nothing_refused", VIEW,
     "insert into v values(2, 'y') on conflict do nothing",
     ["t", "log"]),
    ("view_insert_or_ignore_multi", VIEW,
     "insert or ignore into v select 1, 'm'"
     " union all select 3, 'n' union all select 1, 'o'",
     ["t", "log"]),
    ("view_insert_or_fail_multi", VIEW,
     "insert or fail into v select 3, 'n'"
     " union all select 1, 'o' union all select 4, 'p'",
     ["t", "log"]),
    ("view_no_trigger_or_ignore",
     "create table t(a); create view v as select a from t;",
     "insert or ignore into v values(1)", ["t"]),
    ("view_no_trigger_upsert",
     "create table t(a); create view v as select a from t;",
     "insert into v values(1) on conflict do nothing", ["t"]),
    ("view_no_trigger_zero_rows",
     "create table t(a); create view v as select a from t;",
     "insert into v select 1 where 0", ["t"]),
    ("view_no_trigger_update_zero",
     "create table t(a); create view v as select a from t;",
     "update v set a = 1 where 0", ["t"]),
    ("view_explicit_inner_ignore_outer_replace",
     "create table t(a int primary key, b);"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert or ignore into t values(new.a, new.b); end;"
     "insert into t values(1, 'x');",
     "insert or replace into v values(1, 'y')", ["t"]),
    ("view_explicit_inner_replace_outer_ignore",
     "create table t(a int primary key, b);"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert or replace into t values(new.a, new.b); end;"
     "insert into t values(1, 'x');",
     "insert or ignore into v values(1, 'y')", ["t"]),
    ("view_explicit_inner_replace_plain_outer",
     "create table t(a int primary key, b);"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert or replace into t values(new.a, new.b); end;"
     "insert into t values(1, 'x');",
     "insert into v values(1, 'y')", ["t"]),
    ("nested_view_or_ignore",
     "create table t(a int primary key, b);"
     "create view v1 as select a, b from t;"
     "create view v2 as select a, b from v1;"
     "create trigger i2 instead of insert on v2 begin"
     " insert into v1 values(new.a, new.b); end;"
     "create trigger i1 instead of insert on v1 begin"
     " insert into t values(new.a, new.b); end;"
     "insert into t values(1, 'x');",
     "insert or ignore into v2 values(1, 'y')", ["t"]),
    ("nested_view_or_replace",
     "create table t(a int primary key, b);"
     "create view v1 as select a, b from t;"
     "create view v2 as select a, b from v1;"
     "create trigger i2 instead of insert on v2 begin"
     " insert into v1 values(new.a, new.b); end;"
     "create trigger i1 instead of insert on v1 begin"
     " insert into t values(new.a, new.b); end;"
     "insert into t values(1, 'x');",
     "insert or replace into v2 values(1, 'z')", ["t"]),
    ("view_fk_never_ignored",
     "create table p(a int primary key);"
     "create table t(a int primary key,"
     " b references p(a));"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert into t values(new.a, new.b); end;"
     "insert into p values(1);",
     "insert or ignore into v values(1, 99)", ["t", "p"]),
    ("view_notnull_ignored",
     "create table t(a int primary key, b not null);"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert into t values(new.a, new.b); end;",
     "insert or ignore into v values(1, null)", ["t"]),
    ("view_notnull_replace_errors",
     "create table t(a int primary key, b not null);"
     "create view v as select a, b from t;"
     "create trigger ti instead of insert on v begin"
     " insert into t values(new.a, new.b); end;",
     "insert or replace into v values(2, null)", ["t"]),
    # UPDATE OR on tables and views
    ("table_update_or_ignore_unique",
     "create table t(a int primary key, b unique);"
     "create table log(x);"
     "create trigger tb before update on t begin"
     " insert into log values('before' || old.a); end;"
     "create trigger ta after update on t begin"
     " insert into log values('after' || old.a); end;"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or ignore t set b = 'y' where a = 1",
     ["t", "log"]),
    ("table_update_or_replace_unique",
     "create table t(a int primary key, b unique);"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or replace t set b = 'y' where a = 1", ["t"]),
    ("table_update_or_ignore_check",
     "create table t(a int primary key, c check(c > 0));"
     "insert into t values(1, 1);",
     "update or ignore t set c = -1 where a = 1", ["t"]),
    ("table_update_or_replace_check_errors",
     "create table t(a int primary key, c check(c > 0));"
     "insert into t values(1, 1);",
     "update or replace t set c = -1 where a = 1", ["t"]),
    ("table_update_or_ignore_notnull",
     "create table t(a int primary key, b not null);"
     "create table log(x);"
     "create trigger tb before update on t begin"
     " insert into log values('b'); end;"
     "insert into t values(1, 'x');",
     "update or ignore t set b = null where a = 1",
     ["t", "log"]),
    ("table_update_or_ignore_multi",
     "create table t(a int primary key, b unique);"
     "insert into t values(1, 'x'), (2, 'y'), (3, 'z');",
     "update or ignore t set b = 'y'", ["t"]),
    ("table_update_or_fail_multi",
     "create table t(a int primary key, b unique);"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or fail t set b = 'p'", ["t"]),
    ("table_update_or_abort_multi",
     "create table t(a int primary key, b unique);"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or abort t set b = 'p'", ["t"]),
    ("table_update_or_replace_fk_cascade",
     "create table t(a int primary key, b unique);"
     "create table u(x references t(b) on delete cascade);"
     "insert into t values(1, 'x'), (2, 'y');"
     "insert into u values('y');",
     "update or replace t set b = 'y' where a = 1",
     ["t", "u"]),
    ("table_update_rowid_conflict_ignore",
     "create table t(a int primary key, b);"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or ignore t set a = 2 where a = 1", ["t"]),
    ("table_update_rowid_conflict_replace",
     "create table t(a int primary key, b);"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or replace t set a = 2 where a = 1", ["t"]),
    ("view_update_or_ignore",
     "create table t(a int primary key, b unique);"
     "create view v as select a, b from t;"
     "create trigger tu instead of update on v begin"
     " update t set a = new.a, b = new.b"
     " where a = old.a; end;"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or ignore v set b = 'y' where a = 1", ["t"]),
    ("view_update_or_replace",
     "create table t(a int primary key, b unique);"
     "create view v as select a, b from t;"
     "create trigger tu instead of update on v begin"
     " update t set a = new.a, b = new.b"
     " where a = old.a; end;"
     "insert into t values(1, 'x'), (2, 'y');",
     "update or replace v set b = 'y' where a = 1", ["t"]),
    # Statement-global conflict algorithm through triggers
    ("trigger_body_inherits_outer_ignore",
     "create table t(a int primary key);"
     "create table log(a int primary key, b);"
     "insert into log values(1, 'old');"
     "create trigger tr after insert on t begin"
     " insert or replace into log values(new.a, 'new');"
     " end;",
     "insert or ignore into t values(1)", ["t", "log"]),
    ("trigger_body_explicit_plain_outer",
     "create table t(a int primary key);"
     "create table log(a int primary key, b);"
     "insert into log values(1, 'old');"
     "create trigger tr after insert on t begin"
     " insert or replace into log values(new.a, 'new');"
     " end;",
     "insert into t values(1)", ["t", "log"]),
    ("inner_upsert_under_outer_ignore",
     "create table t(a int primary key);"
     "create table log(a int primary key, b);"
     "insert into log values(1, 'old');"
     "create trigger tr after insert on t begin"
     " insert into log values(new.a, 'new')"
     " on conflict(a) do update set b = 'upd'; end;",
     "insert or ignore into t values(1)", ["t", "log"]),
    ("before_trigger_fires_insert_ignore",
     "create table t(a int primary key, b not null unique);"
     "create table log(x);"
     "create trigger tb before insert on t begin"
     " insert into log values('b' || new.a); end;"
     "create trigger ta after insert on t begin"
     " insert into log values('a' || new.a); end;"
     "insert into t values(1, 'x');",
     "insert or ignore into t values(2, null)",
     ["t", "log"]),
    ("before_trigger_fires_insert_ignore_dup",
     "create table t(a int primary key, b not null unique);"
     "create table log(x);"
     "create trigger tb before insert on t begin"
     " insert into log values('b' || new.a); end;"
     "create trigger ta after insert on t begin"
     " insert into log values('a' || new.a); end;"
     "insert into t values(1, 'x');",
     "insert or ignore into t values(1, 'y')",
     ["t", "log"]),
]

COMPLEX_BASE = (
    "create table a(id int primary key, x);"
    "create table b(id int primary key, y);"
    "create table log(x);"
    "insert into a values(1, 10), (2, 20), (3, 30);"
    "insert into b values(1, 100), (2, 200), (4, 400);")
COMPLEX = [
    ("complex_join_update", COMPLEX_BASE
     + "create view v as select a.id as id, a.x as x,"
       " b.y as y from a join b on b.id = a.id;"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.id || ':' || old.x"
       " || ':' || old.y || '->' || new.y); end;",
     "update v set y = 999 where id >= 1", ["log"]),
    ("complex_join_delete", COMPLEX_BASE
     + "create view v as select a.id as id, a.x as x,"
       " b.y as y from a join b on b.id = a.id;"
       "create trigger td instead of delete on v begin"
       " insert into log values(old.id || ':' || old.y);"
       " delete from a where id = old.id; end;",
     "delete from v where x > 10", ["a", "log"]),
    ("complex_group_update", COMPLEX_BASE
     + "create view v as select x % 20 as g, count(*) as n,"
       " sum(x) as s from a group by x % 20;"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.g || ':' || old.n"
       " || ':' || old.s); end;",
     "update v set s = 0", ["log"]),
    ("complex_order_limit_delete", COMPLEX_BASE
     + "create view v as select id, x from a"
       " order by x desc limit 2;"
       "create trigger td instead of delete on v begin"
       " insert into log values(old.id); end;",
     "delete from v", ["log"]),
    ("complex_compound_update", COMPLEX_BASE
     + "create view v as select id, x from a where id < 3"
       " union all select id, y from b where id > 2;"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.id || ':' || old.x);"
       " end;",
     "update v set x = 0 where id >= 2", ["log"]),
    ("complex_with_delete", COMPLEX_BASE
     + "create view v as with q as"
       " (select id, x * 2 as dx from a)"
       " select id, dx from q where dx > 20;"
       "create trigger td instead of delete on v begin"
       " insert into log values(old.id || ':' || old.dx);"
       " end;",
     "delete from v", ["log"]),
    ("complex_values_update", COMPLEX_BASE
     + "create view v(id, x) as values(1, 'one'),"
       " (2, 'two');"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.id || ':' || old.x);"
       " end;",
     "update v set x = 'z' where id = 2", ["log"]),
    ("complex_subquery_delete", COMPLEX_BASE
     + "create view v as select id, x,"
       " (select y from b where b.id = a.id) as y from a;"
       "create trigger td instead of delete on v begin"
       " insert into log values(old.id || ':'"
       " || coalesce(old.y, -1)); end;",
     "delete from v where id <> 2", ["log"]),
    ("complex_window_update", COMPLEX_BASE
     + "create view v as select id,"
       " row_number() over (order by x desc) as rn from a;"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.id || ':' || old.rn);"
       " end;",
     "update v set rn = 0", ["log"]),
    ("view_on_view_delete", COMPLEX_BASE
     + "create view v1 as select id, x from a where x >= 20;"
       "create view v as select id, x + 1 as xp from v1;"
       "create trigger td instead of delete on v begin"
       " insert into log values(old.id || ':' || old.xp);"
       " end;",
     "delete from v", ["log"]),
    ("complex_distinct_update", COMPLEX_BASE
     + "create view v as select distinct x % 20 as g"
       " from a;"
       "create trigger tu instead of update on v begin"
       " insert into log values(old.g); end;",
     "update v set g = 7", ["log"]),
]

RUNNER = """
fn main() -> Int {
    var db = sqlitew_open(&arg(1));
    if !db.ok { println("open-error " + db.error); return 1; }
    let _ = sqlitew_set_foreign_keys(&mut db, true);
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    var pk: List<String> = [];
    pk.push("id");
    if !sqlitew_create_table(&mut db, &"__trig", cols,
            sqlitew_copy_strings(&pk)) {
        println("setup-error " + db.error);
        return 1;
    }
    let trig = "CREATE TRIGGER __go AFTER INSERT ON __trig"
        + " BEGIN " + arg(2) + "; END";
    if !sqlitew_create_trigger(&mut db, &trig) {
        println("trigger-error " + db.error);
        return 1;
    }
    var row: List<SqliteValue> = [];
    row.push(sqlitew_int(1));
    let result = sqlitew_insert(&mut db, &"__trig", row);
    if result.ok {
        println("ok");
    } else {
        println("error " + result.error);
    }
    return 0;
}
"""


def dump_tables(path, tables):
    conn = sqlite3.connect(path)
    try:
        out = {}
        for table in tables:
            out[table] = conn.execute(
                f'select * from "{table}"').fetchall()
        integrity = conn.execute(
            "pragma integrity_check").fetchone()[0]
        return out, integrity
    finally:
        conn.close()


def sqlite_scenarios(tmp, runner):
    for label, setup, stmt, tables in SCENARIOS + COMPLEX:
        # Oracle: identical file, statement run directly.
        oracle_path = tmp / f"{label}-oracle.db"
        conn = sqlite3.connect(oracle_path)
        conn.isolation_level = None
        conn.execute("pragma foreign_keys=on")
        conn.executescript(setup)
        try:
            conn.execute(stmt)
            oracle_outcome = "ok"
        except sqlite3.Error as exc:
            oracle_outcome = f"error {exc}"
        conn.close()
        oracle_dump, _ = dump_tables(oracle_path, tables)

        yev_path = tmp / f"{label}-yev.db"
        conn = sqlite3.connect(yev_path)
        conn.isolation_level = None
        conn.execute("pragma foreign_keys=on")
        conn.executescript(setup)
        conn.close()
        result = run(runner, [yev_path, stmt])
        yev_outcome = result.stdout.strip()
        yev_dump, integrity = dump_tables(yev_path, tables)
        check(yev_outcome == oracle_outcome,
              f"sqlite {label} outcome",
              f"yev={yev_outcome!r} oracle={oracle_outcome!r}"
              f" stderr={result.stderr[-500:]}")
        check(yev_dump == oracle_dump,
              f"sqlite {label} tables",
              f"yev={yev_dump} oracle={oracle_dump}")
        check(integrity == "ok",
              f"sqlite {label} integrity", integrity)


# ------------------------------------------------------------ graphics3d

GFX_PROGRAM = """
fn tri_mesh(a: Vec3, b: Vec3, c: Vec3) -> G3Mesh {
    var mesh = g3_mesh_new();
    let _ = g3_mesh_add_face(&mut mesh, a, b, c,
                             gfx_rgb(255, 0, 0));
    return mesh;
}
fn colored(canvas: &GfxCanvas) -> Int {
    var n = 0;
    var i = 0;
    while i < canvas.pixels.len() {
        if canvas.pixels[i] != 0 { n = n + 1; }
        i = i + 1;
    }
    return n;
}
fn main() -> Int {
    let camera = g3_camera_new(g3_vec(0.0, 0.0, 0.0),
                               g3_vec(0.0, 0.0, -1.0));
    let light = g3_vec(0.0, 0.0, 1.0);
    // One vertex behind the camera (z = +1), two in
    // front: the clipped polygon must still draw.
    let crossing = tri_mesh(g3_vec(0.0, 1.0, 1.0),
                            g3_vec(-1.0, -1.0, -2.0),
                            g3_vec(1.0, -1.0, -2.0));
    var canvas = gfx_canvas_new(64, 64, 0);
    let drawn = g3_render(&mut canvas, &crossing,
                          &camera, &light, false);
    println("crossing drawn=" + to_string(drawn)
        + " colored=" + to_string(colored(&canvas))
        + " center="
        + to_string(canvas.pixels[40 * 64 + 32] != 0));
    var wire = gfx_canvas_new(64, 64, 0);
    let wire_drawn = g3_render(&mut wire, &crossing,
                               &camera, &light, true);
    println("wire drawn=" + to_string(wire_drawn)
        + " colored=" + to_string(colored(&wire)));
    // Fully behind the camera: nothing.
    let behind = tri_mesh(g3_vec(0.0, 1.0, 2.0),
                          g3_vec(-1.0, -1.0, 2.0),
                          g3_vec(1.0, -1.0, 2.0));
    var canvas2 = gfx_canvas_new(64, 64, 0);
    let drawn2 = g3_render(&mut canvas2, &behind,
                           &camera, &light, false);
    println("behind drawn=" + to_string(drawn2)
        + " colored=" + to_string(colored(&canvas2)));
    // Crossing the far plane (far = 100).
    let far_tri = tri_mesh(g3_vec(0.0, 50.0, -200.0),
                           g3_vec(-50.0, -50.0, -50.0),
                           g3_vec(50.0, -50.0, -50.0));
    var canvas3 = gfx_canvas_new(64, 64, 0);
    let drawn3 = g3_render(&mut canvas3, &far_tri,
                           &camera, &light, false);
    println("far drawn=" + to_string(drawn3)
        + " colored=" + to_string(colored(&canvas3)));
    // Fully in front, front-facing: unchanged behaviour.
    let front = tri_mesh(g3_vec(0.0, 1.0, -3.0),
                         g3_vec(-1.0, -1.0, -3.0),
                         g3_vec(1.0, -1.0, -3.0));
    var canvas4 = gfx_canvas_new(64, 64, 0);
    let drawn4 = g3_render(&mut canvas4, &front,
                           &camera, &light, false);
    println("front drawn=" + to_string(drawn4)
        + " colored=" + to_string(colored(&canvas4)));
    // Backface (reversed winding) still culled filled,
    // drawn wireframe.
    let back = tri_mesh(g3_vec(0.0, 1.0, -3.0),
                        g3_vec(1.0, -1.0, -3.0),
                        g3_vec(-1.0, -1.0, -3.0));
    var canvas5 = gfx_canvas_new(64, 64, 0);
    let drawn5 = g3_render(&mut canvas5, &back,
                           &camera, &light, false);
    var canvas6 = gfx_canvas_new(64, 64, 0);
    let drawn6 = g3_render(&mut canvas6, &back,
                           &camera, &light, true);
    println("backface filled=" + to_string(drawn5)
        + " wire=" + to_string(drawn6));
    return 0;
}
"""


def graphics_checks(tmp):
    exe = build(imp(tmp, "graphics3d.yev") + GFX_PROGRAM,
                tmp, "gfx19")
    result = run(exe)
    out = result.stdout
    check(result.returncode == 0, "graphics program runs",
          result.stderr[-500:])
    for marker in ["crossing drawn=1", "center=true",
                   "wire drawn=1", "behind drawn=0",
                   "behind drawn=0 colored=0",
                   "far drawn=1", "front drawn=1",
                   "backface filled=0 wire=1"]:
        check(marker in out, f"graphics marker {marker!r}",
              out)
    for line in out.splitlines():
        if "colored=" in line and "behind" not in line:
            n = int(line.rsplit("colored=", 1)[1].split()[0])
            check(n > 50, f"graphics pixels {line!r}")


# ------------------------------------------------------------ reflection

def reflection_checks(tmp):
    (tmp / "refl_lib.yev").write_text(
        "class Animal { pub name: String,"
        " pub fn speak(self: &Self) -> String"
        " { return \"...\"; } }\n"
        "struct Point { x: Int, y: Int }\n"
        "enum Color { Red, Green, Blue }\n")
    (tmp / "refl_mid.yev").write_text(
        'import "refl_lib.yev";\n'
        "class Dog extends Animal { pub breed: String,"
        " pub override fn speak(self: &Self) -> String"
        " { return \"woof\"; } }\n")
    show = (
        "fn show(xs: List<String>) -> String {"
        " var s = \"\"; var i = 0;"
        " while i < xs.len() {"
        " if i > 0 { s = s + \",\"; }"
        " s = s + xs[i]; i = i + 1; }"
        " return s; }\n")
    exe = build(
        'import "refl_mid.yev";\n' + show
        + "class Puppy extends Dog { pub cute: Bool }\n"
        + "fn main() -> Int {\n"
        + " println(show(field_names!(Animal)));\n"
        + " println(show(field_names!(Dog)));\n"
        + " println(show(field_names!(Puppy)));\n"
        + " println(show(field_names!(Point)));\n"
        + " println(to_string(field_count!(Point)));\n"
        + " println(show(variant_names!(Color)));\n"
        + " println(to_string(variant_count!(Color)));\n"
        + " println(type_name!(Point));\n"
        + " println(to_string(has_field!(Puppy,"
        + " \"name\")));\n"
        + " println(to_string(has_field!(Point,"
        + " \"z\")));\n"
        + " return 0; }\n",
        tmp, "refl19")
    result = run(exe)
    expected = ["name", "name,breed", "name,breed,cute",
                "x,y", "2", "Red,Green,Blue", "3",
                "Point", "true", "false"]
    check(result.stdout.splitlines() == expected,
          "reflection imported/transitive/subclass",
          f"{result.stdout!r} {result.stderr[-500:]}")
    # Names import with rename.
    exe = build(
        'import "refl_lib.yev" { Point as Pt,'
        ' Color as Hue };\n' + show
        + "fn main() -> Int {"
        + " println(show(field_names!(Pt)));"
        + " println(show(variant_names!(Hue)));"
        + " return 0; }\n",
        tmp, "refl19names")
    result = run(exe)
    check(result.stdout.splitlines()
          == ["x,y", "Red,Green,Blue"],
          "reflection names-import rename",
          f"{result.stdout!r} {result.stderr[-500:]}")
    # Unknown type still refused by name.
    src = tmp / "refl_bad.yev"
    src.write_text(
        "fn main() -> Int {"
        " return field_count!(Nope); }\n")
    result = subprocess.run(
        [str(YEVC), "check", str(src)],
        capture_output=True, text=True, timeout=120)
    check(result.returncode != 0
          and "reflection cannot see type `Nope`"
          in result.stderr,
          "reflection unknown type refused",
          result.stderr[-500:])


# ------------------------------------------------------------ contracts

def contract_checks(tmp):
    (tmp / "contracts_lib.yev").write_text(
        "fn lib_square(x: Int) -> Int\n"
        "    ensures result >= 0\n"
        "    ensures result >= x\n"
        "{\n    return x * x;\n}\n"
        "fn lib_rem(x: Int, y: Int) -> Int\n"
        "    requires x >= 0\n    requires y > 0\n"
        "    ensures result >= 0\n"
        "    ensures result < y\n"
        "{\n    return x % y;\n}\n")
    root = tmp / "contracts_root.yev"
    root.write_text(
        'import "contracts_lib.yev";\n'
        "fn div_bound(x: Int, y: Int) -> Int\n"
        "    requires x >= 0\n    requires y > 0\n"
        "    ensures result >= 0\n"
        "    ensures result <= x\n"
        "{\n    return x / y;\n}\n"
        "fn undecided(x: Int) -> Int\n"
        "    requires x > 1\n"
        "    ensures result > x + 1\n"
        "{\n    return x * x;\n}\n"
        "fn main() -> Int {\n"
        "    return lib_square(2) + lib_rem(7, 3)"
        " + div_bound(7, 3) + undecided(2);\n}\n")
    result = subprocess.run(
        [str(YEVC), "check", "--prove-contracts",
         str(root)],
        capture_output=True, text=True, timeout=300)
    out = result.stdout
    check(result.returncode == 0,
          "contracts prove exit 0", out + result.stderr)
    for marker in [
            "contracts_lib.yev::lib_square ensures[0] proven",
            "contracts_lib.yev::lib_square ensures[1] proven",
            "contracts_lib.yev::lib_rem ensures[0] proven",
            "contracts_lib.yev::lib_rem ensures[1] proven",
            "prove: div_bound ensures[0] proven",
            "prove: div_bound ensures[1] proven",
            "prove: undecided ensures[0] unproven"]:
        check(marker in out, f"contracts marker {marker!r}",
              out)
    check("contracts: 6 proven, 0 refuted, 1 unproven"
          in out, "contracts summary", out)
    # A refuted imported clause fails the check.
    (tmp / "contracts_bad_lib.yev").write_text(
        "fn bad(x: Int) -> Int\n"
        "    requires x > 0\n"
        "    ensures result < x\n"
        "{\n    return x + 1;\n}\n")
    bad_root = tmp / "contracts_bad_root.yev"
    bad_root.write_text(
        'import "contracts_bad_lib.yev";\n'
        "fn main() -> Int { return bad(1); }\n")
    result = subprocess.run(
        [str(YEVC), "check", "--prove-contracts",
         str(bad_root)],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 1
          and "contracts_bad_lib.yev::bad ensures[0] refuted"
          in result.stdout,
          "contracts imported refuted fails",
          result.stdout + result.stderr)


def example_checks(tmp):
    exe = tmp / "closure19_b_example"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure19_b.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    db_path = tmp / "closure19_b_example.db"
    result = run(exe, [db_path])
    out = result.stdout
    check(result.returncode == 0, "example runs",
          out + result.stderr)
    for marker in ["view rows after or-ignore: 1",
                   "complex view log: 2:20:200,1:10:100",
                   "painter crossing drawn: 1",
                   "reflection Dog fields: name,breed",
                   "remainder_bit(41, 6) 5"]:
        check(marker in out, f"example marker {marker!r}",
              out)
    _, integrity = dump_tables(db_path, ["t"])
    check(integrity == "ok", "example db integrity",
          integrity)
    result = subprocess.run(
        [str(YEVC), "check", "--prove-contracts",
         str(ROOT / "examples" / "closure19_b.yev")],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 0
          and "0 refuted" in result.stdout,
          "example contracts prove",
          result.stdout + result.stderr)


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        runner = build(
            imp(tmp, "sqlite_write.yev") + RUNNER,
            tmp, "sqlite19_runner")
        sqlite_scenarios(tmp, runner)
        graphics_checks(tmp)
        reflection_checks(tmp)
        contract_checks(tmp)
        example_checks(tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
