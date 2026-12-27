#!/usr/bin/env python3
"""Closure batch 28 track E checks (Stage 5, Stage 0 side).

Each named remainder was verified in code first; the
real Stage 0 defects fixed here are checked by running
programs (and by exact rejects where the fix is a
diagnostic). Self-host content is excluded by the
track scope: `selfhost/` is untouched, and the
Int128/Float16-in-selfhost and compiler `impl List` /
std-core subset items stay named blocked in
docs/closure28-e.md.

Sequential; scratch under target/check-tmp.
"""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure28-e"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_fixture(name, files, main="main.yev", cmd="run"):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run([str(YEVC), cmd, str(d / main)],
                          capture_output=True, text=True,
                          timeout=300, env=env)


def expect_run(name, files, want, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode == 0 and r.stdout.strip() == want,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")


def expect_fail(name, files, needle, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode != 0 and needle in r.stderr,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")


def one(src):
    return {"main.yev": src}


# --- RAII destructors: break/continue leaked the drop.
expect_run("drop_break_continue", one("""
struct R { n: Int, }
impl R { fn drop(self: &mut Self) -> Unit { println(self.n); } }
fn main() -> Int {
    var i: Int = 0;
    while i < 3 {
        let r = R { n: i };
        i += 1;
        if i == 2 { continue; }
        println(100 + i);
    }
    var j: Int = 0;
    while j < 5 {
        let r = R { n: 10 + j };
        j += 1;
        if j == 2 { break; }
    }
    for k in 0..3 {
        let r = R { n: 20 + k };
        if k == 1 { continue; }
        println(200 + k);
    }
    println(999);
    return 0;
}
"""), "101\n0\n1\n103\n2\n10\n11\n200\n20\n21\n202\n22\n999")

# Nested loops: breaking the outer loop drops inner
# and outer locals, innermost first.
expect_run("drop_labeled_break", one("""
struct R { n: Int, }
impl R { fn drop(self: &mut Self) -> Unit { println(self.n); } }
fn main() -> Int {
    var i: Int = 0;
    outer: while i < 3 {
        let a = R { n: i };
        var j: Int = 0;
        while j < 3 {
            let b = R { n: 10 + j };
            j += 1;
            if i == 1 && j == 2 { break outer; }
        }
        i += 1;
    }
    println(999);
    return 0;
}
"""), "10\n11\n12\n0\n10\n11\n1\n999")

# --- Derive Eq/Debug/Clone on nested lists: the inner
# generated loop shadowed the outer index.
expect_run("derive_nested_list", one("""
@derive(Eq, Debug, Clone)
struct S { xs: List<List<Int>>, }
fn main() -> Int {
    let a = S { xs: [[1, 2], [3]] };
    let b = S { xs: [[1, 2], [3]] };
    let c = S { xs: [[1, 2], [4]] };
    println(a == b);
    println(a == c);
    println(a.debug());
    println(a.clone().debug());
    return 0;
}
"""), "true\nfalse\nS { xs: [[1, 2], [3]] }\nS { xs: [[1, 2], [3]] }")

expect_run("derive_nested3", one("""
@derive(Eq)
struct S { xs: List<List<List<String>>>, n: Int, }
fn main() -> Int {
    let a = S { xs: [[["x"]], [["y", "z"]]], n: 1 };
    let b = S { xs: [[["x"]], [["y", "z"]]], n: 1 };
    let c = S { xs: [[["x"]], [["y", "w"]]], n: 1 };
    println(a == b);
    println(a == c);
    return 0;
}
"""), "true\nfalse")

# --- Array: indexing in return position and through
# a reference, equality, variable length mismatch,
# and a user type named Array shadowing the builtin.
expect_run("array_index_eq", one("""
fn head(a: Array<Int, 3>) -> Int { return a[0]; }
fn head_ref(a: &Array<Int, 3>) -> Int { return a[0]; }
fn main() -> Int {
    let a: Array<Int, 3> = [7, 8, 9];
    let b: Array<Int, 3> = [7, 8, 9];
    let c: Array<Int, 3> = [7, 8, 10];
    println(head_ref(&a));
    println(a == b);
    println(a != c);
    println(head(a));
    var xs: List<List<Int>> = [[1], [2, 3]];
    var ys: List<List<Int>> = [[1], [2, 3]];
    var zs: List<List<Int>> = [[1], [2, 4]];
    println(xs == ys);
    println(xs == zs);
    return 0;
}
"""), "7\ntrue\ntrue\n7\ntrue\nfalse")

expect_fail("array_var_len_reject", one("""
fn take(a: Array<Int, 3>) -> Int { return a[0]; }
fn main() -> Int {
    var xs: List<Int> = [1, 2];
    println(take(xs));
    return 0;
}
"""), "E102")

expect_run("array_shadow_local", one("""
struct Array { v: Int, }
fn main() -> Int {
    let a: Array = Array { v: 5 };
    println(a.v);
    return 0;
}
"""), "5")

expect_run("array_shadow_imported", {
    "lib.yev": "struct Array { v: Int, }\n",
    "main.yev": """
import "lib.yev";
fn main() -> Int {
    let a: Array = Array { v: 6 };
    let b: Array<Int, 2> = [1, 2];
    println(a.v + b[1]);
    return 0;
}
"""}, "8")

# --- Associated types: wrong concrete argument/return
# through a generic bound, generic-owner form, and
# dyn with a default associated type.
ASSOC = """
trait Iter {
    type Item;
    fn put(self: &mut Self, v: Self::Item) -> Unit;
    fn get(self: &Self) -> Self::Item;
}
struct C { n: Int, }
impl Iter for C {
    type Item = Int;
    fn put(self: &mut Self, v: Int) -> Unit { self.n = v; }
    fn get(self: &Self) -> Int { return self.n; }
}
fn put_it<T: Iter>(it: &mut T, v: T::Item) -> Unit { it.put(v); }
fn get_it<T: Iter>(it: &T) -> T::Item { return it.get(); }
"""

expect_run("assoc_generic_ok", one(ASSOC + """
fn main() -> Int {
    var c = C { n: 0 };
    put_it(&mut c, 41);
    println(get_it(&c) + 1);
    return 0;
}
"""), "42")

expect_fail("assoc_wrong_arg", one(ASSOC + """
fn main() -> Int {
    var c = C { n: 0 };
    put_it(&mut c, "hi");
    println(c.n);
    return 0;
}
"""), "E102")

expect_fail("assoc_wrong_return", one(ASSOC + """
fn main() -> Int {
    let c = C { n: 3 };
    let s: String = get_it(&c);
    println(s);
    return 0;
}
"""), "E102")

expect_run("assoc_generic_owner", one("""
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Box<T> { v: T, }
impl Iter for Box<T> {
    type Item = T;
    fn next(self: &mut Self) -> Option<T> {
        return Option::Some(self.v);
    }
}
fn first<T: Iter>(it: &mut T) -> Option<T::Item> { return it.next(); }
fn main() -> Int {
    let x: Box<Int>::Item = 42;
    println(x);
    var b = Box { v: 7 };
    let r: Option<Int> = first(&mut b);
    println(match r { Some(v) => v, None => 0 });
    return 0;
}
"""), "42\n7")

expect_fail("assoc_generic_owner_wrong", one("""
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Box<T> { v: T, }
impl Iter for Box<T> {
    type Item = T;
    fn next(self: &mut Self) -> Option<T> {
        return Option::Some(self.v);
    }
}
fn main() -> Int {
    let x: Box<Int>::Item = "hi";
    println(x);
    return 0;
}
"""), "E102")

DYN_ASSOC = """
trait Iter {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct C { n: Int, }
impl Iter for C {
    fn next(self: &mut Self) -> Option<Int> {
        self.n += 1;
        return Option::Some(self.n);
    }
}
struct S { n: Int, }
impl Iter for S {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("x");
    }
}
"""

expect_run("dyn_assoc_default", one(DYN_ASSOC + """
fn main() -> Int {
    var d: dyn Iter = C { n: 0 };
    println(match d.next() { Some(v) => v, None => 0 });
    println(match d.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "1\n2")

expect_fail("dyn_assoc_nondefault_coerce", one(DYN_ASSOC + """
fn main() -> Int {
    var d: dyn Iter = S { n: 0 };
    println(1);
    return 0;
}
"""), "E102")

# dyn generic trait / Self-returning method already
# worked in Stage 0; pin them.
expect_run("dyn_generic_and_self", one("""
trait Conv<T> { fn conv(self: &Self) -> T; }
struct S { v: Int, }
impl Conv<Int> for S {
    fn conv(self: &Self) -> Int { return self.v; }
}
trait Dup {
    fn dup(self: &Self) -> Self;
    fn val(self: &Self) -> Int;
}
impl Dup for S {
    fn dup(self: &Self) -> S { return S { v: self.v + 1 }; }
    fn val(self: &Self) -> Int { return self.v; }
}
fn main() -> Int {
    let d: dyn Conv<Int> = S { v: 4 };
    println(d.conv());
    let e: dyn Dup = S { v: 1 };
    println(e.dup().val());
    return 0;
}
"""), "4\n2")

# --- Rich-import visibility, unknown fn in a
# never-instantiated generic, imported syntax error
# position: Stage 0 already exact; pin them.
expect_fail("rich_visibility", {
    "lib.yev": "fn chosen() -> Int { return 1; }\n"
               "fn secret() -> Int { return 99; }\n",
    "main.yev": """
import "lib.yev" { chosen };
fn main() -> Int { println(secret()); return 0; }
"""}, "E101")

expect_run("rich_visibility_shadow", {
    "lib.yev": "fn chosen() -> Int { return 1; }\n"
               "fn secret() -> Int { return 99; }\n",
    "main.yev": """
import "lib.yev" { chosen };
fn main() -> Int {
    let o: Option<Int> = Option::Some(5);
    println(match o { Some(secret) => secret + chosen(), None => 0 });
    return 0;
}
"""}, "6")

expect_fail("unknown_fn_generic", one("""
fn f<T>(x: T) -> Int { return nosuchfn(x); }
fn main() -> Int { println(1); return 0; }
"""), "E101")

r = run_fixture("import_syntax_pos", {
    "bad.yev": "fn helper() -> Int { return 1; }\n"
               "fn broken( -> Int { return 2; }\n",
    "main.yev": """
import "bad.yev";
fn main() -> Int { println(helper()); return 0; }
"""})
check("import_syntax_pos",
      r.returncode != 0 and "bad.yev:2:" in r.stderr,
      f"rc={r.returncode} err={r.stderr[:300]!r}")

# --- Lazy-field derive Serialize/Deserialize (fixed
# in closure26-a Stage 0 side; pin it).
expect_run("lazy_serialize", one(f"""
import "{ROOT}/std/data.yev";
@derive(Serialize, Deserialize)
struct S {{ lazy val: Int = 42, name: String, }}
fn show(r: Result<String, String>) -> Unit {{
    match r {{ Ok(s) => {{ println(s); }},
               Err(e) => {{ println(e); }} }};
}}
fn main() -> Int {{
    let s = S {{ name: "x" }};
    println(s.val);
    show(serialize(S {{ name: "y" }}, &"json"));
    match deserialize::<S>(&"{{\\"name\\":\\"z\\"}}", &"json") {{
        Ok(q) => {{ println(q.name); println(q.val); }},
        Err(e) => {{ println(e); }}
    }};
    return 0;
}}
"""), '42\n{"name":"y"}\nz\n42')

# --- Grouped plus plain import of the same file,
# including overloaded selected names (assembler /
# overload-key collision).
OV_LIB = ("fn chosen(v: Int) -> Int { return v; }\n"
          "fn chosen(v: String) -> Int { return v.len(); }\n"
          "fn secret() -> Int { return 99; }\n")
for name, src in [
    ("grouped_plain_overload",
     'import "lib.yev" { chosen };\nimport "lib.yev";\n'),
    ("plain_grouped_overload",
     'import "lib.yev";\nimport "lib.yev" { chosen };\n'),
]:
    expect_run(name, {
        "lib.yev": OV_LIB,
        "main.yev": src + """
fn main() -> Int {
    println(chosen(1));
    println(chosen("xy"));
    println(secret());
    return 0;
}
"""}, "1\n2\n99")

# --- Grouped import of std/core (impl Clone/Default
# for List/Option/Result under a renamed trait).
expect_run("rich_import_core", one(f"""
import "{ROOT}/std/core.yev" {{ any_int, any_kind as kind_of }};
fn main() -> Int {{
    println(kind_of(&any_int(7)));
    return 0;
}}
"""), "2")

# --- tailrec with non-scalar parameters: constant
# stack, not a segfault at depth.
expect_run("tailrec_non_scalar", one("""
tailrec fn count(n: Int, label: String) -> Int {
    if n == 0 { return label.len(); }
    return count(n - 1, label);
}
tailrec fn head(n: Int, xs: List<Int>) -> Int {
    if n == 0 { return xs[0]; }
    return head(n - 1, xs);
}
fn main() -> Int {
    println(count(1000000, "hello"));
    println(head(1000000, [42]));
    return 0;
}
"""), "5\n42")

# --- Negative-float wide conversions sign-extend.
expect_run("wide_neg_float", one("""
fn main() -> Int {
    println(toInt128(0.0 - 2.9));
    println(toUInt128(0.0 - 1.0));
    println(toInt128(toFloat16(0.0 - 2.5)));
    println(toUInt128(toFloat16(0.0 - 1.0)));
    return 0;
}
"""), "-2\n340282366920938463463374607431768211455\n-2\n"
     "340282366920938463463374607431768211455")

# tailrec under --opt (inlining must not break the
# loop form) and under `run` (the run path used to
# skip tail-call elimination entirely).
d = TMP / "tailrec_opt"
if d.exists():
    shutil.rmtree(d)
d.mkdir(parents=True)
(d / "main.yev").write_text("""
tailrec fn count(n: Int, label: String) -> Int {
    if n == 0 { return label.len(); }
    return count(n - 1, label);
}
fn main() -> Int { println(count(1000000, "hello")); return 0; }
""")
env = {**os.environ, "TMPDIR": str(ROOT / "target" / "check-tmp")}
r = subprocess.run([str(YEVC), "build", str(d / "main.yev"),
                    "-o", str(d / "prog"), "--opt"],
                   capture_output=True, text=True, timeout=300, env=env)
out = ""
if r.returncode == 0:
    r2 = subprocess.run([str(d / "prog")], capture_output=True,
                        text=True, timeout=60, env=env)
    out = r2.stdout.strip()
check("tailrec_opt", r.returncode == 0 and out == "5",
      f"rc={r.returncode} out={out!r} err={r.stderr[:300]!r}")

# --- Outside trial example.
r = subprocess.run([str(YEVC), "run",
                    str(ROOT / "examples" / "closure28_e.yev")],
                   capture_output=True, text=True, timeout=300,
                   env={**os.environ,
                        "TMPDIR": str(ROOT / "target" / "check-tmp")})
check("example_closure28_e",
      r.returncode == 0 and r.stdout.strip() == (
          "101\n0\n1\n103\n2\ntrue\n"
          "Grid { rows: [[1, 2], [3]] }\n"
          "7\ntrue\ntrue\n42\n1\n5\n-2\n"
          "340282366920938463463374607431768211455"),
      f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")

print(f"closure28-e: {CHECKS - len(FAILURES)}/{CHECKS}")
if FAILURES:
    raise SystemExit(1)
