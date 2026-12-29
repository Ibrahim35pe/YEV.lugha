#!/usr/bin/env python3
"""Check std/oauth.yev, std/cloud_sync.yev and std/payments.yev.

Builds the three YEV test programs in
tests/oauth_sync_payments/ and runs them against the
independent Python loopback doubles in
tests/oauth_sync_payments/loopback_servers.py (an OAuth
provider that verifies PKCE server-side, a sync server with
its own vector-clock implementation, and a payment gateway
with server-side idempotency). Each test prints PASS/FAIL
lines and exits with its failure count.

Usage: python3 scripts/check_oauth_sync_payments.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "oauth_sync_payments"))

import loopback_servers  # noqa: E402

TESTS = [
    ("oauth", "oauth_test.yev"),
    ("cloud_sync", "cloud_sync_test.yev"),
    ("payments", "payments_test.yev"),
]


def main():
    yevc = ROOT / "target" / "debug" / "yevc"
    if not yevc.exists():
        print(f"compiler not found: {yevc} (build it first: cargo build)")
        return 2
    servers = loopback_servers.start_all()
    env = dict(os.environ)
    env["OSP_OAUTH_PORT"] = str(loopback_servers.OAUTH_PORT)
    env["OSP_SYNC_PORT"] = str(loopback_servers.SYNC_PORT)
    env["OSP_PAY_PORT"] = str(loopback_servers.PAY_PORT)
    overall = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, filename in TESTS:
                source = ROOT / "tests" / "oauth_sync_payments" / filename
                binary = Path(tmp) / name
                print(f"===== {name}: build =====")
                build = subprocess.run(
                    [str(yevc), "build", str(source), "-o", str(binary)],
                    capture_output=True, text=True, cwd=ROOT)
                print(build.stdout, end="")
                if build.returncode != 0:
                    print(build.stderr, end="")
                    print(f"===== {name}: BUILD FAILED =====")
                    overall = 1
                    continue
                print(f"===== {name}: run =====")
                run = subprocess.run([str(binary)], capture_output=True,
                                     text=True, cwd=ROOT, env=env, timeout=120)
                print(run.stdout, end="")
                if run.stderr:
                    print(run.stderr, end="", file=sys.stderr)
                passed = run.stdout.count("\nPASS ") + \
                    (1 if run.stdout.startswith("PASS ") else 0)
                failed = run.stdout.count("\nFAIL ") + \
                    (1 if run.stdout.startswith("FAIL ") else 0)
                print(f"===== {name}: {passed} passed, {failed} failed, "
                      f"exit={run.returncode} =====")
                if run.returncode != 0 or failed:
                    overall = 1
    finally:
        for server in servers:
            server.shutdown()
    print("check_oauth_sync_payments:", "FAIL" if overall else "OK")
    return overall


if __name__ == "__main__":
    sys.exit(main())
