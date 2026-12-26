#!/usr/bin/env python3
"""Deepen wave 10, track 5: std remaining units, full-requirement audit.

Units: regex, dns, kv, sort. Target is the FULL requirement in
both spec documents (yev.text 20.2 / yev.collections 20.3 /
yev.net 20.7 resolveHost / yev.storage 20.11 KeyValueStore +
Cache, mobile 7.1-7.3) plus competitor parity (Python re /
bisect / dict / ipaddress, Rust regex / slice sort, Go slices,
dnspython presentation format). REF values printed by the YEV
program are compared against independent Python references;
dns is additionally tested against a real local TCP peer.
See docs/deepen10-std.md for the met/unmet enumeration.
"""
import bisect
import heapq
import ipaddress
import itertools
import os
import random
import re
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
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
REF_COUNT = [0]
rng = random.Random(20261225)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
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


def yev_ints(xs):
    return "[" + ", ".join(str(x) for x in xs) + "]"


def yev_strs(xs):
    return "[" + ", ".join(yev_str(x) for x in xs) + "]"


# ---------------------------------------------------------------- sort
SORT_LISTS = [
    [], [1], [2, 1], [5, 1, 5, 5, 2, 9, 5, 0, 5],
    [rng.randint(-50, 50) for _ in range(60)],
    [rng.randint(0, 3) for _ in range(80)],
    list(range(40, -1, -1)), list(range(40)),
    [7] * 30, [0, -1, 1, -9223372036854775808,
               9223372036854775807, 0],
]
SORT_STRINGS = [
    [], ["b", "a"], ["pear", "fig", "pear", "kiwi", "fig", ""],
    ["\u0633\u0644\u0627\u0645", "abc", "\u0633\u0644\u0627\u0645",
     "abd", "Z", "a"],
    ["".join(rng.choice("abcd") for _ in range(rng.randint(0, 5)))
     for _ in range(50)],
]

# ---------------------------------------------------------------- regex
# (pattern, text): leftmost-longest span and capture groups must
# equal Python re on these (chosen where the semantics agree).
REGEX_CASES = [
    (r"(\d{4})-(\d{2})-(\d{2})", "date 2026-12-25 end"),
    (r"(a)(b)?", "a"), (r"(a)(b)?", "ab"),
    (r"(a+)(a*)", "aaa"), (r"((a)(b))", "xabx"),
    (r"(?P<year>\d{4})-(?P<month>\d{2})", "2026-12"),
    (r"(?<year>\d{4})", "y2026"),
    (r"(ab)+", "ababab"), (r"(a|b)*abb", "ababb"),
    (r"x(y)z|w", "w"), (r"x(y)z|w", "xyz"),
    (r"\bword\b", "a word here"), (r"\Bend", "weekend"),
    (r"(?i)abc", "xxABCxx"), (r"(?i:a)b", "Ab"),
    (r"(?s)a.b", "a\nb"), (r"(?m)^b", "a\nb"),
    (r"(?m)a$", "a\nb"), (r"\Aabc", "abcdef"),
    (r"abc\z", "xabc"), (r"abc\Z", "xabc"),
    (r"[[:alpha:]]+", "123abc456"),
    (r"[[:digit:][:space:]]+", "ab 12 cd"),
    (r"[a-c[x-z]]+", "abxyzq"),
    (r"[\x41-\x43]+", "xABCABx"),
    (r"a{,3}", "aaa"), (r"a{2,}", "aaaa"),
    (r"(?:ab|cd)+", "abcdab"),
    (r"[^0-9]+", "123abc456"),
    (r"\w+@\w+", "mail a@b end"),
    (r"(?x)a b # note\n c", "abc"),
    (r"[\b]", "\x08"), (r"\x41B", "xABx"),
    (r"colou?r", "color"), (r"colou?r", "colour"),
    (r"(foo|foobar|fo)+", "foobarfoo"),
    (r"a+?", "aaa"),  # lazy = greedy under longest (declared);
    # Python span differs, handled specially below.
]
REGEX_LAZY_SPAN_DIFFERS = {len(REGEX_CASES) - 1}
# Leftmost-longest (YEV/POSIX) vs leftmost-first (Python):
# (foo|foobar|fo)+ consumes all of foobarfoo in YEV, only
# "foo" in Python. Declared semantics, asserted directly.
REGEX_LONGEST_DIFFERS = {35: "0,9,6,9"}
REGEX_INVALID = [
    r"a**", r"a*+", r"a{2}{3}", r"[\d-z]", r"[a-\d]", r"[z-a]",
    r"(abc", r"a{2,1}", r"\1", r"(?=a)b", r"(?!a)b",
    r"(?P<n>a)(?P<n>b)", r"^*", r"\b*", r"[[:foo:]]",
    r"(?q)a", "a\\", r"[a-", r"(?P<>a)", r"(?<1a>a)",
    r"\x4", r"\u12", r"a{1001}",
]
# Invalid in YEV by declared design, valid in Python.
REGEX_INVALID_YEV_ONLY = {r"a*+", r"[[:foo:]]", r"(?=a)b",
                          r"(?!a)b", r"a{1001}"}
REGEX_FINDALL = [
    (r"\d+", "a1 b22 c333"), (r"x*", "abxd"),
    (r"(\w)(\d)", "a1 b2"), (r",", ",a,,b,"),
]
REGEX_SPLIT = [
    (r",", ",a,,b,"), (r"x*", "axbxc"), (r"\s+", "a b  c"),
]
REGEX_REPLACE = [
    (r"(\w+)@(\w+)", "mail a@b and c@d", "$2@$1"),
    (r"(?P<first>\w+) (?P<last>\w+)", "John Smith",
     "${last}, ${first}"),
    (r"\d+", "a1 b22", "<$0>"), (r"x", "xax", "$$"),
    (r"(a)(b)?", "a ab", "[$1|$2]"),
]

# ---------------------------------------------------------------- kv
KV_OPS = [  # (op, key, value) applied to a dict model
    ("put", "name", "ibrahim"), ("put", "city", "cairo"),
    ("put", "name", "ibrahim2"), ("put", "empty", ""),
    ("put", "eq=key", "v=1\nline2"), ("put", "", "emptykey"),
    ("put", "arabic", "\u0633\u0644\u0627\u0645"),
    ("delete", "city", ""), ("put", "city", "giza"),
    ("pop", "empty", ""), ("put_if_absent", "name", "other"),
    ("put_if_absent", "new", "fresh"),
]

# ---------------------------------------------------------------- dns
def dns_name_wire(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def dns_rr(name_wire, rtype, ttl, rdata, rclass=1):
    return (name_wire + struct.pack(">HHIH", rtype, rclass, ttl,
                                    len(rdata)) + rdata)


def dns_message(qname, qtype, answers, authorities=(),
                additionals=(), rcode=0, flags=0x8180, qid=0x1234):
    header = struct.pack(">HHHHHH", qid, flags | rcode, 1,
                         len(answers), len(authorities),
                         len(additionals))
    question = dns_name_wire(qname) + struct.pack(">HH", qtype, 1)
    return header + question + b"".join(
        answers + list(authorities) + list(additionals))


PTR_Q = b"\xc0\x0c"  # compression pointer to the question name
DNS_WIRE_CASES = {}
DNS_WIRE_CASES["full"] = dns_message(
    "example.com", 1,
    [dns_rr(PTR_Q, 1, 300, socket.inet_aton("93.184.216.34")),
     dns_rr(PTR_Q, 28, 300,
            ipaddress.IPv6Address("2606:2800:220:1:248:1893:25c8:1946").packed),
     dns_rr(PTR_Q, 15, 300, struct.pack(">H", 10)
            + dns_name_wire("mail.example.com")),
     dns_rr(PTR_Q, 16, 60, b"\x05hello\x05world"),
     dns_rr(PTR_Q, 257, 60, b"\x00\x05issueexample.org"),
     ],
    authorities=[dns_rr(dns_name_wire("example.com"), 6, 3600,
                        dns_name_wire("ns1.example.com")
                        + dns_name_wire("hostmaster.example.com")
                        + struct.pack(">IIIII", 2026122501, 7200,
                                      3600, 1209600, 3600))],
    additionals=[dns_rr(b"\x00", 41, 0x00008000, b"",
                        rclass=1232)])
DNS_WIRE_CASES["mapped"] = dns_message(
    "v6.example", 28,
    [dns_rr(PTR_Q, 28, 60,
            ipaddress.IPv6Address("::ffff:1.2.3.4").packed),
     dns_rr(PTR_Q, 28, 60,
            ipaddress.IPv6Address("2001:db8::1").packed)])
DNS_WIRE_CASES["escaped"] = dns_message(
    "x.example", 1,
    [dns_rr(b"\x03a.b\x02x\x01\x00", 1, 60,
            socket.inet_aton("1.2.3.4"))])
# Malformed messages: YEV must report ok=false.
_long_labels = b"".join(bytes([n]) + b"a" * n
                        for n in (63, 63, 63, 62))
DNS_WIRE_CASES["toolong"] = (
    struct.pack(">HHHHHH", 1, 0x8180, 1, 0, 0, 0)
    + _long_labels + b"\x00" + struct.pack(">HH", 1, 1))
DNS_WIRE_CASES["cname_overrun"] = dns_message(
    "a.example", 5,
    [dns_rr(PTR_Q, 5, 60, b"\x05b\x02cd")])  # rdlen cuts the name
DNS_WIRE_CASES["srv_compressed"] = dns_message(
    "_sip._tcp.example", 33,
    [dns_rr(PTR_Q, 33, 60,
            struct.pack(">HHH", 10, 5, 5060) + PTR_Q)])
DNS_WIRE_CASES["ptr_loop"] = (
    struct.pack(">HHHHHH", 1, 0x8180, 1, 0, 0, 0)
    + b"\xc0\x0c" + struct.pack(">HH", 1, 1))
DNS_WIRE_CASES["srv_ok"] = dns_message(
    "_sip._tcp.example", 33,
    [dns_rr(PTR_Q, 33, 60, struct.pack(">HHH", 10, 5, 5060)
            + dns_name_wire("sip.example.com"))])


def build_program(kv_path):
    p = []
    for unit in ["sort", "regex", "kv", "dns"]:
        p.append(f'import "{ROOT}/std/{unit}.yev";')
    p.append(r'''
struct Checks { passed: Int, failed: Int }
fn check(c: &mut Checks, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else { c.failed = c.failed + 1; println("FAIL: " + name); }
}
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
fn join_strs(xs: &List<String>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += "|"; }
        out += xs[i].slice(0, xs[i].len());
        i = i + 1;
    }
    return out;
}
fn float_token(x: Float) -> String {
    if x != x { return "nan"; }
    if x > 0.0 && x * 2.0 == x { return "inf"; }
    if x < 0.0 && x * 2.0 == x { return "-inf"; }
    if x == 0.0 && (1.0 / x) < 0.0 { return "-0"; }
    return to_string(x);
}
fn join_floats(xs: &List<Float>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += float_token(xs[i]);
        i = i + 1;
    }
    return out;
}
fn copy_ints(xs: &List<Int>) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < xs.len() { out.push(xs[i]); i = i + 1; }
    return out;
}
fn copy_strs(xs: &List<String>) -> List<String> {
    var out: List<String> = [];
    var i = 0;
    while i < xs.len() {
        out.push(xs[i].slice(0, xs[i].len()));
        i = i + 1;
    }
    return out;
}
fn esc(s: &String) -> String {
    var out = "";
    var i = 0;
    while i < s.len() {
        if s.byte_at(i) == 10 { out += "\\n"; }
        else { out += s.slice(i, i + 1); }
        i = i + 1;
    }
    return out;
}
fn bytes_of(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        out += byte_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn hex_of(s: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        out += digits.slice(b >> 4, (b >> 4) + 1);
        out += digits.slice(b & 15, (b & 15) + 1);
        i = i + 1;
    }
    return out;
}
struct Item { name: String, score: Int }
''')
    p.append("fn main() -> Int {")
    p.append("    var c = Checks { passed: 0, failed: 0 };")

    # ---- sort ----
    for idx, xs in enumerate(SORT_LISTS):
        lit = yev_ints(xs)
        p.append(f"    if true {{ var xs: List<Int> = {lit};"
                 f" sort_ints(&mut xs);"
                 f" ref(&\"sort{idx}\", &join_ints(&xs)); }}")
        p.append(f"    if true {{ var xs: List<Int> = {lit};"
                 f" sort_ints_stable(&mut xs);"
                 f" ref(&\"sortstable{idx}\", &join_ints(&xs)); }}")
        p.append(f"    if true {{ var xs: List<Int> = {lit};"
                 f" sort_ints_desc(&mut xs);"
                 f" ref(&\"sortdesc{idx}\", &join_ints(&xs)); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" ref(&\"argsort{idx}\","
                 f" &join_ints(&sort_argsort_ints(&xs))); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" ref(&\"distinct{idx}\","
                 f" &join_ints(&sort_distinct_ints(&xs))); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" ref(&\"dedup{idx}\","
                 f" &join_ints(&dedup_ints(&xs))); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" ref(&\"small{idx}\","
                 f" &join_ints(&sort_smallest_n_ints(&xs, 3))); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" ref(&\"large{idx}\","
                 f" &join_ints(&sort_largest_n_ints(&xs, 3))); }}")
        p.append(f"    if true {{ let xs: List<Int> = {lit};"
                 f" match sort_median_int(&xs) {{"
                 f" Some(v) => ref(&\"median{idx}\", &to_string(v)),"
                 f" None => ref(&\"median{idx}\", &\"NONE\") }}; }}")
        for target in (0, 5, -50, 100):
            p.append(
                f"    if true {{ var xs: List<Int> = {lit};"
                f" sort_ints(&mut xs);"
                f" let r = sort_binary_search_int_result(&xs, {target});"
                f" ref(&\"bsearch{idx}_{target}\","
                f" &(to_string(r.found) + \",\" + to_string(r.index)"
                f" + \",\" + to_string(sort_lower_bound_int(&xs, {target}))"
                f" + \",\" + to_string(sort_upper_bound_int(&xs, {target}))"
                f" + \",\" + to_string(sort_count_in_sorted_int(&xs, {target})))); }}")
    for idx, xs in enumerate(SORT_STRINGS):
        lit = yev_strs(xs)
        p.append(f"    if true {{ var xs: List<String> = {lit};"
                 f" sort_strings_stable(&mut xs);"
                 f" ref(&\"ssort{idx}\", &join_strs(&xs)); }}")
        p.append(f"    if true {{ let xs: List<String> = {lit};"
                 f" ref(&\"sargsort{idx}\","
                 f" &join_ints(&sort_argsort_strings(&xs))); }}")
        p.append(f"    if true {{ let xs: List<String> = {lit};"
                 f" ref(&\"sdistinct{idx}\","
                 f" &join_strs(&sort_distinct_strings(&xs))); }}")
    p.append(r'''
    // float total order + desc NaN policy
    var fs: List<Float> = [1.0, 0.0 / 0.0, 0.0 - 1.0 / 0.0, 0.0,
        (0.0 - 1.0) * 0.0, 1.0 / 0.0, 0.0 - 2.5, 3.5];
    sort_floats_total(&mut fs);
    ref(&"float_total", &join_floats(&fs));
    check(&mut c, &"float is_sorted", is_sorted_floats(&fs));
    var fd: List<Float> = [1.0, 0.0 / 0.0, 3.0, 2.0];
    sort_floats_desc(&mut fd);
    ref(&"float_desc", &join_floats(&fd));
    let fr = sort_binary_search_float_result(&fs, (0.0 - 1.0) * 0.0);
    ref(&"float_bsearch_negzero",
        &(to_string(fr.found) + "," + to_string(fr.index)));
    // permutations next/prev over duplicates
    var perm: List<Int> = [1, 1, 2];
    var perm_out = join_ints(&perm);
    while sort_next_permutation_ints(&mut perm) {
        perm_out += ";" + join_ints(&perm);
    }
    ref(&"perm_next", &perm_out);
    var perm2: List<Int> = [2, 1, 1];
    var perm2_out = join_ints(&perm2);
    while sort_prev_permutation_ints(&mut perm2) {
        perm2_out += ";" + join_ints(&perm2);
    }
    ref(&"perm_prev", &perm2_out);
    // generic comparator sort (spec sorted<T>(by:))
    var items: List<Item> = [
        Item { name: "b", score: 10 },
        Item { name: "a", score: 10 },
        Item { name: "c", score: 30 },
        Item { name: "d", score: 20 }];
    sort_by(&mut items, |a: &Item, b: &Item| -> Int {
        if a.score != b.score { return b.score - a.score; }
        return string_compare(&a.name, &b.name);
    });
    var item_out = "";
    var ii = 0;
    while ii < items.len() {
        if ii > 0 { item_out += ","; }
        item_out += items[ii].name.slice(0, items[ii].name.len());
        ii = ii + 1;
    }
    ref(&"sort_by_items", &item_out);
    // sorted-list set ops for strings
    let sa: List<String> = ["a", "b", "b", "d"];
    let sb: List<String> = ["b", "c", "d", "d"];
    ref(&"smerge", &join_strs(&sort_merge_sorted_strings(&sa, &sb)));
    ref(&"sinter",
        &join_strs(&sort_intersection_sorted_strings(&sa, &sb)));
    ref(&"sunion", &join_strs(&sort_union_sorted_strings(&sa, &sb)));
    var rot: List<String> = ["a", "b", "c", "d"];
    sort_rotate_strings(&mut rot, 0 - 1);
    ref(&"srotate", &join_strs(&rot));
''')

    # ---- regex ----
    for idx, (pat, text) in enumerate(REGEX_CASES):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => {{
            match regex_captures(&re, &{yev_str(text)}) {{
                Some(caps) => ref(&"re{idx}", &join_ints(&caps)),
                None => ref(&"re{idx}", &"NONE")
            }};
            ref(&"regroups{idx}",
                &to_string(regex_group_count(&re)));
        }},
        None => ref(&"re{idx}", &"INVALID")
    }};""")
    for idx, pat in enumerate(REGEX_INVALID):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"rebad{idx}", &"VALID"),
        None => ref(&"rebad{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(REGEX_FINDALL):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"refind{idx}",
            &join_ints(&regex_find_all(&re, &{yev_str(text)}))),
        None => ref(&"refind{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(REGEX_SPLIT):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"resplit{idx}",
            &join_strs(&regex_split(&re, &{yev_str(text)}))),
        None => ref(&"resplit{idx}", &"INVALID")
    }};""")
    for idx, (pat, text, repl) in enumerate(REGEX_REPLACE):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"rerepl{idx}",
            &regex_replace_all(&re, &{yev_str(text)},
                               &{yev_str(repl)})),
        None => ref(&"rerepl{idx}", &"INVALID")
    }};""")
    p.append(r'''
    // declared leftmost-longest divergence from Python
    match regex_compile(&"a|ab") {
        Some(re) => {
            match regex_search(&re, &"ab") {
                Some(span) => {
                    let (s, e) = span;
                    check(&mut c, &"longest a|ab", s == 0 && e == 2);
                },
                None => check(&mut c, &"longest a|ab", false)
            };
        },
        None => check(&mut c, &"longest compile", false)
    };
    // catastrophic pattern stays linear
    match regex_compile(&"(a+)+$") {
        Some(re) => {
            var hard = "";
            var hi = 0;
            while hi < 40 { hard += "a"; hi = hi + 1; }
            hard += "b";
            match regex_search(&re, &hard) {
                Some(span) => check(&mut c, &"catastrophic", false),
                None => check(&mut c, &"catastrophic", true)
            };
        },
        None => check(&mut c, &"catastrophic compile", false)
    };
''')

    # ---- kv ----
    p.append(f'    let kv_path = {yev_str(kv_path)};')
    p.append('    write_file(&kv_path, &"");')
    for op, key, value in KV_OPS:
        if op == "put":
            p.append(f"    kv_put(&kv_path, &{yev_str(key)},"
                     f" &{yev_str(value)});")
        elif op == "delete":
            p.append(f"    kv_delete(&kv_path, &{yev_str(key)});")
        elif op == "pop":
            p.append(f"    kv_pop(&kv_path, &{yev_str(key)});")
        elif op == "put_if_absent":
            p.append(f"    kv_put_if_absent(&kv_path,"
                     f" &{yev_str(key)}, &{yev_str(value)});")
    p.append(r'''
    var entries_out = "";
    let entries = kv_entries(&kv_path);
    var ei = 0;
    while ei < entries.len() {
        if ei > 0 { entries_out += ";"; }
        entries_out += entries[ei].key.slice(
            0, entries[ei].key.len()) + "="
            + entries[ei].value.slice(0, entries[ei].value.len());
        ei = ei + 1;
    }
    ref(&"kv_entries", &esc(&entries_out));
    ref(&"kv_sorted_keys", &join_strs(&kv_sorted_keys(&kv_path)));
    ref(&"kv_count", &to_string(kv_count(&kv_path)));
    // overflow refusal (wave-10 defect: used to abort)
    kv_put(&kv_path, &"big", &"9223372036854775807");
    ref(&"kv_inc_overflow",
        &(to_string(kv_increment(&kv_path, &"big", 1)) + ":"
          + kv_get(&kv_path, &"big")));
    kv_put(&kv_path, &"huge", &"99999999999999999999999999");
    ref(&"kv_inc_huge",
        &(to_string(kv_increment(&kv_path, &"huge", 1)) + ":"
          + kv_get(&kv_path, &"huge")));
    match kv_increment_value(&kv_path, &"counter", 5) {
        Some(v) => ref(&"kv_counter", &to_string(v)),
        None => ref(&"kv_counter", &"NONE")
    };
    match kv_increment_value(&kv_path, &"counter", 0 - 2) {
        Some(v) => ref(&"kv_counter2", &to_string(v)),
        None => ref(&"kv_counter2", &"NONE")
    };
    // typed preferences
    kv_put_int(&kv_path, &"age", 42);
    kv_put_bool(&kv_path, &"dark", true);
    kv_put_float(&kv_path, &"ratio", 0.1);
    match kv_get_int(&kv_path, &"age") {
        Some(v) => ref(&"kv_int", &to_string(v)),
        None => ref(&"kv_int", &"NONE")
    };
    match kv_get_bool(&kv_path, &"dark") {
        Some(v) => ref(&"kv_bool", &to_string(v)),
        None => ref(&"kv_bool", &"NONE")
    };
    match kv_get_float(&kv_path, &"ratio") {
        Some(v) => ref(&"kv_float", &float_token(v)),
        None => ref(&"kv_float", &"NONE")
    };
    match kv_get_int(&kv_path, &"name") {
        Some(v) => ref(&"kv_int_bad", &to_string(v)),
        None => ref(&"kv_int_bad", &"NONE")
    };
    // batch + compact + clear
    var batch: List<KvPair> = [
        KvPair { key: "b1", value: "1" },
        KvPair { key: "b2", value: "2" },
        KvPair { key: "b1", value: "3" }];
    check(&mut c, &"kv_put_many", kv_put_many(&kv_path, &batch));
    ref(&"kv_batch_b1", &kv_get(&kv_path, &"b1"));
    let before_compact = kv_count(&kv_path);
    let compacted = kv_compact(&kv_path);
    ref(&"kv_compact",
        &(to_string(before_compact) + ":" + to_string(compacted)
          + ":" + to_string(kv_count(&kv_path))));
    ref(&"kv_compact_missing",
        &to_string(kv_compact(&"/nonexistent-dir-xyz/kv.db")));
    // KvCache LRU + TTL
    var cache = kv_cache_new(2);
    kv_cache_set(&mut cache, &"a", &"1", 100, 1000);
    kv_cache_set(&mut cache, &"b", &"2", 0, 1000);
    match kv_cache_get(&mut cache, &"a", 1050) {
        Some(v) => ref(&"cache_a", &v),
        None => ref(&"cache_a", &"NONE")
    };
    match kv_cache_get(&mut cache, &"a", 1100) {
        Some(v) => ref(&"cache_a_expired", &v),
        None => ref(&"cache_a_expired", &"NONE")
    };
    kv_cache_set(&mut cache, &"c", &"3", 0, 1100);
    kv_cache_set(&mut cache, &"d", &"4", 0, 1100);
    ref(&"cache_stats",
        &(to_string(kv_cache_len(&cache, 1100)) + ":"
          + to_string(cache.evictions) + ":"
          + to_string(cache.hits) + ":"
          + to_string(cache.misses)));
    match kv_cache_get(&mut cache, &"b", 1100) {
        Some(v) => ref(&"cache_b_evicted", &v),
        None => ref(&"cache_b_evicted", &"NONE")
    };
''')

    # ---- dns wire ----
    for name, wire in DNS_WIRE_CASES.items():
        p.append(f"""
    if true {{
        let msg = bytes_of(&{yev_ints(list(wire))});
        let parsed = dns_parse_message(&msg);
        ref(&"dns_{name}_ok", &to_string(parsed.ok));
        if parsed.ok {{
            ref(&"dns_{name}_q",
                &(parsed.question_name + ":" 
                  + to_string(parsed.question_type) + ":"
                  + to_string(parsed.rcode) + ":"
                  + to_string(parsed.edns_udp_size) + ":"
                  + to_string(parsed.edns_do)));
            var ans = "";
            var ai = 0;
            while ai < parsed.answers.len() {{
                if ai > 0 {{ ans += ";"; }}
                ans += parsed.answers[ai].name.slice(
                    0, parsed.answers[ai].name.len()) + " "
                    + dns_type_name(parsed.answers[ai].rtype)
                    + " " + to_string(parsed.answers[ai].ttl)
                    + " " + parsed.answers[ai].rdata.slice(
                        0, parsed.answers[ai].rdata.len());
                ai = ai + 1;
            }}
            ref(&"dns_{name}_answers", &ans);
            var auth = "";
            ai = 0;
            while ai < parsed.authorities.len() {{
                if ai > 0 {{ auth += ";"; }}
                auth += dns_type_name(
                    parsed.authorities[ai].rtype) + " "
                    + parsed.authorities[ai].rdata.slice(
                        0, parsed.authorities[ai].rdata.len());
                ai = ai + 1;
            }}
            ref(&"dns_{name}_auth", &auth);
        }}
    }}""")
    p.append(r'''
    ref(&"dns_query_hex", &hex_of(&dns_build_query_ex(
        0x1234, &"example.com", DNS_TYPE_A, true, true, 1232,
        true)));
    ref(&"dns_query_plain_hex", &hex_of(&dns_build_query(
        7, &"a.b.example", DNS_TYPE_AAAA)));
    ref(&"dns_reverse", &dns_reverse_name_ipv4(&"1.2.3.4"));
    ref(&"dns_reverse_bad", &dns_reverse_name_ipv4(&"999.1.1.1"));
    let resolv = "# comment\nnameserver 1.1.1.1\n"
        + "nameserver 8.8.8.8 # fallback\n"
        + "search example.com example.org\n"
        + "options ndots:2\n";
    ref(&"dns_resolv_servers",
        &join_strs(&dns_parse_resolv_conf(&resolv)));
    ref(&"dns_resolv_search",
        &join_strs(&dns_parse_resolv_search(&resolv)));
    // TTL cache
    var dcache = dns_cache_new();
    var addrs: List<String> = ["1.2.3.4", "5.6.7.8"];
    dns_cache_put(&mut dcache, &"Example.COM", DNS_TYPE_A,
                  &addrs, 60, 100000);
    match dns_cache_get(&dcache, &"example.com", DNS_TYPE_A,
                        130000) {
        Some(v) => ref(&"dns_cache_hit", &join_strs(&v)),
        None => ref(&"dns_cache_hit", &"NONE")
    };
    match dns_cache_get(&dcache, &"example.com", DNS_TYPE_A,
                        160000) {
        Some(v) => ref(&"dns_cache_expired", &join_strs(&v)),
        None => ref(&"dns_cache_expired", &"NONE")
    };
''')
    p.append('    println("CHECKS " + to_string(c.passed) + "/"'
             ' + to_string(c.passed + c.failed));')
    p.append('    if c.failed > 0 { return 1; }')
    p.append('    println("DEEPEN10 STD TEST PASSED");')
    p.append("    return 0;")
    p.append("}")
    return "\n".join(p)


def check_refs(refs):
    # sort
    for idx, xs in enumerate(SORT_LISTS):
        exact(f"sort{idx}", refs[f"sort{idx}"],
              ",".join(map(str, sorted(xs))))
        exact(f"sortstable{idx}", refs[f"sortstable{idx}"],
              ",".join(map(str, sorted(xs))))
        exact(f"sortdesc{idx}", refs[f"sortdesc{idx}"],
              ",".join(map(str, sorted(xs, reverse=True))))
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        exact(f"argsort{idx}", refs[f"argsort{idx}"],
              ",".join(map(str, order)))
        exact(f"distinct{idx}", refs[f"distinct{idx}"],
              ",".join(map(str, dict.fromkeys(xs))))
        exact(f"dedup{idx}", refs[f"dedup{idx}"],
              ",".join(map(str, sorted(set(xs)))))
        exact(f"small{idx}", refs[f"small{idx}"],
              ",".join(map(str, heapq.nsmallest(3, xs))))
        exact(f"large{idx}", refs[f"large{idx}"],
              ",".join(map(str, heapq.nlargest(3, xs))))
        exact(f"median{idx}",
              float(refs[f"median{idx}"]) if xs
              else refs[f"median{idx}"],
              float(statistics.median(xs)) if xs else "NONE")
        sxs = sorted(xs)
        for target in (0, 5, -50, 100):
            lo = bisect.bisect_left(sxs, target)
            hi = bisect.bisect_right(sxs, target)
            found = lo < len(sxs) and sxs[lo] == target
            exact(f"bsearch{idx}_{target}",
                  refs[f"bsearch{idx}_{target}"],
                  f"{str(found).lower()},{lo},{lo},{hi},{hi-lo}")
    for idx, xs in enumerate(SORT_STRINGS):
        # YEV string order is byte-wise UTF-8, which equals
        # Python codepoint order for valid UTF-8.
        exact(f"ssort{idx}", refs[f"ssort{idx}"],
              "|".join(sorted(xs)))
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        exact(f"sargsort{idx}", refs[f"sargsort{idx}"],
              ",".join(map(str, order)))
        exact(f"sdistinct{idx}", refs[f"sdistinct{idx}"],
              "|".join(dict.fromkeys(xs)))
    # Closure15: 0.0/0.0 is a negative NaN (x86 indefinite
    # QNaN); full totalOrder via float_bits puts it first.
    exact("float_total", refs["float_total"],
          "nan,-inf,-2.5,-0,0,1,3.5,inf")
    exact("float_desc", refs["float_desc"], "3,2,1,nan")
    exact("float_bsearch_negzero", refs["float_bsearch_negzero"],
          "true,3")
    perms = sorted(set(itertools.permutations([1, 1, 2])))
    exact("perm_next", refs["perm_next"],
          ";".join(",".join(map(str, q)) for q in perms))
    exact("perm_prev", refs["perm_prev"],
          ";".join(",".join(map(str, q))
                   for q in reversed(perms)))
    exact("sort_by_items", refs["sort_by_items"], "c,d,a,b")
    exact("smerge", refs["smerge"], "a|b|b|b|c|d|d|d")
    exact("sinter", refs["sinter"], "b|d")
    exact("sunion", refs["sunion"], "a|b|c|d")
    exact("srotate", refs["srotate"], "d|a|b|c")

    # regex
    for idx, (pat, text) in enumerate(REGEX_CASES):
        # Python has no (?<name>) form; translate for reference.
        py_pat = re.sub(r"\(\?<([A-Za-z_]\w*)>", r"(?P<\1>", pat)
        py_pat = py_pat.replace(r"\z", r"\Z")
        # POSIX classes are Rust/Go, not Python: expand.
        py_pat = py_pat.replace("[[:alpha:]]", "[A-Za-z]")
        py_pat = py_pat.replace("[:digit:]", "0-9")
        py_pat = py_pat.replace("[:space:]", r"\s")
        # Nested-class union is Rust/Java, not Python.
        py_pat = py_pat.replace("[a-c[x-z]]", "[a-cx-z]")
        m = re.search(py_pat, text)
        exact(f"regroups{idx}", refs[f"regroups{idx}"],
              str(re.compile(py_pat).groups))
        if idx in REGEX_LONGEST_DIFFERS:
            exact(f"re{idx}", refs[f"re{idx}"],
                  REGEX_LONGEST_DIFFERS[idx])
            continue
        if idx in REGEX_LAZY_SPAN_DIFFERS:
            # Declared: lazy = greedy under leftmost-longest.
            exact(f"re{idx}", refs[f"re{idx}"], "0,3")
            continue
        if m is None:
            exact(f"re{idx}", refs[f"re{idx}"], "NONE")
        else:
            spans = [m.span(0)] + [m.span(g + 1)
                                    for g in range(m.re.groups)]
            flat = []
            for a, b in spans:
                flat += [a, b]
            exact(f"re{idx}", refs[f"re{idx}"],
                  ",".join(map(str, flat)))
    for idx, pat in enumerate(REGEX_INVALID):
        exact(f"rebad{idx}", refs[f"rebad{idx}"], "INVALID")
        if pat not in REGEX_INVALID_YEV_ONLY:
            try:
                re.compile(pat)
                print(f"reference unexpectedly accepts {pat!r}")
                sys.exit(1)
            except re.error:
                REF_COUNT[0] += 1
    for idx, (pat, text) in enumerate(REGEX_FINDALL):
        flat = []
        for m in re.finditer(pat, text):
            flat += [m.start(), m.end()]
        exact(f"refind{idx}", refs[f"refind{idx}"],
              ",".join(map(str, flat)))
    for idx, (pat, text) in enumerate(REGEX_SPLIT):
        # Python re.split includes capture groups; YEV split
        # does not (declared). Compare on group-free patterns.
        exact(f"resplit{idx}", refs[f"resplit{idx}"],
              "|".join(re.split(pat, text)))
    for idx, (pat, text, repl) in enumerate(REGEX_REPLACE):
        py_repl = re.sub(r"\$(\d+)", r"\\g<\1>",
                         repl.replace("$&", r"\g<0>")
                         .replace("$$", "$"))
        py_repl = re.sub(r"\$\{(\w+)\}", r"\\g<\1>", py_repl)
        exact(f"rerepl{idx}", refs[f"rerepl{idx}"],
              re.sub(pat, py_repl, text))

    # kv dict model
    model = {}
    for op, key, value in KV_OPS:
        if op == "put":
            model[key] = value
        elif op == "delete":
            model.pop(key, None)
        elif op == "pop":
            model.pop(key, None)
        elif op == "put_if_absent":
            model.setdefault(key, value)
    exact("kv_entries", refs["kv_entries"],
          ";".join(f"{k}={v}" for k, v in model.items())
          .replace("\n", "\\n"))
    exact("kv_sorted_keys", refs["kv_sorted_keys"],
          "|".join(sorted(model)))
    exact("kv_count", refs["kv_count"], str(len(model)))
    exact("kv_inc_overflow", refs["kv_inc_overflow"],
          "false:9223372036854775807")
    exact("kv_inc_huge", refs["kv_inc_huge"],
          "false:99999999999999999999999999")
    exact("kv_counter", refs["kv_counter"], "5")
    exact("kv_counter2", refs["kv_counter2"], "3")
    exact("kv_int", refs["kv_int"], "42")
    exact("kv_bool", refs["kv_bool"], "true")
    exact("kv_float", refs["kv_float"], "0.1")
    exact("kv_int_bad", refs["kv_int_bad"], "NONE")
    exact("kv_batch_b1", refs["kv_batch_b1"], "3")
    before, compacted, after = refs["kv_compact"].split(":")
    exact("kv_compact_counts", (before == compacted == after),
          True)
    exact("kv_compact_missing", refs["kv_compact_missing"], "-1")
    exact("cache_a", refs["cache_a"], "1")
    exact("cache_a_expired", refs["cache_a_expired"], "NONE")
    exact("cache_stats", refs["cache_stats"], "2:1:1:1")
    exact("cache_b_evicted", refs["cache_b_evicted"], "NONE")

    # dns wire
    exact("dns_full_ok", refs["dns_full_ok"], "true")
    exact("dns_full_q", refs["dns_full_q"],
          "example.com:1:0:1232:true")
    exact("dns_full_answers", refs["dns_full_answers"],
          "example.com A 300 93.184.216.34;"
          "example.com AAAA 300 "
          "2606:2800:220:1:248:1893:25c8:1946;"
          "example.com MX 300 mail.example.com;"
          "example.com TXT 60 helloworld;"
          'example.com CAA 60 0 issue "example.org"')
    exact("dns_full_auth", refs["dns_full_auth"],
          "SOA ns1.example.com hostmaster.example.com "
          "2026122501 7200 3600 1209600 3600")
    exact("dns_mapped_answers", refs["dns_mapped_answers"],
          "v6.example AAAA 60 ::ffff:1.2.3.4;"
          "v6.example AAAA 60 2001:db8::1")
    exact("dns_escaped_answers", refs["dns_escaped_answers"],
          r"a\.b.x\001 A 60 1.2.3.4")
    for bad in ("toolong", "cname_overrun", "srv_compressed",
                "ptr_loop"):
        exact(f"dns_{bad}_ok", refs[f"dns_{bad}_ok"], "false")
    exact("dns_srv_ok_answers", refs["dns_srv_ok_answers"],
          "_sip._tcp.example SRV 60 10 5 5060 sip.example.com")
    # query bytes vs independently built expectation
    opt = (b"\x00" + struct.pack(">HHIH", 41, 1232, 0x8000, 0))
    want_q = (struct.pack(">HHHHHH", 0x1234, 0x0110, 1, 0, 0, 1)
              + dns_name_wire("example.com")
              + struct.pack(">HH", 1, 1) + opt)
    exact("dns_query_hex", refs["dns_query_hex"], want_q.hex())
    want_plain = (struct.pack(">HHHHHH", 7, 0x0100, 1, 0, 0, 0)
                  + dns_name_wire("a.b.example")
                  + struct.pack(">HH", 28, 1))
    exact("dns_query_plain_hex", refs["dns_query_plain_hex"],
          want_plain.hex())
    exact("dns_reverse", refs["dns_reverse"],
          ipaddress.ip_address("1.2.3.4").reverse_pointer)
    exact("dns_reverse_bad", refs["dns_reverse_bad"], "")
    exact("dns_resolv_servers", refs["dns_resolv_servers"],
          "1.1.1.1|8.8.8.8")
    exact("dns_resolv_search", refs["dns_resolv_search"],
          "example.com|example.org")
    exact("dns_cache_hit", refs["dns_cache_hit"], "1.2.3.4|5.6.7.8")
    exact("dns_cache_expired", refs["dns_cache_expired"], "NONE")


def dns_peer(port_holder, ready):
    """Real local DNS-over-TCP peer for the socket trial."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    srv.settimeout(30)
    port_holder.append(srv.getsockname()[1])
    ready.set()
    try:
        while True:
            conn, _ = srv.accept()
            with conn:
                raw = b""
                while len(raw) < 2:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    raw += chunk
                if len(raw) < 2:
                    continue
                (qlen,) = struct.unpack(">H", raw[:2])
                while len(raw) < 2 + qlen:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    raw += chunk
                query = raw[2:2 + qlen]
                qid = struct.unpack(">H", query[:2])[0]
                # decode qname
                labels = []
                pos = 12
                while query[pos] != 0:
                    ln = query[pos]
                    labels.append(query[pos + 1:pos + 1 + ln]
                                  .decode())
                    pos += 1 + ln
                qname = ".".join(labels)
                qtype = struct.unpack(">H", query[pos + 1:pos + 3])[0]
                if qname == "good.example":
                    resp = dns_message(
                        qname, qtype,
                        [dns_rr(PTR_Q, 1, 60,
                                socket.inet_aton("1.2.3.4"))],
                        qid=qid)
                elif qname == "alias.example":
                    resp = dns_message(
                        qname, qtype,
                        [dns_rr(PTR_Q, 5, 60,
                                dns_name_wire("good.example"))],
                        qid=qid)
                elif qname == "nx.example":
                    resp = dns_message(qname, qtype, [], rcode=3,
                                       qid=qid)
                elif qname == "mismatch.example":
                    resp = dns_message(
                        "other.example", qtype,
                        [dns_rr(PTR_Q, 1, 60,
                                socket.inet_aton("9.9.9.9"))],
                        qid=qid)
                elif qname == "badid.example":
                    resp = dns_message(
                        qname, qtype,
                        [dns_rr(PTR_Q, 1, 60,
                                socket.inet_aton("9.9.9.9"))],
                        qid=(qid + 1) & 0xFFFF)
                else:
                    resp = dns_message(qname, qtype, [], rcode=3,
                                       qid=qid)
                conn.sendall(struct.pack(">H", len(resp)) + resp)
    except (socket.timeout, OSError):
        pass
    finally:
        srv.close()


def socket_trial(port):
    src = f'''
import "{ROOT}/std/dns.yev";
fn main() -> Int {{
    let good = dns_resolve(&"127.0.0.1", {port},
                           &"good.example", DNS_TYPE_A, 4242);
    println("REF sock_good=" + to_string(good.ok) + ":"
        + dns_first_a(&good) + ":" + to_string(good.rcode));
    let chase = dns_resolve_a_chase(&"127.0.0.1", {port},
                                    &"alias.example");
    var out = "";
    var i = 0;
    while i < chase.len() {{
        if i > 0 {{ out += ","; }}
        out += chase[i].slice(0, chase[i].len());
        i = i + 1;
    }}
    println("REF sock_chase=" + out);
    let nx = dns_resolve(&"127.0.0.1", {port},
                         &"nx.example", DNS_TYPE_A, 4243);
    println("REF sock_nx=" + to_string(nx.ok) + ":"
        + dns_rcode_name(nx.rcode));
    let mismatch = dns_resolve(&"127.0.0.1", {port},
        &"mismatch.example", DNS_TYPE_A, 4244);
    println("REF sock_mismatch=" + to_string(mismatch.ok)
        + ":" + mismatch.error);
    let badid = dns_resolve(&"127.0.0.1", {port},
        &"badid.example", DNS_TYPE_A, 4245);
    println("REF sock_badid=" + to_string(badid.ok)
        + ":" + badid.error);
    return 0;
}}
'''
    return src


def developer_trial(kv_path):
    """Outside-developer trial: one small program per unit,
    written the way a new YEV user would write it."""
    return f'''
import "{ROOT}/std/regex.yev";
import "{ROOT}/std/sort.yev";
import "{ROOT}/std/kv.yev";
import "{ROOT}/std/dns.yev";

fn main() -> Int {{
    // regex: parse a log line with named captures
    let log = "2026-12-25 ERROR disk full on /dev/sda";
    match regex_compile(
        &"^(?P<date>\\\\d{{4}}-\\\\d{{2}}-\\\\d{{2}}) (?P<level>\\\\w+) (?P<msg>.*)$") {{
        Some(re) => {{
            match regex_capture_strings(&re, &log) {{
                Some(g) => println("TRIAL log=" + g[1].slice(0, g[1].len())
                    + "|" + g[2].slice(0, g[2].len())
                    + "|" + g[3].slice(0, g[3].len())),
                None => println("TRIAL log=NOMATCH")
            }};
        }},
        None => println("TRIAL log=INVALID")
    }};
    // sort: leaderboard by score, name tiebreak
    var names: List<String> = ["sara", "omar", "lina", "omar2"];
    var scores: List<Int> = [90, 75, 90, 75];
    sort_pairs_by_key(&mut scores, &mut names);
    println("TRIAL board=" + names[3].slice(0, names[3].len())
        + ":" + to_string(scores[3]));
    // kv: preferences round-trip + counter
    let path = {yev_str(kv_path)};
    write_file(&path, &"");
    kv_put_bool(&path, &"dark_mode", true);
    kv_put_int(&path, &"font_size", 14);
    kv_increment(&path, &"launches", 1);
    kv_increment(&path, &"launches", 1);
    match kv_get_bool(&path, &"dark_mode") {{
        Some(v) => println("TRIAL prefs=" + to_string(v) + ":"
            + kv_get(&path, &"font_size") + ":"
            + kv_get(&path, &"launches")),
        None => println("TRIAL prefs=NONE")
    }};
    // dns: build a query and parse a canned answer offline
    let query = dns_build_query_ex(1, &"example.com",
                                   DNS_TYPE_A, true, false,
                                   1232, false);
    let parsed_q = dns_parse_message(&query);
    println("TRIAL dns=" + parsed_q.question_name + ":"
        + to_string(parsed_q.edns_udp_size));
    return 0;
}}
'''


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        src = build_program(str(td / "kv.db"))
        src_path = td / "probe.yev"
        exe = td / "probe"
        src_path.write_text(src, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
        assert "DEEPEN10 STD TEST PASSED" in out, out[-3000:]
        refs = parse_refs(out)
        check_refs(refs)

        # real-socket DNS peer
        port_holder = []
        ready = threading.Event()
        thread = threading.Thread(
            target=dns_peer, args=(port_holder, ready),
            daemon=True)
        thread.start()
        assert ready.wait(10), "dns peer did not start"
        sock_src = td / "sock.yev"
        sock_exe = td / "sock"
        sock_src.write_text(socket_trial(port_holder[0]),
                            encoding="utf-8")
        run([str(YEVC), "build", str(sock_src), "-o",
             str(sock_exe)], cwd=ROOT)
        sock_out = run([str(sock_exe)], cwd=ROOT)
        srefs = parse_refs(sock_out)
        exact("sock_good", srefs["sock_good"], "true:1.2.3.4:0")
        exact("sock_chase", srefs["sock_chase"], "1.2.3.4")
        exact("sock_nx", srefs["sock_nx"], "true:NXDOMAIN")
        exact("sock_mismatch", srefs["sock_mismatch"],
              "false:response question mismatch")
        exact("sock_badid", srefs["sock_badid"],
              "false:response id mismatch")

        # outside-developer trial
        trial_src = td / "trial.yev"
        trial_exe = td / "trial"
        trial_src.write_text(
            developer_trial(str(td / "prefs.db")),
            encoding="utf-8")
        run([str(YEVC), "build", str(trial_src), "-o",
             str(trial_exe)], cwd=ROOT)
        trial_out = run([str(trial_exe)], cwd=ROOT)
        for want in ("TRIAL log=2026-12-25|ERROR|disk full on "
                     "/dev/sda",
                     "TRIAL board=lina:90",
                     "TRIAL prefs=true:14:2",
                     "TRIAL dns=example.com:1232"):
            exact(f"trial {want[:20]}", want in trial_out, True)
    print(f"check_deepen10_std PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
