#!/usr/bin/env python3
"""Closure23 round2 track E check: decimal context surface
and hash incremental/BLAKE2-params/TupleHash/ParallelHash/
SipHash.

Independent references: Python decimal (Context, traps
off), hashlib for the registry hashes and BLAKE2 parameter
sets, a from-spec Python Keccak sponge for cSHAKE/
TupleHash/ParallelHash, and a from-spec Python SipHash
(anchored to the published SipHash-2-4 test vector).
"""
import hashlib
import hmac as hmac_mod
import json
import os
import subprocess
import sys
import tempfile
from decimal import (Context, Decimal, ROUND_CEILING,
                     ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_EVEN,
                     ROUND_HALF_UP, getcontext)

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
    return out


def q(s):
    return json.dumps(s)


# ---- from-spec Keccak / cSHAKE / TupleHash / ParallelHash
_RC = [1, 0x8082, 0x800000000000808A, 0x8000000080008000,
       0x808B, 0x80000001, 0x8000000080008081,
       0x8000000000008009, 0x8A, 0x88, 0x80008009,
       0x8000000A, 0x8000808B, 0x800000000000008B,
       0x8000000000008089, 0x8000000000008003,
       0x8000000000008002, 0x8000000000000080, 0x800A,
       0x800000008000000A, 0x8000000080008081,
       0x8000000000008080, 0x80000001, 0x8000000080008008]
_RHO = [0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25,
        39, 41, 45, 15, 21, 8, 18, 2, 61, 56, 14]
_MASK = (1 << 64) - 1


def _rotl(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(state):
    for rc in _RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10]
             ^ state[x + 15] ^ state[x + 20] for x in range(5)]
        for x in range(5):
            d = c[(x + 4) % 5] ^ _rotl(c[(x + 1) % 5], 1)
            for y in range(5):
                state[x + 5 * y] ^= d
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rotl(
                    state[x + 5 * y], _RHO[x + 5 * y])
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = b[x + 5 * y] ^ (
                    (~b[(x + 1) % 5 + 5 * y] & _MASK)
                    & b[(x + 2) % 5 + 5 * y])
        state[0] ^= rc
    return state


def sponge(data, rate, suffix, out_len):
    state = [0] * 25
    pos = 0
    while True:
        block = bytearray(rate)
        take = min(rate, len(data) - pos)
        if take < rate:
            block[take] = suffix
            block[rate - 1] |= 0x80
        block[:take] = data[pos:pos + take]
        for lane in range(rate // 8):
            state[lane] ^= int.from_bytes(
                block[lane * 8:lane * 8 + 8], "little")
        _keccak_f(state)
        pos += take
        if take < rate:
            break
    out = b""
    while len(out) < out_len:
        for lane in range(rate // 8):
            out += state[lane].to_bytes(8, "little")
        if len(out) < out_len:
            _keccak_f(state)
    return out[:out_len]


def left_encode(x):
    n = max(1, (x.bit_length() + 7) // 8)
    return bytes([n]) + x.to_bytes(n, "big")


def right_encode(x):
    n = max(1, (x.bit_length() + 7) // 8)
    return x.to_bytes(n, "big") + bytes([n])


def encode_string(s):
    return left_encode(len(s) * 8) + s


def bytepad(x, w):
    out = left_encode(w) + x
    return out + b"\x00" * (-len(out) % w)


def cshake(data, out_len, name, custom, rate):
    if not name and not custom:
        return sponge(data, rate, 0x1F, out_len)
    prefix = bytepad(encode_string(name)
                     + encode_string(custom), rate)
    return sponge(prefix + data, rate, 0x04, out_len)


def tuplehash(items, out_len, custom, rate, xof=False):
    z = b"".join(encode_string(i) for i in items)
    z += right_encode(0 if xof else out_len * 8)
    return cshake(z, out_len, b"TupleHash", custom, rate)


def parallelhash(data, block_size, out_len, custom, rate,
                 xof=False):
    leaf_len = 32 if rate == 168 else 64
    blocks = [data[i:i + block_size]
              for i in range(0, len(data), block_size)]
    z = left_encode(block_size)
    for block in blocks:
        z += cshake(block, leaf_len, b"", b"", rate)
    z += right_encode(len(blocks))
    z += right_encode(0 if xof else out_len * 8)
    return cshake(z, out_len, b"ParallelHash", custom, rate)


# ---- from-spec SipHash
def siphash(key, data, c_rounds=2, d_rounds=4, words=1):
    k0 = int.from_bytes(key[:8], "little")
    k1 = int.from_bytes(key[8:], "little")
    v = [k0 ^ 0x736F6D6570736575, k1 ^ 0x646F72616E646F6D,
         k0 ^ 0x6C7967656E657261, k1 ^ 0x7465646279746573]

    def rnd(v):
        v[0] = (v[0] + v[1]) & _MASK
        v[1] = _rotl(v[1], 13) ^ v[0]
        v[0] = _rotl(v[0], 32)
        v[2] = (v[2] + v[3]) & _MASK
        v[3] = _rotl(v[3], 16) ^ v[2]
        v[0] = (v[0] + v[3]) & _MASK
        v[3] = _rotl(v[3], 21) ^ v[0]
        v[2] = (v[2] + v[1]) & _MASK
        v[1] = _rotl(v[1], 17) ^ v[2]
        v[2] = _rotl(v[2], 32)

    pos = 0
    while pos + 8 <= len(data):
        m = int.from_bytes(data[pos:pos + 8], "little")
        v[3] ^= m
        for _ in range(c_rounds):
            rnd(v)
        v[0] ^= m
        pos += 8
    last = (len(data) & 0xFF) << 56
    for i, byte in enumerate(data[pos:]):
        last |= byte << (8 * i)
    v[3] ^= last
    for _ in range(c_rounds):
        rnd(v)
    v[0] ^= last
    out = b""
    for w in range(words):
        v[2] ^= 0xFF if words == 1 else (0xEE if w == 0
                                         else 0xDD)
        for _ in range(d_rounds):
            rnd(v)
        out += (v[0] ^ v[1] ^ v[2] ^ v[3]).to_bytes(
            8, "little")
    return out


def decimal_cases():
    """(label, yev expression printing a string, expected)."""
    D = Decimal
    ctx = Context(prec=5, Emin=-9, Emax=9)
    clamp = Context(prec=5, Emin=-9, Emax=9, clamp=1)
    floor = Context(prec=5, Emin=-9, Emax=9,
                    rounding=ROUND_FLOOR)
    half_up = Context(prec=5, Emin=-9, Emax=9,
                       rounding=ROUND_HALF_UP)
    for c in (ctx, clamp, floor, half_up, getcontext()):
        for sig in list(c.traps):
            c.traps[sig] = False
    cases = []

    def add(label, expr, value):
        cases.append((label, expr, str(value)))

    # context object basics
    add("ctx-etiny", "to_string(decimal_context_etiny(&ctx))",
        ctx.Etiny())
    add("ctx-etop", "to_string(decimal_context_etop(&ctx))",
        ctx.Etop())
    add("ctx-radix",
        "to_string(decimal_context_radix(&ctx))", ctx.radix())
    add("ctx-invalid-prec",
        "to_string(match decimal_context_new(0, 0, 0, 0, "
        "false) { Some(c) => true, None => false })", "false")
    add("ctx-invalid-emin",
        "to_string(match decimal_context_new(5, 0, 1, 9, "
        "false) { Some(c) => true, None => false })", "false")
    # apply / plus / minus / abs / create_decimal
    for i, v in enumerate(["1.234567", "123456", "1E+10",
                           "9.99999E+9", "1E-10", "1.2345E-10",
                           "0E-20", "0E+20", "-0", "-4E-14",
                           "12E-14", "1.20", "Infinity",
                           "sNaN7", "NaN7"]):
        add(f"plus-{i}",
            f"opt_py(decimalx_ctx_plus(&ctx, &dx(&{q(v)})))",
            ctx.plus(D(v)))
        add(f"create-{i}",
            "opt_py(decimalx_ctx_create_decimal(&ctx, "
            f"&{q(v)}))", ctx.create_decimal(v))
    add("minus-zero",
        "opt_py(decimalx_ctx_minus(&ctx, &dx(&\"0\")))",
        ctx.minus(D(0)))
    add("minus-floor-zero",
        "opt_py(decimalx_ctx_minus(&ctxfloor, &dx(&\"0\")))",
        floor.minus(D(0)))
    add("plus-floor-negzero",
        "opt_py(decimalx_ctx_plus(&ctxfloor, &dx(&\"-0\")))",
        floor.plus(D("-0")))
    add("abs-negzero",
        "opt_py(decimalx_ctx_abs(&ctx, &dx(&\"-0\")))",
        ctx.abs(D("-0")))
    add("abs-round",
        "opt_py(decimalx_ctx_abs(&ctx, &dx(&\"-1.234567\")))",
        ctx.abs(D("-1.234567")))
    add("clamp-plus",
        "opt_py(decimalx_ctx_plus(&ctxclamp, &dx(&\"1E+9\")))",
        clamp.plus(D("1E+9")))
    add("clamp-zero",
        "opt_py(decimalx_ctx_plus(&ctxclamp, "
        "&dx(&\"0E+20\")))", clamp.plus(D("0E+20")))
    add("half-up",
        "opt_py(decimalx_ctx_plus(&ctxhalfup, "
        "&dx(&\"1.23455\")))", half_up.plus(D("1.23455")))
    # arithmetic in context
    arith = [
        ("add", "decimalx_ctx_add", ctx.add, "1.23456", "0"),
        ("add-inf", "decimalx_ctx_add", ctx.add,
         "Infinity", "-Infinity"),
        ("add-negzeros", "decimalx_ctx_add", ctx.add,
         "-0", "-0"),
        ("sub", "decimalx_ctx_sub", ctx.subtract,
         "1.23456", "0.00001"),
        ("mul", "decimalx_ctx_mul", ctx.multiply,
         "99999", "99999"),
        ("mul-zero", "decimalx_ctx_mul", ctx.multiply,
         "-0.00", "2"),
        ("div", "decimalx_ctx_div", ctx.divide, "1", "3"),
        ("div-subnormal", "decimalx_ctx_div", ctx.divide,
         "1.2345E-9", "10"),
        ("div-fin-inf", "decimalx_ctx_div", ctx.divide,
         "-1", "Infinity"),
        ("div-zero", "decimalx_ctx_div", ctx.divide,
         "0.00", "2"),
        ("div-by-zero", "decimalx_ctx_div", ctx.divide,
         "5", "0"),
        ("div-zero-zero", "decimalx_ctx_div", ctx.divide,
         "0", "0"),
        ("divide-int", "decimalx_ctx_divide_int",
         ctx.divide_int, "-5", "2"),
        ("divide-int-big", "decimalx_ctx_divide_int",
         ctx.divide_int, "123456", "1"),
        ("divide-int-inf", "decimalx_ctx_divide_int",
         ctx.divide_int, "5", "Infinity"),
        ("remainder", "decimalx_ctx_remainder", ctx.remainder,
         "-5.00", "2"),
        ("remainder-inf-divisor", "decimalx_ctx_remainder",
         ctx.remainder, "1.234567", "Infinity"),
        ("remainder-big", "decimalx_ctx_remainder",
         ctx.remainder, "123456", "1"),
        ("remainder-zero-sign", "decimalx_ctx_remainder",
         ctx.remainder, "-4", "2"),
        ("remainder-near", "decimalx_ctx_remainder_near",
         ctx.remainder_near, "7", "2"),
        ("remainder-near-tie", "decimalx_ctx_remainder_near",
         ctx.remainder_near, "1.5", "1"),
        ("remainder-near-tie2", "decimalx_ctx_remainder_near",
         ctx.remainder_near, "-2.5", "1"),
        ("max", "decimalx_ctx_max", ctx.max, "1.234567", "1"),
        ("min", "decimalx_ctx_min", ctx.min, "1.0", "1.00"),
        ("max-mag", "decimalx_ctx_max_mag", ctx.max_mag,
         "-2.00", "2.0"),
        ("max-mag-nan", "decimalx_ctx_max_mag", ctx.max_mag,
         "NaN7", "1"),
        ("max-mag-snan", "decimalx_ctx_max_mag", ctx.max_mag,
         "1", "sNaN7"),
        ("min-mag", "decimalx_ctx_min_mag", ctx.min_mag,
         "2.0", "-2.00"),
        ("min-mag-zero", "decimalx_ctx_min_mag", ctx.min_mag,
         "0", "-0"),
        ("power", "decimalx_ctx_power", ctx.power, "2", "10"),
        ("power-frac", "decimalx_ctx_power", ctx.power,
         "2", "0.5"),
        ("power-neg-frac", "decimalx_ctx_power", ctx.power,
         "-2", "0.5"),
        ("power-zero-zero", "decimalx_ctx_power", ctx.power,
         "0", "0"),
        ("power-one-inf", "decimalx_ctx_power", ctx.power,
         "1", "Infinity"),
        ("compare-total-mag", None, None, "2", "-2.0"),
    ]
    for label, fn, pyfn, a, b in arith:
        if fn is None:
            add(label,
                "to_string(decimalx_compare_total_mag_ext("
                f"&dx(&{q(a)}), &dx(&{q(b)})))",
                ctx.compare_total_mag(D(a), D(b)))
        else:
            add(label,
                f"opt_py({fn}(&ctx, &dx(&{q(a)}), "
                f"&dx(&{q(b)})))", pyfn(D(a), D(b)))
    add("fma",
        "opt_py(decimalx_ctx_fma(&ctx, &dx(&\"1.23456\"), "
        "&dx(&\"1\"), &dx(&\"0\")))",
        ctx.fma(D("1.23456"), D(1), D(0)))
    for label, fn, pyfn, v in [
            ("sqrt", "decimalx_ctx_sqrt", ctx.sqrt, "2"),
            ("sqrt-neg", "decimalx_ctx_sqrt", ctx.sqrt, "-1"),
            ("sqrt-zero", "decimalx_ctx_sqrt", ctx.sqrt,
             "0.00"),
            ("exp", "decimalx_ctx_exp", ctx.exp, "1"),
            ("exp-underflow", "decimalx_ctx_exp", ctx.exp,
             "-100"),
            ("ln", "decimalx_ctx_ln", ctx.ln, "2"),
            ("ln-zero", "decimalx_ctx_ln", ctx.ln, "0"),
            ("log10", "decimalx_ctx_log10", ctx.log10, "2"),
            ("logb", "decimalx_ctx_logb", ctx.logb, "123"),
            ("logb-zero", "decimalx_ctx_logb", ctx.logb, "0"),
            ("normalize", "decimalx_ctx_normalize",
             ctx.normalize, "1.2300"),
            ("normalize-big", "decimalx_ctx_normalize",
             ctx.normalize, "1E+10"),
            ("normalize-negzero", "decimalx_ctx_normalize",
             ctx.normalize, "-0.00"),
            ("integral-exact",
             "decimalx_ctx_to_integral_exact",
             ctx.to_integral_exact, "123456.5"),
            ("integral-value",
             "decimalx_ctx_to_integral_value",
             ctx.to_integral_value, "-1.5"),
            ("integral-exp",
             "decimalx_ctx_to_integral_exact",
             ctx.to_integral_exact, "1E+3")]:
        add(label, f"opt_py({fn}(&ctx, &dx(&{q(v)})))",
            pyfn(D(v)))
    # next_plus / next_minus / next_toward
    for i, v in enumerate(["1.2345", "9.9999", "-1.2345",
                           "0", "-0", "1.20", "1.234567",
                           "12E-14", "9.9999E+9", "-Infinity",
                           "Infinity", "sNaN7", "1E-13"]):
        add(f"next-plus-{i}",
            "opt_py(decimalx_ctx_next_plus(&ctx, "
            f"&dx(&{q(v)})))", ctx.next_plus(D(v)))
        add(f"next-minus-{i}",
            "opt_py(decimalx_ctx_next_minus(&ctx, "
            f"&dx(&{q(v)})))", ctx.next_minus(D(v)))
    for i, (a, b) in enumerate([("1.2345", "2"),
                                ("1.2345", "1.2345"),
                                ("-0", "0"), ("0", "-0"),
                                ("Infinity", "0"),
                                ("1", "sNaN7"),
                                ("0", "1")]):
        add(f"next-toward-{i}",
            "opt_py(decimalx_ctx_next_toward(&ctx, "
            f"&dx(&{q(a)}), &dx(&{q(b)})))",
            ctx.next_toward(D(a), D(b)))
    # default-context wrappers
    add("next-plus-default",
        "py(&decimalx_next_plus(&dx(&\"1.20\")))",
        D("1.20").next_plus())
    add("next-minus-default",
        "py(&decimalx_next_minus(&dx(&\"0\")))",
        D(0).next_minus())
    add("max-mag-default",
        "py(&decimalx_max_mag(&dx(&\"-2\"), &dx(&\"1.5\")))",
        D(-2).max_mag(D("1.5")))
    add("remainder-default",
        "py(&decimalx_remainder(&dx(&\"-5\"), &dx(&\"2\")))",
        D(-5) % D(2))
    add("remainder-near-default",
        "py(&decimalx_remainder_near(&dx(&\"7\"), "
        "&dx(&\"2\")))", D(7).remainder_near(D(2)))
    # rotate / shift / scaleb
    for i, (v, n) in enumerate([("123.45", 1), ("123.45", 2),
                                ("123.45", -1), ("123.45", -2),
                                ("123.45", 5), ("123.45", 7),
                                ("0.00123", -1), ("100", 2),
                                ("123456", 1), ("0.00", 1),
                                ("-123.45", -1),
                                ("Infinity", 1), ("sNaN7", 1)]):
        add(f"rotate-{i}",
            "opt_py(decimalx_ctx_rotate(&ctx, "
            f"&dx(&{q(v)}), {n}))", ctx.rotate(D(v), n))
        add(f"shift-{i}",
            "opt_py(decimalx_ctx_shift(&ctx, "
            f"&dx(&{q(v)}), {n}))", ctx.shift(D(v), n))
    for i, (v, n) in enumerate([("1.23", 2), ("1.23", 20),
                                ("1.23", -20), ("0.00", 5),
                                ("Infinity", 2), ("sNaN7", 2)]):
        add(f"scaleb-{i}",
            "opt_py(decimalx_ctx_scaleb(&ctx, "
            f"&dx(&{q(v)}), {n}))", ctx.scaleb(D(v), n))
    add("scaleb-frac",
        "opt_py(decimalx_ctx_scaleb_decimal(&ctx, "
        "&dx(&\"1.23\"), &dx(&\"2.5\")))",
        ctx.scaleb(D("1.23"), D("2.5")))
    # quantize in context
    for i, (v, e) in enumerate([("1.234", -2), ("123456", -2),
                                ("1", 10), ("0", -20),
                                ("9.9999", -3), ("1", 9),
                                ("0.001", -13)]):
        add(f"quantize-{i}",
            "opt_py(decimalx_ctx_quantize(&ctx, "
            f"&dx(&{q(v)}), {e}))",
            ctx.quantize(D(v), D(1).scaleb(e)))
    add("quantize-clamp",
        "opt_py(decimalx_ctx_quantize(&ctxclamp, "
        "&dx(&\"1\"), 9))", clamp.quantize(D(1), D("1E+9")))
    # reporting
    for i, v in enumerate(["1.20", "-0", "1E-10", "-1E-10",
                           "Infinity", "-Infinity", "NaN",
                           "sNaN", "0"]):
        add(f"number-class-{i}",
            "decimalx_ctx_number_class(&ctx, "
            f"&dx(&{q(v)}))", ctx.number_class(D(v)))
        add(f"is-normal-{i}",
            "to_string(decimalx_ctx_is_normal(&ctx, "
            f"&dx(&{q(v)})))", str(ctx.is_normal(D(v))).lower())
        add(f"is-subnormal-{i}",
            "to_string(decimalx_ctx_is_subnormal(&ctx, "
            f"&dx(&{q(v)})))",
            str(ctx.is_subnormal(D(v))).lower())
    add("adjusted", "to_string(decimalx_adjusted_ext("
        "&dx(&\"1.20\")))", D("1.20").adjusted())
    add("adjusted-inf", "to_string(decimalx_adjusted_ext("
        "&dx(&\"Infinity\")))", D("Infinity").adjusted())
    add("same-quantum",
        "to_string(decimalx_same_quantum(&dx(&\"1.20\"), "
        "&dx(&\"1.30\")))",
        str(D("1.20").same_quantum(D("1.30"))).lower())
    add("same-quantum-inf",
        "to_string(decimalx_same_quantum(&dx(&\"Infinity\"), "
        "&dx(&\"Infinity\")))", "true")
    add("is-canonical",
        "to_string(decimalx_is_canonical(&dx(&\"1.20\")))",
        str(D("1.20").is_canonical()).lower())
    add("radix", "to_string(decimalx_radix(&dx(&\"1.20\")))",
        D("1.20").radix())
    # logical operations
    for label, fn, pyfn, a, b in [
            ("logical-and", "decimalx_ctx_logical_and",
             ctx.logical_and, "1010", "1100"),
            ("logical-or", "decimalx_ctx_logical_or",
             ctx.logical_or, "1010", "1100"),
            ("logical-xor", "decimalx_ctx_logical_xor",
             ctx.logical_xor, "1010", "1100"),
            ("logical-bad", "decimalx_ctx_logical_and",
             ctx.logical_and, "12", "10"),
            ("logical-neg", "decimalx_ctx_logical_and",
             ctx.logical_and, "-101", "101"),
            ("logical-long", "decimalx_ctx_logical_and",
             ctx.logical_and, "101010", "111111")]:
        add(label,
            f"opt_py({fn}(&ctx, &dx(&{q(a)}), &dx(&{q(b)})))",
            pyfn(D(a), D(b)))
    add("logical-invert",
        "opt_py(decimalx_ctx_logical_invert(&ctx, "
        "&dx(&\"101\")))", ctx.logical_invert(D(101)))
    # notation
    for i, v in enumerate(["12345", "0.00123", "1.20E+3",
                           "1E-7", "123.45E+6", "0.00",
                           "0E-13", "Infinity", "NaN7"]):
        add(f"eng-{i}",
            "decimalx_ctx_to_eng_string(&ctx, "
            f"&dx(&{q(v)}))", ctx.to_eng_string(D(v)))
        add(f"sci-{i}",
            "decimalx_ctx_to_sci_string(&ctx, "
            f"&dx(&{q(v)}))", ctx.to_sci_string(D(v)))
    # tuple / ratio / from_float / conjugate
    add("tuple",
        "tuple_text(&decimalx_as_tuple(&dx(&\"-1.20\")))",
        "1,120,-2")
    add("tuple-nan",
        "tuple_text(&decimalx_as_tuple(&dx(&\"NaN7\")))",
        "0,7,n")
    add("tuple-snan",
        "tuple_text(&decimalx_as_tuple(&dx(&\"sNaN\")))",
        "0,,N")
    add("tuple-inf",
        "tuple_text(&decimalx_as_tuple(&dx(&\"Infinity\")))",
        "0,0,F")
    for i, v in enumerate(["1.20", "-0.00", "1E+3", "0.5",
                           "2.50", "-1.25"]):
        num, den = D(v).as_integer_ratio()
        add(f"ratio-{i}",
            "ratio_text(decimalx_as_integer_ratio("
            f"&dx(&{q(v)})))", f"{num}/{den}")
    add("ratio-inf",
        "ratio_text(decimalx_as_integer_ratio("
        "&dx(&\"Infinity\")))", "none")
    add("from-float",
        "py(&decimalx_from_float(0.1))",
        D.from_float(0.1))
    add("from-float-half",
        "py(&decimalx_from_float(0.5))", D.from_float(0.5))
    add("from-float-negzero",
        "py(&decimalx_from_float(0.0 - 0.0))", "0")
    add("conjugate",
        "py(&decimalx_conjugate(&dx(&\"1.20\")))",
        D("1.20").conjugate())
    # strict surfaces unchanged
    add("add-gap",
        "opt_py(decimalx_ctx_add(&decimal_context_default(), "
        "&dx(&\"1E+999999\"), &dx(&\"1\")))",
        getcontext().add(D("1E+999999"), D(1)))
    add("sub-gap",
        "opt_py(decimalx_ctx_sub(&decimal_context_default(), "
        "&dx(&\"1E+999999\"), &dx(&\"1\")))",
        getcontext().subtract(D("1E+999999"), D(1)))
    add("add-gap-neg",
        "opt_py(decimalx_ctx_add(&decimal_context_default(), "
        "&dx(&\"-1E+999999\"), &dx(&\"-1\")))",
        getcontext().add(D("-1E+999999"), D(-1)))
    add("add-gap-tie",
        "opt_py(decimalx_ctx_add(&decimal_context_default(), "
        "&dx(&\"1.000000000000000000000000005E+5000\"), "
        "&dx(&\"1\")))",
        getcontext().add(
            D("1.000000000000000000000000005E+5000"), D(1)))
    add("real", "py(&decimalx_real(&dx(&\"1.20\")))",
        D("1.20").real)
    add("imag", "py(&decimalx_imag(&dx(&\"1.20\")))",
        D("1.20").imag)
    add("ctx-is-snan",
        "to_string(decimalx_ctx_is_snan(&ctx, "
        "&dx(&\"sNaN\")))", "true")
    add("ctx-is-finite",
        "to_string(decimalx_ctx_is_finite(&ctx, "
        "&dx(&\"Infinity\")))", "false")
    add("strict-snan-parse",
        "to_string(match decimalx_parse(&\"sNaN\") { "
        "Some(v) => true, None => false })", "false")
    add("strict-div-zero-exp",
        "match decimalx_div(&dx(&\"1\"), &dx(&\"Infinity\"), "
        "28, 0) { Some(v) => match decimalx_exponent_of(&v) "
        "{ Some(e) => to_string(e), None => \"none\" }, "
        "None => \"none\" }", "0")
    return cases


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---------- decimal ----------
        cases = decimal_cases()
        body = r'''
fn dx(s: &String) -> DecimalX {
    return match decimalx_parse_extended(s) {
        Some(v) => v, None => decimalx_nan(false) };
}
fn py(x: &DecimalX) -> String {
    return decimalx_to_string_python(x);
}
fn opt_py(x: Option<DecimalX>) -> String {
    return match x {
        Some(v) => decimalx_to_string_python(&v),
        None => "none" };
}
fn tuple_text(t: &DecimalTuple) -> String {
    return to_string(t.sign) + "," + &t.digits + ","
        + &t.exponent;
}
fn ratio_text(r: Option<DecimalRatio>) -> String {
    return match r {
        Some(v) => &v.numerator + "/" + &v.denominator,
        None => "none" };
}
fn main() -> Int {
    let ctx = match decimal_context_new(5, 0, 0 - 9, 9,
            false) {
        Some(c) => c, None => decimal_context_default() };
    var ctxclamp = decimal_context_clone(&ctx);
    ctxclamp.clamp = true;
    var ctxfloor = decimal_context_clone(&ctx);
    ctxfloor.rounding = 4;
    var ctxhalfup = decimal_context_clone(&ctx);
    ctxhalfup.rounding = 1;
'''
        for label, expr, _ in cases:
            body += (f'    println({q(label)} + "=" + '
                     f'({expr}));\n')
        body += "    return 0;\n}\n"
        out = yev(td, "dec.yev", ["decimal"], body)
        for label, _, expected in cases:
            check(out.get(label) == expected,
                  f"decimal {label}",
                  f"got {out.get(label)!r} want {expected!r}")

        # ---------- hash: incremental registry ----------
        names = ["md5", "sha1", "sha224", "sha256", "sha384",
                 "sha512", "sha512224", "sha512256",
                 "sha3224", "sha3256", "sha3384", "sha3512",
                 "blake2b", "blake2s"]
        py_names = {"sha512224": "sha512_224",
                    "sha512256": "sha512_256",
                    "sha3224": "sha3_224", "sha3256": "sha3_256",
                    "sha3384": "sha3_384", "sha3512": "sha3_512"}
        lengths = [0, 1, 55, 56, 63, 64, 65, 111, 112, 127,
                   128, 129, 200, 1000]
        body = r'''
fn patterned(n: Int) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < n {
        out.push((i * 37 + 11) % 256);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let names = hash_algorithm_names();
    let lengths: List<Int> = [0, 1, 55, 56, 63, 64, 65,
        111, 112, 127, 128, 129, 200, 1000];
    var ni = 0;
    while ni < names.len() {
        var li = 0;
        while li < lengths.len() {
            let data = patterned(lengths[li]);
            var stream = match hash_stream_new(
                    &names[ni], true) {
                Some(s) => s, None => { return 1; } };
            // Feed in uneven chunks, finalise midway, keep
            // going: final must not consume the stream.
            var at = 0;
            var chunk = 1;
            while at < data.len() {
                var piece: List<Int> = [];
                var j = 0;
                while j < chunk && at + j < data.len() {
                    piece.push(data[at + j]);
                    j = j + 1;
                }
                if !hash_stream_update_bytes(
                        &mut stream, &piece) {
                    return 2;
                }
                let midway = hash_stream_final_hex(&stream);
                if midway.len() == 0 {
                    return 3;
                }
                at = at + piece.len();
                chunk = chunk * 2 + 1;
                if chunk > 97 {
                    chunk = 3;
                }
            }
            println(names[ni] + "-" + to_string(lengths[li])
                + "=" + hash_stream_final_hex(&stream));
            li = li + 1;
        }
        ni = ni + 1;
    }
    // Clone/fork, weak gate, bad byte, metadata.
    var base = match hash_stream_new(&"sha256", false) {
        Some(s) => s, None => { return 1; } };
    let ok = hash_stream_update(&mut base, &"ab");
    var fork = hash_stream_clone(&base);
    let ok2 = hash_stream_update(&mut base, &"c");
    let ok3 = hash_stream_update(&mut fork, &"d");
    println("fork-a=" + hash_stream_final_hex(&base));
    println("fork-b=" + hash_stream_final_hex(&fork));
    println("weak-gate=" + to_string(match hash_stream_new(
            &"md5", false) {
        Some(s) => true, None => false }));
    println("weak-allowed=" + to_string(match hash_stream_new(
            &"SHA-1", true) {
        Some(s) => true, None => false }));
    println("unknown=" + to_string(match hash_stream_new(
            &"nope", true) {
        Some(s) => true, None => false }));
    var bad: List<Int> = [65, 300];
    println("bad-byte=" + to_string(
        hash_stream_update_bytes(&mut base, &bad)));
    println("meta=" + hash_stream_name(&base) + "/"
        + to_string(hash_stream_digest_len(&base)) + "/"
        + to_string(hash_stream_block_len(&base)) + "/"
        + to_string(hash_stream_total(&base)));
    return 0;
}
'''
        out = yev(td, "hash_stream.yev", ["hash"], body)
        for name in names:
            for length in lengths:
                data = bytes((i * 37 + 11) % 256
                             for i in range(length))
                expected = hashlib.new(
                    py_names.get(name, name), data).hexdigest()
                check(out.get(f"{name}-{length}") == expected,
                      f"stream {name} len {length}")
        check(out.get("fork-a")
              == hashlib.sha256(b"abc").hexdigest(),
              "stream clone fork a")
        check(out.get("fork-b")
              == hashlib.sha256(b"abd").hexdigest(),
              "stream clone fork b")
        check(out.get("weak-gate") == "false", "weak gate")
        check(out.get("weak-allowed") == "true",
              "weak allowed with flag")
        check(out.get("unknown") == "false", "unknown name")
        check(out.get("bad-byte") == "false", "bad byte")
        check(out.get("meta") == "sha256/32/64/3", "metadata")

        # ---------- hash: BLAKE2 parameters ----------
        body = r'''
fn params(digest_len: Int, key: &String, salt: &String,
        person: &String, fanout: Int, depth: Int,
        leaf: Int, offset: Int, node_depth: Int,
        inner: Int, last_node: Bool) -> Blake2Params {
    var p = blake2_params_default();
    p.digest_len = digest_len;
    p.key = hash_bytes_of_string(key);
    p.salt = hash_bytes_of_string(salt);
    p.person = hash_bytes_of_string(person);
    p.fanout = fanout;
    p.depth = depth;
    p.leaf_size = leaf;
    p.node_offset = offset;
    p.node_depth = node_depth;
    p.inner_size = inner;
    p.last_node = last_node;
    return p;
}
fn show(label: &String, value: Option<String>) -> Unit {
    println(label + "=" + match value {
        Some(v) => v, None => "none" });
}
fn main() -> Int {
    let data = patterned_data();
    show(&"b-salt-person", blake2b_hex_salt_person(
        &"abc", &"", 64, &"salt1234salt1234",
        &"person1234567890"));
    show(&"b-salt-short", blake2b_hex_salt_person(
        &"abc", &"key", 32, &"salt", &"me"));
    show(&"s-salt-person", blake2s_hex_salt_person(
        &"abc", &"", 32, &"salt1234", &"person12"));
    show(&"s-keyed-16", blake2s_hex_salt_person(
        &"abc", &"keykey", 16, &"", &""));
    show(&"b-tree", blake2b_hex_params(&"abc",
        &params(64, &"", &"", &"", 2, 3, 100, 5, 1, 32,
            true)));
    show(&"s-tree", blake2s_hex_params(&"abc",
        &params(32, &"k", &"salt1234", &"person12",
            0, 2, 0, 281474976710655, 2, 16, true)));
    show(&"b-bad-salt", blake2b_hex_salt_person(
        &"abc", &"", 64, &"salt1234salt12345", &""));
    show(&"b-bad-depth", blake2b_hex_params(&"abc",
        &params(64, &"", &"", &"", 1, 0, 0, 0, 0, 0,
            false)));
    // Streaming with parameters, chunked over block edges.
    var stream = match hash_stream_new_blake2(&"blake2b",
            &params(48, &"key", &"salt1234salt1234",
                &"person1234567890", 1, 1, 0, 0, 0, 0,
                false)) {
        Some(s) => s, None => { return 1; } };
    var at = 0;
    while at < data.len() {
        var piece: List<Int> = [];
        var j = 0;
        while j < 37 && at + j < data.len() {
            piece.push(data[at + j]);
            j = j + 1;
        }
        if !hash_stream_update_bytes(&mut stream, &piece) {
            return 2;
        }
        at = at + piece.len();
    }
    println("b-stream-params="
        + hash_stream_final_hex(&stream));
    println("b-stream-len="
        + to_string(hash_stream_digest_len(&stream)));
    return 0;
}
fn patterned_data() -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < 1000 {
        out.push((i * 37 + 11) % 256);
        i = i + 1;
    }
    return out;
}
'''
        out = yev(td, "blake2.yev", ["hash"], body)
        data1000 = bytes((i * 37 + 11) % 256
                         for i in range(1000))
        expected = {
            "b-salt-person": hashlib.blake2b(
                b"abc", salt=b"salt1234salt1234",
                person=b"person1234567890").hexdigest(),
            "b-salt-short": hashlib.blake2b(
                b"abc", digest_size=32, key=b"key",
                salt=b"salt", person=b"me").hexdigest(),
            "s-salt-person": hashlib.blake2s(
                b"abc", salt=b"salt1234",
                person=b"person12").hexdigest(),
            "s-keyed-16": hashlib.blake2s(
                b"abc", digest_size=16,
                key=b"keykey").hexdigest(),
            "b-tree": hashlib.blake2b(
                b"abc", fanout=2, depth=3, leaf_size=100,
                node_offset=5, node_depth=1, inner_size=32,
                last_node=True).hexdigest(),
            "s-tree": hashlib.blake2s(
                b"abc", key=b"k", salt=b"salt1234",
                person=b"person12", fanout=0, depth=2,
                node_offset=281474976710655, node_depth=2,
                inner_size=16, last_node=True).hexdigest(),
            "b-bad-salt": "none",
            "b-bad-depth": "none",
            "b-stream-params": hashlib.blake2b(
                data1000, digest_size=48, key=b"key",
                salt=b"salt1234salt1234",
                person=b"person1234567890").hexdigest(),
            "b-stream-len": "48",
        }
        for label, want in expected.items():
            check(out.get(label) == want, f"blake2 {label}",
                  f"got {out.get(label)!r} want {want!r}")

        # ---------- hash: TupleHash / ParallelHash / XOF
        # absorb / SipHash ----------
        body = r'''
fn show(label: &String, value: Option<String>) -> Unit {
    println(label + "=" + match value {
        Some(v) => v, None => "none" });
}
fn hex_of(value: Option<List<Int>>) -> Option<String> {
    return match value {
        Some(d) => hash_digest_hex(&d),
        None => Option::None };
}
fn main() -> Int {
    show(&"tuple128", tuplehash128_hex(
        &["ab", "c"], 32, &""));
    show(&"tuple128-custom", tuplehash128_hex(
        &["ab", "c"], 32, &"My Tuple App"));
    show(&"tuple256", tuplehash256_hex(
        &["", "x"], 64, &""));
    show(&"tuple-empty", tuplehash128_hex(
        &[], 32, &""));
    var items: List<List<Int>> = [
        hash_bytes_of_string(&"ab"),
        hash_bytes_of_string(&"c")];
    let empty: List<Int> = [];
    show(&"tuple128-xof", hex_of(
        tuplehash128_xof_digest_bytes(&items, 48, &empty)));
    // Builder form, items added one at a time.
    var builder = match tuplehash128_stream_new(
            32, &hash_bytes_of_string(&"My Tuple App")) {
        Some(s) => s, None => { return 1; } };
    let ok1 = tuplehash_stream_add_item(
        &mut builder, &hash_bytes_of_string(&"ab"));
    let ok2 = tuplehash_stream_add_item(
        &mut builder, &hash_bytes_of_string(&"c"));
    show(&"tuple-builder", hash_keccak_stream_squeeze_hex(
        &mut builder, 32));
    show(&"parallel128", parallelhash128_hex(
        &"abcdefghij", 4, 32, &""));
    show(&"parallel256", parallelhash256_hex(
        &"abcdefghij", 4, 64, &"custom"));
    show(&"parallel-empty", parallelhash128_hex(
        &"", 4, 32, &""));
    show(&"parallel-exact", parallelhash128_hex(
        &"abcdefgh", 4, 32, &""));
    show(&"parallel-xof", hex_of(
        parallelhash128_xof_digest_bytes(
            &hash_bytes_of_string(&"abcdefghij"), 4, 48,
            &empty)));
    // ParallelHash stream fed in pieces.
    var pstream = match parallelhash128_stream_new(
            4, 32, &empty) {
        Some(s) => s, None => { return 1; } };
    let pok1 = parallelhash_stream_update(
        &mut pstream, &"abc");
    let pok2 = parallelhash_stream_update(
        &mut pstream, &"defghij");
    show(&"parallel-stream", hex_of(
        parallelhash_stream_final(&mut pstream, 32)));
    // SHAKE / cSHAKE absorb streaming, squeezed in chunks.
    var shake = shake128_stream_new();
    let sok1 = hash_keccak_stream_update(&mut shake, &"ab");
    let sok2 = hash_keccak_stream_update(&mut shake, &"c");
    show(&"shake128-stream-a",
        hash_keccak_stream_squeeze_hex(&mut shake, 20));
    show(&"shake128-stream-b",
        hash_keccak_stream_squeeze_hex(&mut shake, 20));
    println("shake-update-after-squeeze=" + to_string(
        hash_keccak_stream_update(&mut shake, &"x")));
    var cshake_stream = match cshake256_stream_new(
            &hash_bytes_of_string(&"KMAC"),
            &hash_bytes_of_string(&"custom")) {
        Some(s) => s, None => { return 1; } };
    let cok = hash_keccak_stream_update(
        &mut cshake_stream, &"abc");
    show(&"cshake256-stream",
        hash_keccak_stream_squeeze_hex(
            &mut cshake_stream, 32));
    // SipHash forms.
    var key: List<Int> = [];
    var i = 0;
    while i < 16 {
        key.push(i);
        i = i + 1;
    }
    show(&"sip24-empty", hex_of(
        siphash24_digest(&key, &empty)));
    show(&"sip24-abc", hex_of(siphash24_digest(
        &key, &hash_bytes_of_string(&"abc"))));
    show(&"sip13-abc", hex_of(siphash13_digest(
        &key, &hash_bytes_of_string(&"abc"))));
    show(&"sip24-128", hex_of(siphash24_128_digest(
        &key, &hash_bytes_of_string(&"abc"))));
    show(&"sip13-128", hex_of(siphash13_128_digest(
        &key, &hash_bytes_of_string(&"abc"))));
    var sip_stream = match siphash_stream_new(&key, 2, 4) {
        Some(s) => s, None => { return 1; } };
    let sipok1 = siphash_stream_update(&mut sip_stream, &"a");
    println("sip-stream-mid="
        + siphash_stream_final_hex(&sip_stream));
    let sipok2 = siphash_stream_update(
        &mut sip_stream, &"bcdefghij");
    println("sip-stream="
        + siphash_stream_final_hex(&sip_stream));
    var hmac_stream = match hmac_stream_new(
            &"sha256", &hash_bytes_of_string(&"key"), false) {
        Some(s) => s, None => { return 1; } };
    let hok1 = hmac_stream_update(&mut hmac_stream, &"ab");
    println("hmac-stream-mid="
        + hmac_stream_final_hex(&hmac_stream));
    let hok2 = hmac_stream_update(&mut hmac_stream, &"c");
    println("hmac-stream="
        + hmac_stream_final_hex(&hmac_stream));
    var kmac_stream = match kmac128_stream_new(
            &hash_bytes_of_string(&"keykeykeykeykeyk"), 32,
            &empty) {
        Some(s) => s, None => { return 1; } };
    let kok = hash_keccak_stream_update(
        &mut kmac_stream, &"abc");
    show(&"kmac128-stream", hash_keccak_stream_squeeze_hex(
        &mut kmac_stream, 32));
    println("sip-bad-key=" + to_string(match siphash24_digest(
            &empty, &empty) {
        Some(d) => true, None => false }));
    return 0;
}
'''
        out = yev(td, "tuple_sip.yev", ["hash"], body)
        key = bytes(range(16))
        expected = {
            "tuple128": tuplehash(
                [b"ab", b"c"], 32, b"", 168).hex(),
            "tuple128-custom": tuplehash(
                [b"ab", b"c"], 32, b"My Tuple App",
                168).hex(),
            "tuple256": tuplehash(
                [b"", b"x"], 64, b"", 136).hex(),
            "tuple-empty": tuplehash([], 32, b"", 168).hex(),
            "tuple128-xof": tuplehash(
                [b"ab", b"c"], 48, b"", 168, xof=True).hex(),
            "tuple-builder": tuplehash(
                [b"ab", b"c"], 32, b"My Tuple App",
                168).hex(),
            "parallel128": parallelhash(
                b"abcdefghij", 4, 32, b"", 168).hex(),
            "parallel256": parallelhash(
                b"abcdefghij", 4, 64, b"custom", 136).hex(),
            "parallel-empty": parallelhash(
                b"", 4, 32, b"", 168).hex(),
            "parallel-exact": parallelhash(
                b"abcdefgh", 4, 32, b"", 168).hex(),
            "parallel-xof": parallelhash(
                b"abcdefghij", 4, 48, b"", 168,
                xof=True).hex(),
            "parallel-stream": parallelhash(
                b"abcdefghij", 4, 32, b"", 168).hex(),
            "shake128-stream-a": hashlib.shake_128(
                b"abc").hexdigest(20),
            "shake128-stream-b": hashlib.shake_128(
                b"abc").hexdigest(40)[40:],
            "shake-update-after-squeeze": "false",
            "cshake256-stream": cshake(
                b"abc", 32, b"KMAC", b"custom", 136).hex(),
            "sip24-empty": siphash(key, b"").hex(),
            "sip24-abc": siphash(key, b"abc").hex(),
            "sip13-abc": siphash(key, b"abc", 1, 3).hex(),
            "sip24-128": siphash(
                key, b"abc", 2, 4, words=2).hex(),
            "sip13-128": siphash(
                key, b"abc", 1, 3, words=2).hex(),
            "sip-stream-mid": siphash(key, b"a").hex(),
            "sip-stream": siphash(key, b"abcdefghij").hex(),
            "hmac-stream-mid": hmac_mod.new(
                b"key", b"ab", hashlib.sha256).hexdigest(),
            "hmac-stream": hmac_mod.new(
                b"key", b"abc", hashlib.sha256).hexdigest(),
            "kmac128-stream": cshake(
                bytepad(encode_string(b"keykeykeykeykeyk"),
                        168) + b"abc" + right_encode(256),
                32, b"KMAC", b"", 168).hex(),
            "sip-bad-key": "false",
        }
        # Anchor the SipHash reference to the published
        # SipHash-2-4 vector (key 00..0f, empty input).
        check(expected["sip24-empty"] == "310e0edd47db6f72",
              "siphash reference vector")
        for label, want in expected.items():
            check(out.get(label) == want, f"hash {label}",
                  f"got {out.get(label)!r} want {want!r}")

    print(f"closure23r2-e: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
