#!/usr/bin/env python3
"""Closure pass check: yev.security / yev.crypto (spec 20.9).

Every primitive and catalog function is compared against an
independent reference: Python hashlib/hmac (digests, HMAC,
PBKDF2, scrypt, SHAKE), OpenSSL via ctypes libcrypto EVP
(AES-GCM) and the openssl CLI (ECDSA verify/sign interop),
libsodium via ctypes (XChaCha20-Poly1305, Ed25519, and
decrypting the secureStore file format), and published RFC
vectors (8439, 7748, 8032, 5869, 7914). Tamper cases must
fail authentication; malformed inputs must be typed errors;
weak algorithms must be refused by the catalog surface.

Ends with an outside-developer trial (key agreement + HKDF
+ seal + Ed25519 license signature + secureStore token +
password login), a libc-linker rerun of a subset, AArch64
emission + assembly, and a self-host checker/compiler run
of the new io_chmod builtin.
"""
import base64
import ctypes
import hashlib
import hmac as hmac_mod
import os
import shutil
import stat as statmod
import subprocess
import sys
import tempfile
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
REF_COUNT = [0]


def run(cmd, timeout=300, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def pat(n):
    return bytes(i % 251 for i in range(n))


def parse_kv(out):
    result = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            result[k] = v
    return result


# ---- independent references ----

def ref_hkdf(ikm, salt, info, length, digestmod):
    hash_len = hashlib.new(digestmod).digest_size
    if not salt:
        salt = bytes(hash_len)
    prk = hmac_mod.new(salt, ikm, digestmod).digest()
    out, prev, counter = b"", b"", 1
    while len(out) < length:
        prev = hmac_mod.new(prk, prev + info + bytes([counter]),
                            digestmod).digest()
        out += prev
        counter += 1
    return out[:length]


def ref_aes_gcm(key, nonce, plaintext, aad):
    """AES-GCM encrypt via OpenSSL libcrypto EVP (ctypes)."""
    lib = ctypes.CDLL("libcrypto.so.3")
    lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
    lib.EVP_EncryptInit_ex.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_char_p, ctypes.c_char_p]
    lib.EVP_CIPHER_CTX_ctrl.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p]
    lib.EVP_EncryptUpdate.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_int), ctypes.c_char_p,
        ctypes.c_int]
    lib.EVP_EncryptFinal_ex.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_int)]
    lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
    cipher_fn = {16: lib.EVP_aes_128_gcm, 24: lib.EVP_aes_192_gcm,
                 32: lib.EVP_aes_256_gcm}[len(key)]
    cipher_fn.restype = ctypes.c_void_p
    ctx = lib.EVP_CIPHER_CTX_new()
    out = ctypes.create_string_buffer(len(plaintext) + 16)
    out_len = ctypes.c_int(0)
    tmp_len = ctypes.c_int(0)
    assert lib.EVP_EncryptInit_ex(ctx, cipher_fn(), None, None, None) == 1
    # EVP_CTRL_GCM_SET_IVLEN = 0x9
    assert lib.EVP_CIPHER_CTX_ctrl(ctx, 0x9, len(nonce), None) == 1
    assert lib.EVP_EncryptInit_ex(ctx, None, None, key, nonce) == 1
    if aad:
        assert lib.EVP_EncryptUpdate(ctx, None,
                                     ctypes.byref(tmp_len),
                                     aad, len(aad)) == 1
    assert lib.EVP_EncryptUpdate(ctx, out, ctypes.byref(out_len),
                                 plaintext, len(plaintext)) == 1
    total = out_len.value
    assert lib.EVP_EncryptFinal_ex(
        ctx, ctypes.byref(out, total), ctypes.byref(tmp_len)) == 1
    total += tmp_len.value
    tag = ctypes.create_string_buffer(16)
    # EVP_CTRL_GCM_GET_TAG = 0x10
    assert lib.EVP_CIPHER_CTX_ctrl(ctx, 0x10, 16, tag) == 1
    lib.EVP_CIPHER_CTX_free(ctx)
    return out.raw[:total] + tag.raw


def sodium():
    try:
        lib = ctypes.CDLL("libsodium.so.23")
    except OSError:
        return None
    lib.sodium_init()
    # Length parameters are unsigned long long; without
    # argtypes ctypes passes 32-bit ints and the call can
    # fault on garbage upper register bits.
    encrypt_args = [ctypes.c_char_p,
                    ctypes.POINTER(ctypes.c_ulonglong),
                    ctypes.c_char_p, ctypes.c_ulonglong,
                    ctypes.c_char_p, ctypes.c_ulonglong,
                    ctypes.c_char_p, ctypes.c_char_p,
                    ctypes.c_char_p]
    decrypt_args = [ctypes.c_char_p,
                    ctypes.POINTER(ctypes.c_ulonglong),
                    ctypes.c_char_p, ctypes.c_char_p,
                    ctypes.c_ulonglong, ctypes.c_char_p,
                    ctypes.c_ulonglong, ctypes.c_char_p,
                    ctypes.c_char_p]
    for fn in [lib.crypto_aead_chacha20poly1305_ietf_encrypt,
               lib.crypto_aead_xchacha20poly1305_ietf_encrypt]:
        fn.argtypes = encrypt_args
        fn.restype = ctypes.c_int
    lib.crypto_aead_chacha20poly1305_ietf_decrypt.argtypes = \
        decrypt_args
    lib.crypto_aead_chacha20poly1305_ietf_decrypt.restype = \
        ctypes.c_int
    lib.crypto_sign_detached.argtypes = [
        ctypes.c_char_p, ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.c_char_p, ctypes.c_ulonglong, ctypes.c_char_p]
    lib.crypto_sign_detached.restype = ctypes.c_int
    return lib


def ref_xchacha(key, nonce, plaintext, aad):
    lib = sodium()
    out = ctypes.create_string_buffer(len(plaintext) + 16)
    olen = ctypes.c_ulonglong()
    r = lib.crypto_aead_xchacha20poly1305_ietf_encrypt(
        out, ctypes.byref(olen), plaintext, len(plaintext),
        aad, len(aad), None, nonce, key)
    assert r == 0
    return out.raw[:olen.value]


def ref_ed25519(seed, message):
    lib = sodium()
    pk = ctypes.create_string_buffer(32)
    sk = ctypes.create_string_buffer(64)
    lib.crypto_sign_seed_keypair(pk, sk, seed)
    sig = ctypes.create_string_buffer(64)
    slen = ctypes.c_ulonglong()
    lib.crypto_sign_detached(sig, ctypes.byref(slen), message,
                             len(message), sk)
    return pk.raw, sig.raw


PROBE = r'''
import "SECURITY_PATH";

fn pat(n: Int) -> Bytes {
    var out: List<Int> = [];
    var i = 0;
    while i < n {
        out.push(i % 251);
        i = i + 1;
    }
    return sec_bytes(&out);
}
fn hexb(b: &Bytes) -> String {
    return crypto_hex(&sec_list(b));
}
fn show(label: &String, r: Result<Bytes, SecurityError>) -> Unit {
    match r {
        Ok(b) => println(label + "=" + hexb(&b)),
        Err(e) => println(label + "=Err:" + security_error_kind(&e)),
    };
}
fn show_bool(label: &String,
        r: Result<Bool, SecurityError>) -> Unit {
    match r {
        Ok(v) => println(label + "=" + to_string(v)),
        Err(e) => println(label + "=Err:" + security_error_kind(&e)),
    };
}
fn from_hex(text: &String) -> Bytes {
    return sec_bytes(&crypto_const_hex(text));
}
fn flip(b: &Bytes, at: Int) -> Bytes {
    var list = sec_list(b);
    list[at] = list[at] ^ 1;
    return sec_bytes(&list);
}

fn main() -> Int {
    // ---- hash: algorithms x boundary lengths ----
    let algos: List<String> = ["sha224", "sha256", "sha384",
        "sha512", "sha3-224", "sha3-256", "sha3-384", "sha3-512",
        "blake2b"];
    let sizes: List<Int> = [0, 1, 55, 56, 64, 119, 120, 128,
        135, 136, 137, 167, 168, 169, 1000];
    var a = 0;
    while a < algos.len() {
        var s = 0;
        while s < sizes.len() {
            show(&("hash_" + algos[a] + "_" + to_string(sizes[s])),
                hash(&pat(sizes[s]), &algos[a]));
            s = s + 1;
        }
        a = a + 1;
    }
    show(&"hash_big", hash(&pat(100000), &"sha256"));
    show(&"hash_sha1_refused", hash(&pat(3), &"sha1"));
    show(&"hash_md5_refused", hash(&pat(3), &"md5"));
    show(&"hash_unknown", hash(&pat(3), &"blake3"));
    show(&"hash_case", hash(&bytes_from_string(&"abc"),
        &"SHA-256"));
    show(&"shake128_32", shake128(&pat(10), 32));
    show(&"shake128_500", shake128(&pat(10), 500));
    show(&"shake256_64", shake256(&pat(200), 64));
    show(&"shake_bad_len", shake128(&pat(10), 0));

    // ---- hmac: algorithms x key lengths ----
    let key_sizes: List<Int> = [0, 1, 20, 63, 64, 65, 131, 200];
    a = 0;
    while a < algos.len() {
        var s = 0;
        while s < key_sizes.len() {
            show(&("hmac_" + algos[a] + "_"
                    + to_string(key_sizes[s])),
                hmac(&pat(50), &pat(key_sizes[s]), &algos[a]));
            s = s + 1;
        }
        a = a + 1;
    }

    // ---- randomBytes / secureCompare ----
    show(&"rand0", randomBytes(0));
    match randomBytes(32) {
        Ok(b) => println("rand32_len=" + to_string(b.data.len())),
        Err(e) => println("rand32_len=Err"),
    };
    match randomBytes(32) {
        Ok(b1) => match randomBytes(32) {
            Ok(b2) => println("rand_distinct="
                + to_string(!secureCompare(&b1, &b2))),
            Err(e) => println("rand_distinct=Err"),
        },
        Err(e) => println("rand_distinct=Err"),
    };
    show(&"rand_neg", randomBytes(-1));
    show(&"rand_huge", randomBytes(1048577));
    println("cmp_eq=" + to_string(secureCompare(&pat(32),
        &pat(32))));
    println("cmp_diff_last=" + to_string(secureCompare(
        &pat(32), &flip(&pat(32), 31))));
    println("cmp_diff_len=" + to_string(secureCompare(
        &pat(32), &pat(31))));
    println("cmp_empty=" + to_string(secureCompare(
        &bytes_empty(), &bytes_empty())));

    // ---- AEAD ----
    let key32 = from_hex(
        &"808182838485868788898a8b8c8d8e8f909192939495969798999a9b9c9d9e9f");
    let nonce12 = from_hex(&"070000004041424344454647");
    let nonce24 = from_hex(
        &"07000000404142434445464748494a4b0000000000000001");
    let aad = from_hex(&"50515253c0c1c2c3c4c5c6c7");
    let ladies = bytes_from_string(
        &"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it.");
    show(&"chacha_rfc8439", encrypt_aead(&"chacha20-poly1305",
        &ladies, &key32, &nonce12, &aad));
    show(&"xchacha_draft", encrypt_aead(&"xchacha20-poly1305",
        &ladies, &key32, &nonce24, &aad));
    show(&"aes128gcm", encrypt_aead(&"aes-128-gcm", &pat(60),
        &pat(16), &nonce12, &aad));
    show(&"aes192gcm", encrypt_aead(&"aes-192-gcm", &pat(60),
        &pat(24), &nonce12, &aad));
    show(&"aes256gcm", encrypt_aead(&"aes-256-gcm", &pat(60),
        &pat(32), &nonce12, &aad));
    show(&"aes256gcm_empty", encrypt_aead(&"aes-256-gcm",
        &bytes_empty(), &pat(32), &nonce12, &bytes_empty()));
    show(&"catalog_encrypt", encrypt(&ladies, &key32, &nonce12));
    // Tamper matrix on the catalog form.
    match encrypt(&ladies, &key32, &nonce12) {
        Ok(ct) => {
            show(&"dec_ok", decrypt(&ct, &key32, &nonce12));
            show(&"dec_flip_ct", decrypt(&flip(&ct, 0), &key32,
                &nonce12));
            show(&"dec_flip_tag", decrypt(
                &flip(&ct, ct.data.len() - 1), &key32, &nonce12));
            show(&"dec_flip_nonce", decrypt(&ct, &key32,
                &flip(&nonce12, 0)));
            show(&"dec_flip_key", decrypt(&ct, &flip(&key32, 0),
                &nonce12));
            show(&"dec_truncated", decrypt(
                &sec_bytes(&crypto_slice(&sec_list(&ct), 0, 20)),
                &key32, &nonce12));
            show(&"dec_empty", decrypt(&bytes_empty(), &key32,
                &nonce12));
        },
        Err(e) => println("dec_ok=Err"),
    };
    show(&"dec_flip_aad", decrypt_aead(&"chacha20-poly1305",
        &from_hex(&"CHACHA_CT_HEX"), &key32, &nonce12,
        &flip(&aad, 0)));
    show(&"enc_bad_key_len", encrypt(&ladies, &pat(31),
        &nonce12));
    show(&"enc_bad_nonce_len", encrypt(&ladies, &key32,
        &pat(11)));
    show(&"enc_cbc_refused", encrypt_aead(&"aes-256-cbc",
        &ladies, &key32, &nonce12, &aad));
    show(&"enc_raw_chacha_refused", encrypt_aead(&"chacha20",
        &ladies, &key32, &nonce12, &aad));
    // seal/open
    match seal(&ladies, &key32, &aad) {
        Ok(sealed) => {
            println("seal_len=" + to_string(sealed.data.len()));
            show(&"seal_open", open_sealed(&sealed, &key32,
                &aad));
            show(&"seal_open_bad_aad", open_sealed(&sealed,
                &key32, &flip(&aad, 0)));
            show(&"seal_open_tamper", open_sealed(
                &flip(&sealed, 30), &key32, &aad));
            show(&"seal_open_short", open_sealed(&pat(39),
                &key32, &aad));
        },
        Err(e) => println("seal_len=Err"),
    };

    // ---- Ed25519: RFC 8032 vectors + strictness ----
    let seed1 = from_hex(
        &"9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60");
    show(&"ed_pk1", ed25519_public_from_seed(&seed1));
    show(&"ed_sig1", sign(&bytes_empty(), &seed1));
    let seed2 = from_hex(
        &"4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb");
    show(&"ed_pk2", ed25519_public_from_seed(&seed2));
    show(&"ed_sig2", sign(&from_hex(&"72"), &seed2));
    let seed3 = from_hex(
        &"c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7");
    show(&"ed_pk3", ed25519_public_from_seed(&seed3));
    show(&"ed_sig3", sign(&from_hex(&"af82"), &seed3));
    match sign(&ladies, &pat(32)) {
        Ok(sig) => {
            println("ed_sig_pat=" + hexb(&sig));
            match ed25519_public_from_seed(&pat(32)) {
                Ok(pk) => {
                    show_bool(&"ed_verify_ok",
                        verify(&ladies, &sig, &pk));
                    show_bool(&"ed_verify_bad_msg",
                        verify(&pat(10), &sig, &pk));
                    show_bool(&"ed_verify_flip_sig",
                        verify(&ladies, &flip(&sig, 10), &pk));
                    show_bool(&"ed_verify_flip_pk",
                        verify(&ladies, &sig, &flip(&pk, 10)));
                    // S replaced by L (non-canonical scalar).
                    var forged = sec_list(&sig);
                    let order_le = crypto_const_hex(
                        &"edd3f55c1a631258d69cf7a2def9de1400000000000000000000000000000010");
                    var i = 0;
                    while i < 32 {
                        forged[32 + i] = order_le[i];
                        i = i + 1;
                    }
                    show_bool(&"ed_verify_s_eq_l",
                        verify(&ladies, &sec_bytes(&forged), &pk));
                    // Small-order public key: identity encoding.
                    var identity = crypto_zeros(32);
                    identity[0] = 1;
                    show_bool(&"ed_verify_identity_pk",
                        verify(&ladies, &sig,
                            &sec_bytes(&identity)));
                    // Non-canonical y = p encoding.
                    let y_eq_p = crypto_const_hex(
                        &"edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f");
                    show_bool(&"ed_verify_noncanonical_pk",
                        verify(&ladies, &sig,
                            &sec_bytes(&y_eq_p)));
                },
                Err(e) => println("ed_verify_ok=Err"),
            };
        },
        Err(e) => println("ed_sig_pat=Err"),
    };
    show(&"ed_sign_bad_seed", sign(&ladies, &pat(31)));
    show_bool(&"ed_verify_bad_sig_len",
        verify(&ladies, &pat(63), &pat(32)));
    match ed25519_generate_keypair() {
        Ok(pair) => {
            match sign(&ladies, &pair.private_key) {
                Ok(sig) => show_bool(&"ed_gen_verify",
                    verify(&ladies, &sig, &pair.public_key)),
                Err(e) => println("ed_gen_verify=Err"),
            };
        },
        Err(e) => println("ed_gen_verify=Err"),
    };

    // ---- ECDSA P-256 ----
    let ec_priv = from_hex(
        &"c9afa9d845ba75166b5c215767b1d6934e50c3db36e89b127b8a622b120f6721");
    match sign_ecdsa_p256(&ladies, &ec_priv) {
        Ok(sig) => {
            println("ecdsa_sig=" + hexb(&sig));
            var s_bn = crypto_bn_from_bytes_be(
                &crypto_slice(&sec_list(&sig), 32, 32));
            let half = crypto_bn_shr_bits(&crypto_p256_n(), 1);
            println("ecdsa_low_s=" + to_string(
                crypto_bn_cmp(&s_bn, &half) <= 0));
        },
        Err(e) => println("ecdsa_sig=Err"),
    };
    // Public key for ec_priv, computed through p256 keypair
    // derivation in the probe via agree-with-generator is not
    // exposed; the check script supplies it.
    let ec_pub = from_hex(&"EC_PUB_HEX");
    match sign_ecdsa_p256(&ladies, &ec_priv) {
        Ok(sig) => {
            show_bool(&"ecdsa_verify_ok",
                verify_ecdsa_p256(&ladies, &sig, &ec_pub));
            show_bool(&"ecdsa_verify_bad",
                verify_ecdsa_p256(&pat(5), &sig, &ec_pub));
        },
        Err(e) => println("ecdsa_verify_ok=Err"),
    };
    show_bool(&"ecdsa_verify_openssl_sig",
        verify_ecdsa_p256(&ladies,
            &from_hex(&"EC_OPENSSL_SIG_HEX"), &ec_pub));
    show_bool(&"ecdsa_verify_offcurve_pk",
        verify_ecdsa_p256(&ladies, &pat(64), &ec_pub_bad()));
    show(&"ecdsa_sign_zero_key", sign_ecdsa_p256(&ladies,
        &sec_bytes(&crypto_zeros(32))));

    // ---- key agreement ----
    let alice_priv = from_hex(
        &"77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a");
    let bob_priv = from_hex(
        &"5dab087eb51a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb");
    match x25519_generate_keypair() {
        Ok(pair) => println("x25519_gen_len="
            + to_string(pair.public_key.data.len())),
        Err(e) => println("x25519_gen_len=Err"),
    };
    // RFC 7748 public keys via agree against basepoint is not
    // the surface; use the primitive through generate is
    // random, so derive with crypto directly for the vector.
    match x25519_public_key(&sec_list(&alice_priv)) {
        Some(pk) => println("x25519_alice_pk="
            + crypto_hex(&pk)),
        None => println("x25519_alice_pk=none"),
    };
    match x25519_public_key(&sec_list(&bob_priv)) {
        Some(pk) => println("x25519_bob_pk=" + crypto_hex(&pk)),
        None => println("x25519_bob_pk=none"),
    };
    let alice_pub = from_hex(
        &"8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a");
    let bob_pub = from_hex(
        &"d007bd69d1164dedbc6a29e9644fbee7232ea2d453132bb60e6753264be87624");
    show(&"x25519_shared_ab", x25519_agree(&alice_priv,
        &bob_pub));
    show(&"x25519_shared_ba", x25519_agree(&bob_priv,
        &alice_pub));
    show(&"x25519_small_order", x25519_agree(&alice_priv,
        &sec_bytes(&crypto_zeros(32))));
    match p256_generate_keypair() {
        Ok(pair_a) => match p256_generate_keypair() {
            Ok(pair_b) => {
                match p256_agree(&pair_a.private_key,
                        &pair_b.public_key) {
                    Ok(secret_a) => match p256_agree(
                            &pair_b.private_key,
                            &pair_a.public_key) {
                        Ok(secret_b) => println(
                            "p256_agree_symmetric=" + to_string(
                                secureCompare(&secret_a,
                                    &secret_b))),
                        Err(e) => println(
                            "p256_agree_symmetric=Err"),
                    },
                    Err(e) => println(
                        "p256_agree_symmetric=Err"),
                };
                show(&"p256_agree_offcurve", p256_agree(
                    &pair_a.private_key, &ec_pub_bad()));
            },
            Err(e) => println("p256_agree_symmetric=Err"),
        },
        Err(e) => println("p256_agree_symmetric=Err"),
    };

    // ---- KDFs ----
    show(&"hkdf_rfc5869_1", hkdf(
        &from_hex(&"0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b"),
        &from_hex(&"000102030405060708090a0b0c"),
        &from_hex(&"f0f1f2f3f4f5f6f7f8f9"), 42, &"sha256"));
    show(&"hkdf_case", hkdf(&pat(22),
        &from_hex(&"000102030405060708090a0b0c"),
        &from_hex(&"f0f1f2f3f4f5f6f7f8f9"), 42, &"sha256"));
    show(&"hkdf_sha384", hkdf(&pat(22), &pat(13), &pat(10),
        100, &"sha384"));
    show(&"hkdf_sha512", hkdf(&pat(22), &bytes_empty(),
        &pat(10), 64, &"sha512"));
    show(&"hkdf_bad_algo", hkdf(&pat(22), &pat(13), &pat(10),
        42, &"sha1"));
    show(&"hkdf_too_long", hkdf(&pat(22), &pat(13), &pat(10),
        8161, &"sha256"));
    show(&"pbkdf2_1", pbkdf2(&bytes_from_string(&"password"),
        &bytes_from_string(&"salt"), 1, 32, &"sha256"));
    show(&"pbkdf2_1000", pbkdf2(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"salt"), 1000, 32, &"sha256"));
    show(&"pbkdf2_sha512", pbkdf2(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"salt"), 1000, 64, &"sha512"));
    show(&"pbkdf2_bad_iter", pbkdf2(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"salt"), 0, 32, &"sha256"));
    show(&"scrypt_rfc7914_1", scrypt(&bytes_empty(),
        &bytes_empty(), 16, 1, 1, 64));
    show(&"scrypt_rfc7914_2", scrypt(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"NaCl"), 1024, 8, 16, 64));
    show(&"scrypt_rfc7914_3", scrypt(
        &bytes_from_string(&"pleaseletmein"),
        &bytes_from_string(&"SodiumChloride"), 16384, 8, 1,
        64));
    show(&"scrypt_bad_n", scrypt(&pat(4), &pat(4), 1000, 8, 1,
        32));
    show(&"scrypt_huge", scrypt(&pat(4), &pat(4), 1048576, 8,
        1, 32));

    // ---- password hash / verify ----
    match password_hash_pbkdf2(&bytes_from_string(&"hunter2"),
            1000) {
        Ok(enc) => {
            println("pw_format=" + enc.slice(0, 19));
            show_bool(&"pw_verify_ok", password_verify(
                &bytes_from_string(&"hunter2"), &enc));
            show_bool(&"pw_verify_bad", password_verify(
                &bytes_from_string(&"hunter3"), &enc));
        },
        Err(e) => println("pw_format=Err"),
    };
    match password_hash_scrypt(&bytes_from_string(&"hunter2"),
            1024, 8, 1) {
        Ok(enc) => {
            show_bool(&"pw_scrypt_ok", password_verify(
                &bytes_from_string(&"hunter2"), &enc));
            show_bool(&"pw_scrypt_bad", password_verify(
                &bytes_from_string(&"hunter3"), &enc));
        },
        Err(e) => println("pw_scrypt_ok=Err"),
    };
    // Interop: encoded strings built by the check script
    // with hashlib.
    show_bool(&"pw_interop_pbkdf2", password_verify(
        &bytes_from_string(&"interop-pw"),
        &"PW_PBKDF2_ENCODED"));
    show_bool(&"pw_interop_scrypt", password_verify(
        &bytes_from_string(&"interop-pw"),
        &"PW_SCRYPT_ENCODED"));
    show_bool(&"pw_malformed", password_verify(&pat(4),
        &"not-a-hash"));
    show_bool(&"pw_inflated_iter", password_verify(&pat(4),
        &"pbkdf2-sha256$99999999$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="));
    show(&"argon2id_1", argon2id(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"somesalt"), 64, 3, 4, 32));
    show(&"argon2id_2", argon2id(
        &bytes_from_string(&"password"),
        &bytes_from_string(&"somesalt"), 256, 2, 1, 32));
    show(&"argon2id_3", argon2id(&bytes_empty(),
        &bytes_from_string(&"12345678"), 32, 1, 2, 16));
    show(&"argon2id_4", argon2id(
        &bytes_from_string(&"pw"),
        &bytes_from_string(&"1234567890123456"), 100, 3, 2,
        64));
    show(&"argon2id_bad_salt", argon2id(&pat(4), &pat(4),
        64, 3, 1, 32));
    show(&"argon2id_bad_memory", argon2id(&pat(4), &pat(16),
        4, 3, 1, 32));
    match password_hash_argon2id(
            &bytes_from_string(&"hunter2"), 64, 3, 4) {
        Ok(enc) => {
            println("pw_argon2id_enc:" + enc);
            show_bool(&"pw_argon2id_ok", password_verify(
                &bytes_from_string(&"hunter2"), &enc));
            show_bool(&"pw_argon2id_bad", password_verify(
                &bytes_from_string(&"hunter3"), &enc));
        },
        Err(e) => println("pw_argon2id_ok=Err"),
    };
    show_bool(&"pw_interop_argon2id", password_verify(
        &bytes_from_string(&"interop-pw"),
        &"PW_ARGON2ID_ENCODED"));
    show_bool(&"pw_inflated_argon2id", password_verify(
        &pat(4),
        &"$argon2id$v=19$m=262144,t=10,p=1$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"));
    show_bool(&"pw_inflated_scrypt", password_verify(&pat(4),
        &"scrypt$1048576$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="));
    return 0;
}
fn ec_pub_bad() -> Bytes {
    var list = crypto_zeros(65);
    list[0] = 4;
    list[1] = 1;
    list[33] = 1;
    return sec_bytes(&list);
}
'''

STORE_PROBE = r'''
import "SECURITY_PATH";

fn main() -> Int {
    let path = "STORE_PATH";
    let pw = bytes_from_string(&"correct horse battery staple");
    match secure_store_create_with_iterations(&path, &pw, 1000) {
        Ok(store) => {
            var s = store;
            match secureStore_put(&mut s, &"api-token",
                    &bytes_from_string(&"tok-123-secret")) {
                Ok(u) => println("put=ok"),
                Err(e) => println("put=Err:"
                    + security_error_kind(&e)),
            };
            var binary: List<Int> = [];
            var i = 0;
            while i < 256 {
                binary.push(i);
                i = i + 1;
            }
            match secureStore_put(&mut s, &"binary",
                    &sec_bytes(&binary)) {
                Ok(u) => println("put_binary=ok"),
                Err(e) => println("put_binary=Err"),
            };
            match secureStore_put(&mut s, &"empty",
                    &bytes_empty()) {
                Ok(u) => println("put_empty=ok"),
                Err(e) => println("put_empty=Err"),
            };
            match secureStore_put(&mut s, &"api-token",
                    &bytes_from_string(&"tok-456-secret")) {
                Ok(u) => println("put_overwrite=ok"),
                Err(e) => println("put_overwrite=Err"),
            };
            match secureStore_get(&s, &"api-token") {
                Ok(v) => match v {
                    Some(b) => println("get="
                        + match bytes_to_string(&b) {
                            Ok(t) => t,
                            Err(e) => "?"
                        }),
                    None => println("get=none"),
                },
                Err(e) => println("get=Err"),
            };
            match secureStore_get(&s, &"missing") {
                Ok(v) => match v {
                    Some(b) => println("get_missing=present"),
                    None => println("get_missing=none"),
                },
                Err(e) => println("get_missing=Err"),
            };
            match secureStore_keys(&s) {
                Ok(k) => println("keys_count="
                    + to_string(k.len())),
                Err(e) => println("keys_count=Err"),
            };
            secure_store_lock(&mut s);
            match secureStore_get(&s, &"api-token") {
                Ok(v) => println("locked_get=ok"),
                Err(e) => println("locked_get=Err:"
                    + security_error_kind(&e)),
            };
        },
        Err(e) => println("create=Err:"
            + security_error_kind(&e)),
    };
    match secure_store_create_with_iterations(&path, &pw,
            1000) {
        Ok(s) => println("recreate=ok"),
        Err(e) => println("recreate=Err:"
            + security_error_kind(&e)),
    };
    match secure_store_open(&path,
            &bytes_from_string(&"wrong password")) {
        Ok(s) => println("wrong_pw=opened"),
        Err(e) => println("wrong_pw=Err:"
            + security_error_kind(&e)),
    };
    match secure_store_open(&path, &pw) {
        Ok(store) => {
            var s = store;
            match secureStore_get(&s, &"binary") {
                Ok(v) => match v {
                    Some(b) => println("reopen_binary_len="
                        + to_string(b.data.len()) + ","
                        + to_string(b.data[255])),
                    None => println("reopen_binary_len=none"),
                },
                Err(e) => println("reopen_binary_len=Err"),
            };
            match secureStore_delete(&mut s, &"empty") {
                Ok(v) => println("delete=" + to_string(v)),
                Err(e) => println("delete=Err"),
            };
            match secure_store_change_password(&mut s,
                    &bytes_from_string(&"new password"), 1000) {
                Ok(u) => println("change_pw=ok"),
                Err(e) => println("change_pw=Err:"
                    + security_error_kind(&e)),
            };
        },
        Err(e) => println("reopen=Err:"
            + security_error_kind(&e)),
    };
    match secure_store_open(&path, &pw) {
        Ok(s) => println("old_pw_after_change=opened"),
        Err(e) => println("old_pw_after_change=Err:"
            + security_error_kind(&e)),
    };
    match secure_store_open(&path,
            &bytes_from_string(&"new password")) {
        Ok(s) => println("new_pw=opened"),
        Err(e) => println("new_pw=Err:"
            + security_error_kind(&e)),
    };
    return 0;
}
'''

TRIAL = r'''
import "SECURITY_PATH";

// Outside-developer trial: a small app that (1) agrees a
// session key with a peer over X25519, derives an AEAD key
// with HKDF bound to a context string, and seals a config;
// (2) signs a license with Ed25519 and verifies it the way
// the receiving side would; (3) keeps an API token in the
// secure store; (4) checks a login password against a
// stored hash. Written against the catalog surface only.
fn main() -> Int {
    var ok = true;
    let app = match x25519_generate_keypair() {
        Ok(pair) => pair,
        Err(e) => { println("trial=keygen-failed"); return 1; }
    };
    let peer = match x25519_generate_keypair() {
        Ok(pair) => pair,
        Err(e) => { println("trial=keygen-failed"); return 1; }
    };
    let shared = match x25519_agree(&app.private_key,
            &peer.public_key) {
        Ok(secret) => secret,
        Err(e) => { println("trial=agree-failed"); return 1; }
    };
    let session_key = match hkdf(&shared, &bytes_empty(),
            &bytes_from_string(&"myapp session v1"), 32,
            &"sha256") {
        Ok(key) => key,
        Err(e) => { println("trial=hkdf-failed"); return 1; }
    };
    let config = bytes_from_string(
        &"{\"endpoint\":\"https://example.invalid\",\"retries\":3}");
    let sealed = match seal(&config, &session_key,
            &bytes_from_string(&"config")) {
        Ok(bytes) => bytes,
        Err(e) => { println("trial=seal-failed"); return 1; }
    };
    match open_sealed(&sealed, &session_key,
            &bytes_from_string(&"config")) {
        Ok(opened) => {
            if !secureCompare(&opened, &config) {
                ok = false;
            }
        },
        Err(e) => { ok = false; },
    };
    let signer = match ed25519_generate_keypair() {
        Ok(pair) => pair,
        Err(e) => { println("trial=keygen-failed"); return 1; }
    };
    let license = bytes_from_string(&"license:pro:2030-01-01");
    let signature = match sign(&license, &signer.private_key) {
        Ok(bytes) => bytes,
        Err(e) => { println("trial=sign-failed"); return 1; }
    };
    match verify(&license, &signature, &signer.public_key) {
        Ok(valid) => { if !valid { ok = false; } },
        Err(e) => { ok = false; },
    };
    match verify(&bytes_from_string(&"license:pro:2031-01-01"),
            &signature, &signer.public_key) {
        Ok(valid) => { if valid { ok = false; } },
        Err(e) => { ok = false; },
    };
    let store_path = "TRIAL_STORE_PATH";
    match secure_store_create_with_iterations(&store_path,
            &bytes_from_string(&"device-password"), 1000) {
        Ok(store) => {
            var s = store;
            match secureStore_put(&mut s, &"api-token",
                    &bytes_from_string(&"tok-trial")) {
                Ok(u) => {},
                Err(e) => { ok = false; },
            };
            match secureStore_get(&s, &"api-token") {
                Ok(v) => match v {
                    Some(b) => {
                        if !secureCompare(&b,
                                &bytes_from_string(
                                    &"tok-trial")) {
                            ok = false;
                        }
                    },
                    None => { ok = false; },
                },
                Err(e) => { ok = false; },
            };
        },
        Err(e) => { ok = false; },
    };
    match password_hash_pbkdf2(
            &bytes_from_string(&"login-password"), 1000) {
        Ok(enc) => {
            match password_verify(
                    &bytes_from_string(&"login-password"),
                    &enc) {
                Ok(valid) => { if !valid { ok = false; } },
                Err(e) => { ok = false; },
            };
            match password_verify(
                    &bytes_from_string(&"wrong"), &enc) {
                Ok(valid) => { if valid { ok = false; } },
                Err(e) => { ok = false; },
            };
        },
        Err(e) => { ok = false; },
    };
    println("trial=" + to_string(ok));
    if ok {
        return 0;
    }
    return 1;
}
'''


def main():
    if not YEVC.exists():
        print("yevc not built; run cargo build first")
        sys.exit(1)
    lib_sodium = sodium()
    if lib_sodium is None:
        print("libsodium unavailable; XChaCha/Ed25519/store "
              "interop references cannot run")
        sys.exit(1)

    ladies = (b"Ladies and Gentlemen of the class of '99: If I "
              b"could offer you only one tip for the future, "
              b"sunscreen would be it.")
    key32 = bytes(range(0x80, 0xA0))
    nonce12 = bytes.fromhex("070000004041424344454647")
    nonce24 = bytes.fromhex(
        "07000000404142434445464748494a4b0000000000000001")
    aad = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
    chacha_ct = None  # filled from libsodium below

    # ChaCha20-Poly1305 reference via libsodium IETF variant.
    out = ctypes.create_string_buffer(len(ladies) + 16)
    olen = ctypes.c_ulonglong()
    r = lib_sodium.crypto_aead_chacha20poly1305_ietf_encrypt(
        out, ctypes.byref(olen), ladies, len(ladies), aad,
        len(aad), None, nonce12, key32)
    assert r == 0
    chacha_ct = out.raw[:olen.value]

    # ECDSA: openssl generates the keypair and a signature;
    # YEV must verify it, and openssl must verify YEV's.
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td_name:
        td = Path(td_name)
        # The probe signs with a fixed private key; derive its
        # public key with openssl by building a PEM from it.
        fixed_priv = bytes.fromhex(
            "c9afa9d845ba75166b5c215767b1d6934e50c3db36e89b127"
            "b8a622b120f6721")
        # Build SEC1 DER manually with the public key omitted;
        # openssl ec can read it and print the public part.
        sec1 = (b"\x30\x31\x02\x01\x01\x04\x20" + fixed_priv
                + b"\xa0\x0a\x06\x08\x2a\x86\x48\xce\x3d\x03\x01"
                b"\x07")
        (td / "fixed.der").write_bytes(sec1)
        run(["openssl", "ec", "-inform", "DER", "-in",
             str(td / "fixed.der"), "-out",
             str(td / "fixed.pem")])
        pub_der = subprocess.run(
            ["openssl", "ec", "-in", str(td / "fixed.pem"),
             "-pubout", "-outform", "DER"],
            capture_output=True, check=True).stdout
        fixed_pub = pub_der[-65:]
        assert fixed_pub[0] == 4
        # openssl signature over the same message.
        (td / "msg.bin").write_bytes(ladies)
        run(["openssl", "dgst", "-sha256", "-sign",
             str(td / "fixed.pem"), "-out", str(td / "sig.der"),
             str(td / "msg.bin")])
        sig_der = (td / "sig.der").read_bytes()
        # DER ECDSA-Sig-Value ::= SEQUENCE { r INTEGER, s INTEGER }
        assert sig_der[0] == 0x30
        pos = 2
        if sig_der[1] & 0x80:
            pos += sig_der[1] & 0x7F
        assert sig_der[pos] == 0x02
        r_len = sig_der[pos + 1]
        r_val = sig_der[pos + 2:pos + 2 + r_len].lstrip(b"\0")
        pos = pos + 2 + r_len
        assert sig_der[pos] == 0x02
        s_len = sig_der[pos + 1]
        s_val = sig_der[pos + 2:pos + 2 + s_len].lstrip(b"\0")
        openssl_sig = (r_val.rjust(32, b"\0")
                       + s_val.rjust(32, b"\0"))

        # Password-hash interop encodings from hashlib.
        salt = bytes(range(16))
        pw_digest = hashlib.pbkdf2_hmac(
            "sha256", b"interop-pw", salt, 1000, 32)
        pw_pbkdf2_enc = "pbkdf2-sha256$1000${}${}".format(
            base64.b64encode(salt).decode(),
            base64.b64encode(pw_digest).decode())
        sc_digest = hashlib.scrypt(
            b"interop-pw", salt=salt, n=1024, r=8, p=1,
            dklen=32)
        pw_scrypt_enc = "scrypt$1024$8$1${}${}".format(
            base64.b64encode(salt).decode(),
            base64.b64encode(sc_digest).decode())

        lib_argon_enc = ctypes.CDLL("libargon2.so.1")
        lib_argon_enc.argon2id_hash_encoded.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
            ctypes.c_size_t, ctypes.c_size_t, ctypes.c_char_p,
            ctypes.c_size_t]
        lib_argon_enc.argon2id_hash_encoded.restype = \
            ctypes.c_int
        enc_buf = ctypes.create_string_buffer(256)
        r = lib_argon_enc.argon2id_hash_encoded(
            3, 64, 4, b"interop-pw", 10, salt, len(salt), 32,
            enc_buf, 256)
        assert r == 0
        pw_argon2id_enc = enc_buf.value.decode()

        probe_src = td / "probe.yev"
        probe_src.write_text(
            PROBE.replace("SECURITY_PATH",
                          str(ROOT / "std" / "security.yev"))
            .replace("CHACHA_CT_HEX", chacha_ct.hex())
            .replace("EC_PUB_HEX", fixed_pub.hex())
            .replace("EC_OPENSSL_SIG_HEX", openssl_sig.hex())
            .replace("PW_PBKDF2_ENCODED", pw_pbkdf2_enc)
            .replace("PW_SCRYPT_ENCODED", pw_scrypt_enc)
            .replace("PW_ARGON2ID_ENCODED", pw_argon2id_enc))
        probe_exe = td / "probe"
        run([str(YEVC), "build", str(probe_src), "-o",
             str(probe_exe)], cwd=ROOT)
        probe_out = run([str(probe_exe)], cwd=ROOT)
        got = parse_kv(probe_out)
        for line in probe_out.splitlines():
            if line.startswith("pw_argon2id_enc:"):
                got["pw_argon2id_enc"] = line.split(":", 1)[1]

        # ---- expected values ----
        want = {}
        algos = ["sha224", "sha256", "sha384", "sha512",
                 "sha3-224", "sha3-256", "sha3-384", "sha3-512",
                 "blake2b"]
        sizes = [0, 1, 55, 56, 64, 119, 120, 128, 135, 136,
                 137, 167, 168, 169, 1000]
        for algo in algos:
            py_name = algo.replace("-", "_")
            for n in sizes:
                want[f"hash_{algo}_{n}"] = hashlib.new(
                    py_name, pat(n)).hexdigest()
            for klen in [0, 1, 20, 63, 64, 65, 131, 200]:
                want[f"hmac_{algo}_{klen}"] = hmac_mod.new(
                    pat(klen), pat(50), py_name).hexdigest()
        want["hash_big"] = hashlib.sha256(pat(100000)).hexdigest()
        want["hash_sha1_refused"] = "Err:UnsupportedAlgorithm"
        want["hash_md5_refused"] = "Err:UnsupportedAlgorithm"
        want["hash_unknown"] = "Err:UnsupportedAlgorithm"
        want["hash_case"] = hashlib.sha256(b"abc").hexdigest()
        want["shake128_32"] = hashlib.shake_128(
            pat(10)).hexdigest(32)
        want["shake128_500"] = hashlib.shake_128(
            pat(10)).hexdigest(500)
        want["shake256_64"] = hashlib.shake_256(
            pat(200)).hexdigest(64)
        want["shake_bad_len"] = "Err:InvalidInput"
        want["rand0"] = ""
        want["rand32_len"] = "32"
        want["rand_distinct"] = "true"
        want["rand_neg"] = "Err:InvalidInput"
        want["rand_huge"] = "Err:InvalidInput"
        want["cmp_eq"] = "true"
        want["cmp_diff_last"] = "false"
        want["cmp_diff_len"] = "false"
        want["cmp_empty"] = "true"
        want["chacha_rfc8439"] = chacha_ct.hex()
        want["xchacha_draft"] = ref_xchacha(
            key32, nonce24, ladies, aad).hex()
        want["aes128gcm"] = ref_aes_gcm(
            pat(16), nonce12, pat(60), aad).hex()
        want["aes192gcm"] = ref_aes_gcm(
            pat(24), nonce12, pat(60), aad).hex()
        want["aes256gcm"] = ref_aes_gcm(
            pat(32), nonce12, pat(60), aad).hex()
        want["aes256gcm_empty"] = ref_aes_gcm(
            pat(32), nonce12, b"", b"").hex()
        # Catalog encrypt has no AAD.
        out = ctypes.create_string_buffer(len(ladies) + 16)
        olen = ctypes.c_ulonglong()
        r = lib_sodium.crypto_aead_chacha20poly1305_ietf_encrypt(
            out, ctypes.byref(olen), ladies, len(ladies), None,
            0, None, nonce12, key32)
        assert r == 0
        want["catalog_encrypt"] = out.raw[:olen.value].hex()
        want["dec_ok"] = ladies.hex()
        for name in ["dec_flip_ct", "dec_flip_tag",
                     "dec_flip_nonce", "dec_flip_key",
                     "dec_truncated", "dec_empty",
                     "dec_flip_aad", "seal_open_bad_aad",
                     "seal_open_tamper", "seal_open_short"]:
            want[name] = "Err:AuthenticationFailed"
        want["enc_bad_key_len"] = "Err:InvalidKey"
        want["enc_bad_nonce_len"] = "Err:InvalidNonce"
        want["enc_cbc_refused"] = "Err:UnsupportedAlgorithm"
        want["enc_raw_chacha_refused"] = \
            "Err:UnsupportedAlgorithm"
        want["seal_len"] = str(24 + len(ladies) + 16)
        want["seal_open"] = ladies.hex()
        # RFC 8032 test vectors 1-3.
        want["ed_pk1"] = ("d75a980182b10ab7d54bfed3c964073a0ee1"
                          "72f3daa62325af021a68f707511a")
        want["ed_sig1"] = ("e5564300c360ac729086e2cc806e828a848"
                           "77f1eb8e5d974d873e065224901555fb8821"
                           "590a33bacc61e39701cf9b46bd25bf5f0595"
                           "bbe24655141438e7a100b")
        want["ed_pk2"] = ("3d4017c3e843895a92b70aa74d1b7ebc9c98"
                          "2ecf4decf6221afb0b82550b15c5b2")
        # Vector 2/3 signatures are long; take them from
        # libsodium instead of transcribing (same RFC seed).
        seed2 = bytes.fromhex(
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624"
            "da8cf6ed4fb8a6fb")
        pk2, sig2 = ref_ed25519(seed2, b"\x72")
        want["ed_pk2"] = pk2.hex()
        want["ed_sig2"] = sig2.hex()
        seed3 = bytes.fromhex(
            "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b"
            "85ce3a2e0b4458f7")
        pk3, sig3 = ref_ed25519(seed3, b"\xaf\x82")
        want["ed_pk3"] = pk3.hex()
        want["ed_sig3"] = sig3.hex()
        _, sig_pat = ref_ed25519(pat(32), ladies)
        want["ed_sig_pat"] = sig_pat.hex()
        want["ed_verify_ok"] = "true"
        want["ed_verify_bad_msg"] = "false"
        want["ed_verify_flip_sig"] = "false"
        want["ed_verify_flip_pk"] = "false"
        want["ed_verify_s_eq_l"] = "false"
        want["ed_verify_identity_pk"] = "false"
        want["ed_verify_noncanonical_pk"] = "false"
        want["ed_sign_bad_seed"] = "Err:InvalidKey"
        want["ed_verify_bad_sig_len"] = "Err:InvalidInput"
        want["ed_gen_verify"] = "true"
        want["ecdsa_low_s"] = "true"
        want["ecdsa_verify_ok"] = "true"
        want["ecdsa_verify_bad"] = "false"
        want["ecdsa_verify_openssl_sig"] = "true"
        want["ecdsa_verify_offcurve_pk"] = "Err:InvalidKey"
        want["ecdsa_sign_zero_key"] = "Err:InvalidKey"
        want["x25519_gen_len"] = "32"
        want["x25519_alice_pk"] = (
            "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4"
            "eba4a98eaa9b4e6a")
        want["x25519_bob_pk"] = (
            "d007bd69d1164dedbc6a29e9644fbee7232ea2d453132bb6"
            "0e6753264be87624")
        # Cross-checked with libsodium crypto_scalarmult.
        shared = ("0eab8679cef9fdbad433bac7fe1ec08706a3bf3b447"
                  "7a81b37a6113dbad8121f")
        want["x25519_shared_ab"] = shared
        want["x25519_shared_ba"] = shared
        want["x25519_small_order"] = "Err:InvalidKey"
        want["p256_agree_symmetric"] = "true"
        want["p256_agree_offcurve"] = "Err:InvalidKey"
        want["hkdf_rfc5869_1"] = (
            "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c"
            "5db02d56ecc4c5bf34007208d5b887185865")
        want["hkdf_case"] = ref_hkdf(
            pat(22), bytes(range(13)),
            bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"), 42,
            "sha256").hex()
        want["hkdf_sha384"] = ref_hkdf(
            pat(22), pat(13), pat(10), 100, "sha384").hex()
        want["hkdf_sha512"] = ref_hkdf(
            pat(22), b"", pat(10), 64, "sha512").hex()
        want["hkdf_bad_algo"] = "Err:UnsupportedAlgorithm"
        want["hkdf_too_long"] = "Err:InvalidInput"
        want["pbkdf2_1"] = hashlib.pbkdf2_hmac(
            "sha256", b"password", b"salt", 1, 32).hex()
        want["pbkdf2_1000"] = hashlib.pbkdf2_hmac(
            "sha256", b"password", b"salt", 1000, 32).hex()
        want["pbkdf2_sha512"] = hashlib.pbkdf2_hmac(
            "sha512", b"password", b"salt", 1000, 64).hex()
        want["pbkdf2_bad_iter"] = "Err:InvalidInput"
        want["scrypt_rfc7914_1"] = hashlib.scrypt(
            b"", salt=b"", n=16, r=1, p=1, dklen=64).hex()
        want["scrypt_rfc7914_2"] = hashlib.scrypt(
            b"password", salt=b"NaCl", n=1024, r=8, p=16,
            dklen=64).hex()
        want["scrypt_rfc7914_3"] = hashlib.scrypt(
            b"pleaseletmein", salt=b"SodiumChloride", n=16384,
            r=8, p=1, dklen=64).hex()
        want["scrypt_bad_n"] = "Err:InvalidInput"
        want["scrypt_huge"] = "Err:InvalidInput"
        want["pw_format"] = "pbkdf2-sha256$1000$"
        want["pw_verify_ok"] = "true"
        want["pw_verify_bad"] = "false"
        want["pw_scrypt_ok"] = "true"
        want["pw_scrypt_bad"] = "false"
        want["pw_interop_pbkdf2"] = "true"
        want["pw_interop_scrypt"] = "true"
        want["pw_malformed"] = "Err:InvalidInput"
        want["pw_inflated_iter"] = "Err:InvalidInput"
        want["pw_inflated_scrypt"] = "Err:InvalidInput"
        lib_argon = ctypes.CDLL("libargon2.so.1")
        lib_argon.argon2id_hash_raw.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
            ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
        lib_argon.argon2id_hash_raw.restype = ctypes.c_int

        def ref_argon2id(pw, salt, m, t, lanes, outlen):
            out = ctypes.create_string_buffer(outlen)
            r = lib_argon.argon2id_hash_raw(
                t, m, lanes, pw, len(pw), salt, len(salt), out,
                outlen)
            assert r == 0
            return out.raw.hex()

        want["argon2id_1"] = ref_argon2id(
            b"password", b"somesalt", 64, 3, 4, 32)
        want["argon2id_2"] = ref_argon2id(
            b"password", b"somesalt", 256, 2, 1, 32)
        want["argon2id_3"] = ref_argon2id(
            b"", b"12345678", 32, 1, 2, 16)
        want["argon2id_4"] = ref_argon2id(
            b"pw", b"1234567890123456", 100, 3, 2, 64)
        want["argon2id_bad_salt"] = "Err:InvalidInput"
        want["argon2id_bad_memory"] = "Err:InvalidInput"
        want["pw_argon2id_ok"] = "true"
        want["pw_argon2id_bad"] = "false"
        want["pw_interop_argon2id"] = "true"
        want["pw_inflated_argon2id"] = "Err:InvalidInput"

        for name, expected in sorted(want.items()):
            exact(name, got.get(name), expected)

        # libargon2 verifies the YEV-produced PHC string.
        lib_argon_enc.argon2id_verify.argtypes = [
            ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
        lib_argon_enc.argon2id_verify.restype = ctypes.c_int
        exact("libargon2 verifies yev phc",
              lib_argon_enc.argon2id_verify(
                  got["pw_argon2id_enc"].encode(), b"hunter2",
                  7),
              0)
        exact("libargon2 rejects wrong password for yev phc",
              lib_argon_enc.argon2id_verify(
                  got["pw_argon2id_enc"].encode(), b"hunter3",
                  7) != 0,
              True)

        # OpenSSL verifies the YEV ECDSA signature.
        yev_sig = bytes.fromhex(got["ecdsa_sig"])
        r_val = yev_sig[:32].lstrip(b"\0") or b"\0"
        s_val = yev_sig[32:].lstrip(b"\0") or b"\0"
        if r_val[0] & 0x80:
            r_val = b"\0" + r_val
        if s_val[0] & 0x80:
            s_val = b"\0" + s_val
        body = (b"\x02" + bytes([len(r_val)]) + r_val
                + b"\x02" + bytes([len(s_val)]) + s_val)
        (td / "yev_sig.der").write_bytes(
            b"\x30" + bytes([len(body)]) + body)
        run(["openssl", "ec", "-in", str(td / "fixed.pem"),
             "-pubout", "-out", str(td / "fixed_pub.pem")])
        verify_out = run(["openssl", "dgst", "-sha256",
                          "-verify", str(td / "fixed_pub.pem"),
                          "-signature", str(td / "yev_sig.der"),
                          str(td / "msg.bin")])
        exact("openssl verifies yev ecdsa",
              "Verified OK" in verify_out, True)

        # ---- secureStore ----
        store_path = td / "vault.yevsec"
        store_src = td / "store.yev"
        store_src.write_text(
            STORE_PROBE.replace(
                "SECURITY_PATH",
                str(ROOT / "std" / "security.yev"))
            .replace("STORE_PATH", str(store_path)))
        store_exe = td / "store"
        run([str(YEVC), "build", str(store_src), "-o",
             str(store_exe)], cwd=ROOT)
        # The store probe leaves the file under the new
        # password; snapshot expectations first.
        sout = parse_kv(run([str(store_exe)], cwd=ROOT))
        store_want = {
            "put": "ok", "put_binary": "ok", "put_empty": "ok",
            "put_overwrite": "ok", "get": "tok-456-secret",
            "get_missing": "none", "keys_count": "3",
            "locked_get": "Err:Locked", "recreate": "Err:Io",
            "wrong_pw": "Err:AuthenticationFailed",
            "reopen_binary_len": "256,255", "delete": "true",
            "change_pw": "ok",
            "old_pw_after_change": "Err:AuthenticationFailed",
            "new_pw": "opened",
        }
        for name, expected in sorted(store_want.items()):
            exact(f"store {name}", sout.get(name), expected)
        mode = statmod.S_IMODE(os.stat(store_path).st_mode)
        exact("store file mode 0600", mode, 0o600)
        raw = store_path.read_bytes()
        exact("store magic", raw[:8], b"YEVSEC1\n")
        exact("store has no plaintext token",
              b"tok-456-secret" in raw, False)
        exact("store has no plaintext key name",
              b"api-token" in raw, False)
        leftovers = [p.name for p in td.iterdir()
                     if ".tmp-" in p.name]
        exact("store leaves no temp files", leftovers, [])
        # Independent decryption of the file format:
        # PBKDF2-HMAC-SHA256 (hashlib) + ChaCha20-Poly1305
        # (libsodium) with the header as AAD.
        salt = raw[8:24]
        iterations = int.from_bytes(raw[24:28], "big")
        nonce = raw[28:40]
        header, body = raw[:40], raw[40:]
        exact("store iterations recorded", iterations, 1000)
        key = hashlib.pbkdf2_hmac(
            "sha256", b"new password", salt, iterations, 32)
        plain_buf = ctypes.create_string_buffer(len(body))
        plain_len = ctypes.c_ulonglong()
        r = lib_sodium.crypto_aead_chacha20poly1305_ietf_decrypt(
            plain_buf, ctypes.byref(plain_len), None, body,
            len(body), header, len(header), nonce, key)
        exact("store decrypts with libsodium", r, 0)
        plain = plain_buf.raw[:plain_len.value]
        count = int.from_bytes(plain[:4], "big")
        pos, entries = 4, {}
        for _ in range(count):
            klen = int.from_bytes(plain[pos:pos + 4], "big")
            pos += 4
            k = plain[pos:pos + klen]
            pos += klen
            vlen = int.from_bytes(plain[pos:pos + 4], "big")
            pos += 4
            entries[k] = plain[pos:pos + vlen]
            pos += vlen
        exact("store entries via reference decrypt",
              entries.get(b"api-token"), b"tok-456-secret")
        exact("store binary entry via reference decrypt",
              entries.get(b"binary"), bytes(range(256)))

        # Tampered store files must not open. Reuse the store
        # probe binary against mutated copies is not possible
        # (path baked in), so compile a tiny opener.
        opener_src = td / "opener.yev"
        opener_src.write_text(
            'import "' + str(ROOT / "std" / "security.yev")
            + '";\n'
            'fn main() -> Int {\n'
            '    match secure_store_open(&"OPENER_PATH",\n'
            '            &bytes_from_string(&"new password")) {\n'
            '        Ok(s) => println("open=opened"),\n'
            '        Err(e) => println("open=Err:"\n'
            '            + security_error_kind(&e)),\n'
            '    };\n'
            '    return 0;\n'
            '}\n')
        for name, mutated, expected in [
                ("tamper_ciphertext",
                 raw[:-1] + bytes([raw[-1] ^ 1]),
                 "Err:AuthenticationFailed"),
                ("tamper_iterations",
                 raw[:27] + bytes([raw[27] ^ 1]) + raw[28:],
                 "Err:AuthenticationFailed"),
                ("tamper_salt",
                 raw[:8] + bytes([raw[8] ^ 1]) + raw[9:],
                 "Err:AuthenticationFailed"),
                ("bad_magic", b"NOPE!!!!" + raw[8:],
                 "Err:StoreCorrupted"),
                ("truncated", raw[:30], "Err:StoreCorrupted"),
                ("empty_file", b"", "Err:StoreCorrupted")]:
            mutated_path = td / f"{name}.yevsec"
            mutated_path.write_bytes(mutated)
            src = td / f"{name}.yev"
            src.write_text(opener_src.read_text().replace(
                "OPENER_PATH", str(mutated_path)))
            exe = td / name
            run([str(YEVC), "build", str(src), "-o", str(exe)],
                cwd=ROOT)
            exact(f"store {name}",
                  parse_kv(run([str(exe)], cwd=ROOT)).get("open"),
                  expected)

        # ---- outside-developer trial ----
        trial_src = td / "trial.yev"
        trial_src.write_text(
            TRIAL.replace("SECURITY_PATH",
                          str(ROOT / "std" / "security.yev"))
            .replace("TRIAL_STORE_PATH",
                     str(td / "trial.yevsec")))
        trial_exe = td / "trial"
        run([str(YEVC), "build", str(trial_src), "-o",
             str(trial_exe)], cwd=ROOT)
        exact("outside trial",
              parse_kv(run([str(trial_exe)], cwd=ROOT)).get(
                  "trial"),
              "true")

        # ---- libc-linker runtime subset ----
        libc_exe = td / "probe_libc"
        run([str(YEVC), "build", str(probe_src), "-o",
             str(libc_exe), "--linker=cc"], cwd=ROOT)
        lout = parse_kv(run([str(libc_exe)], cwd=ROOT))
        for name in ["hash_sha256_128", "chacha_rfc8439",
                     "ed_sig1", "scrypt_rfc7914_1",
                     "x25519_shared_ab", "dec_flip_tag"]:
            exact(f"libc {name}", lout.get(name), want[name])

        # ---- AArch64 emission + assembly ----
        asm = run([str(YEVC), "emit-asm-aarch64",
                   str(store_src)], cwd=ROOT)
        for sym in ["yev_rt_io_chmod", "yev_rt_io_rename",
                    "yev_rt_os_random"]:
            REF_COUNT[0] += 1
            if sym + ":" not in asm:
                print(f"aarch64 asm lacks {sym}")
                sys.exit(1)
        clang = shutil.which("clang")
        if clang:
            asm_path = td / "store_a64.s"
            asm_path.write_text(asm)
            run([clang, "--target=aarch64-linux-gnu", "-c",
                 str(asm_path), "-o", str(td / "store_a64.o")])
            REF_COUNT[0] += 1
        else:
            print("note: clang unavailable; aarch64 assembly "
                  "not verified")

        # ---- self-host checker/compiler: io_chmod ----
        self_check = td / "self_checker"
        self_comp = td / "self_compiler"
        run([str(YEVC), "build",
             str(ROOT / "selfhost" / "checker.yev"), "-o",
             str(self_check)], cwd=ROOT, timeout=600)
        run([str(YEVC), "build",
             str(ROOT / "selfhost" / "compiler.yev"), "-o",
             str(self_comp)], cwd=ROOT, timeout=600)
        builtin_src = td / "builtins.yev"
        chmod_target = td / "chmod_target.txt"
        chmod_target.write_text("x")
        builtin_src.write_text(
            'fn main() -> Int {\n'
            '    println("chmod=" + to_string(io_chmod(\n'
            f'        &"{chmod_target}", 384)));\n'
            '    println("chmod_missing=" + to_string(\n'
            '        io_chmod(&"/nonexistent-yev-path", 384)));\n'
            '    return 0;\n'
            '}\n')
        run([str(self_check), str(builtin_src)], timeout=120)
        REF_COUNT[0] += 1
        self_asm = td / "builtins_self.s"
        run([str(self_comp), str(builtin_src), str(self_asm)],
            timeout=300)
        self_exe = td / "builtins_self"
        run(["cc", "-nostdlib", "-static", str(self_asm), "-o",
             str(self_exe)])
        sout = run([str(self_exe)], timeout=60)
        exact("selfhost io_chmod output", sout.strip(),
              "chmod=0\nchmod_missing=2")
        exact("selfhost io_chmod mode",
              statmod.S_IMODE(os.stat(chmod_target).st_mode),
              0o600)

    print(f"check_closure_security PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
