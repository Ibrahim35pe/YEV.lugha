#!/usr/bin/env python3
"""Deepen wave 11: regex Unicode semantics.

Independent references: Python `re` (leftmost-first mode, and
leftmost-longest via brute-force fullmatch over substrings),
Python `unicodedata` (category/fold table verification), and
explicit expected values for the declared divergences from
Python (UTS #18 \\w includes combining marks and excludes
No numerals; \\s is White_Space, so U+001C is not space;
simple case folding does not equate U+0130 with i; $ does
not match before a trailing newline; POSIX classes and
\\p{...} exist here and in Rust/Go, not Python) and for
invalid UTF-8 (explicit pseudo-codepoint units in text,
invalid patterns rejected). See docs/deepen11-regex.md.
"""
import os
import random
import re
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


def byte_span(text, span):
    if span is None:
        return "NONE"
    s, e = span
    return "%d,%d" % (len(text[:s].encode()), len(text[:e].encode()))


def byte_caps(text, m):
    if m is None:
        return "NONE"
    parts = []
    for g in range(m.re.groups + 1):
        s, e = m.span(g)
        if s < 0:
            parts += ["-1", "-1"]
        else:
            parts += [str(len(text[:s].encode())),
                      str(len(text[:e].encode()))]
    return ",".join(parts)


def longest_span(pat, text):
    """Leftmost-longest reference: brute force with fullmatch.
    Only for patterns without anchors/boundaries."""
    for s in range(len(text) + 1):
        for e in range(len(text), s - 1, -1):
            if re.fullmatch(pat, text[s:e]):
                return (s, e)
    return None


# ---------------------------------------------------------- corpora
# Random leftmost-first corpus vs Python re. The pool avoids
# the declared \\w/\\s definition divergences (combining marks,
# No/Nl/Pc, U+001C); those are curated below.
POOL = list("abABxyz019 _@.,-") + [
    "س", "ل", "ا", "م", "ع", "١", "٢", "٣", "α", "β", "Ω", "σ",
    "é", "ß", " ", "\u00a0", "\u2003", "😀", "٥", "Ω"]
FIRST_PATTERNS = [
    r"\w+", r"\d+", r"\s+", r"\S+", r"\D+", r"\W+",
    r"[a-z]+", r"[^a-z]+", r"[α-ω]+", r"[\u0600-\u06ff]+",
    r".", r"..", r".+", r".+?", r"a|ab|abc", r"(a+)(a*)",
    r"(\w+)@(\w+)", r"(\d+)-(\d+)", r"x(y)?z", r"(ab|a|b)+",
    r"a{2,4}?", r"a{2,4}", r"[0-9١-٩]+", r"(?i)[a-z]+",
    r"(?i)σ+", r"(?i)ß", r"\b\w+\b", r"\B\w+", r"^.+", r".+$",
    r"(س|سلام)+", r"😀+", r"[^😀]+", r"(?:ab|cd|سلام)+",
    r"colou?r", r"a.c", r"(?s)a.c", r"[^\d]+", r"[\w-]+",
    r"(?P<word>\w+)", r"(\w)(\d)", r"z*?", r"(a|b)*abb",
]
FIRST_CASES = []
for pat in FIRST_PATTERNS:
    for _ in range(3):
        text = "".join(rng.choice(POOL)
                       for _ in range(rng.randint(0, 14)))
        FIRST_CASES.append((pat, text))
FIRST_CASES += [
    (r"a|ab", "ab"), (r"a+?", "aaa"), (r"a+?b", "aaab"),
    (r"(a|ab)(c|bcd)", "abcd"), (r"(foo|foobar|fo)+", "foobarfoo"),
    (r"سلام|س", "سلام"), (r"<(.+?)>", "<سلام> <x>"),
    (r"(\w+) (\w+)", "سلام عليكم"),
]

# Random leftmost-longest corpus (brute-force reference).
# Combining marks and astral characters are in the pool;
# patterns avoid \w/\b (definition divergence) and anchors.
POOL2 = list("abxy019 ") + [
    "س", "ل", "ا", "م", "\u064b", "\u0301", "e", "😀", "𝄞",
    "١", "α", "Ω", "\u00a0"]
LONGEST_PATTERNS = [
    r".", r"..", r".+", r".+?", r"[a-z]+", r"[^a]+", r"\d+",
    r"\D+", r"\s+", r"\S+", r"[α-ω]+", r"[\u0600-\u06ff]+",
    r"a|ab|abc", r"(a|ab)+", r"e\u0301?", r".\u0301",
    r"[😀𝄞]+", r"[^😀]+", r"سلام|س", r"(س|سلام)+",
    r"a{1,3}?", r"x*y", r"(ab|a)*",
]
LONGEST_CASES = []
for pat in LONGEST_PATTERNS:
    for _ in range(3):
        text = "".join(rng.choice(POOL2)
                       for _ in range(rng.randint(0, 12)))
        LONGEST_CASES.append((pat, text))

# Curated Unicode semantics: (pattern, text, expected byte span
# or "NONE"/"INVALID"). Expected values follow the declared
# Rust/UTS #18 definitions, computed by hand from unicodedata.
CURATED = [
    # dot = one codepoint
    (".", "سلام", "0,2"), ("^.$", "😀", "0,4"),
    ("^..$", "e\u0301", "0,3"), ("^...$", "e\u0301x", "0,4"),
    (".", "\n", "NONE"), ("(?s).", "\n", "0,1"),
    (".+", "سلام\nعليكم", "0,8"),
    # classes / ranges above 255
    (r"[α-ω]+", "xαβγΩy", "1,7"),
    (r"[\u0600-\u06ff]+", "abسلامcd", "2,10"),
    (r"[\U0001f600-\U0001f64f]+", "a😀😁b", "1,9"),
    (r"[^a]+", "aaسلامaa", "2,10"),
    (r"[^\u0600-\u06ff]+", "سلامabcسلام", "8,11"),
    (r"[a-z[α-ω]]+", "1abαβ2", "1,7"),
    (r"[\w&&[^\d]]+", "123سلام456", "3,11"),
    (r"[\p{L}&&[^\u0600-\u06ff]]+", "سلامabc", "8,11"),
    (r"[[:^alpha:]]+", "abc123سلام", "3,14"),  # complement incl. Arabic
    (r"[[:alpha:]]+", "123abcسلام", "3,6"),
    # \d = Nd
    (r"\d+", "a١٢٣b", "1,7"), (r"\d+", "a۱۲۳b", "1,7"),
    (r"\d+", "a१२३b", "1,10"), (r"\d+", "a１２３b", "1,10"),
    (r"\d", "²", "NONE"),          # No, not Nd
    (r"\d", "Ⅻ", "NONE"),          # Nl, not Nd
    (r"\D+", "123سلام456", "3,11"),
    # \w = UTS #18 (Rust), declared divergence from Python
    (r"\w+", "  سلام123 x", "2,13"),
    (r"^\w$", "\u0301", "0,2"),     # combining mark: word
    (r"^\w+$", "ب\u064b", "0,4"),  # Arabic vowel mark: word
    (r"^\w$", "\u203f", "0,3"),     # Pc undertie: word
    (r"^\w$", "\u200c", "0,3"),     # Join_Control: word
    (r"^\w$", "²", "NONE"),         # No: not word (Python: word)
    (r"^\w$", "Ⅻ", "0,3"),         # Nl via Alphabetic: word
    (r"\W+", "سلام 😀 عليكم", "8,14"),
    # \s = White_Space
    (r"\s+", "a\u00a0\u2003\u202fb", "1,9"),
    (r"\s", "a\u3000b", "1,4"), (r"\s", "a\u0085b", "1,3"),
    (r"\s", "a\x1cb", "NONE"),      # Python: space; here not
    (r"\S+", "  سلام  ", "2,10"),
    # boundaries
    (r"\bسلام\b", "قل سلام عليكم", "5,13"),
    (r"\b\w+\b", "  سلام، عليكم", "2,10"),
    (r"\Bلام", "سلام", "2,8"),
    (r"ب\b", "ب\u064b x", "NONE"),  # mark is word: no boundary
    (r"(?a)\bfoo\b", "سلام foo bar", "9,12"),
    (r"(?a)\d+", "١٢٣456", "6,9"),
    (r"(?a)\w+", "سلامabc", "8,11"),
    (r"(?a:\d)|\d", "١", "0,2"),
    (r"(?a)(?i)k", "K", "NONE"),
    # case-insensitive simple folding
    (r"(?i)σ", "xςy", "1,3"), (r"(?i)σ", "xΣy", "1,3"),
    (r"(?i)ς", "xΣy", "1,3"), (r"(?i)k", "xKy", "1,4"),
    (r"(?i)s", "xſy", "1,3"), (r"(?i)ß", "xẞy", "1,4"),
    (r"(?i)ß", "SS", "NONE"), (r"(?i)i", "İ", "NONE"),
    (r"(?i)i", "ı", "NONE"), (r"(?i)i", "xIy", "1,2"),
    (r"(?i)سلام", "قل سلام", "5,13"),
    (r"(?i)[k]", "K", "0,3"), (r"(?i)[^k]", "K", "NONE"),
    (r"(?i)[a-z]", "ſ", "0,2"), (r"(?i)[α-ω]+", "ΑΒΓ", "0,6"),
    (r"(?i)[^a]", "A", "NONE"),
    # \p{...}
    (r"\p{Lu}+", "abΣΩcd", "2,6"), (r"\p{L}+", "123سلام456", "3,11"),
    (r"\pL+", "123abc", "3,6"), (r"\P{L}+", "سلام123 ", "8,12"),
    (r"\p{Mn}+", "e\u0301\u0302x", "1,5"),
    (r"\p{Lo}+", "abسلامcd", "2,10"),
    (r"\p{So}+", "a😀b", "1,5"),
    (r"\p{Uppercase_Letter}+", "abAB", "2,4"),
    (r"\p{Alphabetic}+", "123سلام", "3,11"),
    (r"\p{White_Space}+", "a\u00a0 b", "1,4"),
    (r"\p{Any}", "\n", "0,1"),
    (r"[\p{L}\d]+", " سلام١٢٣ ", "1,15"),
    (r"\p{Arabic}", "س", "0,2"),   # script: wave 12
    (r"\p{Foo}", "x", "INVALID"),
    (r"\p{gc=Lu}", "A", "0,1"),   # gc= form: wave 12
    # braced escapes / verbose
    (r"\u{1f600}", "a😀b", "1,5"), (r"\x{627}", "سلام", "4,6"),
    ("(?x)س ل ا م", "سلام", "0,8"),
    ("(?x)a\u2003b", "ab", "0,2"),
    ("(?x)a\u00a0b", "ab", "NONE"),    # NBSP not Pattern_WS
    # $ declared divergence from Python
    (r"a$", "a\n", "NONE"), (r"(?m)a$", "a\nb", "0,1"),
]
# Invalid patterns (YEV; most also invalid in Python).
INVALID = [
    r"a**", r"[z-a]", r"[\d-z]", r"[a-\d]", r"(abc", r"\1",
    r"(?=a)b", r"\p{}", r"\p", r"\u{}", r"\u{110000}",
    r"\u{d800}", r"[\u{110000}]", r"(?q)a", r"a{1001}",
    "[\\u0600-\\u05ff]", r"(?P<1a>a)", "\\",
]
# find-all / split / split-captures / replace vs Python.
FINDALL = [
    (r"\w+", "سلام عليكم 123"), (r"x*", "سلام"), (r"\d+",
     "١٢٣ و 456"), (r".", "a😀b"), (r"a*", "aaسلامaa"),
]
SPLIT = [(r"\s+", "سلام  عليكم\t123"), (r"x*", "سلام"),
         (r",", ",سلام,,عليكم,")]
SPLIT_CAPS = [
    (r"(\d+)", "a١٢٣b456c"), (r"(\w+)@(\w+)", "x سلام@عليكم y"),
    (r"(,)", "a,b,c"), (r"(x)?,", "a,x,,b"),
]
REPLACE = [
    (r"(\w+)@(\w+)", "سلام@عليكم", "$2@$1"),
    (r"\d+", "١٢٣ و 456", "<$0>"),
    (r"(?P<w>\w+)", "سلام", "[${w}]"),
]
# Invalid UTF-8 in text: (pattern, text bytes, expected span).
INVALID_TEXT = [
    (".", b"\xff", "0,1"), (".", b"a\xffb", "0,1"),
    ("^..$", b"a\xff", "0,2"), ("^...$", b"\xff\xfe\x80", "0,3"),
    (r"[^a]", b"\xff", "0,1"), (r"\D", b"\xff", "0,1"),
    (r"\W", b"\xff", "0,1"), (r"\S", b"\xff", "0,1"),
    (r"\w", b"\xff", "NONE"), (r"\d", b"\xff", "NONE"),
    (r"\s", b"\xff", "NONE"), ("a", b"\xffa", "1,2"),
    (r"[a-z]", b"\xff", "NONE"),
    (".", b"\xd8", "0,1"),            # truncated Arabic lead
    ("^.$", b"\xd8\xb3", "0,2"),      # valid س, one codepoint
    ("^..$", b"\xc0\x80", "0,2"),     # overlong: two units
    ("^...$", b"\xed\xa0\x80", "0,3"),  # surrogate encoding
    (r"\b\w+\b", b"\xffabc\xff", "1,4"),
    (r"\p{Any}", b"\xff", "NONE"),    # Any = real codepoints
    (r"\P{Any}", b"\xff", "0,1"),
]
VALID_UTF8 = [
    (b"abc", "true"), ("سلام😀".encode(), "true"),
    (b"\xff", "false"), (b"\xc0\x80", "false"),
    (b"\xed\xa0\x80", "false"), (b"\xf4\x90\x80\x80", "false"),
    (b"\xd8", "false"), (b"", "true"),
]
# Invalid UTF-8 patterns compile to None.
INVALID_PATTERNS_BYTES = [b"\xff", b"a\xffb", b"\xc0\x80",
                          b"[\xff]", b"\xd8"]


def build_program():
    p = [f'import "{ROOT}/std/regex.yev";']
    p.append(r'''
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
fn join_hex(xs: &List<String>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += "|"; }
        out += hex_of(&xs[i]);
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
fn span_str(re: &Regex, text: &String) -> String {
    match regex_search(re, text) {
        Some(span) => {
            let (s, e) = span;
            return to_string(s) + "," + to_string(e);
        },
        None => { return "NONE"; }
    };
}
fn main() -> Int {
    ref(&"version", &regex_unicode_version());
''')
    for idx, (pat, text) in enumerate(FIRST_CASES):
        p.append(f"""
    match regex_compile_first(&{yev_str(pat)}) {{
        Some(re) => {{
            match regex_captures(&re, &{yev_str(text)}) {{
                Some(caps) => ref(&"first{idx}", &join_ints(&caps)),
                None => ref(&"first{idx}", &"NONE")
            }};
        }},
        None => ref(&"first{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(LONGEST_CASES):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"long{idx}",
                        &span_str(&re, &{yev_str(text)})),
        None => ref(&"long{idx}", &"INVALID")
    }};""")
    for idx, (pat, text, _want) in enumerate(CURATED):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"cur{idx}",
                        &span_str(&re, &{yev_str(text)})),
        None => ref(&"cur{idx}", &"INVALID")
    }};""")
    for idx, pat in enumerate(INVALID):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"bad{idx}", &"VALID"),
        None => ref(&"bad{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(FINDALL):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"find{idx}",
            &join_ints(&regex_find_all(&re, &{yev_str(text)}))),
        None => ref(&"find{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(SPLIT):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"split{idx}",
            &join_hex(&regex_split(&re, &{yev_str(text)}))),
        None => ref(&"split{idx}", &"INVALID")
    }};""")
    for idx, (pat, text) in enumerate(SPLIT_CAPS):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"splitcaps{idx}",
            &join_hex(&regex_split_with_captures(
                &re, &{yev_str(text)}))),
        None => ref(&"splitcaps{idx}", &"INVALID")
    }};""")
    for idx, (pat, text, repl) in enumerate(REPLACE):
        p.append(f"""
    match regex_compile(&{yev_str(pat)}) {{
        Some(re) => ref(&"repl{idx}", &hex_of(
            &regex_replace_all(&re, &{yev_str(text)},
                               &{yev_str(repl)}))),
        None => ref(&"repl{idx}", &"INVALID")
    }};""")
    for idx, (pat, raw, _want) in enumerate(INVALID_TEXT):
        p.append(f"""
    if true {{
        let raw_list: List<Int> = {list(raw)!r};
        let text = bytes_of(&raw_list);
        match regex_compile(&{yev_str(pat)}) {{
            Some(re) => ref(&"invtext{idx}",
                            &span_str(&re, &text)),
            None => ref(&"invtext{idx}", &"INVALID")
        }};
    }}""".replace("'", ""))
    for idx, (raw, _want) in enumerate(VALID_UTF8):
        p.append(f"""
    if true {{
        let raw_list: List<Int> = {list(raw)!r};
        let text = bytes_of(&raw_list);
        ref(&"valid{idx}",
            &to_string(regex_is_valid_utf8(&text)));
    }}""".replace("'", ""))
    for idx, raw in enumerate(INVALID_PATTERNS_BYTES):
        p.append(f"""
    if true {{
        let raw_list: List<Int> = {list(raw)!r};
        let pat = bytes_of(&raw_list);
        match regex_compile(&pat) {{
            Some(re) => ref(&"invpat{idx}", &"VALID"),
            None => ref(&"invpat{idx}", &"INVALID")
        }};
    }}""".replace("'", ""))
    p.append(r'''
    // invalid bytes preserved by replace / split / find-all
    if true {
        var raw: List<Int> = [97, 255, 98, 254, 99];
        let text = bytes_of(&raw);
        match regex_compile(&"[a-c]") {
            Some(re) => {
                ref(&"inv_replace", &hex_of(
                    &regex_replace_all(&re, &text, &"X")));
                ref(&"inv_findall",
                    &join_ints(&regex_find_all(&re, &text)));
                ref(&"inv_split",
                    &join_hex(&regex_split(&re, &text)));
            },
            None => ref(&"inv_replace", &"INVALID")
        };
    }
    // iterator: spans, captures, sticky exhaustion, empty
    match regex_compile(&"\\w+") {
        Some(re) => {
            var it = regex_find_iter(&re, &"سلام عليكم 123");
            var out = "";
            var running = true;
            while running {
                match regex_find_next(&mut it) {
                    Some(span) => {
                        let (s, e) = span;
                        if out.len() > 0 { out += ";"; }
                        out += to_string(s) + "," + to_string(e);
                    },
                    None => { running = false; }
                };
            }
            match regex_find_next(&mut it) {
                Some(span) => { out += ";EXTRA"; },
                None => { out += ";END"; }
            };
            ref(&"iter_spans", &out);
        },
        None => ref(&"iter_spans", &"INVALID")
    };
    match regex_compile(&"(\\w+)@(\\w+)") {
        Some(re) => {
            var it = regex_find_iter(&re, &"سلام@عليكم x@y");
            var out = "";
            var running = true;
            while running {
                match regex_find_next_captures(&mut it) {
                    Some(caps) => {
                        if out.len() > 0 { out += ";"; }
                        out += join_ints(&caps);
                    },
                    None => { running = false; }
                };
            }
            ref(&"iter_caps", &out);
        },
        None => ref(&"iter_caps", &"INVALID")
    };
    match regex_compile(&"x*") {
        Some(re) => {
            var it = regex_find_iter(&re, &"سلام");
            var out = "";
            var running = true;
            while running {
                match regex_find_next(&mut it) {
                    Some(span) => {
                        let (s, e) = span;
                        if out.len() > 0 { out += ";"; }
                        out += to_string(s) + "," + to_string(e);
                    },
                    None => { running = false; }
                };
            }
            ref(&"iter_empty", &out);
        },
        None => ref(&"iter_empty", &"INVALID")
    };
    // replacement by function
    match regex_compile(&"(\\w+)@(\\w+)") {
        Some(re) => {
            ref(&"repl_fn", &hex_of(&regex_replace_all_fn(
                &re, &"سلام@عليكم و a@b",
                |caps: &List<Int>, text: &String| -> String {
                    return "[" + text.slice(caps[4], caps[5])
                        + "|" + text.slice(caps[2], caps[3])
                        + "]";
                })));
            ref(&"repl_fn_first", &hex_of(
                &regex_replace_first_fn(
                    &re, &"سلام@عليكم و a@b",
                    |caps: &List<Int>, text: &String| -> String {
                        return "<" + text.slice(caps[0], caps[1])
                            + ">";
                    })));
        },
        None => ref(&"repl_fn", &"INVALID")
    };
    match regex_compile(&"\\d+") {
        Some(re) => {
            var count = 0;
            let masked = regex_replace_all_fn(
                &re, &"١٢٣ و 456 و 7",
                |caps: &List<Int>, text: &String| -> String {
                    return "***";
                });
            ref(&"repl_fn_mask", &hex_of(&masked));
        },
        None => ref(&"repl_fn_mask", &"INVALID")
    };
    // multi-pattern set
    if true {
        var pats: List<String> = ["\\d+", "سلام", "[a-z]+",
                                  "عليكم|سلام"];
        match regex_set_compile(&pats) {
            Some(set) => {
                ref(&"set_len", &to_string(regex_set_len(&set)));
                ref(&"set_matches", &join_ints(
                    &regex_set_matches(&set, &"abc سلام 123")));
                match regex_set_search(&set, &"abc سلام 123") {
                    Some(found) => {
                        let (i, s, e) = found;
                        ref(&"set_search",
                            &(to_string(i) + "," + to_string(s)
                              + "," + to_string(e)));
                    },
                    None => ref(&"set_search", &"NONE")
                };
                match regex_set_search(&set, &"قل سلام") {
                    Some(found) => {
                        let (i, s, e) = found;
                        ref(&"set_search_tie",
                            &(to_string(i) + "," + to_string(s)
                              + "," + to_string(e)));
                    },
                    None => ref(&"set_search_tie", &"NONE")
                };
                ref(&"set_is_match", &to_string(
                    regex_set_is_match(&set, &"!!!")));
            },
            None => ref(&"set_len", &"INVALID")
        };
        var bad_pats: List<String> = ["ok", "a**"];
        match regex_set_compile(&bad_pats) {
            Some(set) => ref(&"set_bad", &"VALID"),
            None => ref(&"set_bad", &"INVALID")
        };
        var no_pats: List<String> = [];
        match regex_set_compile(&no_pats) {
            Some(set) => {
                ref(&"set_empty",
                    &(to_string(regex_set_len(&set)) + ":"
                      + to_string(regex_set_is_match(
                          &set, &"سلام"))));
            },
            None => ref(&"set_empty", &"INVALID")
        };
        var first_pats: List<String> = ["a|ab", "ab"];
        match regex_set_compile_first(&first_pats) {
            Some(set) => {
                match regex_set_search(&set, &"ab") {
                    Some(found) => {
                        let (i, s, e) = found;
                        ref(&"set_first",
                            &(to_string(i) + "," + to_string(s)
                              + "," + to_string(e)));
                    },
                    None => ref(&"set_first", &"NONE")
                };
            },
            None => ref(&"set_first", &"INVALID")
        };
    }
    // escape round-trip with Arabic + metacharacters
    if true {
        let literal = "سلام.عليكم+123?";
        let pat = regex_escape(&literal);
        ref(&"escape_hex", &hex_of(&pat));
        ref(&"escape_match", &to_string(
            regex_match_str(&pat, &literal)
            && !regex_match_str(&pat, &"سلامxعليكم+123?")));
    }
    // catastrophic pattern stays linear, Arabic alphabet
    match regex_compile(&"(س+)+$") {
        Some(re) => {
            var hard = "";
            var hi = 0;
            while hi < 40 { hard += "س"; hi = hi + 1; }
            hard += "x";
            ref(&"catastrophic", &span_str(&re, &hard));
        },
        None => ref(&"catastrophic", &"INVALID")
    };
    // word helpers with Arabic
    match regex_search_word(&"سلام", &"قل سلام عليكم") {
        Some(span) => {
            let (s, e) = span;
            ref(&"search_word",
                &(to_string(s) + "," + to_string(e)));
        },
        None => ref(&"search_word", &"NONE")
    };
    match regex_find_all_words(&"\\w+", &"سلام، عليكم!") {
        Some(words) => ref(&"find_words", &join_hex(&words)),
        None => ref(&"find_words", &"INVALID")
    };
    match regex_compile(&"\\s+") {
        Some(re) => {
            ref(&"split_limit", &join_hex(&regex_split_limit(
                &re, &"سلام عليكم أهلا وسهلا", 2)));
            ref(&"split_limit1", &join_hex(&regex_split_limit(
                &re, &"سلام عليكم", 1)));
            ref(&"split_limit0", &join_hex(&regex_split_limit(
                &re, &"سلام عليكم", 0)));
        },
        None => ref(&"split_limit", &"INVALID")
    };
    match regex_compile(&"\\d+") {
        Some(re) => {
            ref(&"replace_limit", &hex_of(&regex_replace_limit(
                &re, &"١ و ٢ و ٣", &"#", 2)));
            ref(&"replace_limit0", &hex_of(&regex_replace_limit(
                &re, &"١ و ٢", &"#", 0)));
        },
        None => ref(&"replace_limit", &"INVALID")
    };
    // codepoint predicates
    ref(&"predicates", &(to_string(regex_is_unicode_word_cp(0x64b))
        + "," + to_string(regex_is_unicode_word_cp(0xb2))
        + "," + to_string(regex_is_unicode_digit_cp(0x661))
        + "," + to_string(regex_is_unicode_space_cp(0xa0))
        + "," + to_string(regex_is_unicode_space_cp(0x1c))));
    return 0;
}
''')
    return "\n".join(p)


def developer_trial():
    return f'''
import "{ROOT}/std/regex.yev";
fn main() -> Int {{
    // Outside developer: parse an Arabic log line, list its
    // words with the iterator, mask numbers, split key=value.
    let log = "2026-12-25 خطأ: فشل الاتصال ٣ مرات";
    match regex_compile(
            &"^(\\\\d{{4}})-(\\\\d{{2}})-(\\\\d{{2}}) (\\\\w+): (.+)$") {{
        Some(re) => {{
            match regex_capture_strings(&re, &log) {{
                Some(parts) => println("TRIAL log=" + parts[1]
                    + "|" + parts[4] + "|" + parts[5]),
                None => println("TRIAL log=NONE")
            }};
        }},
        None => println("TRIAL log=INVALID")
    }};
    match regex_compile(&"\\\\b\\\\w+\\\\b") {{
        Some(re) => {{
            var it = regex_find_iter(&re, &"سلام، عليكم! أهلا");
            var words = "";
            var running = true;
            while running {{
                match regex_find_next(&mut it) {{
                    Some(span) => {{
                        let (s, e) = span;
                        if words.len() > 0 {{ words += "/"; }}
                        words += "سلام، عليكم! أهلا".slice(s, e);
                    }},
                    None => {{ running = false; }}
                }};
            }}
            println("TRIAL words=" + words);
            println("TRIAL masked=" + regex_replace_all_fn(
                &re, &"الرمز ١٢٣٤ والرمز 5678",
                |caps: &List<Int>, text: &String| -> String {{
                    let word = text.slice(caps[0], caps[1]);
                    match regex_compile(&"^\\\\d+$") {{
                        Some(digits) => {{
                            if regex_full_match(&digits, &word) {{
                                return "***";
                            }}
                            return word;
                        }},
                        None => {{ return word; }}
                    }};
                }}));
        }},
        None => println("TRIAL words=INVALID")
    }};
    match regex_compile(&"\\\\s*=\\\\s*") {{
        Some(re) => {{
            let parts = regex_split(&re, &"الاسم = إبراهيم");
            println("TRIAL kv=" + parts[0] + "|" + parts[1]);
        }},
        None => println("TRIAL kv=INVALID")
    }};
    var pats: List<String> = ["خطأ", "تحذير", "\\\\d+"];
    match regex_set_compile(&pats) {{
        Some(set) => {{
            match regex_set_search(&set, &"تحذير: ٣ محاولات") {{
                Some(found) => {{
                    let (i, s, e) = found;
                    println("TRIAL set=" + to_string(i) + ","
                        + to_string(s) + "," + to_string(e));
                }},
                None => println("TRIAL set=NONE")
            }};
        }},
        None => println("TRIAL set=INVALID")
    }};
    return 0;
}}
'''


def check_tables():
    """Verify embedded tables against unicodedata (15.0.0).
    The tables are UCD 15.1.0, so codepoints unassigned in
    15.0 may be assigned in the tables; every other category
    must agree exactly."""
    src = (ROOT / "std" / "regex.yev").read_text(encoding="utf-8")

    def table(name):
        m = re.search(r"fn %s\(\) -> List<Int> \{\s*return \[(.*?)\];"
                      % re.escape(name), src, re.S)
        assert m, name
        return [int(x) for x in re.findall(r"\d+", m.group(1))]

    def ranges(name):
        flat = table(name)
        return list(zip(flat[::2], flat[1::2]))

    def contains(rs, cp):
        lo, hi = 0, len(rs) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if cp < rs[mid][0]:
                hi = mid - 1
            elif cp > rs[mid][1]:
                lo = mid + 1
            else:
                return True
        return False

    cats = ["Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Me",
            "Nd", "Nl", "No", "Pc", "Pd", "Ps", "Pe", "Pi",
            "Pf", "Po", "Sm", "Sc", "Sk", "So", "Zs", "Zl",
            "Zp", "Cc", "Cf", "Cs", "Co", "Cn"]
    cat_of = {}
    for c in cats:
        for lo, hi in ranges(f"regex_unicode_ranges_{c}"):
            for cp in range(lo, hi + 1):
                cat_of[cp] = c
    py_cats = [unicodedata.category(chr(cp))
               for cp in range(0x110000)]
    diffs = []
    for cp in range(0x110000):
        py = py_cats[cp]
        ours = cat_of.get(cp, "Cn")
        if py != ours:
            diffs.append((cp, py, ours))
    # Only 15.1 additions: unassigned in Python's 15.0.
    exact("table_category_diffs_only_new",
          all(py == "Cn" for _cp, py, _o in diffs), True)
    exact("table_category_diff_count_positive",
          0 < len(diffs) < 5000, True)
    # Nd must match Python exactly on shared assignments.
    nd = ranges("regex_unicode_digit_ranges")
    exact("table_nd", all(
        contains(nd, cp) == (py_cats[cp] == "Nd")
        for cp in range(0x110000) if py_cats[cp] != "Cn"), True)
    # Space is exactly the White_Space property list.
    exact("table_space", ranges("regex_unicode_space_ranges"),
          [(9, 13), (32, 32), (133, 133), (160, 160),
           (5760, 5760), (8192, 8202), (8232, 8233), (8239, 8239),
           (8287, 8287), (12288, 12288)])
    # Word: every L/M/Nd/Pc codepoint is word; no No/Zs/Po
    # (except the Alphabetic marks checked by category) is.
    word = ranges("regex_unicode_word_ranges")
    exact("table_word_includes",
          all(contains(word, cp) for cp in range(0x110000)
              if py_cats[cp][0] in "LM"
              or py_cats[cp] in ("Nd", "Pc")),
          True)
    exact("table_word_excludes_no",
          any(contains(word, cp) for cp in range(0x110000)
              if py_cats[cp] == "No"), False)
    exact("table_word_join_control",
          contains(word, 0x200C) and contains(word, 0x200D), True)
    # Alphabetic includes all L and Nl.
    alpha = ranges("regex_unicode_alphabetic_ranges")
    exact("table_alpha_includes",
          all(contains(alpha, cp) for cp in range(0x110000)
              if py_cats[cp][0] == "L" or py_cats[cp] == "Nl"),
          True)
    # Fold pairs: agree with Python casefold wherever that is
    # a single codepoint; multi-codepoint full folds keep the
    # simple fold (or identity), never a wrong single.
    flat = table("regex_unicode_fold_pairs")
    fold = dict(zip(flat[::2], flat[1::2]))
    bad = []
    for cp in range(0x110000):
        cf = chr(cp).casefold()
        simple = fold.get(cp, cp)
        if len(cf) == 1 and ord(cf) != simple:
            bad.append(cp)
    exact("table_fold_vs_casefold", bad, [])
    exact("table_fold_sigma", fold.get(0x3A3), 0x3C3)
    exact("table_fold_final_sigma", fold.get(0x3C2), 0x3C3)
    exact("table_fold_kelvin", fold.get(0x212A), 0x6B)
    exact("table_fold_dotted_i_absent", 0x130 in fold, False)
    return len(diffs)


def check_refs(refs):
    exact("version", refs.get("version"), "15.1.0")
    for idx, (pat, text) in enumerate(FIRST_CASES):
        m = re.search(pat, text)
        exact(f"first{idx} {pat!r} {text!r}",
              refs.get(f"first{idx}"), byte_caps(text, m))
    for idx, (pat, text) in enumerate(LONGEST_CASES):
        exact(f"long{idx} {pat!r} {text!r}",
              refs.get(f"long{idx}"),
              byte_span(text, longest_span(pat, text)))
    for idx, (pat, text, want) in enumerate(CURATED):
        exact(f"cur{idx} {pat!r} {text!r}",
              refs.get(f"cur{idx}"), want)
    for idx, pat in enumerate(INVALID):
        exact(f"bad{idx} {pat!r}", refs.get(f"bad{idx}"), "INVALID")
    for idx, (pat, text) in enumerate(FINDALL):
        want = []
        for m in re.finditer(pat, text):
            want += [str(len(text[:m.start()].encode())),
                     str(len(text[:m.end()].encode()))]
        exact(f"find{idx} {pat!r}", refs.get(f"find{idx}"),
              ",".join(want))
    for idx, (pat, text) in enumerate(SPLIT):
        want = "|".join(s.encode().hex()
                        for s in re.split(pat, text))
        exact(f"split{idx} {pat!r}", refs.get(f"split{idx}"), want)
    for idx, (pat, text) in enumerate(SPLIT_CAPS):
        want = "|".join((s or "").encode().hex()
                        for s in re.split(pat, text))
        exact(f"splitcaps{idx} {pat!r}",
              refs.get(f"splitcaps{idx}"), want)
    for idx, (pat, text, repl) in enumerate(REPLACE):
        py_repl = re.sub(r"\$(\d)", r"\\g<\1>", repl)
        py_repl = re.sub(r"\$\{(\w+)\}", r"\\g<\1>", py_repl)
        want = re.sub(pat, py_repl, text).encode().hex()
        exact(f"repl{idx} {pat!r}", refs.get(f"repl{idx}"), want)
    for idx, (pat, raw, want) in enumerate(INVALID_TEXT):
        exact(f"invtext{idx} {pat!r} {raw!r}",
              refs.get(f"invtext{idx}"), want)
    for idx, (raw, want) in enumerate(VALID_UTF8):
        exact(f"valid{idx} {raw!r}", refs.get(f"valid{idx}"), want)
    for idx, raw in enumerate(INVALID_PATTERNS_BYTES):
        exact(f"invpat{idx} {raw!r}",
              refs.get(f"invpat{idx}"), "INVALID")
    exact("inv_replace", refs.get("inv_replace"),
          b"X\xffX\xfeX".hex())
    exact("inv_findall", refs.get("inv_findall"), "0,1,2,3,4,5")
    exact("inv_split", refs.get("inv_split"),
          "|".join(x.hex() for x in
                   [b"", b"\xff", b"\xfe", b""]))
    # iterator expectations from Python finditer (byte spans)
    text = "سلام عليكم 123"
    want = ";".join(byte_span(text, m.span())
                    for m in re.finditer(r"\w+", text)) + ";END"
    exact("iter_spans", refs.get("iter_spans"), want)
    text = "سلام@عليكم x@y"
    want = ";".join(byte_caps(text, m) for m in
                    re.finditer(r"(\w+)@(\w+)", text))
    exact("iter_caps", refs.get("iter_caps"), want)
    text = "سلام"
    want = ";".join(byte_span(text, m.span())
                    for m in re.finditer(r"x*", text))
    exact("iter_empty", refs.get("iter_empty"), want)
    exact("repl_fn", refs.get("repl_fn"),
          "[عليكم|سلام] و [b|a]".encode().hex())
    exact("repl_fn_first", refs.get("repl_fn_first"),
          "<سلام@عليكم> و a@b".encode().hex())
    exact("repl_fn_mask", refs.get("repl_fn_mask"),
          "*** و *** و ***".encode().hex())
    exact("set_len", refs.get("set_len"), "4")
    exact("set_matches", refs.get("set_matches"), "0,1,2,3")
    exact("set_search", refs.get("set_search"), "2,0,3")
    # سلام at byte 5: pattern 1 and 3 both match 5..13,
    # lowest index wins the tie.
    exact("set_search_tie", refs.get("set_search_tie"), "1,5,13")
    exact("set_is_match", refs.get("set_is_match"), "false")
    exact("set_bad", refs.get("set_bad"), "INVALID")
    exact("set_empty", refs.get("set_empty"), "0:false")
    # first mode: "a|ab" matches 0..1, "ab" matches 0..2;
    # longest end wins across the set.
    exact("set_first", refs.get("set_first"), "1,0,2")
    exact("escape_match", refs.get("escape_match"), "true")
    exact("catastrophic", refs.get("catastrophic"), "NONE")
    exact("search_word", refs.get("search_word"), "5,13")
    exact("find_words", refs.get("find_words"),
          "سلام".encode().hex() + "|" + "عليكم".encode().hex())
    exact("split_limit", refs.get("split_limit"),
          "سلام".encode().hex() + "|"
          + "عليكم أهلا وسهلا".encode().hex())
    exact("split_limit1", refs.get("split_limit1"),
          "سلام عليكم".encode().hex())
    exact("split_limit0", refs.get("split_limit0"), "")
    exact("replace_limit", refs.get("replace_limit"),
          "# و # و ٣".encode().hex())
    exact("replace_limit0", refs.get("replace_limit0"),
          "# و #".encode().hex())
    exact("predicates", refs.get("predicates"),
          "true,false,true,true,false")


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    diffs = check_tables()
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        src_path = td / "probe.yev"
        exe = td / "probe"
        src_path.write_text(build_program(), encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
        refs = {}
        for line in out.split("\n"):
            if line.startswith("REF "):
                key, _, value = line[4:].partition("=")
                refs[key] = value
        check_refs(refs)

        trial_src = td / "trial.yev"
        trial_exe = td / "trial"
        trial_src.write_text(developer_trial(), encoding="utf-8")
        run([str(YEVC), "build", str(trial_src), "-o",
             str(trial_exe)], cwd=ROOT)
        trial_out = run([str(trial_exe)], cwd=ROOT)
        for want in ("TRIAL log=2026|خطأ|فشل الاتصال ٣ مرات",
                     "TRIAL words=سلام/عليكم/أهلا",
                     "TRIAL masked=الرمز *** والرمز ***",
                     "TRIAL kv=الاسم|إبراهيم",
                     "TRIAL set=1,0,10"):
            exact(f"trial {want[:24]}", want in trial_out, True)
    print(f"check_deepen11_regex PASSED "
          f"({REF_COUNT[0]} REF comparisons, "
          f"{diffs} UCD 15.1 category additions vs "
          f"unicodedata {unicodedata.unidata_version})")


if __name__ == "__main__":
    main()
