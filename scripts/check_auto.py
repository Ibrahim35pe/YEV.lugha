#!/usr/bin/env python3
"""Aggregate check for the YEV auto wave (pattern matching, core std
decimal/url/toml/xml/diff/glob, DEFLATE/PNG/bidi/virtualization,
WebSocket/DNS/ZIP/HTTP-chunked/SQLite-reader)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = [
    "tests/auto_lang/auto_lang.py",
    "tests/auto_std/run_auto_std.py",
    "tests/auto_eng/run_all.py",
    "tests/auto_pkg/run_all.py",
]


def main() -> int:
    for suite in SUITES:
        print(f"== {suite}")
        result = subprocess.run(
            [sys.executable, str(ROOT / suite)], cwd=ROOT
        )
        if result.returncode != 0:
            print(f"CHECK AUTO FAILED at {suite}")
            return result.returncode
    print("CHECK AUTO PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
