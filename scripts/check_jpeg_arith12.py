#!/usr/bin/env python3
"""Aggregate check for YEV arithmetic-coded (SOF9/SOF10)
and 12-bit JPEG decoding.

Runs tests/jpeg_arith12/run_all.py (independent Python
arithmetic encoder/decoder from T.81 Annex D/F/G, Pillow/
libjpeg-turbo arithmetic decoding and ffmpeg 12-bit
Huffman decoding as external oracles, YEV pixel comparison
against the reference rendering, corrupt-input handling)
and an outside-developer trial: examples/jpeg_decode.yev
on an arithmetic-coded file and on a corrupt file.
"""
import importlib.util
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


def load_harness():
    spec = importlib.util.spec_from_file_location(
        "jpeg_arith12_run_all",
        ROOT / "tests" / "jpeg_arith12" / "run_all.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def example_trial() -> int:
    harness = load_harness()
    quant, _ = harness.pillow_tables(90)
    comps, _ = harness.color_comps(61, 43, (2, 2, 1, 1))
    builder = harness.Builder(61, 43, comps, quant, arith=True)
    data = builder.encode([([0, 1, 2], 0, 63, 0, 0)])
    ref_checksum = sum(builder.reference_rgb())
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
        photo = tmp / "photo.jpg"
        photo.write_bytes(data)
        result = subprocess.run([str(exe), str(photo)],
                                capture_output=True, text=True,
                                timeout=120)
        print("example output:", result.stdout.strip())
        ok = result.returncode == 0 \
            and result.stdout.startswith(
                "61x43 components=3 checksum=")
        if ok:
            checksum = int(
                result.stdout.strip().split("checksum=")[1])
            ok = abs(checksum - ref_checksum) <= 61 * 43 * 3 * 2
            print(f"checksum yev={checksum} "
                  f"reference={ref_checksum}")
        if not ok:
            print("FAIL: example decodes arithmetic JPEG")
            return 1
        print("ok: example decodes arithmetic JPEG")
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
    print("== tests/jpeg_arith12/run_all.py")
    result = subprocess.run(
        [sys.executable,
         str(ROOT / "tests/jpeg_arith12/run_all.py")],
        cwd=ROOT)
    if result.returncode != 0:
        print("CHECK JPEG ARITH12 FAILED at run_all.py")
        return result.returncode
    print("== outside-developer example trial")
    if example_trial() != 0:
        print("CHECK JPEG ARITH12 FAILED at example")
        return 1
    print("CHECK JPEG ARITH12 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
