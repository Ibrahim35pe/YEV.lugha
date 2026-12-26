#!/usr/bin/env python3
"""M6 Android: AArch64 library + signed APK build and verify.
No device/emulator here, so on-device run is NOT claimed."""
import os
import subprocess
import sys
import tempfile
import zipfile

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




def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        apk = os.path.join(td, "yev.apk")
        r = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts/build_android.py"),
             os.path.join(ROOT, "examples/fibonacci.yev"), apk],
            capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        names = zipfile.ZipFile(apk).namelist()
        assert "lib/arm64-v8a/libyev.so" in names, names
        assert "AndroidManifest.xml" in names, names
        print(f"[ok] APK built and signed ({os.path.getsize(apk)} bytes)")
        print("[ok] contains lib/arm64-v8a/libyev.so + manifest")
        print("[note] no Android device/emulator available: on-device run unverified")
    print("\nM6 CHECK PASSED (Android build; iOS blocked: no macOS/Xcode here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
