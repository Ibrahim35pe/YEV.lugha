#!/usr/bin/env python3
"""Self-host wave 7 track 5 check: generic structs/enums in
the YEV-written compiler, differentially against Stage 0,
with clear subset rejection of async/actors/lazy
generators/CancelToken/Float, named gaps (ownership and
exhaustiveness are checker territory; checker gradual
limits; Stage 0 defects not copied), and the byte-identical
fixed point (tests/selfhost7/test_selfhost7.py)."""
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


run([sys.executable, "tests/selfhost7/test_selfhost7.py"])
print("CHECK SELFHOST7 PASSED")
