#!/usr/bin/env python3
"""Closure batch 32 track B: stage 4 inheritance self-host
parity (docs/closure32-b.md).

The YEV-written parser/checker/compiler reach parity with
Stage 0 inheritance semantics for the surfaces the
closure30 audit left as the stage-4 closable-here
remainder: `init(...)` initializers, pattern-matching
downcast (`Dog(d)`, bare `Dog`, `Dog { breed, .. }`,
sealed exhaustiveness), by-value and async virtual
methods, virtual associated methods, and the stable ABI
v1 `class_id`. Valid programs run byte-identically
through Stage 0 and the self compiler and are accepted
by the self parser/checker; invalid programs are
rejected by Stage 0, the self checker (frozen code) and
the self compiler. Regression surfaces that were already
at parity (virtual properties, generic extending,
@derive on extended classes, RTTI, super chaining) are
re-checked. Byte-identical compiler fixed point; gen-2
compiles an inheritance program using every new surface.

Run:  python3 scripts/check_closure32_b.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import os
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
FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=180):
    r = subprocess.run([str(c) for c in cmd],
                       capture_output=True, text=True,
                       timeout=timeout)
    return r.returncode, r.stdout, r.stderr


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build",
                              ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, _, err = run([self.tools["parser"], path,
                          "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15)
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"{name}: self compiler builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe1])
        check(f"{name}: assembly links", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected",
              out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")

    def invalid(self, name, text, code, parser_rejects=False):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects {code}",
              rc != 0 and code in err,
              (out + err).strip()[:300])
        asm = self.tmp / f"case{self.n}.s"
        rc, out, err = run([self.tools["compiler"], path, asm])
        check(f"{name}: self compiler rejects", rc != 0,
              (out + err).strip()[:300])
        if parser_rejects:
            rc, out, err = run([self.tools["parser"], path,
                                "--compact"])
            check(f"{name}: self parser rejects {code}",
                  rc != 0 and code in err,
                  (out + err).strip()[:300])


VALID = [
    ("init", """
class A { pub x: Int = 0,
    pub init(x: Int) { return A { x: x }; } }
fn main() -> Int { println(A::new(5).x); return 0; }
""", "5\n"),
    ("init-impl-struct", """
struct P { x: Int }
impl P { init(x: Int) { return P { x: x }; } }
fn main() -> Int { println(P::new(4).x); return 0; }
""", "4\n"),
    ("init-generic-class", """
class Box<T> { pub v: T,
    pub init(v: T) { return Box { v: v }; } }
fn main() -> Int {
    let b: Box<Int> = Box::new(7);
    println(b.v); return 0; }
""", "7\n"),
    ("init-super-chain", """
class A { pub x: Int = 0,
    pub init(x: Int) { return A { x: x }; } }
class B extends A { pub y: Int = 0,
    pub init(x: Int, y: Int) {
        super(x);
        return B { y: y }; } }
fn main() -> Int {
    let b = B::new(3, 4);
    println(b.x + b.y); return 0; }
""", "7\n"),
    ("init-contract-default-named", """
class A { pub x: Int = 0,
    pub init(x: Int = 5) requires x > 0
    { return A { x: x }; } }
fn main() -> Int {
    println(to_string(A::new().x)
        + to_string(A::new(x: 2).x)); return 0; }
""", "52\n"),
    ("init-written-return-types", """
class A { pub x: Int = 0,
    pub init(x: Int) -> A { return A { x: x }; } }
class B { pub y: Int = 0,
    pub init(y: Int) -> Self { return B { y: y }; } }
fn main() -> Int {
    println(A::new(1).x + B::new(0).y); return 0; }
""", "1\n"),
    ("init-field-named-init", """
class A { pub init: Int = 3, }
fn main() -> Int { println(A {}.init); return 0; }
""", "3\n"),
    ("init-final", """
class A { pub x: Int = 0,
    pub final init(x: Int) { return A { x: x }; } }
fn main() -> Int { println(A::new(1).x); return 0; }
""", "1\n"),
    ("class-id-stable-values", """
class A { pub x: Int = 1, }
class B extends A { pub y: Int = 2, }
class Dog { pub name: String = "rex", }
fn main() -> Int {
    let a: A = B {};
    println(class_id(&a));
    println(class_id(&A {}));
    println(class_id(&Dog {}));
    println(class_id(&a) == class_id(&B {}));
    println(class_id(&a) > 0);
    return 0; }
""", "7414565145794707810\n7414564046283079599\n"
     "167357386747228926\ntrue\ntrue\n"),
    ("class-id-generic-instances", """
class Box<T> { pub v: T, }
class Sub extends Box<Int> { pub w: Int = 0, }
class Pair<A, B> { pub a: A, pub b: B, }
fn main() -> Int {
    let s: Box<Int> = Sub { v: 1, w: 2 };
    println(class_id(&s));
    let b: Box<Int> = Box { v: 1 };
    println(class_id(&b));
    let p: Pair<Int, String> = Pair { a: 1, b: "x" };
    println(class_id(&p));
    let n: Box<Box<Int>> = Box { v: Box { v: 1 } };
    println(class_id(&n));
    let l: Box<List<Int>> = Box { v: [1] };
    println(class_id(&l));
    return 0; }
""", "3647120372869300182\n7460664376053420436\n"
     "8271122149456215630\n2715222994690861546\n"
     "4326471188374198854\n"),
    ("pattern-downcast", """
class A { pub x: Int = 1, }
class B extends A { pub y: Int = 2, }
class C extends A { pub z: Int = 3, }
fn describe(a: A) -> String {
    return match a {
        B { y, .. } => "B" + to_string(y),
        C(c) => "C",
        _ => "?" };
}
fn main() -> Int {
    println(describe(B {}));
    println(describe(C {}));
    let a: A = B {};
    if let B(b) = a { println("ifB" + to_string(b.y)); }
    let a2: A = C {};
    let B(bb) = a2 else { println("letelse"); return 0; };
    println("no"); return 1; }
""", "B2\nC\nifB2\nletelse\n"),
    ("pattern-sealed-exhaustive", """
sealed class S { }
class B extends S { pub y: Int = 2, }
class C extends S { pub z: Int = 3, }
fn f(s: S) -> Int {
    return match s { B(b) => b.y, C(c) => c.z };
}
fn main() -> Int {
    println(to_string(f(B {})) + to_string(f(C {})));
    return 0; }
""", "23\n"),
    ("pattern-sealed-intermediate-covers", """
sealed class S { }
class M extends S { pub y: Int = 2, }
class B extends M { pub z: Int = 3, }
class C extends S { pub w: Int = 4, }
fn f(s: S) -> Int {
    return match s { M(m) => m.y, C(c) => c.w };
}
fn main() -> Int {
    println(to_string(f(B {})) + to_string(f(C {})));
    return 0; }
""", "24\n"),
    ("pattern-or-different-offsets", """
class A { pub x: Int = 1, }
class B extends A { pub p: Int = 10, pub y: Int = 2, }
class C extends A { pub y: Int = 3, }
fn f(a: A) -> Int {
    return match a {
        B { y, .. } | C { y, .. } => y, _ => 0 };
}
fn main() -> Int {
    println(f(B {})); println(f(C {})); return 0; }
""", "2\n3\n"),
    ("pattern-sibling-field-safety", """
class A { pub name: String = "a", }
class Dog extends A { pub breed: String = "lab", }
class Cat extends A { pub lives: Int = 9, }
fn f(a: A) -> String {
    return match a {
        Dog { breed: "lab", .. } => "lab",
        Dog { breed, .. } => breed,
        _ => "other" };
}
fn main() -> Int {
    println(f(Cat {}));
    println(f(Dog {}));
    var d = Dog {};
    d.breed = "pug";
    println(f(d));
    return 0; }
""", "other\nlab\npug\n"),
    ("pattern-borrowed-nested-at", """
class A { pub x: Int = 1, }
class B extends A { pub y: Int = 2, }
fn f(a: &A) -> Int {
    return match a { B(b) => b.y, _ => 0 };
}
fn g(t: (A, Int)) -> Int {
    return match t { (B(b), n) => b.y + n, _ => 0 };
}
fn h(a: A) -> Int {
    return match a { v @ B(b) => v.x + b.y, _ => 0 };
}
fn main() -> Int {
    let a: A = B {};
    println(f(&a));
    println(a.x);
    println(g((a, 5)));
    println(h(B {}));
    println(h(A {}));
    return 0; }
""", "2\n1\n7\n3\n0\n"),
    ("pattern-exact-and-ancestor", """
class A { pub x: Int = 1, }
class B extends A { pub y: Int = 2, }
fn main() -> Int {
    let b = B {};
    println(match b { B(bb) => bb.y });
    println(match b { A(a) => a.x, _ => 0 });
    let a: A = B {};
    if let B { y, .. } = a { println(y); }
    return 0; }
""", "2\n1\n2\n"),
    ("byvalue-virtual", """
abstract class A { pub x: Int = 1,
    pub abstract fn v(self: Self) -> Int; }
class B extends A { pub y: Int = 2,
    pub override fn v(self: Self) -> Int {
        return self.x + self.y; } }
class C extends B { pub z: Int = 3,
    pub override fn v(self: Self) -> Int {
        return self.x + self.y + self.z; } }
fn main() -> Int {
    let a: A = C {};
    println(a.v());
    let a2: A = B {};
    println(a2.v());
    return 0; }
""", "6\n3\n"),
    ("async-virtual", """
abstract class A { pub x: Int = 1,
    pub abstract async fn v(self: Self) -> Int; }
class B extends A { pub y: Int = 10,
    pub override async fn v(self: Self) -> Int {
        var me = self;
        me.x = me.x + me.y;
        return me.x; } }
async fn main() -> Int {
    var a: A = B {};
    println(await a.v());
    println(a.x);
    return 0; }
""", "11\n1\n"),
    ("async-method-receiver-copy", """
class Inner { pub v: Int = 1, }
class A { pub inner: Inner = Inner {},
    pub async fn go(self: Self) -> Int {
        var m = self;
        m.inner.v = 77;
        return m.inner.v; } }
async fn main() -> Int {
    var a = A {};
    println(await a.go());
    println(a.inner.v);
    return 0; }
""", "77\n1\n"),
    ("virtual-associated", """
abstract class Shape { pub area: Int = 0,
    pub abstract fn make() -> Shape; }
class Circle extends Shape {
    pub override fn make() -> Circle {
        return Circle { area: 3 }; } }
fn main() -> Int {
    println(Circle::make().area);
    return 0; }
""", "3\n"),
    ("virtual-associated-async-redefer", """
abstract class S {
    pub abstract async fn make() -> Int; }
abstract class M extends S {
    pub override abstract async fn make() -> Int; }
class C extends M {
    pub override async fn make() -> Int { return 3; } }
async fn main() -> Int {
    println(await C::make());
    return 0; }
""", "3\n"),
    ("abstract-byvalue-redefer", """
abstract class S {
    pub abstract fn v(self: Self) -> Int; }
abstract class M extends S {
    pub override abstract fn v(self: Self) -> Int; }
class C extends M {
    pub override fn v(self: Self) -> Int { return 3; } }
fn main() -> Int {
    let s: S = C {};
    println(s.v());
    return 0; }
""", "3\n"),
    ("regression-properties-generic-derive", """
abstract class A { pub x: Int = 1,
    pub abstract get label -> String; }
class B extends A { pub y: Int = 2,
    pub override get label -> String { return "B"; } }
class Box<T> { pub v: T, }
class IntBox extends Box<Int> { pub w: Int = 5, }
@derive(Debug, Clone, Eq)
class P { pub x: Int = 1, }
@derive(Debug, Clone, Eq)
class Q extends P { pub y: Int = 2, }
fn main() -> Int {
    let a: A = B {};
    println(a.label);
    let ib = IntBox { v: 4, w: 5 };
    println(ib.v + ib.w);
    let q = Q {};
    println(q.debug());
    println(q.clone().eq(&q));
    return 0; }
""", "B\n9\nQ { x: 1, y: 2 }\ntrue\n"),
    ("regression-rtti-super", """
class Animal { pub name: String = "a",
    pub fn speak(self: &Self) -> String { return "generic"; } }
class Dog extends Animal { pub breed: String = "lab",
    pub override fn speak(self: &Self) -> String {
        return super.speak() + "+woof"; } }
fn main() -> Int {
    let a: Animal = Dog {};
    println(class_name(&a));
    println(class_parent_name(&a));
    println(class_ancestors(&a));
    println(class_depth(&a));
    println(a.speak());
    return 0; }
""", "Dog\nAnimal\nDog,Animal\n1\ngeneric+woof\n"),
]

INVALID = [
    ("init-bad-return-type", """
class A { pub x: Int = 0,
    pub init(x: Int) -> Int { return A { x: x }; } }
fn main() -> Int { return 0; }
""", "E002", True),
    ("init-async", """
class A { pub x: Int = 0,
    pub async init(x: Int) { return A { x: x }; } }
fn main() -> Int { return 0; }
""", "E002", True),
    ("init-abstract", """
abstract class A { pub abstract init(); }
fn main() -> Int { return 0; }
""", "E002", True),
    ("init-self-param", """
class A { pub x: Int = 0,
    pub init(self: Self) { return A {}; } }
fn main() -> Int { return 0; }
""", "E002", True),
    ("init-override", """
class A { pub init() { return A {}; } }
class B extends A {
    pub override init() { return B {}; } }
fn main() -> Int { return 0; }
""", "E102", False),
    ("pattern-unrelated", """
class A { pub x: Int = 1, }
class B { pub y: Int = 2, }
fn f(a: A) -> Int {
    return match a { B(b) => b.y, _ => 0 };
}
fn main() -> Int { println(f(A {})); return 0; }
""", "E102", False),
    ("pattern-private-field", """
class A { pub x: Int = 1, }
class B extends A { y: Int = 2, }
fn f(a: A) -> Int {
    return match a { B { y, .. } => y, _ => 0 };
}
fn main() -> Int { println(f(B {})); return 0; }
""", "E104", False),
    ("pattern-sealed-nonexhaustive", """
sealed class S { }
class B extends S { pub y: Int = 2, }
class C extends S { pub z: Int = 3, }
fn f(s: S) -> Int { return match s { B(b) => b.y }; }
fn main() -> Int { println(f(B {})); return 0; }
""", "E103", False),
    ("pattern-binding-count", """
class A { pub x: Int = 1, }
class B extends A { pub y: Int = 2, }
fn f(a: A) -> Int {
    return match a { B(b, c) => b.y, _ => 0 };
}
fn main() -> Int { println(f(B {})); return 0; }
""", "E102", False),
    ("assoc-no-override-mark", """
abstract class S { pub abstract fn make() -> Int; }
class C extends S { pub fn make() -> Int { return 3; } }
fn main() -> Int { println(C::make()); return 0; }
""", "E102", False),
    ("assoc-bad-covariant-return", """
abstract class S { pub abstract fn make() -> S; }
class C extends S {
    pub override fn make() -> Int { return 3; } }
fn main() -> Int { return 0; }
""", "E102", False),
    ("assoc-call-through-abstract", """
abstract class Shape { pub abstract fn make() -> Shape; }
class Circle extends Shape {
    pub override fn make() -> Circle {
        return Circle {}; } }
fn main() -> Int {
    println(class_name(&Shape::make()));
    return 0; }
""", "E102", False),
    ("assoc-super-abstract", """
abstract class S { pub abstract fn make() -> Int; }
class C extends S {
    pub override fn make() -> Int {
        return super::make(); } }
fn main() -> Int { println(C::make()); return 0; }
""", "E102", False),
    ("super-byvalue", """
class A { pub fn v(self: Self) -> Int { return 1; } }
class B extends A {
    pub override fn v(self: Self) -> Int {
        return super.v(); } }
fn main() -> Int { println(B {}.v()); return 0; }
""", "E104", False),
    ("async-effect-mismatch", """
abstract class A {
    pub abstract async fn v(self: Self) -> Int; }
class B extends A {
    pub override fn v(self: Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
""", "E102", False),
    ("receiver-kind-mismatch", """
abstract class A {
    pub abstract fn v(self: Self) -> Int; }
class B extends A {
    pub override fn v(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
""", "E102", False),
]


def fixed_point_tests(h):
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("skip fixed point (SKIP_FIXED_POINT=1)")
        return
    source = ROOT / "selfhost/compiler.yev"
    asm1 = h.tmp / "gen1.s"
    rc, _, err = run([h.tools["compiler"], source, asm1],
                      timeout=1800)
    check("fixed point: gen-1 compiles compiler source",
          rc == 0, err.strip()[:300])
    if rc != 0:
        return
    gen2 = h.tmp / "gen2_compiler"
    rc, _, err = run(["cc", "-nostdlib", "-static", asm1,
                      "-o", gen2])
    check("fixed point: gen-1 assembly links", rc == 0,
          err.strip()[:200])
    if rc != 0:
        return
    asm2 = h.tmp / "gen2.s"
    rc, _, err = run([gen2, source, asm2], timeout=1800)
    check("fixed point: gen-2 compiles compiler source",
          rc == 0, err.strip()[:300])
    if rc != 0:
        return
    bytes1 = asm1.read_bytes()
    bytes2 = asm2.read_bytes()
    check(f"fixed point: byte-identical ({len(bytes1)} bytes)",
          bytes1 == bytes2)
    probe = h.src("""
abstract class Shape { pub area: Int = 0,
    pub abstract fn make() -> Shape;
    pub abstract async fn score(self: Self) -> Int;
    pub abstract fn tag(self: Self) -> Int; }
class Circle extends Shape { pub r: Int = 0,
    pub init(r: Int) { return Circle { area: r * r, r: r }; }
    pub override fn make() -> Circle {
        return Circle::new(3); }
    pub override async fn score(self: Self) -> Int {
        return self.area + self.r; }
    pub override fn tag(self: Self) -> Int {
        return self.r; } }
async fn main() -> Int {
    let s: Shape = Circle::make();
    println(s.area);
    println(match s {
        Circle { r, .. } => r, _ => 0 });
    println(await s.score());
    let s2: Shape = Circle::new(2);
    println(s2.tag());
    println(class_id(&s) == class_id(&Circle::new(1)));
    println(class_id(&s) > 0);
    return 0; }
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([gen2, probe, asm])
    check("fixed point: gen-2 compiles inheritance program",
          rc == 0, err.strip()[:300])
    if rc == 0:
        exe = h.tmp / "gen2_probe"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        check("fixed point: gen-2 probe links", rc == 0,
              err.strip()[:200])
        if rc == 0:
            rc, out, err = run([exe], timeout=15)
            check("fixed point: gen-2 probe runs",
                  (rc, out) == (0, "9\n3\n12\n2\ntrue\ntrue\n"),
                  f"rc={rc} out={out!r} err={err!r}")


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build Stage 0 first")
        sys.exit(1)
    with tempfile.TemporaryDirectory() as tmp:
        h = Harness(tmp)
        for case in VALID:
            h.valid(*case)
        for case in INVALID:
            h.invalid(*case)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed "
          f"({len(VALID)} valid, {len(INVALID)} invalid "
          f"programs)")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CLOSURE32-B TESTS PASSED")


if __name__ == "__main__":
    main()
