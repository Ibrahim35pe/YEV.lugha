#!/usr/bin/env python3
"""Self-host wave 3 check: contracts and eager generators in
the self-written compiler, parser/checker parity for lazy
generators, actors and cooperative cancellation, clear
compiler subset rejection of the thread-backed features, and
the byte-identical fixed point
(tests/selfhost3/test_selfhost3.py)."""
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


run([sys.executable, "tests/selfhost3/test_selfhost3.py"])
print("CHECK SELFHOST3 PASSED")
