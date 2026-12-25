#!/usr/bin/env python3
"""Aggregate check for YEV auto wave 2 (selfhost patterns, optimizer +
disassembler, yaml/markdown/template/ini, MQTT/SMTP/ZIP-deflate/JPEG)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = [
    "tests/auto2_selfhost/test_auto2_selfhost.py",
    "tests/auto2_tools/run_all.py",
    "tests/auto2_std/run_auto2_std.py",
    "tests/auto2_pkg/run_all.py",
]


def main() -> int:
    for suite in SUITES:
        print(f"== {suite}")
        result = subprocess.run(
            [sys.executable, str(ROOT / suite)], cwd=ROOT
        )
        if result.returncode != 0:
            print(f"CHECK AUTO2 FAILED at {suite}")
            return result.returncode
    print("CHECK AUTO2 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
