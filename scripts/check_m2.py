#!/usr/bin/env python3
"""M2 acceptance: valid programs + examples build to native executables
and match expected stdout/exit; invalid programs are rejected."""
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


def parse_expected(path):
    text = open(path).read()
    exit_code = int(re.search(r"exit:\s*(\d+)", text).group(1))
    stdout = text.split("stdout:\n", 1)[1]
    return exit_code, stdout


def build_and_run(src):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = os.path.join(td, "prog")
        r = subprocess.run([YEVC, "build", src, "-o", exe], capture_output=True, text=True)
        if r.returncode != 0:
            return None, r.stdout + r.stderr
        r = subprocess.run([exe], capture_output=True, text=True, timeout=10)
        return r, ""


def main():
    failures = []
    valid = sorted(glob.glob(os.path.join(ROOT, "tests/acceptance/valid/*.yev")))
    for src in valid:
        want_exit, want_stdout = parse_expected(src.replace(".yev", ".expected"))
        r, err = build_and_run(src)
        ok = r is not None and r.returncode == want_exit and r.stdout == want_stdout
        print(f"[{'ok' if ok else 'FAIL'}] run {os.path.relpath(src, ROOT)}")
        if not ok:
            failures.append((src, err or f"exit={r.returncode} stdout={r.stdout!r} want exit={want_exit} stdout={want_stdout!r}"))

    for src in sorted(glob.glob(os.path.join(ROOT, "examples/*.yev"))):
        m = re.search(r"Expected stdout:\s*(.+)", open(src).read())
        if m is None:
            # Post-M2 examples (e.g. mobile_reference) are covered by
            # their own wave checks, not this M2 acceptance script.
            print(f"[skip] {os.path.relpath(src, ROOT)}: no Expected stdout")
            continue
        want = m.group(1).strip().replace(" / ", "\n") + "\n"
        r, err = build_and_run(src)
        ok = r is not None and r.returncode == 0 and r.stdout == want
        print(f"[{'ok' if ok else 'FAIL'}] run {os.path.relpath(src, ROOT)}")
        if not ok:
            failures.append((src, err or f"exit={r.returncode} stdout={r.stdout!r} want {want!r}"))

    invalid = sorted(glob.glob(os.path.join(ROOT, "tests/acceptance/invalid/*.yev")))
    for src in invalid:
        want = open(src.replace(".yev", ".expected")).read().split(":", 1)[1].strip()
        r = subprocess.run([YEVC, "check", src], capture_output=True, text=True)
        ok = r.returncode != 0 and f"error[{want}]" in r.stderr
        print(f"[{'ok' if ok else 'FAIL'}] reject {os.path.relpath(src, ROOT)} {want}")
        if not ok:
            failures.append((src, r.stdout + r.stderr))

    if failures:
        print("\nM2 CHECK FAILED")
        for src, err in failures:
            print(f"--- {src}\n{err}")
        return 1
    print(f"\nM2 CHECK PASSED ({len(valid)} valid run, {len(invalid)} invalid rejected)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
