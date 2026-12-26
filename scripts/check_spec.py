#!/usr/bin/env python3
"""Spec-wave regression (2026-12-25): async/await+defer+select+guard,
eight new std engines in YEV, Ed25519 package signing/SBOM/audit/bench/
trace/debug tools, List<Float> fix, widened selfhost compiler fixpoint.
Coverage matrix: docs/SPEC_COVERAGE.md."""
import os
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


def run_expected(src, expected_path, extra=None):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        binary = os.path.join(td, "bin")
        cmd = [YEVC, "build", src, "-o", binary] + (extra or [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        assert r.returncode == 0, f"{src}: {r.stdout}{r.stderr}"
        r = subprocess.run([binary], capture_output=True, text=True, timeout=120)
        expected = open(expected_path).read()
        assert r.returncode == 0, f"{src} exit {r.returncode}: {r.stderr}"
        assert r.stdout == expected, f"{src}:\n{r.stdout!r}\n!=\n{expected!r}"
    print(f"[ok] {os.path.relpath(src, ROOT)} {' '.join(extra or [])}".rstrip())


def run_script(rel):
    r = subprocess.run([sys.executable, os.path.join(ROOT, rel)],
                       capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, f"{rel}:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}"
    print(f"[ok] {rel}")


def main():
    deep = os.path.join(ROOT, "tests", "deep")
    run_expected(os.path.join(deep, "08_async_defer_select.yev"),
                 os.path.join(deep, "08_async_defer_select.expected"))
    run_expected(os.path.join(deep, "08_async_defer_select.yev"),
                 os.path.join(deep, "08_async_defer_select.expected"),
                 extra=["--opt"])
    # lint must not emit false unused warnings for names used only
    # inside await/defer/select/guard
    r = subprocess.run([YEVC, "lint",
                        os.path.join(deep, "08_async_defer_select.yev")],
                       capture_output=True, text=True)
    assert "unused" not in (r.stdout + r.stderr), r.stdout + r.stderr
    print("[ok] lint clean on async/defer/select program")

    engines = os.path.join(ROOT, "tests", "engines")
    run_expected(os.path.join(engines, "spec_engines.yev"),
                 os.path.join(engines, "spec_engines.expected"))
    run_expected(os.path.join(engines, "spec_engines.yev"),
                 os.path.join(engines, "spec_engines.expected"),
                 extra=["--opt"])

    run_script("tests/tools_spec_float_list.py")
    run_script("tests/tools_spec_e2e.py")
    run_script("tests/engines/selfhost_spec_check.py")
    print("check_spec PASSED")


if __name__ == "__main__":
    main()
