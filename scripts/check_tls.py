#!/usr/bin/env python3
"""Aggregate check for the YEV TLS/crypto wave: RFC vectors for
X25519 / ChaCha20-Poly1305 / HKDF, X.509 path validation, and a
TLS 1.3 client against local Python-ssl and openssl s_server
endpoints (see tests/tls/run_tls.py)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "tls" / "run_tls.py")],
        cwd=ROOT)
    if result.returncode != 0:
        print("CHECK TLS FAILED")
        return result.returncode
    print("CHECK TLS PASSED (aggregate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
