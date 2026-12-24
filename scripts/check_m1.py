#!/usr/bin/env python3
"""M1 acceptance: valid programs + examples pass `yevc check`;
invalid programs are rejected with the expected diagnostic code."""
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def run_check(path):
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def main():
    failures = []
    valid = sorted(glob.glob(os.path.join(ROOT, "tests/acceptance/valid/*.yev")))
    valid += sorted(glob.glob(os.path.join(ROOT, "examples/*.yev")))
    for path in valid:
        code, out = run_check(path)
        status = "ok" if code == 0 else "FAIL"
        print(f"[{status}] valid {os.path.relpath(path, ROOT)}")
        if code != 0:
            failures.append((path, out))

    invalid = sorted(glob.glob(os.path.join(ROOT, "tests/acceptance/invalid/*.yev")))
    for path in invalid:
        expected = open(path.replace(".yev", ".expected")).read().strip()
        want = expected.split(":", 1)[1].strip()
        code, out = run_check(path)
        ok = code != 0 and f"error[{want}]" in out
        print(f"[{'ok' if ok else 'FAIL'}] invalid {os.path.relpath(path, ROOT)} expects {want}")
        if not ok:
            failures.append((path, out))

    if failures:
        print("\nM1 CHECK FAILED")
        for path, out in failures:
            print(f"--- {path}\n{out}")
        return 1
    print(f"\nM1 CHECK PASSED ({len(valid)} valid, {len(invalid)} invalid)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
