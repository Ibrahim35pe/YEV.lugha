#!/usr/bin/env python3
"""Inheritance track check: acceptance, rejection, imports, tools."""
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


run([sys.executable, "tests/inheritance/inheritance.py"])
print("CHECK INHERITANCE PASSED")
