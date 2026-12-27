#!/usr/bin/env python3
"""Batch 31 track C: vision enumeration audit checks.

Independent Python oracles for the new std/vision.yev tails
(thumbnail geometry + bilinear values, redact/pixelate means,
JPEG/PNG metadata-strip byte equality, HOG milli values),
plus enumeration-table assertions on docs/closure31-c.md
and the no-new-units / blocked-untouched guards. Sequential;
scratch under target/check-tmp unless TMPDIR is set.
"""
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = next((c for c in (ROOT / "target/release/yevc",
                         ROOT.parent / "yev/target/release/yevc")
             if c.exists()), None)
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def bilinear(px, w, h, nw, nh):
    out = []
    for y in range(nh):
        sy = (y + 0.5) * h / nh - 0.5
        y0 = math.floor(sy)
        fy = sy - y0
        for x in range(nw):
            sx = (x + 0.5) * w / nw - 0.5
            x0 = math.floor(sx)
            fx = sx - x0
            def g(cx, cy):
                return px[min(max(cy, 0), h - 1) * w
                          + min(max(cx, 0), w - 1)]
            top = g(x0, y0) + (g(x0 + 1, y0) - g(x0, y0)) * fx
            bot = g(x0, y0 + 1) + (g(x0 + 1, y0 + 1)
                                   - g(x0, y0 + 1)) * fx
            out.append(min(255, max(0, int(top + (bot - top) * fy
                                           + 0.5))))
    return out


def strip_jpeg(data):
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return b""
    out = bytearray(data[:2])
    pos = 2
    while pos + 1 < len(data):
        if data[pos] != 0xFF:
            return b""
        marker = data[pos + 1]
        if marker == 0xD9:
            out += data[pos:pos + 2]
            break
        if marker == 1 or 0xD0 <= marker <= 0xD7:
            out += data[pos:pos + 2]
            pos += 2
            continue
        length = data[pos + 2] * 256 + data[pos + 3]
        if length < 2 or pos + 2 + length > len(data):
            return b""
        if marker == 0xDA:
            out += data[pos:]
            return bytes(out)
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            out += data[pos:pos + 2 + length]
        pos += 2 + length
    return b""


def strip_png(data):
    keep = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND",
            b"gAMA", b"cHRM", b"sRGB"}
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return b""
    out = bytearray(data[:8])
    pos = 8
    seen = set()
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        if pos + 12 + length > len(data):
            return b""
        seen.add(kind)
        if kind in keep:
            out += data[pos:pos + 12 + length]
        pos += 12 + length
        if kind == b"IEND":
            break
    if not {b"IHDR", b"IDAT", b"IEND"} <= seen:
        return b""
    return bytes(out)


def hog(px, w, h, cell, bins):
    cx = (w + cell - 1) // cell
    cy = (h + cell - 1) // cell
    out = [0.0] * (cx * cy * bins)
    for y in range(h):
        for x in range(w):
            def g(gx, gy):
                return px[min(max(gy, 0), h - 1) * w
                          + min(max(gx, 0), w - 1)]
            dx = g(x + 1, y) - g(x - 1, y)
            dy = g(x, y + 1) - g(x, y - 1)
            mag = math.hypot(dx, dy)
            if mag == 0:
                continue
            angle = math.atan2(dy, dx) % math.pi
            posf = angle / math.pi * bins - 0.5
            bin0 = math.floor(posf)
            frac = posf - bin0
            base = ((y // cell) * cx + x // cell) * bins
            out[base + bin0 % bins] += mag * (1 - frac)
            out[base + (bin0 + 1) % bins] += mag * frac
    for c in range(cx * cy):
        norm = math.sqrt(sum(v * v for v in
                             out[c * bins:(c + 1) * bins]))
        if norm > 0:
            for k in range(bins):
                out[c * bins + k] /= norm
    return out


def main():
    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)
    vision = (ROOT / "std/vision.yev").read_text()
    for fn in ("vision_thumbnail", "vision_color_thumbnail",
               "vision_redact_region",
               "vision_color_redact_region",
               "vision_pixelate_region",
               "vision_strip_jpeg_metadata",
               "vision_strip_png_metadata",
               "vision_hog_features"):
        check(f"{fn} exists", f"fn {fn}(" in vision)
    example = (ROOT / "examples/closure31_c.yev").read_text()
    check("blocked units not imported",
          "device.yev" not in example
          and "std/media.yev" not in example
          and "net.yev" not in example)
    doc = (ROOT / "docs/closure31-c.md").read_text()
    check("doc states counters unchanged",
          "118 std units" in doc and "5 libraries" in doc
          and "30 complete" in doc and "0/31" in doc)
    check("doc verdict: vision stays (3) partial",
          "stays (3)" in doc)
    check("doc enumerates 20.17 gate conditions",
          all(s in doc for s in ("20.17", "need proven",
                                 "API stability",
                                 "dependency", "licensing",
                                 "security")))
    if YEVC is None:
        check("yevc found", False)
        return 1
    parent = Path(os.environ.get("TMPDIR")
                  or ROOT / "target/check-tmp")
    parent.mkdir(parents=True, exist_ok=True)
    exe = parent / "closure31_c"
    build = subprocess.run(
        [str(YEVC), "build", "examples/closure31_c.yev",
         "-o", str(exe)], cwd=ROOT, capture_output=True,
        text=True, env={**os.environ, "TMPDIR": str(parent)})
    check("example builds", build.returncode == 0,
          build.stdout[-400:] + build.stderr[-400:])
    if build.returncode != 0:
        return 1
    run = subprocess.run([str(exe)], capture_output=True,
                         text=True)
    check("example runs", run.returncode == 0)
    lines = {}
    for line in run.stdout.splitlines():
        lines[line.split(" ")[0]] = line

    grad = [x * 30 + y * 10 for y in range(4) for x in range(8)]
    want = bilinear(grad, 8, 4, 4, 2)
    check("thumbnail 8x4 into 4x4 box = 4x2 bilinear oracle",
          lines.get("thumb44") == "thumb44 4x2 px="
          + ",".join(map(str, want)), lines.get("thumb44", ""))
    check("thumbnail never upscales",
          lines.get("thumb-big", "").startswith("thumb-big 8x4"))
    check("thumbnail bad box = 0x0",
          lines.get("thumb-bad") == "thumb-bad 0x0 px=")
    check("colour thumbnail 2x1, first pixel oracle",
          lines.get("cthumb") == "cthumb 2x1 first="
          + str(bilinear(grad, 8, 4, 2, 1)[0]),
          lines.get("cthumb", ""))

    small = [10, 20, 30, 40, 50, 60, 70, 80,
             90, 100, 110, 120, 130, 140, 150, 160]
    red = small[:]
    for yy in (1, 2):
        for xx in (1, 2):
            red[yy * 4 + xx] = 0
    check("redact oracle",
          lines.get("redact") == "redact 4x4 px="
          + ",".join(map(str, red)))
    check("redact out-of-bounds intersects",
          lines.get("redact-oob", "").endswith(",255"))
    pix = []
    for by in (0, 2):
        for bx in (0, 2):
            vals = [small[(by + dy) * 4 + bx + dx]
                    for dy in (0, 1) for dx in (0, 1)]
            pix.append((sum(vals) + 2) // 4)
    want_pix = [pix[0], pix[0], pix[1], pix[1],
                pix[0], pix[0], pix[1], pix[1],
                pix[2], pix[2], pix[3], pix[3],
                pix[2], pix[2], pix[3], pix[3]]
    check("pixelate oracle (rounded block means)",
          lines.get("pixelate") == "pixelate 4x4 px="
          + ",".join(map(str, want_pix)),
          lines.get("pixelate", ""))
    check("colour redact oracle",
          lines.get("credact") == "credact px=255,0,0,255,0,0,30,30,30")

    jpeg = bytes([255, 216, 255, 224, 0, 4, 74, 70,
                  255, 225, 0, 8, 69, 120, 105, 102, 71, 80,
                  255, 254, 0, 5, 104, 105, 33,
                  255, 219, 0, 4, 0, 16,
                  255, 218, 0, 4, 1, 0, 17, 34, 255, 0, 51,
                  255, 217])
    want_j = strip_jpeg(jpeg)
    check("jpeg strip byte-equal to oracle (EXIF/COM gone)",
          lines.get("jpeg-strip") == "jpeg-strip len="
          + str(len(want_j)) + " bytes="
          + ",".join(map(str, want_j)),
          lines.get("jpeg-strip", ""))
    check("jpeg strip fails closed (truncated / no scan)",
          lines.get("jpeg-bad") == "jpeg-bad len=0 bytes="
          and lines.get("jpeg-noscan")
          == "jpeg-noscan len=0 bytes=")

    png = bytes([137, 80, 78, 71, 13, 10, 26, 10,
                 0, 0, 0, 2, 73, 72, 68, 82, 1, 2, 3, 4, 5, 6,
                 0, 0, 0, 3, 116, 69, 88, 116, 71, 80, 83,
                 5, 6, 7, 8,
                 0, 0, 0, 1, 101, 88, 73, 102, 9, 10, 11, 12, 13,
                 0, 0, 0, 1, 103, 65, 77, 65, 0, 14, 15, 16, 17,
                 0, 0, 0, 2, 73, 68, 65, 84, 120, 156,
                 18, 19, 20, 21,
                 0, 0, 0, 0, 73, 69, 78, 68, 22, 23, 24, 25])
    want_p = strip_png(png)
    check("png strip byte-equal to oracle (tEXt/eXIf gone, gAMA kept)",
          lines.get("png-strip") == "png-strip len="
          + str(len(want_p)) + " bytes="
          + ",".join(map(str, want_p)),
          lines.get("png-strip", ""))
    check("png strip fails closed (overrunning chunk)",
          lines.get("png-bad") == "png-bad len=0 bytes=")

    step = [255 if x >= 4 else 0 for y in range(8)
            for x in range(8)]
    want_h = hog(step, 8, 8, 4, 9)
    got = lines.get("hog", "")
    got_milli = []
    if "milli=" in got:
        got_milli = [int(v) for v in
                     got.split("milli=")[1].split(",") if v]
    check("hog length 36 and milli values within 2 of oracle",
          len(got_milli) == 36 and all(
              abs(g - round(w * 1000)) <= 2
              for g, w in zip(got_milli, want_h)), got)
    check("hog flat image = zero vector",
          lines.get("hog-flat") == "hog-flat len=36 sum-milli=0")
    check("hog bad cell = empty",
          lines.get("hog-bad") == "hog-bad len=0")

    print(f"{sum(CHECKS)}/{len(CHECKS)} passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
