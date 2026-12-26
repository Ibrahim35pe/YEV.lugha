#!/usr/bin/env python3
"""Closure batch 19 track E: language/compiler/self-host
parity for operators through a trait bound.

Stage 0: index `get`/`set` (and compound through an
index) through a generic trait bound, closing the
remainder named in docs/closure18-e.md; plus two
pre-existing Stage 0 defects found on the way (index
`get` in value position fell through to the list
runtime and segfaulted; compound through a user index
with a non-Copy key reused the key after `get` dropped
it). Self-host: bound binary/unary/bit/shift operators,
bound index get/set, compound assignment and index
assignment (concrete and bound) rewrite in the shared
lt fragment of parser/checker/compiler, in parity with
Stage 0. No new std units. Blocked tracks untouched:
yev.net runtime UTS #46/DNSSEC, yev.device/media.

Differential: accept cases produce byte-identical
stdout under Stage 0 and the self-host compiler (linked
cc -nostdlib -static); self-host parser/checker accept.
Then the fixed point: gen-1 compiles
selfhost/compiler.yev, gen-2 recompiles it to
byte-identical assembly and runs a bound-operator
program. Builds sequential, scratch under target/.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure19-e-tmp"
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


def differential(name, src, want):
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
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(main)])
        check(r.returncode == 0,
              f"{name} selfhost {tool} accept",
              r.stderr[-1500:])
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(main), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler", r.stderr[-1500:])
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


def reject_selfhost(name, src, fragment):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(TOOLS["compiler"]), str(main),
             str(d / "prog.s")])
    check(r.returncode != 0 and fragment in r.stderr,
          f"{name} selfhost reject",
          r.stderr[-1000:])


BOUNDOP = 'trait Ops {\n    fn add(self: &Self, other: &Self) -> Self;\n    fn neg(self: &Self) -> Self;\n    fn eq(self: &Self, other: &Self) -> Bool;\n    fn get(self: &Self, i: Int) -> Int;\n    fn set(self: &mut Self, i: Int, v: Int) -> Unit;\n}\nstruct V { x: Int, y: Int }\nimpl Ops for V {\n    fn add(self: &Self, other: &Self) -> V {\n        return V { x: self.x + other.x, y: self.y + other.y };\n    }\n    fn neg(self: &Self) -> V { return V { x: 0 - self.x, y: 0 - self.y }; }\n    fn eq(self: &Self, other: &Self) -> Bool {\n        return self.x == other.x && self.y == other.y;\n    }\n    fn get(self: &Self, i: Int) -> Int {\n        if i == 0 { return self.x; }\n        return self.y;\n    }\n    fn set(self: &mut Self, i: Int, v: Int) -> Unit {\n        if i == 0 { self.x = v; } else { self.y = v; }\n    }\n}\nfn twice<T: Ops>(v: &T) -> T { return v + v; }\nfn flipped<T: Ops>(v: &T) -> T { return -v; }\nfn same<T: Ops>(a: &T, b: &T) -> Bool { return a == b; }\nfn diff<T: Ops>(a: &T, b: &T) -> Bool { return a != b; }\nfn read<T: Ops>(g: &T, i: Int) -> Int { return g[i]; }\nfn write<T: Ops>(g: &mut T, i: Int, v: Int) -> Unit { g[i] = v; }\nfn bump<T: Ops>(g: &mut T, i: Int) -> Unit { g[i] += 10; }\nfn accum<T: Ops>(v: &T, n: Int) -> T {\n    var acc = -v;\n    var i = 0;\n    while i < n { acc += v; i = i + 1; }\n    return acc;\n}\nfn main() -> Int {\n    var v = V { x: 3, y: 4 };\n    println(twice(&v).x);\n    println(flipped(&v).y);\n    println(same(&v, &v));\n    println(diff(&v, &twice(&v)));\n    println(read(&v, 1));\n    write(&mut v, 0, 30);\n    bump(&mut v, 1);\n    println(v.x);\n    println(v.y);\n    println(accum(&v, 2).x);\n    return 0;\n}\n'
BOUNDOP_OUT = "6\n-4\ntrue\ntrue\n4\n30\n14\n30\n"

BITS = 'trait Bits {\n    fn bitand(self: &Self, other: &Self) -> Self;\n    fn bitor(self: &Self, other: &Self) -> Self;\n    fn bitxor(self: &Self, other: &Self) -> Self;\n    fn shl(self: &Self, other: &Self) -> Self;\n    fn shr(self: &Self, other: &Self) -> Self;\n    fn bitnot(self: &Self) -> Self;\n    fn lt(self: &Self, other: &Self) -> Bool;\n    fn le(self: &Self, other: &Self) -> Bool;\n    fn gt(self: &Self, other: &Self) -> Bool;\n    fn ge(self: &Self, other: &Self) -> Bool;\n}\nstruct W { v: Int }\nimpl Bits for W {\n    fn bitand(self: &Self, other: &Self) -> W { return W { v: self.v & other.v }; }\n    fn bitor(self: &Self, other: &Self) -> W { return W { v: self.v | other.v }; }\n    fn bitxor(self: &Self, other: &Self) -> W { return W { v: self.v ^ other.v }; }\n    fn shl(self: &Self, other: &Self) -> W { return W { v: self.v << other.v }; }\n    fn shr(self: &Self, other: &Self) -> W { return W { v: self.v >> other.v }; }\n    fn bitnot(self: &Self) -> W { return W { v: ~self.v }; }\n    fn lt(self: &Self, other: &Self) -> Bool { return self.v < other.v; }\n    fn le(self: &Self, other: &Self) -> Bool { return self.v <= other.v; }\n    fn gt(self: &Self, other: &Self) -> Bool { return self.v > other.v; }\n    fn ge(self: &Self, other: &Self) -> Bool { return self.v >= other.v; }\n}\nfn band<T: Bits>(a: &T, b: &T) -> T { return a & b; }\nfn bor<T: Bits>(a: &T, b: &T) -> T { return a | b; }\nfn bxor<T: Bits>(a: &T, b: &T) -> T { return a ^ b; }\nfn bshl<T: Bits>(a: &T, b: &T) -> T { return a << b; }\nfn bshr<T: Bits>(a: &T, b: &T) -> T { return a >> b; }\nfn bnot<T: Bits>(a: &T) -> T { return ~a; }\nfn blt<T: Bits>(a: &T, b: &T) -> Bool { return a < b; }\nfn bge<T: Bits>(a: &T, b: &T) -> Bool { return a >= b; }\nfn main() -> Int {\n    let a = W { v: 12 };\n    let b = W { v: 10 };\n    let two = W { v: 2 };\n    println(band(&a, &b).v);\n    println(bor(&a, &b).v);\n    println(bxor(&a, &b).v);\n    println(bshl(&a, &two).v);\n    println(bshr(&a, &two).v);\n    println(bnot(&a).v);\n    println(blt(&b, &a));\n    println(bge(&b, &a));\n    println((a & b).v);\n    println((a << two).v);\n    println((~a).v);\n    var c = W { v: 12 };\n    c &= b;\n    println(c.v);\n    c |= a;\n    println(c.v);\n    return 0;\n}\n'
BITS_OUT = "8\n14\n6\n48\n3\n-13\ntrue\nfalse\n8\n48\n-13\n8\n12\n"

SHAPES = 'trait Addable {\n    fn add(self: &Self, other: &Self) -> Self;\n}\ntrait Negable {\n    fn neg(self: &Self) -> Self;\n}\nstruct V { x: Int }\nimpl Addable for V {\n    fn add(self: &Self, other: &Self) -> V { return V { x: self.x + other.x }; }\n}\nimpl Negable for V {\n    fn neg(self: &Self) -> V { return V { x: 0 - self.x }; }\n}\nfn combo<T: Addable + Negable>(v: &T) -> T { return v + -v; }\nclass Box<T: Addable> {\n    pub value: T\n    fn doubled(self: &Self) -> T { return self.value + self.value; }\n}\ntrait Grid {\n    fn get(self: &Self, k: String) -> V;\n    fn set(self: &mut Self, k: String, v: V) -> Unit;\n}\nstruct G { a: V, b: V }\nimpl Grid for G {\n    fn get(self: &Self, k: String) -> V {\n        if k == "a" { return self.a; }\n        return self.b;\n    }\n    fn set(self: &mut Self, k: String, v: V) -> Unit {\n        if k == "a" { self.a = v; } else { self.b = v; }\n    }\n}\nfn read<T: Grid>(g: &T) -> Int { return g["b"].x; }\nfn write<T: Grid>(g: &mut T) -> Unit { g["a"] = V { x: 30 }; }\nfn bump<T: Grid>(g: &mut T) -> Unit { g["b"] += V { x: 10 }; }\nstruct Holder { v: V }\nfn main() -> Int {\n    let v = V { x: 5 };\n    println(combo(&v).x);\n    let bx = Box { value: V { x: 7 } };\n    println(bx.doubled().x);\n    var g = G { a: V { x: 3 }, b: V { x: 4 } };\n    println(read(&g));\n    write(&mut g);\n    bump(&mut g);\n    println(g.a.x);\n    println(g.b.x);\n    var h = Holder { v: V { x: 1 } };\n    h.v += v;\n    println(h.v.x);\n    println(g["a"].x + g["b"].x);\n    let nested = g["b"].x;\n    println(nested);\n    return 0;\n}\n'
SHAPES_OUT = "0\n14\n4\n30\n14\n6\n44\n14\n"

# Concrete index get in value position, operator on an
# index result, and compound through a String-keyed
# user index (the key-clone fix), concrete and bound.
INDEX_VALUE = """
trait Addable {
    fn add(self: &Self, other: &Self) -> Self;
}
struct V { x: Int }
impl Addable for V {
    fn add(self: &Self, other: &Self) -> V {
        return V { x: self.x + other.x };
    }
}
trait Grid {
    fn get(self: &Self, k: String) -> V;
    fn set(self: &mut Self, k: String, v: V) -> Unit;
}
struct G { a: V, b: V }
impl Grid for G {
    fn get(self: &Self, k: String) -> V {
        if k == "a" { return self.a; }
        return self.b;
    }
    fn set(self: &mut Self, k: String, v: V) -> Unit {
        if k == "a" { self.a = v; }
        else { self.b = v; }
    }
}
fn sum<T: Grid>(g: &T) -> V {
    return g["a"] + g["b"];
}
fn bump<T: Grid>(g: &mut T) -> Unit {
    g["b"] += V { x: 10 };
}
fn main() -> Int {
    var g = G { a: V { x: 3 }, b: V { x: 4 } };
    let first = g["a"];
    println(first.x);
    println(sum(&g).x);
    bump(&mut g);
    println(g.b.x);
    g["a"] += V { x: 100 };
    println(g.a.x);
    return 0;
}
"""
INDEX_VALUE_OUT = "3\n7\n14\n103\n"

OPS_HEAD = BOUNDOP.split("fn twice")[0]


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
    main.write_text(BOUNDOP)
    asm = d / "prog.s"
    r = run([str(gen2), str(main), str(asm)])
    check(r.returncode == 0,
          "gen-2 compiles bound-operator program",
          r.stderr[-1500:])
    link(asm, d / "bin")
    r = run([str(d / "bin")])
    check((r.returncode, r.stdout) == (0, BOUNDOP_OUT),
          "gen-2 bound-operator program runs",
          f"{r.returncode} {r.stdout!r}")


def main():
    check(len(list((ROOT / "std").glob("*.yev"))) == 118,
          "no new std units (118)")
    ensure_yevc()
    build_tools()
    differential("boundop", BOUNDOP, BOUNDOP_OUT)
    differential("bits", BITS, BITS_OUT)
    differential("shapes", SHAPES, SHAPES_OUT)
    differential("index_value", INDEX_VALUE,
                 INDEX_VALUE_OUT)
    # Outside-developer example.
    ex = ROOT / "examples" / "closure19_e.yev"
    r = run([str(YEVC), "build", str(ex),
             "-o", str(TMP / "example")])
    check(r.returncode == 0, "example builds",
          r.stderr[-1500:])
    r = run([str(TMP / "example")])
    check(r.stdout == "6\n-4\ntrue\n4\n30\n14\n30\n",
          "example output",
          repr(r.stdout))
    # Rejects: no bound (Stage 0 E102; self-host rejects
    # the instantiated body), dyn operator stands.
    reject_stage0(
        "rej_nobound_op",
        OPS_HEAD + "fn f<T>(v: &T) -> T "
        "{ return v + v; }\n"
        "fn main() -> Int { return 0; }\n", "E102")
    reject_stage0(
        "rej_nobound_idx",
        OPS_HEAD + "fn f<T>(v: &T) -> Int "
        "{ return v[0]; }\n"
        "fn main() -> Int { return 0; }\n", "E102")
    reject_stage0(
        "rej_nobound_set",
        OPS_HEAD + "fn f<T>(v: &mut T) -> Unit "
        "{ v[0] = 1; }\n"
        "fn main() -> Int { return 0; }\n", "E102")
    reject_stage0(
        "rej_dyn_op",
        OPS_HEAD + "fn f(v: &dyn Ops) -> Int "
        "{ let c = v + v; return 0; }\n"
        "fn main() -> Int { return 0; }\n", "E102")
    reject_stage0(
        "rej_wrong_idx",
        OPS_HEAD + "fn f<T: Ops>(v: &T) -> Int "
        "{ return v[\"x\"]; }\n"
        "fn main() -> Int { return 0; }\n",
        "type mismatch")
    reject_selfhost(
        "rej_sh_nobound_op",
        OPS_HEAD + "fn f<T>(v: &T) -> T "
        "{ return v + v; }\n"
        "fn main() -> Int { let v = V { x: 1, "
        "y: 2 }; println(f(&v).x); return 0; }\n",
        "type mismatch in arithmetic")
    reject_selfhost(
        "rej_sh_wrong_idx",
        OPS_HEAD + "fn f<T: Ops>(v: &T) -> Int "
        "{ return v[\"x\"]; }\n"
        "fn main() -> Int { let v = V { x: 1, "
        "y: 2 }; println(f(&v)); return 0; }\n",
        "type mismatch in argument")
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point skipped (SKIP_FIXED_POINT=1)")
    else:
        fixed_point()
    print(f"{CHECKS[0]} checks passed")
    print("CHECK CLOSURE19 E PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
