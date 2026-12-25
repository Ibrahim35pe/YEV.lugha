#!/usr/bin/env python3
"""Self-host wave 4 check: user-defined methods
(impl/trait/interface/class) in the self-written compiler,
differentially against Stage 0, with clear subset rejection
of async methods and Float/numeric owners, and the
byte-identical fixed point
(tests/selfhost4/test_selfhost4.py)."""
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


run([sys.executable, "tests/selfhost4/test_selfhost4.py"])
print("CHECK SELFHOST4 PASSED")
