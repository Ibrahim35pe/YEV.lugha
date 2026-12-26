#!/usr/bin/env python3
"""Closure batch 20 track E: language/compiler/self-host
parity remainders.

Stage 0: operators, index get/set and compound
assignment through `dyn Trait` (the closure19-e named
remainder), plus two pre-existing dyn defects found on
the way (a `Self`-returning dyn method segfaulted on
the next dispatch; `a.eq(&b)` compared against the
trait-object box and answered wrong). `Self`/`&Self`
arguments unwrap to the concrete value; a `Self`
return rewraps with the receiver's vtable. Nested
`Self` (e.g. `List<Self>`) is rejected E205.

Self-host: impl-block bound scopes in the shared lt
fragment (generic owner's parameters/bounds and the
Clone/Default core-trait rule inside an impl body),
and the call-depth guard in emitted code (60000 limit,
clean exit 101, byte-identical message to Stage 0;
deep recursion segfaulted before). No new std units.
Blocked tracks untouched: yev.net runtime UTS
#46/DNSSEC, yev.device/media.

Differential: impl-bound and plain cases produce
byte-identical stdout under Stage 0 and the self-host
compiler; dyn cases are Stage 0 (self-host `dyn`
generally remains a named remainder). Then the fixed
point: gen-1 compiles selfhost/compiler.yev, gen-2
recompiles it to byte-identical assembly and runs a
program. Builds sequential, scratch under target/.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure20-e-tmp"
CHECKS = [0]
TOOLS = {}


def check(cond, msg, detail=""):
    CHECKS[0] += 1
    if not cond:
        print(f"FAIL {CHECKS[0]} - {msg} {detail}")
        sys.exit(1)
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
    check(r.returncode == 0, "cargo build",
          r.stderr[-2000:])


def build_tools():
    for name in ("parser", "checker", "compiler"):
        exe = TMP / name
        r = run([str(YEVC), "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)], timeout=600)
        check(r.returncode == 0,
              f"build selfhost {name}",
              r.stderr[-2000:])
        TOOLS[name] = exe


def link(asm, exe):
    cc = shutil.which("cc") or shutil.which("gcc")
    check(cc is not None, "cc available")
    r = run([cc, "-nostdlib", "-static", str(asm),
             "-o", str(exe)])
    check(r.returncode == 0, f"link {exe.name}",
          r.stderr[-2000:])


def stage0(name, src, want):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "build", str(main),
             "-o", str(d / "bin0")])
    check(r.returncode == 0, f"{name} stage0 build",
          r.stderr[-1500:])
    r = run([str(d / "bin0")])
    check((r.returncode, r.stdout) == (0, want),
          f"{name} stage0 run",
          f"{r.returncode} {r.stdout!r}")


def differential(name, src, want):
    stage0(name, src, want)
    d = TMP / name
    main = d / "main.yev"
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(main)])
        check(r.returncode == 0,
              f"{name} selfhost {tool} accept",
              r.stderr[-1500:])
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(main), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler", r.stderr[-1500:])
    check("yev_rt_depth_enter" in asm.read_text(),
          f"{name} selfhost asm has depth guard")
    link(asm, d / "bin1")
    r = run([str(d / "bin1")])
    check((r.returncode, r.stdout) == (0, want),
          f"{name} selfhost run byte-identical",
          f"{r.returncode} {r.stdout!r}")


def reject_stage0(name, src, fragment):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "check", str(main)])
    check(r.returncode != 0 and fragment in r.stderr,
          f"{name} stage0 reject {fragment}",
          r.stderr[-1000:])


DYN = """
trait Ops {
    fn add(self: &Self, other: &Self) -> Self;
    fn neg(self: &Self) -> Self;
    fn eq(self: &Self, other: &Self) -> Bool;
    fn lt(self: &Self, other: &Self) -> Bool;
    fn bitand(self: &Self, other: &Self) -> Self;
    fn bitnot(self: &Self) -> Self;
    fn get(self: &Self, i: Int) -> Int;
    fn set(self: &mut Self, i: Int, v: Int) -> Unit;
    fn val(self: &Self) -> Int;
    fn take(self: &Self, other: Self) -> Int;
}
struct V { x: Int }
impl Ops for V {
    fn add(self: &Self, other: &Self) -> V {
        return V { x: self.x + other.x };
    }
    fn neg(self: &Self) -> V { return V { x: 0 - self.x }; }
    fn eq(self: &Self, other: &Self) -> Bool {
        return self.x == other.x;
    }
    fn lt(self: &Self, other: &Self) -> Bool {
        return self.x < other.x;
    }
    fn bitand(self: &Self, other: &Self) -> V {
        return V { x: self.x & other.x };
    }
    fn bitnot(self: &Self) -> V { return V { x: ~self.x }; }
    fn get(self: &Self, i: Int) -> Int { return self.x + i; }
    fn set(self: &mut Self, i: Int, v: Int) -> Unit {
        self.x = v + i;
    }
    fn val(self: &Self) -> Int { return self.x; }
    fn take(self: &Self, other: Self) -> Int {
        return self.x + other.x;
    }
}
struct W { x: Int }
impl Ops for W {
    fn add(self: &Self, other: &Self) -> W {
        return W { x: self.x * 10 + other.x };
    }
    fn neg(self: &Self) -> W { return W { x: 0 - self.x }; }
    fn eq(self: &Self, other: &Self) -> Bool {
        return self.x == other.x;
    }
    fn lt(self: &Self, other: &Self) -> Bool {
        return self.x < other.x;
    }
    fn bitand(self: &Self, other: &Self) -> W {
        return W { x: self.x & other.x };
    }
    fn bitnot(self: &Self) -> W { return W { x: ~self.x }; }
    fn get(self: &Self, i: Int) -> Int { return self.x + i; }
    fn set(self: &mut Self, i: Int, v: Int) -> Unit {
        self.x = v + i;
    }
    fn val(self: &Self) -> Int { return self.x; }
    fn take(self: &Self, other: Self) -> Int {
        return self.x + other.x;
    }
}
fn twice(p: &dyn Ops) -> Int { return (p + p).val(); }
fn make() -> dyn Ops { return W { x: 4 }; }
fn main() -> Int {
    var a: dyn Ops = V { x: 3 };
    var b: dyn Ops = V { x: 3 };
    println(a.eq(&b));
    println(a == b);
    println(a != b);
    println(a < b);
    println((a + b).val());
    println((-a).val());
    println((a & b).val());
    println((~a).val());
    println(a.neg().val());
    println(a.add(&b).val());
    println(a[10]);
    a[1] = 40;
    println(a.val());
    a[0] += 2;
    println(a.val());
    var d: dyn Ops = V { x: 5 };
    d += b;
    println(d.val());
    var b2: dyn Ops = V { x: 3 };
    println(d.take(b2));
    println(d.take(V { x: 100 }));
    println(d.eq(&V { x: 8 }));
    println(twice(&a));
    println(twice(&make()));
    println((make() + make()).val());
    let xs: List<dyn Ops> = [V { x: 1 }, W { x: 2 }];
    println(xs[0].val());
    println(xs[1].val());
    println((xs[1] + xs[1]).val());
    return 0;
}
"""
DYN_OUT = ("true\ntrue\nfalse\nfalse\n6\n-3\n3\n-4\n-3\n6\n"
           "13\n41\n43\n8\n11\n108\ntrue\n86\n44\n44\n"
           "1\n2\n22\n")

# Index through dyn with String keys and Self element:
# get/set/compound all move Self through the box.
DYN_INDEX = """
trait Grid {
    fn add(self: &Self, other: &Self) -> Self;
    fn get(self: &Self, k: String) -> Self;
    fn set(self: &mut Self, k: String, v: Self) -> Unit;
    fn val(self: &Self) -> Int;
}
struct V { x: Int }
impl Grid for V {
    fn add(self: &Self, other: &Self) -> V {
        return V { x: self.x + other.x };
    }
    fn get(self: &Self, k: String) -> V {
        return V { x: self.x + 1 };
    }
    fn set(self: &mut Self, k: String, v: V) -> Unit {
        self.x = v.x;
    }
    fn val(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Grid = V { x: 3 };
    println(a["k"].val());
    a["k"] = V { x: 50 };
    println(a.val());
    var b: dyn Grid = V { x: 7 };
    a["k"] = b;
    println(a.val());
    a["k"] += V { x: 1 };
    println(a.val());
    return 0;
}
"""
DYN_INDEX_OUT = "4\n50\n7\n9\n"

# Impl-block bound scope: inside `impl Clone for Box`
# the parameter T is bound by Clone (core-trait rule),
# so operators/index on T rewrite in the self-host lt
# fragment exactly as Stage 0 checks them.
IMPL_BOUND = """
trait Clone {
    fn clone(self: &Self) -> Self;
    fn add(self: &Self, other: &Self) -> Self;
    fn get(self: &Self, i: Int) -> Int;
}
struct V { x: Int }
impl Clone for V {
    fn clone(self: &Self) -> V { return V { x: self.x }; }
    fn add(self: &Self, other: &Self) -> V {
        return V { x: self.x + other.x };
    }
    fn get(self: &Self, i: Int) -> Int { return self.x + i; }
}
struct Box<T> { value: T }
impl Clone for Box {
    fn clone(self: &Self) -> Box<T> {
        return Box { value: self.value.clone() };
    }
    fn add(self: &Self, other: &Self) -> Box<T> {
        return Box { value: self.value + other.value };
    }
    fn get(self: &Self, i: Int) -> Int {
        return self.value[i];
    }
}
fn main() -> Int {
    let a = Box { value: V { x: 7 } };
    let b = a.clone();
    println(b.value.x);
    println((a + b).value.x);
    println(a[10]);
    return 0;
}
"""
IMPL_BOUND_OUT = "7\n14\n17\n"

REC = """
fn f(n: Int) -> Int { return f(n + 1); }
fn main() -> Int { println(f(0)); return 0; }
"""

# Deep but legal recursion under the limit, plus a
# closure and a generator (guard balance on every
# emitted function shape).
SHAPES = """
fn deep(n: Int) -> Int {
    if n == 0 { return 0; }
    return deep(n - 1) + 1;
}
generator fn count() -> Int {
    yield 1;
    yield 2;
}
fn main() -> Int {
    println(deep(5000));
    let inc = |x: Int| -> Int { return x + 1; };
    println(inc(41));
    var total = 0;
    for v in count() { total = total + v; }
    println(total);
    return 0;
}
"""
SHAPES_OUT = "5000\n42\n3\n"


def fixed_point():
    comp_src = ROOT / "selfhost" / "compiler.yev"
    asm_a = TMP / "gen1.s"
    r = run([str(TOOLS["compiler"]), str(comp_src),
             str(asm_a)], timeout=1200)
    check(r.returncode == 0,
          "fixed point gen-1 compiles compiler.yev",
          r.stderr[-2000:])
    gen2 = TMP / "compiler_gen2"
    link(asm_a, gen2)
    asm_b = TMP / "gen2.s"
    r = run([str(gen2), str(comp_src), str(asm_b)],
            timeout=1200)
    check(r.returncode == 0,
          "fixed point gen-2 compiles compiler.yev",
          r.stderr[-2000:])
    a = asm_a.read_bytes()
    b = asm_b.read_bytes()
    check(a == b and len(a) > 0,
          f"fixed point byte-identical ({len(a)} bytes)")
    print(f"FIXED_POINT_BYTES={len(a)}")
    d = TMP / "gen2_program"
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(IMPL_BOUND)
    asm = d / "prog.s"
    r = run([str(gen2), str(main), str(asm)])
    check(r.returncode == 0,
          "gen-2 compiles impl-bound program",
          r.stderr[-1500:])
    link(asm, d / "bin")
    r = run([str(d / "bin")])
    check((r.returncode, r.stdout) == (0, IMPL_BOUND_OUT),
          "gen-2 impl-bound program runs",
          f"{r.returncode} {r.stdout!r}")


def main():
    check(len(list((ROOT / "std").glob("*.yev"))) == 118,
          "no new std units (118)")
    ensure_yevc()
    build_tools()
    stage0("dyn", DYN, DYN_OUT)
    stage0("dyn_index", DYN_INDEX, DYN_INDEX_OUT)
    differential("impl_bound", IMPL_BOUND, IMPL_BOUND_OUT)
    differential("shapes", SHAPES, SHAPES_OUT)
    # Outside-developer example.
    ex = ROOT / "examples" / "closure20_e.yev"
    r = run([str(YEVC), "build", str(ex),
             "-o", str(TMP / "example")])
    check(r.returncode == 0, "example builds",
          r.stderr[-1500:])
    r = run([str(TMP / "example")])
    check(r.stdout ==
          "true\n6\n-3\n13\n43\n8\n",
          "example output", repr(r.stdout))
    # Depth guard: Stage 0 and self-host both die
    # cleanly with exit 101 and the same message.
    d = TMP / "rec"
    d.mkdir(parents=True, exist_ok=True)
    (d / "main.yev").write_text(REC)
    r = run([str(YEVC), "build", str(d / "main.yev"),
             "-o", str(d / "bin0")])
    check(r.returncode == 0, "rec stage0 build",
          r.stderr[-1500:])
    r0 = run([str(d / "bin0")], timeout=60)
    check(r0.returncode == 101 and
          "stack overflow (call depth limit)" in r0.stderr,
          "rec stage0 clean 101",
          f"{r0.returncode} {r0.stderr!r}")
    r = run([str(TOOLS["compiler"]), str(d / "main.yev"),
             str(d / "prog.s")])
    check(r.returncode == 0, "rec selfhost compiler",
          r.stderr[-1500:])
    link(d / "prog.s", d / "bin1")
    r1 = run([str(d / "bin1")], timeout=60)
    check(r1.returncode == 101 and
          r1.stderr == r0.stderr,
          "rec selfhost clean 101 same message",
          f"{r1.returncode} {r1.stderr!r}")
    # AArch64 parity for dyn dispatch: asm emits and
    # assembles when clang is available (assemble-only,
    # not device proof).
    d = TMP / "dyn"
    r = run([str(YEVC), "emit-asm-aarch64",
             str(d / "main.yev")])
    check(r.returncode == 0, "dyn aarch64 asm emits",
          r.stderr[-1500:])
    asm64 = TMP / "dyn_aarch64.s"
    asm64.write_text(r.stdout)
    clang = shutil.which("clang")
    if clang:
        r = run([clang, "--target=aarch64-linux-gnu",
                 "-c", str(asm64),
                 "-o", str(TMP / "dyn_aarch64.o")])
        check(r.returncode == 0,
              "dyn aarch64 asm assembles",
              r.stderr[-1500:])
    else:
        print("clang absent; aarch64 assemble skipped")
    # Rejects.
    reject_stage0(
        "rej_dyn_no_eq",
        "trait T { fn val(self: &Self) -> Int; }\n"
        "struct V { x: Int }\n"
        "impl T for V { fn val(self: &Self) -> Int "
        "{ return self.x; } }\n"
        "fn main() -> Int { var a: dyn T = V { x: 1 }; "
        "var b: dyn T = V { x: 1 }; println(a == b); "
        "return 0; }\n",
        "does not support equality")
    reject_stage0(
        "rej_dyn_wrong_idx",
        "trait T { fn get(self: &Self, i: Int) -> Int; }\n"
        "struct V { x: Int }\n"
        "impl T for V { fn get(self: &Self, i: Int) "
        "-> Int { return self.x + i; } }\n"
        "fn main() -> Int { var a: dyn T = V { x: 1 }; "
        "println(a[\"x\"]); return 0; }\n",
        "type mismatch")
    reject_stage0(
        "rej_dyn_nested_self",
        "trait T { fn all(self: &Self) -> List<Self>; }\n"
        "struct V { x: Int }\n"
        "impl T for V { fn all(self: &Self) -> List<V> "
        "{ return [V { x: self.x }]; } }\n"
        "fn main() -> Int { var a: dyn T = V { x: 1 }; "
        "println(a.all().len()); return 0; }\n",
        "E205")
    reject_stage0(
        "rej_dyn_no_set",
        "trait T { fn get(self: &Self, i: Int) -> Int; }\n"
        "struct V { x: Int }\n"
        "impl T for V { fn get(self: &Self, i: Int) "
        "-> Int { return self.x + i; } }\n"
        "fn main() -> Int { var a: dyn T = V { x: 1 }; "
        "a[0] = 2; return 0; }\n",
        "cannot index dyn T")
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point skipped (SKIP_FIXED_POINT=1)")
    else:
        fixed_point()
    print(f"{CHECKS[0]} checks passed")
    print("CHECK CLOSURE20 E PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
