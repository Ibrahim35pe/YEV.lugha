#!/usr/bin/env python3
# Closure batch 26 track D checks (stage 13).
# Independent Python oracles: RFC 3962 string-to-key
# vectors, AES (openssl) + RFC 3961 n-fold/DK + CBC-CS3
# implemented here, DER parsing, a pure-Python Ed448
# verifier, RFC 9002 threshold arithmetic. Live ECN is
# exercised on loopback UDP sockets. Asserts no new std
# units (118). Sequential; scratch under target/check-tmp.
import hashlib
import hmac as hmac_mod
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target/release/yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


# ---- Kerberos oracle (RFC 3961/3962) ----

def nfold(inp, nbytes):
    lcm = math.lcm(len(inp), nbytes)
    s = b""
    for i in range(lcm // len(inp)):
        r = (13 * i) % (len(inp) * 8)
        val = int.from_bytes(inp, "big")
        bits = len(inp) * 8
        if r:
            val = ((val >> r) | (val << (bits - r))) % (1 << bits)
        s += val.to_bytes(len(inp), "big")
    acc = 0
    for i in range(0, lcm, nbytes):
        acc += int.from_bytes(s[i:i + nbytes], "big")
        while acc >> (nbytes * 8):
            acc = (acc & ((1 << (nbytes * 8)) - 1)) + (acc >> (nbytes * 8))
    return acc.to_bytes(nbytes, "big")


def aes_ecb(key, data, dec=False):
    cmd = ["openssl", "enc", f"-aes-{len(key) * 8}-ecb",
           "-K", key.hex(), "-nopad"] + (["-d"] if dec else [])
    return subprocess.run(cmd, input=data,
                          capture_output=True).stdout


def dk(key, constant):
    out, cur = b"", nfold(constant, 16)
    while len(out) < len(key):
        cur = aes_ecb(key, cur)
        out += cur
    return out[:len(key)]


def derive(key, usage, kind):
    return dk(key, usage.to_bytes(4, "big") + bytes([kind]))


def cts_encrypt(key, plain):
    n = len(plain)
    blocks = (n + 15) // 16
    padded = plain + b"\0" * (blocks * 16 - n)
    cipher, prev = [], b"\0" * 16
    for i in range(blocks):
        block = bytes(a ^ b for a, b in
                      zip(padded[i * 16:(i + 1) * 16], prev))
        enc = aes_ecb(key, block)
        cipher.append(enc)
        prev = enc
    if blocks == 1:
        return cipher[0][:n]
    tail = n - (blocks - 1) * 16
    return b"".join(cipher[:-2]) + cipher[-1] + cipher[-2][:tail]


def cts_decrypt(key, cipher):
    n = len(cipher)
    blocks = (n + 15) // 16
    if blocks == 1:
        return aes_ecb(key, cipher, True)[:n]
    tail = n - (blocks - 1) * 16
    last_full = cipher[(blocks - 2) * 16:(blocks - 1) * 16]
    tail_part = cipher[(blocks - 1) * 16:]
    dec_last = aes_ecb(key, last_full, True)
    prev_block = tail_part + dec_last[tail:]
    blocks_list = [cipher[i * 16:(i + 1) * 16]
                   for i in range(blocks - 2)]
    blocks_list += [prev_block, last_full]
    out, prev = b"", b"\0" * 16
    for block in blocks_list:
        dec = aes_ecb(key, block, True)
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = block
    return out[:n]


def krb_encrypt(key, usage, plain, confounder):
    ke, ki = derive(key, usage, 0xAA), derive(key, usage, 0x55)
    body = confounder + plain
    mac = hmac_mod.new(ki, body, hashlib.sha1).digest()[:12]
    return cts_encrypt(ke, body) + mac


def krb_decrypt(key, usage, cipher):
    ke, ki = derive(key, usage, 0xAA), derive(key, usage, 0x55)
    body, mac = cipher[:-12], cipher[-12:]
    plain = cts_decrypt(ke, body)
    expect = hmac_mod.new(ki, plain, hashlib.sha1).digest()[:12]
    assert hmac_mod.compare_digest(mac, expect), "mac mismatch"
    return plain[16:]


def string_to_key(etype, password, salt, iterations):
    key_len = 16 if etype == 17 else 32
    t = hashlib.pbkdf2_hmac("sha1", password, salt,
                            iterations, key_len)
    return dk(t, b"kerberos")


# ---- DER oracle ----

def der_len(n):
    if n < 128:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([128 + len(b)]) + b


def tlv(tag, content):
    return bytes([tag]) + der_len(len(content)) + content


def ctx(n, content):
    return tlv(0xA0 + n, content)


def seq(content):
    return tlv(0x30, content)


def der_int(v):
    if v == 0:
        b = b"\0"
    else:
        b = v.to_bytes((v.bit_length() + 8) // 8, "big")
        if b[0] >= 128:
            b = b"\0" + b
        while len(b) > 1 and b[0] == 0 and b[1] < 128:
            b = b[1:]
    return tlv(2, b)


def read_tlv(data, at=0):
    tag = data[at]
    pos = at + 1
    first = data[pos]
    pos += 1
    if first < 128:
        length = first
    else:
        count = first & 127
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    return tag, data[pos:pos + length], pos + length


def ctx_field(body, n):
    pos = 0
    while pos < len(body):
        tag, content, nxt = read_tlv(body, pos)
        if tag == 0xA0 + n:
            return content
        pos = nxt
    return None


def field_int(body, n):
    inner = ctx_field(body, n)
    tag, content, _ = read_tlv(inner)
    return int.from_bytes(content, "big", signed=True)


# ---- Ed448 verifier (RFC 8032 5.2, pure Python) ----

def ed448_verify(pub, msg, sig):
    p = 2 ** 448 - 2 ** 224 - 1
    d = -39081 % p
    ell = 2 ** 446 - 13818066809895115352007386748515426880336692474882178609894547503885

    def decode_point(data):
        y = int.from_bytes(data, "little") & ((1 << 447) - 1)
        sign = (data[56] >> 7) & 1
        # x^2 + y^2 = 1 + d x^2 y^2 (d = -39081), so
        # x^2 = (1 - y^2) / (1 - d y^2)
        u = (1 - y * y) % p
        v = (1 - d * y * y) % p
        x = pow(u * pow(v, p - 2, p) % p, (p + 1) // 4, p)
        if (x * x - u * pow(v, p - 2, p)) % p != 0:
            # try x * sqrt(-1)
            x = x * pow(p - 1, (p - 1) // 4, p) % p
        if (x * x - u * pow(v, p - 2, p)) % p != 0:
            return None
        if x & 1 != sign:
            x = p - x
        return x, y

    def add(p1, p2):
        x1, y1 = p1
        x2, y2 = p2
        t = d * x1 * x2 * y1 * y2 % p
        x3 = (x1 * y2 + x2 * y1) * pow(1 + t, p - 2, p) % p
        y3 = (y1 * y2 - x1 * x2) * pow(1 - t, p - 2, p) % p
        return x3, y3

    def mul(point, scalar):
        result = (0, 1)
        addend = point
        while scalar:
            if scalar & 1:
                result = add(result, addend)
            addend = add(addend, addend)
            scalar >>= 1
        return result

    if len(pub) != 57 or len(sig) != 114:
        return False
    a_point = decode_point(pub)
    r_point = decode_point(sig[:57])
    if a_point is None or r_point is None:
        return False
    s_val = int.from_bytes(sig[57:], "little")
    if s_val >= ell:
        return False
    # Base point: y = 19, x even? RFC 8032 B_y = 19... use
    # known base point coordinates via decode of encoding.
    base_enc = bytes.fromhex(
        "14fa30f25b790898adc8d74e2c13bdfdc4397ce61cffd33ad7c2a0051"
        "e9c78874098a36c7373ea4b62c7c9563720768824bcb66e71463f6900")
    base = decode_point(base_enc)
    dom = b"SigEd448" + b"\x00\x00"
    h = int.from_bytes(
        hashlib.shake_256(dom + sig[:57] + pub + msg).digest(114),
        "little")
    left = mul(base, s_val)
    right = add(r_point, mul(a_point, h))
    return left == right


YEV_PROGRAM = r'''
import "../../std/dns_signing14.yev";
import "../../std/dns_closure11.yev";
import "../../std/quic_ecn13.yev";

fn seed_bytes(n: Int, start: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out += byte_string((start + i) & 255);
        i = i + 1;
    }
    return out;
}
fn hex(s: &String) -> String { return dns_hex(s); }

fn main() -> Int {
    // Ed448 key + RRSIG.
    let key = dns26_ed448_key_from_seed(
        &"example.com", &seed_bytes(57, 3), true, 3600);
    println("ed448_ok=" + to_string(key.ok));
    println("ed448_alg=" + to_string(key.algorithm));
    println("ed448_pub=" + hex(&key.public_key));
    println("ed448_tag=" + to_string(key.key_tag));
    var rrset: List<DnsRawRecord> = [];
    rrset.push(dns_make_record(&"www.example.com",
        DNS_TYPE_A, 3600, &dns_rdata_a(&"192.0.2.1")));
    let rrsig = dns14_rrsig_sign(&rrset, &key,
                                 1700000000, 1700604800);
    println("rrsig_rdata=" + hex(&rrsig.rdata));
    println("rrsig_verify=" + to_string(
        dns26_rrsig_verify(&rrset, &rrsig, &key)));
    let revoked = dns14_key_revoked(&key);
    println("revoked_alg_byte=" + to_string(
        revoked.dnskey.rdata.byte_at(3)));
    let ds = dns14_ds_record(&key, 2, 3600);
    println("ds_len=" + to_string(ds.rdata.len()));

    // Kerberos crypto.
    let k17 = krb26_string_to_key(17, &"password",
        &"ATHENA.MIT.EDUraeburn", 1);
    println("stk17=" + hex(&k17.key));
    let k17b = krb26_string_to_key(17, &"password",
        &"ATHENA.MIT.EDUraeburn", 1200);
    println("stk17_1200=" + hex(&k17b.key));
    let k18 = krb26_string_to_key(18, &"password",
        &"ATHENA.MIT.EDUraeburn", 1);
    println("stk18=" + hex(&k18.key));
    let base_key = Krb26Key { etype: 18,
        key: seed_bytes(32, 40) };
    let cipher = krb26_encrypt(&base_key, 11,
        &"authenticator-plaintext-for-oracle-check!!",
        &seed_bytes(16, 7));
    println("krb_cipher=" + hex(&cipher));
    println("krb_roundtrip=" + krb26_decrypt(&base_key,
        11, &cipher));
    var tampered = cipher.slice(0, 20)
        + byte_string(cipher.byte_at(20) ^ 1)
        + cipher.slice(21, cipher.len());
    println("krb_tamper_len=" + to_string(
        krb26_decrypt(&base_key, 11, &tampered).len()));
    println("krb_checksum=" + hex(&krb26_checksum(
        &base_key, 25, &"message")));

    // AS-REQ with PA-ENC-TIMESTAMP.
    let cname: List<String> = ["alice"];
    var padata: List<Krb26PaData> = [];
    padata.push(Krb26PaData {
        pa_type: KRB26_PA_ENC_TIMESTAMP,
        value: krb26_pa_enc_timestamp(&k18, 1700000000,
            5, &seed_bytes(16, 9)) });
    let etypes: List<Int> = [18, 17];
    let as_req = krb26_as_req(&cname, &"EXAMPLE.COM",
        1700036000, 424242, &etypes, &padata);
    println("as_req=" + hex(&as_req));

    // AS-REP minted by the Python oracle, embedded hex.
    var as_rep = "";
    match hex_decode(&"__AS_REP_HEX__") {
        Some(bytes) => { as_rep = bytes; },
        None => {}
    };
    let as_key = krb26_string_to_key(18, &"password",
        &"ATHENA.MIT.EDUraeburn", 1);
    let cred_from_as = krb26_parse_kdc_rep(&as_rep,
        &as_key, 11, 424242);
    println("as_rep_ok=" + to_string(cred_from_as.ok));
    println("as_rep_client=" + cred_from_as.cname[0]);
    println("as_rep_session=" + hex(
        &cred_from_as.session.key));
    println("as_rep_sname=" + cred_from_as.sname[0]
        + "/" + cred_from_as.sname[1]);
    var krb_error = "";
    match hex_decode(&"__KRB_ERROR_HEX__") {
        Some(bytes) => { krb_error = bytes; },
        None => {}
    };
    let parsed_error = krb26_parse_error(&krb_error);
    println("krb_error_code=" + to_string(
        parsed_error.error_code));
    let info2 = krb26_etype_info2(&parsed_error.padata,
                                  18);
    println("etype_info2_salt=" + info2.salt);
    println("etype_info2_iter=" + to_string(
        info2.iterations));

    // AP exchange + GSS + GSS-TSIG.
    let session = Krb26Key { etype: 18,
        key: seed_bytes(32, 40) };
    let service_key = Krb26Key { etype: 18,
        key: seed_bytes(32, 90) };
    let now = 1700000000;
    let sname: List<String> = ["dns", "ns1.example.com"];
    let enc_part = krb26_enc_ticket_part_der(0, &session,
        &"EXAMPLE.COM", &cname, now, now, now + 36000,
        now + 86400);
    let ticket = krb26_build_ticket(&"EXAMPLE.COM",
        &sname, &service_key, 1, &enc_part,
        &seed_bytes(16, 7));
    println("ticket=" + hex(&ticket));
    let cred = Krb26Cred {
        ok: true, error: "", crealm: "EXAMPLE.COM",
        cname: ["alice"], srealm: "EXAMPLE.COM",
        sname: ["dns", "ns1.example.com"],
        session: Krb26Key { etype: 18,
            key: seed_bytes(32, 40) },
        ticket_raw: ticket, flags: 0, authtime: now,
        starttime: now, endtime: now + 36000,
        renew_till: now + 86400, nonce: 42 };
    let no_subkey = Krb26Key { etype: 0, key: "" };
    let ap_req = krb26_ap_req(&cred, 11, now, 123,
        &seed_bytes(16, 21), true, &no_subkey, 7, 46);
    println("ap_req=" + hex(&ap_req));
    var replay: List<String> = [];
    let verified = krb26_ap_verify(&ap_req, &service_key,
        11, now, 300, &mut replay);
    println("ap_ok=" + to_string(verified.ok));
    println("ap_gss_flags=" + to_string(
        verified.gss_flags));
    let verified2 = krb26_ap_verify(&ap_req, &service_key,
        11, now, 300, &mut replay);
    println("ap_replay_ok=" + to_string(verified2.ok));
    let ap_rep = krb26_ap_rep(&session, now, 123,
        &no_subkey, 8, &seed_bytes(16, 33));
    let parsed_rep = krb26_parse_ap_rep(&ap_rep, &session);
    println("ap_rep_ok=" + to_string(parsed_rep.ok)
        + " seq=" + to_string(parsed_rep.seq_number));
    let tgs_req = krb26_tgs_req(&cred, &sname,
        now + 36000, 777, &etypes, now, 9,
        &seed_bytes(16, 51));
    println("tgs_req=" + hex(&tgs_req));
    let mic = krb26_gss_mic(&session, true, 3,
                            &"hello gss");
    println("gss_mic=" + hex(&mic));
    println("gss_mic_verify=" + to_string(
        krb26_gss_verify_mic(&session, &mic,
            &"hello gss", false).ok));
    let wrapped = krb26_gss_wrap(&session, true, 4,
        &"secret data here", true, &seed_bytes(16, 61));
    println("gss_wrap=" + hex(&wrapped));
    let unwrapped = krb26_gss_unwrap(&session, &wrapped,
                                     false);
    println("gss_unwrap=" + unwrapped.data);
    let wrapped_plain = krb26_gss_wrap(&session, false,
        5, &"plain data", false, &"");
    let unwrapped_plain = krb26_gss_unwrap(&session,
        &wrapped_plain, true);
    println("gss_unwrap_plain=" + unwrapped_plain.data);
    var update = dns_u16be(4661) + dns_u16be(1024)
        + dns_u16be(1) + dns_u16be(0) + dns_u16be(0)
        + dns_u16be(0)
        + dns_encode_name(&"example.com")
        + dns_u16be(6) + dns_u16be(DNS_CLASS_IN);
    let signed = krb26_gss_tsig_sign(&update,
        &"key.example.com", &session, true, 1, now,
        300, &"");
    println("gss_tsig=" + hex(&signed));
    println("gss_tsig_verify=" + to_string(
        krb26_gss_tsig_verify(&signed,
            &"key.example.com", &session, false, now,
            &"").ok));

    // QUIC live loss/CC adoption.
    let params = quic_default_transport_params();
    var conn = quic_new_conn(0 - 1, false, &params,
                             1200, 10000);
    conn.rtt.smoothed_ms = 100;
    conn.rtt.rttvar_ms = 50;
    conn.rtt.latest_ms = 100;
    conn.rtt.has_sample = true;
    conn.cc.cwnd = 100000;
    conn.cc.ssthresh = 100000;
    // Sent long ago, acked beyond: persistent span.
    var pn = 0;
    while pn < 6 {
        conn.spaces[2].sent.push(QuicSentPacket {
            pn: pn, sent_ms: pn * 1000, size: 1200,
            ack_eliciting: true, crypto_offset: 0 - 1,
            crypto_len: 0, stream_id: 0 - 1,
            stream_offset: 0, stream_len: 0,
            stream_fin: false });
        pn = pn + 1;
    }
    conn.spaces[2].largest_acked = 10;
    conn.spaces[2].next_pn = 11;
    conn.cc.bytes_in_flight = 7200;
    println("loss_deadline=" + to_string(
        quic_loss_deadline(&conn)));
    let lost = quic_detect_loss(&mut conn, 2);
    println("detect_loss=" + to_string(lost));
    println("cwnd_after_persistent=" + to_string(
        conn.cc.cwnd));
    println("recovery_set=" + to_string(
        conn.cc.recovery_start_ms >= 0));
    // A second loss for packets sent before recovery
    // must not halve again.
    let cwnd_before = conn.cc.cwnd;
    conn.spaces[2].sent.push(QuicSentPacket {
        pn: 6, sent_ms: 100, size: 1200,
        ack_eliciting: true, crypto_offset: 0 - 1,
        crypto_len: 0, stream_id: 0 - 1,
        stream_offset: 0, stream_len: 0,
        stream_fin: false });
    quic_detect_loss(&mut conn, 2);
    println("cwnd_no_second_halve=" + to_string(
        conn.cc.cwnd == cwnd_before));
    // CE increase via ACK_ECN triggers one response for
    // a packet sent after recovery started.
    conn.cc.recovery_start_ms = 0 - 1;
    conn.cc.cwnd = 100000;
    conn.spaces[2].sent.push(QuicSentPacket {
        pn: 11, sent_ms: time_ms(), size: 0,
        ack_eliciting: true, crypto_offset: 0 - 1,
        crypto_len: 0, stream_id: 0 - 1,
        stream_offset: 0, stream_len: 0,
        stream_fin: false });
    conn.spaces[2].next_pn = 12;
    var ack = quic_frame(QUIC_FRAME_ACK_ECN);
    ack.ack_largest = 11;
    ack.ack_ranges = [11, 12];
    ack.has_ecn = true;
    ack.ecn0 = 5;
    ack.ecn1 = 0;
    ack.ecn_ce = 2;
    let ack_problem = quic_process_ack(&mut conn, 2,
                                       &ack);
    println("ack_problem_len=" + to_string(
        ack_problem.len()));
    println("cwnd_after_ce=" + to_string(conn.cc.cwnd));
    // Received ECN counts land in the ACK frame.
    conn.spaces[2].largest_recv = 3;
    conn.spaces[2].recv_ranges = [0, 4];
    conn.ecn_recv_counts[6] = 7;
    conn.ecn_recv_counts[8] = 1;
    let out_ack = quic_ack_frame(&conn, 2);
    println("ack_frame_kind=" + to_string(out_ack.kind));
    println("ack_frame_ecn0=" + to_string(out_ack.ecn0));
    println("ack_frame_ce=" + to_string(out_ack.ecn_ce));

    // Live ECN on loopback.
    let receiver = udp_bind(0);
    let sender = udp_bind(0);
    println("udp_bind_ok=" + to_string(
        receiver >= 0 && sender >= 0));
    let port = udp_local_port(receiver);
    println("recv_enable=" + to_string(
        quic26_ecn_recv_enable(receiver)));
    println("mark_ok=" + to_string(
        quic26_ecn_mark_socket(sender, 46,
                               QUIC13_ECN_ECT1)));
    println("socket_mark=" + to_string(
        quic26_ecn_socket_mark(sender)));
    println("socket_dscp=" + to_string(
        quic26_ecn_socket_dscp(sender)));
    println("mark_ce_refused=" + to_string(
        !quic26_ecn_mark_socket(sender, 0,
                                QUIC13_ECN_CE)));
    udp_set_timeout(receiver, 3000);
    let connected = udp_connect(sender, &"127.0.0.1",
                                port);
    let sent = connected && udp_send(sender, &"ping");
    let got = quic26_ecn_recv(receiver);
    println("ecn_sent=" + to_string(sent));
    println("ecn_data=" + got.data);
    println("ecn_received=" + to_string(got.ecn));
    udp_close(sender);
    udp_close(receiver);
    return 0;
}
'''


def main():
    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)
    if not YEVC.exists():
        check("yevc built", False, str(YEVC))
        return 1
    # Mint an AS-REP and a KRB-ERROR with the oracle.
    def principal(name_type, components):
        names = b"".join(tlv(27, c.encode())
                         for c in components)
        return seq(ctx(0, der_int(name_type))
                   + ctx(1, seq(names)))

    def enc_data(etype, cipher):
        return seq(ctx(0, der_int(etype))
                   + ctx(2, tlv(4, cipher)))

    def gen_time(epoch):
        import datetime
        text = datetime.datetime.utcfromtimestamp(
            epoch).strftime("%Y%m%d%H%M%SZ")
        return tlv(24, text.encode())

    now = 1700000000
    session_key = bytes((40 + i) & 255 for i in range(32))
    service_key = bytes((90 + i) & 255 for i in range(32))
    enc_ticket = tlv(0x63, seq(
        ctx(0, tlv(3, b"\x00\x00\x00\x00\x00"))
        + ctx(1, seq(ctx(0, der_int(18))
                     + ctx(1, tlv(4, session_key))))
        + ctx(2, tlv(27, b"EXAMPLE.COM"))
        + ctx(3, principal(1, ["alice"]))
        + ctx(4, seq(ctx(0, der_int(0))
                     + ctx(1, tlv(4, b""))))
        + ctx(5, gen_time(now))
        + ctx(7, gen_time(now + 36000))))
    ticket_cipher = krb_encrypt(
        service_key, 2, enc_ticket,
        bytes((7 + i) & 255 for i in range(16)))
    ticket = tlv(0x61, seq(
        ctx(0, der_int(5))
        + ctx(1, tlv(27, b"EXAMPLE.COM"))
        + ctx(2, principal(2, ["krbtgt", "EXAMPLE.COM"]))
        + ctx(3, enc_data(18, ticket_cipher))))
    enc_rep = tlv(0x79, seq(
        ctx(0, seq(ctx(0, der_int(18))
                   + ctx(1, tlv(4, session_key))))
        + ctx(2, der_int(424242))
        + ctx(4, tlv(3, b"\x00\x00\x00\x00\x00"))
        + ctx(5, gen_time(now))
        + ctx(7, gen_time(now + 36000))
        + ctx(9, tlv(27, b"EXAMPLE.COM"))
        + ctx(10, principal(2, ["krbtgt",
                                "EXAMPLE.COM"]))))
    client_key = string_to_key(
        18, b"password", b"ATHENA.MIT.EDUraeburn", 1)
    rep_cipher = krb_encrypt(
        client_key, 3, enc_rep,
        bytes((11 + i) & 255 for i in range(16)))
    as_rep = tlv(0x6B, seq(
        ctx(0, der_int(5)) + ctx(1, der_int(11))
        + ctx(3, tlv(27, b"EXAMPLE.COM"))
        + ctx(4, principal(1, ["alice"]))
        + ctx(5, ticket)
        + ctx(6, enc_data(18, rep_cipher))))
    etype_info2 = seq(seq(
        ctx(0, der_int(18))
        + ctx(1, tlv(27, b"EXAMPLE.COMalice"))
        + ctx(2, tlv(4, (4096).to_bytes(4, "big")))))
    pa_seq = seq(seq(ctx(1, der_int(19))
                     + ctx(2, tlv(4, etype_info2))))
    krb_error = tlv(0x7E, seq(
        ctx(0, der_int(5)) + ctx(1, der_int(30))
        + ctx(4, gen_time(now)) + ctx(5, der_int(0))
        + ctx(6, der_int(25))
        + ctx(9, tlv(27, b"EXAMPLE.COM"))
        + ctx(10, principal(2, ["krbtgt",
                                "EXAMPLE.COM"]))
        + ctx(11, tlv(26, b"preauth required"))
        + ctx(12, tlv(4, pa_seq))))
    program = YEV_PROGRAM.replace(
        "__AS_REP_HEX__", as_rep.hex()).replace(
        "__KRB_ERROR_HEX__", krb_error.hex())
    scratch = ROOT / "target/check-tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    prog = scratch / "closure26_d_check.yev"
    prog.write_text(program)
    run = subprocess.run([str(YEVC), "run", str(prog)],
                         capture_output=True, text=True,
                         timeout=600)
    out = {}
    for line in run.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    if run.returncode != 0:
        print(run.stdout[-3000:])
        print(run.stderr[-3000:])
    check("yev program runs", run.returncode == 0)

    # Ed448.
    check("ed448 key ok", out.get("ed448_ok") == "true")
    check("ed448 alg 16", out.get("ed448_alg") == "16")
    pub = bytes.fromhex(out.get("ed448_pub", ""))
    check("ed448 pub 57 bytes", len(pub) == 57)
    rdata = bytes.fromhex(out.get("rrsig_rdata", ""))
    # RRSIG head: type(2) alg(1) labels(1) ttl(4) exp(4)
    # inc(4) tag(2) signer wire, then 114-byte signature.
    check("rrsig alg byte 16", len(rdata) > 18 and rdata[2] == 16)
    check("rrsig sig 114 bytes",
          len(rdata) == 18 + len(b"\x07example\x03com\0") + 114)
    check("rrsig verify in yev",
          out.get("rrsig_verify") == "true")
    signed_data = rdata[:18] + b"\x07example\x03com\0" + \
        b"\x03www\x07example\x03com\0" + \
        (1).to_bytes(2, "big") + (1).to_bytes(2, "big") + \
        (3600).to_bytes(4, "big") + (4).to_bytes(2, "big") + \
        bytes([192, 0, 2, 1])
    sig = rdata[18 + len(b"\x07example\x03com\0"):]
    check("ed448 signature verifies (python oracle)",
          ed448_verify(pub, signed_data, sig))
    check("revoked dnskey keeps alg 16",
          out.get("revoked_alg_byte") == "16")
    check("ds record built", int(out.get("ds_len", "0")) >= 36)

    # Kerberos crypto vs RFC 3962 vectors + oracle.
    check("string-to-key aes128 iter1 (RFC 3962)",
          out.get("stk17") ==
          "42263c6e89f4fc28b8df68ee09799f15")
    check("string-to-key aes128 iter1200 (RFC 3962)",
          out.get("stk17_1200") ==
          "4c01cd46d632d01e6dbe230a01ed642a")
    check("string-to-key aes256 iter1 (oracle)",
          out.get("stk18") == string_to_key(
              18, b"password", b"ATHENA.MIT.EDUraeburn",
              1).hex())
    base_key = bytes((40 + i) & 255 for i in range(32))
    cipher = bytes.fromhex(out.get("krb_cipher", ""))
    plain = krb_decrypt(base_key, 11, cipher)
    check("krb encrypt decrypts (python oracle)",
          plain == b"authenticator-plaintext-for-oracle-check!!")
    check("krb roundtrip in yev",
          out.get("krb_roundtrip") ==
          "authenticator-plaintext-for-oracle-check!!")
    check("krb tamper refused",
          out.get("krb_tamper_len") == "0")
    kc = derive(base_key, 25, 0x99)
    expect_cksum = hmac_mod.new(
        kc, b"message", hashlib.sha1).digest()[:12].hex()
    check("krb checksum (oracle)",
          out.get("krb_checksum") == expect_cksum)

    # AS-REQ structure.
    as_req = bytes.fromhex(out.get("as_req", ""))
    tag, content, nxt = read_tlv(as_req)
    check("as-req application 10", tag == 0x6A and nxt == len(as_req))
    _, seq_body, _ = read_tlv(content)
    check("as-req pvno/msg-type",
          field_int(seq_body, 1) == 5
          and field_int(seq_body, 2) == 10)
    pa_seq = ctx_field(seq_body, 3)
    _, pa_body, _ = read_tlv(pa_seq)
    _, pa_entry, _ = read_tlv(pa_body)
    check("pa-enc-timestamp type",
          field_int(pa_entry, 1) == 2)
    pa_value = read_tlv(ctx_field(pa_entry, 2))[1]
    _, enc_body, _ = read_tlv(pa_value)
    check("pa-enc-timestamp etype",
          field_int(enc_body, 0) == 18)
    pa_cipher = read_tlv(ctx_field(enc_body, 2))[1]
    client_key = string_to_key(
        18, b"password", b"ATHENA.MIT.EDUraeburn", 1)
    pa_plain = krb_decrypt(client_key, 1, pa_cipher)
    _, ts_body, _ = read_tlv(pa_plain)
    ts_text = read_tlv(ctx_field(ts_body, 0))[1]
    check("pa-enc-timestamp time (oracle decrypt)",
          ts_text == b"20231114221320Z")

    check("as-rep parsed in yev (oracle-minted)",
          out.get("as_rep_ok") == "true")
    check("as-rep client", out.get("as_rep_client") == "alice")
    check("as-rep session key",
          out.get("as_rep_session") ==
          bytes((40 + i) & 255 for i in range(32)).hex())
    check("as-rep sname",
          out.get("as_rep_sname") == "krbtgt/EXAMPLE.COM")
    check("krb-error code", out.get("krb_error_code") == "25")
    check("etype-info2 salt",
          out.get("etype_info2_salt") == "EXAMPLE.COMalice")
    check("etype-info2 iterations",
          out.get("etype_info2_iter") == "4096")

    # Ticket + AP-REQ decrypted by oracle.
    service_key = bytes((90 + i) & 255 for i in range(32))
    ticket = bytes.fromhex(out.get("ticket", ""))
    tag, content, _ = read_tlv(ticket)
    _, t_body, _ = read_tlv(content)
    enc_field = ctx_field(t_body, 3)
    _, enc_body, _ = read_tlv(enc_field)
    ticket_cipher = read_tlv(ctx_field(enc_body, 2))[1]
    ticket_plain = krb_decrypt(service_key, 2, ticket_cipher)
    tag, content, _ = read_tlv(ticket_plain)
    check("ticket enc-part application 3", tag == 0x63)
    _, tp_body, _ = read_tlv(content)
    key_field = ctx_field(tp_body, 1)
    _, key_body, _ = read_tlv(key_field)
    session_in_ticket = read_tlv(ctx_field(key_body, 1))[1]
    check("ticket session key (oracle)",
          session_in_ticket == base_key)
    ap_req = bytes.fromhex(out.get("ap_req", ""))
    tag, content, _ = read_tlv(ap_req)
    _, ap_body, _ = read_tlv(content)
    check("ap-req type/mutual option",
          tag == 0x6E and field_int(ap_body, 1) == 14)
    auth_field = ctx_field(ap_body, 4)
    _, auth_body, _ = read_tlv(auth_field)
    auth_cipher = read_tlv(ctx_field(auth_body, 2))[1]
    auth_plain = krb_decrypt(base_key, 11, auth_cipher)
    tag, content, _ = read_tlv(auth_plain)
    _, a_body, _ = read_tlv(content)
    check("authenticator application 2", tag == 0x62)
    cksum_field = ctx_field(a_body, 3)
    _, cksum_body, _ = read_tlv(cksum_field)
    check("gss authenticator checksum type 0x8003",
          field_int(cksum_body, 0) == 0x8003)
    check("ap verify in yev", out.get("ap_ok") == "true")
    check("ap gss flags", out.get("ap_gss_flags") == "46")
    check("ap replay refused",
          out.get("ap_replay_ok") == "false")
    check("ap-rep roundtrip",
          out.get("ap_rep_ok") == "true seq=8")
    tgs_req = bytes.fromhex(out.get("tgs_req", ""))
    tag, _, _ = read_tlv(tgs_req)
    check("tgs-req application 12", tag == 0x6C)

    # GSS MIC / Wrap vs oracle checksum.
    mic = bytes.fromhex(out.get("gss_mic", ""))
    check("gss mic token shape",
          len(mic) == 28 and mic[:2] == b"\x04\x04")
    kc25 = derive(base_key, 25, 0x99)
    expect_mic = hmac_mod.new(
        kc25, b"hello gss" + mic[:16],
        hashlib.sha1).digest()[:12]
    check("gss mic checksum (oracle)", mic[16:] == expect_mic)
    check("gss mic verify in yev",
          out.get("gss_mic_verify") == "true")
    wrapped = bytes.fromhex(out.get("gss_wrap", ""))
    check("gss wrap token shape",
          wrapped[:2] == b"\x05\x04" and (wrapped[2] & 2) != 0)
    wrap_plain = krb_decrypt(base_key, 24, wrapped[16:])
    ec = int.from_bytes(wrapped[4:6], "big")
    check("gss wrap decrypts (oracle)",
          wrap_plain[:16] == b"secret data here"
          and wrap_plain[-16:-8] == wrapped[:8]
          and len(wrap_plain) == 16 + ec + 16)
    check("gss unwrap in yev",
          out.get("gss_unwrap") == "secret data here")
    check("gss unwrap unsealed in yev",
          out.get("gss_unwrap_plain") == "plain data")
    signed = bytes.fromhex(out.get("gss_tsig", ""))
    check("gss-tsig signed message shape",
          len(signed) > 40 and b"gss-tsig" in signed)
    check("gss-tsig verify in yev",
          out.get("gss_tsig_verify") == "true")

    # QUIC live loss/CC.
    check("loss deadline armed",
          int(out.get("loss_deadline", "0")) > 0)
    check("detect loss", out.get("detect_loss") == "true")
    check("persistent congestion collapses to minimum",
          out.get("cwnd_after_persistent") == "2400")
    check("recovery period set",
          out.get("recovery_set") == "true")
    check("no second halve in recovery",
          out.get("cwnd_no_second_halve") == "true")
    check("ack processed", out.get("ack_problem_len") == "0")
    check("CE halves cwnd", out.get("cwnd_after_ce") == "50000")
    check("ack frame is ACK_ECN", out.get("ack_frame_kind") == "3")
    check("ack frame ecn counts",
          out.get("ack_frame_ecn0") == "7"
          and out.get("ack_frame_ce") == "1")

    # Live ECN.
    check("udp bind", out.get("udp_bind_ok") == "true")
    check("recv ecn enable", out.get("recv_enable") == "true")
    check("mark socket", out.get("mark_ok") == "true")
    check("socket mark ECT(1)", out.get("socket_mark") == "1")
    check("socket dscp preserved", out.get("socket_dscp") == "46")
    check("CE origination refused",
          out.get("mark_ce_refused") == "true")
    check("ecn datagram sent", out.get("ecn_sent") == "true")
    check("ecn datagram data", out.get("ecn_data") == "ping")
    check("ecn codepoint received on live socket",
          out.get("ecn_received") == "1")

    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)}")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
