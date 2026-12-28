#!/usr/bin/env python3
"""Generate the embedded outline-font data in std/gfx.yev.

Closure34-d: YEV's text engine renders real font outlines
(shaping + bidi in YEV, scanline fill, 4x supersampled AA)
instead of the old 5x7 bitmap / stroke glyphs. The outlines are
a subset of two SIL Open Font License 1.1 fonts:

  * Noto Naskh Arabic Regular (Copyright 2019-2020 Google LLC)
    for Arabic letters, presentation forms, marks and digits.
  * Liberation Sans Regular (Digitized data copyright (c) 2010
    Google Corporation; Copyright (c) 2012 Red Hat, Inc.)
    for Latin / Latin-1 / common punctuation.

Both are licensed under the SIL Open Font License, Version 1.1
(http://scripts.sil.org/OFL). This script reads the system font
files (paths overridable via YEV_FONT_ARABIC / YEV_FONT_LATIN),
flattens quadratic outlines to polygons in a 1000-unit em, and
rewrites the marked section of std/gfx.yev. It is a build-time
tool only; the generated data is committed so YEV itself has no
font-file dependency.
"""
import os
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
GFX = ROOT / "std" / "gfx.yev"
BEGIN = "// BEGIN GENERATED FONT DATA (scripts/gen_font_data.py)"
END = "// END GENERATED FONT DATA"

ARABIC_FONT = os.environ.get(
    "YEV_FONT_ARABIC",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf")
LATIN_FONT = os.environ.get(
    "YEV_FONT_LATIN",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf")

# Extended Arabic presentation-form bases used by
# gfx_arabic_ext_table in std/gfx.yev (isolated form codepoints).
EXT_BASES = [
    64336, 64477, 64358, 64350, 64338, 64342, 64354, 64346, 64374,
    64370, 64378, 64382, 64392, 64388, 64386, 64390, 64396, 64394,
    64362, 64366, 64398, 64467, 64402, 64410, 64406, 64414, 64416,
    64426, 64420, 64422, 64480, 64473, 64471, 64475, 64482, 64478,
    64508, 64484, 64430, 64432,
]


def arabic_codepoints():
    cps = set()
    cps.update(range(0x0621, 0x064B))          # base letters
    cps.update(range(0x064B, 0x0660))          # vowel marks
    cps.update(range(0x0660, 0x066D))          # digits/punct
    cps.update(range(0x06F0, 0x06FA))          # extended digits
    cps.update(range(0x0671, 0x06D4))          # extended letters
    cps.update([0x060C, 0x061B, 0x061F, 0x0640, 0x0670])
    cps.update(range(0x0610, 0x061B))          # marks
    cps.update(range(0x06D6, 0x06EE))          # Quranic marks
    cps.update(range(0xFE80, 0xFF00))          # presentation forms B
    # Closure50-c coverage: Arabic signs (0600-060F), the
    # 06D4-06FF marks/letters, presentation-form ligatures
    # (FDF0-FDFF: Allah, basmala, salla...) and FE70-FE7F
    # marks all measured as missing glyphs ('?') before.
    cps.update(range(0x0600, 0x0610))
    cps.update(range(0x06D4, 0x0700))
    cps.update(range(0xFDF0, 0xFE00))
    cps.update(range(0xFE70, 0xFE80))
    for base in EXT_BASES:                     # presentation forms A
        cps.update(range(base, base + 4))
    return sorted(cps)


def latin_codepoints():
    cps = set(range(0x20, 0x7F))
    cps.update(range(0xA0, 0x100))
    cps.update([0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D,
                0x2022, 0x2026, 0x20AC, 0x2212, 0x2190, 0x2191,
                0x2192, 0x2193, 0x2713, 0x2605, 0x00D7, 0x00F7])
    # Closure50-c coverage (only codepoints the font actually
    # has are emitted): Latin Extended-A (compose targets
    # like ğ/ş/ı and European text), Hebrew, Greek, Cyrillic,
    # general punctuation, currency, letterlike, arrows,
    # math, geometric shapes and dingbats. 53 of 56 probed
    # codepoints measured missing before this.
    cps.update(range(0x0100, 0x0180))
    cps.update(range(0x0590, 0x0600))
    cps.update(range(0x0370, 0x0400))
    cps.update(range(0x0400, 0x0500))
    cps.update(range(0x2000, 0x2070))
    cps.update(range(0x20A0, 0x20C0))
    cps.update(range(0x2100, 0x2150))
    cps.update(range(0x2190, 0x2300))
    cps.update(range(0x25A0, 0x2800))
    return sorted(cps)


def flatten_glyph(font, glyph_name):
    """Return (advance_em1000, [contour, ...]) with quadratic
    curves flattened to polygons, coords in a 1000-unit em."""
    upem = font["head"].unitsPerEm
    scale = 1000.0 / upem
    advance = round(font["hmtx"][glyph_name][0] * scale)
    glyf = font["glyf"]
    glyph = glyf[glyph_name]
    if glyph.numberOfContours == 0:
        return advance, []
    coords, end_pts, flags = glyph.getCoordinates(glyf)
    contours = []
    start = 0
    for end in end_pts:
        pts = [(coords[i][0], coords[i][1], bool(flags[i] & 1))
               for i in range(start, end + 1)]
        start = end + 1
        # Expand implied on-curve points between off-curve points.
        expanded = []
        n = len(pts)
        for i in range(n):
            x, y, on = pts[i]
            expanded.append((x, y, on))
            nx, ny, non = pts[(i + 1) % n]
            if not on and not non:
                expanded.append(((x + nx) / 2, (y + ny) / 2, True))
        # Rotate so the contour starts on-curve.
        if not expanded[0][2]:
            if expanded[-1][2]:
                expanded = [expanded[-1]] + expanded[:-1]
            else:
                mx = (expanded[0][0] + expanded[-1][0]) / 2
                my = (expanded[0][1] + expanded[-1][1]) / 2
                expanded = [(mx, my, True)] + expanded
        poly = [(expanded[0][0], expanded[0][1])]
        i = 1
        while i < len(expanded):
            x, y, on = expanded[i]
            if on:
                poly.append((x, y))
                i += 1
            else:
                # Quadratic Bezier from last point via (x, y) to
                # the next on-curve point (wrapping to start).
                x0, y0 = poly[-1]
                if i + 1 < len(expanded):
                    x2, y2 = expanded[i + 1][0], expanded[i + 1][1]
                    i += 2
                else:
                    x2, y2 = poly[0]
                    i += 1
                steps = 5
                for s in range(1, steps + 1):
                    t = s / steps
                    mt = 1 - t
                    qx = mt * mt * x0 + 2 * mt * t * x + t * t * x2
                    qy = mt * mt * y0 + 2 * mt * t * y + t * t * y2
                    poly.append((qx, qy))
        # Scale, quantize, drop near-duplicate points.
        qpoly = []
        for x, y in poly:
            q = (round(x * scale), round(y * scale))
            if not qpoly or abs(q[0] - qpoly[-1][0]) + \
                    abs(q[1] - qpoly[-1][1]) >= 6:
                qpoly.append(q)
        if len(qpoly) > 1 and qpoly[0] == qpoly[-1]:
            qpoly.pop()
        if len(qpoly) >= 3:
            contours.append(simplify_closed(qpoly, 6.0))
    return advance, contours


def _dp(pts, eps):
    import math
    if len(pts) <= 2:
        return pts
    a, b = pts[0], pts[-1]
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        if a == b:
            d = math.hypot(p[0] - a[0], p[1] - a[1])
        else:
            d = abs((b[1] - a[1]) * p[0] - (b[0] - a[0]) * p[1]
                    + b[0] * a[1] - b[1] * a[0]) / math.hypot(
                        b[1] - a[1], b[0] - a[0])
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return _dp(pts[:idx + 1], eps)[:-1] + _dp(pts[idx:], eps)
    return [a, b]


def simplify_closed(poly, eps):
    if len(poly) <= 4:
        return poly
    out = _dp(poly + [poly[0]], eps)[:-1]
    return out if len(out) >= 3 else poly


# Packed encoding: unsigned varints in base 44 over printable
# ASCII bytes 35..126 (excluding backslash); a byte whose symbol
# index is >= 44 is a continuation digit (index - 44). Signed
# values are zigzag-coded. Stream per glyph: contour count,
# then per contour point count and delta-coded points.
SYMBOLS = [b for b in range(35, 127) if b != 92]


def encode_uint(v):
    out = []
    while True:
        digit = v % 44
        v //= 44
        if v == 0:
            out.append(chr(SYMBOLS[digit]))
            return "".join(out)
        out.append(chr(SYMBOLS[44 + digit]))


def encode_int(v):
    return encode_uint(2 * v if v >= 0 else -2 * v - 1)


def encode_glyph(contours):
    parts = [encode_uint(len(contours))]
    for contour in contours:
        parts.append(encode_uint(len(contour)))
        px = py = 0
        for x, y in contour:
            parts.append(encode_int(x - px))
            parts.append(encode_int(y - py))
            px, py = x, y
    return "".join(parts)


def collect(font_path, codepoints):
    font = TTFont(font_path)
    cmap = font.getBestCmap()
    out = {}
    for cp in codepoints:
        name = cmap.get(cp)
        if name is None:
            continue
        out[cp] = flatten_glyph(font, name)
    return out


def fmt_int(v):
    return str(v) if v >= 0 else f"0 - {-v}"


def wrap_list(values, indent="            "):
    lines = []
    cur = indent
    for v in values:
        tok = fmt_int(v) + ", "
        if len(cur) + len(tok) > 76:
            lines.append(cur.rstrip())
            cur = indent
        cur += tok
    if cur.strip():
        lines.append(cur.rstrip().rstrip(","))
    return "\n".join(lines)


def main():
    glyphs = {}
    glyphs.update(collect(LATIN_FONT, latin_codepoints()))
    # Arabic wins on overlap (digits/punctuation shapes).
    glyphs.update(collect(ARABIC_FONT, arabic_codepoints()))
    cps = sorted(glyphs)
    total_points = sum(len(c) for _, cs in glyphs.values()
                       for c in cs)
    out = []
    out.append(BEGIN)
    out.append("// Embedded outline subset: Noto Naskh Arabic +")
    out.append("// Liberation Sans, SIL Open Font License 1.1")
    out.append("// (see scripts/gen_font_data.py for notices).")
    out.append(f"// {len(cps)} glyphs, {total_points} outline points,")
    out.append("// 1000-unit em, y up. Do not edit by hand.")
    packed_parts = []
    metas = {}
    offset = 0
    for cp in cps:
        enc = encode_glyph(glyphs[cp][1])
        metas[cp] = (glyphs[cp][0], offset, len(enc))
        packed_parts.append(enc)
        offset += len(enc)
    packed = "".join(packed_parts)
    out.append("// Packed outline stream (base-44 varints, delta")
    out.append("// points; decoder is gfx_font_outline below).")
    chunks = [packed[i:i + 96] for i in range(0, len(packed), 96)]
    # One function, literal chunks only: the compiler folds a
    # literal `+` chain into static data (closure37).
    # Splitting this into per-chunk functions and concatenating
    # their results at runtime copied the whole table on every
    # glyph drawn and made the first frame take seconds.
    out.append("// One function, literal chunks only: the compiler folds a")
    out.append("// literal `+` chain into static data (closure37). Splitting")
    out.append("// this into per-chunk functions and concatenating their")
    out.append("// results at runtime copied the whole table on every")
    out.append("// glyph drawn and made the first frame take seconds.")
    out.append("fn gfx_font_data() -> String {")
    # Parenthesised groups of 100: the parser caps one operator
    # chain at 512, and the fold recurses through parentheses.
    groups = [chunks[i:i + 100]
              for i in range(0, len(chunks), 100)]
    for gi, group in enumerate(groups):
        for i, chunk in enumerate(group):
            esc = chunk.replace("\\", "\\\\").replace('"', '\\"')
            if gi == 0 and i == 0:
                prefix = "    return ("
            elif i == 0:
                prefix = "        + ("
            else:
                prefix = "        + "
            suffix = ")" if i == len(group) - 1 else ""
            if gi == len(groups) - 1 and i == len(group) - 1:
                suffix = ");"
            out.append(f'{prefix}"{esc}"{suffix}')
    out.append("}")
    out.append("// [advance_em1000, data_offset, data_length] or []")
    out.append("fn gfx_font_meta(cp: Int) -> List<Int> {")
    out.append("    // Binary dispatch over the same table (closure46-perf):")
    out.append("    // the linear if-chain scanned ~600 branches for Arabic")
    out.append("    // presentation-form glyphs on every measure/draw.")

    def emit_meta(items, depth):
        ind = "    " * depth
        if len(items) <= 8:
            for cp in items:
                adv, off, ln = metas[cp]
                out.append(
                    f"{ind}if cp == {cp} "
                    f"{{ return [{adv}, {off}, {ln}]; }}")
            return
        mid = len(items) // 2
        out.append(f"{ind}if cp < {items[mid]} {{")
        emit_meta(items[:mid], depth + 1)
        out.append(f"{ind}}} else {{")
        emit_meta(items[mid:], depth + 1)
        out.append(f"{ind}}}")

    emit_meta(cps, 1)
    out.append("    return [];")
    out.append("}")
    out.append(END)
    section = "\n".join(out) + "\n"

    text = GFX.read_text()
    if BEGIN in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END)
                      + r"\n", section, text, flags=re.S)
    else:
        marker = "// =====================================================================\n// Modern text engine"
        assert marker in text, "engine marker not found"
        text = text.replace(marker, section + marker)
    GFX.write_text(text)
    print(f"glyphs={len(cps)} points={total_points} "
          f"section_bytes={len(section)}")


if __name__ == "__main__":
    sys.exit(main())
