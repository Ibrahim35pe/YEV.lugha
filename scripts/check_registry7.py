#!/usr/bin/env python3
"""Wave-7 public registry check: authenticated publish over
real TLS, ownership + signer pinning, yank/unyank, audit log
hash chain, and a fresh-project install round-trip
(tests/tools_registry7_e2e.py), plus the previous read-only
https registry proof (tests/tools_https_registry_e2e.py) to
prove additions did not break the existing protocol."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    for script in ["tests/tools_registry7_e2e.py",
                   "tests/tools_https_registry_e2e.py"]:
        result = subprocess.run(
            [sys.executable, str(ROOT / script)], cwd=ROOT)
        if result.returncode != 0:
            print("CHECK REGISTRY7 FAILED")
            return result.returncode
    print("CHECK REGISTRY7 PASSED (aggregate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
