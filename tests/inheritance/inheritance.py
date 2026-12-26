#!/usr/bin/env python3
"""Inheritance track acceptance + rejection tests.

Every valid program is compiled and RUN with the real `yevc run`
(native codegen); every invalid program must be rejected by
`yevc check` with the named frozen diagnostic code and message
fragment. Requires target/debug/yevc (cargo build first).
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")
PASS = 0


def write(td, name, src):
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    return path


def run_yev(td, name, src, expect_lines):
    global PASS
    path = write(td, name, src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"{name}: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    got = r.stdout.splitlines()
    assert got == expect_lines, f"{name}: got {got}, expected {expect_lines}"
    PASS += 1
    print(f"[ok] run {name}")


def check_reject(td, name, src, code, fragment):
    global PASS
    path = write(td, name, src)
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly accepted\n{out}"
    assert code in out, f"{name}: expected {code} in:\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] reject {name} ({code})")


ANIMALS = """
abstract class Animal {
    protected name: String,
    private id: Int = 7,
    pub fn label(self: &Self) -> String { return f"{self.name}"; }
    abstract fn sound(self: &Self) -> String;
    pub fn describe(self: &Self) -> String {
        return f"{self.label()}: {self.sound()} #{self.id}";
    }
    pub fn rename(self: &mut Self, name: String) -> Unit {
        self.name = name;
    }
}
class Dog extends Animal {
    pub good: Bool = true,
    pub fn new(name: String) -> Dog { return Dog { name: name }; }
    override fn sound(self: &Self) -> String { return "woof"; }
    override fn rename(self: &mut Self, name: String) -> Unit {
        super.rename(name + "!");
    }
}
class Cat extends Animal {
    pub fn new(name: String) -> Cat { return Cat { name: name }; }
    override fn sound(self: &Self) -> String { return "meow"; }
}
class Puppy extends Dog {
    pub fn new(name: String) -> Puppy { return Puppy { name: name }; }
    override fn sound(self: &Self) -> String { return "yip"; }
}
"""

VALID = [
    ("dispatch_value_and_list", ANIMALS + """
fn main() -> Int {
    let dog: Animal = Dog::new("Rex");
    let cat: Animal = Cat::new("Mimi");
    println(dog.describe());
    println(cat.describe());
    let animals: List<Animal> = [Dog::new("A"), Cat::new("B")];
    var i: Int = 0;
    while i < animals.len() {
        println(animals[i].sound());
        i += 1;
    }
    return 0;
}
""", ["Rex: woof #7", "Mimi: meow #7", "woof", "meow"]),

    ("multilevel_and_lub", ANIMALS + """
fn main() -> Int {
    let pup: Animal = Puppy::new("Pip");
    println(pup.describe());
    let mixed = [Dog::new("D"), Cat::new("C")];
    println(mixed[0].sound());
    println(mixed[1].sound());
    let chosen = if 1 < 2 { Dog::new("X") } else { Cat::new("Y") };
    println(chosen.sound());
    println(class_name(&pup));
    return 0;
}
""", ["Pip: yip #7", "woof", "meow", "woof", "Puppy"]),

    ("ref_and_mut_dispatch", ANIMALS + """
fn hear(a: &Animal) -> String { return a.sound(); }
fn rename_via_base(a: &mut Animal) -> Unit { a.rename("Max"); }
fn check_ref(dog: &Dog) -> String {
    let view: &Animal = dog;
    return hear(view);
}
fn main() -> Int {
    var dog: Dog = Dog::new("Rex");
    println(check_ref(&dog));
    rename_via_base(&mut dog);
    println(dog.label());
    println(to_string(dog.good));
    return 0;
}
""", ["woof", "Max!", "true"]),

    ("super_method_field_assoc", """
class Base {
    protected tag: String = "base",
    pub fn greet(self: &Self) -> String { return "hello"; }
    pub fn make() -> String { return "base-make"; }
}
class Child extends Base {
    pub fn greet2(self: &Self) -> String {
        return super.greet() + " " + super.tag;
    }
    pub fn make() -> String { return "child-make"; }
    pub fn parent_make(self: &Self) -> String { return super::make(); }
    override fn greet(self: &Self) -> String { return "child"; }
}
fn main() -> Int {
    let c: Child = Child {};
    println(c.greet());
    println(c.greet2());
    println(Child::make());
    println(c.parent_make());
    let b: Base = Child {};
    println(b.greet());
    println(Base::make());
    return 0;
}
""", ["child", "hello base", "child-make", "base-make", "child", "base-make"]),

    ("init_order_and_defaults", """
fn trace(name: String, value: Int) -> Int {
    println(name);
    return value;
}
class A {
    pub a: Int = trace("a-default", 1),
    pub b: Int,
}
class B extends A {
    pub c: Int = trace("c-default", 3),
}
fn main() -> Int {
    let x: B = B { c: trace("c", 30), b: trace("b", 20), a: trace("a", 10) };
    println(x.a + x.b + x.c);
    let y: B = B { b: 2 };
    println(y.a + y.b + y.c);
    return 0;
}
""", ["a", "b", "c", "60", "a-default", "c-default", "6"]),

    ("upcast_positions", ANIMALS + """
struct Holder { pet: Animal }
fn take(a: Animal) -> String { return a.sound(); }
fn make() -> Animal { return Cat::new("Made"); }
fn main() -> Int {
    var a: Animal = Dog::new("One");
    println(a.sound());
    a = Cat::new("Two");
    println(a.sound());
    println(take(Dog::new("Three")));
    println(make().sound());
    let h: Holder = Holder { pet: Dog::new("Four") };
    println(h.pet.sound());
    let opt: Option<Animal> = Option::Some(Dog::new("Five"));
    match opt {
        Some(v) => { println(v.sound()); },
        None => { println("none"); }
    };
    let res: Result<Animal, String> = Result::Ok(Cat::new("Six"));
    match res {
        Ok(v) => { println(v.sound()); },
        Err(e) => { println(e); }
    };
    return 0;
}
""", ["woof", "meow", "woof", "meow", "woof", "woof", "meow"]),

    ("downcast_is_a", ANIMALS + """
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    println(to_string(is_a::<Dog>(&a)));
    println(to_string(is_a::<Cat>(&a)));
    println(to_string(is_a::<Animal>(&a)));
    match downcast::<Cat>(a) {
        Ok(c) => { println(c.label()); },
        Err(back) => { println(back.describe()); }
    };
    let b: Animal = Puppy::new("Pip");
    match downcast::<Dog>(b) {
        Ok(d) => { println(d.sound()); },
        Err(back) => { println(back.sound()); }
    };
    return 0;
}
""", ["true", "false", "true", "Rex: woof #7", "yip"]),

    ("abstract_defer_and_sealed", """
abstract class Shape {
    abstract fn area(self: &Self) -> Int;
}
abstract class Polygon extends Shape {
    pub sides: Int = 0,
}
class Square extends Polygon {
    pub side: Int = 3,
    override fn area(self: &Self) -> Int { return self.side * self.side; }
}
sealed class Token {
    pub fn text(self: &Self) -> String { return "token"; }
}
class Word extends Token {
    override fn text(self: &Self) -> String { return "word"; }
}
fn main() -> Int {
    let s: Shape = Square {};
    println(s.area());
    let t: Token = Word {};
    println(t.text());
    return 0;
}
""", ["9", "word"]),

    ("properties_virtual", """
abstract class Shape {
    abstract get area -> Int;
    pub final get kind -> String { return "shape"; }
    pub get label -> String { return "shape"; }
}
class Square extends Shape {
    pub side: Int = 4,
    override get area -> Int { return self.side * self.side; }
    override get label -> String { return super.label + "-square"; }
}
class Circle extends Shape {
    pub r: Int = 2,
    override get area -> Int { return 3 * self.r * self.r; }
}
fn main() -> Int {
    let shapes: List<Shape> = [Square {}, Circle {}];
    println(shapes[0].area);
    println(shapes[1].area);
    println(shapes[0].label);
    println(shapes[0].kind);
    return 0;
}
""", ["16", "12", "shape-square", "shape"]),

    ("trait_implements_inherited", """
trait Speaker {
    fn speak(self: &Self) -> String;
}
abstract class Animal implements Speaker {
    abstract fn speak(self: &Self) -> String;
}
class Dog extends Animal {
    override fn speak(self: &Self) -> String { return "woof"; }
}
class Fish extends Animal {
    override fn speak(self: &Self) -> String { return "blub"; }
}
fn announce<T: Speaker>(x: &T) -> String { return x.speak(); }
fn main() -> Int {
    let dog: Dog = Dog {};
    println(announce(&dog));
    let a: Animal = Dog {};
    println(announce(&a));
    let f: Animal = Fish {};
    println(f.speak());
    return 0;
}
""", ["woof", "woof", "blub"]),

    ("trait_default_impl_override", """
trait Speaker {
    fn speak(self: &Self) -> String;
}
class Animal implements Speaker {
    pub x: Int = 1,
}
impl Speaker for Animal {
    fn speak(self: &Self) -> String { return "animal"; }
}
class Dog extends Animal {
    override fn speak(self: &Self) -> String { return "woof"; }
}
class Fish extends Animal {
}
fn announce<T: Speaker>(x: &T) -> String { return x.speak(); }
fn main() -> Int {
    let a: Animal = Dog {};
    println(announce(&a));
    let f: Animal = Fish {};
    println(f.speak());
    return 0;
}
""", ["woof", "animal"]),

    ("visibility_widening", """
class Base {
    protected fn secret(self: &Self) -> String { return "s"; }
    private fn hidden(self: &Self) -> String { return "h"; }
    pub fn reveal(self: &Self) -> String { return self.hidden(); }
}
class Child extends Base {
    pub override fn secret(self: &Self) -> String { return "c"; }
    fn hidden(self: &Self) -> String { return "child-hidden"; }
    pub fn own(self: &Self) -> String { return self.hidden(); }
}
fn main() -> Int {
    let b: Base = Child {};
    println(b.reveal());
    let c: Child = Child {};
    println(c.secret());
    println(c.own());
    return 0;
}
""", ["h", "c", "child-hidden"]),

    ("plain_class_extended", """
class Plain {
    x: Int,
    fn get(self: &Self) -> Int { return self.x; }
}
class Sub extends Plain {
    override fn get(self: &Self) -> Int { return self.x + 1; }
}
fn main() -> Int {
    let p: Plain = Sub { x: 41 };
    println(p.get());
    let plain: Plain = Plain { x: 1 };
    println(plain.get());
    println(class_name(&plain));
    return 0;
}
""", ["42", "1", "Plain"]),

    ("impl_block_override", """
class Base {
    pub fn value(self: &Self) -> Int { return 1; }
}
class Child extends Base {
}
impl Child {
    override fn value(self: &Self) -> Int { return 2; }
}
fn main() -> Int {
    let b: Base = Child {};
    println(b.value());
    return 0;
}
""", ["2"]),

    ("associated_inherited", """
class Base {
    pub fn kind() -> String { return "base"; }
}
class Child extends Base {
}
fn main() -> Int {
    println(Child::kind());
    return 0;
}
""", ["base"]),

    ("field_named_like_modifier", """
class Weird extends Base {
    pub final: Int = 5,
}
class Base {
    pub x: Int = 1,
}
fn main() -> Int {
    let w: Weird = Weird {};
    println(w.final + w.x);
    return 0;
}
""", ["6"]),
]

REJECT = [
    ("abstract_instantiate", """
abstract class A { pub x: Int = 1, }
fn main() -> Int { let a: A = A {}; return a.x; }
""", "E102", "abstract"),
    ("sealed_instantiate", """
sealed class A { pub x: Int = 1, }
fn main() -> Int { let a: A = A {}; return a.x; }
""", "E102", "sealed"),
    ("final_extend", """
final class A { pub x: Int = 1, }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102", "final"),
    ("final_method_override", """
class A { pub final fn f(self: &Self) -> Int { return 1; } }
class B extends A { override fn f(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102", "final"),
    ("missing_abstract_impl", """
abstract class A { abstract fn f(self: &Self) -> Int; }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102", "does not implement"),
    ("missing_override", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { pub fn f(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102", "override"),
    ("override_nothing", """
class A { pub x: Int = 1, }
class B extends A { override fn f(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102", "overrides nothing"),
    ("override_signature", """
class A { pub fn f(self: &Self, x: Int) -> Int { return x; } }
class B extends A { override fn f(self: &Self, x: String) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102", "signature"),
    ("override_receiver", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { override fn f(self: &mut Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E102", "does not match"),
    ("override_narrow_visibility", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { private override fn f(self: &Self) -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E104", "narrow"),
    ("private_field_outside", """
class A { private x: Int = 1, }
fn main() -> Int { let a: A = A {}; return a.x; }
""", "E104", "private"),
    ("protected_field_outside", """
class A { protected x: Int = 1, }
class B extends A { }
fn main() -> Int { let b: B = B {}; return b.x; }
""", "E104", "protected"),
    ("private_parent_field_in_child", """
class A { private x: Int = 1, }
class B extends A {
    pub fn get(self: &Self) -> Int { return super.x; }
}
fn main() -> Int { return 0; }
""", "E104", "private"),
    ("cycle", """
class A extends B { }
class B extends A { }
fn main() -> Int { return 0; }
""", "E102", "cycle"),
    ("self_extend", """
class A extends A { }
fn main() -> Int { return 0; }
""", "E102", "itself"),
    ("extend_struct", """
struct S { x: Int }
class B extends S { }
fn main() -> Int { return 0; }
""", "E101", "not a class"),
    ("extend_unknown", """
class B extends Missing { }
fn main() -> Int { return 0; }
""", "E101", "Missing"),
    ("duplicate_inherited_field", """
class A { pub x: Int = 1, }
class B extends A { pub x: Int = 2, }
fn main() -> Int { return 0; }
""", "E101", "x"),
    ("field_method_collision", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A { pub f: Int = 2, }
fn main() -> Int { return 0; }
""", "E101", "f"),
    ("multiple_extends", """
class A { }
class B { }
class C extends A, B { }
fn main() -> Int { return 0; }
""", "E002", "single"),
    ("generic_class_bare", """
class Box<T> { pub value: T, }
fn main() -> Int { let b: Box = Box { value: 1 }; return 0; }
""", "E102", "needs type arguments"),
    ("container_invariance", ANIMALS + """
fn main() -> Int {
    let dogs: List<Dog> = [Dog::new("Rex")];
    let animals: List<Animal> = dogs;
    return animals.len();
}
""", "E102", "List"),
    ("implicit_downcast", ANIMALS + """
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    let d: Dog = a;
    return 0;
}
""", "E102", "Dog"),
    ("unrelated_downcast", """
class A { pub x: Int = 1, }
class B { pub y: Int = 2, }
fn main() -> Int {
    let a: A = A {};
    let r = downcast::<B>(a);
    return 0;
}
""", "E102", "unrelated"),
    ("upcast_move_use_after", ANIMALS + """
fn main() -> Int {
    let dog: Dog = Dog::new("Rex");
    let a: Animal = dog;
    println(dog.label());
    println(a.label());
    return 0;
}
""", "E201", "moved"),
    ("borrow_blocks_move", ANIMALS + """
fn main() -> Int {
    var dog: Dog = Dog::new("Rex");
    let view: &Animal = &dog;
    let a: Animal = dog;
    println(view.sound());
    println(a.sound());
    return 0;
}
""", "E202", "borrow"),
    ("super_outside_class", """
fn main() -> Int { return super.x; }
""", "E102", "super"),
    ("super_constructor", """
class A { pub x: Int = 1, }
class B extends A {
    pub fn make() -> B { return super(); }
}
fn main() -> Int { return 0; }
""", "E102", "super"),
    ("abstract_in_concrete", """
class A { abstract fn f(self: &Self) -> Int; }
fn main() -> Int { return 0; }
""", "E102", "abstract"),
    ("implements_missing", """
trait T { fn f(self: &Self) -> Int; }
class A implements T { pub x: Int = 1, }
fn main() -> Int { return 0; }
""", "E102", "implements"),
    ("trait_impl_override_modifier", """
trait T { fn f(self: &Self) -> Int; }
class A { pub x: Int = 1, }
impl T for A {
    override fn f(self: &Self) -> Int { return 1; }
}
fn main() -> Int { return 0; }
""", "E002", "trait"),
    ("derive_unknown_on_extended", """
@derive(Frobnicate)
class A extends B { pub x: Int = 1, }
class B { pub y: Int = 2, }
fn main() -> Int { return 0; }
""", "E205", "derive"),
    ("hidden_vtable_literal", """
class A { pub x: Int = 1, }
class B extends A { }
fn main() -> Int {
    let b: B = B { $vtable: 1 };
    return 0;
}
""", "E001", "invalid character"),
    ("async_override", """
class A { pub fn f(self: &Self) -> Int { return 1; } }
class B extends A {
    override async fn f(self: Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
""", "E102", "async"),
]


def multi_file(td):
    global PASS
    write(td, "parent", """
abstract class Animal {
    protected name: String,
    pub fn label(self: &Self) -> String { return f"{self.name}"; }
    abstract fn sound(self: &Self) -> String;
}
sealed class Token {
    pub fn text(self: &Self) -> String { return "token"; }
}
""")
    main = write(td, "import_main", """
import "parent.yev";
class Dog extends Animal {
    pub fn new(name: String) -> Dog { return Dog { name: name }; }
    override fn sound(self: &Self) -> String { return "woof"; }
}
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    println(a.label() + " " + a.sound());
    println(class_name(&a));
    return 0;
}
""")
    r = subprocess.run([YEVC, "run", main], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.splitlines() == ["Rex woof", "Dog"], r.stdout
    PASS += 1
    print("[ok] run imported_parent")

    sealed = write(td, "sealed_cross_file", """
import "parent.yev";
class Word extends Token {
    override fn text(self: &Self) -> String { return "word"; }
}
fn main() -> Int { return 0; }
""")
    r = subprocess.run([YEVC, "check", sealed], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "E102" in out and "sealed" in out, out
    PASS += 1
    print("[ok] reject sealed_cross_file (E102)")


def tools_checks(td):
    global PASS
    src = ANIMALS + """
fn main() -> Int {
    let a: Animal = Dog::new("Rex");
    println(a.describe());
    return 0;
}
"""
    path = write(td, "tools_case", src)
    # fmt is idempotent and preserves the extended class form.
    r = subprocess.run([YEVC, "fmt", path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "abstract class Animal" in r.stdout, r.stdout
    assert "class Dog extends Animal" in r.stdout, r.stdout
    assert "override fn sound" in r.stdout, r.stdout
    assert "$class$" not in r.stdout and "$vtable" not in r.stdout, r.stdout
    formatted = write(td, "tools_case_fmt", r.stdout)
    r2 = subprocess.run([YEVC, "fmt", formatted], capture_output=True, text=True, timeout=60)
    assert r2.returncode == 0 and r2.stdout == r.stdout, r2.stdout + r2.stderr
    PASS += 1
    print("[ok] fmt extended class idempotent")

    r = subprocess.run([YEVC, "doc", path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "abstract class Animal" in r.stdout, r.stdout
    assert "class Dog extends Animal" in r.stdout, r.stdout
    assert "$class$" not in r.stdout, r.stdout
    PASS += 1
    print("[ok] doc extended class")

    r = subprocess.run([YEVC, "inspect", path, "--json"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads(r.stdout)
    assert data["classes"] == 4, data
    PASS += 1
    print("[ok] inspect classes count")

    r = subprocess.run([YEVC, "emit-asm-aarch64", path],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Dog$sound" in r.stdout or "Dog_sound" in r.stdout or "sound" in r.stdout, r.stdout[:2000]
    PASS += 1
    print("[ok] aarch64 asm emits dispatch program")


def main():
    with tempfile.TemporaryDirectory() as td:
        for name, src, expected in VALID:
            run_yev(td, name, src, expected)
        for name, src, code, fragment in REJECT:
            check_reject(td, name, src, code, fragment)
        multi_file(td)
        tools_checks(td)
        # Outside-developer trial: the shipped example, through
        # the public language only.
        global PASS
        r = subprocess.run(
            [YEVC, "run", os.path.join(ROOT, "examples", "inheritance.yev")],
            capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.splitlines() == [
            "sq#1 area=16 [square]",
            "ci#1 area=12 (circle)",
            "total area 28",
            "Mona: 1500",
            "Omar: 300",
            "Circle",
            "true",
            "big#1 area=48 (circle)",
        ], r.stdout
        PASS += 1
        print("[ok] run examples/inheritance.yev (outside-developer trial)")

        # Self-host inheritance (wave 5): the YEV-written parser
        # produces a structured form, the self-hosted checker
        # accepts the example, and the self-hosted compiler
        # compiles it to a program with identical output.
        # Full differential corpus: tests/selfhost5/.
        example = os.path.join(ROOT, "examples", "inheritance.yev")
        r = subprocess.run(
            [YEVC, "run", os.path.join(ROOT, "selfhost", "parser.yev"),
             "--", example],
            capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "(extends Shape)" in r.stdout, r.stdout[:2000]
        assert "(abstract-fn area" in r.stdout, r.stdout[:2000]
        PASS += 1
        print("[ok] selfhost parser structured inheritance form")
        r = subprocess.run(
            [YEVC, "run", os.path.join(ROOT, "selfhost", "checker.yev"),
             "--", example],
            capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        PASS += 1
        print("[ok] selfhost checker accepts inheritance example")
        asm = os.path.join(td, "inheritance_self.s")
        r = subprocess.run(
            [YEVC, "run", os.path.join(ROOT, "selfhost", "compiler.yev"),
             "--", example, asm],
            capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        exe = os.path.join(td, "inheritance_self")
        r = subprocess.run(
            ["cc", "-nostdlib", "-static", asm, "-o", exe],
            capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run([exe], capture_output=True, text=True,
                           timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.splitlines() == [
            "sq#1 area=16 [square]",
            "ci#1 area=12 (circle)",
            "total area 28",
            "Mona: 1500",
            "Omar: 300",
            "Circle",
            "true",
            "big#1 area=48 (circle)",
        ], r.stdout
        PASS += 1
        print("[ok] selfhost compiler runs inheritance example")
    print(f"INHERITANCE CHECKS PASSED: {PASS}")


if __name__ == "__main__":
    main()
