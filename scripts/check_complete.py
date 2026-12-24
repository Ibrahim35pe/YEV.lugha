#!/usr/bin/env python3
"""Complete-wave check: meta, engines2, packages2, tools2 test suites."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = [
    ("meta", ["python3", "tests/meta/run_meta.py"]),
    ("engines2", ["python3", "tests/engines2/run_all.py"]),
    ("packages2", ["python3", "tests/packages2/run_tests.py"]),
    ("tools2", ["python3", "tests/tools2/cli_e2e.py"]),
]

failed = []
for name, cmd in SUITES:
    print(f"== {name}")
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        failed.append(name)

if failed:
    print("COMPLETE CHECK FAILED:", ", ".join(failed))
    sys.exit(1)
print("COMPLETE CHECK PASSED")
