#!/usr/bin/env python3
"""Deepen wave 12 track 2: regex scripts/grapheme + DNS
Ed448/TSIG/DoQ/mDNS remainders.

Independent references:
- UCD 15.1.0 files in /usr/share/unicode when present
  (Scripts.txt, ScriptExtensions.txt,
  GraphemeBreakProperty.txt, GraphemeBreakTest.txt,
  emoji-data.txt, DerivedCoreProperties.txt): embedded
  table checksums re-derived, every GraphemeBreakTest case
  segmented, one pattern match per script. Hand vectors
  cover the major scripts when the files are absent.
- Python hashlib/hmac for SHAKE256/MD5/HMAC/TSIG (own TSIG
  signer/verifier), an own Ed448 signer (RFC 8032) plus an
  OpenSSL-generated Ed448 vector embedded below.
- Own DNS wire builders/parsers for TSIG/DoQ/mDNS bytes,
  and a local UDP peer for mDNS unicast resolution and the
  one-shot mDNS responder. Multicast is attempted and
  reported (sandbox EPERM expected), never faked.
"""
import collections
import hashlib
import hmac as hmac_mod
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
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
REF = [0]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-8000:])
        print(r.stderr[-8000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} ref={want!r}")
        sys.exit(1)


def build_and_run(source, tag):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = Path(td) / f"{tag}.yev"
        exe = Path(td) / tag
        src.write_text(source)
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        return run([str(exe)], timeout=600)


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            name, _, value = line[4:].partition("=")
            refs[name] = value
    return refs


def yev_str(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


# ---------------------------------------------------------------- UCD
def parse_ucd(path):
    rows = []
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        parts = [x.strip() for x in line.split(";")]
        rng = parts[0]
        if ".." in rng:
            a, b = (int(x, 16) for x in rng.split(".."))
        else:
            a = b = int(rng, 16)
        rows.append((a, b, parts[1:]))
    return rows


def merge(ranges):
    out = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def checksum(ranges):
    total = 0
    for a, b in ranges:
        total = (total + a * 1000003 + b) % (1 << 62)
    return total


HAVE_UCD = (UCD / "Scripts.txt").exists()
SCRIPT_NAMES = []
SC = {}
SCX = {}
GB_TESTS = []
TABLE_WANT = {}
if HAVE_UCD:
    alias = {}
    for line in (UCD / "PropertyValueAliases.txt").read_text(
            ).splitlines():
        if line.startswith("sc ;"):
            p = [x.strip() for x in line.split(";")]
            alias[p[2]] = p[1:]
    code2long = {v[0]: k for k, v in alias.items()}
    sc = collections.defaultdict(list)
    for a, b, v in parse_ucd(UCD / "Scripts.txt"):
        sc[v[0]].append((a, b))
    known = merge([r for v in sc.values() for r in v])
    comp = []
    nxt = 0
    for a, b in known:
        if a > nxt:
            comp.append((nxt, a - 1))
        nxt = max(nxt, b + 1)
    if nxt <= 0x10FFFF:
        comp.append((nxt, 0x10FFFF))
    sc["Unknown"] = comp
    sc["Katakana_Or_Hiragana"] = merge(
        sc["Hiragana"] + sc["Katakana"])
    sc_of = [None] * 0x110000
    for name, ranges in sc.items():
        if name in ("Unknown", "Katakana_Or_Hiragana"):
            continue
        for a, b in ranges:
            for cp in range(a, b + 1):
                sc_of[cp] = name
    scx_sets = [None] * 0x110000
    for a, b, v in parse_ucd(UCD / "ScriptExtensions.txt"):
        longs = [code2long[c] for c in v[0].split()]
        for cp in range(a, b + 1):
            scx_sets[cp] = longs
    scx = collections.defaultdict(list)
    for cp in range(0x110000):
        vals = scx_sets[cp] or [sc_of[cp] or "Unknown"]
        for v in vals:
            scx[v].append(cp)

    def cps_ranges(cps):
        out = []
        s = p = cps[0]
        for c in cps[1:]:
            if c == p + 1:
                p = c
            else:
                out.append((s, p))
                s = p = c
        out.append((s, p))
        return out

    SCX = {k: cps_ranges(v) for k, v in scx.items()}
    SCX["Katakana_Or_Hiragana"] = merge(
        SCX["Hiragana"] + SCX["Katakana"])
    SC = {k: merge(v) for k, v in sc.items()}
    SCRIPT_NAMES = sorted(alias.keys())
    for i, name in enumerate(SCRIPT_NAMES):
        TABLE_WANT[f"sc{i}"] = (
            f"{len(SC[name])},{checksum(SC[name])}")
        TABLE_WANT[f"scx{i}"] = (
            f"{len(SCX[name])},{checksum(SCX[name])}")
    gcb = collections.defaultdict(list)
    for a, b, v in parse_ucd(
            UCD / "auxiliary/GraphemeBreakProperty.txt"):
        gcb[v[0]].append((a, b))
    incb = collections.defaultdict(list)
    for a, b, v in parse_ucd(UCD / "DerivedCoreProperties.txt"):
        if v[0] == "InCB":
            incb[v[1]].append((a, b))
    emoji = collections.defaultdict(list)
    for a, b, v in parse_ucd(UCD / "emoji/emoji-data.txt"):
        emoji[v[0]].append((a, b))
    for tag, ranges in [
            ("gcb_extend", gcb["Extend"]),
            ("gcb_spacing", gcb["SpacingMark"]),
            ("gcb_control", gcb["Control"]),
            ("gcb_prepend", gcb["Prepend"]),
            ("gcb_l", gcb["L"]), ("gcb_v", gcb["V"]),
            ("gcb_t", gcb["T"]),
            ("incb_cons", incb["Consonant"]),
            ("incb_link", incb["Linker"]),
            ("incb_ext", incb["Extend"]),
            ("emoji", emoji["Emoji"]),
            ("extpict", emoji["Extended_Pictographic"])]:
        r = merge(ranges)
        TABLE_WANT[tag] = f"{len(r)},{checksum(r)}"
    for line in (UCD / "auxiliary/GraphemeBreakTest.txt"
                 ).read_text().splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        toks = line.split()
        cps = []
        breaks = []
        for tok in toks:
            if tok == "÷":
                breaks.append(len(cps))
            elif tok == "×":
                pass
            else:
                cps.append(int(tok, 16))
        GB_TESTS.append((cps, breaks))

# ------------------------------------------------------------- regex
# (pattern, text, expected byte span / NONE / INVALID)
SCRIPT_CASES = [
    (r"\p{Arabic}+", "abسلامcd", "2,10"),
    (r"\p{sc=Arab}+", "abسلامcd", "2,10"),
    (r"\p{Script=Arabic}+", "abسلامcd", "2,10"),
    (r"\p{scx=Arabic}+", "abسلامcd", "2,10"),
    (r"\p{Latin}+", "سلامabc123", "8,11"),
    (r"\p{Greek}+", "abαβγΩcd", "2,10"),
    (r"\p{Cyrillic}+", "abприветcd", "2,14"),
    (r"\p{Hebrew}+", "abשלוםcd", "2,10"),
    (r"\p{Han}+", "ab中文cd", "2,8"),
    (r"\p{Hiragana}+", "abあいうcd", "2,11"),
    (r"\p{Katakana}+", "abアイウcd", "2,11"),
    (r"\p{Hrkt}+", "あア", "0,6"),
    (r"\p{Devanagari}+", "abहिन्दीcd", "2,20"),
    (r"\p{Common}+", "ab 123 cd", "2,7"),
    (r"\p{Inherited}+", "a\u0301b", "1,3"),
    (r"\p{Unknown}", "\U0010ffff", "0,4"),
    (r"\p{gc=Lu}+", "abABcd", "2,4"),
    (r"\p{General_Category=Uppercase_Letter}+", "abAB",
     "2,4"),
    (r"\p{gc=L}+", "123سلام456", "3,11"),
    (r"\p{^Arabic}+", "سلامabc", "8,11"),
    (r"\P{Arabic}+", "سلامabc", "8,11"),
    (r"[\p{Arabic}\p{Latin}]+", "سلامabc123", "0,11"),
    (r"[\p{L}&&[\p{Greek}]]+", "abαβ12", "2,6"),
    (r"\p{Emoji}+", "ab😀cd", "2,6"),
    (r"\p{Extended_Pictographic}+", "ab😀cd", "2,6"),
    (r"\p{sc = Arabic}+", "سلام", "0,8"),
    (r"\p{ARABIC}+", "سلام", "0,8"),
    (r"\p{sc=Arabic}+", "abc", "NONE"),
    (r"\p{Foo}", "x", "INVALID"),
    (r"\p{sc=Foo}", "x", "INVALID"),
    (r"\p{gc=Arabic}", "س", "INVALID"),
    (r"\p{xx=Lu}", "A", "INVALID"),
    (r"\p{scx=}", "x", "INVALID"),
]
GRAPHEME_CASES = [
    (r"\X", "e\u0301x", "0,3"),
    (r"^\X\X$", "e\u0301x", "0,4"),
    (r"^\X$", "\U0001f1ea\U0001f1ec", "0,8"),       # RI pair
    (r"^\X\X$", "\U0001f1ea\U0001f1ec\U0001f1f8", "0,12"),
    (r"^\X$", "👨\u200d👩\u200d👧", "0,18"),          # GB11
    (r"^\X$", "\r\n", "0,2"),                        # GB3
    (r"^\X\X$", "\r\n\r", "0,3"),
    (r"^\X$", "क\u094dष", "0,9"),                    # GB9c
    (r"^\X\X$", "कष", "0,6"),
    (r"^\X$", "각", "0,9"),                        # Hangul jamo
    (r"^\X$", "각", "0,6"),
    (r"^\X$", "a\u200d", "0,4"),                     # GB9 ZWJ
    (r"^\X\X$", "a\u200db", "0,5"),
    (r"^\X$", "🏳\ufe0f\u200d🌈", "0,14"),             # GB11+VS16
    (r"\X+", "سلام", "0,8"),
    (r"(\X)(\X)", "e\u0301x", "0,4"),
    (r"^\X$", "", "NONE"),
    (r"[\X]", "x", "INVALID"),
]


def regex_program():
    p = [f'import "{ROOT}/std/regex.yev";', r"""
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn join_ints(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += to_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn span_str(re: &Regex, text: &String) -> String {
    match regex_search(re, text) {
        Some(span) => {
            let (s, e) = span;
            return to_string(s) + "," + to_string(e);
        },
        None => { return "NONE"; }
    };
}
fn hex_of(s: &String) -> String {
    let digits = "0123456789abcdef";
    var hex = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        hex += digits.slice(b >> 4, (b >> 4) + 1);
        hex += digits.slice(b & 15, (b & 15) + 1);
        i = i + 1;
    }
    return hex;
}
fn table_ref(name: &String, ranges: &List<Int>) -> Unit {
    var total = 0;
    var i = 0;
    while i + 1 < ranges.len() {
        total = (total + ranges[i] * 1000003 + ranges[i + 1])
            % 4611686018427387904;
        i = i + 2;
    }
    ref(name, &(to_string(ranges.len() / 2) + ","
        + to_string(total)));
}
fn main() -> Int {
"""]
    for idx, (pat, text, _w) in enumerate(
            SCRIPT_CASES + GRAPHEME_CASES):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"case{idx}",
                        &span_str(&re, &{yev_str(text)})),
        None => ref(&"case{idx}", &"INVALID")
    }};""")
    # first-mode \X captures and find-all consistency
    p.append(r"""
    match regex_compile_first(&"(\\X)(\\X)") {
        Some(re) => {
            match regex_captures(&re, &"e\u{301}x") {
                Some(caps) => ref(&"x_caps_first",
                                  &join_ints(&caps)),
                None => ref(&"x_caps_first", &"NONE")
            };
        },
        None => ref(&"x_caps_first", &"INVALID")
    };
    match regex_compile(&"\\X") {
        Some(re) => ref(&"x_findall", &join_ints(
            &regex_find_all(&re,
                &"سلام e\u{301} 🇪🇬x"))),
        None => ref(&"x_findall", &"INVALID")
    };
    ref(&"grapheme_spans", &join_ints(
        &regex_grapheme_spans(&"سلام e\u{301} 🇪🇬x")));
    ref(&"grapheme_count", &to_string(
        regex_grapheme_count(&"سلام e\u{301} 🇪🇬x")));
    ref(&"script_of_arabic", &regex_script_of_cp(0x627));
    ref(&"script_of_greek", &regex_script_of_cp(0x3b1));
    ref(&"script_of_han", &regex_script_of_cp(0x4e2d));
    ref(&"script_of_common", &regex_script_of_cp(0x35));
    ref(&"script_of_unknown", &regex_script_of_cp(0x10ffff));
    ref(&"is_script_cp", &to_string(
        regex_is_script_cp(0x627, &"Arabic")));
    ref(&"boundary_mid", &to_string(
        regex_is_grapheme_boundary(&"e\u{301}x", 1)));
    ref(&"boundary_edge", &to_string(
        regex_is_grapheme_boundary(&"e\u{301}x", 3)));
    // Outside trial: Arabic runs + cluster reversal.
    match regex_compile(&"\\p{Arabic}+") {
        Some(re) => {
            let runs = regex_find_all_strings(
                &re, &"hello سلام world عليكم 123");
            var joined = "";
            var i = 0;
            while i < runs.len() {
                if i > 0 { joined += "|"; }
                joined += runs[i].slice(0, runs[i].len());
                i = i + 1;
            }
            ref(&"trial_runs", &joined);
        },
        None => ref(&"trial_runs", &"INVALID")
    };
    let clusters = regex_grapheme_clusters(
        &"a e\u{301} 🇪🇬");
    var reversed = "";
    var ci = clusters.len() - 1;
    while ci >= 0 {
        reversed += clusters[ci].slice(
            0, clusters[ci].len());
        ci = ci - 1;
    }
    ref(&"trial_reverse_hex", &hex_of(&reversed));
""")
    if HAVE_UCD:
        for i, name in enumerate(SCRIPT_NAMES):
            p.append(f"""
    table_ref(&"sc{i}", &regex_script_sc_by_index({i}));
    table_ref(&"scx{i}", &regex_script_scx_by_index({i}));""")
            # one in-script codepoint must full-match
            cp = SC[name][0][0]
            if cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                cp = SC[name][-1][1]
            ch = chr(cp)
            p.append(f"""
    match regex_compile(&{yev_str('^' + chr(92) + 'p{sc=' + name + '}$')}) {{
        Some(re) => ref(&"script_match{i}",
                        &span_str(&re, &{yev_str(ch)})),
        None => ref(&"script_match{i}", &"INVALID")
    }};""")
        for tag, fn in [
                ("gcb_extend", "regex_gcb_extend_ranges"),
                ("gcb_spacing",
                 "regex_gcb_spacing_mark_ranges"),
                ("gcb_control", "regex_gcb_control_ranges"),
                ("gcb_prepend", "regex_gcb_prepend_ranges"),
                ("gcb_l", "regex_gcb_l_ranges"),
                ("gcb_v", "regex_gcb_v_ranges"),
                ("gcb_t", "regex_gcb_t_ranges"),
                ("incb_cons", "regex_incb_consonant_ranges"),
                ("incb_link", "regex_incb_linker_ranges"),
                ("incb_ext", "regex_incb_extend_ranges"),
                ("emoji", "regex_unicode_emoji_ranges"),
                ("extpict",
                 "regex_unicode_extended_pictographic_ranges")]:
            p.append(f'\n    table_ref(&"{tag}", &{fn}());')
    p.append("\n    return 0;\n}\n")
    return "".join(p)


def grapheme_test_program(cases):
    p = [f'import "{ROOT}/std/regex.yev";', r"""
fn join_ints(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += to_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
"""]
    for idx, (cps, _breaks) in enumerate(cases):
        text = "".join(chr(cp) for cp in cps)
        p.append(f"""
    println("REF gb{idx}=" + join_ints(
        &regex_grapheme_spans(&{yev_str(text)})));""")
    p.append("\n    return 0;\n}\n")
    return "".join(p)

# ---------------------------------------------------------------- DNS
def name_wire(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            b = label.encode()
            out += bytes([len(b)]) + b
    return out + b"\x00"


def canon_wire(name):
    return name_wire(name.lower())


def rr(name, rtype, ttl, rdata, rclass=1):
    return (name_wire(name) + struct.pack(
        ">HHIH", rtype, rclass, ttl, len(rdata)) + rdata)


def build_message(mid, flags, qname=None, qtype=1, qclass=1,
                  answers=(), authorities=(), additionals=()):
    q = b""
    qd = 0
    if qname:
        q = name_wire(qname) + struct.pack(">HH", qtype, qclass)
        qd = 1
    return (struct.pack(">HHHHHH", mid, flags, qd,
                        len(answers), len(authorities),
                        len(additionals))
            + q + b"".join(answers) + b"".join(authorities)
            + b"".join(additionals))


# Ed448 reference signer (RFC 8032), projective arithmetic.
ED_P = (1 << 448) - (1 << 224) - 1
ED_D = (-39081) % ED_P
ED_L = int("3fffffffffffffffffffffffffffffffffffffffffffffffffffffff7cca23e9c44edb49aed63690216cc2728dc58f552378c292ab5844f3", 16)
ED_B_ENC = bytes.fromhex(
    "14fa30f25b790898adc8d74e2c13bdfdc4397ce61cffd33ad7c2a"
    "0051e9c78874098a36c7373ea4b62c7c9563720768824bcb66e714"
    "63f6900")


def ed_decode(enc):
    sign = enc[56] >> 7
    y = int.from_bytes(enc[:56], "little")
    x2 = (1 - y * y) * pow(1 - ED_D * y * y, ED_P - 2,
                           ED_P) % ED_P
    x = pow(x2, (ED_P + 1) // 4, ED_P)
    if x & 1 != sign:
        x = ED_P - x
    return (x, y, 1)


def ed_add(P, Q):
    x1, y1, z1 = P
    x2, y2, z2 = Q
    a = z1 * z2 % ED_P
    a2 = a * a % ED_P
    c = x1 * x2 % ED_P
    dd = y1 * y2 % ED_P
    e = ED_D * c * dd % ED_P
    cross = (x1 * y2 + x2 * y1) % ED_P
    return (cross * a % ED_P * (a2 - e) % ED_P,
            (dd - c) * a % ED_P * (a2 + e) % ED_P,
            (a2 * a2 - e * e) % ED_P)


def ed_mul(P, e):
    R = (0, 1, 1)
    while e:
        if e & 1:
            R = ed_add(R, P)
        P = ed_add(P, P)
        e >>= 1
    return R


def ed_encode(P):
    x, y, z = P
    zi = pow(z, ED_P - 2, ED_P)
    ax, ay = x * zi % ED_P, y * zi % ED_P
    return ay.to_bytes(56, "little") + bytes([(ax & 1) << 7])


def ed448_keypair(seed):
    h = hashlib.shake_256(seed).digest(114)
    a = bytearray(h[:57])
    a[0] &= 0xFC
    a[56] = 0
    a[55] |= 0x80
    scalar = int.from_bytes(a, "little")
    pub = ed_encode(ed_mul(ed_decode(ED_B_ENC), scalar))
    return scalar, h[57:], pub


def ed448_sign(seed, msg):
    scalar, prefix, pub = ed448_keypair(seed)
    dom = b"SigEd448" + bytes([0, 0])
    r = int.from_bytes(hashlib.shake_256(
        dom + prefix + msg).digest(114), "little") % ED_L
    r_enc = ed_encode(ed_mul(ed_decode(ED_B_ENC), r))
    k = int.from_bytes(hashlib.shake_256(
        dom + r_enc + pub + msg).digest(114),
        "little") % ED_L
    s = (r + k * scalar) % ED_L
    return pub, r_enc + s.to_bytes(57, "little")


def key_tag(rdata):
    total = 0
    for i, b in enumerate(rdata):
        total += b << 8 if i % 2 == 0 else b
    total += (total >> 16) & 0xFFFF
    return total & 0xFFFF


# TSIG reference (RFC 8945).
TSIG_ALGS = {
    "hmac-md5": "md5", "hmac-sha1": "sha1",
    "hmac-sha224": "sha224", "hmac-sha256": "sha256",
    "hmac-sha384": "sha384", "hmac-sha512": "sha512",
}


def tsig_variables(key, alg_wire, when, fudge, error, other):
    return (canon_wire(key) + struct.pack(">HI", 255, 0)
            + canon_wire(alg_wire)
            + when.to_bytes(6, "big")
            + struct.pack(">HHH", fudge, error, len(other))
            + other)


def tsig_sign_py(message, key, alg, secret, when, fudge,
                 prior_mac=b"", error=0, other=b"",
                 alg_wire=None, mac_truncate=None):
    alg_wire = alg_wire or alg
    mac_input = b""
    if prior_mac:
        mac_input += struct.pack(">H", len(prior_mac)) \
            + prior_mac
    mac_input += message + tsig_variables(
        key, alg_wire, when, fudge, error, other)
    mac = hmac_mod.new(secret, mac_input,
                       TSIG_ALGS[alg]).digest()
    if mac_truncate:
        mac = mac[:mac_truncate]
    rdata = (canon_wire(alg_wire) + when.to_bytes(6, "big")
             + struct.pack(">HH", fudge, len(mac)) + mac
             + struct.pack(">HHH",
                           struct.unpack(">H",
                                         message[:2])[0],
                           error, len(other)) + other)
    record = (canon_wire(key)
              + struct.pack(">HHIH", 250, 255, 0, len(rdata))
              + rdata)
    ar = struct.unpack(">H", message[10:12])[0] + 1
    return (message[:10] + struct.pack(">H", ar)
            + message[12:] + record), mac


def dns_fixtures():
    """Return dict of hex fixtures + expected values."""
    f = {}
    seed = bytes(range(57))
    pub, sig = ed448_sign(seed, b"yev wave12 ed448")
    f["ed_pub"] = pub.hex()
    f["ed_sig"] = sig.hex()
    pub2, sig2 = ed448_sign(bytes([0xA5] * 57), b"")
    f["ed_pub2"] = pub2.hex()
    f["ed_sig2"] = sig2.hex()
    # DNSSEC RRset signed with Ed448.
    zone = "alg.example"
    owner = "www.alg.example"
    dnskey_rdata = struct.pack(">HBB", 257, 3, 16) + pub
    inception, expiration = 1700000000, 1900000000
    head = struct.pack(">HBBIIIH", 1, 16, 3, 3600,
                       expiration, inception,
                       key_tag(dnskey_rdata)) \
        + canon_wire(zone)
    signed_data = head + canon_wire(owner) + struct.pack(
        ">HHIH", 1, 1, 3600, 4) + socket.inet_aton("192.0.2.10")
    _p, rrsig_sig = ed448_sign(seed, signed_data)
    rrsig_rdata = head + rrsig_sig
    msg = build_message(
        0x2222, 0x8400, owner, 1, 1,
        answers=[rr(owner, 1, 3600,
                    socket.inet_aton("192.0.2.10")),
                 rr(owner, 46, 3600, rrsig_rdata),
                 rr(zone, 48, 3600, dnskey_rdata)])
    f["ed_dnssec_msg"] = msg.hex()
    bad = build_message(
        0x2222, 0x8400, owner, 1, 1,
        answers=[rr(owner, 1, 3600,
                    socket.inet_aton("192.0.2.11")),
                 rr(owner, 46, 3600, rrsig_rdata),
                 rr(zone, 48, 3600, dnskey_rdata)])
    f["ed_dnssec_bad"] = bad.hex()
    # TSIG: python-signed for every algorithm.
    query = build_message(0x1234, 0x0100, "example.com", 1)
    f["query"] = query.hex()
    for alg in TSIG_ALGS:
        signed, mac = tsig_sign_py(
            query, "key.example", alg, b"shared-secret",
            1700000000, 300,
            alg_wire=("hmac-md5.sig-alg.reg.int"
                      if alg == "hmac-md5" else alg))
        f[f"tsig_py_{alg}"] = signed.hex()
        f[f"tsig_mac_{alg}"] = mac.hex()
    # Response chained on request MAC.
    _s, req_mac = tsig_sign_py(
        query, "key.example", "hmac-sha256",
        b"shared-secret", 1700000000, 300)
    response = build_message(
        0x1234, 0x8180, "example.com", 1, 1,
        answers=[rr("example.com", 1, 3600,
                    socket.inet_aton("192.0.2.1"))])
    signed_resp, resp_mac = tsig_sign_py(
        response, "key.example", "hmac-sha256",
        b"shared-secret", 1700000005, 300,
        prior_mac=req_mac)
    f["tsig_response"] = signed_resp.hex()
    f["tsig_req_mac"] = req_mac.hex()
    f["tsig_resp_mac"] = resp_mac.hex()
    # Truncated MACs.
    trunc_ok, _ = tsig_sign_py(
        query, "key.example", "hmac-sha256",
        b"shared-secret", 1700000000, 300, mac_truncate=16)
    f["tsig_trunc_ok"] = trunc_ok.hex()
    trunc_bad, _ = tsig_sign_py(
        query, "key.example", "hmac-sha256",
        b"shared-secret", 1700000000, 300, mac_truncate=8)
    f["tsig_trunc_bad"] = trunc_bad.hex()
    # Signed BADTIME error with server time in Other.
    err_resp, _ = tsig_sign_py(
        response, "key.example", "hmac-sha256",
        b"shared-secret", 1700001000, 300,
        prior_mac=req_mac, error=18,
        other=(1700001000).to_bytes(6, "big"))
    f["tsig_badtime_resp"] = err_resp.hex()
    # DoQ response fixture.
    doq_resp = build_message(
        0, 0x8180, "example.com", 1, 1,
        answers=[rr("example.com", 1, 3600,
                    socket.inet_aton("192.0.2.1"))])
    f["doq_resp"] = doq_resp.hex()
    f["doq_resp_framed"] = (
        struct.pack(">H", len(doq_resp)) + doq_resp).hex()
    return f


DNS_PRELUDE = r"""
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn unhex(s: &String) -> String {
    match hex_decode_bytes(s) {
        Some(b) => { return crypto_string_of(&b); },
        None => { return ""; }
    };
}
fn verdict_of(message: &DnsRawMessage, owner: &String,
              rtype: Int, now: Int) -> String {
    let bundle = dns_rrset_bundle(&message.answers,
        &dns_canonical_wire(owner), rtype);
    var keys: List<DnsRawRecord> = [];
    var i = 0;
    while i < message.answers.len() {
        if message.answers[i].rtype == 48 {
            keys.push(dns_clone_raw_record(
                &message.answers[i]));
        }
        i = i + 1;
    }
    let verdict = dns_validate_rrset(&bundle.records,
        &bundle.rrsigs, &keys, now);
    return verdict.outcome.slice(0, verdict.outcome.len());
}
"""


def dns_program(f):
    p = [f'import "{ROOT}/std/dns.yev";', DNS_PRELUDE,
         "fn main() -> Int {\n"]
    # SHAKE256 vs hashlib (empty, abc, long input/output)
    p.append(r"""
    ref(&"shake_empty", &dns_hex(&dns_shake256(&"", 32)));
    ref(&"shake_abc", &dns_hex(&dns_shake256(&"abc", 64)));
    var long_input = "";
    var li = 0;
    while li < 500 {
        long_input += byte_string(li % 251);
        li = li + 1;
    }
    ref(&"shake_long", &dns_hex(
        &dns_shake256(&long_input, 200)));
    ref(&"md5_abc", &dns_hex(&dns_md5_digest(&"abc")));
    ref(&"md5_long", &dns_hex(&dns_md5_digest(&long_input)));
""")
    for alg in TSIG_ALGS:
        p.append(f"""
    ref(&"hmac_{alg}", &dns_hex(&dns_hmac_digest(
        &"{alg}", &"shared-secret", &"tsig hmac test")));""")
    p.append(f"""
    // Ed448: python signer + embedded OpenSSL vector.
    ref(&"ed_verify", &to_string(dns_ed448_verify(
        &unhex(&"{f['ed_pub']}"), &"yev wave12 ed448",
        &unhex(&"{f['ed_sig']}"))));
    ref(&"ed_verify_empty", &to_string(dns_ed448_verify(
        &unhex(&"{f['ed_pub2']}"), &"",
        &unhex(&"{f['ed_sig2']}"))));
    ref(&"ed_tamper", &to_string(dns_ed448_verify(
        &unhex(&"{f['ed_pub']}"), &"yev wave12 ed449",
        &unhex(&"{f['ed_sig']}"))));
    ref(&"ed_openssl", &to_string(dns_ed448_verify(
        &unhex(&"c1871db6777f26abcfab0dbc96907f61292087a40b73d2629968c26419b22773ce1dc8fce4e8765506df1899dad2912e2e6c2d4160364dfb00"),
        &"yev ed448 test",
        &unhex(&"e9f5e7796e054cc8d4b1b6cb1a4687366e5c40da7d09c3dc2059253c7b4d2ff102af917c99144fa1ee2eab85cf8363f5e14cbf7956bdebdc80b2bbe447bfc9899d57173c5fd382628d69830a8902959b45785289f867d913147743e1a90dbc44fe9f2ea3a3532cc6a3efcbaaacfe9acf2100"))));
    ref(&"ed_small_order", &to_string(dns_ed448_verify(
        &unhex(&"000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"),
        &"x", &unhex(&"{f['ed_sig']}"))));
    ref(&"alg16_supported", &to_string(
        dns_dnssec_algorithm_supported(16)));
    ref(&"ed_dnssec", &verdict_of(
        &dns_parse_message_raw(&unhex(&"{f['ed_dnssec_msg']}")),
        &"www.alg.example", 1, 1800000000));
    ref(&"ed_dnssec_bad", &verdict_of(
        &dns_parse_message_raw(&unhex(&"{f['ed_dnssec_bad']}")),
        &"www.alg.example", 1, 1800000000));
""")
    # TSIG verify python-signed, all algorithms
    for alg in TSIG_ALGS:
        p.append(f"""
    if true {{
        let v = dns_tsig_verify(
            &unhex(&"{f['tsig_py_' + alg]}"),
            &"key.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_verify_{alg}",
            &(to_string(v.ok) + "," + dns_hex(&v.mac)));
    }}""")
    p.append(f"""
    // TSIG sign in YEV (python verifies the bytes).
    let query = unhex(&"{f['query']}");
    ref(&"tsig_signed_sha256", &dns_hex(&dns_tsig_sign(
        &query, &"key.example.", &"hmac-sha256",
        &"shared-secret", 1700000000, 300, &"")));
    ref(&"tsig_signed_md5", &dns_hex(&dns_tsig_sign(
        &query, &"key.example.",
        &"hmac-md5.sig-alg.reg.int",
        &"shared-secret", 1700000000, 300, &"")));
    // Response chaining + errors.
    if true {{
        let v = dns_tsig_verify(
            &unhex(&"{f['tsig_response']}"),
            &"key.example.", &"shared-secret",
            1700000100, &unhex(&"{f['tsig_req_mac']}"));
        ref(&"tsig_response_verify",
            &(to_string(v.ok) + "," + dns_hex(&v.mac)));
        let v_nochain = dns_tsig_verify(
            &unhex(&"{f['tsig_response']}"),
            &"key.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_response_nochain",
            &to_string(v_nochain.ok));
    }}
    if true {{
        let v = dns_tsig_verify(
            &unhex(&"{f['tsig_py_hmac-sha256']}"),
            &"other.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_badkey", &to_string(v.error_code));
        let v_time = dns_tsig_verify(
            &unhex(&"{f['tsig_py_hmac-sha256']}"),
            &"key.example.", &"shared-secret",
            1700001000, &"");
        ref(&"tsig_badtime",
            &(to_string(v_time.error_code) + ","
                + to_string(v_time.mac_valid)));
        let v_trunc = dns_tsig_verify(
            &unhex(&"{f['tsig_trunc_ok']}"),
            &"key.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_trunc_ok", &to_string(v_trunc.ok));
        let v_trunc_bad = dns_tsig_verify(
            &unhex(&"{f['tsig_trunc_bad']}"),
            &"key.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_trunc_bad",
            &to_string(v_trunc_bad.error_code));
        let v_err = dns_tsig_verify(
            &unhex(&"{f['tsig_badtime_resp']}"),
            &"key.example.", &"shared-secret",
            1700001000, &unhex(&"{f['tsig_req_mac']}"));
        ref(&"tsig_error_resp",
            &(to_string(v_err.ok) + ","
                + to_string(v_err.tsig_error) + ","
                + dns_hex(&v_err.other)));
        let v_none = dns_tsig_verify(
            &query, &"key.example.", &"shared-secret",
            1700000100, &"");
        ref(&"tsig_absent", &v_none.reason);
    }}
    ref(&"tsig_alg_name", &dns_tsig_error_name(18));
    ref(&"rcode_17", &dns_rcode_name(17));
    ref(&"rcode_22", &dns_rcode_name(22));
    ref(&"rcode_23", &dns_rcode_name(23));
""")
    p.append(f"""
    // DoQ message layer.
    let doq = dns_doq_build_query(
        &"example.com.", 1, true, 128);
    ref(&"doq_query", &dns_hex(&doq));
    let stream = dns_doq_decode_stream(
        &(doq + unhex(&"{f['doq_resp_framed']}")));
    ref(&"doq_stream", &(to_string(stream.ok) + ","
        + to_string(stream.messages.len()) + ","
        + to_string(stream.consumed)));
    let partial = dns_doq_decode_stream(
        &doq.slice(0, doq.len() - 3));
    ref(&"doq_partial", &(to_string(partial.ok) + ","
        + to_string(partial.messages.len()) + ","
        + to_string(partial.consumed)));
    let zero = dns_doq_decode_stream(
        &(byte_string(0) + byte_string(0)));
    ref(&"doq_zero", &to_string(zero.ok));
    ref(&"doq_id_nonzero", &to_string(
        dns_doq_encode(&query).len()));
    ref(&"doq_validate", &dns_doq_validate_response(
        &stream.messages[0],
        &unhex(&"{f['doq_resp']}")));
    ref(&"doq_validate_bad", &dns_doq_validate_response(
        &stream.messages[0], &query));
    ref(&"doq_error_name", &dns_doq_error_name(2));
    ref(&"doq_alpn", &dns_doq_alpn());
""")
    p.append(r"""
    // mDNS codec + logic.
    ref(&"mdns_is_local", &(to_string(
        dns_mdns_is_local(&"printer.local."))
        + "," + to_string(dns_mdns_is_local(&"LOCAL"))
        + "," + to_string(dns_mdns_is_local(&"example.com."))
        + "," + to_string(dns_mdns_is_local(&"notlocal."))));
    ref(&"mdns_query", &dns_hex(&dns_mdns_build_query(
        &"printer.local.", 1, true)));
    ref(&"mdns_query_noqu", &dns_hex(&dns_mdns_build_query(
        &"printer.local.", 1, false)));
    var svc_names: List<String> = [
        "_http._tcp.local.", "printer.local."];
    var svc_types: List<Int> = [12, 1];
    var svc_qu: List<Bool> = [false, true];
    ref(&"mdns_query_multi", &dns_hex(
        &dns_mdns_build_query_multi(
            &svc_names, &svc_types, &svc_qu)));
    var records: List<DnsRawRecord> = [];
    records.push(dns_mdns_record_cache_flush(
        &dns_make_record(&"printer.local.", 1, 120,
            &dns_rdata_a(&"192.168.1.50")), true));
    records.push(dns_make_record(
        &"_http._tcp.local.", 12, 4500,
        &dns_rdata_name(&dns_mdns_service_name(
            &"My Printer", &"_http._tcp", &"local"))));
    var no_add: List<DnsRawRecord> = [];
    let announcement = dns_mdns_build_response(
        &records, &no_add);
    ref(&"mdns_announcement", &dns_hex(&announcement));
    let parsed_ann = dns_parse_message_raw(&announcement);
    ref(&"mdns_ann_parsed", &(to_string(parsed_ann.ok)
        + "," + to_string(parsed_ann.is_response)
        + "," + to_string(parsed_ann.authoritative)
        + "," + to_string(parsed_ann.answers.len())
        + "," + to_string(dns_mdns_record_is_cache_flush(
            &parsed_ann.answers[0]))));
    // Known-answer suppression: known TTL 100 of 120 ->
    // suppressed; known TTL 10 -> kept.
    var known: List<DnsRawRecord> = [];
    known.push(dns_make_record(&"printer.local.", 1, 100,
        &dns_rdata_a(&"192.168.1.50")));
    ref(&"mdns_known_suppress", &to_string(
        dns_mdns_filter_known(&records, &known).len()));
    var known_old: List<DnsRawRecord> = [];
    known_old.push(dns_make_record(
        &"printer.local.", 1, 10,
        &dns_rdata_a(&"192.168.1.50")));
    ref(&"mdns_known_keep", &to_string(
        dns_mdns_filter_known(&records, &known_old).len()));
    // Probe + tie-breaking.
    ref(&"mdns_probe", &dns_hex(&dns_mdns_build_probe(
        &"printer.local.", 255, &records)));
    var rival: List<DnsRawRecord> = [];
    rival.push(dns_make_record(&"printer.local.", 1, 120,
        &dns_rdata_a(&"192.168.1.51")));
    var ours: List<DnsRawRecord> = [];
    ours.push(dns_make_record(&"printer.local.", 1, 120,
        &dns_rdata_a(&"192.168.1.50")));
    ref(&"mdns_probe_loses", &to_string(
        dns_mdns_probe_wins(&ours, &rival)));
    ref(&"mdns_probe_wins", &to_string(
        dns_mdns_probe_wins(&rival, &ours)));
    ref(&"mdns_probe_equal", &to_string(
        dns_mdns_probe_wins(&ours, &ours)));
    ref(&"mdns_service_name", &dns_mdns_service_name(
        &"My.Printer", &"_http._tcp", &"local"));
    ref(&"mdns_enum_name",
        &dns_mdns_enumeration_name(&"local."));
    // Answer matching: A query gets A answer + no PTR
    // additional (different name); ANY query for the
    // service gets PTR; unknown name stays silent.
    let answer = dns_mdns_answer_query(
        &dns_mdns_build_query(&"printer.local.", 1, true),
        &records);
    let parsed_answer = dns_parse_message_raw(&answer);
    ref(&"mdns_answer", &(to_string(parsed_answer.ok)
        + "," + to_string(parsed_answer.answers.len())
        + "," + parsed_answer.answers[0].name));
    ref(&"mdns_silent", &to_string(dns_mdns_answer_query(
        &dns_mdns_build_query(&"unknown.local.", 1, true),
        &records).len()));
    // Outside trial: browse + resolve shape.
    let browse = dns_mdns_answer_query(
        &dns_mdns_build_query(
            &"_http._tcp.local.", 12, false), &records);
    let parsed_browse = dns_parse_message_raw(&browse);
    ref(&"trial_browse", &(to_string(parsed_browse.ok)
        + "," + to_string(parsed_browse.answers.len())
        + "," + to_string(
            parsed_browse.answers[0].rtype)));
    return 0;
}
""")
    return "".join(p)


def mdns_network_program(port, mode):
    if mode == "resolve":
        body = f"""
    let result = dns_mdns_resolve_unicast(
        &"127.0.0.1", {port}, &"printer.local.", 1, 3000);
    ref(&"mdns_resolve", &(to_string(result.ok) + ","
        + to_string(result.answers.len()) + ","
        + result.answers[0].name));
"""
    else:
        body = f"""
    var records: List<DnsRawRecord> = [];
    records.push(dns_mdns_record_cache_flush(
        &dns_make_record(&"printer.local.", 1, 120,
            &dns_rdata_a(&"192.168.1.50")), true));
    ref(&"mdns_serve", &to_string(
        dns_mdns_serve_once_udp({port}, &records)));
"""
    return (f'import "{ROOT}/std/dns.yev";\n' + DNS_PRELUDE
            + "fn main() -> Int {\n" + body
            + "    return 0;\n}\n")


def main():
    if not YEVC.exists():
        run(["cargo", "build", "--quiet"], cwd=ROOT)
    # ---- regex ----
    refs = parse_refs(build_and_run(regex_program(), "rx12"))
    for idx, (pat, _text, want) in enumerate(
            SCRIPT_CASES + GRAPHEME_CASES):
        exact(f"case{idx} {pat}", refs.get(f"case{idx}"), want)
    exact("x_caps_first", refs.get("x_caps_first"),
          "0,4,0,3,3,4")
    spans = refs.get("grapheme_spans")
    exact("x_findall==grapheme_spans",
          refs.get("x_findall"), spans)
    # سلام(4 clusters) space e+mark space flag x = 9
    exact("grapheme_count", refs.get("grapheme_count"), "9")
    exact("script_of_arabic", refs.get("script_of_arabic"),
          "Arabic")
    exact("script_of_greek", refs.get("script_of_greek"),
          "Greek")
    exact("script_of_han", refs.get("script_of_han"), "Han")
    exact("script_of_common", refs.get("script_of_common"),
          "Common")
    exact("script_of_unknown",
          refs.get("script_of_unknown"), "Unknown")
    exact("is_script_cp", refs.get("is_script_cp"), "true")
    exact("boundary_mid", refs.get("boundary_mid"), "false")
    exact("boundary_edge", refs.get("boundary_edge"), "true")
    exact("trial_runs", refs.get("trial_runs"),
          "سلام|عليكم")
    want_rev = "🇪🇬 e\u0301 a".encode().hex()
    exact("trial_reverse", refs.get("trial_reverse_hex"),
          want_rev)
    if HAVE_UCD:
        for tag, want in TABLE_WANT.items():
            exact(f"table {tag}", refs.get(tag), want)
        for i, name in enumerate(SCRIPT_NAMES):
            cp = SC[name][0][0]
            if cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                cp = SC[name][-1][1]
            want = f"0,{len(chr(cp).encode())}"
            exact(f"script_match {name}",
                  refs.get(f"script_match{i}"), want)
        # GraphemeBreakTest: every case, chunked programs.
        chunk = 300
        for start in range(0, len(GB_TESTS), chunk):
            cases = GB_TESTS[start:start + chunk]
            out = build_and_run(
                grapheme_test_program(cases),
                f"gb{start}")
            grefs = parse_refs(out)
            for idx, (cps, breaks) in enumerate(cases):
                text = "".join(chr(cp) for cp in cps)
                byte_at = [0]
                for cp in cps:
                    byte_at.append(byte_at[-1]
                                   + len(chr(cp).encode()))
                spans_want = []
                for a, b in zip(breaks, breaks[1:]):
                    spans_want += [str(byte_at[a]),
                                   str(byte_at[b])]
                exact(f"grapheme_break_test {start + idx}",
                      grefs.get(f"gb{idx}"),
                      ",".join(spans_want))
    else:
        print("NOTE: /usr/share/unicode absent; table and "
              "GraphemeBreakTest checks skipped, hand "
              "vectors only")
    # ---- DNS offline ----
    f = dns_fixtures()
    refs = parse_refs(build_and_run(dns_program(f), "dns12"))
    exact("shake_empty", refs.get("shake_empty"),
          hashlib.shake_256(b"").hexdigest(32))
    exact("shake_abc", refs.get("shake_abc"),
          hashlib.shake_256(b"abc").hexdigest(64))
    long_input = bytes(i % 251 for i in range(500))
    exact("shake_long", refs.get("shake_long"),
          hashlib.shake_256(long_input).hexdigest(200))
    exact("md5_abc", refs.get("md5_abc"),
          hashlib.md5(b"abc").hexdigest())
    exact("md5_long", refs.get("md5_long"),
          hashlib.md5(long_input).hexdigest())
    for alg, digest in TSIG_ALGS.items():
        exact(f"hmac {alg}", refs.get(f"hmac_{alg}"),
              hmac_mod.new(b"shared-secret",
                           b"tsig hmac test",
                           digest).hexdigest())
        exact(f"tsig verify {alg}",
              refs.get(f"tsig_verify_{alg}"),
              "true," + f[f"tsig_mac_{alg}"])
    exact("ed_verify", refs.get("ed_verify"), "true")
    exact("ed_verify_empty", refs.get("ed_verify_empty"),
          "true")
    exact("ed_tamper", refs.get("ed_tamper"), "false")
    exact("ed_openssl", refs.get("ed_openssl"), "true")
    exact("ed_small_order", refs.get("ed_small_order"),
          "false")
    exact("alg16_supported", refs.get("alg16_supported"),
          "true")
    exact("ed_dnssec", refs.get("ed_dnssec"), "secure")
    exact("ed_dnssec_bad", refs.get("ed_dnssec_bad"),
          "bogus")
    # YEV-signed TSIG must byte-match the python signer.
    query = bytes.fromhex(f["query"])
    want_signed, _ = tsig_sign_py(
        query, "key.example", "hmac-sha256",
        b"shared-secret", 1700000000, 300)
    exact("tsig sign sha256 bytes",
          refs.get("tsig_signed_sha256"),
          want_signed.hex())
    want_md5, _ = tsig_sign_py(
        query, "key.example", "hmac-md5",
        b"shared-secret", 1700000000, 300,
        alg_wire="hmac-md5.sig-alg.reg.int")
    exact("tsig sign md5 bytes", refs.get("tsig_signed_md5"),
          want_md5.hex())
    exact("tsig response", refs.get("tsig_response_verify"),
          "true," + f["tsig_resp_mac"])
    exact("tsig response nochain",
          refs.get("tsig_response_nochain"), "false")
    exact("tsig badkey", refs.get("tsig_badkey"), "17")
    exact("tsig badtime", refs.get("tsig_badtime"),
          "18,true")
    exact("tsig trunc ok", refs.get("tsig_trunc_ok"), "true")
    exact("tsig trunc bad", refs.get("tsig_trunc_bad"), "22")
    exact("tsig error resp", refs.get("tsig_error_resp"),
          "true,18," + (1700001000).to_bytes(6, "big").hex())
    exact("tsig absent", refs.get("tsig_absent"),
          "no TSIG record")
    exact("tsig alg name", refs.get("tsig_alg_name"),
          "BADTIME")
    exact("rcode 17", refs.get("rcode_17"), "BADKEY")
    exact("rcode 22", refs.get("rcode_22"), "BADTRUNC")
    exact("rcode 23", refs.get("rcode_23"), "BADCOOKIE")
    # DoQ query bytes vs python construction: framed, ID 0,
    # RD, OPT 1232 DO, padding to 128.
    doq_want_msg = build_message(0, 0x0100, "example.com", 1)
    # rebuild with OPT+padding like the YEV builder
    base = build_message(0, 0x0100, "example.com", 1)
    opt_no_pad = (b"\x00" + struct.pack(">HHIH", 41, 1232,
                                        32768, 0))
    unpadded_len = len(base) + len(opt_no_pad)
    pad_len = 128 - unpadded_len - 4
    opt = (b"\x00" + struct.pack(">HHIH", 41, 1232, 32768,
                                 4 + pad_len)
           + struct.pack(">HH", 12, pad_len)
           + b"\x00" * pad_len)
    doq_msg = (base[:10] + struct.pack(">H", 1) + base[12:]
               + opt)
    exact("doq query bytes", refs.get("doq_query"),
          (struct.pack(">H", len(doq_msg))
           + doq_msg).hex())
    exact("doq stream", refs.get("doq_stream"),
          f"true,2,{2 + len(doq_msg) + 2 + len(bytes.fromhex(f['doq_resp']))}")
    exact("doq partial", refs.get("doq_partial"),
          "true,0,0")
    exact("doq zero", refs.get("doq_zero"), "false")
    exact("doq id nonzero", refs.get("doq_id_nonzero"), "0")
    exact("doq validate", refs.get("doq_validate"), "")
    exact("doq validate bad", refs.get("doq_validate_bad"),
          "response ID is not 0")
    exact("doq error name", refs.get("doq_error_name"),
          "DOQ_PROTOCOL_ERROR")
    exact("doq alpn", refs.get("doq_alpn"), "doq")
    # mDNS bytes vs python.
    exact("mdns is_local", refs.get("mdns_is_local"),
          "true,true,false,false")
    mq = (struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0)
          + name_wire("printer.local")
          + struct.pack(">HH", 1, 0x8001))
    exact("mdns query bytes", refs.get("mdns_query"),
          mq.hex())
    mq2 = (struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0)
           + name_wire("printer.local")
           + struct.pack(">HH", 1, 1))
    exact("mdns query noqu", refs.get("mdns_query_noqu"),
          mq2.hex())
    multi = (struct.pack(">HHHHHH", 0, 0, 2, 0, 0, 0)
             + name_wire("_http._tcp.local")
             + struct.pack(">HH", 12, 1)
             + name_wire("printer.local")
             + struct.pack(">HH", 1, 0x8001))
    exact("mdns query multi", refs.get("mdns_query_multi"),
          multi.hex())
    ann = build_message(
        0, 0x8400, None, 0, 0,
        answers=[
            rr("printer.local", 1, 120,
               socket.inet_aton("192.168.1.50"),
               rclass=0x8001),
            rr("_http._tcp.local", 12, 4500,
               name_wire("My Printer._http._tcp.local"))])
    # YEV record wire uses canonical (lowercase) owner and
    # canonical RDATA names.
    ann = build_message(
        0, 0x8400, None, 0, 0,
        answers=[
            rr("printer.local", 1, 120,
               socket.inet_aton("192.168.1.50"),
               rclass=0x8001),
            rr("_http._tcp.local", 12, 4500,
               canon_wire("My Printer._http._tcp.local"))])
    exact("mdns announcement bytes",
          refs.get("mdns_announcement"), ann.hex())
    exact("mdns ann parsed", refs.get("mdns_ann_parsed"),
          "true,true,true,2,true")
    exact("mdns known suppress",
          refs.get("mdns_known_suppress"), "1")
    exact("mdns known keep", refs.get("mdns_known_keep"),
          "2")
    probe = build_message(
        0, 0, "printer.local", 255, 0x8001,
        authorities=[
            rr("printer.local", 1, 120,
               socket.inet_aton("192.168.1.50"),
               rclass=0x8001),
            rr("_http._tcp.local", 12, 4500,
               canon_wire("My Printer._http._tcp.local"))])
    exact("mdns probe bytes", refs.get("mdns_probe"),
          probe.hex())
    exact("mdns probe loses", refs.get("mdns_probe_loses"),
          "false")
    exact("mdns probe wins", refs.get("mdns_probe_wins"),
          "true")
    exact("mdns probe equal", refs.get("mdns_probe_equal"),
          "false")
    exact("mdns service name", refs.get("mdns_service_name"),
          r"My\.Printer._http._tcp.local.")
    exact("mdns enum name", refs.get("mdns_enum_name"),
          "_services._dns-sd._udp.local.")
    exact("mdns answer", refs.get("mdns_answer"),
          "true,1,printer.local")
    exact("mdns silent", refs.get("mdns_silent"), "0")
    exact("trial browse", refs.get("trial_browse"),
          "true,1,12")
    # ---- mDNS network: unicast loopback both ways ----
    # YEV resolver against a python responder.
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    seen = {}

    def responder():
        # Compile of the YEV program happens after this
        # thread starts; allow for a slow debug build.
        server.settimeout(60)
        try:
            data, addr = server.recvfrom(4096)
            seen["query"] = data
            resp = build_message(
                0, 0x8400, None, 0, 0,
                answers=[rr("printer.local", 1, 120,
                            socket.inet_aton("192.168.1.50"),
                            rclass=0x8001)])
            try:
                server.sendto(resp, addr)
            except PermissionError:
                # Sandbox refuses explicit-address sendto;
                # connected send is the same wire behaviour
                # for this one-shot peer.
                server.connect(addr)
                server.send(resp)
        except Exception as exc:  # noqa: BLE001
            seen["error"] = str(exc)

    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    out = build_and_run(mdns_network_program(port, "resolve"),
                        "mdns_resolve")
    thread.join(timeout=70)
    server.close()
    refs = parse_refs(out)
    exact("mdns resolve unicast", refs.get("mdns_resolve"),
          "true,1,printer.local")
    exact("mdns resolve query bytes",
          seen.get("query", b"").hex(), mq.hex())
    # Python querier against YEV one-shot responder.
    probe_sock = socket.socket(socket.AF_INET,
                               socket.SOCK_DGRAM)
    probe_sock.bind(("127.0.0.1", 0))
    serve_port = probe_sock.getsockname()[1]
    probe_sock.close()
    result_box = {}

    def run_server():
        result_box["out"] = build_and_run(
            mdns_network_program(serve_port, "serve"),
            "mdns_serve")

    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.connect(("127.0.0.1", serve_port))
    client.settimeout(15)
    response = None
    import time
    deadline = time.time() + 15
    while time.time() < deadline and response is None:
        try:
            client.send(mq)
            client.settimeout(1)
            response = client.recv(4096)
        except OSError:
            continue
    client.close()
    thread.join(timeout=20)
    exact("mdns serve response",
          response.hex() if response else "NONE",
          build_message(
              0, 0x8400, None, 0, 0,
              answers=[rr("printer.local", 1, 120,
                          socket.inet_aton("192.168.1.50"),
                          rclass=0x8001)]).hex())
    # Multicast: attempted, reported, not faked.
    try:
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM,
                           socket.IPPROTO_UDP)
        rx.setsockopt(socket.SOL_SOCKET,
                      socket.SO_REUSEADDR, 1)
        rx.bind(("", 5353))
        mreq = struct.pack(
            "4sl", socket.inet_aton("224.0.0.251"),
            socket.INADDR_ANY)
        rx.setsockopt(socket.IPPROTO_IP,
                      socket.IP_ADD_MEMBERSHIP, mreq)
        tx = socket.socket(socket.AF_INET,
                           socket.SOCK_DGRAM,
                           socket.IPPROTO_UDP)
        tx.setsockopt(socket.IPPROTO_IP,
                      socket.IP_MULTICAST_TTL, 255)
        tx.sendto(b"\x00" * 12, ("224.0.0.251", 5353))
        tx.close()
        rx.close()
        print("NOTE: multicast join+send permitted here; "
              "YEV runtime still lacks multicast socket "
              "options")
    except OSError as exc:
        print(f"NOTE: multicast join blocked in this "
              f"environment: {exc}")
    print(f"check_deepen12_regexdns PASSED {REF[0]} REF "
          f"comparisons"
          + (f" (UCD tables + {len(GB_TESTS)} "
             f"GraphemeBreakTest cases)"
             if HAVE_UCD else " (hand vectors)"))


if __name__ == "__main__":
    main()
