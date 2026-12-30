#!/usr/bin/env python3
"""Closure70-d: CI + docs audit (batch70 track D).

Pins what this batch fixed so it cannot silently regress:

1. CI exists (.github/workflows/ci.yml) and runs fmt --check,
   clippy -D warnings, cargo test --release and the mandatory
   check suite, on push to main and on pull requests.
2. scripts/run_checks.py is the unified sequential runner: a
   mandatory list with a timeout per check, every listed script
   present, none of them asserting the stale 118-unit count,
   and --list working. Historical dated probes stay out of the
   mandatory set by design (docs/README.md explains why).
3. Counts agree with the tree everywhere current-facing:
   162 std units, 162 with examples, 325 examples total
   (163 root + 162 std) in README, the library guide and
   examples/README; generated docs/std pages fresh.
   (Header counts corrected batch71-d; the assertions below
   were already updated when batch70-b landed 162/162.)
4. Stale docs are labelled: docs/README.md separates current
   references from dated historical reports, and the reports
   it calls archive-bannered really carry the banner.
5. CONTRIBUTING names the real gates (run_checks.py, exact
   fmt/clippy/test commands) and the license is MIT in
   LICENSE, Cargo.toml, README and CONTRIBUTING alike
   (Cargo.toml previously said MIT OR Apache-2.0 with no
   Apache text anywhere in the repo).
6. closure50_c/51_c stale expectations stay fixed with their
   justifications: font glyph floor instead of exact 1477,
   exact curve length 2000 (closure52-c), slider taps offset
   for the closure54-c knob inset, no sibling-tree yevc
   fallback, and a missing yevc is a failure, not a skip.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
count = [0]


def check(name, cond):
    count[0] += 1
    print(("ok - " if cond else "FAIL - ") + name)
    if not cond:
        fails.append(name)


def read(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.exists() else ""


# --- 1. CI workflow -------------------------------------------------
ci = read(".github/workflows/ci.yml")
check("ci.yml exists", bool(ci))
for needle in ("push:", "pull_request:", "cargo fmt --all -- --check",
               "cargo clippy --release --all-targets",
               "-D warnings", "cargo test --release",
               "cargo build --release",
               "python3 scripts/run_checks.py",
               "timeout-minutes:"):
    check(f"ci.yml runs {needle!r}", needle in ci)

# --- 2. Sequential runner -------------------------------------------
runner = read("scripts/run_checks.py")
check("run_checks.py exists", bool(runner))
sys.path.insert(0, str(ROOT / "scripts"))
import run_checks  # noqa: E402

mandatory = run_checks.MANDATORY
check("mandatory list non-empty", len(mandatory) >= 5)
names = [n for n, _, _ in mandatory]
check("mandatory names unique", len(names) == len(set(names)))
for name, argv, timeout in mandatory:
    check(f"{name}: script exists", (ROOT / argv[0]).exists())
    check(f"{name}: timeout sane ({timeout}s)",
          60 <= timeout <= 7200)
    src = read(argv[0])
    # (this audit script itself contains the pattern as text)
    check(f"{name}: no stale 118-unit assertion",
          name == "closure70_d" or not re.search(
              r"len\(units\) == 118|units == 118|"
              r"== 118.*std|118 std units.*check", src))
for needed in ("gen_std_docs", "closure50_c", "closure51_c",
               "closure_docs", "closure70_d"):
    check(f"mandatory includes {needed}", needed in names)
r = subprocess.run([sys.executable, "scripts/run_checks.py", "--list"],
                   cwd=ROOT, capture_output=True, text=True)
check("run_checks --list works",
      r.returncode == 0 and "closure70_d" in r.stdout)
r = subprocess.run([sys.executable, "scripts/run_checks.py",
                    "--only", "no_such_check"],
                   cwd=ROOT, capture_output=True, text=True)
check("run_checks rejects unknown --only", r.returncode == 2)

# --- 3. Counts -------------------------------------------------------
units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
std_ex = sorted(p.stem for p in (ROOT / "examples/std").glob("*.yev"))
root_ex = sorted(p.stem for p in (ROOT / "examples").glob("*.yev"))
check("162 std units", len(units) == 162)
check("162 std examples", len(std_ex) == 162)
check("163 root examples", len(root_ex) == 163)
check("325 examples total", len(root_ex) + len(std_ex) == 325)
readme = read("README.md")
check("README 325 (163+162)",
      "325 runnable programs (163 at the root" in readme
      and "162 standard-library examples" in readme)
check("README 162 units", "162 std units" in readme
      and "162 units in `std/`" in readme)
guide = read("docs/guide/13-standard-library.md")
check("library guide 162/162",
      "162 units in `std/`" in guide
      and "All 162 units" in guide
      and "131 units" not in guide)
check("examples/README 162/162",
      "162 وحدة" in read("examples/README.md")
      and "الـ162" in read("examples/README.md"))
missing = [u for u in units if u not in std_ex]
check("0 units without example", len(missing) == 0)
r = subprocess.run([sys.executable, "scripts/gen_std_docs.py",
                    "--check"], cwd=ROOT, capture_output=True,
                   text=True)
check("generated std docs fresh", r.returncode == 0)

# --- 4. Stale-doc labelling ------------------------------------------
index = read("docs/README.md")
check("docs/README.md index exists", bool(index))
check("index separates current vs dated",
      "Current references" in index
      and "Dated reports" in index
      and "118" in index and "162" in index)
for rel in ("docs/NEXT.md", "docs/ROADMAP.md",
            "docs/SPEC_COVERAGE.md"):
    check(f"{rel} carries archive banner",
          "أرشيفية" in read(rel)[:600])
check("README labels wave/closure reports as snapshots",
      "dated snapshots" in readme and "docs/README.md" in readme)

# --- 5. CONTRIBUTING + license ---------------------------------------
contrib = read("CONTRIBUTING.md")
check("CONTRIBUTING uses run_checks.py",
      "python3 scripts/run_checks.py" in contrib)
check("CONTRIBUTING exact fmt/clippy gates",
      "cargo fmt --all -- --check" in contrib
      and "cargo clippy --release --all-targets -j2 -- -D warnings"
      in contrib)
check("CONTRIBUTING no glob-as-command",
      "python3 scripts/check_*.py" not in contrib)
check("LICENSE is MIT text",
      read("LICENSE").startswith("MIT License"))
check("Cargo.toml license MIT",
      'license = "MIT"' in read("Cargo.toml"))
check("README license MIT", "[MIT License](LICENSE)" in readme)
check("CONTRIBUTING license MIT",
      "[MIT License](LICENSE)" in contrib)
check("no stray Apache claim",
      "Apache" not in read("Cargo.toml"))

# --- 6. closure50_c / 51_c fixes --------------------------------------
c50 = read("scripts/check_closure50_c.py")
c51 = read("scripts/check_closure51_c.py")
check("50c glyph floor, not exact 1477",
      "font glyph count >= 1477" in c50)
check("50c exact curve length 2000 justified",
      '"big_curve_len": 2000' in c50 and "closure52-c" in c50)
check("51c slider taps offset for 54c inset",
      "slider_inset" in c51 and "closure54-c" in c51)
for label, src in (("50c", c50), ("51c", c51)):
    check(f"{label}: no sibling-tree yevc fallback",
          'parent / "yev"' not in src)
    check(f"{label}: missing yevc fails, never skips",
          "skip - yevc not built" not in src
          and "probe must not skip" in src)

print(f"closure70-d checks: {count[0]} run, {len(fails)} failures")
sys.exit(1 if fails else 0)
