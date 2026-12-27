#!/usr/bin/env python3
"""Closure batch 25 track B check: stage-6 bignum/scalar
constant-time timing tail.

Runs examples/closure25_b.yev (secret operations on the new
constant-time paths) and verifies every value against
independent Python references: pow() for Montgomery modexp /
inverse, pure-Python affine EC for P-256/384/521 public keys,
ECDH and ECDSA verification, RFC 8032 vectors plus the
verification equation for Ed25519/Ed448, a pure-Python
RFC 7748 ladder for X448, and RSA-2048 PSS/PKCS#1 decoding
via pow(sig, e, n). A source audit then asserts the secret
entry points no longer call the variable-time bignum/scalar
forms and that fe_freeze runs fixed rounds.
"""
import hashlib
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0
MSG = b"closure25-b constant-time trial"


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def run_example():
    r = subprocess.run(
        [YEVC, "run", os.path.join(ROOT, "examples",
                                   "closure25_b.yev")],
        capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise AssertionError(
            f"example rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


# ---- pure-Python EC (affine, independent of the YEV code) ----
CURVES = {
    "p256": (
        int("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff", 16),
        int("5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b", 16),
        int("ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551", 16),
        (int("6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296", 16),
         int("4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5", 16))),
    "p384": (
        int("fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffeffffffff0000000000000000ffffffff", 16),
        int("b3312fa7e23ee7e4988e056be3f82d19181d9c6efe8141120314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef", 16),
        int("ffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973", 16),
        (int("aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7", 16),
         int("3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f", 16))),
    "p521": (
        (1 << 521) - 1,
        int("0051953eb9618e1c9a1f929a21a0b68540eea2da725b99b315f3b8b489918ef109e156193951ec7e937b1652c0bd3bb1bf073573df883d2c34f1ef451fd46b503f00", 16),
        int("01fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffa51868783bf2f966b7fcc0148f709a5d03bb5c9b8899c47aebb6fb71e91386409", 16),
        (int("00c6858e06b70404e9cd9e3ecb662395b4429c648139053fb521f828af606b4d3dbaa14b5e77efe75928fe1dc127a2ffa8de3348b3c1856a429bf97e7e31c2e5bd66", 16),
         int("011839296a789a3bc0045c8a5fb42c7d1bd998f54449579b446817afbd17273e662c97ee72995ef42640c550b9013fad0761353c7086a272c24088be94769fd16650", 16))),
}


def ec_add(p, pt, qt):
    if pt is None:
        return qt
    if qt is None:
        return pt
    x1, y1 = pt
    x2, y2 = qt
    if x1 == x2 and (y1 + y2) % p == 0:
        return None
    if pt == qt:
        lam = (3 * x1 * x1 - 3) * pow(2 * y1, -1, p) % p
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, p) % p
    x = (lam * lam - x1 - x2) % p
    return x, (lam * (x1 - x) - y1) % p


def ec_mul(p, k, pt):
    r = None
    while k:
        if k & 1:
            r = ec_add(p, r, pt)
        pt = ec_add(p, pt, pt)
        k >>= 1
    return r


def ecdsa_verify(curve, pub_hex, r, s, digest):
    p, _b, n, g = CURVES[curve]
    raw = bytes.fromhex(pub_hex)
    size = (len(raw) - 1) // 2
    q = (int.from_bytes(raw[1:1 + size], "big"),
         int.from_bytes(raw[1 + size:], "big"))
    if not (1 <= r < n and 1 <= s < n):
        return False
    e = int.from_bytes(digest[:size], "big") % n
    w = pow(s, -1, n)
    pt = ec_add(p, ec_mul(p, e * w % n, g), ec_mul(p, r * w % n, q))
    return pt is not None and pt[0] % n == r and s <= n // 2


def x448(scalar, u_bytes):
    p = (1 << 448) - (1 << 224) - 1
    k = bytearray(scalar)
    k[0] &= 252
    k[55] |= 128
    k = int.from_bytes(k, "little")
    x1 = int.from_bytes(u_bytes, "little") % p
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    a24 = 39081
    for t in range(447, -1, -1):
        bit = (k >> t) & 1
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
        z2 = e * (aa + a24 * e) % p
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    return (x2 * pow(z2, -1, p) % p).to_bytes(56, "little")


def ed25519_verify(pub, msg, sig):
    p = (1 << 255) - 19
    d = -121665 * pow(121666, -1, p) % p
    order = (1 << 252) + 27742317777372353535851937790883648493

    def decode(enc):
        y = int.from_bytes(enc, "little") & ((1 << 255) - 1)
        sign = enc[31] >> 7
        u = (y * y - 1) % p
        v = (d * y * y + 1) % p
        x = u * pow(v, 3, p) * pow(u * pow(v, 7, p), (p - 5) // 8, p) % p
        if (v * x * x - u) % p != 0:
            x = x * pow(2, (p - 1) // 4, p) % p
        if x & 1 != sign:
            x = p - x
        return x, y

    def add(pt, qt):
        x1, y1 = pt
        x2, y2 = qt
        t = d * x1 * x2 * y1 * y2 % p
        return ((x1 * y2 + x2 * y1) * pow(1 + t, -1, p) % p,
                (y1 * y2 + x1 * x2) * pow(1 - t, -1, p) % p)

    def mul(k, pt):
        r = (0, 1)
        while k:
            if k & 1:
                r = add(r, pt)
            pt = add(pt, pt)
            k >>= 1
        return r

    base = decode(bytes([0x58] + [0x66] * 31))
    r_enc, s = sig[:32], int.from_bytes(sig[32:], "little")
    if s >= order:
        return False
    k = int.from_bytes(hashlib.sha512(r_enc + pub + msg).digest(),
                       "little") % order
    return mul(s, base) == add(decode(r_enc), mul(k, decode(pub)))


def ed448_verify(pub, msg, sig):
    p = (1 << 448) - (1 << 224) - 1
    d = -39081 % p
    order = int("3fffffffffffffffffffffffffffffffffffffffffffffffffffffff"
                "7cca23e9c44edb49aed63690216cc2728dc58f552378c292ab5844f3", 16)

    def decode(enc):
        y = int.from_bytes(enc[:56], "little")
        sign = enc[56] >> 7
        u = (1 - y * y) % p
        v = (1 - d * y * y) % p
        x2 = u * pow(v, -1, p) % p
        x = pow(x2, (p + 1) // 4, p)
        if x & 1 != sign:
            x = p - x
        return x, y

    def add(pt, qt):
        x1, y1 = pt
        x2, y2 = qt
        t = d * x1 * x2 * y1 * y2 % p
        return ((x1 * y2 + x2 * y1) * pow(1 + t, -1, p) % p,
                (y1 * y2 - x1 * x2) * pow(1 - t, -1, p) % p)

    def mul(k, pt):
        r = (0, 1)
        while k:
            if k & 1:
                r = add(r, pt)
            pt = add(pt, pt)
            k >>= 1
        return r

    def dom(data):
        return hashlib.shake_256(b"SigEd448\x00\x00" + data).digest(114)

    base = decode(bytes.fromhex(
        "14fa30f25b790898adc8d74e2c13bdfdc4397ce61cffd33ad7c2a0051e9c7887"
        "4098a36c7373ea4b62c7c9563720768824bcb66e71463f6900"))
    r_enc, s = sig[:57], int.from_bytes(sig[57:], "little")
    if s >= order:
        return False
    k = int.from_bytes(dom(r_enc + pub + msg), "little") % order
    return mul(s, base) == add(decode(r_enc), mul(k, decode(pub)))


def mgf1(seed, length):
    out = b""
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
        counter += 1
    return out[:length]


def main():
    out = run_example()

    m = int("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff", 16)
    base = int("1234567890abcdef" * 4, 16)
    exp = int("fedcba0987654321" * 4, 16)
    check(out["modexp"] == format(pow(base, exp, m), "064x"),
          "Montgomery modexp_ct matches pow()")
    check(out["modinv"] == format(pow(base, -1, m), "064x"),
          "modinv_prime_ct matches pow() inverse")
    check(out["modexp_even_none"] == "-1",
          "even modulus refused by modexp_ct")

    priv = {
        "p256": int("c9afa9d845ba75166b5c2157670d1d5145d8a97a3f1d2c4b5a69788776655443", 16),
        "p384": int("c9afa9d845ba75166b5c2157670d1d5145d8a97a3f1d2c4b5a69788776655443c9afa9d845ba75166b5c2157670d1d51", 16),
        "p521": int("01c9afa9d845ba75166b5c2157670d1d5145d8a97a3f1d2c4b5a69788776655443c9afa9d845ba75166b5c2157670d1d5145d8a97a3f1d2c4b5a69788776655443", 16),
    }
    digests = {"p256": hashlib.sha256(MSG).digest(),
               "p384": hashlib.sha384(MSG).digest(),
               "p521": hashlib.sha512(MSG).digest()}
    for curve in ("p256", "p384", "p521"):
        p, _b, _n, g = CURVES[curve]
        qx, qy = ec_mul(p, priv[curve], g)
        size = (p.bit_length() + 7) // 8
        want = "04" + format(qx, f"0{2 * size}x") + format(qy, f"0{2 * size}x")
        check(out[f"{curve}_pub"] == want,
              f"{curve} public key (CT scalar mul) matches Python EC")
        r = int(out[f"{curve}_sig_r"], 16)
        s = int(out[f"{curve}_sig_s"], 16)
        check(ecdsa_verify(curve, out[f"{curve}_pub"], r, s,
                           digests[curve]),
              f"{curve} ECDSA signature verifies, low-s")
    peer_priv = int("1234567890abcdef" * 4, 16) - 1
    p, _b, _n, g = CURVES["p256"]
    shared = ec_mul(p, priv["p256"], ec_mul(p, peer_priv, g))[0]
    check(out["p256_shared"] == format(shared, "064x"),
          "P-256 ECDH shared secret matches Python EC")
    check(out["p256_priv_zero_none"] == "<none>"
          and out["p256_priv_n_none"] == "<none>",
          "out-of-range private keys refused")

    check(out["ed25519_pub"] ==
          "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
          "Ed25519 public key is the RFC 8032 TEST 1 value")
    check(out["ed25519_sig_empty"].startswith(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901"),
        "Ed25519 empty-message signature is the RFC 8032 value")
    check(ed25519_verify(bytes.fromhex(out["ed25519_pub"]), MSG,
                         bytes.fromhex(out["ed25519_sig"])),
          "Ed25519 trial signature verifies (Python equation)")
    check(ed448_verify(bytes.fromhex(out["ed448_pub"]), b"",
                       bytes.fromhex(out["ed448_sig_empty"])),
          "Ed448 empty-message signature verifies (Python equation)")
    check(ed448_verify(bytes.fromhex(out["ed448_pub"]), MSG,
                       bytes.fromhex(out["ed448_sig"])),
          "Ed448 trial signature verifies (Python equation)")

    check(out["x25519"] ==
          "c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552",
          "X25519 RFC 7748 vector (branchless fe_freeze)")
    scalar = bytes.fromhex(
        "3d262aa27c9519a63c8d7a38d0d3a91e0a6d0a9c1e1b3c5d7f90a2b4c6d8e0f1"
        "02030405060708090a0b0c0d0e0f10111213141516171819")
    u = bytes.fromhex(
        "e5210f12786811d3f4b7959d0538ae2c31dbe7106fc03c3efc4cd549c715a493"
        "e5210f12786811d3f4b7959d0538ae2c31dbe7106fc03c3e")
    check(out["x448"] == x448(scalar, u).hex(),
          "X448 CT ladder matches Python RFC 7748 ladder")
    check(out["x448_pub"] == x448(scalar, (5).to_bytes(56, "little")).hex(),
          "X448 public key matches Python ladder")

    # RSA: fixture key is embedded in the example; recover n, e
    # from it and decode both signatures with pow(sig, e, n).
    src = open(os.path.join(ROOT, "examples", "closure25_b.yev")).read()
    rsa_n = int(re.search(r'rsa_n = bn_hex\(&"([0-9a-f]+)"\)', src).group(1), 16)
    check(out["rsa_pss_direct"] == out["rsa_pss_crt"],
          "RSA-PSS direct and CRT signatures identical")
    sig = int(out["rsa_pss_crt"], 16)
    em = pow(sig, 65537, rsa_n).to_bytes(256, "big")
    check(em[-1] == 0xBC, "RSA-PSS trailer byte")
    h = em[-33:-1]
    masked = em[:-33]
    db = bytearray(a ^ b for a, b in zip(masked, mgf1(h, len(masked))))
    db[0] &= 0x7F  # top bit cleared in maskedDB (2047-bit EM)
    db = bytes(db)
    check(db[:len(db) - 33] == bytes(len(db) - 33)
          and db[len(db) - 33] == 1,
          "RSA-PSS padding structure (zero PS, 0x01, 32-byte salt)")
    salt = db[-32:]
    check(h == hashlib.sha256(
        b"\x00" * 8 + hashlib.sha256(MSG).digest() + salt).digest(),
          "RSA-PSS hash over message and recovered salt")
    sig = int(out["rsa_pkcs1_crt"], 16)
    em = pow(sig, 65537, rsa_n).to_bytes(256, "big")
    tail = bytes.fromhex("3031300d060960864801650304020105000420") \
        + hashlib.sha256(MSG).digest()
    check(em[:2] == b"\x00\x01" and em[-len(tail):] == tail
          and set(em[2:-len(tail) - 1]) == {0xFF}
          and em[-len(tail) - 1] == 0,
          "RSA PKCS#1 v1.5 CRT signature decodes correctly")

    # Source audit: secret entry points must not call the
    # variable-time forms; verification may (public scalars).
    crypto = open(os.path.join(ROOT, "std", "crypto.yev")).read()
    tls = open(os.path.join(ROOT, "std", "tls.yev")).read()
    secret_fns = [
        "rsa_pss_sha256_sign", "rsa_pss_sha256_sign_crt",
        "rsa_pkcs1_sha256_sign_crt", "crypto_rsa_crt_private",
        "ecdsa_p256_sha256_sign", "ecdsa_p256_sign_hash",
        "ecdsa_p384_sign_hash", "ecdsa_p521_sign_hash",
        "p256_public_key", "p256_shared", "p384_public_key",
        "p384_shared", "p521_public_key", "p521_shared",
        "ed25519_public_key", "ed25519_sign",
        "ed448_public_key", "ed448_sign", "x448_raw",
        "crypto_rfc6979_k", "crypto_rfc6979_k384",
        "crypto_rfc6979_k521",
    ]
    banned = ["crypto_bn_modexp(", "crypto_bn_modinv_prime(",
              "crypto_p256_scalar_mul(", "crypto_ec_scalar_mul(",
              "crypto_ed_scalar_mul(", "crypto_ed448_scalar_mul(",
              "crypto_bn_divmod(", "crypto_bn_mod(",
              "crypto_bn_modmul(", "crypto_bn_cmp("]
    for name in secret_fns:
        i = crypto.index(f"fn {name}(")
        body = crypto[i:crypto.index("\n}\n", i)]
        hits = [b for b in banned if b in body]
        check(not hits, f"{name} uses only constant-time paths",
              f"found {hits}")
    check("crypto_p256_scalar_mul(&key.ec_private" not in tls
          and "crypto_ec_scalar_mul_affine_ct(&key.ec_private" in tls,
          "TLS server EC private key check uses CT scalar mul")
    freeze = crypto[crypto.index("fn crypto_fe_freeze("):]
    freeze = freeze[:freeze.index("\n}\n")]
    check("while rounds < 8" in freeze
          and "carry != 0 && rounds" not in freeze,
          "fe_freeze runs fixed rounds, no carry early exit")
    check("crypto_ct_mont_mul" in crypto
          and "add-2015-rcb" in crypto,
          "Montgomery multiplication + complete addition present")

    print(f"closure25-b: {CHECKS}/{CHECKS} checks passed")


if __name__ == "__main__":
    main()
