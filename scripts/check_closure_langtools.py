#!/usr/bin/env python3
"""Closure stage 1, language/compiler/tools track check.

Verifies, by running real programs: generic classes and
extending them, @derive on extended/generic classes,
super(...) chaining, free-function overloading, variadic /
spread / named+default method arguments, operator
overloading, Char classification, generic traits and
generic methods, ?T / where bounds / pure / inline /
noinline / tailrec / static / extension / record / union,
?. / ?? / when / spread list / guard let / local fn,
std Map/Set/Range/Slice/Vector/StringView/Buffer methods,
formatter idempotence on the new forms, doc/inspect,
AArch64 emission + clang assembly, the self-host AArch64
stat/fstat/lstat syscall mapping regression, and an
outside-developer trial. Rejections check exact diagnostic
codes. See docs/closure-langtools.md.
"""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = [0]


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def run(cmd, timeout=120, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, **kw)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env.get("PATH", "")
    r = run(["cargo", "build"], cwd=ROOT, env=env, timeout=600)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


TMP = Path(tempfile.mkdtemp(prefix="yev-langtools-", dir=_check_tmp_parent()))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)


def write(name, src):
    p = TMP / name
    p.write_text(src)
    return p


def expect_run(name, src, want):
    p = write(name + ".yev", src)
    exe = TMP / name
    r = run([str(YEVC), "build", str(p), "-o", str(exe)])
    check(r.returncode == 0, f"{name} build: {r.stderr[-2000:]}")
    r = run([str(exe)], timeout=30)
    check(r.returncode == 0, f"{name} exit {r.returncode}: {r.stderr[-1000:]}")
    check(r.stdout == want, f"{name} stdout {r.stdout!r} != {want!r}")
    return p


def expect_reject(name, src, code, fragment):
    p = write(name + ".yev", src)
    r = run([str(YEVC), "check", str(p)])
    check(r.returncode != 0, f"{name} unexpectedly accepted")
    check(code in r.stderr, f"{name} want {code}: {r.stderr[-1000:]}")
    check(fragment in r.stderr,
          f"{name} want fragment {fragment!r}: {r.stderr[-1000:]}")


def fmt_idempotent(name, path):
    r1 = run([str(YEVC), "fmt", str(path)])
    check(r1.returncode == 0, f"fmt {name}: {r1.stderr[-1000:]}")
    p2 = write(name + ".fmt.yev", r1.stdout)
    r2 = run([str(YEVC), "fmt", str(p2)])
    check(r2.returncode == 0, f"fmt2 {name}: {r2.stderr[-1000:]}")
    check(r1.stdout == r2.stdout, f"fmt not idempotent: {name}")


GENERIC_CLASSES = """
abstract class Shape<T> {
    pub label: T,
    pub abstract fn area(self: &Self) -> Int;
}
class Square<T> extends Shape<T> {
    pub side: Int,
    pub override fn area(self: &Self) -> Int { return self.side * self.side; }
}
class Box<T> {
    pub value: T,
    fn make(v: T) -> Box<T> { return Box { value: v }; }
}
class IntBox extends Box<Int> {
    pub extra: Int,
    pub fn total(self: &Self) -> Int { return self.value + self.extra; }
}
fn main() -> Int {
    let a: Box<Int> = Box::make(7);
    println(a.value);
    let b: Box<String> = Box { value: "hi" };
    println(b.value);
    let c: IntBox = IntBox { value: 10, extra: 5 };
    println(c.total());
    let up: Box<Int> = c;
    println(up.value);
    let s: Shape<String> = Square { label: "sq", side: 4 };
    println(s.area());
    println(s.label);
    println(class_name(&s));
    let nested: Box<Box<Int>> = Box::make(Box::make(3));
    println(nested.value.value);
    var xs: List<Box<Int>> = [Box::make(1), Box::make(2)];
    println(xs[1].value);
    return 0;
}
"""

DERIVE_EXTENDED = f"""
import "{ROOT}/std/data.yev";
@derive(Clone, Eq, Debug, Default)
class Animal {{
    pub name: String,
    pub legs: Int = 4,
}}
@derive(Clone, Eq, Debug, Default)
class Dog extends Animal {{
    pub good: Bool = true,
}}
@derive(Clone, Eq, Debug, Default, Serialize, Deserialize)
class Pair<T> {{
    pub first: T,
    pub items: List<Int>,
}}
fn main() -> Int {{
    let d: Dog = Dog {{ name: "rex" }};
    let a: Animal = d.clone();
    println(a.clone().debug());
    println(class_name(&a));
    println(d.eq(&d.clone()));
    let p: Pair<Int> = Pair {{ first: 1, items: [2, 3] }};
    let encoded: Result<Json, String> = p.clone().data_encode();
    let j: Json = match encoded {{
        Ok(v) => v,
        Err(e) => {{ println(e); return 1; }}
    }};
    println(json_stringify(&j));
    let back: Result<Pair<Int>, String> = Pair::data_decode(&j);
    match back {{
        Ok(v) => {{ println(v.first); println(v.items[1]); }},
        Err(e) => {{ println(e); }}
    }};
    println(p.debug());
    return 0;
}}
"""

SUPER_CHAIN = """
class Animal {
    name: String,
    fn new(name: String) -> Animal { return Animal { name: name }; }
    pub fn label(self: &Self) -> String { return self.name.slice(0, self.name.len()); }
}
class Dog extends Animal {
    pub good: Bool,
    fn new(name: String, good: Bool) -> Dog {
        super(name);
        return Dog { good: good };
    }
    pub fn rename(self: &mut Self, name: String) -> Unit { super(name); }
}
class Puppy extends Dog {
    fn new(name: String) -> Puppy {
        super(name, true);
        return Puppy {};
    }
}
class Base<T> {
    pub value: T,
    fn new(v: T) -> Base<T> { return Base { value: v }; }
}
class Sub<T> extends Base<T> {
    fn new(v: T) -> Sub<T> { super(v); return Sub {}; }
}
fn main() -> Int {
    var d: Dog = Dog::new("rex", true);
    println(d.label());
    println(d.good);
    d.rename("max");
    println(d.label());
    let p: Puppy = Puppy::new("pip");
    println(p.label());
    println(p.good);
    let s: Sub<String> = Sub::new("hi");
    println(s.value);
    return 0;
}
"""

OVERLOAD_VARIADIC = """
fn show(x: Int) -> String { return "int"; }
fn show(x: String) -> String { return "str"; }
fn show(x: Int, y: Int) -> String { return "pair"; }
fn show<T>(xs: List<T>) -> String { return "list"; }
fn sum(xs: ...Int) -> Int {
    var total = 0;
    var i = 0;
    while i < xs.len() { total = total + xs[i]; i = i + 1; }
    return total;
}
class Greeter {
    pub name: String,
    pub fn greet(self: &Self, punct: String = "!") -> String {
        return "hi " + self.name.slice(0, self.name.len()) + punct;
    }
    pub fn join(self: &Self, parts: ...String) -> String {
        var out: String = self.name.slice(0, self.name.len());
        var i = 0;
        while i < parts.len() { out = out + " " + parts[i]; i = i + 1; }
        return out;
    }
}
fn main() -> Int {
    println(show(1));
    println(show("a"));
    println(show(1, 2));
    println(show([1, 2]));
    println(sum());
    println(sum(1, 2, 3));
    let xs: List<Int> = [4, 5];
    println(sum(...xs));
    let g: Greeter = Greeter { name: "sam" };
    println(g.greet());
    println(g.greet(punct: "?"));
    println(g.join("a", "b"));
    let parts: List<String> = ["x", "y"];
    println(g.join(...parts));
    return 0;
}
"""

SYNTAX = """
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
pure fn double(x: Int) -> Int { return x * 2; }
inline fn inc(x: Int) -> Int { return x + 1; }
tailrec fn count(n: Int, acc: Int) -> Int {
    if n == 0 { return acc; }
    return count(n - 1, acc + 1);
}
extension Int {
    fn tripled(self: &Self) -> Int { return self * 3; }
}
record Point { x: Int, y: Int }
union Shape { Circle(Int), Empty }
class User {
    pub name: String,
    pub fn greet(self: &Self) -> String { return "hi " + self.name.slice(0, self.name.len()); }
}
fn find(xs: List<Int>) -> Option<Int> {
    guard let first = xs.get(0) else { return Option::None; }
    return Option::Some(first + 1);
}
fn main() -> Int {
    let b: Box<Tag> = Box::make(Tag { text: "t" });
    println(b.label());
    let maybe: ?Int = Option::Some(41);
    println((maybe ?? 0) + 1);
    println(double(21));
    println(inc(1));
    println(count(100000, 0));
    println(14.tripled());
    let p: Point = Point { x: 1, y: 2 };
    println(p.debug());
    println(p.eq(&p.clone()));
    let s: Shape = Shape::Circle(3);
    println(when s { Circle(r) => r * r, Empty => 0 });
    let a: Option<User> = Option::Some(User { name: "sam" });
    let none_user: Option<User> = Option::None;
    println(a?.greet() ?? "none");
    println(none_user?.name ?? "none");
    let base: List<Int> = [2, 3];
    let all: List<Int> = [1, ...base, 4];
    println(all.len());
    println(all[3]);
    fn fact(n: Int) -> Int {
        if n <= 1 { return 1; }
        return n * fact(n - 1);
    }
    println(fact(5));
    println(find([41]) ?? 0);
    println(find([]) ?? 0);
    return 0;
}
"""

OPERATORS_CHAR = """
struct Vec2 { x: Int, y: Int }
impl Vec2 {
    fn add(self: &Self, other: &Vec2) -> Vec2 {
        return Vec2 { x: self.x + other.x, y: self.y + other.y };
    }
    fn neg(self: &Self) -> Vec2 { return Vec2 { x: -self.x, y: -self.y }; }
    fn eq(self: &Self, other: &Vec2) -> Bool {
        return self.x == other.x && self.y == other.y;
    }
    fn get(self: &Self, i: Int) -> Int {
        if i == 0 { return self.x; }
        return self.y;
    }
}
fn main() -> Int {
    let a: Vec2 = Vec2 { x: 1, y: 2 };
    let b: Vec2 = Vec2 { x: 3, y: 4 };
    let c: Vec2 = a + b;
    println(c.x);
    println(c.y);
    println(a == a);
    println(a != b);
    println((-a).x);
    println(c[1]);
    println('a'.is_alphabetic());
    println('ب'.is_alphabetic());
    println('5'.is_digit());
    println('٥'.is_digit());
    println(' '.is_whitespace());
    println('A'.is_uppercase());
    println('a'.to_uppercase());
    println('B'.to_lowercase());
    println('×'.is_alphabetic());
    return 0;
}
"""

GENERIC_TRAIT_METHOD = """
trait Converter<T> { fn convert(self: &Self) -> T; }
struct C { v: Int }
impl Converter<Int> for C {
    fn convert(self: &Self) -> Int { return self.v; }
}
impl C {
    fn wrap<T>(self: &Self, x: T) -> T { return x; }
}
fn use_it<X: Converter<Int>>(x: X) -> Int { return x.convert(); }
class Holder {
    pub v: Int,
    pub fn wrap<T>(self: &Self, x: T) -> T { return x; }
}
fn main() -> Int {
    let c: C = C { v: 7 };
    println(use_it(c));
    println(c.wrap(9));
    println(c.wrap("hi"));
    let h: Holder = Holder { v: 1 };
    println(h.wrap(2));
    return 0;
}
"""

STD_TYPES = f"""
import "{ROOT}/std/collections.yev";
fn main() -> Int {{
    var m: Map<String, Int> = Map::new();
    println(m.put("a", 1));
    let k: String = "a";
    println(m.get(&k) ?? 0);
    println(m.len());
    var s: Set<Int> = Set::new();
    println(s.add(2));
    println(s.add(2));
    println(s.contains(&2));
    let r: Range = Range::new(2, 5);
    println(r.len());
    println(r.contains(4));
    let sl: Slice<Int> = Slice::of([10, 20, 30, 40], 1, 2);
    println(sl.get(1) ?? 0);
    var v: Vector<Int> = Vector::new();
    v.push(9);
    println(v.get(0) ?? 0);
    let sv: StringView = StringView::of("hello", 1, 3);
    println(sv.to_string());
    var b: Buffer = Buffer::new();
    b.push(300);
    println(b.get(0) ?? 0);
    return 0;
}}
"""

OUTSIDE_TRIAL = """
// Outside-developer trial: a small inventory service using
// only the documented surface of this track.
@derive(Clone, Eq, Debug, Default)
class Item<T> {
    pub sku: String,
    pub payload: T,
    pub count: Int = 0,
    fn new(sku: String, payload: T) -> Item<T> {
        return Item { sku: sku, payload: payload };
    }
    pub fn restock(self: &mut Self, by: Int = 1) -> Unit {
        self.count = self.count + by;
    }
}
class PricedItem extends Item<Int> {
    pub cents: Int,
    fn new(sku: String, cents: Int) -> PricedItem {
        super(sku, cents);
        return PricedItem { cents: cents };
    }
    pub fn total_cents(self: &Self) -> Int {
        return self.cents * self.count;
    }
}
fn describe(x: Int) -> String { return "int item"; }
fn describe(x: String) -> String { return "text item"; }
fn total(xs: ...Int) -> Int {
    var t = 0;
    var i = 0;
    while i < xs.len() { t = t + xs[i]; i = i + 1; }
    return t;
}
fn main() -> Int {
    var item: PricedItem = PricedItem::new("A-1", 250);
    item.restock();
    item.restock(by: 3);
    println(item.debug());
    println(item.total_cents());
    let up: Item<Int> = item;
    println(class_name(&up));
    println(describe(1));
    println(describe("x"));
    println(total(1, 2, 3));
    let maybe: ?PricedItem = Option::None;
    println(maybe?.sku ?? "missing");
    return 0;
}
"""


def main():
    ensure_yevc()
    paths = {}
    paths["generic"] = expect_run(
        "generic_classes", GENERIC_CLASSES,
        "7\nhi\n15\n10\n16\nsq\nSquare<String>\n3\n2\n")
    paths["derive"] = expect_run(
        "derive_extended", DERIVE_EXTENDED,
        'Dog { name: rex, legs: 4, good: true }\nDog\ntrue\n'
        '{"first":1,"items":[2,3]}\n1\n3\n'
        'Pair<Int> { first: 1, items: [2, 3] }\n')
    paths["super"] = expect_run(
        "super_chain", SUPER_CHAIN,
        "rex\ntrue\nmax\npip\ntrue\nhi\n")
    paths["overload"] = expect_run(
        "overload_variadic", OVERLOAD_VARIADIC,
        "int\nstr\npair\nlist\n0\n6\n9\nhi sam!\nhi sam?\n"
        "sam a b\nsam x y\n")
    paths["syntax"] = expect_run(
        "syntax_batch", SYNTAX,
        "t\n42\n42\n2\n100000\n42\n"
        "Point { x: 1, y: 2 }\ntrue\n9\nhi sam\nnone\n4\n4\n120\n42\n0\n")
    paths["operators"] = expect_run(
        "operators_char", OPERATORS_CHAR,
        "4\n6\ntrue\ntrue\n-1\n6\ntrue\ntrue\ntrue\ntrue\n"
        "true\ntrue\nA\nb\nfalse\n")
    paths["gtrait"] = expect_run(
        "generic_trait_method", GENERIC_TRAIT_METHOD, "7\n9\nhi\n2\n")
    paths["stdtypes"] = expect_run(
        "std_types", STD_TYPES,
        "true\n1\n1\ntrue\nfalse\ntrue\n3\ntrue\n30\n9\nell\n44\n")
    paths["trial"] = expect_run(
        "outside_trial", OUTSIDE_TRIAL,
        'Item<Int> { sku: A-1, payload: 250, count: 4 }\n'
        "1000\nPricedItem\nint item\ntext item\n6\nmissing\n")

    # Rejections: exact codes.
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
    expect_reject("ambiguous_overload", """
fn f(x: Int) -> Int { return 1; }
fn f(x: Int) -> Int { return 2; }
fn main() -> Int { return f(1); }
""", "E101", "duplicate overload")
    expect_reject("variadic_not_last", """
fn f(xs: ...Int, y: Int) -> Int { return y; }
fn main() -> Int { return f(1); }
""", "E002", "variadic")

    # Formatter idempotence on every new form above.
    for name, path in paths.items():
        fmt_idempotent(name, path)

    # doc / inspect see generic classes.
    r = run([str(YEVC), "doc", str(paths["generic"])], timeout=60)
    check(r.returncode == 0, f"doc: {r.stderr[-1000:]}")
    check("Box" in r.stdout, "doc mentions Box")
    r = run([str(YEVC), "inspect", str(paths["generic"])], timeout=60)
    check(r.returncode == 0, f"inspect: {r.stderr[-1000:]}")

    # AArch64 emission + assembly (execution needs a device).
    r = run([str(YEVC), "emit-asm-aarch64", str(paths["generic"])],
            timeout=60)
    check(r.returncode == 0, f"aarch64 emit: {r.stderr[-1000:]}")
    asm = write("generic.s", r.stdout)
    clang = shutil.which("clang")
    if clang:
        r = run([clang, "--target=aarch64-linux-gnu", "-c", str(asm),
                 "-o", str(TMP / "generic.o")], timeout=60)
        check(r.returncode == 0, f"aarch64 assemble: {r.stderr[-1000:]}")

    # Self-host AArch64 stat/fstat/lstat mapping regression:
    # build the self compiler, emit AArch64 for io_stat /
    # io_copy_file / io_watch programs, assemble, and run
    # the x86-64 self-compiled program differentially.
    selfcomp = TMP / "selfcomp"
    r = run([str(YEVC), "build", str(ROOT / "selfhost" / "compiler.yev"),
             "-o", str(selfcomp)], timeout=300)
    check(r.returncode == 0, f"selfcomp build: {r.stderr[-1000:]}")
    stat_src = write("statprog.yev", f"""
fn main() -> Int {{
    let path: String = "{TMP}/statprog.yev";
    let fields = io_stat(&path, true);
    println(fields[0]);
    println(fields[1]);
    println(fields[2] > 0);
    let fields2 = io_stat(&path, false);
    println(fields2[0]);
    let copy: String = "{TMP}/statprog-copy.yev";
    println(io_copy_file(&path, &copy));
    println(io_chmod(&copy, 420));
    let w: Int = io_watch_open(&path);
    println(w >= 0);
    println(io_watch_close(w));
    return 0;
}}
""")
    want = "0\n0\ntrue\n0\n0\n0\ntrue\ntrue\n"
    exe = TMP / "statprog"
    r = run([str(YEVC), "build", str(stat_src), "-o", str(exe)])
    check(r.returncode == 0, f"stat stage0 build: {r.stderr[-1000:]}")
    r = run([str(exe)], timeout=30)
    check(r.stdout == want, f"stat stage0 stdout {r.stdout!r}")
    asm64 = TMP / "statprog64.s"
    r = run([str(selfcomp), "--aarch64", str(stat_src), str(asm64)],
            timeout=120)
    check(r.returncode == 0,
          f"self aarch64 stat emit: {r.stderr[-1000:]}")
    text = asm64.read_text()
    for nr in ("#79", "#80", "#46", "#52", "#53", "#26", "#27"):
        check(f"mov x8, {nr}" in text, f"aarch64 syscall {nr} mapped")
    check("cbnz x0, .+12" in text, "st_mode fixup present")
    if clang:
        r = run([clang, "--target=aarch64-linux-gnu", "-c", str(asm64),
                 "-o", str(TMP / "statprog64.o")], timeout=60)
        check(r.returncode == 0,
              f"self aarch64 assemble: {r.stderr[-1000:]}")
    asmx = TMP / "statprogx.s"
    r = run([str(selfcomp), str(stat_src), str(asmx)], timeout=120)
    check(r.returncode == 0, f"self x86 emit: {r.stderr[-1000:]}")
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc:
        exe2 = TMP / "statprog-self"
        r = run([cc, "-nostdlib", "-static", str(asmx), "-o", str(exe2)],
                timeout=60)
        check(r.returncode == 0, f"self x86 link: {r.stderr[-1000:]}")
        r = run([str(exe2)], timeout=30)
        check(r.stdout == want,
              f"stat self stdout {r.stdout!r} != {want!r}")

    print(f"CLOSURE LANGTOOLS CHECKS PASSED: {CHECKS[0]}")


if __name__ == "__main__":
    main()
