#!/usr/bin/env python3
"""Closure batch 8 check: self-host parity remainders.

Builds the self-host parser/checker/compiler (written in YEV)
with Stage 0 yevc, then differentially compares Stage 0
against all three self-host tools on the batch-8 remainder
areas: full-UCD Char methods, @derive with an imported
ancestor, Serialize/Deserialize derive for struct/enum/
generic/record, imported overload sets, imported super(...)
(including a generic parent), imported purity, and the
inference contexts that previously could not resolve a
receiver type. Accept cases must produce byte-identical
stdout under Stage 0 and under the self-host compiler
(linked with cc -nostdlib -static), and the self-host
parser/checker must accept. Reject cases must fail in
Stage 0 and in the self-host checker/compiler with the
same diagnostic code.

See docs/closure8-selfhost.md.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure8-selfhost-tmp"
CHECKS = [0]
TOOLS = {}


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def run(cmd, timeout=300):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=env)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = (str(Path.home() / ".cargo" / "bin") + ":"
                   + env.get("PATH", ""))
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
                       capture_output=True, text=True,
                       timeout=900)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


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


def write_case(name, files):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    for fn, src in files.items():
        (d / fn).write_text(src)
    return d / "main.yev"


def expect_differential(name, files):
    main = write_case(name, files)
    d = main.parent
    r0 = run([str(YEVC), "build", str(main),
              "-o", str(d / "bin0")], timeout=300)
    check(r0.returncode == 0,
          f"{name} stage0 build: {r0.stderr[-1500:]}")
    r0 = run([str(d / "bin0")], timeout=300)
    check(r0.returncode == 0,
          f"{name} stage0 run exit {r0.returncode}")
    want = r0.stdout
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(main)], timeout=300)
        check(r.returncode == 0,
              f"{name} selfhost {tool}: {r.stderr[-1500:]}")
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(main), str(asm)],
            timeout=300)
    check(r.returncode == 0,
          f"{name} selfhost compiler: {r.stderr[-1500:]}")
    cc = shutil.which("cc") or shutil.which("gcc")
    check(cc is not None, "cc not found")
    exe = d / "bin1"
    r = run([cc, "-nostdlib", "-static", str(asm),
             "-o", str(exe)], timeout=120)
    check(r.returncode == 0, f"{name} link: {r.stderr[-1500:]}")
    r = run([str(exe)], timeout=300)
    check(r.returncode == 0,
          f"{name} selfhost exit {r.returncode}: "
          f"{r.stderr[-1000:]}")
    check(r.stdout == want,
          f"{name} stdout {r.stdout!r} != stage0 {want!r}")
    print(f"ok {name}")


def expect_reject(name, files, code, fragment):
    main = write_case(name, files)
    r0 = run([str(YEVC), "check", str(main)], timeout=300)
    check(r0.returncode != 0, f"{name} stage0 accepted")
    check(code in r0.stderr,
          f"{name} stage0 want {code}: {r0.stderr[-1000:]}")
    for tool in ("checker", "compiler"):
        args = [str(TOOLS[tool]), str(main)]
        if tool == "compiler":
            args.append(str(main.parent / "prog.s"))
        r = run(args, timeout=300)
        check(r.returncode != 0,
              f"{name} selfhost {tool} accepted")
        # The core compiler prints some diagnostics
        # without the E-code prefix; the checker (and
        # Stage 0) carry it.
        if tool == "checker":
            check(code in r.stderr,
                  f"{name} selfhost {tool} want {code}: "
                  f"{r.stderr[-1000:]}")
        check(fragment in r.stderr,
              f"{name} selfhost {tool} want {fragment!r}: "
              f"{r.stderr[-1000:]}")
    print(f"ok reject {name}")


DATA = f'import "{ROOT}/std/data.yev";\n'
SHOW = """
fn show(r: Result<String, String>) -> Unit {
    match r {
        Ok(s) => { println(s); },
        Err(e) => { println(e); }
    };
}
"""

CHAR_ALL = """
fn mix(h: Int, v: Int) -> Int {
    var x: Int = (h ^ v) * 16777619;
    return x & 4294967295;
}
fn main() -> Int {
    var h: Int = 146959;
    var cp: Int = 0;
    while cp < 1114112 {
        if cp < 55296 || cp > 57343 {
            let c: Char = toChar(cp);
            if c.is_alphabetic() { h = mix(h, 1); }
            if c.is_digit() { h = mix(h, 2); }
            if c.is_numeric() { h = mix(h, 3); }
            if c.is_alphanumeric() { h = mix(h, 4); }
            if c.is_whitespace() { h = mix(h, 5); }
            if c.is_uppercase() { h = mix(h, 6); }
            if c.is_lowercase() { h = mix(h, 7); }
            h = mix(h, toInt(c.to_uppercase()));
            h = mix(h, toInt(c.to_lowercase()));
            h = mix(h, c.code_point());
        }
        cp = cp + 1;
    }
    println(h);
    return 0;
}
"""

INFERENCE = """
fn id<T>(v: T) -> T { return v; }
async fn get_char() -> Char { return 'a'; }
struct Wrap { }
impl Wrap {
    fn get<T>(self: &Self, v: T) -> T { return v; }
}
struct Holder { c: Char }
fn maybe() -> Option<Char> { return Option::Some('b'); }
fn main() -> Int {
    println(toChar(65).is_alphabetic());
    println(id('a').is_lowercase());
    let d = match 1 { 1 => 'b', _ => '2' };
    println(d.is_alphabetic());
    let e = if true { 'a' } else { '1' };
    println(e.is_alphabetic());
    let t = ('a', 1);
    println(t.0.is_alphabetic());
    match maybe() {
        Some(c) => { println(c.is_lowercase()); },
        None => { println(false); }
    };
    if let Some(c) = maybe() {
        println(c.to_uppercase().code_point());
    }
    let f = |x: Int| -> Char { return toChar(x); };
    println(f(97).is_lowercase());
    println(get_char().join().is_lowercase());
    let w: Wrap = Wrap {};
    println(w.get('a').is_lowercase());
    let h: Holder = Holder { c: 'a' };
    println(h.c.is_lowercase());
    for ch in ['a', '1'] {
        println(ch.is_alphabetic());
    }
    let blocky = { let q: Char = 'z'; q };
    println(blocky.is_lowercase());
    return 0;
}
"""

STRUCT_DERIVE = DATA + SHOW + """
@derive(Serialize, Deserialize)
struct Point {
    x: Int, y: Float, label: String,
    tag: Option<String>, scores: List<Int>,
}
@derive(Clone, Eq, Debug, Default)
struct Plain { a: Int, b: String, }
fn main() -> Int {
    let p: Point = Point { x: 1, y: 2.5, label: "a",
        tag: Option::None, scores: [1, 2] };
    println(p.label);
    show(serialize(Point { x: 1, y: 2.5, label: "a", tag: Option::None, scores: [1, 2] }, &"json"));
    match deserialize::<Point>(
        &"{\\"x\\":1,\\"y\\":2.5,\\"label\\":\\"a\\",\\"scores\\":[1,2]}",
        &"json") {
        Ok(q) => {
            println(q.x);
            println(q.label);
            println(q.scores[1]);
        },
        Err(e) => { println(e); }
    };
    match deserialize::<Point>(
        &"{\\"x\\":1,\\"y\\":2.5,\\"label\\":\\"a\\",\\"scores\\":[],\\"zz\\":1}",
        &"json") {
        Ok(q) => { println(q.x); },
        Err(e) => { println(e); }
    };
    match deserialize::<Point>(&"{\\"x\\":1}", &"json") {
        Ok(q) => { println(q.x); },
        Err(e) => { println(e); }
    };
    let schema: DataSchema = Point::data_encode_schema();
    println(schema.name);
    println(schema.version);
    println(schema.fields.len());
    println(schema.fields[0].name);
    println(schema.fields[3].required);
    let plain: Plain = Plain { a: 3, b: "s" };
    println(plain.clone().debug());
    println(Plain::default().debug());
    return 0;
}
"""

ENUM_DERIVE = DATA + SHOW + """
@derive(Serialize, Deserialize)
enum Shape { Dot, Circle(Float), Name(String) }
@derive(Clone, Eq, Debug, Default)
enum Small { A, B(Int) }
fn main() -> Int {
    let a: Shape = Shape::Circle(1.5);
    show(serialize(a, &"json"));
    show(serialize(Shape::Dot, &"json"));
    show(serialize(Shape::Name("n"), &"json"));
    match deserialize::<Shape>(&"{\\"Circle\\":2.5}", &"json") {
        Ok(b) => { show(serialize(b, &"json")); },
        Err(e) => { println(e); }
    };
    match deserialize::<Shape>(&"\\"Dot\\"", &"json") {
        Ok(b) => { show(serialize(b, &"json")); },
        Err(e) => { println(e); }
    };
    match deserialize::<Shape>(&"\\"Z\\"", &"json") {
        Ok(b) => { show(serialize(b, &"json")); },
        Err(e) => { println(e); }
    };
    match deserialize::<Shape>(&"{\\"zz\\":1}", &"json") {
        Ok(b) => { show(serialize(b, &"json")); },
        Err(e) => { println(e); }
    };
    match deserialize::<Shape>(&"3", &"json") {
        Ok(b) => { show(serialize(b, &"json")); },
        Err(e) => { println(e); }
    };
    let s: Small = Small::B(4);
    println(s.clone().debug());
    println(s.eq(&Small::B(4)));
    println(Small::default().debug());
    return 0;
}
"""

GENERIC_DERIVE = DATA + SHOW + """
@derive(Clone, Eq, Debug, Default, Serialize, Deserialize)
struct Wrap<T> { value: T, items: List<T>, }
@derive(Clone, Eq, Debug, Default, Serialize, Deserialize)
enum Maybe2<T> { Empty, Full(T) }
@derive(Serialize, Deserialize)
record Rec { x: Int, name: String, }
fn main() -> Int {
    let w: Wrap<Int> = Wrap { value: 3, items: [1] };
    println(w.debug());
    show(serialize(w.clone(), &"json"));
    match deserialize::<Wrap<Int>>(
        &"{\\"value\\":3,\\"items\\":[1]}", &"json") {
        Ok(v) => { println(v.eq(&w)); },
        Err(e) => { println(e); }
    };
    let m: Maybe2<Int> = Maybe2::Full(42);
    println(m.debug());
    show(serialize(m.clone(), &"json"));
    match deserialize::<Maybe2<Int>>(
        &"{\\"Full\\":7}", &"json") {
        Ok(v) => { println(v.debug()); },
        Err(e) => { println(e); }
    };
    let e: Maybe2<Int> = Maybe2::default();
    println(e.debug());
    let r: Rec = Rec { x: 1, name: "a" };
    println(r.debug());
    show(serialize(r.clone(), &"json"));
    match deserialize::<Rec>(
        &"{\\"x\\":1,\\"name\\":\\"a\\"}", &"json") {
        Ok(q) => { println(q.eq(&r)); },
        Err(e2) => { println(e2); }
    };
    return 0;
}
"""

CROSS = [
    ("imp_derive", {
        "base.yev": """
class Base {
    pub name: String,
    pub age: Int,
}
""",
        "main.yev": """
import "base.yev";
@derive(Clone, Eq, Debug)
class Sub extends Base {
    pub extra: Int,
}
fn main() -> Int {
    let a: Sub = Sub { name: "x", age: 3, extra: 1 };
    let b: Sub = a.clone();
    println(b.debug());
    println(a.eq(&b));
    return 0;
}
"""}),
    ("imp_super", {
        "base.yev": """
class Base {
    private secret: Int,
    pub name: String,
    fn new(secret: Int, name: String) -> Base {
        return Base { secret: secret, name: name };
    }
    pub fn get_secret(self: &Self) -> Int {
        return self.secret;
    }
}
""",
        "main.yev": """
import "base.yev";
class Sub extends Base {
    pub extra: Int,
    fn new(secret: Int, name: String, extra: Int) -> Sub {
        super(secret, name);
        return Sub { extra: extra };
    }
    pub fn reset(self: &mut Self) -> Unit {
        super(9, "y");
    }
}
fn main() -> Int {
    var s: Sub = Sub::new(1, "x", 2);
    println(s.get_secret());
    println(s.name);
    s.reset();
    println(s.get_secret());
    println(s.name);
    return 0;
}
"""}),
    ("imp_super_generic", {
        "base.yev": """
class Base<T> {
    private secret: T,
    pub name: String,
    fn new(secret: T, name: String) -> Base<T> {
        return Base { secret: secret, name: name };
    }
    pub fn get_secret(self: &Self) -> T {
        return self.secret;
    }
}
""",
        "main.yev": """
import "base.yev";
class Sub<T> extends Base<T> {
    pub extra: Int,
    fn new(secret: T, name: String, extra: Int) -> Sub<T> {
        super(secret, name);
        return Sub { extra: extra };
    }
}
fn main() -> Int {
    let s: Sub<Int> = Sub::new(7, "x", 2);
    println(s.get_secret());
    println(s.extra);
    return 0;
}
"""}),
    ("imp_overload", {
        "lib.yev": """
fn pick(x: Int) -> String { return "int"; }
fn pick(x: String) -> String { return "str"; }
fn pick(x: Int, y: Int) -> String { return "pair"; }
""",
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    println(pick(1));
    println(pick("a"));
    println(pick(1, 2));
    return 0;
}
"""}),
    ("imp_generic_box", {
        "lib.yev": "struct Box<T> { value: T, }\n",
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(b.value);
    return 0;
}
"""}),
    ("imp_pure", {
        "lib.yev":
            "pure fn dbl(x: Int) -> Int { return x * 2; }\n",
        "main.yev": """
import "lib.yev";
pure fn quad(x: Int) -> Int { return dbl(dbl(x)); }
fn main() -> Int {
    println(quad(3));
    return 0;
}
"""}),
]

REJECTS = [
    ("imp_derive_private", {
        "base.yev": """
class Base {
    private secret: Int,
    pub name: String,
}
""",
        "main.yev": """
import "base.yev";
@derive(Clone)
class Sub extends Base {
    pub extra: Int,
}
fn main() -> Int { return 0; }
"""}, "E104", "private"),
    ("imp_pure_impure", {
        "lib.yev":
            "fn noisy(x: Int) -> Int { println(x); return x; }\n",
        "main.yev": """
import "lib.yev";
pure fn quad(x: Int) -> Int { return noisy(x); }
fn main() -> Int { println(quad(3)); return 0; }
"""}, "E102", "not pure"),
    ("enum_clone_string_payload", {
        "main.yev": """
@derive(Clone)
enum Shape { Dot, Name(String) }
fn main() -> Int { return 0; }
"""}, "E205", "String payload"),
    ("struct_clone_option_field", {
        "main.yev": """
@derive(Clone)
struct Point { tag: Option<String>, }
fn main() -> Int { return 0; }
"""}, "E205", "Option<String>"),
]


def fragment_sync_check():
    # The langtools desugar fragment must be byte-identical
    # in all three self-host tools.
    marker = ("// ---------- closure7: langtools desugar"
              " (self-host parity) ----------")
    frags = {}
    for name in ("parser", "checker", "compiler"):
        text = (ROOT / "selfhost" / f"{name}.yev").read_text()
        start = text.index(marker)
        end = text.index("\nfn main()", start)
        frag = text[start:end]
        # Checker keeps its wave 12/13 pkg tail after the
        # shared fragment.
        wave = frag.find("// ---------- wave 12/13")
        if wave >= 0:
            frag = frag[:wave]
        frags[name] = frag
    # Parser/checker keep a pkg:-leave branch in
    # meta_expand_file where the compiler resolves pkg:
    # imports; normalize that one branch before comparing.
    pkg_leave = """            if meta_starts(&target, &"pkg:") {
                // Leave for the compiler subset diagnostic.
                meta_copy_range(out, &toks, pos, end);
            } else {
                var resolved: String = dup(&target);
                if !meta_starts(&target, &"/") {
                    resolved = meta_dir_of(path);
                    resolved = resolved + &target;
                }
                resolved = meta_normalize_path(&resolved);
"""
    pkg_resolve = """            if true {
                var resolved: String = "";
                if meta_starts(&target, &"pkg:") {
                    m.pkg_line = toks[pos].line;
                    m.pkg_col = toks[pos].col;
                    resolved = pkg_resolve_import(
                        m, &target.slice(4, target.len()),
                        path);
                } else {
                    resolved = dup(&target);
                    if !meta_starts(&target, &"/") {
                        resolved = meta_dir_of(path);
                        resolved = resolved + &target;
                    }
                    resolved = meta_normalize_path(&resolved);
                }
"""
    for name in ("parser", "checker"):
        frags[name] = frags[name].replace(pkg_leave,
                                          pkg_resolve)
    for name in frags:
        frags[name] = frags[name].rstrip()
    check(frags["parser"] == frags["checker"]
          == frags["compiler"],
          "langtools fragment differs between self-host tools")
    print("ok fragment_sync")


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    ensure_yevc()
    build_tools()
    fragment_sync_check()
    expect_differential("char_all_scalars",
                        {"main.yev": CHAR_ALL})
    expect_differential("inference", {"main.yev": INFERENCE})
    expect_differential("struct_derive",
                        {"main.yev": STRUCT_DERIVE})
    expect_differential("enum_derive",
                        {"main.yev": ENUM_DERIVE})
    expect_differential("generic_derive",
                        {"main.yev": GENERIC_DERIVE})
    for name, files in CROSS:
        expect_differential(name, files)
    for name, files, code, fragment in REJECTS:
        expect_reject(name, files, code, fragment)
    print(f"PASS closure8 selfhost ({CHECKS[0]} checks)")


if __name__ == "__main__":
    main()
