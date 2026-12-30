#!/usr/bin/env python3
"""Closure batch 71 track A: compiler/self-host real-app
paths (base fe24f98, 162 units, no push).

Defects found by probing closure70 remainders and fixed
here (docs/closure71-a.md):

  * Binary slice trap (the closure70-d closure_docs
    slice-trap root cause): String is YEV's byte buffer,
    but slice/byte_slice trapped whenever a bound landed
    on a UTF-8 continuation byte, so std binary parsers
    slicing frames at arbitrary offsets died at runtime.
    Now a bound inside a character traps only when the
    whole string is valid UTF-8; an already-invalid
    string slices as bytes, an empty slice never traps,
    and valid (Arabic) text keeps the trap exactly.
    All four runtimes: x86-64 libc, x86-64 syscall,
    AArch64, and the self-host embedded runtime (which
    also lacked the empty-slice exemption).
  * Unused Option<drop-type> local/parameter crashed
    Stage 0 with an internal YIR error (the Some arm of
    emit_destructors had no terminator branch), and the
    self-host tools never dropped an
    Option::Some(call) payload (payload inference only
    handled struct literals).
  * A bare owned temporary statement (make(3);,
    Res { .. };, [make(1)];, Option::Some(make(1));)
    never ran its destructor in either implementation;
    it now drops exactly once at statement end.

Sequentially: static markers + fragment sync,
differential accept probes (Stage 0 stdout ==
self-host stdout == expected, parser/checker accept),
differential trap probes (both exit 101 with the
boundary message), the outside example, and the
self-host fixed point (SKIP_FIXED_POINT=1 skips only
that). Env: YEVC=<stage0> TOOLS_DIR=<prebuilt tools>.
Scratch: target/check-tmp/closure71-a. No push.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "target" / "check-tmp" / "closure71-a"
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


def trap(name, src):
    d = fixture(name, src)
    srcp = d / "main.yev"
    r = run([YEVC, "build", str(srcp), "-o",
             str(d / "bin0")])
    check(r.returncode == 0, f"{name} stage0 build",
          r.stderr[-1500:])
    r = run([str(d / "bin0")], cwd=d)
    check(r.returncode == 101
          and "UTF-8 character boundary" in r.stderr,
          f"{name} stage0 boundary trap",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")
    asm = d / "prog.s"
    r = run([str(TOOLS["compiler"]), str(srcp), str(asm)])
    check(r.returncode == 0,
          f"{name} selfhost compiler", r.stderr[-1500:])
    link(asm, d / "bin1")
    r = run([str(d / "bin1")], cwd=d)
    check(r.returncode == 101
          and "UTF-8 character boundary" in r.stderr,
          f"{name} selfhost boundary trap",
          f"{r.returncode} {r.stdout!r} {r.stderr[:300]!r}")


# ---- static markers ----------------------------------
def static_checks():
    for rel in ("runtime/yev_rt.s",
                "runtime/yev_rt_syscall.s",
                "runtime/yev_rt_aarch64.s"):
        t = (ROOT / rel).read_text()
        check("closure71-a" in t and ".Lslice71_scan" in t
              and ".Lslice71_die" in t,
              f"{rel} validity-gated slice")
    comp = (ROOT / "selfhost" / "compiler.yev").read_text()
    check(".Lyev_slice71_check" in comp
          and "Closure71-a slice semantics" in comp,
          "selfhost slice + header truth")
    for name in ("parser", "checker", "compiler"):
        t = (ROOT / "selfhost" / f"{name}.yev").read_text()
        check("bare_count" in t
              and "Option::Some(make(7))" in t,
              f"{name} bare-temp + Option inference")
    yir = (ROOT / "src" / "yir.rs").read_text()
    check("Closure71-a: the Some arm" in yir
          and "Closure71-a: a bare owned temporary" in yir,
          "stage0 Option terminator + bare temp")
    doc = (ROOT / "docs" / "closure71-a.md").read_text()
    for needle in ("fe24f98", "162", "Remainders",
                   "byte buffer", "Option", "bare"):
        check(needle in doc, f"docs/closure71-a.md {needle}")
    check(len(list((ROOT / "std").glob("*.yev"))) == 162,
          "no new std units (162)")
    # Fragment sync, as check_closure70_a.py.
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
    # AArch64 emission carries the gated scan (assembled
    # with clang in other tracks, not executed here).
    d = fixture("aarch64_slice", BINARY_SLICE)
    r = run([YEVC, "emit-asm-aarch64",
             str(d / "main.yev")])
    check(r.returncode == 0
          and ".Lslice71_scan" in r.stdout,
          "aarch64 asm carries validity-gated slice",
          r.stderr[-1000:])


# ---- probes ------------------------------------------
BINARY_SLICE = r'''
fn main() -> Int {
    var s = byte_string(137) + byte_string(80)
        + byte_string(78) + byte_string(71)
        + byte_string(200) + byte_string(169)
        + byte_string(65);
    let mid = s.slice(1, 5);
    println(mid.len());
    println(mid.byte_at(0));
    println(mid.byte_at(3));
    let tail = s.slice(4, s.len());
    println(tail.len());
    println(tail.byte_at(0));
    println(s.byte_slice(2, 6).len());
    return 0;
}
'''

INVALID_VARIANTS = r'''
fn show(s: &String, a: Int, b: Int) -> Unit {
    let part = s.slice(a, b);
    println(part.len());
    if part.len() > 0 {
        println(part.byte_at(0));
    }
}
fn main() -> Int {
    // Overlong 2-byte form: invalid UTF-8, byte buffer.
    show(&(byte_string(192) + byte_string(128)
        + byte_string(65)), 1, 3);
    // Surrogate bytes ED A0 80: invalid.
    show(&(byte_string(237) + byte_string(160)
        + byte_string(128) + byte_string(66)), 1, 4);
    // Truncated 3-byte sequence at end: invalid.
    show(&(byte_string(65) + byte_string(226)
        + byte_string(130)), 1, 3);
    // Valid prefix, invalid later: whole string is a
    // byte buffer, interior bounds slice as bytes.
    show(&("سلام" + byte_string(255)), 1, 3);
    // Empty slice inside a valid character: empty.
    println("سلام".slice(1, 1).len());
    println("سلام".slice(3, 3).len());
    // Boundary slices of valid text keep exact meaning.
    println("سلام".slice(0, 2).len());
    println("سلام".slice(2, 8).len());
    return 0;
}
'''

VALID_TRAP = r'''
fn main() -> Int {
    println("سلام".slice(1, 3).len());
    return 0;
}
'''

EMOJI_TRAP = r'''
fn main() -> Int {
    let s = "a😀b";
    println(s.slice(2, 5).len());
    return 0;
}
'''

RAII_HEAD = r'''
struct Res { n: Int, }
impl Res {
    fn drop(self: &mut Self) -> Unit { println(self.n); }
}
fn make(n: Int) -> Res { return Res { n: n }; }
'''

BARE_TEMP = RAII_HEAD + r'''
fn main() -> Int {
    make(3);
    println("after-bare");
    Res { n: 4 };
    println("after-lit");
    [make(5), make(6)];
    println("after-list");
    Option::Some(make(7));
    println("after-option");
    return 0;
}
'''

OPTION_DROP = RAII_HEAD + r'''
fn take_opt(x: Option<Res>) -> Int { return 1; }
fn main() -> Int {
    let a = Option::Some(make(7));
    println("mid");
    let b: Option<Res> = Option::None;
    println(take_opt(Option::Some(make(8))));
    println("end");
    return 0;
}
'''

EXACTLY_ONCE = RAII_HEAD + r'''
fn take(r: Res) -> Int { return r.n; }
fn main() -> Int {
    println(take(make(4)));
    var a = make(1);
    a = make(2);
    println(a.n);
    println("end");
    return 0;
}
'''

EXAMPLE_WANT = (
    "PNG\n4\n200\n255\n2\n0\nclose 1\nafter bare\n"
    "inside\nclose 2\nafter option\nheld 3\nclose 3\n")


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
                 / "closure71_a.yev").read_text())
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
    differential("binary_slice", BINARY_SLICE,
                 "4\n80\n200\n3\n200\n4\n")
    differential("invalid_variants", INVALID_VARIANTS,
                 "2\n128\n3\n160\n2\n226\n2\n179\n"
                 "0\n0\n2\n6\n")
    trap("valid_trap", VALID_TRAP)
    trap("emoji_trap", EMOJI_TRAP)
    differential("bare_temp", BARE_TEMP,
                 "3\nafter-bare\n4\nafter-lit\n6\n5\n"
                 "after-list\n7\nafter-option\n")
    differential("option_drop", OPTION_DROP,
                 "mid\n8\n1\nend\n7\n")
    differential("exactly_once", EXACTLY_ONCE,
                 "4\n4\n1\n2\nend\n2\n")
    differential(
        "example",
        (ROOT / "examples" / "closure71_a.yev").read_text(),
        EXAMPLE_WANT)
    fixed_point()
    print(f"closure71-a: {CHECKS[0]}/{CHECKS[0]} "
          "checks passed")


if __name__ == "__main__":
    main()
