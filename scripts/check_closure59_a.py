#!/usr/bin/env python3
r"""Closure59-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(1c9a21e) before fixing:

1. Nested variant patterns were parse errors:
   `Option::Some(Option::Some(v))`, `Option::Some(E::A(v))`,
   `Option::Some(P { x, y })`, `Option::Some(3)`,
   `Option::Some(1..=9)`, nested `if let` / `while let` /
   let-else, and pattern `guard let` (only a plain name was
   accepted). A variant payload could only be a binding name
   or `_`, unlike tuple/struct sub-patterns. Payloads are
   full recursive patterns now, with joint exhaustiveness,
   guarded payload evaluation (a literal pattern against a
   different variant never loads its payload slot), and the
   formatter/LSP/debugger/lint paths recursing likewise.
2. Complementary sibling inference was missing (the
   remainder named in closure58-a): `Result::Ok(1) ==
   Result::Err("e")` in either order, and the same pair in
   if/list/match positions, drew "cannot infer …" because
   neither side alone fixes both type parameters. Generic
   enum constructors (`MyOpt::None` beside `MyOpt::Some(5)`,
   `E::A(1)` beside `E::B("x")` for `E<T, U>`, equality
   against a typed value) and phantom-parameter struct
   literals beside a complete sibling had the same shape.
   Partial types with holes are now merged across siblings
   in checker and YIR (String payloads included — the
   pointer-integer failure mode), the expected type
   propagates through `&…` (`a == MyOpt::None` passes
   `&MyOpt<Int>` to `eq`), and an exact-instance candidate
   wins overload ties instead of a spurious ambiguity.
3. Method values were unsupported (the other closure58-a
   remainder): `let f = p.get;` drew "has no field or
   property", trait/extension/dyn/bound methods likewise,
   `let f = P::of;` was treated as a zero-argument call,
   and constructors (`Option::Some`, `Result::Ok`,
   `E::A`) could not be values at all. Bound methods
   (inherent, trait, extension, class-virtual, `dyn`,
   trait-bound, generic/overloaded under an expected fn
   type), associated functions (including generic-owner
   and bound `T::assoc`), and constructors under an
   expected fn type are values now; the wrapper body is an
   ordinary call, so dispatch, overload selection,
   visibility, deprecation and purity match a direct call.
   Heap receivers share their box and scalars copy, the
   closure-capture semantics. Owning-`self`, async and
   variadic methods, builtin methods, and
   generic/overloaded methods without an expected fn type
   get clean diagnostics naming the rule.

Audited, not defects: generic `@derive` on
struct/enum/record, closure capture/escape semantics,
operator overloads, ranges, try/`?`, defer, named/default/
variadic methods, supertraits, primitive impls, recursive
types through lists, const string/list. Unsupported by
design and unchanged: list patterns, range-as-value, slice
syntax, break-with-value, struct update syntax,
tuple/unit/struct-variant enum syntax, generic type
parameter defaults, const generics, type-alias generics,
derive Hash/Ord, trait bounds on struct/enum type
parameters (clean diagnostic). Declared remainders: bound
builtin method values (`s.len`) and async/variadic/
owning-`self` method values (wrap in a closure);
`for ch in "…"` still iterates UTF-8 bytes as Int;
assigning through `&mut Int`/`&mut String` still rejected
(scalar borrow is a copy by design); self-host parity for
nested variant patterns, complementary sibling inference,
method/constructor values and pattern `guard let`.
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


# --- structural ---
ast = (ROOT / "src" / "ast.rs").read_text()
parser = (ROOT / "src" / "parser.rs").read_text()
checker = (ROOT / "src" / "checker.rs").read_text()
yir = (ROOT / "src" / "yir.rs").read_text()
check("variant payloads are patterns", "Variant(String, Vec<Pattern>)" in ast)
check("guard let takes a pattern", "guard let` takes a full pattern" in parser)
check("partial sibling merge", "fn merge_partial" in checker)
check("method value resolution", "fn method_value_sig" in checker)
check("exact-instance overload tie-break",
      "exact generic instance beats" in checker)
check("guarded nested payload test", "fn guarded_cond" in yir)
check("bound method wrapper", "fn wrapper_closure" in yir)
del ast, parser, checker, yir

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure59-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
enum Shape { Circle(Int), Rect(Int, Int) }
@derive(Eq)
enum MyOpt<T> { None, Some(T) }
@derive(Eq)
enum E2<T, U> { A(T), B(U) }
struct Point { x: Int, y: Int }
struct Counter { n: Int }
impl Counter {
    fn get(self: &Self) -> Int { return self.n; }
    fn bump(self: &mut Self) -> Int { self.n = self.n + 1; return self.n; }
    fn of(n: Int) -> Counter { return Counter { n: n }; }
    fn wrap<T>(self: &Self, v: T) -> T { return v; }
    fn show(self: &Self, n: Int) -> String { return "int"; }
    fn show(self: &Self, s: String) -> String { return "str"; }
}
trait Greeter { fn greet(self: &Self) -> String; }
struct Person { name: String }
impl Greeter for Person {
    fn greet(self: &Self) -> String { return "hi " + self.name; }
}
impl Int { fn doubled(self: &Self) -> Int { return self * 2; } }
class Animal {
    name: String
    fn sound(self: &Self) -> String { return "..."; }
}
class Dog extends Animal {
    override fn sound(self: &Self) -> String { return "woof"; }
}
trait Sized2 { fn size2(self: &Self) -> Int; }
struct Sized { x: Int }
impl Sized2 for Sized { fn size2(self: &Self) -> Int { return self.x; } }
fn grab<T: Sized2>(v: T) -> Int { let f = v.size2; return f(); }
fn deep(o: Option<Option<Int>>) -> Int {
    guard let Option::Some(Option::Some(v)) = o else { return -1; };
    return v;
}
fn main() -> Int {
    // nested variant patterns
    let a = match Option::Some(Option::Some(7)) {
        Option::Some(Option::Some(v)) => v,
        Option::Some(Option::None) => -1,
        Option::None => -2,
    };
    println(to_string(a));
    let b = match Option::Some(Shape::Rect(2, 5)) {
        Option::Some(Shape::Circle(r)) => r,
        Option::Some(Shape::Rect(w, h)) => w * h,
        Option::None => 0,
    };
    println(to_string(b));
    let point_opt: Option<Point> = Option::Some(Point { x: 3, y: 4 });
    let c = match point_opt {
        Option::Some(Point { x, y }) => x + y,
        Option::None => 0,
    };
    println(to_string(c));
    let d = match Option::Some(3) {
        Option::Some(3) => "three",
        Option::Some(1..=9) => "small",
        Option::Some(_) => "big",
        Option::None => "none",
    };
    println(d);
    let e = match Option::Some("bye") {
        Option::Some("hi") => "hi",
        Option::Some(s) => s,
        Option::None => "none",
    };
    println(e);
    let none_s: Option<String> = Option::None;
    println(match none_s {
        Option::Some("hi") => "bad",
        Option::Some(s) => s,
        Option::None => "none-ok",
    });
    var total = 0;
    var cur: Option<Option<Int>> = Option::Some(Option::Some(5));
    while let Option::Some(Option::Some(v)) = cur {
        total = total + v;
        cur = Option::None;
    }
    println(to_string(total));
    if let Option::Some(Shape::Circle(r)) = Option::Some(Shape::Circle(9)) {
        println(to_string(r));
    }
    println(to_string(deep(Option::Some(Option::Some(11)))));
    println(to_string(deep(Option::Some(Option::None))));
    // complementary sibling inference
    println(to_string(Result::Ok(1) == Result::Err("bad")));
    println(to_string(Result::Err("bad") == Result::Ok(1)));
    println(to_string(Result::Ok("hi") == Result::Err("bad")));
    let picked = if true { Result::Ok(2) } else { Result::Err("no") };
    println(match picked { Result::Ok(v) => to_string(v), Result::Err(s) => s });
    let listed = [Result::Err("e"), Result::Ok(3)];
    println(match listed[1] { Result::Ok(v) => to_string(v), Result::Err(s) => s });
    let matched = match true {
        true => Result::Ok(4),
        false => Result::Err("z"),
    };
    println(match matched { Result::Ok(v) => to_string(v), Result::Err(s) => s });
    let g1 = if true { MyOpt::None } else { MyOpt::Some(5) };
    println(match g1 { MyOpt::Some(v) => to_string(v), MyOpt::None => "none" });
    let g2 = [MyOpt::None, MyOpt::Some("hi")];
    println(match g2[1] { MyOpt::Some(v) => v, MyOpt::None => "none" });
    var typed: MyOpt<Int> = MyOpt::Some(3);
    println(to_string(typed == MyOpt::None));
    let g3 = if false { E2::A(1) } else { E2::B("x") };
    println(match g3 { E2::A(v) => to_string(v), E2::B(s) => s });
    println(to_string(E2::A(1) == E2::B("x")));
    // method / associated / constructor values
    var counter = Counter { n: 40 };
    let get = counter.get;
    let bump = counter.bump;
    println(to_string(bump()));
    println(to_string(get()));
    counter.n = 50;
    println(to_string(get()));
    let make = Counter::of;
    println(to_string(make(2).get()));
    let person = Person { name: "Sara" };
    let greet = person.greet;
    println(greet());
    var dyn_g: dyn Greeter = Person { name: "bob" };
    let dyn_greet = dyn_g.greet;
    println(dyn_greet());
    var n = 21;
    let doubled = n.doubled;
    println(to_string(doubled()));
    var animal: Animal = Dog { name: "rex" };
    let sound = animal.sound;
    println(sound());
    println(to_string(grab(Sized { x: 33 })));
    let wrap: fn(String) -> String = counter.wrap;
    println(wrap("wrapped"));
    let show: fn(String) -> String = counter.show;
    println(show("x"));
    let some: fn(Int) -> Option<Int> = Option::Some;
    println(to_string(some(9) ?? 0));
    let ok: fn(Int) -> Result<Int, String> = Result::Ok;
    println(match ok(6) { Result::Ok(v) => to_string(v), Result::Err(s) => s });
    let err: fn(String) -> Result<Int, String> = Result::Err;
    println(match err("e6") { Result::Ok(v) => to_string(v), Result::Err(s) => s });
    let circle: fn(Int) -> Shape = Shape::Circle;
    println(match circle(8) {
        Shape::Circle(r) => to_string(r),
        Shape::Rect(w, h) => to_string(w * h),
    });
    let my_some: fn(String) -> MyOpt<String> = MyOpt::Some;
    println(match my_some("ms") { MyOpt::Some(v) => v, MyOpt::None => "none" });
    let fs = [counter.get, make(1).get];
    println(to_string(fs[0]() + fs[1]()));
    return 0;
}
'''
EXPECTED = """7
10
7
three
bye
none-ok
5
9
11
-1
false
false
false
2
3
4
none
hi
false
x
false
41
41
50
2
hi Sara
hi bob
42
woof
33
wrapped
str
9
6
e6
8
ms
51
"""

DIAGNOSTICS = [
    ("non-exhaustive nested match",
     "fn main() -> Int { let o: Option<Option<Int>> = Option::None; "
     "return match o { Option::Some(Option::Some(v)) => v, "
     "Option::Some(Option::None) => 0 }; }",
     "non-exhaustive", 1),
    ("wrong nested literal type",
     "fn main() -> Int { return match Option::Some(1) { "
     "Option::Some(\"x\") => 1, Option::Some(_) => 2, "
     "Option::None => 3 }; }",
     "pattern type String does not match scrutinee Int", 1),
    ("duplicate nested binding",
     "enum E { A(Int, Int) } fn main() -> Int { "
     "return match Option::Some(E::A(1, 2)) { "
     "Option::Some(E::A(v, v)) => v, Option::None => 0 }; }",
     "duplicate", 1),
    ("or-pattern binding mismatch",
     "fn main() -> Int { return match Option::Some(1) { "
     "Option::Some(v) | Option::None => v }; }",
     "or-pattern alternatives must bind the same names", 1),
    ("sibling still uninferable, no internal leak",
     "enum MyOpt<T> { None, Some(T) } "
     "fn main() -> Int { let xs = [MyOpt::None, MyOpt::None]; return 0; }",
     "cannot infer type arguments of `MyOpt`", 1),
    ("constructor value needs expected fn type",
     "fn main() -> Int { let f = Option::Some; return 0; }",
     "constructor `Option::Some` used as a value needs an expected fn type", 1),
    # Closure60-a: builtin and owning-self method values
    # bind now; a consuming builtin (`join`) still cannot.
    ("consuming builtin method value",
     "async fn work() -> Int { return 1; } "
     "fn main() -> Int { let t = work(); let f = t.join; return 0; }",
     "`join` consumes the task, so it cannot be bound as a value", 1),
    ("variadic associated function value",
     "struct P { x: Int } impl P { fn of(xs: ...Int) -> P "
     "{ return P { x: 1 }; } } "
     "fn main() -> Int { let f = P::of; return 0; }",
     "variadic associated function `P::of` cannot be used as a value yet", 1),
    ("generic method value needs expected fn type",
     "struct P { x: Int } impl P { fn wrap<T>(self: &Self, v: T) -> T "
     "{ return v; } } "
     "fn main() -> Int { var p = P { x: 1 }; let f = p.wrap; return 0; }",
     "generic method `wrap` used as a value needs an expected fn type", 1),
    ("overloaded method value needs expected fn type",
     "struct P { x: Int } impl P { "
     "fn show(self: &Self, n: Int) -> String { return \"i\"; } "
     "fn show(self: &Self, s: String) -> String { return \"s\"; } } "
     "fn main() -> Int { var p = P { x: 1 }; let f = p.show; return 0; }",
     "overloaded method `show` used as a value needs an expected fn type", 1),
    # Closure60-a: async/owning-self method values bind now;
    # a variadic method still cannot (no variadic fn type).
    ("variadic method value",
     "struct P { x: Int } impl P { fn sum(self: &Self, xs: ...Int) -> Int "
     "{ return self.x; } } "
     "fn main() -> Int { var p = P { x: 1 }; let f = p.sum; return 0; }",
     "variadic method `sum` cannot be used as a value yet", 1),
    ("method through qualified name",
     "struct P { x: Int } impl P { fn get(self: &Self) -> Int "
     "{ return self.x; } } "
     "fn main() -> Int { let f = P::get; return 0; }",
     "bind it from a value", 1),
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"probe_{tag}"
        r = run([str(YEVC), "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {tag}", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout + r.stderr)
        else:
            r = run([str(exe)])
            check(f"probe output {tag}",
                  r.returncode == 0 and r.stdout == EXPECTED)
            if r.stdout != EXPECTED:
                print("got:\n" + r.stdout)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
    # formatter round-trip: nested patterns and method
    # values survive, formatting is idempotent, and the
    # formatted form runs identically.
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt probe", r.returncode == 0)
    check("fmt keeps nested patterns",
          "Option::Some(Option::Some(v))" in r.stdout
          and "Option::Some(Shape::Rect(w, h))" in r.stdout)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(formatted)])
    check("fmt idempotent", r2.stdout == r.stdout)
    exe = tmp / "probe_fmt"
    r = run([str(YEVC), "build", str(formatted), "-o", str(exe)])
    check("formatted builds", r.returncode == 0)
    if r.returncode == 0:
        r = run([str(exe)])
        check("formatted output", r.stdout == EXPECTED)
    # diagnostics: exactly the named error, no internal names
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and needle in out
              and out.count(needle) >= count
              and "$bound" not in out and "$local$" not in out)

# the shipped example
example = ROOT / "examples" / "closure59_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure59-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
