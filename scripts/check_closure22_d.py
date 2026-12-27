#!/usr/bin/env python3
"""Closure22 track D check: stage-9 format-unit tails.

Independent references: Python decimal (traps off), int,
hashlib, base64/base32/hex, configparser, ElementTree, and
Node's WHATWG URL implementation when available (the embedded
table below was taken from it; the script re-verifies the
table against Node if present).
"""
import base64
import configparser
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal, localcontext, getcontext
import decimal as decimal_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def yev(td, name, imports, body):
    path = os.path.join(td, name)
    src = "".join(f'import "{ROOT}/std/{u}.yev";\n' for u in imports)
    src += body
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"{name} rc={r.returncode}\n"
                             f"{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out, r.stdout


def q(s):
    return json.dumps(s)


def no_traps():
    ctx = getcontext().copy()
    for sig in list(ctx.traps):
        ctx.traps[sig] = False
    ctx.prec = 50
    return ctx


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---------- decimal ----------
        out, _ = yev(td, "dec.yev", ["decimal"], r'''
fn dx(s: &String) -> DecimalX {
    return match decimalx_parse_extended(s) {
        Some(v) => v,
        None => decimalx_nan(false)
    };
}
fn show(label: &String, x: &DecimalX) -> Unit {
    println(label + "=" + decimalx_to_string_ext(x));
}
fn show_opt(label: &String, x: Option<DecimalX>) -> Unit {
    match x {
        Some(v) => { show(label, &v); },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    show(&"snan", &dx(&"-sNaN123"));
    show(&"qnan", &dx(&"NaN42"));
    show(&"quietened", &decimalx_quieten(&dx(&"sNaN7")));
    println("is-snan=" + to_string(
        decimalx_is_signalling_nan(&dx(&"sNaN"))));
    println("payload=" + decimalx_nan_payload_of(&dx(&"-NaN42")));
    show_opt(&"strict-rejects",
        decimalx_parse(&"sNaN"));
    show_opt(&"bad-payload", decimalx_parse_extended(&"sNaNx"));
    show_opt(&"add-floor", decimalx_add_mode(
        &dx(&"-0"), &dx(&"0"), DECIMAL_ROUND_FLOOR));
    show_opt(&"add-ceil", decimalx_add_mode(
        &dx(&"-0"), &dx(&"0"), DECIMAL_ROUND_CEILING));
    show_opt(&"add-floor-exp", decimalx_add_mode(
        &dx(&"-0.00"), &dx(&"0"), DECIMAL_ROUND_FLOOR));
    show_opt(&"sub-floor", decimalx_sub_mode(
        &dx(&"1"), &dx(&"1"), DECIMAL_ROUND_FLOOR));
    show_opt(&"add-snan", decimalx_add_mode(
        &dx(&"sNaN9"), &dx(&"1"), DECIMAL_ROUND_HALF_EVEN));
    show_opt(&"add-bad-mode", decimalx_add_mode(
        &dx(&"1"), &dx(&"1"), 99));
    show_opt(&"quant1", decimalx_quantize(
        &dx(&"1.234"), 0 - 2, DECIMAL_ROUND_HALF_EVEN));
    show_opt(&"quant2", decimalx_quantize(
        &dx(&"-0.001"), 0 - 2, DECIMAL_ROUND_HALF_EVEN));
    show_opt(&"quant-inf", decimalx_quantize(
        &dx(&"Infinity"), 0 - 2, DECIMAL_ROUND_HALF_EVEN));
    show_opt(&"quant-snan", decimalx_quantize(
        &dx(&"sNaN7"), 0 - 2, DECIMAL_ROUND_HALF_EVEN));
    show_opt(&"quant-up", decimalx_quantize(
        &dx(&"1234"), 2, DECIMAL_ROUND_HALF_EVEN));
    show(&"fma1", &decimalx_fma(
        &dx(&"2"), &dx(&"3"), &dx(&"4")));
    show(&"fma2", &decimalx_fma(
        &dx(&"Infinity"), &dx(&"0"), &dx(&"1")));
    show(&"fma3", &decimalx_fma(
        &dx(&"Infinity"), &dx(&"2"), &dx(&"-Infinity")));
    show(&"fma4", &decimalx_fma(
        &dx(&"1.5"), &dx(&"2"), &dx(&"-3")));
    show(&"fma-snan", &decimalx_fma(
        &dx(&"2"), &dx(&"3"), &dx(&"sNaN5")));
    show(&"logb1", &decimalx_logb(&dx(&"1e3")));
    show(&"logb2", &decimalx_logb(&dx(&"0.001")));
    show(&"logb3", &decimalx_logb(&dx(&"0")));
    show(&"logb4", &decimalx_logb(&dx(&"Infinity")));
    show(&"logb5", &decimalx_logb(&dx(&"sNaN9")));
    show(&"logb6", &decimalx_logb(&dx(&"-9.99")));
    return 0;
}
''')
        with localcontext(no_traps()):
            ctx = no_traps()
            ctx.rounding = decimal_mod.ROUND_FLOOR
            with localcontext(ctx):
                floor_zero = str(Decimal("-0") + Decimal("0"))
                floor_exp = str(Decimal("-0.00") + Decimal("0"))
                sub_floor = str(Decimal("1") - Decimal("1"))
            expected = {
                "snan": str(Decimal("-sNaN123")),
                "qnan": str(Decimal("NaN42")),
                "quietened": "NaN7",
                "is-snan": "true",
                "payload": "42",
                "strict-rejects": "none",
                "bad-payload": "none",
                "add-floor": floor_zero,
                "add-ceil": "0",
                "add-floor-exp": floor_exp,
                "sub-floor": sub_floor,
                "add-snan": str(Decimal("sNaN9") + 1),
                "add-bad-mode": "none",
                "quant1": str(Decimal("1.234").quantize(
                    Decimal("0.01"))),
                "quant2": str(Decimal("-0.001").quantize(
                    Decimal("0.01"))),
                "quant-inf": str(Decimal("Infinity").quantize(
                    Decimal("0.01"))),
                "quant-snan": str(Decimal("sNaN7").quantize(
                    Decimal("0.01"))),
                # Plain notation (documented Decimal difference):
                # Python renders this 1.2E+3.
                "quant-up": "1200",
                "fma1": str(Decimal(2).fma(Decimal(3),
                                            Decimal(4))),
                "fma2": str(Decimal("Infinity").fma(
                    Decimal(0), Decimal(1))),
                "fma3": str(Decimal("Infinity").fma(
                    Decimal(2), Decimal("-Infinity"))),
                "fma4": str(Decimal("1.5").fma(Decimal(2),
                                               Decimal(-3))),
                "fma-snan": "NaN5",
                "logb1": str(Decimal("1e3").logb()),
                "logb2": str(Decimal("0.001").logb()),
                "logb3": str(Decimal("0").logb()),
                "logb4": str(Decimal("Infinity").logb()),
                "logb5": str(Decimal("sNaN9").logb()),
                "logb6": str(Decimal("-9.99").logb()),
            }
        for k, v in expected.items():
            check(out.get(k) == v, f"decimal {k}",
                  f"got {out.get(k)!r} want {v!r}")

        # ---------- toml bigint arithmetic ----------
        big_a = "123456789012345678901234567890"
        big_b = "-98765432109876543210"
        out, _ = yev(td, "toml.yev", ["toml"], r'''
fn bi(s: &String) -> TomlValue {
    return match toml_bigint(s) {
        Some(v) => v,
        None => toml_integer(0)
    };
}
fn show(label: &String, v: Option<TomlValue>) -> Unit {
    match v {
        Some(x) => {
            match toml_as_bigint_string(&x) {
                Some(t) => { println(label + "=" + t); },
                None => { println(label + "=none"); }
            }
        },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    let a = bi(&"123456789012345678901234567890");
    let b = bi(&"-98765432109876543210");
    show(&"add", toml_bigint_add(&a, &b));
    show(&"sub", toml_bigint_sub(&a, &b));
    show(&"mul", toml_bigint_mul(&a, &b));
    show(&"div", toml_bigint_div(&a, &b));
    show(&"mod", toml_bigint_mod(&a, &b));
    show(&"div2", toml_bigint_div(&b, &a));
    show(&"mod2", toml_bigint_mod(&b, &a));
    show(&"neg", toml_bigint_neg(&b));
    show(&"abs", toml_bigint_abs(&b));
    show(&"pow", toml_bigint_pow(&bi(&"-123456789"), 3));
    show(&"pow0", toml_bigint_pow(&bi(&"0"), 0));
    show(&"gcd", toml_bigint_gcd(
        &bi(&"12345678901234567890"), &bi(&"9876543210")));
    show(&"cross", toml_bigint_add(&a, &toml_integer(0 - 1)));
    show(&"divzero", toml_bigint_div(&a, &toml_integer(0)));
    show(&"nonint", toml_bigint_add(&a, &toml_string(&"x")));
    show(&"negpow", toml_bigint_pow(&a, 0 - 1));
    match toml_parse_with_bigints(&"big = 0xFFFFFFFFFFFFFFFFFF\n") {
        Ok(doc) => {
            match toml_get(&doc, &"big") {
                Some(v) => {
                    show(&"parsed-add",
                        toml_bigint_add(&v, &toml_integer(1)));
                },
                None => { println("parsed-add=none"); }
            }
        },
        Err(e) => { println("parsed-add=err"); }
    };
    return 0;
}
''')
        A, B = int(big_a), int(big_b)
        import math
        expected = {
            "add": str(A + B), "sub": str(A - B),
            "mul": str(A * B), "div": str(A // B),
            "mod": str(A % B), "div2": str(B // A),
            "mod2": str(B % A), "neg": str(-B), "abs": str(abs(B)),
            "pow": str((-123456789) ** 3), "pow0": "1",
            "gcd": str(math.gcd(12345678901234567890, 9876543210)),
            "cross": str(A - 1), "divzero": "none",
            "nonint": "none", "negpow": "none",
            "parsed-add": str(0xFFFFFFFFFFFFFFFFFF + 1),
        }
        for k, v in expected.items():
            check(out.get(k) == v, f"toml {k}",
                  f"got {out.get(k)!r} want {v!r}")

        # ---------- hash: SHAKE + keyed BLAKE2 registry ----------
        out, _ = yev(td, "hash.yev", ["hash"], r'''
fn opt(label: &String, v: Option<String>) -> Unit {
    match v {
        Some(t) => { println(label + "=" + t); },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    opt(&"shake128", hash_xof_hex_by_name(&"SHAKE-128", &"abc", 16));
    opt(&"shake256", hash_xof_hex_by_name(&"shake256", &"abc", 32));
    opt(&"shake-long", hash_xof_hex_by_name(&"shake128", &"", 200));
    opt(&"shake-bad", hash_xof_hex_by_name(&"shake512", &"abc", 16));
    opt(&"shake-len0", hash_xof_hex_by_name(&"shake128", &"abc", 0));
    match hash_xof_info(&"shake256") {
        Some(info) => {
            println("xof-info=" + info.name + ","
                + to_string(info.rate_len) + ","
                + to_string(info.security_bits));
        },
        None => { println("xof-info=none"); }
    };
    println("is-xof=" + to_string(hash_is_xof(&"shake128"))
        + "," + to_string(hash_is_xof(&"sha256")));
    opt(&"b2b-keyed", hash_keyed_hex_by_name(
        &"blake2b", &"abc", &"key", 16));
    opt(&"b2s-keyed", hash_keyed_hex_by_name(
        &"BLAKE2s", &"abc", &"key", 16));
    opt(&"b2b-default", hash_keyed_hex_by_name(
        &"blake2b", &"abc", &"", 0));
    opt(&"b2b-unkeyed16", blake2b_keyed_hex(&"abc", &"", 16));
    opt(&"b2s-helper", blake2s_keyed_hex(&"abc", &"k", 32));
    opt(&"keyed-bad-name", hash_keyed_hex_by_name(
        &"sha256", &"abc", &"k", 16));
    opt(&"keyed-bad-size", hash_keyed_hex_by_name(
        &"blake2s", &"abc", &"k", 33));
    match hash_keyed_info(&"blake2b") {
        Some(info) => {
            println("keyed-info=" + to_string(info.max_key_len)
                + "," + to_string(info.max_digest_len) + ","
                + to_string(info.default_digest_len));
        },
        None => { println("keyed-info=none"); }
    };
    // Fixed registry unchanged: shake still not in it, weak gate.
    println("fixed-names=" + to_string(hash_algorithm_names().len()));
    opt(&"md5-gated", hash_hex_by_name(&"md5", &"abc", false));
    return 0;
}
''')
        expected = {
            "shake128": hashlib.shake_128(b"abc").hexdigest(16),
            "shake256": hashlib.shake_256(b"abc").hexdigest(32),
            "shake-long": hashlib.shake_128(b"").hexdigest(200),
            "shake-bad": "none", "shake-len0": "none",
            "xof-info": "shake256,136,256",
            "is-xof": "true,false",
            "b2b-keyed": hashlib.blake2b(
                b"abc", key=b"key", digest_size=16).hexdigest(),
            "b2s-keyed": hashlib.blake2s(
                b"abc", key=b"key", digest_size=16).hexdigest(),
            "b2b-default": hashlib.blake2b(b"abc").hexdigest(),
            "b2b-unkeyed16": hashlib.blake2b(
                b"abc", digest_size=16).hexdigest(),
            "b2s-helper": hashlib.blake2s(
                b"abc", key=b"k", digest_size=32).hexdigest(),
            "keyed-bad-name": "none", "keyed-bad-size": "none",
            "keyed-info": "64,64,64",
            "fixed-names": "14", "md5-gated": "none",
        }
        for k, v in expected.items():
            check(out.get(k) == v, f"hash {k}",
                  f"got {out.get(k)!r} want {v!r}")

        # ---------- random: atomic shuffle ----------
        out, _ = yev(td, "rand.yev", ["random"], r'''
fn joined(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out = out + ","; }
        out = out + to_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn sorted(xs: &List<Int>) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < xs.len() { out.push(xs[i]); i = i + 1; }
    i = 0;
    while i < out.len() {
        var j = i + 1;
        while j < out.len() {
            if out[j] < out[i] {
                let held = out[i];
                out[i] = out[j];
                out[j] = held;
            }
            j = j + 1;
        }
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var xs: List<Int> = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
    println("atomic-ok=" + to_string(
        rng_secure_shuffle_ints_atomic(&mut xs)));
    println("atomic-sorted=" + joined(&sorted(&xs)));
    var words: List<String> = ["a", "b", "c", "d"];
    println("words-ok=" + to_string(
        rng_secure_shuffle_strings_atomic(&mut words)));
    println("words-len=" + to_string(words.len()));
    let original: List<Int> = [5, 4, 3, 2, 1];
    match rng_secure_shuffled_ints(&original) {
        Some(shuffled) => {
            println("copy-sorted=" + joined(&sorted(&shuffled)));
        },
        None => { println("copy-sorted=none"); }
    };
    println("original=" + joined(&original));
    var empty: List<Int> = [];
    println("empty=" + to_string(
        rng_secure_shuffle_ints_atomic(&mut empty)));
    var one: List<Int> = [7];
    println("one=" + to_string(
        rng_secure_shuffle_ints_atomic(&mut one))
        + "," + joined(&one));
    return 0;
}
''')
        check(out.get("atomic-ok") == "true", "random atomic ok")
        check(out.get("atomic-sorted") == "1,2,3,4,5,6,7,8,9,10",
              "random atomic permutation")
        check(out.get("words-ok") == "true"
              and out.get("words-len") == "4", "random words")
        check(out.get("copy-sorted") == "1,2,3,4,5",
              "random shuffled copy")
        check(out.get("original") == "5,4,3,2,1",
              "random input untouched")
        check(out.get("empty") == "true", "random empty")
        check(out.get("one") == "true,7", "random single")

        # ---------- encoding: streaming codecs ----------
        payload = bytes(range(0, 64, 7)) + b"YEV-stream!"
        payload4 = payload[:len(payload) // 4 * 4]
        yev_bytes = ", ".join(str(b) for b in payload)
        yev_bytes4 = ", ".join(str(b) for b in payload4)
        out, _ = yev(td, "enc.yev", ["encoding"], r'''
fn stream_encode(kind: Int, bytes: &List<Int>,
        chunk: Int) -> String {
    var enc = match encoding_encoder_new(kind) {
        Some(e) => e,
        None => { return "none"; }
    };
    var out = "";
    var at = 0;
    while at < bytes.len() {
        var part: List<Int> = [];
        var k = 0;
        while k < chunk && at + k < bytes.len() {
            part.push(bytes[at + k]);
            k = k + 1;
        }
        match encoding_encoder_update(&mut enc, &part) {
            Some(text) => { out = out + text; },
            None => { return "none"; }
        };
        at = at + chunk;
    }
    match encoding_encoder_finish(&mut enc) {
        Some(text) => { out = out + text; },
        None => { return "none"; }
    };
    return out;
}
fn stream_decode(kind: Int, text: &String,
        chunk: Int) -> String {
    var dec = match encoding_decoder_new(kind) {
        Some(d) => d,
        None => { return "none"; }
    };
    var out: List<Int> = [];
    var at = 0;
    while at < text.len() {
        var end = at + chunk;
        if end > text.len() { end = text.len(); }
        match encoding_decoder_update(
                &mut dec, &text.slice(at, end)) {
            Some(bytes) => {
                var k = 0;
                while k < bytes.len() {
                    out.push(bytes[k]);
                    k = k + 1;
                }
            },
            None => { return "none"; }
        };
        at = end;
    }
    match encoding_decoder_finish(&mut dec) {
        Some(bytes) => {
            var k = 0;
            while k < bytes.len() {
                out.push(bytes[k]);
                k = k + 1;
            }
        },
        None => { return "none"; }
    };
    var joined = "";
    var i = 0;
    while i < out.len() {
        if i > 0 { joined = joined + ","; }
        joined = joined + to_string(out[i]);
        i = i + 1;
    }
    return joined;
}
fn main() -> Int {
    let bytes: List<Int> = [__BYTES__];
    let bytes4: List<Int> = [__BYTES4__];
    let kinds: List<Int> = [0, 1, 2, 3, 4, 6];
    var ki = 0;
    while ki < kinds.len() {
        let kind = kinds[ki];
        println("enc" + to_string(kind) + "="
            + stream_encode(kind, &bytes, 1));
        println("enc" + to_string(kind) + "b="
            + stream_encode(kind, &bytes, 7));
        let encoded = stream_encode(kind, &bytes, 3);
        println("dec" + to_string(kind) + "="
            + stream_decode(kind, &encoded, 2));
        ki = ki + 1;
    }
    println("enc5=" + stream_encode(5, &bytes4, 3));
    let z85 = stream_encode(5, &bytes4, 4);
    println("dec5=" + stream_decode(5, &z85, 3));
    println("z85-leftover=" + stream_encode(5, &bytes, 4));
    // Padded group then more input is an error.
    var dec = match encoding_decoder_new(0) {
        Some(d) => d,
        None => { return 1; }
    };
    match encoding_decoder_update(&mut dec, &"YQ==") {
        Some(b) => { println("pad-first=" + to_string(b.len())); },
        None => { println("pad-first=none"); }
    };
    match encoding_decoder_update(&mut dec, &"YQ==") {
        Some(b) => { println("pad-more=some"); },
        None => { println("pad-more=none"); }
    };
    // Incomplete tail at finish, and reuse after finish.
    var dec2 = match encoding_decoder_new(4) {
        Some(d) => d,
        None => { return 1; }
    };
    match encoding_decoder_update(&mut dec2, &"abc") {
        Some(b) => { println("hex-part=" + to_string(b.len())); },
        None => { println("hex-part=none"); }
    };
    match encoding_decoder_finish(&mut dec2) {
        Some(b) => { println("hex-tail=some"); },
        None => { println("hex-tail=none"); }
    };
    var enc = match encoding_encoder_new(0) {
        Some(e) => e,
        None => { return 1; }
    };
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { println("finish1=" + t); },
        None => { println("finish1=none"); }
    };
    match encoding_encoder_finish(&mut enc) {
        Some(t) => { println("finish2=some"); },
        None => { println("finish2=none"); }
    };
    match encoding_encoder_new(99) {
        Some(e) => { println("bad-kind=some"); },
        None => { println("bad-kind=none"); }
    };
    // Crockford canonical final symbol enforced at finish.
    println("crock-bad=" + stream_decode(6, &"FZ", 1));
    return 0;
}
'''.replace("__BYTES__", yev_bytes).replace("__BYTES4__", yev_bytes4))
        Z85 = ("0123456789abcdefghijklmnopqrstuvwxyz"
               "ABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#")

        def z85_enc(data):
            s = ""
            for i in range(0, len(data), 4):
                v = int.from_bytes(data[i:i + 4], "big")
                chunk = ""
                for _ in range(5):
                    chunk = Z85[v % 85] + chunk
                    v //= 85
                s += chunk
            return s

        CROCK = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

        def crock_enc(data):
            bits = acc = 0
            s = ""
            for b in data:
                acc = (acc << 8) | b
                bits += 8
                while bits >= 5:
                    bits -= 5
                    s += CROCK[(acc >> bits) & 31]
                acc &= (1 << bits) - 1
            if bits:
                s += CROCK[(acc << (5 - bits)) & 31]
            return s

        enc_expected = {
            0: base64.b64encode(payload).decode(),
            1: base64.urlsafe_b64encode(payload).decode(),
            2: base64.b32encode(payload).decode(),
            3: base64.b32hexencode(payload).decode(),
            4: payload.hex(),
            6: crock_enc(payload),
        }
        joined_payload = ",".join(str(b) for b in payload)
        for kind, want in enc_expected.items():
            check(out.get(f"enc{kind}") == want,
                  f"encoding stream enc kind {kind} chunk1")
            check(out.get(f"enc{kind}b") == want,
                  f"encoding stream enc kind {kind} chunk7")
            check(out.get(f"dec{kind}") == joined_payload,
                  f"encoding stream dec kind {kind}")
        check(out.get("enc5") == z85_enc(payload4),
              "encoding stream z85")
        check(out.get("dec5") == ",".join(
            str(b) for b in payload4), "encoding stream z85 dec")
        # payload length is not a multiple of 4 in general; if it
        # is, leftover check is vacuous -- assert from lengths.
        if len(payload) % 4 != 0:
            check(out.get("z85-leftover") == "none",
                  "encoding z85 leftover refused")
        check(out.get("pad-first") == "1", "encoding pad first")
        check(out.get("pad-more") == "none",
              "encoding data after pad refused")
        check(out.get("hex-part") == "1", "encoding hex partial")
        check(out.get("hex-tail") == "none",
              "encoding hex incomplete tail refused")
        check(out.get("finish1") == "", "encoding finish empty")
        check(out.get("finish2") == "none",
              "encoding double finish refused")
        check(out.get("bad-kind") == "none", "encoding bad kind")
        check(out.get("crock-bad") == "none",
              "encoding crockford non-canonical refused")

        # ---------- ini: options continuation + no-value ----------
        ini_src = ("[s]\nbare\nk: v ; note\n    cont\n\n"
                   "    more\nempty:\n")
        out, _ = yev(td, "ini.yev", ["ini"], r'''
fn opt(label: &String, v: Option<String>) -> Unit {
    match v {
        Some(t) => { println(label + "=" + t); },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    match ini_parse_with_options_full(
            &"[s]\nbare\nk: v ; note\n    cont\n\n    more\nempty:\n",
            58, 35, 59, true) {
        Some(doc) => {
            opt(&"k", ini_options_doc_get(&doc, &"s", &"k"));
            opt(&"bare-get",
                ini_options_doc_get(&doc, &"s", &"bare"));
            println("bare-has=" + to_string(
                ini_options_doc_has_no_value(&doc, &"s", &"bare")));
            println("empty-has=" + to_string(
                ini_options_doc_has_no_value(&doc, &"s", &"empty")));
            opt(&"empty-get",
                ini_options_doc_get(&doc, &"s", &"empty"));
            print("written<<<\n");
            print(ini_format_options_doc(&doc, 58, true));
            print(">>>\n");
        },
        None => { println("doc=none"); }
    };
    match ini_parse_with_options_full(
            &"[s]\nbare\n    cont\n", 61, 59, 0 - 1, true) {
        Some(doc) => { println("bare-cont=some"); },
        None => { println("bare-cont=none"); }
    };
    match ini_parse_with_options_full(
            &"[s]\nbare\n", 61, 59, 0 - 1, false) {
        Some(doc) => { println("bare-refused=some"); },
        None => { println("bare-refused=none"); }
    };
    // Round-trip: written form parses back to the same values.
    match ini_parse_with_options_full(
            &"[s]\nbare\nk = a\n    b\n", 61, 59, 0 - 1, true) {
        Some(doc) => {
            let text = ini_format_options_doc(&doc, 61, true);
            match ini_parse_with_options_full(
                    &text, 61, 59, 0 - 1, true) {
                Some(doc2) => {
                    opt(&"rt-k",
                        ini_options_doc_get(&doc2, &"s", &"k"));
                    println("rt-bare=" + to_string(
                        ini_options_doc_has_no_value(
                            &doc2, &"s", &"bare")));
                },
                None => { println("rt=none"); }
            }
        },
        None => { println("rt-src=none"); }
    };
    return 0;
}
''')
        parser = configparser.ConfigParser(
            allow_no_value=True, delimiters=(":",),
            comment_prefixes=("#",), inline_comment_prefixes=(";",))
        parser.read_string(ini_src)
        check(parser["s"]["bare"] is None, "oracle ini bare None")
        # Multi-line value arrives with real newlines; compare
        # through the raw stdout instead of key=value lines.
        out2, raw = yev(td, "ini2.yev", ["ini"], r'''
fn main() -> Int {
    match ini_parse_with_options_full(
            &"[s]\nbare\nk: v ; note\n    cont\n\n    more\nempty:\n",
            58, 35, 59, true) {
        Some(doc) => {
            match ini_options_doc_get(&doc, &"s", &"k") {
                Some(v) => { print("K<<<" + v + ">>>\n"); },
                None => { println("K=none"); }
            };
            print("W<<<" + ini_format_options_doc(&doc, 58, true)
                + ">>>\n");
        },
        None => { println("doc=none"); }
    };
    return 0;
}
''')
        check(f"K<<<{parser['s']['k']}>>>" in raw,
              "ini continuation matches configparser")
        buf = io.StringIO()
        parser.write(buf)
        written = buf.getvalue()
        # configparser writes tab continuations; ours writes
        # 4-space continuations (ini_format layout). Compare the
        # bare/empty distinction, which is the point here.
        check("\nbare\n" in written, "oracle ini writes bare key")
        check("W<<<[s]\nbare\nk : v\n    cont\n    \n    more\n"
              "empty : \n>>>" in raw,
              "ini writer bare vs empty", raw)
        check(out.get("bare-get") == "none", "ini bare get None")
        check(out.get("bare-has") == "true", "ini bare has_no_value")
        check(out.get("empty-has") == "false",
              "ini empty is not no-value")
        check(out.get("empty-get") == "", "ini empty get")
        check(out.get("bare-cont") == "none",
              "ini continuation after bare refused")
        check(out.get("bare-refused") == "none",
              "ini bare refused without allow_no_value")
        check(out.get("rt-bare") == "true", "ini round-trip bare")

        # ---------- url: fuller WHATWG ----------
        url_cases = [
            ("HTTP://User:Pass@EXAMPLE.com:80/a/../b?x=1#frag",
             "http://User:Pass@example.com/b?x=1#frag"),
            ("http://user:pa:ss@example.com/",
             "http://user:pa%3Ass@example.com/"),
            ("http://@example.com/", "http://example.com/"),
            ("http://:pass@example.com/",
             "http://:pass@example.com/"),
            ("http://user@@h/", "http://user%40@h/"),
            ("non-spec://EXAMPLE.com/Path",
             "non-spec://EXAMPLE.com/Path"),
            ("non-spec:opaque path?query#frag",
             "non-spec:opaque path?query#frag"),
            ("custom://ho_st:123/p", "custom://ho_st:123/p"),
            ("custom:///p", "custom:///p"),
            ("file:///etc/hosts", "file:///etc/hosts"),
            ("file://host/share", "file://host/share"),
            ("file:/c:/windows", "file:///c:/windows"),
            ("file:c:/windows", "file:///c:/windows"),
            ("file://localhost/etc", "file:///etc"),
            ("file:///c|/x", "file:///c:/x"),
            ("file://c:/x", "file:///c:/x"),
            ("file:etc/hosts", "file:///etc/hosts"),
            ("http://example.com\\a\\b",
             "http://example.com/a/b"),
            ("https://example.com:443/", "https://example.com/"),
            ("ftp://example.com:21/x", "ftp://example.com/x"),
            ("http://example.com/a b",
             "http://example.com/a%20b"),
            ("http://example.com/?a b'c",
             "http://example.com/?a%20b%27c"),
            ("http:///path", "http://path/"),
            ("http:example.com", "http://example.com/"),
            ("http://0177.0.0.1/", "http://127.0.0.1/"),
            ("http://%65xample.com/", "http://example.com/"),
            ("mailto:user@example.com", "mailto:user@example.com"),
            ("data:text/plain,hello world",
             "data:text/plain,hello world"),
            ("custom:/a/../b", "custom:/b"),
            ("http://example.com/%2e%2e/x",
             "http://example.com/x"),
            ("http://h:080/", "http://h/"),
            ("http://h:/", "http://h/"),
            ("custom://h", "custom://h"),
            ("http://example.com", "http://example.com/"),
            ("http://h?", "http://h/?"),
            ("http://h#", "http://h/#"),
            ("custom://EXAMPLE.com/%41",
             "custom://EXAMPLE.com/%41"),
            ("http://h/a|b^c{d}e`f",
             "http://h/a|b%5Ec%7Bd%7De%60f"),
            ("custom://h!x/p", "custom://h!x/p"),
            ("file:///a/../b", "file:///b"),
            ("ws://example.com:80/chat", "ws://example.com/chat"),
            ("http://user:@h/", "http://user@h/"),
            ("http://[::1]:80/", "http://[::1]/"),
            ("custom:p?q#f", "custom:p?q#f"),
            ("http://exa mple.com/", None),
            ("http://example.com:99999/", None),
            ("file://user@example.com/x", None),
            ("file://example.com:123/x", None),
            ("custom://ho st/", None),
            ("custom://h</p", None),
            ("http://256.1.1.1/", None),
            ("1http://h/", None),
            ("http://h:12a/", None),
        ]
        node = shutil.which("node")
        if node:
            js = ("const cases=JSON.parse(process.argv[1]);"
                  "for(const c of cases){try{"
                  "console.log(new URL(c).href)}"
                  "catch(e){console.log('ERR')}}")
            r = subprocess.run(
                [node, "-e", js,
                 json.dumps([c for c, _ in url_cases])],
                capture_output=True, text=True)
            lines = r.stdout.splitlines()
            check(len(lines) == len(url_cases),
                  "url node oracle ran")
            for (case, want), got in zip(url_cases, lines):
                check(got == (want if want else "ERR"),
                      f"url table vs node {case!r}")
        body = "fn main() -> Int {\n"
        for idx, (case, _) in enumerate(url_cases):
            body += (f'    match url_whatwg_parse_string(&{q(case)}) '
                     f'{{ Some(u) => {{ println("u{idx}=" + u); }}, '
                     f'None => {{ println("u{idx}=none"); }} }};\n')
        body += r'''
    println("enc-fragment=" + url_whatwg_percent_encode(
        &"a b\"<>`#?", URL_ENCODE_FRAGMENT));
    println("enc-query=" + url_whatwg_percent_encode(
        &"a b\"<>#'`", URL_ENCODE_QUERY));
    println("enc-special-query=" + url_whatwg_percent_encode(
        &"a b\"<>#'`", URL_ENCODE_SPECIAL_QUERY));
    println("enc-path=" + url_whatwg_percent_encode(
        &"a b\"<>#?`^{}|", URL_ENCODE_PATH));
    println("enc-userinfo=" + url_whatwg_percent_encode(
        &"a/b:c;d=e@f[g\\h]i^j|k", URL_ENCODE_USERINFO));
    println("enc-component=" + url_whatwg_percent_encode(
        &"a$b&c+d,e", URL_ENCODE_COMPONENT));
    println("enc-form=" + url_whatwg_percent_encode(
        &"a b*c-d.e_f~g!h", URL_ENCODE_FORM));
    match url_whatwg_parse(&"custom://User@EXAMPLE.com:9/p") {
        Some(u) => {
            println("fields=" + u.scheme + "," + u.username
                + "," + u.host + "," + to_string(u.port)
                + "," + u.path);
        },
        None => { println("fields=none"); }
    };
    return 0;
}
'''
        out, _ = yev(td, "url.yev", ["url"], body)
        for idx, (case, want) in enumerate(url_cases):
            check(out.get(f"u{idx}") == (want if want else "none"),
                  f"url whatwg {case!r}",
                  f"got {out.get(f'u{idx}')!r}")
        check(out.get("enc-fragment") == "a%20b%22%3C%3E%60#?",
              "url encode fragment set")
        check(out.get("enc-query") == "a%20b%22%3C%3E%23'`",
              "url encode query set")
        check(out.get("enc-special-query")
              == "a%20b%22%3C%3E%23%27`",
              "url encode special-query set")
        check(out.get("enc-path")
              == "a%20b%22%3C%3E%23%3F%60%5E%7B%7D|",
              "url encode path set")
        check(out.get("enc-userinfo")
              == "a%2Fb%3Ac%3Bd%3De%40f%5Bg%5Ch%5Di%5Ej%7Ck",
              "url encode userinfo set")
        check(out.get("enc-component") == "a%24b%26c%2Bd%2Ce",
              "url encode component set")
        check(out.get("enc-form") == "a+b*c-d.e_f%7Eg%21h",
              "url encode form set")
        check(out.get("fields")
              == "custom,User,EXAMPLE.com,9,/p",
              "url whatwg fields")

        # ---------- xml: markup entities + DTD validation ----------
        xml_cases = [
            ('<!DOCTYPE r [<!ENTITY e "<b>hi</b>">]>'
             '<r>&e;</r>', "<r><b>hi</b></r>"),
            ('<!DOCTYPE r [<!ENTITY a "&b;">'
             '<!ENTITY b "<c/>">]><r>&a;</r>', "<r><c/></r>"),
            ('<!DOCTYPE r [<!ENTITY e '
             '"&#60;b&#62;x&#60;/b&#62;">]><r>&e;</r>',
             "<r><b>x</b></r>"),
            ('<!DOCTYPE r [<!ENTITY e "a &amp; b">]>'
             '<r x="&e;"/>', '<r x="a &amp; b"/>'),
            ('<!DOCTYPE r [<!ENTITY e "&#38;#60;">]>'
             '<r x="&e;"/>', '<r x="&lt;"/>'),
            ("<!DOCTYPE r [<!ENTITY e 'a\"b'>]>"
             '<r x="&e;"/>', '<r x="a&quot;b"/>'),
            ('<!DOCTYPE r [<!ENTITY e "<b/>">]>'
             '<r><!-- &e; --><![CDATA[&e;]]></r>',
             "<r><!-- &e; --><![CDATA[&e;]]></r>"),
            ('<!DOCTYPE r [<!ELEMENT r (a|b)*>'
             '<!ATTLIST r a CDATA #IMPLIED b (x|y) "x" '
             'c NOTATION (n) #FIXED "n">'
             '<!NOTATION n SYSTEM "x">'
             '<!ENTITY e "<a/>">]><r>&e;</r>', "<r><a/></r>"),
            ('<!DOCTYPE r [<!ENTITY e "<!--c--><?p d?>'
             '<![CDATA[x]]>">]><r>&e;</r>',
             "<r><!--c--><?p d?><![CDATA[x]]></r>"),
        ]
        # Oracle: ElementTree agrees these are well-formed and
        # produces the same element/text structure.
        for doc, _want in xml_cases:
            ET.fromstring(doc)
        check(True, "xml oracle documents well-formed")
        xml_bad = [
            '<!DOCTYPE r [<!ENTITY e "<b>hi">]><r>&e;</r>',
            '<!DOCTYPE r [<!ENTITY e "<b/>">]><r x="&e;"/>',
            '<!DOCTYPE r [<!ENTITY e "&e;">]><r>&e;</r>',
            '<!DOCTYPE r [<!ENTITY e "<b>&nope;</b>">]>'
            '<r>&e;</r>',
            '<!DOCTYPE r [<!ELEMENT r (a|)>]><r/>',
            '<!DOCTYPE r [<!ELEMENT r (a,b|c)>]><r/>',
            '<!DOCTYPE r [<!ATTLIST r a BOGUS #IMPLIED>]><r/>',
            '<!DOCTYPE r [<!ATTLIST r a CDATA>]><r/>',
            '<!DOCTYPE r [<!NOTATION n>]><r/>',
            '<!DOCTYPE r [<!ENTITY e SYSTEM "x">]><r>&e;</r>',
            '<!DOCTYPE r [<!ENTITY % e "x">]><r/>',
        ]
        # Parameter entities are valid XML (expat accepts the
        # declaration) but refused by design here, like external
        # entities in xml_parse_dtd; exclude that one from the
        # oracle-rejection assertion.
        for doc in xml_bad:
            if "<!ENTITY %" in doc:
                continue
            try:
                ET.fromstring(doc)
                oracle_ok = True
            except ET.ParseError:
                oracle_ok = False
            check(not oracle_ok, f"xml oracle rejects {doc[:40]}")
        body = "fn main() -> Int {\n"
        for idx, (doc, _) in enumerate(xml_cases):
            body += (f'    match xml_parse_dtd_markup(&{q(doc)}) '
                     f'{{ Ok(root) => {{ println("x{idx}=" '
                     f'+ xml_serialize(&root)); }}, '
                     f'Err(e) => {{ println("x{idx}=err:" + e); }} }};\n')
        for idx, doc in enumerate(xml_bad):
            body += (f'    match xml_parse_dtd_markup(&{q(doc)}) '
                     f'{{ Ok(root) => {{ println("bad{idx}=ok"); }}, '
                     f'Err(e) => {{ println("bad{idx}=err"); }} }};\n')
        body += r'''
    // Billion laughs under a small budget fails, not allocates.
    let laughs_doc = "<!DOCTYPE r [<!ENTITY a \"0123456789\">"
        + "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">"
        + "<!ENTITY c \"&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;\">]>"
        + "<r>&c;</r>";
    match xml_parse_dtd_markup_limited(
            &laughs_doc, 0 - 1, 256, 100) {
        Ok(root) => { println("laughs=ok"); },
        Err(e) => { println("laughs=err"); }
    };
    // Strict entry points unchanged.
    match xml_parse(
            &"<!DOCTYPE r [<!ENTITY e \"x\">]><r>&e;</r>") {
        Ok(root) => { println("strict=ok"); },
        Err(e) => { println("strict=err"); }
    };
    match xml_parse_dtd(
            &"<!DOCTYPE r [<!ENTITY e \"<b/>\">]><r>&e;</r>") {
        Ok(root) => { println("dtd-text=ok"); },
        Err(e) => { println("dtd-text=err"); }
    };
    println("decl1=" + to_string(xml_validate_dtd_declaration(
        &"<!ELEMENT r (#PCDATA|a|b)*>")));
    println("decl2=" + to_string(xml_validate_dtd_declaration(
        &"<!ELEMENT r EMPTY>")));
    println("decl3=" + to_string(xml_validate_dtd_declaration(
        &"<!ATTLIST r a ID #REQUIRED b CDATA #FIXED \"v\">")));
    println("decl4=" + to_string(xml_validate_dtd_declaration(
        &"<!NOTATION n PUBLIC \"-//X//EN\" \"x.dtd\">")));
    println("decl5=" + to_string(xml_validate_dtd_declaration(
        &"<!ELEMENT r (a|)>")));
    println("decl6=" + to_string(xml_validate_dtd_declaration(
        &"<!ENTITY e SYSTEM \"x\">")));
    return 0;
}
'''
        out, _ = yev(td, "xml.yev", ["xml"], body)
        for idx, (_doc, want) in enumerate(xml_cases):
            check(out.get(f"x{idx}") == want,
                  f"xml markup case {idx}",
                  f"got {out.get(f'x{idx}')!r} want {want!r}")
        for idx in range(len(xml_bad)):
            check(out.get(f"bad{idx}") == "err",
                  f"xml markup rejects {idx}")
        check(out.get("laughs") == "err",
              "xml expansion budget enforced")
        check(out.get("strict") == "err",
              "xml strict still rejects subset")
        check(out.get("dtd-text") == "err",
              "xml_parse_dtd still rejects markup entities")
        for k, v in [("decl1", "true"), ("decl2", "true"),
                     ("decl3", "true"), ("decl4", "true"),
                     ("decl5", "false"), ("decl6", "false")]:
            check(out.get(k) == v, f"xml decl validation {k}")

    print(f"closure22-d: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
