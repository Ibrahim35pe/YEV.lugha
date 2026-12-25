#!/usr/bin/env python3
"""jpeg_decode driver: YEV baseline JPEG decoder vs Pillow.

Pillow is only an external test oracle (never a dependency of
the YEV code): it encodes known images at several qualities,
chroma subsamplings (4:4:4 / 4:2:2 / 4:2:0 / 4:1:1), sizes
(including odd and tiny), restart-marker settings, grayscale
and CMYK; the YEV tool decodes each file to PPM and pixels
are compared against Pillow's own decode of the same file
(max/mean absolute error; dimensions and component count
exact) and against the original image (JPEG-tolerance bound).
Also covered: optimized (custom) Huffman tables, EXIF/ICC
segments, Adobe RGB (keep_rgb), a crafted non-interleaved
three-scan file and a crafted 16-bit DQT file (entropy data
still Pillow's), YEV-encoded JPEGs decoded by both YEV and
Pillow (round-trip), and corrupt/truncated/unsupported
inputs, which must fail cleanly (exit 1 with a named error),
never crash.

Usage: python3 tests/jpeg_decode/run_all.py  (from repo root)
Uses ./target/debug/yevc; set YEVC to override. Pillow is
required; without it the suite fails loudly rather than
silently skipping the cross-checks.
"""
import io
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
YEVC = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))

failures = []
stats = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


def build(src, out):
    r = subprocess.run([YEVC, "build", str(src), "-o", str(out)],
                       capture_output=True, text=True, timeout=300)
    check(f"build {src.name}", r.returncode == 0,
          (r.stdout + r.stderr)[:2000])
    return r.returncode == 0


def make_rgb(w, h):
    from PIL import Image
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            r = int(127 + 120 * math.sin(x / 9.0))
            g = int(127 + 120 * math.cos(y / 7.0))
            b = (x * 3 + y * 5) % 256
            if x >= w // 2 and y < h // 2:
                r, g, b = 230, 30, 30
            if x < w // 2 and y >= h // 2:
                r, g, b = 30, 200, 60
            px[x, y] = (r, g, b)
    return im


def make_gray(w, h):
    from PIL import Image
    im = Image.new("L", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (x * 4 + y * 3) % 256
    return im


def encode_pillow(image, **kw):
    buf = io.BytesIO()
    image.save(buf, "JPEG", **kw)
    return buf.getvalue()


def read_ppm(path):
    data = Path(path).read_bytes()
    parts = data.split(b"\n", 3)
    assert parts[0] == b"P6", parts[0]
    w, h = map(int, parts[1].split())
    assert parts[2] == b"255"
    raw = parts[3]
    assert len(raw) == w * h * 3, (len(raw), w, h)
    return (w, h), raw


def error_stats(raw, ref_bytes):
    errs = [abs(a - b) for a, b in zip(raw, ref_bytes)]
    return max(errs), sum(errs) / len(errs)


class Tool:
    def __init__(self, exe, tmp):
        self.exe = exe
        self.tmp = tmp
        self.counter = 0

    def decode(self, data):
        """Returns (returncode, stdout, (w,h,components), raw)."""
        self.counter += 1
        src = self.tmp / f"in{self.counter}.jpg"
        out = self.tmp / f"out{self.counter}.ppm"
        src.write_bytes(data)
        r = subprocess.run([str(self.exe), "decode", str(src),
                            str(out)], capture_output=True,
                           text=True, timeout=120)
        meta = None
        raw = None
        if r.returncode == 0:
            first = r.stdout.splitlines()[0].split()
            meta = tuple(int(v) for v in first)
            size, raw = read_ppm(out)
            assert size == (meta[0], meta[1])
        return r.returncode, r.stdout + r.stderr, meta, raw


def expect_decode(tool, name, data, original_rgb, components,
                  max_vs_pillow=4, mean_vs_pillow=0.6):
    from PIL import Image
    code, out, meta, raw = tool.decode(data)
    check(f"{name}: decodes", code == 0, out[:500])
    if code != 0:
        return
    ref = Image.open(io.BytesIO(data))
    check(f"{name}: dimensions exact",
          (meta[0], meta[1]) == ref.size,
          f"yev {meta} pillow {ref.size}")
    check(f"{name}: components exact", meta[2] == components,
          f"yev {meta[2]} want {components}")
    max_e, mean_e = error_stats(raw, ref.convert("RGB").tobytes())
    stats.append((name, max_e, mean_e))
    check(f"{name}: vs Pillow max<={max_vs_pillow}",
          max_e <= max_vs_pillow, f"max={max_e} mean={mean_e:.3f}")
    check(f"{name}: vs Pillow mean<={mean_vs_pillow}",
          mean_e <= mean_vs_pillow,
          f"max={max_e} mean={mean_e:.3f}")
    if original_rgb is not None:
        # JPEG loss itself (subsampling + quantization) moves
        # pixels away from the original; require YEV to be no
        # farther than Pillow's decode, plus a small slack.
        _, mean_o = error_stats(raw, original_rgb.tobytes())
        _, mean_p = error_stats(ref.convert("RGB").tobytes(),
                                original_rgb.tobytes())
        check(f"{name}: vs original within Pillow+0.6",
              mean_o <= mean_p + 0.6,
              f"yev mean={mean_o:.3f} pillow mean={mean_p:.3f}")


def segments(data):
    """Yield (marker, start, end) for header segments up to SOS."""
    assert data[:2] == b"\xff\xd8"
    pos = 2
    while pos + 4 <= len(data):
        assert data[pos] == 0xFF, pos
        marker = data[pos + 1]
        if marker == 0xDA:
            length = (data[pos + 2] << 8) + data[pos + 3]
            yield marker, pos, pos + 2 + length
            return
        length = (data[pos + 2] << 8) + data[pos + 3]
        yield marker, pos, pos + 2 + length
        pos += 2 + length


def craft_noninterleaved(tool_tmp):
    """Three single-component SOS scans, entropy data taken
    from Pillow grayscale encodes of the Y/Cb/Cr planes."""
    from PIL import Image
    w, h = 37, 29
    original = make_rgb(w, h)
    ycbcr = original.convert("YCbCr")
    planes = [ycbcr.getchannel(i) for i in range(3)]
    gray_files = [encode_pillow(p, quality=90) for p in planes]
    # Reuse DQT/DHT of the first gray file (same quality/tables
    # for all three); each scan keeps its own entropy data.
    dqt_segments = []
    dht_segments = []
    entropies = []
    for index, data in enumerate(gray_files):
        entropy = None
        for marker, start, end in segments(data):
            if index == 0 and marker == 0xDB:
                dqt_segments.append(data[start:end])
            if index == 0 and marker == 0xC4:
                dht_segments.append(data[start:end])
            if marker == 0xDA:
                entropy = data[end:-2]  # strip EOI
        entropies.append(entropy)
    out = bytearray(b"\xff\xd8")
    for seg in dqt_segments:
        out += seg
    sof = struct.pack(">BHHB", 8, h, w, 3)
    for cid in (1, 2, 3):
        sof += bytes([cid, 0x11, 0])
    out += b"\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof
    for seg in dht_segments:
        out += seg
    for i, entropy in enumerate(entropies):
        sos = bytes([1, i + 1, 0x00, 0, 63, 0])
        out += b"\xff\xda" + struct.pack(">H", len(sos) + 2) + sos
        out += entropy
    out += b"\xff\xd9"
    return bytes(out), original


def craft_16bit_dqt(data):
    """Rewrite every 8-bit DQT table as a 16-bit (Pq=1) table
    with the same values; entropy data untouched."""
    out = bytearray(b"\xff\xd8")
    pos = 2
    while pos + 4 <= len(data):
        marker = data[pos + 1]
        length = (data[pos + 2] << 8) + data[pos + 3]
        seg = data[pos:pos + 2 + length]
        if marker == 0xDB:
            payload = data[pos + 4:pos + 2 + length]
            new_payload = bytearray()
            p = 0
            while p < len(payload):
                pq_tq = payload[p]
                assert pq_tq >> 4 == 0
                new_payload.append(0x10 | (pq_tq & 15))
                for v in payload[p + 1:p + 65]:
                    new_payload += struct.pack(">H", v)
                p += 65
            out += b"\xff\xdb" + struct.pack(
                ">H", len(new_payload) + 2) + new_payload
        else:
            out += seg
        pos += 2 + length
        if marker == 0xDA:
            out += data[pos:]
            break
    return bytes(out)


def main():
    try:
        import PIL
        print(f"Pillow {PIL.__version__} (test oracle)")
    except ImportError:
        print("FAIL: Pillow not installed; JPEG cross-checks "
              "cannot run")
        return 1
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        exe = tmp / "jpeg_decode_tool"
        if not build(HERE / "jpeg_decode_tool.yev", exe):
            return 1
        tool = Tool(exe, tmp)

        # ---- Pillow matrix: subsampling x quality, odd size ----
        img = make_rgb(61, 43)
        for sub, sub_name in ((0, "444"), (1, "422"), (2, "420")):
            for q in (100, 95, 90, 75, 50, 25, 10):
                data = encode_pillow(img, quality=q, subsampling=sub)
                expect_decode(tool, f"{sub_name} q{q}", data, img, 3,
                               )

        # ---- sizes, incl. tiny/odd/large ----
        for (w, h) in ((1, 1), (2, 2), (3, 17), (7, 5), (8, 8),
                       (16, 16), (17, 11), (64, 48), (128, 96),
                       (255, 33)):
            im = make_rgb(w, h)
            data = encode_pillow(im, quality=90, subsampling=2)
            expect_decode(tool, f"size {w}x{h} 420", data, im, 3)
        im = make_rgb(64, 32)
        expect_decode(tool, "411", encode_pillow(
            im, quality=90, subsampling="4:1:1"), im, 3)

        # ---- restart markers ----
        im = make_rgb(64, 48)
        expect_decode(tool, "restart blocks=2 420",
                      encode_pillow(im, quality=90, subsampling=2,
                                    restart_marker_blocks=2),
                      im, 3)
        im = make_rgb(61, 43)
        expect_decode(tool, "restart blocks=1 444",
                      encode_pillow(im, quality=85, subsampling=0,
                                    restart_marker_blocks=1),
                      im, 3)
        expect_decode(tool, "restart rows=1 420",
                      encode_pillow(im, quality=85, subsampling=2,
                                    restart_marker_rows=1),
                      im, 3)
        expect_decode(tool, "restart blocks=3 gray",
                      encode_pillow(make_gray(53, 37), quality=90,
                                    restart_marker_blocks=3),
                      make_gray(53, 37).convert("RGB"), 1)

        # ---- grayscale / CMYK / RGB / metadata segments ----
        gray = make_gray(53, 37)
        for q in (95, 50, 20):
            expect_decode(tool, f"gray q{q}",
                          encode_pillow(gray, quality=q),
                          gray.convert("RGB"), 1)
        cmyk = Image.new("CMYK", (40, 30), (20, 120, 200, 40))
        expect_decode(tool, "cmyk", encode_pillow(cmyk, quality=95),
                      None, 4)
        im = make_rgb(48, 32)
        expect_decode(tool, "adobe rgb keep_rgb",
                      encode_pillow(im, quality=92, keep_rgb=True),
                      im, 3)
        expect_decode(tool, "exif+icc segments skipped",
                      encode_pillow(
                          im, quality=90,
                          exif=b"Exif\x00\x00" + b"\x00" * 32,
                          icc_profile=b"fake-icc-profile-bytes"),
                      im, 3)
        expect_decode(tool, "optimized huffman",
                      encode_pillow(im, quality=88, subsampling=1,
                                    optimize=True), im, 3)
        expect_decode(tool, "custom qtables",
                      encode_pillow(im, quality=90,
                                    qtables=[[16] * 64, [24] * 64]), im, 3)

        # ---- crafted files (Pillow entropy, new structure) ----
        data, original = craft_noninterleaved(tmp)
        expect_decode(tool, "non-interleaved 3 scans", data,
                      original, 3)
        base = encode_pillow(make_rgb(61, 43), quality=90,
                             subsampling=2)
        expect_decode(tool, "16-bit DQT", craft_16bit_dqt(base),
                      make_rgb(61, 43), 3)

        # ---- YEV encode -> YEV decode + Pillow decode ----
        pattern = Image.new("RGB", (61, 43))
        px = pattern.load()
        for yy in range(43):
            for xx in range(61):
                r, g, b = xx * 4, yy * 5, 128
                if xx >= 31 and yy < 22:
                    r, g, b = 230, 30, 30
                if xx < 31 and yy >= 22:
                    r, g, b = 30, 200, 60
                px[xx, yy] = (r, g, b)
        for mode, q, comps in (("encode", 90, 3), ("encode", 50, 3),
                               ("encode-gray", 85, 1)):
            out_jpg = tmp / f"yev-{mode}-{q}.jpg"
            r = subprocess.run([str(exe), mode, str(out_jpg),
                                str(q)], capture_output=True,
                               text=True, timeout=120)
            check(f"yev {mode} q{q} writes", r.returncode == 0,
                  r.stdout + r.stderr)
            data = out_jpg.read_bytes()
            ref = Image.open(io.BytesIO(data))
            check(f"yev {mode} q{q} Pillow reads",
                  ref.format == "JPEG" and ref.size == (61, 43),
                  f"{ref.format} {ref.size} {ref.mode}")
            expect_decode(tool, f"yev {mode} q{q} round-trip",
                          data,
                          pattern if comps == 3
                          else pattern.convert("L").convert("RGB"),
                          comps)

        # ---- corrupt / truncated / unsupported: clean errors ----
        good = encode_pillow(make_rgb(61, 43), quality=90,
                             subsampling=2)
        sof_at = good.index(b"\xff\xc0")
        dht_at = good.index(b"\xff\xc4")
        sos_at = good.index(b"\xff\xda")
        bad_dht = bytearray(good)
        bad_dht[dht_at + 4] = 0x00
        for i in range(16):  # impossible counts: 255 codes each
            bad_dht[dht_at + 5 + i] = 255
        huge = bytearray(good)
        huge[sof_at + 5:sof_at + 9] = struct.pack(">HH",
                                                  65535, 65535)
        cases = [
            ("empty", b"", "SOI"),
            ("garbage", b"not a jpeg at all, really", "SOI"),
            ("soi only", b"\xff\xd8", "truncated"),
            ("truncated header", good[:20], None),
            ("truncated mid-scan", good[:len(good) * 2 // 3],
             None),
            ("truncated no eoi", good[:-2], None),
            ("truncated last byte", good[:-1], None),
            # SOF2 mutated onto a sequential scan: the scan
            # parameters (Ss=0, Se=63) are invalid for a
            # progressive DC scan. Progressive decoding
            # itself is covered by tests/jpeg_progressive/.
            ("sof2 mutated",
             good[:sof_at + 1] + b"\xc2" + good[sof_at + 2:],
             "Se = 0"),
            ("sof3 lossless mutated",
             good[:sof_at + 1] + b"\xc3" + good[sof_at + 2:],
             "lossless"),
            # SOF9 arithmetic and 12-bit are supported now
            # (tests/jpeg_arith12); lossless arithmetic and
            # other precisions stay rejected.
            ("sof11 lossless arithmetic mutated",
             good[:sof_at + 1] + b"\xcb" + good[sof_at + 2:],
             "lossless"),
            ("13-bit precision mutated",
             good[:sof_at + 4] + b"\x0d" + good[sof_at + 5:],
             "precision"),
            ("bad huffman counts", bytes(bad_dht), None),
            ("huge dimensions", bytes(huge), "out of range"),
            ("scan before frame",
             b"\xff\xd8" + good[sos_at:], "scan before"),
            ("eoi before frame", b"\xff\xd8\xff\xd9",
             "EOI before"),
            ("zero width",
             good[:sof_at + 7] + b"\x00\x00" + good[sof_at + 9:],
             None),
        ]
        for name, data, needle in cases:
            code, out, meta, raw = tool.decode(data)
            check(f"corrupt {name}: clean error",
                  code == 1 and "DECODE ERROR:" in out,
                  f"code={code} out={out[:300]}")
            if needle:
                check(f"corrupt {name}: named {needle!r}",
                      needle in out, out[:300])
        # Random single-byte flips in the scan: may decode with
        # artifacts or error, but must never crash/hang.
        import random
        rng = random.Random(20261225)
        crashes = 0
        for trial in range(40):
            mutated = bytearray(good)
            at = rng.randrange(sos_at + 10, len(good) - 2)
            mutated[at] ^= 1 << rng.randrange(8)
            code, out, meta, raw = tool.decode(bytes(mutated))
            if code not in (0, 1):
                crashes += 1
                print(f"flip trial {trial} at {at}: code={code} "
                      f"{out[:200]}")
        check("40 scan byte-flips: no crash", crashes == 0)

    print("\nerror summary vs Pillow decode (max / mean):")
    worst_max = max(s[1] for s in stats)
    worst_mean = max(s[2] for s in stats)
    for name, max_e, mean_e in stats:
        print(f"  {name}: max={max_e} mean={mean_e:.3f}")
    print(f"  {len(stats)} images, worst max={worst_max}, "
          f"worst mean={worst_mean:.3f}")
    if failures:
        print(f"\nJPEG DECODE CHECK FAILED: {failures}")
        return 1
    print("\nJPEG DECODE CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
