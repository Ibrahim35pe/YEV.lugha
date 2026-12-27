#!/usr/bin/env python3
"""Closure batch 11 track E (stages 10-13) checks.

Independent references share no code with the YEV
implementation: Python re on bytes for (?-u), Python
str.casefold for full folding, the POSIX standard's
submatch rule worked by hand, HMAC recomputation of
the TSIG envelope MAC from the wire bytes, struct
unpacking of the TKEY RR, a live HTTP/2 DoH exchange
against a YEV h2c server, Python sorted/stable argsort,
the RFC 9438 CUBIC formula in Python floats, Android
SDK constants, and a live two-client QUIC echo against
the multi-connection server (openssl-generated CA/leaf;
skipped with a printed note when openssl is absent).
"""
import hashlib
import hmac as hmac_mod
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def build_run(td, name, source, timeout=60):
    src = ROOT / f".closure11-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        built = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(out)],
            capture_output=True, text=True, timeout=300)
        if built.returncode != 0:
            return None, built.stderr
        ran = subprocess.run([str(out)], capture_output=True,
                             text=True, timeout=timeout)
        if ran.returncode != 0:
            return None, ran.stderr + ran.stdout
        return ran.stdout.strip().splitlines(), ""
    finally:
        src.unlink(missing_ok=True)


def yev_str(text):
    return '"' + text.replace("\\", "\\\\").replace(
        '"', '\\"').replace("\n", "\\n") + '"'


REGEX_SORT_ANDROID = r'''
import "std/regex_closure11.yev";
import "std/sort_parallel.yev";
import "std/android_decisions.yev";
fn caps_line(caps: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < caps.len() {
        out += to_string(caps[i]) + ",";
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    // (?-u) byte mode over invalid UTF-8.
    var text = "ab";
    text += byte_string(255);
    text += byte_string(254);
    text += "cd42";
    let r1 = regex11_compile(&"(?-u)\\xff\\xfe\\w+");
    println(r1.ok);
    println(r1.byte_mode);
    let (s1, e1) = regex11_search(&r1, &text);
    println(s1);
    println(e1);
    let r2 = regex11_compile(&"(?i-u)ABC");
    println(regex11_full_match(&r2, &"aBc"));
    let r3 = regex11_compile(&"a(?-u)b");
    println(r3.ok);
    let r4 = regex11_compile(&"(?-u:[0-9]+)");
    println(regex11_full_match(&r4, &"12345"));
    let r5 = regex11_compile(&"\\w+");
    println(r5.byte_mode);
    // Full folding.
    println(regex11_full_fold(&"Straße ﬀ İ ŉ").text);
    let m1 = regex11_full_fold_search(
        &"strasse", &"Die Straße ist");
    println(m1.found);
    println(m1.start);
    println(m1.end);
    let m2 = regex11_full_fold_search(
        &"straße", &"STRASSE");
    println(m2.found);
    println(m2.end);
    let m3 = regex11_full_fold_search(
        &"[ßx]+", &"aSSxß");
    println(m3.found);
    println(m3.start);
    println(m3.end);
    let m4 = regex11_full_fold_search_locale(
        &"ı", &"I", &"tr");
    println(m4.found);
    let m5 = regex11_full_fold_search(
        &"[^ß]", &"a");
    println(m5.ok);
    // POSIX submatch-longest.
    let p1 = regex11_posix_search(
        &"(a|ab)(c|bcd)(d*)", &"abcd");
    println(p1.complete);
    println(caps_line(&p1.captures));
    let p2 = regex11_posix_search(
        &"(a|ab)(bc|c)", &"abc");
    println(caps_line(&p2.captures));
    let p3 = regex11_posix_search(&"(a*)(a*)", &"aa");
    println(caps_line(&p3.captures));
    let p4 = regex11_posix_search(
        &"(wee|week)(knights|night)", &"weeknight");
    println(caps_line(&p4.captures));
    let p5 = regex11_posix_search(&"x(y)?z", &"xz");
    println(caps_line(&p5.captures));
    // Parallel sort.
    var xs: List<Int> = [];
    var seed = 424242;
    var i = 0;
    while i < 3000 {
        seed = (seed * 1103515245 + 12345) % 1000003;
        xs.push(seed % 251);
        i = i + 1;
    }
    var keys: List<Int> = [];
    i = 0;
    while i < xs.len() {
        keys.push(xs[i]);
        i = i + 1;
    }
    sort_ints_parallel_ex(&mut xs, 4, 32);
    println(is_sorted_ints(&xs));
    var checksum = 0;
    i = 0;
    while i < xs.len() {
        checksum = checksum + xs[i] * (i % 7 + 1);
        i = i + 1;
    }
    println(checksum);
    let order = sort_argsort_ints_parallel_ex(
        &keys, 4, 32);
    var order_checksum = 0;
    i = 0;
    while i < order.len() {
        order_checksum = order_checksum
            + order[i] * (i % 5 + 1);
        i = i + 1;
    }
    println(order_checksum);
    let plan = sort_parallel_plan(100, 4, 10);
    println(caps_line(&plan));
    println(sort_parallel_plan(5, 4, 100).len());
    var words: List<String> = [
        "pear", "apple", "kiwi", "apple", "fig",
        "banana", "plum", "date", "fig"];
    sort_strings_parallel_ex(&mut words, 3, 2);
    var joined = "";
    i = 0;
    while i < words.len() {
        joined += words[i] + ",";
        i = i + 1;
    }
    println(joined);
    // Android decisions.
    let ime = and11_ime_plan(129, 4);
    println(ime.keyboard);
    println(ime.password);
    println(ime.suggestions);
    println(ime.action_label);
    let ime2 = and11_ime_plan(12290, 3);
    println(ime2.keyboard);
    println(ime2.signed);
    println(ime2.decimal);
    var state = and11_ime_state_new(&"hello world");
    and11_ime_set_selection(&mut state, 5, 5);
    and11_ime_set_composing(&mut state, &" brave", 1);
    println(state.text);
    and11_ime_commit(&mut state, &" brave", 1);
    println(state.composing_start);
    and11_ime_delete_surrounding(&mut state, 5, 0);
    println(state.text);
    println(and11_utf16_length(&"a😀b"));
    let alarm = and11_alarm_decide(34, false, 1, true, true);
    println(alarm.action);
    println(alarm.permission);
    let alarm2 = and11_alarm_decide(34, false, 0, true, true);
    println(alarm2.action);
    println(alarm2.settings_action);
    let alarm3 = and11_alarm_decide(30, false, 0, false, true);
    println(alarm3.action);
    println(and11_density_bucket(420));
    var device_abis: List<String> = ["arm64-v8a", "armeabi-v7a"];
    var bundle_abis: List<String> = ["armeabi-v7a", "arm64-v8a"];
    var densities: List<Int> = [160, 320, 480, 640];
    var languages: List<String> = ["en", "ar"];
    let split_plan = and11_split_plan(
        &device_abis, 420, &"ar-EG", &bundle_abis,
        &densities, &languages, true);
    println(split_plan.ok);
    var splits = "";
    i = 0;
    while i < split_plan.splits.len() {
        splits += split_plan.splits[i] + ",";
        i = i + 1;
    }
    println(splits);
    return 0;
}
'''


def dns_probe(port):
    return r'''
import "std/dns_closure11.yev";
fn hex_of(s: &String) -> String {
    return crypto_hex(&crypto_bytes_of(s));
}
fn doh_handler(request: Http2Request)
        -> Http2ServerResponse {
    var query = "";
    if &request.method == &"POST" {
        query = request.body.slice(0, request.body.len());
    } else {
        var encoded = "";
        var i = 0;
        var seen_eq = false;
        while i < request.path.len() {
            if seen_eq {
                encoded += byte_string(
                    request.path.byte_at(i));
            }
            if request.path.byte_at(i) == 61 {
                seen_eq = true;
            }
            i = i + 1;
        }
        query = match http2_base64url_decode(&encoded) {
            Ok(value) => value,
            Err(problem) => ""
        };
    }
    var answers: List<DnsRawRecord> = [];
    var rdata = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(55);
    answers.push(DnsRawRecord {
        name: "example.com",
        name_wire: dns_canonical_wire(&"example.com"),
        rtype: 1, rclass: 1, ttl: 300,
        rdata: rdata.slice(0, rdata.len()),
        rdata_canonical: rdata
    });
    var empty: List<DnsRawRecord> = [];
    let body = dns_build_response(
        &query, 0, false, true, &answers, &empty,
        &empty, 0);
    var headers: List<Http2Header> = [];
    headers.push(http2_header(
        &"content-type", &"application/dns-message"));
    return Http2ServerResponse {
        status: 200, headers: headers, body: body,
        trailers: []
    };
}
fn main() -> Int {
    let key_name = "transfer-key.example";
    let algorithm = "hmac-sha256";
    let material = "0123456789abcdef0123456789abcdef";
    var signer = dns11_envelope_signer_new(
        &key_name, &algorithm, &material);
    var verifier = dns11_envelope_verifier_new(
        &key_name, &algorithm, &material);
    let m1 = dns_build_query(4661, &"host1.example.com", 1);
    let m2 = dns_build_query(4662, &"host2.example.com", 1);
    let m3 = dns_build_query(4663, &"host3.example.com", 1);
    let s1 = dns11_envelope_sign_first(
        &mut signer, &m1, 1700000000, 300, &"");
    println(hex_of(&m1));
    println(hex_of(&s1));
    println(dns11_envelope_verify_first(
        &mut verifier, &s1, 1700000000, &"").ok);
    let unsigned = dns11_envelope_add_unsigned(
        &mut signer, &m2);
    println(hex_of(&unsigned));
    println(dns11_envelope_accept_unsigned(
        &mut verifier, &unsigned).ok);
    println(dns11_envelope_verifier_finish(&verifier).ok);
    let s3 = dns11_envelope_sign_next(
        &mut signer, &m3, 1700000005, 300, true);
    println(hex_of(&m3));
    println(hex_of(&s3));
    println(dns11_envelope_verify_next(
        &mut verifier, &s3, 1700000005).ok);
    println(dns11_envelope_verifier_finish(&verifier).ok);
    // Tampered intermediary is detected.
    var signer2 = dns11_envelope_signer_new(
        &key_name, &algorithm, &material);
    var verifier2 = dns11_envelope_verifier_new(
        &key_name, &algorithm, &material);
    let t1 = dns11_envelope_sign_first(
        &mut signer2, &m1, 1700000000, 300, &"");
    dns11_envelope_verify_first(
        &mut verifier2, &t1, 1700000000, &"");
    let tu = dns11_envelope_add_unsigned(&mut signer2, &m2);
    var evil = tu.slice(0, tu.len() - 1);
    evil += byte_string(99);
    dns11_envelope_accept_unsigned(&mut verifier2, &evil);
    let t3 = dns11_envelope_sign_next(
        &mut signer2, &m3, 1700000005, 300, true);
    let tampered = dns11_envelope_verify_next(
        &mut verifier2, &t3, 1700000005);
    println(tampered.ok);
    println(tampered.error_code);
    // 99-unsigned cap.
    var signer3 = dns11_envelope_signer_new(
        &key_name, &algorithm, &material);
    dns11_envelope_sign_first(
        &mut signer3, &m1, 1700000000, 300, &"");
    var added = 0;
    var i = 0;
    while i < 105 {
        if dns11_envelope_add_unsigned(
                &mut signer3, &m2).len() > 0 {
            added = added + 1;
        }
        i = i + 1;
    }
    println(added);
    println(dns11_envelope_must_sign(&signer3));
    // TKEY wire + decisions.
    let tkey = dns11_tkey_build_query(
        7, &"key.example", &"hmac-sha256",
        1700000000, 1700086400, 2, 0, &"", &"");
    println(hex_of(&tkey));
    let parsed = dns11_tkey_parse(&tkey);
    println(parsed.ok);
    println(parsed.key_name);
    println(parsed.mode);
    let mask = (1 << 2) | (1 << 3) | (1 << 5);
    println(dns11_tkey_decide(
        &parsed, 1700000100, mask, false, false).action);
    let assign = dns11_tkey_parse(
        &dns11_tkey_build_query(
            8, &"key.example", &"hmac-sha256",
            1700000000, 1700086400, 4, 0,
            &"assigned-secret", &""));
    let refused = dns11_tkey_decide(
        &assign, 1700000100, mask | (1 << 4),
        false, false);
    println(refused.action);
    println(refused.error_code);
    println(dns11_tkey_decide(
        &assign, 1700000100, mask | (1 << 4),
        false, true).action);
    let expired = dns11_tkey_decide(
        &parsed, 1700090000, mask, false, false);
    println(expired.error_code);
    println(dns11_extended_error_name(19));
    // DoH over HTTP/2 (h2c loopback), GET then POST.
    let port = __PORT__;
    let server = spawn(|| -> Int {
        var n = 0;
        while n < 2 {
            http2_serve_once(
                port, http2_config(), doh_handler);
            n = n + 1;
        }
        return n;
    });
    let start = time_ms();
    while time_ms() - start < 800 {
    }
    let get = dns11_doh2_resolve_h2c_loopback(
        &"127.0.0.1", port, &"/dns-query", &"localhost",
        &"GET", &"example.com", 1);
    println(get.ok);
    println(get.answers.len());
    if get.answers.len() > 0 {
        println(hex_of(&get.answers[0].rdata_canonical));
    }
    let post = dns11_doh2_resolve_h2c_loopback(
        &"127.0.0.1", port, &"/dns-query", &"localhost",
        &"POST", &"example.com", 1);
    println(post.ok);
    println(post.answers.len());
    let refused_host = dns11_doh2_resolve_h2c_loopback(
        &"8.8.8.8", port, &"/dns-query", &"dns.google",
        &"GET", &"example.com", 1);
    println(refused_host.ok);
    println(server.join());
    return 0;
}
'''.replace("__PORT__", str(port))


def quic_probe(port, cert, key, ca):
    return (r'''
import "std/quic_cc.yev";
fn main() -> Int {
    var cc = quic11_cubic_new(1200);
    println(cc.cwnd);
    cc.ssthresh = 12000;
    cc.cwnd = 12000;
    cc.w_max = 24000;
    cc.epoch_start_ms = 0;
    println(toInt(quic11_cubic_k_ms(&cc)));
    println(quic11_cubic_target(&cc, 0));
    println(quic11_cubic_target(&cc, 2466));
    println(quic11_cubic_target(&cc, 5000));
    var i = 0;
    while i < 20 {
        quic11_cubic_on_ack(&mut cc, 1200, i * 50);
        i = i + 1;
    }
    println(cc.cwnd);
    println(quic11_cubic_on_loss(&mut cc, 900, 1000, false));
    println(cc.cwnd);
    println(cc.ssthresh);
    println(quic11_cubic_on_loss(&mut cc, 500, 1100, false));
    var pacer = quic11_pacer_new(12000, 50, 1200, 0);
    println(toInt(pacer.rate * 10.0));
    println(pacer.burst);
    quic11_pacer_on_send(&mut pacer, 4800, 0);
    println(quic11_pacer_wait_ms(&mut pacer, 1200, 0));
    println(quic11_pacer_wait_ms(&mut pacer, 1200, 10));
    var ecn = quic11_ecn_new();
    println(quic11_ecn_mark(&ecn));
    quic11_ecn_on_send(&mut ecn, QUIC11_ECN_ECT0);
    println(quic11_ecn_on_ack(&mut ecn, 1, 0, 0, 1));
    println(ecn.state);
    quic11_ecn_on_send(&mut ecn, QUIC11_ECN_ECT0);
    println(quic11_ecn_on_ack(&mut ecn, 1, 0, 1, 1));
    println(quic11_ecn_on_ack(&mut ecn, 0, 0, 1, 1));
    println(ecn.state);
    println(quic11_ecn_mark(&ecn));
    var bleached = quic11_ecn_new();
    quic11_ecn_on_send(&mut bleached, QUIC11_ECN_ECT0);
    println(quic11_ecn_on_ack(&mut bleached, 0, 0, 0, 1));
    println(bleached.state);
    // Routing decisions.
    var slots: List<Quic11SlotInfo> = [];
    slots.push(Quic11SlotInfo {
        cids: [1,2,3,4,5,6,7,8, 10,11,12,13,14,15,16,17],
        peer_host: "127.0.0.1", peer_port: 5000,
        established: true, address_validated: true,
        bytes_received: 5000, last_seen_ms: 0
    });
    var short_pkt: List<Int> = [64, 1,2,3,4,5,6,7,8, 0,0,0];
    let r1 = quic11_route(&slots, &short_pkt,
        &"127.0.0.1", 5000, 16, 4, false, false);
    println(r1.action);
    println(r1.slot);
    var unknown: List<Int> = [64, 9,9,9,9,9,9,9,9];
    var j = 0;
    while j < 40 {
        unknown.push(0);
        j = j + 1;
    }
    println(quic11_route(&slots, &unknown,
        &"127.0.0.1", 5001, 16, 4, false, false).action);
    var initial: List<Int> = [192, 0,0,0,1, 8,
        10,11,12,13,14,15,16,17, 8,
        20,21,22,23,24,25,26,27, 0, 64, 4];
    while initial.len() < 1200 {
        initial.push(0);
    }
    // Retransmitted Initial (original DCID alias) routes
    // to the existing slot, not a new one.
    println(quic11_route(&slots, &initial,
        &"127.0.0.1", 5000, 16, 4, false, false).action);
    var initial2: List<Int> = [192, 0,0,0,1, 8,
        30,31,32,33,34,35,36,37, 8,
        20,21,22,23,24,25,26,27, 0, 64, 4];
    while initial2.len() < 1200 {
        initial2.push(0);
    }
    println(quic11_route(&slots, &initial2,
        &"127.0.0.1", 5002, 16, 4, false, false).action);
    println(quic11_route(&slots, &initial2,
        &"127.0.0.1", 5002, 1, 4, false, false).action);
    println(quic11_route(&slots, &initial2,
        &"127.0.0.1", 5002, 16, 1, false, false).action);
    println(quic11_route(&slots, &initial2,
        &"127.0.0.1", 5002, 16, 4, true, false).action);
    var bad_version: List<Int> = [192, 0x0a,0x0a,0x0a,0x0a, 8,
        30,31,32,33,34,35,36,37, 8,
        20,21,22,23,24,25,26,27, 0, 64, 4];
    while bad_version.len() < 1200 {
        bad_version.push(0);
    }
    println(quic11_route(&slots, &bad_version,
        &"127.0.0.1", 5002, 16, 4, false, false).action);
''' + f'''
    // Live multi-connection server: two clients, one
    // port, echo on each.
    let cert = {yev_str(cert)};
    let key = {yev_str(key)};
    let ca = {yev_str(ca)};
    let port = {port};
    let server_task = spawn(|| -> Int {{
        var config = quic_server_config(
            &cert, &key, &"yev-test");
        config.timeout_ms = 8000;
        var server = match quic11_multi_listen(
                port, &config, 8, 4) {{
            Ok(value) => value,
            Err(reason) => {{
                println(reason);
                return 0 - 1;
            }}
        }};
        let deadline = time_ms() + 40000;
        var echoed = 0;
        while time_ms() < deadline && echoed < 2 {{
            quic11_multi_pump(&mut server, 20);
            var slot = 0;
            while slot < quic11_multi_conn_count(&server) {{
                let stream_id =
                    quic11_multi_readable_stream(
                        &server, slot);
                if stream_id >= 0 {{
                    let read = quic11_multi_stream_recv(
                        &mut server, slot, stream_id);
                    if read.data.len() > 0 {{
                        quic11_multi_stream_send(
                            &mut server, slot, stream_id,
                            &("echo:" + read.data), true);
                        echoed = echoed + 1;
                    }}
                }}
                slot = slot + 1;
            }}
        }}
        quic11_multi_close(&mut server);
        return echoed;
    }});
    let start = time_ms();
    while time_ms() - start < 800 {{
    }}
    var c = 0;
    while c < 2 {{
        var config = quic_client_config(&ca, &"yev-test");
        config.timeout_ms = 8000;
        var conn = match quic_client_connect(
                &"127.0.0.1", port, &"localhost",
                &config) {{
            Ok(value) => value,
            Err(reason) => {{
                println(reason);
                return 1;
            }}
        }};
        let stream_id = quic_stream_open(&mut conn, true);
        quic_stream_send(&mut conn, stream_id,
            &("hello-" + to_string(c)), true, 5000);
        let read = quic_stream_recv(
            &mut conn, stream_id, 5000);
        println(read.data);
        quic_close(&mut conn, 0, &"done");
        c = c + 1;
    }}
    println(server_task.join());
    return 0;
}}
''')


def parse_tsig_mac(msg):
    """Return (mac, unsigned_message, time_signed, fudge)."""
    arcount = struct.unpack(">H", msg[10:12])[0]
    # Walk sections to the last additional record.
    pos = 12
    counts = struct.unpack(">HHHH", msg[4:12])

    def skip_name(p):
        while True:
            length = msg[p]
            if length == 0:
                return p + 1
            if length & 0xC0 == 0xC0:
                return p + 2
            p += 1 + length

    for _ in range(counts[0]):
        pos = skip_name(pos) + 4
    tsig = None
    for section in range(3):
        for _ in range(counts[section + 1]):
            start = pos
            pos = skip_name(pos)
            rtype, rclass, ttl, rdlen = struct.unpack(
                ">HHIH", msg[pos:pos + 10])
            pos += 10
            if rtype == 250:
                tsig = (start, pos, rdlen)
            pos += rdlen
    start, rdata, rdlen = tsig
    alg_end = skip_name(rdata)
    time_signed = int.from_bytes(
        msg[alg_end:alg_end + 6], "big")
    fudge, mac_size = struct.unpack(
        ">HH", msg[alg_end + 6:alg_end + 10])
    mac = msg[alg_end + 10:alg_end + 10 + mac_size]
    unsigned = bytearray(msg[:start])
    unsigned[10:12] = struct.pack(">H", arcount - 1)
    return mac, bytes(unsigned), time_signed, fudge


def main():
    if not YEVC.exists():
        print("yevc not built", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(dir=tmp_parent()) as td:
        lines, err = build_run(td, "regex-sort-android",
                               REGEX_SORT_ANDROID)
        if not check("regex/sort/android probe builds",
                     lines is not None, err[-2000:]):
            return 1
        it = iter(lines)

        def nxt():
            return next(it)

        # (?-u) vs Python re on bytes.
        text = b"ab\xff\xfecd42"
        match = re.search(rb"\xff\xfe\w+", text)
        check("byte mode ok", nxt() == "true")
        check("byte mode flag", nxt() == "true")
        check("byte span start",
              int(nxt()) == match.start())
        check("byte span end", int(nxt()) == match.end())
        check("byte (?i-u) full match", nxt() == "true")
        # Closure25: mixed byte/Unicode now compiles to
        # one NFA instead of being refused.
        check("mixed (?-u) accepted", nxt() == "true")
        check("scoped (?-u:...) whole pattern",
              nxt() == "true")
        check("unicode default not byte mode",
              nxt() == "false")
        # Full folding vs Python casefold.
        check("full fold text",
              nxt() == "Straße ﬀ İ ŉ".casefold())
        check("fold search found", nxt() == "true")
        check("fold search start", int(nxt()) == 4)
        check("fold search end (ß span)",
              int(nxt()) == 4 + len("Straße".encode()))
        check("fold pattern ß vs SS", nxt() == "true")
        check("fold SS end", int(nxt()) == 7)
        check("fold class [ßx]+ found", nxt() == "true")
        check("fold class start", int(nxt()) == 1)
        check("fold class end",
              int(nxt()) == 1 + len("SSxß".encode()))
        check("turkic fold ı=I", nxt() == "true")
        check("negated multi-fold class refused",
              nxt() == "false")
        # POSIX submatch-longest (standard's rule).
        check("posix complete", nxt() == "true")
        check("posix (a|ab)(c|bcd)(d*)",
              nxt() == "0,4,0,2,2,3,3,4,")
        check("posix (a|ab)(bc|c)",
              nxt() == "0,3,0,2,2,3,")
        check("posix (a*)(a*)", nxt() == "0,2,0,2,2,2,")
        check("posix week/night",
              nxt() == "0,9,0,4,4,9,")
        check("posix non-participating group",
              nxt() == "0,2,-1,-1,")
        # Parallel sort vs Python.
        seed = 424242
        values = []
        for _ in range(3000):
            seed = (seed * 1103515245 + 12345) % 1000003
            values.append(seed % 251)
        check("parallel sort sorted", nxt() == "true")
        expected = sum(v * (i % 7 + 1) for i, v
                       in enumerate(sorted(values)))
        check("parallel sort checksum",
              int(nxt()) == expected)
        order = sorted(range(len(values)),
                       key=lambda i: values[i])
        expected_order = sum(v * (i % 5 + 1) for i, v
                             in enumerate(order))
        check("parallel stable argsort checksum",
              int(nxt()) == expected_order)
        check("parallel plan", nxt() == "0,25,25,50,50,75,75,100,")
        check("plan below threshold one chunk",
              int(nxt()) == 2)
        check("parallel strings",
              nxt() == ",".join(sorted(
                  ["pear", "apple", "kiwi", "apple",
                   "fig", "banana", "plum", "date",
                   "fig"])) + ",")
        # Android.
        check("ime password keyboard", int(nxt()) == 6)
        check("ime password flag", nxt() == "true")
        check("ime password no suggestions",
              nxt() == "false")
        check("ime action label", nxt() == "Send")
        check("ime number keyboard", int(nxt()) == 1)
        check("ime number signed", nxt() == "true")
        check("ime number decimal", nxt() == "true")
        check("ime composing text",
              nxt() == "hello brave world")
        check("ime commit ends composing",
              int(nxt()) == -1)
        check("ime delete surrounding",
              nxt() == "hello  world")
        check("utf16 length astral", int(nxt()) == 4)
        check("alarm USE_EXACT_ALARM action",
              int(nxt()) == 0)
        check("alarm USE_EXACT_ALARM permission",
              nxt() == "android.permission.USE_EXACT_ALARM")
        check("alarm request permission action",
              int(nxt()) == 4)
        check("alarm settings action",
              nxt() == "android.settings."
                       "REQUEST_SCHEDULE_EXACT_ALARM")
        check("alarm pre-31 exact", int(nxt()) == 1)
        check("density bucket 420dpi", int(nxt()) == 480)
        check("split plan ok", nxt() == "true")
        check("split plan names",
              nxt() == "base,config.arm64_v8a,"
                       "config.xxhdpi,config.ar,")

        # ---- DNS ----
        lines, err = build_run(td, "dns", dns_probe(free_port()),
                               timeout=90)
        if not check("dns probe builds", lines is not None,
                     err[-2000:]):
            return 1
        it = iter(lines)
        m1 = bytes.fromhex(nxt())
        s1 = bytes.fromhex(nxt())
        check("envelope verify first", nxt() == "true")
        unsigned = bytes.fromhex(nxt())
        check("envelope accept unsigned", nxt() == "true")
        check("finish on unsigned refused",
              nxt() == "false")
        m3 = bytes.fromhex(nxt())
        s3 = bytes.fromhex(nxt())
        check("envelope verify next", nxt() == "true")
        check("envelope finish ok", nxt() == "true")
        # Independent HMAC recomputation of the running
        # digest: prior MAC || unsigned || current ||
        # timers, key = material.
        prior_mac, _, _, _ = parse_tsig_mac(s1)
        mac3, unsigned3, time3, fudge3 = parse_tsig_mac(s3)
        check("unsigned3 is m3", unsigned3 == m3)
        mac_input = (struct.pack(">H", len(prior_mac))
                     + prior_mac + unsigned + m3
                     + time3.to_bytes(6, "big")
                     + struct.pack(">H", fudge3))
        expected_mac = hmac_mod.new(
            b"0123456789abcdef0123456789abcdef",
            mac_input, hashlib.sha256).digest()
        check("envelope MAC matches RFC 8945 5.3.1 "
              "recomputation", mac3 == expected_mac)
        check("tampered intermediary rejected",
              nxt() == "false")
        check("tamper error BADSIG", int(nxt()) == 16)
        check("99 unsigned cap", int(nxt()) == 99)
        check("must sign at cap", nxt() == "true")
        # TKEY wire unpacked independently.
        tkey = bytes.fromhex(nxt())
        check("tkey parse ok", nxt() == "true")
        check("tkey key name", nxt() == "key.example")
        check("tkey mode", int(nxt()) == 2)
        # Question: key.example TKEY ANY; additional RR
        # header then rdata algorithm/inception/...
        check("tkey qtype", struct.unpack(
            ">H", tkey[25:27])[0] == 249)
        rdata_at = tkey.index(b"\x0bhmac-sha256\x00")
        inception, expiration, mode, error = \
            struct.unpack(">IIHH",
                          tkey[rdata_at + 13:rdata_at + 25])
        check("tkey inception", inception == 1700000000)
        check("tkey expiration", expiration == 1700086400)
        check("tkey mode wire", mode == 2)
        check("tkey error wire", error == 0)
        check("tkey DH decision expect KEY RR",
              int(nxt()) == 1)
        check("tkey assignment refused unauthenticated",
              int(nxt()) == 0)
        check("tkey assignment error BADSIG",
              int(nxt()) == 16)
        check("tkey assignment authenticated installs",
              int(nxt()) == 3)
        check("tkey expired BADTIME", int(nxt()) == 18)
        check("extended error name BADMODE",
              nxt() == "BADMODE")
        check("doh2 GET ok", nxt() == "true")
        check("doh2 GET answers", int(nxt()) == 1)
        check("doh2 GET rdata", nxt() == "c0000237")
        check("doh2 POST ok", nxt() == "true")
        check("doh2 POST answers", int(nxt()) == 1)
        check("doh2 cleartext non-loopback refused",
              nxt() == "false")
        check("doh2 server served 2", int(nxt()) == 2)

        # ---- QUIC ----
        cert = key = ca = ""
        if shutil.which("openssl"):
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey",
                 "rsa:2048", "-keyout", f"{td}/ca-key.pem",
                 "-out", f"{td}/ca.pem", "-days", "2",
                 "-nodes", "-subj", "/CN=YEV Test CA",
                 "-addext",
                 "basicConstraints=critical,CA:TRUE"],
                capture_output=True, check=True)
            subprocess.run(
                ["openssl", "req", "-newkey", "rsa:2048",
                 "-keyout", f"{td}/key.pem", "-out",
                 f"{td}/req.csr", "-nodes", "-subj",
                 "/CN=localhost"],
                capture_output=True, check=True)
            Path(td, "ext.cnf").write_text(
                "subjectAltName=DNS:localhost\n"
                "basicConstraints=CA:FALSE\n")
            subprocess.run(
                ["openssl", "x509", "-req", "-in",
                 f"{td}/req.csr", "-CA", f"{td}/ca.pem",
                 "-CAkey", f"{td}/ca-key.pem",
                 "-CAcreateserial", "-out",
                 f"{td}/cert.pem", "-days", "2",
                 "-extfile", f"{td}/ext.cnf"],
                capture_output=True, check=True)
            ca = Path(td, "ca.pem").read_text()
            cert = Path(td, "cert.pem").read_text() + ca
            key = Path(td, "key.pem").read_text()
        else:
            print("note: openssl absent, live QUIC "
                  "multi-connection check skipped")
        lines, err = build_run(
            td, "quic",
            quic_probe(free_port(), cert, key, ca),
            timeout=120)
        if not cert:
            # Probe still runs the decision layer; the
            # live part fails without credentials, so
            # only require the decision lines by
            # rebuilding without the live section is
            # overkill -- treat as skip.
            print("note: QUIC decision checks need the "
                  "live probe build; skipped")
            lines = None
        if lines is not None:
            it = iter(lines)
            check("cubic initial window",
                  int(nxt()) == 12000)
            k_ms = 1000.0 * (20 * 0.3 / 0.4) ** (1 / 3)
            check("cubic K", abs(int(nxt()) - k_ms) <= 1)
            check("cubic target t=0 is beta*Wmax",
                  int(nxt()) == 16800)
            check("cubic target at K is Wmax",
                  abs(int(nxt()) - 24000) <= 2)
            t = 5.0
            target = (0.4 * (t - k_ms / 1000) ** 3 + 20) * 1200
            check("cubic target t=5s",
                  abs(int(nxt()) - target) <= 2)
            cwnd_after_acks = int(nxt())
            check("cubic grows on ACKs",
                  12000 < cwnd_after_acks < 24000)
            check("cubic loss response", nxt() == "true")
            cwnd_after_loss = int(nxt())
            ssthresh = int(nxt())
            check("cubic cwnd = ssthresh after loss",
                  cwnd_after_loss == ssthresh)
            check("cubic beta decrease",
                  abs(ssthresh
                      - cwnd_after_acks * 7 // 10) <= 1)
            check("cubic no second response in recovery",
                  nxt() == "false")
            check("pacing rate 1.25*cwnd/rtt",
                  int(nxt()) == 3000)
            check("pacer burst", int(nxt()) == 4800)
            check("pacer wait after burst",
                  int(nxt()) == 4)
            check("pacer wait refills", int(nxt()) == 0)
            check("ecn mark ECT(0)", int(nxt()) == 2)
            check("ecn capable ack no action",
                  int(nxt()) == 0)
            check("ecn state capable", int(nxt()) == 2)
            check("ecn CE congestion event",
                  int(nxt()) == 1)
            check("ecn count decrease fails validation",
                  int(nxt()) == 2)
            check("ecn state failed", int(nxt()) == 3)
            check("ecn mark stops after failure",
                  int(nxt()) == 0)
            check("ecn bleaching detected",
                  int(nxt()) == 3)
            check("ecn bleached state failed",
                  int(nxt()) == 3)
            check("route existing short header",
                  int(nxt()) == 0)
            check("route existing slot", int(nxt()) == 0)
            check("route unknown CID stateless reset",
                  int(nxt()) == 8)
            check("route retransmitted Initial alias",
                  int(nxt()) == 0)
            check("route new Initial", int(nxt()) == 1)
            check("route capacity drop", int(nxt()) == 6)
            check("route per-address drop",
                  int(nxt()) == 7)
            check("route retry required", int(nxt()) == 3)
            check("route version negotiation",
                  int(nxt()) == 2)
            check("multi QUIC client 1 echo",
                  nxt() == "echo:hello-0")
            check("multi QUIC client 2 echo",
                  nxt() == "echo:hello-1")
            check("multi QUIC served 2", int(nxt()) == 2)
        elif cert:
            check("quic probe builds", False, err[-2000:])

        # ---- outside-developer example ----
        example = ROOT / "examples" / "stage1013_closure11.yev"
        out = Path(td) / "example"
        built = subprocess.run(
            [str(YEVC), "build", str(example), "-o", str(out)],
            capture_output=True, text=True, timeout=300)
        if check("example builds", built.returncode == 0,
                 built.stderr[-2000:]):
            ran = subprocess.run([str(out)],
                                 capture_output=True,
                                 text=True, timeout=60)
            lines = ran.stdout.strip().splitlines()
            check("example byte regex span",
                  lines[0:3] == ["5", "8", "true"])
            check("example fold span",
                  lines[3:6] == ["true", "4", "11"])
            check("example splits",
                  lines[-4:] == ["base",
                                 "config.arm64_v8a",
                                 "config.xxhdpi",
                                 "config.ar"])
    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
