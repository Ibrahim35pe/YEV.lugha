#!/usr/bin/env python3
"""Closure batch 10 check: self-host tail (stage 1/5).

Builds the self-host parser/checker/compiler (written in
YEV) with Stage 0 yevc, then differentially compares
Stage 0 against all three self-host tools on:

- langtools2 tail closable here: rich imports
  (alias/grouped/re-export/conditional), static fields
  (class/struct/companion/imported, copy-on-read cells),
  lazy fields (compute-once cache, inherited, imported,
  empty-literal owner), companion objects, multiple
  trait bounds (inline and where-clause), generic-method
  turbofish, operator overload sets.
- Checker gradual-typing gaps: unknown enum variant /
  associated name, trait-impl signature mismatch, nested
  generic bound without the bound declared, field access
  on a primitive, demangled override diagnostics.
- Imported-body rechecking in the checker (direct,
  transitive, and package entry bodies), unresolved
  `pkg:` rejection in every tool, and a std/core import
  whose bodies must recheck cleanly.

Accept cases must produce byte-identical stdout under
Stage 0 and under the self-host compiler (linked with
cc -nostdlib -static), and the self-host parser/checker
must accept. Reject cases must fail in Stage 0 and in
the self-host checker/compiler with the same diagnostic
code (checker) and message fragment.

See docs/closure10-selfhost.md.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure10-selfhost-tmp"
CHECKS = [0]
TOOLS = {}


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def run(cmd, timeout=600, extra_env=None):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=env)


def ensure_yevc():
    # This batch touches no Rust; reuse an existing Stage 0
    # build, building only when absent.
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


def expect_reject(name, files, code, fragment,
                  tools=("checker", "compiler")):
    d = write_case(name, files)
    main = d / "main.yev"
    r0 = run([str(YEVC), "check", str(main)], timeout=300)
    check(r0.returncode != 0, f"{name} stage0 accepted")
    check(code in r0.stderr,
          f"{name} stage0 want {code}: {r0.stderr[-1000:]}")
    for tool in tools:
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


def pkg_cases():
    # Unresolved package: every tool rejects E101.
    expect_reject("pkg_unresolved", {"main.yev": """
import "pkg:nonexistent_pkg_xyz";
fn main() -> Int { return 0; }
"""}, "E101", "package `nonexistent_pkg_xyz` not found",
                  tools=("parser", "checker", "compiler"))
    # Valid path dependency with a static/lazy entry body.
    expect_differential("pkg_path_static_lazy", {
        "libfoo/yev.toml": """
[package]
name = "foo"
version = "1.2.3"
entry = "src/lib.yev"
""",
        "libfoo/src/lib.yev": """
class Reg { pub static total: Int = 10, }
struct Cfg { base: Int, lazy doubled: Int = self.base * 2, }
fn make_cfg() -> Cfg { return Cfg { base: 21 }; }
""",
        "app/yev.toml": """
[package]
name = "app"
version = "0.1.0"
entry = "src/main.yev"
[dependencies]
foo = { path = "../libfoo" }
""",
        "app/src/main.yev": """
import "pkg:foo";
fn main() -> Int {
    Reg::total += 5;
    println(Reg::total);
    println(make_cfg().doubled);
    return 0;
}
""",
    }, main_rel="app/src/main.yev")
    # Bad package entry body: checker rechecks it.
    d = write_case("pkg_bad_body", {
        "libfoo/yev.toml": """
[package]
name = "foo"
version = "1.2.3"
entry = "src/lib.yev"
""",
        "libfoo/src/lib.yev":
            "fn bad() -> Int { return \"nope\"; }\n",
        "app/yev.toml": """
[package]
name = "app"
version = "0.1.0"
entry = "src/main.yev"
[dependencies]
foo = { path = "../libfoo" }
""",
        "app/src/main.yev": """
import "pkg:foo";
fn main() -> Int { println("ok"); return 0; }
""",
    })
    main = d / "app/src/main.yev"
    r0 = run([str(YEVC), "check", str(main)], timeout=300)
    check(r0.returncode != 0, "pkg_bad_body stage0 accepted")
    check("E102" in r0.stderr,
          f"pkg_bad_body stage0: {r0.stderr[-1000:]}")
    r = run([str(TOOLS["checker"]), str(main)], timeout=300)
    check(r.returncode != 0, "pkg_bad_body checker accepted")
    check("E102" in r.stderr,
          f"pkg_bad_body checker: {r.stderr[-1000:]}")
    print("ok reject pkg_bad_body")


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    ensure_yevc()
    build_tools()
    fragment_sync_check()
    M=lambda body: {"main.yev":body}
    expect_differential("static_class",M("""
    class Counter { pub static count: Int = 7, pub x: Int,
      pub fn bump(self: &Self) -> Int { Counter::count += 1; return Counter::count; } }
    fn seed() -> Int { println("seed"); return 40; }
    class Reg { pub static total: Int = seed(), pub static names: List<String> = ["a"], pub static label: String = "hi", }
    struct S { static hits: Int = 3, x: Int, }
    fn main() -> Int {
      println(Counter::count);
      let c: Counter = Counter { x: 1 };
      println(c.bump()); println(c.bump());
      Counter::count = 100; println(Counter::count);
      println(Reg::total); println(Reg::label);
      Reg::names.push("b"); println(Reg::names.len());
      println(S::hits); S::hits += 4; println(S::hits);
      return 0; }
    """))
    expect_differential("lazy_companion",M("""
    struct Rect { w: Int, h: Int, lazy area: Int = self.w * self.h, }
    class Temp { pub c: Int, pub lazy f: Int = self.c * 9 / 5 + 32, }
    fn compute() -> Int { println("computing"); return 42; }
    struct Cache { lazy v: Int = compute(), }
    class Factory { pub n: Int, }
    companion Factory {
      static made: Int = 0;
      fn make(n: Int) -> Factory { Factory::made += 1; return Factory { n: n }; }
    }
    fn main() -> Int {
      let r: Rect = Rect { w: 3, h: 4, };
      println(r.area); println(r.area);
      match r { Rect { w: w, h: h } => { println(w + h); } };
      let t: Temp = Temp { c: 100 };
      println(t.f);
      let b: Cache = Cache { };
      println(b.v); println(b.v);
      let f1: Factory = Factory::make(5);
      let f2: Factory = Factory::make(6);
      println(f1.n + f2.n); println(Factory::made);
      return 0; }
    """))
    expect_differential("lazy_inherit",M("""
    class Base { pub x: Int, pub lazy d: Int = self.x * 2, }
    class Sub extends Base { pub y: Int, }
    fn main() -> Int { let s: Sub = Sub { x: 21, y: 1 }; println(s.d); println(s.d); return 0; }
    """))
    expect_differential("rich_imports",{
     "geo.yev":"""
    struct Point { x: Int, y: Int, }
    fn dist2(p: &Point) -> Int { return p.x * p.x + p.y * p.y; }
    fn make_point() -> Point { return Point { x: 3, y: 4 }; }
    """,
     "util.yev":"""
    const ORIGIN: Int = 0;
    fn double_it(v: Int) -> Int { return v * 2; }
    """,
     "main.yev":"""
    import "geo.yev" as geo;
    import "util.yev" { double_it as dbl, ORIGIN };
    import "missing_win.yev" if windows;
    import "util2.yev" if !windows;
    fn main() -> Int {
      let p: geo::Point = geo::make_point();
      println(geo::dist2(&p));
      println(dbl(21));
      println(ORIGIN);
      println(extra());
      return 0; }
    """,
     "util2.yev":"fn extra() -> Int { return 7; }\n"})
    expect_differential("reexport",{
     "a.yev":"fn hello() -> String { return \"hi\"; }\n",
     "b.yev":"pub import \"a.yev\";\nfn shout() -> String { return hello() + \"!\"; }\n",
     "main.yev":"import \"b.yev\";\nfn main() -> Int { println(hello()); println(shout()); return 0; }\n"})
    expect_differential("multi_bounds",M("""
    trait Show { fn show(self: &Self) -> String; }
    trait Named { fn name(self: &Self) -> String; }
    struct S { x: Int, }
    impl Show for S { fn show(self: &Self) -> String { return "s"; } }
    impl Named for S { fn name(self: &Self) -> String { return "n"; } }
    fn both<T: Show + Named>(v: &T) -> String { return v.show() + v.name(); }
    fn both2<T>(v: &T) -> String where T: Show, T: Named { return v.name() + v.show(); }
    fn main() -> Int { let s: S = S { x: 1 }; println(both(&s)); println(both2(&s)); return 0; }
    """))
    expect_differential("turbofish",M("""
    struct Store { n: Int, }
    impl Store {
      fn get<T>(self: &Self, v: T) -> T { return v; }
      fn make<T>(self: &Self) -> List<T> { return []; }
      fn empty<T>() -> List<T> { return []; }
    }
    fn main() -> Int {
      let s: Store = Store { n: 1 };
      println(s.get::<String>("hi"));
      println(s.get::<Int>(41) + 1);
      let xs: List<String> = s.make::<String>();
      println(xs.len());
      return 0; }
    """))
    expect_differential("op_overload_set",M("""
    struct V { x: Int, }
    impl V {
      fn add(self: &Self, o: &V) -> V { return V { x: self.x + o.x }; }
      fn add(self: &Self, n: Int) -> V { return V { x: self.x + n }; }
      fn eq(self: &Self, o: &V) -> Bool { return self.x == o.x; }
    }
    fn main() -> Int {
      let a: V = V { x: 10 };
      let b: V = V { x: 5 };
      println((a + b).x);
      println((a + 3).x);
      println(a.add(&b).x);
      println(a.add(7).x);
      println(a == b);
      println(a != b);
      return 0; }
    """))
    expect_differential("imported_static_lazy",{
     "lib.yev":"""
    class Reg { pub static total: Int = 10, }
    struct Cfg { base: Int, lazy doubled: Int = self.base * 2, }
    """,
     "main.yev":"""
    import "lib.yev";
    fn main() -> Int {
      Reg::total += 5; println(Reg::total);
      let c: Cfg = Cfg { base: 21 };
      println(c.doubled);
      return 0; }
    """})
    expect_differential("combined",M("""
    trait Show { fn show(self: &Self) -> String; }
    trait Named { fn name(self: &Self) -> String; }
    class Widget { pub id: Int, pub lazy tag: String = "w", }
    impl Show for Widget { fn show(self: &Self) -> String { return self.tag; } }
    impl Named for Widget { fn name(self: &Self) -> String { return "widget"; } }
    companion Widget { static made: Int = 0; fn create(id: Int) -> Widget { Widget::made += 1; return Widget { id: id }; } }
    fn describe<T: Show + Named>(v: &T) -> String { return v.show() + ":" + v.name(); }
    fn main() -> Int {
      let w: Widget = Widget::create(1);
      println(describe(&w));
      println(Widget::made);
      return 0; }
    """))
    # rejects
    expect_reject("gradual_enum_variant",M("enum E { A, B }\nfn main() -> Int { let e: E = E::C; return 0; }\n"),"E101","variant `C`")
    expect_reject("gradual_assoc",M("struct S { x: Int, }\nfn main() -> Int { println(S::NOPE); return 0; }\n"),"E101","unknown name `S::NOPE`")
    expect_reject("gradual_trait_sig",M("""
    trait T { fn f(self: &Self, x: Int) -> Int; }
    struct S { x: Int, }
    impl T for S { fn f(self: &Self, x: String) -> Int { return 1; } }
    fn main() -> Int { return 0; }
    """),"E102","does not match trait `T`")
    expect_reject("gradual_nested_bound",M("""
    trait Show { fn show(self: &Self) -> String; }
    fn render<T: Show>(v: &T) -> String { return v.show(); }
    fn wrap<U>(v: &U) -> String { return render(v); }
    fn main() -> Int { return 0; }
    """),"E102","does not declare bound `Show`",tools=("checker",))
    expect_reject("gradual_prim_field",M("fn main() -> Int { let x: Int = 5; println(x.y); return 0; }\n"),"E102","field")
    expect_reject("imported_bad_body",{
     "lib.yev":"fn bad() -> Int { return \"nope\"; }\n",
     "main.yev":"import \"lib.yev\";\nfn main() -> Int { println(\"ok\"); return 0; }\n"},"E102","return")
    expect_reject("imported_bad_transitive",{
     "deep.yev":"fn bad() -> Int { return \"nope\"; }\n",
     "mid.yev":"import \"deep.yev\";\nfn mid() -> Int { return 1; }\n",
     "main.yev":"import \"mid.yev\";\nfn main() -> Int { println(mid()); return 0; }\n"},"E102","return")
    expect_reject("grouped_unknown",{
     "geo.yev":"fn a() -> Int { return 1; }\n",
     "main.yev":"import \"geo.yev\" { nope };\nfn main() -> Int { return 0; }\n"},"E101","grouped import selects unknown name `nope`",tools=("checker",))
    expect_reject("multi_bound_missing",M("""
    trait A { fn a(self: &Self) -> String; }
    trait B { fn b(self: &Self) -> String; }
    struct S { x: Int, }
    impl A for S { fn a(self: &Self) -> String { return "a"; } }
    fn use_it<T: A + B>(v: &T) -> String { return v.a(); }
    fn main() -> Int { let s: S = S { x: 1 }; println(use_it(&s)); return 0; }
    """),"E102","does not implement trait `B`")
    expect_reject("lazy_assign",M("""
    struct S { x: Int, lazy v: Int = self.x + 1, }
    fn main() -> Int { var s: S = S { x: 1 }; s.v = 9; return 0; }
    """),"E104","read-only")
    expect_reject("unknown_cond",{
     "geo.yev":"fn a() -> Int { return 1; }\n",
     "main.yev":"import \"geo.yev\" if darwin;\nfn main() -> Int { return 0; }\n"},"E002","unknown import condition")
    expect_reject("override_mangled_msg",M("""
    class Base { pub fn f(self: &Self, x: Int) -> Int { return x; } pub fn f(self: &Self, x: String) -> Int { return 1; } }
    class Sub extends Base { pub override fn f(self: &Self, x: Bool) -> Int { return 2; } }
    fn main() -> Int { return 0; }
    """),"E102","`override` method `f`")

    expect_differential("langtools2_lazy_static_companion",
                        {"main.yev": LAZY_STATIC_COMPANION})
    # std/core bodies recheck cleanly in the checker
    # (the self compiler's `impl List` subset limit is
    # pre-existing and unchanged by this batch).
    d = write_case("std_core_import", {"main.yev": f"""
import "{ROOT}/std/core.yev";
fn main() -> Int {{
    println(any_kind(&any_int(7)));
    return 0;
}}
"""})
    r0 = run([str(YEVC), "check", str(d / "main.yev")],
             timeout=300)
    check(r0.returncode == 0,
          f"std_core_import stage0: {r0.stderr[-1000:]}")
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(d / "main.yev")],
                timeout=300)
        check(r.returncode == 0,
              f"std_core_import {tool}: {r.stderr[-1000:]}")
    print("ok std_core_import")
    pkg_cases()
    print(f"PASS closure10 selfhost ({CHECKS[0]} checks)")


if __name__ == "__main__":
    main()
