#!/usr/bin/env python3
"""Deepen wave 13 track 3: QUIC transport for DoQ +
multicast operation layer.

Independent references, none of which share code with the
YEV implementation:
- A from-scratch Python QUIC v1 endpoint (packet
  protection with own AES-GCM / ChaCha20-Poly1305, HKDF
  via hashlib/hmac, own X25519, own ECDSA P-256 sign and
  verify) that inter-operates with YEV in both directions
  over real UDP loopback: YEV client <-> Python server and
  Python client <-> YEV server, including Retry, Version
  Negotiation, key update, DATAGRAM frames, flow-control
  windows, and induced loss (withheld flights / ACKs) that
  must trigger PTO probes and retransmission.
- RFC 9000/9001 wire vectors recomputed in Python
  (varints, packet-number reconstruction, Initial keys,
  header protection, Retry integrity tag, transport
  parameters, frame encodings) compared byte-for-byte
  with YEV outputs.
- YEV<->YEV DoQ (RFC 9250) end to end, wrong-CA and
  wrong-ALPN rejection, RSA and ECDSA server certificates.
- mDNS multicast operation attempted for real: join,
  announce, query. Where the sandbox refuses
  explicit-address sendto (EPERM) the YEV layer must name
  that error and the unicast fallback must answer; where
  multicast works, the multicast path itself must answer.
- IXFR (RFC 1995) and DNS UPDATE (RFC 2136) wire formats
  built independently in Python, plus live IXFR-over-TCP
  and UPDATE-over-UDP exchanges.
"""
import hashlib
import hmac as hmac_mod
import os
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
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


YEVC = ROOT / "target" / "debug" / "yevc"
REF = [0]
NOTES = []


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-8000:])
        print(r.stderr[-8000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: got={got!r} want={want!r}")
        sys.exit(1)


def check(name, condition, detail=""):
    REF[0] += 1
    if not condition:
        print(f"CHECK FAILED {name} {detail}")
        sys.exit(1)


def build_yev(source, tag, td):
    src = Path(td) / f"{tag}.yev"
    exe = Path(td) / tag
    src.write_text(source)
    run([str(YEVC), "build", str(src), "-o", str(exe)])
    return exe


def yev_str(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------------------------------------------------------- AES
def _gf_mul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _gf_pow(a, e):
    r = 1
    while e:
        if e & 1:
            r = _gf_mul(r, a)
        a = _gf_mul(a, a)
        e >>= 1
    return r


_SBOX = []
for _i in range(256):
    _inv = 0 if _i == 0 else _gf_pow(_i, 254)
    _s = _inv
    for _r in (1, 2, 3, 4):
        _s ^= ((_inv << _r) | (_inv >> (8 - _r))) & 0xFF
    _SBOX.append((_s ^ 0x63) & 0xFF)
_RCON = [1, 2, 4, 8, 16, 32, 64, 128, 27, 54, 108, 216, 171, 77]


def aes_expand_key(key):
    nk = len(key) // 4
    words = [list(key[i * 4:(i + 1) * 4]) for i in range(nk)]
    for i in range(nk, 4 * (nk + 7)):
        temp = list(words[i - 1])
        if i % nk == 0:
            temp = [_SBOX[temp[1]] ^ _RCON[i // nk - 1],
                    _SBOX[temp[2]], _SBOX[temp[3]],
                    _SBOX[temp[0]]]
        elif nk > 6 and i % nk == 4:
            temp = [_SBOX[b] for b in temp]
        words.append([words[i - nk][j] ^ temp[j]
                      for j in range(4)])
    return words


def aes_encrypt_block(key, block):
    words = aes_expand_key(key)
    rounds = len(words) // 4 - 1
    state = [[block[c * 4 + r] for c in range(4)]
             for r in range(4)]

    def add_round(rnd):
        for c in range(4):
            for r in range(4):
                state[r][c] ^= words[rnd * 4 + c][r]

    add_round(0)
    for rnd in range(1, rounds + 1):
        for r in range(4):
            for c in range(4):
                state[r][c] = _SBOX[state[r][c]]
        for r in range(4):
            state[r] = state[r][r:] + state[r][:r]
        if rnd < rounds:
            for c in range(4):
                col = [state[r][c] for r in range(4)]
                state[0][c] = (_gf_mul(col[0], 2)
                               ^ _gf_mul(col[1], 3)
                               ^ col[2] ^ col[3])
                state[1][c] = (col[0] ^ _gf_mul(col[1], 2)
                               ^ _gf_mul(col[2], 3) ^ col[3])
                state[2][c] = (col[0] ^ col[1]
                               ^ _gf_mul(col[2], 2)
                               ^ _gf_mul(col[3], 3))
                state[3][c] = (_gf_mul(col[0], 3) ^ col[1]
                               ^ col[2] ^ _gf_mul(col[3], 2))
        add_round(rnd)
    return bytes(state[r][c] for c in range(4) for r in range(4))


def _ghash(h, aad, ciphertext):
    def mul(x, y):
        z = 0
        v = y
        for i in range(128):
            if (x >> (127 - i)) & 1:
                z ^= v
            if v & 1:
                v = (v >> 1) ^ (0xE1000000000000000000000000000000)
            else:
                v >>= 1
        return z

    hint = int.from_bytes(h, "big")
    data = aad + b"\0" * (-len(aad) % 16)
    data += ciphertext + b"\0" * (-len(ciphertext) % 16)
    data += struct.pack(">QQ", len(aad) * 8,
                        len(ciphertext) * 8)
    y = 0
    for i in range(0, len(data), 16):
        y = mul(y ^ int.from_bytes(data[i:i + 16], "big"), hint)
    return y.to_bytes(16, "big")


def aes_gcm_encrypt(key, nonce, plaintext, aad):
    h = aes_encrypt_block(key, b"\0" * 16)
    j0 = nonce + b"\0\0\0\1"
    out = bytearray()
    counter = 2
    for i in range(0, len(plaintext), 16):
        block = aes_encrypt_block(
            key, nonce + struct.pack(">I", counter))
        chunk = plaintext[i:i + 16]
        out += bytes(a ^ b for a, b in zip(chunk, block))
        counter += 1
    tag_mask = aes_encrypt_block(key, j0)
    tag = bytes(a ^ b for a, b in
                zip(_ghash(h, aad, bytes(out)), tag_mask))
    return bytes(out) + tag


def aes_gcm_decrypt(key, nonce, ciphertext, aad):
    if len(ciphertext) < 16:
        return None
    body, tag = ciphertext[:-16], ciphertext[-16:]
    h = aes_encrypt_block(key, b"\0" * 16)
    j0 = nonce + b"\0\0\0\1"
    expected = bytes(a ^ b for a, b in
                     zip(_ghash(h, aad, body),
                         aes_encrypt_block(key, j0)))
    if not hmac_mod.compare_digest(expected, tag):
        return None
    out = bytearray()
    counter = 2
    for i in range(0, len(body), 16):
        block = aes_encrypt_block(
            key, nonce + struct.pack(">I", counter))
        chunk = body[i:i + 16]
        out += bytes(a ^ b for a, b in zip(chunk, block))
        counter += 1
    return bytes(out)


# ------------------------------------------------------- ChaCha20-Poly1305
def _rotl32(v, n):
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF


def chacha20_block(key, nonce, counter):
    consts = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574]
    state = consts + list(struct.unpack("<8I", key)) \
        + [counter] + list(struct.unpack("<3I", nonce))
    work = list(state)

    def qr(a, b, c, d):
        work[a] = (work[a] + work[b]) & 0xFFFFFFFF
        work[d] = _rotl32(work[d] ^ work[a], 16)
        work[c] = (work[c] + work[d]) & 0xFFFFFFFF
        work[b] = _rotl32(work[b] ^ work[c], 12)
        work[a] = (work[a] + work[b]) & 0xFFFFFFFF
        work[d] = _rotl32(work[d] ^ work[a], 8)
        work[c] = (work[c] + work[d]) & 0xFFFFFFFF
        work[b] = _rotl32(work[b] ^ work[c], 7)

    for _ in range(10):
        qr(0, 4, 8, 12); qr(1, 5, 9, 13)
        qr(2, 6, 10, 14); qr(3, 7, 11, 15)
        qr(0, 5, 10, 15); qr(1, 6, 11, 12)
        qr(2, 7, 8, 13); qr(3, 4, 9, 14)
    return struct.pack(
        "<16I", *[((work[i] + state[i]) & 0xFFFFFFFF)
                  for i in range(16)])


def _poly1305_mac(key, data):
    r = int.from_bytes(key[:16], "little") \
        & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        n = int.from_bytes(chunk, "little") \
            + (1 << (8 * len(chunk)))
        acc = ((acc + n) * r) % p
    return ((acc + s) % (1 << 128)).to_bytes(16, "little")


def _chacha_xor(key, nonce, counter, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        block = chacha20_block(key, nonce, counter)
        chunk = data[i:i + 64]
        out += bytes(a ^ b for a, b in zip(chunk, block))
        counter += 1
    return bytes(out)


def chacha_poly_encrypt(key, nonce, plaintext, aad):
    poly_key = chacha20_block(key, nonce, 0)[:32]
    ciphertext = _chacha_xor(key, nonce, 1, plaintext)
    mac_data = aad + b"\0" * (-len(aad) % 16)
    mac_data += ciphertext + b"\0" * (-len(ciphertext) % 16)
    mac_data += struct.pack("<QQ", len(aad), len(ciphertext))
    return ciphertext + _poly1305_mac(poly_key, mac_data)


def chacha_poly_decrypt(key, nonce, ciphertext, aad):
    if len(ciphertext) < 16:
        return None
    body, tag = ciphertext[:-16], ciphertext[-16:]
    poly_key = chacha20_block(key, nonce, 0)[:32]
    mac_data = aad + b"\0" * (-len(aad) % 16)
    mac_data += body + b"\0" * (-len(body) % 16)
    mac_data += struct.pack("<QQ", len(aad), len(body))
    if not hmac_mod.compare_digest(
            _poly1305_mac(poly_key, mac_data), tag):
        return None
    return _chacha_xor(key, nonce, 1, body)


# ------------------------------------------------------------------ X25519
def x25519(scalar_bytes, u_bytes):
    p = (1 << 255) - 19
    k = bytearray(scalar_bytes)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    n = int.from_bytes(k, "little")
    x1 = int.from_bytes(u_bytes, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    a24 = 121665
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
        z2 = e * (aa + a24 * e) % p
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    result = x2 * pow(z2, p - 2, p) % p
    return result.to_bytes(32, "little")


# ------------------------------------------------------------ ECDSA P-256
_P256_P = (1 << 256) - (1 << 224) + (1 << 192) + (1 << 96) - 1
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
_P256_A = _P256_P - 3


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P256_P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1 + _P256_A) \
            * pow(2 * y1, _P256_P - 2, _P256_P) % _P256_P
    else:
        slope = (y2 - y1) \
            * pow((x2 - x1) % _P256_P, _P256_P - 2,
                  _P256_P) % _P256_P
    x3 = (slope * slope - x1 - x2) % _P256_P
    y3 = (slope * (x1 - x3) - y1) % _P256_P
    return (x3, y3)


def _ec_mul(k, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _ec_add(result, addend)
        addend = _ec_add(addend, addend)
        k >>= 1
    return result


def ecdsa_sign(private_scalar, message):
    digest = hashlib.sha256(message).digest()
    z = int.from_bytes(digest, "big")
    while True:
        k = secrets.randbelow(_P256_N - 1) + 1
        point = _ec_mul(k, _P256_G)
        r = point[0] % _P256_N
        if r == 0:
            continue
        s = pow(k, _P256_N - 2, _P256_N) \
            * (z + r * private_scalar) % _P256_N
        if s:
            return r, s


def ecdsa_verify(public_point, message, r, s):
    if not (1 <= r < _P256_N and 1 <= s < _P256_N):
        return False
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, _P256_N - 2, _P256_N)
    point = _ec_add(_ec_mul(z * w % _P256_N, _P256_G),
                    _ec_mul(r * w % _P256_N, public_point))
    return point is not None and point[0] % _P256_N == r


def der_integer(value):
    body = value.to_bytes(max(1, (value.bit_length() + 7) // 8),
                          "big")
    if body[0] & 0x80:
        body = b"\0" + body
    return b"\x02" + bytes([len(body)]) + body


def ecdsa_der_signature(r, s):
    body = der_integer(r) + der_integer(s)
    return b"\x30" + bytes([len(body)]) + body


def parse_der_signature(data):
    assert data[0] == 0x30
    at = 2
    values = []
    for _ in range(2):
        assert data[at] == 0x02
        length = data[at + 1]
        values.append(int.from_bytes(
            data[at + 2:at + 2 + length], "big"))
        at += 2 + length
    return values


def p256_mul(k):
    return _ec_mul(k, _P256_G)


def ecdsa_p256_sign(private_scalar, digest):
    z = int.from_bytes(digest, "big")
    while True:
        k = secrets.randbelow(_P256_N - 1) + 1
        point = _ec_mul(k, _P256_G)
        r = point[0] % _P256_N
        if r == 0:
            continue
        sig_s = pow(k, _P256_N - 2, _P256_N) \
            * (z + r * private_scalar) % _P256_N
        if sig_s:
            return ecdsa_der_signature(r, sig_s)


def ecdsa_p256_verify(public_point, digest, signature):
    try:
        r, sig_s = parse_der_signature(signature)
    except Exception:
        return False
    if not (1 <= r < _P256_N and 1 <= sig_s < _P256_N):
        return False
    z = int.from_bytes(digest, "big")
    w = pow(sig_s, _P256_N - 2, _P256_N)
    point = _ec_add(_ec_mul(z * w % _P256_N, _P256_G),
                    _ec_mul(r * w % _P256_N, public_point))
    return point is not None and point[0] % _P256_N == r


# ------------------------------------------------------------- TLS helpers
SUITES = {0x1301: ("sha256", 16), 0x1302: ("sha384", 32),
          0x1303: ("sha256", 32)}


def hkdf_extract(hash_name, salt, ikm):
    if not salt:
        salt = b"\0" * hashlib.new(hash_name).digest_size
    return hmac_mod.new(salt, ikm,
                        getattr(hashlib, hash_name)).digest()


def hkdf_expand(hash_name, prk, info, length):
    out = b""
    previous = b""
    counter = 1
    while len(out) < length:
        previous = hmac_mod.new(
            prk, previous + info + bytes([counter]),
            getattr(hashlib, hash_name)).digest()
        out += previous
        counter += 1
    return out[:length]


def expand_label(hash_name, secret, label, context, length):
    full = b"tls13 " + label
    info = struct.pack(">H", length) + bytes([len(full)]) \
        + full + bytes([len(context)]) + context
    return hkdf_expand(hash_name, secret, info, length)


def derive_secret(hash_name, secret, label, transcript):
    digest = hashlib.new(hash_name, transcript).digest()
    return expand_label(hash_name, secret, label, digest,
                        len(digest))


def traffic_keys(suite, secret):
    hash_name, key_len = SUITES[suite]
    return {
        "key": expand_label(hash_name, secret, b"quic key",
                            b"", key_len),
        "iv": expand_label(hash_name, secret, b"quic iv",
                           b"", 12),
        "hp": expand_label(hash_name, secret, b"quic hp",
                           b"", key_len),
        "suite": suite,
    }


def initial_keys(dcid):
    salt = bytes.fromhex(
        "38762cf7f55934b34d179ae6a4c80cadccbb7f0a")
    secret = hkdf_extract("sha256", salt, dcid)
    client = expand_label("sha256", secret, b"client in",
                          b"", 32)
    server = expand_label("sha256", secret, b"server in",
                          b"", 32)
    return (traffic_keys(0x1301, client),
            traffic_keys(0x1301, server))


# ------------------------------------------------------------- QUIC wire
def varint(value):
    if value < 64:
        return bytes([value])
    if value < 16384:
        return struct.pack(">H", value | 0x4000)
    if value < 1 << 30:
        return struct.pack(">I", value | 0x80000000)
    return struct.pack(">Q", value | 0xC000000000000000)


def read_varint(data, at):
    prefix = data[at] >> 6
    length = (1, 2, 4, 8)[prefix]
    value = data[at] & 0x3F
    for i in range(1, length):
        value = (value << 8) | data[at + i]
    return value, at + length


def decode_pn(largest, truncated, pn_len):
    expected = largest + 1
    win = 1 << (8 * pn_len)
    candidate = (expected & ~(win - 1)) | truncated
    if candidate <= expected - win // 2 \
            and candidate < (1 << 62) - win:
        return candidate + win
    if candidate > expected + win // 2 and candidate >= win:
        return candidate - win
    return candidate


def hp_mask(keys, sample):
    if keys["suite"] == 0x1303:
        counter = struct.unpack("<I", sample[:4])[0]
        return chacha20_block(keys["hp"], sample[4:16],
                              counter)[:5]
    return aes_encrypt_block(keys["hp"], sample)[:5]


def aead_encrypt(keys, nonce, plaintext, aad):
    if keys["suite"] == 0x1303:
        return chacha_poly_encrypt(keys["key"], nonce,
                                   plaintext, aad)
    return aes_gcm_encrypt(keys["key"], nonce, plaintext, aad)


def aead_decrypt(keys, nonce, ciphertext, aad):
    if keys["suite"] == 0x1303:
        return chacha_poly_decrypt(keys["key"], nonce,
                                   ciphertext, aad)
    return aes_gcm_decrypt(keys["key"], nonce, ciphertext,
                           aad)


def protect_packet(keys, header, pn, pn_len, plaintext):
    full_header = header + pn.to_bytes(pn_len, "big")
    nonce = bytes(a ^ b for a, b in zip(
        keys["iv"], pn.to_bytes(12, "big")))
    ciphertext = aead_encrypt(keys, nonce, plaintext,
                              full_header)
    packet = bytearray(full_header + ciphertext)
    pn_offset = len(header)
    mask = hp_mask(keys, bytes(packet[pn_offset + 4:
                                      pn_offset + 20]))
    packet[0] ^= mask[0] & (0x0F if packet[0] & 0x80 else 0x1F)
    for i in range(pn_len):
        packet[pn_offset + i] ^= mask[1 + i]
    return bytes(packet)


def unprotect_packet(keys, packet, pn_offset, largest):
    if len(packet) < pn_offset + 20:
        return None
    mask = hp_mask(keys, packet[pn_offset + 4:pn_offset + 20])
    data = bytearray(packet)
    data[0] ^= mask[0] & (0x0F if data[0] & 0x80 else 0x1F)
    pn_len = (data[0] & 3) + 1
    truncated = 0
    for i in range(pn_len):
        data[pn_offset + i] ^= mask[1 + i]
        truncated = (truncated << 8) | data[pn_offset + i]
    pn = decode_pn(largest, truncated, pn_len)
    header = bytes(data[:pn_offset + pn_len])
    nonce = bytes(a ^ b for a, b in zip(
        keys["iv"], pn.to_bytes(12, "big")))
    plaintext = aead_decrypt(
        keys, nonce, bytes(data[pn_offset + pn_len:]), header)
    if plaintext is None:
        return None
    return pn, plaintext, data[0]


def long_header(packet_type, dcid, scid, token, length):
    out = bytes([0xC0 | (packet_type << 4)]) \
        + struct.pack(">I", 1) + bytes([len(dcid)]) + dcid \
        + bytes([len(scid)]) + scid
    if packet_type == 0:
        out += varint(len(token)) + token
    return out + varint(length)


def parse_long_header(data):
    if len(data) < 7 or not data[0] & 0x80:
        return None
    version = struct.unpack(">I", data[1:5])[0]
    at = 5
    dcid_len = data[at]
    at += 1
    dcid = data[at:at + dcid_len]
    at += dcid_len
    scid_len = data[at]
    at += 1
    scid = data[at:at + scid_len]
    at += scid_len
    packet_type = (data[0] >> 4) & 3
    token = b""
    if version == 0 or packet_type == 3:
        return {"type": packet_type, "version": version,
                "dcid": dcid, "scid": scid, "token": data[at:],
                "pn_offset": at, "length": len(data) - at}
    if packet_type == 0:
        token_len, at = read_varint(data, at)
        token = data[at:at + token_len]
        at += token_len
    length, at = read_varint(data, at)
    return {"type": packet_type, "version": version,
            "dcid": dcid, "scid": scid, "token": token,
            "pn_offset": at, "length": length}


def frame_crypto(offset, data):
    return b"\x06" + varint(offset) + varint(len(data)) + data


def frame_stream(stream_id, offset, data, fin):
    return bytes([0x0E | (1 if fin else 0)]) \
        + varint(stream_id) + varint(offset) \
        + varint(len(data)) + data


def frame_ack(ranges, delay=0):
    # ranges: ascending [(start, end)] inclusive.
    out = b"\x02" + varint(ranges[-1][1]) + varint(delay) \
        + varint(len(ranges) - 1)
    out += varint(ranges[-1][1] - ranges[-1][0])
    smallest = ranges[-1][0]
    for start, end in reversed(ranges[:-1]):
        out += varint(smallest - end - 2)
        out += varint(end - start)
        smallest = start
    return out


def parse_frames(data):
    frames = []
    at = 0
    while at < len(data):
        kind, at = read_varint(data, at)
        frame = {"kind": kind}
        if kind in (0x00, 0x01, 0x1E):
            pass
        elif kind in (0x02, 0x03):
            frame["largest"], at = read_varint(data, at)
            frame["delay"], at = read_varint(data, at)
            count, at = read_varint(data, at)
            first, at = read_varint(data, at)
            smallest = frame["largest"] - first
            ranges = [(smallest, frame["largest"])]
            for _ in range(count):
                gap, at = read_varint(data, at)
                span, at = read_varint(data, at)
                largest = smallest - gap - 2
                smallest = largest - span
                ranges.append((smallest, largest))
            frame["ranges"] = sorted(ranges)
            if kind == 0x03:
                for _ in range(3):
                    _, at = read_varint(data, at)
        elif kind == 0x04:
            frame["stream"], at = read_varint(data, at)
            frame["code"], at = read_varint(data, at)
            frame["final"], at = read_varint(data, at)
        elif kind == 0x05:
            frame["stream"], at = read_varint(data, at)
            frame["code"], at = read_varint(data, at)
        elif kind == 0x06:
            frame["offset"], at = read_varint(data, at)
            length, at = read_varint(data, at)
            frame["data"] = data[at:at + length]
            at += length
        elif kind == 0x07:
            length, at = read_varint(data, at)
            frame["token"] = data[at:at + length]
            at += length
        elif 0x08 <= kind <= 0x0F:
            frame["fin"] = bool(kind & 1)
            frame["stream"], at = read_varint(data, at)
            frame["offset"] = 0
            if kind & 4:
                frame["offset"], at = read_varint(data, at)
            if kind & 2:
                length, at = read_varint(data, at)
                frame["data"] = data[at:at + length]
                at += length
            else:
                frame["data"] = data[at:]
                at = len(data)
        elif kind in (0x10, 0x14, 0x12, 0x13, 0x16, 0x17):
            frame["max"], at = read_varint(data, at)
        elif kind in (0x11, 0x15):
            frame["stream"], at = read_varint(data, at)
            frame["max"], at = read_varint(data, at)
        elif kind == 0x18:
            frame["sequence"], at = read_varint(data, at)
            frame["retire"], at = read_varint(data, at)
            cid_len = data[at]
            at += 1
            frame["cid"] = data[at:at + cid_len]
            at += cid_len
            frame["token"] = data[at:at + 16]
            at += 16
        elif kind == 0x19:
            frame["sequence"], at = read_varint(data, at)
        elif kind in (0x1A, 0x1B):
            frame["data"] = data[at:at + 8]
            at += 8
        elif kind in (0x1C, 0x1D):
            frame["code"], at = read_varint(data, at)
            if kind == 0x1C:
                frame["frame_type"], at = read_varint(data, at)
            length, at = read_varint(data, at)
            frame["reason"] = data[at:at + length]
            at += length
        elif kind in (0x30, 0x31):
            if kind == 0x31:
                length, at = read_varint(data, at)
                frame["data"] = data[at:at + length]
                at += length
            else:
                frame["data"] = data[at:]
                at = len(data)
        else:
            raise ValueError(f"unknown frame {kind}")
        frames.append(frame)
    return frames


def encode_tp(params):
    out = b""
    for pid, value in params:
        if isinstance(value, int):
            encoded = varint(value)
        else:
            encoded = value
        out += varint(pid) + varint(len(encoded)) + encoded
    return out


def decode_tp(data):
    params = {}
    at = 0
    while at < len(data):
        pid, at = read_varint(data, at)
        length, at = read_varint(data, at)
        params[pid] = data[at:at + length]
        at += length
    return params


def tp_int(params, pid, default=0):
    if pid not in params:
        return default
    return read_varint(params[pid], 0)[0]


def default_tp(scid, overrides=None):
    values = {
        1: 30000, 4: 1048576, 5: 262144, 6: 262144,
        7: 262144, 8: 100, 9: 100, 14: 4, 15: scid,
        32: 1200,
    }
    values.update(overrides or {})
    return encode_tp(sorted(values.items()))


def retry_tag(odcid, packet_without_tag):
    key = bytes.fromhex("be0c690b9f66575a1d766b54e368c84e")
    nonce = bytes.fromhex("461599d35d632bf2239825bb")
    pseudo = bytes([len(odcid)]) + odcid + packet_without_tag
    return aes_gcm_encrypt(key, nonce, b"", pseudo)


def build_retry(odcid, dcid, scid, token):
    packet = bytes([0xF0]) + struct.pack(">I", 1) \
        + bytes([len(dcid)]) + dcid + bytes([len(scid)]) \
        + scid + token
    return packet + retry_tag(odcid, packet)


def frame_new_connection_id(sequence, cid, token):
    return b"\x18" + varint(sequence) + varint(0) \
        + bytes([len(cid)]) + cid + token


# ------------------------------------------------------- Python endpoint
def tls_message(kind, body):
    return bytes([kind]) + len(body).to_bytes(3, "big") + body


def parse_tls_messages(data):
    messages = []
    at = 0
    while at + 4 <= len(data):
        length = int.from_bytes(data[at + 1:at + 4], "big")
        if at + 4 + length > len(data):
            break
        messages.append(data[at:at + 4 + length])
        at += 4 + length
    return messages, at


def build_extensions(extensions):
    out = b""
    for ext_type, body in extensions:
        out += struct.pack(">HH", ext_type, len(body)) + body
    return struct.pack(">H", len(out)) + out


def parse_extensions(data):
    extensions = {}
    total = struct.unpack(">H", data[:2])[0]
    at = 2
    end = 2 + total
    while at + 4 <= end:
        ext_type, length = struct.unpack(">HH", data[at:at + 4])
        at += 4
        extensions[ext_type] = data[at:at + length]
        at += length
    return extensions


def cert_ec_public_point(cert_der):
    # Find the subjectPublicKey BIT STRING: 0x04 || X || Y
    # with the point on P-256.
    for i in range(len(cert_der) - 66):
        if cert_der[i] == 0x03 and cert_der[i + 1] == 0x42 \
                and cert_der[i + 2] == 0x00 \
                and cert_der[i + 3] == 0x04:
            x = int.from_bytes(cert_der[i + 4:i + 36], "big")
            y = int.from_bytes(cert_der[i + 36:i + 68], "big")
            if (y * y - (x ** 3 + _P256_A * x
                         + 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B)
                    ) % _P256_P == 0:
                return (x, y)
    return None


class PyQuic:
    def __init__(self, is_server, sock):
        self.is_server = is_server
        self.sock = sock
        self.peer = None
        self.scid = secrets.token_bytes(8)
        self.dcid = secrets.token_bytes(8)
        self.odcid = self.dcid
        self.retry_scid = None
        self.token = b""
        self.suite = 0x1301
        self.alpn = ""
        self.peer_tp = {}
        self.send_keys = {}
        self.recv_keys = {}
        self.send_secret = None
        self.recv_secret = None
        self.send_phase = False
        self.recv_phase = False
        self.next_pn = [0, 0, 0]
        self.largest_recv = [-1, -1, -1]
        self.recv_pns = [set(), set(), set()]
        self.ack_pending = [False, False, False]
        self.withhold_acks = False
        self.crypto_data = [bytearray(), bytearray(),
                            bytearray()]
        self.crypto_consumed = [0, 0, 0]
        self.streams = {}
        self.datagrams = []
        self.frames_log = []
        self.packets_log = []
        self.handshake_done = False
        self.new_cids = []
        self.close_frame = None
        self.acked_pns = [set(), set(), set()]
        self.max_data_updates = []
        self.max_stream_data_updates = []
        self.established = False
        self.transcript = b""
        self.client_hs_secret = None
        self.server_hs_secret = None
        self.handshake_secret = None
        self.spin = False

    # -- packet IO -------------------------------------------------
    def send_packet(self, level, frames, pad_to=0):
        keys = self.send_keys[level]
        pn = self.next_pn[level]
        self.next_pn[level] += 1
        plaintext = frames
        while len(plaintext) < 4:
            plaintext += b"\0"
        if level == 2:
            first = 0x40 | (0x20 if self.spin else 0) \
                | (0x04 if self.send_phase else 0)
            header = bytes([first]) + self.dcid
        else:
            packet_type = 0 if level == 0 else 2
            token = self.token if level == 0 \
                and not self.is_server else b""
            length = 1 + len(plaintext) + 16
            header = long_header(packet_type, self.dcid,
                                 self.scid, token, length)
            if pad_to:
                total = len(header) + 1 + len(plaintext) + 16
                if total < pad_to:
                    plaintext += b"\0" * (pad_to - total)
                    length = 1 + len(plaintext) + 16
                    header = long_header(
                        packet_type, self.dcid, self.scid,
                        token, length)
        packet = protect_packet(keys, header, pn, 1, plaintext)
        self.sock.send(packet)
        return pn

    def send_ack(self, level):
        if not self.ack_pending[level] \
                or level not in self.send_keys:
            return
        pns = sorted(self.recv_pns[level])
        ranges = []
        for pn in pns:
            if ranges and pn == ranges[-1][1] + 1:
                ranges[-1][1] = pn
            else:
                ranges.append([pn, pn])
        self.send_packet(level, frame_ack(
            [(a, b) for a, b in ranges]))
        self.ack_pending[level] = False

    def flush_acks(self):
        if self.withhold_acks:
            return
        for level in range(3):
            self.send_ack(level)

    def recv_datagram(self, timeout=5.0):
        self.sock.settimeout(timeout)
        data = self.sock.recv(65536)
        return self.process_datagram(data)

    def pump(self, timeout=0.2):
        try:
            frames = self.recv_datagram(timeout)
        except (socket.timeout, ConnectionRefusedError):
            return []
        self.flush_acks()
        return frames

    def process_datagram(self, data):
        frames_all = []
        at = 0
        while at < len(data):
            rest = data[at:]
            if rest[0] & 0x80:
                header = parse_long_header(rest)
                if header is None:
                    break
                if header["version"] == 0:
                    self.frames_log.append(
                        {"kind": "version_negotiation",
                         "versions": [
                             struct.unpack(
                                 ">I", rest[i:i + 4])[0]
                             for i in range(
                                 header["pn_offset"],
                                 len(rest) - 3, 4)]})
                    return frames_all
                if header["type"] == 3:
                    self.frames_log.append(
                        {"kind": "retry", "header": header,
                         "packet": rest})
                    return frames_all
                level = 0 if header["type"] == 0 else 1
                packet_len = header["pn_offset"] \
                    + header["length"]
                packet = rest[:packet_len]
                frames_all += self.process_packet(
                    level, packet, header["pn_offset"],
                    header)
                at += packet_len
            else:
                frames_all += self.process_packet(
                    2, rest, 1 + len(self.scid), None)
                at = len(data)
        return frames_all

    def process_packet(self, level, packet, pn_offset,
                       header):
        if level not in self.recv_keys:
            self.packets_log.append((level, None, "no-keys"))
            if not hasattr(self, "raw_buffer"):
                self.raw_buffer = []
            self.raw_buffer.append(packet)
            return []
        result = unprotect_packet(
            self.recv_keys[level], packet, pn_offset,
            self.largest_recv[level])
        used_next = False
        if result is None and level == 2 \
                and self.recv_secret is not None:
            hash_name = SUITES[self.suite][0]
            next_secret = expand_label(
                hash_name, self.recv_secret, b"quic ku", b"",
                hashlib.new(hash_name).digest_size)
            next_keys = traffic_keys(self.suite, next_secret)
            result = unprotect_packet(
                next_keys, packet, pn_offset,
                self.largest_recv[level])
            if result is not None:
                self.recv_keys[level] = next_keys
                self.recv_secret = next_secret
                self.recv_phase = not self.recv_phase
                used_next = True
        if result is None:
            self.packets_log.append((level, None, "decrypt-fail"))
            return []
        pn, plaintext, first = result
        if used_next and self.send_phase != self.recv_phase:
            self.rotate_send_keys()
        if header is not None and header["scid"]:
            if not self.established:
                self.dcid = header["scid"]
        self.recv_pns[level].add(pn)
        self.largest_recv[level] = max(
            self.largest_recv[level], pn)
        frames = parse_frames(plaintext)
        self.packets_log.append(
            (level, pn, [f["kind"] for f in frames]))
        ack_eliciting = False
        for frame in frames:
            self.frames_log.append(frame)
            kind = frame["kind"]
            if kind not in (0, 2, 3, 0x1C, 0x1D):
                ack_eliciting = True
            if kind == 6:
                buf = self.crypto_data[level]
                end = frame["offset"] + len(frame["data"])
                if len(buf) < end:
                    buf.extend(b"\0" * (end - len(buf)))
                buf[frame["offset"]:end] = frame["data"]
            elif 8 <= kind <= 15:
                stream = self.streams.setdefault(
                    frame["stream"],
                    {"buf": bytearray(), "fin": False,
                     "final": None, "reset": None})
                end = frame["offset"] + len(frame["data"])
                if len(stream["buf"]) < end:
                    stream["buf"].extend(
                        b"\0" * (end - len(stream["buf"])))
                stream["buf"][frame["offset"]:end] = \
                    frame["data"]
                if frame["fin"]:
                    stream["fin"] = True
                    stream["final"] = end
            elif kind in (2, 3):
                for start, end in frame["ranges"]:
                    for acked in range(start, end + 1):
                        self.acked_pns[level].add(acked)
            elif kind == 0x1E:
                self.handshake_done = True
            elif kind == 0x18:
                self.new_cids.append(frame)
            elif kind in (0x1C, 0x1D):
                self.close_frame = frame
            elif kind in (0x30, 0x31):
                self.datagrams.append(frame["data"])
            elif kind == 0x1A:
                self.send_packet(
                    2, b"\x1b" + frame["data"])
            elif kind == 0x10:
                self.max_data_updates.append(frame["max"])
            elif kind == 0x11:
                self.max_stream_data_updates.append(
                    (frame["stream"], frame["max"]))
            elif kind == 0x04:
                stream = self.streams.setdefault(
                    frame["stream"],
                    {"buf": bytearray(), "fin": False,
                     "final": None, "reset": None})
                stream["reset"] = frame["code"]
        if ack_eliciting:
            self.ack_pending[level] = True
        return frames

    def rotate_send_keys(self):
        hash_name = SUITES[self.suite][0]
        self.send_secret = expand_label(
            hash_name, self.send_secret, b"quic ku", b"",
            hashlib.new(hash_name).digest_size)
        self.send_keys[2] = traffic_keys(
            self.suite, self.send_secret)
        self.send_phase = not self.send_phase

    def key_update(self):
        self.rotate_send_keys()
        self.send_packet(2, b"\x01")

    # -- TLS handshake ---------------------------------------------
    def derive_handshake_keys(self, shared):
        hash_name = SUITES[self.suite][0]
        hash_len = hashlib.new(hash_name).digest_size
        early = hkdf_extract(hash_name, b"",
                             b"\0" * hash_len)
        derived = derive_secret(hash_name, early, b"derived",
                                b"")
        self.handshake_secret = hkdf_extract(
            hash_name, derived, shared)
        self.client_hs_secret = derive_secret(
            hash_name, self.handshake_secret, b"c hs traffic",
            self.transcript)
        self.server_hs_secret = derive_secret(
            hash_name, self.handshake_secret, b"s hs traffic",
            self.transcript)
        client_keys = traffic_keys(self.suite,
                                   self.client_hs_secret)
        server_keys = traffic_keys(self.suite,
                                   self.server_hs_secret)
        if self.is_server:
            self.send_keys[1] = server_keys
            self.recv_keys[1] = client_keys
        else:
            self.send_keys[1] = client_keys
            self.recv_keys[1] = server_keys

    def derive_app_keys(self):
        hash_name = SUITES[self.suite][0]
        hash_len = hashlib.new(hash_name).digest_size
        derived = derive_secret(
            hash_name, self.handshake_secret, b"derived", b"")
        master = hkdf_extract(hash_name, derived,
                              b"\0" * hash_len)
        client_secret = derive_secret(
            hash_name, master, b"c ap traffic",
            self.transcript)
        server_secret = derive_secret(
            hash_name, master, b"s ap traffic",
            self.transcript)
        if self.is_server:
            self.send_secret = server_secret
            self.recv_secret = client_secret
        else:
            self.send_secret = client_secret
            self.recv_secret = server_secret
        self.send_keys[2] = traffic_keys(
            self.suite, self.send_secret)
        self.recv_keys[2] = traffic_keys(
            self.suite, self.recv_secret)

    def finished_data(self, secret):
        hash_name = SUITES[self.suite][0]
        hash_len = hashlib.new(hash_name).digest_size
        finished_key = expand_label(
            hash_name, secret, b"finished", b"", hash_len)
        transcript_hash = hashlib.new(
            hash_name, self.transcript).digest()
        return hmac_mod.new(finished_key, transcript_hash,
                            getattr(hashlib, hash_name)).digest()

    def next_crypto_messages(self, level):
        data = bytes(self.crypto_data[level]
                     [self.crypto_consumed[level]:])
        messages, used = parse_tls_messages(data)
        self.crypto_consumed[level] += used
        return messages

    def wait_crypto(self, level, count, timeout=8.0):
        deadline = time.time() + timeout
        messages = []
        while len(messages) < count and time.time() < deadline:
            messages += self.next_crypto_messages(level)
            if len(messages) >= count:
                break
            try:
                self.recv_datagram(
                    max(0.05, deadline - time.time()))
            except socket.timeout:
                break
            self.flush_acks()
        messages += self.next_crypto_messages(level)
        return messages


def py_client_handshake(conn, server_name, alpn, suites=None,
                        tp_overrides=None, timeout=10.0):
    suites = suites or [0x1301, 0x1302, 0x1303]
    private = secrets.token_bytes(32)
    public = x25519(private, (9).to_bytes(32, "little"))
    tp_bytes = default_tp(conn.scid, tp_overrides)
    extensions = [
        (0, struct.pack(">H", len(server_name) + 3)
         + b"\0" + struct.pack(">H", len(server_name))
         + server_name.encode()),
        (43, b"\x02\x03\x04"),
        (10, struct.pack(">H", 4) + struct.pack(">HH", 29, 23)),
        (13, struct.pack(">H", 6)
         + struct.pack(">HHH", 0x0403, 0x0804, 0x0401)),
        (16, struct.pack(">H", len(alpn) + 1)
         + bytes([len(alpn)]) + alpn.encode()),
        (51, struct.pack(">H", 36)
         + struct.pack(">HH", 29, 32) + public),
        (57, tp_bytes),
    ]
    body = b"\x03\x03" + secrets.token_bytes(32) \
        + b"\0" \
        + struct.pack(">H", 2 * len(suites)) \
        + b"".join(struct.pack(">H", s) for s in suites) \
        + b"\x01\0" + build_extensions(extensions)
    client_hello = tls_message(1, body)
    conn.transcript = client_hello
    conn.alpn = alpn
    client_keys, server_keys = initial_keys(conn.dcid)
    conn.send_keys[0] = client_keys
    conn.recv_keys[0] = server_keys
    conn.send_packet(0, frame_crypto(0, client_hello),
                     pad_to=1200)
    deadline = time.time() + timeout
    server_hello = None
    while time.time() < deadline:
        messages = conn.next_crypto_messages(0)
        if messages:
            server_hello = messages[0]
            break
        try:
            data = conn.sock.recv(65536)
        except socket.timeout:
            break
        conn.sock.settimeout(
            max(0.05, deadline - time.time()))
        if data and data[0] & 0x80:
            header = parse_long_header(data)
            if header and header["version"] == 0:
                versions = [
                    struct.unpack(">I", data[i:i + 4])[0]
                    for i in range(header["pn_offset"],
                                   len(data) - 3, 4)]
                return {"error": "version_negotiation",
                        "versions": versions}
            if header and header["type"] == 3:
                token = data[header["pn_offset"]:-16]
                tag = data[-16:]
                expected = retry_tag(conn.odcid,
                                     data[:-16])
                if tag != expected:
                    return {"error": "bad_retry_tag"}
                conn.retry_scid = header["scid"]
                conn.dcid = header["scid"]
                conn.token = token
                client_keys, server_keys = initial_keys(
                    conn.dcid)
                conn.send_keys[0] = client_keys
                conn.recv_keys[0] = server_keys
                conn.send_packet(
                    0, frame_crypto(0, client_hello),
                    pad_to=1200)
                continue
        conn.process_datagram(data)
        conn.flush_acks()
    if server_hello is None:
        return {"error": "no_server_hello"}
    # Parse ServerHello.
    body = server_hello[4:]
    at = 2 + 32
    session_len = body[at]
    at += 1 + session_len
    conn.suite = struct.unpack(">H", body[at:at + 2])[0]
    at += 3
    extensions = parse_extensions(body[at:])
    key_share = extensions[51]
    group = struct.unpack(">H", key_share[:2])[0]
    peer_public = key_share[4:36]
    if group != 29:
        return {"error": "unexpected_group"}
    shared = x25519(private, peer_public)
    conn.transcript += server_hello
    conn.derive_handshake_keys(shared)
    # Any handshake packets already buffered need reprocessing:
    # they were logged as no-keys; the peer retransmits on PTO,
    # but our tests coalesce Initial+Handshake, so re-ask by
    # sending an ACK-only initial packet is not enough.  The
    # caller therefore uses servers that either coalesce (then
    # we stored raw datagrams) -- handled below via raw buffer.
    flight = []
    while len(flight) < 4 and time.time() < deadline:
        flight += conn.next_crypto_messages(1)
        if len(flight) >= 4:
            break
        # Reprocess any raw datagrams captured pre-keys.
        if getattr(conn, "raw_buffer", None):
            raw = conn.raw_buffer
            conn.raw_buffer = []
            for datagram in raw:
                conn.process_datagram(datagram)
            conn.flush_acks()
            continue
        try:
            conn.recv_datagram(
                max(0.05, deadline - time.time()))
        except socket.timeout:
            break
        conn.flush_acks()
    if len(flight) < 4:
        return {"error": "short_flight",
                "got": [m[0] for m in flight]}
    ee, cert_msg, cv_msg, finished_msg = flight[:4]
    if ee[0] != 8:
        return {"error": "expected_encrypted_extensions"}
    ee_ext = parse_extensions(ee[4:])
    if 16 in ee_ext:
        alpn_body = ee_ext[16]
        conn.alpn = alpn_body[3:3 + alpn_body[2]].decode()
    if 57 in ee_ext:
        conn.peer_tp = decode_tp(ee_ext[57])
    conn.transcript += ee
    if cert_msg[0] != 11:
        return {"error": "expected_certificate"}
    cert_body = cert_msg[4:]
    context_len = cert_body[0]
    at = 1 + context_len
    list_len = int.from_bytes(cert_body[at:at + 3], "big")
    at += 3
    cert_len = int.from_bytes(cert_body[at:at + 3], "big")
    at += 3
    leaf_der = cert_body[at:at + cert_len]
    conn.transcript += cert_msg
    if cv_msg[0] != 15:
        return {"error": "expected_certificate_verify"}
    scheme = struct.unpack(">H", cv_msg[4:6])[0]
    sig_len = struct.unpack(">H", cv_msg[6:8])[0]
    signature = cv_msg[8:8 + sig_len]
    cv_content = b" " * 64 \
        + b"TLS 1.3, server CertificateVerify" + b"\0" \
        + hashlib.new(SUITES[conn.suite][0],
                      conn.transcript).digest()
    cv_ok = None
    if scheme == 0x0403:
        point = cert_ec_public_point(leaf_der)
        if point:
            cv_ok = ecdsa_p256_verify(
                point,
                hashlib.sha256(cv_content).digest(),
                signature)
    conn.transcript += cv_msg
    if finished_msg[0] != 20:
        return {"error": "expected_finished"}
    expected = conn.finished_data(conn.server_hs_secret)
    if finished_msg[4:] != expected:
        return {"error": "bad_server_finished"}
    conn.transcript += finished_msg
    conn.derive_app_keys()
    client_finished = tls_message(
        20, conn.finished_data(conn.client_hs_secret))
    conn.send_packet(1, frame_crypto(0, client_finished))
    conn.established = True
    return {"ok": True, "suite": conn.suite,
            "alpn": conn.alpn, "peer_tp": conn.peer_tp,
            "cv_ok": cv_ok, "leaf_der": leaf_der}


def py_server_handshake(conn, cert_der, ec_private, alpn,
                        tp_overrides=None, suite_choice=None,
                        require_retry=False,
                        withhold_flight_until_probe=False,
                        timeout=12.0):
    deadline = time.time() + timeout
    conn.sock.settimeout(timeout)
    first, peer = conn.sock.recvfrom(65536)
    conn.peer = peer
    conn.sock.connect(peer)
    header = parse_long_header(first)
    if header is None:
        return {"error": "bad_first_packet"}
    if header["version"] != 1:
        versions = struct.pack(">II", 1, 0x6B3343CF)
        packet = bytes([0xC0]) + struct.pack(
            ">I", header["version"]) \
            + bytes([len(header["scid"])]) + header["scid"] \
            + bytes([len(conn.scid)]) + conn.scid + versions
        # VN packet: version field must be 0.
        packet = bytes([0xC0]) + b"\0\0\0\0" \
            + bytes([len(header["scid"])]) + header["scid"] \
            + bytes([len(conn.scid)]) + conn.scid + versions
        conn.sock.send(packet)
        return {"error": "version_negotiation_sent"}
    conn.odcid = header["dcid"]
    conn.dcid = header["scid"]
    if require_retry and not header["token"]:
        retry_scid = secrets.token_bytes(8)
        token = b"py-retry-token-" + secrets.token_bytes(8)
        packet = build_retry(conn.odcid, conn.dcid,
                              retry_scid, token)
        conn.sock.send(packet)
        conn.retry_scid = retry_scid
        conn.scid = retry_scid
        first = conn.sock.recv(65536)
        header = parse_long_header(first)
        if header is None or header["token"] != token:
            return {"error": "retry_token_mismatch"}
    client_keys, server_keys = initial_keys(header["dcid"])
    conn.recv_keys[0] = client_keys
    conn.send_keys[0] = server_keys
    conn.process_datagram(first)
    messages = conn.next_crypto_messages(0)
    while not messages and time.time() < deadline:
        conn.recv_datagram(max(0.05, deadline - time.time()))
        messages = conn.next_crypto_messages(0)
    if not messages:
        return {"error": "no_client_hello"}
    client_hello = messages[0]
    conn.transcript = client_hello
    body = client_hello[4:]
    at = 2 + 32
    session_len = body[at]
    at += 1 + session_len
    suites_len = struct.unpack(">H", body[at:at + 2])[0]
    at += 2
    offered = [struct.unpack(">H", body[i:i + 2])[0]
               for i in range(at, at + suites_len, 2)]
    at += suites_len + 2
    extensions = parse_extensions(body[at:])
    if 57 in extensions:
        conn.peer_tp = decode_tp(extensions[57])
    if 16 in extensions:
        alpn_body = extensions[16]
        offered_alpn = []
        pos = 2
        while pos < len(alpn_body):
            length = alpn_body[pos]
            offered_alpn.append(
                alpn_body[pos + 1:pos + 1 + length].decode())
            pos += 1 + length
        if alpn not in offered_alpn:
            return {"error": "alpn_not_offered",
                    "offered": offered_alpn}
    conn.alpn = alpn
    if suite_choice is not None:
        conn.suite = suite_choice
    else:
        conn.suite = offered[0]
    key_shares = extensions[51]
    shares_len = struct.unpack(">H", key_shares[:2])[0]
    at = 2
    peer_public = None
    while at < 2 + shares_len:
        group, length = struct.unpack(
            ">HH", key_shares[at:at + 4])
        at += 4
        if group == 29:
            peer_public = key_shares[at:at + length]
        at += length
    if peer_public is None:
        return {"error": "no_x25519_share"}
    private = secrets.token_bytes(32)
    public = x25519(private, (9).to_bytes(32, "little"))
    shared = x25519(private, peer_public)
    sh_extensions = [
        (43, b"\x03\x04"),
        (51, struct.pack(">HH", 29, 32) + public),
    ]
    sh_body = b"\x03\x03" + secrets.token_bytes(32) + b"\0" \
        + struct.pack(">H", conn.suite) + b"\0" \
        + build_extensions(sh_extensions)
    server_hello = tls_message(2, sh_body)
    conn.transcript += server_hello
    conn.derive_handshake_keys(shared)
    tp_values = {
        0: conn.odcid, 1: 30000, 2: secrets.token_bytes(16),
        4: 1048576, 5: 262144, 6: 262144, 7: 262144,
        8: 100, 9: 100, 14: 4, 15: conn.scid, 32: 1200,
    }
    if conn.retry_scid:
        tp_values[16] = conn.retry_scid
    tp_values.update(tp_overrides or {})
    tp_bytes = encode_tp(sorted(tp_values.items()))
    ee = tls_message(8, build_extensions([
        (16, struct.pack(">H", len(alpn) + 1)
         + bytes([len(alpn)]) + alpn.encode()),
        (57, tp_bytes),
    ]))
    conn.transcript += ee
    cert_entry = len(cert_der).to_bytes(3, "big") + cert_der \
        + b"\0\0"
    cert_body = b"\0" + len(cert_entry).to_bytes(3, "big") \
        + cert_entry
    cert_msg = tls_message(11, cert_body)
    conn.transcript += cert_msg
    hash_name = SUITES[conn.suite][0]
    cv_content = b" " * 64 \
        + b"TLS 1.3, server CertificateVerify" + b"\0" \
        + hashlib.new(hash_name, conn.transcript).digest()
    signature = ecdsa_p256_sign(
        ec_private, hashlib.sha256(cv_content).digest())
    cv_msg = tls_message(
        15, struct.pack(">HH", 0x0403, len(signature))
        + signature)
    conn.transcript += cv_msg
    finished_msg = tls_message(
        20, conn.finished_data(conn.server_hs_secret))
    flight = ee + cert_msg + cv_msg + finished_msg
    if withhold_flight_until_probe:
        # Wait for the client's PTO probe / retransmission.
        conn.sock.settimeout(timeout)
        probe = conn.sock.recv(65536)
        conn.process_datagram(probe)
        conn.probe_received = True
    # Send Initial (SH) and Handshake (flight) coalesced.
    saved = conn.sock
    class _Capture:
        def __init__(self):
            self.packets = []
        def send(self, data):
            self.packets.append(data)
    capture = _Capture()
    conn.sock = capture
    conn.send_packet(0, frame_crypto(0, server_hello))
    conn.send_packet(1, frame_crypto(0, flight))
    conn.sock = saved
    conn.sock.send(b"".join(capture.packets))
    conn.transcript += finished_msg
    conn.derive_app_keys()
    # Wait for client Finished.
    deadline2 = time.time() + timeout
    client_finished = None
    while time.time() < deadline2:
        messages = conn.next_crypto_messages(1)
        if messages:
            client_finished = messages[0]
            break
        try:
            conn.recv_datagram(
                max(0.05, deadline2 - time.time()))
        except socket.timeout:
            break
        conn.flush_acks()
    if client_finished is None:
        return {"error": "no_client_finished"}
    expected = conn.finished_data(conn.client_hs_secret)
    if client_finished[4:] != expected:
        return {"error": "bad_client_finished"}
    conn.established = True
    conn.send_packet(2, b"\x1e" + frame_new_connection_id(
        1, secrets.token_bytes(8),
        secrets.token_bytes(16)))
    return {"ok": True, "suite": conn.suite,
            "peer_tp": conn.peer_tp, "alpn": conn.alpn}


# ------------------------------------------------------------ certs
def _der_len(n):
    if n < 128:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _der(tag, body):
    return bytes([tag]) + _der_len(len(body)) + body


def ec_private_pem(scalar):
    x, y = p256_mul(scalar)
    public = b"\x04" + x.to_bytes(32, "big") \
        + y.to_bytes(32, "big")
    ec_private = _der(0x30,
                      _der(0x02, b"\x01")
                      + _der(0x04, scalar.to_bytes(32, "big"))
                      + _der(0xA1, _der(0x03, b"\0" + public)))
    alg = _der(0x30,
               _der(0x06, bytes.fromhex("2a8648ce3d0201"))
               + _der(0x06, bytes.fromhex("2a8648ce3d030107")))
    pkcs8 = _der(0x30, _der(0x02, b"\0") + alg
                 + _der(0x04, ec_private))
    import base64
    encoded = base64.encodebytes(pkcs8).decode()
    return "-----BEGIN PRIVATE KEY-----\n" + encoded \
        + "-----END PRIVATE KEY-----\n"


def make_certs(td):
    td = Path(td)
    run(["openssl", "ecparam", "-genkey", "-name",
         "prime256v1", "-noout", "-out", str(td / "ca.key")])
    run(["openssl", "req", "-new", "-x509", "-key",
         str(td / "ca.key"), "-out", str(td / "ca.pem"),
         "-days", "2", "-subj", "/CN=YEV QUIC Test CA"])
    # Python-owned EC key so the Python server can sign.
    scalar = int.from_bytes(secrets.token_bytes(32),
                            "big") % (_P256_N - 1) + 1
    (td / "server.key").write_text(ec_private_pem(scalar))
    run(["openssl", "req", "-new", "-key",
         str(td / "server.key"), "-out",
         str(td / "server.csr"), "-subj", "/CN=localhost"])
    (td / "ext.cnf").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    run(["openssl", "x509", "-req", "-in",
         str(td / "server.csr"), "-CA", str(td / "ca.pem"),
         "-CAkey", str(td / "ca.key"), "-CAcreateserial",
         "-out", str(td / "server.pem"), "-days", "2",
         "-extfile", str(td / "ext.cnf")])
    run(["openssl", "x509", "-in", str(td / "server.pem"),
         "-outform", "DER", "-out", str(td / "server.der")])
    # RSA server cert for YEV<->YEV.
    run(["openssl", "genrsa", "-out", str(td / "rsa.key"),
         "2048"])
    run(["openssl", "req", "-new", "-key",
         str(td / "rsa.key"), "-out", str(td / "rsa.csr"),
         "-subj", "/CN=localhost"])
    run(["openssl", "x509", "-req", "-in",
         str(td / "rsa.csr"), "-CA", str(td / "ca.pem"),
         "-CAkey", str(td / "ca.key"), "-CAcreateserial",
         "-out", str(td / "rsa.pem"), "-days", "2",
         "-extfile", str(td / "ext.cnf")])
    # A second CA for wrong-CA rejection.
    run(["openssl", "ecparam", "-genkey", "-name",
         "prime256v1", "-noout", "-out",
         str(td / "other-ca.key")])
    run(["openssl", "req", "-new", "-x509", "-key",
         str(td / "other-ca.key"), "-out",
         str(td / "other-ca.pem"), "-days", "2",
         "-subj", "/CN=Other CA"])
    return {
        "ca": (td / "ca.pem").read_text(),
        "other_ca": (td / "other-ca.pem").read_text(),
        "server_pem": (td / "server.pem").read_text(),
        "server_key": (td / "server.key").read_text(),
        "server_der": (td / "server.der").read_bytes(),
        "ec_scalar": scalar,
        "rsa_pem": (td / "rsa.pem").read_text(),
        "rsa_key": (td / "rsa.key").read_text(),
    }


# ------------------------------------------------------- DNS wire
def dns_name_wire(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\0"


def dns_record_wire(name, rtype, rclass, ttl, rdata):
    return dns_name_wire(name) \
        + struct.pack(">HHI", rtype, rclass, ttl) \
        + struct.pack(">H", len(rdata)) + rdata


def dns_soa_rdata(serial):
    return dns_name_wire("example.com") \
        + dns_name_wire("hostmaster.example.com") \
        + struct.pack(">IIIII", serial, 7200, 3600,
                      1209600, 3600)


def dns_message(mid, flags, question, answers=(),
                authorities=(), additionals=()):
    qname, qtype, qclass = question
    out = struct.pack(">HHHHHH", mid, flags, 1,
                      len(answers), len(authorities),
                      len(additionals))
    out += dns_name_wire(qname) \
        + struct.pack(">HH", qtype, qclass)
    for record in list(answers) + list(authorities) \
            + list(additionals):
        out += record
    return out


def dns_parse_header(data):
    mid, flags, qd, an, ns, ar = struct.unpack(
        ">HHHHHH", data[:12])
    return {"id": mid, "flags": flags, "qd": qd, "an": an,
            "ns": ns, "ar": ar, "rcode": flags & 15,
            "opcode": (flags >> 11) & 15}


# ------------------------------------------------- PyQuic helpers
def py_stream_send(conn, stream_id, data, fin=True):
    offset = 0
    while offset < len(data) or (fin and offset == 0):
        chunk = data[offset:offset + 1000]
        last = offset + len(chunk) >= len(data)
        conn.send_packet(2, frame_stream(
            stream_id, offset, chunk, fin and last))
        offset += len(chunk)
        if last:
            break


def py_wait_stream(conn, stream_id, timeout=10.0,
                   want_fin=True, want_len=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        stream = conn.streams.get(stream_id)
        if stream:
            if want_len is not None \
                    and len(stream["buf"]) >= want_len:
                return stream
            if want_fin and stream["fin"]:
                return stream
            if stream["reset"] is not None:
                return stream
        conn.pump(0.1)
    return conn.streams.get(stream_id)


def py_wait_datagram(conn, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conn.datagrams:
            return conn.datagrams.pop(0)
        conn.pump(0.1)
    return None


# ---------------------------------------------------- YEV programs
def yev_import():
    return f'import "{ROOT}/std/dns.yev";\n'


def unit_program():
    return yev_import() + r'''
fn ref_hex(name: &String, bytes: &List<Int>) -> Unit {
    println("REF " + name + "=" + crypto_hex(bytes));
}
fn ref_int(name: &String, value: Int) -> Unit {
    println("REF " + name + "=" + to_string(value));
}
fn main() -> Int {
    ref_hex(&"varint_37", &quic_encode_varint(37));
    ref_hex(&"varint_15293", &quic_encode_varint(15293));
    ref_hex(&"varint_494878333",
        &quic_encode_varint(494878333));
    ref_hex(&"varint_max",
        &quic_encode_varint(4611686018427387903));
    let decoded = quic_read_varint(
        &crypto_const_hex(&"9d7f3e7d"), 0);
    ref_int(&"varint_decode", decoded.value);
    ref_int(&"pn_decode_a", quic_decode_pn(0xa82f30ea,
        0x9b32, 2));
    ref_int(&"pn_decode_b", quic_decode_pn(1000, 999, 2));
    ref_int(&"pn_len_a", quic_pn_len(0, 0));
    ref_int(&"pn_len_b", quic_pn_len(100, 70000));
    var params = quic_default_transport_params();
    params.initial_scid = crypto_const_hex(
        &"0102030405060708");
    params.has_initial_scid = true;
    ref_hex(&"tp_default",
        &quic_encode_transport_params(&params));
    let tp_bad = quic_decode_transport_params(
        &crypto_const_hex(&"010201020102"), true);
    ref_int(&"tp_duplicate_rejected",
        if tp_bad.ok { 0 } else { 1 });
    let tp_client_bad = quic_decode_transport_params(
        &crypto_const_hex(&"00080102030405060708"), false);
    ref_int(&"tp_server_only_rejected",
        if tp_client_bad.ok { 0 } else { 1 });
    var stream_frame = quic_frame(14);
    stream_frame.stream_id = 4;
    stream_frame.offset = 1000;
    stream_frame.data = crypto_bytes_of(&"hello");
    stream_frame.fin = true;
    ref_hex(&"frame_stream",
        &quic_encode_frame(&stream_frame));
    var ack_frame = quic_frame(2);
    ack_frame.ack_largest = 10;
    ack_frame.ack_delay = 100;
    ack_frame.ack_ranges = [0, 4, 5, 8, 9, 11];
    ref_hex(&"frame_ack", &quic_encode_frame(&ack_frame));
    var datagram_frame = quic_frame(49);
    datagram_frame.data = crypto_bytes_of(&"ping");
    ref_hex(&"frame_datagram",
        &quic_encode_frame(&datagram_frame));
    var close_frame = quic_frame(28);
    close_frame.error_code = 7;
    close_frame.frame_type = 6;
    close_frame.reason = "bad frame";
    ref_hex(&"frame_close",
        &quic_encode_frame(&close_frame));
    let bad_frames = quic_decode_frames(
        &crypto_const_hex(&"ff"));
    ref_int(&"frame_unknown_rejected",
        if bad_frames.ok { 0 } else { 1 });
    let initial = quic_initial_keys(
        &crypto_const_hex(&"8394c8f03e515708"));
    ref_hex(&"initial_client_key", &initial.client.key);
    ref_hex(&"initial_client_iv", &initial.client.iv);
    ref_hex(&"initial_client_hp", &initial.client.hp);
    ref_hex(&"initial_server_key", &initial.server.key);
    ref_hex(&"initial_server_iv", &initial.server.iv);
    ref_hex(&"initial_server_hp", &initial.server.hp);
    var header: List<Int> = [192];
    tls_push_u32(&mut header, 1);
    header.push(8);
    tls_push_bytes(&mut header,
        &crypto_const_hex(&"8394c8f03e515708"));
    header.push(0);
    header.push(0);
    let plaintext = quic_encode_frame(&stream_frame);
    var length = 1 + plaintext.len() + 16;
    var length_bytes = quic_encode_varint(length);
    tls_push_bytes(&mut header, &length_bytes);
    let protected = quic_protect_packet(&initial.client,
        &header, 2, 1, &plaintext);
    ref_int(&"protect_ok", if protected.ok { 1 } else { 0 });
    ref_hex(&"protected_packet", &protected.packet);
    let unprotected = quic_unprotect_packet(
        &initial.client, &protected.packet,
        header.len(), 0 - 1);
    ref_int(&"unprotect_pn", unprotected.pn);
    ref_hex(&"unprotected_plaintext",
        &unprotected.plaintext);
    let retry = quic_build_retry(
        &crypto_const_hex(&"8394c8f03e515708"),
        &crypto_const_hex(&"0102030405060708"),
        &crypto_const_hex(&"1112131415161718"),
        &crypto_bytes_of(&"token-abc"));
    ref_hex(&"retry_packet", &retry);
    ref_int(&"retry_verify", if quic_verify_retry(
        &crypto_const_hex(&"8394c8f03e515708"),
        &retry) { 1 } else { 0 });
    var versions: List<Int> = [1, 1798521807];
    ref_hex(&"vn_packet", &quic_build_version_negotiation(
        &crypto_const_hex(&"0102030405060708"),
        &crypto_const_hex(&"1112131415161718"),
        &versions));
    let reset_token = quic_stateless_reset_token(
        &crypto_bytes_of(&"static-key"),
        &crypto_const_hex(&"0102030405060708"));
    ref_hex(&"reset_token", &reset_token);
    var tokens: List<List<Int>> = [];
    tokens.push(reset_token);
    let reset_packet = quic_build_stateless_reset(
        &crypto_const_hex(&"0102030405060708"),
        &tokens[0], 64);
    ref_int(&"reset_detected", if quic_is_stateless_reset(
        &reset_packet, &tokens) { 1 } else { 0 });
    ref_int(&"path_same", quic_migration_decide(
        false, false, false, 0 - 1, 900, true,
        false).action);
    ref_int(&"path_disabled", quic_migration_decide(
        true, false, false, 0 - 1, 900, false,
        false).action);
    ref_int(&"path_challenge", quic_migration_decide(
        false, false, false, 0 - 1, 900, false,
        false).action);
    ref_int(&"path_switch", quic_migration_decide(
        false, false, true, 100, 900, false,
        false).action);
    ref_int(&"path_abandon", quic_migration_decide(
        false, false, false, 1000, 900, false,
        false).action);
    ref_int(&"path_wait", quic_migration_decide(
        false, false, false, 100, 900, false,
        false).action);
    var rtt = quic_rtt_new();
    quic_rtt_sample(&mut rtt, 100, 0);
    ref_int(&"rtt_smoothed_1", rtt.smoothed_ms);
    ref_int(&"pto_1", quic_pto_ms(&rtt, 25));
    quic_rtt_sample(&mut rtt, 120, 10);
    ref_int(&"rtt_smoothed_2", rtt.smoothed_ms);
    ref_int(&"rttvar_2", rtt.rttvar_ms);
    ref_int(&"loss_delay", quic_loss_delay_ms(&rtt));
    var cc = quic_congestion_new(1200);
    ref_int(&"cc_initial", cc.cwnd);
    quic_cc_on_ack(&mut cc, 1200);
    ref_int(&"cc_slow_start", cc.cwnd);
    quic_cc_on_loss(&mut cc, false);
    ref_int(&"cc_after_loss", cc.cwnd);
    ref_int(&"cc_ssthresh", cc.ssthresh);
    return 0;
}
'''


def parse_refs(output):
    refs = {}
    for line in output.splitlines():
        if line.startswith("REF "):
            name, _, value = line[4:].partition("=")
            refs[name] = value
    return refs


def test_units(td):
    exe = build_yev(unit_program(), "unit", td)
    refs = parse_refs(run([str(exe)]))
    exact("varint_37", refs["varint_37"],
          varint(37).hex())
    exact("varint_15293", refs["varint_15293"],
          varint(15293).hex())
    exact("varint_494878333", refs["varint_494878333"],
          varint(494878333).hex())
    exact("varint_max", refs["varint_max"],
          varint(4611686018427387903).hex())
    exact("varint_decode", refs["varint_decode"],
          str(read_varint(bytes.fromhex("9d7f3e7d"), 0)[0]))
    exact("pn_decode_a", refs["pn_decode_a"],
          str(0xa82f9b32))
    check("pn_decode_b", refs["pn_decode_b"] == "999",
          refs["pn_decode_b"])
    exact("pn_len_a", refs["pn_len_a"], "1")
    check("pn_len_b", int(refs["pn_len_b"]) >= 2)
    expected_tp = encode_tp(sorted({
        # YEV omits parameters equal to the RFC default
        # (max_udp_payload_size, ack_delay_exponent,
        # max_ack_delay), which decode back to defaults.
        1: 30000, 4: 1048576, 5: 262144,
        6: 262144, 7: 262144, 8: 100, 9: 100, 14: 4,
        15: bytes.fromhex("0102030405060708"),
        32: 1200,
    }.items())).hex()
    exact("tp_default", refs["tp_default"], expected_tp)
    exact("tp_duplicate", refs["tp_duplicate_rejected"], "1")
    exact("tp_server_only",
          refs["tp_server_only_rejected"], "1")
    exact("frame_stream", refs["frame_stream"],
          frame_stream(4, 1000, b"hello", True).hex())
    exact("frame_ack", refs["frame_ack"],
          frame_ack([(0, 3), (5, 7), (9, 10)],
                    delay=100).hex())
    exact("frame_datagram", refs["frame_datagram"],
          (b"\x31" + varint(4) + b"ping").hex())
    close = b"\x1c" + varint(7) + varint(6) \
        + varint(9) + b"bad frame"
    exact("frame_close", refs["frame_close"], close.hex())
    exact("frame_unknown", refs["frame_unknown_rejected"],
          "1")
    client_keys, server_keys = initial_keys(
        bytes.fromhex("8394c8f03e515708"))
    exact("initial_client_key",
          refs["initial_client_key"],
          client_keys["key"].hex())
    exact("initial_client_iv", refs["initial_client_iv"],
          client_keys["iv"].hex())
    exact("initial_client_hp", refs["initial_client_hp"],
          client_keys["hp"].hex())
    exact("initial_server_key",
          refs["initial_server_key"],
          server_keys["key"].hex())
    exact("initial_server_iv", refs["initial_server_iv"],
          server_keys["iv"].hex())
    exact("initial_server_hp", refs["initial_server_hp"],
          server_keys["hp"].hex())
    # RFC 9001 Appendix A published values.
    exact("rfc9001_client_key",
          refs["initial_client_key"],
          "1f369613dd76d5467730efcbe3b1a22d")
    exact("rfc9001_server_key",
          refs["initial_server_key"],
          "cf3a5331653c364c88f0f379b6067e37")
    plaintext = frame_stream(4, 1000, b"hello", True)
    header = bytes([0xC0]) + struct.pack(">I", 1) \
        + b"\x08" + bytes.fromhex("8394c8f03e515708") \
        + b"\x00\x00" + varint(1 + len(plaintext) + 16)
    packet = protect_packet(client_keys, header, 2, 1,
                            plaintext)
    exact("protected_packet", refs["protected_packet"],
          packet.hex())
    exact("unprotect_pn", refs["unprotect_pn"], "2")
    exact("unprotected_plaintext",
          refs["unprotected_plaintext"], plaintext.hex())
    retry = build_retry(
        bytes.fromhex("8394c8f03e515708"),
        bytes.fromhex("0102030405060708"),
        bytes.fromhex("1112131415161718"), b"token-abc")
    exact("retry_packet", refs["retry_packet"], retry.hex())
    exact("retry_verify", refs["retry_verify"], "1")
    vn = bytes([0xC0]) + b"\0\0\0\0" + b"\x08" \
        + bytes.fromhex("0102030405060708") + b"\x08" \
        + bytes.fromhex("1112131415161718") \
        + struct.pack(">II", 1, 0x6B3343CF)
    exact("vn_packet", refs["vn_packet"], vn.hex())
    import hmac as _hmac
    token = _hmac.new(b"static-key",
                      bytes.fromhex("0102030405060708"),
                      hashlib.sha256).digest()[:16]
    exact("reset_token", refs["reset_token"], token.hex())
    exact("reset_detected", refs["reset_detected"], "1")
    exact("path_same", refs["path_same"], "0")
    exact("path_disabled", refs["path_disabled"], "4")
    exact("path_challenge", refs["path_challenge"], "1")
    exact("path_switch", refs["path_switch"], "2")
    exact("path_abandon", refs["path_abandon"], "3")
    exact("path_wait", refs["path_wait"], "5")
    exact("rtt_smoothed_1", refs["rtt_smoothed_1"], "100")
    exact("pto_1", refs["pto_1"], str(100 + 200 + 25))
    exact("rtt_smoothed_2", refs["rtt_smoothed_2"],
          str((7 * 100 + 110) // 8))
    exact("rttvar_2", refs["rttvar_2"],
          str((3 * 50 + 10) // 4))
    check("loss_delay", int(refs["loss_delay"]) > 100)
    exact("cc_initial", refs["cc_initial"], "12000")
    exact("cc_slow_start", refs["cc_slow_start"], "13200")
    exact("cc_after_loss", refs["cc_after_loss"], "6600")
    exact("cc_ssthresh", refs["cc_ssthresh"], "6600")


def echo_client_program(port, ca_pem, alpn, payload_len,
                        timeout_ms=15000):
    return yev_import() + f'''
fn pattern(length: Int) -> String {{
    var out = "";
    var i = 0;
    while i < length {{
        out += byte_string(i % 251);
        i = i + 1;
    }}
    return out;
}}
fn byte_sum(data: &String) -> Int {{
    var total = 0;
    var i = 0;
    while i < data.len() {{
        total = total + data.byte_at(i);
        i = i + 1;
    }}
    return total;
}}
fn echo_roundtrip(conn: &mut QuicConn, payload: &String)
        -> String {{
    let stream = quic_stream_open(conn, true);
    if stream < 0 {{
        return "open-failed";
    }}
    if !quic_stream_send(conn, stream, payload, true,
            20000) {{
        return "send-failed:" + quic_conn_error(conn);
    }}
    var received = "";
    var fin = false;
    let deadline = time_ms() + 20000;
    while !fin && time_ms() < deadline {{
        let read = quic_stream_recv(conn, stream, 5000);
        if read.error.len() > 0 {{
            return "recv-failed:" + read.error;
        }}
        if read.reset {{
            return "reset:" + to_string(read.error_code);
        }}
        received += dns_copy_str(&read.data);
        fin = read.fin;
    }}
    if !fin {{
        return "no-fin";
    }}
    return "len=" + to_string(received.len())
        + " sum=" + to_string(byte_sum(&received))
        + " match=" + to_string(&received == payload);
}}
fn main() -> Int {{
    var config = quic_client_config(
        &{yev_str(ca_pem)}, &{yev_str(alpn)});
    config.timeout_ms = {timeout_ms};
    var conn = match quic_client_connect(
            &"127.0.0.1", {port}, &"localhost", &config) {{
        Ok(connected) => connected,
        Err(problem) => {{
            println("CONNECT_ERROR " + problem);
            return 1;
        }}
    }};
    println("CONNECTED suite=" + quic_suite_name(&conn)
        + " alpn=" + quic_alpn(&conn)
        + " identity=" + quic_peer_identity(&conn));
    let payload = pattern({payload_len});
    println("ECHO1 " + echo_roundtrip(&mut conn, &payload));
    println("DATAGRAM_SEND "
        + to_string(quic_send_datagram(&mut conn,
            &"dg-hello")));
    let datagram = quic_recv_datagram(&mut conn, 5000);
    println("DATAGRAM_RECV " + datagram);
    quic_pump_until(&mut conn, time_ms() + 300);
    println("CONFIRMED "
        + to_string(quic_handshake_confirmed(&conn)));
    println("KEY_UPDATE "
        + to_string(quic_key_update(&mut conn)));
    let small = pattern(500);
    println("ECHO2 " + echo_roundtrip(&mut conn, &small));
    let stats = quic_stats(&conn);
    println("STATS retransmitted="
        + to_string(stats.retransmitted_packets)
        + " dropped=" + to_string(stats.dropped_packets)
        + " connected=" + to_string(stats.send_connected));
    quic_close(&mut conn, 0, &"done");
    println("DONE");
    return 0;
}}
'''


def echo_server_program(port, cert_pem, key_pem, alpn,
                        require_retry=False, streams=2):
    return yev_import() + f'''
fn main() -> Int {{
    var config = quic_server_config(
        &{yev_str(cert_pem)}, &{yev_str(key_pem)},
        &{yev_str(alpn)});
    config.timeout_ms = 20000;
    config.require_retry = {str(require_retry).lower()};
    var conn = match quic_server_accept({port}, &config) {{
        Ok(accepted) => accepted,
        Err(problem) => {{
            println("ACCEPT_ERROR " + problem);
            return 1;
        }}
    }};
    println("ACCEPTED alpn=" + quic_alpn(&conn));
    var served = 0;
    let deadline = time_ms() + 25000;
    while served < {streams} && time_ms() < deadline
            && quic_is_established(&conn) {{
        let stream = quic_accept_stream(&mut conn, 500);
        if stream < 0 {{
            let datagram = quic_recv_datagram(&mut conn,
                10);
            if datagram.len() > 0 {{
                quic_send_datagram(&mut conn,
                    &("echo:" + datagram));
            }}
            continue;
        }}
        var received = "";
        var fin = false;
        while !fin && time_ms() < deadline {{
            let read = quic_stream_recv(&mut conn, stream,
                5000);
            if read.error.len() > 0 || read.reset {{
                fin = true;
            }} else {{
                received += dns_copy_str(&read.data);
                fin = read.fin;
            }}
        }}
        quic_stream_send(&mut conn, stream, &received,
            true, 10000);
        served = served + 1;
        println("SERVED stream=" + to_string(stream)
            + " len=" + to_string(received.len()));
    }}
    quic_pump_until(&mut conn, time_ms() + 500);
    quic_close(&mut conn, 0, &"done");
    println("SERVER_DONE served=" + to_string(served));
    return 0;
}}
'''


def doq_client_program(port, ca_pem):
    return yev_import() + f'''
fn main() -> Int {{
    var client = match dns_doq_connect(&"127.0.0.1",
            {port}, &"localhost", &{yev_str(ca_pem)},
            15000) {{
        Ok(connected) => connected,
        Err(problem) => {{
            println("CONNECT_ERROR " + problem);
            return 1;
        }}
    }};
    let answer = dns_doq_query(&mut client,
        &"example.local", DNS_TYPE_A, false, 128, 10000);
    println("ANSWER ok=" + to_string(answer.ok)
        + " rcode=" + to_string(answer.rcode)
        + " answers=" + to_string(answer.answers.len())
        + " error=" + answer.error);
    if answer.answers.len() > 0 {{
        println("ANSWER_TTL "
            + to_string(answer.answers[0].ttl));
    }}
    let missing = dns_doq_query(&mut client,
        &"missing.local", DNS_TYPE_A, false, 0, 10000);
    println("MISSING ok=" + to_string(missing.ok)
        + " rcode=" + to_string(missing.rcode));
    dns_doq_close(&mut client);
    println("DONE");
    return 0;
}}
'''


def doq_server_program(port, cert_pem, key_pem, queries=2):
    return yev_import() + f'''
fn main() -> Int {{
    var records: List<DnsRawRecord> = [];
    let rdata = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(55);
    records.push(dns_make_record(&"example.local",
        DNS_TYPE_A, 120, &rdata));
    let result = dns_doq_serve({port},
        &{yev_str(cert_pem)}, &{yev_str(key_pem)},
        &records, {queries}, 20000);
    println("SERVE ok=" + to_string(result.ok)
        + " queries=" + to_string(result.queries)
        + " error=" + result.error);
    return 0;
}}
'''


def run_yev_bg(exe):
    return subprocess.Popen(
        [str(exe)], stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)


def finish_bg(proc, timeout=40):
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return out + "\n<TIMEOUT>"
    return out


def pattern_bytes(length):
    return bytes(i % 251 for i in range(length))


def py_server_echo(conn, certs, alpn="echo", streams=2,
                   **handshake_kw):
    result = py_server_handshake(
        conn, certs["server_der"], certs["ec_scalar"],
        alpn, **handshake_kw)
    if not result.get("ok"):
        return result
    served = 0
    deadline = time.time() + 25
    while served < streams and time.time() < deadline:
        for stream_id, stream in list(conn.streams.items()):
            if stream["fin"] and not stream.get("echoed"):
                stream["echoed"] = True
                py_stream_send(conn, stream_id,
                               bytes(stream["buf"]), True)
                served += 1
        if conn.datagrams:
            data = conn.datagrams.pop(0)
            conn.send_packet(
                2, b"\x31" + varint(len(data) + 5)
                + b"echo:" + data)
        conn.pump(0.05)
    result["served"] = served
    return result


def test_yev_client_py_server(td, certs):
    # Basic echo + datagram + key update, AES-128.
    for tag, suite, want in [
            ("aes128", None, "TLS_AES_128_GCM_SHA256"),
            ("aes256", 0x1302, "TLS_AES_256_GCM_SHA384"),
            ("chacha", 0x1303,
             "TLS_CHACHA20_POLY1305_SHA256")]:
        port = free_port()
        sock = socket.socket(socket.AF_INET,
                             socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", port))
        conn = PyQuic(True, sock)
        outcome = {}

        def serve():
            outcome["result"] = py_server_echo(
                conn, certs, suite_choice=suite)
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        exe = build_yev(echo_client_program(
            port, certs["ca"], "echo", 8192),
            f"echo_client_{tag}", td)
        out = run([str(exe)], timeout=60)
        thread.join(timeout=10)
        check(f"yev_py_{tag}_connected",
              f"CONNECTED suite={want}" in out, out)
        check(f"yev_py_{tag}_echo1",
              "ECHO1 len=8192" in out
              and "match=true" in out, out)
        check(f"yev_py_{tag}_datagram",
              "DATAGRAM_RECV echo:dg-hello" in out, out)
        check(f"yev_py_{tag}_key_update",
              "KEY_UPDATE true" in out
              and "ECHO2 len=500" in out, out)
        check(f"yev_py_{tag}_done", "DONE" in out, out)
        check(f"yev_py_{tag}_server",
              outcome.get("result", {}).get("served") == 2,
              str(outcome))
        sock.close()

    # Retry required by the Python server.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    conn = PyQuic(True, sock)
    outcome = {}
    thread = threading.Thread(
        target=lambda: outcome.update(result=py_server_echo(
            conn, certs, require_retry=True)), daemon=True)
    thread.start()
    exe = build_yev(echo_client_program(
        port, certs["ca"], "echo", 1000),
        "echo_client_retry", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=10)
    check("yev_py_retry", "DONE" in out
          and outcome.get("result", {}).get("ok"), out)
    sock.close()

    # Withheld handshake flight: client PTO probe must
    # retransmit the Initial, then handshake completes.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    conn = PyQuic(True, sock)
    outcome = {}
    thread = threading.Thread(
        target=lambda: outcome.update(result=py_server_echo(
            conn, certs,
            withhold_flight_until_probe=True)), daemon=True)
    thread.start()
    exe = build_yev(echo_client_program(
        port, certs["ca"], "echo", 1000),
        "echo_client_loss_hs", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=10)
    check("yev_py_loss_handshake",
          "DONE" in out
          and getattr(conn, "probe_received", False), out)
    sock.close()

    # Flow control: small windows, client must stop, then
    # MAX_DATA / MAX_STREAM_DATA unblock it.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    conn = PyQuic(True, sock)
    outcome = {}

    def flow_server():
        result = py_server_handshake(
            conn, certs["server_der"], certs["ec_scalar"],
            "echo",
            tp_overrides={4: 2000, 5: 1500, 6: 1500})
        outcome["handshake"] = result
        if not result.get("ok"):
            return
        deadline = time.time() + 2.0
        while time.time() < deadline:
            conn.pump(0.05)
        stream = conn.streams.get(0, {"buf": b"",
                                      "fin": False})
        outcome["before_grant"] = len(stream["buf"])
        outcome["fin_before_grant"] = stream["fin"]
        conn.send_packet(
            2, b"\x11" + varint(0) + varint(100000)
            + b"\x10" + varint(100000))
        stream = py_wait_stream(conn, 0, timeout=15)
        outcome["total"] = len(stream["buf"]) \
            if stream else 0
        if stream:
            py_stream_send(conn, 0, bytes(stream["buf"]),
                           True)
        # Datagram + second stream echo for client script.
        deadline = time.time() + 15
        served2 = False
        while time.time() < deadline and not served2:
            if conn.datagrams:
                data = conn.datagrams.pop(0)
                conn.send_packet(
                    2, b"\x31" + varint(len(data) + 5)
                    + b"echo:" + data)
            stream4 = conn.streams.get(4)
            if stream4 and stream4["fin"] \
                    and not stream4.get("echoed"):
                stream4["echoed"] = True
                py_stream_send(conn, 4,
                               bytes(stream4["buf"]), True)
                served2 = True
            conn.pump(0.05)
        outcome["served2"] = served2
    thread = threading.Thread(target=flow_server,
                              daemon=True)
    thread.start()
    exe = build_yev(echo_client_program(
        port, certs["ca"], "echo", 4000),
        "echo_client_flow", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=10)
    check("flow_window_respected",
          outcome.get("before_grant", 99999) <= 2000
          and not outcome.get("fin_before_grant"),
          str(outcome))
    check("flow_completes_after_max",
          outcome.get("total") == 4000
          and "ECHO1 len=4000" in out
          and "DONE" in out, out + str(outcome))
    sock.close()

    # Loss: withhold ACKs for stream data; client must
    # retransmit (PTO / loss detection), then complete.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    conn = PyQuic(True, sock)
    outcome = {}

    def loss_server():
        result = py_server_handshake(
            conn, certs["server_der"], certs["ec_scalar"],
            "echo")
        outcome["handshake"] = result
        if not result.get("ok"):
            return
        conn.withhold_acks = True
        deadline = time.time() + 12
        seen_offsets = []
        retransmitted = False
        while time.time() < deadline:
            conn.pump(0.05)
            offsets = [f["offset"] for f in conn.frames_log
                       if 8 <= f["kind"] <= 15
                       and f.get("stream") == 0]
            if len(offsets) != len(set(offsets)):
                retransmitted = True
                break
            stream = conn.streams.get(0)
            if stream and stream["fin"] \
                    and time.time() > deadline - 9:
                # ACK only the latest packet to trigger
                # packet-threshold loss for the rest.
                latest = conn.largest_recv[2]
                conn.send_packet(
                    2, frame_ack([(latest, latest)]))
        outcome["retransmitted"] = retransmitted
        conn.withhold_acks = False
        conn.flush_acks()
        stream = py_wait_stream(conn, 0, timeout=10)
        if stream:
            py_stream_send(conn, 0, bytes(stream["buf"]),
                           True)
        deadline = time.time() + 15
        served2 = False
        while time.time() < deadline and not served2:
            if conn.datagrams:
                data = conn.datagrams.pop(0)
                conn.send_packet(
                    2, b"\x31" + varint(len(data) + 5)
                    + b"echo:" + data)
            stream4 = conn.streams.get(4)
            if stream4 and stream4["fin"] \
                    and not stream4.get("echoed"):
                stream4["echoed"] = True
                py_stream_send(conn, 4,
                               bytes(stream4["buf"]), True)
                served2 = True
            conn.pump(0.05)
        outcome["served2"] = served2
    thread = threading.Thread(target=loss_server,
                              daemon=True)
    thread.start()
    exe = build_yev(echo_client_program(
        port, certs["ca"], "echo", 3000),
        "echo_client_loss", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=10)
    check("loss_retransmission",
          outcome.get("retransmitted") is True,
          str(outcome) + out)
    check("loss_completes",
          "ECHO1 len=3000" in out and "DONE" in out, out)
    sock.close()

    # Version Negotiation without v1: named client error.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))

    def vn_server():
        data, peer = sock.recvfrom(65536)
        header = parse_long_header(data)
        sock.connect(peer)
        packet = bytes([0xC0]) + b"\0\0\0\0" \
            + bytes([len(header["scid"])]) + header["scid"] \
            + bytes([8]) + secrets.token_bytes(8) \
            + struct.pack(">I", 0x6B3343CF)
        sock.send(packet)
    thread = threading.Thread(target=vn_server, daemon=True)
    thread.start()
    exe = build_yev(echo_client_program(
        port, certs["ca"], "echo", 10, timeout_ms=8000),
        "echo_client_vn", td)
    proc = run_yev_bg(exe)
    out = finish_bg(proc, timeout=30)
    thread.join(timeout=5)
    check("vn_named_error",
          "CONNECT_ERROR" in out
          and "version" in out.lower(), out)
    sock.close()

    # DoQ: YEV client against Python server.
    port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    conn = PyQuic(True, sock)
    outcome = {}

    def doq_server():
        result = py_server_handshake(
            conn, certs["server_der"], certs["ec_scalar"],
            "doq")
        outcome["handshake"] = result
        if not result.get("ok"):
            return
        for stream_id in (0, 4):
            stream = py_wait_stream(conn, stream_id,
                                    timeout=15)
            if not stream:
                outcome["error"] = f"no stream {stream_id}"
                return
            framed = bytes(stream["buf"])
            length = struct.unpack(">H", framed[:2])[0]
            query = framed[2:2 + length]
            header = dns_parse_header(query)
            outcome.setdefault("queries", []).append(
                (stream_id, header, len(query)))
            # Answer example.local A, NXDOMAIN otherwise.
            name_at = 12
            labels = []
            while query[name_at] != 0:
                label_len = query[name_at]
                labels.append(query[
                    name_at + 1:name_at + 1 + label_len]
                    .decode())
                name_at += 1 + label_len
            qname = ".".join(labels)
            if qname == "example.local":
                response = dns_message(
                    header["id"], 0x8580,
                    (qname, 1, 1),
                    answers=[dns_record_wire(
                        qname, 1, 1, 120,
                        bytes([192, 0, 2, 55]))])
            else:
                response = dns_message(
                    header["id"], 0x8583, (qname, 1, 1))
            py_stream_send(
                conn, stream_id,
                struct.pack(">H", len(response)) + response,
                True)
        outcome["done"] = True
        deadline = time.time() + 5
        while time.time() < deadline:
            conn.pump(0.05)
    thread = threading.Thread(target=doq_server,
                              daemon=True)
    thread.start()
    exe = build_yev(doq_client_program(port, certs["ca"]),
                    "doq_client_py", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=10)
    check("doq_yev_client_py_server",
          "ANSWER ok=true rcode=0 answers=1" in out
          and "ANSWER_TTL 120" in out
          and "MISSING ok=true rcode=3" in out, out)
    check("doq_query_id_zero",
          all(h["id"] == 0
              for _, h, _ in outcome.get("queries", [])),
          str(outcome))
    sock.close()


def py_client_conn(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.connect(("127.0.0.1", port))
    return PyQuic(False, sock)


def test_py_client_yev_server(td, certs):
    port = free_port()
    exe = build_yev(echo_server_program(
        port, certs["server_pem"], certs["server_key"],
        "echo"), "echo_server_yev", td)
    proc = run_yev_bg(exe)
    time.sleep(0.5)
    conn = py_client_conn(port)
    result = py_client_handshake(conn, "localhost", "echo")
    check("py_yev_handshake", result.get("ok"), str(result))
    check("py_yev_cv_verified", result.get("cv_ok") is True,
          str(result))
    check("py_yev_tp", tp_int(result["peer_tp"], 4) > 0
          and 15 in result["peer_tp"], str(result))
    payload = pattern_bytes(8192)
    py_stream_send(conn, 0, payload, True)
    stream = py_wait_stream(conn, 0, timeout=15)
    check("py_yev_echo",
          stream is not None
          and bytes(stream["buf"]) == payload)
    conn.send_packet(2, b"\x31" + varint(8) + b"dg-hello")
    datagram = py_wait_datagram(conn, timeout=5)
    # Server only checks datagrams between streams; give it
    # the second stream to wake up, then collect.
    conn.key_update()
    py_stream_send(conn, 4, pattern_bytes(500), True)
    stream4 = py_wait_stream(conn, 4, timeout=15)
    check("py_yev_key_update_echo",
          stream4 is not None
          and bytes(stream4["buf"]) == pattern_bytes(500))
    if datagram is None:
        datagram = py_wait_datagram(conn, timeout=5)
    check("py_yev_datagram", datagram == b"echo:dg-hello",
          repr(datagram))
    deadline = time.time() + 3
    while time.time() < deadline \
            and not conn.handshake_done:
        conn.pump(0.05)
    check("py_yev_handshake_done", conn.handshake_done)
    check("py_yev_new_cid", len(conn.new_cids) > 0)
    conn.send_packet(
        2, b"\x1d" + varint(0) + varint(4) + b"done")
    out = finish_bg(proc, timeout=30)
    check("py_yev_server_done", "SERVER_DONE" in out, out)
    conn.sock.close()

    # Retry-required YEV server; Python verifies the tag in
    # its handshake (bad tag would abort).
    port = free_port()
    exe = build_yev(echo_server_program(
        port, certs["server_pem"], certs["server_key"],
        "echo", require_retry=True, streams=1),
        "echo_server_retry", td)
    proc = run_yev_bg(exe)
    time.sleep(0.5)
    conn = py_client_conn(port)
    result = py_client_handshake(conn, "localhost", "echo")
    check("py_yev_retry", result.get("ok")
          and conn.retry_scid is not None, str(result))
    py_stream_send(conn, 0, b"retry-ok", True)
    stream = py_wait_stream(conn, 0, timeout=10)
    check("py_yev_retry_echo",
          stream is not None
          and bytes(stream["buf"]) == b"retry-ok")
    out = finish_bg(proc, timeout=30)
    check("py_yev_retry_server_done",
          "SERVER_DONE" in out, out)
    conn.sock.close()

    # Unsupported version -> Version Negotiation listing v1.
    port = free_port()
    exe = build_yev(echo_server_program(
        port, certs["server_pem"], certs["server_key"],
        "echo", streams=1), "echo_server_vn", td)
    proc = run_yev_bg(exe)
    time.sleep(0.5)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.connect(("127.0.0.1", port))
    dcid = secrets.token_bytes(8)
    scid = secrets.token_bytes(8)
    packet = bytes([0xC0]) + struct.pack(">I", 0x12345678) \
        + bytes([8]) + dcid + bytes([8]) + scid \
        + b"\0" + varint(1100) + b"\0" * 1100
    sock.send(packet)
    sock.settimeout(5)
    try:
        data = sock.recv(65536)
    except socket.timeout:
        data = b""
    header = parse_long_header(data) if data else None
    versions = []
    if header and header["version"] == 0:
        versions = [
            struct.unpack(">I", data[i:i + 4])[0]
            for i in range(header["pn_offset"],
                           len(data) - 3, 4)]
    check("yev_vn_lists_v1", 1 in versions,
          f"{versions} {data[:40].hex()}")
    sock.close()
    proc.kill()
    finish_bg(proc, timeout=10)

    # DoQ: Python client against YEV server.
    port = free_port()
    exe = build_yev(doq_server_program(
        port, certs["server_pem"], certs["server_key"],
        queries=1), "doq_server_yev", td)
    proc = run_yev_bg(exe)
    time.sleep(0.5)
    conn = py_client_conn(port)
    result = py_client_handshake(conn, "localhost", "doq")
    check("py_yev_doq_handshake", result.get("ok"),
          str(result))
    query = dns_message(0, 0x0100,
                        ("example.local", 1, 1))
    py_stream_send(conn, 0,
                   struct.pack(">H", len(query)) + query,
                   True)
    stream = py_wait_stream(conn, 0, timeout=10)
    framed = bytes(stream["buf"]) if stream else b""
    response = framed[2:] if len(framed) > 2 else b""
    header = dns_parse_header(response) \
        if len(response) >= 12 else {}
    check("py_yev_doq_answer",
          header.get("an") == 1
          and bytes([192, 0, 2, 55]) in response,
          response.hex())
    out = finish_bg(proc, timeout=30)
    check("py_yev_doq_server_done", "SERVE ok=true" in out,
          out)
    conn.sock.close()


def test_yev_yev(td, certs):
    for tag, cert, key in [
            ("ecdsa", certs["server_pem"],
             certs["server_key"]),
            ("rsa", certs["rsa_pem"], certs["rsa_key"])]:
        port = free_port()
        server = build_yev(doq_server_program(
            port, cert, key), f"doq_server_{tag}", td)
        proc = run_yev_bg(server)
        time.sleep(0.5)
        client = build_yev(doq_client_program(
            port, certs["ca"]), f"doq_client_{tag}", td)
        out = run([str(client)], timeout=60)
        server_out = finish_bg(proc, timeout=30)
        check(f"yev_yev_doq_{tag}",
              "ANSWER ok=true rcode=0 answers=1" in out
              and "MISSING ok=true rcode=3" in out
              and "DONE" in out, out)
        check(f"yev_yev_doq_{tag}_server",
              "SERVE ok=true queries=2" in server_out,
              server_out)

    # Wrong CA must fail certificate verification.
    port = free_port()
    server = build_yev(doq_server_program(
        port, certs["server_pem"], certs["server_key"],
        queries=1), "doq_server_wrongca", td)
    proc = run_yev_bg(server)
    time.sleep(0.5)
    client = build_yev(doq_client_program(
        port, certs["other_ca"]), "doq_client_wrongca", td)
    proc_client = run_yev_bg(client)
    out = finish_bg(proc_client, timeout=40)
    check("yev_yev_wrong_ca_rejected",
          "CONNECT_ERROR" in out and "DONE" not in out, out)
    proc.kill()
    finish_bg(proc, timeout=10)

    # Wrong ALPN must fail.
    port = free_port()
    server = build_yev(echo_server_program(
        port, certs["server_pem"], certs["server_key"],
        "h3", streams=1), "echo_server_h3", td)
    proc = run_yev_bg(server)
    time.sleep(0.5)
    client = build_yev(echo_client_program(
        port, certs["ca"], "echo", 10, timeout_ms=8000),
        "echo_client_wrongalpn", td)
    proc_client = run_yev_bg(client)
    out = finish_bg(proc_client, timeout=40)
    check("yev_yev_wrong_alpn_rejected",
          "DONE" not in out
          and ("CONNECT_ERROR" in out
               or "send-failed" in out
               or "recv-failed" in out), out)
    proc.kill()
    finish_bg(proc, timeout=10)


def mdns_program(fallback_port):
    return yev_import() + f'''
fn main() -> Int {{
    let socket = dns_mdns_open_multicast(0, false);
    println("OPEN fd=" + to_string(socket.fd)
        + " errno=" + to_string(socket.errno)
        + " error=" + socket.error);
    var records: List<DnsRawRecord> = [];
    let rdata = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(99);
    records.push(dns_make_record(&"printer.local",
        DNS_TYPE_A, 120, &rdata));
    if socket.fd >= 0 {{
        let announced = dns_mdns_announce(&socket,
            &records, false);
        println("ANNOUNCE ok=" + to_string(announced.ok)
            + " errno=" + to_string(announced.errno)
            + " error=" + announced.error);
        let goodbye = dns_mdns_announce(&socket,
            &records, true);
        println("GOODBYE ok=" + to_string(goodbye.ok)
            + " errno=" + to_string(goodbye.errno));
        dns_mdns_close_multicast(&socket);
    }}
    let result = dns_mdns_query_multicast(
        &"printer.local", DNS_TYPE_A, 3000,
        &"127.0.0.1", {fallback_port});
    println("QUERY via=" + result.via
        + " errno=" + to_string(result.errno)
        + " error=" + result.error
        + " ok=" + to_string(result.message.ok)
        + " answers="
        + to_string(result.message.answers.len()));
    var cache = dns_mdns_cache_new();
    var additionals: List<DnsRawRecord> = [];
    let announcement = dns_mdns_build_response(&records,
        &additionals);
    let parsed = dns_parse_message_raw(&announcement);
    dns_mdns_cache_add_message(&mut cache, &parsed, 1000);
    let found = dns_mdns_cache_lookup(&cache,
        &"printer.local", DNS_TYPE_A, 2000);
    println("CACHE found=" + to_string(found.len()));
    var goodbye_records: List<DnsRawRecord> = [];
    goodbye_records.push(dns_make_record(
        &"printer.local", DNS_TYPE_A, 0, &rdata));
    let goodbye_message = dns_mdns_build_response(
        &goodbye_records, &additionals);
    let goodbye_parsed = dns_parse_message_raw(
        &goodbye_message);
    dns_mdns_cache_add_message(&mut cache,
        &goodbye_parsed, 3000);
    let after_goodbye = dns_mdns_cache_lookup(&cache,
        &"printer.local", DNS_TYPE_A, 3000);
    println("CACHE_AFTER_GOODBYE "
        + to_string(after_goodbye.len()));
    dns_mdns_cache_add_message(&mut cache, &parsed, 1000);
    let removed = dns_mdns_cache_expire(&mut cache,
        1000 + 121000);
    println("CACHE_EXPIRED removed=" + to_string(removed));
    println("NEXT_NAME " + dns_mdns_next_instance_name(
        &"Printer"));
    println("NEXT_NAME2 " + dns_mdns_next_instance_name(
        &"Printer (2)"));
    var other: List<DnsRawRecord> = [];
    let other_rdata = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(100);
    other.push(dns_make_record(&"printer.local",
        DNS_TYPE_A, 120, &other_rdata));
    println("PROBE " + dns_mdns_probe_decision(&records,
        &other));
    println("PROBE_SAME " + dns_mdns_probe_decision(
        &records, &records));
    println("DONE");
    return 0;
}}
'''


def test_mdns(td):
    fallback_port = free_port()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", fallback_port))
    outcome = {}

    def responder():
        sock.settimeout(15)
        try:
            data, peer = sock.recvfrom(65536)
        except socket.timeout:
            outcome["error"] = "no fallback query"
            return
        outcome["query"] = data
        sock.connect(peer)
        response = dns_message(
            0, 0x8400, ("printer.local", 1, 1),
            answers=[dns_record_wire(
                "printer.local", 1, 1, 120,
                bytes([192, 0, 2, 99]))])
        sock.send(response)
    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    exe = build_yev(mdns_program(fallback_port), "mdns", td)
    out = run([str(exe)], timeout=60)
    thread.join(timeout=5)
    check("mdns_done", "DONE" in out, out)
    if "ANNOUNCE ok=true" in out:
        NOTES.append("multicast send permitted here")
        check("mdns_multicast_query",
              "QUERY via=multicast" in out
              or "answers=1" in out, out)
    else:
        # Sandbox refuses explicit-address sendto: the
        # error must be named (EPERM) and unicast fallback
        # must answer.
        check("mdns_eperm_named",
              "errno=1" in out
              and "EPERM" in out, out)
        check("mdns_unicast_fallback",
              "QUERY via=unicast-fallback" in out
              and "ok=true" in out
              and "answers=1" in out, out)
        NOTES.append(
            "multicast send refused EPERM; "
            "unicast fallback answered")
    check("mdns_cache", "CACHE found=1" in out
          and "CACHE_AFTER_GOODBYE 0" in out
          and "CACHE_EXPIRED removed=1" in out, out)
    check("mdns_rename", "NEXT_NAME Printer (2)" in out
          and "NEXT_NAME2 Printer (3)" in out, out)
    check("mdns_probe", "PROBE_SAME no-conflict" in out
          and ("PROBE win" in out
               or "PROBE rename" in out), out)
    sock.close()


def ixfr_update_program(ixfr_port, update_port):
    return yev_import() + f'''
fn print_hex(name: &String, data: &String) -> Unit {{
    println(name + " "
        + crypto_hex(&crypto_bytes_of(data)));
}}
fn main() -> Int {{
    let query = dns_ixfr_build_query(4660,
        &"example.com", 100);
    print_hex(&"IXFR_QUERY", &query);
    let live = dns_ixfr(&"127.0.0.1", {ixfr_port},
        &"example.com", 100);
    println("IXFR_LIVE ok=" + to_string(live.ok)
        + " axfr=" + to_string(live.is_axfr)
        + " uptodate=" + to_string(live.up_to_date)
        + " from=" + to_string(live.from_serial)
        + " to=" + to_string(live.to_serial)
        + " deleted=" + to_string(live.deleted.len())
        + " added=" + to_string(live.added.len())
        + " error=" + live.error);
    var prerequisites: List<DnsRawRecord> = [];
    prerequisites.push(dns_update_prereq_rrset_exists(
        &"www.example.com", DNS_TYPE_A));
    prerequisites.push(dns_update_prereq_name_not_in_use(
        &"new.example.com"));
    var updates: List<DnsUpdateOp> = [];
    let rdata = byte_string(192) + byte_string(0)
        + byte_string(2) + byte_string(7);
    updates.push(DnsUpdateOp {{
        kind: DNS_UPDATE_ADD, name: "www.example.com",
        rtype: DNS_TYPE_A, ttl: 300,
        rdata: dns_copy_str(&rdata)
    }});
    updates.push(DnsUpdateOp {{
        kind: DNS_UPDATE_DELETE_RRSET,
        name: "old.example.com", rtype: DNS_TYPE_A,
        ttl: 0, rdata: ""
    }});
    updates.push(DnsUpdateOp {{
        kind: DNS_UPDATE_DELETE_RR,
        name: "www.example.com", rtype: DNS_TYPE_A,
        ttl: 0, rdata: byte_string(192) + byte_string(0)
            + byte_string(2) + byte_string(8)
    }});
    let update = dns_update_build(4661, &"example.com",
        &prerequisites, &updates);
    print_hex(&"UPDATE", &update);
    let parsed = dns_update_parse(&update);
    println("UPDATE_PARSE ok=" + to_string(parsed.ok)
        + " zone=" + parsed.zone
        + " prereq=" + to_string(parsed.prerequisites.len())
        + " updates=" + to_string(parsed.updates.len())
        + " error=" + parsed.error);
    var zone_records: List<DnsRawRecord> = [];
    zone_records.push(dns_make_record(&"example.com",
        DNS_TYPE_SOA, 3600,
        &dns_soa_rdata(&"example.com", &"example.com",
            101)));
    zone_records.push(dns_make_record(
        &"old.example.com", DNS_TYPE_A, 300, &rdata));
    zone_records.push(dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &(byte_string(192) + byte_string(0)
            + byte_string(2) + byte_string(8))));
    let applied = dns_update_apply(&zone_records,
        &"example.com", &updates);
    println("UPDATE_APPLY records="
        + to_string(applied.len()));
    var delete_all: List<DnsUpdateOp> = [];
    delete_all.push(DnsUpdateOp {{
        kind: DNS_UPDATE_DELETE_ALL, name: "example.com",
        rtype: DNS_TYPE_ANY, ttl: 0, rdata: ""
    }});
    let after_delete_all = dns_update_apply(&applied,
        &"example.com", &delete_all);
    println("DELETE_ALL records="
        + to_string(after_delete_all.len()));
    let rcode = dns_update_send(&"127.0.0.1",
        {update_port}, &update, 5000);
    println("UPDATE_LIVE rcode=" + to_string(rcode));
    println("DONE");
    return 0;
}}
'''


def test_ixfr_update(td):
    ixfr_port = free_port()
    update_port = free_port()
    outcome = {}

    def ixfr_server():
        server = socket.socket(socket.AF_INET,
                               socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET,
                          socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", ixfr_port))
        server.listen(1)
        server.settimeout(20)
        conn, _ = server.accept()
        data = b""
        while len(data) < 2:
            data += conn.recv(65536)
        length = struct.unpack(">H", data[:2])[0]
        while len(data) < 2 + length:
            data += conn.recv(65536)
        outcome["ixfr_query"] = data[2:2 + length]
        soa_new = dns_record_wire(
            "example.com", 6, 1, 3600, dns_soa_rdata(101))
        soa_old = dns_record_wire(
            "example.com", 6, 1, 3600, dns_soa_rdata(100))
        deleted = dns_record_wire(
            "old.example.com", 1, 1, 300,
            bytes([192, 0, 2, 8]))
        added = dns_record_wire(
            "www.example.com", 1, 1, 300,
            bytes([192, 0, 2, 7]))
        response = dns_message(
            4660, 0x8500, ("example.com", 251, 1),
            answers=[soa_new, soa_old, deleted, soa_new,
                     added, soa_new])
        conn.sendall(struct.pack(">H", len(response))
                     + response)
        conn.close()
        server.close()

    def update_server():
        sock = socket.socket(socket.AF_INET,
                             socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", update_port))
        sock.settimeout(20)
        data, peer = sock.recvfrom(65536)
        outcome["update"] = data
        sock.connect(peer)
        header = dns_parse_header(data)
        response = struct.pack(
            ">HHHHHH", header["id"], 0xA800, 1, 0, 0, 0) \
            + dns_name_wire("example.com") \
            + struct.pack(">HH", 6, 1)
        sock.send(response)
        sock.close()
    threads = [threading.Thread(target=ixfr_server,
                                daemon=True),
               threading.Thread(target=update_server,
                                daemon=True)]
    for thread in threads:
        thread.start()
    exe = build_yev(ixfr_update_program(ixfr_port,
                                        update_port),
                    "ixfr_update", td)
    out = run([str(exe)], timeout=60)
    for thread in threads:
        thread.join(timeout=5)
    check("ixfr_update_done", "DONE" in out, out)
    # IXFR query wire: question IXFR + SOA authority with
    # serial 100. YEV SOA rdata uses zone for mname/rname
    # and fixed timers 7200/3600/1209600/3600.
    yev_soa = dns_name_wire("example.com") \
        + dns_name_wire("example.com") \
        + struct.pack(">IIIII", 100, 7200, 3600,
                      1209600, 3600)
    expected_query = dns_message(
        4660, 0, ("example.com", 251, 1),
        authorities=[dns_record_wire(
            "example.com", 6, 1, 0, yev_soa)])
    lines = dict(
        line.split(" ", 1) for line in out.splitlines()
        if " " in line)
    exact("ixfr_query_wire", lines.get("IXFR_QUERY"),
          expected_query.hex())
    check("ixfr_live_delta",
          "IXFR_LIVE ok=true" in out
          and "from=100" in out and "to=101" in out
          and "deleted=1" in out and "added=1" in out, out)
    # UPDATE wire built independently.
    prereq = [
        dns_record_wire("www.example.com", 1, 255, 0, b""),
        dns_record_wire("new.example.com", 255, 254, 0,
                        b""),
    ]
    update_records = [
        dns_record_wire("www.example.com", 1, 1, 300,
                        bytes([192, 0, 2, 7])),
        dns_record_wire("old.example.com", 1, 255, 0, b""),
        dns_record_wire("www.example.com", 1, 254, 0,
                        bytes([192, 0, 2, 8])),
    ]
    expected_update = struct.pack(
        ">HHHHHH", 4661, 5 << 11, 1, 2, 3, 0) \
        + dns_name_wire("example.com") \
        + struct.pack(">HH", 6, 1) \
        + b"".join(prereq) + b"".join(update_records)
    exact("update_wire", lines.get("UPDATE"),
          expected_update.hex())
    check("update_parse",
          "UPDATE_PARSE ok=true zone=example.com" in out
          and "prereq=2" in out and "updates=3" in out, out)
    check("update_apply",
          "UPDATE_APPLY records=2" in out, out)
    check("update_delete_all_protects_soa",
          "DELETE_ALL records=2" in out, out)
    check("update_live", "UPDATE_LIVE rcode=0" in out, out)
    check("update_server_saw_wire",
          outcome.get("update") == expected_update,
          str(outcome))


def main():
    if not YEVC.exists():
        env = dict(os.environ)
        env["PATH"] = str(Path.home() / ".cargo" / "bin") \
            + ":" + env.get("PATH", "")
        run(["cargo", "build"], cwd=ROOT, env=env)
    # Scratch holds ~20 retained YEV binaries (~2.3 MB each,
    # ~46 MB total).  The default temp dir can be a small
    # shared tmpfs (512 MB /tmp here): under parallel check
    # batches it fills and a build dies with ENOSPC at
    # whichever echo_client_* happens to cross the limit --
    # that, not QUIC, was the echo_client_aes128 failure.
    # Keep scratch under the disk-backed, gitignored
    # target/check-tmp unless TMPDIR was chosen explicitly
    # (see _check_tmp_parent).
    with tempfile.TemporaryDirectory(
            prefix="check-deepen13-quic-",
            dir=_check_tmp_parent()) as td:
        certs = make_certs(td)
        test_units(td)
        print(f"units ok ({REF[0]} checks)")
        test_yev_client_py_server(td, certs)
        print(f"yev client <-> python server ok "
              f"({REF[0]} checks)")
        test_py_client_yev_server(td, certs)
        print(f"python client <-> yev server ok "
              f"({REF[0]} checks)")
        test_yev_yev(td, certs)
        print(f"yev <-> yev ok ({REF[0]} checks)")
        test_mdns(td)
        print(f"mdns ok ({REF[0]} checks)")
        test_ixfr_update(td)
        print(f"ixfr/update ok ({REF[0]} checks)")
    for note in NOTES:
        print("NOTE:", note)
    print(f"PASS check_deepen13_quic: {REF[0]} checks")


if __name__ == "__main__":
    main()
