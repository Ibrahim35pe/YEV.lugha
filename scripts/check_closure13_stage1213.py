#!/usr/bin/env python3
"""Closure batch 13 track E (stages 12-13) checks.

Independent references share no code with the YEV
implementation: NOTIFY/UPDATE/IXFR wire parsed with
struct, TSIG MACs recomputed with hashlib/hmac per
RFC 8945 (including the multi-message chain and the
BADTIME Other Data), ECN TOS/cmsg bytes unpacked with
struct and the IPv4 header checksum recomputed, refresh
timer expectations modelled in Python, and live loopback
exchanges against YEV fake servers (Python UDP sends are
sandbox-denied here; NOTIFY ack with a dropped first
attempt, a primary answering SOA/IXFR/forwarded UPDATE,
and a dead port for the SERVFAIL path), with every
captured wire byte verified in Python.
"""
import hashlib
import hmac
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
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


# ---- independent DNS wire helpers ----

def enc_name(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def parse_name(msg, pos):
    labels, jumped, end = [], False, None
    while True:
        length = msg[pos]
        if length == 0:
            if not jumped:
                end = pos + 1
            break
        if length & 0xC0 == 0xC0:
            pointer = struct.unpack(
                ">H", msg[pos:pos + 2])[0] & 0x3FFF
            if not jumped:
                end = pos + 2
            jumped, pos = True, pointer
            continue
        labels.append(msg[pos + 1:pos + 1 + length].decode())
        pos += 1 + length
    return ".".join(labels), end


def parse_dns(msg):
    ident, flags, qd, an, ns, ar = struct.unpack(
        ">HHHHHH", msg[:12])
    pos, question = 12, None
    for _ in range(qd):
        name, pos = parse_name(msg, pos)
        qtype, qclass = struct.unpack(">HH", msg[pos:pos + 4])
        pos += 4
        question = (name, qtype, qclass)
    sections = []
    for count in (an, ns, ar):
        records = []
        for _ in range(count):
            start = pos
            name, pos = parse_name(msg, pos)
            rtype, rclass, ttl, rdlen = struct.unpack(
                ">HHIH", msg[pos:pos + 10])
            pos += 10
            rdata = msg[pos:pos + rdlen]
            pos += rdlen
            records.append({"name": name, "type": rtype,
                            "class": rclass, "ttl": ttl,
                            "rdata": rdata, "start": start})
        sections.append(records)
    return {"id": ident, "flags": flags, "rcode": flags & 15,
            "qr": bool(flags & 32768),
            "aa": bool(flags & 1024),
            "opcode": (flags >> 11) & 15,
            "question": question, "answers": sections[0],
            "authorities": sections[1],
            "additionals": sections[2]}


def soa_rdata(serial, refresh=7200, retry=3600,
              expire=1209600, minimum=3600):
    return (enc_name("ns1.example.com")
            + enc_name("hostmaster.example.com")
            + struct.pack(">IIIII", serial, refresh, retry,
                          expire, minimum))


def soa_serial(rdata):
    pos = 0
    for _ in range(2):
        while rdata[pos] != 0:
            pos += 1 + rdata[pos]
        pos += 1
    return struct.unpack(">I", rdata[pos:pos + 4])[0]


def rr(name, rtype, ttl, rdata, rclass=1):
    return (enc_name(name)
            + struct.pack(">HHIH", rtype, rclass, ttl,
                          len(rdata)) + rdata)


# ---- independent TSIG (RFC 8945, hmac-sha256) ----

def tsig_parts(msg):
    """(info, unsigned) or (None, msg) when no TSIG RR."""
    parsed = parse_dns(msg)
    for rec in parsed["additionals"]:
        if rec["type"] == 250:
            rdata = rec["rdata"]
            alg, pos = parse_name(rdata, 0)
            time_signed = int.from_bytes(
                rdata[pos:pos + 6], "big")
            fudge, mac_len = struct.unpack(
                ">HH", rdata[pos + 6:pos + 10])
            mac = rdata[pos + 10:pos + 10 + mac_len]
            at = pos + 10 + mac_len
            original_id, error, other_len = struct.unpack(
                ">HHH", rdata[at:at + 6])
            other = rdata[at + 6:at + 6 + other_len]
            unsigned = bytearray(msg[:rec["start"]])
            ar = struct.unpack(">H", unsigned[10:12])[0]
            unsigned[10:12] = struct.pack(">H", ar - 1)
            return ({"key": rec["name"], "alg": alg,
                     "time": time_signed, "fudge": fudge,
                     "mac": mac, "original_id": original_id,
                     "error": error, "other": other},
                    bytes(unsigned))
    return None, msg


def tsig_mac(unsigned, key, alg, secret, time_signed,
             fudge, error, other, prior_mac):
    variables = (enc_name(key.lower())
                 + struct.pack(">HI", 255, 0)
                 + enc_name(alg.lower())
                 + time_signed.to_bytes(6, "big")
                 + struct.pack(">HHH", fudge, error,
                               len(other)) + other)
    data = unsigned + variables
    if prior_mac:
        data = struct.pack(">H", len(prior_mac)) \
            + prior_mac + data
    return hmac.new(secret, data, hashlib.sha256).digest()


def tsig_verify(msg, secret, prior_mac=b""):
    info, unsigned = tsig_parts(msg)
    if info is None:
        return None
    expected = tsig_mac(unsigned, info["key"], info["alg"],
                        secret, info["time"], info["fudge"],
                        info["error"], info["other"],
                        prior_mac)
    info["mac_ok"] = hmac.compare_digest(
        expected[:len(info["mac"])], info["mac"])
    info["unsigned"] = unsigned
    return info


def tsig_sign(msg, key, secret, time_signed, fudge=300,
              error=0, other=b"", prior_mac=b""):
    alg = "hmac-sha256"
    mac = tsig_mac(msg, key, alg, secret, time_signed,
                   fudge, error, other, prior_mac)
    rdata = (enc_name(alg) + time_signed.to_bytes(6, "big")
             + struct.pack(">HH", fudge, len(mac)) + mac
             + struct.pack(">HHH",
                           struct.unpack(">H", msg[:2])[0],
                           error, len(other)) + other)
    out = bytearray(msg)
    ar = struct.unpack(">H", out[10:12])[0]
    out[10:12] = struct.pack(">H", ar + 1)
    return bytes(out) + rr(key, 250, 0, rdata, rclass=255)


NOW = 1700000000
SECRET = b"0123456789abcdef0123456789abcdef"
UP_SECRET = b"fedcba9876543210fedcba9876543210"


# ---- fake servers ----

def dead_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


YEV_PROGRAM = r'''
import "std/dns_secondary.yev";
import "std/quic_ecn13.yev";

fn kv_int(label: &String, value: Int) -> Unit {
    println(label);
    println(value);
}
fn kv_bool(label: &String, value: Bool) -> Unit {
    println(label);
    println(value);
}
fn kv_str(label: &String, value: &String) -> Unit {
    println(label);
    println(value);
}

fn main() -> Int {
    // ---- ECN marking encoding ----
    kv_int(&"tos_ect0_dscp46", quic13_ecn_tos_byte(46, 2));
    kv_int(&"tos_ce_refused", quic13_ecn_tos_byte(0, 3));
    kv_int(&"tos_bad_dscp", quic13_ecn_tos_byte(64, 2));
    kv_int(&"ecn_of_tos", quic13_ecn_of_tos_byte(186));
    kv_int(&"dscp_of_tos", quic13_dscp_of_tos_byte(186));
    kv_int(&"remark_preserves_dscp",
           quic13_ecn_remark_tos(186, 0));
    var v4 = byte_string(69) + byte_string(184)
        + byte_string(0) + byte_string(60)
        + byte_string(0) + byte_string(1)
        + byte_string(64) + byte_string(0)
        + byte_string(64) + byte_string(17)
        + byte_string(0) + byte_string(0)
        + byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(1)
        + byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(2);
    kv_str(&"ipv4_marked_hex", &dns12_hex_encode(
        &quic13_ecn_mark_ipv4_header(&v4, 2)));
    kv_int(&"ipv4_mark_ce_len",
           quic13_ecn_mark_ipv4_header(&v4, 3).len());
    var v6 = byte_string(96) + byte_string(0)
        + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(16)
        + byte_string(17) + byte_string(64);
    var i = 0;
    while i < 32 {
        v6 = v6 + byte_string(0);
        i = i + 1;
    }
    kv_str(&"ipv6_marked_hex", &dns12_hex_encode(
        &quic13_ecn_mark_ipv6_header(&v6, 1)));
    kv_int(&"ipv6_ecn_readback", quic13_ecn_of_ipv6_header(
        &quic13_ecn_mark_ipv6_header(&v6, 1)));
    kv_str(&"cmsg4_hex", &dns12_hex_encode(
        &quic13_ecn_cmsg_ipv4(46, 2)));
    kv_str(&"cmsg6_hex", &dns12_hex_encode(
        &quic13_ecn_cmsg_ipv6(0, 1)));
    kv_int(&"cmsg_parse_ce", quic13_ecn_parse_cmsg(
        &quic13_cmsg_int(0, 1, 3), false));
    kv_int(&"cmsg_parse_wrong_family",
           quic13_ecn_parse_cmsg(
               &quic13_ecn_cmsg_ipv4(0, 2), true));
    kv_int(&"cmsg_gate_notect_len",
           quic13_ecn_cmsg_for_gate(0, 0, false).len());

    // ---- NOTIFY build / handle ----
    let notify = dns13_notify_build(7, &"example.com", 101);
    kv_str(&"notify_hex", &dns12_hex_encode(&notify));
    let notify_plain = dns13_notify_build(8,
        &"example.com", 0 - 1);
    kv_bool(&"notify_plain_no_serial",
            !dns13_notify_parse(&notify_plain).has_serial);
    var sec = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 7200, 3600,
        1209600, 1000);
    var allowed: List<String> = ["127.0.0.1"];
    let handled = dns13_notify_handle(&mut sec, &notify,
        &"127.0.0.1", &allowed, 2000);
    kv_int(&"notify_action_refresh", handled.action);
    kv_str(&"notify_ack_hex",
           &dns12_hex_encode(&handled.response));
    kv_int(&"notify_next_refresh", sec.next_refresh_s);
    var sec2 = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 7200, 3600,
        1209600, 1000);
    let older = dns13_notify_build(9, &"example.com", 99);
    kv_int(&"notify_action_noop", dns13_notify_handle(
        &mut sec2, &older, &"127.0.0.1", &allowed,
        2000).action);
    kv_int(&"notify_noop_next", sec2.next_refresh_s);
    let wrong_zone = dns13_notify_build(10,
        &"other.example", 101);
    let refused = dns13_notify_handle(&mut sec2,
        &wrong_zone, &"127.0.0.1", &allowed, 2000);
    kv_int(&"notify_action_refused", refused.action);
    kv_int(&"notify_refused_rcode", refused.rcode);
    let stranger = dns13_notify_handle(&mut sec2, &notify,
        &"192.0.2.99", &allowed, 2000);
    kv_int(&"notify_action_stranger", stranger.action);
    kv_int(&"notify_stranger_resp_len",
           stranger.response.len());
    kv_int(&"notify_garbage_action", dns13_notify_handle(
        &mut sec2, &"junk", &"127.0.0.1", &allowed,
        2000).action);

    // ---- refresh timers ----
    var timer = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 7200, 3600,
        1209600, 1000);
    kv_int(&"timer_next", timer.next_refresh_s);
    kv_int(&"timer_due_before",
           dns13_secondary_due(&mut timer, 8199));
    kv_int(&"timer_due_at",
           dns13_secondary_due(&mut timer, 8200));
    dns13_secondary_on_failure(&mut timer, 8200);
    kv_int(&"timer_retry_next", timer.next_refresh_s);
    kv_int(&"timer_failures", timer.consecutive_failures);
    kv_bool(&"timer_may_answer",
            dns13_secondary_may_answer(&timer, 8200));
    var expiring = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 100, 50, 10000,
        1000);
    kv_bool(&"expire_may_answer_before",
            dns13_secondary_may_answer(&expiring, 10999));
    kv_bool(&"expire_may_answer_at",
            dns13_secondary_may_answer(&expiring, 11000));
    kv_int(&"expire_due", dns13_secondary_due(
        &mut expiring, 11000));
    kv_bool(&"expire_latched", expiring.expired);
    dns13_secondary_on_success(&mut expiring, 101, 7200,
        3600, 1209600, 11000);
    kv_bool(&"expire_cleared", expiring.expired);
    kv_int(&"expire_next_after_success",
           expiring.next_refresh_s);
    var broken = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 0, 0, 0, 0);
    kv_int(&"broken_refresh_default", broken.refresh_s);
    kv_int(&"broken_expire_default", broken.expire_s);

    // ---- SOA parse ----
    let soa_rec = dns_make_record(&"example.com",
        DNS_TYPE_SOA, 3600, &dns_rdata_soa(
            &"ns1.example.com", &"hostmaster.example.com",
            101, 7200, 3600, 1209600, 300));
    let soa = dns13_soa_from_record(&soa_rec);
    kv_bool(&"soa_ok", soa.ok);
    kv_int(&"soa_serial", soa.serial);
    kv_int(&"soa_refresh", soa.refresh);
    kv_int(&"soa_minimum", soa.minimum);
    kv_str(&"soa_mname", &soa.mname);

    // ---- TSIG-signed authoritative responses ----
    var zone = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        100, 3600);
    dns12_zone_add(&mut zone, &dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1")));
    let key = dns13_tsig_key(&"transfer.key",
        &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", 300);
    let query = dns_build_query_flags(42,
        &"www.example.com", DNS_TYPE_A, false);
    let signed_query = dns_tsig_sign(&query,
        &"transfer.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", NOW_VALUE,
        300, &"");
    kv_str(&"signed_query_hex",
           &dns12_hex_encode(&signed_query));
    let answer = dns13_zone_answer_signed(&zone,
        &signed_query, 0, &key, NOW_VALUE, true);
    kv_bool(&"tsig_answer_ok", answer.ok);
    kv_bool(&"tsig_answer_verified", answer.verified);
    kv_str(&"tsig_answer_hex",
           &dns12_hex_encode(&answer.response));
    let unsigned_required = dns13_zone_answer_signed(
        &zone, &query, 0, &key, NOW_VALUE, true);
    kv_bool(&"tsig_unsigned_required_ok",
            unsigned_required.ok);
    kv_int(&"tsig_unsigned_required_rcode",
           unsigned_required.rcode);
    let unsigned_allowed = dns13_zone_answer_signed(
        &zone, &query, 0, &key, NOW_VALUE, false);
    kv_bool(&"tsig_unsigned_allowed_ok",
            unsigned_allowed.ok);
    kv_bool(&"tsig_unsigned_allowed_verified",
            unsigned_allowed.verified);
    let bad_secret_query = dns_tsig_sign(&query,
        &"transfer.key", &"hmac-sha256",
        &"ffffffffffffffffffffffffffffffff", NOW_VALUE,
        300, &"");
    let badsig = dns13_zone_answer_signed(&zone,
        &bad_secret_query, 0, &key, NOW_VALUE, true);
    kv_int(&"tsig_badsig_code", badsig.rcode);
    kv_str(&"tsig_badsig_hex",
           &dns12_hex_encode(&badsig.response));
    let stale_query = dns_tsig_sign(&query,
        &"transfer.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef",
        NOW_VALUE - 10000, 300, &"");
    kv_str(&"stale_query_hex",
           &dns12_hex_encode(&stale_query));
    let badtime = dns13_zone_answer_signed(&zone,
        &stale_query, 0, &key, NOW_VALUE, true);
    kv_int(&"tsig_badtime_code", badtime.rcode);
    kv_str(&"tsig_badtime_hex",
           &dns12_hex_encode(&badtime.response));
    let badkey_query = dns_tsig_sign(&query,
        &"other.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", NOW_VALUE,
        300, &"");
    let badkey = dns13_zone_answer_signed(&zone,
        &badkey_query, 0, &key, NOW_VALUE, true);
    kv_int(&"tsig_badkey_code", badkey.rcode);
    kv_str(&"tsig_badkey_hex",
           &dns12_hex_encode(&badkey.response));

    // Signed UPDATE applying, then chain-signed IXFR.
    var ops: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD, name: "mail.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_rdata_a(&"192.0.2.2")
    }];
    var pre: List<DnsRawRecord> = [];
    let update = dns_update_build(43, &"example.com",
                                  &pre, &ops);
    let signed_update = dns_tsig_sign(&update,
        &"transfer.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", NOW_VALUE,
        300, &"");
    kv_str(&"signed_update_hex",
           &dns12_hex_encode(&signed_update));
    let applied = dns13_zone_apply_update_signed(
        &mut zone, &signed_update, &key, NOW_VALUE, true);
    kv_bool(&"tsig_update_applied", applied.applied);
    kv_int(&"tsig_update_serial", applied.new_serial);
    kv_str(&"tsig_update_resp_hex",
           &dns12_hex_encode(&applied.response));
    let ixfr_query = dns_ixfr_build_query(44,
        &"example.com", 100);
    let signed_ixfr = dns_tsig_sign(&ixfr_query,
        &"transfer.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", NOW_VALUE,
        300, &"");
    kv_str(&"signed_ixfr_query_hex",
           &dns12_hex_encode(&signed_ixfr));
    let transfer = dns13_zone_serve_ixfr_signed(&zone,
        &signed_ixfr, &key, NOW_VALUE, true);
    kv_bool(&"tsig_ixfr_ok", transfer.ok);
    kv_int(&"tsig_ixfr_messages", transfer.messages.len());
    var m = 0;
    while m < transfer.messages.len() {
        kv_str(&("tsig_ixfr_msg_" + to_string(m)),
               &dns12_hex_encode(&transfer.messages[m]));
        m = m + 1;
    }

    // ---- live NOTIFY sending (ack drops first) ----
    var targets: List<Dns13NotifyTarget> = [
        Dns13NotifyTarget { host: "127.0.0.1",
                            port: ACK_PORT },
        Dns13NotifyTarget { host: "127.0.0.1",
                            port: DEAD_PORT }
    ];
    let acks = dns13_notify_send_all(&"example.com", 101,
        &targets, 500, 400, 3);
    kv_bool(&"live_notify_acked", acks[0].acked);
    kv_int(&"live_notify_attempts", acks[0].attempts);
    kv_int(&"live_notify_rcode", acks[0].rcode);
    kv_bool(&"live_notify_dead_acked", acks[1].acked);
    kv_int(&"live_notify_dead_attempts", acks[1].attempts);

    // ---- live secondary poll against fake primary ----
    var zone2 = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        100, 3600);
    dns12_zone_add(&mut zone2, &dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1")));
    var sec3 = dns13_secondary_new(&"example.com",
        &"127.0.0.1", PRIMARY_PORT, 100, 7200, 3600,
        1209600, 5000);
    sec3.next_refresh_s = 5000;
    let poll = dns13_secondary_poll(&mut sec3,
        &mut zone2, 5000, 1000, 600);
    kv_bool(&"poll_ok", poll.ok);
    kv_str(&"poll_reason", &poll.reason);
    kv_bool(&"poll_refreshed", poll.refreshed);
    kv_int(&"poll_serial", poll.new_serial);
    kv_int(&"poll_mail_count", dns12_zone_lookup(&zone2,
        &"mail.example.com", DNS_TYPE_A).len());
    kv_int(&"poll_next_refresh", sec3.next_refresh_s);
    kv_int(&"poll_failures", sec3.consecutive_failures);
    let poll_again = dns13_secondary_poll(&mut sec3,
        &mut zone2, 5001, 1000, 602);
    kv_int(&"poll_again_action", poll_again.action);
    var sec_dead = dns13_secondary_new(&"example.com",
        &"127.0.0.1", DEAD_PORT, 100, 7200, 3600,
        1209600, 5000);
    sec_dead.next_refresh_s = 5000;
    let poll_dead = dns13_secondary_poll(&mut sec_dead,
        &mut zone2, 5000, 300, 604);
    kv_bool(&"poll_dead_ok", poll_dead.ok);
    kv_int(&"poll_dead_retry_next",
           sec_dead.next_refresh_s);
    kv_int(&"poll_dead_failures",
           sec_dead.consecutive_failures);

    // ---- UPDATE forwarding ----
    kv_int(&"forward_decision_secondary",
           dns13_forward_decision(&"example.com", false,
                                  &update));
    kv_int(&"forward_decision_primary",
           dns13_forward_decision(&"example.com", true,
                                  &update));
    var ops2: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_ADD, name: "ftp.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_rdata_a(&"192.0.2.3")
    }];
    let client_update = dns_update_build(77,
        &"example.com", &pre, &ops2);
    let client_key = dns13_tsig_key(&"client.key",
        &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", 300);
    let upstream_key = dns13_tsig_key(&"up.key",
        &"hmac-sha256",
        &"fedcba9876543210fedcba9876543210", 300);
    let signed_client = dns_tsig_sign(&client_update,
        &"client.key", &"hmac-sha256",
        &"0123456789abcdef0123456789abcdef", NOW_VALUE,
        300, &"");
    kv_str(&"signed_client_update_hex",
           &dns12_hex_encode(&signed_client));
    let forwarded = dns13_forward_update(&signed_client,
        &"example.com", &"127.0.0.1", PRIMARY_PORT, 1000,
        2, 900, &client_key, &upstream_key, NOW_VALUE);
    kv_bool(&"forward_ok", forwarded.ok);
    kv_bool(&"forward_forwarded", forwarded.forwarded);
    kv_int(&"forward_rcode", forwarded.rcode);
    kv_int(&"forward_attempts", forwarded.attempts);
    kv_str(&"forward_resp_hex",
           &dns12_hex_encode(&forwarded.response));
    let forwarded_dead = dns13_forward_update(
        &signed_client, &"example.com", &"127.0.0.1",
        DEAD_PORT, 300, 2, 901, &client_key,
        &upstream_key, NOW_VALUE);
    kv_bool(&"forward_dead_ok", forwarded_dead.ok);
    kv_int(&"forward_dead_rcode", forwarded_dead.rcode);
    kv_int(&"forward_dead_attempts",
           forwarded_dead.attempts);
    kv_str(&"forward_dead_resp_hex",
           &dns12_hex_encode(&forwarded_dead.response));
    let wrong = dns13_forward_update(&signed_client,
        &"other.example", &"127.0.0.1", PRIMARY_PORT,
        300, 2, 902, &client_key, &upstream_key,
        NOW_VALUE);
    kv_int(&"forward_wrong_zone_rcode", wrong.rcode);
    kv_int(&"forward_wrong_zone_attempts", wrong.attempts);
    return 0;
}
'''

# Fake servers are YEV programs: this sandbox denies UDP
# sends from Python, while compiled YEV binaries may use
# loopback UDP (the same arrangement as batch 12's live
# QUIC probe). Python still verifies every captured wire
# byte independently.
PRIMARY_PROGRAM = r"""
import "std/dns_secondary.yev";
fn main() -> Int {
    let fd = udp_bind(PRIMARY_PORT);
    if fd < 0 { return 1; }
    udp_set_timeout(fd, 20000);
    var handled = 0;
    while handled < 30 {
        let packet = udp_recv_from(fd);
        if packet.len() == 0 { return 0; }
        let peer_host = udp_peer_host(fd);
        let peer_port = udp_peer_port(fd);
        handled = handled + 1;
        let info = dns_tsig_parse(&packet);
        var unsigned = packet.slice(0, packet.len());
        if info.ok && info.present {
            unsigned = info.unsigned_message.slice(
                0, info.unsigned_message.len());
        }
        let parsed = dns_parse_message_raw(&unsigned);
        if !parsed.ok { continue; }
        var empty: List<DnsRawRecord> = [];
        var reply = "";
        if parsed.opcode == DNS_OPCODE_UPDATE {
            write_file(&"RECORD_PATH",
                       &dns12_hex_encode(&packet));
            reply = dns_build_response(&unsigned, 0, true,
                false, &empty, &empty, &empty, 0);
            if info.ok && info.present {
                reply = dns_tsig_sign(&reply, &"up.key",
                    &"hmac-sha256",
                    &"fedcba9876543210fedcba9876543210",
                    NOW_VALUE, 300, &info.mac);
            }
        } else if parsed.question_type == DNS_TYPE_SOA {
            var answers: List<DnsRawRecord> = [
                dns_make_record(&"example.com",
                    DNS_TYPE_SOA, 3600, &dns_rdata_soa(
                        &"ns1.example.com",
                        &"hostmaster.example.com", 101,
                        7200, 3600, 1209600, 3600))];
            reply = dns_build_message(parsed.id,
                32768 | 1024, &parsed.question_name,
                DNS_TYPE_SOA, DNS_CLASS_IN, &answers,
                &empty, &empty);
        } else if parsed.question_type == DNS_TYPE_IXFR {
            var answers: List<DnsRawRecord> = [
                dns_make_record(&"example.com",
                    DNS_TYPE_SOA, 3600, &dns_rdata_soa(
                        &"ns1.example.com",
                        &"hostmaster.example.com", 101,
                        7200, 3600, 1209600, 3600)),
                dns_make_record(&"example.com",
                    DNS_TYPE_SOA, 3600, &dns_rdata_soa(
                        &"ns1.example.com",
                        &"hostmaster.example.com", 100,
                        7200, 3600, 1209600, 3600)),
                dns_make_record(&"example.com",
                    DNS_TYPE_SOA, 3600, &dns_rdata_soa(
                        &"ns1.example.com",
                        &"hostmaster.example.com", 101,
                        7200, 3600, 1209600, 3600)),
                dns_make_record(&"mail.example.com",
                    DNS_TYPE_A, 300,
                    &dns_rdata_a(&"192.0.2.2")),
                dns_make_record(&"example.com",
                    DNS_TYPE_SOA, 3600, &dns_rdata_soa(
                        &"ns1.example.com",
                        &"hostmaster.example.com", 101,
                        7200, 3600, 1209600, 3600))];
            reply = dns_build_message(parsed.id,
                32768 | 1024, &parsed.question_name,
                DNS_TYPE_IXFR, DNS_CLASS_IN, &answers,
                &empty, &empty);
        }
        if reply.len() > 0 {
            if udp_connect(fd, &peer_host, peer_port) {
                udp_send(fd, &reply);
                udp_disconnect(fd);
            }
        }
    }
    return 0;
}
"""

ACK_PROGRAM = r"""
import "std/dns_secondary.yev";
fn main() -> Int {
    let fd = udp_bind(ACK_PORT);
    if fd < 0 { return 1; }
    udp_set_timeout(fd, 20000);
    var seen = 0;
    while seen < 10 {
        let packet = udp_recv_from(fd);
        if packet.len() == 0 { return 0; }
        let peer_host = udp_peer_host(fd);
        let peer_port = udp_peer_port(fd);
        seen = seen + 1;
        write_file(&"ACK_COUNT_PATH", &to_string(seen));
        if seen == 1 { continue; }
        var empty: List<DnsRawRecord> = [];
        let ack = dns_build_response(&packet, 0, true,
            false, &empty, &empty, &empty, 0);
        if udp_connect(fd, &peer_host, peer_port) {
            udp_send(fd, &ack);
        }
        return 0;
    }
    return 0;
}
"""


def build_yev(td, name, source):
    src = ROOT / f".closure13-{name}.yev"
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


def main():
    ports = set()
    while len(ports) < 3:
        ports.add(dead_port())
    primary_port, ack_port, dead = sorted(ports)
    forwarded_hex = ""
    ack_count = ""
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        record_path = str(Path(td) / "forwarded.hex")
        ack_count_path = str(Path(td) / "ack.count")
        subs = [("PRIMARY_PORT", str(primary_port)),
                ("ACK_PORT", str(ack_port)),
                ("DEAD_PORT", str(dead)),
                ("NOW_VALUE", str(NOW)),
                ("RECORD_PATH", record_path),
                ("ACK_COUNT_PATH", ack_count_path)]

        def fill(program):
            for key, value in subs:
                program = program.replace(key, value)
            return program

        client, err = build_yev(td, "client",
                                fill(YEV_PROGRAM))
        if not check("yev program builds", client is not None,
                     err[-2000:]):
            return 1
        primary_bin, err = build_yev(
            td, "primary", fill(PRIMARY_PROGRAM))
        ack_bin, err2 = build_yev(td, "ack",
                                  fill(ACK_PROGRAM))
        if not check("fake servers build",
                     primary_bin is not None
                     and ack_bin is not None,
                     (err + err2)[-2000:]):
            return 1
        servers = [subprocess.Popen([str(primary_bin)]),
                   subprocess.Popen([str(ack_bin)])]
        try:
            time.sleep(0.5)
            ran = subprocess.run([str(client)],
                                 capture_output=True,
                                 text=True, timeout=120)
        finally:
            for proc in servers:
                proc.terminate()
            for proc in servers:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if not check("yev program runs",
                     ran.returncode == 0,
                     (ran.stderr + ran.stdout)[-2000:]):
            return 1
        if Path(record_path).exists():
            forwarded_hex = Path(record_path).read_text()
        if Path(ack_count_path).exists():
            ack_count = Path(ack_count_path).read_text()
        example_bin = Path(td) / "example"
        built = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples"
                 / "stage1213_closure13.yev"),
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

    # ECN
    check("tos byte dscp46+ECT0", iv("tos_ect0_dscp46") == 186)
    check("CE mark refused", iv("tos_ce_refused") == -1)
    check("bad dscp refused", iv("tos_bad_dscp") == -1)
    check("ecn/dscp split", iv("ecn_of_tos") == 2
          and iv("dscp_of_tos") == 46)
    check("remark preserves dscp",
          iv("remark_preserves_dscp") == 184)
    v4 = hx("ipv4_marked_hex")
    check("ipv4 tos marked ECT0", v4[1] == 186)
    words = struct.unpack(">10H", v4[:20])
    total = sum(words)
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    check("ipv4 checksum valid", total == 0xFFFF,
          hex(total))
    check("ipv4 CE refused", iv("ipv4_mark_ce_len") == 0)
    v6 = hx("ipv6_marked_hex")
    tc = ((v6[0] & 15) << 4) | (v6[1] >> 4)
    check("ipv6 tclass ECT1", tc & 3 == 1 and v6[0] >> 4 == 6)
    check("ipv6 readback", iv("ipv6_ecn_readback") == 1)
    cmsg4 = hx("cmsg4_hex")
    cmsg_len, level, ctype, val = struct.unpack(
        "<Qiii", cmsg4[:20])
    check("cmsg4 encoding", len(cmsg4) == 24
          and cmsg_len == 20 and level == 0 and ctype == 1
          and val == 186, repr((cmsg_len, level, ctype, val)))
    cmsg6 = hx("cmsg6_hex")
    cmsg_len, level, ctype, val = struct.unpack(
        "<Qiii", cmsg6[:20])
    check("cmsg6 encoding", cmsg_len == 20 and level == 41
          and ctype == 67 and val == 1)
    check("cmsg parse CE", iv("cmsg_parse_ce") == 3)
    check("cmsg wrong family", iv("cmsg_parse_wrong_family")
          == -1)
    check("gate Not-ECT still emits clearing cmsg",
          iv("cmsg_gate_notect_len") == 24)

    # NOTIFY wire + handling
    notify = parse_dns(hx("notify_hex"))
    check("notify opcode/aa/question",
          notify["opcode"] == 4 and not notify["qr"]
          and notify["aa"]
          and notify["question"] == ("example.com", 6, 1))
    check("notify carries SOA serial 101",
          len(notify["answers"]) == 1
          and soa_serial(notify["answers"][0]["rdata"]) == 101)
    check("notify without serial", bv("notify_plain_no_serial"))
    check("notify newer -> refresh",
          iv("notify_action_refresh") == 2
          and iv("notify_next_refresh") == 2000)
    ack_msg = parse_dns(hx("notify_ack_hex"))
    check("notify ack echoes id/opcode",
          ack_msg["qr"] and ack_msg["opcode"] == 4
          and ack_msg["id"] == 7 and ack_msg["rcode"] == 0)
    check("notify older -> ack noop, timer untouched",
          iv("notify_action_noop") == 1
          and iv("notify_noop_next") == 1000 + 7200)
    check("notify wrong zone refused NOTAUTH",
          iv("notify_action_refused") == 3
          and iv("notify_refused_rcode") == 9)
    check("notify stranger ignored silently",
          iv("notify_action_stranger") == 0
          and iv("notify_stranger_resp_len") == 0)
    check("notify garbage ignored",
          iv("notify_garbage_action") == 0)

    # Timers (Python model: refresh 7200, retry 3600)
    check("timer next = start+refresh",
          iv("timer_next") == 8200)
    check("timer not due before", iv("timer_due_before") == 0)
    check("timer due at refresh", iv("timer_due_at") == 1)
    check("failure reschedules at retry",
          iv("timer_retry_next") == 8200 + 3600
          and iv("timer_failures") == 1)
    check("may answer before expire", bv("timer_may_answer"))
    check("expire boundary",
          bv("expire_may_answer_before")
          and not bv("expire_may_answer_at"))
    check("expire latched + refresh due",
          iv("expire_due") == 1 and bv("expire_latched"))
    check("success clears expiry",
          not bv("expire_cleared")
          and iv("expire_next_after_success") == 11000 + 7200)
    check("broken SOA timers defaulted",
          iv("broken_refresh_default") == 7200
          and iv("broken_expire_default") == 1209600)
    check("soa parse", bv("soa_ok") and iv("soa_serial") == 101
          and iv("soa_refresh") == 7200
          and iv("soa_minimum") == 300
          and values["soa_mname"] == "ns1.example.com")

    # TSIG signed answer: verify MAC independently.
    q_info = tsig_verify(hx("signed_query_hex"), SECRET)
    check("signed query MAC valid (python)",
          q_info is not None and q_info["mac_ok"]
          and q_info["key"] == "transfer.key")
    check("tsig answer ok+verified", bv("tsig_answer_ok")
          and bv("tsig_answer_verified"))
    a_info = tsig_verify(hx("tsig_answer_hex"), SECRET,
                         prior_mac=q_info["mac"])
    check("tsig answer MAC covers request MAC",
          a_info is not None and a_info["mac_ok"]
          and a_info["error"] == 0)
    answer = parse_dns(a_info["unsigned"])
    check("tsig answer content",
          answer["id"] == 42 and answer["aa"]
          and answer["answers"][0]["rdata"]
          == bytes([192, 0, 2, 1]))
    check("unsigned + require -> REFUSED",
          not bv("tsig_unsigned_required_ok")
          and iv("tsig_unsigned_required_rcode") == 5)
    check("unsigned + allow -> served unverified",
          bv("tsig_unsigned_allowed_ok")
          and not bv("tsig_unsigned_allowed_verified"))
    check("badsig code", iv("tsig_badsig_code") == 16)
    b_info = tsig_verify(hx("tsig_badsig_hex"), SECRET)
    check("badsig response signed, error 16",
          b_info is not None and b_info["mac_ok"]
          and b_info["error"] == 16)
    check("badtime code", iv("tsig_badtime_code") == 18)
    stale_info = tsig_verify(hx("stale_query_hex"), SECRET)
    t_info = tsig_verify(hx("tsig_badtime_hex"), SECRET,
                         prior_mac=stale_info["mac"])
    check("badtime signed w/ request MAC + server time",
          t_info is not None and t_info["mac_ok"]
          and t_info["error"] == 18
          and int.from_bytes(t_info["other"], "big") == NOW)
    check("badkey code", iv("tsig_badkey_code") == 17)
    k_info, _ = tsig_parts(hx("tsig_badkey_hex"))
    check("badkey response unsigned", k_info is None)

    # Signed UPDATE + chain-signed IXFR
    u_info = tsig_verify(hx("signed_update_hex"), SECRET)
    check("signed update applied serial 101",
          bv("tsig_update_applied")
          and iv("tsig_update_serial") == 101)
    ur_info = tsig_verify(hx("tsig_update_resp_hex"), SECRET,
                          prior_mac=u_info["mac"])
    check("update response MAC valid",
          ur_info is not None and ur_info["mac_ok"])
    ix_info = tsig_verify(hx("signed_ixfr_query_hex"), SECRET)
    check("ixfr served", bv("tsig_ixfr_ok")
          and iv("tsig_ixfr_messages") >= 1)
    prior = ix_info["mac"]
    chain_ok, serials = True, []
    for m in range(iv("tsig_ixfr_messages")):
        info = tsig_verify(hx(f"tsig_ixfr_msg_{m}"), SECRET,
                           prior_mac=prior)
        if info is None or not info["mac_ok"]:
            chain_ok = False
            break
        prior = info["mac"]
        msg = parse_dns(info["unsigned"])
        serials += [soa_serial(r["rdata"])
                    for r in msg["answers"]
                    if r["type"] == 6]
    check("ixfr chain MACs verify in sequence", chain_ok)
    check("ixfr delta serials 101..100..101",
          serials[:2] == [101, 100] and serials[-1] == 101,
          repr(serials))

    # Live NOTIFY sending
    check("live notify acked after retransmit",
          bv("live_notify_acked")
          and iv("live_notify_attempts") == 2
          and iv("live_notify_rcode") == 0)
    check("live notify dead target exhausts attempts",
          not bv("live_notify_dead_acked")
          and iv("live_notify_dead_attempts") == 3)
    check("ack server saw 2 notifies for target 1",
          ack_count.strip() == "2", ack_count)

    # Live poll
    check("poll refreshed by IXFR", bv("poll_ok")
          and bv("poll_refreshed")
          and iv("poll_serial") == 101
          and iv("poll_mail_count") == 1, values.get("poll_reason",""))
    check("poll timers from primary SOA",
          iv("poll_next_refresh") == 5000 + 7200
          and iv("poll_failures") == 0)
    check("poll not due again", iv("poll_again_action") == 0)
    check("poll dead primary -> retry",
          not bv("poll_dead_ok")
          and iv("poll_dead_retry_next") == 5000 + 3600
          and iv("poll_dead_failures") == 1)

    # Forwarding
    check("forward decision",
          iv("forward_decision_secondary") == 1
          and iv("forward_decision_primary") == 0)
    check("forward ok", bv("forward_ok")
          and bv("forward_forwarded")
          and iv("forward_rcode") == 0
          and iv("forward_attempts") == 1)
    check("primary received the forwarded update",
          forwarded_hex.strip() != "")
    if forwarded_hex.strip():
        raw = bytes.fromhex(forwarded_hex.strip())
        got_info, got_unsigned = tsig_parts(raw)
        got_parsed = parse_dns(got_unsigned)
        check("forwarded carries upstream key, not client",
              got_info is not None
              and got_info["key"] == "up.key")
        up_info = tsig_verify(raw, UP_SECRET)
        check("forwarded upstream MAC valid",
              up_info is not None and up_info["mac_ok"])
        check("forwarded upstream ID remapped",
              got_parsed["id"] == 900)
        check("forwarded zone section intact",
              got_parsed["question"]
              == ("example.com", 6, 1)
              and got_parsed["opcode"] == 5)
    client_info = tsig_verify(
        hx("signed_client_update_hex"), SECRET)
    f_info = tsig_verify(hx("forward_resp_hex"), SECRET,
                         prior_mac=client_info["mac"])
    check("relayed response re-signed for client",
          f_info is not None and f_info["mac_ok"]
          and f_info["key"] == "client.key")
    relayed = parse_dns(f_info["unsigned"])
    check("relayed ID restored to client's",
          relayed["id"] == 77 and relayed["rcode"] == 0
          and relayed["opcode"] == 5)
    check("forward dead primary -> SERVFAIL x2 attempts",
          not bv("forward_dead_ok")
          and iv("forward_dead_rcode") == 2
          and iv("forward_dead_attempts") == 2)
    d_info = tsig_verify(hx("forward_dead_resp_hex"), SECRET,
                         prior_mac=client_info["mac"])
    check("SERVFAIL relay signed for client",
          d_info is not None and d_info["mac_ok"]
          and parse_dns(d_info["unsigned"])["rcode"] == 2)
    check("forward wrong zone -> NOTZONE, not forwarded",
          iv("forward_wrong_zone_rcode") == 10
          and iv("forward_wrong_zone_attempts") == 0)

    check("example output",
          example_lines == ["8200", "true", "2",
                            "refresh scheduled", "2000",
                            "true", "true", "5", "1", "0",
                            "2", "24", "-1"],
          repr(example_lines))
    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
