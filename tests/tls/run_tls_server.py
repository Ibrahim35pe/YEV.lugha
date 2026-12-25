#!/usr/bin/env python3
"""TLS-server wave verification for std/crypto.yev (AES-GCM,
signing), std/x509.yev (private keys) and std/tls.yev
(server + AES suites + HelloRetryRequest + KeyUpdate).

Real peers in both directions, each suite forced where the
peer allows it:
  * YEV server <- openssl s_client (ChaCha20-Poly1305,
    AES-128-GCM, AES-256-GCM-SHA384; EC and RSA leaves)
  * YEV server <- Python ssl (default suite, ALPN, 200 KiB
    echo, ALPN mismatch and TLS 1.2 negotiation)
  * YEV client -> openssl s_server in each suite
  * YEV client -> Python ssl (AES-256-GCM-SHA384 negotiated)
  * YEV client rejections: wrong CA, wrong hostname, expired
    leaf (real handshake, not just the x509 probe)
  * YEV <-> YEV echo with KeyUpdate in both directions
  * malformed ClientHello and mismatched cert/key fail
    cleanly instead of hanging
  * AES-GCM / SHA-384 / ECDSA vectors (02_aes_gcm.yev),
    re-derived here with an independent Python AES-GCM
    reference anchored on the FIPS 197 / SP 800-38D values

Usage: python3 tests/tls/run_tls_server.py (yevc must be built)
Exit 0 only when every check passes.
"""
import hashlib
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


# ---------- independent AES-GCM reference ----------

def _gf_mul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        a = ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF
        b >>= 1
    return r


def _sbox():
    box = []
    for v in range(256):
        inv = 0 if v == 0 else pow(v, 254, 0x11B) if False else None
        if v:
            # GF inverse by brute force (reference clarity).
            inv = next(x for x in range(256) if _gf_mul(v, x) == 1)
        s = inv ^ 0x63
        for rot in (1, 2, 3, 4):
            s ^= ((inv << rot) | (inv >> (8 - rot))) & 0xFF
        box.append(s & 0xFF)
    return box


SBOX = _sbox()


def ref_aes_block(key, block):
    nk = len(key) // 4
    rounds = nk + 6
    w = [list(key[i * 4:(i + 1) * 4]) for i in range(nk)]
    rcon = 1
    while len(w) < 4 * (rounds + 1):
        temp = list(w[-1])
        if len(w) % nk == 0:
            temp = [SBOX[temp[1]] ^ rcon, SBOX[temp[2]],
                    SBOX[temp[3]], SBOX[temp[0]]]
            rcon = _gf_mul(rcon, 2)
        elif nk > 6 and len(w) % nk == 4:
            temp = [SBOX[b] for b in temp]
        w.append([a ^ b for a, b in zip(w[-nk], temp)])
    state = [b ^ w[i // 4][i % 4] for i, b in enumerate(block)]
    for rnd in range(1, rounds + 1):
        state = [SBOX[b] for b in state]
        state = [state[r + 4 * ((c + r) % 4)]
                 for c in range(4) for r in range(4)]
        # The list above is column-major order r+4c already:
        # rebuild explicitly to avoid index confusion.
        # (Verified against FIPS 197 below.)
        if rnd < rounds:
            mixed = [0] * 16
            for c in range(4):
                a = state[4 * c:4 * c + 4]
                mixed[4 * c + 0] = _gf_mul(a[0], 2) ^ _gf_mul(a[1], 3) ^ a[2] ^ a[3]
                mixed[4 * c + 1] = a[0] ^ _gf_mul(a[1], 2) ^ _gf_mul(a[2], 3) ^ a[3]
                mixed[4 * c + 2] = a[0] ^ a[1] ^ _gf_mul(a[2], 2) ^ _gf_mul(a[3], 3)
                mixed[4 * c + 3] = _gf_mul(a[0], 3) ^ a[1] ^ a[2] ^ _gf_mul(a[3], 2)
            state = mixed
        state = [b ^ w[rnd * 4 + i // 4][i % 4]
                 for i, b in enumerate(state)]
    return bytes(state)


def _ghash_mul(x, h):
    z = 0
    v = int.from_bytes(h, "big")
    xi = int.from_bytes(x, "big")
    for i in range(128):
        if (xi >> (127 - i)) & 1:
            z ^= v
        v = (v >> 1) ^ (0xE1000000000000000000000000000000
                        if v & 1 else 0)
    return z.to_bytes(16, "big")


def ref_aes_gcm(key, nonce, plain, aad):
    h = ref_aes_block(key, bytes(16))
    j0 = nonce + b"\x00\x00\x00\x01"
    ct = b""
    counter = int.from_bytes(j0, "big")
    for i in range(0, len(plain), 16):
        counter += 1
        ks = ref_aes_block(key, counter.to_bytes(16, "big"))
        ct += bytes(a ^ b for a, b in zip(plain[i:i + 16], ks))

    def pad(data):
        return data + bytes((16 - len(data) % 16) % 16)

    s_input = (pad(aad) + pad(ct)
               + struct.pack(">QQ", len(aad) * 8, len(ct) * 8))
    y = bytes(16)
    for i in range(0, len(s_input), 16):
        y = _ghash_mul(bytes(a ^ b for a, b in
                              zip(y, s_input[i:i + 16])), h)
    tag = bytes(a ^ b for a, b in zip(y, ref_aes_block(key, j0)))
    return ct + tag


def reference_checks():
    h = bytes.fromhex
    check("ref aes128 block (FIPS 197)",
          ref_aes_block(h("000102030405060708090a0b0c0d0e0f"),
                        h("00112233445566778899aabbccddeeff")).hex()
          == "69c4e0d86a7b0430d8cdb78070b4c55a")
    check("ref aes256 block (FIPS 197)",
          ref_aes_block(
              h("000102030405060708090a0b0c0d0e0f"
                "101112131415161718191a1b1c1d1e1f"),
              h("00112233445566778899aabbccddeeff")).hex()
          == "8ea2b7ca516745bfeafc49904b496089")
    check("ref aes128-gcm case1 (SP 800-38D)",
          ref_aes_gcm(bytes(16), bytes(12), b"", b"").hex()
          == "58e2fccefa7e3061367f1d57a4e7455a")
    check("ref aes128-gcm zero block (RFC 5116)",
          ref_aes_gcm(bytes(16), bytes(12), bytes(16), b"").hex()
          == "0388dace60b6a392f328c2b971b2fe78"
             "ab6e47d42cec13bdf53a67b21257bddf")
    check("ref aes256-gcm empty (SP 800-38D)",
          ref_aes_gcm(bytes(32), bytes(12), b"", b"").hex()
          == "530f8afbc74536b9a963b4f1c4cb738b")
    plain60 = h("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da"
                "2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525"
                "b16aedf5aa0de657ba637b39")
    aad = h("feedfacedeadbeeffeedfacedeadbeefabaddad2")
    check("ref aes128-gcm case4 with aad (SP 800-38D)",
          ref_aes_gcm(h("feffe9928665731c6d6a8f9467308308"),
                      h("cafebabefacedbaddecaf888"),
                      plain60, aad).hex()
          == "42831ec2217774244b7221b784d0d49ce3aa212f2c02a4e0"
             "35c17e2329aca12e21d514b25466931c7d8f6a5aac84aa05"
             "1ba30b396a0aac973d58e091"
             "5bc94fbc3221a5db94fae95ae7121a47")
    check("ref aes256-gcm with aad (SP 800-38D)",
          ref_aes_gcm(
              h("feffe9928665731c6d6a8f9467308308"
                "feffe9928665731c6d6a8f9467308308"),
              h("cafebabefacedbaddecaf888"), plain60, aad).hex()
          == "522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c9"
             "7598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838"
             "c5f61e6393ba7a0abcc9f662"
             "76fc6ece0f4e1768cddf8853bb2d551b")
    check("ref sha384 abc (FIPS 180-4)",
          hashlib.sha384(b"abc").hexdigest()
          == "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded163"
             "1a8b605a43ff5bed8086072ba1e7cc2358baeca134c825a7")


# ---------- certificates ----------

def openssl(*args, cwd):
    proc = subprocess.run(["openssl", *args], cwd=cwd,
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"openssl {args[0]} failed: {proc.stderr}")
    return proc


EC = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]


def make_ca(tmp, name, key_spec):
    openssl("req", "-x509", "-newkey", *key_spec, "-keyout",
            f"{name}.key", "-out", f"{name}.pem", "-days", "2",
            "-nodes", "-subj", f"/CN=YEV {name} CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            cwd=tmp)


def make_leaf(tmp, name, key_spec, ca):
    openssl("req", "-newkey", *key_spec, "-keyout", f"{name}.key",
            "-out", f"{name}.csr", "-nodes", "-subj", "/CN=localhost",
            cwd=tmp)
    (tmp / f"{name}.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\n")
    openssl("x509", "-req", "-in", f"{name}.csr", "-CA", f"{ca}.pem",
            "-CAkey", f"{ca}.key", "-CAcreateserial", "-out",
            f"{name}.pem", "-days", "2", "-extfile", f"{name}.ext",
            cwd=tmp)
    (tmp / f"{name}-chain.pem").write_text(
        (tmp / f"{name}.pem").read_text()
        + (tmp / f"{ca}.pem").read_text())


def make_expired_leaf(tmp):
    (tmp / "ca.cnf").write_text(
        "[ca]\ndefault_ca = myca\n[myca]\ndatabase = ca.db\n"
        "serial = ca.srl\nnew_certs_dir = .\n"
        "private_key = ec-ca.key\ncertificate = ec-ca.pem\n"
        "default_md = sha256\npolicy = pol\ncopy_extensions = copy\n"
        "[pol]\ncommonName = supplied\n[ext]\n"
        "subjectAltName = DNS:localhost,IP:127.0.0.1\n"
        "basicConstraints = critical,CA:FALSE\n"
        "keyUsage = critical,digitalSignature\n"
        "extendedKeyUsage = serverAuth\n")
    (tmp / "ca.db").write_text("")
    (tmp / "ca.srl").write_text("1000\n")
    openssl("req", "-newkey", *EC, "-keyout", "exp-leaf.key",
            "-out", "exp-leaf.csr", "-nodes", "-subj",
            "/CN=localhost", cwd=tmp)
    openssl("ca", "-batch", "-config", "ca.cnf", "-in",
            "exp-leaf.csr", "-out", "exp-leaf.pem", "-startdate",
            "20200101000000Z", "-enddate", "20210101000000Z",
            "-extensions", "ext", cwd=tmp)
    (tmp / "exp-leaf-chain.pem").write_text(
        (tmp / "exp-leaf.pem").read_text()
        + (tmp / "ec-ca.pem").read_text())


def free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class YevServer:
    def __init__(self, binary, tmp, leaf, alpn=None, key=None):
        self.port = free_port()
        args = [str(binary), str(self.port),
                str(tmp / f"{leaf}-chain.pem"),
                str(tmp / f"{key or leaf}.key")]
        if alpn:
            args.append(alpn)
        self.proc = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        time.sleep(0.7)

    def finish(self, timeout=30):
        try:
            out, _ = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, _ = self.proc.communicate()
            return out + "\n<TIMEOUT>"
        return out


def s_client_case(server_bin, tmp, name, leaf, suite, ca="ec-ca"):
    server = YevServer(server_bin, tmp, leaf)
    proc = subprocess.run(
        ["openssl", "s_client", "-connect",
         f"127.0.0.1:{server.port}", "-CAfile",
         str(tmp / f"{ca}.pem"), "-servername", "localhost",
         "-tls1_3", "-ciphersuites", suite],
        input="ping-from-openssl\n", capture_output=True,
        text=True, timeout=60)
    out = server.finish()
    ok = ("Verify return code: 0 (ok)" in proc.stdout
          and f"Cipher is {suite}" in proc.stdout
          and "TLS SERVER OK" in out
          and f"suite={suite}" in out)
    check(name, ok,
          f"client_tail={proc.stdout[-400:]!r} server={out!r}")


def python_client_case(server_bin, tmp, name, leaf, ca="ec-ca",
                       alpn=None, payload=b"ping-from-python\n",
                       expect_ok=True, tls12=False):
    server = YevServer(server_bin, tmp, leaf, alpn=alpn)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(str(tmp / f"{ca}.pem"))
    if tls12:
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    else:
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    if alpn:
        ctx.set_alpn_protocols([alpn])
    cipher = ""
    echoed = b""
    error = ""
    try:
        with socket.create_connection(("127.0.0.1", server.port),
                                      timeout=20) as raw:
            with ctx.wrap_socket(raw,
                                 server_hostname="localhost") as conn:
                cipher = conn.cipher()[0]
                if alpn and conn.selected_alpn_protocol() != alpn:
                    error = f"alpn={conn.selected_alpn_protocol()}"
                conn.sendall(payload)
                while len(echoed) < len(payload):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    echoed += chunk
                try:
                    conn.unwrap()
                except (ssl.SSLError, OSError):
                    pass
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    out = server.finish()
    if expect_ok:
        ok = (echoed == payload and "TLS SERVER OK" in out
              and not error)
        check(name, ok,
              f"echoed={len(echoed)}/{len(payload)} cipher={cipher} "
              f"error={error} server={out!r}")
        print(f"     cipher={cipher}")
    else:
        ok = bool(error) and echoed == b""
        check(name, ok, f"error={error} server={out!r}")


class PythonServer(threading.Thread):
    def __init__(self, tmp, leaf):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        self.ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        self.ctx.load_cert_chain(str(tmp / f"{leaf}-chain.pem"),
                                 str(tmp / f"{leaf}.key"))
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.sock.settimeout(90)
        self.port = self.sock.getsockname()[1]
        self.received = b""
        self.cipher = ""
        self.error = ""

    def run(self):
        try:
            raw, _ = self.sock.accept()
            with self.ctx.wrap_socket(raw, server_side=True) as conn:
                self.cipher = conn.cipher()[0]
                conn.settimeout(60)
                while b"\n" not in self.received:
                    data = conn.recv(4096)
                    if not data:
                        break
                    self.received += data
                if self.received:
                    conn.sendall(self.received)
                try:
                    while conn.recv(4096):
                        pass
                except (ssl.SSLError, OSError):
                    pass
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.sock.close()


def yev_client_case(client_bin, tmp, name, leaf, anchor,
                    server_name="localhost", expect_ok=True,
                    expect_cipher=None):
    server = PythonServer(tmp, leaf)
    server.start()
    proc = subprocess.run(
        [str(client_bin), str(server.port), server_name,
         str(tmp / f"{anchor}.pem")],
        capture_output=True, text=True, timeout=120)
    server.join(timeout=30)
    out = proc.stdout + proc.stderr
    if expect_ok:
        ok = (proc.returncode == 0 and "TLS CLIENT OK" in out
              and server.received == b"ping-from-yev\n")
        if expect_cipher:
            ok = ok and expect_cipher in server.cipher
        check(name, ok,
              f"exit={proc.returncode} out={out!r} "
              f"cipher={server.cipher} err={server.error}")
        print(f"     cipher={server.cipher}")
    else:
        ok = (proc.returncode != 0 and "TLS FAILED" in out
              and server.received == b"")
        check(name, ok, f"exit={proc.returncode} out={out!r}")
        print(f"     {out.strip().splitlines()[-1] if out.strip() else ''}")


def s_server_case(client_bin, tmp, name, leaf, suite, ca="ec-ca"):
    port = free_port()
    server = subprocess.Popen(
        ["openssl", "s_server", "-accept", str(port),
         "-cert", str(tmp / f"{leaf}.pem"),
         "-key", str(tmp / f"{leaf}.key"),
         "-cert_chain", str(tmp / f"{ca}.pem"),
         "-tls1_3", "-ciphersuites", suite, "-naccept", "1"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)

    def feed():
        time.sleep(2)
        try:
            server.stdin.write("ping-from-yev\n")
            server.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    threading.Thread(target=feed, daemon=True).start()
    time.sleep(1)
    try:
        proc = subprocess.run(
            [str(client_bin), str(port), "localhost",
             str(tmp / f"{ca}.pem")],
            capture_output=True, text=True, timeout=120)
    finally:
        try:
            log, _ = server.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            server.kill()
            log, _ = server.communicate()
    out = proc.stdout + proc.stderr
    ok = (proc.returncode == 0 and "TLS CLIENT OK" in out
          and suite in log)
    check(name, ok,
          f"exit={proc.returncode} out={out!r} log_tail={log[-600:]!r}")


# ---------- raw HelloRetryRequest peers ----------
#
# OpenSSL and Python both send an X25519 share in the first
# ClientHello, so they never trigger HelloRetryRequest
# against this server, and no local server forces one on
# this client. These two raw peers close that gap: a Python
# TLS 1.3 client that offers P-256 first (share included)
# and X25519 without a share, completing the handshake
# after the YEV server's retry; and a Python TLS 1.3 server
# that retries the YEV client's first hello and completes
# after the second. ChaCha20-Poly1305 only, with the
# reference primitives below (same constructions run_tls.py
# anchors on RFC 7748 / 5869 / 8439 values).

import base64
import hashlib as _hashlib
import hmac as _hmac
import os as _os


def _x25519(k, u):
    p = 2**255 - 19
    k = bytearray(k)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    n = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & (2**255 - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in range(254, -1, -1):
        bit = (n >> t) & 1
        swap ^= bit
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        swap = bit
        a = (x2 + z2) % p
        aa = a * a % p
        b = (x2 - z2) % p
        bb = b * b % p
        e = (aa - bb) % p
        c = (x3 + z3) % p
        d = (x3 - z3) % p
        da = d * a % p
        cb = c * b % p
        x3 = (da + cb) ** 2 % p
        z3 = x1 * (da - cb) ** 2 % p
        x2 = aa * bb % p
        z2 = e * (aa + 121665 * e) % p
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    return (x2 * pow(z2, p - 2, p) % p).to_bytes(32, "little")


def _hkdf_expand(prk, info, length):
    out, t = b"", b""
    for i in range(1, 256):
        if len(out) >= length:
            break
        t = _hmac.new(prk, t + info + bytes([i]),
                      _hashlib.sha256).digest()
        out += t
    return out[:length]


def _expand_label(secret, label, context, length):
    full = b"tls13 " + label
    info = (struct.pack(">H", length) + bytes([len(full)]) + full
            + bytes([len(context)]) + context)
    return _hkdf_expand(secret, info, length)


def _derive(secret, label, transcript_hash):
    return _expand_label(secret, label, transcript_hash, 32)


def _rotl(v, c):
    return ((v << c) | (v >> (32 - c))) & 0xFFFFFFFF


def _qr(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl(s[b] ^ s[c], 7)


def _chacha_block(key, nonce, counter):
    consts = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574]
    state = (consts + list(struct.unpack("<8I", key)) + [counter]
             + list(struct.unpack("<3I", nonce)))
    w = state[:]
    for _ in range(10):
        _qr(w, 0, 4, 8, 12); _qr(w, 1, 5, 9, 13)
        _qr(w, 2, 6, 10, 14); _qr(w, 3, 7, 11, 15)
        _qr(w, 0, 5, 10, 15); _qr(w, 1, 6, 11, 12)
        _qr(w, 2, 7, 8, 13); _qr(w, 3, 4, 9, 14)
    return struct.pack(
        "<16I", *[(a + b) & 0xFFFFFFFF for a, b in zip(w, state)])


def _poly1305(msg, key):
    r = int.from_bytes(key[:16], "little") \
        & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(msg), 16):
        chunk = msg[i:i + 16]
        n = int.from_bytes(chunk, "little") + (1 << (8 * len(chunk)))
        acc = ((acc + n) * r) % p
    return ((acc + s) % (1 << 128)).to_bytes(16, "little")


def _aead_encrypt(key, nonce, plain, aad):
    ct = b""
    for i in range(0, len(plain), 64):
        ks = _chacha_block(key, nonce, 1 + i // 64)
        ct += bytes(a ^ b for a, b in zip(plain[i:i + 64], ks))
    mac_data = (aad + bytes((16 - len(aad) % 16) % 16) + ct
                + bytes((16 - len(ct) % 16) % 16)
                + struct.pack("<QQ", len(aad), len(ct)))
    tag = _poly1305(mac_data, _chacha_block(key, nonce, 0)[:32])
    return ct + tag


def _aead_decrypt(key, nonce, ct_tag, aad):
    ct, tag = ct_tag[:-16], ct_tag[-16:]
    mac_data = (aad + bytes((16 - len(aad) % 16) % 16) + ct
                + bytes((16 - len(ct) % 16) % 16)
                + struct.pack("<QQ", len(aad), len(ct)))
    expected = _poly1305(mac_data,
                         _chacha_block(key, nonce, 0)[:32])
    if expected != tag:
        raise ValueError("bad record tag")
    plain = b""
    for i in range(0, len(ct), 64):
        ks = _chacha_block(key, nonce, 1 + i // 64)
        plain += bytes(a ^ b for a, b in zip(ct[i:i + 64], ks))
    return plain


class _RawTls:
    """Minimal TLS 1.3 record layer, ChaCha20-Poly1305."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.send_keys = None
        self.recv_keys = None
        self.send_seq = 0
        self.recv_seq = 0

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("peer closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def read_record(self):
        header = self._read_exact(5)
        length = struct.unpack(">H", header[3:5])[0]
        return header[0], header, self._read_exact(length)

    def send_plain(self, record_type, payload):
        self.sock.sendall(bytes([record_type, 3, 1])
                          + struct.pack(">H", len(payload))
                          + payload)

    def set_keys(self, send_secret, recv_secret):
        self.send_keys = (_expand_label(send_secret, b"key", b"", 32),
                          _expand_label(send_secret, b"iv", b"", 12))
        self.recv_keys = (_expand_label(recv_secret, b"key", b"", 32),
                          _expand_label(recv_secret, b"iv", b"", 12))
        self.send_seq = 0
        self.recv_seq = 0

    @staticmethod
    def _nonce(iv, seq):
        return bytes(a ^ b for a, b in
                     zip(iv, seq.to_bytes(12, "big")))

    def send_encrypted(self, content_type, data):
        inner = data + bytes([content_type])
        header = b"\x17\x03\x03" + struct.pack(
            ">H", len(inner) + 16)
        key, iv = self.send_keys
        record = header + _aead_encrypt(
            key, self._nonce(iv, self.send_seq), inner, header)
        self.send_seq += 1
        self.sock.sendall(record)

    def read_encrypted(self):
        while True:
            record_type, header, payload = self.read_record()
            if record_type == 20:
                continue
            if record_type != 23:
                raise ValueError(f"record type {record_type}")
            key, iv = self.recv_keys
            inner = _aead_decrypt(
                key, self._nonce(iv, self.recv_seq), payload, header)
            self.recv_seq += 1
            inner = inner.rstrip(b"\x00")
            return inner[-1], inner[:-1]

    def read_handshake_plain(self):
        stream = b""
        while len(stream) < 4 or \
                len(stream) < 4 + int.from_bytes(stream[1:4], "big"):
            record_type, header, payload = self.read_record()
            if record_type == 20:
                continue
            if record_type != 22:
                raise ValueError(f"expected handshake, got "
                                 f"{record_type}: {payload.hex()}")
            stream += payload
        length = 4 + int.from_bytes(stream[1:4], "big")
        return stream[:length]


def _key_schedule(shared, transcript):
    empty_hash = _hashlib.sha256(b"").digest()
    early = _hmac.new(bytes(32), bytes(32), _hashlib.sha256).digest()
    derived = _derive(early, b"derived", empty_hash)
    handshake = _hmac.new(derived, shared, _hashlib.sha256).digest()
    th = _hashlib.sha256(transcript).digest()
    return handshake, _derive(handshake, b"c hs traffic", th), \
        _derive(handshake, b"s hs traffic", th)


def _app_secrets(handshake, transcript):
    empty_hash = _hashlib.sha256(b"").digest()
    derived = _derive(handshake, b"derived", empty_hash)
    master = _hmac.new(derived, bytes(32), _hashlib.sha256).digest()
    th = _hashlib.sha256(transcript).digest()
    return _derive(master, b"c ap traffic", th), \
        _derive(master, b"s ap traffic", th)


def _finished(secret, transcript):
    key = _expand_label(secret, b"finished", b"", 32)
    return _hmac.new(key, _hashlib.sha256(transcript).digest(),
                     _hashlib.sha256).digest()


def _ext(ext_type, body):
    return struct.pack(">HH", ext_type, len(body)) + body


def _client_hello(session_id, shares, cookie=None):
    body = b"\x03\x03" + _os.urandom(32)
    body += bytes([len(session_id)]) + session_id
    body += struct.pack(">HH", 2, 0x1303)      # ChaCha only
    body += b"\x01\x00"                        # null compression
    extensions = b""
    sni = b"\x00" + struct.pack(">H", 9) + b"localhost"
    extensions += _ext(0, struct.pack(">H", len(sni)) + sni)
    extensions += _ext(10, struct.pack(">HHH", 4, 23, 29))
    extensions += _ext(13, struct.pack(">HHH", 4, 0x0403, 0x0804))
    extensions += _ext(43, b"\x02\x03\x04")
    if cookie is not None:
        extensions += _ext(44, struct.pack(">H", len(cookie))
                           + cookie)
    share_list = b""
    for group, share in shares:
        share_list += struct.pack(">HH", group, len(share)) + share
    extensions += _ext(51, struct.pack(">H", len(share_list))
                       + share_list)
    body += struct.pack(">H", len(extensions)) + extensions
    return b"\x01" + len(body).to_bytes(3, "big") + body


def _parse_server_hello(message):
    body = message[4:]
    assert body[:2] == b"\x03\x03"
    random = body[2:34]
    at = 34
    session_len = body[at]
    at += 1 + session_len
    suite = struct.unpack(">H", body[at:at + 2])[0]
    at += 3
    ext_len = struct.unpack(">H", body[at:at + 2])[0]
    at += 2
    extensions = {}
    end = at + ext_len
    while at < end:
        ext_type, length = struct.unpack(">HH", body[at:at + 4])
        extensions[ext_type] = body[at + 4:at + 4 + length]
        at += 4 + length
    return random, suite, extensions


HRR_MAGIC = bytes.fromhex(
    "cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c"
    "8a8339c")


def hrr_client_case(server_bin, tmp):
    """Raw client: P-256 share first, X25519 group only; the
    YEV server must retry for X25519 and complete."""
    server = YevServer(server_bin, tmp, "ec-leaf")
    ok = False
    detail = ""
    try:
        session_id = _os.urandom(32)
        private = _os.urandom(32)
        public = _x25519(private, (9).to_bytes(32, "little"))
        with socket.create_connection(("127.0.0.1", server.port),
                                      timeout=20) as sock:
            raw = _RawTls(sock)
            hello1 = _client_hello(
                session_id, [(23, b"\x04" + bytes(64))])
            raw.send_plain(22, hello1)
            retry = raw.read_handshake_plain()
            random, suite, extensions = _parse_server_hello(retry)
            assert random == HRR_MAGIC, "not a HelloRetryRequest"
            assert suite == 0x1303
            assert extensions[51] == struct.pack(">H", 29), \
                "retry did not select x25519"
            cookie_len = struct.unpack(">H",
                                       extensions[44][:2])[0]
            cookie = extensions[44][2:2 + cookie_len]
            assert cookie_len == len(extensions[44]) - 2
            hello2 = _client_hello(session_id, [(29, public)],
                                   cookie=cookie)
            transcript = (b"\xfe\x00\x00\x20"
                          + _hashlib.sha256(hello1).digest()
                          + retry + hello2)
            raw.send_plain(22, hello2)
            server_hello = raw.read_handshake_plain()
            _, suite, extensions = _parse_server_hello(server_hello)
            server_share = extensions[51][4:]
            transcript += server_hello
            shared = _x25519(private, server_share)
            handshake, c_hs, s_hs = _key_schedule(shared,
                                                  transcript)
            raw.set_keys(c_hs, s_hs)
            content_type, flight = raw.read_encrypted()
            assert content_type == 22
            # Split flight; verify server Finished.
            messages = []
            at = 0
            while at < len(flight):
                length = int.from_bytes(flight[at + 1:at + 4],
                                        "big")
                messages.append(flight[at:at + 4 + length])
                at += 4 + length
            assert [m[0] for m in messages] == [8, 11, 15, 20], \
                [m[0] for m in messages]
            transcript += b"".join(messages[:3])
            expected = _finished(s_hs, transcript)
            assert messages[3][4:] == expected, \
                "server Finished mismatch"
            transcript += messages[3]
            raw.send_plain(20, b"\x01")
            finished = b"\x14\x00\x00\x20" + _finished(c_hs,
                                                       transcript)
            raw.send_encrypted(22, finished)
            c_ap, s_ap = _app_secrets(handshake, transcript)
            raw.set_keys(c_ap, s_ap)
            raw.send_encrypted(23, b"ping-after-hrr\n")
            content_type, echoed = raw.read_encrypted()
            assert content_type == 23
            assert echoed == b"ping-after-hrr\n", echoed
            raw.send_encrypted(21, b"\x01\x00")
            ok = True
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
    out = server.finish()
    check("yev server HelloRetryRequest completion (raw client)",
          ok and "TLS SERVER OK" in out,
          f"{detail} server={out!r}")


def _ec_sign(private_scalar, message):
    p = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
    n = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    gx = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
    gy = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
    a = p - 3

    def add(p1, p2):
        if p1 is None:
            return p2
        if p2 is None:
            return p1
        x1, y1 = p1
        x2, y2 = p2
        if x1 == x2 and (y1 + y2) % p == 0:
            return None
        if p1 == p2:
            slope = (3 * x1 * x1 + a) * pow(2 * y1, p - 2, p) % p
        else:
            slope = (y2 - y1) * pow(x2 - x1, p - 2, p) % p
        x3 = (slope * slope - x1 - x2) % p
        return x3, (slope * (x1 - x3) - y1) % p

    def mul(k, point):
        result = None
        while k:
            if k & 1:
                result = add(result, point)
            point = add(point, point)
            k >>= 1
        return result

    digest = _hashlib.sha256(message).digest()
    e = int.from_bytes(digest, "big") % n
    while True:
        k = int.from_bytes(_os.urandom(32), "big") % (n - 1) + 1
        r = mul(k, (gx, gy))[0] % n
        if r == 0:
            continue
        s = pow(k, n - 2, n) * (e + r * private_scalar) % n
        if s:
            break

    def der_int(v):
        raw = v.to_bytes((v.bit_length() + 7) // 8 or 1, "big")
        if raw[0] & 0x80:
            raw = b"\x00" + raw
        return b"\x02" + bytes([len(raw)]) + raw

    body = der_int(r) + der_int(s)
    return b"\x30" + bytes([len(body)]) + body


def _pem_der(path):
    text = Path(path).read_text()
    body = "".join(line.strip() for line in text.splitlines()
                   if line and not line.startswith("-----"))
    return base64.b64decode(body)


def hrr_server_case(client_bin, tmp):
    """Raw server: retry the YEV client's first hello (which
    already has an X25519 share; a retry is still legal) and
    complete after the second."""
    port = free_port()
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(1)
    listener.settimeout(60)
    result = {}

    def serve():
        try:
            conn, _ = listener.accept()
            with conn:
                raw = _RawTls(conn)
                hello1 = raw.read_handshake_plain()
                body = hello1[4:]
                session_len = body[34]
                session_id = body[35:35 + session_len]
                cookie = _os.urandom(16)
                extensions = _ext(43, b"\x03\x04")
                extensions += _ext(51, struct.pack(">H", 29))
                extensions += _ext(44, struct.pack(">H", 16)
                                   + cookie)
                retry_body = (b"\x03\x03" + HRR_MAGIC
                              + bytes([len(session_id)])
                              + session_id
                              + struct.pack(">H", 0x1303) + b"\x00"
                              + struct.pack(">H", len(extensions))
                              + extensions)
                retry = (b"\x02"
                         + len(retry_body).to_bytes(3, "big")
                         + retry_body)
                raw.send_plain(22, retry)
                raw.send_plain(20, b"\x01")
                hello2 = raw.read_handshake_plain()
                # Extract the client's x25519 share and cookie.
                assert cookie in hello2, "cookie not echoed"
                # Find key_share extension by scanning for the
                # group+length pattern of a 32-byte share.
                client_share = None
                for i in range(len(hello2) - 35):
                    if hello2[i:i + 4] == struct.pack(">HH", 29, 32):
                        client_share = hello2[i + 4:i + 36]
                assert client_share is not None, hello2.hex()
                transcript = (b"\xfe\x00\x00\x20"
                              + _hashlib.sha256(hello1).digest()
                              + retry + hello2)
                private = _os.urandom(32)
                public = _x25519(private,
                                 (9).to_bytes(32, "little"))
                extensions = _ext(43, b"\x03\x04")
                extensions += _ext(
                    51, struct.pack(">HH", 29, 32) + public)
                sh_body = (b"\x03\x03" + _os.urandom(32)
                           + bytes([len(session_id)]) + session_id
                           + struct.pack(">H", 0x1303) + b"\x00"
                           + struct.pack(">H", len(extensions))
                           + extensions)
                server_hello = (b"\x02"
                                + len(sh_body).to_bytes(3, "big")
                                + sh_body)
                raw.send_plain(22, server_hello)
                raw.send_plain(20, b"\x01")
                transcript += server_hello
                shared = _x25519(private, client_share)
                handshake, c_hs, s_hs = _key_schedule(
                    shared, transcript)
                raw.set_keys(s_hs, c_hs)
                ee = b"\x08\x00\x00\x02\x00\x00"
                leaf_der = _pem_der(tmp / "ec-leaf.pem")
                ca_der = _pem_der(tmp / "ec-ca.pem")
                cert_list = b""
                for der in (leaf_der, ca_der):
                    cert_list += (len(der).to_bytes(3, "big") + der
                                  + b"\x00\x00")
                cert_body = (b"\x00"
                             + len(cert_list).to_bytes(3, "big")
                             + cert_list)
                certificate = (b"\x0b"
                               + len(cert_body).to_bytes(3, "big")
                               + cert_body)
                transcript += ee + certificate
                # EC private scalar via openssl text dump.
                text = subprocess.run(
                    ["openssl", "ec", "-in",
                     str(tmp / "ec-leaf.key"), "-text", "-noout"],
                    capture_output=True, text=True,
                    timeout=30).stdout
                priv_hex = ""
                capturing = False
                for line in text.splitlines():
                    if line.startswith("priv:"):
                        capturing = True
                        continue
                    if capturing:
                        if line.startswith("pub:"):
                            break
                        priv_hex += line.strip().replace(":", "")
                scalar = int(priv_hex, 16)
                signed = (b"\x20" * 64
                          + b"TLS 1.3, server CertificateVerify"
                          + b"\x00"
                          + _hashlib.sha256(transcript).digest())
                signature = _ec_sign(scalar, signed)
                cv_body = (struct.pack(">H", 0x0403)
                           + struct.pack(">H", len(signature))
                           + signature)
                cert_verify = (b"\x0f"
                               + len(cv_body).to_bytes(3, "big")
                               + cv_body)
                transcript += cert_verify
                finished = (b"\x14\x00\x00\x20"
                            + _finished(s_hs, transcript))
                transcript += finished
                raw.send_encrypted(
                    22, ee + certificate + cert_verify + finished)
                content_type, client_finished = \
                    raw.read_encrypted()
                assert content_type == 22
                assert client_finished[0] == 20
                assert client_finished[4:] == _finished(
                    c_hs, transcript), "client Finished mismatch"
                c_ap, s_ap = _app_secrets(handshake, transcript)
                raw.set_keys(s_ap, c_ap)
                content_type, data = raw.read_encrypted()
                result["received"] = data
                raw.send_encrypted(23, data)
                try:
                    raw.read_encrypted()
                except Exception:
                    pass
                result["ok"] = True
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    proc = subprocess.run(
        [str(client_bin), str(port), "localhost",
         str(tmp / "ec-ca.pem")],
        capture_output=True, text=True, timeout=120)
    thread.join(timeout=30)
    out = proc.stdout + proc.stderr
    check("yev client HelloRetryRequest completion (raw server)",
          proc.returncode == 0 and "TLS CLIENT OK" in out
          and result.get("ok")
          and result.get("received") == b"ping-from-yev\n",
          f"exit={proc.returncode} out={out!r} raw={result!r}")


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC} (run cargo build first)")
        return 2
    reference_checks()
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        binaries = {}
        for source, name in [("02_aes_gcm.yev", "vectors"),
                             ("tls_client.yev", "tls_client"),
                             ("tls_server.yev", "tls_server"),
                             ("tls_keyupdate.yev", "tls_keyupdate")]:
            binary = tmp / name
            build = subprocess.run(
                [str(YEVC), "build",
                 str(ROOT / "tests" / "tls" / source),
                 "-o", str(binary)],
                capture_output=True, text=True, timeout=300)
            if not check(f"build {source}", build.returncode == 0,
                         build.stdout + build.stderr):
                return 1
            binaries[name] = binary
        proc = subprocess.run([str(binaries["vectors"])],
                              capture_output=True, text=True,
                              timeout=300)
        summary = [ln for ln in proc.stdout.splitlines()
                   if "passed=" in ln]
        check("YEV AES-GCM/SHA-384/ECDSA vectors",
              proc.returncode == 0
              and "ALL CHECKS PASSED" in proc.stdout,
              proc.stdout + proc.stderr)
        print(f"     {summary[0] if summary else proc.stdout.strip()}")

        make_ca(tmp, "ec-ca", EC)
        make_ca(tmp, "rsa-ca", ["rsa:2048"])
        make_ca(tmp, "wrong-ca", EC)
        make_leaf(tmp, "ec-leaf", EC, "ec-ca")
        make_leaf(tmp, "rsa-leaf", ["rsa:2048"], "rsa-ca")
        make_expired_leaf(tmp)

        server = binaries["tls_server"]
        client = binaries["tls_client"]

        # YEV server <- openssl s_client, each suite forced.
        for suite in ["TLS_CHACHA20_POLY1305_SHA256",
                      "TLS_AES_128_GCM_SHA256",
                      "TLS_AES_256_GCM_SHA384"]:
            s_client_case(server, tmp,
                          f"yev server (EC) <- openssl {suite}",
                          "ec-leaf", suite)
        s_client_case(server, tmp,
                      "yev server (RSA) <- openssl AES-128-GCM",
                      "rsa-leaf", "TLS_AES_128_GCM_SHA256",
                      ca="rsa-ca")
        s_client_case(server, tmp,
                      "yev server (RSA) <- openssl AES-256-GCM",
                      "rsa-leaf", "TLS_AES_256_GCM_SHA384",
                      ca="rsa-ca")

        # YEV server <- Python ssl.
        python_client_case(server, tmp,
                           "yev server (EC) <- python default suite",
                           "ec-leaf")
        python_client_case(server, tmp,
                           "yev server (RSA) <- python default suite",
                           "rsa-leaf", ca="rsa-ca")
        python_client_case(server, tmp, "yev server ALPN",
                           "ec-leaf", alpn="yev-echo")
        python_client_case(server, tmp, "yev server 200KiB echo",
                           "ec-leaf",
                           payload=b"x" * 200000 + b"\n")
        # Wave 6: default range negotiates down to TLS 1.2;
        # rejection when pinned to 1.3 is covered in
        # run_tls12.py.
        python_client_case(server, tmp,
                           "yev server accepts TLS 1.2-only client",
                           "ec-leaf", expect_ok=True, tls12=True)

        # ALPN mismatch: server configured for yev-echo, client
        # offers something else.
        srv = YevServer(server, tmp, "ec-leaf", alpn="yev-echo")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(str(tmp / "ec-ca.pem"))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.set_alpn_protocols(["other-proto"])
        error = ""
        try:
            with socket.create_connection(("127.0.0.1", srv.port),
                                          timeout=20) as raw:
                with ctx.wrap_socket(raw,
                                     server_hostname="localhost"):
                    pass
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        out = srv.finish()
        check("yev server ALPN mismatch (configured) rejected",
              bool(error) and "ALPN" in out,
              f"error={error} server={out!r}")

        # Malformed ClientHello: garbage and truncated.
        for label, payload in [
                ("garbage bytes", b"\x16\x03\x01\x00\x05hello"),
                ("truncated ClientHello",
                 b"\x16\x03\x01\x00\x10\x01\x00\x00\x0c\x03\x03"
                 + b"\x00" * 8)]:
            srv = YevServer(server, tmp, "ec-leaf")
            with socket.create_connection(("127.0.0.1", srv.port),
                                          timeout=20) as raw:
                raw.sendall(payload)
                raw.shutdown(socket.SHUT_WR)
                try:
                    raw.recv(4096)
                except OSError:
                    pass
            out = srv.finish(timeout=20)
            check(f"yev server rejects {label}",
                  "TLS SERVER FAILED" in out
                  and "<TIMEOUT>" not in out, f"server={out!r}")

        # Mismatched cert/key fails at startup.
        srv = YevServer(server, tmp, "ec-leaf", key="rsa-leaf")
        out = srv.finish(timeout=20)
        check("yev server rejects mismatched cert/key",
              "does not match" in out, f"server={out!r}")

        # YEV client -> openssl s_server, each suite forced.
        for suite in ["TLS_AES_128_GCM_SHA256",
                      "TLS_AES_256_GCM_SHA384",
                      "TLS_CHACHA20_POLY1305_SHA256"]:
            s_server_case(client, tmp,
                          f"yev client -> openssl {suite}",
                          "ec-leaf", suite)
        s_server_case(client, tmp,
                      "yev client -> openssl RSA AES-256-GCM",
                      "rsa-leaf", "TLS_AES_256_GCM_SHA384",
                      ca="rsa-ca")

        # YEV client -> Python (default suite is AES-256).
        yev_client_case(client, tmp, "yev client -> python (EC)",
                        "ec-leaf", "ec-ca",
                        expect_cipher="TLS_AES_256_GCM_SHA384")
        yev_client_case(client, tmp, "yev client -> python (RSA)",
                        "rsa-leaf", "rsa-ca")
        yev_client_case(client, tmp, "yev client wrong CA rejected",
                        "ec-leaf", "wrong-ca", expect_ok=False)
        yev_client_case(client, tmp,
                        "yev client wrong hostname rejected",
                        "ec-leaf", "ec-ca",
                        server_name="wrong.example",
                        expect_ok=False)
        yev_client_case(client, tmp,
                        "yev client expired leaf rejected",
                        "exp-leaf", "ec-ca", expect_ok=False)

        # HelloRetryRequest completion, both directions,
        # against raw peers (openssl/Python never trigger it).
        hrr_client_case(server, tmp)
        hrr_server_case(client, tmp)

        # YEV <-> YEV with KeyUpdate both directions.
        srv = YevServer(server, tmp, "ec-leaf")
        proc = subprocess.run(
            [str(binaries["tls_keyupdate"]), str(srv.port),
             "localhost", str(tmp / "ec-ca.pem")],
            capture_output=True, text=True, timeout=120)
        out = srv.finish()
        check("yev <-> yev echo with KeyUpdate",
              proc.returncode == 0
              and "TLS KEYUPDATE OK" in proc.stdout
              and "TLS SERVER OK" in out,
              f"client={proc.stdout + proc.stderr!r} server={out!r}")

    passed = sum(CHECKS)
    print(f"tls server checks: {passed}/{len(CHECKS)} passed")
    if passed == len(CHECKS):
        print("CHECK TLS SERVER PASSED")
        return 0
    print("CHECK TLS SERVER FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
