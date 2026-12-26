#!/usr/bin/env python3
"""Aggregate check for the YEV progressive JPEG decoder.

Runs tests/jpeg_progressive/run_all.py (Pillow progressive
matrix, custom scan scripts from a harness encoder, partial
files, corrupt structure) and an outside-developer trial:
examples/jpeg_decode.yev, built and run the way a developer
using only the documented std/media.yev API would, on a
Pillow-encoded progressive file and on a corrupt file.
Pillow is a test oracle only.
"""
import io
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


YEVC = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))


def example_trial() -> int:
    try:
        from PIL import Image
    except ImportError:
        print("FAIL: Pillow not installed")
        return 1
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        exe = tmp / "jpeg_decode"
        result = subprocess.run(
            [YEVC, "build", str(ROOT / "examples"
                                / "jpeg_decode.yev"),
             "-o", str(exe)], capture_output=True, text=True,
            timeout=300)
        if result.returncode != 0:
            print("FAIL: example builds",
                  result.stdout + result.stderr)
            return 1
        print("ok: example builds")
        image = Image.new("RGB", (61, 43))
        px = image.load()
        for y in range(43):
            for x in range(61):
                px[x, y] = ((x * 4) % 256, (y * 5) % 256,
                            (x * 3 + y * 7) % 256)
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90, subsampling=2,
                   progressive=True)
        data = buf.getvalue()
        photo = tmp / "photo.jpg"
        photo.write_bytes(data)
        result = subprocess.run([str(exe), str(photo)],
                                capture_output=True, text=True,
                                timeout=120)
        print("example output:", result.stdout.strip())
        ref = Image.open(io.BytesIO(data)).convert("RGB")
        ref_checksum = sum(ref.tobytes())
        ok = result.returncode == 0 \
            and result.stdout.startswith(
                "61x43 components=3 checksum=")
        if ok:
            checksum = int(
                result.stdout.strip().split("checksum=")[1])
            # Per-channel error vs Pillow is a few units, so
            # the checksum must land close, not exact.
            ok = abs(checksum - ref_checksum) \
                <= 61 * 43 * 3 * 2
            print(f"checksum yev={checksum} "
                  f"pillow={ref_checksum}")
        if not ok:
            print("FAIL: example decodes progressive JPEG")
            return 1
        print("ok: example decodes progressive JPEG")
        bad = tmp / "bad.jpg"
        bad.write_bytes(data[:len(data) // 2])
        result = subprocess.run([str(exe), str(bad)],
                                capture_output=True, text=True,
                                timeout=120)
        print("example corrupt output:",
              result.stdout.strip())
        if result.returncode != 1 \
                or "decode error:" not in result.stdout:
            print("FAIL: example reports corrupt file cleanly")
            return 1
        print("ok: example reports corrupt file cleanly")
    return 0


def main() -> int:
    print("== tests/jpeg_progressive/run_all.py")
    result = subprocess.run(
        [sys.executable,
         str(ROOT / "tests/jpeg_progressive/run_all.py")],
        cwd=ROOT)
    if result.returncode != 0:
        print("CHECK JPEG PROGRESSIVE FAILED at run_all.py")
        return result.returncode
    print("== outside-developer example trial")
    if example_trial() != 0:
        print("CHECK JPEG PROGRESSIVE FAILED at example")
        return 1
    print("CHECK JPEG PROGRESSIVE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
