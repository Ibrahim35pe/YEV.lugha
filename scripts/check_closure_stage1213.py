#!/usr/bin/env python3
"""Closure stages 12-13 independent checks.

References share no code with the YEV implementation:
RFC 9369 Appendix A vectors (QUIC v2 keys/Retry), HKDF
early-secret derivation via hashlib/hmac (0-RTT), Python
re on bytes (regex byte mode), the idna package with
UTS #46 processing, the published Open Location Code
example, datetime (HLS program-date-time), a cmath DFT
(sensors FFT), and javac against android.jar (Android
hardware sessions, when the SDK is present). Plus the
outside-developer example. Prints a check count and exits
nonzero on any failure.
"""
import cmath
import datetime
import hashlib
import hmac as hmac_mod
import math
import os
import re
import shutil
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


def run(cmd, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def probe(td, name, body, imports):
    src = ROOT / f".stage1213-{name}.yev"
    lines = [f'import "std/{m}.yev";' for m in imports]
    src.write_text("\n".join(lines) + "\n" + body)
    out = Path(td) / name
    try:
        built = run([str(YEVC), "build", str(src), "-o", str(out)])
        if built.returncode != 0:
            return None, built.stderr
        ran = run([str(out)], timeout=60)
        return ran.stdout.strip().splitlines(), ran.stderr
    finally:
        src.unlink(missing_ok=True)


def hkdf_expand_label(secret, label, length):
    info = (length.to_bytes(2, "big")
            + bytes([len(b"tls13 " + label)])
            + b"tls13 " + label + b"\x00")
    out = b""
    block = b""
    counter = 1
    while len(out) < length:
        block = hmac_mod.new(secret, block + info
                             + bytes([counter]),
                             hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def main():
    if not YEVC.exists():
        print("yevc not built", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        # --- QUIC v2 (RFC 9369 Appendix A) + 0-RTT ---
        psk = bytes(range(32))
        hello_hash = hashlib.sha256(b"client hello").digest()
        early = hmac_mod.new(b"\x00" * 32, psk,
                             hashlib.sha256).digest()
        traffic = hkdf_expand_label(
            early, b"c e traffic", 32)
        # Derive-Secret uses the transcript hash as context.
        info = (32 .to_bytes(2, "big")
                + bytes([len(b"tls13 c e traffic")])
                + b"tls13 c e traffic"
                + bytes([len(hello_hash)]) + hello_hash)
        block = hmac_mod.new(early, info + b"\x01",
                             hashlib.sha256).digest()
        traffic = block[:32]
        zero_rtt_key = hkdf_expand_label(
            traffic, b"quicv2 key", 16).hex()
        body = """
fn main() -> Int {
    let dcid = crypto_const_hex(&"8394c8f03e515708");
    let keys = quic_initial_keys_version(&dcid,
        QUIC_VERSION_2);
    println(crypto_hex(&keys.client.key));
    println(crypto_hex(&keys.client.iv));
    println(crypto_hex(&keys.client.hp));
    println(crypto_hex(&keys.server.key));
    println(crypto_hex(&keys.server.iv));
    println(crypto_hex(&keys.server.hp));
    let retry_hex = "cf6b3343cf0008f067a5502a4262b574"
        + "6f6b656ec8646ce8bfe33952d955543665dcc7b6";
    let retry = crypto_const_hex(&retry_hex);
    println(quic_verify_retry_version(&dcid, &retry,
        QUIC_VERSION_2));
    println(quic_verify_retry_version(&dcid, &retry,
        QUIC_VERSION_1));
    println(quic_wire_packet_type(QUIC_VERSION_2,
        QUIC_PACKET_INITIAL));
    println(quic_wire_packet_type(QUIC_VERSION_2,
        QUIC_PACKET_ZERO_RTT));
    println(quic_wire_packet_type(QUIC_VERSION_2,
        QUIC_PACKET_HANDSHAKE));
    println(quic_wire_packet_type(QUIC_VERSION_2,
        QUIC_PACKET_RETRY));
    let peer: List<Int> = [QUIC_VERSION_1];
    println(quic_choose_version(&peer));
    println(quic_version_choice_ok(QUIC_VERSION_2,
        &peer));
    var psk: List<Int> = [];
    var i = 0;
    while i < 32 {
        psk.push(i);
        i = i + 1;
    }
    let hello = sha256_digest(&"client hello");
    let zkeys = quic_zero_rtt_keys(&psk,
        TLS_SUITE_AES128_GCM, &hello, QUIC_VERSION_2);
    println(crypto_hex(&zkeys.key));
    let bad = QuicEarlyDataOffer {
        ticket_version: QUIC_VERSION_1,
        connection_version: QUIC_VERSION_2,
        ticket_alpn: "doq", connection_alpn: "doq",
        max_early_data_size: 16384, ticket_age_ms: 1,
        replay_window_ms: 10000, seen_before: false,
        remembered_max_data: 0, offered_max_data: 0,
        remembered_max_streams_bidi: 0,
        offered_max_streams_bidi: 0
    };
    println(quic_early_data_decide(&bad).decision);
    var cache = quic_replay_cache_new(1);
    println(quic_replay_cache_record(&mut cache,
        &"fp1", 0, 10000));
    println(quic_replay_cache_record(&mut cache,
        &"fp2", 1, 10000));
    println(quic_replay_cache_seen(&cache, &"fp1", 9999));
    println(quic_replay_cache_seen(&cache, &"fp1", 10001));
    return 0;
}
"""
        lines, err = probe(td, "quic", body, ["quic"])
        check("quic probe builds/runs", lines is not None, err)
        if lines:
            check("RFC9369 client key",
                  lines[0] == "8b1a0bc121284290a29e0971b5cd045d")
            check("RFC9369 client iv",
                  lines[1] == "91f73e2351d8fa91660e909f")
            check("RFC9369 client hp",
                  lines[2] == "45b95e15235d6f45a6b19cbcb0294ba9")
            check("RFC9369 server key",
                  lines[3] == "82db637861d55e1d011f19ea71d5d2a7")
            check("RFC9369 server iv",
                  lines[4] == "dd13c276499c0249d3310652")
            check("RFC9369 server hp",
                  lines[5] == "edf6d05c83121201b436e16877593c3a")
            check("RFC9369 retry verifies as v2",
                  lines[6] == "true")
            check("v2 retry rejected as v1",
                  lines[7] == "false")
            check("v2 packet types rotated",
                  lines[8:12] == ["1", "2", "3", "0"])
            check("VN chooses common v1",
                  lines[12] == "1")
            check("downgrade to unadvertised v2 refused",
                  lines[13] == "false")
            check("0-RTT key matches HKDF reference",
                  lines[14] == zero_rtt_key,
                  f"{lines[14]} vs {zero_rtt_key}")
            check("cross-version ticket rejected",
                  lines[15] == "0")
            check("replay cache records then refuses full",
                  lines[16:18] == ["true", "false"])
            check("replay fingerprint expires",
                  lines[18:20] == ["true", "false"])

        # --- regex byte mode vs Python re on bytes ---
        cases = [
            (rb"[\x80-\xff]+", b"a\xff\xfeb"),
            (rb"a{2,3}b", b"caaab"),
            (rb"(?i)AbC", b"xaBcY"),
            (rb"[[:alpha:]]+", b"123abc456"),
            (rb"\bword\b", b"a word here"),
            (rb"x{0,2}y", b"xxy"),
            (rb"[^a]+", b"aabbaa"),
            (rb"\d{4}-\d{2}", b"on 2026-12-26 ok"),
            (rb"(ab|a)b", b"ab"),
            (rb"^b", b"a\nb"),
            (rb"(?m)^b", b"a\nb"),
            (rb"a.c", b"a\xffc"),
        ]
        # POSIX class is YEV/Rust syntax; Python needs the
        # equivalent class for the reference.
        py_cases = [
            (p.replace(rb"[[:alpha:]]", rb"[A-Za-z]"), t)
            for p, t in cases
        ]
        expected = []
        for pattern, text in py_cases:
            m = re.search(pattern, text)
            expected.append(
                f"{m.start() * 100 + m.end()}" if m else "-1")
        yev_cases = []
        for pattern, text in cases:
            pat = pattern.decode("latin1").replace(
                "\\", "\\\\").replace('"', '\\"')
            txt = "".join(
                chr(b) if 32 <= b < 127 and chr(b) not in '"\\'
                else f'" + byte_string({b}) + "'
                for b in text)
            yev_cases.append(
                f'    show("{pat}", "{txt}");')
        body = """
fn show(pattern: String, text: String) -> Unit {
    match regex_bytes_compile(&pattern) {
        Some(re) => {
            match regex_bytes_search(&re, &text) {
                Some(span) => println(span.0 * 100 + span.1),
                None => println(-1)
            };
        },
        None => println(-99)
    };
}
fn main() -> Int {
""" + "\n".join(yev_cases) + """
    match regex_bytes_compile(&"[a-") {
        Some(re) => println(1),
        None => println(0)
    };
    match regex_bytes_compile(&"\\\\p{L}+") {
        Some(re) => println(1),
        None => println(0)
    };
    return 0;
}
"""
        lines, err = probe(td, "regex", body, ["regex"])
        check("regex byte probe builds/runs",
              lines is not None, err)
        if lines:
            for i, (pattern, _text) in enumerate(cases):
                check(f"byte regex {pattern!r}",
                      lines[i] == expected[i],
                      f"{lines[i]} vs {expected[i]}")
            check("invalid byte pattern refused",
                  lines[len(cases)] == "0")
            check(r"\p refused in byte mode",
                  lines[len(cases) + 1] == "0")

        # --- UTS #46 vs idna package ---
        try:
            import idna
            domains = ["faß.de", "Βόλος.com", "bücher.de",
                       "例え.テスト", "ＦＵＬＬＷＩＤＴＨ.com",
                       "مثال.إختبار", "ΣΣ.gr", "İ.example",
                       "EXAMPLE.COM"]
            expected = [idna.encode(d, uts46=True).decode()
                        for d in domains]
            calls = "\n".join(
                f'    println(net_uts46_to_ascii(&"{d}"));'
                for d in domains)
            body = f"""
fn main() -> Int {{
{calls}
    println("[" + net_uts46_to_ascii(&"☃-⌘.com") + "]");
    println("[" + net_uts46_to_ascii(&"-bad.com") + "]");
    println(net_uts46_to_ascii_mode(&"faß.de", true));
    return 0;
}}
"""
            lines, err = probe(td, "net", body, ["net"])
            check("uts46 probe builds/runs",
                  lines is not None, err)
            if lines:
                for i, d in enumerate(domains):
                    check(f"UTS46 {d}", lines[i] == expected[i],
                          f"{lines[i]} vs {expected[i]}")
                check("disallowed symbol refused",
                      lines[len(domains)] == "[]")
                check("leading hyphen refused",
                      lines[len(domains) + 1] == "[]")
                check("transitional ß maps to ss",
                      lines[len(domains) + 2] == "fass.de")
        except ImportError:
            check("idna package available", False,
                  "python idna missing")

        # --- DNS IXFR diff/apply + serial arithmetic ---
        body = """
fn main() -> Int {
    var old_zone: List<DnsRawRecord> = [];
    let r1 = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(1);
    old_zone.push(dns_make_record(&"www.example.", 1,
        3600, &r1));
    let r2 = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(9);
    old_zone.push(dns_make_record(&"mail.example.", 1,
        3600, &r2));
    var new_zone: List<DnsRawRecord> = [];
    let r3 = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(2);
    new_zone.push(dns_make_record(&"www.example.", 1,
        3600, &r3));
    new_zone.push(dns_make_record(&"mail.example.", 1,
        3600, &r2));
    let messages = dns_zone_ixfr_messages(7, &"example.",
        &old_zone, &new_zone, 100, 101, 100);
    let parsed = dns_ixfr_parse(&messages);
    println(parsed.ok);
    println(parsed.deleted.len());
    println(parsed.added.len());
    let applied = dns_zone_apply_ixfr(&old_zone, &parsed);
    println(applied.len());
    println(dns_zone_contains(&applied, &new_zone[0]));
    println(dns_zone_contains(&applied, &old_zone[0]));
    let current = dns_zone_ixfr_messages(7, &"example.",
        &old_zone, &new_zone, 100, 101, 101);
    println(dns_ixfr_parse(&current).up_to_date);
    let unknown = dns_zone_ixfr_messages(7, &"example.",
        &old_zone, &new_zone, 100, 101, 55);
    println(dns_ixfr_parse(&unknown).is_axfr);
    println(dns_serial_newer(0, 4294967295));
    println(dns_serial_newer(4294967295, 0));
    println(dns_zone_next_serial(4294967295));
    return 0;
}
"""
        lines, err = probe(td, "dns", body, ["dns"])
        check("dns probe builds/runs", lines is not None, err)
        if lines:
            check("IXFR delta parses", lines[0] == "true")
            check("IXFR one deleted one added",
                  lines[1:3] == ["1", "1"])
            check("IXFR apply yields new zone",
                  lines[3:6] == ["2", "true", "false"])
            check("IXFR up-to-date single SOA",
                  lines[6] == "true")
            check("IXFR unknown serial falls back to AXFR",
                  lines[7] == "true")
            check("RFC1982 serial wrap",
                  lines[8:11] == ["true", "false", "0"])

        # --- engines: maps / contacts / video / sensors ---
        samples = [math.sin(2 * math.pi * 4 * i / 64)
                   + 0.5 * math.sin(2 * math.pi * 9 * i / 64)
                   for i in range(64)]
        dft = []
        for k in range(33):
            total = sum(samples[n]
                        * cmath.exp(-2j * math.pi * k * n / 64)
                        for n in range(64))
            mag = abs(total) * 2 / 64
            if k in (0, 32):
                mag /= 2
            dft.append(mag)
        pdt = int(datetime.datetime(
            2026, 12, 26, 4, 50, 47,
            tzinfo=datetime.timezone(
                datetime.timedelta(hours=2))
        ).timestamp() * 1000)
        sample_literals = ", ".join(f"{s:.12f}"
                                    for s in samples)
        body = f"""
fn main() -> Int {{
    println(maps_plus_code_encode(
        &maps_point(47.365590, 8.524997), 10));
    println(maps_plus_code_encode(
        &maps_point(47.365590, 8.524997), 11));
    let centre = maps_plus_code_decode(&"8FVC9G8F+6X");
    println(toInt(centre.lat * 1000000.0));
    println(toInt(centre.lon * 1000000.0));
    println(maps_plus_code_is_valid(&"8FVC9G8F+6X"));
    println(maps_plus_code_is_valid(&"8FVC9G8F6X"));
    var events: List<CcEvent> = [];
    events.push(CcEvent {{ id: 1, title: "x",
        start_min: 100, end_min: 200, tz_offset_min: 0,
        recur_kind: 0, recur_interval: 1, recur_count: 0,
        recur_until_min: 0, reminders: [] }});
    events.push(CcEvent {{ id: 2, title: "y",
        start_min: 150, end_min: 260, tz_offset_min: 0,
        recur_kind: 0, recur_interval: 1, recur_count: 0,
        recur_until_min: 0, reminders: [] }});
    let exported = cc_vfreebusy_export(&events, 0, 1000, 0);
    println(exported.contains(&"x"));
    let parsed = cc_vfreebusy_parse(&exported);
    println(parsed.len());
    println(parsed[0].start_min * 1000
        + parsed[0].end_min);
    let key_line = "#EXT-X-KEY:METHOD=AES-128,"
        + "URI=\\"k.bin\\","
        + "IV=0x9c7db8778570335f9c7db8778570335f";
    let key = vid_hls_key_parse(&key_line);
    println(key.ok);
    println(key.method);
    let bad_key = vid_hls_key_parse(
        &"#EXT-X-KEY:METHOD=AES-128");
    println(bad_key.ok);
    let range = vid_hls_byterange_parse(
        &"#EXT-X-BYTERANGE:1000");
    let resolved = vid_byterange_resolve(&range, 5000);
    println(resolved.0 * 10000 + resolved.1);
    let pdt_line = "#EXT-X-PROGRAM-DATE-TIME:"
        + "2026-12-26T04:50:47.000+02:00";
    println(vid_hls_program_date_time_ms(&pdt_line));
    println(vid_hls_program_date_time_ms(
        &"#EXT-X-PROGRAM-DATE-TIME:not-a-date"));
    var samples: List<Float> = [{sample_literals}];
    let mags = sens_fft_magnitudes(&samples, false);
    println(toInt(mags[4] * 1000.0));
    println(toInt(mags[9] * 1000.0));
    println(sens_fft_magnitudes(
        &samples, false).len());
    var odd: List<Float> = [1.0, 2.0, 3.0];
    println(sens_fft_magnitudes(&odd, false).len());
    return 0;
}}
"""
        lines, err = probe(td, "engines", body,
                           ["maps", "contacts_calendar",
                            "video", "sensors"])
        check("engines probe builds/runs",
              lines is not None, err)
        if lines:
            check("OLC reference encode",
                  lines[0] == "8FVC9G8F+6X")
            check("OLC grid encode",
                  lines[1] == "8FVC9G8F+6XQ")
            check("OLC decode centre lat",
                  abs(int(lines[2]) - 47365562) <= 1)
            check("OLC decode centre lon",
                  abs(int(lines[3]) - 8524937) <= 1)
            check("OLC validity",
                  lines[4:6] == ["true", "false"])
            check("VFREEBUSY carries no title",
                  lines[6] == "false")
            check("VFREEBUSY merged period",
                  lines[7:9] == ["1", "100260"])
            check("HLS key parse", lines[9:11]
                  == ["true", "AES-128"])
            check("HLS key without URI refused",
                  lines[11] == "false")
            check("HLS byterange continuation",
                  lines[12] == "50006000")
            check("HLS PDT matches datetime",
                  lines[13] == str(pdt))
            check("HLS PDT malformed refused",
                  lines[14] == "-1")
            check("FFT bin 4 magnitude vs DFT",
                  abs(int(lines[15]) - dft[4] * 1000) <= 2)
            check("FFT bin 9 magnitude vs DFT",
                  abs(int(lines[16]) - dft[9] * 1000) <= 2)
            check("FFT spectrum length", lines[17] == "33")
            check("FFT non-power-of-two refused",
                  lines[18] == "0")

        # --- Android hardware sessions compile ---
        javac = shutil.which("javac")
        sdk_jar = Path.home() / "Android/sdk/platforms" \
            "/android-34/android.jar"
        jdk = Path.home() / "Android/jdk-17.0.21.1+2/bin/javac"
        if jdk.exists():
            javac = str(jdk)
        if javac and sdk_jar.exists():
            out_dir = Path(td) / "javac"
            out_dir.mkdir()
            built = run([javac, "-cp", str(sdk_jar), "-d",
                         str(out_dir),
                         str(ROOT / "android/java/com/yev/tasks"
                             "/YevHardwareSessions.java"),
                         str(ROOT / "android/java/com/yev/tasks"
                             "/YevSessionPolicy.java")])
            check("Android hardware sessions compile "
                  "against android.jar",
                  built.returncode == 0, built.stderr[:400])
            check("Android session classes produced",
                  (out_dir / "com/yev/tasks"
                   "/YevHardwareSessions.class").exists())
        else:
            check("Android SDK present for javac check",
                  False, "javac/android.jar not found")

        # --- outside-developer example ---
        out = Path(td) / "example"
        built = run([str(YEVC), "build",
                     str(ROOT / "examples"
                         "/stage1213_closure.yev"),
                     "-o", str(out)])
        check("example builds", built.returncode == 0,
              built.stderr[:400])
        if built.returncode == 0:
            ran = run([str(out)], timeout=60)
            lines = ran.stdout.strip().splitlines()
            check("example runs clean",
                  ran.returncode == 0 and len(lines) == 21,
                  ran.stdout + ran.stderr)
            check("example QUIC v2 key",
                  len(lines) > 1 and lines[1]
                  == "8b1a0bc121284290a29e0971b5cd045d")
            check("example Arabic domain",
                  "xn--mgbh0fb.xn--kgbechtv" in lines)

    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
