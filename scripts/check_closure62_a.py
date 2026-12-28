#!/usr/bin/env python3
r"""Closure62-a: UTF-8 slice trap regressions.

Every defect below was reproduced against the base
compiler (bd1079d) before fixing:

1. The closure61-a slice boundary check treated bound 0
   as inside a character when the first byte was a UTF-8
   continuation byte (128..191), so the identity copy
   `s.slice(0, s.len())` -- and the empty `s.slice(0, 0)`
   -- trapped on binary strings. That broke
   tests/mobile/mobile_ui_test.yev (and check_closure48_c)
   at render/ppm: mui_save_ppm copies pixel-row chunks
   with mui_copy = slice(0, len), and a chunk whose first
   red byte was 128..191 trapped. Bound 0 (and an end
   bound of 0) is always a boundary in all three
   runtimes; interior bounds inside a multi-byte
   character still trap exactly as closure61-a made them.
2. The debugger's injected YEV helpers sliced byte by
   byte (`s.slice(i, i + 1)`, prefix `reply.slice(0,
   want.len())`), so a breakpoint snapshot of an Arabic
   String/List<String> local trapped and killed the
   debugged program. The helpers now use
   byte_at/byte_string/starts_with.
3. The self-hosted compiler (lexer/parser/checker/
   compiler .yev) used the same prefix/suffix,
   fixed-width and single-byte slice patterns over
   source text, so it trapped on ordinary Arabic
   programs: `println("سلام")`, `let s="سلام";` (the
   `="س` three-byte symbol scan cut inside س). Those
   sites now compare bytes (bytes_at_eq) or copy single
   bytes with byte_string; token/range slices whose
   bounds sit on ASCII separators are unchanged.

Declared remainders: std/* prefix-slice sites are the
other tracks' audit (identity slice(0, len) copies are
safe again after fix 1); the mobile template's
yev_template_escape byte-slice is track D's; the
self-host generated runtime still has no slice boundary
trap of its own (parity), and String.upper/lower/trim
stay ASCII-only as before.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=300, stdin=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin)


# --- structural ---
for rt in ("yev_rt.s", "yev_rt_syscall.s", "yev_rt_aarch64.s"):
    text = (ROOT / "runtime" / rt).read_text()
    check(f"{rt} bound 0 is a boundary",
          "closure62-a: bound 0 is always a boundary" in text
          and "string slice is not on a UTF-8 character boundary"
          in text)
debugger = (ROOT / "src" / "debugger.rs").read_text()
check("debugger helpers byte-wise",
      "s.slice(i, i + 1)" not in debugger
      and "reply.slice(0, want.len())" not in debugger
      and "byte_string(b)" in debugger)
for name in ("lexer.yev", "parser.yev", "checker.yev",
             "compiler.yev"):
    text = (ROOT / "selfhost" / name).read_text()
    check(f"selfhost/{name} bytes_at_eq, no fixed-width slice",
          "fn bytes_at_eq" in text
          and "slice(start, start + 3)" not in text.replace(
              "text: src.slice(start, start + 3)", "")
          and ".slice(i, i + 1)" not in text
          and "slice(0, prefix.len())" not in text
          and "slice(s.len() - suffix.len()" not in text)
del debugger

YEVC = pathlib.Path(os.environ.get("YEVC", ""))
if not YEVC.is_file():
    YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.is_file():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.is_file():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure62-a structural")
    sys.exit(1 if fails else 0)
YEVC = str(YEVC)

PROBE = r'''
fn main() -> Int {
    // identity copy + empty slice of a binary string whose
    // first byte is a UTF-8 continuation byte (150)
    let row = byte_string(150) + byte_string(10)
        + byte_string(200);
    let copy = row.slice(0, row.len());
    println(to_string(copy.len()) + " "
        + to_string(copy.byte_at(0)) + " "
        + to_string(copy.byte_at(2)));
    println(to_string(row.slice(0, 0).len()));
    println(to_string(byte_string(191).slice(0, 1).byte_at(0)));
    // character-boundary slices keep their byte meaning
    println("héllo".slice(1, 3));
    println("سلام".slice(0, 4));
    println("[" + "سلام".slice(8, 8) + "]");
    return 0;
}
'''
EXPECTED = "3 150 200\n0\n191\né\nسل\n[]\n"

TRAPS = [
    ("interior start bound", '"héllo".slice(2, 4)'),
    ("interior end bound", '"héllo".slice(0, 2)'),
    ("arabic interior bound", '"سلام".slice(0, 3)'),
    ("binary interior bound",
     '(byte_string(150) + byte_string(150)).slice(1, 2)'),
]

ARABIC_SRC = (
    'fn سلام() -> Int { return 7; }\n'
    'fn main() -> Int { let s="سلام"; println("سلام عليكم"); '
    'println(s); let قيمة=سلام(); println(to_string(قيمة)); '
    'if قيمة==7 { println("نعم"); } return 0; }\n'
)

DEBUG_SRC = r'''
fn show() -> Int {
    var name = "إبراهيم";
    var tags = ["سلام", "hi"];
    println(name);
    return tags.len();
}
fn main() -> Int {
    println(to_string(show()));
    return 0;
}
'''

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("probe" + label.replace("-", "_"))
        r = run([YEVC, "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {label}", r.returncode == 0,
              r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"probe output {label}",
                  r.returncode == 0 and r.stdout == EXPECTED,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
        r = run([YEVC, emit, str(probe)])
        check(f"{emit} probe", r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    r = run([YEVC, "fmt", str(probe)])
    check("fmt probe", r.returncode == 0, r.stderr)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (probe)", r2.stdout == r.stdout)
    for name, expr in TRAPS:
        f = tmp / "trap.yev"
        f.write_text("fn main() -> Int { println(" + expr
                     + "); return 0; }\n")
        exe = tmp / "trap"
        r = run([YEVC, "build", str(f), "-o", str(exe)])
        check(f"trap builds ({name})", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"trap fires ({name})",
                  r.returncode == 101
                  and "not on a UTF-8 character boundary" in r.stderr,
                  r.stdout + r.stderr)
    # debugger snapshot of Arabic locals
    dbg = tmp / "dbg.yev"
    dbg.write_text(DEBUG_SRC)
    r = run([YEVC, "debug", str(dbg), "--break", "show"],
            stdin="step\nstep\nstep\nlocals\ncontinue\n")
    check("debug Arabic locals snapshot",
          r.returncode == 0 and 'name="إبراهيم"' in r.stdout
          and 'tags=["سلام", "hi"]' in r.stdout
          and "program exited ok" in r.stdout,
          r.stdout + r.stderr)
    # self-host lexer/parser/checker on an Arabic program
    ar = tmp / "ar.yev"
    ar.write_text(ARABIC_SRC)
    for tool, args, needle in (
            ("lexer", [str(ar)], "ident:سلام"),
            ("parser", [str(ar), "--compact"], '(str "سلام عليكم")'),
            ("checker", [str(ar)], "ok:")):
        exe = tmp / ("sh" + tool)
        r = run([YEVC, "build", str(ROOT / "selfhost" / (tool + ".yev")),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            r = run([str(exe)] + args)
            check(f"selfhost {tool} Arabic program",
                  r.returncode == 0 and needle in r.stdout,
                  r.stdout + r.stderr)
    # priority regression: mobile UI render/ppm suite
    exe = tmp / "mobile_ui_test"
    r = run([YEVC, "build",
             str(ROOT / "tests" / "mobile" / "mobile_ui_test.yev"),
             "-o", str(exe)])
    check("mobile_ui_test builds", r.returncode == 0, r.stderr)
    if r.returncode == 0:
        r = run([str(exe)], timeout=180)
        check("mobile_ui_test render/ppm (323 checks)",
              r.returncode == 0 and "ALL CHECKS PASSED" in r.stdout,
              r.stdout[-1000:] + r.stderr)

print(f"{'FAIL' if fails else 'PASS'} closure62-a"
      + (f" ({len(fails)} failures)" if fails else ""))
sys.exit(1 if fails else 0)
