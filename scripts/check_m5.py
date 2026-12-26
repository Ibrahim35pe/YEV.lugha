#!/usr/bin/env python3
"""M5 (Stage 1 start): YEV lexer written in YEV tokenizes examples and itself."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "debug", "yevc")

EXPECTED_HELLO = """keyword:fn
ident:main
symbol:(
symbol:)
symbol:->
ident:Int
symbol:{
ident:println
symbol:(
string:"Hello, YEV"
symbol:)
symbol:;
keyword:return
int:0
symbol:;
symbol:}
"""


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = os.path.join(td, "lexer")
        r = subprocess.run(
            [YEVC, "build", os.path.join(ROOT, "selfhost/lexer.yev"), "-o", exe],
            capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stderr
        out = subprocess.run(
            [exe, os.path.join(ROOT, "examples/hello.yev")],
            capture_output=True, text=True,
        )
        assert out.returncode == 0 and out.stdout == EXPECTED_HELLO, out.stdout
        print("[ok] YEV-written lexer tokenizes hello.yev exactly")
        out = subprocess.run(
            [exe, os.path.join(ROOT, "selfhost/lexer.yev")],
            capture_output=True, text=True,
        )
        lines = out.stdout.strip().split("\n")
        assert out.returncode == 0 and len(lines) > 700, len(lines)
        print(f"[ok] YEV-written lexer tokenizes itself ({len(lines)} tokens)")
        out = subprocess.run([exe, "/nonexistent.yev"], capture_output=True, text=True)
        assert out.returncode == 1 and "cannot read file" in out.stderr, (out.returncode, out.stderr)
        print("[ok] missing file exits 1 with message")
    print("\nM5 CHECK PASSED (Stage 1 lexer; full self-hosting not yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
