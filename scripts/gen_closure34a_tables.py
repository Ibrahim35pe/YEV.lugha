#!/usr/bin/env python3
"""Generate the UTS #46 / IDNA2008 data tables spliced into
the x86-64 runtimes (closure batch 34 track A).

Source of truth for the table *contents* is the Python
`idna` package (IdnaMappingTable + IDNA2008 derived
properties, the same oracle the check script verifies
against) plus unicodedata for NFC decomposition /
composition / combining class / bidi class. The tables
are emitted as .byte runs between markers:

    # ==== closure34a tables begin (generated) ====
    ...
    # ==== closure34a tables end (generated) ====

in runtime/yev_rt.s and runtime/yev_rt_syscall.s, and as
escaped parts.push chunks between the matching marker
comments in selfhost/compiler.yev. The hand-written logic
block lives in runtime/closure34a.inc and is spliced the
same way by scripts/splice_closure34a.py.

Table formats (all little-endian, entries sorted):
  map:    12B entry: start u24, end u24, status u8
          ('V','M','D','I','3','X'), kindlen u8
          (kind = bits0-1: 0 none, 1 pool, 2 delta;
           repl_len = bits2-6), value i32
          (pool offset in codepoints, or delta).
          Pool: u24 codepoints.
  ranges: 6B entry: start u24, end u24.
  class:  8B entry: start u24, end u24, class u8, pad u8.
  decomp: 8B entry: cp u24, pool_off u24, len u8, pad u8.
          Pool: u24 codepoints (full canonical
          decomposition, recursively expanded).
  comp:   9B entry: starter u24, second u24, composite
          u24 (primary composites only; Hangul is
          algorithmic in the runtime).
"""
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BEGIN = "# ==== closure34a tables begin (generated) ===="
END = "# ==== closure34a tables end (generated) ===="


def u24(n):
    return [n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF]


def emit_bytes(label, data, out):
    out.append(f"{label}:")
    for i in range(0, len(data), 24):
        chunk = ",".join(str(b) for b in data[i:i + 24])
        out.append(f"    .byte {chunk}")


def map_table():
    from idna import uts46data
    rows = list(uts46data.uts46data)
    entries = []
    for i, r in enumerate(rows):
        start = r[0]
        end = rows[i + 1][0] - 1 if i + 1 < len(rows) else 0x10FFFF
        entries.append([start, end, r[1], r[2] if len(r) > 2 else None])
    # Merge adjacent rows: same status and either both no
    # replacement, identical replacement string, or single
    # codepoint rows whose replacement delta is constant.
    merged = []
    for e in entries:
        if merged:
            m = merged[-1]
            if m[1] + 1 == e[0] and m[2] == e[2]:
                if len(m) == 5:
                    # Delta run: only extend while the
                    # replacement stays cp + delta.
                    if (e[3] and len(e[3]) == 1 and e[0] == e[1]
                            and ord(e[3]) == e[0] + ord(m[3]) - m[0]):
                        m[1] = e[1]
                        continue
                elif m[3] is None and e[3] is None:
                    m[1] = e[1]
                    continue
                elif (m[3] is not None and m[3] == e[3]
                        and not (len(m[3]) == 1 and m[0] == m[1]
                                 and e[0] == e[1])):
                    # Identical replacement string over the
                    # span (const form). Single-cp rows with
                    # the same replacement are NOT merged
                    # here: they may start a delta run, and
                    # const-merging them would break it.
                    m[1] = e[1]
                    continue
                elif (m[3] and e[3] and len(m[3]) == 1
                        and len(e[3]) == 1 and m[0] == m[1]
                        and e[0] == e[1]
                        and ord(m[3]) - m[0] == ord(e[3]) - e[0]):
                    m[1] = e[1]
                    m.append("delta")
                    continue
                elif (m[3] is not None and m[3] == e[3]):
                    m[1] = e[1]
                    continue
        merged.append(e[:])
    pool = []
    pool_index = {}
    data = []
    for e in merged:
        start, end, status, repl = e[0], e[1], e[2], e[3]
        is_delta = len(e) == 5
        if repl is None:
            kind, rlen, value = 0, 0, 0
        elif is_delta or (len(repl) == 1 and start == end
                          and status in "MD3"):
            # Single-cp row: delta form is always usable.
            kind, rlen = 2, 1
            value = ord(repl) - start
        else:
            key = tuple(ord(c) for c in repl)
            if key not in pool_index:
                pool_index[key] = len(pool)
                pool.extend(key)
            kind, rlen, value = 1, len(repl), pool_index[key]
        data += u24(start) + u24(end)
        data += [ord(status), kind | (rlen << 2)]
        data += list(value.to_bytes(4, "little", signed=True))
    pool_data = []
    for cp in pool:
        pool_data += u24(cp)
    return data, len(merged), pool_data, len(pool)


def decode_ranges(encoded):
    # idna intranges: (start << 32) | end_exclusive
    return [(r >> 32, (r & 0xFFFFFFFF) - 1) for r in encoded]


def ranges_table(ranges):
    data = []
    for start, end in ranges:
        data += u24(start) + u24(end)
    return data, len(ranges)


def class_table(pairs):
    """pairs: iterable of (cp, class_byte) sorted by cp."""
    merged = []
    for cp, cls in pairs:
        if merged and merged[-1][1] + 1 == cp and merged[-1][2] == cls:
            merged[-1][1] = cp
        else:
            merged.append([cp, cp, cls])
    data = []
    for start, end, cls in merged:
        data += u24(start) + u24(end) + [cls, 0]
    return data, len(merged)


def decomp_table():
    def expand(cp):
        d = unicodedata.decomposition(chr(cp))
        if not d or d.startswith("<"):
            return [cp]
        out = []
        for part in d.split():
            out.extend(expand(int(part, 16)))
        return out

    pool = []
    data = []
    count = 0
    for cp in range(0x110000):
        if 0xAC00 <= cp <= 0xD7A3:
            continue  # Hangul: algorithmic
        d = unicodedata.decomposition(chr(cp))
        if not d or d.startswith("<"):
            continue
        seq = expand(cp)
        off = len(pool)
        pool.extend(seq)
        data += u24(cp) + u24(off) + [len(seq), 0]
        count += 1
    pool_data = []
    for cp in pool:
        pool_data += u24(cp)
    return data, count, pool_data


def comp_table():
    data = []
    count = 0
    for cp in range(0x110000):
        if 0xAC00 <= cp <= 0xD7A3:
            continue
        d = unicodedata.decomposition(chr(cp))
        if not d or d.startswith("<"):
            continue
        parts = [int(p, 16) for p in d.split()]
        if len(parts) != 2:
            continue
        # Primary composite iff NFC of the pair is cp
        # (excludes Full_Composition_Exclusion).
        if unicodedata.normalize(
                "NFC", chr(parts[0]) + chr(parts[1])) != chr(cp):
            continue
        data += u24(parts[0]) + u24(parts[1]) + u24(cp)
        count += 1
    # Sort by (starter, second) for binary search: entries
    # were emitted in cp order, so re-sort the 9B records.
    recs = [data[i:i + 9] for i in range(0, len(data), 9)]
    def key(rec):
        s = rec[0] | rec[1] << 8 | rec[2] << 16
        t = rec[3] | rec[4] << 8 | rec[5] << 16
        return (s, t)
    recs.sort(key=key)
    return [b for rec in recs for b in rec], count


def crypto_constants(out):
    """SHA-2 round constants / initial values (derived
    from prime roots, FIPS 180-4), NIST curve parameters
    and the IANA root trust anchor DS records."""
    from decimal import Decimal, getcontext
    getcontext().prec = 60

    def primes(n):
        ps, x = [], 2
        while len(ps) < n:
            if all(x % q for q in ps if q * q <= x):
                ps.append(x)
            x += 1
        return ps

    def frac(x, bits):
        return int((x - int(x)) * (1 << bits))

    ps = primes(80)
    tables = [
        ("yev_w34_sha256_k",
         [frac(Decimal(q) ** (Decimal(1) / Decimal(3)), 32)
          for q in ps[:64]], 4),
        ("yev_w34_sha256_h0",
         [frac(Decimal(q).sqrt(), 32) for q in ps[:8]], 4),
        ("yev_w34_sha512_k",
         [frac(Decimal(q) ** (Decimal(1) / Decimal(3)), 64)
          for q in ps[:80]], 8),
        ("yev_w34_sha512_h0",
         [frac(Decimal(q).sqrt(), 64) for q in ps[:8]], 8),
        ("yev_w34_sha384_h0",
         [frac(Decimal(q).sqrt(), 64) for q in ps[8:16]], 8),
    ]
    for label, words, size in tables:
        data = []
        for w in words:
            data += list(w.to_bytes(size, "big"))
        emit_bytes(label, data, out)
    # NIST P-256 / P-384: p, a, b, gx, gy, n (big-endian,
    # fixed width). a = p - 3 for both.
    curves = {
        "p256": (
            "ffffffff00000001000000000000000000000000ffffffff"
            "ffffffffffffffff",
            "ffffffff00000001000000000000000000000000ffffffff"
            "fffffffffffffffc",
            "5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f6"
            "3bce3c3e27d2604b",
            "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0"
            "f4a13945d898c296",
            "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ece"
            "cbb6406837bf51f5",
            "ffffffff00000000ffffffffffffffffbce6faada7179e84"
            "f3b9cac2fc632551"),
        "p384": (
            "ffffffffffffffffffffffffffffffffffffffffffffffff"
            "fffffffffffffffeffffffff0000000000000000ffffffff",
            "ffffffffffffffffffffffffffffffffffffffffffffffff"
            "fffffffffffffffeffffffff0000000000000000fffffffc",
            "b3312fa7e23ee7e4988e056be3f82d19181d9c6efe814112"
            "0314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef",
            "aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b985"
            "9f741e082542a385502f25dbf55296c3a545e3872760ab7",
            "3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147c"
            "e9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f",
            "ffffffffffffffffffffffffffffffffffffffffffffffff"
            "c7634d81f4372ddf581a0db248b0a77aecec196accc52973"),
    }
    for name, fields in curves.items():
        for field, hexstr in zip(
                ("p", "a", "b", "gx", "gy", "n"), fields):
            emit_bytes(f"yev_w34_{name}_{field}",
                       list(bytes.fromhex(hexstr)), out)
    # Ed25519: p = 2^255-19, d, sqrt(-1), base point,
    # group order L (little-endian field encoding is
    # handled in the runtime; store big-endian here).
    ed_p = (1 << 255) - 19
    ed_d = (-121665 * pow(121666, -1, ed_p)) % ed_p
    ed_by = (4 * pow(5, -1, ed_p)) % ed_p
    ed_bx2 = ((ed_by * ed_by - 1)
              * pow(ed_d * ed_by * ed_by + 1, -1, ed_p)) % ed_p
    ed_bx = pow(ed_bx2, (ed_p + 3) // 8, ed_p)
    if (ed_bx * ed_bx - ed_bx2) % ed_p:
        ed_bx = ed_bx * pow(2, (ed_p - 1) // 4, ed_p) % ed_p
    if ed_bx & 1:
        ed_bx = ed_p - ed_bx
    ed = {
        "p": ed_p,
        "d": ed_d,
        "i": pow(2, (ed_p - 1) // 4, ed_p),
        "bx": ed_bx,
        "by": ed_by,
        "l": (1 << 252) + 27742317777372353535851937790883648493,
        "sqrtexp": (ed_p + 3) // 8,
        "invexp": ed_p - 2,
    }
    for field, value in ed.items():
        emit_bytes(f"yev_w34_ed_{field}",
                   list(value.to_bytes(32, "big")), out)
    # IANA root trust anchor: KSK-2017 (20326) and
    # KSK-2024 (38696), DS digest type 2 (SHA-256).
    anchor = b""
    for tag, digest in (
            (20326, "e06d44b80b8f1d39a95c0b0d7c65d08458e88040"
                    "9bbc683457104237c7f8ec8d"),
            (38696, "683d2d0acb8c9b712a1948b27f741219298d0a45"
                    "0d612c483af444a4c0fb2b16")):
        rdata = (tag.to_bytes(2, "big") + bytes([8, 2])
                 + bytes.fromhex(digest))
        anchor += bytes([len(rdata)]) + rdata
    emit_bytes("yev_w34_root_anchor_ds", list(anchor), out)
    out.append(f".Lw34_root_anchor_ds_len: .byte {len(anchor)},"
               "0,0,0,0,0,0,0")


def generate():
    from idna import idnadata
    out = [BEGIN,
           "# Generated by scripts/gen_closure34a_tables.py",
           "# from the Python idna package tables +",
           f"# unicodedata {unicodedata.unidata_version}.",
           "    .section .rodata"]
    data, n, pool, pool_n = map_table()
    out.append(f"# uts46 map entries={n} pool_cps={pool_n}")
    emit_bytes("yev_w34_map_table", data, out)
    emit_bytes("yev_w34_map_pool", pool, out)
    out.append(f".Lw34_map_n: .byte {n & 0xFF},{(n >> 8) & 0xFF},"
               f"{(n >> 16) & 0xFF},0,0,0,0,0")
    for name, key in (("pvalid", "PVALID"),
                      ("contextj", "CONTEXTJ"),
                      ("contexto", "CONTEXTO")):
        data, n = ranges_table(decode_ranges(idnadata.codepoint_classes[key]))
        out.append(f"# {name} ranges={n}")
        emit_bytes(f"yev_w34_{name}_table", data, out)
        out.append(f".Lw34_{name}_n: .byte {n & 0xFF},"
                   f"{(n >> 8) & 0xFF},{(n >> 16) & 0xFF},0,0,0,0,0")
    for script in ("Greek", "Hebrew", "Hiragana", "Katakana",
                   "Han"):
        data, n = ranges_table(decode_ranges(idnadata.scripts[script]))
        emit_bytes(f"yev_w34_script_{script.lower()}_table",
                   data, out)
        out.append(f".Lw34_script_{script.lower()}_n: .byte "
                   f"{n & 0xFF},{(n >> 8) & 0xFF},"
                   f"{(n >> 16) & 0xFF},0,0,0,0,0")
    # Bidi classes: byte codes; absent = unassigned
    # (oracle check_bidi rejects those).
    bidi_codes = {"L": 1, "R": 2, "AL": 3, "AN": 4, "EN": 5,
                  "ES": 6, "CS": 7, "ET": 8, "ON": 9, "BN": 10,
                  "NSM": 11}
    pairs = []
    for cp in range(0x110000):
        cls = unicodedata.bidirectional(chr(cp))
        code = bidi_codes.get(cls, 12 if cls else 0)
        if code != 0:
            pairs.append((cp, code))
    data, n = class_table(pairs)
    out.append(f"# bidi ranges={n}")
    emit_bytes("yev_w34_bidi_table", data, out)
    out.append(f".Lw34_bidi_n: .byte {n & 0xFF},{(n >> 8) & 0xFF},"
               f"{(n >> 16) & 0xFF},0,0,0,0,0")
    # Joining types: the ASCII letter itself.
    pairs = sorted((cp, jt) for cp, jt in
                   idnadata.joining_types.items())
    data, n = class_table(pairs)
    out.append(f"# joining ranges={n}")
    emit_bytes("yev_w34_joining_table", data, out)
    out.append(f".Lw34_joining_n: .byte {n & 0xFF},"
               f"{(n >> 8) & 0xFF},{(n >> 16) & 0xFF},0,0,0,0,0")
    # Combining class (nonzero only).
    pairs = [(cp, unicodedata.combining(chr(cp)))
             for cp in range(0x110000)
             if unicodedata.combining(chr(cp))]
    data, n = class_table(pairs)
    out.append(f"# ccc ranges={n}")
    emit_bytes("yev_w34_ccc_table", data, out)
    out.append(f".Lw34_ccc_n: .byte {n & 0xFF},{(n >> 8) & 0xFF},"
               f"{(n >> 16) & 0xFF},0,0,0,0,0")
    # General category M* (initial combiner check).
    ranges = []
    for cp in range(0x110000):
        if unicodedata.category(chr(cp))[0] == "M":
            if ranges and ranges[-1][1] + 1 == cp:
                ranges[-1][1] = cp
            else:
                ranges.append([cp, cp])
    data, n = ranges_table(ranges)
    out.append(f"# mark ranges={n}")
    emit_bytes("yev_w34_mark_table", data, out)
    out.append(f".Lw34_mark_n: .byte {n & 0xFF},{(n >> 8) & 0xFF},"
               f"{(n >> 16) & 0xFF},0,0,0,0,0")
    data, n, pool = decomp_table()
    out.append(f"# decomp entries={n}")
    emit_bytes("yev_w34_decomp_table", data, out)
    emit_bytes("yev_w34_decomp_pool", pool, out)
    out.append(f".Lw34_decomp_n: .byte {n & 0xFF},"
               f"{(n >> 8) & 0xFF},{(n >> 16) & 0xFF},0,0,0,0,0")
    data, n = comp_table()
    out.append(f"# comp entries={n}")
    emit_bytes("yev_w34_comp_table", data, out)
    out.append(f".Lw34_comp_n: .byte {n & 0xFF},{(n >> 8) & 0xFF},"
               f"{(n >> 16) & 0xFF},0,0,0,0,0")
    crypto_constants(out)
    out.append("    .text")
    out.append(END)
    return "\n".join(out) + "\n"


def splice(path, block, begin=BEGIN, end=END):
    text = path.read_text()
    i = text.find(begin)
    j = text.find(end)
    if i < 0 or j < 0:
        raise SystemExit(f"markers not found in {path}")
    j += len(end)
    if text[j:j + 1] == "\n":
        j += 1
    path.write_text(text[:i] + block + text[j:])


def main():
    block = generate()
    if "--stdout" in sys.argv:
        sys.stdout.write(block)
        return
    for name in ("runtime/yev_rt.s", "runtime/yev_rt_syscall.s"):
        splice(ROOT / name, block)
        print(f"spliced tables into {name} ({len(block)} bytes)")


if __name__ == "__main__":
    main()
