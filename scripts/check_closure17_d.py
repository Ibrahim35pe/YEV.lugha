#!/usr/bin/env python3
"""Closure batch 17 track D checks (stages 12-13).

Independent references: TLS 1.3 PSK binder recomputed
with hashlib/hmac HKDF-Expand-Label, ECDSA P-256
public key + signature verified with pure-Python
curve arithmetic over reconstructed RFC 4034 signed
data, an RSA-2048 key generated here (Miller-Rabin)
whose RRSIG is verified with pow() PKCS#1 v1.5,
DER/GSS bytes, Mercator math, BYSETPOS set algebra,
SegmentTimeline arithmetic, BLE AD bytes. Also
asserts no new std units (118).
"""
import hashlib, hmac, math, os, secrets, struct
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
YEVC = next((c for c in (ROOT/"target/release/yevc",
    ROOT.parent/"yev/target/release/yevc")
    if c.exists()), None)
CHECKS = []
def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))

def hkdf_extract(salt, ikm):
    return hmac.new(salt, ikm, hashlib.sha256).digest()
def hkdf_expand(prk, info, length):
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([i]),
                     hashlib.sha256).digest()
        out += t; i += 1
    return out[:length]
def expand_label(secret, label, ctx, length):
    full = b"tls13 " + label
    info = struct.pack(">H", length) + bytes([len(full)]) \
        + full + bytes([len(ctx)]) + ctx
    return hkdf_expand(secret, info, length)
def derive_secret(secret, label, transcript_hash):
    return expand_label(secret, label, transcript_hash, 32)
def psk_binder(psk, partial_hello):
    early = hkdf_extract(b"\x00" * 32, psk)
    empty_hash = hashlib.sha256(b"").digest()
    binder_key = derive_secret(early, b"res binder",
                               empty_hash)
    finished = expand_label(binder_key, b"finished",
                            b"", 32)
    th = hashlib.sha256(partial_hello).digest()
    return hmac.new(finished, th, hashlib.sha256).digest()

# --- P-256 pure Python ---
P = 2**256 - 2**224 + 2**192 + 2**96 - 1
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
def padd(p, q):
    if p is None: return q
    if q is None: return p
    x1, y1 = p; x2, y2 = q
    if x1 == x2 and (y1 + y2) % P == 0: return None
    if p == q:
        m = (3*x1*x1 + A) * pow(2*y1, -1, P) % P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (m*m - x1 - x2) % P
    return x3, (m*(x1 - x3) - y1) % P
def pmul(k, p):
    r = None
    while k:
        if k & 1: r = padd(r, p)
        p = padd(p, p); k >>= 1
    return r
def ecdsa_verify(pub, msg, sig):
    r = int.from_bytes(sig[:32], "big")
    s = int.from_bytes(sig[32:], "big")
    if not (1 <= r < N and 1 <= s < N): return False
    if s > N // 2: return False  # low-s required
    e = int.from_bytes(hashlib.sha256(msg).digest(),
                       "big") % N
    w = pow(s, -1, N)
    pt = padd(pmul(e*w % N, G), pmul(r*w % N, pub))
    return pt is not None and pt[0] % N == r

def is_probable_prime(n, rounds=16):
    if n < 2: return False
    small = [2,3,5,7,11,13,17,19,23,29,31,37]
    for p in small:
        if n % p == 0: return n == p
    d, r = n - 1, 0
    while d % 2 == 0: d //= 2; r += 1
    for _ in range(rounds):
        a = 2 + secrets.randbelow(n - 3)
        x = pow(a, d, n)
        if x in (1, n - 1): continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1: break
        else:
            return False
    return True
def gen_prime(bits):
    while True:
        c = secrets.randbits(bits) | (3 << (bits-2)) | 1
        if is_probable_prime(c): return c

def main():
    check("no new std units (118)",
          len(list((ROOT/"std").glob("*.yev"))) == 118)
    if YEVC is None:
        check("yevc found", False); return 1
    parent = None if os.environ.get("TMPDIR") else str(
        ROOT/"target/check-tmp")
    if parent: Path(parent).mkdir(parents=True,
                                  exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td)/"prog")
        r = subprocess.run([str(YEVC), "build",
            str(ROOT/"examples/closure17_d.yev"),
            "-o", exe], capture_output=True, text=True)
        check("example builds", r.returncode == 0,
              r.stderr[-500:])
        if r.returncode: return 1
        out = subprocess.run([exe], capture_output=True,
            text=True).stdout.strip().splitlines()
        check("example lines >= 62", len(out) >= 62,
              repr(out))
        if len(out) < 62: return 1
        # QUIC PSK: binder is the last 32 bytes; the
        # partial hello is everything before the binders
        # vector. Rebuild the expected binder length
        # check from the printed tail only via offer
        # fields + validity booleans, and verify the
        # binder math independently below on a hello
        # reconstructed in Python is not possible (base
        # hello is YEV-built), so instead verify the
        # binder formula against the printed binder by
        # asking YEV for the full hello in a second
        # program.
        check("psk hello len", out[0] == "275", out[0])
        check("psk offer found", out[2] == "true")
        check("psk identity", out[3] == "ticket-abc")
        check("psk age", out[4] == "123456")
        check("psk early data offered", out[5] == "true")
        check("psk binder valid", out[6] == "true")
        check("psk binder wrong psk refused",
              out[7] == "false")
        check("psk selected ext",
              out[8] == struct.pack(">HHH", 41, 2, 0).hex())
        check("psk selected parse", out[9] == "0")
        check("ee early data absent = rejected",
              out[10] == "0")
        # Full-hello binder verification in Python.
        prog = Path(td)/"hello.yev"
        prog.write_text(
            'import "%s";\n' % (ROOT/"std/quic_live15.yev")
            + 'fn filled(n: Int, b: Int) -> List<Int> {\n'
            + ' var o: List<Int> = []; var i = 0;\n'
            + ' while i < n { o.push(b); i = i + 1; }\n'
            + ' return o; }\n'
            + 'fn main() -> Int {\n'
            + ' let params = quic_default_transport_params();\n'
            + ' var suites: List<Int> = [4865];\n'
            + ' var nc: List<Int> = [];\n'
            + ' let base = quic_build_client_hello('
            + '&filled(32, 7), &filled(32, 9),'
            + ' &"example.com", &"h3", &suites, &params,'
            + ' &nc);\n'
            + ' let hello = quic17_psk_client_hello('
            + '&base, &crypto_bytes_of(&"ticket-abc"),'
            + ' &filled(32, 42), 4865, true, 123456,'
            + ' true);\n'
            + ' println(crypto_hex(&hello));\n'
            + ' return 0; }\n')
        exe2 = str(Path(td)/"hello")
        r = subprocess.run([str(YEVC), "build",
            str(prog), "-o", exe2],
            capture_output=True, text=True)
        check("hello program builds", r.returncode == 0,
              r.stderr[-500:])
        hello = bytes.fromhex(subprocess.run(
            [exe2], capture_output=True,
            text=True).stdout.strip())
        check("hello is ClientHello",
              hello[0] == 1
              and int.from_bytes(hello[1:4], "big")
                  == len(hello) - 4)
        binder = hello[-32:]
        check("binder tail matches example",
              binder.hex() == out[1])
        partial = hello[:-(2 + 1 + 32)]
        check("binder = Python RFC8446 res binder",
              psk_binder(bytes([42])*32, partial) == binder)
        # pre_shared_key is last; modes + early_data
        # present exactly once.
        check("psk ext type last-but-binder",
              hello[-(2+1+32)-2-6-10-4-4:].find(
                  struct.pack(">H", 41)) >= 0)
        check("early_data ext present",
              struct.pack(">HH", 42, 0) in hello)
        check("psk modes dhe_ke only",
              struct.pack(">HHBB", 45, 2, 1, 1) in hello)
        # DNSSEC ECDSA.
        check("ecdsa key ok", out[11] == "true")
        check("ecdsa alg 13", out[12] == "13")
        priv = int.from_bytes(bytes(range(1, 33)), "big")
        pub_pt = pmul(priv, G)
        pub = pub_pt[0].to_bytes(32, "big") \
            + pub_pt[1].to_bytes(32, "big")
        check("ecdsa pubkey X||Y", out[13] == pub.hex())
        # key tag RFC 4034 App B over DNSKEY rdata.
        rdata = struct.pack(">HBB", 256, 3, 13) + pub
        acc = 0
        for i, b in enumerate(rdata):
            acc += b << 8 if i % 2 == 0 else b
        acc += (acc >> 16) & 0xFFFF
        check("ecdsa key tag",
              out[14] == str(acc & 0xFFFF), out[14])
        rrsig = bytes.fromhex(out[16])
        check("rrsig rdata len", out[15] == "95"
              and len(rrsig) == 95)
        head, signer_and_sig = rrsig[:18], rrsig[18:]
        signer = b"\x07example\x03com\x00"
        check("rrsig signer name",
              signer_and_sig[:len(signer)] == signer)
        sig = signer_and_sig[len(signer):]
        check("rrsig head fields",
              head == struct.pack(">HBBIIIH", 1, 13, 3,
                  300, 1700604800, 1700000000,
                  int(out[14])))
        owner = b"\x03www\x07example\x03com\x00"
        canonical_rr = owner + struct.pack(
            ">HHIH", 1, 1, 300, 4) + bytes([192,0,2,1])
        signed = head + signer + canonical_rr
        check("ecdsa rrsig verifies (Python)",
              ecdsa_verify(pub_pt, signed, sig))
        check("rsa pubkey RFC3110 short form",
              out[17] == "03010001c0000201")
        # RSA-2048 generated here, signed in YEV.
        e = 65537
        while True:
            p = gen_prime(1024); q = gen_prime(1024)
            if p == q: continue
            lam = math.lcm(p-1, q-1)
            if math.gcd(e, lam) != 1: continue
            break
        n = p * q
        d = pow(e, -1, lam)
        dp, dq = d % (p-1), d % (q-1)
        qinv = pow(q, -1, p)
        def lit(v, ln):
            bs = v.to_bytes(ln, "big")
            return "&crypto_string_of(&[%s])" % ",".join(
                str(b) for b in bs)
        prog = Path(td)/"rsa.yev"
        prog.write_text(
            'import "%s";\n' % (ROOT/"std/dns_signing14.yev")
            + 'fn main() -> Int {\n'
            + ' let key = dns17_rsa_key_from_crt('
            + '&"example.com", %s, %s, %s, %s, %s, %s,'
              ' %s, false, 3600);\n' % (
                lit(n, 256), lit(e, 3), lit(p, 128),
                lit(q, 128), lit(dp, 128), lit(dq, 128),
                lit(qinv, 128))
            + ' println(key.ok);\n'
            + ' println(key.algorithm);\n'
            + ' println(dns_hex(&key.public_key));\n'
            + ' var rrset: List<DnsRawRecord> = [];\n'
            + ' rrset.push(dns_make_record('
            + '&"www.example.com", DNS_TYPE_A, 300,'
            + ' &crypto_string_of(&[192, 0, 2, 1])));\n'
            + ' let sig = dns17_rsa_rrsig_sign(&rrset,'
            + ' &key, 1700000000, 1700604800);\n'
            + ' println(dns_hex(&sig.rdata_canonical));\n'
            + ' return 0; }\n')
        exe3 = str(Path(td)/"rsa")
        r = subprocess.run([str(YEVC), "build",
            str(prog), "-o", exe3],
            capture_output=True, text=True)
        check("rsa program builds", r.returncode == 0,
              r.stderr[-500:])
        rout = subprocess.run([exe3], capture_output=True,
            text=True).stdout.strip().splitlines()
        check("rsa key ok alg 8",
              rout[0] == "true" and rout[1] == "8",
              repr(rout[:2]))
        check("rsa dnskey pubkey RFC3110",
              rout[2] == (bytes([3]) + e.to_bytes(3,"big")
                  + n.to_bytes(256, "big")).hex())
        rrsig = bytes.fromhex(rout[3])
        rsig = rrsig[18+len(signer):]
        check("rsa sig length = modulus",
              len(rsig) == 256)
        m = pow(int.from_bytes(rsig, "big"), e, n)
        em = m.to_bytes(256, "big")
        digest = hashlib.sha256(
            rrsig[:18] + signer + canonical_rr).digest()
        tail = bytes.fromhex(
            "3031300d060960864801650304020105000420") \
            + digest
        expected_em = b"\x00\x01" + b"\xff" * (
            256 - len(tail) - 3) + b"\x00" + tail
        check("rsa rrsig PKCS1v15 verifies (pow)",
              em == expected_em)
        # DNS schedule / GSS.
        check("retry base", out[18] == "1000")
        check("retry capped + clamped jitter",
              out[19] == str(8000 + 2000))
        sched = sum(min(1000 << i, 10000)
                    for i in range(30))
        check("recursion deadline", out[20] == str(sched))
        check("udp default 1232", out[21] == "1232")
        check("udp clamped 4096", out[22] == "4096")
        check("udp oversize -> TCP", out[23] == "2")
        oid = bytes([42,134,72,134,247,18,1,2,2])
        gss = bytes([0x60, 2+len(oid)+10, 6, len(oid)]) \
            + oid + b"tokenbytes"
        check("gss wrap DER", out[24] == gss.hex())
        check("gss unwrap", out[25] == "true"
              and out[26] == "1"
              and out[27] == "tokenbytes")
        check("gss trailing refused", out[28] == "false")
        # maps.
        def merc_y(lat):
            rad = math.radians(max(-85.05112878,
                                   min(85.05112878, lat)))
            return (1 - math.log(math.tan(rad)
                    + 1/math.cos(rad)) / math.pi) / 2
        exp_y = round((merc_y(0.0)*2 - 1) * 4096 * 1000)
        check("mvt y equator", out[29] == str(exp_y))
        check("mvt y outside refused", out[30] == "-1")
        check("tile contains centre", out[31] == "true")
        check("tile contains world edge",
              out[32] == "true")
        check("tile centre lon", out[33] == "90000")
        centre_lat = math.degrees(math.atan(
            math.sinh(math.pi * (1 - 2*0.75))))
        check("tile centre lat mercator",
              abs(int(out[34]) - centre_lat*1e6) < 2000,
              out[34])
        # contacts BYSETPOS.
        cand = sorted({50,10,30,20,40})
        picked = sorted({cand[0], cand[-1], cand[2]})
        check("bysetpos count", out[35] == "3")
        check("bysetpos picks",
              [int(out[36]), int(out[37]), int(out[38])]
              == picked)
        check("bysetpos parse 0 refused", out[39] == "0")
        check("bysetpos 367 invalid", out[40] == "false")
        # video timeline: 3x2000 + 4x1000 = 10000.
        check("timeline count", out[41] == "7")
        check("timeline starts",
              [out[42], out[43], out[44]]
              == ["0", "6000", "9000"])
        check("timeline out of range", out[45] == "-1")
        # sensors.
        check("delay game 20ms", out[46] == "20000")
        check("delay unknown", out[47] == "-1")
        check("period clamped to min", out[48] == "5000")
        check("period clamped to max",
              out[49] == "100000")
        check("fifo samples", out[50] == "5")
        check("batching clamped", out[51] == "1")
        check("batching no fifo unbatched",
              out[52] == "0")
        check("effective latency", out[53] == "60000")
        # Android BLE.
        mfr = bytes([5, 0xFF, 76, 0, 2, 21])
        check("ble manufacturer AD", out[54] == mfr.hex())
        check("ble company id", out[55] == "76")
        uuid = bytes(range(16))
        uad = bytes([17, 7]) + uuid[::-1]
        check("ble uuid128 LE", out[56] == uad.hex())
        check("ble uuid128 roundtrip",
              out[57] == uuid.hex())
        check("ble tx power AD",
              out[58] == bytes([2, 10, (-59) & 0xFF]).hex())
        check("ble tx power value", out[59] == "-59")
        check("ble split fits adv", out[60] == "1")
        check("ble split fits neither refused",
              out[61] == "0")
    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1
if __name__ == "__main__":
    sys.exit(main())
