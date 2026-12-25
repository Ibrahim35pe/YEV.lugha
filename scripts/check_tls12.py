#!/usr/bin/env python3
"""Aggregate check for wave 6: TLS 1.2, client certificates,
PSK/session resumption (see tests/tls/run_tls12.py)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "tls"
                             / "run_tls12.py")], cwd=ROOT)
    if result.returncode != 0:
        print("CHECK TLS12 FAILED (aggregate)")
        return result.returncode
    print("CHECK TLS12 PASSED (aggregate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
