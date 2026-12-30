#!/usr/bin/env python3
"""Closure70-b: libraries track.

Verifies, sequentially (low memory):
- all 162 std units have a runnable example (the 19 cat*
  units were the gap) and every touched example builds,
  runs, and prints exactly its documented stdout;
- pdf reader/probe + Arabic UTF-16BE title round-trip,
  xref validity, honest negatives (examples/closure70_b);
- image QOI as a first-class dispatch format (pixel-exact,
  incl. the alpha-index encoder fix), WebP sniffed but
  decode refused, extension routing;
- font_world script runs/dominant/readiness + new script
  ids; h264 capability decision + level names;
- 29 internal-name units carry a documented public alias
  with file/API names unchanged;
- generated std docs are fresh (gen_std_docs --check).

yevc from YEV_YEVC, target/debug/yevc, or PATH.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
check("162 std units (no new unit)", len(units) == 162)
missing = [u for u in units
           if not (ROOT / "examples" / "std" / f"{u}.yev").exists()]
check(f"every unit has an example (missing={missing})",
      not missing)

aliases = {
    "cat1_booking": "booking", "cat1_life": "life",
    "cat1_money": "money", "cat2_chat": "chat",
    "cat2_device_probe": "device_probe", "cat2_iot": "iot",
    "cat2_news": "news", "cat2_notify": "notifications",
    "cat2_travel": "travel", "cat2_weather": "weather",
    "cat3_avi_audio": "avi_audio",
    "cat3_game_progress": "game_progress",
    "cat3_image_extra": "image_extra",
    "cat3_mp4_probe": "mp4_probe", "cat3_playlist": "playlist",
    "cat3_sync": "file_sync", "cat4_a11y": "accessibility_text",
    "cat4_ai_text": "ai_text_search",
    "cat4_auth": "auth_totp_jwt",
    "dns_closure11": "dns_tsig_tkey",
    "quic_closure12": "quic_congestion",
    "regex_closure11": "regex_byte_mode",
    "maps_pluscode14": "maps_pluscode",
    "android_transport15": "android_transport",
    "quic_ecn13": "quic_ecn", "quic_live15": "quic_live",
    "dns_signing14": "dns_signing", "dns_root15": "dns_root",
    "dns_update15": "dns_update",
}
check("29 internal-name units document a public alias",
      all(f"Public name: `{alias}`" in read(f"std/{unit}.yev")
          for unit, alias in aliases.items()))

check("pdf reader API present",
      all(s in read("std/pdf.yev") for s in (
          "struct PdfInfo", "fn pdf_probe(",
          "fn pdf_extract_text(", "fn pdf_xref_table_valid(",
          "fn pdf_title_object(", "UTF-16BE")))
check("image QOI/WebP dispatch present",
      all(s in read("std/image.yev") for s in (
          "IMG_FORMAT_QOI", "IMG_FORMAT_WEBP",
          "fn img_qoi_encode(", "fn img_qoi_decode(",
          "fn img_format_from_extension(", "index_a")))
check("cat3_image_extra delegates to canonical QOI",
      "return img_qoi_encode(canvas);"
      in read("std/cat3_image_extra.yev")
      and "return img_qoi_decode(data);"
      in read("std/cat3_image_extra.yev"))
check("font runs/readiness present",
      all(s in read("std/font_world.yev") for s in (
          "fn world_runs(", "fn world_dominant_script(",
          "fn world_text_ready(", "WORLD_SCRIPT_CYRILLIC")))
check("h264 capability decision present",
      all(s in read("std/h264.yev") for s in (
          "struct H264Capability",
          "fn h264_intra_capability(",
          "fn h264_level_name(")))
check("closure doc present",
      (ROOT / "docs/closure70-b.md").exists())

r = subprocess.run(
    [sys.executable, "scripts/gen_std_docs.py", "--check"],
    cwd=ROOT, capture_output=True, text=True)
check("gen_std_docs --check: " + (r.stdout + r.stderr).strip(),
      r.returncode == 0)

yevc = (os.environ.get("YEV_YEVC")
        or (str(ROOT / "target" / "release" / "yevc")
            if (ROOT / "target" / "release" / "yevc").exists()
            else shutil.which("yevc")))
if not yevc:
    check("yevc available", False)
else:
    touched = sorted(u for u in units
                     if u.startswith("cat")) + [
        "pdf", "image", "font_world", "h264"]
    for unit in touched:
        src = read(f"examples/std/{unit}.yev")
        m = re.search(r"// Expected stdout:\n((?://.*\n)*?)import ",
                      src)
        expected = "\n".join(
            line[3:] if line.startswith("// ") else ""
            for line in m.group(1).rstrip("\n").splitlines())
        r = subprocess.run(
            [yevc, "run", f"examples/std/{unit}.yev"],
            cwd=ROOT, capture_output=True, text=True, timeout=180)
        check(f"example {unit} exact stdout",
              r.returncode == 0
              and r.stdout.rstrip("\n") == expected)
    r = subprocess.run(
        [yevc, "run", "examples/closure70_b.yev"],
        cwd=ROOT, capture_output=True, text=True, timeout=180)
    check("closure70_b probe fails=0",
          r.returncode == 0
          and "closure70_b fails=0" in r.stdout)

print(f"check_closure70_b: {'FAIL ' + str(fails) if fails else 'all ok'}")
sys.exit(1 if fails else 0)
