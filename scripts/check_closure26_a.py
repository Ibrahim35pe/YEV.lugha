#!/usr/bin/env python3
"""Closure batch 26 track A checks: stage 6/5 tails.

Differential Stage 0 vs self-host parser/checker/compiler
for Int128/UInt128/Float16, RAII destructors, generic
impl owners with associated types, Array variable
lengths/equality, dyn move-only, rich-import closure
shadowing and unknown functions in generic templates;
plus AES/GHASH constant-time source audit against FIPS
197 / SP 800-38D vectors, and SQLite busy_timeout +
WAL reader registration beside a live Python sqlite3
connection. No new std units. Blocked tracks untouched;
phone proof last.

Run:  python3 scripts/check_closure26_a.py
Env:  TOOLS_DIR=<dir with parser/checker/compiler>
      YEVC=<stage0 yevc>
"""
import fcntl
import os
import shutil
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
TMP = ROOT / "target" / "check-tmp" / "closure26-a"
TOOLS = Path(os.environ.get("TOOLS_DIR", TMP / "tools"))
CHECKS = 0
FAILURES = []


def run(cmd, timeout=600):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(cmd, capture_output=True,
                       text=True, timeout=timeout, env=env)
    return r.returncode, r.stdout, r.stderr


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def build_tools():
    if os.environ.get("TOOLS_DIR"):
        return
    TOOLS.mkdir(parents=True, exist_ok=True)
    for name in ("parser", "checker", "compiler"):
        rc, out, err = run(
            [str(YEVC), "build",
             str(ROOT / "selfhost" / f"{name}.yev"),
             "-o", str(TOOLS / name)])
        check(f"build self-host {name}", rc == 0,
              err[-400:])


def fixture(name, files):
    d = TMP / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    return d


def diff(name, files, main="main.yev"):
    d = fixture(name, files)
    m = d / main
    rc, out, err = run([str(YEVC), "build", str(m),
                        "-o", str(d / "bin0")])
    if rc != 0:
        check(name, False, f"stage0 build: {err[-400:]}")
        return
    rc, want, err = run([str(d / "bin0")])
    ok = rc == 0
    detail = ""
    for t in ("parser", "checker"):
        rc2, o2, e2 = run([str(TOOLS / t), str(m)])
        if rc2 != 0:
            ok = False
            detail += f" {t}: {e2[-300:]}"
    rc2, o2, e2 = run([str(TOOLS / "compiler"), str(m),
                       str(d / "p.s")])
    if rc2 != 0:
        ok = False
        detail += f" compiler: {e2[-300:]}"
    else:
        rc2, o2, e2 = run(["cc", "-nostdlib", "-static",
                           str(d / "p.s"),
                           "-o", str(d / "bin1")])
        if rc2 != 0:
            ok = False
            detail += f" link: {e2[-300:]}"
        else:
            rc2, got, e2 = run([str(d / "bin1")])
            if got != want:
                ok = False
                detail += (f" stdout want {want!r}"
                           f" got {got!r}")
    check(name, ok, detail)


def reject(name, files, code, frag,
           tools=("checker", "compiler")):
    d = fixture(name, files)
    m = d / "main.yev"
    rc, o, e = run([str(YEVC), "check", str(m)])
    ok = rc != 0 and code in e
    detail = "" if ok else f" stage0 rc={rc} {e[-300:]}"
    for t in tools:
        args = [str(TOOLS / t), str(m)]
        if t == "compiler":
            args.append(str(d / "p.s"))
        rc, o, e = run(args)
        if rc == 0:
            ok = False
            detail += f" {t} accepted"
        elif frag not in e:
            ok = False
            detail += f" {t} frag missing: {e[-300:]}"
    check(name, ok, detail)


RES = ('struct Res { n: Int, } impl Res { fn drop('
       'self: &mut Self) -> Unit { println(self.n); } } ')


def langtools_cases():
    diff("wide_i128", {"main.yev":
        'fn main() -> Int {'
        ' let a: Int128 = 170141183460469231731687303715884105727i128;'
        ' println(a - 1i128); println(a / 3i128);'
        ' println(a % 7i128); println(a * 1i128);'
        ' println(-a); println(~a);'
        ' println(a << 0i128); println(a >> 120i128);'
        ' println(a & 255i128); println(a | 0i128);'
        ' println(a ^ a); println(a == a);'
        # Closure50-a: toInt(a) for a == Int128::MAX is now a
        # checked conversion and traps in Stage 0 (D5); the
        # differential case converts an in-range value. The
        # self-host compiler still truncates here (parity
        # remainder, docs/closure50-a.md).
        ' println(a > 0i128); println(toInt(a >> 64i128));'
        ' println(to_string(a));'
        ' var b: Int128 = 5i128; b += 3i128; b *= 2i128;'
        ' println(b); println(Int128::MAX == a);'
        ' println(Int128::MIN);'
        ' println(toInt128(7) + 1i128);'
        ' println(toInt128(0 - 7)); return 0; }'})
    diff("wide_u128", {"main.yev":
        'fn main() -> Int {'
        ' let u: UInt128 = 340282366920938463463374607431768211455u128;'
        ' println(u - 1u128); println(u / 3u128);'
        ' println(u % 10u128); println(UInt128::MAX == u);'
        ' println(UInt128::MIN);'
        ' println(toUInt128(0 - 1) == u);'
        ' println(toInt128(u));'
        ' println(u >> 124u128); return 0; }'})
    diff("wide_f16", {"main.yev":
        'fn main() -> Int {'
        ' let f: Float16 = 0.1f16; println(f);'
        ' println(f + f); println(f * 2.0f16);'
        ' println(1.5f16 / 0.5f16);'
        ' println(toFloat16(2.5)); println(toFloat(f));'
        ' println(toInt(1.9f16));'
        ' let big: Float16 = 65504.0f16;'
        ' println(big + big);'
        ' let z: Float16 = 0.0f16; println(z / z);'
        ' println(1.0f16 / z); println(-f);'
        ' println(f < 1.0f16); println(f == f);'
        ' var g: Float16 = 1.5f16; g *= 2.0f16;'
        ' println(g); return 0; }'})
    diff("wide_fn_field_list", {"main.yev":
        'struct S { v: Int128, }'
        ' fn make() -> Int128 { return 99i128; }'
        ' fn take(x: Int128) -> Int128 { return x + 1i128; }'
        ' fn main() -> Int {'
        ' let s = S { v: 10i128 }; println(s.v);'
        ' println(make()); println(take(1i128));'
        ' let xs: List<Int128> = [1i128, 2i128];'
        ' println(xs[0] + xs[1]); return 0; }'})
    diff("drop_scope", {"main.yev": RES +
        'fn main() -> Int { let a = Res { n: 1 };'
        ' if true { let b = Res { n: 2 };'
        ' println("in"); } println("out");'
        ' var c = Res { n: 3 }; c = Res { n: 4 };'
        ' println("end"); return 0; }'})
    diff("drop_move_return", {"main.yev": RES +
        'fn take(r: Res) -> Int { println("take");'
        ' return r.n; }'
        ' fn make() -> Res { return Res { n: 9 }; }'
        ' fn main() -> Int { let a = Res { n: 1 };'
        ' println(take(a)); let b = make();'
        ' if true { return 0; } return 1; }'})
    diff("drop_list_loop", {"main.yev": RES +
        'fn main() -> Int {'
        ' var xs: List<Res> = [Res { n: 1 }, Res { n: 2 }];'
        ' println(xs.len()); var i = 0;'
        ' while i < 2 { let r = Res { n: 10 + i };'
        ' i += 1; } println("done"); return 0; }'})
    diff("drop_nested_enum", {"main.yev": RES +
        'struct Wrap { r: Res, m: Int, }'
        ' enum E { Some(Res), None }'
        ' fn main() -> Int {'
        ' let w = Wrap { r: Res { n: 5 }, m: 1 };'
        ' let e = E::Some(Res { n: 6 });'
        ' println(w.m); return 0; }'})
    # Stage 0 leaks the break-iteration destructor
    # (named defect in docs/closure26-a.md); the
    # self-host tools drop it. Assert the correct
    # self-host output, not Stage 0 parity here.
    d = fixture("drop_break", {"main.yev": RES +
        'fn main() -> Int { var i = 0;'
        ' while i < 5 { let r = Res { n: i };'
        ' if i == 1 { break; } i += 1; }'
        ' println("after"); return 0; }'})
    rc, o, e = run([str(TOOLS / "compiler"),
                    str(d / "main.yev"), str(d / "p.s")])
    ok = rc == 0
    if ok:
        run(["cc", "-nostdlib", "-static", str(d / "p.s"),
             "-o", str(d / "bin1")])
        rc, got, e = run([str(d / "bin1")])
        ok = got == "0\n1\nafter\n"
    check("drop_break_selfhost", ok, e[-300:])
    reject("drop_explicit", {"main.yev": RES +
        'fn main() -> Int { let a = Res { n: 1 };'
        ' a.drop(); return 0; }'},
        "E102", "cannot be called explicitly")
    diff("genimpl_assoc", {"main.yev":
        'trait Iter { type Item;'
        ' fn next(self: &mut Self) -> Option<Self::Item>; }'
        ' struct Box<T> { v: T, }'
        ' impl Iter for Box<T> { type Item = T;'
        ' fn next(self: &mut Self) -> Option<T> {'
        ' return Option::Some(self.v); } }'
        ' fn main() -> Int { var b = Box { v: 7 };'
        ' println(match b.next() { Some(v) => v,'
        ' None => 0, }); return 0; }'})
    diff("genimpl_inherent", {"main.yev":
        'struct Box<T> { v: T, }'
        ' impl Box<T> { fn get(self: &Self) -> T {'
        ' return self.v; } }'
        ' fn main() -> Int { let b = Box { v: 7 };'
        ' println(b.get()); return 0; }'})
    reject("array_var_len_arg", {"main.yev":
        'fn take(a: Array<Int, 3>) -> Int {'
        ' return a.len(); } fn main() -> Int {'
        ' let a: Array<Int, 2> = [1, 2];'
        ' println(take(a)); return 0; }'},
        "E102", "expected Array<Int,3>, found Array<Int,2>")
    reject("array_var_len_assign", {"main.yev":
        'fn main() -> Int {'
        ' let a: Array<Int, 2> = [1, 2];'
        ' var b: Array<Int, 3> = [1, 2, 3]; b = a;'
        ' return 0; }'},
        "E102", "type mismatch in assignment")
    diff("array_equality", {"main.yev":
        'fn main() -> Int {'
        ' let a: Array<Int, 2> = [1, 2];'
        ' let b: Array<Int, 2> = [1, 2];'
        ' println(a == b); return 0; }'})
    reject("dyn_move", {"main.yev":
        'trait Shape { fn area(self: &Self) -> Int; }'
        ' struct Sq { s: Int, }'
        ' impl Shape for Sq { fn area(self: &Self)'
        ' -> Int { return self.s * self.s; } }'
        ' fn main() -> Int {'
        ' let d: dyn Shape = Sq { s: 3 }; let e = d;'
        ' println(d.area()); println(e.area());'
        ' return 0; }'},
        "E201", "use of moved value `d`")
    diff("rich_closure_shadow",
         {"lib.yev":
          'fn chosen() -> Int { return 1; }'
          ' fn hidden() -> Int { return 2; }',
          "main.yev":
          'import "lib.yev" { chosen };'
          ' fn main() -> Int {'
          ' let f = |hidden: Int| -> Int {'
          ' return hidden + chosen(); };'
          ' println(f(10)); return 0; }'})
    reject("rich_closure_hidden",
           {"lib.yev":
            'fn chosen() -> Int { return 1; }'
            ' fn hidden() -> Int { return 2; }',
            "main.yev":
            'import "lib.yev" { chosen };'
            ' fn main() -> Int {'
            ' let f = |x: Int| -> Int {'
            ' return hidden(); };'
            ' println(f(10)); return 0; }'},
           "E101", "unknown function `hidden`")
    reject("unknown_generic", {"main.yev":
        'fn unused<T>(x: T) -> Int {'
        ' return nosuchfn(x); }'
        ' fn main() -> Int { println(1); return 0; }'},
        "E101", "unknown name `nosuchfn`")
    # Lazy serialize: Stage 0 fix + self-host parity.
    data = f'import "{ROOT}/std/data.yev";\n'
    diff("lazy_serialize", {"main.yev": data +
        '@derive(Serialize, Deserialize)'
        ' struct S { lazy val: Int = 42, name: String, }'
        ' fn show(r: Result<String, String>) -> Unit {'
        ' match r { Ok(s) => { println(s); },'
        ' Err(e) => { println(e); } }; }'
        ' fn main() -> Int {'
        ' let s = S { name: "x" }; println(s.val);'
        ' show(serialize(S { name: "y" }, &"json"));'
        ' match deserialize::<S>('
        '&"{\\"name\\":\\"z\\"}", &"json") {'
        ' Ok(q) => { println(q.name); println(q.val); },'
        ' Err(e) => { println(e); } };'
        ' return 0; }'})


def crypto_cases():
    src = (ROOT / "std" / "crypto.yev").read_text()
    check("crypto_no_secret_table_index",
          "sbox[state" not in src
          and "inv_sbox[state" not in src
          and "sbox[temp" not in src)
    check("crypto_ghash_masked",
          "225 & (0 - lsb)" in src
          and "v[k] & mask" in src)
    d = fixture("crypto", {"main.yev":
        f'import "{ROOT}/std/crypto.yev";\n'
        'fn hex(bs: &List<Int>) -> String {'
        ' var o = ""; var i = 0;'
        ' while i < bs.len() { o += to_string(bs[i]);'
        ' o += ","; i += 1; } return o; }'
        ' fn main() -> Int {'
        ' let key: List<Int> = [0,1,2,3,4,5,6,7,8,9,10,'
        '11,12,13,14,15];'
        ' let pt: List<Int> = [0,17,34,51,68,85,102,119,'
        '136,153,170,187,204,221,238,255];'
        ' let ct = match aes_encrypt_block(&key, &pt) {'
        ' Some(v) => v, None => [] };'
        ' println(hex(&ct));'
        ' let back = match aes_decrypt_block(&key, &ct) {'
        ' Some(v) => v, None => [] };'
        ' println(hex(&back));'
        ' let zkey: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,'
        '0,0,0,0,0];'
        ' let nonce: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,'
        '0];'
        ' let zpt: List<Int> = [0,0,0,0,0,0,0,0,0,0,0,0,'
        '0,0,0,0];'
        ' let sealed = match aes_gcm_encrypt(&zkey,'
        ' &nonce, &zpt, &[]) { Some(v) => v,'
        ' None => [] };'
        ' println(hex(&sealed));'
        ' return 0; }'})
    rc, out, err = run([str(YEVC), "build",
                        str(d / "main.yev"),
                        "-o", str(d / "bin")])
    if rc != 0:
        check("crypto_vectors", False, err[-400:])
        return
    rc, out, err = run([str(d / "bin")])
    lines = out.strip().splitlines()
    # FIPS 197 appendix B; SP 800-38D test case 2
    # (zero key/IV/plaintext block).
    want = [
        "105,196,224,216,106,123,4,48,216,205,183,128,"
        "112,180,197,90,",
        "0,17,34,51,68,85,102,119,136,153,170,187,204,"
        "221,238,255,",
        "3,136,218,206,96,182,163,146,243,40,194,185,113,"
        "178,254,120,171,110,71,212,44,236,19,189,245,58,"
        "103,178,18,87,189,223,",
    ]
    check("crypto_vectors", lines == want,
          f"got {lines!r}")


def sqlite_cases():
    d = fixture("sqlite", {})
    db = d / "t.db"
    con = sqlite3.connect(db, timeout=0)
    con.execute("pragma journal_mode=wal")
    con.execute("create table t(v)")
    con.execute("insert into t values('a')")
    con.commit()
    rc, out, err = run([str(YEVC), "build",
                        str(ROOT / "examples"
                            / "closure26_a_sqlite.yev"),
                        "-o", str(d / "trial")])
    check("sqlite_trial_build", rc == 0, err[-400:])
    if rc != 0:
        con.close()
        return
    trial = str(d / "trial")

    # Busy timeout: hold the -shm write lock from Python
    # for ~400ms; a 0ms timeout refuses by name, a 5000ms
    # timeout waits and then commits.
    shm = open(str(db) + "-shm", "r+b")
    fcntl.lockf(shm, fcntl.LOCK_EX, 1, 120, 0)
    rc, out, err = run([trial, str(db), "insert", "b",
                        "0"])
    check("sqlite_busy_fail_fast",
          rc != 0 and "insert_ok=false" in out
          and "locked" in out, out + err)
    result = {}

    def insert_waiting():
        result["r"] = run([trial, str(db), "insert",
                           "b", "5000"])

    th = threading.Thread(target=insert_waiting)
    th.start()
    time.sleep(0.4)
    fcntl.lockf(shm, fcntl.LOCK_UN, 1, 120, 0)
    th.join(30)
    rc, out, err = result.get("r", (1, "", "no result"))
    check("sqlite_busy_timeout_waits",
          rc == 0 and "insert_ok=true" in out
          and "busy_ms=5000" in out, out + err)
    rows = [r[0] for r in
            con.execute("select v from t order by rowid")]
    check("sqlite_busy_row_visible", rows == ["a", "b"],
          repr(rows))

    # Reader registration: while the YEV reader holds its
    # slot+mark, a foreign TRUNCATE checkpoint is busy;
    # after release it succeeds.
    proc = subprocess.Popen(
        [trial, str(db), "reader_hold", "2500"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)
    time.sleep(0.8)
    # Advance the WAL past the reader's mark, as in the
    # reference probe: the checkpoint then cannot pass
    # the reader.
    con.execute("insert into t values('c')")
    con.commit()
    busy = con.execute(
        "pragma wal_checkpoint(truncate)").fetchone()
    check("sqlite_reader_blocks_truncate",
          busy is not None and busy[0] == 1, repr(busy))
    marks = struct.unpack(
        "<6I", open(str(db) + "-shm", "rb")
        .read(136)[96:120])
    check("sqlite_reader_mark_published",
          any(m not in (0, 4294967295) for m in marks[2:]),
          repr(marks))
    out, err = proc.communicate(timeout=30)
    check("sqlite_reader_registered",
          proc.returncode == 0
          and "reader_ok=true" in out
          and "released=true" in out, out + err)
    done = con.execute(
        "pragma wal_checkpoint(truncate)").fetchone()
    check("sqlite_truncate_after_release",
          done is not None and done[0] == 0, repr(done))
    check("sqlite_integrity",
          con.execute("pragma integrity_check")
          .fetchone()[0] == "ok")
    shm.close()
    con.close()


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    build_tools()
    langtools_cases()
    crypto_cases()
    sqlite_cases()
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} "
          "checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)


if __name__ == "__main__":
    main()
