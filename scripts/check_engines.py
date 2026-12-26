#!/usr/bin/env python3
"""Engines wave check: the 17 device/AI/contract std engines added
from both specifications, each built and run natively with its
expected output, plus a namespace-coexistence build importing
every std module in one program."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


YEVC = ROOT / "target" / "debug" / "yevc"
TESTS = ("device_media_test", "device_secure_test", "ai_contracts_test")


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        total = 0
        for name in TESTS:
            src = ROOT / "tests" / "engines3" / f"{name}.yev"
            exe = Path(td) / name
            run([str(YEVC), "build", str(src), "-o", str(exe)])
            out = run([str(exe)])
            expected = (ROOT / "tests" / "engines3"
                        / f"{name}.expected").read_text()
            if out != expected:
                print(f"FAILED: {name} output differs from .expected")
                print(out[-2000:])
                sys.exit(1)
            for line in out.splitlines():
                if line.startswith("checks passed:"):
                    total += int(line.split(":")[1])
            print(f"{name}: OK")
        # Every std module imported together: no name collisions.
        mods = sorted(p.name for p in (ROOT / "std").glob("*.yev"))
        # Imports resolve relative to the source file, so the probe
        # lives at the repo root for the duration of the check.
        probe = ROOT / ".all_std_probe.yev"
        lines = [f'import "std/{m}";' for m in mods]
        lines.append('fn main() -> Int { println("all std ok");'
                     ' return 0; }')
        probe.write_text("\n".join(lines) + "\n")
        exe = Path(td) / "all_std"
        try:
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
        finally:
            probe.unlink(missing_ok=True)
        out = run([str(exe)])
        assert "all std ok" in out, out
        print(f"all_std coexistence: OK ({len(mods)} modules)")
    print(f"engines checks total: {total}")
    print("CHECK ENGINES PASSED")


if __name__ == "__main__":
    main()
