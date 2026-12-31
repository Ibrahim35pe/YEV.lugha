#!/usr/bin/env python3
r"""Closure68-a: @derive(Ord)/@derive(Hash) parity +
debugger instrumentation fixes.

1. `@derive(Ord)` / `@derive(Hash)` (named remainder
   from docs/closure67-a.md; base rejected both E205 in
   Stage 0 and the self-hosted tools). Ord generates
   `cmp(self, other) -> Int` (-1/0/1, lexicographic in
   declaration order); Hash generates `hash(self) ->
   Int` (bounded modular mix, Eq-equal values hash
   equally). Structs, enums, generic instances and
   classes, Stage 0 and self-hosted parser/checker/
   compiler with identical stdout (hash values too).
2. Debugger instrumentation defects reproduced on the
   base: `yevc debug --all` failed to check its own
   instrumented program (E201 borrow/use of moved
   value, E102 to_string(Task)) on ordinary programs
   that move a heap local / match a heap scrutinee /
   hold a Task local -- the construct behind the
   external "debugger instrumentation type mismatch on
   a big app" report. Snapshots now render moved
   bindings as `<moved>`, async calls infer Task<ret>,
   and rendering borrows instead of moving handles.
3. Big-app checker probe: apps/external + apps/external
   check ok (CPU ~1s each; wall time under parallel
   load is throttling, not a checker failure).

Sequential only. Stale-yevc gate as in
check_closure67_a.py. Honest remainders are in
docs/closure68-a.md (preview constants are Studio-side;
no phone APK claim).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=900, inp=None):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          input=inp)


for tool in ("parser", "checker", "compiler"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} Closure68-a markers",
          text.count("Closure68-a") >= 4
          and "fn meta_cmp_value(" in text
          and "fn lt_cmp_expr(" in text)

# ---- stale-yevc gate ---------------------------------
YEVC = os.environ.get("YEVC", "")
if not YEVC or not pathlib.Path(YEVC).is_file():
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
            pathlib.Path.home() / ".cargo" / "bin"
            / "cargo")
        print("building fresh release yevc "
              "(stale-yevc gate)")
        env = dict(os.environ, CARGO_BUILD_JOBS="2")
        r = subprocess.run(
            [cargo, "build", "--release"],
            capture_output=True, text=True,
            timeout=1800, env=env, cwd=ROOT)
        check("fresh release yevc builds",
              r.returncode == 0, r.stdout + r.stderr)
    YEVC = str(cand)
if not pathlib.Path(YEVC).is_file():
    print("FAIL - yevc not built")
    sys.exit(1)

EXPECTED_EXAMPLE = (
    "-1\n1\n-1\n0\ntrue\n-1\n-1\n-1\ntrue\n-1\n"
    "true\n0\ntrue\n4\n")

# Parity probes: Stage 0 stdout == self-host-compiled
# stdout == expected. Hash values are printed where
# they must agree across compilers.
PARITY = [
    ("struct_fields", """@derive(Ord, Hash, Eq)
struct P { x: Int, name: String, ok: Bool }
fn main() -> Int {
    let a = P { x: 1, name: "a", ok: true };
    let b = P { x: 1, name: "a", ok: false };
    println(a.cmp(&b));
    println(b.cmp(&a));
    println(a.hash());
    println(b.hash());
    println(a.eq(&a));
    return 0; }
""", None),
    ("enum_variants", """@derive(Ord, Hash)
enum E { A(Int, String), B, C(Float) }
fn main() -> Int {
    println(E::A(1, "x").cmp(&E::B));
    println(E::B.cmp(&E::C(0.5)));
    println(E::A(1, "x").cmp(&E::A(1, "y")));
    println(E::A(1, "x").hash());
    println(E::B.hash());
    println(E::C(0.5).hash());
    return 0; }
""", None),
    ("containers", """@derive(Ord, Hash)
struct P {
    xs: List<Int>,
    opt: Option<String>,
    res: Result<Int, String>,
    pair: (Int, Bool),
    arr: Array<Int, 3>
}
fn main() -> Int {
    let a = P { xs: [1, 2], opt: Option::None,
        res: Result::Ok(1), pair: (1, true),
        arr: [1, 2, 3] };
    let b = P { xs: [1, 2, 0], opt: Option::Some("a"),
        res: Result::Err("e"), pair: (1, false),
        arr: [1, 2, 4] };
    println(a.cmp(&b));
    println(a.hash());
    println(b.hash());
    return 0; }
""", None),
    ("float_total_order", """@derive(Ord, Hash, Eq)
struct P { v: Float }
fn main() -> Int {
    let nan = P { v: 0.0 / 0.0 };
    let inf = P { v: 1.0 / 0.0 };
    let negzero = P { v: 0.0 - 0.0 };
    let zero = P { v: 0.0 };
    println(nan.cmp(&inf));
    println(inf.cmp(&nan));
    println(nan.cmp(&nan));
    println(negzero.cmp(&zero));
    println(negzero.hash() == zero.hash());
    println(nan.hash());
    return 0; }
""", None),
    ("wide_numerics", """@derive(Ord, Hash)
struct P {
    a: Int128, b: UInt128, c: UInt64,
    d: Float32, e: Char, f: Byte, g: Float16
}
fn main() -> Int {
    let p = P { a: 170141183460469231731687303715884105727i128,
        b: 340282366920938463463374607431768211455u128,
        c: 18446744073709551615u64, d: 1.5f32,
        e: 'x', f: 255u8, g: 1.5f16 };
    let q = P { a: 0i128 - 5i128, b: 0u128, c: 0u64,
        d: 0.0f32 - 0.0f32, e: 'a', f: 0u8, g: 0.5f16 };
    println(p.cmp(&q));
    println(p.hash());
    println(q.hash());
    return 0; }
""", None),
    ("generic_struct_enum", """@derive(Ord, Hash, Eq)
struct Box<T> { value: T }
@derive(Ord, Hash, Eq)
enum Maybe<T> { Just(T), Empty }
fn main() -> Int {
    let a = Box { value: "b" };
    let b = Box { value: "a" };
    println(a.cmp(&b));
    println(a.hash());
    let just: Maybe<Int> = Maybe::Just(1);
    let bigger: Maybe<Int> = Maybe::Just(2);
    println(just.cmp(&bigger));
    println(just.hash());
    println(bigger.hash());
    return 0; }
""", None),
    ("nested_derive", """@derive(Ord, Hash, Eq)
struct Inner { x: Int }
@derive(Ord, Hash, Eq)
struct Outer { inner: Inner, tag: String }
fn main() -> Int {
    let a = Outer { inner: Inner { x: 1 }, tag: "t" };
    let b = Outer { inner: Inner { x: 2 }, tag: "t" };
    println(a.cmp(&b));
    println(a.hash());
    return 0; }
""", None),
    ("class_hierarchy", """@derive(Ord, Hash, Eq)
class Animal { pub legs: Int = 4, }
@derive(Ord, Hash, Eq)
class Dog extends Animal { pub good: Bool = true, }
fn main() -> Int {
    let a = Animal { };
    let d = Dog { };
    println(a.cmp(&a));
    println(d.cmp(&d));
    println(a.hash());
    println(d.hash());
    let as_animal: Animal = d;
    println(as_animal.cmp(&a));
    println(a.cmp(&as_animal));
    return 0; }
""", None),
    ("list_resize", """fn main() -> Int {
    var xs: List<Int> = [1, 2, 3];
    xs.resize(5, 9);
    println(xs.len());
    println(xs[4]);
    xs.resize(1, 9);
    println(xs.len());
    xs.resize(0 - 1, 9);
    println(xs.len());
    return 0; }
""", "5\n9\n1\n0\n"),
    ("empty_and_unit", """@derive(Ord, Hash, Eq)
struct Empty { }
@derive(Ord, Hash, Eq)
enum One { Only }
fn main() -> Int {
    let e = Empty { };
    println(e.cmp(&e));
    println(e.hash());
    println(One::Only.cmp(&One::Only));
    println(One::Only.hash());
    return 0; }
""", None),
]

NEGATIVE = [
    ("derive_unknown",
     "@derive(Bogus)\nstruct S { n: Int }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("derive_ord_fn_field",
     "@derive(Ord)\nstruct S { f: fn(Int) -> Int }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("derive_hash_fn_field",
     "@derive(Hash)\nstruct S { f: fn(Int) -> Int }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("derive_ord_dup",
     "@derive(Ord, Ord)\nstruct S { n: Int }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("fn_param_pattern",
     "fn add((a, b): (Int, Int)) -> Int"
     " { return a + b; }\n"
     "fn main() -> Int { return 0; }\n", "E002"),
]

# Debugger instrumentation: plain run ok, debug --all
# must also run (base failed E201/E102 in the
# instrumented program for the first three).
DEBUG_CASES = [
    ("moved_local", """enum E { A(Int, String), B }
fn main() -> Int {
    let e = E::A(2, "hi");
    let f = e;
    println(match f { E::A(n, s) => n + s.len(), E::B => 0 });
    var xs = [1, 2, 3];
    let ys = xs;
    println(ys.len());
    let s = "hello";
    let t = s;
    println(t.len());
    return 0; }
"""),
    ("match_scrutinee", """enum E { A(Int, String), B }
fn f(e: E) -> Int {
    return match e {
        E::A(n, s) => n + s.len(),
        E::B => 0 };
}
fn main() -> Int {
    println(f(E::A(2, "hi")));
    println(f(E::B));
    return 0; }
"""),
    ("async_task_local", """async fn work(x: Int) -> Int { return x * 2; }
fn main() -> Int {
    let t = work(21);
    println(t.join());
    return 0; }
"""),
    ("owned_self_consume", """struct C { n: Int }
impl C {
    fn consume(self: Self) -> Int { return self.n; }
    fn peek(self: &Self) -> Int { return self.n; }
}
fn main() -> Int {
    let c = C { n: 7 };
    println(c.peek());
    println(c.consume());
    println(1);
    return 0; }
"""),
    ("foreach_iterable", """fn main() -> Int {
    var xs = [1, 2, 3];
    var total = 0;
    for x in xs { total += x; }
    println(total);
    return 0; }
"""),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    example = ROOT / "examples" / "closure68_a.yev"
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("example" + label.replace("-", "_"))
        r = run([YEVC, "build", str(example),
                 "-o", str(exe)] + opt)
        check(f"example builds {label}",
              r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm",
                 "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)",
          r2.stdout == r.stdout, r2.stdout + r2.stderr)

    # Self-hosted tools, built sequentially.
    tools = {}
    for tool in ("parser", "checker", "compiler"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds",
              r.returncode == 0, r.stdout + r.stderr)
        tools[tool] = str(exe)

    def selfhost_run(f):
        rcomp = run([tools["compiler"], str(f)])
        if rcomp.returncode != 0:
            return "<compile failed>", rcomp.stderr
        asm = tmp / (f.stem + ".s")
        asm.write_text(rcomp.stdout)
        exe = tmp / (f.stem + "_sh")
        ra = run([YEVC, "assemble", str(asm),
                  "-o", str(exe)])
        if ra.returncode != 0:
            return "<assemble failed>", ra.stderr
        return run([str(exe)]).stdout, ""

    rp = run([tools["parser"], str(example), "--compact"])
    rc = run([tools["checker"], str(example)])
    check("example parser+checker accept",
          rp.returncode == 0 and rc.returncode == 0,
          rp.stderr + rc.stdout + rc.stderr)
    out_sh, err = selfhost_run(example)
    check("example selfhost output matches",
          out_sh == EXPECTED_EXAMPLE,
          f"selfhost={out_sh!r} err={err[-500:]!r}")

    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        check(f"parity {name} accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr)
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        out_sh, err = selfhost_run(f)
        ok = out0 == out_sh and out0 != "<build failed>"
        if expected is not None:
            ok = ok and out0 == expected
        check(f"parity {name} outputs match",
              ok,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"err={err[-500:]!r}")

    for name, src, code in NEGATIVE:
        f = tmp / f"neg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected by all ({code})",
              r0.returncode != 0 and rp.returncode != 0
              and rc.returncode != 0
              and rcomp.returncode != 0
              and code in (r0.stdout + r0.stderr),
              f"stage0={r0.returncode} "
              f"parser={rp.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr
              + rcomp.stderr[-500:])

    for name, src in DEBUG_CASES:
        f = tmp / f"dbg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "run", str(f)])
        rd = run([YEVC, "debug", str(f), "--all"],
                 inp="continue\n", timeout=120)
        rt = run([YEVC, "trace", str(f), "--all"],
                 timeout=120)
        check(f"debugger {name} plain+debug+trace run",
              r0.returncode == 0 and rd.returncode == 0
              and rt.returncode == 0
              and "cannot be traced" not in
              (rd.stdout + rd.stderr + rt.stdout
               + rt.stderr),
              f"plain={r0.returncode} debug={rd.returncode} "
              f"trace={rt.returncode}\n"
              + (rd.stdout + rd.stderr)[-1000:]
              + (rt.stdout + rt.stderr)[-500:])

    # Big-app checker probe (CPU-bound; generous
    # timeout because wall time under parallel load is
    # throttling, not a checker failure).
    for app in ("external-app", "external-app"):
        f = ROOT / "apps" / app / "src" / "main.yev"
        r = run([YEVC, "check", str(f)], timeout=600)
        check(f"big app {app} checks",
              r.returncode == 0, r.stdout + r.stderr)

print(f"{'FAIL' if fails else 'PASS'} closure68-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
