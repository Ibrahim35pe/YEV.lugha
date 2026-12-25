#!/usr/bin/env python3
"""Numeric types wave check: full scalar family, checked
arithmetic/conversions (tests/numeric/numeric.py)."""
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


run([sys.executable, "tests/numeric/numeric.py"])
print("CHECK NUMERIC PASSED")
