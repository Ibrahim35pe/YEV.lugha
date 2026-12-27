#!/usr/bin/env python3
"""Closure batch 32 track A: Stage 1 self-host parity.

The four Stage 1 remainders named in closure30-audit /
closure31-audit, closed here:

1. Self-host `dyn Trait` tails: generic traits (per-
   instantiation wrappers), generic trait methods
   (dispatchable methods work, calling the generic one
   through dyn is E205), top-level Self/&Self/&mut Self
   parameters and Self returns, associated-type binding
   and default, and untyped coercion through tuple /
   Option / Result / Array / List containers.
2. Self-host unused generic templates are checked
   (operator/method/field/index/unary/compound/unknown
   type/println on a parameter), bound bodies accepted.
3. Compound-assignment place base evaluated once
   (index side effects, nested index, call-result base).
4. Operator-method overload choice by argument type
   (compound, binary, index get/set), in Stage 0 and
   the self-host tools alike.

Differential: accept cases produce byte-identical
stdout under Stage 0 and the self-host compiler, with
parser/checker accepting; reject cases are refused by
Stage 0 and the self-host tools with the named
diagnostic fragment. Then the fixed point: gen-1
compiles selfhost/compiler.yev, gen-2 recompiles it to
byte-identical assembly and runs the example.
Sequential; scratch under target/check-tmp/closure32-a.
No new std units (118).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure32-a"
CHECKS = [0]
TOOLS = {}


def check(cond, msg, detail=""):
    CHECKS[0] += 1
    if not cond:
        print(f"FAIL {CHECKS[0]} - {msg} {detail}")
        sys.exit(1)
    print(f"ok {CHECKS[0]} - {msg}")


def run(cmd, timeout=600):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          env=env)


def build_tools():
    TMP.mkdir(parents=True, exist_ok=True)
    for name in ("parser", "checker", "compiler"):
        exe = TMP / name
        r = run([str(YEVC), "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)])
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
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "build", str(main),
             "-o", str(d / "bin0")])
    check(r.returncode == 0, f"{name} stage0 build",
          r.stderr[-1500:])
    r = run([str(d / "bin0")])
    check((r.returncode, r.stdout) == (0, want),
          f"{name} stage0 run",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")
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
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")


def reject(name, src, fragment, parser_too=True):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    main = d / "main.yev"
    main.write_text(src)
    r = run([str(YEVC), "check", str(main)])
    check(r.returncode != 0 and fragment in r.stderr,
          f"{name} stage0 reject {fragment!r}",
          r.stderr[-1000:])
    tools = ("parser", "checker", "compiler") \
        if parser_too else ("checker", "compiler")
    for tool in tools:
        if tool == "compiler":
            r = run([str(TOOLS[tool]), str(main),
                     str(d / "prog.s")])
        else:
            r = run([str(TOOLS[tool]), str(main)])
        check(r.returncode != 0
              and fragment in r.stderr,
              f"{name} selfhost {tool} reject "
              f"{fragment!r}", r.stderr[-1000:])


DYN_GENERIC = """
trait Getter<T> { fn get(self: &Self) -> T; }
struct N { x: Int }
impl Getter<Int> for N {
    fn get(self: &Self) -> Int { return self.x; }
}
struct S { x: String }
impl Getter<String> for S {
    fn get(self: &Self) -> String { return "" + self.x; }
}
fn main() -> Int {
    var a: dyn Getter<Int> = N { x: 7 };
    var b: dyn Getter<String> = S { x: "hi" };
    println(a.get()); println(b.get()); return 0;
}
"""

DYN_GENERIC_METHOD_OK = """
trait Pick {
    fn pick<U>(self: &Self, x: U) -> U;
    fn val(self: &Self) -> Int;
}
struct N { x: Int }
impl Pick for N {
    fn pick<U>(self: &Self, x: U) -> U { return x; }
    fn val(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Pick = N { x: 3 };
    println(a.val());
    let n = N { x: 1 };
    println(n.pick(9));
    return 0;
}
"""

DYN_SELF = """
trait Step {
    fn next(self: &Self) -> Self;
    fn val(self: &Self) -> Int;
    fn add(self: &Self, other: &Self) -> Self;
    fn take(self: &Self, other: Self) -> Int;
    fn bump(self: &mut Self, other: &mut Self) -> Int;
}
struct N { x: Int }
impl Step for N {
    fn next(self: &Self) -> N {
        return N { x: self.x + 1 };
    }
    fn val(self: &Self) -> Int { return self.x; }
    fn add(self: &Self, other: &Self) -> N {
        return N { x: self.x + other.x };
    }
    fn take(self: &Self, other: N) -> Int {
        return self.x + other.x;
    }
    fn bump(self: &mut Self, other: &mut N) -> Int {
        other.x = other.x + 10; return other.x;
    }
}
struct M { x: Int }
impl Step for M {
    fn next(self: &Self) -> M {
        return M { x: self.x + 2 };
    }
    fn val(self: &Self) -> Int { return self.x; }
    fn add(self: &Self, other: &Self) -> M {
        return M { x: self.x + other.x };
    }
    fn take(self: &Self, other: M) -> Int {
        return self.x + other.x;
    }
    fn bump(self: &mut Self, other: &mut M) -> Int {
        other.x = other.x + 100; return other.x;
    }
}
fn main() -> Int {
    var a: dyn Step = N { x: 5 };
    println(a.next().val());
    var c: dyn Step = N { x: 3 };
    println(a.add(&c).val());
    var e: dyn Step = M { x: 20 };
    println(e.next().val());
    println(a.bump(&mut c));
    println(c.val());
    println(a.take(c));
    return 0;
}
"""

DYN_ASSOC = """
trait Iter {
    type Item;
    fn first(self: &Self) -> Self::Item;
}
struct Nums { x: Int }
impl Iter for Nums {
    type Item = Int;
    fn first(self: &Self) -> Int { return self.x; }
}
trait IterD {
    type Item = Int;
    fn first(self: &Self) -> Self::Item;
}
struct NumsD { x: Int }
impl IterD for NumsD {
    fn first(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Iter<Item = Int> = Nums { x: 42 };
    println(a.first());
    var b: dyn IterD = NumsD { x: 43 };
    println(b.first());
    return 0;
}
"""

DYN_CONTAINERS = """
trait Sh { fn area(self: &Self) -> Int; }
struct Sq { x: Int }
impl Sh for Sq {
    fn area(self: &Self) -> Int { return self.x * self.x; }
}
fn main() -> Int {
    var t: (dyn Sh, Int) = (Sq { x: 3 }, 4);
    println(t.0.area()); println(t.1);
    var o: Option<dyn Sh> = Option::Some(Sq { x: 5 });
    match o {
        Some(s) => { println(s.area()); },
        None => { println(0); }
    };
    var r: Result<dyn Sh, Int> =
        Result::Ok(Sq { x: 6 });
    match r {
        Ok(s) => { println(s.area()); },
        Err(e) => { println(e); }
    };
    var xs: List<dyn Sh> = [Sq { x: 2 }, Sq { x: 7 }];
    println(xs[0].area() + xs[1].area());
    var arr: Array<dyn Sh, 2> =
        [Sq { x: 3 }, Sq { x: 4 }];
    println(arr[0].area() + arr[1].area());
    return 0;
}
"""

DYN_OPERATOR = """
trait Ops {
    fn add(self: &Self, other: &Self) -> Self;
    fn val(self: &Self) -> Int;
}
struct N { x: Int }
impl Ops for N {
    fn add(self: &Self, other: &Self) -> N {
        return N { x: self.x + other.x };
    }
    fn val(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Ops = N { x: 5 };
    var b: dyn Ops = N { x: 3 };
    var c = a + b;
    println(c.val());
    a += b;
    println(a.val());
    return 0;
}
"""

GEN_BOUND_OK = """
trait Add2 {
    fn add(self: &Self, other: &Self) -> Self;
}
struct N { x: Int }
impl Add2 for N {
    fn add(self: &Self, other: &Self) -> N {
        return N { x: self.x + other.x };
    }
}
fn f<T: Add2>(x: T, y: T) -> T { return x + y; }
fn g<T>(xs: List<T>) -> Int { return xs.len(); }
fn h<T>(x: T, y: T) -> Bool { return x == y; }
fn main() -> Int {
    println(f(N { x: 2 }, N { x: 3 }).x);
    println(g([1, 2, 3]));
    println(h(1, 1));
    return 0;
}
"""

COMPOUND_ONCE = """
struct V { x: Int }
fn pick(calls: &mut List<Int>) -> Int {
    calls[0] = calls[0] + 1;
    return 0;
}
fn mk(calls: &mut List<Int>) -> V {
    calls[0] = calls[0] + 1;
    return V { x: 10 };
}
fn main() -> Int {
    var calls: List<Int> = [0];
    var hs: List<V> = [V { x: 10 }, V { x: 20 }];
    hs[pick(&mut calls)].x += 5;
    println(hs[0].x); println(hs[1].x);
    println(calls[0]);
    var gs: List<List<Int>> = [[10], [20]];
    gs[pick(&mut calls)][0] += 5;
    println(gs[0][0]); println(gs[1][0]);
    println(calls[0]);
    mk(&mut calls).x += 5;
    println(calls[0]);
    return 0;
}
"""

OVERLOAD_INT_FIRST = """
struct B { x: Int }
impl B {
    fn add(self: &Self, other: Int) -> B {
        return B { x: self.x + other };
    }
    fn add(self: &Self, other: &String) -> B {
        return B { x: self.x + other.len() };
    }
}
fn main() -> Int {
    var b = B { x: 10 };
    b += "abcd"; println(b.x);
    b += 1; println(b.x);
    println((b + "xy").x);
    println((b + 2).x);
    return 0;
}
"""

OVERLOAD_STR_FIRST = """
struct B { x: Int }
impl B {
    fn add(self: &Self, other: &String) -> B {
        return B { x: self.x + other.len() };
    }
    fn add(self: &Self, other: Int) -> B {
        return B { x: self.x + other };
    }
}
fn main() -> Int {
    var b = B { x: 10 };
    b += 1; println(b.x);
    b += "abcd"; println(b.x);
    println((b + 2).x);
    println((b + "xy").x);
    return 0;
}
"""

OVERLOAD_INDEX = """
struct B { x: Int }
impl B {
    fn get(self: &Self, i: Int) -> Int {
        return self.x + i;
    }
    fn get(self: &Self, k: String) -> Int {
        return self.x + k.len();
    }
    fn set(self: &mut Self, k: String, v: Int) -> Unit {
        self.x = v + k.len();
    }
    fn set(self: &mut Self, i: Int, v: Int) -> Unit {
        self.x = v + i;
    }
}
fn main() -> Int {
    var b = B { x: 10 };
    println(b[5]); println(b["abc"]);
    b["ab"] = 100; println(b.x);
    b[1] = 50; println(b.x);
    b[2] += 3; println(b.x);
    return 0;
}
"""


def fixed_point():
    comp_src = ROOT / "selfhost" / "compiler.yev"
    asm_a = TMP / "gen1.s"
    r = run([str(TOOLS["compiler"]), str(comp_src),
             str(asm_a)], timeout=1800)
    check(r.returncode == 0,
          "fixed point gen-1 compiles compiler.yev",
          r.stderr[-2000:])
    gen2 = TMP / "compiler_gen2"
    link(asm_a, gen2)
    asm_b = TMP / "gen2.s"
    r = run([str(gen2), str(comp_src), str(asm_b)],
            timeout=1800)
    check(r.returncode == 0,
          "fixed point gen-2 compiles compiler.yev",
          r.stderr[-2000:])
    a = asm_a.read_bytes()
    b = asm_b.read_bytes()
    check(a == b and len(a) > 0,
          f"fixed point byte-identical ({len(a)} bytes)")
    print(f"FIXED_POINT_BYTES={len(a)}")
    # Gen-2 runs the outside-developer example.
    ex = ROOT / "examples" / "closure32_a.yev"
    asm = TMP / "example_gen2.s"
    r = run([str(gen2), str(ex), str(asm)])
    check(r.returncode == 0,
          "gen-2 compiles example", r.stderr[-1500:])
    link(asm, TMP / "example_gen2")
    r = run([str(TMP / "example_gen2")])
    check((r.returncode, r.stdout) == (0, EXAMPLE_OUT),
          "gen-2 example runs",
          f"{r.returncode} {r.stdout!r}")


EXAMPLE_OUT = (
    "7\nhi\n6\n8\n13\n13\n18\n42\n13\n25\n53\n"
    "15\n20\n1\n11\n15\n20\n18\n102\n51\n")


def main():
    check(len(list((ROOT / "std").glob("*.yev"))) == 118,
          "no new std units (118)")
    doc = (ROOT / "docs" / "closure32-a.md").read_text()
    for needle in ("118 std units",
                   "5 libraries complete in full here",
                   "31 complete except deferred "
                   "device proof",
                   "chapters 0/31",
                   "Stage 4", "Stage 5"):
        check(needle in doc, f"doc states {needle!r}")
    build_tools()
    differential("dyn_generic", DYN_GENERIC, "7\nhi\n")
    differential("dyn_generic_method_ok",
                 DYN_GENERIC_METHOD_OK, "3\n9\n")
    differential("dyn_self", DYN_SELF,
                 "6\n8\n22\n13\n13\n18\n")
    differential("dyn_assoc", DYN_ASSOC, "42\n43\n")
    differential("dyn_containers", DYN_CONTAINERS,
                 "9\n4\n25\n36\n53\n25\n")
    differential("dyn_operator", DYN_OPERATOR, "8\n8\n")
    differential("gen_bound_ok", GEN_BOUND_OK,
                 "5\n3\ntrue\n")
    differential("compound_once", COMPOUND_ONCE,
                 "15\n20\n1\n15\n20\n2\n3\n")
    differential("overload_int_first",
                 OVERLOAD_INT_FIRST, "14\n15\n17\n17\n")
    differential("overload_str_first",
                 OVERLOAD_STR_FIRST, "11\n15\n17\n17\n")
    differential("overload_index", OVERLOAD_INDEX,
                 "15\n13\n102\n51\n58\n")
    # Outside-developer example, both compilers.
    ex = ROOT / "examples" / "closure32_a.yev"
    differential("example", ex.read_text(), EXAMPLE_OUT)
    # Rejects: dyn tails.
    reject("rej_dyn_generic_method", """
trait Pick {
    fn pick<U>(self: &Self, x: U) -> U;
    fn val(self: &Self) -> Int;
}
struct N { x: Int }
impl Pick for N {
    fn pick<U>(self: &Self, x: U) -> U { return x; }
    fn val(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Pick = N { x: 3 };
    println(a.pick(9));
    return 0;
}
""", "E205")
    reject("rej_dyn_nested_self", """
trait Wrap {
    fn all(self: &Self) -> List<Self>;
    fn n(self: &Self) -> Int;
}
struct N { x: Int }
impl Wrap for N {
    fn all(self: &Self) -> List<N> {
        return [N { x: self.x }];
    }
    fn n(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Wrap = N { x: 1 };
    println(a.all().len());
    return 0;
}
""", "E205")
    # Stage 0 reports the unbound associated type as a
    # type mismatch here; the self-host tools name the
    # binding fix with E205 (checked separately below).
    d = TMP / "rej_dyn_assoc_unbound"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    main = d / "main.yev"
    main.write_text("""
trait Iter {
    type Item;
    fn first(self: &Self) -> Self::Item;
    fn n(self: &Self) -> Int;
}
struct Nums { x: Int }
impl Iter for Nums {
    type Item = Int;
    fn first(self: &Self) -> Int { return self.x; }
    fn n(self: &Self) -> Int { return 1; }
}
fn main() -> Int {
    var a: dyn Iter = Nums { x: 42 };
    var z: Int = a.first();
    println(z);
    return 0;
}
""")
    r = run([str(YEVC), "check", str(main)])
    check(r.returncode != 0,
          "rej_dyn_assoc_unbound stage0 reject",
          r.stderr[-1000:])
    for tool in ("parser", "checker", "compiler"):
        if tool == "compiler":
            r = run([str(TOOLS[tool]), str(main),
                     str(d / "prog.s")])
        else:
            r = run([str(TOOLS[tool]), str(main)])
        check(r.returncode != 0 and "E205" in r.stderr
              and "bind it as" in r.stderr,
              f"rej_dyn_assoc_unbound selfhost {tool} "
              "E205 naming binding", r.stderr[-1000:])
    reject("rej_dyn_wrong_args", """
trait Getter<T> { fn get(self: &Self) -> T; }
struct N { x: Int }
impl Getter<Int> for N {
    fn get(self: &Self) -> Int { return self.x; }
}
fn main() -> Int {
    var a: dyn Getter<String> = N { x: 7 };
    println(a.get());
    return 0;
}
""", "type mismatch", parser_too=False)
    # Rejects: unused generic templates.
    for name, body, frag in (
            ("rej_gen_op", "return x + y;",
             "operator `+` not defined for T"),
            ("rej_gen_method", "return x.foo();",
             "has no method `foo`"),
            ("rej_gen_field", "return x.v;",
             "T has no fields or properties"),
            ("rej_gen_index", "return x[0];",
             "cannot index T"),
            ("rej_gen_unary", "return -x;",
             "cannot negate T"),
            ("rej_gen_compound",
             "var z = x; z += y; return z.x;",
             "compound assignment `+` is not defined"),
            ("rej_gen_unknown",
             "var z: Nope = x; return 0;",
             "unknown type `Nope`"),
            ("rej_gen_println",
             "println(x); return 0;",
             "`println` cannot print T")):
        reject(name,
               "fn f<T>(x: T, y: T) -> Int { "
               + body + " }\n"
               "fn main() -> Int { println(1); "
               "return 0; }\n",
               frag)
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point skipped (SKIP_FIXED_POINT=1)")
    else:
        fixed_point()
    print(f"{CHECKS[0]} checks passed")
    print("CHECK CLOSURE32 A PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
