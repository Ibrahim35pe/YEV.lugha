#!/usr/bin/env python3
"""Next-wave regression: channels, gfx/ui/datetime/random/regex engines,
selfhost parser+checker in YEV, HTTP package registry + Studio."""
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


def build(src, out, extra=None):
    cmd = [YEVC, "build", src, "-o", out] + (extra or [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, f"{src}: {r.stdout}{r.stderr}"


def run_expected(src, expected_path, extra=None):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        binary = os.path.join(td, "bin")
        build(src, binary, extra)
        r = subprocess.run([binary], capture_output=True, text=True, timeout=60)
        expected = open(expected_path).read()
        assert r.returncode == 0, f"{src} exit {r.returncode}: {r.stderr}"
        assert r.stdout == expected, f"{src}:\n{r.stdout!r}\n!=\n{expected!r}"
    print(f"[ok] {os.path.relpath(src, ROOT)}")


def main():
    # Channels (MPMC, backpressure, close semantics) + optimizer variant
    deep = os.path.join(ROOT, "tests", "deep")
    run_expected(os.path.join(deep, "07_channels.yev"),
                 os.path.join(deep, "07_channels.expected"))
    run_expected(os.path.join(deep, "07_channels.yev"),
                 os.path.join(deep, "07_channels.expected"), extra=["--opt"])

    # Graphics/UI engine and datetime/random/regex libraries, written in YEV
    engines = os.path.join(ROOT, "tests", "engines")
    run_expected(os.path.join(engines, "gfx_ui.yev"),
                 os.path.join(engines, "gfx_ui.expected"))
    run_expected(os.path.join(engines, "std_more.yev"),
                 os.path.join(engines, "std_more.expected"))

    # Gfx demo scene -> real PPM file with verified size/header
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        binary = os.path.join(td, "demo")
        build(os.path.join(engines, "gfx_demo.yev"), binary)
        r = subprocess.run([binary], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        ppm = "/tmp/yev-gfx-demo.ppm"
        data = open(ppm, "rb").read()
        assert data.startswith(b"P6\n640 400\n255\n"), data[:20]
        assert len(data) == 15 + 640 * 400 * 3, len(data)
    print("[ok] gfx_demo.yev -> 640x400 PPM verified")

    # Self-hosting: parser covers deep syntax; checker (in YEV) rejects the
    # invalid acceptance suite with the frozen codes and accepts valid code.
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        parser = os.path.join(td, "parser")
        build(os.path.join(ROOT, "selfhost", "parser.yev"), parser)
        for rel in ["tests/deep/01_language.yev", "tests/deep/07_channels.yev",
                    "std/ui.yev", "selfhost/checker.yev"]:
            r = subprocess.run([parser, os.path.join(ROOT, rel)],
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, f"parser {rel}: {r.stderr}"
        print("[ok] selfhost parser.yev parses deep syntax + std + itself")

        checker = os.path.join(td, "checker")
        build(os.path.join(ROOT, "selfhost", "checker.yev"), checker)
        valid = os.path.join(ROOT, "tests", "acceptance", "valid")
        for name in sorted(os.listdir(valid)):
            if name.endswith(".yev"):
                r = subprocess.run([checker, os.path.join(valid, name)],
                                   capture_output=True, text=True, timeout=60)
                assert r.returncode == 0, f"checker valid {name}: {r.stdout}{r.stderr}"
        invalid = os.path.join(ROOT, "tests", "acceptance", "invalid")
        for name in sorted(os.listdir(invalid)):
            if name.endswith(".yev"):
                r = subprocess.run([checker, os.path.join(invalid, name)],
                                   capture_output=True, text=True, timeout=60)
                assert r.returncode != 0, f"checker accepted invalid {name}"
        print("[ok] selfhost checker.yev accepts valid, rejects invalid suite")

    # HTTP package registry + Studio end-to-end (real sockets, real yevc)
    r = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tests", "tools_http_registry_e2e.py")],
        capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    print("[ok] HTTP registry + Studio e2e")

    print("\nNEXT CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
