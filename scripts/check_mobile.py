#!/usr/bin/env python3
"""Mobile extensions check: std/mobile + std/mobile_ui tests,
reference app, and the yevc mobile CLI end-to-end."""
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
        for name in ("mobile_test", "mobile_ui_test"):
            src = ROOT / "tests" / "mobile" / f"{name}.yev"
            exe = Path(td) / name
            run([str(YEVC), "build", str(src), "-o", str(exe)])
            out = run([str(exe)])
            expected = (ROOT / "tests" / "mobile"
                        / f"{name}.expected").read_text()
            if out != expected:
                print(f"FAILED: {name} output differs from .expected")
                print(out[-2000:])
                sys.exit(1)
            print(f"{name}: OK ({out.strip().splitlines()[-1]})")
        exe = Path(td) / "mobile_reference"
        run([str(YEVC), "build",
             str(ROOT / "examples" / "mobile_reference.yev"),
             "-o", str(exe)])
        out = run([str(exe)])
        assert "mobile reference app ok" in out, out
        assert "user@example.com" not in out, "redaction leaked email"
        assert "abc123" not in out, "redaction leaked token"
        print("mobile_reference: OK")
    run([sys.executable, str(ROOT / "tests" / "mobile_tools_e2e.py")])
    print("mobile_tools_e2e: OK")
    print("CHECK MOBILE PASSED")


if __name__ == "__main__":
    main()
