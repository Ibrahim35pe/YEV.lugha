#!/usr/bin/env python3
"""Closure71-d: CI/docs/counts/runner coherence audit.

Pins what batch71 track D fixed so it cannot silently regress:

1. Counts agree everywhere current-facing: 162 std units, all
   162 with a runnable example, 325 examples total (163 root +
   162 std) — in README, docs/README.md (which still said
   143/19 after batch70-b landed 162/162), the library guide
   and examples/README; no current-facing file quotes the
   stale 143-example / 302-total / 19-without-example counts.
2. scripts/check_closure_docs.py matches that tree: it asserts
   162/162 examples (not 143), the guide wording that exists,
   >=187 documented examples, honours YEVC, reports a compile
   timeout as a failure instead of crashing, and invokes the
   SQLite trial examples with their documented arguments
   instead of running them bare ("cannot write database
   file" / "unknown mode" were invocation bugs in the check).
3. The mandatory runner gates batch70's checks (70_b, 70_c,
   70_d) and this audit, exports both YEVC and YEV_YEVC, and
   documents why closure70_a (self-host fixed-point re-proof)
   is a per-batch manual proof, not a per-change gate.
4. CI's job timeout stays above the sum of the runner's
   per-check timeouts (it did not: 180m job vs 230m of
   per-check timeouts), and CONTRIBUTING/README name exactly
   the gates CI runs, -j2 included — no stale
   `scripts/check_*.py` suite claim.
5. README's Documentation section labels SPEC_COVERAGE /
   CLOSURE_PASS / closure reports as dated snapshots (as
   docs/README.md does) instead of presenting them as current.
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


# --- 1. Counts -------------------------------------------------------
units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
std_ex = sorted(p.stem for p in (ROOT / "examples/std").glob("*.yev"))
root_ex = sorted(p.stem for p in (ROOT / "examples").glob("*.yev"))
check("162 std units", len(units) == 162)
check("162 std examples (162/162)", len(std_ex) == 162
      and set(std_ex) == set(units))
check("163 root examples", len(root_ex) == 163)
check("325 examples total", len(root_ex) + len(std_ex) == 325)

readme = read("README.md")
index = read("docs/README.md")
guide = read("docs/guide/13-standard-library.md")
check("README 325 (163+162)",
      "325 runnable programs (163 at the root" in readme
      and "162 standard-library examples" in readme)
check("docs/README 162/162 + 325 total",
      "all 162 with a runnable example" in index
      and "325 examples in total" in index)
check("library guide All 162",
      "All 162 units have a runnable" in guide)
current_facing = {
    "README.md": readme,
    "docs/README.md": index,
    "docs/guide/13-standard-library.md": guide,
    "examples/README.md": read("examples/README.md"),
    "CONTRIBUTING.md": read("CONTRIBUTING.md"),
}
for rel, text in current_facing.items():
    check(f"{rel}: no stale 143/302/19-example counts",
          not re.search(r"\b143\b|\b302\b|19 explicitly|"
                        r"other 19|no-example note", text))
r = subprocess.run([sys.executable, "scripts/gen_std_docs.py",
                    "--check"], cwd=ROOT, capture_output=True,
                   text=True)
check("generated std docs fresh", r.returncode == 0)

# --- 2. closure_docs invocation --------------------------------------
docs_check = read("scripts/check_closure_docs.py")
check("closure_docs asserts 162/162, not 143",
      "with_example == len(units)" in docs_check
      and "with_example == 143" not in docs_check)
check("closure_docs guide guard matches guide wording",
      "All {std_examples} units have a runnable" in docs_check)
check("closure_docs documented floor >=187",
      "len(jobs) >= 162 + 25" in docs_check)
check("closure_docs honours YEVC",
      'os.environ.get("YEVC"' in docs_check)
check("closure_docs compile timeout is a failure, not a crash",
      "compile-timeout" in docs_check)
for name in ("closure11_stage4.yev", "closure15_b.yev",
             "closure17_b.yev", "closure18_c.yev",
             "closure19_b.yev", "closure28_d.yev",
             "closure25_a.yev", "closure26_a_sqlite.yev"):
    check(f"closure_docs documented args for {name}",
          f'"{name}"' in docs_check)
check("closure_docs guards docs/README counts",
      "docs/README.md unit/example counts are stale"
      in docs_check)

# --- 3. Runner ---------------------------------------------------------
runner = read("scripts/run_checks.py")
sys.path.insert(0, str(ROOT / "scripts"))
import run_checks  # noqa: E402

names = [n for n, _, _ in run_checks.MANDATORY]
for needed in ("gen_std_docs", "closure50_c", "closure51_c",
               "closure69_a", "closure69_b", "closure69_c",
               "closure69_d", "closure70_b", "closure70_c",
               "closure_docs", "closure70_d", "closure71_b",
               "closure71_c", "closure71_d"):
    check(f"mandatory includes {needed}", needed in names)
check("mandatory names unique", len(names) == len(set(names)))
for name, argv, timeout in run_checks.MANDATORY:
    check(f"{name}: script exists", (ROOT / argv[0]).exists())
    check(f"{name}: timeout sane ({timeout}s)",
          60 <= timeout <= 7200)
check("runner exports YEVC and YEV_YEVC",
      'env["YEVC"]' in runner and 'env["YEV_YEVC"]' in runner)
check("runner documents closure70_a exclusion",
      "closure70_a" in runner and "fixed-point" in runner)
r = subprocess.run([sys.executable, "scripts/run_checks.py",
                    "--list"], cwd=ROOT, capture_output=True,
                   text=True)
check("run_checks --list shows closure71_d",
      r.returncode == 0 and "closure71_d" in r.stdout)

# --- 4. CI timeout arithmetic + exact gates ----------------------------
ci = read(".github/workflows/ci.yml")
m = re.search(r"timeout-minutes:\s*(\d+)", ci)
check("ci.yml has job timeout", m is not None)
job_minutes = int(m.group(1)) if m else 0
check_sum = sum(t for _, _, t in run_checks.MANDATORY)
check(f"CI timeout {job_minutes}m > per-check sum "
      f"{check_sum // 60}m",
      job_minutes * 60 > check_sum)
gates = ("cargo fmt --all -- --check",
         "cargo clippy --release --all-targets -j2 -- -D warnings",
         "cargo test --release -j2",
         "cargo build --release -j2",
         "python3 scripts/run_checks.py")
contrib = read("CONTRIBUTING.md")
for gate in gates:
    check(f"CI runs {gate!r}", gate in ci)
    check(f"CONTRIBUTING names {gate!r}", gate in contrib)
check("README names run_checks, no check_*.py suite claim",
      "python3 scripts/run_checks.py" in readme
      and "scripts/check_*.py` suite" not in readme)
check("CONTRIBUTING requires an example per new unit",
      "do not add a unit" in contrib
      and "either a runnable example" not in contrib)

# --- 5. README documentation labelling ---------------------------------
check("README labels coverage/closure docs as dated snapshots",
      "Dated snapshots" in readme
      and "docs/README.md" in readme
      and "docs/guide/" in readme)
check("docs/README dated list includes closure70",
      "closure70.md" in index)
check("closure70_d header counts corrected",
      "162 with examples, 325 examples total"
      in read("scripts/check_closure70_d.py"))
check("docs/closure71-d.md exists",
      bool(read("docs/closure71-d.md")))

print(f"closure71-d checks: {count[0]} run, {len(fails)} failures")
sys.exit(1 if fails else 0)
