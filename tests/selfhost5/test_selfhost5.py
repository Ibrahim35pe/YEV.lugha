#!/usr/bin/env python3
"""Self-host wave 5 track 4: class inheritance in the
YEV-written checker/compiler (docs/SELFHOST5_WAVE.md).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(with frozen code where stated) and self compiler. Subset:
properties and compiler imports subset-reject clearly while
Stage 0 accepts. examples/inheritance.yev through all tools.
Byte-identical fixed point; gen-2 compiles inheritance.

Run:  python3 tests/selfhost5/test_selfhost5.py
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

    def subset(self, name, text, needle, checker_too=True):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)", rc == 0,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])
        if checker_too:
            rc, out, err = run([self.tools["checker"], path])
            check(f"{name}: self checker subset-rejects",
                  rc != 0 and needle in err,
                  (out + err).strip()[:300])


BASE = """
abstract class Animal {
    protected name: String,
    private id: Int = 7,
    pub fn label(self: &Self) -> String {
        return f"{self.name}#{self.id}";
    }
    abstract fn sound(self: &Self) -> String;
    pub final fn speak(self: &Self) -> String {
        return f"{self.label()}: {self.sound()}";
    }
}
class Dog extends Animal {
    pub good: Bool = true,
    pub fn new(name: String) -> Dog {
        return Dog { name: name };
    }
    override fn sound(self: &Self) -> String { return "woof"; }
}
class Cat extends Animal {
    pub fn new(name: String) -> Cat {
        return Cat { name: name };
    }
    override fn sound(self: &Self) -> String { return "meow"; }
}
"""

VALID = [
    ("properties-wave10", """
class A {
    private x: Int = 3,
    pub get doubled -> Int { return self.x * 2; }
}
fn main() -> Int { println(A {}.doubled); return 0; }
""", "6\n"),
    ("dispatch value/list/ref + LUB list", BASE + """
fn via_ref(a: &Animal) -> String { return a.sound(); }
fn main() -> Int {
    let animals: List<Animal> = [Dog::new("Rex"), Cat::new("Mimi")];
    var i: Int = 0;
    while i < animals.len() {
        println(animals[i].speak());
        i += 1;
    }
    let one: Animal = Dog::new("Pup");
    println(via_ref(&one));
    println(one.sound());
    return 0;
}
""", "Rex#7: woof\nMimi#7: meow\nwoof\nwoof\n"),
    ("multi-level + super method/field/assoc", """
class A {
    protected x: Int = 1,
    pub fn who(self: &Self) -> String { return "A"; }
    pub fn value(self: &Self) -> Int { return self.x; }
    pub fn kind() -> String { return "a-kind"; }
}
class B extends A {
    override fn who(self: &Self) -> String {
        return super.who() + "B";
    }
    pub fn bump(self: &mut Self) -> Unit { super.x += 10; }
    pub fn parent_kind(self: &Self) -> String {
        return super::kind();
    }
}
class C extends B {
    override fn who(self: &Self) -> String {
        return super.who() + "C";
    }
}
fn main() -> Int {
    var c: C = C {};
    let a: A = c;
    println(a.who());
    println(c.who());
    var b: B = B {};
    b.bump();
    println(b.value());
    println(b.parent_kind());
    println(C::kind());
    return 0;
}
""", "ABC\nABC\n11\na-kind\na-kind\n"),
    ("mut base dispatch mutates subclass", """
abstract class Counter {
    protected n: Int = 0,
    abstract fn step(self: &mut Self) -> Unit;
    pub fn get(self: &Self) -> Int { return self.n; }
}
class ByTwo extends Counter {
    override fn step(self: &mut Self) -> Unit { self.n += 2; }
}
class ByFive extends Counter {
    override fn step(self: &mut Self) -> Unit { self.n += 5; }
}
fn advance(c: &mut Counter) -> Unit { c.step(); c.step(); }
fn main() -> Int {
    var a: Counter = ByTwo {};
    var b: Counter = ByFive {};
    advance(&mut a);
    advance(&mut b);
    println(a.get());
    println(b.get());
    return 0;
}
""", "4\n10\n"),
    ("defaults init order root-to-leaf", """
fn trace(tag: String, value: Int) -> Int {
    println(tag);
    return value;
}
class A {
    pub a: Int = trace("a-default", 1),
    pub b: Int,
}
class B extends A {
    pub c: Int = trace("c-default", 3),
    pub d: Int,
}
fn main() -> Int {
    let x: B = B { d: trace("d", 4), b: trace("b", 2) };
    println(x.a + x.b + x.c + x.d);
    return 0;
}
""", "a-default\nb\nc-default\nd\n10\n"),
    ("upcast positions + LUB if/match", BASE + """
struct Holder { pet: Animal }
fn pick(flag: Bool) -> Animal {
    if flag { return Dog::new("D"); }
    return Cat::new("C");
}
fn main() -> Int {
    var pet: Animal = Dog::new("Rex");
    pet = Cat::new("Mimi");
    println(pet.sound());
    let holder: Holder = Holder { pet: Dog::new("Spot") };
    println(holder.pet.sound());
    let maybe: Option<Animal> = Option::Some(Cat::new("Kit"));
    match maybe {
        Some(a) => println(a.sound()),
        None => println("none"),
    };
    let res: Result<Animal, Int> = Result::Ok(Dog::new("Fido"));
    match res {
        Ok(a) => println(a.sound()),
        Err(e) => println("err"),
    };
    let chosen: Animal = if true { Dog::new("X") } else { Cat::new("Y") };
    println(chosen.sound());
    let picked: Animal = match 1 {
        1 => Dog::new("M"),
        _ => Cat::new("N"),
    };
    println(picked.sound());
    println(pick(false).sound());
    return 0;
}
""", "meow\nwoof\nmeow\nwoof\nwoof\nwoof\nmeow\n"),
    ("implements via impl + inherited impl", """
trait Drawable { fn draw(self: &Self) -> String; }
class Shape implements Drawable {
    pub fn base(self: &Self) -> String { return "shape"; }
}
impl Drawable for Shape {
    fn draw(self: &Self) -> String { return self.base(); }
}
class Square extends Shape {
    override fn base(self: &Self) -> String { return "square"; }
}
fn main() -> Int {
    let s: Shape = Square {};
    println(s.draw());
    println(Square {}.draw());
    return 0;
}
""", "square\nsquare\n"),
    ("abstract deferral multi-level + sealed", """
sealed class Token {
    abstract fn text(self: &Self) -> String;
}
abstract class Word extends Token {
}
final class Hello extends Word {
    override fn text(self: &Self) -> String { return "hello"; }
}
fn main() -> Int {
    let t: Token = Hello {};
    println(t.text());
    println(class_name(&t));
    return 0;
}
""", "hello\nHello\n"),
    ("downcast ok/err/is_a/class_name", BASE + """
fn main() -> Int {
    let a: Animal = Cat::new("Mimi");
    println(class_name(&a));
    println(to_string(is_a::<Cat>(&a)));
    println(to_string(is_a::<Dog>(&a)));
    match downcast::<Dog>(a) {
        Ok(d) => println(d.sound()),
        Err(other) => println(other.speak()),
    };
    let b: Animal = Dog::new("Rex");
    match downcast::<Animal>(b) {
        Ok(x) => println(x.sound()),
        Err(x) => println(x.sound()),
    };
    return 0;
}
""", "Cat\ntrue\nfalse\nMimi#7: meow\nwoof\n"),
    ("visibility widening + protected ctor field", """
class A {
    protected secret: Int = 5,
    protected fn reveal(self: &Self) -> Int { return self.secret; }
}
class B extends A {
    pub override fn reveal(self: &Self) -> Int {
        return super.reveal() + 1;
    }
    pub fn new() -> B { return B { secret: 9 }; }
}
fn main() -> Int {
    let b: B = B::new();
    println(b.reveal());
    let a: A = b;
    println(class_name(a));
    return 0;
}
""", "10\nB\n"),
    ("plain class extended + plain compat", """
class Plain {
    x: Int,
    fn get(self: &Self) -> Int { return self.x; }
}
class Child extends Plain {
    pub y: Int = 2,
    pub fn total(self: &Self) -> Int { return self.x + self.y; }
}
fn main() -> Int {
    let p: Plain = Plain { x: 3 };
    println(p.x);
    println(p.get());
    let c: Child = Child { x: 10 };
    println(c.total());
    let up: Plain = c;
    println(up.get());
    return 0;
}
""", "3\n3\n12\n10\n"),
    ("associated shadowing + inherited", """
class A {
    pub fn make() -> String { return "A::make"; }
    pub fn tag() -> String { return "A::tag"; }
}
class B extends A {
    pub fn make() -> String { return "B::make"; }
}
fn main() -> Int {
    println(A::make());
    println(B::make());
    println(B::tag());
    return 0;
}
""", "A::make\nB::make\nA::tag\n"),
    ("private ancestor method separate", """
class A {
    private fn f(self: &Self) -> Int { return 1; }
    pub fn via_a(self: &Self) -> Int { return self.f(); }
}
class B extends A {
    pub fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int {
    let b: B = B {};
    println(b.via_a());
    println(b.f());
    let a: A = b;
    println(a.via_a());
    return 0;
}
""", "1\n2\n1\n"),
    ("trait impl in subclass overrides dispatch", """
trait T { fn f(self: &Self) -> Int; }
class A {
    pub fn f(self: &Self) -> Int { return 1; }
}
class B extends A implements T {
}
impl T for B {
    fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int {
    let a: A = B {};
    println(a.f());
    println(B {}.f());
    return 0;
}
""", "2\n2\n"),
    ("override in inherent impl", """
class A {
    pub fn f(self: &Self) -> Int { return 1; }
}
class B extends A {
}
impl B {
    override fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int {
    let a: A = B {};
    println(a.f());
    return 0;
}
""", "2\n"),
    ("subclass declared before parent", """
class B extends A {
    override fn f(self: &Self) -> Int { return 2; }
}
abstract class A {
    abstract fn f(self: &Self) -> Int;
}
fn main() -> Int {
    let a: A = B {};
    println(a.f());
    return 0;
}
""", "2\n"),
    ("pattern inherited field", """
class A {
    pub x: Int = 4,
}
class B extends A {
    pub y: Int = 5,
}
fn main() -> Int {
    let b: B = B {};
    match b {
        B { x, y } => println(x + y),
    };
    return 0;
}
""", "9\n"),
    ("generator override", """
abstract class Seq {
    abstract fn values(self: &Self) -> List<Int>;
}
class Small extends Seq {
    override generator fn values(self: &Self) -> Int {
        yield 1;
        yield 2;
    }
}
fn main() -> Int {
    let s: Seq = Small {};
    let vs: List<Int> = s.values();
    println(vs[0] + vs[1]);
    return 0;
}
""", "3\n"),
]

INVALID = [
    ("abstract instantiation", BASE + """
fn main() -> Int { let a: Animal = Animal { name: "x" }; return 0; }
""", "E102"),
    ("sealed instantiation", """
sealed class T { pub x: Int = 1, }
fn main() -> Int { let t: T = T {}; return 0; }
""", "E102"),
    ("missing abstract implementation", """
abstract class A { abstract fn f(self: &Self) -> Int; }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102"),
    ("extend final", """
final class A { }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102"),
    ("override final method", """
class A { pub final fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    override fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("missing override keyword", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { pub fn f(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102"),
    ("spurious override", """
class A { override fn f(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
""", "E102"),
    ("override private ancestor", """
class A { private fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    override fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("override signature mismatch", """
class A { pub fn f(self: &Self, x: Int) -> Int { return x; } }
class B extends A {
    override fn f(self: &Self, x: String) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("override receiver mismatch", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    override fn f(self: &mut Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("owning override", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    override fn f(self: Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("associated override", """
class A { pub fn make() -> Int { return 1; } }
class B extends A { pub override fn make() -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102"),
    ("visibility narrowing", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    protected override fn f(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E104"),
    ("private field outside", BASE + """
fn main() -> Int { let d: Dog = Dog::new("Rex"); println(d.id); return 0; }
""", "E104"),
    ("protected field outside", BASE + """
fn main() -> Int { let d: Dog = Dog::new("Rex"); println(d.name); return 0; }
""", "E104"),
    ("private method outside", """
class A { private fn f(self: &Self) -> Int { return 1; } }
fn main() -> Int { println(A {}.f()); return 0; }
""", "E104"),
    ("literal private inherited field", BASE + """
fn main() -> Int {
    let d: Dog = Dog { name: "Rex", id: 3 };
    return 0;
}
""", "E104"),
    ("cycle", """
class A extends B { }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102"),
    ("self extension", """
class A extends A { }
fn main() -> Int { return 0; }
""", "E102"),
    ("unknown parent", """
class A extends Missing { }
fn main() -> Int { return 0; }
""", "E101"),
    ("extend struct", """
struct S { x: Int }
class A extends S { }
fn main() -> Int { return 0; }
""", "E101"),
    ("extend trait", """
trait T { fn f(self: &Self) -> Int; }
class A extends T { }
fn main() -> Int { return 0; }
""", "E101"),
    ("field shadowing", """
class A { pub x: Int = 1, }
class B extends A { pub x: Int = 2, }
fn main() -> Int { return 0; }
""", "E101"),
    ("field method collision", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { pub f: Int = 2, }
fn main() -> Int { return 0; }
""", "E101"),
    ("implements unsatisfied", """
trait T { fn f(self: &Self) -> Int; }
class A implements T { pub fn f(self: &Self) -> Int { return 1; } }
fn main() -> Int { return 0; }
""", "E102"),
    ("implements unknown trait", """
class A implements Missing { }
fn main() -> Int { return 0; }
""", "E101"),
    ("super no parent", """
class A { pub fn f(self: &Self) -> Int { return super.f(); } }
fn main() -> Int { return 0; }
""", "E102"),
    ("super abstract", """
abstract class A { abstract fn f(self: &Self) -> Int; }
class B extends A {
    override fn f(self: &Self) -> Int { return super.f(); }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("super constructor", """
class A { pub x: Int = 1, }
class B extends A {
    pub fn new() -> B { return super(); }
}
fn main() -> Int { return 0; }
""", "E102"),
    ("implicit downcast", BASE + """
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    let d: Dog = a;
    return 0;
}
""", "E102"),
    ("unrelated downcast", BASE + """
class Rock { pub x: Int = 1, }
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    match downcast::<Rock>(a) {
        Ok(r) => println(r.x),
        Err(other) => println(other.sound()),
    };
    return 0;
}
""", "E102"),
    ("container invariance", BASE + """
fn main() -> Int {
    let dogs: List<Dog> = [Dog::new("Rex")];
    let animals: List<Animal> = dogs;
    return 0;
}
""", "E102"),
    ("missing literal field", BASE + """
fn main() -> Int { let d: Dog = Dog {}; return 0; }
""", "E102"),
    ("duplicate literal field", """
class A { pub x: Int = 1, }
fn main() -> Int {
    let a: A = A { x: 1, x: 2 };
    return 0;
}
""", "E101"),
    ("option invariance", BASE + """
fn main() -> Int {
    let dogs: Option<Dog> = Option::Some(Dog::new("Rex"));
    let animals: Option<Animal> = dogs;
    return 0;
}
""", "E102"),
    ("combined class modifiers", """
abstract final class A { }
fn main() -> Int { return 0; }
""", "E002"),
    ("multiple parents", """
class A { }
class B { }
class C extends A, B { }
fn main() -> Int { return 0; }
""", "E002"),
    ("abstract method concrete class", """
class A { abstract fn f(self: &Self) -> Int; }
fn main() -> Int { return 0; }
""", "E102"),
    ("private abstract", """
abstract class A { private abstract fn f(self: &Self) -> Int; }
fn main() -> Int { return 0; }
""", "E102"),
    ("modifiers in trait impl", """
trait T { fn f(self: &Self) -> Int; }
class A implements T { }
impl T for A {
    pub fn f(self: &Self) -> Int { return 1; }
}
fn main() -> Int { return 0; }
""", "E002"),
    ("extended field default private", """
class A {
    x: Int,
    pub fn get(self: &Self) -> Int { return self.x; }
}
fn main() -> Int { let a: A = A { x: 1 }; println(a.x); return 0; }
""", "E104"),
]

SUBSET = []  # properties became valid in wave 10


def example_tests(h):
    path = ROOT / "examples/inheritance.yev"
    expected = ("sq#1 area=16 [square]\n"
                "ci#1 area=12 (circle)\n"
                "total area 28\n"
                "Mona: 1500\n"
                "Omar: 300\n"
                "Circle\n"
                "true\n"
                "big#1 area=48 (circle)\n")
    rc, out, err = run([h.tools["parser"], path, "--compact"])
    check("example: parser accepts", rc == 0, err.strip()[:200])
    check("example: parser shows extends/implements",
          "(extends Shape)" in out and "(implements Drawable)" in out)
    rc, out, err = run([h.tools["checker"], path])
    check("example: self checker accepts", rc == 0,
          (out + err).strip()[:300])
    exe0 = h.tmp / "example_stage0"
    rc, _, err = run([YEVC, "build", path, "-o", exe0])
    check("example: stage0 builds", rc == 0, err.strip()[:200])
    rc0, out0, err0 = run([exe0], timeout=10)
    asm = h.tmp / "example.s"
    rc, _, err = run([h.tools["compiler"], path, asm])
    check("example: self compiler builds", rc == 0,
          err.strip()[:300])
    if rc != 0:
        return
    exe1 = h.tmp / "example_self"
    rc, _, err = run(["cc", "-nostdlib", "-static", asm, "-o", exe1])
    check("example: assembly links", rc == 0, err.strip()[:200])
    if rc != 0:
        return
    rc1, out1, err1 = run([exe1], timeout=10)
    check("example: stdout expected", out1 == expected,
          f"got {out1!r}")
    check("example: identical to stage0",
          (out1, err1, rc1) == (out0, err0, rc0))


def import_tests(h):
    # Checker follows imports: imported parent accepted,
    # sealed cross-file subclass rejected. Compiler has no
    # imports (pre-existing subset), so it subset-rejects.
    (h.tmp / "shapes.yev").write_text("""
sealed class Token {
    abstract fn text(self: &Self) -> String;
}
abstract class Animal {
    abstract fn sound(self: &Self) -> String;
}
""")
    ok_main = h.tmp / "import_ok_main.yev"
    ok_main.write_text("""
import "shapes.yev";
class Dog extends Animal {
    override fn sound(self: &Self) -> String { return "woof"; }
}
fn main() -> Int { return 0; }
""")
    rc, out, err = run([h.tools["checker"], ok_main])
    check("import: checker accepts imported parent", rc == 0,
          (out + err).strip()[:300])
    rc, out, err = run([YEVC, "check", ok_main])
    check("import: stage0 accepts imported parent", rc == 0,
          (out + err).strip()[:300])
    sealed_main = h.tmp / "import_sealed_main.yev"
    sealed_main.write_text("""
import "shapes.yev";
class Word extends Token {
    override fn text(self: &Self) -> String { return "w"; }
}
fn main() -> Int { return 0; }
""")
    rc, out, err = run([h.tools["checker"], sealed_main])
    check("import: checker rejects sealed cross-file",
          rc != 0 and "E102" in err, (out + err).strip()[:300])
    rc, out, err = run([YEVC, "check", sealed_main])
    check("import: stage0 rejects sealed cross-file", rc != 0,
          (out + err).strip()[:300])
    rc, _, err = run([h.tools["compiler"], ok_main,
                      h.tmp / "import.s"])
    check("import: self compiler subset-rejects imports",
          rc != 0, err.strip()[:300])


def selfhost_source_tests(h):
    for tool in ("lexer", "parser", "checker", "compiler"):
        path = ROOT / f"selfhost/{tool}.yev"
        rc, out, err = run([h.tools["parser"], path, "--compact"])
        check(f"selfhost {tool}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([h.tools["checker"], path])
        check(f"selfhost {tool}: self checker accepts", rc == 0,
              (out + err).strip()[:300])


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
    probe = h.src(BASE + """
fn main() -> Int {
    let animals: List<Animal> = [Dog::new("Rex"), Cat::new("Mimi")];
    println(animals[0].speak());
    println(animals[1].speak());
    return 0;
}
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
            rc, out, err = run([exe], timeout=10)
            check("fixed point: gen-2 probe runs",
                  (rc, out) == (0, "Rex#7: woof\nMimi#7: meow\n"),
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
        example_tests(h)
        import_tests(h)
        selfhost_source_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed "
          f"({len(VALID)} valid, {len(INVALID)} invalid, "
          f"{len(SUBSET)} subset programs)")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("SELFHOST5 TESTS PASSED")


if __name__ == "__main__":
    main()
