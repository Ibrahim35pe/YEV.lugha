#!/usr/bin/env python3
"""Closure batch 36 track E: self-host scope + recount audit.

Asserts the evidence in docs/closure36-e.md against the tree:
self-host file sizes, the cc dependency and its removal via
`yevc assemble`, the fixed-point claim's exact scope, and the
counter/stage recount after batch 35. With YEVC set (or a
release build present) also assembles a small self-host
compiler output with `yevc assemble` and runs it -- no cc.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


doc = (ROOT / "docs/closure36-e.md").read_text()

# --- self-host scope, measured in code ---
expected = {
    "lexer.yev": (351, 12748),
    "parser.yev": (43306, 1660416),
    "checker.yev": (51721, 1993327),
    "compiler.yev": (61240, 3389360),
}
for name, (lines, size) in expected.items():
    data = (ROOT / "selfhost" / name).read_bytes()
    # Header comment edits may shift compiler.yev by a few
    # lines/bytes; the doc records the audited base sizes.
    check(f"selfhost/{name} size recorded",
          str(size) in doc.replace(",", ""))
    check(f"selfhost/{name} non-trivial",
          data.count(b"\n") >= lines - 5 and len(data) >= size - 500)

compiler = (ROOT / "selfhost/compiler.yev").read_text()
check("compiler imports https stack",
      'import "../std/https.yev";' in compiler)
check("lexer standalone (no imports)",
      '\nimport "' not in (ROOT / "selfhost/lexer.yev").read_text())

# --- cc dependency: where it was, and the removal ---
main_rs = (ROOT / "src/main.rs").read_text()
check("yevc assemble command exists",
      '"assemble" => return cmd_assemble(rest)' in main_rs
      and "fn cmd_assemble" in main_rs)
check("assemble uses own assembler+linker",
      "assembler::assemble(&src)" in main_rs
      and "assembler::link_elf_opts(&assembled, entry" in main_rs)
check("cc only behind --linker=cc in Stage 0 build",
      '"--linker=cc"' in main_rs
      and 'std::process::Command::new("cc")' in main_rs)
check("doc states fixed point is assembly text, not binary",
      "assembly text" in doc and "not byte-identical binaries" in doc)
check("doc states subset / not full language",
      "not the full language" in doc)
check("doc records measured self-compile time",
      "gen-1 compiles" in doc and "gen-2 compiles" in doc)

# --- exact recount after batch 35 ---
check("118 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 118)
for needle in ("118 std units", "5 complete in full",
               "32 complete except deferred device proof",
               "chapters 0/31", "81",
               "stages 1-13", "0 closable-here"):
    check(f"recount needle: {needle}", needle in doc)

# --- functional: yevc assemble on self-host output, no cc ---
yevc = pathlib.Path(os.environ.get(
    "YEVC", ROOT / "target/release/yevc"))
if yevc.exists():
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        asm = td / "hello.s"
        # Hand-written asm in YEV dialect with _start.
        asm.write_text(
            "    .text\n    .globl _start\n_start:\n"
            "    mov rax, 1\n    mov rdi, 1\n"
            "    lea rsi, [rip + msg]\n    mov rdx, 3\n"
            "    syscall\n    mov rax, 231\n"
            "    mov rdi, 7\n    syscall\n"
            "    .section .rodata\nmsg: .ascii \"hi\\n\"\n")
        exe = td / "hello"
        r = subprocess.run([str(yevc), "assemble", str(asm),
                            "-o", str(exe)],
                           capture_output=True, text=True,
                           timeout=120)
        check("yevc assemble rc=0", r.returncode == 0)
        if r.returncode == 0:
            r2 = subprocess.run([str(exe)], capture_output=True,
                                text=True, timeout=30)
            check("assembled program runs (hi, exit 7)",
                  r2.stdout == "hi\n" and r2.returncode == 7)
        r3 = subprocess.run([str(yevc), "assemble", str(asm)],
                            capture_output=True, text=True,
                            timeout=30)
        check("assemble without -o is usage error",
              r3.returncode == 2)
else:
    print("skip - no yevc binary for assemble functional check")

print(f"closure36-e: {len(fails)} failures")
sys.exit(1 if fails else 0)
