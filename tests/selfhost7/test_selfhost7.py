#!/usr/bin/env python3
"""Self-host wave 7 track 5: generic structs/enums in the
YEV-written compiler (docs/SELFHOST7_SELFHOST.md).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(with frozen code where stated) and self compiler. Subset:
async/actors/lazy generators/CancelToken/Float/const values/
composite contains subset-reject clearly in the compiler
while Stage 0 accepts (the self checker also subset-rejects
async). Named gaps are asserted as such: ownership is checker
territory, so the self compiler alone accepts a moved
Box<String> and an abstractly invalid never-instantiated
impl method
while Stage 0 and the self checker reject them; the self
checker's gradual limits (no expected-type propagation) let
uninferable construction pass it while Stage 0 and the self
compiler reject it. Stage 0 defects are asserted as such:
nested generic literals of different templates, a generic
variant directly in a generic struct field, and an
associated function with no type parameter in its signature
are rejected or fail to link in Stage 0 while the self
checker and compiler accept and run them correctly; the
defects are not copied.
examples/generic_structs.yev through all tools.
Byte-identical fixed point; gen-2 compiles a generic
struct/enum program.

Run:  python3 tests/selfhost7/test_selfhost7.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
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

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path, "--compact"])
        check(f"{name}: parser accepts", rc == 0, err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0, err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=10)
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"{name}: self compiler builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe1])
        check(f"{name}: assembly links", rc == 0, err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, err1 = run([exe1], timeout=10)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} stage0 {(out0, err0, rc0)!r}")

    def invalid(self, name, text, code=None):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects"
              + (f" {code}" if code else ""), ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def subset(self, name, text, needle):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)", rc == 0,
              (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])

    def subset_all(self, name, text, needle):
        # Stage 0 accepts; self checker and self compiler both
        # subset-reject clearly (async).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)", rc == 0,
              (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker subset-rejects",
              rc != 0 and "not supported" in err,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])

    def checker_gap(self, name, text):
        # Named checker limit (gradual typing, documented in
        # checker.yev): no expected-type propagation, so
        # uninferable generic construction passes the self
        # checker while Stage 0 and the self compiler reject.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (checker gap)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (checker gap)",
              rc == 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects (checker gap)",
              rc != 0, err.strip()[:200])

    def gap(self, name, text):
        # Named gap: Stage 0 and the self checker reject; the
        # self compiler alone accepts (ownership/exhaustiveness
        # are checker territory; generic method bodies are
        # checked at instantiation only).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (named gap)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (named gap)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler accepts (named gap)",
              rc == 0, err.strip()[:200])

    def stage0_defect(self, name, text, expected_out):
        # Named Stage 0 defect, not copied: Stage 0 rejects or
        # fails to link; self checker accepts and the self
        # compiler builds a program with the expected output.
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, out, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 rejects/fails (defect)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (defect)", rc == 0,
              (out + err).strip()[:300])
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"{name}: self compiler builds (defect)", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe1])
        check(f"{name}: assembly links (defect)", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, err1 = run([exe1], timeout=10)
        check(f"{name}: stdout expected (defect)",
              (rc1, out1) == (0, expected_out),
              f"rc={rc1} out={out1!r} err={err1!r}")


VALID = [
    ("float-instantiation wave11", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Float> = Box { value: 1.5 }; println(b.value); return 0; }
""", "1.5\n"),
    ("lazy-generator-wave10", """
lazy generator fn nums() -> Int { yield 1; }
fn main() -> Int { for x in nums() { println(x); } return 0; }
""", "1\n"),
    ("cancel-token-wave10", """
fn f(t: CancelToken) -> Int { return 1; }
fn main() -> Int { println(f(cancel_token())); return 0; }
""", "1\n"),
    ("const-generic-wave10", """
struct Box<T> { value: T }
const B: Box<Int> = Box { value: 1 };
fn main() -> Int { println(B.value); return 0; }
""", "1\n"),
    ("actor", """
actor Counter { n: Int, fn inc(self: &mut Self) -> Int { self.n += 1; return self.n; } }
fn main() -> Int { let (c, d) = Counter::spawn(2, 0); println(c.inc()); c.stop(); println(d.join().n); return 0; }
""", "1\n1\n"),
    ("basic-box-wrap", """
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int {
    let a: Box<Int> = Box { value: 7 };
    let b: Box<String> = Box { value: "hi" };
    println(a.value);
    println(b.value);
    let w: Wrap<Int> = Wrap::Full(9);
    match w { Empty => println(0), Full(v) => println(v) };
    let e: Wrap<String> = Wrap::Empty;
    match e { Empty => println("empty"), Full(v) => println(v) };
    return 0;
}
""", "7\nhi\n9\nempty\n"),
    ("pair-either-multi", """
struct Pair<A, B> { first: A, second: B }
enum Either<L, R> { Left(L), Right(R) }
fn main() -> Int {
    let p: Pair<Int, String> = Pair { first: 1, second: "one" };
    println(p.first);
    println(p.second);
    let q: Pair<String, Bool> = Pair { first: "x", second: true };
    println(q.first);
    println(q.second);
    let e: Either<Int, String> = Either::Right("r");
    match e { Left(v) => println(v), Right(v) => println(v) };
    let f: Either<Int, String> = Either::Left(3);
    match f { Left(v) => println(v), Right(v) => println(v) };
    return 0;
}
""", "1\none\nx\ntrue\nr\n3\n"),
    ("nested-instantiations", """
struct Box<T> { value: T }
fn main() -> Int {
    let a: Box<Box<Int>> = Box { value: Box { value: 3 } };
    println(a.value.value);
    let xs: List<Box<Int>> = [Box { value: 1 }, Box { value: 2 }];
    println(xs[0].value + xs[1].value);
    let o: Option<Box<String>> = Option::Some(Box { value: "s" });
    match o { Some(b) => println(b.value), None => println("none") };
    let f: Box<fn(Int) -> Int> = Box { value: |x: Int| -> Int { return x + 1; } };
    println(f.value(41));
    return 0;
}
""", "3\n3\ns\n42\n"),
    ("inference-contexts", """
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
fn take(b: Box<Int>) -> Int { return b.value; }
fn make() -> Box<Int> { return Box { value: 5 }; }
fn make_wrap() -> Wrap<Int> { return Wrap::Empty; }
fn main() -> Int {
    println(take(Box { value: 4 }));
    println(make().value);
    match make_wrap() { Empty => println(0), Full(v) => println(v) };
    var xs: List<Box<Int>> = [];
    xs.push(Box { value: 6 });
    println(xs[0].value);
    let ys: List<Wrap<Int>> = [Wrap::Empty, Wrap::Full(2)];
    match ys[1] { Empty => println(0), Full(v) => println(v) };
    return 0;
}
""", "4\n5\n0\n6\n2\n"),
    ("generic-fn-composition", """
struct Box<T> { value: T }
struct Pair<A, B> { first: A, second: B }
fn unbox<T>(b: Box<T>) -> T { return b.value; }
fn wrap<T>(x: T) -> Box<T> { return Box { value: x }; }
fn fst<A, B>(p: Pair<A, B>) -> A { return p.first; }
fn main() -> Int {
    println(unbox(Box { value: 7 }));
    println(unbox(wrap("s")));
    println(wrap(41).value + 1);
    println(fst(Pair { first: 3, second: "x" }));
    println(fst(Pair { first: "y", second: true }));
    return 0;
}
""", "7\ns\n42\n3\ny\n"),
    ("copy-instantiation", """
struct Pair<A, B> { first: A, second: B }
fn main() -> Int {
    let p: Pair<Int, Bool> = Pair { first: 1, second: true };
    let q: Pair<Int, Bool> = p;
    println(q.first);
    println(p.first);
    println(p.second);
    return 0;
}
""", "1\n1\ntrue\n"),
    ("payload-bound", """
struct Box<T> { value: T }
trait Show { fn show(self: &Self) -> String; }
impl Show for Int { fn show(self: &Self) -> String { return "int"; } }
fn show_box<T: Show>(b: &Box<T>) -> String { return b.value.show(); }
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(show_box(&b));
    return 0;
}
""", "int\n"),
    ("impl-methods", """
struct Box<T> { value: T }
impl Box {
    fn get(self: Self) -> T { return self.value; }
    fn set(self: &mut Self, v: T) -> Unit { self.value = v; }
    fn kind(self: &Self) -> String { return "box"; }
    fn same(self: &Self, other: &Self) -> Bool { return self.value == other.value; }
}
fn main() -> Int {
    var a: Box<Int> = Box { value: 7 };
    println(a.kind());
    a.set(8);
    println(a.get());
    let b: Box<String> = Box { value: "x" };
    let c: Box<String> = Box { value: "x" };
    println(b.same(&c));
    let d: Box<Int> = Box { value: 8 };
    println(a.same(&d));
    return 0;
}
""", "box\n8\ntrue\ntrue\n"),
    ("trait-bound-instantiation", """
struct Box<T> { value: T }
trait Show { fn show(self: &Self) -> String; }
impl Show for Box { fn show(self: &Self) -> String { return "a box"; } }
fn show_it<T: Show>(x: &T) -> String { return x.show(); }
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(show_it(&b));
    let c: Box<String> = Box { value: "s" };
    println(show_it(&c));
    return 0;
}
""", "a box\na box\n"),
    ("assoc-functions", """
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
impl Box { fn make(v: T) -> Self { return Box { value: v }; } }
impl Wrap { fn of(v: T) -> Self { return Wrap::Full(v); } }
fn main() -> Int {
    let a: Box<Int> = Box::make(7);
    println(a.value);
    println(Box::make("s").value);
    let w: Wrap<Int> = Wrap::of(9);
    match w { Empty => println(0), Full(v) => println(v) };
    return 0;
}
""", "7\ns\n9\n"),
    ("enum-method-tag", """
enum Wrap<T> { Empty, Full(T) }
impl Wrap {
    fn tag(self: &Self) -> String {
        return match self { Empty => "empty", Full(_) => "full" };
    }
}
fn main() -> Int {
    let a: Wrap<Int> = Wrap::Full(1);
    let b: Wrap<String> = Wrap::Empty;
    println(a.tag());
    println(b.tag());
    return 0;
}
""", "full\nempty\n"),
    ("patterns", """
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    match b { Box { value: v } => println(v) };
    let w: Wrap<Int> = Wrap::Full(9);
    match w {
        Full(v) if v > 5 => println("big"),
        Full(v) => println(v),
        Empty => println(0)
    };
    if let Full(v) = w { println(v); }
    var cur: Wrap<Int> = Wrap::Full(3);
    while let Full(v) = cur {
        println(v);
        cur = Wrap::Empty;
    }
    let Full(v) = w else { return 1; };
    println(v);
    return 0;
}
""", "7\nbig\n9\n3\n9\n"),
    ("class-field-generic", """
struct Box<T> { value: T }
class Holder { pub b: Box<Int>, pub fn get(self: &Self) -> Int { return self.b.value; } }
fn main() -> Int {
    let h: Holder = Holder { b: Box { value: 2 } };
    println(h.get());
    println(h.b.value);
    return 0;
}
""", "2\n2\n"),
    ("contract-instantiation", """
struct Box<T> { value: T }
fn get(b: &Box<Int>) -> Int requires b.value > 0 ensures result == b.value {
    return b.value;
}
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(get(&b));
    return 0;
}
""", "7\n"),
    ("generator-of-boxes", """
struct Box<T> { value: T }
generator fn boxes() -> Box<Int> {
    yield Box { value: 1 };
    yield Box { value: 2 };
}
fn main() -> Int {
    let xs: List<Box<Int>> = boxes();
    println(xs[0].value + xs[1].value);
    return 0;
}
""", "3\n"),
    ("closure-capture-instantiation", """
struct Box<T> { value: T }
fn main() -> Int {
    let b: Box<Int> = Box { value: 40 };
    let f: fn(Int) -> Int = |x: Int| -> Int { return x + b.value; };
    println(f(2));
    let g: fn(Box<Int>) -> Int = |c: Box<Int>| -> Int { return c.value; };
    println(g(Box { value: 9 }));
    return 0;
}
""", "42\n9\n"),
    ("fn-valued-field", """
struct Box<T> { value: T }
fn main() -> Int {
    let b: Box<fn(Int) -> Int> = Box { value: |x: Int| -> Int { return x * 2; } };
    println(b.value(21));
    return 0;
}
""", "42\n"),
    ("list-for-fstring", """
struct Box<T> { value: T }
fn main() -> Int {
    let xs: List<Box<Int>> = [Box { value: 1 }, Box { value: 2 }, Box { value: 3 }];
    var total: Int = 0;
    for b in xs { total = total + b.value; }
    println(f"total={total} n={xs.len()}");
    return 0;
}
""", "total=6 n=3\n"),
    ("recursive-through-list", """
enum Tree<T> { Leaf(T), Node(List<Tree<T>>) }
fn main() -> Int {
    let t: Tree<Int> = Tree::Node([Tree::Leaf(4), Tree::Leaf(5)]);
    match t { Leaf(v) => println(v), Node(xs) => println(xs.len()) };
    let leaf: Tree<String> = Tree::Leaf("x");
    match leaf { Leaf(v) => println(v), Node(xs) => println(xs.len()) };
    return 0;
}
""", "2\nx\n"),
    ("mutual-through-list", """
struct A<T> { bs: List<B<T>> }
struct B<T> { value: T }
fn main() -> Int {
    let b: B<Int> = B { value: 3 };
    let a: A<Int> = A { bs: [b] };
    println(a.bs[0].value);
    return 0;
}
""", "3\n"),
    ("phantom-annotated", """
struct Phantom<T> { value: Int }
enum Empty<T> { None2 }
fn main() -> Int {
    let p: Phantom<String> = Phantom { value: 7 };
    println(p.value);
    let e: Empty<Int> = Empty::None2;
    match e { None2 => println("none") };
    return 0;
}
""", "7\nnone\n"),
    ("shadowed-parameter", """
struct Value { x: Int }
struct Box<Value> { value: Value }
fn main() -> Int {
    let b: Box<String> = Box { value: "s" };
    println(b.value);
    return 0;
}
""", "s\n"),
    ("forward-references", """
fn take(b: Box<Int>) -> Int { return b.value; }
struct Holder { b: Box<Int> }
impl Box { fn kind(self: &Self) -> String { return "box"; } }
struct Box<T> { value: T }
fn main() -> Int {
    println(take(Box { value: 4 }));
    let h: Holder = Holder { b: Box { value: 2 } };
    println(h.b.value);
    println(h.b.kind());
    return 0;
}
""", "4\n2\nbox\n"),
    ("many-instantiations", """
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int {
    let a: Box<Int> = Box { value: 1 };
    let b: Box<Bool> = Box { value: true };
    let c: Box<String> = Box { value: "s" };
    let d: Box<List<Int>> = Box { value: [1, 2] };
    let e: Box<Option<Int>> = Box { value: Option::Some(5) };
    println(a.value);
    println(b.value);
    println(c.value);
    println(d.value[1]);
    match e.value { Some(v) => println(v), None => println(0) };
    let w: Wrap<Box<Int>> = Wrap::Full(Box { value: 6 });
    match w { Empty => println(0), Full(v) => println(v.value) };
    return 0;
}
""", "1\ntrue\ns\n2\n5\n6\n"),
    ("result-option-of-box", """
struct Box<T> { value: T }
fn get() -> Result<Box<Int>, String> { return Result::Ok(Box { value: 8 }); }
fn maybe() -> Option<Box<Int>> {
    let o: Option<Box<Int>> = Option::Some(Box { value: 9 });
    return o;
}
fn main() -> Int {
    match get() { Ok(b) => println(b.value), Err(e) => println(e) };
    match maybe() { Some(b) => println(b.value), None => println(0) };
    return 0;
}
""", "8\n9\n"),
    ("method-chain-and-fn-param", """
struct Box<T> { value: T }
impl Box {
    fn dup(self: Self) -> Self { return Box { value: self.value }; }
    fn get(self: Self) -> T { return self.value; }
    fn apply(self: Self, f: fn(T) -> Int) -> Int { return f(self.value); }
}
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(b.dup().get());
    let c: Box<Int> = Box { value: 21 };
    println(c.apply(|x: Int| -> Int { return x * 2; }));
    return 0;
}
""", "7\n42\n"),
    # Closure batch 7: generic classes/traits/methods are
    # valid langtools now (docs/closure7-selfhost.md).
    ("generic-method-in-impl", """
struct Box<T> { value: T }
impl Box { fn convert<U>(self: Self, x: U) -> U { return x; } }
fn main() -> Int { return 0; }
""", ""),
    ("generic-class", """
class Box<T> { pub value: T }
fn main() -> Int { return 0; }
""", ""),
    ("generic-trait", """
trait Show<T> { fn show(self: &Self) -> String; }
fn main() -> Int { return 0; }
""", ""),
]
INVALID = [
    ("non-exhaustive-match", """
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int {
    let w: Wrap<Int> = Wrap::Full(9);
    match w { Full(v) => println(v) };
    return 0;
}
""", "E103"),
    ("bound-on-struct", """
trait Show { fn show(self: &Self) -> String; }
struct Box<T: Show> { value: T }
fn main() -> Int { return 0; }
""", None),
    ("bound-on-enum", """
trait Show { fn show(self: &Self) -> String; }
enum Wrap<T: Show> { Full(T) }
fn main() -> Int { return 0; }
""", None),
    ("duplicate-parameter", """
struct Box<T, T> { value: T }
fn main() -> Int { return 0; }
""", None),
    ("unknown-parameter-field", """
struct Box<T> { value: U }
fn main() -> Int { return 0; }
""", "E101"),
    ("wrong-arg-count", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Int, String> = Box { value: 1 }; return 0; }
""", "E102"),
    ("missing-args", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box = Box { value: 1 }; return 0; }
""", "E102"),
    ("args-on-plain", """
struct Plain { value: Int }
fn main() -> Int { let p: Plain<Int> = Plain { value: 1 }; return 0; }
""", "E101"),
    ("unknown-generic-type", """
fn main() -> Int { let b: Nope<Int> = Nope { value: 1 }; return 0; }
""", "E101"),
    ("field-mismatch", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Int> = Box { value: "s" }; return 0; }
""", "E102"),
    ("assignment-mismatch", """
struct Box<T> { value: T }
fn main() -> Int {
    var b: Box<Int> = Box { value: 1 };
    b = Box { value: "s" };
    return 0;
}
""", "E102"),
    ("field-assign-mismatch", """
struct Box<T> { value: T }
fn main() -> Int {
    var b: Box<Int> = Box { value: 1 };
    b.value = "s";
    return 0;
}
""", "E102"),
    ("payload-mismatch", """
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int { let w: Wrap<Int> = Wrap::Full("s"); return 0; }
""", "E102"),
    ("inference-conflict", """
struct Pair<A, B> { first: A, second: B }
fn main() -> Int {
    let p: Pair<Int, Int> = Pair { first: 1, second: "s" };
    return 0;
}
""", "E102"),
    ("two-field-conflict", """
struct Box2<T> { a: T, b: T }
fn main() -> Int { let x: Box2<Int> = Box2 { a: 1, b: "s" }; return 0; }
""", "E102"),
    ("bare-variant", """
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int { let w: Wrap<Int> = Full(9); return 0; }
""", "E101"),
    ("bare-variant-value", """
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int { let w: Wrap<Int> = Empty; return 0; }
""", "E101"),
    ("turbofish-literal", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Int> = Box::<Int> { value: 1 }; return 0; }
""", None),
    ("impl-with-params", """
struct Box<T> { value: T }
impl<T> Box<T> { fn get(self: Self) -> T { return self.value; } }
fn main() -> Int { return 0; }
""", None),
    ("duplicate-declaration", """
struct Box<T> { value: T }
fn Box() -> Int { return 1; }
fn main() -> Int { return 0; }
""", "E101"),
    ("print-instantiation", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Int> = Box { value: 1 }; println(b); return 0; }
""", "E102"),
    ("equality-instantiation", """
struct Box<T> { value: T }
fn main() -> Int {
    let a: Box<Int> = Box { value: 1 };
    let b: Box<Int> = Box { value: 1 };
    println(a == b);
    return 0;
}
""", "E102"),
    ("unknown-field", """
struct Box<T> { value: T }
fn main() -> Int { let b: Box<Int> = Box { other: 1 }; return 0; }
""", "E101"),
    ("missing-field", """
struct Box<T> { value: T, other: Int }
fn main() -> Int { let b: Box<Int> = Box { value: 1 }; return 0; }
""", "E102"),
    ("same-wrong-instantiation", """
struct Box<T> { value: T }
impl Box { fn same(self: &Self, other: &Self) -> Bool { return true; } }
fn main() -> Int {
    let a: Box<Int> = Box { value: 1 };
    let b: Box<String> = Box { value: "s" };
    println(a.same(&b));
    return 0;
}
""", "E102"),
    ("missing-trait-bound", """
struct Box<T> { value: T }
trait Show { fn show(self: &Self) -> String; }
fn show_it<T: Show>(x: &T) -> String { return x.show(); }
fn main() -> Int {
    let b: Box<Int> = Box { value: 1 };
    println(show_it(&b));
    return 0;
}
""", None),
    ("infinite-size-plain", """
struct A { b: B }
struct B { a: A }
fn main() -> Int { return 0; }
""", "E102"),
    ("infinite-size-generic", """
struct Box<T> { value: T }
struct Node<T> { next: Box<Node<T>> }
fn main() -> Int { return 0; }
""", "E102"),
    ("infinite-size-option", """
struct Node { next: Option<Node> }
fn main() -> Int { return 0; }
""", "E102"),
]

SUBSET = [
    # Waves 9-10 made actors, lazy generators, CancelToken
    # and const expressions valid; those cases moved to
    # VALID below.
    # float-instantiation joined the subset in wave 11.
    ("contains-composite", """
struct Box<T> { value: T }
fn main() -> Int {
    let xs: List<Box<Int>> = [Box { value: 1 }];
    println(xs.contains(Box { value: 1 }));
    return 0;
}
""", "contains"),
]

SUBSET_ALL = []  # async-fn left the subset in wave 8 (check_deepen8_selfhost)

CHECKER_GAP = [
    ("uninferable-empty-variant", """
enum Wrap<T> { Empty, Full(T) }
fn main() -> Int { let w = Wrap::Empty; return 0; }
"""),
    ("uninferable-phantom", """
struct Phantom<T> { value: Int }
fn main() -> Int { let p = Phantom { value: 7 }; return 0; }
"""),
]

GAP = [
    ("moved-box-string", """
struct Box<T> { value: T }
fn main() -> Int {
    let b: Box<String> = Box { value: "s" };
    let c: Box<String> = b;
    println(b.value);
    println(c.value);
    return 0;
}
"""),
    ("abstract-invalid-method", """
struct Box<T> { value: T }
impl Box { fn bad(self: &Self) -> Unit { println(self.value); } }
fn main() -> Int { return 0; }
"""),
    ("print-type-parameter", """
struct Box<T> { value: T }
impl Box { fn show(self: &Self) -> Unit { println(self.value); } }
fn main() -> Int {
    let b: Box<Int> = Box { value: 1 };
    b.show();
    return 0;
}
"""),
]

STAGE0_DEFECT = [
    ("nested-different-templates", """
struct Box<T> { value: T }
struct Wrap2<T> { inner: Box<T> }
fn main() -> Int {
    let w: Wrap2<Int> = Wrap2 { inner: Box { value: 2 } };
    println(w.inner.value);
    return 0;
}
""", "2\n"),
    ("variant-in-generic-field", """
enum Wrap<T> { Empty, Full(T) }
struct Holder<T> { w: Wrap<T> }
fn main() -> Int {
    let h: Holder<Int> = Holder { w: Wrap::Full(2) };
    match h.w { Empty => println(0), Full(v) => println(v) };
    return 0;
}
""", "2\n"),
    ("assoc-no-type-param", """
struct Box<T> { value: T }
impl Box { fn make() -> Int { return 42; } }
fn main() -> Int { println(Box::make()); return 0; }
""", "42\n"),
]


def example_tests(h):
    text = (ROOT / "examples/generic_structs.yev").read_text()
    h.valid("example-generic-structs", text,
            "7\nhello\n42\na box\n7\n42\n1\none\n3\n3\n"
            "true\n9\nfalse\n")


def fixed_point_tests(h):
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("skip fixed point (SKIP_FIXED_POINT=1)")
        return
    source = ROOT / "selfhost/compiler.yev"
    asm1 = h.tmp / "gen1.s"
    rc, _, err = run([h.tools["compiler"], source, asm1],
                      timeout=300)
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
    rc, _, err = run([gen2, source, asm2], timeout=300)
    check("fixed point: gen-2 compiles compiler source",
          rc == 0, err.strip()[:300])
    if rc != 0:
        return
    bytes1 = asm1.read_bytes()
    bytes2 = asm2.read_bytes()
    check(f"fixed point: byte-identical ({len(bytes1)} bytes)",
          bytes1 == bytes2)
    probe = h.src("""
struct Box<T> { value: T }
enum Wrap<T> { Empty, Full(T) }
impl Box { fn get(self: Self) -> T { return self.value; } }
fn main() -> Int {
    let b: Box<Int> = Box { value: 41 };
    let w: Wrap<Int> = Wrap::Full(b.get() + 1);
    match w { Empty => println(0), Full(v) => println(v) };
    return 0;
}
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([gen2, probe, asm])
    check("fixed point: gen-2 compiles generic struct/enum program",
          rc == 0, err.strip()[:300])
    if rc == 0:
        exe = h.tmp / "gen2_probe"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        check("fixed point: gen-2 probe links", rc == 0,
              err.strip()[:200])
        if rc == 0:
            rc, out, err = run([exe], timeout=10)
            check("fixed point: gen-2 probe runs",
                  (rc, out) == (0, "42\n"),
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
        for case in SUBSET:
            h.subset(*case)
        for case in SUBSET_ALL:
            h.subset_all(*case)
        for case in CHECKER_GAP:
            h.checker_gap(*case)
        for case in GAP:
            h.gap(*case)
        for case in STAGE0_DEFECT:
            h.stage0_defect(*case)
        example_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed "
          f"({len(VALID)} valid, {len(INVALID)} invalid, "
          f"{len(SUBSET) + len(SUBSET_ALL)} subset, "
          f"{len(CHECKER_GAP)} checker-gap, {len(GAP)} named-gap, "
          f"{len(STAGE0_DEFECT)} stage0-defect programs)")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("SELFHOST7 TESTS PASSED")


if __name__ == "__main__":
    main()
