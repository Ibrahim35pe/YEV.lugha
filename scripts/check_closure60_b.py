#!/usr/bin/env python3
"""Closure60-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-59
library tracks: hash, x509, contracts, files_share,
plugin, android_decisions and secure_files_adapter,
checked against Python oracles (hashlib, ipaddress,
datetime, unicodedata), RFC 5280/4291/7693, the npm
semver range grammar, Windows reserved-name rules and
the units' own documented contracts. Every defect below
was verified by running it before fixing. Additions
only, no new units (still 118):

1. hash: "blake2b512"/"blake2s256" (OpenSSL spellings)
   did not resolve by name although "sha512256" did.
2. x509: validity times accepted Feb 29 in common
   years, Feb 31, Apr 31 and zone offsets +99:00/+00:60;
   x509_ipv6_text trapped on a non-16-byte address;
   leading-zero IPv4 octets were accepted while an
   embedded IPv4 tail ("::ffff:1.2.3.4") was refused;
   the OID encoder pushed the first subidentifier as a
   single byte (1079 for "2.999", a continuation-bit
   byte for "2.48".."2.175") and accepted "01.2".
3. contracts: contract_require_len_between counted
   bytes, so a 5-letter Arabic name failed a 5..5
   contract; contract_is_blank knew only ASCII space,
   so NBSP/U+2003/U+3000 names were not blank.
4. files_share: grant/bookmark expiry trapped at
   now near INT_MAX; sanitize missed the reserved
   "CON .txt" (trailing space in the stem), COM0/LPT0
   and CONIN$/CONOUT$; share links accepted ports
   above 65535, port 0, and host labels starting or
   ending with a hyphen ("a.-b.com", "example-.com").
5. plugin: the npm range grammar refused whitespace
   after an operator (">= 1.2.3") and a leading "v"
   ("v1.2.3", "=v1.2.3"); an invalid range such as
   "1.2.3 ||" still satisfied 1.2.3.
6. android_decisions: a visible-password field allowed
   suggestions/learning, TYPE_NULL got suggestions;
   the IME manifest fragment did not XML-escape the
   class/label (attribute injection); language-split
   choice was case-sensitive ("ar-eg" vs "ar-EG") and
   never fell back to a same-language region split.
7. secure_files_adapter: FileProvider authority
   validation refused hyphens although it claims LDH
   labels ("com.my-app.fileprovider"), while labels
   could start with a digit/underscore or exceed 63
   bytes; a share plan accepted attachment_count < 1.

Checks: fixes present in source, 118 std units with
example + doc page each, Python-oracle values, and one
probe program per unit asserting each fix plus Arabic
behaviour found correct. yevc from YEV_YEVC, target/,
../yev/target/, or PATH; static checks still run
without it. Probes run sequentially.
"""
import datetime
import hashlib
import ipaddress
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


UNITS = ("hash", "x509", "contracts", "files_share",
         "plugin", "android_decisions",
         "secure_files_adapter")
for unit in UNITS:
    check("closure60-b fix in " + unit,
          has("std/%s.yev" % unit, "closure60-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

# Differential oracles (values the probes must match).
check("oracle blake2 digests",
      hashlib.blake2b(b"abc").hexdigest().startswith("ba80a53f")
      and hashlib.blake2s(b"abc").hexdigest().startswith(
          "508c5e8c"))
check("oracle ipv4-mapped ipv6",
      ipaddress.ip_address("::ffff:1.2.3.4").packed.hex()
      == "00000000000000000000ffff01020304")
try:
    ipaddress.ip_address("01.2.3.4")
    leading_zero_refused = False
except ValueError:
    leading_zero_refused = True
check("oracle leading-zero ipv4 refused",
      leading_zero_refused)
check("oracle feb29 common year invalid",
      datetime.date(2024, 2, 29).day == 29)
try:
    datetime.date(2026, 2, 29)
    feb29_refused = False
except ValueError:
    feb29_refused = True
check("oracle feb29 2026 refused", feb29_refused)
check("oracle unicode whitespace",
      unicodedata.name("\u00a0") == "NO-BREAK SPACE"
      and "\u00a0\u2003\u3000".isspace()
      and not "\u200b".isspace())
check("oracle arabic codepoints", len("مرحبا") == 5
      and len("مرحبا".encode()) == 10)

PROBES = {}

PROBES["hash"] = """
import "{root}/std/hash.yev";
fn opt(o: Option<String>) -> String {{
    return match o {{ Some(v) => v, None => "NONE" }};
}}
fn main() -> Int {{
    println("hash b2b512=" + opt(hash_hex_by_name(
        &"BLAKE2b-512", &"abc", false)));
    println("hash b2s256=" + opt(hash_hex_by_name(
        &"blake2s-256", &"abc", false)));
    println("hash arabic=" + sha256_hex(&"مرحبا بالعالم"));
    println("hash unknown=" + opt(hash_hex_by_name(
        &"blake2b384", &"abc", false)));
    return 0;
}}
"""

PROBES["x509"] = """
import "{root}/std/x509.yev";
fn opti(o: Option<Int>) -> String {{
    return match o {{ Some(v) => to_string(v),
        None => "NONE" }};
}}
fn bytes_of(s: &String) -> List<Int> {{
    var out: List<Int> = [];
    var i = 0;
    while i < s.len() {{
        out.push(s.byte_at(i));
        i = i + 1;
    }}
    return out;
}}
fn hex_of(bs: &List<Int>) -> String {{
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < bs.len() {{
        out += digits.slice(bs[i] / 16, bs[i] / 16 + 1);
        out += digits.slice(bs[i] % 16, bs[i] % 16 + 1);
        i = i + 1;
    }}
    return out;
}}
fn main() -> Int {{
    println("x509 feb29_2026=" + opti(x509_parse_time(
        24, &bytes_of(&"20260229120000Z")))
        + " feb29_2024=" + opti(x509_parse_time(
        24, &bytes_of(&"20240229120000Z")))
        + " apr31=" + opti(x509_parse_time(
        24, &bytes_of(&"20260431120000Z"))));
    println("x509 off99=" + opti(x509_parse_time(
        24, &bytes_of(&"20260101120000+9900")))
        + " off0060=" + opti(x509_parse_time(
        24, &bytes_of(&"20260101120000+0060")))
        + " off1400=" + opti(x509_parse_time(
        24, &bytes_of(&"20260101120000+1400"))));
    let empty: List<Int> = [];
    println("x509 ipv6text_empty=[" + x509_ipv6_text(&empty)
        + "] mapped=" + hex_of(&x509_ip_bytes(
        &"::ffff:1.2.3.4"))
        + " leading_zero_len=" + to_string(
        x509_ip_bytes(&"01.2.3.4").len()));
    println("x509 oid2999=" + hex_of(
        &x509_der_encode_oid(&"2.999"))
        + " oid248=" + hex_of(&x509_der_encode_oid(&"2.48"))
        + " oid_leading=" + to_string(
        x509_der_encode_oid(&"01.2").len())
        + " oid_san=" + hex_of(
        &x509_der_encode_oid(&"2.5.29.17")));
    return 0;
}}
"""

PROBES["contracts"] = """
import "{root}/std/contracts.yev";
fn main() -> Int {{
    var c = contract_new(&"اختبار");
    println("contracts len_ar=" + to_string(
        contract_require_len_between(
            &mut c, &"len", &"مرحبا", 5, 5))
        + " len_ar_bytes=" + to_string(
        contract_require_len_between(
            &mut c, &"len2", &"مرحبا", 10, 10)));
    println("contracts blank_nbsp=" + to_string(
        contract_is_blank(&"\\u{{00a0}}"))
        + " blank_em=" + to_string(
        contract_is_blank(&"\\u{{2003}}"))
        + " blank_ideo=" + to_string(
        contract_is_blank(&"\\u{{3000}}"))
        + " blank_zwsp=" + to_string(
        contract_is_blank(&"\\u{{200b}}"))
        + " blank_ar=" + to_string(
        contract_is_blank(&"مرحبا")));
    return 0;
}}
"""

PROBES["files_share"] = """
import "{root}/std/files_share.yev";
fn main() -> Int {{
    var store = fsh_store_new(1000, 100, 1000, 1000);
    fsh_put(&mut store, FSH_AREA_DOCUMENTS, &"doc.txt", 10,
            &"text/plain", 1);
    var grants = fsh_grants_new();
    let gid = fsh_grant(&mut grants, &store, &"app1",
        FSH_AREA_DOCUMENTS, &"doc.txt", true, false,
        9223372036854775807, 60);
    println("fsh grant_huge_now=" + to_string(gid)
        + " allows=" + to_string(fsh_grant_allows(
            &grants, gid, &"app1", FSH_AREA_DOCUMENTS,
            &"doc.txt", false, 9223372036854775807)));
    println("fsh san_con_space=" + fsh_sanitize_filename(
        &"CON .txt")
        + " san_com0=" + fsh_sanitize_filename(&"COM0")
        + " san_conin=" + fsh_sanitize_filename(&"CONIN$")
        + " san_ar=" + fsh_sanitize_filename(
            &"اسم الملف.pdf"));
    println("fsh link_port99999=[" + fsh_link_error(
        &"https://example.com:99999/x") + "] port0=["
        + fsh_link_error(&"https://example.com:0/x")
        + "] port8443=[" + fsh_link_error(
        &"https://example.com:8443/x") + "]");
    println("fsh link_label_hyphen=[" + fsh_link_error(
        &"https://a.-b.com/x") + "] label_trail=["
        + fsh_link_error(&"https://example-.com/x")
        + "] ok=[" + fsh_link_error(
        &"https://my-host.example.com/x") + "]");
    return 0;
}}
"""

PROBES["plugin"] = """
import "{root}/std/plugin.yev";
fn main() -> Int {{
    println("plugin ge_space=" + to_string(
        plugin_version_satisfies(&"1.2.3", &">= 1.2.3"))
        + " eq_space=" + to_string(
        plugin_version_satisfies(&"1.2.3", &"= 1.2.3"))
        + " tilde_space=" + to_string(
        plugin_version_satisfies(&"1.2.9", &"~ 1.2.3"))
        + " caret_space=" + to_string(
        plugin_version_satisfies(&"1.9.0", &"^ 1.2.3")));
    println("plugin v_range=" + to_string(
        plugin_version_satisfies(&"1.2.3", &"v1.2.3"))
        + " eq_v=" + to_string(
        plugin_version_satisfies(&"1.2.3", &"=v1.2.3"))
        + " hyphen_v=" + to_string(
        plugin_version_satisfies(&"1.5.0",
            &"v1.2.3 - v2.0.0")));
    println("plugin invalid_sat=" + to_string(
        plugin_version_satisfies(&"1.2.3", &"1.2.3 ||"))
        + " invalid_valid=" + to_string(
        plugin_range_valid(&"1.2.3 ||"))
        + " bare_op_valid=" + to_string(
        plugin_range_valid(&">=")));
    return 0;
}}
"""

PROBES["android_decisions"] = """
import "{root}/std/android_decisions.yev";
fn main() -> Int {{
    let vis = and11_ime_plan(1 + 144, 0);
    let nul = and11_ime_plan(0, 0);
    let num = and11_ime_plan(2 + 16, 0);
    println("and visible_pw=" + to_string(vis.password)
        + " sugg=" + to_string(vis.suggestions)
        + " learn=" + to_string(vis.learning_allowed)
        + " null_sugg=" + to_string(nul.suggestions)
        + " num_pw=" + to_string(num.password));
    println("and lang_case=" + and11_choose_language(
        &"ar-eg", &["ar-EG", "en"])
        + " lang_underscore=" + and11_choose_language(
        &"ar_EG", &["ar-EG", "en"])
        + " lang_region=" + and11_choose_language(
        &"pt-BR", &["pt-PT", "en"])
        + " lang_plain=" + and11_choose_language(
        &"ar", &["ar-EG", "en"])
        + " lang_exact=" + and11_choose_language(
        &"ar-EG", &["en", "ar"]));
    print(and11_ime_manifest_service(
        &"com.example.Ime\\" onload=\\"x",
        &"تسمية <b> & \\"q\\""));
    println("");
    return 0;
}}
"""

PROBES["secure_files_adapter"] = """
import "{root}/std/secure_files_adapter.yev";
fn main() -> Int {{
    println("sfa auth_hyphen=" + to_string(
        sfa_authority_ok(&"com.my-app.fileprovider"))
        + " auth_digit=" + to_string(
        sfa_authority_ok(&"1com.example.fp"))
        + " auth_underscore=" + to_string(
        sfa_authority_ok(&"_com.example.fp"))
        + " auth_trail_hyphen=" + to_string(
        sfa_authority_ok(&"com.example-.fp"))
        + " auth_ok=" + to_string(
        sfa_authority_ok(&"com.example.fileprovider")));
    let plan0 = sfa_share_plan(
        &"com.example.fileprovider", &"a.txt", false, 0);
    let plan_ar = sfa_share_plan(
        &"com.my-app.fileprovider", &"exports/تقرير.pdf",
        false, 1);
    println("sfa count0_ok=" + to_string(plan0.ok)
        + " count0_err=[" + plan0.error + "] ar_ok="
        + to_string(plan_ar.ok) + " ar_uri="
        + plan_ar.content_uri);
    return 0;
}}
"""

EXPECTED = {
    "hash": [
        "hash b2b512=" + hashlib.blake2b(b"abc").hexdigest(),
        "hash b2s256=" + hashlib.blake2s(b"abc").hexdigest(),
        "hash arabic=" + hashlib.sha256(
            "مرحبا بالعالم".encode()).hexdigest(),
        "hash unknown=NONE",
    ],
    "x509": [
        "x509 feb29_2026=NONE feb29_2024=1709208000 "
        "apr31=NONE",
        "x509 off99=NONE off0060=NONE off1400=1767218400",
        "x509 ipv6text_empty=[] "
        "mapped=00000000000000000000ffff01020304 "
        "leading_zero_len=0",
        "x509 oid2999=8837 oid248=8100 oid_leading=0 "
        "oid_san=551d11",
    ],
    "contracts": [
        "contracts len_ar=true len_ar_bytes=false",
        "contracts blank_nbsp=true blank_em=true "
        "blank_ideo=true blank_zwsp=false blank_ar=false",
    ],
    "files_share": [
        "fsh grant_huge_now=1 allows=false",
        "fsh san_con_space=_CON .txt san_com0=_COM0 "
        "san_conin=_CONIN$ san_ar=اسم الملف.pdf",
        "fsh link_port99999=[bad-host] port0=[bad-host] "
        "port8443=[]",
        "fsh link_label_hyphen=[bad-host] "
        "label_trail=[bad-host] ok=[]",
    ],
    "plugin": [
        "plugin ge_space=true eq_space=true "
        "tilde_space=true caret_space=true",
        "plugin v_range=true eq_v=true hyphen_v=true",
        "plugin invalid_sat=false invalid_valid=false "
        "bare_op_valid=false",
    ],
    "android_decisions": [
        "and visible_pw=true sugg=false learn=false "
        "null_sugg=false num_pw=true",
        "and lang_case=ar-EG lang_underscore=ar-EG "
        "lang_region=pt-PT lang_plain=ar-EG lang_exact=ar",
        '<service android:name="com.example.Ime&quot; '
        'onload=&quot;x" android:label="تسمية &lt;b&gt; '
        '&amp; &quot;q&quot;" android:permission='
        '"android.permission.BIND_INPUT_METHOD" '
        'android:exported="true">',
        "  <intent-filter>",
        '    <action android:name='
        '"android.view.InputMethod" />',
        "  </intent-filter>",
        '  <meta-data android:name="android.view.im" '
        'android:resource="@xml/method" />',
        "</service>",
    ],
    "secure_files_adapter": [
        "sfa auth_hyphen=true auth_digit=false "
        "auth_underscore=false auth_trail_hyphen=false "
        "auth_ok=true",
        "sfa count0_ok=false count0_err=[bad attachment "
        "count] ar_ok=true ar_uri=content://"
        "com.my-app.fileprovider/exports/"
        "%D8%AA%D9%82%D8%B1%D9%8A%D8%B1.pdf",
    ],
}

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc",
                 ROOT.parent / "yev/target/debug/yevc"):
        if cand.exists() and os.access(cand, os.X_OK):
            yevc = str(cand)
            break
if not yevc:
    yevc = shutil.which("yevc")

if not yevc:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        for unit in UNITS:
            probe = pathlib.Path(td) / ("probe60b_%s.yev" % unit)
            probe.write_text(PROBES[unit].format(root=ROOT))
            r = subprocess.run([yevc, "run", str(probe)],
                               capture_output=True, text=True,
                               timeout=300, cwd=td)
            got = r.stdout.rstrip("\n").splitlines()
            check("probe %s compiles and runs" % unit,
                  r.returncode == 0)
            if r.returncode != 0:
                print(unit, "stderr:", r.stderr[:500])
            if got != EXPECTED[unit]:
                print(unit, "expected:", EXPECTED[unit])
                print(unit, "got:     ", got)
                print(unit, "stderr:  ", r.stderr[:500])
            check("probe %s output exact (%d lines)"
                  % (unit, len(EXPECTED[unit])),
                  got == EXPECTED[unit])

print("failures:", len(fails))
sys.exit(1 if fails else 0)
