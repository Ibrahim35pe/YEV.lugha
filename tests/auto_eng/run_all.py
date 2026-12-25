#!/usr/bin/env python3
"""Auto-eng deepening tests: DEFLATE/zlib/gzip + PNG decode/encode
(media), UAX #9 bidi (localization), virtualized lists (ui),
sectioned list + virtual grid (mobile_ui).

External verification both ways: fixtures are produced by Python
zlib/gzip/PIL (dynamic/fixed/stored DEFLATE, gzip members, PNGs of
many colour types/depths/interlace/filters) and decoded by YEV;
YEV's compressed outputs are then verified by Python zlib/gzip/PIL
byte-for-byte / pixel-for-pixel.
Usage: python3 tests/auto_eng/run_all.py
"""
import binascii
import gzip
import io
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
SRC = ROOT / "tests" / "auto_eng" / "auto_test.yev"
WORK = Path("/tmp/yev-auto-eng")
BIN = WORK / "auto_test"

TEXT = (b"The quick brown fox jumps over the lazy dog. " * 40
        + bytes(range(256)) * 4
        + b"YEV media engine deflate test 1234567890 " * 30)


def chunk(kind, body):
    return (struct.pack(">I", len(body)) + kind + body
            + struct.pack(">I", binascii.crc32(kind + body)
                          & 0xFFFFFFFF))


def hand_png(w, h, depth, ctype, raw_rows, extra=b"", split=False,
             bad_crc=False):
    ihdr = struct.pack(">IIBBBBB", w, h, depth, ctype, 0, 0, 0)
    comp = zlib.compress(b"".join(raw_rows), 9)
    if split:
        half = len(comp) // 2
        idat = chunk(b"IDAT", comp[:half]) + chunk(b"IDAT", comp[half:])
    else:
        idat = chunk(b"IDAT", comp)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + extra
           + idat + chunk(b"IEND", b""))
    if bad_crc:
        png = png[:-1] + bytes([png[-1] ^ 0xFF])
    return png


def fixtures():
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "expected_text.bin").write_bytes(TEXT)
    (WORK / "zlib_dynamic.bin").write_bytes(zlib.compress(TEXT, 9))
    (WORK / "zlib_stored.bin").write_bytes(zlib.compress(TEXT, 0))
    fixed = zlib.compressobj(9, zlib.DEFLATED, 15, 8,
                             zlib.Z_FIXED)
    (WORK / "zlib_fixed.bin").write_bytes(
        fixed.compress(TEXT) + fixed.flush())
    raw = zlib.compressobj(9, zlib.DEFLATED, -15)
    (WORK / "deflate_raw.bin").write_bytes(
        raw.compress(TEXT) + raw.flush())
    buf = io.BytesIO()
    with gzip.GzipFile(filename="hello.txt", mode="wb",
                       fileobj=buf, mtime=0) as fh:
        fh.write(TEXT)
    (WORK / "gzip_named.gz").write_bytes(buf.getvalue())
    (WORK / "gzip_multi.gz").write_bytes(
        gzip.compress(TEXT[:500], mtime=0)
        + gzip.compress(TEXT[500:], mtime=0))
    # Gradient RGB (formula shared with the YEV test).
    img = Image.new("RGB", (64, 48))
    img.putdata([((x * 4) % 256, (y * 5) % 256, ((x + y) * 3) % 256)
                 for y in range(48) for x in range(64)])
    img.save(WORK / "rgb.png")
    # PIL cannot save interlaced PNGs, so build the Adam7 stream
    # by hand (independent Python implementation of the pass
    # layout) over the same gradient.
    passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8),
              (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2),
              (0, 1, 1, 2)]
    raw = bytearray()
    for x0, y0, dx, dy in passes:
        ys = list(range(y0, 48, dy))
        xs = list(range(x0, 64, dx))
        if not xs or not ys:
            continue
        for y in ys:
            raw.append(0)
            for x in xs:
                raw += bytes([(x * 4) % 256, (y * 5) % 256,
                              ((x + y) * 3) % 256])
    ihdr = struct.pack(">IIBBBBB", 64, 48, 8, 2, 0, 0, 1)
    (WORK / "rgb_interlaced.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b""))
    # Odd-size interlaced (5x3): several Adam7 passes are tiny
    # or empty; pixel formula (x*50, y*80, x+y).
    raw = bytearray()
    for x0, y0, dx, dy in passes:
        ys = list(range(y0, 3, dy))
        xs = list(range(x0, 5, dx))
        if not xs or not ys:
            continue
        for y in ys:
            raw.append(0)
            for x in xs:
                raw += bytes([x * 50, y * 80, x + y])
    ihdr = struct.pack(">IIBBBBB", 5, 3, 8, 2, 0, 0, 1)
    (WORK / "odd_interlaced.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b""))
    rgba = Image.new("RGBA", (3, 2))
    rgba.putdata([(255, 0, 0, 0), (0, 255, 0, 128), (0, 0, 255, 255),
                  (10, 20, 30, 40), (50, 60, 70, 80),
                  (90, 100, 110, 120)])
    rgba.save(WORK / "rgba.png")
    pal = Image.new("P", (4, 2))
    pal.putpalette([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255]
                   + [0] * (768 - 12))
    pal.putdata([0, 1, 2, 3, 3, 2, 1, 0])
    pal.info["transparency"] = bytes([0, 128, 255, 255])
    pal.save(WORK / "palette.png")
    gray = Image.new("L", (3, 1))
    gray.putdata([0, 127, 255])
    gray.save(WORK / "gray.png")
    gray16 = Image.new("I;16", (3, 2))
    gray16.putdata([0, 32768, 65535, 256, 4096, 65280])
    gray16.save(WORK / "gray16.png")
    la = Image.new("LA", (3, 1))
    la.putdata([(100, 0), (150, 128), (200, 255)])
    la.save(WORK / "la.png")
    one = Image.new("1", (4, 2))
    one.putdata([0, 255, 255, 0, 255, 0, 0, 255])
    one.save(WORK / "onebit.png")
    # Hand-crafted: 2-bit and 4-bit grey, 16-bit RGB, tRNS,
    # split IDAT + ancillary chunks, every filter type, bad CRC,
    # unknown critical chunk, palette index out of range.
    (WORK / "gray2.png").write_bytes(hand_png(
        4, 1, 2, 0, [b"\x00\x1b"]))  # 00 01 10 11
    (WORK / "gray4.png").write_bytes(hand_png(
        4, 1, 4, 0, [b"\x00\x05\xaf"]))
    (WORK / "rgb16.png").write_bytes(hand_png(
        2, 1, 16, 2,
        [b"\x00" + struct.pack(">HHHHHH", 65535, 0, 32768,
                               256, 512, 768)]))
    (WORK / "trns_gray.png").write_bytes(hand_png(
        2, 1, 8, 0, [b"\x00\x0a\x14"],
        extra=chunk(b"tRNS", struct.pack(">H", 10))))
    (WORK / "trns_rgb.png").write_bytes(hand_png(
        2, 1, 8, 2, [b"\x00\xff\x00\x00\x00\xff\x00"],
        extra=chunk(b"tRNS", struct.pack(">HHH", 255, 0, 0))))
    (WORK / "split.png").write_bytes(hand_png(
        2, 1, 8, 2, [b"\x00\x01\x02\x03\x04\x05\x06"],
        extra=chunk(b"gAMA", struct.pack(">I", 45455))
        + chunk(b"tEXt", b"Comment\x00split idat"),
        split=True))
    # 4x5 RGB, row y uses filter y, known pixels.
    pixels = [[(x * 40 + y * 7, x * 3 + y * 50, 200 - x * 30 - y)
               for x in range(4)] for y in range(5)]
    rows = []
    prev = bytes(12)
    for y in range(5):
        raw_row = bytes(v for px in pixels[y] for v in px)
        filt = bytearray()
        for i, v in enumerate(raw_row):
            left = raw_row[i - 3] if i >= 3 else 0
            up = prev[i]
            up_left = prev[i - 3] if i >= 3 else 0
            if y == 0:
                pred = 0
            elif y == 1:
                pred = left
            elif y == 2:
                pred = up
            elif y == 3:
                pred = (left + up) // 2
            else:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                pred = left if pa <= pb and pa <= pc else (
                    up if pb <= pc else up_left)
            filt.append((v - pred) & 0xFF)
        rows.append(bytes([y]) + bytes(filt))
        prev = raw_row
    (WORK / "filters.png").write_bytes(hand_png(4, 5, 8, 2, rows))
    (WORK / "bad_crc.png").write_bytes(hand_png(
        1, 1, 8, 2, [b"\x00\x01\x02\x03"], bad_crc=True))
    (WORK / "unknown_critical.png").write_bytes(hand_png(
        1, 1, 8, 2, [b"\x00\x01\x02\x03"],
        extra=chunk(b"ABCD", b"nope")))
    (WORK / "palette_oob.png").write_bytes(hand_png(
        1, 1, 8, 3, [b"\x00\x05"],
        extra=chunk(b"PLTE", bytes([255, 0, 0]))))


def verify_outputs():
    # YEV zlib/gzip/deflate of TEXT, verified by Python.
    assert zlib.decompress((WORK / "yev_zlib.bin").read_bytes()) == TEXT
    assert gzip.decompress((WORK / "yev_gzip.gz").read_bytes()) == TEXT
    assert zlib.decompress((WORK / "yev_deflate.bin").read_bytes(),
                           -15) == TEXT
    print("YEV zlib/gzip/deflate -> Python: exact round-trip OK")
    # YEV compressed PNG of the gradient, verified by PIL.
    img = Image.open(WORK / "yev_gradient.png")
    img.load()
    assert img.size == (64, 48) and img.mode == "RGB", (img.size, img.mode)
    for y in range(48):
        for x in range(64):
            assert img.getpixel((x, y)) == (
                (x * 4) % 256, (y * 5) % 256, ((x + y) * 3) % 256), (x, y)
    size = (WORK / "yev_gradient.png").stat().st_size
    assert size < 64 * 48 * 3 // 2, size
    print(f"YEV compressed PNG -> PIL: 64x48 pixels exact, {size} bytes")
    rgba = Image.open(WORK / "yev_rgba.png")
    rgba.load()
    assert rgba.mode == "RGBA" and rgba.size == (3, 2)
    assert list(rgba.getdata()) == [
        (255, 0, 0, 0), (0, 255, 0, 128), (0, 0, 255, 255),
        (10, 20, 30, 40), (50, 60, 70, 80), (90, 100, 110, 120)]
    print("YEV RGBA PNG -> PIL: pixels+alpha exact OK")


def main():
    fixtures()
    build = subprocess.run([str(YEVC), "build", str(SRC), "-o", str(BIN)],
                           capture_output=True, text=True)
    sys.stdout.write(build.stdout + build.stderr)
    if build.returncode != 0:
        return build.returncode
    run = subprocess.run([str(BIN)], capture_output=True, text=True)
    sys.stdout.write(run.stdout + run.stderr)
    if run.returncode != 0:
        return run.returncode
    verify_outputs()
    print("AUTO_ENG ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
