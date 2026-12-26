#!/usr/bin/env python3
"""Closure stage 1 langtools remainders (track 2) check.

Verifies by running real programs: deep-clone index/field
reads (gmap_get<String, Any> heap-corruption regression),
@derive on generic structs/enums/records incl.
Serialize/Deserialize, multiple bounds, covariant returns,
method/associated overloading + overloaded fn values +
class-body overloading, RAII destructors, lazy fields,
static fields, companion objects, associated types,
Array<T,N>, boxed dyn Trait, Int128/UInt128/Float16,
rich imports (alias/grouped/re-export/conditional),
generic-method explicit type arguments + expected-return
inference, full-UCD Char tables, LSP range formatting and
cross-file rename/references, formatter idempotence,
AArch64 emission + clang assembly, Stage 0 vs self-host
differential (self-host parser/checker must reject the new
syntax with a clear diagnostic, never silently miscompile),
and an outside-developer trial. See
docs/closure-langtools2.md.
"""
import atexit
import json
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
TMP = Path(tempfile.mkdtemp(prefix="yev-langtools2-", dir=_check_tmp_parent()))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)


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


def write(name, src):
    p = TMP / name
    p.parent.mkdir(parents=True, exist_ok=True)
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


GMAP = f"""
import "{ROOT}/std/core.yev";
import "{ROOT}/std/collections.yev";
fn main() -> Int {{
    var m = gmap_new::<String, Any>();
    gmap_put(&mut m, "k", any_string(&"hello world long"));
    var i = 0;
    while i < 20 {{
        let v = gmap_get::<String, Any>(&m, &"k");
        match v {{
            Some(a) => {{ println(any_kind(&a)); }},
            None => {{ println(-1); }}
        }};
        i += 1;
    }}
    println("done");
    return 0;
}}
"""

GENERIC_DERIVE = f"""
import "{ROOT}/std/data.yev";
@derive(Clone, Eq, Debug, Default)
struct Pair<T> {{ a: T, b: String, }}
@derive(Clone, Eq, Debug, Default, Serialize, Deserialize)
enum Wrap<T> {{ Empty, Full(T) }}
@derive(Clone, Debug)
record Rec<T> {{ v: T, }}
fn main() -> Int {{
    let p: Pair<String> = Pair {{ a: "hello world long", b: "x" }};
    let q = p.clone();
    println(q.a);
    println(p.eq(&q));
    println(p.debug());
    let d: Pair<Int> = Pair::default();
    println(d.a);
    let w: Wrap<String> = Wrap::Full("wrapped long string");
    println(w.clone().eq(&w));
    println(w.debug());
    let e: Wrap<Int> = Wrap::default();
    println(e.debug());
    match serialize(Wrap::Full(42), &"json") {{
        Ok(s) => {{ println(s); }},
        Err(e2) => {{ println(e2); }}
    }};
    match deserialize::<Wrap<Int>>(&"{{\\"Full\\": 7}}", &"json") {{
        Ok(v) => {{ println(v.debug()); }},
        Err(e2) => {{ println(e2); }}
    }};
    let r: Rec<Int> = Rec {{ v: 7 }};
    println(r.clone().debug());
    return 0;
}}
"""

BOUNDS_COVARIANT_OVERLOAD = """
trait A { fn a(self: &Self) -> Int; }
trait B { fn b(self: &Self) -> Int; }
struct S { v: Int, }
impl A for S { fn a(self: &Self) -> Int { return self.v; } }
impl B for S { fn b(self: &Self) -> Int { return self.v * 2; } }
fn both<T: A + B>(x: &T) -> Int { return x.a() + x.b(); }
fn both2<T>(x: &T) -> Int where T: A, T: B { return x.a() + x.b(); }
class Base { pub fn make(self: &Self) -> Base { return Base {}; } pub fn tag(self: &Self) -> Int { return 1; } }
class Sub extends Base {
    pub override fn make(self: &Self) -> Sub { return Sub {}; }
    pub override fn tag(self: &Self) -> Int { return 2; }
}
struct Calc { v: Int, }
impl Calc {
    fn f(self: &Self, x: Int) -> Int { return self.v + x; }
    fn f(self: &Self, x: String) -> Int { return self.v + x.len(); }
    fn make(x: Int) -> Int { return x; }
    fn make(x: String) -> Int { return x.len(); }
}
class Greeter {
    fn f(self: &Self, x: Int) -> Int { return x; }
    fn f(self: &Self, x: String) -> Int { return x.len(); }
}
fn pick(x: Int) -> Int { return x + 1; }
fn pick(x: String) -> Int { return x.len(); }
fn main() -> Int {
    let s = S { v: 10 };
    println(both(&s));
    println(both2(&s));
    let up: Base = Sub {};
    println(up.make().tag());
    let sub = Sub {};
    println(sub.make().tag());
    let c = Calc { v: 10 };
    println(c.f(3));
    println(c.f("hello"));
    println(Calc::make(7));
    println(Calc::make("abcd"));
    let g = Greeter {};
    println(g.f(3));
    println(g.f("hi"));
    let h: fn(Int) -> Int = pick;
    let k: fn(String) -> Int = pick;
    println(h(41));
    println(k("hello"));
    return 0;
}
"""

RAII = """
struct R { x: Int }
impl R { fn drop(self: &mut Self) -> Unit { println(self.x); } }
struct Outer { a: R, b: R }
fn take(r: R) -> Int { return r.x; }
fn main() -> Int {
    let r = R { x: 1 };
    println(r.x);
    let o = Outer { a: R { x: 2 }, b: R { x: 3 } };
    println(o.a.x);
    var xs: List<R> = [R { x: 4 }, R { x: 5 }];
    println(xs.len());
    let moved = R { x: 6 };
    println(take(moved));
    var re = R { x: 7 };
    re = R { x: 8 };
    println(re.x);
    return 0;
}
"""

LAZY_STATIC_COMPANION = """
fn compute() -> Int {
    println("computing");
    return 40;
}
class C {
    pub lazy val: Int = compute() + 2,
    pub lazy name: String = "hello world long",
    pub static count: Int = 10,
    pub fn bump(self: &mut Self) -> Int {
        C::count += 1;
        return C::count;
    }
}
struct S {
    lazy v: Int = compute(),
    x: Int,
}
companion S {
    static total: Int = 5;
    fn make(x: Int) -> S { return S { x: x }; }
}
fn main() -> Int {
    var c = C {};
    println(c.val);
    println(c.val);
    println(c.name);
    println(C::count);
    println(c.bump());
    C::count = 100;
    println(C::count);
    let s = S::make(3);
    println(s.x);
    println(s.v);
    println(s.v);
    println(S::total);
    S::total += 2;
    println(S::total);
    return 0;
}
"""

ASSOC = """
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct Counter { n: Int, }
impl Iter for Counter {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Int> {
        if self.n >= 3 { return Option::None; }
        self.n += 1;
        return Option::Some(self.n);
    }
}
fn first<T: Iter>(it: &mut T) -> Option<T::Item> {
    return it.next();
}
fn main() -> Int {
    var c = Counter { n: 0 };
    let a = match first(&mut c) { Some(v) => v, None => 0, };
    println(a);
    let b = match c.next() { Some(v) => v, None => 0, };
    println(b);
    let x: Counter::Item = 42;
    println(x);
    return 0;
}
"""

ARRAY_DYN = """
trait Shape {
    fn area(self: &Self) -> Int;
    fn name(self: &Self) -> String;
}
struct Square { side: Int, }
impl Shape for Square {
    fn area(self: &Self) -> Int { return self.side * self.side; }
    fn name(self: &Self) -> String { return "square"; }
}
struct Rect { w: Int, h: Int, }
impl Shape for Rect {
    fn area(self: &Self) -> Int { return self.w * self.h; }
    fn name(self: &Self) -> String { return "rect"; }
}
fn sum(a: &Array<Int, 3>) -> Int { return a[0] + a[1] + a[2]; }
fn describe(s: &dyn Shape) -> Int {
    println(s.name());
    return s.area();
}
fn main() -> Int {
    var a: Array<Int, 3> = [10, 20, 12];
    println(sum(&a));
    println(a.len());
    a[1] = 30;
    println(a[1]);
    var total = 0;
    for x in a { total += x; }
    println(total);
    let shapes: List<dyn Shape> = [Square { side: 3 }, Rect { w: 4, h: 5 }];
    var area = 0;
    var i = 0;
    while i < shapes.len() { area += shapes[i].area(); i += 1; }
    println(area);
    let one: dyn Shape = Square { side: 2 };
    println(describe(&one));
    return 0;
}
"""

NUMERIC = """
fn main() -> Int {
    let a: Int128 = 170141183460469231731687303715884105727i128;
    println(a);
    println(a - 1i128);
    let b: Int128 = 12345678901234567890i128;
    println(b * 987654321i128);
    println(b / 1000000i128);
    println(b % 1000000i128);
    println(-b);
    println(b > 100i128);
    println(toInt128(-5));
    let u: UInt128 = 340282366920938463463374607431768211455u128;
    println(u);
    println(u - 1u128);
    let h: Float16 = 1.5f16;
    println(h);
    println(h + 2.25f16);
    println(h * 3.0f16);
    println(toFloat(h));
    println(toFloat16(0.1));
    println(65504.0f16);
    println(toFloat16(70000.0));
    println(1i128 << 100i128);
    println(-16i128 >> 2i128);
    println(255u128 >> 4u128);
    return 0;
}
"""

CHAR_UCD = """
fn main() -> Int {
    println('a'.is_alphabetic());
    println('5'.is_digit());
    println('\\u{665}'.is_digit());
    println('\\u{B2}'.is_numeric());
    println('\\u{B2}'.is_digit());
    println(' '.is_whitespace());
    println('\\u{A0}'.is_whitespace());
    println('\\u{3A9}'.is_uppercase());
    println('\\u{3C9}'.is_lowercase());
    println('\\u{3C9}'.to_uppercase());
    println('\\u{3A9}'.to_lowercase());
    println('\\u{DF}'.to_uppercase());
    println('\\u{FB00}'.is_alphabetic());
    println('\\u{AB70}'.is_alphabetic());
    println('\\u{AB70}'.to_uppercase());
    println('\\u{4E2D}'.is_alphanumeric());
    println('!'.is_alphanumeric());
    return 0;
}
"""

GMETHOD = f"""
import "{ROOT}/std/core.yev";
struct S {{ v: Int, }}
impl S {{
    fn get<T>(self: &Self, x: T) -> T {{ return x; }}
    fn make<T>(self: &Self) -> List<T> {{ return []; }}
}}
fn main() -> Int {{
    let s = S {{ v: 1 }};
    println(s.get::<String>("hi"));
    let xs: List<Int> = s.make();
    println(xs.len());
    let ys = s.make::<String>();
    println(ys.len());
    return 0;
}}
"""

OUTSIDE = """
// Outside-developer trial: a small inventory program using
// only the documented surface of this track.
trait Priced {
    type Currency;
    fn price(self: &Self) -> Int;
}
struct Book { title: String, cents: Int, }
impl Priced for Book {
    type Currency = String;
    fn price(self: &Self) -> Int { return self.cents; }
}
struct Game { cents: Int, }
impl Priced for Game {
    type Currency = String;
    fn price(self: &Self) -> Int { return self.cents; }
}
class Shop {
    pub static sold: Int = 0,
    pub lazy headline: String = "hello world long",
    pub fn sell(self: &mut Self, cents: Int) -> Int {
        Shop::sold += 1;
        return cents;
    }
}
fn main() -> Int {
    var shop = Shop {};
    let items: List<dyn Priced> = [Book { title: "t", cents: 1200 }, Game { cents: 3000 }];
    var total: Int128 = 0i128;
    var i = 0;
    while i < items.len() {
        total += toInt128(shop.sell(items[i].price()));
        i += 1;
    }
    println(shop.headline);
    println(total);
    println(Shop::sold);
    let fees: Array<Float16, 2> = [1.5f16, 2.25f16];
    println(fees[0] + fees[1]);
    return 0;
}
"""


def lsp_checks():
    ws = TMP / "lspws"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "lib.yev").write_text("fn greet() -> Int { return 42; }\n")
    main_src = ('import "lib.yev";\nfn main() -> Int {\n'
                "    println( greet() );\n    return 0;\n}\n")
    (ws / "main.yev").write_text(main_src)
    proc = subprocess.Popen([str(YEVC), "lsp"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE)

    def send(obj):
        data = json.dumps(obj).encode()
        proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        proc.stdin.flush()

    def read_msg():
        headers = {}
        while True:
            line = proc.stdout.readline()
            if not line:
                fail("lsp EOF")
            if line in (b"\r\n", b"\n"):
                break
            k, v = line.decode().split(":", 1)
            headers[k.strip().lower()] = v.strip()
        return json.loads(proc.stdout.read(int(headers["content-length"])))

    def req(rid, method, params):
        send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            m = read_msg()
            if m.get("id") == rid:
                return m

    uri = (ws / "main.yev").as_uri()
    liburi = (ws / "lib.yev").as_uri()
    r = req(1, "initialize",
            {"workspaceFolders": [{"uri": ws.as_uri(), "name": "ws"}]})
    caps = r["result"]["capabilities"]
    check(caps.get("documentRangeFormattingProvider") is True,
          "lsp range formatting capability")
    check(caps.get("documentFormattingProvider") is True,
          "lsp formatting capability")
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    send({"jsonrpc": "2.0", "method": "textDocument/didOpen",
          "params": {"textDocument": {"uri": uri, "languageId": "yev",
                                      "version": 1, "text": main_src}}})
    r = req(2, "textDocument/rename",
            {"textDocument": {"uri": uri},
             "position": {"line": 2, "character": 13}, "newName": "salute"})
    changes = r.get("result", {}).get("changes", {})
    check(liburi in changes and uri in changes,
          f"lsp cross-file rename changes {changes}")
    check(changes[liburi][0]["newText"] == "salute", "lsp rename lib edit")
    check(changes[uri][0]["newText"] == "salute", "lsp rename main edit")
    r = req(3, "textDocument/references",
            {"textDocument": {"uri": uri},
             "position": {"line": 2, "character": 13},
             "context": {"includeDeclaration": True}})
    refs = r.get("result") or []
    check({x["uri"] for x in refs} == {liburi, uri},
          f"lsp cross-file references {refs}")
    # Range formatting on a document whose formatted form
    # keeps the line count: only the selected line is edited.
    fmt_src = "fn main() -> Int {\n    println( 1 );\n    return 0;\n}\n"
    fmt_uri = (ws / "fmt.yev").as_uri()
    (ws / "fmt.yev").write_text(fmt_src)
    send({"jsonrpc": "2.0", "method": "textDocument/didOpen",
          "params": {"textDocument": {"uri": fmt_uri, "languageId": "yev",
                                      "version": 1, "text": fmt_src}}})
    r = req(4, "textDocument/rangeFormatting",
            {"textDocument": {"uri": fmt_uri},
             "range": {"start": {"line": 1, "character": 0},
                       "end": {"line": 1, "character": 16}},
             "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    check(len(edits) == 1 and edits[0]["range"]["start"]["line"] == 1
          and edits[0]["range"]["end"]["line"] == 1
          and edits[0]["newText"] == "    println(1);",
          f"lsp range formatting {edits}")
    req(5, "shutdown", {})
    send({"jsonrpc": "2.0", "method": "exit"})
    check(proc.wait(timeout=10) == 0, "lsp exit code")


def main():
    ensure_yevc()
    paths = []
    paths.append(expect_run("gmap", GMAP, "5\n" * 20 + "done\n"))
    paths.append(expect_run(
        "generic_derive", GENERIC_DERIVE,
        "hello world long\ntrue\nPair<String> { a: hello world long, b: x }\n"
        "0\ntrue\nFull(wrapped long string)\nWrap<Int>::Empty\n"
        "{\"Full\":42}\nFull(7)\nRec<Int> { v: 7 }\n"))
    paths.append(expect_run(
        "bounds_covariant_overload", BOUNDS_COVARIANT_OVERLOAD,
        "30\n30\n2\n2\n13\n15\n7\n4\n3\n2\n42\n5\n"))
    paths.append(expect_run(
        "raii", RAII, "1\n2\n2\n6\n6\n7\n8\n8\n5\n4\n3\n2\n1\n"))
    paths.append(expect_run(
        "lazy_static_companion", LAZY_STATIC_COMPANION,
        "computing\n42\n42\nhello world long\n10\n11\n100\n3\n"
        "computing\n40\n40\n5\n7\n"))
    paths.append(expect_run("assoc", ASSOC, "1\n2\n42\n"))
    paths.append(expect_run(
        "array_dyn", ARRAY_DYN, "42\n3\n30\n52\n29\nsquare\n4\n"))
    paths.append(expect_run(
        "numeric", NUMERIC,
        "170141183460469231731687303715884105727\n"
        "170141183460469231731687303715884105726\n"
        "12193263112482853211126352690\n12345678901234\n567890\n"
        "-12345678901234567890\ntrue\n-5\n"
        "340282366920938463463374607431768211455\n"
        "340282366920938463463374607431768211454\n"
        "1.5\n3.75\n4.5\n1.5\n0.099976\n65504\ninf\n"
        "1267650600228229401496703205376\n-4\n15\n"))
    paths.append(expect_run(
        "char_ucd", CHAR_UCD,
        "true\ntrue\ntrue\ntrue\nfalse\ntrue\ntrue\ntrue\ntrue\n"
        "\u03a9\n\u03c9\n\u00df\ntrue\ntrue\n\u13a0\ntrue\nfalse\n"))
    paths.append(expect_run("gmethod", GMETHOD, "hi\n0\n0\n"))
    paths.append(expect_run(
        "outside", OUTSIDE, "hello world long\n4200\n2\n3.75\n"))

    # Rich imports need a small module tree.
    write("imp/lib.yev",
          "struct Point { x: Int, y: Int, }\n"
          "fn helper(v: Int) -> Int { return v * 2; }\n"
          "fn make(x: Int) -> Point { return Point { x: helper(x), y: 1 }; }\n"
          "fn secret() -> Int { return 99; }\n")
    write("imp/re.yev", 'pub import "lib.yev";\n')
    imp = expect_run("rich_import", f"""
import "imp/lib.yev" as geo;
import "{ROOT}/std/core.yev" {{ any_int, any_kind as kind_of }};
import "imp/missing.yev" if windows;
import "imp/re.yev" if linux;
fn main() -> Int {{
    let p: geo::Point = geo::make(10);
    println(p.x);
    println(kind_of(&any_int(7)));
    println(secret());
    return 0;
}}
""", "20\n2\n99\n")
    paths.append(imp)

    # Rejections: exact codes/fragments.
    expect_reject("reject_array_len",
                  "fn main() -> Int { let a: Array<Int, 3> = [1, 2]; "
                  "println(a.len()); return 0; }",
                  "E102", "Array")
    expect_reject("reject_explicit_drop",
                  "struct R { x: Int }\n"
                  "impl R { fn drop(self: &mut Self) -> Unit { } }\n"
                  "fn main() -> Int { let r = R { x: 1 }; r.drop(); return 0; }",
                  "E102", "destructor")
    expect_reject("reject_dyn_by_value",
                  "trait T { fn f(self: Self) -> Int; }\n"
                  "struct S { v: Int, }\n"
                  "impl T for S { fn f(self: Self) -> Int { return self.v; } }\n"
                  "fn main() -> Int { let d: dyn T = S { v: 1 }; "
                  "println(d.f()); return 0; }",
                  "E205", "dyn")
    expect_reject("reject_assoc_missing",
                  "trait I { type Item; fn n(self: &Self) -> Int; }\n"
                  "struct S { v: Int, }\n"
                  "impl I for S { fn n(self: &Self) -> Int { return 1; } }\n"
                  "fn main() -> Int { return 0; }",
                  "E102", "Item")
    expect_reject("reject_overload_dup",
                  "struct S { v: Int, }\n"
                  "impl S { fn f(self: &Self, x: Int) -> Int { return x; } "
                  "fn f(self: &Self, x: Int) -> Int { return x + 1; } }\n"
                  "fn main() -> Int { return 0; }",
                  "E101", "overload")
    expect_reject("reject_import_name",
                  f'import "{ROOT}/std/core.yev" {{ no_such_name }};\n'
                  "fn main() -> Int { return 0; }",
                  "E101", "no_such_name")
    expect_reject("reject_i128_literal",
                  "fn main() -> Int { println(340282366920938463463374607431768211456u128); return 0; }",
                  "E001", "UInt128")

    for i, p in enumerate(paths):
        fmt_idempotent(f"fmt{i}", p)

    # AArch64 emission + assembly of a representative program.
    r = run([str(YEVC), "emit-asm-aarch64", str(paths[7])])
    check(r.returncode == 0, f"aarch64 emit: {r.stderr[-1000:]}")
    check("_start" in r.stdout, "aarch64 asm has _start")
    clang = shutil.which("clang")
    if clang:
        asm = write("numeric_aarch64.s", r.stdout)
        r = run([clang, "--target=aarch64-linux-gnu", "-c", str(asm),
                 "-o", str(TMP / "numeric_aarch64.o")], timeout=60)
        check(r.returncode == 0, f"aarch64 assemble: {r.stderr[-1000:]}")

    lsp_checks()

    # Stage 0 vs self-host differential: the self-host
    # parser/checker do not implement this track's syntax
    # yet; they must reject it with a clear diagnostic
    # (never accept and miscompile). Programs Stage 0
    # accepts are fed to both; self-host must fail loudly.
    for tool in ("parser", "checker"):
        exe = TMP / f"sh_{tool}"
        r = run([str(YEVC), "build", str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)], timeout=300)
        check(r.returncode == 0, f"selfhost {tool} build: {r.stderr[-1000:]}")
        for name, src in (("lazy", LAZY_STATIC_COMPANION),
                          ("assoc", ASSOC),
                          ("array_dyn", ARRAY_DYN),
                          ("numeric", NUMERIC)):
            p = write(f"sh_{name}.yev", src)
            r = run([str(exe), str(p)], timeout=60)
            check(r.returncode != 0,
                  f"selfhost {tool} silently accepted {name}")
            check("error" in (r.stderr + r.stdout).lower(),
                  f"selfhost {tool} {name} diagnostic: {r.stderr[-500:]}")

    print(f"CLOSURE LANGTOOLS2 CHECKS PASSED: {CHECKS[0]}")


if __name__ == "__main__":
    main()
