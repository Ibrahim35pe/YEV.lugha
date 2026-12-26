#!/usr/bin/env python3
"""M4: ABI symbols in ELF, debug map generation."""
import json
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

def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = os.path.join(td, "fib")
        r = subprocess.run([YEVC, "build", os.path.join(ROOT, "examples/fibonacci.yev"),
                            "-o", exe, "--debug-map"], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        nm = subprocess.run(["nm", exe], capture_output=True, text=True).stdout
        for sym in ["_start", "main", "_YEVfib", "yev_rt_print_int"]:
            assert f" T {sym}" in nm, f"missing symbol {sym}\n{nm}"
            print(f"[ok] symbol {sym}")
        debug_map = json.load(open(exe + ".yevmap.json"))
        names = {f["function"] for f in debug_map["functions"]}
        assert names == {"fib", "main"}, names
        print("[ok] debug map functions fib, main")
        out = subprocess.run([exe], capture_output=True, text=True)
        assert out.stdout == "55\n" and out.returncode == 0
        print("[ok] runs 55")
    print("\nM4 CHECK PASSED")
    return 0

if __name__ == "__main__":
    sys.exit(main())
