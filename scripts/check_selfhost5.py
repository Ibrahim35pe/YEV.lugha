#!/usr/bin/env python3
"""Self-host wave 5 check: class inheritance in the
YEV-written checker/compiler, differentially against
Stage 0, with clear subset rejection of properties and
compiler imports, and the byte-identical fixed point
(tests/selfhost5/test_selfhost5.py)."""
import subprocess
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd):
    print("==", " ".join(cmd))
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("FAILED:", " ".join(cmd))
        sys.exit(1)


run([sys.executable, "tests/selfhost5/test_selfhost5.py"])
print("CHECK SELFHOST5 PASSED")
