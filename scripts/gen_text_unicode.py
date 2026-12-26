#!/usr/bin/env python3
"""Generate std/text_unicode.yev: embedded Unicode 15.1 data tables
for yev.text (spec 20.2 closure).

Source data: the Unicode Character Database 15.1.0 as installed in
/usr/share/unicode (UnicodeData.txt, SpecialCasing.txt,
CaseFolding.txt, CompositionExclusions.txt, DerivedCoreProperties.txt,
PropList.txt, emoji/emoji-data.txt, auxiliary/*BreakProperty.txt and
allkeys.txt = DUCET root collation). The generated file is committed
and self-contained: no host Unicode data is read at build or run
time. Regenerate only as a library release (like std/locdata.yev),
then re-run scripts/check_closure_text.py.

Encoding: each table is a byte string packed in base85 ASCII
(alphabet = printable ASCII 33..119 excluding '"' and '\\', so the
payload needs no escaping). Five payload characters decode to four
bytes big-endian; a final short group is zero-padded. Records are
fixed-width so std/text.yev can binary-search them:

  decomp index  8B: cp(3) data_offset_in_cps(2) seq_len(1) kind(1)
                    pad(1)     kind 0=canonical 1=compatibility
  decomp data       codepoints, 3B each
  ccc           4B: cp(3) combining_class(1)   (only ccc != 0)
  compose       9B: first(3) second(3) result(3)
  case index    7B: cp(3) data_offset_in_cps(2) seq_len(1) pad(1)
  case data         codepoints, 3B each   (upper/lower/title/fold)
  ranges        7B: start(3) end(3) class(1)  (GCB/WB/SB/InCB/gc/
                    binary properties with class 1)
  coll index    9B: first_cp(3) elem_offset(2) key_offset(2)
                    key_len(1) elem_count(1)   sorted by
                    (first_cp, key_len desc, key) so contractions
                    precede the single-codepoint entry
  coll keys         contraction key codepoints after the first,
                    3B each, in index order for key_len > 1 rows
  coll data     4B per element: primary(2) packed(2) where
                    packed = variable<<14 | secondary<<5 | tertiary
                    (secondary <= 0x124, tertiary <= 0x1E in DUCET)
"""
import re
import sys
from pathlib import Path

UCD = Path("/usr/share/unicode")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "std" / "text_unicode.yev"


def lines(name):
    for raw in (UCD / name).read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].strip()
        if line:
            yield line


def parse_ranges(name, wanted=None):
    """Property file -> {value: [(start, end), ...]} merged."""
    out = {}
    for line in lines(name):
        parts = [p.strip() for p in line.split(";")]
        rng, value = parts[0], parts[1]
        if wanted is not None and value not in wanted:
            continue
        if ".." in rng:
            a, b = rng.split("..")
            start, end = int(a, 16), int(b, 16)
        else:
            start = end = int(rng, 16)
        out.setdefault(value, []).append((start, end))
    for value in out:
        merged = []
        for s, e in sorted(out[value]):
            if merged and s <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        out[value] = merged
    return out


def b3(n):
    return bytes([(n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF])


def b2(n):
    assert 0 <= n <= 0xFFFF, n
    return bytes([(n >> 8) & 0xFF, n & 0xFF])


# ---------- base85 ----------
def enc85(data: bytes) -> str:
    alphabet = [c for c in range(33, 120) if c not in (34, 92)]
    assert len(alphabet) == 85
    out = []
    for i in range(0, len(data), 4):
        chunk = data[i:i + 4]
        value = int.from_bytes(chunk.ljust(4, b"\0"), "big")
        digits = []
        for _ in range(5):
            digits.append(alphabet[value % 85])
            value //= 85
        out.extend(chr(c) for c in reversed(digits))
    return "".join(out)


def emit_table(fn_name, data: bytes, doc):
    payload = enc85(data)
    # One literal per table, however long: assembling from chunks
    # copies the table O(log chunks) times per fetch, and the
    # runtime allocator does not reclaim, so repeated collation
    # compares OOMed (probed). A single literal is one copy.
    parts = [f"// {doc} ({len(data)} table bytes).",
             f"fn {fn_name}() -> String {{",
             f'    return "{payload}";',
             "}"]
    return "\n".join(parts)


# ---------- UnicodeData ----------
def load_unicode_data():
    decomp = {}      # cp -> (kind, [cps])
    ccc = {}         # cp -> class (nonzero)
    simple = {}      # cp -> (upper, lower, title) each cp or None
    gc_ranges = {}   # category -> [(s,e)]
    first = None
    for raw in (UCD / "UnicodeData.txt").read_text().splitlines():
        f = raw.split(";")
        cp = int(f[0], 16)
        name, cat, combining = f[1], f[2], int(f[3])
        if name.endswith(", First>"):
            first = (cp, cat)
            continue
        if name.endswith(", Last>") and first is not None:
            gc_ranges.setdefault(cat, []).append((first[0], cp))
            first = None
            continue
        gc_ranges.setdefault(cat, []).append((cp, cp))
        if combining:
            ccc[cp] = combining
        if f[5]:
            toks = f[5].split()
            if toks[0].startswith("<"):
                decomp[cp] = (1, [int(t, 16) for t in toks[1:]])
            else:
                decomp[cp] = (0, [int(t, 16) for t in toks])
        up = int(f[12], 16) if f[12] else None
        lo = int(f[13], 16) if f[13] else None
        ti = int(f[14], 16) if f[14] else None
        if up is not None or lo is not None or ti is not None:
            simple[cp] = (up, lo, ti)
    for cat in gc_ranges:
        merged = []
        for s, e in sorted(gc_ranges[cat]):
            if merged and s <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        gc_ranges[cat] = merged
    return decomp, ccc, simple, gc_ranges


def load_special_casing():
    full = {}  # cp -> (lower, title, upper) unconditional
    for line in lines("SpecialCasing.txt"):
        f = [p.strip() for p in line.split(";")]
        if len(f) > 4 and f[4]:
            continue  # conditional: handled in std/text.yev logic
        cp = int(f[0], 16)
        conv = lambda s: [int(t, 16) for t in s.split()] if s else None
        full[cp] = (conv(f[1]), conv(f[2]), conv(f[3]))
    return full


def load_case_folding():
    fold = {}
    for line in lines("CaseFolding.txt"):
        f = [p.strip() for p in line.split(";")]
        if f[1] in ("C", "F"):
            fold[int(f[0], 16)] = [int(t, 16) for t in f[2].split()]
    return fold


def case_tables(simple, full, fold):
    upper, lower, title = {}, {}, {}
    cps = set(simple) | set(full)
    for cp in cps:
        s_up, s_lo, s_ti = simple.get(cp, (None, None, None))
        f_lo, f_ti, f_up = full.get(cp, (None, None, None))
        u = f_up if f_up is not None else ([s_up] if s_up else None)
        l = f_lo if f_lo is not None else ([s_lo] if s_lo else None)
        t = f_ti if f_ti is not None else (
            [s_ti] if s_ti else u)
        if u and u != [cp]:
            upper[cp] = u
        if l and l != [cp]:
            lower[cp] = l
        if t and t != [cp]:
            title[cp] = t
    fold = {cp: seq for cp, seq in fold.items() if seq != [cp]}
    return upper, lower, title, fold


def seq_table(mapping, with_kind=False):
    """mapping cp -> seq (or (kind, seq)); returns (index, data)."""
    index = bytearray()
    data = bytearray()
    offset = 0
    for cp in sorted(mapping):
        if with_kind:
            kind, seq = mapping[cp]
        else:
            kind, seq = 0, mapping[cp]
        index += b3(cp) + b2(offset) + bytes([len(seq)])
        if with_kind:
            index += bytes([kind, 0])
        else:
            index += bytes([0])
        for c in seq:
            data += b3(c)
        offset += len(seq)
    return bytes(index), bytes(data)


def ranges_table(value_ranges):
    """[(class_int, [(s,e),...]), ...] -> merged sorted records."""
    records = []
    for cls, ranges in value_ranges:
        for s, e in ranges:
            records.append((s, e, cls))
    records.sort()
    out = bytearray()
    for s, e, cls in records:
        out += b3(s) + b3(e) + bytes([cls])
    return bytes(out), len(records)


def load_collation():
    entries = []  # (key cps, [(variable, pri, sec, ter), ...])
    for line in lines("allkeys.txt"):
        if line.startswith("@"):
            continue
        key, rest = line.split(";", 1)
        cps = [int(t, 16) for t in key.split()]
        elems = [(v == "*", int(p, 16), int(s, 16), int(t, 16))
                 for v, p, s, t in re.findall(
                     r"\[([.*])([0-9A-Fa-f]+)\.([0-9A-Fa-f]+)"
                     r"\.([0-9A-Fa-f]+)\]", rest)]
        assert elems, line
        entries.append((cps, elems))
    entries.sort(key=lambda e: (e[0][0], -len(e[0]), e[0]))
    index = bytearray()
    keys = bytearray()
    data = bytearray()
    elem_offset = 0
    key_offset = 0
    for cps, elems in entries:
        index += b3(cps[0]) + b2(elem_offset) + b2(key_offset)
        key_offset += max(0, len(cps) - 1)
        index += bytes([len(cps), len(elems)])
        for c in cps[1:]:
            keys += b3(c)
        for variable, pri, sec, ter in elems:
            assert sec <= 0x1FF and ter <= 0x1F
            packed = (0x4000 if variable else 0) | (sec << 5) | ter
            data += b2(pri) + b2(packed)
        elem_offset += len(elems)
    return bytes(index), bytes(keys), bytes(data), len(entries)


GCB = ["Control", "CR", "LF", "Extend", "ZWJ", "Regional_Indicator",
       "Prepend", "SpacingMark", "L", "V", "T", "LV", "LVT"]
WB = ["CR", "LF", "Newline", "Extend", "ZWJ", "Regional_Indicator",
      "Format", "Katakana", "Hebrew_Letter", "ALetter", "Single_Quote",
      "Double_Quote", "MidNumLet", "MidLetter", "MidNum", "Numeric",
      "ExtendNumLet", "WSegSpace"]
SB = ["CR", "LF", "Sep", "Extend", "Format", "Sp", "Lower", "Upper",
      "OLetter", "Numeric", "ATerm", "SContinue", "STerm", "Close"]
INCB = ["Consonant", "Linker", "Extend"]
GC = ["Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Me", "Nd", "Nl",
      "No", "Pc", "Pd", "Ps", "Pe", "Pi", "Pf", "Po", "Sm", "Sc",
      "Sk", "So", "Zs", "Zl", "Zp", "Cc", "Cf", "Cs", "Co", "Cn"]


def main():
    if not UCD.exists():
        print(f"UCD not found at {UCD}", file=sys.stderr)
        return 1
    decomp, ccc, simple, gc_ranges = load_unicode_data()
    full = load_special_casing()
    fold = load_case_folding()
    upper, lower, title, fold = case_tables(simple, full, fold)

    exclusions = set()
    for line in lines("CompositionExclusions.txt"):
        exclusions.add(int(line.split(";")[0].strip(), 16))
    compose = {}
    for cp, (kind, seq) in decomp.items():
        if kind == 0 and len(seq) == 2 and cp not in exclusions:
            # Primary composite: first element is a starter (ccc 0)
            # or the pair is a Hangul jamo pair (algorithmic, the
            # table lookup in text.yev handles Hangul separately).
            if ccc.get(seq[0], 0) == 0:
                compose[(seq[0], seq[1])] = cp
    compose_bytes = bytearray()
    for (a, b) in sorted(compose):
        compose_bytes += b3(a) + b3(b) + b3(compose[(a, b)])

    ccc_bytes = bytearray()
    for cp in sorted(ccc):
        ccc_bytes += b3(cp) + bytes([ccc[cp]])

    gcb = parse_ranges("auxiliary/GraphemeBreakProperty.txt")
    wb = parse_ranges("auxiliary/WordBreakProperty.txt")
    sb = parse_ranges("auxiliary/SentenceBreakProperty.txt")
    dcp = parse_ranges("DerivedCoreProperties.txt",
                       wanted={"Cased", "Case_Ignorable", "Alphabetic",
                               "Lowercase", "Uppercase"})
    incb_raw = {}
    for line in lines("DerivedCoreProperties.txt"):
        f = [p.strip() for p in line.split(";")]
        if len(f) >= 3 and f[1] == "InCB":
            rng = f[0]
            if ".." in rng:
                a, b = rng.split("..")
                s, e = int(a, 16), int(b, 16)
            else:
                s = e = int(rng, 16)
            incb_raw.setdefault(f[2], []).append((s, e))
    emoji = parse_ranges("emoji/emoji-data.txt",
                         wanted={"Extended_Pictographic"})
    proplist = parse_ranges("PropList.txt", wanted={"White_Space"})

    coll_index, coll_keys, coll_data, coll_n = load_collation()

    tables = []
    di, dd = seq_table(decomp, with_kind=True)
    tables.append(("tu_decomp_index", di,
                   f"Decomposition index, {len(decomp)} entries"))
    tables.append(("tu_decomp_data", dd, "Decomposition sequences"))
    tables.append(("tu_ccc", bytes(ccc_bytes),
                   f"Canonical combining classes, {len(ccc)} entries"))
    tables.append(("tu_compose", bytes(compose_bytes),
                   f"Primary composites, {len(compose)} entries"))
    for name, mapping in [("upper", upper), ("lower", lower),
                          ("title", title), ("fold", fold)]:
        idx, dat = seq_table(mapping)
        tables.append((f"tu_case_{name}_index", idx,
                       f"Full {name}case mapping index, "
                       f"{len(mapping)} entries"))
        tables.append((f"tu_case_{name}_data", dat,
                       f"Full {name}case mapping sequences"))
    for fn, values, source in [
            ("tu_gcb", GCB, gcb), ("tu_wb", WB, wb),
            ("tu_sb", SB, sb), ("tu_incb", INCB, incb_raw)]:
        data, n = ranges_table(
            [(i + 1, source.get(v, [])) for i, v in enumerate(values)])
        tables.append((fn, data, f"{fn} ranges, {n} records; "
                       f"class = index+1 in {values}"))
    data, n = ranges_table(
        [(i + 1, gc_ranges.get(v, [])) for i, v in enumerate(GC)])
    tables.append(("tu_gc", data,
                   f"General category ranges, {n} records; "
                   f"class = index+1 in {GC} (Cn = unassigned, "
                   "absent ranges)"))
    for fn, source, value in [
            ("tu_cased", dcp, "Cased"),
            ("tu_case_ignorable", dcp, "Case_Ignorable"),
            ("tu_alphabetic", dcp, "Alphabetic"),
            ("tu_lowercase_prop", dcp, "Lowercase"),
            ("tu_uppercase_prop", dcp, "Uppercase"),
            ("tu_ext_pict", emoji, "Extended_Pictographic"),
            ("tu_white_space", proplist, "White_Space")]:
        data, n = ranges_table([(1, source.get(value, []))])
        tables.append((fn, data, f"{value} ranges, {n} records"))
    tables.append(("tu_coll_index", coll_index,
                   f"DUCET collation index, {coll_n} entries"))
    tables.append(("tu_coll_keys", coll_keys,
                   "DUCET contraction key tails"))
    tables.append(("tu_coll_data", coll_data,
                   "DUCET collation elements"))

    header = """// GENERATED by scripts/gen_text_unicode.py -- do not edit by hand.
//
// Embedded Unicode 15.1.0 data for yev.text (spec 20.2): canonical
// and compatibility decompositions, combining classes, primary
// composites, full case mappings (SpecialCasing unconditional +
// UnicodeData simple) and case folding (CaseFolding C+F), UAX #29
// grapheme/word/sentence break properties, Indic_Conjunct_Break,
// Extended_Pictographic, general categories, Cased/Case_Ignorable/
// Alphabetic/Lowercase/Uppercase/White_Space, and the DUCET root
// collation table (allkeys.txt). Source: Unicode Character
// Database 15.1.0; see the generator for the record formats and
// the base85 payload encoding. No host Unicode data is read at
// build or run time; updating is a library release (regenerate +
// commit), like std/locdata.yev and std/tzdata.yev.
//
// Effect: every function here is pure and returns its table.
// Errors: none. Cost: O(1) to O(table size) depending on the
// runtime's literal handling; callers in std/text.yev fetch each
// table once per public operation and pass it by reference.
// Permissions: none.

// The Unicode version of the embedded tables.
fn tu_unicode_version() -> String {
    return "15.1.0";
}
"""
    body = "\n\n".join(emit_table(name, data, doc)
                       for name, data, doc in tables)
    OUT.write_text(header + "\n" + body + "\n", encoding="utf-8")
    total = sum(len(d) for _, d, _ in tables)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes, "
          f"{total} table bytes, {len(tables)} tables)")
    for name, data, doc in tables:
        print(f"  {name}: {len(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
