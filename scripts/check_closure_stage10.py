#!/usr/bin/env python3
"""Closure stage-10 independent checks.

Android remainders, regex/dns/kv/sort remainders, and
camera/location/haptics AHAP, against docs/CLOSURE_PASS.md
stage 10 + DEEPEN10_WAVE lists, re-audited after waves
11-13. References are independent of the YEV code: Python
sorted/re/hmac/hashlib/xml, a hand-computed AHAP sampling,
the Java a11y-tree host test, and the SBOM/privacy writer
run on a synthetic APK. Exits nonzero on any failure.
"""
import hashlib
import hmac
import importlib.util
import json
import os
import random
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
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
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd)


def probe(td, name, body, imports):
    src = ROOT / f".stage10-{name}.yev"
    lines = [f'import "std/{m}.yev";' for m in imports]
    src.write_text("\n".join(lines) + "\n" + body)
    out = Path(td) / name
    try:
        built = run([str(YEVC), "build", str(src), "-o", str(out)])
        if built.returncode != 0:
            return None, built.stdout + built.stderr
        ran = run([str(out)], timeout=120)
        return ran.stdout, ran.stderr
    finally:
        src.unlink(missing_ok=True)


def kv_lines(out):
    result = {}
    for line in (out or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def main():
    rng = random.Random(20261226)
    ints = [rng.randint(-10**18, 10**18) for _ in range(300)]
    ints += [0, -1, 1, 2**63 - 1, -2**63, 5, 5]
    def yev_int(v):
        if v == -2**63:
            return "0 - 9223372036854775807 - 1"
        return f"0 - {-v}" if v < 0 else str(v)
    ints_y = ",".join(yev_int(v) for v in ints)
    # Fix the negative-literal rendering: "0 - 5" is fine YEV.
    body = r'''
fn cmp_desc(a: &Int, b: &Int) -> Int {
    if a > b { return 0 - 1; }
    if a < b { return 1; }
    return 0;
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
fn main() -> Int {
    var xs: List<Int> = [INTS];
    sort_ints_radix(&mut xs);
    println("radix=" + join_ints(&xs));
    var ys: List<Int> = [INTS];
    sort_by_fast(&mut ys, cmp_desc);
    println("fast_desc_head=" + to_string(ys[0]) + ","
        + to_string(ys[ys.len() - 1]));
    var words: List<String> = ["éé", "abc", "ب", "de"];
    sort_strings_by_codepoint_length(&mut words);
    println("cplen=" + words[0] + "|" + words[1] + "|"
        + words[2] + "|" + words[3]);
    var floats: List<Float> = [2.5, 0.0 / 0.0, 0.0 - 1.0,
        2.5, 0.0];
    sort_floats_fast(&mut floats);
    println("floats=" + to_string(floats[0]) + ","
        + to_string(floats[3]) + ","
        + to_string(floats[4] != floats[4]));
    let order = sort_argsort_ints_fast(&[30, 10, 20, 10]);
    println("argsort=" + join_ints(&order));
    let runs = sort_group_runs_ints(&[1, 1, 2, 3, 3, 3]);
    println("runs=" + to_string(runs.len()) + ","
        + to_string(runs[2].0) + ":" + to_string(runs[2].1));
    return 0;
}
'''.replace("INTS", ints_y)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        out, err = probe(td, "sort", body, ["sort"])
        got = kv_lines(out)
        check("sort probe builds/runs", out is not None, err)
        check("radix == Python sorted (full Int range)",
              got.get("radix") == ",".join(
                  str(v) for v in sorted(ints)))
        check("sort_by_fast descending extremes",
              got.get("fast_desc_head")
              == f"{max(ints)},{min(ints)}")
        words = ["éé", "abc", "ب", "de"]
        expect = sorted(words, key=len)
        check("codepoint-length sort (stable)",
              got.get("cplen") == "|".join(expect),
              got.get("cplen", ""))
        check("floats_fast NaN last",
              got.get("floats", "").endswith(",true"),
              got.get("floats", ""))
        check("argsort_fast stable",
              got.get("argsort") == "1,3,2,0")
        check("group runs", got.get("runs") == "3,3:3")

        # ---- regex ----
        body = r'''
fn bracket(caps: &List<Int>, text: &String) -> String {
    return "[" + text.slice(caps[0], caps[1]) + "]";
}
fn span_of(pattern: &String, text: &String) -> String {
    match regex_compile(pattern) {
        Some(re) => {
            match regex_search(&re, text) {
                Some(span) => {
                    return to_string(span.0) + ","
                        + to_string(span.1);
                },
                None => { return "none"; }
            };
        },
        None => { return "bad"; }
    };
}
fn main() -> Int {
    println("bstart=" + span_of(&"\\b{start}ab", &"x ab"));
    println("bend=" + span_of(&"ab\\b{end}", &"ab x"));
    println("bhalf=" + span_of(&"\\b{start-half}b", &"ab"));
    println("bendhalf=" + span_of(&"a\\b{end-half}", &"a "));
    println("empty=" + span_of(&"[]", &"a"));
    println("anyclass=" + span_of(&"[^]", &"\n"));
    println("nested_bracket=" + span_of(&"[[]", &"["));
    println("crlf_dollar=" + span_of(&"(?R)b$", &"a\r\nb\r\nc"));
    println("crlf_caret=" + span_of(&"(?R)^c", &"a\r\nb\r\nc"));
    println("crlf_dot=" + span_of(&"(?R)a.b", &"a\rb"));
    println("plain_dollar=" + span_of(&"b$", &"b\n"));
    match regex_compile_options_ex(&"b$", false, false, true) {
        Some(re) => {
            match regex_search(&re, &"b\n") {
                Some(span) => {
                    println("py_dollar=" + to_string(span.0)
                        + "," + to_string(span.1));
                },
                None => { println("py_dollar=none"); }
            };
        },
        None => { println("py_dollar=bad"); }
    };
    println("unicode_name=" + span_of(
        &"(?P<اسم>ab)", &"xab"));
    match regex_compile(&"\\w+") {
        Some(re) => {
            var it = regex_find_iter_from(&re, &"one two three", 4);
            var seen = "";
            var more = true;
            while more {
                match regex_find_next(&mut it) {
                    Some(span) => {
                        seen += to_string(span.0) + "-"
                            + to_string(span.1) + " ";
                    },
                    None => { more = false; }
                };
            }
            println("iter_from=" + seen);
            println("replace_limit=" + regex_replace_all_fn_limit(
                &re, &"one two three", bracket, 2));
        },
        None => { println("iter_from=bad"); }
    };
    match regex_set_compile(&["\\d+", "[a-z]+"]) {
        Some(set) => {
            match regex_set_captures(&set, &"ab 123") {
                Some(found) => {
                    println("set_caps=" + to_string(found.0)
                        + "," + to_string(found.1[0]) + ","
                        + to_string(found.1[1]));
                },
                None => { println("set_caps=none"); }
            };
            let all = regex_set_find_all(&set, &"ab 123 cd");
            var text = "";
            var i = 0;
            while i < all.len() {
                text += to_string(all[i]) + " ";
                i = i + 1;
            }
            println("set_all=" + text);
        },
        None => { println("set_caps=bad"); }
    };
    return 0;
}
'''
        out, err = probe(td, "regex", body, ["regex"])
        got = kv_lines(out)
        check("regex probe builds/runs", out is not None, err)
        for key, expect in [
                ("bstart", "2,4"), ("bend", "0,2"),
                ("bhalf", "none"), ("bendhalf", "0,1"),
                ("empty", "none"), ("anyclass", "0,1"),
                ("nested_bracket", "0,1"),
                ("crlf_dollar", "3,4"), ("crlf_caret", "6,7"),
                ("crlf_dot", "none"), ("plain_dollar", "none"),
                ("py_dollar", "0,1"), ("unicode_name", "1,3"),
                ("iter_from", "4-7 8-13"),
                ("replace_limit", "[one] [two] three"),
                ("set_caps", "1,0,2"),
                ("set_all", "1 0 2 0 3 6 1 7 9")]:
            check(f"regex {key}", got.get(key) == expect,
                  f"{got.get(key)} != {expect}")

        # ---- dns ----
        body = r'''
fn hex_of(s: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        out += digits.slice(b / 16, b / 16 + 1);
        out += digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let ede = dns_edns_option_ede(6, &"bogus");
    let parsed = dns_parse_ede(&ede);
    println("ede=" + to_string(parsed.info_code) + ","
        + parsed.extra_text + "," + dns_ede_name(6));
    println("ede_bad=" + to_string(
        dns_edns_option_ede(70000, &"").code));
    let client = "12345678";
    let ip = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(1);
    let cookie = dns_cookie_server_mint(
        &"secret-one", &client, &ip, 1700000000);
    println("cookie=" + hex_of(&cookie));
    println("cookie_verify=" + to_string(
        dns_cookie_server_verify(&"secret-one", &"",
            &client, &cookie, &ip, 1700000100, 3600)));
    println("cookie_rotated=" + to_string(
        dns_cookie_server_verify(&"secret-two", &"secret-one",
            &client, &cookie, &ip, 1700000100, 3600)));
    println("cookie_expired=" + to_string(
        dns_cookie_server_verify(&"secret-one", &"",
            &client, &cookie, &ip, 1700010000, 3600)));
    println("ecs=" + to_string(dns_ecs_policy_prefix(
        1, 32, 0 - 1, false, true)) + ","
        + to_string(dns_ecs_policy_prefix(
            2, 64, 0 - 1, false, true)) + ","
        + to_string(dns_ecs_policy_prefix(
            1, 24, 0 - 1, true, true)) + ","
        + to_string(dns_ecs_policy_prefix(
            1, 16, 0 - 1, false, true)));
    var bucket = DnsRrlBucket { tokens_milli: 2000,
                                last_ms: 0 };
    var actions = "";
    var i = 0;
    while i < 5 {
        actions += to_string(dns_rrl_decide(
            &mut bucket, 0, 1, 2, 2, i));
        i = i + 1;
    }
    println("rrl=" + actions);
    println("rrl_refill=" + to_string(dns_rrl_decide(
        &mut bucket, 3000, 1, 2, 2, 5)));
    let plan = dns_qname_minimisation_plan(
        &"www.example.com.");
    println("plan=" + plan[0] + "|" + plan[1] + "|"
        + plan[2] + "|" + to_string(plan.len()));
    println("plan_root=" + dns_qname_minimisation_next(
        &".", 0));
    println("plan_bad=" + to_string(
        dns_qname_minimisation_plan(&"a..b").len()));
    return 0;
}
'''
        out, err = probe(td, "dns", body, ["dns"])
        got = kv_lines(out)
        check("dns probe builds/runs", out is not None, err)
        check("EDE round-trip + name",
              got.get("ede") == "6,bogus,DNSSEC Bogus")
        check("EDE invalid code refused",
              got.get("ede_bad") == "-1")
        header = bytes([1, 0, 0, 0]) + (1700000000).to_bytes(4, "big")
        mac = hmac.new(b"secret-one",
                       b"12345678" + bytes([192, 0, 2, 1])
                       + header, hashlib.sha256).digest()[:8]
        check("server cookie == Python HMAC reference",
              got.get("cookie") == (header + mac).hex(),
              got.get("cookie", ""))
        check("cookie verify current/rotated/expired",
              (got.get("cookie_verify"), got.get("cookie_rotated"),
               got.get("cookie_expired")) == ("0", "1", "-1"))
        check("ECS policy caps/opt-out",
              got.get("ecs") == "24,56,0,16")
        check("RRL burst then slip/drop",
              got.get("rrl") == "00121", got.get("rrl", ""))
        check("RRL refill", got.get("rrl_refill") == "0")
        check("QNAME minimisation plan",
              got.get("plan")
              == "com|example.com|www.example.com|3")
        check("QNAME plan root/invalid",
              got.get("plan_root") == "."
              and got.get("plan_bad") == "0")

        # ---- kv ----
        store = str(Path(td) / "a.kv")
        store2 = str(Path(td) / "b.kv")
        body = r'''
fn main() -> Int {
    let a = &"STORE_A";
    let b = &"STORE_B";
    kv_clear(a);
    kv_clear(b);
    kv_put(a, &"c", &"3");
    kv_put(a, &"a", &"1");
    kv_put(a, &"b", &"2");
    kv_put(a, &"d", &"4");
    var token = "";
    var seen = "";
    var done = false;
    var pages = 0;
    while !done && pages < 10 {
        let page = kv_scan(a, &token, 3);
        let view = &page;
        done = view.done;
        token = view.next_token.slice(
            0, view.next_token.len());
        var i = 0;
        while i < view.entries.len() {
            seen += view.entries[i].key.slice(
                0, view.entries[i].key.len());
            i = i + 1;
        }
        pages = pages + 1;
    }
    println("scan=" + seen + "," + to_string(pages));
    let token_before = kv_change_token(a);
    println("token_stable=" + to_string(
        kv_change_token(a) == token_before));
    kv_compact(a);
    println("token_after_compact=" + to_string(
        kv_change_token(a) == token_before));
    kv_put(b, &"a", &"1");
    kv_put(b, &"b", &"changed");
    kv_put(b, &"e", &"5");
    let diff = kv_diff(a, b);
    println("diff=" + diff.added[0] + "," + diff.removed[0]
        + "," + diff.removed[1] + "," + diff.changed[0]);
    println("changed_since=" + to_string(
        kv_changed_since(b, token_before)));
    return 0;
}
'''.replace("STORE_A", store).replace("STORE_B", store2)
        out, err = probe(td, "kv", body, ["kv"])
        got = kv_lines(out)
        check("kv probe builds/runs", out is not None, err)
        check("kv_scan resumable sorted pages",
              got.get("scan") == "abcd,2")
        check("kv change token stable + compaction-invariant",
              got.get("token_stable") == "true"
              and got.get("token_after_compact") == "true")
        check("kv_diff added/removed/changed",
              got.get("diff") == "e,c,d,b")
        check("kv_changed_since", got.get("changed_since") == "true")

        # ---- haptics AHAP + location GPX + camera sanity ----
        body = r'''
fn main() -> Int {
    let ahap = "{\"Version\":1.0,\"Pattern\":["
        + "{\"Event\":{\"Time\":0.0,"
        + "\"EventType\":\"HapticContinuous\","
        + "\"EventDuration\":0.2,\"EventParameters\":["
        + "{\"ParameterID\":\"HapticIntensity\","
        + "\"ParameterValue\":1.0},"
        + "{\"ParameterID\":\"HapticSharpness\","
        + "\"ParameterValue\":0.5}]}},"
        + "{\"ParameterCurve\":{"
        + "\"ParameterID\":\"HapticIntensityControl\","
        + "\"Time\":0.0,\"ParameterCurveControlPoints\":["
        + "{\"Time\":0.0,\"ParameterValue\":0.0},"
        + "{\"Time\":0.2,\"ParameterValue\":1.0}]}}]}";
    println("ahap_valid=" + to_string(hap_ahap_valid(&ahap)));
    println("ahap_exact_refused=" + to_string(
        !hap_ahap_representable(&ahap)));
    let sampled = hap_ahap_to_pattern_sampled(&ahap, 50);
    var text = "";
    var i = 0;
    while i < sampled.segments.len() {
        text += to_string(sampled.segments[i].duration_ms)
            + ":" + to_string(sampled.segments[i].intensity)
            + ":" + to_string(sampled.segments[i].sharpness)
            + " ";
        i = i + 1;
    }
    println("sampled=" + text);
    let audio = "{\"Version\":1.0,\"Pattern\":[{\"Event\":{"
        + "\"Time\":0.0,\"EventType\":\"AudioCustom\","
        + "\"EventDuration\":0.1}}]}";
    println("audio_refused=" + to_string(
        !hap_pattern_valid(
            &hap_ahap_to_pattern_sampled(&audio, 50))));
    let gpx_text = "<gpx version=\"1.1\"><trk><trkseg>"
        + "<trkpt lat=\"30.0444\" lon=\"31.2357\">"
        + "<ele>23.5</ele></trkpt>"
        + "<trkpt lat=\"30.1000\" lon=\"31.3000\"/>"
        + "</trkseg></trk></gpx>";
    let gpx = loc_track_from_gpx(&gpx_text);
    println("gpx=" + to_string(gpx.ok) + ","
        + to_string(gpx.fixes.len()) + ","
        + to_string(gpx.fixes[0].has_altitude));
    let round = loc_track_from_gpx(
        &loc_track_to_gpx(&gpx.fixes, &"cairo"));
    println("gpx_roundtrip=" + to_string(round.ok) + ","
        + to_string(round.fixes.len()));
    println("gpx_bad=" + loc_track_from_gpx(
        &"<gpx><trkpt lat=\"999\" lon=\"0\"/></gpx>").error);
    println("gpx_empty=" + loc_track_from_gpx(
        &"<gpx></gpx>").error);
    return 0;
}
'''
        out, err = probe(td, "haploc", body,
                         ["haptics", "location"])
        got = kv_lines(out)
        check("haptics/location probe builds/runs",
              out is not None, err)
        check("AHAP curve IDs validate (real Apple IDs)",
              got.get("ahap_valid") == "true")
        check("AHAP exact conversion still refuses curves",
              got.get("ahap_exact_refused") == "true")
        # Independent sampling: midpoints 25/75/125/175 ms of
        # a 0->1 ramp over 200 ms, intensity percent rounded.
        expect = []
        for mid in (25, 75, 125, 175):
            pct = round(mid / 200 * 100)
            expect.append(f"50:{pct}:50")
        sampled = got.get("sampled", "").split()
        close = len(sampled) == 4 and all(
            abs(int(s.split(":")[1]) - int(e.split(":")[1])) <= 1
            and s.split(":")[0] == "50"
            and s.split(":")[2] == "50"
            for s, e in zip(sampled, expect))
        check("AHAP sampled curve ~= Python reference", close,
              got.get("sampled", ""))
        check("AHAP audio refused in sampled conversion",
              got.get("audio_refused") == "true")
        check("GPX import points/elevation",
              got.get("gpx") == "true,2,true")
        check("GPX export->import round-trip",
              got.get("gpx_roundtrip") == "true,2")
        check("GPX bad coordinate / empty refused",
              got.get("gpx_bad") == "bad-coordinate"
              and got.get("gpx_empty") == "no-track-points")

        # ---- outside-developer example ----
        example_out = Path(td) / "example"
        built = run([str(YEVC), "build",
                     str(ROOT / "examples"
                         / "stage10_closure.yev"),
                     "-o", str(example_out)])
        check("outside example builds", built.returncode == 0,
              built.stdout + built.stderr)
        if built.returncode == 0:
            ran = run([str(example_out)], timeout=60)
            lines = ran.stdout.splitlines()
            check("outside example output",
                  lines[:5] == ["أبج", "[one] [two] three",
                                "DNSSEC Bogus",
                                "com -> www.example.com", "abc"]
                  and lines[5].startswith("segments=2")
                  and lines[6] == "gpx points=1",
                  ran.stdout)

        # ---- Android: a11y range + provider + SBOM ----
        tree_java = (ROOT / "android/java/com/yev/tasks"
                     / "YevA11yTree.java").read_text()
        activity = (ROOT / "android/java/com/yev/tasks"
                    / "YevActivity.java").read_text()
        manifest = (ROOT / "android/app"
                    / "AndroidManifest.xml").read_text()
        check("a11y range fields parsed (17-field lines)",
              "rangeCurrent" in tree_java
              and "f.length == 17" in tree_java)
        check("TalkBack RangeInfo set from range fields",
              "setRangeInfo" in activity
              and "node.hasRange" in activity)
        check("FileProvider declared non-exported + grants",
              "YevFileProvider" in manifest
              and 'android:exported="false"' in manifest
              and "grantUriPermissions" in manifest)
        provider = (ROOT / "android/java/com/yev/tasks"
                    / "YevFileProvider.java").read_text()
        check("provider canonical containment + read-only",
              "getCanonicalPath" in provider
              and "MODE_READ_ONLY" in provider)
        check("share-file intent grants read URI",
              "yevShareFile" in activity
              and "FLAG_GRANT_READ_URI_PERMISSION" in activity)
        # SBOM/privacy writer on a synthetic APK.
        spec = importlib.util.spec_from_file_location(
            "build_android_app",
            ROOT / "scripts" / "build_android_app.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        fake_apk = Path(td) / "fake.apk"
        with zipfile.ZipFile(fake_apk, "w") as z:
            z.writestr("classes.dex", b"dex-bytes")
            z.writestr("lib/arm64-v8a/libyev.so", b"so-bytes")
        sbom_path, privacy_path = module.write_sbom_and_privacy(
            td, str(fake_apk), 7, "1.2.3")
        sbom = json.loads(Path(sbom_path).read_text())
        privacy = json.loads(Path(privacy_path).read_text())
        hashes = {c["name"]: c["hashes"][0]["content"]
                  for c in sbom["components"]}
        check("SBOM CycloneDX hashes match file bytes",
              sbom["bomFormat"] == "CycloneDX"
              and hashes.get("classes.dex")
              == hashlib.sha256(b"dex-bytes").hexdigest())
        check("privacy report from packaged manifest",
              privacy["internetPermission"] is False
              and "android.permission.VIBRATE"
              in privacy["permissions"]
              and privacy["versionCode"] == 7)
        # Java host test for the a11y tree, when javac exists.
        javac = None
        for candidate in [
                Path.home() / "Android/jdk-17.0.21.1+2/bin/javac"]:
            if candidate.exists():
                javac = candidate
        if javac:
            classes = Path(td) / "classes"
            classes.mkdir()
            built = run([str(javac), "-d", str(classes),
                         str(ROOT / "android/java/com/yev/tasks"
                             / "YevA11yTree.java"),
                         str(ROOT / "android/tests"
                             / "YevA11yTreeTest.java")])
            check("a11y Java host test compiles",
                  built.returncode == 0,
                  built.stdout + built.stderr)
            if built.returncode == 0:
                java = javac.parent / "java"
                ran = run([str(java), "-cp", str(classes),
                           "com.yev.tasks.YevA11yTreeTest"], timeout=60)
                check("a11y Java host test passes",
                      ran.returncode == 0,
                      ran.stdout + ran.stderr)
        else:
            print("note: javac not found; Java host test skipped")
        # Whole shim (incl. YevFileProvider) vs android.jar.
        android_jar = (Path.home() / "Android/sdk/platforms"
                       / "android-34/android.jar")
        if javac and android_jar.exists():
            shim_classes = Path(td) / "shim-classes"
            shim_classes.mkdir()
            sources = sorted(str(p) for p in
                (ROOT / "android/java/com/yev/tasks").glob("*.java"))
            built = run([str(javac), "-encoding", "UTF-8",
                         "-source", "8", "-target", "8",
                         "-cp", str(android_jar),
                         "-d", str(shim_classes)] + sources)
            check("Android shim compiles vs android.jar",
                  built.returncode == 0
                  and (shim_classes / "com/yev/tasks"
                       / "YevFileProvider.class").exists(),
                  built.stdout + built.stderr)

    passed = sum(CHECKS)
    print(f"check_closure_stage10: {passed}/{len(CHECKS)}")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
