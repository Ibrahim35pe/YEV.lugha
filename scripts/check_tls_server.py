#!/usr/bin/env python3
"""Aggregate check for the YEV TLS-server wave: AES-GCM /
SHA-384 / signing vectors and a TLS 1.3 server + AES-suite
client against real openssl and Python ssl peers in both
directions (see tests/tls/run_tls_server.py)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    for script in ["tests/tls/run_tls_server.py",
                   "tests/tools_https_registry_e2e.py"]:
        result = subprocess.run(
            [sys.executable, str(ROOT / script)], cwd=ROOT)
        if result.returncode != 0:
            print("CHECK TLS SERVER FAILED")
            return result.returncode
    print("CHECK TLS SERVER PASSED (aggregate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
