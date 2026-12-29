#!/usr/bin/env python3
"""Closure batch 69, track C: Arabic-safe char API.

Base audit (448c7b1): String.len() is bytes (سلام = 8),
slice/byte_at are byte-based and trap inside a
multi-byte character, `for b in s` iterates bytes,
s[0] is E102, and there was no char_count/char_at at
all (E101). std/text had codepoint helpers and strict
UAX #29 graphemes (لا = 2 graphemes), but no Char
API, no lam-alef cluster unit, and slicing invalid
UTF-8 at a char offset could trap in the runtime
slice. This script pins the new API:

  core String: byte_len, byte_slice, char_count,
    char_at/first_char/last_char -> Option<Char>,
    chars() -> List<Char>, slice_chars (clamped,
    never traps), is_valid_utf8.
  std/text: text_char_* wrappers, text_cluster_*
    (grapheme boundaries + lam-alef merge),
    text_first/last_grapheme, safe slicing of
    invalid UTF-8.
  Stage 0 and the self-hosted checker/compiler agree
  on the core methods (dual-compiler probe); the
  self-hosted parser/checker/compiler accept the
  example and reject redefining a String builtin.

Host-only; no phone proof is claimed.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
YEVC = pathlib.Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))

FAILURES = []


def check(name, ok, detail=""):
    if ok:
        print(f"ok {name}")
    else:
        print(f"FAIL {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=900):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout)


PROBE = r'''
import "std/text.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + to_string(v));
}
fn ks(k: &String, v: &String) -> Unit {
    println(k + "=" + v);
}
fn oc(c: Option<Char>) -> Int {
    match c {
        Option::Some(v) => toInt(v),
        Option::None => 0 - 1
    }
}
fn os_(c: Option<String>) -> String {
    match c {
        Option::Some(v) => v,
        Option::None => "<none>"
    }
}
pure fn pure_count(s: &String) -> Int {
    return s.char_count() + s.byte_len();
}
fn main() -> Int {
    let s = "سلام";
    kv(&"salam_bytes", s.byte_len());
    kv(&"salam_len", s.len());
    kv(&"salam_chars", s.char_count());
    kv(&"salam_clusters", text_cluster_count(&s));
    kv(&"salam_graphemes", grapheme_count(&s));
    kv(&"salam_first", oc(s.first_char()));
    kv(&"salam_last", oc(s.last_char()));
    kv(&"salam_char1", oc(s.char_at(1)));
    kv(&"salam_char_oob", oc(s.char_at(4)));
    kv(&"salam_char_neg", oc(s.char_at(0 - 1)));
    ks(&"salam_slice_chars", &s.slice_chars(1, 3));
    ks(&"salam_slice_chars_neg", &s.slice_chars(0 - 3, 99));
    ks(&"salam_slice_clusters", &text_slice_clusters(&s, 1, 2));
    ks(&"salam_slice_clusters_neg",
       &text_slice_clusters(&s, 0 - 2, 99));
    ks(&"salam_reverse_clusters", &text_reverse_clusters(&s));
    ks(&"salam_reverse_chars", &text_reverse_chars(&s));
    ks(&"salam_cluster1", &os_(text_cluster_at(&s, 1)));
    ks(&"salam_cluster_oob", &os_(text_cluster_at(&s, 3)));
    ks(&"salam_first_cluster", &os_(text_first_cluster(&s)));
    ks(&"salam_last_cluster", &os_(text_last_cluster(&s)));
    kv(&"salam_byte_off_cluster2",
       text_byte_offset_of_cluster(&s, 2));
    kv(&"salam_cluster_of_byte4",
       text_cluster_index_of_byte(&s, 4));
    kv(&"salam_cluster_of_byte3",
       text_cluster_index_of_byte(&s, 3));
    kv(&"pure_count", pure_count(&s));
    let f = s.char_count;
    kv(&"bound_char_count", f());
    let g = s.slice_chars;
    ks(&"bound_slice_chars", &g(0, 2));
    var joined = "";
    for c in s.chars() {
        joined = joined + to_string(c);
    }
    ks(&"chars_join", &joined);
    var parts = "";
    for cl in text_clusters(&s) {
        parts = parts + "[" + cl + "]";
    }
    ks(&"cluster_parts", &parts);
    // Shadda / harakat stay with their letter.
    let sh = "بّ";
    kv(&"shadda_bytes", sh.byte_len());
    kv(&"shadda_chars", sh.char_count());
    kv(&"shadda_clusters", text_cluster_count(&sh));
    kv(&"shadda_graphemes", grapheme_count(&sh));
    ks(&"shadda_slice_cluster", &text_slice_clusters(&sh, 0, 1));
    // Lam-alef: one cluster, two graphemes, all alefs,
    // marks between lam and alef included.
    kv(&"lam_alef_clusters", text_cluster_count(&"لا"));
    kv(&"lam_alef_graphemes", grapheme_count(&"لا"));
    kv(&"lam_alef_madda", text_cluster_count(&"لآ"));
    kv(&"lam_alef_hamza_above", text_cluster_count(&"لأ"));
    kv(&"lam_alef_hamza_below", text_cluster_count(&"لإ"));
    kv(&"lam_marks_alef", text_cluster_count(&"لًّا"));
    kv(&"lam_marks_alef_chars", "لًّا".char_count());
    ks(&"lam_alef_slice", &text_slice_clusters(&"xلاy", 1, 2));
    // Mixed Arabic / English / digits.
    let mixed = "aس1";
    kv(&"mixed_bytes", mixed.byte_len());
    kv(&"mixed_chars", mixed.char_count());
    kv(&"mixed_clusters", text_cluster_count(&mixed));
    kv(&"mixed_char1", oc(mixed.char_at(1)));
    // Emoji ZWJ, flag pair, combining Latin, Indic
    // virama conjunct.
    kv(&"family_chars", "👨‍👩‍👧".char_count());
    kv(&"family_clusters", text_cluster_count(&"👨‍👩‍👧"));
    kv(&"flag_chars", "🇪🇬".char_count());
    kv(&"flag_clusters", text_cluster_count(&"🇪🇬"));
    kv(&"e_acute_chars", "é".char_count());
    kv(&"e_acute_clusters", text_cluster_count(&"é"));
    kv(&"indic_chars", "क्ष".char_count());
    kv(&"indic_clusters", text_cluster_count(&"क्ष"));
    // Empty and out of range.
    let e = "";
    kv(&"empty_chars", e.char_count());
    kv(&"empty_clusters", text_cluster_count(&e));
    kv(&"empty_first", oc(e.first_char()));
    kv(&"empty_last", oc(e.last_char()));
    ks(&"empty_slice", &e.slice_chars(0, 5));
    ks(&"slice_reversed", &s.slice_chars(3, 1));
    ks(&"slice_oob", &s.slice_chars(99, 100));
    ks(&"slice_all_clamped", &s.slice_chars(0 - 99, 99));
    // Byte APIs keep their exact meaning.
    ks(&"byte_slice", &s.byte_slice(0, 2));
    kv(&"byte_at0", s.byte_at(0));
    var byte_n = 0;
    for b in s {
        byte_n = byte_n + 1;
    }
    kv(&"for_in_bytes", byte_n);
    // Invalid UTF-8: each invalid byte is one char,
    // slicing preserves bytes and never traps.
    let inv = byte_string(255) + "a" + byte_string(216);
    kv(&"inv_bytes", inv.byte_len());
    kv(&"inv_chars", inv.char_count());
    kv(&"inv_valid", if inv.is_valid_utf8() { 1 } else { 0 });
    kv(&"inv_char0", oc(inv.char_at(0)));
    kv(&"inv_slice_len", inv.slice_chars(1, 3).byte_len());
    kv(&"inv_slice_byte1", inv.slice_chars(1, 3).byte_at(1));
    let surr = byte_string(237) + byte_string(160)
        + byte_string(128);
    kv(&"surr_chars", surr.char_count());
    kv(&"surr_valid", if surr.is_valid_utf8() { 1 } else { 0 });
    kv(&"surr_slice_len", surr.slice_chars(1, 2).byte_len());
    kv(&"surr_slice_byte", surr.slice_chars(1, 2).byte_at(0));
    kv(&"surr_text_slice_byte",
       text_slice_chars(&surr, 1, 2).byte_at(0));
    var seg_total = 0;
    for part in graphemes(&surr) {
        seg_total = seg_total + part.byte_len();
    }
    kv(&"surr_grapheme_bytes", seg_total);
    let over = byte_string(192) + byte_string(128);
    kv(&"overlong_chars", over.char_count());
    kv(&"overlong_valid",
       if over.is_valid_utf8() { 1 } else { 0 });
    kv(&"valid_arabic", if s.is_valid_utf8() { 1 } else { 0 });
    kv(&"text_valid", if text_is_valid_utf8(&s) { 1 } else { 0 });
    kv(&"text_char_count", text_char_count(&s));
    kv(&"text_chars_len", text_chars(&s).len());
    kv(&"text_first_grapheme_len",
       os_(text_first_grapheme(&s)).byte_len());
    ks(&"text_last_grapheme", &os_(text_last_grapheme(&s)));
    return 0;
}
'''

EXPECT = {
    "salam_bytes": "8", "salam_len": "8",
    "salam_chars": "4", "salam_clusters": "3",
    "salam_graphemes": "4", "salam_first": "1587",
    "salam_last": "1605", "salam_char1": "1604",
    "salam_char_oob": "-1", "salam_char_neg": "-1",
    "salam_slice_chars": "لا",
    "salam_slice_chars_neg": "لام",
    "salam_slice_clusters": "لا",
    "salam_slice_clusters_neg": "لام",
    "salam_reverse_clusters": "ملاس",
    "salam_reverse_chars": "مالس",
    "salam_cluster1": "لا", "salam_cluster_oob": "<none>",
    "salam_first_cluster": "س", "salam_last_cluster": "م",
    "salam_byte_off_cluster2": "6",
    "salam_cluster_of_byte4": "-1",
    "salam_cluster_of_byte3": "-1",
    "pure_count": "12", "bound_char_count": "4",
    "bound_slice_chars": "سل", "chars_join": "سلام",
    "cluster_parts": "[س][لا][م]",
    "shadda_bytes": "4", "shadda_chars": "2",
    "shadda_clusters": "1", "shadda_graphemes": "1",
    "shadda_slice_cluster": "بّ",
    "lam_alef_clusters": "1", "lam_alef_graphemes": "2",
    "lam_alef_madda": "1", "lam_alef_hamza_above": "1",
    "lam_alef_hamza_below": "1", "lam_marks_alef": "1",
    "lam_marks_alef_chars": "4", "lam_alef_slice": "لا",
    "mixed_bytes": "4", "mixed_chars": "3",
    "mixed_clusters": "3", "mixed_char1": "1587",
    "family_chars": "5", "family_clusters": "1",
    "flag_chars": "2", "flag_clusters": "1",
    "e_acute_chars": "2", "e_acute_clusters": "1",
    "indic_chars": "3", "indic_clusters": "1",
    "empty_chars": "0", "empty_clusters": "0",
    "empty_first": "-1", "empty_last": "-1",
    "empty_slice": "", "slice_reversed": "",
    "slice_oob": "", "slice_all_clamped": "سلام",
    "byte_slice": "س", "byte_at0": "216",
    "for_in_bytes": "8",
    "inv_bytes": "3", "inv_chars": "3", "inv_valid": "0",
    "inv_char0": "255", "inv_slice_len": "2",
    "inv_slice_byte1": "216",
    "surr_chars": "3", "surr_valid": "0",
    "surr_slice_len": "1", "surr_slice_byte": "160",
    "surr_text_slice_byte": "160",
    "surr_grapheme_bytes": "3",
    "overlong_chars": "2", "overlong_valid": "0",
    "valid_arabic": "1", "text_valid": "1",
    "text_char_count": "4", "text_chars_len": "4",
    "text_first_grapheme_len": "2",
    "text_last_grapheme": "م",
}

# Core-only probe for Stage 0 vs self-host parity
# (no std import: the self-hosted compiler compiles
# the same source and must print the same lines).
PARITY = r'''
fn oc(c: Option<Char>) -> Int {
    match c {
        Option::Some(v) => toInt(v),
        Option::None => 0 - 1
    }
}
fn main() -> Int {
    let s = "سلام";
    println(s.byte_len());
    println(s.char_count());
    println(oc(s.first_char()));
    println(oc(s.last_char()));
    println(oc(s.char_at(2)));
    println(oc(s.char_at(0 - 1)));
    println(s.slice_chars(1, 3));
    println(s.slice_chars(0 - 2, 99));
    println(s.byte_slice(0, 2));
    println(s.is_valid_utf8());
    var joined = "";
    for c in s.chars() {
        joined = joined + to_string(c);
    }
    println(joined);
    let f = s.char_count;
    println(f());
    let inv = byte_string(237) + byte_string(160)
        + byte_string(128);
    println(inv.char_count());
    println(inv.is_valid_utf8());
    println(inv.slice_chars(1, 2).byte_at(0));
    println("بّ".char_count());
    println("".char_count());
    println(oc("".first_char()));
    return 0;
}
'''
PARITY_EXPECT = (
    "8\n4\n1587\n1605\n1575\n-1\nلا\nام\nس\ntrue\n"
    "سلام\n4\n3\nfalse\n160\n2\n0\n-1\n")

NEGATIVE = [
    ("redefine_char_count",
     "impl String {\n"
     "    fn char_count(self: &Self) -> Int { return 0; }\n"
     "}\nfn main() -> Int { return 0; }\n", "E101"),
    ("char_at_arity",
     "fn main() -> Int {\n"
     "    println(\"x\".char_at());\n    return 0;\n}\n",
     "E102"),
    ("slice_chars_type",
     "fn main() -> Int {\n"
     "    println(\"x\".slice_chars(\"a\", 1));\n"
     "    return 0;\n}\n", "E102"),
    ("index_string",
     "fn main() -> Int {\n"
     "    let s = \"سلام\";\n    println(s[0]);\n"
     "    return 0;\n}\n", "E102"),
]


def main():
    check("yevc exists", YEVC.exists(), str(YEVC))
    for rel, marker in (
            ("src/checker.rs", "Closure69-c"),
            ("src/yir.rs", "string_char_method"),
            ("std/text.yev", "text_cluster_boundaries"),
            ("selfhost/checker.yev", "Closure69-c"),
            ("selfhost/compiler.yev", "yev_str_char_op"),
            ("selfhost/parser.yev", "Closure69-c")):
        text = (ROOT / rel).read_text()
        check(f"marker {rel}", marker in text)
    check("162 std units (44 added after closure69)",
          len(list((ROOT / "std").glob("*.yev"))) == 162)

    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        src = tmp / "probe.yev"
        src.write_text(PROBE.replace(
            'import "std/', f'import "{ROOT}/std/'))
        exe = tmp / "probe"
        r = run([str(YEVC), "build", str(src), "-o", str(exe)])
        check("probe builds", r.returncode == 0,
              r.stdout + r.stderr)
        out = run([str(exe)]).stdout if r.returncode == 0 else ""
        got = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                got[k.strip()] = v.strip()
        for k, v in EXPECT.items():
            check(f"probe {k}", got.get(k) == v,
                  f"got {got.get(k)!r} want {v!r}")

        # Example builds, runs, fmt idempotent.
        example = ROOT / "examples" / "closure69_c.yev"
        exe = tmp / "example"
        r = run([str(YEVC), "build", str(example),
                 "-o", str(exe)])
        check("example builds", r.returncode == 0,
              r.stdout + r.stderr)
        out = run([str(exe)]).stdout if r.returncode == 0 else ""
        for line in ("bytes=8", "chars=4", "clusters=3",
                     "graphemes=4", "slice_clusters=لا",
                     "cluster_parts=[س][لا][م]",
                     "shadda_clusters=1", "valid=true"):
            check(f"example {line}", line in out, out)
        r = run([str(YEVC), "fmt", str(example)])
        check("example fmt", r.returncode == 0, r.stderr)
        fmt1 = tmp / "fmt1.yev"
        fmt1.write_text(r.stdout)
        r2 = run([str(YEVC), "fmt", str(fmt1)])
        check("example fmt idempotent",
              r2.stdout == r.stdout, r2.stderr)

        # Self-hosted tools, built sequentially.
        tools = {}
        for tool in ("parser", "checker", "compiler"):
            exe = tmp / f"sh-{tool}"
            r = run([str(YEVC), "build",
                     str(ROOT / "selfhost" / f"{tool}.yev"),
                     "-o", str(exe)])
            check(f"selfhost {tool} builds",
                  r.returncode == 0, r.stdout + r.stderr)
            tools[tool] = str(exe)

        def selfhost_run(f):
            if not pathlib.Path(tools["compiler"]).exists():
                return "<no compiler>", ""
            rc = run([tools["compiler"], str(f)])
            if rc.returncode != 0:
                return "<compile failed>", rc.stderr
            asm = tmp / (f.stem + ".s")
            asm.write_text(rc.stdout)
            exe = tmp / (f.stem + "_sh")
            ra = run([str(YEVC), "assemble", str(asm),
                      "-o", str(exe)])
            if ra.returncode != 0:
                return "<assemble failed>", ra.stderr
            return run([str(exe)]).stdout, ""

        par = tmp / "parity.yev"
        par.write_text(PARITY)
        r0 = run([str(YEVC), "check", str(par)])
        rp = run([tools["parser"], str(par), "--compact"])
        rc = run([tools["checker"], str(par)])
        check("parity accept (stage0/parser/checker)",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr)
        exe0 = tmp / "parity_stage0"
        r = run([str(YEVC), "build", str(par), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        out_sh, err = selfhost_run(par)
        check("parity stage0 output", out0 == PARITY_EXPECT,
              repr(out0))
        check("parity selfhost output matches",
              out_sh == PARITY_EXPECT,
              f"selfhost={out_sh!r} err={err[-500:]!r}")

        for name, text, code in NEGATIVE:
            f = tmp / f"neg_{name}.yev"
            f.write_text(text)
            r0 = run([str(YEVC), "check", str(f)])
            rc = run([tools["checker"], str(f)])
            rcomp = run([tools["compiler"], str(f)])
            check(f"negative {name} rejected ({code})",
                  r0.returncode != 0 and rc.returncode != 0
                  and rcomp.returncode != 0
                  and code in (r0.stdout + r0.stderr),
                  f"stage0={r0.returncode} "
                  f"checker={rc.returncode} "
                  f"compiler={rcomp.returncode}\n"
                  + r0.stdout + r0.stderr
                  + rc.stdout + rc.stderr
                  + rcomp.stderr[-500:])

    if FAILURES:
        print(f"closure69-c FAIL ({len(FAILURES)} failures)")
        return 1
    print("closure69-c OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
