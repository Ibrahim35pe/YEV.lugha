#!/usr/bin/env python3
"""Closure35 regression checks: Android load crash + review items.

1. AArch64 runtime must not reference glibc-only symbols
   directly (__errno_location, stdin/stdout/stderr vars);
   weak portable surface only.
2. YevActivity loads libyev via System.loadLibrary.
3. Manifest providers well-formed, distinct authorities.
4. Examples formatted (yevc fmt --check clean).
5. Stale zip/tls/mobile docs corrected.
"""
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


rt = (ROOT / "runtime/yev_rt_aarch64.s").read_text()
check("no direct bl __errno_location",
      "bl __errno_location" not in rt)
check("errno wrapper present", "yev_rt_errno_location:" in rt)
check("weak errno surface",
      ".weak __errno\n" in rt and ".weak __errno_location" in rt)
check("stdio vars portable",
      "yev_rt_stdout_var" in rt and ".weak stdout" in rt
      and ".weak __sF" in rt)
check("stdio init in init_array", ".quad yev_rt_stdio_init" in rt)

java = (ROOT / "android/java/com/yev/tasks/YevActivity.java").read_text()
check("System.loadLibrary present",
      'System.loadLibrary("yev")' in java)

manifest = (ROOT / "android/app/AndroidManifest.xml").read_text()
try:
    ET.fromstring(manifest)
    well_formed = True
except ET.ParseError:
    well_formed = False
check("manifest well-formed XML", well_formed)
check("distinct provider authorities",
      "com.yev.tasks.fileprovider" in manifest
      and "com.yev.tasks.shareprovider" in manifest)

yevc = ROOT / "target/release/yevc"
if yevc.exists():
    bad = []
    for f in sorted((ROOT / "examples").glob("*.yev")):
        r = subprocess.run([str(yevc), "fmt", "--check", str(f)],
                           capture_output=True)
        if r.returncode != 0:
            bad.append(f.name)
    check(f"examples formatted ({len(bad)} unformatted)", not bad)

check("zip doc not stale",
      "no DEFLATE" not in (ROOT / "std/zip.yev").read_text())
check("tls doc not stale",
      "dotted IPv4 literal" not in (ROOT / "std/tls.yev").read_text())
check("mobile doc not stale",
      "no AAB bundler yet"
      not in (ROOT / "src/mobile_tools.rs").read_text())

print(f"closure35: {len(fails)} failures")
sys.exit(1 if fails else 0)
