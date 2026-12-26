#!/usr/bin/env python3
"""Closure batch 10 track B (stage 2) independent checks.

JPEG SOF11/hierarchical/differential/progressive-arithmetic,
LSP on-type/code-lens/receiver inference, Studio nested
designer undo/save/load/live preview.

Independent references: a from-spec Python QM arithmetic
encoder/decoder for the Annex H.1.2.3 lossless model
(tables parsed from std/media.yev -- they are the T.81
Table F.1 values; the conditioning/decision logic here is
written from the annex), Python-constructed hierarchical
files (Huffman lossless differential and DCT differential
with EXP), Pillow/libjpeg decoding the YEV progressive
arithmetic (SOF10) output, LSP JSON-RPC, Studio HTTP.
No external SOF11 reference exists in the local tools
(libjpeg/Pillow do not decode lossless arithmetic), so
SOF11 is cross-checked both directions against the
Python model and that limit is named in the docs.
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
STUDIO = ROOT / "studio" / "target" / "release" / "yev-studio"
if not STUDIO.exists():
    STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, timeout=300, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd)


def probe(td, name, body):
    src = ROOT / f".closure10-{name}.yev"
    src.write_text('import "std/media.yev";\n' + body)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r
        return run([str(out)], timeout=120, cwd=td)
    finally:
        src.unlink(missing_ok=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------- Python QM arithmetic codec (T.81 Annex F) ----------

def _arith_tables():
    text = (ROOT / "std" / "media.yev").read_text()
    start = text.index("fn media_jpeg_arith_table")
    chunk = text[start:start + 6000]
    lists = re.findall(r"\[([0-9, ]+)\]", chunk)
    tables = [[int(v) for v in lst.split(",") if v.strip()]
              for lst in lists[:3]]
    assert [len(t) for t in tables] == [114, 114, 114], tables
    return tables


QE, NL, NM = _arith_tables()


class QmEncoder:
    """T.81 Annex F QM encoder (same procedures the YEV
    encoder implements; the lossless conditioning model
    below is written from Annex H.1.2.3)."""

    def __init__(self):
        self.a = 65536
        self.c = 0
        self.ct = 11
        self.buffer = -1
        self.sc = 0
        self.zc = 0
        self.out = bytearray()
        self.stats = [0] * 158

    def _emit(self, byte):
        self.out.append(byte & 255)
        if byte & 255 == 255:
            self.out.append(0)

    def _emit_plus_one(self):
        if self.buffer >= 0:
            while self.zc > 0:
                self._emit(0)
                self.zc -= 1
            self._emit(self.buffer + 1)

    def _flush_stacked(self):
        if self.buffer == 0:
            self.zc += 1
        elif self.buffer > 0:
            while self.zc > 0:
                self._emit(0)
                self.zc -= 1
            self._emit(self.buffer)
        if self.sc > 0:
            while self.zc > 0:
                self._emit(0)
                self.zc -= 1
            while self.sc > 0:
                self._emit(255)
                self.sc -= 1

    def encode(self, index, bit):
        sv = self.stats[index]
        qe = QE[sv & 127]
        nl = NL[sv & 127]
        nm = NM[sv & 127]
        self.a -= qe
        if bit != sv >> 7:
            if self.a >= qe:
                self.c += self.a
                self.a = qe
            sv = (sv & 128) ^ nl
        else:
            if self.a >= 32768:
                return
            if self.a < qe:
                self.c += self.a
                self.a = qe
            sv = (sv & 128) ^ nm
        self.stats[index] = sv
        while True:
            self.a <<= 1
            self.c <<= 1
            self.ct -= 1
            if self.ct == 0:
                temp = self.c >> 19
                if temp > 255:
                    self._emit_plus_one()
                    self.zc += self.sc
                    self.sc = 0
                    self.buffer = temp & 255
                elif temp == 255:
                    self.sc += 1
                else:
                    self._flush_stacked()
                    self.buffer = temp & 255
                self.c &= 524287
                self.ct += 8
            if self.a >= 32768:
                break

    def finish(self):
        temp = (self.a - 1 + self.c) & 4294901760
        self.c = temp + 32768 if temp < self.c else temp
        self.c <<= self.ct
        if self.c & 4160749568:
            self._emit_plus_one()
            self.zc += self.sc
            self.sc = 0
        else:
            self._flush_stacked()
        while self.zc > 0:
            self._emit(0)
            self.zc -= 1
        self._emit((self.c >> 19) & 255)
        self._emit((self.c >> 11) & 255)
        return bytes(self.out)


class QmDecoder:
    def __init__(self, data, pos):
        self.data = data
        self.pos = pos
        self.a = 0
        self.c = 0
        self.ct = -16
        self.marker = -1
        self.stats = [0] * 158

    def _byte(self):
        if self.marker >= 0 or self.pos >= len(self.data):
            return 0
        byte = self.data[self.pos]
        self.pos += 1
        if byte != 255:
            return byte
        nxt = 255
        while nxt == 255:
            if self.pos >= len(self.data):
                return 0
            nxt = self.data[self.pos]
            self.pos += 1
        if nxt == 0:
            return 255
        self.marker = nxt
        return 0

    def decode(self, index):
        while self.a < 32768:
            self.ct -= 1
            if self.ct < 0:
                byte = self._byte()
                self.c = (self.c << 8) + byte
                self.ct += 8
                if self.ct < 0:
                    self.ct += 1
                    if self.ct == 0:
                        self.a = 32768
            self.a <<= 1
        sv = self.stats[index]
        qe = QE[sv & 127]
        nl = NL[sv & 127]
        nm = NM[sv & 127]
        temp = self.a - qe
        self.a = temp
        if self.c >= temp << self.ct:
            self.c -= temp << self.ct
            self.a = qe
            if temp < qe:
                self.stats[index] = (sv & 128) ^ nm
            else:
                self.stats[index] = (sv & 128) ^ nl
                sv ^= 128
        elif self.a < 32768:
            if self.a < qe:
                self.stats[index] = (sv & 128) ^ nl
                sv ^= 128
            else:
                self.stats[index] = (sv & 128) ^ nm
        return sv >> 7


def diff_category(diff, bound_l=0, bound_u=1):
    mag = abs(diff)
    lower = 0 if bound_l == 0 else 1 << (bound_l - 1)
    if mag <= lower:
        return 0
    if mag <= 1 << bound_u:
        return 1 if diff > 0 else 2
    return 3 if diff > 0 else 4


def lossless_context(da, db, bound_l=0, bound_u=1):
    cat_a = diff_category(da, bound_l, bound_u)
    cat_b = diff_category(db, bound_l, bound_u)
    return (cat_a * 5 + cat_b) * 4, (129 if cat_b >= 3 else 100)


def qm_encode_diff(enc, da, db, diff, bound_l=0, bound_u=1):
    s0, x1 = lossless_context(da, db, bound_l, bound_u)
    if diff == 0:
        enc.encode(s0, 0)
        return
    enc.encode(s0, 1)
    sign = 1 if diff < 0 else 0
    enc.encode(s0 + 1, sign)
    bin_ = s0 + 2 + sign
    v = abs(diff) - 1
    m = 0
    if v:
        enc.encode(bin_, 1)
        m = 1
        v2 = v
        bin_ = x1
        while v2 >> 1:
            enc.encode(bin_, 1)
            m <<= 1
            bin_ += 1
            v2 >>= 1
    enc.encode(bin_, 0)
    bin_ += 14
    while m >> 1:
        m >>= 1
        enc.encode(bin_, 1 if m & v else 0)


def qm_decode_diff(dec, da, db, bound_l=0, bound_u=1):
    s0, x1 = lossless_context(da, db, bound_l, bound_u)
    if dec.decode(s0) == 0:
        return 0
    sign = dec.decode(s0 + 1)
    bin_ = s0 + 2 + sign
    m = dec.decode(bin_)
    if m:
        bin_ = x1
        while dec.decode(bin_):
            m <<= 1
            bin_ += 1
    v = m
    bin_ += 14
    shift = m
    while shift > 1:
        shift >>= 1
        if dec.decode(bin_):
            v |= shift
    v += 1
    return -v if sign else v


def segment(marker, payload):
    return b"\xff" + bytes([marker]) + (len(payload) + 2).to_bytes(2, "big") + payload


def predict(predictor, ra, rb, rc):
    return [0, ra, rb, rc, ra + rb - rc,
            ra + ((rb - rc) >> 1), rb + ((ra - rc) >> 1),
            (ra + rb) >> 1][predictor]


def python_sof11(samples, width, height, precision=8, predictor=4,
                 point_transform=0, bound_l=0, bound_u=1, dac=False):
    enc = QmEncoder()
    diffs = [0] * (width * height)
    initial = 1 << (precision - point_transform - 1)
    modulus = 1 << (precision - point_transform)
    for y in range(height):
        for x in range(width):
            value = samples[y * width + x] >> point_transform
            if predictor == 0:
                px = 0
            elif x == 0 and y == 0:
                px = initial
            elif y == 0:
                px = samples[y * width + x - 1] >> point_transform
            elif x == 0:
                px = samples[(y - 1) * width + x] >> point_transform
            else:
                px = predict(predictor,
                             samples[y * width + x - 1] >> point_transform,
                             samples[(y - 1) * width + x] >> point_transform,
                             samples[(y - 1) * width + x - 1] >> point_transform)
            diff = (value - px) % modulus
            if diff >= modulus >> 1:
                diff -= modulus
            da = diffs[y * width + x - 1] if x else 0
            db = diffs[(y - 1) * width + x] if y else 0
            qm_encode_diff(enc, da, db, diff, bound_l, bound_u)
            diffs[y * width + x] = diff
    out = bytearray(b"\xff\xd8")
    if dac:
        out += segment(204, bytes([0, bound_l | (bound_u << 4)]))
    out += segment(203, bytes([precision]) + height.to_bytes(2, "big")
                   + width.to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
    out += segment(218, bytes([1, 1, 0, predictor, 0, point_transform]))
    out += enc.finish()
    out += b"\xff\xd9"
    return bytes(out)


# ---------- JPEG checks via a YEV probe ----------

def jpeg_probe_body(td):
    return r'''
fn expect(name: &String, cond: Bool) -> Unit {
    if cond { println("ok " + name); }
    else { println("BAD " + name); }
}
fn samples_of(w: Int, h: Int, seed: Int) -> List<Int> {
    var out: List<Int> = [];
    var y = 0;
    while y < h {
        var x = 0;
        while x < w {
            out.push((x * 37 + y * 91 + x * y * 7 + seed) % 256);
            x = x + 1;
        }
        y = y + 1;
    }
    return out;
}
fn plane_matches(img: &MediaJpegImage, samples: &List<Int>) -> Bool {
    if img.plane_samples.len() < samples.len() { return false; }
    var i = 0;
    while i < samples.len() {
        if img.plane_samples[i] != samples[i] { return false; }
        i = i + 1;
    }
    return true;
}
fn main() -> Int {
    let samples = samples_of(17, 13, 0);
    // SOF11 encode/decode: every predictor.
    var predictor = 0;
    while predictor <= 7 {
        let data = media_jpeg_encode_lossless_arith_planes(
            17, 13, 1, 8, predictor, 0, 0, &samples);
        var ok = data.len() > 0;
        match media_jpeg_decode_result(&data) {
            Ok(img) => { ok = ok && plane_matches(&img, &samples); },
            Err(e) => { ok = false; },
        };
        expect(&("sof11 predictor " + to_string(predictor)), ok);
        predictor = predictor + 1;
    }
    // SOF11 point transform + restart interval (multiple of width).
    let shifted = media_jpeg_encode_lossless_arith_planes(
        17, 13, 1, 8, 1, 2, 34, &samples);
    var ok = shifted.len() > 0;
    match media_jpeg_decode_result(&shifted) {
        Ok(img) => {
            var i = 0;
            while i < samples.len() {
                if img.plane_samples[i] != (samples[i] & 252) { ok = false; }
                i = i + 1;
            }
        },
        Err(e) => { ok = false; },
    };
    expect(&"sof11 point transform + restart", ok);
    expect(&"sof11 bad restart refused",
        media_jpeg_encode_lossless_arith_planes(
            17, 13, 1, 8, 1, 0, 10, &samples).len() == 0);
    // SOF11 12-bit and 16-bit precision, 3 components.
    var wide: List<Int> = [];
    var i = 0;
    while i < 17 * 13 * 3 {
        wide.push((i * 1237) % 4096);
        i = i + 1;
    }
    let data12 = media_jpeg_encode_lossless_arith_planes(
        17, 13, 3, 12, 4, 0, 0, &wide);
    ok = data12.len() > 0;
    match media_jpeg_decode_result(&data12) {
        Ok(img) => { ok = ok && img.precision == 12
            && plane_matches(&img, &wide); },
        Err(e) => { ok = false; },
    };
    expect(&"sof11 12-bit 3-component", ok);
    var deep: List<Int> = [];
    i = 0;
    while i < 17 * 13 {
        deep.push((i * 40503) % 65536);
        i = i + 1;
    }
    let data16 = media_jpeg_encode_lossless_arith_planes(
        17, 13, 1, 16, 7, 0, 0, &deep);
    ok = data16.len() > 0;
    match media_jpeg_decode_result(&data16) {
        Ok(img) => { ok = ok && img.precision == 16
            && plane_matches(&img, &deep); },
        Err(e) => { ok = false; },
    };
    expect(&"sof11 16-bit", ok);
    // Hierarchical lossless, Huffman and arithmetic.
    var arith = 0;
    while arith <= 1 {
        let data = media_jpeg_encode_hierarchical_lossless_planes(
            17, 13, 1, 8, arith == 1, &samples);
        ok = data.len() > 0;
        match media_jpeg_decode_result(&data) {
            Ok(img) => { ok = ok && img.width == 17 && img.height == 13
                && plane_matches(&img, &samples); },
            Err(e) => { ok = false; },
        };
        expect(&("hierarchical lossless arith=" + to_string(arith)), ok);
        arith = arith + 1;
    }
    // Hierarchical 3-component canvas form.
    var canvas = gfx_canvas_new(18, 14, 0);
    i = 0;
    while i < canvas.pixels.len() {
        canvas.pixels[i] = gfx_rgb(i % 256, (i * 3) % 256, (i * 7) % 256);
        i = i + 1;
    }
    let hier_rgb = media_jpeg_encode_hierarchical_lossless(&canvas, false);
    ok = hier_rgb.len() > 0;
    match media_jpeg_decode_result(&hier_rgb) {
        Ok(img) => {
            i = 0;
            while i < canvas.pixels.len() {
                if img.canvas.pixels[i] != canvas.pixels[i] { ok = false; }
                i = i + 1;
            }
        },
        Err(e) => { ok = false; },
    };
    expect(&"hierarchical RGB canvas exact", ok);
    // Differential frame without DHP is a named error.
    let sof11 = media_jpeg_encode_lossless_arith_planes(
        17, 13, 1, 8, 1, 0, 0, &samples);
    var patched = "";
    i = 0;
    while i < sof11.len() {
        var b = sof11.byte_at(i);
        if b == 255 && i + 1 < sof11.len() && sof11.byte_at(i + 1) == 203 {
            patched = patched + byte_string(255) + byte_string(207);
            i = i + 2;
        } else {
            patched = patched + byte_string(b);
            i = i + 1;
        }
    }
    match media_jpeg_decode_result(&patched) {
        Ok(img) => { expect(&"differential without DHP refused", false); },
        Err(e) => {
            expect(&"differential without DHP refused",
                e.contains(&"without DHP"));
        },
    };
    // Progressive arithmetic encode: write for Pillow, and
    // print YEV-decoded first row for comparison.
    let prog = media_jpeg_encode_progressive_arithmetic_planes(
        24, 18, 1, 8, 90, &samples_of(24, 18, 5));
    expect(&"sof10 encoded", prog.len() > 0
        && prog.byte_at(0) == 255);
    write_file(&"PROG_PATH", &prog);
    match media_jpeg_decode_result(&prog) {
        Ok(img) => {
            var line = "sof10-row";
            i = 0;
            while i < 24 {
                line = line + " " + to_string(img.plane_samples[i]);
                i = i + 1;
            }
            println(line);
            var maxd = 0;
            let orig = samples_of(24, 18, 5);
            i = 0;
            while i < orig.len() {
                var d = img.plane_samples[i] - orig[i];
                if d < 0 { d = 0 - d; }
                if d > maxd { maxd = d; }
                i = i + 1;
            }
            expect(&"sof10 yev decode close", maxd <= 40);
        },
        Err(e) => { expect(&"sof10 yev decode close", false); },
    };
    // SOF10 3-component canvas + 12-bit planes encode.
    let prog_rgb = media_jpeg_encode_progressive_arithmetic(&canvas, 85);
    ok = prog_rgb.len() > 0;
    match media_jpeg_decode_result(&prog_rgb) {
        Ok(img) => { ok = ok && img.width == 18 && img.components == 3; },
        Err(e) => { ok = false; },
    };
    expect(&"sof10 RGB canvas", ok);
    write_file(&"SOF11_PATH", &sof11);
    return 0;
}
'''.replace("PROG_PATH", str(Path(td) / "prog_arith.jpg")) \
   .replace("SOF11_PATH", str(Path(td) / "sof11.jpg"))


def python_hierarchical_huffman():
    """DHP + SOF3 low frame + EXP + SOF7 differential frame,
    constructed in Python with a simple 5-bit category code."""
    width, height = 10, 8
    samples = [(x * 29 + y * 53 + x * y * 3) % 256
               for y in range(height) for x in range(width)]
    low_w, low_h = 5, 4
    low = [samples[(y * 2) * width + x * 2]
           for y in range(low_h) for x in range(low_w)]

    def upsample(plane, w, h):
        rows = []
        for y in range(h):
            row = []
            for x in range(w * 2):
                if x % 2 == 0:
                    row.append(plane[y * w + x // 2])
                else:
                    a = plane[y * w + x // 2]
                    b = plane[y * w + min(x // 2 + 1, w - 1)]
                    row.append((a + b) >> 1)
            rows.append(row)
        out = []
        for y in range(h * 2):
            if y % 2 == 0:
                out.extend(rows[y // 2])
            else:
                a = rows[y // 2]
                b = rows[min(y // 2 + 1, h - 1)]
                out.extend((p + q) >> 1 for p, q in zip(a, b))
        return out

    up = upsample(low, low_w, low_h)
    diffs = [s - u for s, u in zip(samples, up)]

    class BitWriter:
        def __init__(self):
            self.bits = []

        def write(self, value, count):
            for i in range(count - 1, -1, -1):
                self.bits.append((value >> i) & 1)

        def finish(self):
            while len(self.bits) % 8:
                self.bits.append(1)
            out = bytearray()
            for i in range(0, len(self.bits), 8):
                byte = 0
                for bit in self.bits[i:i + 8]:
                    byte = (byte << 1) | bit
                out.append(byte)
                if byte == 0xFF:
                    out.append(0)
            return bytes(out)

    def category(v):
        return abs(v).bit_length()

    def encode_diffs(values):
        bw = BitWriter()
        for v in values:
            cat = category(v)
            bw.write(cat, 5)
            if cat and cat < 16:
                bw.write(v if v > 0 else v - 1, cat)
        return bw.finish()

    low_diffs = []
    for y in range(low_h):
        for x in range(low_w):
            value = low[y * low_w + x]
            if x == 0 and y == 0:
                px = 128
            elif y == 0:
                px = low[y * low_w + x - 1]
            elif x == 0:
                px = low[(y - 1) * low_w + x]
            else:
                px = predict(1, low[y * low_w + x - 1],
                             low[(y - 1) * low_w + x],
                             low[(y - 1) * low_w + x - 1])
            diff = (value - px) % 256
            if diff >= 128:
                diff -= 256
            low_diffs.append(diff)
    dht = segment(196, bytes([0] + [0, 0, 0, 0, 17] + [0] * 11
                             + list(range(17))))
    sof = lambda marker, w, h: segment(
        marker, bytes([8]) + h.to_bytes(2, "big")
        + w.to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
    sos = lambda predictor: segment(
        218, bytes([1, 1, 0, predictor, 0, 0]))
    data = (b"\xff\xd8"
            + segment(222, bytes([8]) + height.to_bytes(2, "big")
                      + width.to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
            + dht
            + sof(195, low_w, low_h) + sos(1) + encode_diffs(low_diffs)
            + segment(223, bytes([0x11]))
            + sof(199, width, height) + sos(0) + encode_diffs(diffs)
            + b"\xff\xd9")
    return data, samples


def python_hierarchical_dct():
    """DHP + SOF0 constant frame + EXP + SOF5 differential
    DCT frame (DC coded directly, no level shift)."""
    class BitWriter:
        def __init__(self):
            self.bits = []

        def write(self, value, count):
            for i in range(count - 1, -1, -1):
                self.bits.append((value >> i) & 1)

        def finish(self):
            while len(self.bits) % 8:
                self.bits.append(1)
            out = bytearray()
            for i in range(0, len(self.bits), 8):
                byte = 0
                for bit in self.bits[i:i + 8]:
                    byte = (byte << 1) | bit
                out.append(byte)
                if byte == 0xFF:
                    out.append(0)
            return bytes(out)

    # DC table: categories 0..11 as 4-bit codes 0..11.
    # AC table: EOB (0x00) as 1-bit code 0.
    dht = segment(196, bytes([0x00] + [0, 0, 0, 12] + [0] * 12
                             + list(range(12))))
    dht += segment(196, bytes([0x10, 1] + [0] * 15 + [0]))
    dqt = segment(219, bytes([0] + [1] * 64))

    def frame(marker, w, h, dc_values):
        bw = BitWriter()
        pred = 0
        for dc in dc_values:
            diff = dc if marker in (197, 198, 205, 206) else dc - pred
            pred = dc
            cat = abs(diff).bit_length()
            bw.write(cat, 4)
            if cat:
                bw.write(diff if diff > 0 else diff - 1, cat)
            bw.write(0, 1)  # AC EOB
        sof = segment(marker, bytes([8]) + h.to_bytes(2, "big")
                      + w.to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
        sos = segment(218, bytes([1, 1, 0x00, 0, 63, 0]))
        return sof + sos + bw.finish()

    # Low frame 8x8 constant 100 -> DC (100-128)*8 = -224.
    # EXP both axes,
    # differential 16x16 constant +5 -> DC 40 per block.
    data = (b"\xff\xd8"
            + segment(222, bytes([8]) + (16).to_bytes(2, "big")
                      + (16).to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
            + dqt + dht
            + frame(192, 8, 8, [-224])
            + segment(223, bytes([0x11]))
            + frame(197, 16, 16, [40, 40, 40, 40])
            + b"\xff\xd9")
    return data, [105] * (16 * 16)


def jpeg_checks(td):
    r = probe(td, "jpeg10", jpeg_probe_body(td))
    out = r.stdout or ""
    for line in out.splitlines():
        if line.startswith("ok "):
            check("yev " + line[3:], True)
        elif line.startswith("BAD "):
            check("yev " + line[4:], False, out[-500:])
    if r.returncode != 0:
        check("jpeg probe ran", False, (r.stderr or out)[-500:])
        return
    # Pillow/libjpeg decodes the progressive arithmetic file
    # and agrees with YEV's own decode.
    try:
        from PIL import Image
        im = Image.open(Path(td) / "prog_arith.jpg")
        im.load()
        row = list(im.getdata())[:24]
        yev_row = None
        for line in out.splitlines():
            if line.startswith("sof10-row"):
                yev_row = [int(v) for v in line.split()[1:]]
        check("pillow decodes sof10, agrees with yev",
              im.size == (24, 18) and yev_row is not None
              and max(abs(a - b) for a, b in zip(row, yev_row)) <= 2,
              f"{row} vs {yev_row}")
    except Exception as e:  # noqa: BLE001
        check("pillow decodes sof10, agrees with yev", False, str(e))
    # Python QM model decodes YEV's SOF11 file.
    data = (Path(td) / "sof11.jpg").read_bytes()
    width, height = 17, 13
    samples = [(x * 37 + y * 91 + x * y * 7) % 256
               for y in range(height) for x in range(width)]
    sos_at = data.index(b"\xff\xda")
    seg_len = int.from_bytes(data[sos_at + 2:sos_at + 4], "big")
    dec = QmDecoder(data, sos_at + 2 + seg_len)
    diffs = [0] * (width * height)
    decoded = [0] * (width * height)
    for y in range(height):
        for x in range(width):
            da = diffs[y * width + x - 1] if x else 0
            db = diffs[(y - 1) * width + x] if y else 0
            diff = qm_decode_diff(dec, da, db)
            diffs[y * width + x] = diff
            if x == 0 and y == 0:
                px = 128
            elif y == 0:
                px = decoded[y * width + x - 1]
            elif x == 0:
                px = decoded[(y - 1) * width + x]
            else:
                px = predict(1, decoded[y * width + x - 1],
                             decoded[(y - 1) * width + x],
                             decoded[(y - 1) * width + x - 1])
            decoded[y * width + x] = (px + diff) & 255
    check("python QM model decodes yev sof11", decoded == samples)
    # Python-constructed files decoded by YEV.
    cases = []
    py_samples = [(x * 41 + y * 17 + x * y) % 256
                  for y in range(11) for x in range(15)]
    cases.append(("python sof11 predictor4",
                  python_sof11(py_samples, 15, 11, predictor=4),
                  py_samples))
    cases.append(("python sof11 DAC L=1 U=3",
                  python_sof11(py_samples, 15, 11, predictor=2,
                               bound_l=1, bound_u=3, dac=True),
                  py_samples))
    cases.append(("python sof11 point transform",
                  python_sof11(py_samples, 15, 11, predictor=1,
                               point_transform=1),
                  [s & 254 for s in py_samples]))
    hier_data, hier_samples = python_hierarchical_huffman()
    cases.append(("python hierarchical huffman", hier_data, hier_samples))
    dct_data, dct_samples = python_hierarchical_dct()
    cases.append(("python hierarchical DCT differential",
                  dct_data, dct_samples))
    for name, blob, expected in cases:
        path = Path(td) / (name.replace(" ", "_") + ".jpg")
        path.write_bytes(blob)
        body = r'''
fn main() -> Int {
    var data = "";
    match read_file(&"PATH") {
        Ok(bytes) => { data = bytes; },
        Err(e) => { println("error read"); return 1; },
    };
    match media_jpeg_decode_result(&data) {
        Ok(img) => {
            var line = "plane";
            var i = 0;
            while i < img.plane_samples.len() {
                line = line + " " + to_string(img.plane_samples[i]);
                i = i + 1;
            }
            println(line);
        },
        Err(e) => { println("error " + e); },
    };
    return 0;
}
'''.replace("PATH", str(path))
        r = probe(td, "decode_" + name.replace(" ", "_"), body)
        got = None
        for line in (r.stdout or "").splitlines():
            if line.startswith("plane"):
                got = [int(v) for v in line.split()[1:]]
        check(name + " decoded by yev", got == expected,
              (r.stdout or "")[-300:] + (r.stderr or "")[-200:])


# ---------- LSP checks ----------

class LspClient:
    def __init__(self):
        self.proc = subprocess.Popen(
            [str(YEVC), "lsp"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.seq = 0

    def send(self, method, params=None, request=True):
        self.seq += 1
        msg = {"jsonrpc": "2.0", "method": method,
               "params": params or {}}
        if request:
            msg["id"] = self.seq
        body = json.dumps(msg).encode()
        self.proc.stdin.write(
            b"Content-Length: " + str(len(body)).encode()
            + b"\r\n\r\n" + body)
        self.proc.stdin.flush()
        return self.seq

    def read(self):
        length = None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("lsp closed")
            line = line.strip()
            if not line:
                break
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        return json.loads(self.proc.stdout.read(length))

    def request(self, method, params=None):
        want = self.send(method, params)
        while True:
            msg = self.read()
            if msg.get("id") == want:
                return msg

    def close(self):
        try:
            self.request("shutdown")
            self.send("exit", request=False)
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            self.proc.kill()


LSP_SRC = """struct Inner {
    depth: Int
}
struct Point {
    x: Int,
    inner: Inner
}
fn make_point() -> Point {
    return Point { x: 1, inner: Inner { depth: 2 } };
}
fn test_point() -> Int {
    return make_point().x;
}
fn main() -> Int {
    let p = make_point();
    let q = p.inner;
    let points = [make_point(), make_point()];
    var total = p.x + q.depth + make_point().x + points[0].x;
    for pt in points {
        total = total + pt.x;
    }
    total = total + match Option::Some(make_point()) {
        Some(found) => found.x,
        None => 0
    };
    println(to_string(total));
    return 0;
}
"""


def lsp_checks():
    uri = "file:///tmp/closure10-lsp/main.yev"
    client = LspClient()
    try:
        init = client.request("initialize", {
            "processId": None, "rootUri": "file:///tmp/closure10-lsp",
            "capabilities": {}})
        caps = init["result"]["capabilities"]
        check("lsp capabilities lens/ontype",
              "codeLensProvider" in caps
              and "documentOnTypeFormattingProvider" in caps)
        client.send("initialized", {}, request=False)
        client.send("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": 1,
            "text": LSP_SRC}}, request=False)
        lines = LSP_SRC.splitlines()

        def pos_of(needle, occurrence=0):
            seen = 0
            for i, line in enumerate(lines):
                at = line.find(needle)
                while at >= 0:
                    if seen == occurrence:
                        return i, at
                    seen += 1
                    at = line.find(needle, at + 1)
            raise AssertionError(needle)

        def hover(needle, occurrence=0, offset=0):
            line, char = pos_of(needle, occurrence)
            resp = client.request("textDocument/hover", {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": char + offset}})
            result = resp.get("result") or {}
            return json.dumps(result)

        # Receiver inference beyond annotations.
        check("lsp hover p.x (call-return local)",
              "x" in hover("p.x", offset=2), hover("p.x", offset=2)[:200])
        check("lsp hover q.depth (field-chain local)",
              "depth" in hover("q.depth", offset=2), hover("q.depth", offset=2)[:200])
        check("lsp hover make_point().x (call receiver)",
              "x" in hover("make_point().x", offset=len("make_point().")),
              hover("make_point().x", offset=len("make_point()."))[:200])
        check("lsp hover points[0].x (index receiver)",
              "x" in hover("points[0].x", offset=len("points[0].")),
              hover("points[0].x", offset=len("points[0]."))[:200])
        check("lsp hover pt.x (for-each element)",
              "x" in hover("pt.x", offset=3), hover("pt.x", offset=3)[:200])
        check("lsp hover found.x (match payload)",
              "x" in hover("found.x", offset=6), hover("found.x", offset=6)[:200])
        # Definition of q.depth lands on Inner.depth.
        line, char = pos_of("q.depth")
        resp = client.request("textDocument/definition", {
            "textDocument": {"uri": uri},
            "position": {"line": line, "character": char + 2}})
        result = resp.get("result") or {}
        depth_line, _ = pos_of("depth: Int")
        check("lsp definition q.depth -> Inner.depth",
              result.get("range", {}).get("start", {}).get("line")
              == depth_line, json.dumps(resp)[:300])
        # Member completion after an inferred receiver.
        completion_src = LSP_SRC.replace(
            "println(to_string(total));", "p.\n    println(to_string(total));")
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2},
            "contentChanges": [{"text": completion_src}]}, request=False)
        comp_lines = completion_src.splitlines()
        comp_line = next(i for i, l in enumerate(comp_lines)
                         if l.strip() == "p.")
        resp = client.request("textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": comp_line, "character": 6}})
        items = resp.get("result") or []
        if isinstance(items, dict):
            items = items.get("items") or []
        labels = [item.get("label") for item in items]
        check("lsp completion p. offers Point members",
              "x" in labels and "inner" in labels
              and "depth" not in labels, json.dumps(labels)[:300])
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 3},
            "contentChanges": [{"text": LSP_SRC}]}, request=False)
        # Code lens: references, member references, run/test.
        resp = client.request("textDocument/codeLens",
                              {"textDocument": {"uri": uri}})
        titles = [lens["command"]["title"]
                  for lens in resp.get("result") or []]
        commands = [lens["command"]["command"]
                    for lens in resp.get("result") or []]
        check("lsp codeLens references + run/test + member",
              any("references" in t for t in titles)
              and "yev.run" in commands and "yev.runTest" in commands
              and len(titles) > 6, json.dumps(titles))
        # On-type formatting: local edits only.
        messy = ("fn helper() -> Int {\n        return 1;\n}\n"
                 "fn main() -> Int {\nreturn helper();\n}\n")
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 4},
            "contentChanges": [{"text": messy}]}, request=False)
        resp = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 4, "character": 16},
            "ch": ";", "options": {"tabSize": 4,
                                   "insertSpaces": True}})
        edits = resp.get("result") or []
        check("lsp onType local edit near trigger",
              len(edits) >= 1 and all(
                  e["range"]["start"]["line"] >= 2 for e in edits),
              json.dumps(edits)[:300])
        resp = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 0, "character": 0},
            "ch": "x", "options": {"tabSize": 4,
                                   "insertSpaces": True}})
        check("lsp onType non-structural is no-op",
              resp.get("result") == [], json.dumps(resp)[:200])
    finally:
        client.close()


# ---------- Studio checks ----------

def studio_checks(td):
    if not STUDIO.exists():
        check("studio binary present", False, str(STUDIO))
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        def post(path, payload, headers=None):
            request = urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json",
                         **(headers or {})},
                method="POST")
            try:
                with urllib.request.urlopen(request, timeout=60) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        for _ in range(50):
            try:
                with urllib.request.urlopen(base + "/api/health",
                                            timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            html = r.read().decode()
        check("studio UI nested designer controls",
              "designer-undo" in html and "designer-save" in html
              and "designer-load" in html
              and "designer-preview" in html
              and "api/designer" in html)
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session, "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        status, data = op({"op": "add", "widget": {
            "kind": "panel", "name": "root", "x": 10, "y": 20,
            "w": 300, "h": 200}})
        check("studio designer add panel", status == 200,
              json.dumps(data)[:300])
        op({"op": "add", "parent": "root", "widget": {
            "kind": "panel", "name": "inner", "x": 5, "y": 6,
            "w": 200, "h": 100}})
        status, data = op({"op": "add", "parent": "inner", "widget": {
            "kind": "button", "name": "buy", "text": "Buy",
            "x": 7, "y": 8, "w": 90, "h": 30}})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer nested live preview absolute coords",
              status == 200 and preview["buy"]["x"] == 22
              and preview["buy"]["y"] == 34
              and preview["buy"]["depth"] == 2
              and preview["buy"]["parent"] == "inner",
              json.dumps(data.get("preview"))[:300])
        check("studio designer generated source nests",
              "ui_set_parent(&mut app, buy, inner)" in data["source"])
        # Refused ops leave the session untouched.
        status, _ = op({"op": "add", "parent": "buy", "widget": {
            "kind": "label", "name": "nope"}})
        check("studio designer refuses non-panel parent",
              status == 400)
        status, _ = op({"op": "reparent", "name": "root",
                        "parent": "inner"})
        check("studio designer refuses cycle", status == 400)
        status, data = op({"op": "set", "name": "buy",
                           "props": {"text": "اشترِ", "x": 9}})
        check("studio designer set props",
              status == 200 and data["can_undo"])
        status, data = op({"op": "undo"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer undo",
              preview["buy"]["text"] == "Buy"
              and preview["buy"]["x"] == 22 and data["can_redo"])
        status, data = op({"op": "redo"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer redo",
              preview["buy"]["text"] == "اشترِ")
        # Save/load: the session JSON round-trips through a
        # fresh request with history intact.
        op({"op": "undo"})
        saved = session
        status, data = post("/api/designer", {"session": saved})
        check("studio designer save/load round-trip",
              status == 200 and data["session"] == saved
              and data["can_undo"] and data["can_redo"])
        # Generated source compiles and runs as an outside
        # developer would use it.
        src = ROOT / ".closure10-designer.yev"
        src.write_text(data["source"].replace(
            'import "std/ui.yev";', 'import "std/ui.yev";'))
        out = Path(td) / "designer_app"
        try:
            r = run([str(YEVC), "build", str(src), "-o", str(out)])
            ran = run([str(out)], cwd=td) if r.returncode == 0 else r
            check("studio designer source builds and runs",
                  r.returncode == 0 and "widgets: 3" in ran.stdout,
                  (r.stderr or "")[-300:] + (ran.stdout or "")[-200:])
        finally:
            src.unlink(missing_ok=True)
        # Cross-origin POST is refused by the existing guard.
        status, _ = post("/api/designer",
                         {"session": None, "op": {"op": "clear"}},
                         headers={"Origin": "http://evil.example"})
        check("studio designer cross-origin refused",
              status in (401, 403), str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC}")
        return 1
    with tempfile.TemporaryDirectory(
            dir=_check_tmp_parent()) as td:
        jpeg_checks(td)
        lsp_checks()
        studio_checks(td)
        # Outside-developer example builds and runs.
        out = Path(td) / "closure10_stage2"
        r = run([str(YEVC), "build",
                 str(ROOT / "examples" / "closure10_stage2.yev"),
                 "-o", str(out)])
        ran = run([str(out)], cwd=td) if r.returncode == 0 else r
        check("example closure10_stage2 runs",
              r.returncode == 0
              and "sof11 bytes" in ran.stdout
              and "mismatches 0" in ran.stdout
              and "hierarchical bytes" in ran.stdout
              and "sof10 bytes" in ran.stdout,
              (r.stderr or "")[-300:] + (ran.stdout or "")[-300:])
    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
