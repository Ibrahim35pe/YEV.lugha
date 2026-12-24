#!/usr/bin/env python3
"""Build and run every engines2 test, comparing stdout to the
matching .expected file. Usage (from the repo root):

    python3 tests/engines2/run_all.py

Uses ./target/debug/yevc when present (build it first with
`cargo build`); set YEVC to override. Exit 0 only if every test
builds, exits 0, and matches its expected output exactly.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TESTS = [
    "resource_test",
    "device_test",
    "plugin_test",
    "ml_test",
    "cloud_test",
    "debugger_test",
    "engines2_test",
]


def main() -> int:
    yevc = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))
    if not Path(yevc).exists():
        print(f"yevc not found at {yevc}; run `cargo build` first")
        return 2
    env = dict(os.environ, YEV_ENGINES2_X="present")
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in TESTS:
            binary = str(Path(tmp) / name)
            build = subprocess.run(
                [yevc, "build", str(HERE / f"{name}.yev"), "-o", binary],
                capture_output=True, text=True, timeout=120,
            )
            if build.returncode != 0:
                print(f"FAIL {name}: build\n{build.stdout}{build.stderr}")
                failures += 1
                continue
            run = subprocess.run(
                [binary], capture_output=True, text=True,
                timeout=60, env=env,
            )
            expected = (HERE / f"{name}.expected").read_text()
            if run.returncode != 0:
                print(f"FAIL {name}: exit {run.returncode}\n{run.stdout}{run.stderr}")
                failures += 1
            elif run.stdout != expected:
                print(f"FAIL {name}: output mismatch")
                print(f"--- expected ---\n{expected}--- got ---\n{run.stdout}")
                failures += 1
            else:
                print(f"ok   {name}")
    if failures:
        print(f"{failures} test(s) failed")
        return 1
    print(f"all {len(TESTS)} engines2 tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
