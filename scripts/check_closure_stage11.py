#!/usr/bin/env python3
"""Closure stage-11 independent checks.

Byte-mode regex against Python `re` on bytes, DNS policy
against an own SipHash-2-4 / RFC 9018 cookie reference and
hand-derived EDE/ECS/RRL/minimisation verdicts, IDNA
against the `idna` package (UTS #46) and RFC 3492 codecs,
secure/files adapter plans against the Android/iOS
platform constants they claim, the Android share provider
and TalkBack range parsing compiled against android.jar
and host-run, and the outside-developer example. Prints a
check count and exits nonzero on any failure.
"""
import os
import re
import struct
import subprocess
import sys
import tempfile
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


YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, timeout=300, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                          timeout=timeout, cwd=cwd)


def probe(td, name, body, imports):
    src = ROOT / f".stage11-{name}.yev"
    lines = [f'import "std/{m}.yev";' for m in imports]
    src.write_text("\n".join(lines) + "\n" + body)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r
        return run([str(out)], timeout=120, cwd=td)
    finally:
        src.unlink(missing_ok=True)


HEX_HELPER = r"""
fn unhex(s: &String) -> String {
    var out = "";
    var i = 0;
    while i + 1 < s.len() {
        var hi = s.byte_at(i);
        var lo = s.byte_at(i + 1);
        if hi >= 97 { hi = hi - 87; } else { hi = hi - 48; }
        if lo >= 97 { lo = lo - 87; } else { lo = lo - 48; }
        out += byte_string(hi * 16 + lo);
        i = i + 2;
    }
    return out;
}
fn hex(s: &String) -> String {
    var out = "";
    let h = "0123456789abcdef";
    var i = 0;
    while i < s.len() {
        out += h.slice(s.byte_at(i) / 16,
                       s.byte_at(i) / 16 + 1);
        out += h.slice(s.byte_at(i) % 16,
                       s.byte_at(i) % 16 + 1);
        i = i + 1;
    }
    return out;
}
"""


# ---------------- regex bytes vs Python re ----------------

REGEX_CASES = [
    (rb"(\d+)-(\w+)", b"xx 123-abc yy"),
    (rb"a+?", b"aaa"),
    (rb"(a|ab)(c|bcd)", b"abcd"),
    (rb"(a|ab)(c|bcd)(d*)", b"abcd"),
    (rb"[^\x00-\x1f]+", b"\x01\x02hello\x03world"),
    (rb"\xff\xfe", b"a\xff\xfeb"),
    (rb"(?i)HELLO", b"say hello there"),
    (rb"(?m)^b$", b"a\nb\nc"),
    (rb"b$", b"ab\n"),
    (rb"b\z", b"ab\n"),
    (rb"a{2,3}?", b"aaaa"),
    (rb"(ab){2}", b"xababy"),
    (rb"(a+)(a*)", b"aaa"),
    (rb"\bword\b", b"a word here"),
    (rb"[[:alpha:]]+", b"123abc456"),
    (rb"(?P<year>\d{4})-(?P<mon>\d{2})", b"2026-12-26"),
    (rb"(?:foo|bar)baz", b"xxbarbaz"),
    (rb"colou?r", b"color colour"),
    (rb"[^a-c]+", b"abcdef"),
    (rb"\x41\x42", b"zABz"),
    (rb"(?s).+", b"a\nb"),
    (rb".+", b"a\nb"),
    (rb"a.*?b", b"axbxb"),
    (rb"(a)(b)?", b"a"),
    (rb"\d{3}", b"12 345 6"),
    (rb"[\d.]+", b"pi=3.14;"),
    (rb"[]a]+", b"]a]b"),
    (rb"[-a]+", b"-a-b"),
    (rb"\w+@\w+\.\w+", b"mail a@b.co end"),
    (rb"(?x) a b  # comment\n c", b"abc"),
]
REGEX_INVALID = [
    rb"(a", rb"a**", rb"[a-", rb"(?P<>a)", rb"a{3,2}",
    rb"(?=a)b", rb"(a)\1", rb"a*+", bytes([92]), rb"[z-a]",
    rb"(?q)a", rb"*a",
]


def regex_checks(td):
    body = HEX_HELPER + """
fn main() -> Int {
    let patterns: List<String> = [%s];
    let texts: List<String> = [%s];
    var i = 0;
    while i < patterns.len() {
        let re = rb_compile(&unhex(&patterns[i]));
        if !re.ok {
            println("ERR");
        } else {
            let m = rb_search(&re, &unhex(&texts[i]));
            if !m.found {
                println("NONE");
            } else {
                var line = to_string(m.start) + ","
                    + to_string(m.end);
                var g = 1;
                while g * 2 + 1 < m.captures.len() {
                    line += "|" + to_string(
                        m.captures[g * 2]) + ","
                        + to_string(m.captures[g * 2 + 1]);
                    g = g + 1;
                }
                println(line);
            }
        }
        i = i + 1;
    }
    let bad: List<String> = [%s];
    i = 0;
    while i < bad.len() {
        let re = rb_compile(&unhex(&bad[i]));
        println(re.ok);
        i = i + 1;
    }
    // replace / split / find_all / escape / named
    let re = rb_compile(&"\\\\d+");
    println(rb_replace(&re, &"a1b22c333", &"<$0>"));
    let parts = rb_split(&rb_compile(&"(,)"), &"a,b,c");
    println(parts.len());
    println(parts[1]);
    println(rb_find_all(&re, &"1 22 333").len());
    var raw = "a.b";
    raw += byte_string(255);
    let esc = rb_escape(&raw);
    println(rb_search(&rb_compile(&esc), &raw).found);
    let named = rb_compile(&"(?P<y>\\\\d{4})");
    let nm = rb_search(&named, &"y2026");
    println(rb_group_named(&named, &nm, &"y2026", &"y"));
    return 0;
}
""" % (
        ", ".join(f'"{p.hex()}"' for p, _ in REGEX_CASES),
        ", ".join(f'"{t.hex()}"' for _, t in REGEX_CASES),
        ", ".join(f'"{p.hex()}"' for p in REGEX_INVALID),
    )
    r = probe(td, "regex", body, ["regex_bytes"])
    if not check("regex probe builds/runs", r.returncode == 0,
                 r.stderr[-500:]):
        return
    lines = r.stdout.strip().split("\n")
    for i, (pat, text) in enumerate(REGEX_CASES):
        # Python <3.14 has no \z; \Z is its strict-end
        # anchor, the same semantics rb gives \z.
        m = re.search(pat.replace(rb"\z", rb"\Z"), text)
        if m is None:
            expected = "NONE"
        else:
            expected = f"{m.start()},{m.end()}"
            for g in range(1, (m.re.groups or 0) + 1):
                expected += f"|{m.start(g)},{m.end(g)}"
        if pat == rb"[[:alpha:]]+":
            # POSIX classes are our documented extension;
            # Python re has none.
            expected = "3,6"
        check(f"regex bytes {pat!r} on {text!r}",
              lines[i] == expected,
              f"got {lines[i]} want {expected}")
    off = len(REGEX_CASES)
    for i, pat in enumerate(REGEX_INVALID):
        check(f"regex invalid refused {pat!r}",
              lines[off + i] == "false", lines[off + i])
    tail = lines[off + len(REGEX_INVALID):]
    check("regex replace $0", tail[0] == "a<1>b<22>c<333>",
          tail[0])
    check("regex split captures", tail[1] == "5"
          and tail[2] == ",", str(tail))
    check("regex find_all", tail[3] == "3", tail[3])
    check("regex escape roundtrip", tail[4] == "true")
    check("regex named group", tail[5] == "2026", tail[5])


# ---------------- DNS policy ----------------

def siphash24(key, data):
    def rot(x, b):
        return ((x << b) | (x >> (64 - b))) & (2**64 - 1)
    k0, k1 = struct.unpack("<QQ", key)
    v0 = 0x736f6d6570736575 ^ k0
    v1 = 0x646f72616e646f6d ^ k1
    v2 = 0x6c7967656e657261 ^ k0
    v3 = 0x7465646279746573 ^ k1

    def rnd(v0, v1, v2, v3):
        v0 = (v0 + v1) & (2**64 - 1); v1 = rot(v1, 13); v1 ^= v0
        v0 = rot(v0, 32)
        v2 = (v2 + v3) & (2**64 - 1); v3 = rot(v3, 16); v3 ^= v2
        v0 = (v0 + v3) & (2**64 - 1); v3 = rot(v3, 21); v3 ^= v0
        v2 = (v2 + v1) & (2**64 - 1); v1 = rot(v1, 17); v1 ^= v2
        v2 = rot(v2, 32)
        return v0, v1, v2, v3

    pos = 0
    while pos + 8 <= len(data):
        m = struct.unpack("<Q", data[pos:pos + 8])[0]
        v3 ^= m
        v0, v1, v2, v3 = rnd(v0, v1, v2, v3)
        v0, v1, v2, v3 = rnd(v0, v1, v2, v3)
        v0 ^= m
        pos += 8
    last = (len(data) & 0xFF) << 56
    for i in range(pos, len(data)):
        last |= data[i] << (8 * (i - pos))
    v3 ^= last
    v0, v1, v2, v3 = rnd(v0, v1, v2, v3)
    v0, v1, v2, v3 = rnd(v0, v1, v2, v3)
    v0 ^= last
    v2 ^= 0xFF
    for _ in range(4):
        v0, v1, v2, v3 = rnd(v0, v1, v2, v3)
    return struct.pack("<Q", v0 ^ v1 ^ v2 ^ v3)


def dns_checks(td):
    body = HEX_HELPER + r"""
fn main() -> Int {
    var key = "";
    var i = 0;
    while i < 16 { key += byte_string(i); i = i + 1; }
    println(hex(&dp_siphash24(&key, &"")));
    var data = "";
    i = 0;
    while i < 15 { data += byte_string(i); i = i + 1; }
    println(hex(&dp_siphash24(&key, &data)));
    println(hex(&dp_siphash24(&key, &"hello dns cookie")));
    // cookie roundtrip / tamper / rotation / stale
    let ip = byte_string(203) + byte_string(0)
        + byte_string(113) + byte_string(9);
    let client = "12345678";
    let server = dp_cookie_server(&key, &ip, &client,
                                  1700000000);
    println(server.len());
    println(hex(&server));
    let ok = dp_cookie_validate(&key, &"", &ip, &client,
                                &server, 1700000100, 3600, 300);
    println(ok.ok);
    var tampered = server.slice(0, 15)
        + byte_string(server.byte_at(15) ^ 1);
    println(dp_cookie_validate(&key, &"", &ip, &client,
                               &tampered, 1700000100,
                               3600, 300).ok);
    var old_key = "";
    i = 0;
    while i < 16 { old_key += byte_string(255 - i); i = i + 1; }
    let rotated = dp_cookie_validate(&old_key, &key, &ip,
                                     &client, &server,
                                     1700000100, 3600, 300);
    println(rotated.ok);
    println(rotated.used_previous_secret);
    println(dp_cookie_validate(&key, &"", &ip, &client,
                               &server, 1700100000,
                               3600, 300).error);
    // EDE
    let ede = dp_ede_option(6, &"bogus sig");
    let parsed = dp_ede_parse(&ede);
    println(parsed.info_code);
    println(parsed.extra_text);
    println(dp_ede_name(15));
    println(dp_ede_name(999));
    // ECS cap + answer check
    let policy = dp_ecs_policy_default();
    let ecs = dp_ecs_client_option(&policy, 1, 32, &ip);
    println(ecs.data.byte_at(2));
    let answer = dns_edns_option_ecs(1, 24, 24, &ip);
    let verdict = dp_ecs_check_answer(&ecs, &answer);
    println(verdict.ok);
    println(verdict.cache_prefix);
    let bad_answer = dns_edns_option_ecs(1, 24, 32, &ip);
    println(dp_ecs_check_answer(&ecs, &bad_answer).ok);
    // RRL: burst 2, rate 1/s, slip every 2nd limited
    var rrl = dp_rrl_new(1, 2, 2);
    var verdicts = "";
    i = 0;
    while i < 6 {
        verdicts += to_string(
            dp_rrl_decide(&mut rrl, &"k", 0));
        i = i + 1;
    }
    println(verdicts);
    println(dp_rrl_decide(&mut rrl, &"k", 2000));
    println(dp_rrl_key(&ip, &"nxdomain"));
    // minimisation steps
    var depth = 0;
    var steps = "";
    while depth < 4 {
        let step = dp_minimise_next(
            &"www.shop.example.com", 1, depth);
        steps += step.query_name + "/" 
            + to_string(step.query_type) + ";";
        depth = depth + 1;
    }
    println(steps);
    println(dp_minimise_fallback(&"www.example.com", 1,
                                 &"nxdomain").query_name);
    println(dp_minimise_fallback(&"www.example.com", 1,
                                 &"answer").query_type);
    // DNAME
    println(dp_dname_synthesize(&"a.old.example",
                                &"old.example",
                                &"new.example"));
    println(dp_dname_synthesize(&"old.example",
                                &"old.example",
                                &"new.example") == "");
    println(dp_dname_synthesize(&"evilold.example",
                                &"old.example",
                                &"new.example") == "");
    return 0;
}
"""
    r = probe(td, "dns", body, ["dns_policy"])
    if not check("dns probe builds/runs", r.returncode == 0,
                 r.stderr[-500:]):
        return
    lines = r.stdout.strip().split("\n")
    key = bytes(range(16))
    check("siphash empty vector",
          lines[0] == siphash24(key, b"").hex(), lines[0])
    check("siphash 15-byte vector",
          lines[1] == siphash24(key, bytes(range(15))).hex(),
          lines[1])
    check("siphash text vector",
          lines[2] == siphash24(key, b"hello dns cookie").hex(),
          lines[2])
    ip = bytes([203, 0, 113, 9])
    header = bytes([1, 0, 0, 0]) + struct.pack(">I", 1700000000)
    expected_cookie = header + siphash24(
        key, ip + b"12345678" + header)
    check("cookie length", lines[3] == "16", lines[3])
    check("cookie RFC9018 bytes",
          lines[4] == expected_cookie.hex(), lines[4])
    check("cookie validates", lines[5] == "true")
    check("cookie tamper refused", lines[6] == "false")
    check("cookie rotation validates", lines[7] == "true")
    check("cookie rotation flagged", lines[8] == "true")
    check("cookie stale named",
          lines[9] == "server cookie stale", lines[9])
    check("ede roundtrip", lines[10] == "6"
          and lines[11] == "bogus sig", str(lines[10:12]))
    check("ede names", lines[12] == "Blocked"
          and lines[13] == "Unassigned", str(lines[12:14]))
    check("ecs source capped at /24", lines[14] == "24",
          lines[14])
    check("ecs answer ok + cache prefix",
          lines[15] == "true" and lines[16] == "24",
          str(lines[15:17]))
    check("ecs scope>source refused", lines[17] == "false")
    check("rrl burst then drop/slip", lines[18] == "002121",
          lines[18])
    check("rrl refill after 2s", lines[19] == "0", lines[19])
    check("rrl key aggregation",
          lines[20] == "203.0.113.0/24|nxdomain", lines[20])
    check("qname minimisation steps",
          lines[21] == "com/2;example.com/2;"
          "shop.example.com/2;www.shop.example.com/1;",
          lines[21])
    check("minimisation fallback on NXDOMAIN",
          lines[22] == "www.example.com", lines[22])
    check("no fallback on answer", lines[23] == "-1",
          lines[23])
    check("dname synthesis", lines[24] == "a.new.example",
          lines[24])
    check("dname apex not rewritten", lines[25] == "true")
    check("dname lookalike not rewritten",
          lines[26] == "true")


# ---------------- IDNA ----------------

IDNA_DOMAINS = [
    "bücher.de", "faß.de", "مثال.إختبار", "BÜCHER.DE",
    "παράδειγμα.δοκιμή", "日本語.jp", "münchen.de",
    "www.example.com", "faß.example", "ς.example",
    "ＡＢＣ.example", "example。com",
]
IDNA_INVALID = [
    "-bad.de", "bad-.de", "a_b.de", "a..b", ".example.com",
    "exa mple.com", "ab--cd.de", "a" * 64 + ".de",
]


def idna_checks(td):
    domains = IDNA_DOMAINS + IDNA_INVALID
    body = """
fn main() -> Int {
    let options = ni_options_default();
    var transitional = ni_options_default();
    transitional.transitional = true;
    let domains: List<String> = [%s];
    var i = 0;
    while i < domains.len() {
        let r = ni_to_ascii(&domains[i], &options);
        if r.ok { println(r.value); }
        else { println("ERR:" + r.error); }
        i = i + 1;
    }
    println(ni_to_ascii(&"faß.de", &transitional).value);
    println(ni_to_unicode(&"xn--bcher-kva.de",
                          &options).value);
    println(ni_to_unicode(&"xn--mgbh0fb.xn--kgbechtv",
                          &options).value);
    println(ni_to_unicode(&"xn--abc-.de", &options).ok);
    println(ni_to_unicode(&"xn--n3h.example",
                          &options).value);
    return 0;
}
""" % ", ".join('"' + d.replace('"', '') + '"'
                for d in domains)
    r = probe(td, "idna", body, ["net_idna"])
    if not check("idna probe builds/runs", r.returncode == 0,
                 r.stderr[-500:]):
        return
    lines = r.stdout.strip().split("\n")
    try:
        import idna as idna_pkg
    except ImportError:
        idna_pkg = None
    for i, domain in enumerate(IDNA_DOMAINS):
        if idna_pkg is not None:
            expected = idna_pkg.encode(
                domain, uts46=True).decode()
        else:
            expected = domain.encode("idna").decode()
        check(f"idna to_ascii {domain}",
              lines[i] == expected,
              f"got {lines[i]} want {expected}")
    off = len(IDNA_DOMAINS)
    for i, domain in enumerate(IDNA_INVALID):
        check(f"idna invalid refused {domain[:20]}",
              lines[off + i].startswith("ERR:"),
              lines[off + i])
    tail = lines[off + len(IDNA_INVALID):]
    check("idna transitional ß->ss", tail[0] == "fass.de",
          tail[0])
    check("idna to_unicode bücher", tail[1] == "bücher.de",
          tail[1])
    check("idna to_unicode arabic",
          tail[2] == "مثال.إختبار", tail[2])
    check("idna bogus A-label refused", tail[3] == "false",
          tail[3])
    check("idna snowman label", tail[4] == "☃.example",
          tail[4])


# ---------------- adapter plans ----------------

def adapter_checks(td):
    body = r"""
fn main() -> Int {
    let secrets = sfa_keystore_plan(
        &"yev.secrets", SEC_COMPARTMENT_SECRETS,
        SEC_ACCESS_WHEN_UNLOCKED, 34, false, true);
    println(secrets.ok);
    println(secrets.user_authentication_required);
    println(secrets.auth_validity_seconds);
    println(secrets.invalidated_by_biometric_enrollment);
    println(secrets.unlocked_device_required);
    println(secrets.strongbox_requested);
    println(secrets.strongbox_fallback);
    let settings = sfa_keystore_plan(
        &"yev.settings", SEC_COMPARTMENT_SETTINGS,
        SEC_ACCESS_AFTER_FIRST_UNLOCK, 34, true, true);
    println(settings.user_authentication_required);
    println(settings.strongbox_requested);
    println(sfa_keystore_plan(&"bad alias!",
        SEC_COMPARTMENT_SECRETS, SEC_ACCESS_WHEN_UNLOCKED,
        34, true, false).error);
    println(sfa_keystore_plan(&"yev.x",
        SEC_COMPARTMENT_SECRETS, SEC_ACCESS_WHEN_UNLOCKED,
        22, true, false).error);
    let recovery = sfa_key_invalidated_recovery(
        SEC_COMPARTMENT_SECRETS);
    println(recovery.wipe_compartment);
    println(recovery.plaintext_fallback);
    println(sfa_keychain_accessible(
        SEC_ACCESS_WHEN_UNLOCKED, SEC_COMPARTMENT_FILES,
        false));
    println(sfa_keychain_accessible(
        SEC_ACCESS_WHEN_UNLOCKED, SEC_COMPARTMENT_SECRETS,
        true) == "");
    println(sfa_keychain_accessible(
        SEC_ACCESS_WHEN_PASSCODE_SET, SEC_COMPARTMENT_FILES,
        true) == "");
    // SAF grants: offered read+persistable only
    var no_uris: List<String> = [];
    var no_used: List<Int> = [];
    let grant = sfa_persistable_grant_plan(
        true, false, 1 + 64, &no_uris, &no_used);
    println(grant.ok);
    println(grant.take_flags);
    println(sfa_persistable_grant_plan(
        true, true, 1 + 64, &no_uris, &no_used).error);
    println(sfa_persistable_grant_plan(
        true, false, 1, &no_uris, &no_used).error);
    var uris: List<String> = [];
    var used: List<Int> = [];
    var i = 0;
    while i < 128 {
        uris.push("content://x/" + to_string(i));
        used.push(i);
        i = i + 1;
    }
    let evict = sfa_persistable_grant_plan(
        true, false, 1 + 64, &uris, &used);
    println(evict.release_first.len());
    println(evict.release_first[0]);
    // share plan
    let share = sfa_share_plan(
        &"com.yev.tasks.fileprovider",
        &"exports/report 1.pdf", false, 2);
    println(share.content_uri);
    println(share.grant_flags);
    println(share.needs_clipdata);
    let editable = sfa_share_plan(
        &"com.yev.tasks.fileprovider", &"a.txt", true, 1);
    println(editable.grant_flags);
    println(sfa_share_plan(&"nodot", &"a.txt",
                           false, 1).error);
    println(sfa_share_path_error(&"../secret"));
    println(sfa_share_path_error(&"/abs"));
    println(sfa_share_path_error(&"a//b"));
    println(sfa_share_path_error(&"a/b.txt") == "");
    println(sfa_share_mime(&"x/report.PDF"));
    println(sfa_share_mime(&"x/blob.zzz"));
    return 0;
}
"""
    r = probe(td, "adapter", body, ["secure_files_adapter"])
    if not check("adapter probe builds/runs",
                 r.returncode == 0, r.stderr[-500:]):
        return
    lines = r.stdout.strip().split("\n")
    expected = [
        "true", "true", "0", "true", "true", "false",
        "true", "false", "true",
        "bad keystore alias",
        "Android Keystore AES needs API 23+",
        "true", "false",
        "kSecAttrAccessibleWhenUnlockedThisDeviceOnly",
        "true", "true",
        "true", "1", "write grant not offered",
        "grant is not persistable",
        "1", "content://x/0",
        "content://com.yev.tasks.fileprovider/"
        "exports/report%201.pdf",
        "1", "true", "3",
        "bad FileProvider authority",
        "traversal segment in share path",
        "share path must be relative",
        "empty segment in share path",
        "true", "application/pdf",
        "application/octet-stream",
    ]
    for i, want in enumerate(expected):
        got = lines[i] if i < len(lines) else "<missing>"
        check(f"adapter plan [{i}] {want[:40]}", got == want,
              f"got {got}")


# ---------------- Android ----------------

def android_checks(td):
    android_home = Path(os.environ.get(
        "ANDROID_HOME", str(Path.home() / "Android/sdk")))
    jar = android_home / "platforms/android-34/android.jar"
    javac = None
    for cand in [Path.home() / "Android/jdk-17.0.21.1+2/bin/javac"]:
        if cand.exists():
            javac = cand
    if not jar.exists() or javac is None:
        check("android toolchain present", False,
              f"jar={jar} javac={javac}")
        return
    java = javac.parent / "java"
    classes = Path(td) / "classes"
    classes.mkdir()
    sources = sorted(
        (ROOT / "android/java/com/yev/tasks").glob("*.java"))
    r = run([str(javac), "-cp", str(jar), "-d", str(classes)]
            + [str(s) for s in sources])
    check("android java compiles vs android.jar",
          r.returncode == 0, r.stderr[-500:])
    manifest = (ROOT / "android/app/AndroidManifest.xml"
                ).read_text()
    check("manifest share provider not exported",
          "YevShareProvider" in manifest
          and 'android:exported="false"' in manifest
          and "grantUriPermissions" in manifest)
    # Host-run pure logic: share path/mime + a11y range.
    test = Path(td) / "Stage11HostTest.java"
    test.write_text("""
import com.yev.tasks.YevA11yTree;
import com.yev.tasks.YevShareProvider;
public class Stage11HostTest {
    public static void main(String[] args) {
        System.out.println(YevShareProvider.sharePathError(
            "../secret"));
        System.out.println(YevShareProvider.sharePathError(
            "exports/a.pdf") == null);
        System.out.println(YevShareProvider.sharePathError(
            "/abs"));
        System.out.println(YevShareProvider.mimeForPath(
            "x/report.PDF"));
        String line = "0|-1|7|9|Volume|70||3|0|0|100|40|0|0"
            + "|0|100|70";
        YevA11yTree tree = YevA11yTree.parse(line);
        YevA11yTree.Node node = tree.byIndex(0);
        System.out.println(node.hasRange);
        System.out.println(node.rangeNow);
        String old = "0|-1|7|9|Volume|70||3|0|0|100|40|0|0";
        YevA11yTree oldTree = YevA11yTree.parse(old);
        System.out.println(oldTree.byIndex(0).hasRange);
        String bad = "0|-1|7|9|Volume|70||3|0|0|100|40|0|0"
            + "|100|0|70";
        System.out.println(
            YevA11yTree.parse(bad).byIndex(0).hasRange);
    }
}
""")
    r = run([str(javac), "-cp",
             f"{jar}:{classes}", "-d", str(classes),
             str(test)])
    if not check("android host test compiles",
                 r.returncode == 0, r.stderr[-500:]):
        return
    r = run([str(java), "-cp", f"{jar}:{classes}",
             "Stage11HostTest"])
    lines = r.stdout.strip().split("\n")
    expected = ["traversal segment in share path", "true",
                "share path must be relative",
                "application/pdf", "true", "70", "false",
                "false"]
    check("android host logic (provider + range)",
          r.returncode == 0 and lines == expected,
          f"{lines} {r.stderr[-300:]}")


def main():
    if not YEVC.exists():
        print("yevc not built", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        regex_checks(td)
        dns_checks(td)
        idna_checks(td)
        adapter_checks(td)
        android_checks(td)
        out = Path(td) / "stage11_example"
        r = run([str(YEVC), "build",
                 str(ROOT / "examples/stage11_closure.yev"),
                 "-o", str(out)])
        if check("outside example builds", r.returncode == 0,
                 r.stderr[-500:]):
            r = run([str(out)], timeout=120)
            check("outside example output",
                  r.returncode == 0
                  and "xn--mgbh0fb.xn--kgbechtv" in r.stdout
                  and "shop.example.com" in r.stdout,
                  r.stdout[-300:])
    passed = sum(CHECKS)
    print(f"check_closure_stage11: {passed}/{len(CHECKS)}")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
