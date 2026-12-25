#!/usr/bin/env python3
"""TLS-wave verification for std/crypto.yev + std/x509.yev +
std/tls.yev.

1. Independent Python references re-derive the RFC 7748 X25519,
   RFC 5869 HKDF-SHA256 and RFC 8439 ChaCha20-Poly1305 values
   that tests/tls/01_vectors.yev asserts byte-for-byte.
2. The YEV vector program is built with yevc and run.
3. The YEV TLS 1.3 client (tests/tls/tls_client.yev) is run
   against real local servers with certificates generated here
   by OpenSSL:
   * Python ssl echo servers (TLS 1.3; the client offers
     AES-128-GCM, AES-256-GCM-SHA384 and ChaCha20-Poly1305,
     Python picks AES-256-GCM-SHA384) with an RSA leaf /
     RSA CA, an EC P-256 leaf / RSA CA, and an RSA leaf /
     EC P-256 CA, so both CertificateVerify algorithms and
     both chain signature algorithms run;
   * `openssl s_server` (TLS 1.3, ChaCha20-Poly1305 only),
     app-data round-trip both directions;
   * ALPN negotiation;
   * wrong-CA and wrong-hostname connections must FAIL.
   There is no skip-verify mode to test around: tls_connect
   always verifies chain + hostname against the supplied PEM.

Usage: python3 tests/tls/run_tls.py   (yevc must be built)
Exit 0 only when every check passes.
"""
import hashlib
import hmac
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
    CHECKS.append(cond)
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


# ---------- independent references ----------

def ref_x25519(k, u):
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


def ref_hkdf(salt, ikm, info, length):
    prk = hmac.new(salt or bytes(32), ikm, hashlib.sha256).digest()
    okm, t = b"", b""
    for i in range(1, 256):
        if len(okm) >= length:
            break
        t = hmac.new(prk, t + info + bytes([i]),
                     hashlib.sha256).digest()
        okm += t
    return prk, okm[:length]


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


def ref_chacha_block(key, nonce, counter):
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


def ref_poly1305(msg, key):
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


def reference_checks():
    h = bytes.fromhex
    check("ref x25519 vec1 (RFC 7748 5.2)", ref_x25519(
        h("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4"),
        h("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c"),
    ).hex() == "c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")
    check("ref x25519 alice pub (RFC 7748 6.1)", ref_x25519(
        h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"),
        (9).to_bytes(32, "little"),
    ).hex() == "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
    prk, okm = ref_hkdf(h("000102030405060708090a0b0c"),
                        bytes([0x0B] * 22),
                        h("f0f1f2f3f4f5f6f7f8f9"), 42)
    check("ref hkdf case1 (RFC 5869)",
          prk.hex() == "077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5"
          and okm.hex() == "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865")
    prk3, okm3 = ref_hkdf(b"", bytes([0x0B] * 22), b"", 42)
    check("ref hkdf case3 (RFC 5869)",
          prk3.hex() == "19ef24a32c717b167f33a91d6f648bdf96596776afdb6377ac434c1c293ccb04"
          and okm3.hex() == "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8")
    check("ref poly1305 (RFC 8439 2.5.2)", ref_poly1305(
        b"Cryptographic Forum Research Group",
        h("85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b"),
    ).hex() == "a8061dc1305136c6c22b8baf0c0127a9")
    key = h("808182838485868788898a8b8c8d8e8f909192939495969798999a9b9c9d9e9f")
    nonce = h("070000004041424344454647")
    aad = h("50515253c0c1c2c3c4c5c6c7")
    plain = (b"Ladies and Gentlemen of the class of '99: If I could "
             b"offer you only one tip for the future, sunscreen "
             b"would be it.")
    ct = b""
    for i in range(0, len(plain), 64):
        ks = ref_chacha_block(key, nonce, 1 + i // 64)
        ct += bytes(a ^ b for a, b in zip(plain[i:i + 64], ks))
    mac_data = (aad + bytes((16 - len(aad) % 16) % 16) + ct
                + bytes((16 - len(ct) % 16) % 16)
                + struct.pack("<QQ", len(aad), len(ct)))
    tag = ref_poly1305(mac_data, ref_chacha_block(key, nonce, 0)[:32])
    check("ref chacha20-poly1305 (RFC 8439 2.8.2)",
          (ct + tag).hex() == "d31a8d34648e60db7b86afbc53ef7ec2a4aded51296e08fea9e2b5a736ee62d63dbea45e8ca9671282fafb69da92728b1a71de0a9e060b2905d6a5b67ecd3b3692ddbd7f2d778b8c9803aee328091b58fab324e4fad675945585808b4831d7bc3ff4def08e4b7a9de576d26586cec64b61161ae10b594f09e26a7e902ecbd0600691")


# ---------- certificate generation ----------

def openssl(*args, cwd):
    proc = subprocess.run(["openssl", *args], cwd=cwd,
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"openssl {args[0]} failed: {proc.stderr}")
    return proc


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


# ---------- servers ----------

class EchoServer(threading.Thread):
    """One-connection Python ssl echo server, TLS 1.3."""

    def __init__(self, tmp, leaf, ca, alpn=None):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        self.ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        # Python ssl cannot restrict TLS 1.3 suites; the test
        # asserts one of the three offered suites negotiated
        # (in practice AES-256-GCM-SHA384).
        chain = tmp / f"{leaf}-chain.pem"
        chain.write_text((tmp / f"{leaf}.pem").read_text()
                         + (tmp / f"{ca}.pem").read_text())
        self.ctx.load_cert_chain(str(chain), str(tmp / f"{leaf}.key"))
        if alpn:
            self.ctx.set_alpn_protocols([alpn])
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
                # Let the client close first.
                try:
                    while conn.recv(4096):
                        pass
                except (ssl.SSLError, OSError):
                    pass
        except Exception as exc:  # handshake rejections land here
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.sock.close()


def run_client(binary, port, server_name, ca_pem, alpn=None):
    args = [str(binary), str(port), server_name, str(ca_pem)]
    if alpn:
        args.append(alpn)
    started = time.time()
    proc = subprocess.run(args, capture_output=True, text=True,
                          timeout=120)
    return proc, time.time() - started


def echo_case(binary, tmp, name, leaf, ca, anchor, server_name,
              expect_ok, alpn=None):
    server = EchoServer(tmp, leaf, ca, alpn=alpn)
    server.start()
    proc, elapsed = run_client(binary, server.port, server_name,
                               tmp / f"{anchor}.pem", alpn)
    server.join(timeout=30)
    out = proc.stdout + proc.stderr
    if expect_ok:
        ok = (proc.returncode == 0 and "TLS CLIENT OK" in out
              and server.received == b"ping-from-yev\n"
              and server.cipher in (
                  "TLS_AES_128_GCM_SHA256",
                  "TLS_AES_256_GCM_SHA384",
                  "TLS_CHACHA20_POLY1305_SHA256"))
        if alpn:
            ok = ok and f"alpn={alpn}" in out
        check(name, ok,
              f"exit={proc.returncode} out={out!r} "
              f"server_rx={server.received!r} cipher={server.cipher}")
    else:
        ok = (proc.returncode != 0 and "TLS FAILED" in out
              and "TLS CLIENT OK" not in out
              and server.received == b"")
        check(name, ok,
              f"exit={proc.returncode} out={out!r} "
              f"server_rx={server.received!r}")
    print(f"     ({elapsed:.1f}s) {out.strip().splitlines()[-1] if out.strip() else ''}")


def s_server_case(binary, tmp, leaf, ca):
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    server = subprocess.Popen(
        ["openssl", "s_server", "-accept", str(port),
         "-cert", str(tmp / f"{leaf}.pem"),
         "-key", str(tmp / f"{leaf}.key"),
         "-cert_chain", str(tmp / f"{ca}.pem"),
         "-tls1_3", "-ciphersuites", "TLS_CHACHA20_POLY1305_SHA256",
         "-naccept", "1"],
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
        proc, elapsed = run_client(binary, port, "localhost",
                                   tmp / f"{ca}.pem")
    finally:
        try:
            log, _ = server.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            server.kill()
            log, _ = server.communicate()
    out = proc.stdout + proc.stderr
    ok = (proc.returncode == 0 and "TLS CLIENT OK" in out
          and "ping-from-yev" in log
          and "TLS_CHACHA20_POLY1305_SHA256" in log)
    check(f"openssl s_server app-data ({leaf})", ok,
          f"exit={proc.returncode} out={out!r} log_tail={log[-800:]!r}")
    print(f"     ({elapsed:.1f}s)")


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC} (run cargo build first)")
        return 2
    reference_checks()
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        for source, name in [("01_vectors.yev", "vectors"),
                             ("tls_client.yev", "tls_client"),
                             ("x509_probe.yev", "x509_probe")]:
            binary = tmp / name
            build = subprocess.run(
                [str(YEVC), "build",
                 str(ROOT / "tests" / "tls" / source),
                 "-o", str(binary)],
                capture_output=True, text=True, timeout=300)
            if not check(f"build {source}", build.returncode == 0,
                         build.stdout + build.stderr):
                return 1
        proc = subprocess.run([str(tmp / "vectors")],
                              capture_output=True, text=True,
                              timeout=300)
        summary = [ln for ln in proc.stdout.splitlines()
                   if "passed=" in ln]
        check("YEV RFC vectors", proc.returncode == 0
              and "ALL CHECKS PASSED" in proc.stdout,
              proc.stdout + proc.stderr)
        print(f"     {summary[0] if summary else proc.stdout.strip()}")

        EC = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
        # Same vectors through the transitional --linker=cc
        # runtime (runtime/yev_rt.s os_random).
        build = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "tests" / "tls" / "01_vectors.yev"),
             "-o", str(tmp / "vectors_cc"), "--linker=cc"],
            capture_output=True, text=True, timeout=300)
        proc_cc = subprocess.run([str(tmp / "vectors_cc")],
                                 capture_output=True, text=True,
                                 timeout=300) if build.returncode == 0 \
            else build
        check("YEV RFC vectors via --linker=cc runtime",
              proc_cc.returncode == 0
              and "ALL CHECKS PASSED" in proc_cc.stdout,
              proc_cc.stdout + proc_cc.stderr)

        make_ca(tmp, "rsa-ca", ["rsa:2048"])
        make_ca(tmp, "ec-ca", EC)
        make_ca(tmp, "wrong-ca", ["rsa:2048"])
        make_leaf(tmp, "rsa-leaf", ["rsa:2048"], "rsa-ca")
        make_leaf(tmp, "ec-leaf", EC, "rsa-ca")
        make_leaf(tmp, "rsa-leaf-ec-ca", ["rsa:2048"], "ec-ca")

        client = tmp / "tls_client"
        echo_case(client, tmp, "echo RSA leaf / RSA CA",
                  "rsa-leaf", "rsa-ca", "rsa-ca", "localhost", True)
        echo_case(client, tmp, "echo EC leaf / RSA CA",
                  "ec-leaf", "rsa-ca", "rsa-ca", "localhost", True)
        echo_case(client, tmp, "echo RSA leaf / EC CA",
                  "rsa-leaf-ec-ca", "ec-ca", "ec-ca", "localhost",
                  True)
        echo_case(client, tmp, "echo with ALPN",
                  "rsa-leaf", "rsa-ca", "rsa-ca", "localhost", True,
                  alpn="yev-echo")
        echo_case(client, tmp, "wrong CA rejected",
                  "rsa-leaf", "rsa-ca", "wrong-ca", "localhost",
                  False)
        echo_case(client, tmp, "wrong hostname rejected",
                  "rsa-leaf", "rsa-ca", "rsa-ca", "wrong.example",
                  False)
        # Validity window: same chain at now / +10 days / -10 days.
        probe = tmp / "x509_probe"
        now = int(time.time())
        for label, epoch, expect_ok in [
                ("x509 chain valid now", now, True),
                ("x509 expired chain rejected", now + 10 * 86400,
                 False),
                ("x509 not-yet-valid chain rejected",
                 now - 10 * 86400, False)]:
            proc = subprocess.run(
                [str(probe), str(tmp / "rsa-leaf.pem"),
                 str(tmp / "rsa-ca.pem"), "localhost", str(epoch)],
                capture_output=True, text=True, timeout=120)
            ok = (proc.returncode == 0) == expect_ok and (
                "X509 OK" in proc.stdout if expect_ok
                else "X509 REJECTED" in proc.stdout)
            check(label, ok, proc.stdout + proc.stderr)
            print(f"     {proc.stdout.strip()}")

        s_server_case(client, tmp, "rsa-leaf", "rsa-ca")
        s_server_case(client, tmp, "ec-leaf", "rsa-ca")

    passed = sum(CHECKS)
    print(f"tls checks: {passed}/{len(CHECKS)} passed")
    if passed == len(CHECKS):
        print("CHECK TLS PASSED")
        return 0
    print("CHECK TLS FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
