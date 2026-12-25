#!/usr/bin/env python3
"""Language-deepening wave check: lazy generators, actors,
cooperative cancellation (tests/lang_wave/lang_wave.py)."""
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


run([sys.executable, "tests/lang_wave/lang_wave.py"])
print("CHECK LANG WAVE PASSED")
