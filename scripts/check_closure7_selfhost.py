#!/usr/bin/env python3
"""Closure batch 7 check: self-host parity for langtools.

Builds the self-host parser/checker/compiler (written in YEV)
with Stage 0 yevc, then runs the stage-1 langtools programs
from scripts/check_closure_langtools.py plus extra cases
through all three self-host tools differentially: parser and
checker must accept, and the compiler's assembly, linked with
cc -nostdlib -static, must print exactly the Stage 0 output.
Rejection cases must fail in the self-host checker with the
same diagnostic code and fragment as Stage 0.

See docs/closure7-selfhost.md.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = [0]

spec = importlib.util.spec_from_file_location(
    "check_closure_langtools",
    ROOT / "scripts" / "check_closure_langtools.py")
LT = importlib.util.module_from_spec(spec)
spec.loader.exec_module(LT)

TMP = ROOT / "target" / "closure7-selfhost-tmp"


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def run(cmd, timeout=300, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, **kw)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = (str(Path.home() / ".cargo" / "bin") + ":"
                   + env.get("PATH", ""))
    r = run(["cargo", "build"], cwd=ROOT, env=env, timeout=900)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


TOOLS = {}


def build_tools():
    # Sequential builds: memory is tight.
    for name in ("parser", "checker", "compiler"):
        exe = TMP / name
        r = run([str(YEVC), "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)], timeout=600)
        check(r.returncode == 0,
              f"build selfhost {name}: {r.stderr[-2000:]}")
        TOOLS[name] = exe


def expect_differential(name, src, want):
    p = TMP / f"{name}.yev"
    p.write_text(src)
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(p)], timeout=180)
        check(r.returncode == 0,
              f"{name} selfhost {tool}: {r.stderr[-1500:]}")
    asm = TMP / f"{name}.s"
    r = run([str(TOOLS["compiler"]), str(p), str(asm)],
            timeout=180)
    check(r.returncode == 0,
          f"{name} selfhost compiler: {r.stderr[-1500:]}")
    cc = shutil.which("cc") or shutil.which("gcc")
    check(cc is not None, "cc not found")
    exe = TMP / name
    r = run([cc, "-nostdlib", "-static", str(asm),
             "-o", str(exe)], timeout=120)
    check(r.returncode == 0, f"{name} link: {r.stderr[-1500:]}")
    r = run([str(exe)], timeout=60)
    check(r.returncode == 0,
          f"{name} exit {r.returncode}: {r.stderr[-1000:]}")
    check(r.stdout == want,
          f"{name} stdout {r.stdout!r} != {want!r}")


def expect_reject(name, src, code, fragment):
    p = TMP / f"rej_{name}.yev"
    p.write_text(src)
    r = run([str(TOOLS["checker"]), str(p)], timeout=180)
    check(r.returncode != 0, f"{name} unexpectedly accepted")
    check(code in r.stderr,
          f"{name} want {code}: {r.stderr[-1000:]}")
    check(fragment in r.stderr,
          f"{name} want fragment {fragment!r}: "
          f"{r.stderr[-1000:]}")


EXTRA = [
    ("super_no_new_defaults", """
class A { pub x: Int = 7, pub name: String = "base", }
class B extends A { pub y: Int, fn new(y: Int) -> B { super(); return B { y: y }; } }
fn main() -> Int { let b: B = B::new(2); println(b.x); println(b.name); println(b.y); return 0; }
""", "7\nbase\n2\n"),
    ("eq_nan_and_clone_covariant", """
@derive(Clone, Eq, Debug)
class Animal { pub weight: Float, }
@derive(Clone, Eq, Debug)
class Dog extends Animal { pub good: Bool, }
fn main() -> Int {
    let d: Dog = Dog { weight: 1.5, good: true };
    let a: Animal = d.clone();
    println(class_name(&a));
    println(d.eq(&d.clone()));
    let nan_dog: Dog = Dog { weight: 0.0 / 0.0, good: true };
    println(nan_dog.eq(&nan_dog.clone()));
    let plain: Animal = Animal { weight: 1.5 };
    println(d.eq(&plain));
    return 0;
}
""", "Dog\ntrue\nfalse\nfalse\n"),
    ("generic_record", """
record Pair<T> { first: T, second: T }
fn main() -> Int {
    let p: Pair<Int> = Pair { first: 1, second: 2 };
    println(p.debug());
    println(p.eq(&p.clone()));
    return 0;
}
""", "Pair<Int> { first: 1, second: 2 }\ntrue\n"),
    ("nested_generic_only", """
class Box<T> { pub value: T, fn make(v: T) -> Box<T> { return Box { value: v }; } }
fn main() -> Int {
    let nested: Box<Box<Int>> = Box::make(Box::make(3));
    println(nested.value.value);
    return 0;
}
""", "3\n"),
    ("where_class_static", """
trait Named { fn name(self: &Self) -> String; }
class Tag { pub text: String, }
impl Named for Tag {
    fn name(self: &Self) -> String { return self.text.slice(0, self.text.len()); }
}
class Box<T> where T: Named {
    pub value: T,
    static fn make(v: T) -> Box<T> { return Box { value: v }; }
    pub fn label(self: &Self) -> String { return self.value.name(); }
}
fn main() -> Int {
    let b: Box<Tag> = Box::make(Tag { text: "t" });
    println(b.label());
    return 0;
}
""", "t\n"),
    ("deserialize_only", f"""
import "{ROOT}/std/data.yev";
@derive(Deserialize)
class Point {{ pub x: Int, pub label: String, }}
fn main() -> Int {{
    let j: Json = match json_parse("{{\\"x\\":5,\\"label\\":\\"hi\\"}}") {{
        Ok(v) => v,
        Err(e) => {{ println(e); return 1; }}
    }};
    match Point::data_decode(&j) {{
        Ok(p) => {{ println(p.x); println(p.label); }},
        Err(e) => {{ println(e); }}
    }};
    println(Point::data_decode_name());
    return 0;
}}
""", "5\nhi\nPoint\n"),
    ("operator_ordering", """
struct Temp { deg: Int }
impl Temp {
    fn lt(self: &Self, other: &Temp) -> Bool { return self.deg < other.deg; }
    fn le(self: &Self, other: &Temp) -> Bool { return self.deg <= other.deg; }
    fn gt(self: &Self, other: &Temp) -> Bool { return self.deg > other.deg; }
    fn ge(self: &Self, other: &Temp) -> Bool { return self.deg >= other.deg; }
}
fn main() -> Int {
    let a: Temp = Temp { deg: 20 };
    let b: Temp = Temp { deg: 30 };
    println(a < b);
    println(a >= b);
    println(b > a);
    return 0;
}
""", "true\nfalse\ntrue\n"),
    ("extension_generic_owner", """
class Box<T> { pub value: T, }
extension Box<T> {
    fn doubled(self: &Self) -> Int { return 42; }
}
fn main() -> Int {
    let b: Box<Int> = Box { value: 1 };
    println(b.doubled());
    return 0;
}
""", "42\n"),
]


def main():
    ensure_yevc()
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    build_tools()

    cases = [
        ("generic_classes", LT.GENERIC_CLASSES,
         "7\nhi\n15\n10\n16\nsq\nSquare<String>\n3\n2\n"),
        ("derive_extended", LT.DERIVE_EXTENDED,
         'Dog { name: rex, legs: 4, good: true }\nDog\ntrue\n'
         '{"first":1,"items":[2,3]}\n1\n3\n'
         'Pair<Int> { first: 1, items: [2, 3] }\n'),
        ("super_chain", LT.SUPER_CHAIN,
         "rex\ntrue\nmax\npip\ntrue\nhi\n"),
        ("overload_variadic", LT.OVERLOAD_VARIADIC,
         "int\nstr\npair\nlist\n0\n6\n9\nhi sam!\nhi sam?\n"
         "sam a b\nsam x y\n"),
        ("syntax_batch", LT.SYNTAX,
         "t\n42\n42\n2\n100000\n42\n"
         "Point { x: 1, y: 2 }\ntrue\n9\nhi sam\nnone\n4\n4\n"
         "120\n42\n0\n"),
        ("operators_char", LT.OPERATORS_CHAR,
         "4\n6\ntrue\ntrue\n-1\n6\ntrue\ntrue\ntrue\ntrue\n"
         "true\ntrue\nA\nb\nfalse\n"),
        ("generic_trait_method", LT.GENERIC_TRAIT_METHOD,
         "7\n9\nhi\n2\n"),
        ("std_types", LT.STD_TYPES,
         "true\n1\n1\ntrue\nfalse\ntrue\n3\ntrue\n30\n9\n"
         "ell\n44\n"),
        ("outside_trial", LT.OUTSIDE_TRIAL,
         'Item<Int> { sku: A-1, payload: 250, count: 4 }\n'
         "1000\nPricedItem\nint item\ntext item\n6\nmissing\n"),
    ]
    for name, src, want in cases:
        expect_differential(name, src, want)
    for name, src, want in EXTRA:
        expect_differential(name, src, want)

    expect_reject("bare_generic", """
class Box<T> { pub value: T, }
fn main() -> Int { let b: Box = Box { value: 1 }; return 0; }
""", "E102", "needs type arguments")
    expect_reject("bound_violation", """
trait Named { fn name(self: &Self) -> String; }
class Box<T: Named> { pub value: T, }
fn main() -> Int { let b: Box<Int> = Box { value: 1 }; return 0; }
""", "E102", "Named")
    expect_reject("super_not_first", """
class A { fn new(x: Int) -> A { return A {}; } }
class B extends A {
    fn new(x: Int) -> B { println(x); super(x); return B {}; }
}
fn main() -> Int { return 0; }
""", "E102", "super")
    expect_reject("pure_impure", """
pure fn bad(x: Int) -> Int { println(x); return x; }
fn main() -> Int { return bad(1); }
""", "E102", "pure")
    expect_reject("tailrec_nontail", """
tailrec fn f(n: Int) -> Int {
    if n <= 0 { return 0; }
    return f(n - 1) + 1;
}
fn main() -> Int { return f(3); }
""", "E102", "tail")
    expect_reject("derive_abstract", """
@derive(Clone)
abstract class A { pub x: Int, }
fn main() -> Int { return 0; }
""", "E205", "abstract")
    expect_reject("duplicate_overload", """
fn f(x: Int) -> Int { return 1; }
fn f(x: Int) -> Int { return 2; }
fn main() -> Int { return f(1); }
""", "E101", "duplicate overload")
    expect_reject("variadic_not_last", """
fn f(xs: ...Int, y: Int) -> Int { return y; }
fn main() -> Int { return f(1); }
""", "E002", "variadic")

    print(f"CLOSURE7 SELFHOST CHECKS PASSED: {CHECKS[0]}")


if __name__ == "__main__":
    main()
