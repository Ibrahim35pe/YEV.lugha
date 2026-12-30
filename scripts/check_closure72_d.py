#!/usr/bin/env python3
"""Closure batch 72 track D: docs/CI/audit coherence.

Pins the batch72-d fixes (docs/closure72-d.md): current counts
derived from the tree (162 std units, 165 root + 162 std = 327
examples, audit status 15/38/109 summing to the unit count),
docs/README.md and CLOSURE_PASS.md naming batch 71 (and batch 70
present, in order), closure71_a gated with SKIP_FIXED_POINT=1,
and CI job timeout above the runner's per-check timeout sum
with headroom for fmt/clippy/cargo test.
"""
import importlib.util
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
n = 0


def check(name, ok, detail=""):
    global n
    n += 1
    if not ok:
        fails.append(name)
        print(f"FAIL {name} {detail}")


def read(p):
    return (ROOT / p).read_text(errors="replace")


units = sorted((ROOT / "std").glob("*.yev"))
root_ex = sorted((ROOT / "examples").glob("*.yev"))
std_ex = sorted((ROOT / "examples" / "std").glob("*.yev"))
check("162 std units", len(units) == 162, str(len(units)))
check("165 root examples", len(root_ex) == 165, str(len(root_ex)))
check("162 std examples (one per unit)",
      len(std_ex) == 162 and
      {p.stem for p in std_ex} == {p.stem for p in units})
check("327 examples total", len(root_ex) + len(std_ex) == 327)

status = {}
for line in read("docs/std-status.tsv").splitlines():
    if line and not line.startswith("#"):
        f = line.split("\t")
        status[f[0]] = f[1]
from collections import Counter
c = Counter(status.values())
check("status covers every unit", set(status) == {p.stem for p in units})
check("audit counter 15/38/109",
      (c["1"], c["2"], c["3"]) == (15, 38, 109), str(dict(c)))
check("status sums to unit count", sum(c.values()) == len(units))
check("docs/std pages = units + index + status",
      len(list((ROOT / "docs" / "std").glob("*.md"))) == 164)

for f in ("README.md", "docs/README.md", "CONTRIBUTING.md"):
    s = read(f)
    check(f"{f}: no stale 143/323 counts",
          "143 of" not in s and "323 examples" not in s)
check("README counts current",
      "162 std units" in read("README.md")
      and "327 runnable" in read("README.md"))
dreadme = read("docs/README.md")
check("docs/README names closure71", "closure71.md" in dreadme)
check("docs/README log through batch 71",
      "through batch 71" in dreadme and "through batch 69" not in dreadme)
cp = read("docs/CLOSURE_PASS.md")
check("CLOSURE_PASS has Batch 70 and 71",
      "## Batch 70" in cp and "## Batch 71" in cp)
check("CLOSURE_PASS batches in order",
      cp.index("## Batch 69") < cp.index("## Batch 70")
      < cp.index("## Batch 71"))
check("closure72-d report exists",
      (ROOT / "docs" / "closure72-d.md").is_file())

spec = importlib.util.spec_from_file_location(
    "run_checks", ROOT / "scripts" / "run_checks.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
names = [name for name, _, _ in rc.MANDATORY]
for want in ("closure71_a", "closure71_b", "closure72_a", "closure72_b", "closure72_c",
             "closure71_d", "closure72_d", "closure_docs"):
    check(f"runner gates {want}", want in names)
check("closure71_a skips only fixed point in runner",
      rc.CHECK_ENV.get("closure71_a") == {"SKIP_FIXED_POINT": "1"})
check("closure70_a stays manual (not gated)", "closure70_a" not in names)
for name, argv, timeout in rc.MANDATORY:
    check(f"{name}: script exists", (ROOT / argv[0]).is_file())
    check(f"{name}: timeout sane", 60 <= timeout <= 7200)
total_min = sum(t for _, _, t in rc.MANDATORY) / 60
ci = read(".github/workflows/ci.yml")
m = re.search(r"timeout-minutes:\s*(\d+)", ci)
check("ci.yml has job timeout", m is not None)
job = int(m.group(1)) if m else 0
# Headroom beyond the check sum for fmt/clippy/cargo test/build.
check(f"CI timeout {job}m > per-check sum {total_min:.0f}m + 30m",
      job > total_min + 30)
for gate in ("cargo fmt --all -- --check", "cargo clippy",
             "cargo test --release", "scripts/run_checks.py"):
    check(f"CI runs {gate}", gate in ci)

print(f"check_closure72_d: {n - len(fails)}/{n} passed"
      + (f"; FAILED: {fails}" if fails else ""))
sys.exit(1 if fails else 0)
