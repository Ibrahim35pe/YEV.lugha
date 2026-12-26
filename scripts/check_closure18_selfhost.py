#!/usr/bin/env python3
"""Closure batch 18 track A check: self-host fixed point.

Regression for the baseline fixed-point failure: the
Stage 0-built self-host compiler compiling
selfhost/parser.yev / compiler.yev died with "cannot
infer empty list type" in the merged program (and
segfaulted under memory pressure before reaching it),
because

- match arms did not propagate the first arm's type as
  the expected type of later arms, so
  `match o { Some(v) => v, None => [] }` (std/x509,
  closure13) failed inference in an unannotated let;
- generic calls did not bind type parameters from the
  expected return type before compiling arguments, so
  `mutex_new((n, []))` in a typed field
  (std/concurrent, closure13/14) failed the same way;
- the merged-program stub recovery re-tokenized the
  whole merged program for every import, and the
  whole-program resolve tokenized it twice, churning
  the arena until the compile segfaulted under load.

This check differentially compares Stage 0 against the
self-host compiler/checker/parser on those forms
(accept cases byte-identical stdout; the empty-list
first match arm stays rejected, as in Stage 0), then
proves the byte-identical fixed point: gen-1 (Stage
0-built self-host compiler) compiles
selfhost/compiler.yev, the linked gen-2 recompiles it
to identical assembly, and gen-2 compiles and runs a
program using both inference forms.

Run:  python3 scripts/check_closure18_selfhost.py
Env:  SKIP_FIXED_POINT=1  (differential cases only)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure18-selfhost-tmp"
CHECKS = [0]
TOOLS = {}


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)
    print(f"ok {CHECKS[0]} - {msg}")


def run(cmd, timeout=300):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          env=env)


def ensure_yevc():
    TMP.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PATH"] = (str(Path.home() / ".cargo" / "bin")
                   + ":" + env.get("PATH", ""))
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(["cargo", "build"], cwd=ROOT,
                       env=env, capture_output=True,
                       text=True, timeout=900)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


def build_tools():
    # Sequential builds: memory is tight.
    for name in ("parser", "checker", "compiler"):
        exe = TMP / name
        r = run([str(YEVC), "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)], timeout=600)
        check(r.returncode == 0,
              f"build selfhost {name}: {r.stderr[-2000:]}")
        TOOLS[name] = exe


def link(asm, exe):
    cc = shutil.which("cc") or shutil.which("gcc")
    check(cc is not None, "cc available")
    r = run([cc, "-nostdlib", "-static", str(asm),
             "-o", str(exe)], timeout=300)
    check(r.returncode == 0,
          f"link {exe.name}: {r.stderr[-2000:]}")


def expect_differential(name, src, want_stdout):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "build", str(main),
             "-o", str(d / "bin0")])
    check(r.returncode == 0,
          f"{name} stage0 build: {r.stderr[-1500:]}")
    r = run([str(d / "bin0")])
    check((r.returncode, r.stdout) == (0, want_stdout),
          f"{name} stage0 run {r.returncode} {r.stdout!r}")
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(main)])
        check(r.returncode == 0,
              f"{name} selfhost {tool}: {r.stderr[-1500:]}")
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(main), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler: {r.stderr[-1500:]}")
    link(asm, d / "bin1")
    r = run([str(d / "bin1")])
    check((r.returncode, r.stdout) == (0, want_stdout),
          f"{name} selfhost run {r.returncode} {r.stdout!r}")


def expect_reject(name, src, fragment):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "check", str(main)])
    check(r.returncode != 0 and fragment in r.stderr,
          f"{name} stage0 reject: {r.stderr[-1000:]}")
    r = run([str(TOOLS["compiler"]), str(main),
             str(d / "prog.s")])
    check(r.returncode != 0 and fragment in r.stderr,
          f"{name} selfhost compiler reject: "
          f"{r.stderr[-1000:]}")


MATCH_EMPTY = """
fn get() -> Option<List<Int>> {
    return Option::Some([1, 2]);
}
fn main() -> Int {
    let r = match get() {
        Some(encoded) => encoded,
        None => [],
    };
    println(r.len());
    return 0;
}
"""

# std/x509 x509_ocsp_sign shape: nested matches inside a
# match arm block, empty lists in the None arms.
NESTED_MATCH_EMPTY = """
fn enc(n: Int) -> Option<List<Int>> {
    if n > 0 { return Option::Some([n]); }
    return Option::None;
}
fn sign(n: Int) -> List<Int> {
    return match enc(n) {
        Some(value) => {
            let r_bytes = match enc(value[0]) {
                Some(encoded) => encoded,
                None => [],
            };
            let s_bytes = match enc(2) {
                Some(encoded) => encoded,
                None => [],
            };
            if r_bytes.len() == 0 || s_bytes.len() == 0 {
                return [];
            }
            r_bytes
        },
        None => [],
    };
}
fn main() -> Int {
    println(sign(7).len());
    println(sign(0 - 1).len());
    return 0;
}
"""

GENERIC_EMPTY = """
fn ident<T>(v: T) -> T { return v; }
struct Box<T> { value: T }
fn box_new<T>(v: T) -> Box<T> {
    return Box { value: v };
}
struct Latch { state: Box<(Int, List<Int>)> }
fn make(n: Int) -> Latch {
    return Latch { state: box_new((n, [])) };
}
fn main() -> Int {
    let p: (Int, List<Int>) = ident((3, []));
    let b: Box<(Int, List<Int>)> = box_new((4, []));
    println(p.0 + p.1.len());
    println(b.value.0 + b.value.1.len());
    println(make(5).state.value.0);
    return 0;
}
"""

MATCH_EMPTY_FIRST = """
fn get() -> Option<List<Int>> {
    return Option::Some([1, 2]);
}
fn main() -> Int {
    let r = match get() {
        None => [],
        Some(encoded) => encoded,
    };
    println(r.len());
    return 0;
}
"""

TASK_DONE = """
async fn work() -> Int { return 41; }
fn main() -> Int {
    let t: Task<Int> = work();
    var spins: Int = 0;
    while !t.is_done() && spins < 100000 {
        spins = spins + 1;
    }
    println(t.is_done());
    println(t.join() + 1);
    return 0;
}
"""

GEN2_PROGRAM = MATCH_EMPTY.replace(
    "println(r.len());",
    "println(r.len());\n"
    "    let p: (Int, List<Int>) = ident2((9, []));\n"
    "    println(p.0);",
).replace(
    "fn main()",
    "fn ident2<T>(v: T) -> T { return v; }\nfn main()",
)


def fixed_point():
    comp_src = ROOT / "selfhost" / "compiler.yev"
    asm_a = TMP / "gen1.s"
    r = run([str(TOOLS["compiler"]), str(comp_src),
             str(asm_a)], timeout=1200)
    check(r.returncode == 0,
          f"fixed point gen-1 compiles compiler.yev: "
          f"{r.stderr[-2000:]}")
    gen2 = TMP / "compiler_gen2"
    link(asm_a, gen2)
    asm_b = TMP / "gen2.s"
    r = run([str(gen2), str(comp_src), str(asm_b)],
            timeout=1200)
    check(r.returncode == 0,
          f"fixed point gen-2 compiles compiler.yev: "
          f"{r.stderr[-2000:]}")
    a = asm_a.read_bytes()
    b = asm_b.read_bytes()
    check(a == b and len(a) > 0,
          f"fixed point byte-identical ({len(a)} bytes)")
    print(f"FIXED_POINT_BYTES={len(a)}")
    # gen-2 compiles and runs both inference forms.
    d = TMP / "gen2_program"
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(GEN2_PROGRAM)
    asm = d / "prog.s"
    r = run([str(gen2), str(main), str(asm)])
    check(r.returncode == 0,
          f"gen-2 compiles inference program: "
          f"{r.stderr[-1500:]}")
    link(asm, d / "bin")
    r = run([str(d / "bin")])
    check((r.returncode, r.stdout) == (0, "2\n9\n"),
          f"gen-2 program runs {r.returncode} {r.stdout!r}")


def main():
    ensure_yevc()
    build_tools()
    expect_differential("match_empty", MATCH_EMPTY, "2\n")
    expect_differential("nested_match_empty",
                        NESTED_MATCH_EMPTY, "1\n0\n")
    expect_differential("generic_empty", GENERIC_EMPTY,
                        "3\n4\n5\n")
    expect_differential("task_is_done", TASK_DONE,
                        "true\n42\n")
    expect_reject("match_empty_first", MATCH_EMPTY_FIRST,
                  "empty list")
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point skipped (SKIP_FIXED_POINT=1)")
    else:
        fixed_point()
    print(f"{CHECKS[0]} checks passed")
    print("CHECK CLOSURE18 SELFHOST PASSED")


if __name__ == "__main__":
    main()
