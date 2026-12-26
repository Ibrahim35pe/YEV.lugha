#!/usr/bin/env python3
"""M3 runtime tests: broader programs run natively; checked-arithmetic
and panic failures exit 101 with a message on stderr."""
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "debug", "yevc")

FAILURE_CASES = {
    "overflow": (
        "fn main() -> Int { let x: Int = 9223372036854775807; println(x + 1); return 0; }",
        "integer overflow",
    ),
    "div_zero": (
        "fn main() -> Int { let z: Int = 0; println(1 / z); return 0; }",
        "division by zero",
    ),
    "panic": (
        'fn main() -> Int { panic(&"boom"); return 0; }',
        "yev panic: boom",
    ),
    "oob": (
        "fn main() -> Int { let xs: List<Int> = [1]; println(xs[5]); return 0; }",
        "list index out of bounds",
    ),
}


def build(src_path, exe):
    return subprocess.run([YEVC, "build", src_path, "-o", exe], capture_output=True, text=True)


def main():
    failures = []
    tests = sorted(glob.glob(os.path.join(ROOT, "tests/runtime/*.yev")))
    for src in tests:
        text = open(src.replace(".yev", ".expected")).read()
        want_exit = int(re.search(r"exit:\s*(\d+)", text).group(1))
        want_stdout = text.split("stdout:\n", 1)[1]
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = os.path.join(td, "prog")
            r = build(src, exe)
            if r.returncode != 0:
                print(f"[FAIL] build {os.path.relpath(src, ROOT)}")
                failures.append((src, r.stdout + r.stderr))
                continue
            r = subprocess.run([exe], capture_output=True, text=True, timeout=10)
        ok = r.returncode == want_exit and r.stdout == want_stdout
        print(f"[{'ok' if ok else 'FAIL'}] run {os.path.relpath(src, ROOT)}")
        if not ok:
            failures.append((src, f"exit={r.returncode} stdout={r.stdout!r} stderr={r.stderr!r} want exit={want_exit} stdout={want_stdout!r}"))

    for name, (src_text, want_stderr) in FAILURE_CASES.items():
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            src = os.path.join(td, "fail.yev")
            exe = os.path.join(td, "prog")
            open(src, "w").write(src_text + "\n")
            r = build(src, exe)
            if r.returncode != 0:
                print(f"[FAIL] build failure-case {name}")
                failures.append((name, r.stdout + r.stderr))
                continue
            r = subprocess.run([exe], capture_output=True, text=True, timeout=10)
        ok = r.returncode == 101 and want_stderr in r.stderr
        print(f"[{'ok' if ok else 'FAIL'}] failure {name} exit={r.returncode}")
        if not ok:
            failures.append((name, f"exit={r.returncode} stderr={r.stderr!r} want {want_stderr!r}"))

    if failures:
        print("\nM3 CHECK FAILED")
        for src, err in failures:
            print(f"--- {src}\n{err}")
        return 1
    print(f"\nM3 CHECK PASSED ({len(tests)} runtime, {len(FAILURE_CASES)} failure cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
