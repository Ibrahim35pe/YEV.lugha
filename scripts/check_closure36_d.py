#!/usr/bin/env python3
"""Closure batch 36 track D check: README claims, generated std
docs/status, device acceptance checklist.

Verifies, without compiling anything:
- scripts/gen_std_docs.py --check passes (pages fresh; unit and
  component counts match docs/std-status.tsv and the audit
  totals recorded there);
- every std unit has a docs/std page, a runnable example in
  examples/std/, and a row in docs/std/STATUS.md;
- README claims stay narrowed to evidence: unit count matches
  std/, every docs/assets image and docs link it references
  exists, and the previously overbroad claims (standalone unit
  per engine, yevc mobile packaging, bare `yevc test`) are gone;
- docs/DEVICE_ACCEPTANCE.md records date/device/OS and covers
  install, open, each capability, and data persistence.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
failures = []


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}"
          + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(name)


units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
check("118 std units", len(units) == 118, str(len(units)))

gen = subprocess.run(
    [sys.executable, "scripts/gen_std_docs.py", "--check"],
    cwd=ROOT, capture_output=True, text=True)
check("gen_std_docs --check (fresh pages, counts match)",
      gen.returncode == 0, (gen.stdout + gen.stderr).strip()[:400])
print("     " + gen.stdout.strip())

missing_pages = [u for u in units
                 if not (ROOT / "docs/std" / f"{u}.md").exists()]
check("every unit has a docs/std page", not missing_pages,
      ", ".join(missing_pages))
missing_examples = [u for u in units
                    if not (ROOT / "examples/std" / f"{u}.yev").exists()]
check("every unit has a runnable example", not missing_examples,
      ", ".join(missing_examples))

status = (ROOT / "docs/std/STATUS.md").read_text(encoding="utf-8") \
    if (ROOT / "docs/std/STATUS.md").exists() else ""
rows = re.findall(r"^\| \[`([a-z0-9_]+)`\]", status, re.M)
check("STATUS.md lists every unit once", sorted(rows) == units,
      f"{len(rows)} rows")
check("STATUS.md reconciles component counter",
      "5 components" in status and "32" in status)

readme = (ROOT / "README.md").read_text(encoding="utf-8")
check("README unit count matches std/",
      f"{len(units)} units" in readme
      and f"{len(units)} std units" in readme)
for asset in sorted(set(re.findall(r"docs/assets/[\w.-]+", readme))):
    check(f"README asset exists: {asset}", (ROOT / asset).exists())
for link in sorted(set(re.findall(r"\]\((docs/[\w./-]+)\)", readme))):
    check(f"README link exists: {link}", (ROOT / link).exists())
check("README: no standalone-unit-per-engine claim",
      "own standalone unit" not in readme)
check("README: yevc mobile not claimed to package APK/AAB",
      "yevc mobile` tooling for building and packaging" not in readme
      and "scripts/build_android_app.py" in readme)
check("README: quick start has no bare `yevc test`",
      not re.search(r"yevc test\s*\n", readme))
check("README: English only (no Arabic script)",
      not re.search(r"[\u0600-\u06ff]", readme))
check("README: links generated std reference and status",
      "docs/std/README.md" in readme and "docs/std/STATUS.md" in readme)

device = (ROOT / "docs/DEVICE_ACCEPTANCE.md").read_text(encoding="utf-8") \
    if (ROOT / "docs/DEVICE_ACCEPTANCE.md").exists() else ""
for needle in ("Date (YYYY-MM-DD)", "Device (make / model)",
               "OS (Android version / API level)", "APK sha256",
               "## 1. Install", "## 2. Open and first frame",
               "## 4. Capabilities", "## 5. Data persistence",
               "TalkBack", "Deep link", "Keystore", "force-stop",
               "reboot"):
    check(f"device checklist covers: {needle}", needle in device)

print(f"\ncheck_closure36_d: {len(failures)} failures")
sys.exit(1 if failures else 0)
