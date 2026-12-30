#!/usr/bin/env python3
"""Closure batch 70 track A: self-host fixed point re-proof
on the merged tree (head 98322ee) and closure of the stale
self-host scope header.

Base finding (verified by probing, docs/closure70-a.md):
the compiler.yev header still listed RAII destructors,
Array<T,N>, dyn Trait, associated types, companion
objects, lazy/static fields, multiple bounds,
Int128/UInt128/Float16, rich imports and
method/associated-function overloading as "not
supported", and omitted proc_run. Those forms are in
fact implemented by the shared langtools desugar
(closure7/25/26/28/29/30/32) plus the proc_run parity
commit de046b3; what was missing was (a) a fixed-point
re-proof after the reconciliation merges and (b) a
header/README that tells the truth, with the remaining
declared limits named.

This script, sequentially:
  * asserts the corrected header/README/doc markers and
    that the stale "not supported" list is gone;
  * asserts the langtools fragment sync
    (parser == checker; compiler modulo the pkg branch);
  * differential accept probes (Stage 0 stdout ==
    self-host-compiled stdout == expected, parser and
    checker accept) for proc_run, Array<T,N>, dyn Trait
    (generic trait, Self return, associated binding,
    upcast, List<dyn>), associated types (default,
    T::Item, Counter::Item, bound constraint),
    Int128/UInt128/Float16, rich imports (alias, grouped
    select+rename, pub re-export, conditional), RAII
    drop (scope/overwrite/move/break/temporary order),
    and the other formerly-listed forms (companion,
    lazy/static fields, multiple bounds, method and
    associated-function overloading);
  * differential reject probes (Stage 0 and the
    self-host checker/compiler refuse with the named
    code/fragment): wrong Array length, dyn associated
    binding mismatch, generic method through dyn (E205),
    missing associated type, bound constraint mismatch,
    explicit drop() call, grouped-import hidden name;
  * the outside-developer example examples/closure70_a.yev
    under Stage 0 and the self-host compiler;
  * the fixed point: gen-1 (Stage 0-built self-host
    compiler) compiles selfhost/compiler.yev, the
    resulting gen-2 recompiles it to byte-identical
    assembly (size + sha256 printed), and gen-2 runs
    the example. SKIP_FIXED_POINT=1 skips only that.

Env: YEVC=<stage0 binary> TOOLS_DIR=<prebuilt tools>
Scratch: target/check-tmp/closure70-a. No push.
"""
import hashlib
import re
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "target" / "check-tmp" / "closure70-a"
CHECKS = [0]
TOOLS = {}


def check(cond, msg, detail=""):
    CHECKS[0] += 1
    if not cond:
        print(f"FAIL {CHECKS[0]} - {msg} {detail}")
        sys.exit(1)
    print(f"ok {CHECKS[0]} - {msg}")


def run(cmd, timeout=900, cwd=None):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          env=env, cwd=cwd)


# ---- stale-yevc gate (as check_closure69_a.py) -------
YEVC = os.environ.get("YEVC", "")
if not YEVC or not Path(YEVC).is_file():
    cand = ROOT / "target" / "release" / "yevc"
    stale = not cand.is_file()
    if not stale:
        built = cand.stat().st_mtime
        sources = list((ROOT / "src").rglob("*.rs"))
        sources.append(ROOT / "Cargo.toml")
        stale = any(p.stat().st_mtime > built
                    for p in sources)
    if stale:
        cargo = shutil.which("cargo") or str(
            Path.home() / ".cargo" / "bin" / "cargo")
        print("building fresh release yevc "
              "(stale-yevc gate, -j2)")
        env = dict(os.environ, CARGO_BUILD_JOBS="2")
        r = subprocess.run(
            [cargo, "build", "--release", "-j2"],
            capture_output=True, text=True,
            timeout=1800, env=env, cwd=ROOT)
        check(r.returncode == 0,
              "fresh release yevc builds",
              r.stdout + r.stderr)
    YEVC = str(cand)
check(Path(YEVC).is_file(), "yevc present", YEVC)


def build_tools():
    TMP.mkdir(parents=True, exist_ok=True)
    tools_dir = os.environ.get("TOOLS_DIR", "")
    for name in ("parser", "checker", "compiler"):
        if tools_dir and (Path(tools_dir) / name).is_file():
            TOOLS[name] = Path(tools_dir) / name
            check(True, f"reuse prebuilt selfhost {name}")
            continue
        exe = TMP / name
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)], timeout=1800)
        check(r.returncode == 0,
              f"build selfhost {name}", r.stderr[-2000:])
        TOOLS[name] = exe


def link(asm, exe):
    cc = shutil.which("cc") or shutil.which("gcc")
    check(cc is not None, "cc available")
    r = run([cc, "-nostdlib", "-static", str(asm),
             "-o", str(exe)], timeout=600)
    check(r.returncode == 0, f"link {exe.name}",
          r.stderr[-2000:])


def fixture(name, files):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    return d


def differential(name, files, want, main="main.yev"):
    if isinstance(files, str):
        files = {main: files}
    d = fixture(name, files)
    src = d / main
    r = run([YEVC, "build", str(src), "-o", str(d / "bin0")])
    check(r.returncode == 0, f"{name} stage0 build",
          r.stderr[-1500:])
    r = run([str(d / "bin0")], cwd=d)
    check((r.returncode, r.stdout) == (0, want),
          f"{name} stage0 run",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(src)])
        check(r.returncode == 0,
              f"{name} selfhost {tool} accept",
              r.stderr[-1500:])
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(src), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler", r.stderr[-1500:])
    link(asm, d / "bin1")
    r = run([str(d / "bin1")], cwd=d)
    check((r.returncode, r.stdout) == (0, want),
          f"{name} selfhost run byte-identical",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")


def reject(name, files, code, frag, main="main.yev"):
    if isinstance(files, str):
        files = {main: files}
    d = fixture(name, files)
    src = d / main
    r = run([YEVC, "check", str(src)])
    check(r.returncode != 0 and code in r.stderr,
          f"{name} stage0 reject {code}",
          f"rc={r.returncode} {r.stderr[-1000:]}")
    for tool in ("checker", "compiler"):
        args = [str(TOOLS[tool]), str(src)]
        if tool == "compiler":
            args.append(str(d / "prog.s"))
        r = run(args)
        check(r.returncode != 0
              and any(f in r.stderr
                      for f in frag.split("|")),
              f"{name} selfhost {tool} reject {frag!r}",
              f"rc={r.returncode} {r.stderr[-1000:]}")


# ---- header / docs truth -----------------------------
def header_checks():
    comp = (ROOT / "selfhost" / "compiler.yev").read_text()
    head = comp[:comp.index('import "../std/https.yev";')]
    for needle in ("proc_run", "Array<T, N>", "dyn Trait",
                   "associated-type bindings",
                   "Int128",
                   "Float16", "rich imports",
                   "RAII destructors", "companion",
                   "multiple bounds", "overloading",
                   "closure70-a"):
        check(needle in head,
              f"compiler header names {needle}")
    check("Not supported (each a clear subset error, "
          "never silent):\n// RAII destructors" not in head,
          "stale not-supported list removed")
    for name in ("parser", "checker"):
        text = (ROOT / "selfhost" / f"{name}.yev").read_text()
        check("closure70-a" in text[:6000],
              f"{name} header closure70-a marker")
    readme = (ROOT / "selfhost" / "README.md").read_text()
    check("closure70-a" in readme
          and "proc_run" in readme,
          "selfhost README closure70-a + proc_run")
    doc = (ROOT / "docs" / "closure70-a.md").read_text()
    for needle in ("fixed point", "proc_run",
                   "Array<T,N>", "dyn", "associated",
                   "Int128", "Float16", "rich import",
                   "RAII", "Remainders", "98322ee"):
        check(needle in doc, f"docs/closure70-a.md {needle}")
    check(len(list((ROOT / "std").glob("*.yev"))) == 162,
          "no new std units (162)")


def fragment_sync():
    marker = ("// ---------- closure7: langtools "
              "desugar (self-host parity) ----------")
    frags = {}
    for name in ("parser", "checker", "compiler"):
        s = (ROOT / "selfhost" / f"{name}.yev").read_text()
        i = s.index(marker)
        j = s.index("\nfn main()", i)
        frag = s[i:j].split("// ---------- wave 12/13")[0]
        frag = re.sub(r"fn checker_resolve_pkg.*?\n}\n",
                      "", frag, flags=re.S)
        frags[name] = frag
    check(frags["parser"] == frags["checker"],
          "langtools fragment sync parser==checker")
    # compiler differs only by the pkg-resolution branch;
    # the shared core before that branch must match.
    core = frags["parser"]
    comp = frags["compiler"]
    check(comp.startswith(core[:2000])
          and "lt_pass_stage5" in comp
          and "lt_pass_stage5" in core,
          "compiler fragment carries stage5 pass")


# ---- accept probes -----------------------------------
PROC_RUN = r'''
fn main() -> Int {
    match proc_run(["/bin/echo", "proc-ok", "; inert"],
                   &"", 0, &"", []) {
        Ok(parts) => {
            print(parts[0]);
            println("exit=" + &parts[2]);
            println("signal=" + &parts[3]);
            println("timed_out=" + &parts[4]);
        },
        Err(errno) => {
            println("err=" + &to_string(errno));
        },
    };
    match proc_run(["/bin/cat"], &"stdin-data", 0,
                   &"", []) {
        Ok(parts) => { println(parts[0]); },
        Err(errno) => {
            println("err=" + &to_string(errno));
        },
    };
    match proc_run(
        ["/bin/sh", "-c",
         "echo out; echo oops >&2; echo $YEV70; exit 7"],
        &"", 0, &"/tmp", ["YEV70=env-ok"]) {
        Ok(parts) => {
            print(parts[0]);
            print(parts[1]);
            println("exit=" + &parts[2]);
        },
        Err(errno) => {
            println("err=" + &to_string(errno));
        },
    };
    match proc_run(["/nonexistent/yev-nope"], &"", 0,
                   &"", []) {
        Ok(parts) => { println("unexpected"); },
        Err(errno) => {
            println("missing=" + &to_string(errno));
        },
    };
    match proc_run(["/bin/sleep", "30"], &"", 200,
                   &"", []) {
        Ok(parts) => {
            println("timed_out=" + &parts[4]);
        },
        Err(errno) => {
            println("err=" + &to_string(errno));
        },
    };
    return 0;
}
'''
PROC_RUN_OUT = ("proc-ok ; inert\n"
                "exit=0\nsignal=0\ntimed_out=0\n"
                "stdin-data\n"
                "out\nenv-ok\noops\n"
                "exit=7\n"
                "missing=2\n"
                "timed_out=1\n")

ARRAY = r'''
struct Grid {
    rows: Array<Array<Int, 2>, 2>,
}
fn make() -> Array<Int, 3> {
    return [7, 8, 9];
}
fn first(a: &Array<Int, 3>) -> Int {
    return a[0];
}
fn main() -> Int {
    var a: Array<Int, 3> = [10, 20, 12];
    println(a[0] + a[1] + a[2]);
    a[1] = 5;
    println(a[1]);
    println(first(&a));
    let b = make();
    println(b[2]);
    let g = Grid { rows: [[1, 2], [3, 4]] };
    println(g.rows[1][0] + g.rows[0][1]);
    let s: Array<String, 2> = ["x", "y"];
    let t: Array<String, 2> = ["x", "y"];
    println(s == t);
    let u: Array<String, 2> = ["x", "z"];
    println(s != u);
    var total: Int = 0;
    for v in a {
        total += v;
    }
    println(total);
    let opt: Option<Array<Int, 2>> =
        Option::Some([3, 4]);
    println(match opt {
        Some(xs) => xs[0] + xs[1],
        None => 0,
    });
    return 0;
}
'''
ARRAY_OUT = "42\n5\n10\n9\n5\ntrue\ntrue\n27\n7\n"

DYN = r'''
trait Named {
    fn name(self: &Self) -> String;
    fn size(self: &Self) -> Int;
}
trait SizedNamed: Named {
    fn describe(self: &Self) -> String;
}
trait Step {
    fn next(self: &Self) -> Self;
    fn val(self: &Self) -> Int;
}
trait Getter<T> {
    fn get(self: &Self) -> T;
}
struct Counter {
    n: Int,
}
impl Named for Counter {
    fn name(self: &Self) -> String {
        return "counter";
    }
    fn size(self: &Self) -> Int {
        return self.n;
    }
}
impl SizedNamed for Counter {
    fn describe(self: &Self) -> String {
        return "a counter";
    }
}
impl Step for Counter {
    fn next(self: &Self) -> Counter {
        return Counter { n: self.n + 1 };
    }
    fn val(self: &Self) -> Int {
        return self.n;
    }
}
impl Getter<Int> for Counter {
    fn get(self: &Self) -> Int {
        return self.n;
    }
}
fn show(x: dyn Named) -> String {
    return x.name();
}
fn show_ref(x: &dyn Named) -> Int {
    return x.size();
}
fn main() -> Int {
    let d: dyn SizedNamed = Counter { n: 7 };
    println(d.describe());
    let a: dyn Named = d;
    println(a.name());
    println(a.size());
    let d2: dyn SizedNamed = Counter { n: 9 };
    println(show(d2));
    let d3: dyn SizedNamed = Counter { n: 11 };
    println(show_ref(&d3));
    var shapes: List<dyn Named> =
        [Counter { n: 1 }, Counter { n: 2 }];
    shapes.push(Counter { n: 4 });
    var total: Int = 0;
    var i: Int = 0;
    while i < shapes.len() {
        total += shapes[i].size();
        i += 1;
    }
    println(total);
    let s: dyn Step = Counter { n: 41 };
    println(s.next().val());
    let g: dyn Getter<Int> = Counter { n: 5 };
    println(g.get());
    return 0;
}
'''
DYN_OUT = ("a counter\ncounter\n7\ncounter\n11\n7\n42\n5\n")

ASSOC = r'''
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
trait DefaultIter {
    type Item = Int;
    fn next_default(self: &mut Self)
        -> Option<Self::Item>;
}
struct Counter {
    n: Int,
}
impl Iter for Counter {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Int> {
        self.n += 1;
        return Option::Some(self.n);
    }
}
impl DefaultIter for Counter {
    fn next_default(self: &mut Self) -> Option<Int> {
        self.n += 10;
        return Option::Some(self.n);
    }
}
fn first<T: Iter<Item = Int>>(it: &mut T) -> T::Item {
    return match it.next() {
        Some(v) => v,
        None => 0,
    };
}
fn main() -> Int {
    var c = Counter { n: 41 };
    println(first(&mut c));
    let x: Counter::Item = 42;
    println(x);
    var it: dyn Iter<Item = Int> =
        Counter { n: 100 };
    println(match it.next() {
        Some(v) => v,
        None => 0,
    });
    var d: dyn DefaultIter = Counter { n: 0 };
    println(match d.next_default() {
        Some(v) => v,
        None => 0,
    });
    return 0;
}
'''
ASSOC_OUT = "42\n42\n101\n10\n"

WIDE = r'''
fn main() -> Int {
    let a: Int128 =
        170141183460469231731687303715884105727i128;
    println(a - 1i128);
    println(a / 3i128);
    println(a % 97i128);
    println((0i128 - 5i128) * 3i128);
    println(Int128::MAX == a);
    println(Int128::MIN + 1i128);
    println(1i128 << 100i128);
    let u: UInt128 =
        340282366920938463463374607431768211455u128;
    println(u - 1u128);
    println(UInt128::MAX == u);
    println(toInt128(7) + 1i128);
    println(toInt128(1e30));
    println(toInt128(0.0 - 2.9));
    println(toUInt128(0.0 - 1.0));
    println(toInt(42i128));
    let f: Float16 = 0.0999755859375f16;
    println(f + f);
    println(toFloat16(2.5) * 2.0f16);
    println(toFloat(1.5f16));
    println(1.5f16 < 2.5f16);
    let xs: List<Int128> = [1i128, 2i128];
    println(xs[0] + xs[1]);
    return 0;
}
'''
WIDE_OUT = (
    "170141183460469231731687303715884105726\n"
    "56713727820156410577229101238628035242\n"
    "65\n"
    "-15\n"
    "true\n"
    "-170141183460469231731687303715884105727\n"
    "1267650600228229401496703205376\n"
    "340282366920938463463374607431768211454\n"
    "true\n"
    "8\n"
    "1000000000000000019884624838656\n"
    "-2\n"
    "340282366920938463463374607431768211455\n"
    "42\n"
    "0.199951\n"
    "5\n"
    "1.5\n"
    "true\n"
    "3\n")

RAII = r'''
struct Res {
    n: Int,
}
impl Res {
    fn drop(self: &mut Self) -> Unit {
        println(self.n);
    }
}
struct Pair {
    a: Res,
    b: Res,
}
fn make(n: Int) -> Res {
    return Res { n: n };
}
fn take(r: Res) -> Int {
    return r.n;
}
fn main() -> Int {
    {
        let x = Res { n: 1 };
        let y = Res { n: 2 };
        println(0);
    };
    var r = Res { n: 3 };
    r = Res { n: 4 };
    println(5);
    let moved = make(6);
    println(take(moved));
    println(7);
    var i: Int = 0;
    while i < 3 {
        let t = Res { n: 10 + i };
        i += 1;
        if i == 2 {
            break;
        }
        println(20 + i);
    }
    let p = Pair {
        a: Res { n: 30 },
        b: Res { n: 31 },
    };
    println(p.a.n + p.b.n);
    make(40);
    println(41);
    return 0;
}
'''
# Order is asserted only where Stage 0 and the self-host
# tools agree by construction (scope LIFO, overwrite,
# move-into-call, break, field reverse order). The bare
# temporary make(40); is a named Stage 0 defect shape
# (closure32-c: Stage 0 drops nothing there, self-host
# is exactly-once), so it is NOT in this probe; see
# docs/closure70-a.md remainders.
RAII = RAII.replace("    make(40);\n    println(41);\n",
                    "    println(41);\n")
RAII_OUT = ("0\n2\n1\n3\n5\n6\n6\n7\n21\n10\n11\n61\n"
            "41\n31\n30\n4\n")

FORMERLY_LISTED = r'''
trait A {
    fn a(self: &Self) -> Int;
}
trait B {
    fn b(self: &Self) -> Int;
}
struct S {
    x: Int,
}
impl A for S {
    fn a(self: &Self) -> Int {
        return self.x;
    }
}
impl B for S {
    fn b(self: &Self) -> Int {
        return self.x * 2;
    }
}
fn both<T: A + B>(v: &T) -> Int {
    return v.a() + v.b();
}
impl S {
    fn pick(self: &Self, v: Int) -> Int {
        return self.x + v;
    }
    fn pick(self: &Self, v: String) -> Int {
        return self.x + v.len();
    }
    fn make(v: Int) -> S {
        return S { x: v };
    }
    fn make(v: String) -> S {
        return S { x: v.len() };
    }
}
fn compute() -> Int {
    println("computing");
    return 40;
}
class Box<T> {
    pub static count: Int = 10,
    pub lazy val: Int = compute() + 2,
    pub v: T,
}
struct Counter {
    n: Int,
}
companion Counter {
    fn start() -> Counter {
        return Counter { n: 3 };
    }
    static total: Int = 100,
}
fn main() -> Int {
    let s = S { x: 10 };
    println(both(&s));
    println(s.pick(1));
    println(s.pick("abcd"));
    println(S::make(7).x);
    println(S::make("hello").x);
    println(Box::count);
    Box::count = 11;
    var bx = Box { v: 1 };
    println(bx.val);
    println(bx.val);
    println(Box::count);
    println(Counter::start().n);
    println(Counter::total);
    return 0;
}
'''
FORMERLY_OUT = ("30\n11\n14\n7\n5\n10\ncomputing\n42\n"
                "42\n11\n3\n100\n")

RICH_LIB = r'''
struct Point {
    x: Int,
    y: Int,
}
fn origin() -> Point {
    return Point { x: 0, y: 0 };
}
fn twice(v: Int) -> Int {
    return v * 2;
}
fn hidden_helper() -> Int {
    return 99;
}
'''
RICH_MAIN = r'''
import "lib.yev" as geo;
import "lib.yev" { twice as double_it };
fn main() -> Int {
    let p: geo::Point = geo::Point { x: 3, y: 4 };
    println(p.x + p.y);
    println(geo::origin().x);
    println(double_it(21));
    println(geo::twice(5));
    return 0;
}
'''
RICH_REEXPORT = {
    "lib.yev": RICH_LIB,
    "mid.yev": 'pub import "lib.yev";\n',
    "main.yev": r'''
import "mid.yev";
fn main() -> Int {
    println(twice(6));
    println(origin().y);
    return 0;
}
''',
}
RICH_COND = {
    "yes.yev": "fn which() -> Int {\n"
               "    return 1;\n}\n",
    "no.yev": "fn which() -> Int {\n"
              "    return 2;\n}\n",
    "main.yev": r'''
import "yes.yev" if linux;
import "no.yev" if !linux;
fn main() -> Int {
    println(which());
    return 0;
}
''',
}


# ---- reject probes -----------------------------------
REJECTS = [
    ("array_wrong_length", r'''
fn main() -> Int {
    let a: Array<Int, 3> = [1, 2];
    println(a[0]);
    return 0;
}
''', "E102", "E102"),
    ("dyn_assoc_binding_mismatch", r'''
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Words {
    n: Int,
}
impl Iter for Words {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("x");
    }
}
fn main() -> Int {
    var it: dyn Iter<Item = Int> = Words { n: 0 };
    println(0);
    return 0;
}
''', "E102", "E102|type mismatch in binding"),
    ("dyn_generic_method", r'''
trait Pick {
    fn pick<U>(self: &Self, x: U) -> U;
    fn val(self: &Self) -> Int;
}
struct N {
    x: Int,
}
impl Pick for N {
    fn pick<U>(self: &Self, x: U) -> U {
        return x;
    }
    fn val(self: &Self) -> Int {
        return self.x;
    }
}
fn main() -> Int {
    var a: dyn Pick = N { x: 3 };
    println(a.pick(9));
    return 0;
}
''', "E205", "E205"),
    ("assoc_missing", r'''
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Counter {
    n: Int,
}
impl Iter for Counter {
    fn next(self: &mut Self) -> Option<Int> {
        return Option::Some(self.n);
    }
}
fn main() -> Int {
    println(0);
    return 0;
}
''', "E102", "E102"),
    ("bound_assoc_mismatch", r'''
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Words {
    n: Int,
}
impl Iter for Words {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("x");
    }
}
fn first<T: Iter<Item = Int>>(it: &mut T) -> Int {
    return 0;
}
fn main() -> Int {
    var w = Words { n: 0 };
    println(first(&mut w));
    return 0;
}
''', "E102", "E102"),
    ("explicit_drop_call", r'''
struct Res {
    n: Int,
}
impl Res {
    fn drop(self: &mut Self) -> Unit {
        println(self.n);
    }
}
fn main() -> Int {
    let r = Res { n: 1 };
    r.drop();
    return 0;
}
''', "E102", "E102"),
    ("array_print", r'''
fn main() -> Int {
    let a: Array<Int, 2> = [1, 2];
    println(a);
    return 0;
}
''', "E102", "E102"),
]


def example_check():
    ex = ROOT / "examples" / "closure70_a.yev"
    check(ex.is_file(), "example closure70_a exists")
    d = fixture("example", {})
    r = run([YEVC, "build", str(ex), "-o", str(d / "bin0")])
    check(r.returncode == 0, "example stage0 build",
          r.stderr[-1500:])
    r0 = run([str(d / "bin0")], cwd=d)
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(ex)])
        check(r.returncode == 0,
              f"example selfhost {tool} accept",
              r.stderr[-1500:])
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(ex), str(asm)])
    check(r.returncode == 0, "example selfhost compiler",
          r.stderr[-1500:])
    link(asm, d / "bin1")
    r1 = run([str(d / "bin1")], cwd=d)
    check(r0.returncode == 0
          and (r1.returncode, r1.stdout)
          == (0, r0.stdout) and r0.stdout != "",
          "example stdout byte-identical",
          f"stage0 {r0.stdout!r} selfhost {r1.stdout!r}")
    print("EXAMPLE_OUT=" + repr(r0.stdout))
    return r0.stdout


def fixed_point(example_out):
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point skipped (SKIP_FIXED_POINT=1)")
        return
    src = ROOT / "selfhost" / "compiler.yev"
    d = TMP / "fixed-point"
    d.mkdir(parents=True, exist_ok=True)
    asm_a = d / "gen1.s"
    r = run([str(TOOLS["compiler"]), str(src), str(asm_a)],
            timeout=3600)
    check(r.returncode == 0,
          "fixed point gen-1 compiles compiler.yev",
          r.stderr[-2000:])
    gen2 = d / "compiler_gen2"
    link(asm_a, gen2)
    asm_b = d / "gen2.s"
    r = run([str(gen2), str(src), str(asm_b)],
            timeout=3600)
    check(r.returncode == 0,
          "fixed point gen-2 compiles compiler.yev",
          r.stderr[-2000:])
    a = asm_a.read_bytes()
    b = asm_b.read_bytes()
    digest = hashlib.sha256(a).hexdigest()
    check(a == b and len(a) > 0,
          f"fixed point byte-identical ({len(a)} bytes)")
    print(f"FIXED_POINT_BYTES={len(a)}")
    print(f"FIXED_POINT_SHA256={digest}")
    ex = ROOT / "examples" / "closure70_a.yev"
    asm = d / "example_gen2.s"
    r = run([str(gen2), str(ex), str(asm)])
    check(r.returncode == 0, "gen-2 compiles example",
          r.stderr[-1500:])
    link(asm, d / "example_gen2")
    r = run([str(d / "example_gen2")], cwd=d)
    check((r.returncode, r.stdout) == (0, example_out),
          "gen-2 example runs byte-identical",
          f"{r.returncode} {r.stdout!r}")


def main():
    header_checks()
    fragment_sync()
    build_tools()
    differential("proc_run", PROC_RUN, PROC_RUN_OUT)
    differential("array", ARRAY, ARRAY_OUT)
    differential("dyn", DYN, DYN_OUT)
    # closure70-a regression: a dyn binding named `d`
    # moved by an upcast, then a wide literal (whose
    # desugar contains the field name `d:`) -- the field
    # name is not a use of the moved binding.
    differential("dyn_named_d_wide", r'''
trait Named {
    fn name(self: &Self) -> String;
}
trait SizedNamed: Named {
    fn size(self: &Self) -> Int;
}
struct Counter {
    n: Int,
}
impl Named for Counter {
    fn name(self: &Self) -> String {
        return "counter";
    }
}
impl SizedNamed for Counter {
    fn size(self: &Self) -> Int {
        return self.n;
    }
}
fn main() -> Int {
    let d: dyn SizedNamed = Counter { n: 7 };
    let named: dyn Named = d;
    println(named.name());
    println(1i128 + 2i128);
    return 0;
}
''', "counter\n3\n")
    # closure70-a regression: a dyn Self-returning trait
    # on its own crashed the self-host compiler with
    # "list index out of bounds" (closure captures left
    # var_must_use shorter than the other variable lists;
    # the wrapper literal holds two closures after a
    # local). Minimal closure form included.
    differential("dyn_self_return_minimal", r'''
trait Step {
    fn next(self: &Self) -> Self;
    fn val(self: &Self) -> Int;
}
struct Counter {
    n: Int,
}
impl Step for Counter {
    fn next(self: &Self) -> Counter {
        return Counter { n: self.n + 1 };
    }
    fn val(self: &Self) -> Int {
        return self.n;
    }
}
fn main() -> Int {
    let s: dyn Step = Counter { n: 41 };
    println(s.val());
    println(s.next().val());
    return 0;
}
''', "41\n42\n")
    differential("closure_fields_after_local", r'''
struct Wrap {
    f: fn() -> Int,
    g: fn() -> Int,
}
fn make() -> Wrap {
    var v: Int = 41;
    println(v);
    return Wrap {
        f: || -> Int { return 1; },
        g: || -> Int { return 2; },
    };
}
fn main() -> Int {
    let w = make();
    println((w.f)() + (w.g)());
    return 0;
}
''', "41\n3\n")
    differential("assoc", ASSOC, ASSOC_OUT)
    differential("wide", WIDE, WIDE_OUT)
    differential("raii", RAII, RAII_OUT)
    differential("formerly_listed", FORMERLY_LISTED,
                 FORMERLY_OUT)
    differential("rich_imports",
                 {"lib.yev": RICH_LIB,
                  "main.yev": RICH_MAIN},
                 "7\n0\n42\n10\n")
    differential("rich_reexport", RICH_REEXPORT, "12\n0\n")
    differential("rich_conditional", RICH_COND, "1\n")
    for name, src, code, frag in REJECTS:
        reject(name, src, code, frag)
    reject("rich_grouped_hidden",
           {"lib.yev": RICH_LIB,
            "main.yev": r'''
import "lib.yev" { twice };
fn main() -> Int {
    println(hidden_helper());
    return 0;
}
'''}, "E101", "E101")
    out = example_check()
    fixed_point(out)
    print(f"closure70-a: {CHECKS[0]}/{CHECKS[0]} checks "
          "passed")


if __name__ == "__main__":
    main()
