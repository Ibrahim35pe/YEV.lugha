#!/usr/bin/env python3
"""Closure batch 9 check: self-host remainders.

Builds the self-host parser/checker/compiler (written in
YEV) with Stage 0 yevc, then differentially compares
Stage 0 against all three self-host tools on the batch-9
remainder areas:

- `pkg:` extern summaries for parser/checker (path and
  registry dependencies): super(...), overload sets,
  purity, generic templates and @derive with a package
  ancestor resolve in the parser/checker exactly as in
  the compiler's merged pass.
- The extern-summary kept-declaration limit: call-shape
  forms (generic/default/variadic/named/overloaded
  methods, Char methods) inside a generic template
  instantiated from an import rewrite correctly in the
  generated concrete declaration.
- Empty-struct/class/record/enum/generic
  @derive(Serialize, Deserialize): Stage 0 now accepts
  them (expected type propagates through `&[]`), matching
  the self-host tools instead of the old superset.
- Method/associated-function overloading in Stage 0 and
  the self-host desugar: inherent impl, class body
  (virtual dispatch, override of one overload, inherited
  set plus a subclass-added overload, abstract overloads,
  generic classes), associated functions, generic-method
  fallback, and named/default/variadic overload calls for
  free functions and methods.

Accept cases must produce byte-identical stdout under
Stage 0 and under the self-host compiler (linked with
cc -nostdlib -static), and the self-host parser/checker
must accept. Reject cases must fail in Stage 0 and in
the self-host checker/compiler with the same diagnostic
code.

See docs/closure9-selfhost.md.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure9-selfhost-tmp"
CHECKS = [0]
TOOLS = {}


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def run(cmd, timeout=300, extra_env=None):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=env)


def ensure_yevc():
    # Always rebuild: this batch touches Stage 0 itself.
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
        p = d / fn
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    return d


def expect_differential(name, files, main_rel="main.yev",
                        extra_env=None):
    d = write_case(name, files)
    main = d / main_rel
    r0 = run([str(YEVC), "build", str(main),
              "-o", str(d / "bin0")], timeout=300,
             extra_env=extra_env)
    check(r0.returncode == 0,
          f"{name} stage0 build: {r0.stderr[-1500:]}")
    r0 = run([str(d / "bin0")], timeout=300)
    check(r0.returncode == 0,
          f"{name} stage0 run exit {r0.returncode}")
    want = r0.stdout
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(main)], timeout=300,
                extra_env=extra_env)
        check(r.returncode == 0,
              f"{name} selfhost {tool}: {r.stderr[-1500:]}")
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(main), str(asm)],
            timeout=300, extra_env=extra_env)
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
    d = write_case(name, files)
    main = d / "main.yev"
    r0 = run([str(YEVC), "check", str(main)], timeout=300)
    check(r0.returncode != 0, f"{name} stage0 accepted")
    check(code in r0.stderr,
          f"{name} stage0 want {code}: {r0.stderr[-1000:]}")
    for tool in ("checker", "compiler"):
        args = [str(TOOLS[tool]), str(main)]
        if tool == "compiler":
            args.append(str(d / "prog.s"))
        r = run(args, timeout=300)
        check(r.returncode != 0,
              f"{name} selfhost {tool} accepted")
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

EMPTY_DERIVE = DATA + """
@derive(Serialize, Deserialize)
struct Empty { }
@derive(Serialize, Deserialize)
class EmptyClass {
    pub fn hi(self: &Self) -> Int { return 1; }
}
@derive(Serialize, Deserialize)
record EmptyRec { }
@derive(Serialize, Deserialize)
struct EmptyGen<T> { }
@derive(Serialize, Deserialize)
enum Only { A, B }
""" + SHOW + """
fn main() -> Int {
    let e: Empty = Empty { };
    show(serialize(e, &"json"));
    match deserialize::<Empty>(&"{}", &"json") {
        Ok(q) => { println("empty-ok"); },
        Err(e2) => { println(e2); }
    };
    match deserialize::<Empty>(&"{\\"x\\":1}", &"json") {
        Ok(q) => { println("bad-ok"); },
        Err(e2) => { println(e2); }
    };
    let c: EmptyClass = EmptyClass { };
    show(serialize(c, &"json"));
    println(c.hi());
    let r: EmptyRec = EmptyRec { };
    show(serialize(r, &"json"));
    match deserialize::<EmptyRec>(&"{}", &"json") {
        Ok(q) => { println("rec-ok"); },
        Err(e2) => { println(e2); }
    };
    let g: EmptyGen<Int> = EmptyGen { };
    show(serialize(g, &"json"));
    match deserialize::<EmptyGen<Int>>(&"[]", &"json") {
        Ok(q) => { println("bad-ok"); },
        Err(e2) => { println(e2); }
    };
    show(serialize(Only::A, &"json"));
    match deserialize::<Only>(&"\\"B\\"", &"json") {
        Ok(q) => { show(serialize(q, &"json")); },
        Err(e2) => { println(e2); }
    };
    return 0;
}
"""

# A user-level `&[]` against an expected &List<String>:
# the same expected-type propagation the empty derive
# relies on.
EMPTY_LIST_REF = """
fn take(xs: &List<String>) -> Int { return xs.len(); }
fn main() -> Int {
    println(take(&[]));
    println(take(&["a", "b"]));
    return 0;
}
"""

METHOD_OVERLOADS = [
    ("impl_ov", """
struct S { x: Int, }
impl S {
    fn pick(self: &Self, v: Int) -> String { return "int"; }
    fn pick(self: &Self, v: String) -> String {
        return "str";
    }
    fn pick(self: &Self) -> String { return "zero"; }
}
fn main() -> Int {
    let s: S = S { x: 0 };
    println(s.pick(1));
    println(s.pick("a"));
    println(s.pick());
    return 0;
}
"""),
    ("class_virtual_ov", """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "base-str";
    }
}
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: Int) -> String {
        return "sub-int";
    }
}
fn main() -> Int {
    let b: Base = Sub { x: 1, y: 2 };
    println(b.pick(1));
    println(b.pick("a"));
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.pick("a"));
    return 0;
}
"""),
    ("subclass_adds_ov", """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
}
class Sub extends Base { pub y: Int,
    pub fn pick(self: &Self, v: String) -> String {
        return "sub-str";
    }
}
fn main() -> Int {
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.pick("a"));
    let b: Base = s;
    println(b.pick(1));
    return 0;
}
"""),
    ("abstract_ov", """
abstract class Base { pub x: Int,
    pub abstract fn pick(self: &Self, v: Int) -> String;
    pub abstract fn pick(self: &Self, v: String) -> String;
}
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: Int) -> String {
        return "sub-int";
    }
    pub override fn pick(self: &Self, v: String) -> String {
        return "sub-str";
    }
}
fn main() -> Int {
    let b: Base = Sub { x: 1, y: 2 };
    println(b.pick(1));
    println(b.pick("a"));
    return 0;
}
"""),
    ("generic_class_ov", """
class Box<T> { pub value: T,
    pub fn pick(self: &Self, v: Int) -> String {
        return "int";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "str";
    }
    pub fn get(self: &Self) -> T { return self.value; }
}
fn main() -> Int {
    let b: Box<Int> = Box { value: 7 };
    println(b.pick(1));
    println(b.pick("a"));
    println(b.get());
    return 0;
}
"""),
    ("assoc_ov", """
class C { pub x: Int,
    pub fn make(v: Int) -> String { return "int"; }
    pub fn make(v: String) -> String { return "str"; }
}
class Sub extends C { pub y: Int,
    pub fn make(v: Bool) -> String { return "bool"; }
}
fn main() -> Int {
    println(C::make(1));
    println(C::make("a"));
    println(Sub::make(true));
    println(Sub::make(1));
    println(Sub::make("a"));
    return 0;
}
"""),
    ("super_ov", """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "base-str";
    }
}
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: Int) -> String {
        return super.pick(v) + "+sub";
    }
    pub fn both(self: &Self) -> String {
        return super.pick(1) + "/" + super.pick("a");
    }
}
fn main() -> Int {
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.both());
    return 0;
}
"""),
    ("generic_fallback_ov", """
class C { pub x: Int,
    pub fn pick<T>(self: &Self, v: T) -> String {
        return "gen";
    }
    pub fn pick(self: &Self, v: Int) -> String {
        return "int";
    }
}
fn main() -> Int {
    let c: C = C { x: 1 };
    println(c.pick(1));
    println(c.pick("a"));
    return 0;
}
"""),
    ("final_private_ov", """
class Base { pub x: Int,
    pub final fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "base-str";
    }
}
class Sub extends Base { pub y: Int,
    pub fn pick(self: &Self, v: Bool) -> String {
        return "sub-bool";
    }
}
class C { pub x: Int,
    fn pick(self: &Self, v: Int) -> String { return "int"; }
    pub fn pick(self: &Self, v: String) -> String {
        return "str";
    }
    pub fn both(self: &Self) -> String {
        return self.pick(1) + self.pick("a");
    }
}
fn main() -> Int {
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.pick("a"));
    println(s.pick(true));
    let c: C = C { x: 1 };
    println(c.both());
    println(c.pick("a"));
    return 0;
}
"""),
    ("named_default_variadic_ov", """
fn f(a: Int) -> String { return "one"; }
fn f(a: Int, b: Int) -> String { return "two"; }
fn g(xs: Int...) -> String {
    println(xs.len());
    return "var";
}
fn g(a: String) -> String { return "str"; }
fn h(a: Int, b: Int = 2) -> String { return "def"; }
fn h(a: String) -> String { return "str"; }
struct S { x: Int, }
impl S {
    fn f(self: &Self, a: Int) -> String { return "one"; }
    fn f(self: &Self, a: Int, b: Int) -> String {
        return "two";
    }
    fn g(self: &Self, xs: Int...) -> String {
        println(xs.len());
        return "var";
    }
    fn g(self: &Self, a: String) -> String { return "str"; }
}
fn main() -> Int {
    println(f(a: 1));
    println(f(b: 2, a: 1));
    println(g(1, 2));
    println(g("a"));
    println(g());
    println(g(1));
    println(h(1));
    println(h("a"));
    println(h(a: 1));
    let s: S = S { x: 0 };
    println(s.f(a: 1));
    println(s.f(b: 2, a: 1));
    println(s.g(1, 2));
    println(s.g("a"));
    println(s.g());
    return 0;
}
"""),
]

HELPER_LIB = """
struct Helper { x: Int, }
impl Helper {
    fn get<T>(self: &Self, v: T) -> T { return v; }
    fn pick(self: &Self, v: Int) -> String { return "mint"; }
    fn pick(self: &Self, v: String) -> String {
        return "mstr";
    }
    fn with_def(self: &Self, a: Int = 5) -> Int { return a; }
    fn var_m(self: &Self, xs: Int...) -> Int {
        return xs.len();
    }
    fn named_m(self: &Self, a: Int, b: Int) -> Int {
        return a + b;
    }
}
"""

CROSS = [
    ("imp_method_ov", {
        "lib.yev": HELPER_LIB,
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    let h: Helper = Helper { x: 1 };
    println(h.pick(1));
    println(h.pick("a"));
    println(h.get(42));
    return 0;
}
"""}),
    ("imp_call_shapes", {
        "lib.yev": HELPER_LIB,
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    let h: Helper = Helper { x: 1 };
    println(h.with_def());
    println(h.with_def(9));
    println(h.var_m(1, 2, 3));
    println(h.var_m());
    println(h.named_m(b: 2, a: 1));
    return 0;
}
"""}),
    ("imp_free_shapes", {
        "lib.yev": """
fn f(a: Int, b: Int = 2) -> String { return "def"; }
fn f(a: String) -> String { return "str"; }
fn g(xs: Int...) -> Int { return xs.len(); }
fn h(a: Int, b: Int) -> Int { return a + b; }
""",
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    println(f(1));
    println(f("a"));
    println(f(a: 1));
    println(g(1, 2));
    println(g());
    println(h(b: 2, a: 1));
    return 0;
}
"""}),
    ("imp_subclass_adds", {
        "lib.yev": """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
}
class Sub extends Base { pub y: Int,
    pub fn pick(self: &Self, v: String) -> String {
        return "sub-str";
    }
}
""",
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.pick("a"));
    return 0;
}
"""}),
    ("imp_base_single_adds", {
        "lib.yev": """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
}
""",
        "main.yev": """
import "lib.yev";
class Sub extends Base { pub y: Int,
    pub fn pick(self: &Self, v: String) -> String {
        return "sub-str";
    }
}
fn main() -> Int {
    let s: Sub = Sub { x: 1, y: 2 };
    println(s.pick(1));
    println(s.pick("a"));
    let b: Base = s;
    println(b.pick(1));
    return 0;
}
"""}),
    ("imp_base_ov_override", {
        "lib.yev": """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "base-int";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "base-str";
    }
}
""",
        "main.yev": """
import "lib.yev";
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: Int) -> String {
        return "sub-int";
    }
}
fn main() -> Int {
    let b: Base = Sub { x: 1, y: 2 };
    println(b.pick(1));
    println(b.pick("a"));
    return 0;
}
"""}),
]

# Kept-declaration forms: a generic template from an
# import whose body uses a call-shape form on another
# imported declaration. The generated concrete class is
# kept after the summary is stripped, so every rewrite
# inside it must reference names the separately
# registered imported file declares.
TEMPLATE_FORMS = [
    ("tpl_generic_method", "Int",
     "return h.get(42);"),
    ("tpl_method_ov", "String",
     'return h.pick(1) + h.pick("a");'),
    ("tpl_default", "Int",
     "println(h.with_def()); return h.with_def(9);"),
    ("tpl_variadic", "Int",
     "println(h.var_m(1, 2)); return h.var_m();"),
    ("tpl_named", "Int",
     "return h.named_m(b: 2, a: 1);"),
]

PKG_LIB = """
class Base {
    private secret: Int,
    pub name: String,
    fn new(secret: Int, name: String) -> Base {
        return Base { secret: secret, name: name };
    }
    pub fn get_secret(self: &Self) -> Int {
        return self.secret;
    }
    pub fn pick(self: &Self, v: Int) -> String {
        return "mint";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "mstr";
    }
}
class PubBase {
    pub name: String,
    pub age: Int,
}
fn pick(v: Int) -> String { return "int"; }
fn pick(v: String) -> String { return "str"; }
pure fn dbl(x: Int) -> Int { return x * 2; }
class Box<T> {
    pub value: T,
    pub fn get(self: &Self) -> T { return self.value; }
}
"""

PKG_MAIN = """
import "pkg:foo";
class Sub extends Base {
    pub extra: Int,
    fn new(secret: Int, name: String, extra: Int) -> Sub {
        super(secret, name);
        return Sub { extra: extra };
    }
}
@derive(Clone, Eq, Debug)
class Derived extends PubBase {
    pub extra: Int,
}
pure fn quad(x: Int) -> Int { return dbl(dbl(x)); }
fn main() -> Int {
    let s: Sub = Sub::new(1, "n", 2);
    println(s.get_secret());
    println(s.pick(1));
    println(s.pick("a"));
    println(pick(1));
    println(pick("a"));
    println(quad(3));
    let b: Box<Int> = Box { value: 7 };
    println(b.get());
    let d: Derived = Derived { name: "x", age: 3, extra: 1 };
    println(d.clone().debug());
    println(d.eq(&d));
    return 0;
}
"""

REJECTS = [
    ("dup_method_ov", {"main.yev": """
class C { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "a";
    }
    pub fn pick(self: &Self, v: Int) -> String {
        return "b";
    }
}
fn main() -> Int { return 0; }
"""}, "E101", "duplicate"),
    ("nomatch_method_ov", {"main.yev": """
class C { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "a";
    }
    pub fn pick(self: &Self, v: String) -> String {
        return "b";
    }
}
fn main() -> Int {
    let c: C = C { x: 1 };
    println(c.pick(true));
    return 0;
}
"""}, "E102", "no overload"),
    ("override_wrong_sig", {"main.yev": """
class Base { pub x: Int,
    pub fn pick(self: &Self, v: Int) -> String {
        return "a";
    }
}
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: String) -> String {
        return "b";
    }
}
fn main() -> Int { return 0; }
"""}, "E102", "override"),
    ("trait_impl_ov", {"main.yev": """
trait T { fn pick(self: &Self, v: Int) -> String; }
struct S { x: Int, }
impl T for S {
    fn pick(self: &Self, v: Int) -> String { return "int"; }
    fn pick(self: &Self, v: String) -> String {
        return "str";
    }
}
fn main() -> Int { return 0; }
"""}, "E101", "duplicate"),
    ("abstract_ov_missing", {"main.yev": """
abstract class Base { pub x: Int,
    pub abstract fn pick(self: &Self, v: Int) -> String;
    pub abstract fn pick(self: &Self, v: String) -> String;
}
class Sub extends Base { pub y: Int,
    pub override fn pick(self: &Self, v: Int) -> String {
        return "sub-int";
    }
}
fn main() -> Int { return 0; }
"""}, "E102", "abstract"),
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
        # Checker/parser keep the wave 12/13 pkg tail after
        # the shared fragment.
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


def pkg_cases():
    # Path dependency.
    expect_differential("pkg_path_summary", {
        "libfoo/yev.toml": """
[package]
name = "foo"
version = "1.2.3"
entry = "src/lib.yev"
""",
        "libfoo/src/lib.yev": PKG_LIB,
        "app/yev.toml": """
[package]
name = "app"
version = "0.1.0"
entry = "src/main.yev"
[dependencies]
foo = { path = "../libfoo" }
""",
        "app/src/main.yev": PKG_MAIN,
    }, main_rel="app/src/main.yev")
    # Registry dependency (legacy layout) via YEV_REGISTRY.
    d = write_case("pkg_registry_summary", {
        "registry/foo/1.2.3/src/lib.yev": PKG_LIB,
        "app/yev.toml": """
[package]
name = "app"
version = "0.1.0"
entry = "src/main.yev"
[dependencies]
foo = "1.2.3"
""",
        "app/src/main.yev": PKG_MAIN,
    })
    expect_differential("pkg_registry_summary", {},
                        main_rel="app/src/main.yev",
                        extra_env={
                            "YEV_REGISTRY":
                                str(d / "registry")})


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    ensure_yevc()
    build_tools()
    fragment_sync_check()
    expect_differential("empty_derive",
                        {"main.yev": EMPTY_DERIVE})
    expect_differential("empty_list_ref",
                        {"main.yev": EMPTY_LIST_REF})
    for name, src in METHOD_OVERLOADS:
        expect_differential(name, {"main.yev": src})
    for name, files in CROSS:
        expect_differential(name, files)
    for name, ret, body in TEMPLATE_FORMS:
        lib = HELPER_LIB + f"""
class Box<T> {{
    pub value: T,
    pub fn compute(self: &Self) -> {ret} {{
        let h: Helper = Helper {{ x: 1 }};
        {body}
    }}
}}
"""
        expect_differential(name, {
            "lib.yev": lib,
            "main.yev": """
import "lib.yev";
fn main() -> Int {
    let b: Box<Int> = Box { value: 3 };
    println(b.compute());
    return 0;
}
"""})
    expect_differential("tpl_char", {
        "lib.yev": """
class Box<T> {
    pub value: T,
    pub fn compute(self: &Self) -> Bool {
        let c: Char = toChar(97);
        return c.is_alphabetic();
    }
}
""",
        "main.yev": """
import "lib.yev";
fn main() -> Int {
    let b: Box<Int> = Box { value: 3 };
    println(b.compute());
    return 0;
}
"""})
    pkg_cases()
    for name, files, code, fragment in REJECTS:
        expect_reject(name, files, code, fragment)
    print(f"PASS closure9 selfhost ({CHECKS[0]} checks)")


if __name__ == "__main__":
    main()
