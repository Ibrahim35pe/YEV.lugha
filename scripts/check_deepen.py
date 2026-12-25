#!/usr/bin/env python3
"""Deepen wave check: language features + std/engines/packages deepening."""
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


run([sys.executable, "tests/deepen_lang/deepen_lang.py"])
run([sys.executable, "tests/deepen_std/run_deepen_std.py"])
run([sys.executable, "tests/deepen_eng/run_all.py"])
run([sys.executable, "tests/deepen_pkg/run_all.py"])
print("CHECK DEEPEN PASSED")
