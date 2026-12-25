#!/usr/bin/env python3
"""Build and run the deepen_eng tests, then verify the PNG bytes
the YEV program wrote, independently of YEV code: chunk CRCs,
zlib stream, exact pixels of the 2x2 image, ink in the Arabic
rendering. Usage: python3 tests/deepen_eng/run_all.py
"""
import binascii
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
SRC = ROOT / "tests" / "deepen_eng" / "deepen_test.yev"
BIN = Path("/tmp/deepen_test")


def parse_png(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "bad PNG signature"
    pos = 8
    chunks = []
    idat = b""
    ihdr = None
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack(
            ">I", data[pos + 8 + length:pos + 12 + length])
        assert crc == binascii.crc32(kind + body) & 0xFFFFFFFF, \
            f"CRC mismatch in {kind!r}"
        chunks.append(kind.decode())
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        if kind == b"IDAT":
            idat += body
        pos += 12 + length
    assert pos == len(data), "trailing bytes"
    raw = zlib.decompress(idat)
    w, h, depth, colour = ihdr[0], ihdr[1], ihdr[2], ihdr[3]
    assert (depth, colour) == (8, 2), ihdr
    stride = 1 + w * 3
    assert len(raw) == stride * h, (len(raw), stride, h)
    pixels = []
    for y in range(h):
        row = raw[y * stride:(y + 1) * stride]
        assert row[0] == 0, "filter byte"
        pixels.append([tuple(row[1 + x * 3:4 + x * 3])
                       for x in range(w)])
    return chunks, (w, h), pixels


def main():
    build = subprocess.run(
        [str(YEVC), "build", str(SRC), "-o", str(BIN)],
        capture_output=True, text=True)
    sys.stdout.write(build.stdout + build.stderr)
    if build.returncode != 0:
        return build.returncode
    run = subprocess.run([str(BIN)], capture_output=True, text=True)
    sys.stdout.write(run.stdout + run.stderr)
    if run.returncode != 0:
        return run.returncode

    chunks, size, pixels = parse_png(Path("/tmp/yev-deepen-tiny.png"))
    assert chunks == ["IHDR", "IDAT", "IEND"], chunks
    assert size == (2, 2), size
    assert pixels == [[(255, 0, 0), (0, 255, 0)],
                      [(0, 0, 255), (255, 255, 255)]], pixels
    print("PNG tiny: chunks/CRC/zlib/pixels OK (82 bytes)")

    chunks, size, pixels = parse_png(Path("/tmp/yev-deepen-arabic.png"))
    assert size == (280, 64), size
    ink = sum(1 for row in pixels for px in row if px != (255, 255, 255))
    assert ink > 150, ink
    print(f"PNG arabic render: {size[0]}x{size[1]}, {ink} ink pixels OK")
    print("DEEPEN_ENG ALL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
