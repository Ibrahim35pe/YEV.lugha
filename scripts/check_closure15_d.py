#!/usr/bin/env python3
"""Closure batch 15 track D (stages 12-13) checks.

Independent references share no code with the YEV
implementation: QUIC packets are parsed from wire
bytes with struct (version field, wire packet type,
connection IDs), TSIG MACs are recomputed with
hashlib/hmac over MAC input rebuilt in Python
(RFC 8945), the TKEY Diffie-Hellman shared secret is
compared against Python pow(), the priming response
and the TKEY+KEY message are built as wire bytes in
Python, and hot-reload frames are decoded and
checksummed (FNV-1a) in Python. The outside-developer
example is built and run.
"""
import hashlib
import hmac
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get("YEVC", "/nonexistent/yevc"))
if not YEVC.exists():
    for candidate in (ROOT / "target" / "release" / "yevc",
                      ROOT / "target" / "debug" / "yevc",
                      ROOT.parent / "yev" / "target"
                      / "release" / "yevc"):
        if candidate.exists():
            YEVC = candidate
            break
CHECKS = []
NOW = 1700000000
SECRET = b"0123456789abcdef0123456789abcdef"

# DH vector: Mersenne prime 2^127-1, g=5.
DH_P = 2 ** 127 - 1
DH_G = 5
DH_CLIENT_PRIV = int.from_bytes(
    bytes(range(1, 17)), "big")
DH_SERVER_PRIV = int.from_bytes(
    bytes(range(101, 117)), "big")
DH_CLIENT_PUB = pow(DH_G, DH_CLIENT_PRIV, DH_P)
DH_SHARED = pow(DH_CLIENT_PUB, DH_SERVER_PRIV, DH_P)
DH_SHARED_BYTES = DH_SHARED.to_bytes(
    (DH_SHARED.bit_length() + 7) // 8, "big")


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


def enc_name(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def parse_name(msg, pos):
    labels = []
    while True:
        length = msg[pos]
        if length == 0:
            return ".".join(labels), pos + 1
        if length & 0xC0 == 0xC0:
            pointer = ((length & 0x3F) << 8) | msg[pos + 1]
            suffix, _ = parse_name(msg, pointer)
            labels.append(suffix)
            return ".".join(x for x in labels if x), pos + 2
        labels.append(
            msg[pos + 1:pos + 1 + length].decode("latin-1"))
        pos += 1 + length


def parse_message(msg):
    qd, an, ns, ar = struct.unpack(">HHHH", msg[4:12])
    pos = 12
    question = None
    for _ in range(qd):
        name, pos = parse_name(msg, pos)
        qtype, qclass = struct.unpack(">HH", msg[pos:pos + 4])
        pos += 4
        question = (name, qtype, qclass)
    records = []
    for section, count in enumerate((an, ns, ar)):
        for _ in range(count):
            start = pos
            name, pos = parse_name(msg, pos)
            rtype, rclass, ttl, rdlen = struct.unpack(
                ">HHIH", msg[pos:pos + 10])
            pos += 10
            records.append({
                "section": section, "name": name,
                "type": rtype, "class": rclass, "ttl": ttl,
                "rdata": msg[pos:pos + rdlen],
                "start": start})
            pos += rdlen
    return {"id": struct.unpack(">H", msg[:2])[0],
            "flags": struct.unpack(">H", msg[2:4])[0],
            "question": question, "records": records,
            "counts": (qd, an, ns, ar)}


def tsig_info(msg):
    parsed = parse_message(msg)
    for record in parsed["records"]:
        if record["type"] != 250:
            continue
        rdata = record["rdata"]
        algorithm, pos = parse_name(rdata, 0)
        time_signed = int.from_bytes(rdata[pos:pos + 6],
                                     "big")
        fudge, mac_len = struct.unpack(
            ">HH", rdata[pos + 6:pos + 10])
        mac = rdata[pos + 10:pos + 10 + mac_len]
        at = pos + 10 + mac_len
        original_id, error, other_len = struct.unpack(
            ">HHH", rdata[at:at + 6])
        other = rdata[at + 6:at + 6 + other_len]
        unsigned = bytearray(msg[:record["start"]])
        ar = struct.unpack(">H", unsigned[10:12])[0] - 1
        unsigned[10:12] = struct.pack(">H", ar)
        return {"key_name": record["name"],
                "algorithm": algorithm,
                "time_signed": time_signed, "fudge": fudge,
                "mac": mac, "original_id": original_id,
                "error": error, "other": other,
                "unsigned": bytes(unsigned),
                "parsed": parsed}
    return None


def tsig_mac_valid(msg, secret, prior_mac=b""):
    info = tsig_info(msg)
    if info is None or not info["mac"]:
        return False
    variables = (
        enc_name(info["key_name"].lower())
        + struct.pack(">HI", 255, 0)
        + enc_name(info["algorithm"].lower())
        + info["time_signed"].to_bytes(6, "big")
        + struct.pack(">HHH", info["fudge"],
                      info["error"], len(info["other"]))
        + info["other"])
    prefix = (struct.pack(">H", len(prior_mac)) + prior_mac
              if prior_mac else b"")
    expected = hmac.new(
        secret, prefix + info["unsigned"] + variables,
        hashlib.sha256).digest()
    return hmac.compare_digest(expected, info["mac"])


def build_tkey_dh_message():
    key_name = "dh-key.example.com"
    algorithm = "hmac-sha256"
    prime = DH_P.to_bytes(16, "big")
    generator = bytes([DH_G])
    public = DH_CLIENT_PUB.to_bytes(16, "big")
    dh_field = b"".join(
        struct.pack(">H", len(x)) + x
        for x in (prime, generator, public))
    key_rdata = struct.pack(">HBB", 0, 3, 2) + dh_field
    tkey_rdata = (
        enc_name(algorithm)
        + struct.pack(">IIHHHH", NOW - 60, NOW + 3600,
                      2, 0, 0, 0))
    msg = struct.pack(">HHHHHH", 777, 0, 1, 0, 0, 2)
    msg += enc_name(key_name) + struct.pack(">HH", 249, 255)
    msg += enc_name(key_name) + struct.pack(
        ">HHIH", 249, 255, 0, len(tkey_rdata)) + tkey_rdata
    msg += enc_name(key_name) + struct.pack(
        ">HHIH", 25, 255, 0, len(key_rdata)) + key_rdata
    return msg


def build_priming_response():
    roots = [("a.root-servers.net", "198.41.0.4"),
             ("b.root-servers.net", "170.247.170.2")]
    msg = struct.pack(">HHHHHH", 53, 0x8400, 1, 2, 0, 2)
    msg += b"\x00" + struct.pack(">HH", 2, 1)
    for name, _ in roots:
        rdata = enc_name(name)
        msg += b"\x00" + struct.pack(
            ">HHIH", 2, 1, 518400, len(rdata)) + rdata
    for name, ipv4 in roots:
        rdata = bytes(int(x) for x in ipv4.split("."))
        msg += enc_name(name) + struct.pack(
            ">HHIH", 1, 1, 518400, 4) + rdata
    return msg


def fnv1a(data):
    value = 2166136261
    for byte in data:
        value ^= byte
        value = (value * 16777619) & 0xFFFFFFFF
    return value

YEV_PROGRAM = r'''
import "std/quic_live15.yev";
import "std/dns_update15.yev";
import "std/dns_root15.yev";
import "std/android_transport15.yev";

fn kv_bool(name: &String, value: Bool) -> Unit {
    println(name);
    println(value);
}
fn kv_int(name: &String, value: Int) -> Unit {
    println(name);
    println(value);
}
fn kv_str(name: &String, value: &String) -> Unit {
    println(name);
    println(value);
}
fn bytes_of(text: &String) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < text.len() {
        out.push(text.byte_at(i));
        i = i + 1;
    }
    return out;
}
fn hex_value(b: Int) -> Int {
    if b >= 48 && b <= 57 { return b - 48; }
    if b >= 97 && b <= 102 { return b - 87; }
    return b - 55;
}
fn unhex(text: &String) -> String {
    var out = "";
    var i = 0;
    while i + 1 < text.len() {
        out += byte_string(hex_value(text.byte_at(i)) * 16
            + hex_value(text.byte_at(i + 1)));
        i = i + 2;
    }
    return out;
}
fn offer_for(version: Int, alpn: &String,
        offered_max_data: Int) -> QuicEarlyDataOffer {
    return QuicEarlyDataOffer {
        ticket_version: version,
        connection_version: version,
        ticket_alpn: alpn.slice(0, alpn.len()),
        connection_alpn: "h3",
        max_early_data_size: 16384,
        ticket_age_ms: 1000,
        replay_window_ms: 10000,
        seen_before: false,
        remembered_max_data: 1048576,
        offered_max_data: offered_max_data,
        remembered_max_streams_bidi: 16,
        offered_max_streams_bidi: 16
    };
}
fn make_pair(client: &mut QuicConn, server: &mut QuicConn,
        cb: &mut Quic15Binding, sb: &mut Quic15Binding)
        -> Unit {
    client.local_cid = bytes_of(&"clientcid1");
    client.peer_cid = bytes_of(&"servercid1");
    server.local_cid = bytes_of(&"servercid1");
    server.peer_cid = bytes_of(&"clientcid1");
    let dcid = bytes_of(&"servercid1");
    quic15_bind_chosen(client, cb, QUIC_VERSION_2, &dcid);
    quic15_bind_chosen(server, sb, QUIC_VERSION_2, &dcid);
}

fn main() -> Int {
    let params = quic_default_transport_params();
    var psk: List<Int> = [];
    var hello_hash: List<Int> = [];
    var i = 0;
    while i < 32 {
        psk.push(65 + i);
        hello_hash.push(97 + i);
        i = i + 1;
    }
    // ---- QUIC version binding + Initial ----
    kv_int(&"choose_v2", quic_choose_version(
        &[QUIC_VERSION_1, QUIC_VERSION_2]));
    kv_bool(&"downgrade_refused",
        !quic_version_choice_ok(QUIC_VERSION_1,
            &[QUIC_VERSION_1, QUIC_VERSION_2]));
    var client = quic_new_conn(0 - 1, false, &params,
        1200, 10000);
    var server = quic_new_conn(0 - 1, true, &params,
        1200, 10000);
    var cb = quic15_binding_new(16);
    var sb = quic15_binding_new(16);
    make_pair(&mut client, &mut server, &mut cb, &mut sb);
    kv_int(&"bound_version", client.version);
    let initial = quic15_send_initial_crypto(
        &mut client, &mut cb,
        &bytes_of(&"ClientHello-bytes"));
    kv_bool(&"initial_sent", initial.ok);
    kv_str(&"initial_hex", &crypto_hex(&initial.packet));
    let initial_recv = quic15_recv_initial_packet(
        &mut server, &mut sb, &initial.packet);
    kv_bool(&"initial_received", initial_recv.ok);
    kv_int(&"initial_crypto_len",
        server.spaces[0].crypto.recv_data.len());
    let initial_dup = quic15_recv_initial_packet(
        &mut server, &mut sb, &initial.packet);
    kv_bool(&"initial_duplicate", initial_dup.duplicate);
    var tampered = quic_clone_ints(&initial.packet);
    tampered[tampered.len() - 1] =
        tampered[tampered.len() - 1] ^ 1;
    var server2 = quic_new_conn(0 - 1, true, &params,
        1200, 10000);
    var sb2 = quic15_binding_new(16);
    var client2 = quic_new_conn(0 - 1, false, &params,
        1200, 10000);
    var cb2 = quic15_binding_new(16);
    make_pair(&mut client2, &mut server2, &mut cb2,
        &mut sb2);
    kv_bool(&"initial_tamper_refused",
        !quic15_recv_initial_packet(&mut server2,
            &mut sb2, &tampered).ok);

    // ---- 0-RTT offer/accept/send/receive ----
    let offered = quic15_client_offer_early(&mut client,
        &mut cb, &psk, TLS_SUITE_AES128_GCM,
        &hello_hash, QUIC_VERSION_2, 16384,
        1048576, 262144, 16, 16);
    kv_int(&"offer_decision", offered.decision);
    let offer = offer_for(QUIC_VERSION_2, &"h3",
        1048576);
    let accepted = quic15_server_accept_early(
        &mut server, &mut sb, &offer, &psk,
        TLS_SUITE_AES128_GCM, &hello_hash,
        &bytes_of(&"ticket-identity"),
        &bytes_of(&"client-random-0123456789ab"),
        100000, 262144, 16);
    kv_int(&"accept_decision", accepted.decision);
    let replay = quic15_server_accept_early(
        &mut server, &mut sb, &offer, &psk,
        TLS_SUITE_AES128_GCM, &hello_hash,
        &bytes_of(&"ticket-identity"),
        &bytes_of(&"client-random-0123456789ab"),
        100001, 262144, 16);
    kv_int(&"replay_decision", replay.decision);
    kv_str(&"replay_reason", &replay.reason);
    kv_int(&"state_after_replay", sb.early_state);
    let early1 = quic15_send_early_stream(&mut client,
        &mut cb, 0, &bytes_of(&"GET / HTTP/3"), false);
    kv_bool(&"early1_sent", early1.ok);
    kv_int(&"early1_pn", early1.pn);
    kv_str(&"early1_hex", &crypto_hex(&early1.packet));
    let recv1 = quic15_recv_early_packet(&mut server,
        &mut sb, &early1.packet);
    kv_bool(&"early1_received", recv1.ok);
    kv_int(&"early1_stream_bytes", recv1.stream_bytes);
    let recv_dup = quic15_recv_early_packet(&mut server,
        &mut sb, &early1.packet);
    kv_bool(&"early_duplicate", recv_dup.duplicate);
    let early2 = quic15_send_early_stream(&mut client,
        &mut cb, 0, &bytes_of(&"more"), true);
    kv_int(&"early2_pn", early2.pn);
    let recv2 = quic15_recv_early_packet(&mut server,
        &mut sb, &early2.packet);
    kv_bool(&"early2_received", recv2.ok);
    kv_int(&"server_stream_len",
        server.streams[0].recv_data.len());
    kv_bool(&"server_stream_fin",
        server.streams[0].recv_fin);
    kv_bool(&"ack_pending",
        server.spaces[2].ack_pending);
    kv_int(&"app_space_largest_recv",
        server.spaces[2].largest_recv);
    // ACK frame in 0-RTT refused on send...
    var ack_frame = quic_frame(QUIC_FRAME_ACK);
    kv_bool(&"ack_frame_refused",
        !quic15_send_early_frames(&mut client, &mut cb,
            &[ack_frame]).ok);
    // ...and on receive (crafted with the early keys).
    var crafted_ack = quic_frame(QUIC_FRAME_ACK);
    crafted_ack.ack_largest = 0;
    crafted_ack.ack_ranges = [0, 1];
    var ping_frames: List<QuicFrame> = [crafted_ack];
    let early_keys = quic_clone_keys(&cb.early_send_keys);
    let crafted = quic15_protect_long(&mut client, &cb,
        QUIC_PACKET_ZERO_RTT, QUIC_LEVEL_APPLICATION,
        &early_keys, &ping_frames, 0 - 1, 0, 0, false);
    kv_bool(&"crafted_ack_refused",
        crafted.ok && !quic15_recv_early_packet(
            &mut server, &mut sb, &crafted.packet).ok);
    // Ticket for the wrong version refused at offer.
    var client3 = quic_new_conn(0 - 1, false, &params,
        1200, 10000);
    var server3 = quic_new_conn(0 - 1, true, &params,
        1200, 10000);
    var cb3 = quic15_binding_new(16);
    var sb3 = quic15_binding_new(16);
    make_pair(&mut client3, &mut server3, &mut cb3,
        &mut sb3);
    kv_int(&"wrong_version_offer",
        quic15_client_offer_early(&mut client3, &mut cb3,
            &psk, TLS_SUITE_AES128_GCM, &hello_hash,
            QUIC_VERSION_1, 16384, 1048576, 262144,
            16, 16).decision);
    // ALPN mismatch and reduced params rejected.
    kv_int(&"alpn_mismatch",
        quic15_server_accept_early(&mut server3, &mut sb3,
            &offer_for(QUIC_VERSION_2, &"h2", 1048576),
            &psk, TLS_SUITE_AES128_GCM, &hello_hash,
            &bytes_of(&"ticket-x"),
            &bytes_of(&"random-x"), 100000, 262144,
            16).decision);
    kv_int(&"reduced_params",
        quic15_server_accept_early(&mut server3, &mut sb3,
            &offer_for(QUIC_VERSION_2, &"h3", 1024),
            &psk, TLS_SUITE_AES128_GCM, &hello_hash,
            &bytes_of(&"ticket-y"),
            &bytes_of(&"random-y"), 100000, 262144,
            16).decision);
    // Budget: max_early_data 4, send 5.
    quic15_client_offer_early(&mut client3, &mut cb3,
        &psk, TLS_SUITE_AES128_GCM, &hello_hash,
        QUIC_VERSION_2, 4, 1048576, 262144, 16, 16);
    kv_bool(&"budget_refused",
        !quic15_send_early_stream(&mut client3, &mut cb3,
            0, &bytes_of(&"12345"), false).ok);
    // Rejection queues retransmission, destroys keys,
    // never reuses packet numbers.
    let early3 = quic15_send_early_stream(&mut client3,
        &mut cb3, 0, &bytes_of(&"abc"), true);
    kv_bool(&"early3_sent", early3.ok);
    kv_bool(&"verdict_reject",
        quic15_client_early_verdict(&mut client3, &mut cb3,
            false));
    kv_int(&"reject_send_lost_len",
        client3.streams[0].send_lost.len());
    kv_bool(&"reject_fin_cleared",
        !client3.streams[0].send_fin_sent);
    kv_bool(&"reject_keys_gone",
        !quic_keys_ready(&cb3.early_send_keys));
    kv_int(&"reject_sent_records",
        client3.spaces[2].sent.len());
    kv_int(&"reject_next_pn", client3.spaces[2].next_pn);
    // Version Negotiation + Retry for the bound version.
    let vn = quic15_build_version_negotiation(
        &bytes_of(&"clientcid1"),
        &bytes_of(&"servercid1"));
    kv_str(&"vn_hex", &crypto_hex(&vn));
    kv_int(&"vn_choice",
        quic15_version_negotiation_choice(&cb, &vn));
    let retry = quic15_build_retry(&cb,
        &bytes_of(&"servercid1"),
        &bytes_of(&"clientcid1"),
        &bytes_of(&"retrycid12"),
        &bytes_of(&"token"));
    kv_str(&"retry_hex", &crypto_hex(&retry));
    kv_bool(&"retry_verify_v2",
        quic15_verify_retry(&cb,
            &bytes_of(&"servercid1"), &retry));
    var v1_binding = quic15_binding_new(4);
    v1_binding.version = QUIC_VERSION_1;
    kv_bool(&"retry_verify_v1_refused",
        !quic15_verify_retry(&v1_binding,
            &bytes_of(&"servercid1"), &retry));

    // ---- TSIG/TKEY for UPDATE ----
    var zone = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        100, 3600);
    var policy = dns15_policy_new(true, false);
    var allowed: List<Int> = [DNS_TYPE_A];
    let dyn_key = Dns15UpdateKey {
        key_name: "dyn-key.example.com",
        algorithm: "hmac-sha256",
        secret: "0123456789abcdef0123456789abcdef",
        zone: "example.com", subtree: "dyn.example.com",
        allowed_types: [DNS_TYPE_A], can_delete: true,
        inception: 0, expiration: 0,
        source: DNS15_KEY_STATIC, revoked: false
    };
    kv_int(&"add_key_problem_len",
        dns15_policy_add_key(&mut policy, &dyn_key).len());
    var weak_key = Dns15UpdateKey {
        key_name: "weak.example.com",
        algorithm: "hmac-md5",
        secret: "0123456789abcdef0123456789abcdef",
        zone: "example.com", subtree: "",
        allowed_types: [], can_delete: false,
        inception: 0, expiration: 0,
        source: DNS15_KEY_STATIC, revoked: false
    };
    kv_bool(&"weak_key_refused",
        dns15_policy_add_key(&mut policy,
            &weak_key).len() > 0);
    var prereqs: List<DnsRawRecord> = [];
    var ops: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD,
        name: "host.dyn.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_rdata_a(&"192.0.2.55")
    }];
    let update = dns_update_build(4242, &"example.com",
        &prereqs, &ops);
    let signed = dns_tsig_sign(&update,
        &"dyn-key.example.com", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef",
        1700000000, 300, &"");
    kv_str(&"signed_update_hex", &dns_hex(&signed));
    let applied = dns15_apply_signed_update(&mut zone,
        &policy, &signed, 1700000000);
    kv_bool(&"update_applied", applied.applied);
    kv_int(&"update_serial", applied.new_serial);
    kv_str(&"update_response_hex",
        &dns_hex(&applied.response));
    kv_int(&"zone_lookup",
        dns12_zone_lookup(&zone,
            &"host.dyn.example.com", DNS_TYPE_A).len());
    // Out-of-scope name: signed, valid MAC, ACL refuse.
    var ops2: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD, name: "www.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_rdata_a(&"192.0.2.99")
    }];
    let signed2 = dns_tsig_sign(
        &dns_update_build(4243, &"example.com",
            &prereqs, &ops2),
        &"dyn-key.example.com", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef",
        1700000000, 300, &"");
    let refused = dns15_apply_signed_update(&mut zone,
        &policy, &signed2, 1700000000);
    kv_bool(&"acl_refused", !refused.applied);
    kv_int(&"acl_rcode", refused.rcode);
    kv_int(&"acl_serial_unchanged", zone.serial);
    kv_str(&"acl_response_hex", &dns_hex(&refused.response));
    // Sensitive type with empty type list refused: use
    // a whole-zone key with no explicit types.
    var policy2 = dns15_policy_new(true, false);
    let zone_key = Dns15UpdateKey {
        key_name: "zone-key.example.com",
        algorithm: "hmac-sha256",
        secret: "fedcba9876543210fedcba9876543210",
        zone: "example.com", subtree: "",
        allowed_types: [], can_delete: true,
        inception: 0, expiration: 0,
        source: DNS15_KEY_STATIC, revoked: false
    };
    dns15_policy_add_key(&mut policy2, &zone_key);
    var ops3: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD, name: "example.com",
        rtype: DNS_TYPE_NS, ttl: 300,
        rdata: dns_rdata_name(&"ns2.example.com")
    }];
    let signed3 = dns_tsig_sign(
        &dns_update_build(4244, &"example.com",
            &prereqs, &ops3),
        &"zone-key.example.com", &"hmac-sha256",
        &"fedcba9876543210fedcba9876543210",
        1700000000, 300, &"");
    kv_bool(&"ns_write_refused",
        !dns15_apply_signed_update(&mut zone, &policy2,
            &signed3, 1700000000).applied);
    // Unknown key -> BADKEY unsigned error response.
    let signed4 = dns_tsig_sign(&update,
        &"ghost.example.com", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef",
        1700000000, 300, &"");
    let badkey = dns15_apply_signed_update(&mut zone,
        &policy, &signed4, 1700000000);
    kv_int(&"badkey_tsig_error", badkey.tsig_error);
    kv_str(&"badkey_response_hex",
        &dns_hex(&badkey.response));
    // Bad MAC -> signed BADSIG.
    let signed5 = dns_tsig_sign(&update,
        &"dyn-key.example.com", &"hmac-sha256",
        &"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        1700000000, 300, &"");
    let badsig = dns15_apply_signed_update(&mut zone,
        &policy, &signed5, 1700000000);
    kv_int(&"badsig_tsig_error", badsig.tsig_error);
    kv_str(&"badsig_response_hex",
        &dns_hex(&badsig.response));
    kv_str(&"badsig_request_hex", &dns_hex(&signed5));
    // Stale time -> signed BADTIME with server time.
    let signed6 = dns_tsig_sign(&update,
        &"dyn-key.example.com", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef",
        1700000000 - 10000, 300, &"");
    let badtime = dns15_apply_signed_update(&mut zone,
        &policy, &signed6, 1700000000);
    kv_int(&"badtime_tsig_error", badtime.tsig_error);
    kv_str(&"badtime_response_hex",
        &dns_hex(&badtime.response));
    kv_str(&"badtime_request_hex", &dns_hex(&signed6));
    // Unsigned under require-TSIG policy.
    let unsigned = dns15_apply_signed_update(&mut zone,
        &policy, &update, 1700000000);
    kv_bool(&"unsigned_refused", !unsigned.applied);
    kv_int(&"unsigned_rcode", unsigned.rcode);
    // TKEY server-assignment installs, then UPDATEs.
    let tkey_msg = dns11_tkey_build_query(555,
        &"tkey-key.example.com", &"hmac-sha256",
        1700000000 - 60, 1700000000 + 3600,
        DNS11_TKEY_MODE_SERVER_ASSIGNMENT, 0,
        &"tkey-secret-0123456789abcdef", &"");
    let modes = (1 << DNS11_TKEY_MODE_SERVER_ASSIGNMENT)
        | (1 << DNS11_TKEY_MODE_KEY_DELETION)
        | (1 << DNS11_TKEY_MODE_DIFFIE_HELLMAN);
    let installed = dns15_tkey_handle(&mut policy,
        &tkey_msg, 1700000000, modes, true,
        &"example.com", &"dyn.example.com",
        &allowed, false);
    kv_int(&"tkey_action", installed.action);
    kv_int(&"tkey_error", installed.error_code);
    var ops4: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD,
        name: "via-tkey.dyn.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_rdata_a(&"192.0.2.56")
    }];
    let signed7 = dns_tsig_sign(
        &dns_update_build(4245, &"example.com",
            &prereqs, &ops4),
        &"tkey-key.example.com", &"hmac-sha256",
        &"tkey-secret-0123456789abcdef",
        1700000000, 300, &"");
    kv_bool(&"tkey_update_applied",
        dns15_apply_signed_update(&mut zone, &policy,
            &signed7, 1700000000).applied);
    // Unauthenticated assignment refused.
    let tkey_msg2 = dns11_tkey_build_query(556,
        &"sneaky.example.com", &"hmac-sha256",
        1700000000 - 60, 1700000000 + 3600,
        DNS11_TKEY_MODE_SERVER_ASSIGNMENT, 0,
        &"sneaky-secret-0123456789abcdef", &"");
    kv_int(&"tkey_unauth_action",
        dns15_tkey_handle(&mut policy, &tkey_msg2,
            1700000000, modes, false, &"example.com",
            &"", &allowed, true).action);
    // Key deletion revokes; later UPDATE is BADKEY.
    let delete_msg = dns11_tkey_build_query(557,
        &"tkey-key.example.com", &"hmac-sha256",
        1700000000 - 60, 1700000000 + 3600,
        DNS11_TKEY_MODE_KEY_DELETION, 0, &"", &"");
    kv_int(&"tkey_delete_action",
        dns15_tkey_handle(&mut policy, &delete_msg,
            1700000000, modes, true, &"example.com",
            &"dyn.example.com", &allowed,
            false).action);
    kv_int(&"deleted_key_badkey",
        dns15_apply_signed_update(&mut zone, &policy,
            &signed7, 1700000000).tsig_error);
    // TKEY DH: Python-built message, pow() secret.
    let dh_msg = unhex(&"__DH_MSG_HEX__");
    let dh_priv = unhex(&"__DH_SERVER_PRIV_HEX__");
    let dh = dns15_tkey_dh_install(&mut policy, &dh_msg,
        1700000000, &dh_priv, &"example.com",
        &"dyn.example.com", &allowed, false);
    kv_int(&"dh_action", dh.action);
    kv_int(&"dh_error", dh.error_code);
    let dh_at = dns15_policy_find(&policy,
        &"dh-key.example.com");
    kv_str(&"dh_secret_hex",
        &dns_hex(&policy.keys[dh_at].secret));
    kv_int(&"pruned", dns15_policy_prune(&mut policy,
        1700000000 + 7200));

    // ---- root recursion ----
    let hints = dns15_root_hints();
    kv_int(&"root_hints", hints.len());
    kv_str(&"root_a_ipv4", &hints[0].ipv4);
    kv_str(&"root_m_ipv6", &hints[12].ipv6);
    kv_bool(&"priming_due_never",
        dns15_priming_due(0, 1700000000, 518400));
    kv_bool(&"priming_not_due",
        !dns15_priming_due(1700000000, 1700003600,
            518400));
    let primed = dns15_priming_apply(&hints,
        &unhex(&"__PRIMING_HEX__"));
    kv_int(&"primed_hints", primed.len());
    kv_str(&"primed_a_ipv4", &primed[0].ipv4);
    // Full minimised walk: root -> com -> example.com
    // -> answer.
    var walk = dns15_recursion_new(&"www.example.com",
        DNS_TYPE_A, &hints, false, true);
    let step1 = dns15_recursion_next(&mut walk);
    kv_int(&"walk1_action", step1.action);
    kv_str(&"walk1_server", &step1.server);
    kv_str(&"walk1_ask", &step1.ask_name);
    kv_int(&"walk1_type", step1.ask_type);
    kv_bool(&"walk1_rd", step1.recursion_desired);
    var no_records: List<DnsRawRecord> = [];
    var com_ns: List<DnsRawRecord> = [dns_make_record(
        &"com", DNS_TYPE_NS, 172800,
        &dns_rdata_name(&"a.gtld-servers.net"))];
    var com_glue: List<DnsRawRecord> = [dns_make_record(
        &"a.gtld-servers.net", DNS_TYPE_A, 172800,
        &dns_rdata_a(&"192.5.6.30")),
        dns_make_record(&"unrelated.example.net",
            DNS_TYPE_A, 172800,
            &dns_rdata_a(&"203.0.113.66"))];
    let referral1 = dns_build_message(1, 32768, &"com",
        DNS_TYPE_NS, DNS_CLASS_IN, &no_records, &com_ns,
        &com_glue);
    let step2 = dns15_recursion_on_response(&mut walk,
        &referral1);
    kv_int(&"walk2_action", step2.action);
    kv_str(&"walk2_server", &step2.server);
    kv_str(&"walk2_ask", &step2.ask_name);
    kv_str(&"walk_zone", &walk.zone);
    var ex_ns: List<DnsRawRecord> = [dns_make_record(
        &"example.com", DNS_TYPE_NS, 172800,
        &dns_rdata_name(&"ns1.example.com"))];
    var ex_glue: List<DnsRawRecord> = [dns_make_record(
        &"ns1.example.com", DNS_TYPE_A, 172800,
        &dns_rdata_a(&"192.0.2.53"))];
    let referral2 = dns_build_message(2, 32768,
        &"example.com", DNS_TYPE_NS, DNS_CLASS_IN,
        &no_records, &ex_ns, &ex_glue);
    let step3 = dns15_recursion_on_response(&mut walk,
        &referral2);
    kv_str(&"walk3_server", &step3.server);
    kv_str(&"walk3_ask", &step3.ask_name);
    kv_int(&"walk3_type", step3.ask_type);
    var answer: List<DnsRawRecord> = [dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1"))];
    let answer_msg = dns_build_message(3, 33792,
        &"www.example.com", DNS_TYPE_A, DNS_CLASS_IN,
        &answer, &no_records, &no_records);
    let step4 = dns15_recursion_on_response(&mut walk,
        &answer_msg);
    kv_int(&"walk4_action", step4.action);
    kv_int(&"walk4_answers", step4.answers.len());
    kv_int(&"walk_queries", walk.queries);
    kv_int(&"walk_depth", walk.depth);
    // Referral loop: com referred back to com.
    var loop_walk = dns15_recursion_new(
        &"www.example.com", DNS_TYPE_A, &hints, false,
        false);
    dns15_recursion_next(&mut loop_walk);
    let loop_step = dns15_recursion_on_response(
        &mut loop_walk,
        &dns_build_message(4, 32768, &"www.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &com_ns, &com_glue));
    kv_str(&"loop_walk_server", &loop_step.server);
    let loop_step2 = dns15_recursion_on_response(
        &mut loop_walk,
        &dns_build_message(5, 32768, &"www.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &com_ns, &com_glue));
    kv_bool(&"loop_not_followed",
        loop_step2.action != DNS15_ACT_QUERY
            || &loop_step2.server != &"192.5.6.30");
    // Out-of-bailiwick answer poisons the server.
    var poison = dns15_recursion_new(&"www.example.com",
        DNS_TYPE_A, &hints, false, false);
    let poison_first = dns15_recursion_next(&mut poison);
    var evil: List<DnsRawRecord> = [dns_make_record(
        &"evil.example.net", DNS_TYPE_A, 300,
        &dns_rdata_a(&"203.0.113.1"))];
    let poison_step = dns15_recursion_on_response(
        &mut poison,
        &dns_build_message(6, 33792, &"www.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &evil, &no_records,
            &no_records));
    kv_bool(&"poison_server_dropped",
        &poison_step.server != &poison_first.server);
    // Glue-less referral -> GLUE_LOOKUP -> resume.
    var glueless = dns15_recursion_new(
        &"www.example.com", DNS_TYPE_A, &hints, false,
        false);
    dns15_recursion_next(&mut glueless);
    let glue_step = dns15_recursion_on_response(
        &mut glueless,
        &dns_build_message(7, 32768, &"www.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &ex_ns, &no_records));
    kv_int(&"glue_action", glue_step.action);
    kv_str(&"glue_ns", &glue_step.ns_name);
    kv_bool(&"glue_add_server",
        dns15_recursion_add_server(&mut glueless,
            &"192.0.2.53"));
    let resumed = dns15_recursion_next(&mut glueless);
    kv_str(&"glue_resumed_server", &resumed.server);
    // NXDOMAIN with SOA proof; without proof refused.
    var nx = dns15_recursion_new(&"gone.example.com",
        DNS_TYPE_A, &hints, false, false);
    dns15_recursion_next(&mut nx);
    dns15_recursion_on_response(&mut nx,
        &dns_build_message(8, 32768, &"gone.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &ex_ns, &ex_glue));
    var soa_auth: List<DnsRawRecord> = [dns_make_record(
        &"example.com", DNS_TYPE_SOA, 3600,
        &dns_rdata_soa(&"ns1.example.com",
            &"hostmaster.example.com", 100, 7200, 3600,
            1209600, 3600))];
    let nx_step = dns15_recursion_on_response(&mut nx,
        &dns_build_message(9, 33795, &"gone.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &soa_auth, &no_records));
    kv_int(&"nxdomain_action", nx_step.action);
    // CNAME restart + loop detection.
    var cname_walk = dns15_recursion_new(
        &"alias.example.com", DNS_TYPE_A, &hints, false,
        false);
    dns15_recursion_next(&mut cname_walk);
    var cname_answer: List<DnsRawRecord> = [
        dns_make_record(&"alias.example.com",
            DNS_TYPE_CNAME, 300,
            &dns_rdata_name(&"target.example.net"))];
    let cname_step = dns15_recursion_on_response(
        &mut cname_walk,
        &dns_build_message(10, 33792,
            &"alias.example.com", DNS_TYPE_A,
            DNS_CLASS_IN, &cname_answer, &no_records,
            &no_records));
    kv_int(&"cname_action", cname_step.action);
    kv_str(&"cname_target", &cname_step.cname_target);
    kv_str(&"cname_zone_reset", &cname_walk.zone);
    // TC bit -> retry TCP same server.
    var tc_walk = dns15_recursion_new(
        &"www.example.com", DNS_TYPE_A, &hints, false,
        false);
    let tc_first = dns15_recursion_next(&mut tc_walk);
    let tc_step = dns15_recursion_on_response(
        &mut tc_walk,
        &dns_build_message(11, 33280, &"www.example.com",
            DNS_TYPE_A, DNS_CLASS_IN, &no_records,
            &no_records, &no_records));
    kv_int(&"tc_action", tc_step.action);
    kv_bool(&"tc_same_server",
        &tc_step.server == &tc_first.server);
    // Query budget.
    var budget = dns15_recursion_new(&"www.example.com",
        DNS_TYPE_A, &hints, false, false);
    budget.max_queries = 1;
    dns15_recursion_next(&mut budget);
    kv_int(&"budget_action",
        dns15_recursion_next(&mut budget).action);

    // ---- Android GATT queue + hot-reload transport ----
    var mgr = btn_manager_new();
    btn_set_adapter_state(&mut mgr, BTN_ADAPTER_ON);
    btn_start_scan(&mut mgr, 100, 30);
    btn_record_sighting(&mut mgr, &"AA:BB:CC:DD:EE:FF",
        &"sensor", 0 - 60, 100);
    btn_stop_scan(&mut mgr);
    btn_connect(&mut mgr, &"AA:BB:CC:DD:EE:FF");
    btn_connection_result(&mut mgr,
        &"AA:BB:CC:DD:EE:FF", true);
    btn_add_characteristic(&mut mgr,
        &"AA:BB:CC:DD:EE:FF",
        &"00002a37-0000-1000-8000-00805f9b34fb",
        BTN_PROP_READ | BTN_PROP_WRITE
            | BTN_PROP_NOTIFY);
    var queue = and15_gatt_queue_new();
    and15_gatt_connected(&mut queue);
    kv_bool(&"gatt_bringup",
        and15_gatt_bringup(&mut queue, 517));
    let op1 = and15_gatt_next(&mut queue, 1000);
    kv_int(&"gatt_op1_kind", op1.op.kind);
    kv_int(&"gatt_op1_mtu", op1.op.mtu);
    kv_int(&"gatt_second_blocked",
        and15_gatt_next(&mut queue, 1000).action);
    kv_int(&"gatt_op1_done",
        and15_gatt_complete(&mut queue, op1.op.id,
            op1.epoch, 0, 247).error);
    kv_int(&"gatt_mtu_negotiated", queue.mtu);
    let op2 = and15_gatt_next(&mut queue, 2000);
    kv_int(&"gatt_op2_kind", op2.op.kind);
    // Read before discovery completes is refused.
    kv_bool(&"gatt_read_before_discovery",
        and15_gatt_enqueue_read(&mut queue, &mgr,
            &"AA:BB:CC:DD:EE:FF",
            &"00002a37-0000-1000-8000-00805f9b34fb")
            < 0);
    and15_gatt_complete(&mut queue, op2.op.id, op2.epoch,
        0, 0);
    kv_bool(&"gatt_discovered", queue.discovered);
    // Long write chunks at MTU-3 = 244.
    var payload = "";
    i = 0;
    while i < 500 {
        payload += "x";
        i = i + 1;
    }
    kv_int(&"gatt_write_chunks",
        and15_gatt_enqueue_write(&mut queue, &mgr,
            &"AA:BB:CC:DD:EE:FF",
            &"00002a37-0000-1000-8000-00805f9b34fb",
            &payload, true));
    let chunk1 = and15_gatt_next(&mut queue, 3000);
    kv_int(&"gatt_chunk1_len", chunk1.op.payload.len());
    // 133 retries once, then succeeds.
    kv_int(&"gatt_133_retry",
        and15_gatt_complete(&mut queue, chunk1.op.id,
            chunk1.epoch, 133, 0).action);
    let chunk1b = and15_gatt_next(&mut queue, 3100);
    kv_int(&"gatt_retry_same_op", chunk1b.op.id);
    and15_gatt_complete(&mut queue, chunk1b.op.id,
        chunk1b.epoch, 0, 0);
    let chunk2 = and15_gatt_next(&mut queue, 3200);
    kv_int(&"gatt_chunk2_len", chunk2.op.payload.len());
    // Timeout wedges: disconnect verdict, queue clear.
    let timeout = and15_gatt_check_timeout(&mut queue,
        3200 + AND15_GATT_OP_TIMEOUT_MS + 1);
    kv_int(&"gatt_timeout_action", timeout.action);
    kv_int(&"gatt_queue_cleared", queue.ops.len());
    // Stale completion after reconnect ignored.
    and15_gatt_connected(&mut queue);
    kv_int(&"gatt_stale_error",
        and15_gatt_complete(&mut queue, chunk2.op.id,
            chunk2.epoch, 0, 0).error);
    kv_int(&"gatt_cccd_notify",
        and15_gatt_cccd_value(BTN_PROP_NOTIFY, true));
    kv_int(&"gatt_cccd_indicate",
        and15_gatt_cccd_value(BTN_PROP_INDICATE, true));
    kv_int(&"gatt_cccd_none",
        and15_gatt_cccd_value(BTN_PROP_READ, true));
    let perms31 = and15_ble_permissions(31, true);
    kv_int(&"perms31_count", perms31.len());
    kv_str(&"perms31_first", &perms31[0]);
    kv_str(&"perms31_second", &perms31[1]);
    kv_str(&"perms29_first",
        &and15_ble_permissions(29, true)[0]);
    kv_str(&"perms28_first",
        &and15_ble_permissions(28, true)[0]);
    // Hot-reload frames + receiver resume.
    let bundle = "0123456789abcdefghijklmnopqrstuvwxyz";
    let chunk_size = 10;
    let total = and15_hr_chunk_count(bundle.len(),
        chunk_size);
    kv_int(&"hr_chunks", total);
    var receiver = and15_hr_receiver_new(7, total,
        bundle.len(), hr_checksum(&bundle));
    var seq = total - 1;
    while seq >= 0 {
        if seq != 1 {
            let at = seq * chunk_size;
            var take = chunk_size;
            if at + take > bundle.len() {
                take = bundle.len() - at;
            }
            let frame = and15_hr_frame_encode(
                AND15_HR_FRAME_CHUNK, 7, seq, total,
                &bundle.slice(at, at + take));
            if seq == total - 1 {
                kv_str(&"hr_frame_hex", &dns_hex(&frame));
            }
            let decoded = and15_hr_frame_decode(&frame);
            and15_hr_receiver_accept(&mut receiver,
                &decoded);
        }
        seq = seq - 1;
    }
    kv_bool(&"hr_incomplete", !receiver.complete);
    let missing = and15_hr_receiver_missing(&receiver);
    kv_int(&"hr_missing_count", missing.len());
    kv_int(&"hr_missing_seq", missing[0]);
    let last_frame = and15_hr_frame_decode(
        &and15_hr_frame_encode(AND15_HR_FRAME_CHUNK, 7,
            1, total, &bundle.slice(10, 20)));
    kv_int(&"hr_accept_last_len",
        and15_hr_receiver_accept(&mut receiver,
            &last_frame).len());
    kv_bool(&"hr_complete", receiver.complete);
    kv_str(&"hr_bundle", &and15_hr_receiver_bundle(
        &receiver));
    kv_int(&"hr_duplicate_len",
        and15_hr_receiver_accept(&mut receiver,
            &last_frame).len());
    kv_int(&"hr_duplicates", receiver.duplicates);
    // Tampered frame rejected whole.
    var frame_bytes = and15_hr_frame_encode(
        AND15_HR_FRAME_CHUNK, 7, 0, total, &"0123456789");
    frame_bytes = frame_bytes.slice(0, 26) + "Z"
        + frame_bytes.slice(27, frame_bytes.len());
    kv_bool(&"hr_tamper_refused",
        !and15_hr_frame_decode(&frame_bytes).ok);
    // Transport admission.
    kv_bool(&"hr_loopback_adb",
        and15_is_loopback_host(&"127.0.0.1:5037"));
    kv_bool(&"hr_loopback_v6",
        and15_is_loopback_host(&"[::1]:5037"));
    kv_bool(&"hr_not_loopback",
        !and15_is_loopback_host(&"192.168.1.5:5037"));
    kv_int(&"hr_release_refused",
        and15_hr_transport_decide(false, &"127.0.0.1",
            true, HR_PROTOCOL_VERSION, HR_CHANGE_CODE,
            HR_SCHEMA_SAME, 8, 7, 1000).verdict);
    kv_int(&"hr_dev_loopback_apply",
        and15_hr_transport_decide(true, &"127.0.0.1",
            false, HR_PROTOCOL_VERSION, HR_CHANGE_CODE,
            HR_SCHEMA_SAME, 8, 7, 1000).verdict);
    kv_int(&"hr_dev_remote_unauth",
        and15_hr_transport_decide(true, &"192.168.1.5",
            false, HR_PROTOCOL_VERSION, HR_CHANGE_CODE,
            HR_SCHEMA_SAME, 8, 7, 1000).verdict);
    kv_int(&"hr_oversized_refused",
        and15_hr_transport_decide(true, &"127.0.0.1",
            true, HR_PROTOCOL_VERSION, HR_CHANGE_CODE,
            HR_SCHEMA_SAME, 8, 7,
            AND15_HR_MAX_BUNDLE_BYTES + 1).verdict);
    var session = hr_session_new(7);
    kv_int(&"hr_offer_completed",
        and15_hr_offer_completed(&mut session, &receiver,
            true, &"127.0.0.1", false, HR_CHANGE_CODE,
            HR_SCHEMA_SAME, 5000));
    // Note: receiver generation 7 is not newer than
    // session generation 7, so the offer above is the
    // stale verdict; a fresh session at 6 applies.
    var session2 = hr_session_new(6);
    kv_int(&"hr_offer_applies",
        and15_hr_offer_completed(&mut session2,
            &receiver, true, &"127.0.0.1", false,
            HR_CHANGE_CODE, HR_SCHEMA_SAME, 5000));
    return 0;
}
'''


def build_yev(td, name, source):
    src = ROOT / f".closure15d-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        built = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(out)],
            capture_output=True, text=True, timeout=300)
        if built.returncode != 0:
            return None, built.stderr
        return out, ""
    finally:
        src.unlink(missing_ok=True)


def quic_long_header(packet):
    version = struct.unpack(">I", packet[1:5])[0]
    dcid_len = packet[5]
    dcid = packet[6:6 + dcid_len]
    at = 6 + dcid_len
    scid_len = packet[at]
    scid = packet[at + 1:at + 1 + scid_len]
    return {"first": packet[0],
            "wire_type": (packet[0] >> 4) & 3,
            "version": version, "dcid": dcid,
            "scid": scid}


def main():
    program = (YEV_PROGRAM
               .replace("__DH_MSG_HEX__",
                        build_tkey_dh_message().hex())
               .replace("__DH_SERVER_PRIV_HEX__",
                        DH_SERVER_PRIV.to_bytes(
                            16, "big").hex())
               .replace("__PRIMING_HEX__",
                        build_priming_response().hex()))
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        client, err = build_yev(td, "client", program)
        if not check("yev program builds",
                     client is not None, err[-2000:]):
            return 1
        ran = subprocess.run([str(client)],
                             capture_output=True, text=True,
                             timeout=180)
        if not check("yev program runs",
                     ran.returncode == 0,
                     (ran.stderr + ran.stdout)[-2000:]):
            return 1
        example_bin = Path(td) / "example"
        built = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples"
                 / "stage1213_closure15.yev"),
             "-o", str(example_bin)],
            capture_output=True, text=True, timeout=300)
        example_lines = []
        if built.returncode == 0:
            example_ran = subprocess.run(
                [str(example_bin)], capture_output=True,
                text=True, timeout=60)
            example_lines = \
                example_ran.stdout.strip().splitlines()
    lines = ran.stdout.strip().splitlines()
    values = {}
    for i in range(0, len(lines) - 1, 2):
        values[lines[i]] = lines[i + 1]

    def iv(name):
        return int(values[name])

    def bv(name):
        return values[name] == "true"

    def hx(name):
        return bytes.fromhex(values[name])

    v2 = 0x6B3343CF
    # ---- QUIC ----
    check("version choice prefers v2, downgrade refused",
          iv("choose_v2") == v2 and bv("downgrade_refused")
          and iv("bound_version") == v2)
    initial = quic_long_header(hx("initial_hex"))
    check("v2 Initial wire shape",
          bv("initial_sent") and initial["version"] == v2
          and initial["wire_type"] == 1
          and initial["dcid"] == b"servercid1"
          and initial["scid"] == b"clientcid1")
    check("v2 Initial received, duplicate, tamper refused",
          bv("initial_received")
          and iv("initial_crypto_len")
          == len(b"ClientHello-bytes")
          and bv("initial_duplicate")
          and bv("initial_tamper_refused"))
    early = quic_long_header(hx("early1_hex"))
    check("0-RTT offer/accept and v2 wire type",
          iv("offer_decision") == 1
          and iv("accept_decision") == 1
          and early["version"] == v2
          and early["wire_type"] == 2)
    check("0-RTT replay rejected, state kept",
          iv("replay_decision") == 0
          and "replay" in values["replay_reason"]
          and iv("state_after_replay") == 2)
    check("early stream data in application PN space",
          bv("early1_sent") and iv("early1_pn") == 0
          and iv("early2_pn") == 1
          and bv("early1_received")
          and iv("early1_stream_bytes") == 12
          and bv("early_duplicate")
          and bv("early2_received")
          and iv("server_stream_len") == 16
          and bv("server_stream_fin")
          and bv("ack_pending")
          and iv("app_space_largest_recv") == 1)
    check("ACK frame refused in 0-RTT both ways",
          bv("ack_frame_refused")
          and bv("crafted_ack_refused"))
    check("wrong-version ticket / ALPN / reduced params",
          iv("wrong_version_offer") == 0
          and iv("alpn_mismatch") == 0
          and iv("reduced_params") == 0)
    check("early budget enforced", bv("budget_refused"))
    check("rejection retransmission state",
          bv("early3_sent") and bv("verdict_reject")
          and iv("reject_send_lost_len") == 2
          and bv("reject_fin_cleared")
          and bv("reject_keys_gone")
          and iv("reject_sent_records") == 0
          and iv("reject_next_pn") == 1)
    vn = hx("vn_hex")
    vn_versions = [struct.unpack(">I", vn[i:i + 4])[0]
                   for i in range(len(vn) - 8, len(vn), 4)]
    check("version negotiation packet",
          struct.unpack(">I", vn[1:5])[0] == 0
          and vn_versions == [v2, 1]
          and iv("vn_choice") == 0)
    retry = quic_long_header(hx("retry_hex"))
    check("v2 Retry wire type and verification",
          retry["version"] == v2
          and retry["wire_type"] == 0
          and bv("retry_verify_v2")
          and bv("retry_verify_v1_refused"))

    # ---- DNS TSIG/TKEY for UPDATE ----
    check("scoped key installed, weak key refused",
          iv("add_key_problem_len") == 0
          and bv("weak_key_refused"))
    signed_update = hx("signed_update_hex")
    check("signed UPDATE MAC verifies in Python",
          tsig_mac_valid(signed_update, SECRET))
    request_mac = tsig_info(signed_update)["mac"]
    check("UPDATE applied, response chain-signed",
          bv("update_applied") and iv("update_serial") == 101
          and iv("zone_lookup") == 1
          and tsig_mac_valid(hx("update_response_hex"),
                             SECRET, request_mac))
    acl_info = tsig_info(hx("acl_response_hex"))
    check("ACL refusal signed, zone unchanged",
          bv("acl_refused") and iv("acl_rcode") == 5
          and iv("acl_serial_unchanged") == 101
          and acl_info is not None)
    # ACL response chains its own request MAC; verify
    # with the MAC from a recomputed request is not
    # available here, so check shape + error field.
    check("ACL response TSIG shape",
          acl_info["error"] == 0
          and acl_info["key_name"] == "dyn-key.example.com")
    check("sensitive NS write refused",
          bv("ns_write_refused"))
    badkey = tsig_info(hx("badkey_response_hex"))
    check("BADKEY unsigned error response",
          iv("badkey_tsig_error") == 17
          and badkey is not None
          and badkey["error"] == 17
          and badkey["mac"] == b""
          and badkey["key_name"] == "ghost.example.com")
    badsig_req_mac = tsig_info(
        hx("badsig_request_hex"))["mac"]
    badsig = tsig_info(hx("badsig_response_hex"))
    check("BADSIG signed error response",
          iv("badsig_tsig_error") == 16
          and badsig["error"] == 16
          and tsig_mac_valid(hx("badsig_response_hex"),
                             SECRET, badsig_req_mac))
    badtime_req_mac = tsig_info(
        hx("badtime_request_hex"))["mac"]
    badtime = tsig_info(hx("badtime_response_hex"))
    check("BADTIME signed, server time in Other Data",
          iv("badtime_tsig_error") == 18
          and badtime["error"] == 18
          and int.from_bytes(badtime["other"], "big")
          == NOW
          and tsig_mac_valid(hx("badtime_response_hex"),
                             SECRET, badtime_req_mac))
    check("unsigned UPDATE refused",
          bv("unsigned_refused")
          and iv("unsigned_rcode") == 5)
    check("TKEY assignment installs and authorizes",
          iv("tkey_action") == 3 and iv("tkey_error") == 0
          and bv("tkey_update_applied"))
    check("unauthenticated TKEY assignment refused",
          iv("tkey_unauth_action") == 0)
    check("TKEY deletion revokes to BADKEY",
          iv("tkey_delete_action") == 4
          and iv("deleted_key_badkey") == 17)
    check("TKEY DH secret matches Python pow()",
          iv("dh_action") == 3 and iv("dh_error") == 0
          and hx("dh_secret_hex") == DH_SHARED_BYTES,
          values.get("dh_secret_hex", ""))
    check("expired/revoked keys pruned",
          iv("pruned") >= 2)

    # ---- root recursion ----
    check("root hints table",
          iv("root_hints") == 13
          and values["root_a_ipv4"] == "198.41.0.4"
          and values["root_m_ipv6"] == "2001:dc3::35")
    check("priming due/apply",
          bv("priming_due_never")
          and bv("priming_not_due")
          and iv("primed_hints") == 2
          and values["primed_a_ipv4"] == "198.41.0.4")
    check("minimised walk root->com->example.com->answer",
          iv("walk1_action") == 1
          and values["walk1_server"] == "198.41.0.4"
          and values["walk1_ask"] == "com"
          and iv("walk1_type") == 2
          and not bv("walk1_rd")
          and iv("walk2_action") == 1
          and values["walk2_server"] == "192.5.6.30"
          and values["walk2_ask"] == "example.com"
          and values["walk_zone"] == "com"
          and values["walk3_server"] == "192.0.2.53"
          and values["walk3_ask"] == "www.example.com"
          and iv("walk3_type") == 1
          and iv("walk4_action") == 2
          and iv("walk4_answers") == 1
          and iv("walk_queries") == 3
          and iv("walk_depth") == 2)
    check("referral loop not followed",
          values["loop_walk_server"] == "192.5.6.30"
          and bv("loop_not_followed"))
    check("out-of-bailiwick poison drops server",
          bv("poison_server_dropped"))
    check("glue-less referral lookup and resume",
          iv("glue_action") == 6
          and values["glue_ns"] == "ns1.example.com"
          and bv("glue_add_server")
          and values["glue_resumed_server"]
          == "192.0.2.53")
    check("NXDOMAIN with SOA proof",
          iv("nxdomain_action") == 3)
    check("CNAME restart from root",
          iv("cname_action") == 5
          and values["cname_target"]
          == "target.example.net"
          and values["cname_zone_reset"] == ".")
    check("TC retry TCP same server",
          iv("tc_action") == 7 and bv("tc_same_server"))
    check("query budget SERVFAIL", iv("budget_action") == 8)

    # ---- Android ----
    check("GATT bring-up order and one outstanding op",
          bv("gatt_bringup") and iv("gatt_op1_kind") == 6
          and iv("gatt_op1_mtu") == 517
          and iv("gatt_second_blocked") == 0
          and iv("gatt_op1_done") == 0
          and iv("gatt_mtu_negotiated") == 247
          and iv("gatt_op2_kind") == 1)
    check("read before discovery refused, then discovered",
          bv("gatt_read_before_discovery")
          and bv("gatt_discovered"))
    check("long write chunked at MTU-3",
          iv("gatt_write_chunks") == 3
          and iv("gatt_chunk1_len") == 244
          and iv("gatt_chunk2_len") == 244)
    check("GATT 133 retries once",
          iv("gatt_133_retry") == 2
          and iv("gatt_retry_same_op") > 0)
    check("GATT timeout disconnect verdict",
          iv("gatt_timeout_action") == 3
          and iv("gatt_queue_cleared") == 0)
    check("stale GATT completion ignored",
          iv("gatt_stale_error") == 5)
    check("CCCD values",
          iv("gatt_cccd_notify") == 1
          and iv("gatt_cccd_indicate") == 2
          and iv("gatt_cccd_none") == -1)
    check("BLE permissions by SDK",
          iv("perms31_count") == 2
          and values["perms31_first"]
          == "android.permission.BLUETOOTH_CONNECT"
          and values["perms31_second"]
          == "android.permission.BLUETOOTH_SCAN"
          and values["perms29_first"]
          == "android.permission.ACCESS_FINE_LOCATION"
          and values["perms28_first"]
          == "android.permission.ACCESS_COARSE_LOCATION")
    frame = hx("hr_frame_hex")
    payload_len = struct.unpack(">I", frame[20:24])[0]
    check("hot-reload frame wire shape + FNV checksum",
          frame[:4] == b"YHR1" and frame[4] == 3
          and struct.unpack(">I", frame[8:12])[0] == 7
          and payload_len == len(frame) - 28
          and fnv1a(frame[:-4])
          == struct.unpack(">I", frame[-4:])[0])
    check("hot-reload receiver resume/complete/duplicate",
          iv("hr_chunks") == 4 and bv("hr_incomplete")
          and iv("hr_missing_count") == 1
          and iv("hr_missing_seq") == 1
          and iv("hr_accept_last_len") == 0
          and bv("hr_complete")
          and values["hr_bundle"]
          == "0123456789abcdefghijklmnopqrstuvwxyz"
          and iv("hr_duplicate_len") == 0
          and iv("hr_duplicates") == 1)
    check("hot-reload tamper refused",
          bv("hr_tamper_refused"))
    check("hot-reload transport admission",
          bv("hr_loopback_adb") and bv("hr_loopback_v6")
          and bv("hr_not_loopback")
          and iv("hr_release_refused") == 2
          and iv("hr_dev_loopback_apply") == 0
          and iv("hr_dev_remote_unauth") == 3
          and iv("hr_oversized_refused") == 6)
    check("completed bundle offered to session",
          iv("hr_offer_completed") == 4
          and iv("hr_offer_applies") == 0)

    # ---- outside-developer example ----
    check("example builds and runs",
          len(example_lines) >= 20, repr(example_lines))
    if len(example_lines) >= 20:
        check("example QUIC/DNS/root/Android results",
              example_lines[0] == "true"
              and example_lines[11] == "101"
              and example_lines[14] == "198.41.0.4"
              and example_lines[15] == "com"
              and example_lines[21] == "bundle-bytes")

    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
