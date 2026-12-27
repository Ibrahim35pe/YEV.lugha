#!/usr/bin/env python3
"""Closure36-c: secure_storage at-rest AEAD + device labeling.

Item 16: runs tests/engines3/secure_enc_test.yev (36 checks:
roundtrip, wrong passphrase/key, tamper, context binding,
vault export/import, raw file hides secret), then verifies
the envelope format against an INDEPENDENT pure-Python
ChaCha20-Poly1305 + PBKDF2-HMAC-SHA256 oracle both ways
(YEV seals -> Python opens; Python seals -> YEV opens), so
the format is standard AEAD, not a home-made cipher.

Item 27: every device unit header + docs page carries an
explicit Adapter status block, and the claims match the
code (YevHardwareSessions uncalled, sensors/haptics wired
only in the Tasks bridge, gpu decision-only).
"""
import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure36-c"
FAILURES = []


def check(label, cond, detail=""):
    print(("[ok] " if cond else "[FAIL] ") + label
          + ("" if cond else f" {detail}"))
    if not cond:
        FAILURES.append(label)


def run(cmd, timeout=600):
    env = dict(os.environ)
    env.setdefault("TMPDIR", str(ROOT / "target" / "check-tmp"))
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=ROOT, env=env)


# ---- independent ChaCha20-Poly1305 oracle (RFC 8439) ----
def _rotl(v, n):
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF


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
    const = b"expand 32-byte k"
    state = list(struct.unpack("<4I", const)
                 + struct.unpack("<8I", key)
                 + (counter,) + struct.unpack("<3I", nonce))
    work = state[:]
    for _ in range(10):
        _qr(work, 0, 4, 8, 12); _qr(work, 1, 5, 9, 13)
        _qr(work, 2, 6, 10, 14); _qr(work, 3, 7, 11, 15)
        _qr(work, 0, 5, 10, 15); _qr(work, 1, 6, 11, 12)
        _qr(work, 2, 7, 8, 13); _qr(work, 3, 4, 9, 14)
    return struct.pack(
        "<16I", *[((w + s) & 0xFFFFFFFF)
                  for w, s in zip(work, state)])


def _chacha_xor(key, nonce, counter, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        block = _chacha_block(key, nonce, counter)
        counter += 1
        out += bytes(a ^ b for a, b in
                     zip(data[i:i + 64], block))
    return bytes(out)


def _poly1305(msg, key):
    r = int.from_bytes(key[:16], "little") & \
        0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(msg), 16):
        chunk = msg[i:i + 16]
        n = int.from_bytes(chunk, "little") + (1 << (8 * len(chunk)))
        acc = ((acc + n) * r) % p
    return ((acc + s) % (1 << 128)).to_bytes(16, "little")


def _aead_seal(key, nonce, plaintext, aad):
    poly_key = _chacha_block(key, nonce, 0)[:32]
    ct = _chacha_xor(key, nonce, 1, plaintext)
    mac_data = (aad + b"\x00" * (-len(aad) % 16) + ct
                + b"\x00" * (-len(ct) % 16)
                + struct.pack("<Q", len(aad))
                + struct.pack("<Q", len(ct)))
    return ct + _poly1305(mac_data, poly_key)


def _aead_open(key, nonce, sealed, aad):
    ct, tag = sealed[:-16], sealed[-16:]
    poly_key = _chacha_block(key, nonce, 0)[:32]
    mac_data = (aad + b"\x00" * (-len(aad) % 16) + ct
                + b"\x00" * (-len(ct) % 16)
                + struct.pack("<Q", len(aad))
                + struct.pack("<Q", len(ct)))
    if _poly1305(mac_data, poly_key) != tag:
        return None
    return _chacha_xor(key, nonce, 1, ct)


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    check("yevc binary exists", YEVC.exists(), str(YEVC))

    # ---- YEV test program ----
    r = run([str(YEVC), "run",
             "tests/engines3/secure_enc_test.yev"])
    check("secure_enc_test passes",
          r.returncode == 0 and "ALL CHECKS PASSED" in r.stdout
          and "checks passed: 36" in r.stdout,
          r.stdout[-400:] + r.stderr[-400:])
    raw = Path("/tmp/yev_secure_enc_test.txt").read_text()
    check("raw encrypted file has no secret",
          "s3cr3t-value-123" not in raw
          and raw.startswith("yevsec-enc1:chacha20poly1305:"))

    # ---- oracle: YEV seals, Python opens ----
    probe = TMP / "seal.yev"
    probe.write_text(
        'import "%s/std/secure_storage.yev";\n'
        'fn main() -> Int {\n'
        '    let s = sec_encrypt_secret_value(&"api_token",'
        ' &"oracle-secret-42", &"oracle pw", 2000);\n'
        '    println(s.value);\n'
        '    return 0;\n}\n' % ROOT)
    r = run([str(YEVC), "run", str(probe)])
    envelope = r.stdout.strip().splitlines()[-1] \
        if r.stdout.strip() else ""
    parts = envelope.split(":")
    ok = len(parts) == 7 and parts[2] == "pbkdf2-sha256"
    check("yev envelope shape", ok, envelope[:80])
    if ok:
        key = hashlib.pbkdf2_hmac(
            "sha256", b"oracle pw",
            bytes.fromhex(parts[3 + 1]), int(parts[3]), 32)
        aad = (":".join(parts[:6])
               + "\nsecret:api_token").encode()
        opened = _aead_open(key, bytes.fromhex(parts[5]),
                            bytes.fromhex(parts[6]), aad)
        check("python oracle opens yev envelope",
              opened == b"oracle-secret-42", repr(opened))
        bad_key = hashlib.pbkdf2_hmac(
            "sha256", b"wrong pw",
            bytes.fromhex(parts[4]), int(parts[3]), 32)
        check("python oracle wrong passphrase fails",
              _aead_open(bad_key, bytes.fromhex(parts[5]),
                         bytes.fromhex(parts[6]), aad) is None)

    # ---- oracle: Python seals, YEV opens ----
    salt = bytes(range(16))
    nonce = bytes(range(12))
    key = hashlib.pbkdf2_hmac("sha256", b"oracle pw", salt,
                              2000, 32)
    header = ("yevsec-enc1:chacha20poly1305:pbkdf2-sha256:"
              f"2000:{salt.hex()}:{nonce.hex()}")
    aad = (header + "\nsecret:api_token").encode()
    sealed = _aead_seal(key, nonce, b"python-made-secret", aad)
    py_envelope = header + ":" + sealed.hex()
    probe2 = TMP / "open.yev"
    probe2.write_text(
        'import "%s/std/secure_storage.yev";\n'
        'fn main() -> Int {\n'
        '    let o = sec_decrypt_secret_value(&"api_token",'
        ' &"%s", &"oracle pw");\n'
        '    println(o.value);\n'
        '    let w = sec_decrypt_secret_value(&"api_token",'
        ' &"%s", &"wrong");\n'
        '    println(sec_error_name(w.error));\n'
        '    return 0;\n}\n' % (ROOT, py_envelope, py_envelope))
    r = run([str(YEVC), "run", str(probe2)])
    check("yev opens python-sealed envelope",
          "python-made-secret" in r.stdout
          and "decrypt-failed" in r.stdout,
          r.stdout[-300:] + r.stderr[-300:])

    # ---- item 27 labeling matches code ----
    units = ["camera", "location", "sensors", "biometric",
             "bluetooth_nfc", "haptics", "gpu", "mobile"]
    for unit in units:
        header = (ROOT / f"std/{unit}.yev").read_text()[:4000]
        doc = (ROOT / f"docs/std/{unit}.md").read_text()
        check(f"{unit} header adapter status",
              "Adapter status (closure36-c)" in header)
        check(f"{unit} docs adapter status",
              "## Adapter status" in doc)
    java = (ROOT / "android/java/com/yev/tasks"
            / "YevHardwareSessions.java").read_text()
    activity = (ROOT / "android/java/com/yev/tasks"
                / "YevActivity.java").read_text()
    bridge = (ROOT / "android/yev_android_bridge.c").read_text()
    check("hardware sessions really uncalled",
          "YevHardwareSessions" not in activity
          and "YevHardwareSessions" not in bridge
          and "NOTHING" in java
          and "instantiates or calls this class" in java)
    check("sensors wired claim matches bridge",
          "ASensorManager" in bridge
          or "ASensorEventQueue" in bridge)
    check("haptics wired claim matches bridge",
          "haptic_tick" in bridge and "vibrator" in bridge)
    check("gpu software-renderer claim present",
          "renderer is software" in
          (ROOT / "std/gpu.yev").read_text()[:4000])
    manifest = "\n".join(
        line for line in (ROOT / "android/app"
                          / "AndroidManifest.xml")
        .read_text().splitlines()
        if "uses-permission" in line)
    check("manifest declares no device permissions",
          all(p not in manifest for p in (
              "android.permission.CAMERA",
              "ACCESS_FINE_LOCATION", "USE_BIOMETRIC",
              "BLUETOOTH_SCAN", "android.permission.NFC")))
    secure = (ROOT / "std/secure_storage.yev").read_text()
    check("secure_storage honest keystore status",
          "no generic Keystore/Keychain adapter in std"
          in secure and "iOS Keychain has no adapter" in secure)
    check("no new std units",
          len(list((ROOT / "std").glob("*.yev"))) == 118)

    print(f"closure36-c: {len(FAILURES)} failures")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
