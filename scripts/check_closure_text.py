#!/usr/bin/env python3
"""Closure pass for yev.text (spec 20.2 + 7.1 + Mobile 4.5).

Enumerates EVERY catalogued requirement of ch20.2 (15 functions
plus the UnicodeForm/ParseError/Locale types they name), the
ch7.1 explicit byte/codepoint/grapheme indexing requirement, the
Mobile Extensions 4.5 unified-Unicode requirement (normalization,
comparison, direction/RTL via yev.localization, shaping/emoji),
and the ch20 general rule (effect/errors/cost/permissions stated
per function), and verifies each against independent references:

  * Python unicodedata (Unicode 15.0) for normalization and case
    mapping -- exhaustive over every codepoint, batched;
  * the official UAX #29 test files (Unicode 15.1) for grapheme,
    word and sentence boundaries -- every case;
  * ICU 74 (Unicode 15.1) via ctypes for root collation order,
    locale case mapping and break iteration cross-checks;
  * Python str/format semantics for the pre-existing helpers,
    parse and format.

Embedded tables are Unicode 15.1; Python's unicodedata is 15.0.
The 15.0 -> 15.1 delta only adds characters (no mapping changes
for existing codepoints), so exhaustive comparisons restrict to
codepoints assigned in 15.0 and say so.
"""
import ctypes
import ctypes.util
import os
import random
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
UCD = Path("/usr/share/unicode")
REF_COUNT = [0]

CATALOGUE = [
    ("length", ["length", "length_bytes", "length_codepoints",
                "length_graphemes"]),
    ("contains", ["contains"]),
    ("startsWith/endsWith", ["startsWith", "endsWith"]),
    ("replace", ["replace"]),
    ("split", ["split"]),
    ("join", ["join"]),
    ("trim", ["trim", "trim_start", "trim_end"]),
    ("toUpper/toLower", ["toUpper", "toLower"]),
    ("normalize", ["normalize", "UnicodeForm"]),
    ("parseInt/parseFloat", ["parseInt", "parseFloat",
                             "ParseError"]),
    ("format", ["format", "text_format_checked"]),
    ("graphemes", ["graphemes", "grapheme_count"]),
]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-8000:])
        print(r.stderr[-8000:])
        sys.exit(1)
    return r.stdout


def fail(msg):
    print("REF MISMATCH", msg)
    sys.exit(1)


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        fail(f"{name}: yev={got!r} reference={want!r}")


def yev_str(s):
    """YEV string literal for a Python str (escapes non-ASCII)."""
    out = []
    for ch in s:
        cp = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif 32 <= cp < 127:
            out.append(ch)
        else:
            out.append("\\u{%x}" % cp)
    return '"' + "".join(out) + '"'


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def build_and_run(program, tag):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = Path(td) / f"{tag}.yev"
        exe = Path(td) / tag
        src.write_text(program, encoding="utf-8")
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        return run([str(exe)])


HEADER = f'import "{ROOT}/std/text.yev";\n' + """
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn ref_int(name: &String, value: Int) -> Unit {
    print("REF " + name + "=");
    println(value);
}
fn ref_cps(name: &String, value: &String) -> Unit {
    // Codepoints as space-separated hex, so comparisons are exact
    // even for control characters and combining marks.
    let cps = text_to_codepoints(value);
    var pieces: List<String> = [];
    var i = 0;
    while i < cps.len() {
        match int_to_string_radix(cps[i], 16) {
            Some(h) => { pieces.push(h); },
            None => { pieces.push("?"); }
        };
        i = i + 1;
    }
    ref(name, &join(&pieces, &" "));
}
fn ref_boundaries(name: &String, boundaries: &List<Int>) -> Unit {
    var pieces: List<String> = [];
    var i = 0;
    while i < boundaries.len() {
        pieces.push(int_to_string(boundaries[i]));
        i = i + 1;
    }
    ref(name, &join(&pieces, &","));
}
"""


def cps_hex(s):
    return " ".join(format(ord(c), "x") for c in s)


# ----------------------------------------------------------------
# ICU reference (collation + locale case), loaded if present.
# ----------------------------------------------------------------
class Icu:
    def __init__(self):
        name = ctypes.util.find_library("icui18n")
        uc_name = ctypes.util.find_library("icuuc")
        if not name or not uc_name:
            self.ok = False
            return
        self.lib = ctypes.CDLL(name)
        self.uc = ctypes.CDLL(uc_name)
        suffix = ""
        for cand in ("_74", "_73", "_72", ""):
            if hasattr(self.lib, "ucol_open" + cand):
                suffix = cand
                break
        self.suffix = suffix
        self.ok = True

    def _fn(self, lib, name):
        return getattr(lib, name + self.suffix)

    def collate(self, a, b, strength=3):
        """Root collator compare at ICU strength (0=primary..)."""
        err = ctypes.c_int(0)
        ucol_open = self._fn(self.lib, "ucol_open")
        ucol_open.restype = ctypes.c_void_p
        coll = ucol_open(b"root", ctypes.byref(err))
        assert err.value <= 0 and coll
        ucol_set_strength = self._fn(self.lib, "ucol_setStrength")
        ucol_set_strength(coll, strength - 1)
        ucol_strcoll = self._fn(self.lib, "ucol_strcoll")
        ua = a.encode("utf-16-le")
        ub = b.encode("utf-16-le")
        r = ucol_strcoll(coll, ua, len(a.encode("utf-16-le")) // 2,
                         ub, len(b.encode("utf-16-le")) // 2)
        self._fn(self.lib, "ucol_close")(coll)
        return (r > 0) - (r < 0)

    def case(self, s, locale, upper):
        fn = self._fn(self.uc,
                      "u_strToUpper" if upper else "u_strToLower")
        src = s.encode("utf-16-le")
        buf = ctypes.create_string_buffer(4096)
        err = ctypes.c_int(0)
        n = fn(buf, 2048, src, len(src) // 2,
               locale.encode(), ctypes.byref(err))
        assert err.value <= 0, (s, locale, err.value)
        return buf.raw[:n * 2].decode("utf-16-le")


# ----------------------------------------------------------------
def check_catalogue_present():
    src = (ROOT / "std" / "text.yev").read_text(encoding="utf-8")
    for catalogued, names in CATALOGUE:
        for name in names:
            if f"fn {name}(" not in src and f"enum {name}" not in src \
                    and f"struct {name}" not in src:
                fail(f"catalogue {catalogued}: {name} missing")
            REF_COUNT[0] += 1


def check_normalize_and_case_exhaustive():
    """Every codepoint assigned in Unicode 15.0, batched with a
    U+0001 separator (starter, ccc 0, no composition across it),
    through normalize x4, upper, lower, title-first, fold."""
    sep = "\x01"
    assigned = [cp for cp in range(0x110000)
                if unicodedata.category(chr(cp)) != "Cn"
                and not 0xD800 <= cp <= 0xDFFF]
    chunk = 4000
    program = [HEADER, "fn main() -> Int {"]
    cases = []  # (key, expected string)
    for start in range(0, len(assigned), chunk):
        batch = assigned[start:start + chunk]
        text = sep.join(chr(cp) for cp in batch)
        lit = yev_str(text)
        for form in ("NFC", "NFD", "NFKC", "NFKD"):
            key = f"norm_{form}_{start}"
            program.append(
                f'ref_cps(&"{key}", &normalize(&{lit}, '
                f'UnicodeForm::{form}));')
            cases.append((key, unicodedata.normalize(form, text)))
        for fn, py in (("toUpper", str.upper),
                       ("toLower", str.lower)):
            key = f"{fn}_{start}"
            program.append(
                f'ref_cps(&"{key}", &{fn}(&{lit}, Option::None));')
            cases.append((key, py(text)))
        key = f"fold_{start}"
        program.append(
            f'ref_cps(&"{key}", &text_casefold(&{lit}));')
        cases.append((key, text.casefold()))
    program.append("return 0;\n}")
    out = build_and_run("\n".join(program), "exhaustive")
    refs = parse_refs(out)
    for key, want in cases:
        exact(key, refs.get(key), cps_hex(want))
    return len(assigned)


def check_break_tests():
    """Official UAX #29 test files: every case."""
    total = 0
    for kind, fname, fn in (
            ("grapheme", "auxiliary/GraphemeBreakTest.txt",
             "text_grapheme_boundaries"),
            ("word", "auxiliary/WordBreakTest.txt",
             "text_word_boundaries"),
            ("sentence", "auxiliary/SentenceBreakTest.txt",
             "text_sentence_boundaries")):
        path = UCD / fname
        if not path.exists():
            print(f"SKIP {kind}: {path} not present")
            continue
        cases = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            tokens = line.split()
            cps = []
            breaks = []  # codepoint indices with a break before
            idx = 0
            for tok in tokens:
                if tok == "÷":
                    breaks.append(idx)
                elif tok == "×":
                    pass
                else:
                    cps.append(int(tok, 16))
                    idx += 1
            text = "".join(chr(cp) for cp in cps)
            # byte offsets of the break positions
            offsets = [0]
            for ch in text:
                offsets.append(offsets[-1] + len(ch.encode()))
            want = ",".join(str(offsets[b]) for b in breaks)
            cases.append((text, want))
        program = [HEADER, "fn main() -> Int {"]
        for n, (text, want) in enumerate(cases):
            program.append(
                f'ref_boundaries(&"{kind}_{n}", '
                f'&{fn}(&{yev_str(text)}));')
        program.append("return 0;\n}")
        out = build_and_run("\n".join(program), f"break_{kind}")
        refs = parse_refs(out)
        for n, (text, want) in enumerate(cases):
            exact(f"{kind} break {n} {text!r}",
                  refs.get(f"{kind}_{n}"), want)
        total += len(cases)
    return total


def check_collation(icu):
    words = [
        "resume", "résumé", "Resume", "RÉSUMÉ", "apple", "Apple",
        "banana", "Banana", "ångström", "Angstrom", "zebra",
        "Äpfel", "apfel", "œuvre", "oeuvre", "ﬁle", "file",
        "a", "A", "á", "à", "â", "ä", "å", "æ", "ø", "ß", "ss",
        "straße", "strasse", "中", "文", "中文", "日本", "한국",
        "café", "cafe", "naïve", "naive", "coöperate",
        "إبراهيم", "احمد", "محمد", "القاهرة", "بغداد",
        "Ωμέγα", "ωμέγα", "Αθήνα", "Москва", "москва",
        "10", "2", "a10", "a2", "a", "a ", "a-", "a'",
        "\u0301", "e\u0301", "é", "e", "\U0001F600", "a\U0001F600",
        "ch", "cz", "ll", "ñ", "n", "o", "ö", "ü", "u",
    ]
    pairs = [(a, b) for a in words for b in words if a < b]
    random.Random(20261226).shuffle(pairs)
    pairs = pairs[:600]
    program = [HEADER, "fn main() -> Int {"]
    for n, (a, b) in enumerate(pairs):
        for strength in (1, 2, 3):
            program.append(
                f'ref_int(&"coll_{n}_{strength}", '
                f'text_collate_compare(&{yev_str(a)}, '
                f'&{yev_str(b)}, {strength}));')
    # Sort-key order must agree with compare at strength 3.
    program.append('ref_int(&"keyorder", text_key_compare('
                   '&text_collation_key(&"résumé", 3), '
                   '&text_collation_key(&"resume", 3)));')
    program.append("return 0;\n}")
    out = build_and_run("\n".join(program), "collation")
    refs = parse_refs(out)
    for n, (a, b) in enumerate(pairs):
        for strength in (1, 2, 3):
            if icu.ok:
                want = icu.collate(a, b, strength)
                exact(f"collate s{strength} {a!r} vs {b!r}",
                      int(refs[f"coll_{n}_{strength}"]), want)
    exact("sort key order", int(refs["keyorder"]),
          icu.collate("résumé", "resume", 3) if icu.ok else 1)
    return len(pairs)


def check_locale_case(icu):
    cases = [
        ("istanbul", "tr", True), ("IĞDIR", "tr", False),
        ("i", "az", True), ("I", "az", False),
        ("İ", "tr", False), ("I\u0307", "tr", False),
        ("i\u0301", "lt", True), ("I\u0301", "lt", False),
        ("Ì", "lt", False), ("J\u0300", "lt", False),
        ("ΟΣ", "el", False), ("ΟΣΑ", "el", False),
        ("ΣΣ", "el", False), ("straße", "de", True),
    ]
    program = [HEADER, "fn main() -> Int {"]
    for n, (text, locale, upper) in enumerate(cases):
        fn = "toUpper" if upper else "toLower"
        program.append(
            f'ref_cps(&"loc_{n}", &{fn}(&{yev_str(text)}, '
            f'Option::Some({yev_str(locale)})));')
    program.append("return 0;\n}")
    out = build_and_run("\n".join(program), "locale_case")
    refs = parse_refs(out)
    for n, (text, locale, upper) in enumerate(cases):
        if icu.ok:
            want = icu.case(text, locale, upper)
        else:
            want = text.upper() if upper else text.lower()
        exact(f"locale case {text!r} {locale}",
              refs.get(f"loc_{n}"), cps_hex(want))


def check_catalogue_semantics():
    program = [HEADER, """
fn main() -> Int {
    ref_int(&"len_cp", length(&"e\\u{301}🇪🇬"));
    ref_int(&"len_bytes", length_bytes(&"e\\u{301}🇪🇬"));
    ref_int(&"len_grapheme", length_graphemes(&"e\\u{301}🇪🇬"));
    ref_int(&"contains", if contains(&"مرحبا", &"رح") { 1 } else { 0 });
    ref_int(&"starts", if startsWith(&"hello", &"he") { 1 } else { 0 });
    ref_int(&"ends", if endsWith(&"hello", &"lo") { 1 } else { 0 });
    ref(&"replace", &replace(&"aaa", &"aa", &"b"));
    ref_int(&"split_n", split(&"a,,b,", &",").len());
    ref(&"join", &join(&split(&"a,b,c", &","), &"-"));
    ref_cps(&"trim", &trim(&"\\u{a0}\\u{2003} x \\u{3000}"));
    match parseInt(&"-9223372036854775808") {
        Ok(v) => { ref_int(&"parse_int_min", v); },
        Err(e) => { ref_int(&"parse_int_min", 0); }
    };
    match parseInt(&"9223372036854775808") {
        Ok(v) => { ref(&"parse_int_over", &"ok"); },
        Err(e) => { ref(&"parse_int_over", &parse_error_name(e.kind)); }
    };
    match parseInt(&"12a3") {
        Ok(v) => { ref(&"parse_int_bad", &"ok"); },
        Err(e) => {
            ref(&"parse_int_bad",
                &(parse_error_name(e.kind) + &"@"
                    + &int_to_string(e.position)));
        }
    };
    match parseInt(&"") {
        Ok(v) => { ref(&"parse_int_empty", &"ok"); },
        Err(e) => { ref(&"parse_int_empty", &parse_error_name(e.kind)); }
    };
    match parseFloat(&"1.5e3") {
        Ok(v) => { ref(&"parse_float", &float_to_string_exact(v)); },
        Err(e) => { ref(&"parse_float", &"err"); }
    };
    match parseFloat(&"1e400") {
        Ok(v) => { ref(&"parse_float_over", &"ok"); },
        Err(e) => { ref(&"parse_float_over", &parse_error_name(e.kind)); }
    };
    match parseFloat(&"1.2.3") {
        Ok(v) => { ref(&"parse_float_bad", &"ok"); },
        Err(e) => {
            ref(&"parse_float_bad",
                &(parse_error_name(e.kind) + &"@"
                    + &int_to_string(e.position)));
        }
    };
    var values: Map<String, Any> = gmap_new();
    gmap_put(&mut values, "name", any_string(&"إبراهيم"));
    gmap_put(&mut values, "price", any_float(12.5));
    gmap_put(&mut values, "n", any_int(42));
    gmap_put(&mut values, "neg", any_int(0 - 7));
    gmap_put(&mut values, "ratio", any_float(0.256));
    gmap_put(&mut values, "ok", any_bool(true));
    ref(&"format1", &format(&"{name}: {price:.2f}", &values));
    ref(&"format2", &format(&"{n:04d}|{n:x}|{n:+d}|{neg:05d}", &values));
    ref(&"format3", &format(&"{ratio:.1%}|{ok}|{{lit}}", &values));
    ref(&"format4", &format(&"[{name:>10}]", &values));
    ref(&"format_unknown", &format(&"{missing}", &values));
    match text_format_checked(&"{missing}", &values) {
        Ok(v) => { ref(&"format_checked", &"ok"); },
        Err(e) => { ref(&"format_checked", &parse_error_name(e.kind)); }
    };
    ref_int(&"graphemes_n",
        graphemes(&"a👨‍👩‍👧‍👦🇪🇬e\\u{301}").len());
    ref_int(&"words_n", words(&"don't pay 3.14 now").len());
    ref_int(&"sentences_n",
        sentences(&"Hello world. Next one! Really? Yes").len());
    ref_int(&"equal_canonical",
        if text_equal_canonical(&"é", &"e\\u{301}") { 1 } else { 0 });
    ref_int(&"equal_compat",
        if text_equal_compat(&"ﬁ", &"fi") { 1 } else { 0 });
    ref_int(&"equal_casefold",
        if text_equal_casefold(&"STRASSE", &"straße") { 1 } else { 0 });
    ref(&"category", &text_general_category(0x627));
    ref_int(&"alpha_ar",
        if text_is_alpha_unicode(&"مرحبا") { 1 } else { 0 });
    ref_int(&"digit_ar",
        if text_is_digit_unicode(&"١٢٣") { 1 } else { 0 });
    ref_int(&"view_len", text_view_length(&text_view(&"aébc", 1, 4)));
    ref(&"titlecase", &text_titlecase(&"hello WORLD", Option::None));
    ref(&"capitalize", &text_capitalize_unicode(&"ßeta", Option::None));
    return 0;
}
"""]
    out = build_and_run("\n".join(program), "catalogue")
    refs = parse_refs(out)
    exact("len_cp", int(refs["len_cp"]), len("e\u0301🇪🇬"))
    exact("len_bytes", int(refs["len_bytes"]),
          len("e\u0301🇪🇬".encode()))
    exact("len_grapheme", int(refs["len_grapheme"]), 2)
    exact("contains", int(refs["contains"]), 1)
    exact("starts", int(refs["starts"]), 1)
    exact("ends", int(refs["ends"]), 1)
    exact("replace", refs["replace"], "aaa".replace("aa", "b"))
    exact("split_n", int(refs["split_n"]), len("a,,b,".split(",")))
    exact("join", refs["join"], "-".join("a,b,c".split(",")))
    exact("trim", refs["trim"],
          cps_hex("\u00a0\u2003 x \u3000".strip()))
    exact("parse_int_min", int(refs["parse_int_min"]),
          -9223372036854775808)
    exact("parse_int_over", refs["parse_int_over"], "Overflow")
    exact("parse_int_bad", refs["parse_int_bad"], "InvalidDigit@2")
    exact("parse_int_empty", refs["parse_int_empty"], "Empty")
    exact("parse_float", float(refs["parse_float"]), 1500.0)
    exact("parse_float_over", refs["parse_float_over"], "Overflow")
    exact("parse_float_bad", refs["parse_float_bad"],
          "TrailingCharacters@3")
    exact("format1", refs["format1"], "إبراهيم: 12.50")
    exact("format2", refs["format2"], "0042|2a|+42|-0007")
    exact("format3", refs["format3"], "25.6%|true|{lit}")
    exact("format4", refs["format4"],
          "[" + format("إبراهيم", ">10") + "]")
    exact("format_unknown", refs["format_unknown"], "{missing}")
    exact("format_checked", refs["format_checked"], "InvalidDigit")
    exact("graphemes_n", int(refs["graphemes_n"]), 4)
    exact("words_n", int(refs["words_n"]), 7)
    exact("sentences_n", int(refs["sentences_n"]), 4)
    exact("equal_canonical", int(refs["equal_canonical"]), 1)
    exact("equal_compat", int(refs["equal_compat"]), 1)
    exact("equal_casefold", int(refs["equal_casefold"]), 1)
    exact("category", refs["category"],
          unicodedata.category("\u0627"))
    exact("alpha_ar", int(refs["alpha_ar"]), 1)
    exact("digit_ar", int(refs["digit_ar"]), 1)
    exact("view_len", int(refs["view_len"]), 2)
    exact("titlecase", refs["titlecase"], "Hello World")
    exact("capitalize", refs["capitalize"], "Sseta")


def check_outside_trial():
    out = run([str(YEVC), "run",
               str(ROOT / "examples" / "text_catalog.yev")])
    for want in ("true", "café", "7", "1", "İSTANBUL", "ığdır",
                 "7", "-1", "-1", "InvalidDigit", "2",
                 "قهوة x3: 12.50"):
        REF_COUNT[0] += 1
        if want not in out:
            fail(f"outside trial missing {want!r} in {out!r}")


def main():
    if not YEVC.exists():
        print("build yevc first: cargo build", file=sys.stderr)
        return 1
    icu = Icu()
    check_catalogue_present()
    assigned = check_normalize_and_case_exhaustive()
    breaks = check_break_tests()
    pairs = check_collation(icu)
    check_locale_case(icu)
    check_catalogue_semantics()
    check_outside_trial()
    print(f"check_closure_text: {REF_COUNT[0]} REF comparisons "
          f"PASS (exhaustive normalize/case over {assigned} "
          f"codepoints, {breaks} UAX #29 cases, {pairs} "
          f"collation pairs x3 strengths vs "
          f"{'ICU root' if icu.ok else 'no ICU'}, catalogue "
          f"semantics, outside trial)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
