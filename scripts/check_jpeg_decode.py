#!/usr/bin/env python3
"""Aggregate check for the YEV JPEG decoder (std/media.yev).

Runs tests/jpeg_decode/run_all.py: Pillow-encoded fixtures
(qualities, 4:4:4/4:2:2/4:2:0/4:1:1 subsampling, odd/tiny
sizes, restart markers, grayscale, CMYK) decoded by YEV and
compared pixel-wise against Pillow's decode, YEV-encode
round-trips, and corrupt-input handling. Pillow is a test
oracle only.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = [
    "tests/jpeg_decode/run_all.py",
]


def main() -> int:
    for suite in SUITES:
        print(f"== {suite}")
        result = subprocess.run(
            [sys.executable, str(ROOT / suite)], cwd=ROOT
        )
        if result.returncode != 0:
            print(f"CHECK JPEG DECODE FAILED at {suite}")
            return result.returncode
    print("CHECK JPEG DECODE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
