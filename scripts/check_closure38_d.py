#!/usr/bin/env python3
"""Closure batch 38 track D: whole-project error sweep.

Sweep summary (base 05db5cf, batch 37):
- cargo test --release: 150 passed; clippy --release
  --all-targets clean; cargo fmt --check clean.
- yevc check on all 141 examples/*.yev: all ok.
- Recent check scripts (closure30-37 sample): pass except
  closure34_d (AA thresholds stale after batch 37 cut text
  supersampling to 2x) and closure36_d (std docs not
  regenerated after batch 37 removed gfx_font_data_0..4).
  closure32_a/b/c and check_closure_docs exceeded the
  sweep's per-script cap (self-host fixed point / full
  docs compile under parallel load), not failures.
- Older scripts sampled (closure15-19_a, deepen, lang_wave,
  m5, next): failures are superseded reject cases, e.g.
  @deprecated trait methods (implemented batch 28),
  contracts on async/lazy fn (supported later, see
  docs/SPEC_COVERAGE.md ch.12) -- stale, not regressions.
  After fix 2 below, check_closure17_a is down to exactly
  6 such stale rejects (macro collision/sibling-macro
  rules relaxed in closure24, @deprecated trait method
  in batch 28); its accept cases pass again.
  check_spec fails in a fresh tree only because
  studio/target/debug/yev-studio is not built (documented
  prerequisite of tests/tools_spec_e2e.py).
- README claims verified: 118 std units = 118 docs/std
  pages = 118 examples/std programs, 105 locales,
  498 IANA zones, all README links/assets present,
  quick-start hello builds/runs. No TODO/FIXME/
  unimplemented!/todo! in src/ or std/.

Real errors fixed in this track, checked below:
1. UTF-8 BOM at file start was E001 in Stage 0 and garbage
   in the self-host tools; now skipped in src/lexer.rs and
   selfhost/{lexer,parser,checker,compiler}.yev.
2. Self-host parser rejected imported files using `macro`
   (and other meta constructs): its closure25 import-syntax
   check used lt_desugar only, not full meta expansion.
3. docs/std/{gfx,README}.md regenerated (batch 37 drift).
4. closure34_d AA thresholds updated for 2x supersampling.
5. .gitignore covers check_closure_docs.py temp extracts
   left behind by a killed run.

Sequential; scratch under target/check-tmp/closure38-d.
"""
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "target" / "check-tmp" / "closure38-d"
YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name
          + (f" {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def run(cmd, cwd=None, timeout=600):
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run(cmd, cwd=cwd, capture_output=True,
                          text=True, timeout=timeout, env=env)


TMP.mkdir(parents=True, exist_ok=True)

# --- static sweep invariants ---
std = sorted((ROOT / "std").glob("*.yev"))
pages = [p for p in (ROOT / "docs/std").glob("*.md")
         if p.stem not in ("README", "STATUS")]
ex_std = sorted((ROOT / "examples/std").glob("*.yev"))
check("118 std units / docs pages / std examples",
      len(std) == len(pages) == len(ex_std) == 118,
      f"{len(std)}/{len(pages)}/{len(ex_std)}")
readme = (ROOT / "README.md").read_text()
links = [a or b for a, b in re.findall(
    r'\]\(([^)#]+)(?:#[^)]*)?\)|src="([^"]+)"', readme)
    if not (a or b).startswith("http")]
check("README relative links/assets exist",
      all((ROOT / p).exists() for p in links),
      str([p for p in links if not (ROOT / p).exists()]))
todo = []
for base in ("src", "std"):
    for p in (ROOT / base).rglob("*"):
        if p.is_file() and p.suffix in (".rs", ".yev"):
            if re.search(r"TODO|FIXME|unimplemented!|todo!",
                         p.read_text(errors="ignore")):
                todo.append(str(p.relative_to(ROOT)))
check("no TODO/FIXME/unimplemented in src/std", not todo,
      str(todo[:5]))
bad_py = []
for p in sorted((ROOT / "scripts").glob("*.py")):
    try:
        compile(p.read_text(), str(p), "exec")
    except SyntaxError as e:
        bad_py.append(f"{p.name}: {e}")
check("all scripts/*.py parse", not bad_py, str(bad_py[:3]))
check(".gitignore covers docs temp extracts",
      ".check_closure_docs_*.yev"
      in (ROOT / ".gitignore").read_text())

# --- generated std docs are fresh (batch 37 drift) ---
r = run([sys.executable, "scripts/gen_std_docs.py", "--check"],
        cwd=ROOT, timeout=300)
check("gen_std_docs --check", r.returncode == 0,
      (r.stdout + r.stderr)[-300:])

# --- BOM: Stage 0 accepts, runs; malformed input no panic ---
bom = TMP / "bom.yev"
bom.write_bytes(b"\xef\xbb\xbffn main() -> Int {"
                b' println("bom ok"); return 0; }')
r = run([str(YEVC), "run", str(bom)], timeout=120)
check("Stage 0 runs BOM file",
      r.returncode == 0 and "bom ok" in r.stdout,
      r.stderr[-300:])
for name, src in [
        ("unclosed_str", 'fn main() -> Int { println("x); }'),
        ("deep_nest", "fn main() -> Int { return "
         + "(" * 300 + "1" + ")" * 300 + "; }"),
        ("bad_import", 'import "no/such.yev";\n'
         "fn main() -> Int { return 0; }")]:
    p = TMP / f"{name}.yev"
    p.write_text(src)
    r = run([str(YEVC), "check", str(p)], timeout=120)
    check(f"malformed {name}: diagnostic, no panic",
          r.returncode == 1 and "panicked" not in r.stderr,
          f"rc={r.returncode} {r.stderr[-200:]}")

# --- self-host parser: imported macro + BOM parity ---
parser_exe = TMP / "parser"
r = run([str(YEVC), "build", str(ROOT / "selfhost/parser.yev"),
         "-o", str(parser_exe)], timeout=900)
check("build selfhost parser", r.returncode == 0,
      r.stderr[-300:])
if r.returncode == 0:
    case = TMP / "case"
    case.mkdir(exist_ok=True)
    (case / "lib.yev").write_text(
        "fn helper(x: Int) -> Int { return x + 1; }\n"
        "macro triple(x) => x * 3;\n"
        '@deprecated("gone") fn old_fn() -> Int'
        " { return 9; }\n")
    (case / "main.yev").write_text(
        'import "lib.yev" as lib;\n'
        "fn main() -> Int {"
        ' println(f"{lib::triple!(7)}"); return 0; }')
    r = run([str(parser_exe), "main.yev"], cwd=case,
            timeout=300)
    check("selfhost parser accepts imported macro file",
          r.returncode == 0, r.stderr[-300:])
    r = run([str(parser_exe), str(bom)], timeout=300)
    check("selfhost parser accepts BOM file",
          r.returncode == 0, r.stderr[-300:])

# --- stale-threshold / docs scripts green again ---
for script in ("scripts/check_closure34_d.py",
               "scripts/check_closure36_d.py"):
    r = run([sys.executable, script], cwd=ROOT, timeout=900)
    check(f"{script} passes", r.returncode == 0,
          (r.stdout + r.stderr)[-400:])

print(f"\n{'ALL OK' if not fails else 'FAILURES: ' + str(fails)}")
sys.exit(1 if fails else 0)
