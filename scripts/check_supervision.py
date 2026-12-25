#!/usr/bin/env python3
"""Supervision/structured-concurrency/generic-actor check:
acceptance, rejection, stress (tests/supervision/supervision.py)
plus the outside-developer trial example. Criteria and honest
limits: docs/SUPERVISION.md."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd):
    print("==", " ".join(cmd))
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("FAILED:", " ".join(cmd))
        sys.exit(1)


run([sys.executable, "tests/supervision/supervision.py"])

print("== examples/supervision.yev")
r = subprocess.run(
    [os.path.join(ROOT, "target", "debug", "yevc"), "run",
     "examples/supervision.yev"],
    cwd=ROOT, capture_output=True, text=True, timeout=60)
expected = ["region ready", "1", "250", "me", "250", "3", "1", "0",
            "120", "1", "order 2 has no price"]
assert r.returncode == 0, f"example exit {r.returncode}\n{r.stdout}\n{r.stderr}"
assert r.stdout.splitlines() == expected, \
    f"example got {r.stdout.splitlines()}, expected {expected}"
print("[ok] example supervision.yev")
print("CHECK SUPERVISION PASSED")
