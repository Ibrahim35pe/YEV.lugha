#!/usr/bin/env python3
"""Deepen wave 8, track 5: std core completion audit check.

Audits collections / text / datetime / json / http against
competitor-parity criteria (Python / Rust / Go developer
expectations), probing edge cases and verifying REF values
against independent Python references:

- datetime calendar math vs Python datetime/calendar/email.utils
- JSON number parse/format vs Python float/repr (correctly
  rounded, shortest round-trip), invalid documents vs json
- text unicode handling vs Python str methods
- collections algorithms vs Python set/deque/Counter/bisect and
  an LRU model
- http parsing vs RFC examples, http.HTTPStatus phrases,
  urllib.parse form encoding
- an outside-developer trial program using all five units
  together (HTTP request -> JSON body -> collections -> text ->
  datetime log line)
"""
import calendar
import datetime
import email.utils
import json
import os
import random
import subprocess
import sys
import tempfile
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlencode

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


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-4000:])
        print(r.stderr[-4000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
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


def sig_digits(text):
    """Significant digits + decimal exponent of a float literal,
    notation-independent (for shortest-form comparison)."""
    d = Decimal(text)
    if d == 0:
        return ("0", 0)
    sign, digits, exp = d.as_tuple()
    digs = "".join(map(str, digits)).rstrip("0") or "0"
    return (digs, exp + len(digits) - 1)


# ---------------- generated data ----------------
rng = random.Random(20261225)
DT_DATES = [(1970, 1, 1), (2000, 2, 29), (1900, 3, 1), (1, 1, 1),
            (9999, 12, 31), (2024, 2, 29), (2026, 12, 25),
            (1582, 10, 15), (4, 2, 29), (100, 3, 1), (400, 2, 29)]
for _ in range(120):
    y = rng.randint(1, 9999)
    m = rng.randint(1, 12)
    d = rng.randint(1, calendar.monthrange(y, m)[1])
    DT_DATES.append((y, m, d))

DT_PARSE = [
    "2026-12-25T10:00:00Z", "2026-12-25t10:00:00z",
    "2026-12-25 10:00", "2026-12-25", "2026-12-25T10:00:00+05:30",
    "2026-12-25T10:00:00+05:30:15", "2026-12-25T10:00:00-0330",
    "2026-12-25T10:00:00+05", "2026-12-25T10:00:00.123456Z",
    "2024-02-29T23:59:59.999Z", "1969-12-31T23:59:59Z",
    "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z",
]
DT_PARSE_BAD = [
    "2026-02-30", "2026-13-01", "2026-12-25T24:00:00",
    "2026-12-25T10:60:00", "2026-12-25Z", "2026/12/25",
    "2026-12-25T10:00:00+24:00", "2026-12-25T10:00:00. ",
    "garbage", "2026-12-25T10:00:00ZZ", "2026-12-5",
]
RFC2822 = [
    "Fri, 25 Dec 2026 02:21:22 GMT",
    "25 Dec 2026 02:21:22 +0530",
    "Thu, 01 Jan 1970 00:00:00 GMT",
    "Wed, 01 Jan 69 00:00:00 EST",
    "Sat, 01 Jan 49 12:00:00 PST",
    "01 Jan 2026 00:00 UT",
    "Fri, 25 Dec 2026 02:21:22 (comment) GMT",
    "fri, 25 dec 2026 02:21:22 gmt",
]
FLOAT_TEXTS = [
    "0.1", "0.3", "1.1", "2.675", "3.141592653589793",
    "0.30000000000000004", "1.23456789012345",
    "123456789.123456789", "1e22", "1e23", "6.02e23", "1.5e300",
    "5e-324", "2.5e-324", "2.4703282292062327e-324",
    "2.2250738585072014e-308", "1.7976931348623157e308",
    "9007199254740993", "0.5", "2", "100", "0.0001", "0.00001",
    "1234567890123456", "1e15", "1e16", "123.456e-7",
    "0." + "0" * 319 + "1e400",
]
for _ in range(200):
    FLOAT_TEXTS.append(repr(rng.uniform(-1e6, 1e6)))
    FLOAT_TEXTS.append(repr(rng.uniform(-1, 1) * 10 ** rng.randint(-300, 300)))
JSON_DOCS = [
    '{"a":[1,2.5,"x",true,null],"b":{"c":"é\\u0041\\ud83d\\ude00"}}',
    '[0.1,0.3,1e22,5e-324,1.7976931348623157e308,-0]',
    '"\\u0000\\u001f\\b\\f\\n\\r\\t\\/\\\\\\""',
    '[[[[[[[[[[1]]]]]]]]]]', '{"":""}', '123456789012345678901234567890',
    '{"n":0.123456789012345678}', '[true,false,null]', '"سلام"',
]
JSON_BAD = [
    '{"a":}', '[1,]', "{'a':1}", '{"a":1} trailing', '01', '+1',
    '.5', '1.', '1e', '"unterminated', '"bad\\xescape"',
    '"raw\tcontrol"', 'tru', '[1 2]', '{"a" 1}', '1e400',
    '"\\ud800"', '"\\udc00"', '"\\ud800\\u0041"', '', '   ',
    '{"dup":1,"dup":2}',
    '[' * 250 + ']' * 250,
]
TEXT_TRIM = ["  hi  ", "\x0b\x0chi\x0b\x0c", "\u00a0hi\u2003",
             "\u3000hi\u202f", "\t\r\n hi \n", "hi", "   ",
             "\u0085hi\u1680"]
TEXT_UPPER = ["straße", "café", "αβγ άέή", "привет ё", "ÿþø",
              "āăąć", "ıi", "œuvre", "hello"]
TEXT_LOWER = ["STRASSE", "CAFÉ", "ΑΒΓ ΆΈΉ", "ПРИВЕТ Ё", "ŸÞØ",
              "ĀĂĄĆ", "ŒUVRE", "HELLO"]
LEV_PAIRS = [("kitten", "sitting"), ("سلام", "سلا"), ("é", "e"),
             ("flaw", "lawn"), ("", "abc"), ("abc", "abc"),
             ("متجر", "متاجر"), ("gumbo", "gambol")]
HTTP_STATUS_CODES = [100, 101, 103, 200, 201, 204, 206, 226, 301,
                     303, 307, 308, 400, 401, 403, 404, 405, 409,
                     413, 414, 416, 418, 422, 429, 431, 451, 500,
                     501, 502, 503, 504, 505, 511, 599, 99]
# RFC 9110 phrases where Python's table still has the old names.
STATUS_OVERRIDES = {413: "Content Too Large", 414: "URI Too Long",
                    416: "Range Not Satisfiable",
                    422: "Unprocessable Content", 418: "I'm a teapot", 599: "Status",
                    99: "Status"}
RANGE_CASES = [("bytes=0-99", 1000), ("bytes=500-", 1000),
               ("bytes=-100", 1000), ("bytes=0-9999", 1000),
               ("bytes=1000-", 1000), ("bytes=-0", 1000),
               ("bytes=200-100", 1000), ("bytes=0-1,5-6", 1000),
               ("items=0-1", 1000), ("bytes=-2000", 1000),
               ("bytes=0-", 0), ("bytes=abc-def", 1000)]
ACCEPT_CASES = [
    ("text/html, application/json;q=0.9, */*;q=0.1", "text/html"),
    ("text/html, application/json;q=0.9, */*;q=0.1", "application/json"),
    ("text/html, application/json;q=0.9, */*;q=0.1", "image/png"),
    ("text/*;q=0.5, text/html;q=0.8", "text/html"),
    ("text/*;q=0.5, text/html;q=0.8", "text/plain"),
    ("*/*;q=0", "text/html"),
    ("", "text/html"),
    ("application/json", "text/html"),
]


def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def build_yev_program():
    p = []
    for unit in ["collections", "text", "datetime", "json", "http"]:
        p.append(f'import "{ROOT}/std/{unit}.yev";')
    p.append("""
struct Checks { passed: Int, failed: Int }
fn check(c: &mut Checks, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else { c.failed = c.failed + 1; println("FAIL: " + name); }
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn ref_escaped(name: &String, value: &String) -> Unit {
    let flat = replace(&replace(value, &"\\\\", &"\\\\\\\\"), &"\\n", &"\\\\n");
    ref(name, &replace(&flat, &"\\r", &"\\\\r"));
}
fn ref_int(name: &String, value: Int) -> Unit {
    print("REF " + name + "=");
    println(value);
}
fn opt_int_text(o: Option<Int>) -> String {
    return match o { Some(v) => int_to_string(v), None => "NONE" };
}
fn opt_str_text(o: Option<String>) -> String {
    return match o { Some(v) => v, None => "NONE" };
}
fn join_ints(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += int_to_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn join_strs(xs: &List<String>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += xs[i].slice(0, xs[i].len());
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
""")
    # ---- datetime dates ----
    for i, (y, m, d) in enumerate(DT_DATES):
        p.append(f"""
    if true {{ let dt = DateTime {{ year: {y}, month: {m}, day: {d},
        hour: 0, minute: 0, second: 0, millisecond: 0 }};
      let (iy, iw, iwd) = dt_iso_week_date(&dt);
      ref(&"dt_{i}", &(dt_format_date(&dt) + "|" + int_to_string(dt_day_of_week(&dt))
        + "|" + int_to_string(dt_to_ordinal(&dt)) + "|" + int_to_string(iy)
        + "-" + int_to_string(iw) + "-" + int_to_string(iwd)
        + "|" + int_to_string(dt_day_of_year(&dt))
        + "|" + int_to_string(dt_iso_weeks_in_year({y}))));
      check(&mut c, &"ordinal roundtrip {i}",
        dt_format_date(&dt_from_ordinal(dt_to_ordinal(&dt))) == dt_format_date(&dt));
    }}""")
    for i, s in enumerate(DT_PARSE):
        p.append(f"""
    match dt_parse_iso(&{yev_str(s)}) {{
        Some(dt) => ref_int(&"dtp_{i}", dt_to_unix_ms(&dt)),
        None => ref(&"dtp_{i}", &"NONE")
    }};""")
    for i, s in enumerate(DT_PARSE_BAD):
        p.append(f"""
    match dt_parse_iso(&{yev_str(s)}) {{
        Some(dt) => ref(&"dtb_{i}", &"SOME"),
        None => ref(&"dtb_{i}", &"NONE")
    }};""")
    for i, s in enumerate(RFC2822):
        p.append(f"""
    match dt_parse_rfc2822(&{yev_str(s)}) {{
        Some(dt) => ref_int(&"rfc_{i}", dt_to_unix_ms(&dt)),
        None => ref(&"rfc_{i}", &"NONE")
    }};""")
    p.append("""
    // add_months clamp + business days + age + strftime + duration
    ref(&"addm_0", &dt_format_date(&dt_add_months(
        &DateTime { year: 2024, month: 1, day: 31, hour: 0, minute: 0, second: 0, millisecond: 0 }, 1)));
    ref(&"biz_0", &dt_format_date(&dt_add_business_days(
        &DateTime { year: 2026, month: 12, day: 25, hour: 0, minute: 0, second: 0, millisecond: 0 }, 3)));
    ref(&"biz_1", &dt_format_date(&dt_add_business_days(
        &DateTime { year: 2026, month: 12, day: 25, hour: 0, minute: 0, second: 0, millisecond: 0 }, 0 - 3)));
    ref_int(&"biz_between", dt_business_days_between(
        &DateTime { year: 2026, month: 12, day: 1, hour: 0, minute: 0, second: 0, millisecond: 0 },
        &DateTime { year: 2027, month: 1, day: 1, hour: 0, minute: 0, second: 0, millisecond: 0 }));
    ref_int(&"age_0", dt_age_years(
        &DateTime { year: 2000, month: 2, day: 29, hour: 0, minute: 0, second: 0, millisecond: 0 },
        &DateTime { year: 2023, month: 2, day: 28, hour: 0, minute: 0, second: 0, millisecond: 0 }));
    ref_int(&"age_1", dt_age_years(
        &DateTime { year: 2020, month: 6, day: 15, hour: 0, minute: 0, second: 0, millisecond: 0 },
        &DateTime { year: 2019, month: 6, day: 14, hour: 0, minute: 0, second: 0, millisecond: 0 }));
    ref(&"strftime_0", &dt_strftime(
        &DateTime { year: 2026, month: 12, day: 25, hour: 13, minute: 5, second: 9, millisecond: 42 },
        &"%Y-%m-%d %H:%M:%S %A %B %j %I %p %f %z %Z %%"));
    ref(&"dur_0", &dt_format_duration_ms(90061001));
    ref(&"dur_1", &dt_format_duration_ms(0 - 3723004));
    ref(&"dur_2", &opt_int_text(dt_parse_duration_ms(&"P1DT2H3M4.500S")));
    ref(&"dur_3", &opt_int_text(dt_parse_duration_ms(&"P2W")));
    ref(&"dur_4", &opt_int_text(dt_parse_duration_ms(&"-PT0,5S")));
    ref(&"dur_5", &opt_int_text(dt_parse_duration_ms(&"P1Y")));
    ref(&"dur_6", &opt_int_text(dt_parse_duration_ms(&"PT")));
    ref(&"eom_0", &dt_format_iso(&dt_end_of_month(
        &DateTime { year: 2024, month: 2, day: 3, hour: 0, minute: 0, second: 0, millisecond: 0 })));
""")
    # ---- floats ----
    for i, s in enumerate(FLOAT_TEXTS):
        p.append(f"""
    match parse_float(&{yev_str(s)}) {{
        Some(v) => ref(&"flt_{i}", &float_to_string_exact(v)),
        None => ref(&"flt_{i}", &"NONE")
    }};""")
    p.append("""
    // Random-ish roundtrip: exact format then parse is identity.
    var seed = 123456789;
    var rt_ok = 0;
    var rt_total = 0;
    var ri = 0;
    while ri < 2000 {
        seed = (seed * 1103515245 + 12345) % 2147483648;
        let mant = toFloat(seed) / 2147483648.0 - 0.5;
        seed = (seed * 1103515245 + 12345) % 2147483648;
        var v = mant;
        var e = seed % 600 - 300;
        while e > 0 { v = v * 10.0; e = e - 1; }
        while e < 0 { v = v / 10.0; e = e + 1; }
        if v != 0.0 {
            rt_total = rt_total + 1;
            match parse_float(&float_to_string_exact(v)) {
                Some(back) => { if back == v { rt_ok = rt_ok + 1; } },
                None => {}
            };
        }
        ri = ri + 1;
    }
    ref_int(&"float_roundtrip_ok", rt_ok);
    ref_int(&"float_roundtrip_total", rt_total);
    ref(&"parse_inf", &float_to_string_exact(
        match parse_float(&"inf") { Some(v) => v, None => 0.0 }));
    check(&mut c, &"parse 1e400 none",
        match parse_float(&"1e400") { Some(v) => false, None => true });
""")
    # ---- json ----
    for i, s in enumerate(JSON_DOCS):
        p.append(f"""
    match json_parse(&{yev_str(s)}) {{
        Ok(v) => ref(&"json_{i}", &json_stringify(&v)),
        Err(e) => ref(&"json_{i}", &"ERR")
    }};""")
    for i, s in enumerate(JSON_BAD):
        p.append(f"""
    match json_parse(&{yev_str(s)}) {{
        Ok(v) => ref(&"jsonb_{i}", &"OK"),
        Err(e) => ref(&"jsonb_{i}", &"ERR")
    }};""")
    p.append("""
    // RFC 6902 examples + missing-from defect + pointer set/ndjson
    match json_parse(&"{\\"foo\\": \\"bar\\"}") { Ok(doc) => {
        match json_parse(&"[{\\"op\\": \\"copy\\", \\"path\\": \\"/b\\"}]") { Ok(patch) => {
            check(&mut c, &"patch copy missing from rejected",
                match json_patch_apply(&doc, &patch) { Some(r) => false, None => true });
        }, Err(e) => check(&mut c, &"patch parse", false) };
        match json_pointer_set(&doc, &"/a/b", json_number(1.0)) {
            Some(r) => check(&mut c, &"pointer set missing parent", false),
            None => check(&mut c, &"pointer set missing parent", true)
        };
        match json_pointer_set(&doc, &"/baz", json_string(&"qux")) {
            Some(r) => ref(&"ptr_set", &json_stringify(&r)),
            None => ref(&"ptr_set", &"NONE")
        };
    }, Err(e) => check(&mut c, &"doc parse", false) };
    match json_ndjson_parse(&"{\\"a\\":1}\\n\\n[1,2]\\r\\n\\"x\\"\\n") {
        Ok(values) => ref_escaped(&"ndjson_0", &json_ndjson_stringify(&values)),
        Err(e) => ref(&"ndjson_0", &e)
    };
    match json_ndjson_parse(&"1\\nbad\\n") {
        Ok(values) => ref(&"ndjson_1", &"OK"),
        Err(e) => ref(&"ndjson_1", &e)
    };
    match json_parse(&"{\\"n\\": 42, \\"f\\": 4.5}") { Ok(doc) => {
        ref(&"as_int_0", &opt_int_text(json_object_get_int(&doc, &"n")));
        ref(&"as_int_1", &opt_int_text(json_object_get_int(&doc, &"f")));
    }, Err(e) => check(&mut c, &"as_int parse", false) };
""")
    # ---- text ----
    for i, s in enumerate(TEXT_TRIM):
        p.append(f'    ref(&"trim_{i}", &trim(&{yev_str(s)}));')
    for i, s in enumerate(TEXT_UPPER):
        p.append(f'    ref(&"upper_{i}", &text_upper_unicode(&{yev_str(s)}));')
    for i, s in enumerate(TEXT_LOWER):
        p.append(f'    ref(&"lower_{i}", &text_lower_unicode(&{yev_str(s)}));')
    for i, (a, b) in enumerate(LEV_PAIRS):
        p.append(f'    ref_int(&"lev_{i}", text_levenshtein(&{yev_str(a)}, &{yev_str(b)}));')
    p.append("""
    ref(&"common_prefix", &text_common_prefix(&"éclair", &"êclair"));
    let (pa, pb, pc) = text_partition(&"a=b=c", &"=");
    ref(&"partition_0", &(pa + "|" + pb + "|" + pc));
    let (qa, qb, qc) = text_rpartition(&"a=b=c", &"=");
    ref(&"partition_1", &(qa + "|" + qb + "|" + qc));
    let (ra, rb, rc) = text_partition(&"abc", &"=");
    ref(&"partition_2", &(ra + "|" + rb + "|" + rc));
    ref(&"zfill_0", &text_zfill(&"-42", 5));
    ref(&"zfill_1", &text_zfill(&"42", 5));
    ref(&"expand_tabs", &text_expand_tabs(&"سلام\\tx", 8));
    ref_escaped(&"dedent_cr", &text_dedent(&"  a\\r  b\\r"));
    ref_int(&"split_lines_unicode",
        text_split_lines(&"a\\u{2028}b\\u{85}c\\r\\nd").len());
""")
    # ---- collections ----
    p.append("""
    var set_a = int_set_new();
    var set_b = int_set_new();
    var si = 0;
    while si < 6 { int_set_add(&mut set_a, si * 2); si = si + 1; }
    si = 0;
    while si < 6 { int_set_add(&mut set_b, si * 3); si = si + 1; }
    ref(&"set_union", &join_ints(&int_set_to_list(&int_set_union(&set_a, &set_b))));
    ref(&"set_inter", &join_ints(&int_set_to_list(&int_set_intersection(&set_a, &set_b))));
    ref(&"set_symdiff", &join_ints(&int_set_to_list(&int_set_symmetric_difference(&set_a, &set_b))));
    check(&mut c, &"set disjoint false", !int_set_is_disjoint(&set_a, &set_b));
    check(&mut c, &"set superset", int_set_is_superset(&set_a, &int_set_intersection(&set_a, &set_b)));
    var words: List<String> = ["b", "a", "b", "c", "a", "b", "d", "a"];
    let counts = list_count_strings(&words);
    let common = map_most_common(&counts, 0);
    var common_text = "";
    si = 0;
    while si < common.len() {
        if si > 0 { common_text += ","; }
        common_text += common[si].0 + ":" + int_to_string(common[si].1);
        si = si + 1;
    }
    ref(&"most_common", &common_text);
    var sorted_xs: List<Int> = [1, 3, 3, 7, 9, 14];
    ref_int(&"binsearch_0", list_binary_search_ints(&sorted_xs, 7));
    ref_int(&"binsearch_1", list_binary_search_ints(&sorted_xs, 8));
    ref_int(&"binsearch_2", list_binary_search_ints(&sorted_xs, 0));
    ref_int(&"binsearch_3", list_binary_search_ints(&sorted_xs, 20));
    // Deque model: deterministic op sequence.
    var deque = int_deque_new();
    var dq_out: List<Int> = [];
    si = 0;
    while si < 50 {
        if si % 3 == 0 { int_deque_push_front(&mut deque, si); }
        else if si % 3 == 1 { int_deque_push_back(&mut deque, si); }
        else {
            match int_deque_pop_front(&mut deque) {
                Some(v) => dq_out.push(v), None => dq_out.push(0 - 1)
            };
        }
        si = si + 1;
    }
    ref(&"deque_popped", &join_ints(&dq_out));
    ref(&"deque_rest", &join_ints(&int_deque_to_list(&deque)));
    // LRU model.
    var cache = str_lru_new(3);
    var evictions = "";
    let lru_ops: List<(String, String)> = [
        ("a", "1"), ("b", "2"), ("c", "3"), ("a", "10"), ("d", "4"),
        ("e", "5"), ("c", "30"), ("f", "6")];
    si = 0;
    while si < lru_ops.len() {
        match str_lru_put(&mut cache, &lru_ops[si].0, &lru_ops[si].1) {
            Some(evicted) => { evictions += evicted; },
            None => { evictions += "-"; }
        };
        if si == 3 {
            match str_lru_get(&mut cache, &"b") {
                Some(v) => {}, None => {}
            };
        }
        si = si + 1;
    }
    ref(&"lru_evictions", &evictions);
    ref(&"lru_keys", &join_strs(&str_lru_keys(&cache)));
    // Priority queue: smallest priority, FIFO ties.
    var pq = str_pq_new();
    str_pq_push(&mut pq, 5, &"e");
    str_pq_push(&mut pq, 1, &"a");
    str_pq_push(&mut pq, 3, &"c");
    str_pq_push(&mut pq, 1, &"b");
    str_pq_push(&mut pq, 3, &"d");
    var pq_out = "";
    while !str_pq_is_empty(&pq) {
        match str_pq_pop(&mut pq) {
            Some(v) => { pq_out += v; },
            None => {}
        };
    }
    ref(&"pq_order", &pq_out);
    // Entry / pop.
    var entry_map = map_new();
    ref_int(&"entry_0", map_get_or_insert(&mut entry_map, &"x", 7));
    ref_int(&"entry_1", map_get_or_insert(&mut entry_map, &"x", 9));
    ref(&"pop_0", &opt_int_text(map_pop(&mut entry_map, &"x")));
    ref(&"pop_1", &opt_int_text(map_pop(&mut entry_map, &"x")));
""")
    # ---- http ----
    for i, code in enumerate(HTTP_STATUS_CODES):
        p.append(f'    ref(&"status_{i}", &http_status_text({code}));')
    for i, (header, size) in enumerate(RANGE_CASES):
        p.append(f"""
    if true {{ let r = http_parse_range(&{yev_str(header)}, {size});
      ref(&"range_{i}", &(int_to_string(if r.ok {{ 1 }} else {{ 0 }})
        + "|" + int_to_string(if r.satisfiable {{ 1 }} else {{ 0 }})
        + "|" + int_to_string(r.start) + "|" + int_to_string(r.end))); }}""")
    for i, (accept, media) in enumerate(ACCEPT_CASES):
        p.append(f'    ref_int(&"accept_{i}", http_accept_quality(&{yev_str(accept)}, &{yev_str(media)}));')
    p.append("""
    ref(&"hdr_values", &join_strs(&http_header_values(
        &"GET / HTTP/1.1\\r\\nX-A: one\\r\\n two\\r\\nX-A: three\\r\\n\\r\\n", &"x-a")));
    ref(&"hdr_combined", &http_header_combined(
        &"GET / HTTP/1.1\\r\\nX-A: one\\r\\nX-A: two\\r\\n\\r\\n", &"X-A"));
    ref_int(&"cl_list", http_content_length(
        &"POST / HTTP/1.1\\r\\nContent-Length: 5, 5\\r\\n\\r\\nhello"));
    ref_int(&"cl_list_bad", http_content_length(
        &"POST / HTTP/1.1\\r\\nContent-Length: 5, 6\\r\\n\\r\\nhello"));
    check(&mut c, &"te second line chunked", http_is_chunked(
        &"POST / HTTP/1.1\\r\\nTransfer-Encoding: gzip\\r\\nTransfer-Encoding: chunked\\r\\n\\r\\n"));
    check(&mut c, &"te params chunked", http_is_chunked(
        &"POST / HTTP/1.1\\r\\nTransfer-Encoding: gzip, chunked; foo=bar\\r\\n\\r\\n"));
    ref(&"path_scheme_in_path", &http_request_path(&"GET /a://b/c HTTP/1.1\\r\\n\\r\\n"));
    ref(&"path_absolute", &http_request_path(&"GET http://example.com/x?y=1 HTTP/1.1\\r\\n\\r\\n"));
    ref(&"cookie_0", &http_cookie_value(&"a = \\"x y\\" ; b=2", &"a"));
    ref(&"cookie_1", &http_cookie_value(&"a=1 ; b=2", &"a"));
    check(&mut c, &"query empty name", !http_query_has(&"", &""));
    ref(&"version_0", &http_request_version(&"GET / HTTP/1.1\\r\\n\\r\\n"));
    ref(&"version_1", &http_request_version(&"GET / XYZ/9\\r\\n\\r\\n"));
    check(&mut c, &"headers valid ok", http_headers_valid(
        &"GET / HTTP/1.1\\r\\nHost: x\\r\\nX-A: 1\\r\\n\\r\\n"));
    check(&mut c, &"headers valid no colon", !http_headers_valid(
        &"GET / HTTP/1.1\\r\\nGarbageLine\\r\\n\\r\\n"));
    check(&mut c, &"headers valid space colon", !http_headers_valid(
        &"GET / HTTP/1.1\\r\\nHost : x\\r\\n\\r\\n"));
    let bad_resp = http_parse_response(&"HTTP/ 200OK\\r\\nContent-Length: 2\\r\\n\\r\\nhi");
    check(&mut c, &"response strict status line", !bad_resp.ok);
    let chunked_bad = http_decode_chunked(&"3\\r\\nabc\\r\\n0\\r\\nBadTrailer\\r\\n\\r\\n");
    check(&mut c, &"chunked trailer validated", !chunked_bad.valid);
    let chunked_ok = http_decode_chunked(&"3;ext=1\\r\\nabc\\r\\n0\\r\\nX-T: 1\\r\\n\\r\\n");
    check(&mut c, &"chunked ext+trailer ok",
        chunked_ok.valid && chunked_ok.body == "abc");
    var form_pairs: List<(String, String)> = [
        ("q", "a b&c"), ("name", "سلام"), ("empty", "")];
    ref(&"form_encode", &http_form_encode(&form_pairs));
    ref(&"set_cookie", &http_set_cookie(&"sid", &"abc", 3600, &"/",
        true, true, &"Lax"));
    check(&mut c, &"etag weak", http_etag_matches(&"W/\\"v1\\", \\"v2\\"", &"\\"v1\\""));
    check(&mut c, &"etag star", http_etag_matches(&"*", &"\\"v1\\""));
    check(&mut c, &"etag miss", !http_etag_matches(&"\\"v9\\"", &"\\"v1\\""));
    var extra: List<(String, String)> = [
        ("X-Ok", "1"), ("X-Bad", "a\\r\\nInjected: 2"),
        ("Content-Length", "999")];
    ref_escaped(&"resp_headers", &http_response_with_headers(200,
        &"text/plain", &extra, &"hi"));
    let built = http_build_client_request(&"GET", &"h\\r\\nX-Evil: 1", &"/a b", &"");
    check(&mut c, &"build request no injection",
        !contains(&built, &"X-Evil: 1\\r\\n") && contains(&built, &"/a%20b"));
""")
    p.append("""
    print("CHECKS passed=");
    print(c.passed);
    print(" failed=");
    println(c.failed);
    if c.failed > 0 {
        return 1;
    }
    println("STDCORE TEST PASSED");
    return 0;
}
""")
    return "\n".join(p)


TRIAL = """
import "{ROOT}/std/collections.yev";
import "{ROOT}/std/text.yev";
import "{ROOT}/std/datetime.yev";
import "{ROOT}/std/json.yev";
import "{ROOT}/std/http.yev";

// Outside-developer trial: a tiny store API handler. Parse a raw
// HTTP request, read its JSON body, keep orders in collections,
// render an Arabic receipt with text helpers, stamp it with
// datetime, and answer with a JSON response.
fn main() -> Int {
    let request = "POST /orders?src=web HTTP/1.1\\r\\n"
        + "Host: shop.example\\r\\n"
        + "Content-Type: application/json\\r\\n"
        + "Content-Length: 134\\r\\n\\r\\n"
        + "{\\"customer\\": \\"ابراهيم\\", \\"items\\": ["
        + "{\\"name\\": \\"قهوة\\", \\"qty\\": 2, \\"price\\": 49.5},"
        + "{\\"name\\": \\"تمر\\", \\"qty\\": 1, \\"price\\": 120.25}]}";
    let path = http_request_path(&request);
    let src = http_query_param(&http_request_query(&request), &"src");
    let body = http_request_body(&request);
    var total = 0.0;
    var customer = "";
    var counts = map_new();
    match json_parse(&body) {
        Ok(doc) => {
            match json_object_get_string(&doc, &"customer") {
                Some(v) => { customer = v; },
                None => {}
            };
            match json_object_get(&doc, &"items") {
                Some(items) => {
                    var i = 0;
                    while i < json_array_len(&items) {
                        match json_array_get(&items, i) {
                            Some(item) => {
                                match json_object_get_int(&item, &"qty") {
                                    Some(qty) => {
                                        match json_object_get_number(&item, &"price") {
                                            Some(price) => {
                                                total += toFloat(qty) * price;
                                            },
                                            None => {}
                                        };
                                        match json_object_get_string(&item, &"name") {
                                            Some(name) => {
                                                map_increment(&mut counts, &name, qty);
                                            },
                                            None => {}
                                        };
                                    },
                                    None => {}
                                };
                            },
                            None => {}
                        };
                        i = i + 1;
                    }
                },
                None => {}
            };
        },
        Err(e) => { println("parse error: " + e); return 1; }
    };
    let when = match dt_parse_iso(&"2026-12-25T10:30:00+02:00") {
        Some(dt) => dt,
        None => dt_from_unix_ms(0)
    };
    var receipt = json_object();
    json_object_put(&mut receipt, &"customer", json_string(&customer));
    json_object_put(&mut receipt, &"total", json_number(total));
    json_object_put(&mut receipt, &"path", json_string(&path));
    json_object_put(&mut receipt, &"src", json_string(&src));
    json_object_put(&mut receipt, &"at", json_string(&dt_format_iso(&when)));
    println("customer=" + customer
        + " words=" + int_to_string(text_word_count(&customer)));
    println("top=" + map_most_common(&counts, 1)[0].0);
    println(http_response(201, &"application/json",
        &json_stringify(&receipt)));
    return 0;
}
"""


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env.get("PATH", "")
    run(["cargo", "build"], cwd=ROOT, env=env)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        src = td / "stdcore_test.yev"
        src.write_text(build_yev_program(), encoding="utf-8")
        exe = td / "stdcore_test"
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)])
        for line in out.splitlines():
            if not line.startswith("REF "):
                print(line)
        assert "STDCORE TEST PASSED" in out
        refs = parse_refs(out)

        # datetime vs Python
        for i, (y, m, d) in enumerate(DT_DATES):
            date = datetime.date(y, m, d)
            iso = date.isocalendar()
            want = "|".join([
                date.isoformat(),
                str((date.weekday() + 1) % 7),
                str(date.toordinal()),
                f"{iso[0]}-{iso[1]}-{iso[2]}",
                str(date.timetuple().tm_yday),
                str(datetime.date(y, 12, 28).isocalendar()[1]),
            ])
            exact(f"dt_{i}", refs[f"dt_{i}"], want)
        for i, s in enumerate(DT_PARSE):
            dt = datetime.datetime.fromisoformat(
                s.replace("Z", "+00:00").replace("z", "+00:00")
                .replace("t", "T", 1) if "T" not in s else
                s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            exact(f"dtp_{i}", int(refs[f"dtp_{i}"]),
                  int(dt.timestamp() * 1000))
        for i, s in enumerate(DT_PARSE_BAD):
            exact(f"dtb_{i}", refs[f"dtb_{i}"], "NONE")
        for i, s in enumerate(RFC2822):
            dt = email.utils.parsedate_to_datetime(s)
            exact(f"rfc_{i}", int(refs[f"rfc_{i}"]),
                  int(dt.timestamp() * 1000))
        exact("addm_0", refs["addm_0"], "2024-02-29")
        exact("biz_0", refs["biz_0"], "2026-12-30")
        exact("biz_1", refs["biz_1"], "2026-12-22")
        biz = sum(1 for k in range(31)
                  if (datetime.date(2026, 12, 1)
                      + datetime.timedelta(days=k)).weekday() < 5)
        exact("biz_between", int(refs["biz_between"]), biz)
        exact("age_0", int(refs["age_0"]), 23)
        exact("age_1", int(refs["age_1"]), -1)
        exact("strftime_0", refs["strftime_0"],
              datetime.datetime(2026, 12, 25, 13, 5, 9, 42000)
              .strftime("%Y-%m-%d %H:%M:%S %A %B %j %I %p %f")
              + " +0000 UTC %")
        exact("dur_0", refs["dur_0"], "P1DT1H1M1.001S")
        exact("dur_1", refs["dur_1"], "-PT1H2M3.004S")
        exact("dur_2", refs["dur_2"], "93784500")
        exact("dur_3", refs["dur_3"], str(14 * 86400000))
        exact("dur_4", refs["dur_4"], "-500")
        exact("dur_5", refs["dur_5"], "NONE")
        exact("dur_6", refs["dur_6"], "NONE")
        exact("eom_0", refs["eom_0"], "2024-02-29T23:59:59.999Z")

        # floats vs Python float/repr
        for i, s in enumerate(FLOAT_TEXTS):
            got = refs[f"flt_{i}"]
            exact(f"flt_{i}_value", float(got), float(s))
            exact(f"flt_{i}_shortest", sig_digits(got),
                  sig_digits(repr(float(s))))
        exact("float_roundtrip", refs["float_roundtrip_ok"],
              refs["float_roundtrip_total"])
        assert int(refs["float_roundtrip_total"]) > 1900

        # json vs Python json
        for i, s in enumerate(JSON_DOCS):
            exact(f"json_{i}",
                  json.loads(refs[f"json_{i}"], parse_int=float),
                  json.loads(s, parse_int=float))
        for i, s in enumerate(JSON_BAD):
            exact(f"jsonb_{i}", refs[f"jsonb_{i}"], "ERR")
            try:
                json.loads(s, parse_constant=lambda x: (_ for _ in ()).throw(ValueError()))
                py_ok = True
            except Exception:
                py_ok = False
            # Python accepts 1e400 as inf, deep nesting, lone
            # surrogates and duplicate keys (last wins); YEV
            # rejects all by documented design (spec 20.8:
            # reject non-conforming data instead of silently
            # dropping fields; serde_json agrees on surrogates).
            if s not in ("1e400",) and not s.startswith("[[[[") \
                    and "\\ud" not in s and '"dup"' not in s:
                exact(f"jsonb_{i}_python_agrees", py_ok, False)
        exact("ptr_set", json.loads(refs["ptr_set"]),
              {"foo": "bar", "baz": "qux"})
        exact("ndjson_0", refs["ndjson_0"],
              r'{"a":1}\n[1,2]\n"x"\n')
        exact("ndjson_1", refs["ndjson_1"].startswith("ndjson line 2"),
              True)
        exact("as_int_0", refs["as_int_0"], "42")
        exact("as_int_1", refs["as_int_1"], "NONE")

        # text vs Python
        for i, s in enumerate(TEXT_TRIM):
            exact(f"trim_{i}", refs[f"trim_{i}"], s.strip())
        for i, s in enumerate(TEXT_UPPER):
            want = s.upper().replace("SS", "ß") if "ß" in s else s.upper()
            exact(f"upper_{i}", refs[f"upper_{i}"], want)
        for i, s in enumerate(TEXT_LOWER):
            exact(f"lower_{i}", refs[f"lower_{i}"], s.lower())
        for i, (a, b) in enumerate(LEV_PAIRS):
            exact(f"lev_{i}", int(refs[f"lev_{i}"]), lev(a, b))
        exact("common_prefix", refs["common_prefix"], "")
        exact("partition_0", refs["partition_0"], "a|=|b=c")
        exact("partition_1", refs["partition_1"], "a=b|=|c")
        exact("partition_2", refs["partition_2"], "abc||")
        exact("zfill_0", refs["zfill_0"], "-0042")
        exact("zfill_1", refs["zfill_1"], "00042")
        exact("expand_tabs", refs["expand_tabs"],
              "سلام\tx".expandtabs(8))
        exact("dedent_cr", refs["dedent_cr"], r"a\nb\r")
        exact("split_lines_unicode",
              int(refs["split_lines_unicode"]),
              len("a\u2028b\u0085c\r\nd".splitlines()))

        # collections vs Python
        a = {i * 2 for i in range(6)}
        b = {i * 3 for i in range(6)}
        exact("set_union_set",
              {int(x) for x in refs["set_union"].split(",")}, a | b)
        exact("set_inter_set",
              {int(x) for x in refs["set_inter"].split(",")}, a & b)
        exact("set_symdiff_set",
              {int(x) for x in refs["set_symdiff"].split(",")}, a ^ b)
        from collections import Counter, OrderedDict, deque
        words = ["b", "a", "b", "c", "a", "b", "d", "a"]
        exact("most_common", refs["most_common"],
              ",".join(f"{k}:{v}" for k, v in Counter(words).most_common()))
        import bisect
        xs = [1, 3, 3, 7, 9, 14]
        for i, v in enumerate([7, 8, 0, 20]):
            got = int(refs[f"binsearch_{i}"])
            if v in xs:
                exact(f"binsearch_{i}", xs[got], v)
            else:
                exact(f"binsearch_{i}", got, -bisect.bisect_left(xs, v) - 1)
        dq = deque()
        popped = []
        for i in range(50):
            if i % 3 == 0:
                dq.appendleft(i)
            elif i % 3 == 1:
                dq.append(i)
            else:
                popped.append(dq.popleft() if dq else -1)
        exact("deque_popped", refs["deque_popped"],
              ",".join(map(str, popped)))
        exact("deque_rest", refs["deque_rest"],
              ",".join(map(str, dq)))
        cache = OrderedDict()
        evictions = ""
        ops = [("a", "1"), ("b", "2"), ("c", "3"), ("a", "10"),
               ("d", "4"), ("e", "5"), ("c", "30"), ("f", "6")]
        for idx, (k, v) in enumerate(ops):
            if k in cache:
                cache[k] = v
                cache.move_to_end(k)
                evictions += "-"
            else:
                cache[k] = v
                if len(cache) > 3:
                    evictions += cache.popitem(last=False)[0]
                else:
                    evictions += "-"
            if idx == 3 and "b" in cache:
                cache.move_to_end("b")
        exact("lru_evictions", refs["lru_evictions"], evictions)
        exact("lru_keys", refs["lru_keys"], ",".join(cache.keys()))
        exact("pq_order", refs["pq_order"], "abcde")
        exact("entry_0", refs["entry_0"], "7")
        exact("entry_1", refs["entry_1"], "7")
        exact("pop_0", refs["pop_0"], "7")
        exact("pop_1", refs["pop_1"], "NONE")

        # http vs references
        for i, code in enumerate(HTTP_STATUS_CODES):
            want = STATUS_OVERRIDES.get(code)
            if want is None:
                want = HTTPStatus(code).phrase
            exact(f"status_{i}", refs[f"status_{i}"], want)
        for i, (header, size) in enumerate(RANGE_CASES):
            exact(f"range_{i}", refs[f"range_{i}"],
                  range_model(header, size))
        for i, (accept, media) in enumerate(ACCEPT_CASES):
            exact(f"accept_{i}", int(refs[f"accept_{i}"]),
                  accept_model(accept, media))
        exact("hdr_values", refs["hdr_values"], "one two,three")
        exact("hdr_combined", refs["hdr_combined"], "one, two")
        exact("cl_list", refs["cl_list"], "5")
        exact("cl_list_bad", refs["cl_list_bad"], "-2")
        exact("path_scheme_in_path", refs["path_scheme_in_path"],
              "/a://b/c")
        exact("path_absolute", refs["path_absolute"], "/x")
        exact("cookie_0", refs["cookie_0"], "x y")
        exact("cookie_1", refs["cookie_1"], "1")
        exact("version_0", refs["version_0"], "1.1")
        exact("version_1", refs["version_1"], "")
        exact("form_encode", refs["form_encode"],
              urlencode([("q", "a b&c"), ("name", "سلام"),
                         ("empty", "")]))
        exact("set_cookie", refs["set_cookie"],
              "sid=abc; Max-Age=3600; Path=/; HttpOnly; Secure; "
              "SameSite=Lax")
        exact("resp_headers", refs["resp_headers"],
              r"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
              r"X-Ok: 1\r\nContent-Length: 2\r\n"
              r"Connection: close\r\n\r\nhi")

        # outside-developer trial
        trial_src = td / "trial.yev"
        trial_src.write_text(TRIAL.replace("{ROOT}", str(ROOT)),
                             encoding="utf-8")
        trial_exe = td / "trial"
        run([str(YEVC), "build", str(trial_src), "-o",
             str(trial_exe)], cwd=ROOT)
        trial_out = run([str(trial_exe)])
        print(trial_out)
        assert "customer=ابراهيم words=1" in trial_out
        assert "top=قهوة" in trial_out
        assert "HTTP/1.1 201 Created" in trial_out
        body = trial_out.strip().splitlines()[-1]
        receipt = json.loads(body)
        exact("trial_total", receipt["total"], 2 * 49.5 + 120.25)
        exact("trial_path", receipt["path"], "/orders")
        exact("trial_src", receipt["src"], "web")
        exact("trial_at", receipt["at"], "2026-12-25T08:30:00.000Z")
        exact("trial_customer", receipt["customer"], "ابراهيم")

    print(f"REF comparisons: {REF_COUNT[0]}")
    print("CHECK DEEPEN8 STDCORE PASSED")


def range_model(header, size):
    if not header.startswith("bytes=") or "," in header:
        return "0|0|0|0"
    spec = header[6:]
    if spec.count("-") != 1:
        return "0|0|0|0"
    first, last = spec.split("-")
    if not first and not last:
        return "0|0|0|0"
    if (first and not first.isdigit()) or (last and not last.isdigit()):
        return "0|0|0|0"
    if size <= 0:
        return "1|0|0|0"
    if not first:
        n = int(last)
        if n == 0:
            return "1|0|0|0"
        return f"1|1|{max(0, size - n)}|{size - 1}"
    start = int(first)
    if start >= size:
        return "1|0|0|0"
    end = size - 1
    if last:
        if int(last) < start:
            return "0|0|0|0"
        end = min(int(last), size - 1)
    return f"1|1|{start}|{end}"


def accept_model(accept, media):
    if not accept:
        return 1000
    best_spec, best_q = -1, 0
    for part in accept.split(","):
        bits = [b.strip() for b in part.split(";")]
        rng = bits[0].lower()
        if rng == media:
            spec = 2
        elif rng == "*/*":
            spec = 0
        elif rng.endswith("/*") and rng[:-2] == media.split("/")[0]:
            spec = 1
        else:
            continue
        q = 1000
        for param in bits[1:]:
            if param.startswith("q="):
                q = int(round(float(param[2:]) * 1000))
        if spec > best_spec:
            best_spec, best_q = spec, q
    return best_q if best_spec >= 0 else 0


if __name__ == "__main__":
    main()
