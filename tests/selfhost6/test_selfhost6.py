#!/usr/bin/env python3
"""Self-host wave 6 track 5: closures + generic functions in
the YEV-written compiler (docs/SELFHOST6_SELFHOST.md).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(with frozen code where stated) and self compiler. Subset:
Float subset-rejects clearly in the compiler while Stage 0
and the self checker accept. (Generic structs/enums were
subset cases here until wave 7 implemented them; see
tests/selfhost7.) Named
gaps are asserted as such: an abstractly invalid but
never-instantiated generic body is rejected by Stage 0 and
the self checker, accepted by the self compiler alone; and
the self checker's documented gradual limits (no expected-
type propagation) let closure inference failures and
uninferable type arguments pass it while Stage 0 and the
self compiler reject them.
tests/deep/03_closures.yev through all tools. Byte-identical
fixed point; gen-2 compiles a closure+generic program.

Run:  python3 tests/selfhost6/test_selfhost6.py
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

    def checker_gap(self, name, text):
        # Named checker limit (gradual typing, documented in
        # checker.yev): no expected-type propagation, so
        # closure parameter/return inference failures and
        # uninferable type arguments pass the self checker
        # while Stage 0 and the self compiler reject them.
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
        # self compiler alone accepts (generic bodies are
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


VALID = [
    ("float-closure wave11", """
fn main() -> Int {
    let f: fn(Float) -> Float = |x: Float| -> Float { return x + 1.0; };
    println(f(1.5));
    return 0;
}
""", "2.5\n"),
    ("capture-copy", """
fn main() -> Int {
    var count: Int = 0;
    let tick: fn() -> Int = || -> Int { count += 1; return count; };
    let get: fn() -> Int = || -> Int { return count; };
    println(tick());
    count = 100;
    println(tick());
    println(get());
    println(count);
    return 0;
}
""", "1\n2\n0\n100\n"),
    ("escaping-closure", """
fn make() -> fn() -> Int {
    var n: Int = 10;
    let f: fn() -> Int = || -> Int { n += 5; return n; };
    println(f());
    return f;
}
fn main() -> Int {
    let g: fn() -> Int = make();
    println(g());
    println(g());
    return 0;
}
""", "15\n20\n25\n"),
    ("loop-closures", """
fn main() -> Int {
    var fs: List<fn(Int) -> Int> = [];
    var i: Int = 0;
    while i < 3 {
        let base: Int = i * 10;
        fs.push(|x: Int| -> Int { return x + base; });
        i += 1;
    }
    println(fs[0](1));
    println(fs[1](1));
    println(fs[2](1));
    var gs: List<fn() -> Int> = [];
    i = 0;
    while i < 3 {
        gs.push(|| -> Int { return i; });
        i += 1;
    }
    println(gs[0]());
    println(gs[2]());
    return 0;
}
""", "1\n11\n21\n0\n2\n"),
    ("nested-capture", """
fn main() -> Int {
    var n: Int = 0;
    let outer: fn() -> fn() -> Int = || -> fn() -> Int {
        n += 1;
        return || -> Int { n += 10; return n; };
    };
    let inner: fn() -> Int = outer();
    println(inner());
    println(inner());
    println(n);
    let base: Int = 100;
    let nested: fn(Int) -> Int = |x: Int| -> Int {
        let f: fn(Int) -> Int = |y: Int| -> Int { return y + base; };
        return f(x);
    };
    println(nested(1));
    return 0;
}
""", "11\n21\n0\n101\n"),
    ("inference-contexts", """
fn apply(f: fn(Int) -> Int, x: Int) -> Int { return f(x); }
fn make(n: Int) -> fn(Int) -> Int { return |x| x + n; }
fn main() -> Int {
    let inc: fn(Int) -> Int = |x| x + 1;
    println(inc(41));
    println(apply(|x| x + 2, 40));
    println(make(5)(37));
    let fs: List<fn(Int) -> Int> = [|x| x + 1, |x| x + 2];
    println(fs[1](40));
    let add: fn(Int, Int) -> Int = |a: Int, b: Int| -> Int { return a + b; };
    println(add(20, 22));
    return 0;
}
""", "42\n42\n42\n42\n42\n"),
    ("fn-values", """
fn double(x: Int) -> Int { return x * 2; }
fn apply(f: fn(Int) -> Int, x: Int) -> Int { return f(x); }
struct S { f: fn(Int) -> Int }
impl S { fn f(self: &Self, x: Int) -> Int { return x + 1000; } }
fn main() -> Int {
    let d: fn(Int) -> Int = double;
    println(d(21));
    println(apply(double, 10));
    var fs: List<fn(Int) -> Int> = [double, |x: Int| -> Int { return x + 1; }];
    println(fs[0](20));
    println(fs[1](41));
    fs[0] = |x: Int| -> Int { return x * 10; };
    println(fs[0](4));
    let s: S = S { f: |x| x * 3 };
    println(s.f(14));
    let g: fn(Int) -> Int = s.f;
    println(g(14));
    println((|x: Int| -> Int { return x + 1; })(41));
    return 0;
}
""", "42\n20\n40\n42\n40\n1014\n42\n42\n"),
    ("shadow-and-recursion", """
fn double(x: Int) -> Int { return x * 2; }
fn main() -> Int {
    let double: fn(Int) -> Int = |x: Int| -> Int { return x + 100; };
    println(double(1));
    let x: Int = 100;
    let f: fn(Int) -> Int = |x: Int| -> Int { return x + 1; };
    println(f(41));
    println(x);
    var fact: fn(Int) -> Int = |n: Int| -> Int { return 1; };
    fact = |n: Int| -> Int {
        if n <= 1 { return 1; }
        return n * fact(n - 1);
    };
    println(fact(5));
    return 0;
}
""", "101\n42\n100\n5\n"),
    ("generic-basics", """
fn id<T>(x: T) -> T { return x; }
fn first<T>(xs: &List<T>) -> Option<T> {
    if xs.len() == 0 { return Option::None; }
    return Option::Some(xs[0]);
}
fn max_of<T>(a: T, b: T) -> T { if a > b { return a; } return b; }
fn twice<T>(x: T) -> T { return id(id(x)); }
fn pair<A, B>(a: A, b: B) -> A { return a; }
fn make<T>() -> Option<T> { return Option::None; }
fn main() -> Int {
    println(id(41) + 1);
    println(id("yev"));
    println(id::<Int>(7));
    println(id::<String>("s"));
    let xs: List<Int> = [10, 20];
    match first(&xs) { Some(v) => println(v), None => println("none"), };
    let empty: List<String> = [];
    match first(&empty) { Some(v) => println(v), None => println("none"), };
    println(max_of(3, 8));
    println(max_of("a", "b"));
    println(twice(5));
    println(twice("s"));
    println(pair(3, "s"));
    println(pair::<Int, String>(4, "s"));
    let none: Option<Int> = make();
    match none { Some(v) => println(v), None => println("none2"), };
    return 0;
}
""", "42\nyev\n7\ns\n10\nnone\n8\nb\n5\ns\n3\n4\nnone2\n"),
    ("generic-closure-args", """
fn apply<T>(f: fn(T) -> T, x: T) -> T { return f(x); }
fn map<T, U>(xs: &List<T>, f: fn(T) -> U) -> List<U> {
    var out: List<U> = [];
    var i: Int = 0;
    while i < xs.len() { out.push(f(xs[i])); i += 1; }
    return out;
}
fn double(x: Int) -> Int { return x * 2; }
fn main() -> Int {
    println(apply(double, 21));
    println(apply(|x| x + 1, 41));
    println(apply(|s: String| -> String { return s + "!"; }, "hi"));
    let xs: List<Int> = [1, 2, 3];
    let ys: List<String> = map(&xs, |x| -> String { return to_string(x * 10); });
    println(ys[0]);
    println(ys[2]);
    let zs: List<Int> = map(&xs, double);
    println(zs[1]);
    return 0;
}
""", "42\n42\nhi!\n10\n30\n4\n"),
    ("generic-bound", """
fn show<T: Describe>(x: &T) -> String { return x.describe(); }
trait Describe { fn describe(self: &Self) -> String; }
struct U { name: String }
impl Describe for U {
    fn describe(self: &Self) -> String { return self.name + "!"; }
}
class Animal { pub name: String }
impl Describe for Animal {
    fn describe(self: &Self) -> String { return "animal " + self.name; }
}
class Dog extends Animal { pub good: Bool }
fn main() -> Int {
    let u: U = U { name: "n" };
    println(show(&u));
    let d: Dog = Dog { name: "rex", good: true };
    println(show(&d));
    return 0;
}
""", "n!\nanimal rex\n"),
    ("generic-contracts-generator", """
fn clamp<T>(x: T) -> T requires true ensures true { return x; }
fn positive(x: Int) -> Int
    ensures (|v: Int| -> Bool { return v > 0; })(result) {
    return x;
}
generator fn one<T>(x: T) -> Int { yield 1; }
generator fn count<T>(xs: &List<T>) -> Int { yield xs.len(); }
fn main() -> Int {
    println(clamp(3));
    println(clamp("s"));
    println(positive(7));
    let xs: List<Int> = one("s");
    println(xs[0]);
    let ys: List<Int> = count(&xs);
    println(ys.len());
    println(ys[0]);
    return 0;
}
""", "3\ns\n7\n1\n1\n1\n"),
    ("closure-in-method", """
fn id<T>(x: T) -> T { return x; }
struct Counter { n: Int }
impl Counter {
    fn adder(self: &Self) -> fn(Int) -> Int {
        let base: Int = self.n;
        return |x: Int| -> Int { return x + base; };
    }
    fn get(self: &Self) -> Int { return id(self.n); }
}
class Animal { pub name: String, pub fn label(self: &Self) -> String { return "animal:" + self.name; } }
class Dog extends Animal {
    pub fn shout(self: &Self) -> String {
        let base: String = super.label();
        let f: fn() -> String = || -> String { return base + "!"; };
        return f();
    }
}
fn main() -> Int {
    let c: Counter = Counter { n: 40 };
    println(c.adder()(2));
    println(c.get());
    let d: Dog = Dog { name: "rex" };
    println(d.shout());
    return 0;
}
""", "42\n40\nanimal:rex!\n"),
    ("closure-captures-pattern", """
fn main() -> Int {
    let opt: Option<Int> = Option::Some(40);
    var f: fn() -> Int = || -> Int { return 0; };
    match opt {
        Some(v) => { f = || -> Int { return v + 2; }; },
        None => { },
    };
    println(f());
    if let Some(w) = opt {
        let g: fn() -> Int = || -> Int { return w + 1; };
        println(g());
    }
    return 0;
}
""", "42\n41\n"),
    ("many-params", """
fn sum8(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, g: Int, h: Int) -> Int {
    return a + b + c + d + e + f + g + h;
}
fn main() -> Int {
    let f: fn(Int, Int, Int, Int, Int, Int, Int, Int) -> Int =
        |a: Int, b: Int, c: Int, d: Int, e: Int, g: Int, h: Int, i: Int| -> Int {
            return a + b + c + d + e + g + h + i;
        };
    println(f(1, 2, 3, 4, 5, 6, 7, 8));
    let g: fn(Int, Int, Int, Int, Int, Int, Int, Int) -> Int = sum8;
    println(g(8, 7, 6, 5, 4, 3, 2, 1));
    return 0;
}
""", "36\n36\n"),
    ("option-result-fn", """
fn main() -> Int {
    let opt: Option<fn(Int) -> Int> = Option::Some(|x: Int| -> Int { return x + 1; });
    match opt {
        Some(f) => println(f(41)),
        None => println(0),
    };
    let res: Result<fn(Int) -> Int, String> = Result::Ok(|x: Int| -> Int { return x * 2; });
    match res {
        Ok(f) => println(f(21)),
        Err(m) => println(m),
    };
    return 0;
}
""", "42\n42\n"),
    ("generic-recursion", """
fn depth<T>(x: T, n: Int) -> Int {
    if n <= 0 { return 0; }
    return depth(x, n - 1) + 1;
}
fn wrap<T>(x: T) -> List<T> { return [x]; }
fn main() -> Int {
    println(depth(1, 5));
    println(depth("s", 3));
    let xs: List<List<Int>> = wrap(wrap(7));
    println(xs[0][0]);
    return 0;
}
""", "5\n3\n7\n"),
    ("capture-composites", """
struct P { x: Int }
fn main() -> Int {
    let p: P = P { x: 40 };
    let s: String = "hi";
    var xs: List<Int> = [1];
    let f: fn() -> Int = || -> Int { xs.push(2); return xs.len(); };
    println(f());
    println(f());
    let g: fn() -> String = || -> String { return s + " yev"; };
    println(g());
    let h: fn() -> Int = || -> Int { return p.x + 2; };
    println(h());
    return 0;
}
""", "2\n3\nhi yev\n42\n"),
    ("upcast-generic", """
class Animal { pub name: String }
class Dog extends Animal { pub good: Bool }
fn pick<T>(a: T, b: T) -> T { return a; }
fn main() -> Int {
    let d: Dog = Dog { name: "rex", good: true };
    let a: Animal = Animal { name: "cat" };
    let f: fn(&Animal) -> String = |v: &Animal| -> String { return v.name + ""; };
    println(f(&d));
    println(pick(a, d).name);
    return 0;
}
""", "rex\ncat\n"),
    ("nested-annotations", """
fn id<T>(x: T) -> T { return x; }
fn main() -> Int {
    let xs: List<List<fn(Int) -> Int>> = [[|x: Int| -> Int { return x + 1; }]];
    println(xs[0][0](41));
    println(id::<List<List<Int>>>([[7]])[0][0]);
    return 0;
}
""", "42\n7\n"),
    ("closure-field-default", """
class S { pub f: fn(Int) -> Int = |x: Int| -> Int { return x + 1; } }
fn main() -> Int { let s: S = S { }; println(s.f(41)); return 0; }
""", "42\n"),
    ("panic-in-closure", """
fn main() -> Int {
    let f: fn() -> Int = || -> Int { panic(&"boom"); return 0; };
    println(f());
    return 0;
}
""", ""),
    ("contract-violation-generic", """
fn need<T>(x: T) -> T requires false { return x; }
fn main() -> Int {
    println(need(1));
    return 0;
}
""", ""),
]

INVALID = [
    ("capture-let-assign", """
fn main() -> Int {
    let n: Int = 1;
    let f: fn() -> Int = || -> Int { n += 1; return n; };
    println(f());
    return 0;
}
""", "E104"),
    ("capture-param-assign", """
fn make(n: Int) -> fn() -> Int {
    return || -> Int { n += 1; return n; };
}
fn main() -> Int { println(make(1)()); return 0; }
""", "E104"),
    ("generic-as-value", """
fn id<T>(x: T) -> T { return x; }
fn main() -> Int {
    let f: fn(Int) -> Int = id;
    println(f(3));
    return 0;
}
""", "E102"),
    ("turbofish-count", """
fn pair<A, B>(a: A, b: B) -> A { return a; }
fn main() -> Int { println(pair::<Int>(3, "s")); return 0; }
""", "E102"),
    ("infer-conflict", """
fn pair2<T>(a: T, b: T) -> T { return a; }
fn main() -> Int { println(pair2(1, "s")); return 0; }
""", "E102"),
    ("bound-not-implemented", """
trait Describe { fn describe(self: &Self) -> String; }
fn show<T: Describe>(x: &T) -> String { return x.describe(); }
fn main() -> Int { println(show(&42)); return 0; }
""", "E102"),
    ("unknown-bound", """
fn f<T: Nope>(x: T) -> T { return x; }
fn main() -> Int { println(f(1)); return 0; }
""", "E101"),
    ("duplicate-tparam", """
fn f<T, T>(x: T) -> T { return x; }
fn main() -> Int { println(f(1)); return 0; }
""", "E101"),
    ("generic-method", """
struct P { x: Int }
impl P { fn get<T>(self: &Self, v: T) -> T { return v; } }
fn main() -> Int {
    let p: P = P { x: 1 };
    println(p.get(42));
    return 0;
}
""", "E102"),
    ("closure-arg-count", """
fn main() -> Int {
    let f: fn(Int) -> Int = |x: Int| -> Int { return x; };
    println(f(1, 2));
    return 0;
}
""", None),
    ("closure-arg-type", """
fn main() -> Int {
    let f: fn(Int) -> Int = |x: Int| -> Int { return x; };
    println(f("s"));
    return 0;
}
""", "E102"),
    ("call-non-function", """
fn main() -> Int {
    let n: Int = 3;
    println(n(1));
    return 0;
}
""", None),
    ("fn-equality", """
fn main() -> Int {
    let f: fn(Int) -> Int = |x: Int| -> Int { return x; };
    println(f == f);
    return 0;
}
""", "E102"),
    ("print-fn", """
fn main() -> Int {
    let f: fn(Int) -> Int = |x: Int| -> Int { return x; };
    println(f);
    return 0;
}
""", None),
    ("break-in-closure", """
fn main() -> Int {
    var i: Int = 0;
    while i < 3 {
        let f: fn() -> Int = || -> Int { break; return 0; };
        println(f());
        i += 1;
    }
    return 0;
}
""", None),
    ("yield-in-closure", """
generator fn g() -> Int {
    let f: fn() -> Int = || -> Int { yield 1; return 0; };
    yield f();
}
fn main() -> Int { return 0; }
""", None),
    ("closure-annotation-mismatch", """
fn main() -> Int {
    let f: fn(Int) -> Int = |x: String| -> Int { return 1; };
    println(f(1));
    return 0;
}
""", "E102"),
    ("turbofish-arg-mismatch", """
fn id<T>(x: T) -> T { return x; }
fn main() -> Int { println(id::<String>(41)); return 0; }
""", "E102"),
    ("unknown-in-closure", """
fn main() -> Int {
    let f: fn() -> Int = || -> Int { return nosuchname; };
    println(f());
    return 0;
}
""", "E101"),
    ("unknown-in-generic-instantiated", """
fn f<T>(x: T) -> T { return nosuchname; }
fn main() -> Int { println(f(1)); return 0; }
""", "E101"),
    ("closure-return-mismatch", """
fn main() -> Int {
    let f: fn() -> Int = || -> Int { return "s"; };
    println(f());
    return 0;
}
""", "E102"),
    ("duplicate-generic-name", """
fn id<T>(x: T) -> T { return x; }
fn id(x: Int) -> Int { return x; }
fn main() -> Int { println(id(1)); return 0; }
""", None),
    ("spaced-bars", """
fn main() -> Int {
    let f: fn() -> Int = | | -> Int { return 7; };
    println(f());
    return 0;
}
""", None),
    ("fn-type-no-arrow", """
fn main() -> Int {
    let f: fn(Int) = |x: Int| -> Int { return x; };
    println(f(1));
    return 0;
}
""", None),
    ("super-in-closure", """
class Animal { pub name: String, pub fn label(self: &Self) -> String { return "a:" + self.name; } }
class Dog extends Animal {
    pub fn shout(self: &Self) -> String {
        let f: fn() -> String = || -> String { return super.label() + "!"; };
        return f();
    }
}
fn main() -> Int { let d: Dog = Dog { name: "rex" }; println(d.shout()); return 0; }
""", "E102"),
    ("generic-body-type-error-instantiated", """
fn bad<T>(x: T) -> Int { return x + "s"; }
fn main() -> Int { println(bad(1)); return 0; }
""", "E102"),
]

SUBSET = []  # float-closure joined the subset in wave 11

CHECKER_GAP = [
    ("closure-param-infer", """
fn main() -> Int { let f = |x| x + 1; println(f(41)); return 0; }
"""),
    ("closure-ret-infer", """
fn main() -> Int { let f = |x: Int| x + 1; println(f(41)); return 0; }
"""),
    ("cannot-infer-type-arg", """
fn make<T>() -> Option<T> { return Option::None; }
fn main() -> Int { let x = make(); return 0; }
"""),
]

GAP = [
    ("unused-generic-abstract-invalid", """
fn unused<T>(x: T) -> T { return nosuchname; }
fn main() -> Int { return 0; }
"""),
]


def example_tests(h):
    text = (ROOT / "tests/deep/03_closures.yev").read_text()
    h.valid("deep03-closures", text,
            "42\n42\n42\n20\n81\n42\n1\n2\n3\n42\n3\n101\nhi yev\n")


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
fn apply<T>(f: fn(T) -> T, x: T) -> T { return f(x); }
fn main() -> Int {
    var n: Int = 40;
    let add: fn(Int) -> Int = |x: Int| -> Int { n += x; return n; };
    println(apply(add, 2));
    println(apply(|x| x + 1, 41));
    return 0;
}
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([gen2, probe, asm])
    check("fixed point: gen-2 compiles closure+generic program",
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
                  (rc, out) == (0, "42\n42\n"),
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
        for case in CHECKER_GAP:
            h.checker_gap(*case)
        for case in GAP:
            h.gap(*case)
        example_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed "
          f"({len(VALID)} valid, {len(INVALID)} invalid, "
          f"{len(SUBSET)} subset, {len(CHECKER_GAP)} checker-gap, "
          f"{len(GAP)} named-gap programs)")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("SELFHOST6 TESTS PASSED")


if __name__ == "__main__":
    main()
