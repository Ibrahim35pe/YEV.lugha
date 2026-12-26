#!/usr/bin/env python3
"""jpeg_arith12 driver: YEV arithmetic-coded (SOF9/SOF10)
and 12-bit JPEG decoding vs an independent Python reference.

No arithmetic JPEG encoder is available in this environment
(Pillow/libjpeg-turbo and ffmpeg's mjpeg encoder are
Huffman only), so this harness carries its own arithmetic
encoder and decoder written from ITU T.81 Annex D/F/G
procedures (probability estimation Table D.2, DC/AC
conditioning with DAC parameters, sequential and
progressive scan procedures). The Python encoder and
decoder are first checked against each other at
coefficient level. Pillow's libjpeg-turbo does decode
8-bit arithmetic JPEG, so sequential/progressive/custom-
DAC fixtures are also decoded by Pillow and must agree
with the reference rendering: that validates the harness
encoder (and therefore the streams YEV is fed) against a
third-party implementation. YEV must then reproduce the
reference rendering of the same quantized coefficients
pixel-wise. 12-bit files are rejected by Pillow's 8-bit
libjpeg build; ffmpeg decodes 12-bit Huffman (used as an
oracle there) but rejects arithmetic coding outright.

12-bit fixtures cover Huffman SOF1/SOF2 and arithmetic
SOF9/SOF10; the reference rendering scales 12-bit samples
to the 8-bit canvas the way docs/JPEG_DECODE.md declares.

Usage: python3 tests/jpeg_arith12/run_all.py (repo root)
Uses ./target/debug/yevc; set YEVC to override.
"""
import io
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
YEVC = os.environ.get("YEVC", str(ROOT / "target" / "debug" / "yevc"))
TOOL_SRC = ROOT / "tests" / "jpeg_decode" / "jpeg_decode_tool.yev"

ZIG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
       12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21,
       28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30,
       37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61,
       54, 47, 55, 62, 63]

failures = []
stats = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


# ---------- T.81 Table D.2 probability estimation ----------
# (Qe, next_index_LPS, next_index_MPS, switch_MPS); entry 113
# is the fixed 0.5 estimate.
ARITAB = [
    (0x5A1D, 1, 1, 1), (0x2586, 14, 2, 0), (0x1114, 16, 3, 0),
    (0x080B, 18, 4, 0), (0x03D8, 20, 5, 0), (0x01DA, 23, 6, 0),
    (0x00E5, 25, 7, 0), (0x006F, 28, 8, 0), (0x0036, 30, 9, 0),
    (0x001A, 33, 10, 0), (0x000D, 35, 11, 0), (0x0006, 9, 12, 0),
    (0x0003, 10, 13, 0), (0x0001, 12, 13, 0), (0x5A7F, 15, 15, 1),
    (0x3F25, 36, 16, 0), (0x2CF2, 38, 17, 0), (0x207C, 39, 18, 0),
    (0x17B9, 40, 19, 0), (0x1182, 42, 20, 0), (0x0CEF, 43, 21, 0),
    (0x09A1, 45, 22, 0), (0x072F, 46, 23, 0), (0x055C, 48, 24, 0),
    (0x0406, 49, 25, 0), (0x0303, 51, 26, 0), (0x0240, 52, 27, 0),
    (0x01B1, 54, 28, 0), (0x0144, 56, 29, 0), (0x00F5, 57, 30, 0),
    (0x00B7, 59, 31, 0), (0x008A, 60, 32, 0), (0x0068, 62, 33, 0),
    (0x004E, 63, 34, 0), (0x003B, 32, 35, 0), (0x002C, 33, 9, 0),
    (0x5AE1, 37, 37, 1), (0x484C, 64, 38, 0), (0x3A0D, 65, 39, 0),
    (0x2EF1, 67, 40, 0), (0x261F, 68, 41, 0), (0x1F33, 69, 42, 0),
    (0x19A8, 70, 43, 0), (0x1518, 72, 44, 0), (0x1177, 73, 45, 0),
    (0x0E74, 74, 46, 0), (0x0BFB, 75, 47, 0), (0x09F8, 77, 48, 0),
    (0x0861, 78, 49, 0), (0x0706, 79, 50, 0), (0x05CD, 48, 51, 0),
    (0x04DE, 50, 52, 0), (0x040F, 50, 53, 0), (0x0363, 51, 54, 0),
    (0x02D4, 52, 55, 0), (0x025C, 53, 56, 0), (0x01F8, 54, 57, 0),
    (0x01A4, 55, 58, 0), (0x0160, 56, 59, 0), (0x0125, 57, 60, 0),
    (0x00F6, 58, 61, 0), (0x00CB, 59, 62, 0), (0x00AB, 61, 63, 0),
    (0x008F, 61, 32, 0), (0x5B12, 65, 65, 1), (0x4D04, 80, 66, 0),
    (0x412C, 81, 67, 0), (0x37D8, 82, 68, 0), (0x2FE8, 83, 69, 0),
    (0x293C, 84, 70, 0), (0x2379, 86, 71, 0), (0x1EDF, 87, 72, 0),
    (0x1AA9, 87, 73, 0), (0x174E, 72, 74, 0), (0x1424, 72, 75, 0),
    (0x119C, 74, 76, 0), (0x0F6B, 74, 77, 0), (0x0D51, 75, 78, 0),
    (0x0BB6, 77, 79, 0), (0x0A40, 77, 48, 0), (0x5832, 80, 81, 1),
    (0x4D1C, 88, 82, 0), (0x438E, 89, 83, 0), (0x3BDD, 90, 84, 0),
    (0x34EE, 91, 85, 0), (0x2EAE, 92, 86, 0), (0x299A, 93, 87, 0),
    (0x2516, 86, 71, 0), (0x5570, 88, 89, 1), (0x4CA9, 95, 90, 0),
    (0x44D9, 96, 91, 0), (0x3E22, 97, 92, 0), (0x3824, 99, 93, 0),
    (0x32B4, 99, 94, 0), (0x2E17, 93, 86, 0), (0x56A8, 95, 96, 1),
    (0x4F46, 101, 97, 0), (0x47E5, 102, 98, 0),
    (0x41CF, 103, 99, 0), (0x3C3D, 104, 100, 0),
    (0x375E, 99, 93, 0), (0x5231, 105, 102, 0),
    (0x4C0F, 106, 103, 0), (0x4639, 107, 104, 0),
    (0x415E, 103, 99, 0), (0x5627, 105, 106, 1),
    (0x50E7, 108, 107, 0), (0x4B85, 109, 103, 0),
    (0x5597, 110, 109, 0), (0x504F, 111, 107, 0),
    (0x5A10, 110, 111, 1), (0x5522, 112, 109, 0),
    (0x59EB, 112, 111, 1), (0x5A1D, 113, 113, 0),
]
assert len(ARITAB) == 114


class ArithEncoder:
    """QM-coder encoder (T.81 D.1) with stacked-FF / pending
    zero handling and discard-final-zeros termination."""

    def __init__(self):
        self.out = bytearray()
        self.dc_stats = {}
        self.ac_stats = {}
        self.fixed = [113]
        self.reset_registers()

    def reset_registers(self):
        self.c = 0
        self.a = 0x10000
        self.sc = 0
        self.zc = 0
        self.ct = 11
        self.buffer = -1

    def stats(self, kind, tbl):
        store = self.dc_stats if kind == "dc" else self.ac_stats
        if tbl not in store:
            store[tbl] = [0] * (64 if kind == "dc" else 256)
        return store[tbl]

    def reset_stats(self, kind, tbl):
        store = self.stats(kind, tbl)
        for i in range(len(store)):
            store[i] = 0

    def _emit(self, byte):
        self.out.append(byte)
        if byte == 0xFF:
            self.out.append(0)

    def _emit_buffer_plus_one(self):
        if self.buffer >= 0:
            while self.zc:
                self._emit(0)
                self.zc -= 1
            self._emit(self.buffer + 1)

    def _flush_stacked(self):
        if self.buffer == 0:
            self.zc += 1
        elif self.buffer > 0:
            while self.zc:
                self._emit(0)
                self.zc -= 1
            self._emit(self.buffer)
        if self.sc:
            while self.zc:
                self._emit(0)
                self.zc -= 1
            while self.sc:
                self._emit(0xFF)
                self.sc -= 1

    def encode(self, stats, index, val):
        sv = stats[index]
        qe, nl, nm, switch = ARITAB[sv & 0x7F]
        nl |= switch << 7
        self.a -= qe
        if val != (sv >> 7):
            if self.a >= qe:
                self.c += self.a
                self.a = qe
            stats[index] = (sv & 0x80) ^ nl
        else:
            if self.a >= 0x8000:
                return
            if self.a < qe:
                self.c += self.a
                self.a = qe
            stats[index] = (sv & 0x80) ^ nm
        while True:
            self.a <<= 1
            self.c <<= 1
            self.ct -= 1
            if self.ct == 0:
                temp = self.c >> 19
                if temp > 0xFF:
                    self._emit_buffer_plus_one()
                    self.zc += self.sc
                    self.sc = 0
                    self.buffer = temp & 0xFF
                elif temp == 0xFF:
                    self.sc += 1
                else:
                    self._flush_stacked()
                    self.buffer = temp & 0xFF
                self.c &= 0x7FFFF
                self.ct += 8
            if self.a >= 0x8000:
                break

    def encode_fixed(self, val):
        self.encode(self.fixed, 0, val)

    def finish(self):
        """Terminate the scan (D.1.8); returns entropy bytes
        and resets registers for the next scan/restart."""
        temp = (self.a - 1 + self.c) & 0xFFFF0000
        if temp < self.c:
            self.c = temp + 0x8000
        else:
            self.c = temp
        self.c <<= self.ct
        if self.c & 0xF8000000:
            self._emit_buffer_plus_one()
            self.zc += self.sc
            self.sc = 0
        else:
            self._flush_stacked()
        if self.c & 0x7FFF800:
            while self.zc:
                self._emit(0)
                self.zc -= 1
            self._emit((self.c >> 19) & 0xFF)
            if self.c & 0x7F800:
                self._emit((self.c >> 11) & 0xFF)
        data = bytes(self.out)
        self.out = bytearray()
        self.reset_registers()
        return data


class ArithDecoder:
    """Independent QM-coder decoder (T.81 D.2) over one
    scan's entropy bytes; zero-stuffs past the end like the
    spec convention for discarded final zeros."""

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.marker = -1
        self.dc_stats = {}
        self.ac_stats = {}
        self.fixed = [113]
        self.reset_registers()

    def reset_registers(self):
        self.c = 0
        self.a = 0
        self.ct = -16

    def stats(self, kind, tbl):
        store = self.dc_stats if kind == "dc" else self.ac_stats
        if tbl not in store:
            store[tbl] = [0] * (64 if kind == "dc" else 256)
        return store[tbl]

    def reset_stats(self, kind, tbl):
        store = self.stats(kind, tbl)
        for i in range(len(store)):
            store[i] = 0

    def _next_byte(self):
        if self.marker >= 0 or self.pos >= len(self.data):
            return 0
        byte = self.data[self.pos]
        self.pos += 1
        if byte != 0xFF:
            return byte
        nxt = 0xFF
        while nxt == 0xFF:
            if self.pos >= len(self.data):
                return 0
            nxt = self.data[self.pos]
            self.pos += 1
        if nxt == 0:
            return 0xFF
        self.marker = nxt
        return 0

    def decode(self, stats, index):
        while self.a < 0x8000:
            self.ct -= 1
            if self.ct < 0:
                self.c = (self.c << 8) | self._next_byte()
                self.ct += 8
                if self.ct < 0:
                    self.ct += 1
                    if self.ct == 0:
                        self.a = 0x8000
            self.a <<= 1
        sv = stats[index]
        qe, nl, nm, switch = ARITAB[sv & 0x7F]
        nl |= switch << 7
        temp = self.a - qe
        self.a = temp
        temp <<= self.ct
        if self.c >= temp:
            self.c -= temp
            self.a = qe
            if temp >> self.ct < qe:
                stats[index] = (sv & 0x80) ^ nm
            else:
                stats[index] = (sv & 0x80) ^ nl
                sv ^= 0x80
        elif self.a < 0x8000:
            if self.a < qe:
                stats[index] = (sv & 0x80) ^ nl
                sv ^= 0x80
            else:
                stats[index] = (sv & 0x80) ^ nm
        return sv >> 7

    def decode_fixed(self):
        return self.decode(self.fixed, 0)


# ---------- arithmetic coefficient procedures (F/G) ----------

def arith_encode_dc_diff(enc, tbl, context, diff, cond_l, cond_u):
    """Returns the new DC conditioning context."""
    stats = enc.stats("dc", tbl)
    if diff == 0:
        enc.encode(stats, context, 0)
        return 0
    enc.encode(stats, context, 1)
    sign = 1 if diff < 0 else 0
    enc.encode(stats, context + 1, sign)
    st = context + 2 + sign
    v = abs(diff) - 1
    m = 0
    if v:
        enc.encode(stats, st, 1)
        m = 1
        v2 = v
        st = 20
        while v2 >> 1:
            enc.encode(stats, st, 1)
            m <<= 1
            st += 1
            v2 >>= 1
    enc.encode(stats, st, 0)
    if m < ((1 << cond_l) >> 1):
        new_context = 0
    elif m > ((1 << cond_u) >> 1):
        new_context = 12 + sign * 4
    else:
        new_context = 4 + sign * 4
    st += 14
    while m >> 1:
        m >>= 1
        enc.encode(stats, st, 1 if (m & v) else 0)
    return new_context


def arith_decode_dc_diff(dec, tbl, context, cond_l, cond_u):
    stats = dec.stats("dc", tbl)
    if dec.decode(stats, context) == 0:
        return 0, 0
    sign = dec.decode(stats, context + 1)
    st = context + 2 + sign
    m = dec.decode(stats, st)
    if m:
        st = 20
        while dec.decode(stats, st):
            m <<= 1
            assert m < 0x8000, "magnitude overflow"
            st += 1
    if m < ((1 << cond_l) >> 1):
        new_context = 0
    elif m > ((1 << cond_u) >> 1):
        new_context = 12 + sign * 4
    else:
        new_context = 4 + sign * 4
    v = m
    st += 14
    while m >> 1:
        m >>= 1
        if dec.decode(stats, st):
            v |= m
    v += 1
    return (-v if sign else v), new_context


def _arith_encode_ac_value(enc, stats, st, k, value, cond_k):
    """Magnitude category + bit pattern; sign already sent.
    st is the category bin for coefficient k."""
    v = abs(value) - 1
    m = 0
    if v:
        enc.encode(stats, st, 1)
        m = 1
        v2 = v
        if v2 >> 1:
            enc.encode(stats, st, 1)
            m <<= 1
            st = 189 if k <= cond_k else 217
            v2 >>= 1
            while v2 >> 1:
                enc.encode(stats, st, 1)
                m <<= 1
                st += 1
                v2 >>= 1
    enc.encode(stats, st, 0)
    st += 14
    while m >> 1:
        m >>= 1
        enc.encode(stats, st, 1 if (m & v) else 0)


def _arith_decode_ac_value(dec, stats, st, k, sign, cond_k):
    m = dec.decode(stats, st)
    if m:
        if dec.decode(stats, st):
            m <<= 1
            st = 189 if k <= cond_k else 217
            while dec.decode(stats, st):
                m <<= 1
                assert m < 0x8000, "magnitude overflow"
                st += 1
    v = m
    st += 14
    while m >> 1:
        m >>= 1
        if dec.decode(stats, st):
            v |= m
    v += 1
    return -v if sign else v


def _point_ac(coeff, al):
    return (1 if coeff >= 0 else -1) * (abs(coeff) >> al)


def arith_encode_ac_first(enc, tbl, coeffs, ss, se, al, cond_k):
    stats = enc.stats("ac", tbl)
    ke = se
    while ke > 0 and _point_ac(coeffs[ZIG[ke]], al) == 0:
        ke -= 1
    k = ss
    while k <= ke:
        st = 3 * (k - 1)
        enc.encode(stats, st, 0)
        while True:
            value = _point_ac(coeffs[ZIG[k]], al)
            if value:
                enc.encode(stats, st + 1, 1)
                enc.encode_fixed(1 if value < 0 else 0)
                break
            enc.encode(stats, st + 1, 0)
            st += 3
            k += 1
        _arith_encode_ac_value(enc, stats, st + 2, k, value,
                               cond_k)
        k += 1
    if k <= se:
        enc.encode(stats, 3 * (k - 1), 1)


def arith_decode_ac_first(dec, tbl, coeffs, ss, se, al, cond_k):
    stats = dec.stats("ac", tbl)
    k = ss
    while k <= se:
        st = 3 * (k - 1)
        if dec.decode(stats, st):
            break
        while dec.decode(stats, st + 1) == 0:
            st += 3
            k += 1
            assert k <= se, "spectral overflow"
        sign = dec.decode_fixed()
        value = _arith_decode_ac_value(dec, stats, st + 2, k,
                                       sign, cond_k)
        coeffs[ZIG[k]] = value << al
        k += 1


def arith_encode_ac_refine(enc, tbl, coeffs, ss, se, ah, al):
    stats = enc.stats("ac", tbl)
    ke = se
    while ke > 0 and (abs(coeffs[ZIG[ke]]) >> al) == 0:
        ke -= 1
    kex = ke
    while kex > 0 and (abs(coeffs[ZIG[kex]]) >> ah) == 0:
        kex -= 1
    k = ss
    while k <= ke:
        st = 3 * (k - 1)
        if k > kex:
            enc.encode(stats, st, 0)
        while True:
            coeff = coeffs[ZIG[k]]
            v = abs(coeff) >> al
            if v:
                if v >> 1:
                    enc.encode(stats, st + 2, v & 1)
                else:
                    enc.encode(stats, st + 1, 1)
                    enc.encode_fixed(1 if coeff < 0 else 0)
                break
            enc.encode(stats, st + 1, 0)
            st += 3
            k += 1
        k += 1
    if k <= se:
        enc.encode(stats, 3 * (k - 1), 1)


def arith_decode_ac_refine(dec, tbl, coeffs, ss, se, al):
    stats = dec.stats("ac", tbl)
    kex = se
    while kex > 0 and coeffs[ZIG[kex]] == 0:
        kex -= 1
    k = ss
    while k <= se:
        st = 3 * (k - 1)
        if k > kex and dec.decode(stats, st):
            break
        while True:
            at = ZIG[k]
            if coeffs[at]:
                if dec.decode(stats, st + 2):
                    coeffs[at] += (-1 if coeffs[at] < 0 else 1) \
                        << al
                break
            if dec.decode(stats, st + 1):
                sign = dec.decode_fixed()
                coeffs[at] = (-1 if sign else 1) << al
                break
            st += 3
            k += 1
            assert k <= se, "spectral overflow"
        k += 1


# ---------- Huffman writer (sequential + progressive first) --

class BitWriter:
    def __init__(self):
        self.bytes = bytearray()
        self.acc = 0
        self.bits = 0

    def put(self, code, length):
        self.acc = (self.acc << length) | code
        self.bits += length
        while self.bits >= 8:
            byte = (self.acc >> (self.bits - 8)) & 0xFF
            self.bytes.append(byte)
            if byte == 0xFF:
                self.bytes.append(0)
            self.bits -= 8
            self.acc &= (1 << self.bits) - 1

    def align(self):
        if self.bits:
            self.put((1 << (8 - self.bits)) - 1, 8 - self.bits)

    def restart(self, index):
        self.align()
        self.bytes += bytes([0xFF, 0xD0 + index])


def category(value):
    return abs(value).bit_length()


def value_bits(value, size):
    if value < 0:
        value -= 1
    return value & ((1 << size) - 1)


# ---------- JPEG builder + reference rendering ----------

COS = [[math.cos((2 * x + 1) * u * math.pi / 16)
        for x in range(8)] for u in range(8)]


def segment(marker, payload):
    return b"\xff" + bytes([marker]) \
        + struct.pack(">H", len(payload) + 2) + payload


class Builder:
    """Components: dicts plane(rows of samples at component
    resolution), h, v, tq, td, ta, id. Scans: list of
    (comp_indices, ss, se, ah, al); a sequential frame uses
    (indices, 0, 63, 0, 0) scans. dac: {tbl: (L, U)} for DC
    and {tbl: K} via dac_ac, or None to omit DAC entirely
    (spec defaults L=0, U=1, Kx=5). dac_per_scan optionally
    overrides (dac, dac_ac) before each scan."""

    def __init__(self, width, height, comps, quant, precision=8,
                 arith=False, progressive=False, huff=None,
                 restart_interval=0, dac=None, dac_ac=None,
                 adobe=None, quant16=False):
        self.width = width
        self.height = height
        self.comps = comps
        self.quant = quant
        self.precision = precision
        self.arith = arith
        self.progressive = progressive
        self.huff = huff or {}
        self.restart_interval = restart_interval
        self.dac = dac
        self.dac_ac = dac_ac
        self.adobe = adobe
        self.quant16 = quant16
        self.hmax = max(c["h"] for c in comps)
        self.vmax = max(c["v"] for c in comps)
        self.level = 1 << (precision - 1)
        for comp in comps:
            comp["cw"] = (width * comp["h"] + self.hmax - 1) \
                // self.hmax
            comp["ch"] = (height * comp["v"] + self.vmax - 1) \
                // self.vmax
            comp["blocks_x"] = max(
                (comp["cw"] + 7) // 8,
                ((width + 8 * self.hmax - 1)
                 // (8 * self.hmax)) * comp["h"])
            comp["blocks_y"] = max(
                (comp["ch"] + 7) // 8,
                ((height + 8 * self.vmax - 1)
                 // (8 * self.vmax)) * comp["v"])
            comp["coeffs"] = self._coefficients(comp)
            comp["stored"] = [[[0] * 64
                                for _ in range(comp["blocks_x"])]
                               for _ in range(comp["blocks_y"])]

    def _coefficients(self, comp):
        plane = comp["plane"]
        ph = len(plane)
        pw = len(plane[0])
        quant = self.quant[comp["tq"]]
        blocks = []
        for by in range(comp["blocks_y"]):
            row = []
            for bx in range(comp["blocks_x"]):
                samples = []
                for y in range(8):
                    for x in range(8):
                        sx = min(bx * 8 + x, pw - 1)
                        sy = min(by * 8 + y, ph - 1)
                        samples.append(plane[sy][sx] - self.level)
                coeffs = [0] * 64
                for v in range(8):
                    for u in range(8):
                        total = 0.0
                        for y in range(8):
                            for x in range(8):
                                total += samples[y * 8 + x] \
                                    * COS[u][x] * COS[v][y]
                        cu = 1 / math.sqrt(2) if u == 0 else 1
                        cv = 1 / math.sqrt(2) if v == 0 else 1
                        value = total * cu * cv / 4
                        q = quant[v * 8 + u]
                        coeffs[v * 8 + u] = int(
                            math.floor(abs(value) / q + 0.5)) \
                            * (1 if value >= 0 else -1)
                row.append(coeffs)
            blocks.append(row)
        return blocks

    def _scan_mcus(self, comp_indices):
        if len(comp_indices) > 1:
            mcus_x = (self.width + 8 * self.hmax - 1) \
                // (8 * self.hmax)
            mcus_y = (self.height + 8 * self.vmax - 1) \
                // (8 * self.vmax)
            mcus = []
            for my in range(mcus_y):
                for mx in range(mcus_x):
                    mcu = []
                    for ci in comp_indices:
                        comp = self.comps[ci]
                        for by in range(comp["v"]):
                            for bx in range(comp["h"]):
                                mcu.append((ci,
                                            mx * comp["h"] + bx,
                                            my * comp["v"] + by))
                    mcus.append(mcu)
            return mcus
        ci = comp_indices[0]
        comp = self.comps[ci]
        blocks_x = (comp["cw"] + 7) // 8
        blocks_y = (comp["ch"] + 7) // 8
        return [[(ci, bx, by)]
                for by in range(blocks_y)
                for bx in range(blocks_x)]

    def _cond(self, tbl):
        cond_l, cond_u = (self.dac or {}).get(tbl, (0, 1))
        cond_k = (self.dac_ac or {}).get(tbl, 5)
        return cond_l, cond_u, cond_k

    def _apply_stored(self, comp_indices, ss, se, ah, al):
        """Simulate the decoder's accumulated coefficients."""
        for ci in comp_indices:
            comp = self.comps[ci]
            for by in range(comp["blocks_y"]):
                for bx in range(comp["blocks_x"]):
                    true = comp["coeffs"][by][bx]
                    stored = comp["stored"][by][bx]
                    if not self.progressive:
                        comp["stored"][by][bx] = list(true)
                    elif ss == 0 and ah == 0:
                        stored[0] = (true[0] >> al) << al
                    elif ss == 0:
                        stored[0] += ((true[0] >> al) & 1) << al
                    elif ah == 0:
                        for k in range(ss, se + 1):
                            stored[ZIG[k]] = _point_ac(
                                true[ZIG[k]], al) << al
                    else:
                        for k in range(ss, se + 1):
                            at = ZIG[k]
                            if stored[at]:
                                bit = (abs(true[at]) >> al) & 1
                                stored[at] += (1 if stored[at] > 0
                                               else -1) \
                                    * (bit << al)
                            elif abs(true[at]) >> al == 1:
                                stored[at] = (1 if true[at] > 0
                                              else -1) << al

    # -- arithmetic scan encoding --
    def _encode_scan_arith(self, comp_indices, ss, se, ah, al,
                           interval):
        enc = ArithEncoder()
        mcus = self._scan_mcus(comp_indices)
        preds = {}
        contexts = {}
        out = bytearray()
        rst = 0

        def reset_stats():
            for ci in comp_indices:
                comp = self.comps[ci]
                if not self.progressive \
                        or (ss == 0 and ah == 0):
                    enc.reset_stats("dc", comp["td"])
                    preds[ci] = 0
                    contexts[ci] = 0
                if not self.progressive or ss > 0:
                    enc.reset_stats("ac", comp["ta"])

        reset_stats()
        for index, mcu in enumerate(mcus):
            if interval and index > 0 and index % interval == 0:
                out += enc.finish()
                out += bytes([0xFF, 0xD0 + rst % 8])
                rst += 1
                reset_stats()
            for ci, bx, by in mcu:
                comp = self.comps[ci]
                coeffs = comp["coeffs"][by][bx]
                cond_l, cond_u, cond_k = self._cond(comp["td"])
                _, _, cond_k_ac = self._cond(comp["ta"])
                if not self.progressive:
                    diff = coeffs[0] - preds[ci]
                    preds[ci] = coeffs[0]
                    contexts[ci] = arith_encode_dc_diff(
                        enc, comp["td"], contexts[ci], diff,
                        cond_l, cond_u)
                    arith_encode_ac_first(
                        enc, comp["ta"], coeffs, 1, 63, 0,
                        cond_k_ac)
                elif ss == 0 and ah == 0:
                    temp = coeffs[0] >> al
                    diff = temp - preds[ci]
                    preds[ci] = temp
                    contexts[ci] = arith_encode_dc_diff(
                        enc, comp["td"], contexts[ci], diff,
                        cond_l, cond_u)
                elif ss == 0:
                    enc.encode_fixed((coeffs[0] >> al) & 1)
                elif ah == 0:
                    arith_encode_ac_first(
                        enc, comp["ta"], coeffs, ss, se, al,
                        cond_k_ac)
                else:
                    arith_encode_ac_refine(
                        enc, comp["ta"], coeffs, ss, se, ah, al)
        out += enc.finish()
        return bytes(out)

    # -- Huffman scan encoding --
    def _huff_put(self, writer, tc, th, symbol):
        code, length = self.huff[(tc, th)][symbol]
        writer.put(code, length)

    def _encode_scan_huff(self, comp_indices, ss, se, ah, al,
                          interval):
        writer = BitWriter()
        mcus = self._scan_mcus(comp_indices)
        preds = {}
        rst = 0
        # AC-first EOB runs need lookahead over the block list;
        # handled by precomputing per-block last-nonzero.
        blocks = [mcu[0] for mcu in mcus] \
            if len(comp_indices) == 1 else None
        index = 0
        while index < len(mcus):
            if interval and index > 0 and index % interval == 0:
                writer.restart(rst % 8)
                rst += 1
                preds = {}
            if self.progressive and ss > 0 and ah == 0:
                ci, bx, by = blocks[index]
                comp = self.comps[ci]
                coeffs = comp["coeffs"][by][bx]

                def temp(block_coeffs, k):
                    return _point_ac(block_coeffs[ZIG[k]], al)

                def last_nonzero(block_coeffs):
                    last = None
                    for k in range(ss, se + 1):
                        if temp(block_coeffs, k):
                            last = k
                    return last

                if last_nonzero(coeffs) is None:
                    run = 1
                    while index + run < len(blocks):
                        if interval and (index + run) \
                                % interval == 0:
                            break
                        nci, nbx, nby = blocks[index + run]
                        if last_nonzero(
                                self.comps[nci]["coeffs"]
                                [nby][nbx]) is not None:
                            break
                        run += 1
                    r = run.bit_length() - 1
                    self._huff_put(writer, 1, comp["ta"], r << 4)
                    if r:
                        writer.put(run - (1 << r), r)
                    index += run
                    continue
                run = 0
                for k in range(ss, last_nonzero(coeffs) + 1):
                    value = temp(coeffs, k)
                    if value == 0:
                        run += 1
                        continue
                    while run >= 16:
                        self._huff_put(writer, 1, comp["ta"],
                                       0xF0)
                        run -= 16
                    size = category(value)
                    self._huff_put(writer, 1, comp["ta"],
                                   (run << 4) | size)
                    writer.put(value_bits(value, size), size)
                    run = 0
                if last_nonzero(coeffs) < se:
                    # EOB run over this block's remainder plus
                    # following blocks with no nonzero in band.
                    run = 1
                    while index + run < len(blocks):
                        if interval and (index + run) \
                                % interval == 0:
                            break
                        nci, nbx, nby = blocks[index + run]
                        if last_nonzero(
                                self.comps[nci]["coeffs"]
                                [nby][nbx]) is not None:
                            break
                        run += 1
                    r = run.bit_length() - 1
                    self._huff_put(writer, 1, comp["ta"], r << 4)
                    if r:
                        writer.put(run - (1 << r), r)
                    index += run
                else:
                    index += 1
                continue
            for ci, bx, by in mcus[index]:
                comp = self.comps[ci]
                coeffs = comp["coeffs"][by][bx]
                if self.progressive and ss == 0:
                    if ah == 0:
                        temp = coeffs[0] >> al
                        diff = temp - preds.get(ci, 0)
                        preds[ci] = temp
                        size = category(diff)
                        self._huff_put(writer, 0, comp["td"],
                                       size)
                        if size:
                            writer.put(value_bits(diff, size),
                                       size)
                    else:
                        writer.put((coeffs[0] >> al) & 1, 1)
                elif not self.progressive:
                    diff = coeffs[0] - preds.get(ci, 0)
                    preds[ci] = coeffs[0]
                    size = category(diff)
                    self._huff_put(writer, 0, comp["td"], size)
                    if size:
                        writer.put(value_bits(diff, size), size)
                    run = 0
                    last = 0
                    for k in range(1, 64):
                        if coeffs[ZIG[k]]:
                            last = k
                    for k in range(1, last + 1):
                        value = coeffs[ZIG[k]]
                        if value == 0:
                            run += 1
                            continue
                        while run >= 16:
                            self._huff_put(writer, 1,
                                           comp["ta"], 0xF0)
                            run -= 16
                        size = category(value)
                        self._huff_put(writer, 1, comp["ta"],
                                       (run << 4) | size)
                        writer.put(value_bits(value, size), size)
                        run = 0
                    if last < 63:
                        self._huff_put(writer, 1, comp["ta"], 0)
                else:
                    raise AssertionError(
                        "huffman AC refine not in this harness")
            index += 1
        writer.align()
        return bytes(writer.bytes)

    def encode(self, scans, restart_intervals=None,
               dac_per_scan=None):
        out = bytearray(b"\xff\xd8")
        out += segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01"
                       b"\x00\x01\x00\x00")
        if self.adobe is not None:
            out += segment(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00"
                           + bytes([self.adobe]))
        for tq in sorted(self.quant):
            if self.quant16:
                payload = bytes([0x10 | tq]) + b"".join(
                    struct.pack(">H", self.quant[tq][ZIG[i]])
                    for i in range(64))
            else:
                payload = bytes([tq]) + bytes(
                    self.quant[tq][ZIG[i]] for i in range(64))
            out += segment(0xDB, payload)
        sof = struct.pack(">BHHB", self.precision, self.height,
                          self.width, len(self.comps))
        for i, comp in enumerate(self.comps):
            sof += bytes([comp.get("id", i + 1),
                          (comp["h"] << 4) | comp["v"],
                          comp["tq"]])
        if self.progressive:
            marker = 0xCA if self.arith else 0xC2
        elif self.arith:
            marker = 0xC9
        else:
            marker = 0xC1 if self.precision > 8 else 0xC0
        out += segment(marker, sof)
        if not self.arith:
            for (tc, th), table in sorted(self.huff.items()):
                counts = [0] * 16
                symbols = []
                for symbol, (code, length) in sorted(
                        table.items(), key=lambda item: item[1]):
                    counts[length - 1] += 1
                    symbols.append(symbol)
                payload = bytes([(tc << 4) | th]) \
                    + bytes(counts) + bytes(symbols)
                out += segment(0xC4, payload)
        interval = self.restart_interval
        for scan_index, (comp_indices, ss, se, ah, al) \
                in enumerate(scans):
            if dac_per_scan is not None:
                self.dac, self.dac_ac = dac_per_scan[scan_index]
            if self.arith and (self.dac is not None
                               or self.dac_ac is not None):
                payload = bytearray()
                for tbl in sorted(self.dac or {}):
                    cond_l, cond_u = self.dac[tbl]
                    payload += bytes([tbl,
                                      cond_l | (cond_u << 4)])
                for tbl in sorted(self.dac_ac or {}):
                    payload += bytes([0x10 | tbl,
                                      self.dac_ac[tbl]])
                if payload:
                    out += segment(0xCC, bytes(payload))
            if restart_intervals is not None:
                new_interval = restart_intervals[scan_index]
                if new_interval != interval or scan_index == 0:
                    out += segment(0xDD,
                                   struct.pack(">H",
                                               new_interval))
                interval = new_interval
            elif interval and scan_index == 0:
                out += segment(0xDD, struct.pack(">H", interval))
            sos = bytes([len(comp_indices)])
            for ci in comp_indices:
                comp = self.comps[ci]
                sos += bytes([comp.get("id", ci + 1),
                              (comp["td"] << 4) | comp["ta"]])
            sos += bytes([ss, se, (ah << 4) | al])
            out += segment(0xDA, sos)
            if self.arith:
                out += self._encode_scan_arith(
                    comp_indices, ss, se, ah, al, interval)
            else:
                out += self._encode_scan_huff(
                    comp_indices, ss, se, ah, al, interval)
            self._apply_stored(comp_indices, ss, se, ah, al)
        out += b"\xff\xd9"
        return bytes(out)

    # -- reference rendering of stored coefficients --
    def reference_rgb(self):
        max_sample = (1 << self.precision) - 1
        planes = []
        for comp in self.comps:
            quant = self.quant[comp["tq"]]
            plane_w = comp["blocks_x"] * 8
            plane_h = comp["blocks_y"] * 8
            plane = [[self.level] * plane_w
                     for _ in range(plane_h)]
            for by in range(comp["blocks_y"]):
                for bx in range(comp["blocks_x"]):
                    coeffs = comp["stored"][by][bx]
                    deq = [coeffs[i] * quant[i] for i in range(64)]
                    for y in range(8):
                        for x in range(8):
                            total = 0.0
                            for v in range(8):
                                cv = 1 / math.sqrt(2) \
                                    if v == 0 else 1
                                row = 0.0
                                for u in range(8):
                                    cu = 1 / math.sqrt(2) \
                                        if u == 0 else 1
                                    row += cu * deq[v * 8 + u] \
                                        * COS[u][x]
                                total += cv * row * COS[v][y]
                            sample = int(math.floor(
                                total / 4 + 0.5)) + self.level
                            plane[by * 8 + y][bx * 8 + x] = \
                                max(0, min(max_sample, sample))
            planes.append(plane)

        def sample_at(ci, x, y):
            comp = self.comps[ci]
            plane = planes[ci]
            if comp["h"] == self.hmax and comp["v"] == self.vmax:
                return plane[y][x]
            fx = (x + 0.5) * comp["h"] / self.hmax - 0.5
            if self.hmax == 2 * comp["h"] and comp["cw"] <= 2:
                fx = x // 2
            fy = (y + 0.5) * comp["v"] / self.vmax - 0.5
            if self.hmax == 2 * comp["h"] and comp["cw"] <= 2 \
                    and self.vmax == 2 * comp["v"]:
                fy = y // 2
            x0 = math.floor(fx)
            y0 = math.floor(fy)
            tx = fx - x0
            ty = fy - y0
            max_x = comp["cw"] - 1
            max_y = comp["ch"] - 1
            xa = max(0, min(max_x, x0))
            xb = max(0, min(max_x, x0 + 1))
            ya = max(0, min(max_y, y0))
            yb = max(0, min(max_y, y0 + 1))
            top = plane[ya][xa] \
                + (plane[ya][xb] - plane[ya][xa]) * tx
            bottom = plane[yb][xa] \
                + (plane[yb][xb] - plane[yb][xa]) * tx
            value = int(math.floor(
                top + (bottom - top) * ty + 0.5))
            return max(0, min(max_sample, value))

        shift = self.precision - 8
        rounding = (1 << (shift - 1)) if shift else 0

        def to_byte(value):
            value = max(0, min(max_sample, value))
            return max(0, min(255, (value + rounding) >> shift))

        rgb_ids = len(self.comps) == 3 \
            and [c.get("id", i + 1)
                 for i, c in enumerate(self.comps)] == [82, 71, 66]
        out = bytearray()
        for y in range(self.height):
            for x in range(self.width):
                if len(self.comps) == 1:
                    gray = to_byte(sample_at(0, x, y))
                    out += bytes([gray, gray, gray])
                elif len(self.comps) == 3 \
                        and (self.adobe == 0 or rgb_ids):
                    out += bytes([to_byte(sample_at(0, x, y)),
                                  to_byte(sample_at(1, x, y)),
                                  to_byte(sample_at(2, x, y))])
                elif len(self.comps) == 4 and self.adobe == 0:
                    cc = max_sample - sample_at(0, x, y)
                    mm = max_sample - sample_at(1, x, y)
                    ym = max_sample - sample_at(2, x, y)
                    kk = max_sample - sample_at(3, x, y)
                    out += bytes([
                        to_byte((max_sample - cc)
                                * (max_sample - kk) // max_sample),
                        to_byte((max_sample - mm)
                                * (max_sample - kk) // max_sample),
                        to_byte((max_sample - ym)
                                * (max_sample - kk) // max_sample)])
                else:
                    yy = sample_at(0, x, y)
                    cb = sample_at(1, x, y)
                    cr = sample_at(2, x, y)
                    if len(self.comps) == 4:
                        yy = max_sample - yy
                        cb = max_sample - cb
                        cr = max_sample - cr
                    cbf = cb - self.level
                    crf = cr - self.level
                    r = int(math.floor(yy + 1.402 * crf + 0.5))
                    g = int(math.floor(
                        yy - 0.344136 * cbf - 0.714136 * crf
                        + 0.5))
                    b = int(math.floor(yy + 1.772 * cbf + 0.5))
                    if len(self.comps) == 4:
                        kk = sample_at(3, x, y)
                        r = max(0, min(max_sample, r)) * kk \
                            // max_sample
                        g = max(0, min(max_sample, g)) * kk \
                            // max_sample
                        b = max(0, min(max_sample, b)) * kk \
                            // max_sample
                    out += bytes([to_byte(r), to_byte(g),
                                  to_byte(b)])
        return bytes(out)


# ---------- fixtures ----------

def pillow_tables(quality=90):
    from PIL import Image
    image = Image.new("RGB", (16, 16), (90, 140, 200))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=quality, subsampling=0)
    data = buf.getvalue()
    quant = {}
    huff = {}
    pos = 2
    while pos + 1 < len(data):
        marker = data[pos + 1]
        if marker == 0xD9:
            break
        length = (data[pos + 2] << 8) + data[pos + 3]
        seg_end = pos + 2 + length
        if marker == 0xDB:
            p = pos + 4
            while p < seg_end:
                tq = data[p] & 15
                values = [0] * 64
                for i in range(64):
                    values[ZIG[i]] = data[p + 1 + i]
                quant[tq] = values
                p += 65
        elif marker == 0xC4:
            p = pos + 4
            while p < seg_end:
                tc, th = data[p] >> 4, data[p] & 15
                counts = list(data[p + 1:p + 17])
                symbols = list(data[p + 17:
                                    p + 17 + sum(counts)])
                table = {}
                code = 0
                index = 0
                for length_bits in range(1, 17):
                    for _ in range(counts[length_bits - 1]):
                        table[symbols[index]] = (code,
                                                 length_bits)
                        code += 1
                        index += 1
                    code <<= 1
                huff[(tc, th)] = table
                p += 17 + sum(counts)
        if marker == 0xDA:
            break
        pos = seg_end
    return quant, huff


def synthetic_huff():
    """Fixed-length codes covering every symbol sequential /
    progressive-first scans emit, incl. 12-bit DC categories
    to 15 and AC sizes to 14 (Annex K tables stop at 11/10)."""
    huff = {}
    for th in range(4):
        huff[(0, th)] = {symbol: (symbol, 4)
                         for symbol in range(16)}
        symbols = [r << 4 for r in range(15)] + [0xF0] + [
            (run << 4) | size
            for run in range(16) for size in range(1, 15)]
        huff[(1, th)] = {symbol: (index, 8)
                         for index, symbol in enumerate(symbols)}
    return huff


def rgb_pattern(w, h, precision=8):
    max_sample = (1 << precision) - 1
    scale = max_sample / 255.0
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            r = int((127 + 120 * math.sin(x / 9.0)) * scale)
            g = int((127 + 120 * math.cos(y / 7.0)) * scale)
            b = int(((x * 3 + y * 5) % 256) * scale)
            if x >= w // 2 and y < h // 2:
                r, g, b = [int(v * scale) for v in (230, 30, 30)]
            if x < w // 2 and y >= h // 2:
                r, g, b = [int(v * scale) for v in (30, 200, 60)]
            row.append((r, g, b))
        rows.append(row)
    return rows


def ycbcr_planes(rgb, precision=8):
    level = 1 << (precision - 1)
    max_sample = (1 << precision) - 1
    planes = [[], [], []]
    for row in rgb:
        yrow, cbrow, crrow = [], [], []
        for r, g, b in row:
            yy = 0.299 * r + 0.587 * g + 0.114 * b
            cb = level - 0.168736 * r - 0.331264 * g + 0.5 * b
            cr = level + 0.5 * r - 0.418688 * g - 0.081312 * b
            yrow.append(max(0, min(max_sample, round(yy))))
            cbrow.append(max(0, min(max_sample, round(cb))))
            crrow.append(max(0, min(max_sample, round(cr))))
        planes[0].append(yrow)
        planes[1].append(cbrow)
        planes[2].append(crrow)
    return planes


def downsample(plane, fx, fy):
    h = len(plane)
    w = len(plane[0])
    rows = []
    for y in range(0, h, fy):
        row = []
        for x in range(0, w, fx):
            total = 0
            count = 0
            for dy in range(fy):
                for dx in range(fx):
                    total += plane[min(y + dy, h - 1)] \
                        [min(x + dx, w - 1)]
                    count += 1
            row.append(total // count)
        rows.append(row)
    return rows


def color_comps(w, h, sampling, precision=8, td_ta=None):
    """sampling: (yh, yv, ch, cv) with chroma downsampled to
    match; returns (comps, original_rgb_bytes_scaled)."""
    rgb = rgb_pattern(w, h, precision)
    planes = ycbcr_planes(rgb, precision)
    yh, yv, ch, cv = sampling
    fx = yh // ch
    fy = yv // cv
    pairs = td_ta or [(0, 0), (1, 1), (1, 1)]
    comps = [
        {"plane": planes[0], "h": yh, "v": yv, "tq": 0,
         "td": pairs[0][0], "ta": pairs[0][1]},
        {"plane": downsample(planes[1], fx, fy), "h": ch,
         "v": cv, "tq": 1, "td": pairs[1][0],
         "ta": pairs[1][1]},
        {"plane": downsample(planes[2], fx, fy), "h": ch,
         "v": cv, "tq": 1, "td": pairs[2][0],
         "ta": pairs[2][1]},
    ]
    shift = precision - 8
    rounding = (1 << (shift - 1)) if shift else 0
    original = bytearray()
    for row in rgb:
        for pixel in row:
            for value in pixel:
                original.append(
                    max(0, min(255, (value + rounding) >> shift)))
    return comps, bytes(original)


def gray_comp(w, h, precision=8, extreme=False):
    max_sample = (1 << precision) - 1
    plane = []
    for y in range(h):
        row = []
        for x in range(w):
            if extreme:
                # Constant extreme blocks: DC diffs near the
                # 12-bit category limit, sharp AC edges.
                block = (x // 8 + y // 8) % 2
                value = max_sample if block else 0
                if (x + y) % 7 == 0:
                    value = max_sample // 2
            else:
                value = (x * 4 + y * 3 + ((x * y) % 29)) \
                    % (max_sample + 1)
            row.append(value)
        plane.append(row)
    return [{"plane": plane, "h": 1, "v": 1, "tq": 0,
             "td": 0, "ta": 0}]


def cmyk_comps(w, h, precision=8, ycck=False):
    max_sample = (1 << precision) - 1
    scale = max_sample / 255.0
    if ycck:
        rgb = rgb_pattern(w, h, precision)
        planes = ycbcr_planes(rgb, precision)
        # Adobe YCCK stores inverted Y/Cb/Cr and K.
        inv = [[[max_sample - v for v in row] for row in plane]
               for plane in planes]
        kplane = [[int(((x + y) % 128) * scale)
                   for x in range(w)] for y in range(h)]
        comps = [
            {"plane": inv[0], "h": 2, "v": 2, "tq": 0,
             "td": 0, "ta": 0},
            {"plane": downsample(inv[1], 2, 2), "h": 1, "v": 1,
             "tq": 1, "td": 1, "ta": 1},
            {"plane": downsample(inv[2], 2, 2), "h": 1, "v": 1,
             "tq": 1, "td": 1, "ta": 1},
            {"plane": downsample(kplane, 2, 2), "h": 1, "v": 1,
             "tq": 1, "td": 1, "ta": 1},
        ]
        return comps, 2
    planes = []
    for channel in range(4):
        plane = []
        for y in range(h):
            row = []
            for x in range(w):
                if channel == 0:
                    value = (x * 5) % 256
                elif channel == 1:
                    value = (y * 7) % 256
                elif channel == 2:
                    value = (x * 2 + y * 3) % 256
                else:
                    value = (x + y) % 128
                # Adobe CMYK stores inverted samples.
                row.append(max_sample - int(value * scale))
            plane.append(row)
        planes.append(plane)
    comps = [{"plane": planes[i], "h": 1, "v": 1,
              "tq": 0 if i == 0 else 1,
              "td": 0 if i == 0 else 1,
              "ta": 0 if i == 0 else 1} for i in range(4)]
    return comps, 0


# ---------- YEV tool ----------

def read_ppm(path):
    data = Path(path).read_bytes()
    parts = data.split(b"\n", 3)
    assert parts[0] == b"P6", parts[0]
    w, h = map(int, parts[1].split())
    assert parts[2] == b"255"
    raw = parts[3]
    assert len(raw) == w * h * 3, (len(raw), w, h)
    return (w, h), raw


class Tool:
    def __init__(self, exe, tmp):
        self.exe = exe
        self.tmp = tmp
        self.counter = 0

    def decode(self, data):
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


def expect_decode(tool, name, data, builder, components,
                  precision, original=None, max_err=2,
                  mean_err=0.35):
    code, out, meta, raw = tool.decode(data)
    check(f"{name}: decodes", code == 0, out[:500])
    if code != 0:
        return None
    check(f"{name}: dimensions/components/precision exact",
          meta == (builder.width, builder.height, components,
                   precision),
          f"yev {meta}")
    ref = builder.reference_rgb()
    errs = [abs(a - b) for a, b in zip(raw, ref)]
    max_e = max(errs) if errs else 0
    mean_e = sum(errs) / len(errs) if errs else 0
    stats.append((name, max_e, mean_e))
    check(f"{name}: vs reference max<={max_err}",
          max_e <= max_err, f"max={max_e} mean={mean_e:.3f}")
    check(f"{name}: vs reference mean<={mean_err}",
          mean_e <= mean_err, f"max={max_e} mean={mean_e:.3f}")
    if original is not None:
        mean_o = sum(abs(a - b) for a, b in zip(raw, original)) \
            / len(raw)
        mean_r = sum(abs(a - b) for a, b in zip(ref, original)) \
            / len(ref)
        check(f"{name}: vs original within reference+0.6",
              mean_o <= mean_r + 0.6,
              f"yev mean={mean_o:.3f} ref mean={mean_r:.3f}")
    return raw


def expect_error(tool, name, data, needle=None):
    code, out, meta, raw = tool.decode(data)
    check(f"corrupt {name}: clean error",
          code == 1 and "DECODE ERROR:" in out,
          f"code={code} out={out[:300]}")
    if needle:
        check(f"corrupt {name}: named {needle!r}",
              needle in out, out[:300])


def python_roundtrip_checks():
    """Encoder vs independent decoder at coefficient level,
    incl. conditioning extremes and restart resets."""
    rng = random.Random(20261225)
    trials = 0
    for cond in [(0, 1, 5), (2, 5, 1), (0, 15, 63), (7, 7, 30),
                 (1, 3, 12)]:
        cond_l, cond_u, cond_k = cond
        enc = ArithEncoder()
        diffs = [0, 1, -1, 2, -3, 127, -128, 4095, -4096,
                 16376, -16384, 32760, -32760] \
            + [rng.randint(-2000, 2000) for _ in range(200)]
        context = 0
        for diff in diffs:
            context = arith_encode_dc_diff(
                enc, 0, context, diff, cond_l, cond_u)
        blocks = []
        for _ in range(60):
            coeffs = [0] * 64
            for k in range(1, 64):
                if rng.random() < 0.35:
                    coeffs[ZIG[k]] = rng.choice(
                        [1, -1, 2, -3, 17, -64, 511, -1024,
                         rng.randint(-3000, 3000)])
            blocks.append(coeffs)
            arith_encode_ac_first(enc, 0, coeffs, 1, 63, 0,
                                  cond_k)
        data = enc.finish()
        dec = ArithDecoder(data)
        context = 0
        got_diffs = []
        for _ in diffs:
            diff, context = arith_decode_dc_diff(
                dec, 0, context, cond_l, cond_u)
            got_diffs.append(diff)
        check(f"python roundtrip DC cond={cond}",
              got_diffs == diffs)
        ok = True
        for coeffs in blocks:
            got = [0] * 64
            arith_decode_ac_first(dec, 0, got, 1, 63, 0, cond_k)
            if got != coeffs:
                ok = False
        check(f"python roundtrip AC cond={cond}", ok)
        trials += 1
    # Successive approximation: first Al=2 then refine to 0.
    for trial in range(30):
        coeffs = [rng.randint(-500, 500) if rng.random() < 0.5
                  else 0 for _ in range(64)]
        enc = ArithEncoder()
        arith_encode_ac_first(enc, 1, coeffs, 1, 63, 2, 5)
        part1 = enc.finish()
        enc.reset_stats("ac", 1)
        arith_encode_ac_refine(enc, 1, coeffs, 1, 63, 2, 1)
        part2 = enc.finish()
        enc.reset_stats("ac", 1)
        arith_encode_ac_refine(enc, 1, coeffs, 1, 63, 1, 0)
        part3 = enc.finish()
        stored = [0] * 64
        dec = ArithDecoder(part1)
        arith_decode_ac_first(dec, 1, stored, 1, 63, 2, 5)
        dec = ArithDecoder(part2)
        arith_decode_ac_refine(dec, 1, stored, 1, 63, 1)
        dec = ArithDecoder(part3)
        arith_decode_ac_refine(dec, 1, stored, 1, 63, 0)
        want = [0] + [coeffs[ZIG[k]] for k in range(1, 64)]
        got = [0] + [stored[ZIG[k]] for k in range(1, 64)]
        # Refinement reconstructs magnitude exactly; sign of
        # coefficients that became nonzero is preserved.
        if got != want:
            check(f"python roundtrip SA trial {trial}", False,
                  f"{got} vs {want}")
            return
    check("python roundtrip successive approximation x30", True)


def pillow_oracle(name, data, ref_rgb):
    """libjpeg-turbo arithmetic decoding as external oracle."""
    from PIL import Image
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        raw = image.convert("RGB").tobytes()
    except Exception as exc:  # noqa: BLE001
        check(f"Pillow oracle {name} decodes", False,
              f"{type(exc).__name__}: {exc}")
        return
    errs = [abs(a - b) for a, b in zip(raw, ref_rgb)]
    print(f"note: Pillow/libjpeg decodes {name}: vs "
          f"reference max={max(errs)} "
          f"mean={sum(errs) / len(errs):.3f}")
    check(f"Pillow oracle {name} agrees",
          max(errs) <= 4 and sum(errs) / len(errs) <= 0.6)


def ffmpeg_oracle(name, data, ref_rgb, w, h):
    """External oracle attempt: report, and compare only if
    ffmpeg actually decodes the file."""
    exe = None
    for candidate in ("ffmpeg",):
        r = subprocess.run(["which", candidate],
                           capture_output=True, text=True)
        if r.returncode == 0:
            exe = r.stdout.strip()
    if not exe:
        print(f"note: ffmpeg absent, no external oracle "
              f"for {name}")
        return
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        src = tmp / "in.jpg"
        out = tmp / "out.ppm"
        src.write_bytes(data)
        r = subprocess.run(
            [exe, "-v", "error", "-y", "-i", str(src),
             "-frames:v", "1", str(out)],
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not out.exists():
            print(f"note: ffmpeg cannot decode {name} "
                  f"(rc={r.returncode}: "
                  f"{r.stderr.strip()[:160]})")
            return
        # ffmpeg writes 16-bit PPM (maxval 4095) for 12-bit
        # input; scale that down to 8-bit for comparison.
        ppm = out.read_bytes()
        parts = ppm.split(b"\n", 3)
        if parts[0] != b"P6":
            print(f"note: ffmpeg {name} wrote non-P6 output")
            return
        size = tuple(map(int, parts[1].split()))
        maxval = int(parts[2])
        body = parts[3]
        if maxval > 255:
            raw = bytes(
                min(255, ((body[i] << 8) + body[i + 1]) * 255
                    // maxval)
                for i in range(0, len(body) - 1, 2))
        else:
            raw = body
        if size != (w, h):
            print(f"note: ffmpeg {name} size {size} != "
                  f"{(w, h)}")
            return
        errs = [abs(a - b) for a, b in zip(raw, ref_rgb)]
        print(f"note: ffmpeg decodes {name}: vs reference "
              f"max={max(errs)} mean="
              f"{sum(errs) / len(errs):.3f}")
        check(f"ffmpeg oracle {name} agrees",
              max(errs) <= 6
              and sum(errs) / len(errs) <= 1.0)


def main():
    python_roundtrip_checks()
    quant90, _ = pillow_tables(90)
    quant50, _ = pillow_tables(50)
    quant10, _ = pillow_tables(10)
    quant1 = {0: [1] * 64, 1: [1] * 64}
    huff = synthetic_huff()
    # Builder/reference sanity against Pillow on an ordinary
    # 8-bit Huffman file (Annex K tables): the same builder
    # and reference renderer then produce the arith/12-bit
    # fixtures Pillow cannot read.
    _, huff_annexk = pillow_tables(90)
    comps, _ = color_comps(61, 43, (2, 2, 1, 1))
    sanity = Builder(61, 43, comps, quant90, huff=huff_annexk)
    sanity_data = sanity.encode([([0, 1, 2], 0, 63, 0, 0)])
    from PIL import Image
    pillow_raw = Image.open(
        io.BytesIO(sanity_data)).convert("RGB").tobytes()
    ref_raw = sanity.reference_rgb()
    errs = [abs(a - b) for a, b in zip(pillow_raw, ref_raw)]
    check("builder+reference vs Pillow (8-bit huff sanity)",
          max(errs) <= 4 and sum(errs) / len(errs) <= 0.6,
          f"max={max(errs)} mean={sum(errs)/len(errs):.3f}")

    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        exe = tmp / "jpeg_decode_tool"
        result = subprocess.run(
            [YEVC, "build", str(TOOL_SRC), "-o", str(exe)],
            capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            print("FAIL: tool builds",
                  result.stdout + result.stderr)
            return 1
        print("ok: tool builds")
        tool = Tool(exe, tmp)

        def arith_seq(name, comps, w, h, quant, components,
                      original=None, precision=8, interval=0,
                      dac=None, dac_ac=None, adobe=None,
                      scans=None, quant16=False):
            builder = Builder(w, h, comps, quant,
                              precision=precision, arith=True,
                              restart_interval=interval,
                              dac=dac, dac_ac=dac_ac,
                              adobe=adobe, quant16=quant16)
            if scans is None:
                scans = [(list(range(len(comps))), 0, 63, 0, 0)]
            data = builder.encode(scans)
            expect_decode(tool, name, data, builder, components,
                          precision, original)
            return builder, data

        def arith_prog(name, comps, w, h, quant, components,
                       scans, original=None, precision=8,
                       interval=0, dac=None, dac_ac=None,
                       adobe=None, intervals=None,
                       dac_per_scan=None):
            builder = Builder(w, h, comps, quant,
                              precision=precision, arith=True,
                              progressive=True,
                              restart_interval=interval,
                              dac=dac, dac_ac=dac_ac,
                              adobe=adobe)
            data = builder.encode(
                scans, restart_intervals=intervals,
                dac_per_scan=dac_per_scan)
            expect_decode(tool, name, data, builder, components,
                          precision, original)
            return builder, data

        # ---- arithmetic sequential (SOF9) ----
        comps, original = color_comps(61, 43, (1, 1, 1, 1))
        builder, data = arith_seq(
            "arith seq 444 q90 default DAC omitted", comps,
            61, 43, quant90, 3, original)
        pillow_oracle("arith seq 444", data,
                      builder.reference_rgb())
        ffmpeg_oracle("arith seq 444", data,
                      builder.reference_rgb(), 61, 43)
        for sampling, label in [((2, 1, 1, 1), "422"),
                                ((2, 2, 1, 1), "420"),
                                ((4, 1, 1, 1), "411"),
                                ((1, 2, 1, 1), "440"),
                                ((3, 1, 1, 1), "311")]:
            comps, original = color_comps(61, 43, sampling)
            arith_seq(f"arith seq {label}", comps, 61, 43,
                      quant90, 3, original)
        comps, original = color_comps(64, 48, (2, 2, 1, 1))
        arith_seq("arith seq 420 restart=1", comps, 64, 48,
                  quant50, 3, original, interval=1)
        comps, original = color_comps(61, 43, (2, 2, 1, 1))
        arith_seq("arith seq 420 restart=7 q10", comps, 61, 43,
                  quant10, 3, original, interval=7)
        arith_seq("arith seq gray 61x43",
                  gray_comp(61, 43), 61, 43, quant90, 1)
        arith_seq("arith seq gray 1x1", gray_comp(1, 1), 1, 1,
                  quant90, 1)
        arith_seq("arith seq gray 17x9 quant1",
                  gray_comp(17, 9), 17, 9, quant1, 1)
        comps, original = color_comps(8, 8, (1, 1, 1, 1))
        arith_seq("arith seq 8x8 quant1", comps, 8, 8, quant1,
                  3, original)
        # Non-interleaved sequential scans.
        comps, original = color_comps(40, 24, (2, 2, 1, 1))
        arith_seq("arith seq non-interleaved", comps, 40, 24,
                  quant90, 3, original,
                  scans=[([0], 0, 63, 0, 0),
                         ([1], 0, 63, 0, 0),
                         ([2], 0, 63, 0, 0)])
        # Custom DAC conditioning + unusual table selectors.
        comps, original = color_comps(
            61, 43, (2, 2, 1, 1),
            td_ta=[(5, 9), (3, 12), (15, 15)])
        builder, data = arith_seq(
            "arith seq custom DAC tables 5/9/3/12/15",
            comps, 61, 43, quant90, 3, original,
            dac={5: (2, 5), 3: (0, 15), 15: (7, 7)},
            dac_ac={9: 1, 12: 63, 15: 30})
        pillow_oracle("arith seq custom DAC", data,
                      builder.reference_rgb())
        # RGB component ids and Adobe CMYK / YCCK.
        comps, original = color_comps(32, 24, (1, 1, 1, 1))
        rgb = rgb_pattern(32, 24)
        for i in range(3):
            comps[i]["plane"] = [[px[i] for px in row]
                                 for row in rgb]
            comps[i]["id"] = [82, 71, 66][i]
            comps[i]["tq"] = 0
        arith_seq("arith seq RGB ids", comps, 32, 24, quant90,
                  3, original)
        comps, adobe = cmyk_comps(40, 24)
        arith_seq("arith seq Adobe CMYK", comps, 40, 24,
                  quant90, 4, adobe=adobe)
        comps, adobe = cmyk_comps(40, 24, ycck=True)
        arith_seq("arith seq Adobe YCCK 420", comps, 40, 24,
                  quant90, 4, adobe=adobe)

        # ---- arithmetic progressive (SOF10) ----
        comps, original = color_comps(61, 43, (2, 2, 1, 1))
        scans = [([0, 1, 2], 0, 0, 0, 0),
                 ([0], 1, 5, 0, 0), ([0], 6, 63, 0, 0),
                 ([1], 1, 63, 0, 0), ([2], 1, 63, 0, 0)]
        builder, data = arith_prog(
            "arith prog spectral 420", comps, 61, 43, quant90,
            3, scans, original)
        pillow_oracle("arith prog spectral", data,
                      builder.reference_rgb())
        # Successive approximation, deep, interleaved order.
        comps, original = color_comps(48, 32, (1, 1, 1, 1))
        scans = [([0, 1, 2], 0, 0, 0, 2),
                 ([0], 1, 63, 0, 2), ([1], 1, 63, 0, 2),
                 ([2], 1, 63, 0, 2),
                 ([0, 1, 2], 0, 0, 2, 1),
                 ([0], 1, 63, 2, 1), ([1], 1, 63, 2, 1),
                 ([2], 1, 63, 2, 1),
                 ([0, 1, 2], 0, 0, 1, 0),
                 ([0], 1, 63, 1, 0), ([1], 1, 63, 1, 0),
                 ([2], 1, 63, 1, 0)]
        builder, data = arith_prog(
            "arith prog successive Al=2..0", comps,
            48, 32, quant90, 3, scans, original)
        pillow_oracle("arith prog successive", data,
                      builder.reference_rgb())
        # Single-coefficient bands, DC subset scans, AC first.
        comps, original = color_comps(32, 24, (1, 1, 1, 1))
        scans = [([0], 1, 1, 0, 0), ([0], 2, 2, 0, 0),
                 ([0, 1], 0, 0, 0, 1), ([2], 0, 0, 0, 1),
                 ([0], 3, 63, 0, 0), ([1], 1, 63, 0, 0),
                 ([2], 1, 63, 0, 0),
                 ([0, 1, 2], 0, 0, 1, 0)]
        arith_prog("arith prog 1-coeff bands AC-before-DC",
                   comps, 32, 24, quant90, 3, scans, original)
        # Restart in every scan type + DRI change.
        comps, original = color_comps(64, 48, (2, 2, 1, 1))
        scans = [([0, 1, 2], 0, 0, 0, 1),
                 ([0], 1, 63, 0, 1), ([1], 1, 63, 0, 1),
                 ([2], 1, 63, 0, 1),
                 ([0, 1, 2], 0, 0, 1, 0),
                 ([0], 1, 63, 1, 0), ([1], 1, 63, 1, 0),
                 ([2], 1, 63, 1, 0)]
        builder, data = arith_prog(
            "arith prog restart + DRI change", comps,
            64, 48, quant90, 3, scans, original,
            intervals=[2, 3, 1, 0, 4, 2, 0, 5])
        pillow_oracle("arith prog restart", data,
                      builder.reference_rgb())
        # DAC redefined between scans.
        comps, original = color_comps(40, 24, (1, 1, 1, 1))
        scans = [([0, 1, 2], 0, 0, 0, 0),
                 ([0], 1, 63, 0, 0), ([1], 1, 63, 0, 0),
                 ([2], 1, 63, 0, 0)]
        arith_prog("arith prog DAC redefined per scan", comps,
                   40, 24, quant90, 3, scans, original,
                   dac_per_scan=[({0: (3, 6), 1: (0, 2)}, None),
                                 (None, {0: 2}),
                                 (None, {1: 40}),
                                 (None, {1: 5})])
        # Partial progressive: later scans absent.
        comps, original = color_comps(32, 24, (1, 1, 1, 1))
        scans = [([0, 1, 2], 0, 0, 0, 1),
                 ([0], 1, 5, 0, 1)]
        arith_prog("arith prog partial", comps, 32, 24,
                   quant90, 3, scans)
        arith_prog("arith prog gray successive",
                   gray_comp(37, 21), 37, 21, quant90, 1,
                   [([0], 0, 0, 0, 3), ([0], 1, 63, 0, 3),
                    ([0], 0, 0, 3, 2), ([0], 1, 63, 3, 2),
                    ([0], 0, 0, 2, 1), ([0], 1, 63, 2, 1),
                    ([0], 0, 0, 1, 0), ([0], 1, 63, 1, 0)])

        # ---- 12-bit Huffman (SOF1 / SOF2) ----
        comps, original = color_comps(61, 43, (2, 2, 1, 1),
                                      precision=12)
        builder = Builder(61, 43, comps, quant90, precision=12,
                          huff=huff)
        data = builder.encode([([0, 1, 2], 0, 63, 0, 0)])
        expect_decode(tool, "12-bit huff seq 420", data,
                      builder, 3, 12, original)
        comps, original = color_comps(40, 24, (1, 1, 1, 1),
                                      precision=12)
        builder = Builder(40, 24, comps, quant90, precision=12,
                          huff=huff, restart_interval=2,
                          quant16=True)
        data = builder.encode([([0, 1, 2], 0, 63, 0, 0)])
        expect_decode(tool, "12-bit huff seq 444 DQT16 restart",
                      data, builder, 3, 12, original)
        builder = Builder(32, 24, gray_comp(32, 24, precision=12,
                                            extreme=True),
                          quant1, precision=12, huff=huff)
        data = builder.encode([([0], 0, 63, 0, 0)])
        expect_decode(tool, "12-bit huff gray extreme quant1",
                      data, builder, 1, 12)
        ffmpeg_oracle("12-bit huff gray extreme", data,
                      builder.reference_rgb(), 32, 24)
        comps, original = color_comps(48, 32, (2, 2, 1, 1),
                                      precision=12)
        builder = Builder(48, 32, comps, quant90, precision=12,
                          progressive=True, huff=huff,
                          restart_interval=3)
        data = builder.encode(
            [([0, 1, 2], 0, 0, 0, 1),
             ([0], 1, 5, 0, 0), ([0], 6, 63, 0, 0),
             ([1], 1, 63, 0, 0), ([2], 1, 63, 0, 0),
             ([0, 1, 2], 0, 0, 1, 0)])
        expect_decode(tool, "12-bit huff prog spectral+DC SA",
                      data, builder, 3, 12, original)
        builder = Builder(17, 9, gray_comp(17, 9, precision=12),
                          quant90, precision=12, huff=huff)
        data = builder.encode([([0], 0, 63, 0, 0)])
        expect_decode(tool, "12-bit huff gray 17x9", data,
                      builder, 1, 12)

        # ---- 12-bit arithmetic (SOF9 / SOF10) ----
        comps, original = color_comps(61, 43, (2, 2, 1, 1),
                                      precision=12)
        builder, data = arith_seq(
            "12-bit arith seq 420", comps, 61, 43, quant90, 3,
            original, precision=12)
        ffmpeg_oracle("12-bit arith seq", data,
                      builder.reference_rgb(), 61, 43)
        arith_seq("12-bit arith gray extreme quant1",
                  gray_comp(32, 24, precision=12, extreme=True),
                  32, 24, quant1, 1, precision=12, interval=2)
        comps, original = color_comps(48, 32, (1, 1, 1, 1),
                                      precision=12)
        scans = [([0, 1, 2], 0, 0, 0, 2),
                 ([0], 1, 63, 0, 2), ([1], 1, 63, 0, 2),
                 ([2], 1, 63, 0, 2),
                 ([0, 1, 2], 0, 0, 2, 1),
                 ([0], 1, 63, 2, 1), ([1], 1, 63, 2, 1),
                 ([2], 1, 63, 2, 1),
                 ([0, 1, 2], 0, 0, 1, 0),
                 ([0], 1, 63, 1, 0), ([1], 1, 63, 1, 0),
                 ([2], 1, 63, 1, 0)]
        arith_prog("12-bit arith prog successive", comps,
                   48, 32, quant90, 3, scans, original,
                   precision=12)
        comps, adobe = cmyk_comps(32, 24, precision=12,
                                  ycck=True)
        arith_seq("12-bit arith YCCK", comps, 32, 24, quant90,
                  4, precision=12, adobe=adobe)

        corrupt_checks(tool, quant90, huff)
        flip_checks(tool, quant90)

    print("\nerror summary vs reference (max / mean):")
    worst_max = max(s[1] for s in stats)
    worst_mean = max(s[2] for s in stats)
    for name, max_e, mean_e in stats:
        print(f"  {name}: max={max_e} mean={mean_e:.3f}")
    print(f"  {len(stats)} images, worst max={worst_max}, "
          f"worst mean={worst_mean:.3f}")
    if failures:
        print(f"\nJPEG ARITH12 CHECK FAILED: {failures}")
        return 1
    print("\nJPEG ARITH12 CHECK PASSED")
    return 0


def find_marker(data, marker, start=0):
    pos = start
    while pos + 1 < len(data):
        if data[pos] == 0xFF and data[pos + 1] == marker:
            return pos
        pos += 1
    return -1


def corrupt_checks(tool, quant90, huff):
    comps, _ = color_comps(64, 48, (2, 2, 1, 1))
    builder = Builder(64, 48, comps, quant90, arith=True,
                      restart_interval=2,
                      dac={0: (1, 4), 1: (0, 1)},
                      dac_ac={0: 5, 1: 9})
    good = builder.encode([([0, 1, 2], 0, 63, 0, 0)])
    sof = find_marker(good, 0xC9)
    sos = find_marker(good, 0xDA)
    dac_at = find_marker(good, 0xCC)
    assert sof > 0 and sos > 0 and dac_at > 0

    cases = []
    # Truncated mid-scan, no EOI anywhere after.
    cases.append(("arith truncated mid-scan",
                  good[:sos + 40], None))
    cases.append(("arith truncated before EOI",
                  good[:-2], None))
    cases.append(("arith empty entropy",
                  good[:sos + 14] + b"\xff\xd9", None))
    # Bad restart marker number.
    rst = find_marker(good, 0xD0, sos)
    assert rst > 0
    mutated = bytearray(good)
    mutated[rst + 1] = 0xD3
    cases.append(("arith bad restart marker",
                  bytes(mutated), "restart"))
    # Restart marker removed entirely.
    cases.append(("arith restart marker removed",
                  good[:rst] + good[rst + 2:], "restart"))
    # DAC corruptions: payload starts at dac_at+4, pairs of
    # (class/id, value); first pair is DC table 0.
    mutated = bytearray(good)
    mutated[dac_at + 4] = 0x20  # class 2
    cases.append(("DAC bad class", bytes(mutated), "DAC"))
    mutated = bytearray(good)
    mutated[dac_at + 5] = 0x05  # L=5, U=0
    cases.append(("DAC L>U", bytes(mutated), "DAC"))
    # AC pair is the third pair: value byte at +4+2*2+1.
    mutated = bytearray(good)
    mutated[dac_at + 9] = 0  # Kx=0
    cases.append(("DAC Kx=0", bytes(mutated), "DAC"))
    mutated = bytearray(good)
    mutated[dac_at + 9] = 64  # Kx=64
    cases.append(("DAC Kx=64", bytes(mutated), "DAC"))
    # Odd-length DAC payload.
    odd = good[:dac_at] + segment(0xCC, b"\x00\x10\x01") \
        + good[dac_at + 2 + 10:]
    cases.append(("DAC odd payload", odd, "DAC"))
    # Unsupported frame types / precisions.
    for marker, label, needle in [
            (0xC3, "SOF3 lossless huffman", "lossless"),
            (0xCB, "SOF11 lossless arith", "lossless"),
            # Differential frames are supported inside a
            # hierarchical stream (closure batches 10/11);
            # a bare differential frame is refused by name.
            (0xC5, "SOF5 differential", "without DHP"),
            (0xCD, "SOF13 differential arith", "without DHP")]:
        mutated = bytearray(good)
        mutated[sof + 1] = marker
        cases.append((label, bytes(mutated), needle))
    for precision in (9, 13, 16):
        mutated = bytearray(good)
        mutated[sof + 4] = precision
        cases.append((f"precision {precision}",
                      bytes(mutated), "precision"))
    # Baseline SOF0 must stay 8-bit.
    comps12, _ = color_comps(32, 24, (1, 1, 1, 1),
                             precision=12)
    builder12 = Builder(32, 24, comps12, quant90,
                        precision=12, huff=huff)
    data12 = builder12.encode([([0, 1, 2], 0, 63, 0, 0)])
    sof1 = find_marker(data12, 0xC1)
    mutated = bytearray(data12)
    mutated[sof1 + 1] = 0xC0
    cases.append(("SOF0 with 12-bit precision",
                  bytes(mutated), "baseline"))
    # 12-bit truncated / bad restart.
    cases.append(("12-bit truncated", data12[:len(data12) // 2],
                  None))
    # Progressive arith structure errors reuse the generic
    # validation: duplicate DC scan, refinement before first.
    comps, _ = color_comps(32, 24, (1, 1, 1, 1))
    prog = Builder(32, 24, comps, quant90, arith=True,
                   progressive=True)
    prog_data = prog.encode(
        [([0, 1, 2], 0, 0, 0, 0), ([0], 1, 63, 0, 0),
         ([1], 1, 63, 0, 0), ([2], 1, 63, 0, 0)])
    first_sos = find_marker(prog_data, 0xDA)
    second_sos = find_marker(prog_data, 0xDA, first_sos + 2)
    dup = prog_data[:second_sos] \
        + prog_data[first_sos:second_sos] \
        + prog_data[second_sos:]
    cases.append(("arith prog duplicate DC scan", dup,
                  "duplicate"))
    mutated = bytearray(prog_data)
    # Ah/Al byte of first SOS: header 2 + length 2 + Ns 1 +
    # 3*2 comp bytes + Ss + Se = offset 13 from marker start.
    mutated[first_sos + 13] = 0x10
    cases.append(("arith prog DC refine before first",
                  bytes(mutated), "refinement before first"))
    # All-ones / all-zero entropy garbage: clean error or a
    # rendered image, never a crash (checked by exit code).
    for label, fill in [("arith entropy all FF00", b"\xff\x00"),
                        ("arith entropy all zero", b"\x00"),
                        ("arith entropy all 7F", b"\x7f")]:
        garbage = good[:sos + 14] + fill * 200 + b"\xff\xd9"
        code, out, meta, raw = tool.decode(garbage)
        check(f"corrupt {label}: no crash",
              code in (0, 1), f"code={code} out={out[:200]}")
    for name, data, needle in cases:
        expect_error(tool, name, data, needle)


def flip_checks(tool, quant90):
    comps, _ = color_comps(48, 32, (2, 2, 1, 1))
    builder = Builder(48, 32, comps, quant90, arith=True,
                      progressive=True, restart_interval=3)
    good = builder.encode(
        [([0, 1, 2], 0, 0, 0, 1), ([0], 1, 63, 0, 1),
         ([1], 1, 63, 0, 1), ([2], 1, 63, 0, 1),
         ([0, 1, 2], 0, 0, 1, 0), ([0], 1, 63, 1, 0),
         ([1], 1, 63, 1, 0), ([2], 1, 63, 1, 0)])
    sos = find_marker(good, 0xDA)
    rng = random.Random(20261225)
    crashes = 0
    for trial in range(60):
        mutated = bytearray(good)
        at = rng.randrange(sos + 4, len(good) - 2)
        mutated[at] ^= 1 << rng.randrange(8)
        code, out, meta, raw = tool.decode(bytes(mutated))
        if code not in (0, 1):
            crashes += 1
            print(f"flip trial {trial} at {at}: code={code} "
                  f"{out[:200]}")
    check("60 arith progressive byte-flips: no crash",
          crashes == 0)
    comps, _ = color_comps(48, 32, (2, 2, 1, 1), precision=12)
    builder = Builder(48, 32, comps, quant90, precision=12,
                      arith=True, restart_interval=2)
    good = builder.encode([([0, 1, 2], 0, 63, 0, 0)])
    sos = find_marker(good, 0xDA)
    crashes = 0
    for trial in range(40):
        mutated = bytearray(good)
        at = rng.randrange(sos + 4, len(good) - 2)
        mutated[at] ^= 1 << rng.randrange(8)
        code, out, meta, raw = tool.decode(bytes(mutated))
        if code not in (0, 1):
            crashes += 1
            print(f"12-bit flip trial {trial} at {at}: "
                  f"code={code} {out[:200]}")
    check("40 12-bit arith byte-flips: no crash", crashes == 0)


if __name__ == "__main__":
    raise SystemExit(main())
