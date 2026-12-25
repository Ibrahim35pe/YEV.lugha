#!/usr/bin/env python3
"""Self-host wave 6 track 5 check: closures + generic
functions in the YEV-written compiler, differentially
against Stage 0, with clear subset rejection of Float, one named gap (abstractly invalid
never-instantiated generic body), and the byte-identical
fixed point (tests/selfhost6/test_selfhost6.py)."""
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


run([sys.executable, "tests/selfhost6/test_selfhost6.py"])
print("CHECK SELFHOST6 PASSED")
