#!/usr/bin/env python3
"""Self-host wave 4: user-defined methods in compiler.yev.

Completion criteria (declared in docs/SELFHOST4_WAVE.md before
implementation): inherent `impl`, `impl Trait for Type`,
`trait`/`interface` signatures and `class` compile in the
self-hosted compiler for struct/enum/class/Int/Bool/String/
Unit owners; Self/&Self/&mut Self receivers, associated
functions, Self nested in signatures, contracts and eager
generator methods; Stage-0 parity (identical stdout/stderr/
exit code) on valid programs and joint rejection of invalid
ones (duplicate/missing/extra/mismatched trait methods,
duplicate impls, &mut on immutable receivers, builtin method
redefinition, ...); clear subset rejection of async methods,
Float/numeric owners and builtin numeric methods; the
byte-identical fixed point, with the second-generation
compiler compiling a methods program; examples/methods.yev
through Stage 0, parser, checker and the self compiler.

Run:  python3 tests/selfhost4/test_selfhost4.py
Env:  YEVC=/path/to/yevc  (default target/debug/yevc)
      SKIP_FIXED_POINT=1
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))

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


def run(cmd, timeout=120):
    r = subprocess.run([str(c) for c in cmd], capture_output=True,
                       text=True, timeout=timeout)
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

    def stage0_ok(self, path):
        rc, out, err = run([YEVC, "check", path])
        return rc == 0, out + err

    def compile_run_both(self, name, text, expected_out,
                         expected_rc=0, expected_err=None):
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0, err.strip()[:200])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=10)
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"{name}: self compiler builds", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe1])
        check(f"{name}: assembly links", rc == 0, err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, err1 = run([exe1], timeout=10)
        check(f"{name}: stdout is expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: stdout/stderr/rc match stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")
        check(f"{name}: exit code is {expected_rc}",
              rc1 == expected_rc)
        if expected_err is not None:
            check(f"{name}: stderr is expected",
                  err1 == expected_err, f"got {err1!r}")

    def compile_reject(self, name, text):
        path = self.src(text)
        s_ok, _ = self.stage0_ok(path)
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: stage0 rejects", not s_ok)
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def compile_subset_reject(self, name, text, needle):
        path = self.src(text)
        s_ok, s_msg = self.stage0_ok(path)
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: stage0 accepts (subset limit)", s_ok,
              s_msg.strip()[:200])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:200])


VALID = [
    ("inherent impl + assoc + mut", """
struct Point { x: Int, y: Int }
impl Point {
    fn norm(self: &Self) -> Int {
        return self.x * self.x + self.y * self.y;
    }
    fn origin() -> Self { return Point { x: 0, y: 0 }; }
    fn shift(self: &mut Self, dx: Int) -> Unit { self.x += dx; }
}
fn main() -> Int {
    var p: Point = Point::origin();
    p.shift(3);
    p.y = 4;
    println(p.norm());
    return 0;
}
""", "25\n"),
    ("trait impl", """
trait Describe { fn describe(self: &Self) -> String; }
struct User { name: String, age: Int }
impl Describe for User {
    fn describe(self: &Self) -> String { return self.name + "!"; }
}
fn main() -> Int {
    let u: User = User { name: "ibrahim", age: 30 };
    println(u.describe());
    return 0;
}
""", "ibrahim!\n"),
    ("interface impl for class", """
interface Greeter { fn greet(self: &Self) -> String; }
class Counter {
    value: Int,
    fn new() -> Self { return Counter { value: 0 }; }
    fn inc(self: &mut Self) -> Unit { self.value += 1; }
    fn get(self: &Self) -> Int { return self.value; }
}
impl Greeter for Counter {
    fn greet(self: &Self) -> String {
        return f"count={self.value}";
    }
}
fn main() -> Int {
    var c: Counter = Counter::new();
    c.inc();
    c.inc();
    println(c.get());
    println(c.greet());
    return 0;
}
""", "2\ncount=2\n"),
    ("class field after method", """
class C {
    fn get(self: &Self) -> Int { return self.x; }
    x: Int
}
fn main() -> Int {
    let c: C = C { x: 4 };
    println(c.get());
    return 0;
}
""", "4\n"),
    ("enum impl match self", """
enum Shape { Square(Int), Rect(Int, Int), Dot }
impl Shape {
    fn area(self: &Self) -> Int {
        return match self {
            Square(s) => s * s,
            Rect(w, h) => w * h,
            Dot => 0,
        };
    }
}
fn main() -> Int {
    println(Shape::Square(5).area());
    println(Shape::Rect(3, 4).area());
    println(Shape::Dot.area());
    return 0;
}
""", "25\n12\n0\n"),
    ("Int impl + assoc", """
impl Int {
    fn dbl(self: Self) -> Int { return self * 2; }
    fn answer() -> Int { return 42; }
}
fn main() -> Int {
    println((21).dbl());
    println(Int::answer());
    return 0;
}
""", "42\n42\n"),
    ("Bool impl", """
impl Bool {
    fn flip(self: Self) -> Bool { return !self; }
    fn yes_no(self: Self) -> String {
        if self { return "yes"; }
        return "no";
    }
}
fn main() -> Int {
    println(true.flip());
    println(false.yes_no());
    return 0;
}
""", "false\nno\n"),
    ("String impl uses builtins", """
impl String {
    fn shout(self: &Self) -> String {
        return self.upper() + "!";
    }
    fn twice_len(self: &Self) -> Int { return self.len() * 2; }
}
fn main() -> Int {
    println("hi".shout());
    println("abcd".twice_len());
    return 0;
}
""", "HI!\n8\n"),
    ("Unit impl", """
impl Unit {
    fn seven(self: Self) -> Int { return 7; }
}
fn nothing() -> Unit { return; }
fn main() -> Int {
    println(nothing().seven());
    return 0;
}
""", "7\n"),
    ("self by value", """
struct S { x: Int }
impl S {
    fn get(self: Self) -> Int { return self.x; }
}
fn main() -> Int {
    let s: S = S { x: 4 };
    println(s.get());
    println(s.x);
    return 0;
}
""", "4\n4\n"),
    ("trait associated fn", """
trait Make { fn make() -> Self; }
struct S { x: Int }
impl Make for S {
    fn make() -> Self { return S { x: 3 }; }
}
fn main() -> Int {
    println(S::make().x);
    return 0;
}
""", "3\n"),
    ("Self nested in signature", """
struct S { x: Int }
impl S {
    fn pair(self: &Self) -> List<Self> {
        return [S { x: self.x }, S { x: 0 }];
    }
    fn maybe(self: &Self) -> Option<Self> {
        if self.x > 0 { return Option::Some(S { x: self.x }); }
        return Option::None;
    }
}
fn main() -> Int {
    let s: S = S { x: 5 };
    println(s.pair()[1].x);
    match s.maybe() {
        Some(v) => println(v.x),
        None => println(0 - 1),
    };
    return 0;
}
""", "0\n5\n"),
    ("Self parameter", """
trait Eq { fn eq(self: &Self, other: &Self) -> Bool; }
struct S { x: Int }
impl Eq for S {
    fn eq(self: &Self, other: &Self) -> Bool {
        return self.x == other.x;
    }
}
fn main() -> Int {
    let a: S = S { x: 1 };
    println(a.eq(&S { x: 1 }));
    println(a.eq(&S { x: 2 }));
    return 0;
}
""", "true\nfalse\n"),
    ("contract method violation", """
struct S { x: Int }
impl S {
    fn get(self: &Self) -> Int
        requires self.x > 0
        ensures result == self.x {
        return self.x;
    }
}
fn main() -> Int {
    let s: S = S { x: 0 - 1 };
    println(s.get());
    return 0;
}
""", "", 101),
    ("contract assoc + old in method", """
struct S { x: Int }
impl S {
    fn make(n: Int) -> Self
        requires n > 0
        ensures result.x == n {
        return S { x: n };
    }
    fn bump(self: &mut Self) -> Unit
        ensures self.x == old(self.x) + 1 {
        self.x += 1;
    }
}
fn main() -> Int {
    var s: S = S::make(10);
    s.bump();
    println(s.x);
    return 0;
}
""", "11\n"),
    ("generator method", """
struct S { x: Int }
impl S {
    generator fn upto(self: &Self) -> Int {
        var i: Int = 0;
        while i < self.x { yield i; i += 1; }
    }
    generator fn doubled(self: &Self) -> Int {
        yield from self.upto();
        yield 99;
    }
}
fn main() -> Int {
    let s: S = S { x: 3 };
    for v in s.doubled() { println(v); }
    return 0;
}
""", "0\n1\n2\n99\n"),
    ("mutual recursion methods", """
struct S { x: Int }
impl S {
    fn even(self: &Self, n: Int) -> Bool {
        if n == 0 { return true; }
        return self.odd(n - 1);
    }
    fn odd(self: &Self, n: Int) -> Bool {
        if n == 0 { return false; }
        return self.even(n - 1);
    }
}
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.even(10));
    println(s.odd(7));
    return 0;
}
""", "true\ntrue\n"),
    ("chaining mut returns Self", """
class C {
    x: Int,
    fn inc(self: &mut Self) -> Self {
        self.x += 1;
        return C { x: self.x };
    }
}
fn main() -> Int {
    var c: C = C { x: 1 };
    println(c.inc().x);
    println(c.x);
    return 0;
}
""", "2\n2\n"),
    ("receiver plus eleven args", """
struct S { x: Int }
impl S {
    fn f(self: &Self, a: Int, b: Int, c: Int, d: Int, e: Int,
         g: Int, h: Int, i: Int, j: Int, k: Int, l: Int) -> Int {
        return self.x + a + b + c + d + e + g + h + i + j + k + l;
    }
}
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.f(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11));
    return 0;
}
""", "66\n"),
    ("assoc twelve args", """
struct S { x: Int }
impl S {
    fn sum(a: Int, b: Int, c: Int, d: Int, e: Int, g: Int,
           h: Int, i: Int, j: Int, k: Int, l: Int, m: Int) -> Self {
        return S { x: a + b + c + d + e + g + h + i + j + k + l + m };
    }
}
fn main() -> Int {
    println(S::sum(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12).x);
    return 0;
}
""", "78\n"),
    ("multiple inherent impl blocks", """
struct S { x: Int }
impl S { fn a(self: &Self) -> Int { return self.x + 1; } }
impl S { fn b(self: &Self) -> Int { return self.a() + 1; } }
fn main() -> Int {
    let s: S = S { x: 10 };
    println(s.b());
    return 0;
}
""", "12\n"),
    ("impl before struct, use before impl", """
fn main() -> Int {
    let s: S = S { x: 3 };
    println(s.get());
    return 0;
}
impl S { fn get(self: &Self) -> Int { return self.x; } }
struct S { x: Int }
""", "3\n"),
    ("trait declared after impl", """
struct S { x: Int }
impl T for S { fn a(self: &Self) -> Int { return self.x; } }
trait T { fn a(self: &Self) -> Int; }
fn main() -> Int {
    let s: S = S { x: 6 };
    println(s.a());
    return 0;
}
""", "6\n"),
    ("method and field same name", """
struct S { a: Int }
impl S { fn a(self: &Self) -> Int { return self.a + 1; } }
fn main() -> Int {
    let s: S = S { a: 1 };
    println(s.a);
    println(s.a());
    return 0;
}
""", "1\n2\n"),
    ("free fn and method same name", """
fn get() -> Int { return 1; }
struct S { x: Int }
impl S { fn get(self: &Self) -> Int { return 2; } }
fn main() -> Int {
    let s: S = S { x: 0 };
    println(get() + s.get());
    return 0;
}
""", "3\n"),
    ("method named main", """
struct S { x: Int }
impl S { fn main(self: &Self) -> Int { return 9; } }
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.main());
    return 0;
}
""", "9\n"),
    ("mut on temporary", """
struct S { x: Int }
impl S {
    fn inc(self: &mut Self) -> Int {
        self.x += 1;
        return self.x;
    }
}
fn make() -> S { return S { x: 1 }; }
fn main() -> Int {
    println(make().inc());
    return 0;
}
""", "2\n"),
    ("mut through field and index of var", """
struct Inner { x: Int }
impl Inner {
    fn inc(self: &mut Self) -> Unit { self.x += 1; }
}
struct Outer { inner: Inner }
fn main() -> Int {
    var o: Outer = Outer { inner: Inner { x: 1 } };
    o.inner.inc();
    println(o.inner.x);
    var xs: List<Inner> = [Inner { x: 5 }];
    xs[0].inc();
    println(xs[0].x);
    return 0;
}
""", "2\n6\n"),
    ("borrowed receivers", """
struct S { x: Int }
impl S {
    fn get(self: &Self) -> Int { return self.x; }
    fn inc(self: &mut Self) -> Unit { self.x += 1; }
}
fn read(s: &S) -> Int { return s.get(); }
fn write(s: &mut S) -> Unit { s.inc(); }
fn main() -> Int {
    var s: S = S { x: 8 };
    println(read(&s));
    write(&mut s);
    println((&s).get());
    println(s.x);
    return 0;
}
""", "8\n9\n9\n"),
    ("receiver before argument order", """
struct S { x: Int }
impl S {
    fn add(self: &Self, n: Int) -> Int { return self.x + n; }
}
fn mk() -> S { println("recv"); return S { x: 1 }; }
fn argf() -> Int { println("arg"); return 2; }
fn main() -> Int {
    println(mk().add(argf()));
    return 0;
}
""", "recv\narg\n3\n"),
    ("two traits one owner", """
trait A { fn a(self: &Self) -> Int; }
trait B { fn b(self: &Self) -> Int; }
struct S { x: Int }
impl A for S { fn a(self: &Self) -> Int { return self.x; } }
impl B for S { fn b(self: &Self) -> Int { return self.x * 2; } }
fn main() -> Int {
    let s: S = S { x: 4 };
    println(s.a() + s.b());
    return 0;
}
""", "12\n"),
    ("trait Self nested list", """
trait All { fn all(self: &Self) -> List<Self>; }
struct S { x: Int }
impl All for S {
    fn all(self: &Self) -> List<S> { return [S { x: 1 }, S { x: 2 }]; }
}
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.all()[1].x);
    return 0;
}
""", "2\n"),
    ("method mutates list field", """
struct Bag { xs: List<Int> }
impl Bag {
    fn add(self: &mut Self, v: Int) -> Unit { self.xs.push(v); }
    fn total(self: &Self) -> Int {
        var sum: Int = 0;
        for v in self.xs { sum += v; }
        return sum;
    }
}
fn main() -> Int {
    var bag: Bag = Bag { xs: [] };
    bag.add(3);
    bag.add(4);
    println(bag.total());
    return 0;
}
""", "7\n"),
    ("method with try operator", """
struct S { x: Int }
impl S {
    fn checked(self: &Self) -> Result<Int, String> {
        if self.x < 0 { return Result::Err("neg"); }
        return Result::Ok(self.x);
    }
    fn doubled(self: &Self) -> Result<Int, String> {
        let v: Int = self.checked()?;
        return Result::Ok(v * 2);
    }
}
fn main() -> Int {
    let s: S = S { x: 21 };
    match s.doubled() {
        Ok(v) => println(v),
        Err(e) => println(e),
    };
    return 0;
}
""", "42\n"),
    ("same method name two owners", """
struct A { x: Int }
struct B { x: Int }
impl A { fn v(self: &Self) -> Int { return self.x + 1; } }
impl B { fn v(self: &Self) -> Int { return self.x + 2; } }
fn main() -> Int {
    println(A { x: 10 }.v());
    println(B { x: 10 }.v());
    return 0;
}
""", "11\n12\n"),
    ("assoc calls assoc, method calls assoc", """
struct S { x: Int }
impl S {
    fn base() -> Self { return S { x: 10 }; }
    fn shifted() -> Self { return S { x: S::base().x + 1 }; }
    fn next(self: &Self) -> Self {
        return S { x: self.x + S::base().x };
    }
}
fn main() -> Int {
    println(S::shifted().next().x);
    return 0;
}
""", "21\n"),
    ("generator class method with contract", """
class Range {
    n: Int,
    generator fn upto(self: &Self) -> Int
        requires self.n >= 0
        ensures result.len() == self.n {
        var i: Int = 0;
        while i < self.n { yield i; i += 1; }
    }
}
fn main() -> Int {
    let r: Range = Range { n: 3 };
    println(r.upto().len());
    return 0;
}
""", "3\n"),
    ("canvas-like class", """
class Canvas {
    w: Int,
    pixels: List<Int>,
    fn new(w: Int) -> Self {
        var pixels: List<Int> = [];
        var i: Int = 0;
        while i < w * w { pixels.push(0); i += 1; }
        return Canvas { w: w, pixels: pixels };
    }
    fn set(self: &mut Self, x: Int, y: Int, v: Int) -> Unit {
        self.pixels[y * self.w + x] = v;
    }
    fn get(self: &Self, x: Int, y: Int) -> Int {
        return self.pixels[y * self.w + x];
    }
}
fn main() -> Int {
    var c: Canvas = Canvas::new(3);
    c.set(1, 2, 7);
    println(c.get(1, 2));
    println(c.get(0, 0));
    return 0;
}
""", "7\n0\n"),
    ("method result in match guard", """
enum E { A(Int), B }
impl E {
    fn v(self: &Self) -> Int {
        return match self { A(n) => n, B => 0, };
    }
}
fn main() -> Int {
    let e: E = E::A(7);
    let label: String = match e {
        A(n) if e.v() > 5 => "big",
        _ => "small",
    };
    println(label);
    return 0;
}
""", "big\n"),
    ("exit code from method", """
struct S { x: Int }
impl S { fn code(self: &Self) -> Int { return self.x; } }
fn main() -> Int {
    return S { x: 7 }.code();
}
""", "", 7),
]

INVALID = [
    ("duplicate inherent method", """
struct S { x: Int }
impl S { fn a(self: &Self) -> Int { return 1; } }
impl S { fn a(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
"""),
    ("duplicate inherent vs trait", """
trait T { fn a(self: &Self) -> Int; }
struct S { x: Int }
impl S { fn a(self: &Self) -> Int { return 1; } }
impl T for S { fn a(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
"""),
    ("duplicate class method", """
class C {
    x: Int,
    fn a(self: &Self) -> Int { return 1; }
    fn a(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
"""),
    ("duplicate trait", """
trait T { fn a(self: &Self) -> Int; }
trait T { fn b(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""),
    ("trait name clashes struct", """
struct T { x: Int }
trait T { fn a(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""),
    ("duplicate trait method", """
trait T {
    fn a(self: &Self) -> Int;
    fn a(self: &Self) -> Int;
}
fn main() -> Int { return 0; }
"""),
    ("unknown trait", """
struct S { x: Int }
impl Nope for S { fn a(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("unknown owner", """
impl Nope { fn a(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("impl for trait name", """
trait T { fn a(self: &Self) -> Int; }
impl T { fn a(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("missing trait method", """
trait T {
    fn a(self: &Self) -> Int;
    fn b(self: &Self) -> Int;
}
struct S { x: Int }
impl T for S { fn a(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("extra trait method", """
trait T { fn a(self: &Self) -> Int; }
struct S { x: Int }
impl T for S {
    fn a(self: &Self) -> Int { return 1; }
    fn b(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
"""),
    ("trait sig return mismatch", """
trait T { fn a(self: &Self) -> Int; }
struct S { x: Int }
impl T for S { fn a(self: &Self) -> String { return "x"; } }
fn main() -> Int { return 0; }
"""),
    ("trait sig param mismatch", """
trait T { fn a(self: &Self, n: Int) -> Int; }
struct S { x: Int }
impl T for S { fn a(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("trait sig borrow mismatch", """
trait T { fn a(self: &Self, x: &Int) -> Int; }
struct S { x: Int }
impl T for S {
    fn a(self: &Self, x: Int) -> Int { return x; }
}
fn main() -> Int { return 0; }
"""),
    ("trait sig self mut mismatch", """
trait T { fn a(self: &Self) -> Int; }
struct S { x: Int }
impl T for S { fn a(self: &mut Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
"""),
    ("duplicate trait impl", """
trait T { fn a(self: &Self) -> Int; }
struct S { x: Int }
impl T for S { fn a(self: &Self) -> Int { return 1; } }
impl T for S { fn a(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
"""),
    ("unknown method", """
struct S { x: Int }
fn main() -> Int {
    let s: S = S { x: 1 };
    println(s.nope());
    return 0;
}
"""),
    ("mut method on immutable", """
struct S { x: Int }
impl S { fn inc(self: &mut Self) -> Unit { self.x += 1; } }
fn main() -> Int {
    let s: S = S { x: 1 };
    s.inc();
    return 0;
}
"""),
    ("mut method through field of immutable", """
struct Inner { x: Int }
impl Inner { fn inc(self: &mut Self) -> Unit { self.x += 1; } }
struct Outer { inner: Inner }
fn main() -> Int {
    let o: Outer = Outer { inner: Inner { x: 1 } };
    o.inner.inc();
    return 0;
}
"""),
    ("mut method through index of immutable", """
struct S { x: Int }
impl S { fn inc(self: &mut Self) -> Unit { self.x += 1; } }
fn main() -> Int {
    let xs: List<S> = [S { x: 1 }];
    xs[0].inc();
    return 0;
}
"""),
    ("mut method on shared borrow", """
struct S { x: Int }
impl S { fn inc(self: &mut Self) -> Unit { self.x += 1; } }
fn f(s: &S) -> Unit { s.inc(); }
fn main() -> Int {
    var s: S = S { x: 1 };
    f(&s);
    return 0;
}
"""),
    ("method called through type", """
struct S { x: Int }
impl S { fn get(self: &Self) -> Int { return self.x; } }
fn main() -> Int {
    println(S::get());
    return 0;
}
"""),
    ("assoc called on value", """
struct S { x: Int }
impl S { fn make() -> Self { return S { x: 1 }; } }
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.make().x);
    return 0;
}
"""),
    ("redefine String builtin", """
impl String { fn len(self: &Self) -> Int { return 99; } }
fn main() -> Int { return 0; }
"""),
    ("redefine Int builtin", """
impl Int { fn abs(self: Self) -> Int { return 99; } }
fn main() -> Int { return 0; }
"""),
    ("Self outside impl", """
fn f(x: Self) -> Int { return 0; }
fn main() -> Int { return 0; }
"""),
    ("self not first", """
struct S { x: Int }
impl S {
    fn f(n: Int, self: &Self) -> Int { return n; }
}
fn main() -> Int { return 0; }
"""),
    ("method arg count", """
struct S { x: Int }
impl S { fn a(self: &Self, n: Int) -> Int { return n; } }
fn main() -> Int {
    let s: S = S { x: 1 };
    println(s.a());
    return 0;
}
"""),
    ("method arg type", """
struct S { x: Int }
impl S { fn a(self: &Self, n: Int) -> Int { return n; } }
fn main() -> Int {
    let s: S = S { x: 1 };
    println(s.a("x"));
    return 0;
}
"""),
    ("contract in trait signature", """
trait T { fn a(self: &Self) -> Int requires true; }
fn main() -> Int { return 0; }
"""),
    ("generic method", """
struct S { x: Int }
impl S { fn id<T>(self: &Self, v: T) -> T { return v; } }
fn main() -> Int { return 0; }
"""),
    ("class duplicate field", """
class C { x: Int, x: Int }
fn main() -> Int { return 0; }
"""),
    ("unknown associated fn", """
struct S { x: Int }
fn main() -> Int {
    println(S::nope());
    return 0;
}
"""),
    ("field assign through shared self", """
struct S { x: Int }
impl S { fn inc(self: &Self) -> Unit { self.x += 1; } }
fn main() -> Int {
    var s: S = S { x: 1 };
    s.inc();
    return 0;
}
"""),
    ("trait qualified call", """
trait T { fn make() -> Self; }
struct S { x: Int }
impl T for S { fn make() -> Self { return S { x: 3 }; } }
fn main() -> Int {
    println(T::make().x);
    return 0;
}
"""),
]

SUBSET = [
    ("async method", """
struct S { x: Int }
impl S { async fn get(self: Self) -> Int { return self.x; } }
fn main() -> Int {
    let s: S = S { x: 1 };
    println(s.get().join());
    return 0;
}
""", "compiler subset: `async fn`"),
    ("impl Float", """
impl Float {
    fn is_pos(self: Self) -> Bool { return self > 0.0; }
}
fn main() -> Int {
    println((1.5).is_pos());
    return 0;
}
""", "compiler subset: `impl Float`"),
    ("impl Int8", """
impl Int8 {
    fn dbl(self: Self) -> Int8 { return self; }
}
fn main() -> Int { return 0; }
""", "compiler subset: `impl Int8`"),
    ("builtin numeric method call", """
fn main() -> Int {
    println((0 - 5).abs());
    return 0;
}
""", "compiler subset: builtin numeric method `abs`"),
    ("generic struct impl", """
struct B<T> { v: T }
impl B { fn get(self: &Self) -> Int { return 1; } }
fn main() -> Int {
    let b: B<Int> = B { v: 3 };
    println(b.get());
    return 0;
}
""", "compiler subset: generic structs"),
]


def example_tests(h):
    example = ROOT / "examples/methods.yev"
    exe0 = h.tmp / "example_stage0"
    rc, _, err = run([YEVC, "build", example, "-o", exe0])
    check("example: stage0 builds", rc == 0, err.strip()[:200])
    rc0, out0, err0 = run([exe0], timeout=10)
    asm = h.tmp / "example.s"
    rc, _, err = run([h.tools["compiler"], example, asm])
    check("example: self compiler builds", rc == 0,
          err.strip()[:200])
    exe1 = h.tmp / "example_self"
    rc, _, err = run(["cc", "-nostdlib", "-static", asm, "-o", exe1])
    check("example: assembly links", rc == 0, err.strip()[:200])
    rc1, out1, err1 = run([exe1], timeout=10)
    check("example: identical output",
          (out1, err1, rc1) == (out0, err0, rc0),
          f"self {(out1, err1, rc1)!r} stage0 {(out0, err0, rc0)!r}")
    rc, out, err = run([h.tools["parser"], example, "--compact"])
    check("example: self parser parses", rc == 0,
          err.strip()[:200])
    check("example: parser AST has impl/class",
          "(impl" in out and "(class" in out)
    rc, out, err = run([h.tools["checker"], example])
    check("example: self checker accepts", rc == 0,
          (out + err).strip()[:200])
    # The new compiler source itself passes the self checker.
    rc, out, err = run([h.tools["checker"],
                        ROOT / "selfhost/compiler.yev"], timeout=300)
    check("self checker accepts compiler.yev", rc == 0,
          (out + err).strip()[:200])


def fixed_point_tests(h):
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point: skipped (SKIP_FIXED_POINT=1)")
        return
    source = ROOT / "selfhost/compiler.yev"
    asm1 = h.tmp / "gen1.s"
    rc, _, err = run([h.tools["compiler"], source, asm1],
                     timeout=300)
    check("fixed point: self compiler compiles its source",
          rc == 0, err.strip()[:200])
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
    rc, _, err = run([gen2, source, asm2], timeout=300)
    check("fixed point: gen-2 compiler compiles source",
          rc == 0, err.strip()[:200])
    if rc != 0:
        return
    bytes1 = asm1.read_bytes()
    bytes2 = asm2.read_bytes()
    check(f"fixed point: assembly byte-identical "
          f"({len(bytes1)} bytes)", bytes1 == bytes2)
    probe = h.src("""
trait Describe { fn describe(self: &Self) -> String; }
class Counter {
    value: Int,
    fn new() -> Self { return Counter { value: 0 }; }
    fn inc(self: &mut Self) -> Unit { self.value += 1; }
}
impl Describe for Counter {
    fn describe(self: &Self) -> String {
        return f"count={self.value}";
    }
}
fn main() -> Int {
    var c: Counter = Counter::new();
    c.inc();
    c.inc();
    println(c.describe());
    return 0;
}
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([gen2, probe, asm])
    check("fixed point: gen-2 compiles methods program",
          rc == 0, err.strip()[:200])
    if rc == 0:
        exe = h.tmp / "gen2_probe"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        check("fixed point: gen-2 probe links", rc == 0,
              err.strip()[:200])
        if rc == 0:
            rc, out, err = run([exe], timeout=10)
            check("fixed point: gen-2 probe runs",
                  (rc, out) == (0, "count=2\n"),
                  f"rc={rc} out={out!r} err={err!r}")


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build Stage 0 first")
        sys.exit(1)
    with tempfile.TemporaryDirectory() as tmp:
        h = Harness(tmp)
        for case in VALID:
            h.compile_run_both(*case)
        for name, text in INVALID:
            h.compile_reject(name, text)
        for name, text, needle in SUBSET:
            h.compile_subset_reject(name, text, needle)
        example_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed "
          f"({len(VALID)} valid, {len(INVALID)} invalid, "
          f"{len(SUBSET)} subset programs)")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("SELFHOST4 TESTS PASSED")


if __name__ == "__main__":
    main()
