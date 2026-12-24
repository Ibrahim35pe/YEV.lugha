#!/usr/bin/env python3
"""Chapter 14 (metaprogramming) acceptance check for YEV.

Valid programs in valid/ (numbered; lib_*.yev are imports, not
programs) are built to native binaries and run; stdout must match
the sibling .expected file exactly. Invalid programs in invalid/
must be rejected by `yevc check` with the diagnostic substring in
their .expected file.

Usage: python3 tests/meta/run_meta.py [path-to-yevc]
Defaults to $YEVC or target/debug/yevc (build it first with
`cargo build`).
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
HERE = Path(__file__).resolve().parent
YEVC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    os.environ.get("YEVC", ROOT / "target" / "debug" / "yevc")
)

failures = []


def check(cond, message):
    print(("PASS " if cond else "FAIL ") + message)
    if not cond:
        failures.append(message)


def main():
    if not YEVC.is_file():
        print(f"FAIL ye vc binary not found at {YEVC}; run `cargo build` first")
        return 1
    valid = sorted(
        p for p in (HERE / "valid").glob("*.yev") if p.name[0].isdigit()
    )
    invalid = sorted((HERE / "invalid").glob("*.yev"))
    check(len(valid) >= 7, f"at least 7 valid meta programs (found {len(valid)})")
    check(len(invalid) >= 12, f"at least 12 invalid meta programs (found {len(invalid)})")

    with tempfile.TemporaryDirectory() as tmp:
        for src in valid:
            expected = src.with_suffix(".expected").read_text(encoding="utf-8")
            binary = Path(tmp) / src.stem
            build = subprocess.run(
                [str(YEVC), "build", str(src), "-o", str(binary)],
                capture_output=True, text=True, timeout=120,
            )
            if build.returncode != 0:
                check(False, f"{src.name} builds\n{build.stderr}")
                continue
            run = subprocess.run(
                [str(binary)], capture_output=True, text=True, timeout=30,
            )
            check(
                run.returncode == 0 and run.stdout == expected,
                f"{src.name} runs native with expected stdout"
                + ("" if run.stdout == expected else
                   f"\n  expected: {expected!r}\n  got:      {run.stdout!r}"),
            )

    for src in invalid:
        expected = src.with_suffix(".expected").read_text(encoding="utf-8").strip()
        proc = subprocess.run(
            [str(YEVC), "check", str(src)],
            capture_output=True, text=True, timeout=60,
        )
        check(
            proc.returncode != 0 and expected in proc.stderr,
            f"{src.name} rejected with {expected!r}"
            + ("" if expected in proc.stderr else f"\n  stderr: {proc.stderr!r}"),
        )

    print(f"\n{'ALL PASS' if not failures else f'{len(failures)} FAILURE(S)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
