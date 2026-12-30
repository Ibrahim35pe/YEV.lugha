#!/usr/bin/env python3
"""Closure batch 72 track A: field/method-receiver
temporary drop (base 7a5cc5d, no push).

The closure71-a remainder: `make(7).n`, `make(7).get()`
and `make(8).n + make(9).n` ran no destructor in either
implementation. An owned receiver temporary is now
destroyed exactly once as soon as the field value or
method result exists, before the surrounding expression
continues, sparing a field moved out of it
(`outer().inner` destroys the outer value except
`inner`). Stage 0 does this in YIR
(`drop_temp_receiver` / pending receiver drops keyed by
call span); the self-host tools rewrite the postfix
chain to a block expression in `lt_pass_drop` with the
same drop statements. Owning-self receivers are the
callee's to drop in Stage 0 and drop after the call in
the desugar; async/dyn receivers, bound method values
and unresolvable shapes are named remainders in
docs/closure72-a.md.

Sequentially: static markers + fragment sync,
differential probes (Stage 0 stdout == self-host
stdout == expected, parser/checker accept), the
outside example, and the self-host fixed point
(SKIP_FIXED_POINT=1 skips only that). Env:
YEVC=<stage0> TOOLS_DIR=<prebuilt tools>. Scratch:
target/check-tmp/closure72-a. No push.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "target" / "check-tmp" / "closure72-a"
CHECKS = [0]
TOOLS = {}


def check(cond, msg, detail=""):
    CHECKS[0] += 1
    if not cond:
        print(f"FAIL {CHECKS[0]} - {msg} {detail}")
        sys.exit(1)
    print(f"ok {CHECKS[0]} - {msg}")


def run(cmd, timeout=900, cwd=None):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, capture_output=True,
                          text=True, errors="replace",
                          timeout=timeout, env=env, cwd=cwd)


# ---- stale-yevc gate ---------------------------------
YEVC = os.environ.get("YEVC", "")
if not YEVC or not Path(YEVC).is_file():
    cand = ROOT / "target" / "release" / "yevc"
    if not cand.is_file():
        cand = ROOT / "target" / "debug" / "yevc"
    stale = not cand.is_file()
    if not stale:
        built = cand.stat().st_mtime
        sources = list((ROOT / "src").rglob("*.rs"))
        sources += list((ROOT / "runtime").glob("*.s"))
        sources.append(ROOT / "Cargo.toml")
        stale = any(p.stat().st_mtime > built
                    for p in sources)
    if stale:
        cargo = shutil.which("cargo") or str(
            Path.home() / ".cargo" / "bin" / "cargo")
        print("building fresh yevc (stale gate, -j2)")
        env = dict(os.environ, CARGO_BUILD_JOBS="2")
        r = subprocess.run(
            [cargo, "build", "-j2"], capture_output=True,
            text=True, timeout=1800, env=env, cwd=ROOT)
        check(r.returncode == 0, "fresh yevc builds",
              r.stdout + r.stderr)
        cand = ROOT / "target" / "debug" / "yevc"
    YEVC = str(cand)
TMP.mkdir(parents=True, exist_ok=True)
check(Path(YEVC).is_file(), "yevc present", YEVC)


def build_tools():
    tools_dir = os.environ.get("TOOLS_DIR", "")
    for name in ("parser", "checker", "compiler"):
        if tools_dir and (Path(tools_dir) / name).is_file():
            TOOLS[name] = Path(tools_dir) / name
            check(True, f"reuse prebuilt selfhost {name}")
            continue
        exe = TMP / name
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)], timeout=1800)
        check(r.returncode == 0,
              f"build selfhost {name}", r.stderr[-2000:])
        TOOLS[name] = exe


def link(asm, exe):
    r = run([YEVC, "assemble", str(asm), "-o", str(exe)],
            timeout=600)
    check(r.returncode == 0, f"assemble {exe.name}",
          r.stderr[-2000:])


def fixture(name, src):
    d = TMP / name
    if d.is_dir():
        shutil.rmtree(d)
    elif d.exists():
        d.unlink()
    d.mkdir(parents=True)
    (d / "main.yev").write_text(src)
    return d


def differential(name, src, want):
    d = fixture(name, src)
    srcp = d / "main.yev"
    r = run([YEVC, "build", str(srcp), "-o",
             str(d / "bin0")])
    check(r.returncode == 0, f"{name} stage0 build",
          r.stderr[-1500:])
    r = run([str(d / "bin0")], cwd=d)
    check((r.returncode, r.stdout) == (0, want),
          f"{name} stage0 run",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")
    for tool in ("parser", "checker"):
        r = run([str(TOOLS[tool]), str(srcp)])
        check(r.returncode == 0,
              f"{name} selfhost {tool} accept",
              r.stderr[-1500:])
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(srcp), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler", r.stderr[-1500:])
    link(asm, d / "bin1")
    r = run([str(d / "bin1")], cwd=d)
    check((r.returncode, r.stdout) == (0, want),
          f"{name} selfhost run byte-identical",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")


# ---- static markers ----------------------------------
def static_checks():
    yir = (ROOT / "src" / "yir.rs").read_text()
    for needle in ("Closure72-a: destroy an owned receiver",
                   "pending_temp_drops",
                   "register_temp_receiver_drop",
                   "emit_destructors_skip"):
        check(needle in yir, f"stage0 yir {needle}")
    regions = {}
    for name in ("parser", "checker", "compiler"):
        t = (ROOT / "selfhost" / f"{name}.yev").read_text()
        check("lt_temp_chain_at" in t
              and "__yev_rt_" in t
              and "lt_pass_drop_main" in t,
              f"{name} receiver-chain rewrite")
        a = t.index("// Closure72-a: field/method-receiver")
        b = t.index("fn lt_pass_drop_main", a)
        regions[name] = t[a:b]
    check(regions["parser"] == regions["checker"]
          == regions["compiler"],
          "closure72-a chain code identical in all tools")
    comp = (ROOT / "selfhost" / "compiler.yev").read_text()
    check("closure72-a closed the field/method-receiver"
          in comp, "compiler header truth")
    doc = (ROOT / "docs" / "closure72-a.md").read_text()
    for needle in ("7a5cc5d", "Remainders", "make(7).n",
                   "exactly once"):
        check(needle in doc, f"docs/closure72-a.md {needle}")
    check(len(list((ROOT / "std").glob("*.yev"))) >= 162,
          "no std units removed (>=162)")
    # Fragment sync, as check_closure71_a.py.
    marker = ("// ---------- closure7: langtools "
              "desugar (self-host parity) ----------")
    frags = {}
    for name in ("parser", "checker", "compiler"):
        s = (ROOT / "selfhost" / f"{name}.yev").read_text()
        i = s.index(marker)
        j = s.index("\nfn main()", i)
        frag = s[i:j].split("// ---------- wave 12/13")[0]
        frag = re.sub(r"fn checker_resolve_pkg.*?\n}\n",
                      "", frag, flags=re.S)
        frags[name] = frag
    check(frags["parser"] == frags["checker"],
          "langtools fragment sync parser==checker")
    check(frags["compiler"].startswith(
              frags["parser"][:2000])
          and "lt_pass_stage5" in frags["compiler"],
          "compiler fragment carries stage5 pass")


# ---- probes ------------------------------------------
HEAD = r'''
struct Res { n: Int, }
impl Res {
    fn drop(self: &mut Self) -> Unit { println(self.n); }
    fn get(self: &Self) -> Int { return self.n; }
    fn bump(self: &mut Self) -> Int {
        self.n = self.n + 1;
        return self.n;
    }
    fn consume(self: Self) -> Int { return self.n; }
    fn again(self: &Self) -> Res {
        return make(self.n + 100);
    }
    fn add(self: &Self, other: Int) -> Int {
        return self.n + other;
    }
    fn new(n: Int) -> Res { return make(n); }
}
struct Outer { inner: Res, m: Int, }
impl Outer {
    fn drop(self: &mut Self) -> Unit {
        println(1000 + self.m);
    }
}
fn make(n: Int) -> Res { return Res { n: n }; }
fn outer(n: Int) -> Outer {
    return Outer { inner: make(n), m: n + 1 };
}
'''

FIELD_METHOD = HEAD + r'''
fn main() -> Int {
    println(make(7).n);
    println("a");
    println(make(8).get());
    println("b");
    println(make(9).n + make(10).n);
    println("c");
    let x = make(11).n;
    println(x);
    println(make(12).consume());
    println("d");
    println(make(13).again().n);
    println("e");
    println(make(14).bump());
    println("f");
    println(Res::new(15).n);
    println(Res { n: 16 }.get());
    println("g");
    return 0;
}
'''

MOVED_FIELD = HEAD + r'''
fn main() -> Int {
    println(outer(20).m);
    println("a");
    let inner = outer(21).inner;
    println(inner.n);
    println("b");
    println(outer(22).inner.n);
    println("c");
    println((make(23), 5).0.n);
    println("d");
    println([make(24), make(25)][1].n);
    println("e");
    println([make(26), make(27)].len());
    println("f");
    return 0;
}
'''

CONTEXTS = HEAD + r'''
fn pick() -> Int { return make(30).get(); }
fn main() -> Int {
    println(pick());
    println("a");
    if make(31).n > 0 { println("yes"); }
    var i = 0;
    while make(32 + i).n < 34 {
        println(i);
        i = i + 1;
    }
    println("b");
    println(make(35).add(make(36).n));
    println("c");
    var b = false && make(37).n > 0;
    println(b);
    make(38).again();
    println("d");
    let held = make(39).again();
    println(held.n);
    println("e");
    return 0;
}
'''

NAMED_UNTOUCHED = HEAD + r'''
fn main() -> Int {
    let o = outer(40);
    println(o.inner.n);
    println(o.inner.get());
    println("a");
    let a = make(41);
    println(a.again().n);
    println("b");
    let c = a.again();
    println(c.n);
    println("c");
    return 0;
}
'''

CLASS_PROPERTY = r'''
struct Res { n: Int, }
impl Res {
    fn drop(self: &mut Self) -> Unit { println(self.n); }
}
fn make(n: Int) -> Res { return Res { n: n }; }
class Shape {
    pub side: Int = 4,
    get area -> Int { return self.side * self.side; }
    fn drop(self: &mut Self) -> Unit {
        println(self.side);
    }
}
fn make_shape(n: Int) -> Shape {
    var s = Shape {};
    s.side = n;
    return s;
}
fn main() -> Int {
    println(make_shape(3).area);
    println("x");
    println(make_shape(4).side);
    println("y");
    return 0;
}
'''

INHERITED = r'''
struct Res { n: Int, }
impl Res {
    fn drop(self: &mut Self) -> Unit { println(self.n); }
}
class Base {
    pub inner: Res = make(50),
    pub m: Int = 1,
    fn get_m(self: &Self) -> Int { return self.m; }
    fn drop(self: &mut Self) -> Unit {
        println(2000 + self.m);
    }
}
class Child extends Base { pub extra: Int = 2, }
fn make(n: Int) -> Res { return Res { n: n }; }
fn child() -> Child { return Child {}; }
fn main() -> Int {
    println(child().m);
    println("x");
    println(child().get_m());
    println("y");
    let c: Child = Child {};
    println(c.m);
    println("z");
    return 0;
}
'''

EXAMPLE_WANT = (
    "close 1\n1\nafter field\nclose 2\n2\nafter method\n"
    "close 3\nclose 4\n7\nafter sum\nclose 5\nclose 105\n"
    "105\nafter chain\nend session 7\nheld 6\n"
    "end session 8\nclose 7\n8\nafter session\nclose 6\n")


def fixed_point():
    if os.environ.get("SKIP_FIXED_POINT"):
        print("SKIP fixed point (SKIP_FIXED_POINT set)")
        return
    src = ROOT / "selfhost" / "compiler.yev"
    gen1_asm = TMP / "gen1.s"
    r = run([str(TOOLS["compiler"]), str(src),
             str(gen1_asm)], timeout=1800)
    check(r.returncode == 0, "fixed point gen-1 compile",
          r.stderr[-1500:])
    gen2 = TMP / "compiler-gen2"
    link(gen1_asm, gen2)
    gen2_asm = TMP / "gen2.s"
    r = run([str(gen2), str(src), str(gen2_asm)],
            timeout=1800)
    check(r.returncode == 0, "fixed point gen-2 compile",
          r.stderr[-1500:])
    a = gen1_asm.read_bytes()
    b = gen2_asm.read_bytes()
    check(a == b, "fixed point byte-identical",
          f"{len(a)} vs {len(b)}")
    print(f"fixed point: {len(a)} bytes sha256 "
          f"{hashlib.sha256(a).hexdigest()}")
    d = fixture("example_gen2",
                (ROOT / "examples"
                 / "closure72_a.yev").read_text())
    asm = d / "prog.s"
    r = run([str(gen2), str(d / "main.yev"), str(asm)])
    check(r.returncode == 0, "gen-2 compiles example",
          r.stderr[-1500:])
    link(asm, d / "bin")
    r = run([str(d / "bin")], cwd=d)
    check((r.returncode, r.stdout) == (0, EXAMPLE_WANT),
          "gen-2 example run byte-identical",
          f"{r.returncode} {r.stdout!r}")


def main():
    static_checks()
    build_tools()
    differential(
        "field_method", FIELD_METHOD,
        "7\n7\na\n8\n8\nb\n9\n10\n19\nc\n11\n11\n"
        "12\n12\nd\n13\n113\n113\ne\n15\n15\nf\n"
        "15\n15\n16\n16\ng\n")
    differential(
        "moved_field", MOVED_FIELD,
        "1021\n20\n21\na\n1022\n21\nb\n1023\n22\n22\nc\n"
        "23\n23\nd\n25\n24\n25\n25\ne\n27\n26\n2\nf\n21\n")
    differential(
        "contexts", CONTEXTS,
        "30\n30\na\n31\nyes\n32\n0\n33\n1\n34\nb\n"
        "36\n35\n71\nc\nfalse\n38\n138\nd\n39\n139\n"
        "e\n139\n")
    differential(
        "named_untouched", NAMED_UNTOUCHED,
        "40\n40\na\n141\n141\nb\n141\nc\n141\n41\n"
        "1041\n40\n")
    differential(
        "class_property", CLASS_PROPERTY,
        "3\n9\nx\n4\n4\ny\n")
    differential(
        "inherited", INHERITED,
        "2001\n50\n1\nx\n2001\n50\n1\ny\n1\nz\n"
        "2001\n50\n")
    differential(
        "example",
        (ROOT / "examples" / "closure72_a.yev").read_text(),
        EXAMPLE_WANT)
    fixed_point()
    print(f"closure72-a: {CHECKS[0]}/{CHECKS[0]} "
          "checks passed")


if __name__ == "__main__":
    main()
