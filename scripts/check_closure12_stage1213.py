#!/usr/bin/env python3
"""Closure batch 12 track E (stages 12-13) checks.

Independent references share no code with the YEV
implementation: HyStart++ (RFC 9406) and BBR gains/BDP
recomputed in Python, DNS responses and IXFR sequences
parsed from the wire with struct (rcode/AA/owner/rdata/
SOA serial sequence), UPDATE prerequisite rcodes from
RFC 2136 section 3.2, and a live two-client QUIC echo
against the batch-12 multi-connection wrapper with gated
sends (openssl-generated CA/leaf; skipped with a printed
note when openssl is absent).
"""
import os
import shutil
import socket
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


def build_run(td, name, source, timeout=120):
    src = ROOT / f".closure12-{name}.yev"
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


# ---- independent DNS wire parser ----

def parse_name(msg, pos):
    labels = []
    jumped = False
    end = None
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
            jumped = True
            pos = pointer
            continue
        labels.append(msg[pos + 1:pos + 1 + length]
                      .decode())
        pos += 1 + length
    return ".".join(labels), end


def parse_dns(hexmsg):
    msg = bytes.fromhex(hexmsg)
    ident, flags, qd, an, ns, ar = struct.unpack(
        ">HHHHHH", msg[:12])
    pos = 12
    question = None
    for _ in range(qd):
        name, pos = parse_name(msg, pos)
        qtype, qclass = struct.unpack(
            ">HH", msg[pos:pos + 4])
        pos += 4
        question = (name, qtype, qclass)
    sections = []
    for count in (an, ns, ar):
        records = []
        for _ in range(count):
            name, pos = parse_name(msg, pos)
            rtype, rclass, ttl, rdlen = struct.unpack(
                ">HHIH", msg[pos:pos + 10])
            pos += 10
            rdata = msg[pos:pos + rdlen]
            pos += rdlen
            records.append((name, rtype, rclass, ttl,
                            rdata))
        sections.append(records)
    return {
        "id": ident, "flags": flags,
        "rcode": flags & 15, "aa": bool(flags & 1024),
        "opcode": (flags >> 11) & 15,
        "question": question, "answers": sections[0],
        "authorities": sections[1],
        "additionals": sections[2],
    }


def soa_serial(rdata):
    # Two names then five u32; names uncompressed here.
    pos = 0
    for _ in range(2):
        while rdata[pos] != 0:
            pos += 1 + rdata[pos]
        pos += 1
    return struct.unpack(">I", rdata[pos:pos + 4])[0]


# ---- independent HyStart++ model (RFC 9406) ----

def hystart_model():
    """Returns (acks_to_exit, final_cwnd, ssthresh) for
    the probe scenario: cwnd 12000, ACKs of 1200 bytes,
    RTT 40ms for round 1 then 60ms."""
    cwnd = 12000
    total = 0
    round_end = cwnd
    round_min = None
    last_min = None
    samples = 0
    in_css = False
    css_rounds = 0
    baseline = None
    credit = 0.0
    acks = 0
    while acks < 10000:
        acks += 1
        rtt = 40 if acks <= 10 else 60
        total += 1200
        round_min = rtt if round_min is None else min(
            round_min, rtt)
        samples += 1
        if samples >= 8 and round_min:
            if not in_css and last_min:
                eta = min(16, max(4, last_min // 8))
                if round_min >= last_min + eta:
                    in_css = True
                    css_rounds = 0
                    baseline = last_min
                    credit = 0.0
            elif in_css:
                eta = min(16, max(4, baseline // 8))
                if round_min < baseline + eta:
                    in_css = False
                    css_rounds = 0
        if in_css:
            credit += 1200 / 4
            growth = int(credit)
            cwnd += growth
            credit -= growth
        else:
            cwnd += 1200
        if total >= round_end:
            if in_css:
                css_rounds += 1
                if css_rounds >= 5:
                    return acks, cwnd, cwnd
            last_min = round_min
            round_min = None
            samples = 0
            round_end = total + cwnd
    raise AssertionError("model never exits")


PROBE = r'''
import "std/quic_closure12.yev";
import "std/dns_authoritative.yev";

fn hex_of(message: &String) -> String {
    return crypto_hex(&crypto_bytes_of(message));
}
fn query(id: Int, name: &String, qtype: Int) -> String {
    var empty: List<DnsRawRecord> = [];
    return dns_build_message(id, 256, name, qtype,
        DNS_CLASS_IN, &empty, &empty, &empty);
}
fn add_op(name: &String, rtype: Int, ttl: Int,
          rdata: &String) -> DnsUpdateOp {
    return DnsUpdateOp {
        kind: DNS_UPDATE_ADD, name: dns12_copy(name),
        rtype: rtype, ttl: ttl, rdata: dns12_copy(rdata)
    };
}
fn update_msg(id: Int, pre: &List<DnsRawRecord>,
              ops: &List<DnsUpdateOp>) -> String {
    return dns_update_build(id, &"example.com", pre, ops);
}

fn main() -> Int {
    // ---- algorithm decision ----
    println(quic12_choose_cc(20, 60, 0, 100000));
    println(quic12_choose_cc(20, 25, 30, 100000));
    println(quic12_choose_cc(60, 70, 0, 300000));
    println(quic12_choose_cc(5, 8, 0, 12000));
    println(quic12_choose_cc(30, 40, 0, 100000));
    println(quic12_algo_name(2));

    // ---- HyStart++ ----
    println(quic12_hystart_eta(16));
    println(quic12_hystart_eta(40));
    println(quic12_hystart_eta(200));
    var hs = quic12_hystart_new(12000);
    var window = 12000;
    var acks = 0;
    var entered_at = 0 - 1;
    var exit_ssthresh = 0 - 1;
    while acks < 10000 && exit_ssthresh < 0 {
        acks = acks + 1;
        let rtt = if acks <= 10 { 40 } else { 60 };
        let result = quic12_hystart_on_ack(&mut hs,
            1200, rtt, window);
        window = result.cwnd;
        if result.action == QUIC12_HS_ACT_ENTER_CSS
            && entered_at < 0 {
            entered_at = acks;
        }
        if result.action
            == QUIC12_HS_ACT_EXIT_SLOW_START {
            exit_ssthresh = result.ssthresh;
        }
    }
    println(entered_at);
    println(acks);
    println(window);
    println(exit_ssthresh);
    println(hs.exited);
    // Falling RTT exits CSS back to slow start.
    var hs2 = quic12_hystart_new(12000);
    var w2 = 12000;
    var n = 0;
    while n < 18 {
        n = n + 1;
        let rtt = if n <= 10 { 40 } else { 60 };
        w2 = quic12_hystart_on_ack(&mut hs2, 1200, rtt,
            w2).cwnd;
    }
    println(hs2.in_css);
    var exit_action = 0;
    n = 0;
    while n < 40 && exit_action == 0 {
        n = n + 1;
        let result = quic12_hystart_on_ack(&mut hs2,
            1200, 41, w2);
        w2 = result.cwnd;
        exit_action = result.action;
    }
    println(exit_action);
    println(hs2.in_css);

    // ---- BBR ----
    var bbr = quic12_bbr_new(1200, 0);
    println(bbr.state);
    println(bbr.cwnd);
    var now = 0;
    var rounds = 0;
    while rounds < 10 {
        now = now + 40;
        quic12_bbr_on_ack(&mut bbr, 12000, 40, 40,
            24000, now);
        rounds = rounds + 1;
        println(bbr.state);
    }
    println(toInt(bbr.bw_bytes_per_ms));
    println(quic12_bbr_bdp(&bbr));
    // Drain: inflight at/below BDP enters PROBE_BW.
    now = now + 40;
    quic12_bbr_on_ack(&mut bbr, 1200, 40, 40, 10000,
        now);
    println(bbr.state);
    println(toInt(bbr.pacing_gain * 100.0));
    println(toInt(quic12_bbr_pacing_rate(&bbr) * 10.0));
    // Gain cycling advances per round.
    var cycle = 0;
    while cycle < 3 {
        now = now + 40;
        quic12_bbr_on_ack(&mut bbr, 24000, 80, 40,
            12000, now);
        cycle = cycle + 1;
        println(toInt(bbr.pacing_gain * 100.0));
    }
    // PROBE_RTT on min-RTT filter expiry.
    now = now + 11000;
    quic12_bbr_on_ack(&mut bbr, 1200, 40, 45, 12000,
        now);
    println(bbr.state);
    println(bbr.cwnd);
    now = now + 250;
    quic12_bbr_on_ack(&mut bbr, 1200, 40, 45, 4800,
        now);
    println(bbr.state);
    // Loss: no shrink; persistent collapses.
    let before_loss = bbr.cwnd;
    println(quic12_bbr_on_loss(&mut bbr, false));
    println(bbr.cwnd == before_loss);
    println(quic12_bbr_on_loss(&mut bbr, true));
    println(bbr.cwnd);

    // ---- unified gate: pacing + ECN + CE ----
    var reno = quic12_cc_new(QUIC12_ALGO_RENO, 1200, 0);
    var gate = quic12_cc_send_gate(&mut reno, 12000, 0);
    println(gate.allowed);
    println(gate.reason);
    println(gate.wait_ms);
    println(gate.mark);
    gate = quic12_cc_send_gate(&mut reno, 4800, 0);
    println(gate.allowed);
    quic12_cc_on_send(&mut reno, 4800, gate.mark, 0);
    gate = quic12_cc_send_gate(&mut reno, 4800, 0);
    println(gate.allowed);
    println(gate.reason);
    println(gate.wait_ms);
    gate = quic12_cc_send_gate(&mut reno, 4800, 200);
    println(gate.allowed);
    // cwnd gate: fill the window.
    quic12_cc_on_send(&mut reno, 7200, gate.mark, 200);
    gate = quic12_cc_send_gate(&mut reno, 1200, 200);
    println(gate.allowed);
    println(gate.reason);
    // Bleaching: ECT sent, counts never move.
    var bleach = quic12_cc_new(QUIC12_ALGO_RENO, 1200,
        0);
    let bgate = quic12_cc_send_gate(&mut bleach, 1200,
        0);
    quic12_cc_on_send(&mut bleach, 1200, bgate.mark, 0);
    let back = quic12_cc_on_ack(&mut bleach, 1200, 1,
        40, 40, 0, 0, 0, 40);
    println(back.ecn_action);
    println(bleach.ecn.state);
    println(quic12_cc_send_gate(&mut bleach, 1200,
        40).mark);
    // CE is one congestion response for CUBIC.
    var cubic = quic12_cc_new(QUIC12_ALGO_CUBIC, 1200,
        0);
    let cgate = quic12_cc_send_gate(&mut cubic, 1200, 0);
    quic12_cc_on_send(&mut cubic, 1200, cgate.mark, 0);
    let cack = quic12_cc_on_ack(&mut cubic, 1200, 1, 40,
        40, 0, 0, 1, 40);
    println(cack.ecn_action);
    println(cack.congestion_responded);
    println(cack.cwnd);
    println(cubic.ecn.state);
    // Second CE inside the same recovery: no response.
    let cack2 = quic12_cc_on_ack(&mut cubic, 1200, 1,
        40, 40, 0, 0, 2, 80);
    println(cack2.congestion_responded);

    // ---- round-robin fairness ----
    var ready: List<Bool> = [false, true, false, true];
    println(quic12_round_robin(&ready, 2));
    println(quic12_round_robin(&ready, 0));
    var none_ready: List<Bool> = [false, false];
    println(quic12_round_robin(&none_ready, 0));

    // ---- authoritative zone ----
    var zone = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        100, 3600);
    dns12_zone_add(&mut zone, &dns_make_record(
        &"example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.example.com")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"example.com", DNS_TYPE_TXT, 300,
        &dns_rdata_txt(&["apex"])));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"alias.example.com", DNS_TYPE_CNAME, 300,
        &dns_rdata_name(&"www.example.com")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"a.b.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.3")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"*.wild.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.4")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"sub.example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.sub.example.com")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"ns1.sub.example.com", DNS_TYPE_A, 3600,
        &dns_rdata_a(&"192.0.2.53")));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(1, &"www.example.com", DNS_TYPE_A), 0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(2, &"nope.example.com", DNS_TYPE_A), 0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(3, &"www.example.com", DNS_TYPE_TXT),
        0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(4, &"b.example.com", DNS_TYPE_TXT), 0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(5, &"x.wild.example.com", DNS_TYPE_A),
        0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(6, &"alias.example.com", DNS_TYPE_A),
        0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(7, &"host.sub.example.com", DNS_TYPE_A),
        0)));
    println(hex_of(&dns12_zone_answer(&zone,
        &query(8, &"other.org", DNS_TYPE_A), 0)));

    // ---- UPDATE applying ----
    var empty_pre: List<DnsRawRecord> = [];
    var ops: List<DnsUpdateOp> = [add_op(
        &"mail.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.2"))];
    var res = dns12_zone_apply_update(&mut zone,
        &update_msg(10, &empty_pre, &ops), false);
    println(res.rcode);
    println(zone.serial);
    // Prerequisite failures (RFC 2136 3.2 rcodes).
    var pre1: List<DnsRawRecord> = [
        dns_update_prereq_rrset_exists(
            &"ghost.example.com", DNS_TYPE_A)];
    println(dns12_zone_apply_update(&mut zone,
        &update_msg(11, &pre1, &ops), true).rcode);
    var pre2: List<DnsRawRecord> = [
        dns_update_prereq_rrset_absent(
            &"www.example.com", DNS_TYPE_A)];
    println(dns12_zone_apply_update(&mut zone,
        &update_msg(12, &pre2, &ops), true).rcode);
    var pre3: List<DnsRawRecord> = [
        dns_update_prereq_name_in_use(
            &"ghost.example.com")];
    println(dns12_zone_apply_update(&mut zone,
        &update_msg(13, &pre3, &ops), true).rcode);
    var pre4: List<DnsRawRecord> = [
        dns_update_prereq_name_not_in_use(
            &"www.example.com")];
    println(dns12_zone_apply_update(&mut zone,
        &update_msg(14, &pre4, &ops), true).rcode);
    var pre5: List<DnsRawRecord> = [
        dns_update_prereq_rr_exists(
            &"www.example.com", DNS_TYPE_A,
            &dns_rdata_a(&"192.0.2.99"))];
    println(dns12_zone_apply_update(&mut zone,
        &update_msg(15, &pre5, &ops), true).rcode);
    println(zone.serial);
    // Value-dependent prerequisite holds: apply.
    var pre6: List<DnsRawRecord> = [
        dns_update_prereq_rr_exists(
            &"www.example.com", DNS_TYPE_A,
            &dns_rdata_a(&"192.0.2.1"))];
    res = dns12_zone_apply_update(&mut zone,
        &update_msg(16, &pre6, &ops), true);
    println(res.rcode);
    println(res.changed);
    println(res.new_serial);
    println(zone.journal.len());
    println(zone.journal[0].added.len());
    println(zone.journal[0].deleted.len());
    // Duplicate add: no change, no serial bump.
    res = dns12_zone_apply_update(&mut zone,
        &update_msg(17, &empty_pre, &ops), true);
    println(res.changed);
    println(zone.serial);
    // TTL-only change bumps serial.
    var ttl_ops: List<DnsUpdateOp> = [add_op(
        &"mail.example.com", DNS_TYPE_A, 600,
        &dns_rdata_a(&"192.0.2.2"))];
    res = dns12_zone_apply_update(&mut zone,
        &update_msg(18, &empty_pre, &ttl_ops), true);
    println(res.changed);
    println(zone.serial);
    println(dns12_zone_lookup(&zone,
        &"mail.example.com", DNS_TYPE_A)[0].ttl);
    // Add then delete a temp record (two deltas).
    var temp_add: List<DnsUpdateOp> = [add_op(
        &"temp.example.com", DNS_TYPE_A, 60,
        &dns_rdata_a(&"192.0.2.9"))];
    dns12_zone_apply_update(&mut zone,
        &update_msg(19, &empty_pre, &temp_add), true);
    var temp_del: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_DELETE_RR,
        name: "temp.example.com", rtype: DNS_TYPE_A,
        ttl: 0, rdata: dns_rdata_a(&"192.0.2.9")
    }];
    dns12_zone_apply_update(&mut zone,
        &update_msg(20, &empty_pre, &temp_del), true);
    println(zone.serial);
    // NOTZONE.
    let other = dns_update_build(21, &"other.org",
        &empty_pre, &ops);
    println(dns12_zone_apply_update(&mut zone, &other,
        true).rcode);
    // CNAME add replaces other data; A add under a
    // CNAME is ignored.
    var cname_ops: List<DnsUpdateOp> = [add_op(
        &"www.example.com", DNS_TYPE_CNAME, 300,
        &dns_rdata_name(&"mail.example.com"))];
    res = dns12_zone_apply_update(&mut zone,
        &update_msg(22, &empty_pre, &cname_ops), true);
    println(res.changed);
    println(dns12_zone_lookup(&zone, &"www.example.com",
        DNS_TYPE_A).len());
    println(dns12_zone_lookup(&zone, &"www.example.com",
        DNS_TYPE_CNAME).len());
    var a_ops: List<DnsUpdateOp> = [add_op(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.77"))];
    res = dns12_zone_apply_update(&mut zone,
        &update_msg(23, &empty_pre, &a_ops), true);
    println(res.changed);
    // Delete-all at apex protects SOA/NS.
    var del_all: List<DnsUpdateOp> = [DnsUpdateOp {
        kind: DNS_UPDATE_DELETE_ALL,
        name: "example.com", rtype: DNS_TYPE_ANY,
        ttl: 0, rdata: ""
    }];
    dns12_zone_apply_update(&mut zone,
        &update_msg(24, &empty_pre, &del_all), true);
    println(dns12_zone_lookup(&zone, &"example.com",
        DNS_TYPE_SOA).len());
    println(dns12_zone_lookup(&zone, &"example.com",
        DNS_TYPE_NS).len());
    println(zone.serial);

    // ---- IXFR serving + applying ----
    // Secondary frozen at serial 100 with the original
    // record set (www A present, no mail/temp).
    var secondary = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        100, 3600);
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.example.com")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"example.com", DNS_TYPE_TXT, 300,
        &dns_rdata_txt(&["apex"])));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"alias.example.com", DNS_TYPE_CNAME, 300,
        &dns_rdata_name(&"www.example.com")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"a.b.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.3")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"*.wild.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.4")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"sub.example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.sub.example.com")));
    dns12_zone_add(&mut secondary, &dns_make_record(
        &"ns1.sub.example.com", DNS_TYPE_A, 3600,
        &dns_rdata_a(&"192.0.2.53")));
    let ixfr_q = dns_ixfr_build_query(30,
        &"example.com", 100);
    let served = dns12_zone_serve_ixfr(&zone, &ixfr_q,
        true);
    println(served.ok);
    println(served.is_axfr);
    println(served.from_serial);
    println(served.to_serial);
    println(served.messages.len());
    var mi = 0;
    while mi < served.messages.len() {
        println(hex_of(&served.messages[mi]));
        mi = mi + 1;
    }
    let caught = dns12_zone_apply_ixfr(&mut secondary,
        &served.messages);
    println(caught.ok);
    println(caught.applied);
    println(secondary.serial);
    println(secondary.records.len()
        == zone.records.len());
    println(dns12_zone_lookup(&secondary,
        &"temp.example.com", DNS_TYPE_A).len());
    println(dns12_zone_lookup(&secondary,
        &"mail.example.com", DNS_TYPE_A).len());
    println(dns12_zone_lookup(&secondary,
        &"www.example.com", DNS_TYPE_CNAME).len());
    println(secondary.journal.len());
    // Up to date: single SOA.
    let ixfr_now = dns_ixfr_build_query(31,
        &"example.com", zone.serial);
    let served_now = dns12_zone_serve_ixfr(&zone,
        &ixfr_now, true);
    println(served_now.is_axfr);
    println(served_now.messages.len());
    let noop = dns12_zone_apply_ixfr(&mut secondary,
        &served_now.messages);
    println(noop.ok);
    println(noop.applied);
    // Unknown old serial: AXFR-style, applies wholesale.
    var fresh = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        1, 3600);
    let ixfr_old = dns_ixfr_build_query(32,
        &"example.com", 1);
    let served_old = dns12_zone_serve_ixfr(&zone,
        &ixfr_old, true);
    println(served_old.is_axfr);
    let wholesale = dns12_zone_apply_ixfr(&mut fresh,
        &served_old.messages);
    println(wholesale.ok);
    println(wholesale.is_axfr);
    println(fresh.serial);
    println(fresh.records.len() == zone.records.len());
    // Gap: delta chain from 100 applied at serial 99
    // is refused and changes nothing.
    var behind = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        99, 3600);
    let gap = dns12_zone_apply_ixfr(&mut behind,
        &served.messages);
    println(gap.ok);
    println(behind.serial);
    // Unauthorized transfer refused.
    println(dns12_zone_serve_ixfr(&zone, &ixfr_q,
        false).rcode);
    // AXFR serving.
    var empty2: List<DnsRawRecord> = [];
    let axfr_q = dns_build_message(33, 0,
        &"example.com", DNS_TYPE_AXFR, DNS_CLASS_IN,
        &empty2, &empty2, &empty2);
    let axfr = dns12_zone_serve_axfr(&zone, &axfr_q,
        true);
    println(axfr.ok);
    println(axfr.is_axfr);
    // Serialize / parse roundtrip.
    let text = dns12_zone_serialize(&zone);
    let parsed_zone = dns12_zone_parse(&text);
    println(parsed_zone.ok);
    println(parsed_zone.zone.serial);
    println(parsed_zone.zone.records.len()
        == zone.records.len());
    println(dns12_zone_lookup(&parsed_zone.zone,
        &"mail.example.com", DNS_TYPE_A).len());
    return 0;
}
'''


def live_probe(port, cert, key, ca):
    return r'''
import "std/quic_closure12.yev";
fn main() -> Int {
''' + f'''
    let cert = {yev_str(cert)};
    let key = {yev_str(key)};
    let ca = {yev_str(ca)};
    let port = {port};
    let server_task = spawn(|| -> Int {{
        var config = quic_server_config(
            &cert, &key, &"yev-test");
        config.timeout_ms = 8000;
        var server = match quic12_multi_listen(
                port, &config, 8, 4,
                QUIC12_ALGO_CUBIC) {{
            Ok(value) => value,
            Err(reason) => {{
                println(reason);
                return 0 - 1;
            }}
        }};
        let deadline = time_ms() + 40000;
        var echoed = 0;
        while time_ms() < deadline && echoed < 2 {{
            quic12_multi_pump(&mut server, 20);
            var slot = quic12_multi_next_readable(
                &mut server);
            if slot >= 0 {{
                let stream_id =
                    quic12_multi_readable_stream(
                        &server, slot);
                if stream_id >= 0 {{
                    let read = quic12_multi_stream_recv(
                        &mut server, slot, stream_id);
                    if read.data.len() > 0 {{
                        let sent =
                            quic12_multi_stream_send(
                                &mut server, slot,
                                stream_id,
                                &("echo:" + read.data),
                                true, time_ms());
                        if sent.sent && sent.mark == 2 {{
                            echoed = echoed + 1;
                        }}
                    }}
                }}
            }}
        }}
        let controllers = server.ccs.len();
        let idle = quic12_multi_idle_slots(&server,
            time_ms(), 60000).len();
        quic12_multi_close(&mut server);
        return echoed * 100 + controllers * 10 + idle;
    }});
    let start = time_ms();
    while time_ms() - start < 800 {{
    }}
    let ca0 = ca.slice(0, ca.len());
    let client0 = spawn(|| -> String {{
        var config = quic_client_config(
            &ca0, &"yev-test");
        config.timeout_ms = 8000;
        var conn = match quic_client_connect(
                &"127.0.0.1", port, &"localhost",
                &config) {{
            Ok(value) => value,
            Err(reason) => {{
                return reason;
            }}
        }};
        let stream_id = quic_stream_open(&mut conn,
            true);
        quic_stream_send(&mut conn, stream_id,
            &"hello-0", true, 5000);
        let read = quic_stream_recv(
            &mut conn, stream_id, 5000);
        quic_close(&mut conn, 0, &"done");
        return read.data;
    }});
    let ca1 = ca.slice(0, ca.len());
    let client1 = spawn(|| -> String {{
        var config = quic_client_config(
            &ca1, &"yev-test");
        config.timeout_ms = 8000;
        var conn = match quic_client_connect(
                &"127.0.0.1", port, &"localhost",
                &config) {{
            Ok(value) => value,
            Err(reason) => {{
                return reason;
            }}
        }};
        let stream_id = quic_stream_open(&mut conn,
            true);
        quic_stream_send(&mut conn, stream_id,
            &"hello-1", true, 5000);
        let read = quic_stream_recv(
            &mut conn, stream_id, 5000);
        quic_close(&mut conn, 0, &"done");
        return read.data;
    }});
    println(client0.join());
    println(client1.join());
    println(server_task.join());
    return 0;
}}
'''


def main():
    if not YEVC.exists():
        print("yevc not built", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(dir=tmp_parent()) as td:
        lines, err = build_run(td, "probe", PROBE)
        if not check("probe builds", lines is not None,
                     err[-2000:]):
            return 1
        it = iter(lines)

        def nxt():
            return next(it)

        # Algorithm decision.
        check("queueing delay -> BBR", int(nxt()) == 2)
        check("2%+ loss -> BBR", int(nxt()) == 2)
        check("large window long path -> CUBIC",
              int(nxt()) == 1)
        check("small window short path -> Reno",
              int(nxt()) == 0)
        check("default -> CUBIC", int(nxt()) == 1)
        check("algo name", nxt() == "bbr")
        # HyStart++ eta clamp (RFC 9406).
        check("eta floor 4ms", int(nxt()) == 4)
        check("eta 40/8=5ms", int(nxt()) == 5)
        check("eta cap 16ms", int(nxt()) == 16)
        entered = int(nxt())
        check("CSS entered at 8th sample of round 2",
              entered == 18)
        acks, cwnd, ssthresh = hystart_model()
        check("slow-start exit ack (Python model)",
              int(nxt()) == acks)
        check("final cwnd (Python model)",
              int(nxt()) == cwnd)
        check("ssthresh == cwnd at exit",
              int(nxt()) == ssthresh)
        check("hystart exited", nxt() == "true")
        check("in CSS after rise", nxt() == "true")
        check("CSS exit action on falling RTT",
              int(nxt()) == 2)
        check("back in slow start", nxt() == "false")
        # BBR.
        check("bbr starts STARTUP", int(nxt()) == 0)
        check("bbr initial window", int(nxt()) == 12000)
        states = [int(nxt()) for _ in range(10)]
        check("bbr STARTUP then DRAIN after full pipe",
              states[0] == 0 and states[6] == 1
              and states[-1] == 1,
              str(states))
        check("bbr bw estimate 300 B/ms",
              int(nxt()) == 300)
        check("bbr BDP = bw*min_rtt", int(nxt()) == 12000)
        check("drain -> PROBE_BW", int(nxt()) == 2)
        check("probe_bw first gain 1.25",
              int(nxt()) == 125)
        check("pacing rate 1.25*300",
              int(nxt()) == 3750)
        gains = [int(nxt()) for _ in range(3)]
        check("gain cycle 0.75,1,1", gains == [75, 100, 100],
              str(gains))
        check("min-rtt expiry -> PROBE_RTT",
              int(nxt()) == 3)
        check("probe_rtt cwnd = 4 datagrams",
              int(nxt()) == 4800)
        check("probe_rtt -> PROBE_BW", int(nxt()) == 2)
        check("bbr loss no response", nxt() == "false")
        check("bbr cwnd unchanged on loss",
              nxt() == "true")
        check("bbr persistent response", nxt() == "true")
        check("bbr persistent collapse", int(nxt()) == 4800)
        # Pacing/ECN gate.
        check("oversized first send not allowed",
              nxt() == "false")
        check("reason pacing", int(nxt()) == 2)
        rate = 1.25 * 12000 / 333
        import math
        check("pacing wait (Python token bucket)",
              int(nxt()) == math.ceil(7200 / rate))
        check("mark ECT(0)", int(nxt()) == 2)
        check("burst send allowed", nxt() == "true")
        check("second burst blocked", nxt() == "false")
        check("reason pacing again", int(nxt()) == 2)
        check("pacing wait 2", int(nxt())
              == math.ceil(4800 / rate))
        check("refill allows send", nxt() == "true")
        check("cwnd-full blocked", nxt() == "false")
        check("reason cwnd", int(nxt()) == 1)
        check("bleaching action", int(nxt()) == 3)
        check("bleached state failed", int(nxt()) == 3)
        check("mark stops after bleaching",
              int(nxt()) == 0)
        check("CE action congestion", int(nxt()) == 1)
        check("CE responded", nxt() == "true")
        # CUBIC beta 0.7 of 12000 = 8400, then friendly
        # growth toward 8490 by (90*1200)/8400 = 12.
        check("cubic cwnd after CE", int(nxt()) == 8412)
        check("ecn capable after CE counts",
              int(nxt()) == 2)
        check("second CE same recovery no response",
              nxt() == "false")
        # Round robin.
        check("rr from cursor 2", int(nxt()) == 3)
        check("rr from cursor 0", int(nxt()) == 1)
        check("rr none ready", int(nxt()) == -1)
        # Authoritative answers, parsed from the wire.
        ans = parse_dns(nxt())
        check("www A rcode/AA", ans["rcode"] == 0
              and ans["aa"])
        check("www A rdata",
              ans["answers"][0][4] == bytes([192, 0, 2, 1]))
        ans = parse_dns(nxt())
        check("NXDOMAIN with SOA authority",
              ans["rcode"] == 3 and ans["aa"]
              and ans["authorities"][0][1] == 6)
        ans = parse_dns(nxt())
        check("NODATA", ans["rcode"] == 0
              and not ans["answers"]
              and ans["authorities"][0][1] == 6)
        ans = parse_dns(nxt())
        check("empty non-terminal is NODATA",
              ans["rcode"] == 0 and not ans["answers"])
        ans = parse_dns(nxt())
        check("wildcard synthesized owner",
              ans["answers"][0][0] == "x.wild.example.com"
              and ans["answers"][0][4]
              == bytes([192, 0, 2, 4]))
        ans = parse_dns(nxt())
        check("CNAME chase answers CNAME + A",
              [r[1] for r in ans["answers"]] == [5, 1])
        ans = parse_dns(nxt())
        check("delegation referral + glue",
              not ans["aa"] and not ans["answers"]
              and ans["authorities"][0][1] == 2
              and ans["additionals"][0][4]
              == bytes([192, 0, 2, 53]))
        ans = parse_dns(nxt())
        check("outside zone REFUSED", ans["rcode"] == 5
              and not ans["aa"])
        # UPDATE applying.
        check("unauthorized UPDATE REFUSED",
              int(nxt()) == 5)
        check("serial unchanged", int(nxt()) == 100)
        check("prereq rrset-exists fail NXRRSET",
              int(nxt()) == 8)
        check("prereq rrset-absent fail YXRRSET",
              int(nxt()) == 7)
        check("prereq name-in-use fail NXDOMAIN",
              int(nxt()) == 3)
        check("prereq name-not-in-use fail YXDOMAIN",
              int(nxt()) == 6)
        check("prereq value-dependent fail NXRRSET",
              int(nxt()) == 8)
        check("serial still unchanged", int(nxt()) == 100)
        check("update applied rcode", int(nxt()) == 0)
        check("update changed", nxt() == "true")
        check("serial bumped", int(nxt()) == 101)
        check("journal entry", int(nxt()) == 1)
        check("journal added 1", int(nxt()) == 1)
        check("journal deleted 0", int(nxt()) == 0)
        check("duplicate add no change", nxt() == "false")
        check("duplicate add no bump", int(nxt()) == 101)
        check("TTL change counts", nxt() == "true")
        check("TTL change bumps", int(nxt()) == 102)
        check("TTL updated", int(nxt()) == 600)
        check("serial after temp add+delete",
              int(nxt()) == 104)
        check("NOTZONE", int(nxt()) == 10)
        check("CNAME add changed", nxt() == "true")
        check("CNAME replaced A", int(nxt()) == 0)
        check("CNAME present", int(nxt()) == 1)
        check("A add under CNAME ignored",
              nxt() == "false")
        check("apex SOA survives delete-all",
              int(nxt()) == 1)
        check("apex NS survives delete-all",
              int(nxt()) == 1)
        final_serial = int(nxt())
        check("final serial", final_serial == 106)
        # IXFR serving + applying.
        check("ixfr served ok", nxt() == "true")
        check("ixfr delta not axfr", nxt() == "false")
        check("ixfr from serial", int(nxt()) == 100)
        check("ixfr to serial", int(nxt()) == final_serial)
        message_count = int(nxt())
        serials = []
        for _ in range(message_count):
            msg = parse_dns(nxt())
            check("ixfr message AA/opcode",
                  msg["aa"] and msg["opcode"] == 0)
            for record in msg["answers"]:
                if record[1] == 6:
                    serials.append(soa_serial(record[4]))
        check("ixfr SOA sequence brackets deltas",
              serials == [106, 100, 101, 101, 102, 102,
                          103, 103, 104, 104, 105, 105,
                          106, 106],
              str(serials))
        check("ixfr apply ok", nxt() == "true")
        check("ixfr applied", nxt() == "true")
        check("secondary serial caught up",
              int(nxt()) == final_serial)
        check("secondary record count matches",
              nxt() == "true")
        check("temp not resurrected", int(nxt()) == 0)
        check("mail present on secondary", int(nxt()) == 1)
        check("www CNAME on secondary", int(nxt()) == 1)
        check("secondary journal has deltas",
              int(nxt()) == 6)
        check("up-to-date not axfr", nxt() == "false")
        check("up-to-date single message", int(nxt()) == 1)
        check("up-to-date apply ok", nxt() == "true")
        check("up-to-date no change", nxt() == "false")
        check("unknown serial axfr-style", nxt() == "true")
        check("wholesale apply ok", nxt() == "true")
        check("wholesale is axfr", nxt() == "true")
        check("wholesale serial", int(nxt()) == final_serial)
        check("wholesale records match", nxt() == "true")
        check("gap delta refused", nxt() == "false")
        check("gap leaves serial", int(nxt()) == 99)
        check("unauthorized ixfr REFUSED", int(nxt()) == 5)
        check("axfr served ok", nxt() == "true")
        check("axfr is axfr", nxt() == "true")
        check("zone parse ok", nxt() == "true")
        check("zone roundtrip serial",
              int(nxt()) == final_serial)
        check("zone roundtrip records", nxt() == "true")
        check("zone roundtrip lookup", int(nxt()) == 1)

        # ---- live multi-connection QUIC ----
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
        if cert:
            lines, err = build_run(
                td, "live",
                live_probe(free_port(), cert, key, ca),
                timeout=120)
            if check("live probe builds",
                     lines is not None, err[-2000:]):
                check("multi QUIC client 1 echo",
                      lines[0] == "echo:hello-0")
                check("multi QUIC client 2 echo",
                      lines[1] == "echo:hello-1")
                # echoed*100 + controllers*10 + idle
                check("gated echoes, 2 controllers, "
                      "0 idle", lines[2] == "220",
                      lines[2] if len(lines) > 2 else "")

        # ---- outside-developer example ----
        example = ROOT / "examples" / "stage1213_closure12.yev"
        out = Path(td) / "example"
        built = subprocess.run(
            [str(YEVC), "build", str(example), "-o",
             str(out)], capture_output=True, text=True,
            timeout=300)
        if check("example builds", built.returncode == 0,
                 built.stderr[-2000:]):
            ran = subprocess.run([str(out)],
                                 capture_output=True,
                                 text=True, timeout=60)
            lines = ran.stdout.strip().splitlines()
            check("example decision + CSS entry",
                  lines[0] == "bbr" and lines[2] == "1"
                  and lines[3] == "true", str(lines))
            check("example ixfr catch-up",
                  lines[-4:] == ["false", "true", "101",
                                 "1"], str(lines))
    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
