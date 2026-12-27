#!/usr/bin/env python3
"""Closure24 track D check: decimal signals/traps, wide
caps, windowed sticky fallback, correctly-rounded
transcendentals; hash checksum streaming, ParallelHash
clone/non-consuming final, wide squeeze/output caps,
SipHash rounds.

Independent references: Python decimal Context (flags and
traps), hashlib/binascii/zlib, and the from-spec Keccak /
SipHash references in check_closure23r2_e.py.
"""
import binascii
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import zlib
from decimal import (Context, Decimal, ROUND_CEILING,
                     ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_EVEN,
                     ROUND_HALF_UP, ROUND_05UP)
from fractions import Fraction

sys.set_int_max_str_digits(1000000)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "check23r2e",
    os.path.join(ROOT, "scripts", "check_closure23r2_e.py"))
_ref = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ref)
siphash = _ref.siphash
bytepad = _ref.bytepad
encode_string = _ref.encode_string
right_encode = _ref.right_encode
left_encode = _ref.left_encode


# Linear-time versions of the reference sponge/cSHAKE/
# TupleHash/ParallelHash (the reference builds its output
# by repeated concatenation, quadratic at 1 MiB).
def _sponge(data, rate, suffix, out_len):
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
        _ref._keccak_f(state)
        pos += take
        if take < rate:
            break
    out = bytearray()
    while len(out) < out_len:
        for lane in range(rate // 8):
            out += state[lane].to_bytes(8, "little")
        if len(out) < out_len:
            _ref._keccak_f(state)
    return bytes(out[:out_len])


def cshake(data, out_len, name, custom, rate):
    if not name and not custom:
        return _sponge(data, rate, 0x1F, out_len)
    prefix = bytepad(encode_string(name)
                     + encode_string(custom), rate)
    return _sponge(prefix + data, rate, 0x04, out_len)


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

YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0
SIGNAL_ORDER = ["InvalidOperation", "FloatOperation",
                "DivisionByZero", "Overflow", "Underflow",
                "Subnormal", "Inexact", "Rounded", "Clamped"]


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def yev(td, name, imports, body):
    path = os.path.join(td, name)
    src = "".join(f'import "{ROOT}/std/{u}.yev";\n'
                  for u in imports)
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


def flags_text(ctx):
    return ",".join(name for name in SIGNAL_ORDER
                    if ctx.flags.get(
                        __import__("decimal").__dict__[name]))


def py_ctx(prec=5, emin=-10, emax=10, rounding=ROUND_HALF_EVEN,
           clamp=0):
    ctx = Context(prec=prec, Emin=emin, Emax=emax,
                  rounding=rounding, clamp=clamp)
    for sig in list(ctx.traps):
        ctx.traps[sig] = False
    for sig in list(ctx.flags):
        ctx.flags[sig] = False
    return ctx


DX = """
fn dx(s: &String) -> DecimalX {
    return match decimalx_parse_wide(s, 100000000) {
        Some(v) => v, None => decimalx_nan(false)
    };
}
fn show(label: &String, value: &String) -> Unit {
    println(label + "=" + value);
}
fn show_sig(label: &String, ctx: &DecimalSignalContext,
        result: Option<DecimalX>) -> Unit {
    match result {
        Some(v) => {
            println(label + "="
                + decimalx_to_string_python(&v) + "|"
                + decimal_signal_names(ctx.flags));
        },
        None => {
            println(label + "=none|"
                + decimal_signal_names(ctx.flags));
        }
    };
}
fn mkctx(precision: Int, rounding: Int, emin: Int,
        emax: Int, clamp: Bool, traps: Int)
        -> DecimalSignalContext {
    return match decimal_signal_context_new(precision,
            rounding, emin, emax, clamp, traps) {
        Some(c) => c,
        None => decimal_signal_context_default()
    };
}
"""


def decimal_sig_cases():
    """(label, ctxname, yev expr, python fn(ctx)->Decimal)"""
    D = Decimal
    cases = []

    def add(label, ctxname, expr, fn):
        cases.append((label, ctxname, expr, fn))

    # plus / create / add / sub / mul / fma
    for i, v in enumerate(["1.23456", "1.23000", "1E+11",
                           "9.99995E+10", "1E-11",
                           "1.0000E-11", "1E-15", "5E-15",
                           "9E-15", "0E+20", "0E-20",
                           "sNaN7", "NaN7", "-0", "1E+8"]):
        add(f"plus-{i}", "c5",
            f"decimalx_ctx_plus_sig(&mut c5, &dx(&{q(v)}))",
            lambda c, v=v: c.plus(D(v)))
    add("plus-clamp", "c5c",
        'decimalx_ctx_plus_sig(&mut c5c, &dx(&"1E+8"))',
        lambda c: c.plus(D("1E+8")))
    add("plus-clamp-zero", "c5c",
        'decimalx_ctx_plus_sig(&mut c5c, &dx(&"0E+20"))',
        lambda c: c.plus(D("0E+20")))
    add("plus-down-overflow", "cdown",
        'decimalx_ctx_plus_sig(&mut cdown, &dx(&"1E+11"))',
        lambda c: c.plus(D("1E+11")))
    add("plus-floor-neg-overflow", "cfloor",
        'decimalx_ctx_plus_sig(&mut cfloor, &dx(&"-1E+11"))',
        lambda c: c.plus(D("-1E+11")))
    add("plus-ceil-neg-overflow", "cceil",
        'decimalx_ctx_plus_sig(&mut cceil, &dx(&"-1E+11"))',
        lambda c: c.plus(D("-1E+11")))
    add("plus-05up-overflow", "c05",
        'decimalx_ctx_plus_sig(&mut c05, &dx(&"1E+11"))',
        lambda c: c.plus(D("1E+11")))
    for i, v in enumerate(["1.23456789", "sNaN7", "bogus",
                           "1E-1000026", "1E+20"]):
        add(f"create-{i}", "c5",
            "decimalx_ctx_create_decimal_sig(&mut c5, "
            f"&{q(v)})",
            lambda c, v=v: c.create_decimal(v))
    add("create-float", "c5",
        "decimalx_ctx_create_decimal_float_sig(&mut c5, 1.5)",
        lambda c: c.create_decimal(1.5))
    add("create-int", "c5",
        "decimalx_ctx_create_decimal_int_sig(&mut c5, 123456)",
        lambda c: c.create_decimal(123456))
    for i, (a, b) in enumerate([
            ("1.23456", "0"), ("1E+10", "10"),
            ("Infinity", "-Infinity"), ("sNaN7", "1"),
            ("NaN7", "1"), ("1E-11", "0"),
            ("9.9999E-11", "0.00001"), ("-0", "-0"),
            ("-0", "0"), ("1.20", "1.3")]):
        add(f"add-{i}", "c5",
            f"decimalx_ctx_add_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}))",
            lambda c, a=a, b=b: c.add(D(a), D(b)))
    add("add-floor-zero", "cfloor",
        'decimalx_ctx_add_sig(&mut cfloor, &dx(&"-0"), '
        '&dx(&"0"))',
        lambda c: c.add(D("-0"), D("0")))
    add("sub-inexact", "c5",
        'decimalx_ctx_sub_sig(&mut c5, &dx(&"1"), '
        '&dx(&"0.00000123456"))',
        lambda c: c.subtract(D("1"), D("0.00000123456")))
    for i, (a, b) in enumerate([
            ("1.23456", "2"), ("Infinity", "0"),
            ("1E+10", "10"), ("1.2345E-10", "0.01"),
            ("1E-10", "1E-10"), ("1.0000", "1.0000"),
            ("0E+5", "1E+5"), ("sNaN", "1")]):
        add(f"mul-{i}", "c5",
            f"decimalx_ctx_mul_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}))",
            lambda c, a=a, b=b: c.multiply(D(a), D(b)))
    add("mul-clamp-zero", "c5c",
        'decimalx_ctx_mul_sig(&mut c5c, &dx(&"0E+5"), '
        '&dx(&"1E+5"))',
        lambda c: c.multiply(D("0E+5"), D("1E+5")))
    for i, (a, b, cc) in enumerate([
            ("1.23456", "2", "0"), ("Infinity", "0", "1"),
            ("1.20", "1.30", "0"), ("2", "3", "sNaN7")]):
        add(f"fma-{i}", "c5",
            f"decimalx_ctx_fma_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}), &dx(&{q(cc)}))",
            lambda c, a=a, b=b, cc=cc: c.fma(D(a), D(b), D(cc)))
    # divide
    for i, (a, b) in enumerate([
            ("1", "3"), ("1", "0"), ("0", "0"),
            ("Infinity", "Infinity"), ("1", "Infinity"),
            ("100000", "1"), ("1.00000", "1"), ("1", "2"),
            ("10", "4"), ("0.00", "5"), ("0", "5.00"),
            ("1E+8", "1"), ("sNaN7", "1"), ("2", "3")]):
        add(f"div-{i}", "c5",
            f"decimalx_ctx_div_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}))",
            lambda c, a=a, b=b: c.divide(D(a), D(b)))
    # sqrt / exp / ln / log10 / power
    for i, v in enumerate(["2", "1.4400", "-1", "0.00",
                           "-0", "Infinity", "-Infinity",
                           "1000000", "1E-22", "sNaN7"]):
        add(f"sqrt-{i}", "c5",
            f"decimalx_ctx_sqrt_sig(&mut c5, &dx(&{q(v)}))",
            lambda c, v=v: c.sqrt(D(v)))
    for i, v in enumerate(["1", "0", "100", "-100",
                           "Infinity", "-Infinity", "2.5"]):
        add(f"exp-{i}", "c5",
            f"decimalx_ctx_exp_sig(&mut c5, &dx(&{q(v)}))",
            lambda c, v=v: c.exp(D(v)))
    for i, v in enumerate(["2", "1", "0", "-1", "Infinity",
                           "10", "1E-11"]):
        add(f"ln-{i}", "c5",
            f"decimalx_ctx_ln_sig(&mut c5, &dx(&{q(v)}))",
            lambda c, v=v: c.ln(D(v)))
    for i, v in enumerate(["2", "100", "0", "-5", "100.0"]):
        add(f"log10-{i}", "c5",
            f"decimalx_ctx_log10_sig(&mut c5, &dx(&{q(v)}))",
            lambda c, v=v: c.log10(D(v)))
    for i, (a, b) in enumerate([
            ("2", "10"), ("2", "-2"), ("1.23456", "2"),
            ("2", "0.5"), ("4", "0.5"), ("1", "0.5"),
            ("1", "Infinity"), ("0", "0"), ("0", "-1"),
            ("-1", "0.5"), ("10", "11"), ("2", "0"),
            ("1.2000", "1"), ("0.5", "-1"), ("2.00", "2"),
            ("100", "0.5"), ("sNaN7", "0"), ("3", "2.5")]):
        add(f"power-{i}", "c5",
            f"decimalx_ctx_power_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}))",
            lambda c, a=a, b=b: c.power(D(a), D(b)))
    # quantize / remainder / divide_int
    for i, (a, t) in enumerate([
            ("1.23456", "1.0000"), ("1E+10", "1.00"),
            ("Infinity", "1.00"), ("1.23", "1E+11"),
            ("sNaN", "1.00")]):
        add(f"quantize-{i}", "c5",
            "decimalx_ctx_quantize_to_sig(&mut c5, "
            f"&dx(&{q(a)}), &dx(&{q(t)}))",
            lambda c, a=a, t=t: c.quantize(D(a), D(t)))
    add("quantize-clamp", "c5c",
        'decimalx_ctx_quantize_to_sig(&mut c5c, &dx(&"1.23"), '
        '&dx(&"1E+8"))',
        lambda c: c.quantize(D("1.23"), D("1E+8")))
    for i, (a, b) in enumerate([
            ("10", "3"), ("1E+10", "3"), ("Infinity", "3"),
            ("1.23456", "Infinity"), ("10", "0")]):
        add(f"remainder-{i}", "c5",
            f"decimalx_ctx_remainder_sig(&mut c5, &dx(&{q(a)}), "
            f"&dx(&{q(b)}))",
            lambda c, a=a, b=b: c.remainder(D(a), D(b)))
        add(f"remainder-near-{i}", "c5",
            "decimalx_ctx_remainder_near_sig(&mut c5, "
            f"&dx(&{q(a)}), &dx(&{q(b)}))",
            lambda c, a=a, b=b: c.remainder_near(D(a), D(b)))
    for i, (a, b) in enumerate([
            ("10", "3"), ("1234567", "1"), ("1", "0"),
            ("Infinity", "3"), ("0", "0")]):
        add(f"divide-int-{i}", "c5",
            "decimalx_ctx_divide_int_sig(&mut c5, "
            f"&dx(&{q(a)}), &dx(&{q(b)}))",
            lambda c, a=a, b=b: c.divide_int(D(a), D(b)))
    # extremes / next / rotate / shift / logical
    add("max-inexact", "c5",
        'decimalx_ctx_max_sig(&mut c5, &dx(&"1.23456"), '
        '&dx(&"1"))',
        lambda c: c.max(D("1.23456"), D("1")))
    add("max-snan", "c5",
        'decimalx_ctx_max_sig(&mut c5, &dx(&"sNaN7"), &dx(&"1"))',
        lambda c: c.max(D("sNaN7"), D("1")))
    add("min-mag-snan", "c5",
        'decimalx_ctx_min_mag_sig(&mut c5, &dx(&"sNaN"), '
        '&dx(&"1"))',
        lambda c: c.min_mag(D("sNaN"), D("1")))
    add("max-mag", "c5",
        'decimalx_ctx_max_mag_sig(&mut c5, &dx(&"-2.00"), '
        '&dx(&"2.0"))',
        lambda c: c.max_mag(D("-2.00"), D("2.0")))
    add("next-plus", "c5",
        'decimalx_ctx_next_plus_sig(&mut c5, &dx(&"1.2345"))',
        lambda c: c.next_plus(D("1.2345")))
    add("next-plus-max", "c5",
        'decimalx_ctx_next_plus_sig(&mut c5, '
        '&dx(&"9.9999E+10"))',
        lambda c: c.next_plus(D("9.9999E+10")))
    add("next-minus-zero", "c5",
        'decimalx_ctx_next_minus_sig(&mut c5, &dx(&"0"))',
        lambda c: c.next_minus(D("0")))
    add("next-toward-snan", "c5",
        'decimalx_ctx_next_toward_sig(&mut c5, &dx(&"1"), '
        '&dx(&"sNaN7"))',
        lambda c: c.next_toward(D("1"), D("sNaN7")))
    add("next-toward-qnan", "c5",
        'decimalx_ctx_next_toward_sig(&mut c5, &dx(&"1"), '
        '&dx(&"NaN"))',
        lambda c: c.next_toward(D("1"), D("NaN")))
    add("rotate", "c5",
        'decimalx_ctx_rotate_sig(&mut c5, &dx(&"123456"), 1)',
        lambda c: c.rotate(D("123456"), D(1)))
    add("rotate-bad", "c5",
        'decimalx_ctx_rotate_sig(&mut c5, &dx(&"1"), 99)',
        lambda c: c.rotate(D("1"), D(99)))
    add("shift", "c5",
        'decimalx_ctx_shift_sig(&mut c5, &dx(&"123456"), 1)',
        lambda c: c.shift(D("123456"), D(1)))
    add("shift-neg", "c5",
        'decimalx_ctx_shift_sig(&mut c5, &dx(&"12345"), 0 - 1)',
        lambda c: c.shift(D("12345"), D(-1)))
    add("logical-and", "c5",
        'decimalx_ctx_logical_and_sig(&mut c5, &dx(&"101"), '
        '&dx(&"110"))',
        lambda c: c.logical_and(D("101"), D("110")))
    add("logical-bad", "c5",
        'decimalx_ctx_logical_and_sig(&mut c5, &dx(&"2"), '
        '&dx(&"1"))',
        lambda c: c.logical_and(D("2"), D("1")))
    add("logical-invert", "c5",
        'decimalx_ctx_logical_invert_sig(&mut c5, &dx(&"101"))',
        lambda c: c.logical_invert(D("101")))
    # scaleb / normalize / logb / to_integral
    add("scaleb", "c5",
        'decimalx_ctx_scaleb_sig(&mut c5, &dx(&"1.23"), 20)',
        lambda c: c.scaleb(D("1.23"), D(20)))
    add("scaleb-subnormal", "c5",
        'decimalx_ctx_scaleb_sig(&mut c5, &dx(&"1.23"), 0 - 12)',
        lambda c: c.scaleb(D("1.23"), D(-12)))
    add("scaleb-bad", "c5",
        'decimalx_ctx_scaleb_decimal_sig(&mut c5, &dx(&"1"), '
        '&dx(&"1.5"))',
        lambda c: c.scaleb(D("1"), D("1.5")))
    add("normalize", "c5",
        'decimalx_ctx_normalize_sig(&mut c5, &dx(&"1.2300"))',
        lambda c: c.normalize(D("1.2300")))
    add("normalize-subnormal", "c5",
        'decimalx_ctx_normalize_sig(&mut c5, '
        '&dx(&"1.2300E-11"))',
        lambda c: c.normalize(D("1.2300E-11")))
    add("logb", "c5",
        'decimalx_ctx_logb_sig(&mut c5, &dx(&"123"))',
        lambda c: c.logb(D("123")))
    add("logb-zero", "c5",
        'decimalx_ctx_logb_sig(&mut c5, &dx(&"0"))',
        lambda c: c.logb(D("0")))
    add("to-integral-exact", "c5",
        'decimalx_ctx_to_integral_exact_sig(&mut c5, '
        '&dx(&"1.5"))',
        lambda c: c.to_integral_exact(D("1.5")))
    add("to-integral-value", "c5",
        'decimalx_ctx_to_integral_value_sig(&mut c5, '
        '&dx(&"1.5"))',
        lambda c: c.to_integral_value(D("1.5")))
    add("minus-snan", "c5",
        'decimalx_ctx_minus_sig(&mut c5, &dx(&"sNaN7"))',
        lambda c: c.minus(D("sNaN7")))
    add("abs-inexact", "c5",
        'decimalx_ctx_abs_sig(&mut c5, &dx(&"-1.23456"))',
        lambda c: c.abs(D("-1.23456")))
    return cases


CTX_DEFS = {
    "c5": (py_ctx, "mkctx(5, 0, 0 - 10, 10, false, 0)"),
    "c5c": (lambda: py_ctx(clamp=1),
            "mkctx(5, 0, 0 - 10, 10, true, 0)"),
    "cdown": (lambda: py_ctx(rounding=ROUND_DOWN),
              "mkctx(5, 2, 0 - 10, 10, false, 0)"),
    "cfloor": (lambda: py_ctx(rounding=ROUND_FLOOR),
               "mkctx(5, 4, 0 - 10, 10, false, 0)"),
    "cceil": (lambda: py_ctx(rounding=ROUND_CEILING),
              "mkctx(5, 5, 0 - 10, 10, false, 0)"),
    "c05": (lambda: py_ctx(rounding=ROUND_05UP),
            "mkctx(5, 7, 0 - 10, 10, false, 0)"),
}


def fnv1a(data, bits):
    if bits == 32:
        h, prime, mask = 2166136261, 16777619, (1 << 32) - 1
    else:
        h = 14695981039346656037
        prime, mask = 1099511628211, (1 << 64) - 1
    for byte in data:
        h = ((h ^ byte) * prime) & mask
    return h


def main():
    with tempfile.TemporaryDirectory(
            dir=os.path.join(ROOT, "target", "check-tmp")
            if os.path.isdir(os.path.join(ROOT, "target"))
            else None) as td:
        # ---- decimal signals vs Python Context flags
        cases = decimal_sig_cases()
        body = DX + "\nfn main() -> Int {\n"
        for name, (_, yev_def) in CTX_DEFS.items():
            body += f"    var {name} = {yev_def};\n"
        for label, ctxname, expr, _ in cases:
            body += f"    decimal_signal_clear_flags(&mut {ctxname});\n"
            body += (f"    show_sig(&{q(label)}, &{ctxname}, "
                     f"{expr});\n")
        # compare / compare_signal (Option<Int> forms)
        body += """
    decimal_signal_clear_flags(&mut c5);
    match decimalx_ctx_compare_sig(&mut c5, &dx(&"sNaN7"),
            &dx(&"1")) {
        Some(v) => show(&"compare-snan", &to_string(v)),
        None => show(&"compare-snan",
            &("none|" + decimal_signal_names(c5.flags)))
    };
    decimal_signal_clear_flags(&mut c5);
    match decimalx_ctx_compare_sig(&mut c5, &dx(&"NaN"),
            &dx(&"1")) {
        Some(v) => show(&"compare-qnan", &to_string(v)),
        None => show(&"compare-qnan",
            &("none|" + decimal_signal_names(c5.flags)))
    };
    decimal_signal_clear_flags(&mut c5);
    match decimalx_ctx_compare_signal_sig(&mut c5,
            &dx(&"NaN"), &dx(&"1")) {
        Some(v) => show(&"compare-signal-qnan",
            &to_string(v)),
        None => show(&"compare-signal-qnan",
            &("none|" + decimal_signal_names(c5.flags)))
    };
    decimal_signal_clear_flags(&mut c5);
    match decimalx_ctx_compare_signal_sig(&mut c5,
            &dx(&"2"), &dx(&"1")) {
        Some(v) => show(&"compare-signal-ok",
            &(to_string(v) + "|"
                + decimal_signal_names(c5.flags))),
        None => show(&"compare-signal-ok", &"none")
    };
    return 0;
}
"""
        out = yev(td, "sig.yev", ["decimal"], body)
        for label, ctxname, _, fn in cases:
            ctx = CTX_DEFS[ctxname][0]()
            value = fn(ctx)
            want = f"{value}|{flags_text(ctx)}"
            check(out.get(label) == want, f"sig {label}",
                  f"got {out.get(label)!r} want {want!r}")
        check(out.get("compare-snan")
              == "none|InvalidOperation", "compare sNaN")
        check(out.get("compare-qnan") == "none|",
              "compare qNaN")
        check(out.get("compare-signal-qnan")
              == "none|InvalidOperation",
              "compare_signal qNaN")
        check(out.get("compare-signal-ok") == "1|",
              "compare_signal ok")

        # ---- traps
        body = DX + """
fn main() -> Int {
    var ctx = decimal_signal_context_default();
    show_sig(&"trap-overflow", &ctx,
        decimalx_ctx_mul_sig(&mut ctx, &dx(&"1E+999999"),
            &dx(&"10")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"trap-div0", &ctx,
        decimalx_ctx_div_sig(&mut ctx, &dx(&"1"), &dx(&"0")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"trap-inexact-ok", &ctx,
        decimalx_ctx_div_sig(&mut ctx, &dx(&"1"), &dx(&"3")));
    decimal_signal_clear_flags(&mut ctx);
    let set_ok = decimal_signal_set_trap(&mut ctx,
        DECIMAL_SIGNAL_INEXACT, true);
    show(&"set-trap", &to_string(set_ok));
    show_sig(&"trap-inexact-now", &ctx,
        decimalx_ctx_div_sig(&mut ctx, &dx(&"1"), &dx(&"3")));
    let bad = decimal_signal_set_trap(&mut ctx, 3, true);
    show(&"set-trap-bad", &to_string(bad));
    var basic = decimal_signal_context_basic();
    show_sig(&"basic-clamped-trap", &basic,
        decimalx_ctx_plus_sig(&mut basic, &dx(&"0E+2000000")));
    var extended = decimal_signal_context_extended();
    show_sig(&"extended-overflow", &extended,
        decimalx_ctx_mul_sig(&mut extended,
            &dx(&"1E+999999"), &dx(&"10")));
    show(&"signal-names",
        &decimal_signal_names(DECIMAL_SIGNAL_ALL));
    show(&"signal-mask-bad",
        &to_string(decimal_signal_mask_valid(512)));
    return 0;
}
"""
        out = yev(td, "traps.yev", ["decimal"], body)
        check(out.get("trap-overflow")
              == "none|Overflow,Inexact,Rounded",
              "default trap overflow", out.get("trap-overflow"))
        check(out.get("trap-div0") == "none|DivisionByZero",
              "default trap div0")
        check(out.get("trap-inexact-ok", "").startswith(
            "0.3333333333333333333333333333|Inexact,Rounded"),
            "inexact untrapped", out.get("trap-inexact-ok"))
        check(out.get("set-trap") == "true", "set trap")
        check(out.get("trap-inexact-now")
              == "none|Inexact,Rounded", "inexact trapped")
        check(out.get("set-trap-bad") == "false",
              "set trap bad bit")
        check(out.get("basic-clamped-trap") == "none|Clamped",
              "basic clamped trap",
              out.get("basic-clamped-trap"))
        check(out.get("extended-overflow")
              == "Infinity|Overflow,Inexact,Rounded",
              "extended no traps")
        check(out.get("signal-names")
              == ",".join(SIGNAL_ORDER), "signal names")
        check(out.get("signal-mask-bad") == "false",
              "signal mask validation")

        # ---- wide caps + windowed sticky fallback
        body = DX + """
fn main() -> Int {
    show(&"strict-parse-cap", &to_string(match decimal_parse(
            &"1e1000001") { Some(v) => true, None => false }));
    show(&"wide-parse-subnormal",
        &decimalx_to_string_python(&dx(&"1E-1000026")));
    show(&"wide-parse-huge",
        &decimalx_to_string_python(&dx(&"1E+5000000")));
    show(&"wide-parse-over-cap", &to_string(
        match decimalx_parse_wide(&"1E+100000001",
            100000000) { Some(v) => true, None => false }));
    var wide = mkctx(5, 0, 0 - 2000000, 2000000, false, 0);
    show_sig(&"wide-emax", &wide,
        decimalx_ctx_plus_sig(&mut wide, &dx(&"1E+1500000")));
    decimal_signal_clear_flags(&mut wide);
    show_sig(&"wide-emin", &wide,
        decimalx_ctx_plus_sig(&mut wide, &dx(&"1E-1500000")));
    decimal_signal_clear_flags(&mut wide);
    show_sig(&"wide-overflow", &wide,
        decimalx_ctx_plus_sig(&mut wide, &dx(&"1E+2000001")));
    show(&"old-ctx-rejects-wide", &to_string(
        match decimal_context_new(20000, 0, 0, 0, false) {
            Some(c) => true, None => false }));
    show(&"wide-ctx-accepts", &to_string(
        match decimal_context_new_wide(100000, 0,
            0 - 100000000, 100000000, false) {
            Some(c) => true, None => false }));
    show(&"wide-ctx-over", &to_string(
        match decimal_context_new_wide(100001, 0, 0, 0,
            false) { Some(c) => true, None => false }));
    // Precision 20000 division (old cap 10000).
    var big = mkctx(20000, 0, 0 - 999999, 999999, false, 0);
    match decimalx_ctx_div_sig(&mut big, &dx(&"1"), &dx(&"3")) {
        Some(v) => {
            let text = decimalx_to_string_python(&v);
            show(&"div-20000-len", &to_string(text.len()));
            show(&"div-20000-head", &text.slice(0, 22));
            show(&"div-20000-tail",
                &text.slice(text.len() - 10, text.len()));
        },
        None => show(&"div-20000-len", &"none")
    };
    // Intermediate past the old 200000-digit cap.
    var c5 = mkctx(5, 0, 0 - 999999, 999999, false, 0);
    let nines = decimal_repeat_digit(9, 200001);
    let big_a = match decimalx_parse_wide(&nines, 100000000) {
        Some(v) => v, None => decimalx_nan(false)
    };
    show_sig(&"add-200001-digits", &c5,
        decimalx_ctx_add_sig(&mut c5, &big_a, &dx(&"1")));
    // Multiplication past the old 10^7 digit-pair cap.
    decimal_signal_clear_flags(&mut c5);
    let nines35 = decimal_repeat_digit(9, 3500);
    let m_a = match decimalx_parse_wide(&nines35, 100000000) {
        Some(v) => v, None => decimalx_nan(false)
    };
    show_sig(&"mul-3500x3500", &c5,
        decimalx_ctx_mul_sig(&mut c5, &m_a, &m_a));
    // Quantize shift past the old 1000000 cap is refused
    // only by materialisation; a 999999 shift works.
    match decimal_quantize_wide(&decimal_const(&"1.5"),
            0 - 1000000, 0) {
        Some(v) => show(&"quantize-wide-len",
            &to_string(v.digits.len())),
        None => show(&"quantize-wide-len", &"none")
    };
    // as_integer_ratio past exponent -100000.
    match decimalx_as_integer_ratio_wide(&dx(&"1E-1000000")) {
        Some(r) => {
            show(&"ratio-wide-num", &r.numerator);
            show(&"ratio-wide-den-len",
                &to_string(r.denominator.len()));
        },
        None => show(&"ratio-wide-num", &"none")
    };
    match decimalx_as_integer_ratio_wide(&dx(&"1.5E-100001")) {
        Some(r) => {
            show(&"ratio-wide2-num", &r.numerator);
            show(&"ratio-wide2-den-head",
                &r.denominator.slice(0, 12));
            show(&"ratio-wide2-den-len",
                &to_string(r.denominator.len()));
        },
        None => show(&"ratio-wide2-num", &"none")
    };
    // Windowed addition: huge exponent gap, and the
    // two-sticky-tail retry.
    var c28 = mkctx(28, 0, 0 - 999999, 999999, false, 0);
    show_sig(&"window-huge-gap", &c28,
        decimalx_ctx_add_sig(&mut c28, &dx(&"1E+999999"),
            &dx(&"1")));
    decimal_signal_clear_flags(&mut c5);
    let a_digits = decimal_repeat_digit(9, 4201);
    // a = 9.99...E+5095 (4201 digits, exp 895),
    // b = 1.23456789E+5000 (exp 4992): both leave a
    // sticky tail at the first window.
    let win_a = match decimalx_parse_wide(
            &(a_digits + "E+895"), 100000000) {
        Some(v) => v, None => decimalx_nan(false)
    };
    show_sig(&"window-two-sticky", &c5,
        decimalx_ctx_add_sig(&mut c5, &win_a,
            &dx(&"1.23456789E+5000")));
    decimal_signal_clear_flags(&mut c5);
    show_sig(&"window-two-sticky-sub", &c5,
        decimalx_ctx_sub_sig(&mut c5, &win_a, &win_a));
    return 0;
}
"""
        out = yev(td, "wide.yev", ["decimal"], body)
        check(out.get("strict-parse-cap") == "false",
              "strict parse cap unchanged")
        check(out.get("wide-parse-subnormal") == "1E-1000026",
              "wide parse subnormal literal")
        check(out.get("wide-parse-huge") == "1E+5000000",
              "wide parse huge exponent")
        check(out.get("wide-parse-over-cap") == "false",
              "wide parse cap enforced")
        check(out.get("wide-emax") == "1E+1500000|",
              "wide Emax", out.get("wide-emax"))
        check(out.get("wide-emin") == "1E-1500000|",
              "wide Emin")
        check(out.get("wide-overflow")
              == "Infinity|Overflow,Inexact,Rounded",
              "wide overflow")
        check(out.get("old-ctx-rejects-wide") == "false",
              "old context cap unchanged")
        check(out.get("wide-ctx-accepts") == "true",
              "wide context accepts 100000/1e8")
        check(out.get("wide-ctx-over") == "false",
              "wide context cap enforced")
        ctx = py_ctx(prec=20000, emin=-999999, emax=999999)
        want = str(ctx.divide(Decimal(1), Decimal(3)))
        check(out.get("div-20000-len") == str(len(want)),
              "div prec 20000 length")
        check(out.get("div-20000-head") == want[:22],
              "div prec 20000 head")
        check(out.get("div-20000-tail") == want[-10:],
              "div prec 20000 tail")
        ctx5 = py_ctx(prec=5, emin=-999999, emax=999999)
        want = ctx5.add(Decimal("9" * 200001), Decimal(1))
        check(out.get("add-200001-digits")
              == f"{want}|{flags_text(ctx5)}",
              "add 200001-digit intermediate",
              out.get("add-200001-digits"))
        ctx5 = py_ctx(prec=5, emin=-999999, emax=999999)
        want = ctx5.multiply(Decimal("9" * 3500),
                             Decimal("9" * 3500))
        check(out.get("mul-3500x3500")
              == f"{want}|{flags_text(ctx5)}",
              "mul past old digit-pair cap",
              out.get("mul-3500x3500"))
        check(out.get("quantize-wide-len") == "1000001",
              "quantize wide shift")
        check(out.get("ratio-wide-num") == "1",
              "ratio wide numerator")
        check(out.get("ratio-wide-den-len") == "1000001",
              "ratio wide denominator length")
        frac = Fraction(Decimal("1.5E-100001"))
        check(out.get("ratio-wide2-num")
              == str(frac.numerator), "ratio wide2 numerator")
        check(out.get("ratio-wide2-den-head")
              == str(frac.denominator)[:12],
              "ratio wide2 denominator head")
        check(out.get("ratio-wide2-den-len")
              == str(len(str(frac.denominator))),
              "ratio wide2 denominator length")
        ctx28 = py_ctx(prec=28, emin=-999999, emax=999999)
        want = ctx28.add(Decimal("1E+999999"), Decimal(1))
        check(out.get("window-huge-gap")
              == f"{want}|{flags_text(ctx28)}",
              "window huge gap", out.get("window-huge-gap"))
        ctx5 = py_ctx(prec=5, emin=-999999, emax=999999)
        win_a = Decimal("9" * 4201 + "E+895")
        want = ctx5.add(win_a, Decimal("1.23456789E+5000"))
        check(out.get("window-two-sticky")
              == f"{want}|{flags_text(ctx5)}",
              "window two sticky tails",
              out.get("window-two-sticky"))
        ctx5 = py_ctx(prec=5, emin=-999999, emax=999999)
        want = ctx5.subtract(win_a, win_a)
        check(out.get("window-two-sticky-sub")
              == f"{want}|{flags_text(ctx5)}",
              "window two sticky cancellation",
              out.get("window-two-sticky-sub"))

        # ---- correctly-rounded transcendentals at prec 100
        body = DX + """
fn main() -> Int {
    var ctx = mkctx(100, 0, 0 - 999999, 999999, false, 0);
    show_sig(&"ln2-100", &ctx,
        decimalx_ctx_ln_sig(&mut ctx, &dx(&"2")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"exp1-100", &ctx,
        decimalx_ctx_exp_sig(&mut ctx, &dx(&"1")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"log10-2-100", &ctx,
        decimalx_ctx_log10_sig(&mut ctx, &dx(&"2")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"power-2-half-100", &ctx,
        decimalx_ctx_power_sig(&mut ctx, &dx(&"2"),
            &dx(&"0.5")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"power-15-25-100", &ctx,
        decimalx_ctx_power_sig(&mut ctx, &dx(&"1.5"),
            &dx(&"2.5")));
    decimal_signal_clear_flags(&mut ctx);
    show_sig(&"sqrt2-100", &ctx,
        decimalx_ctx_sqrt_sig(&mut ctx, &dx(&"2")));
    var ctx_down = mkctx(50, 2, 0 - 999999, 999999,
        false, 0);
    show_sig(&"ln2-50-down", &ctx_down,
        decimalx_ctx_ln_sig(&mut ctx_down, &dx(&"2")));
    var ctx_up = mkctx(50, 3, 0 - 999999, 999999,
        false, 0);
    show_sig(&"exp1-50-up", &ctx_up,
        decimalx_ctx_exp_sig(&mut ctx_up, &dx(&"1")));
    return 0;
}
"""
        out = yev(td, "trans.yev", ["decimal"], body)
        for label, fn, prec, rounding in [
                ("ln2-100", lambda c: c.ln(Decimal(2)), 100,
                 ROUND_HALF_EVEN),
                ("exp1-100", lambda c: c.exp(Decimal(1)), 100,
                 ROUND_HALF_EVEN),
                ("log10-2-100", lambda c: c.log10(Decimal(2)),
                 100, ROUND_HALF_EVEN),
                ("power-2-half-100",
                 lambda c: c.power(Decimal(2),
                                   Decimal("0.5")),
                 100, ROUND_HALF_EVEN),
                ("power-15-25-100",
                 lambda c: c.power(Decimal("1.5"),
                                   Decimal("2.5")),
                 100, ROUND_HALF_EVEN),
                ("sqrt2-100", lambda c: c.sqrt(Decimal(2)),
                 100, ROUND_HALF_EVEN),
                ("ln2-50-down", lambda c: c.ln(Decimal(2)),
                 50, ROUND_DOWN),
                ("exp1-50-up", lambda c: c.exp(Decimal(1)),
                 50, ROUND_HALF_UP)]:
            ctx = py_ctx(prec=prec, emin=-999999, emax=999999,
                         rounding=rounding)
            # ROUND_UP is mode 3 in YEV for exp1-50-up.
            if label == "exp1-50-up":
                from decimal import ROUND_UP
                ctx = py_ctx(prec=prec, emin=-999999,
                             emax=999999, rounding=ROUND_UP)
            want = fn(ctx)
            check(out.get(label)
                  == f"{want}|{flags_text(ctx)}",
                  f"transcendental {label}",
                  f"got {out.get(label)!r} want {want}")

        # ---- hash: checksum streaming / combine
        body = """
fn show(label: &String, value: &String) -> Unit {
    println(label + "=" + value);
}
fn hex_of(value: Option<String>) -> String {
    return match value {
        Some(v) => v, None => "none"
    };
}
fn main() -> Int {
    var crc = crc32_stream_new();
    let u1 = checksum_stream_update(&mut crc, &"hello ");
    show(&"crc-mid", &checksum_stream_final_hex(&crc));
    let u2 = checksum_stream_update(&mut crc, &"world");
    show(&"crc-final", &checksum_stream_final_hex(&crc));
    show(&"crc-total",
        &to_string(checksum_stream_total(&crc)));
    show(&"crc-name", &checksum_stream_name(&crc));
    var crc_clone = checksum_stream_clone(&crc);
    let u3 = checksum_stream_update(&mut crc_clone, &"!");
    show(&"crc-clone", &checksum_stream_final_hex(&crc_clone));
    show(&"crc-after-clone",
        &checksum_stream_final_hex(&crc));
    checksum_stream_reset(&mut crc);
    show(&"crc-reset", &checksum_stream_final_hex(&crc));
    var crc_c = crc32c_stream_new();
    let u4 = checksum_stream_update_bytes(&mut crc_c,
        &[49, 50, 51]);
    let u5 = checksum_stream_update(&mut crc_c, &"456789");
    show(&"crc32c", &checksum_stream_final_hex(&crc_c));
    var f32 = fnv1a32_stream_new();
    let u6 = checksum_stream_update(&mut f32, &"hello");
    show(&"fnv32", &checksum_stream_final_hex(&f32));
    var f64 = match checksum_stream_new(&"fnv1a-64") {
        Some(s) => s, None => crc32_stream_new()
    };
    let u7 = checksum_stream_update(&mut f64, &"hel");
    show(&"fnv64-mid", &checksum_stream_final_hex(&f64));
    let u8 = checksum_stream_update(&mut f64, &"lo");
    show(&"fnv64", &checksum_stream_final_hex(&f64));
    var ad = adler32_stream_new();
    let u9 = checksum_stream_update(&mut ad, &"Wiki");
    show(&"adler-mid", &checksum_stream_final_hex(&ad));
    let u10 = checksum_stream_update(&mut ad, &"pedia");
    show(&"adler", &checksum_stream_final_hex(&ad));
    show(&"checksum-bad-name", &to_string(
        match checksum_stream_new(&"sha256") {
            Some(s) => true, None => false }));
    show(&"checksum-bad-byte", &to_string(
        checksum_stream_update_bytes(&mut crc, &[256])));
    match crc32_combine(crc32(&"hello "), crc32(&"world"),
            5) {
        Some(v) => show(&"crc-combine", &to_string(v)),
        None => show(&"crc-combine", &"none")
    };
    match crc32c_combine(crc32c(&"hello "),
            crc32c(&"world!"), 6) {
        Some(v) => show(&"crc32c-combine", &to_string(v)),
        None => show(&"crc32c-combine", &"none")
    };
    match adler32_combine(adler32(&"hello "),
            adler32(&"world"), 5) {
        Some(v) => show(&"adler-combine", &to_string(v)),
        None => show(&"adler-combine", &"none")
    };
    match crc32_combine(crc32(&"abc"), crc32(&""), 0) {
        Some(v) => show(&"crc-combine-empty", &to_string(v)),
        None => show(&"crc-combine-empty", &"none")
    };
    show(&"crc32-hex", &crc32_hex(&"123456789"));
    show(&"fnv32-hex", &fnv1a_32_hex(&"hello"));
    match fnv1a_64_bytes(&[104, 101, 108, 108, 111]) {
        Some(v) => show(&"fnv64-bytes", &to_string(v)),
        None => show(&"fnv64-bytes", &"none")
    };
    return 0;
}
"""
        out = yev(td, "checksum.yev", ["hash"], body)
        check(out.get("crc-mid")
              == format(binascii.crc32(b"hello ") & 0xFFFFFFFF,
                        "08x"), "crc stream midway")
        check(out.get("crc-final")
              == format(binascii.crc32(b"hello world")
                        & 0xFFFFFFFF, "08x"),
              "crc stream final non-consuming")
        check(out.get("crc-total") == "11", "crc total")
        check(out.get("crc-name") == "crc32", "crc name")
        check(out.get("crc-clone")
              == format(binascii.crc32(b"hello world!")
                        & 0xFFFFFFFF, "08x"), "crc clone")
        check(out.get("crc-after-clone") == out.get("crc-final"),
              "crc clone independent")
        check(out.get("crc-reset") == "00000000", "crc reset")
        check(out.get("crc32c") == "e3069283", "crc32c stream")
        check(out.get("fnv32")
              == format(fnv1a(b"hello", 32), "08x"),
              "fnv1a32 stream")
        check(out.get("fnv64-mid")
              == format(fnv1a(b"hel", 64), "016x"),
              "fnv1a64 stream midway")
        check(out.get("fnv64")
              == format(fnv1a(b"hello", 64), "016x"),
              "fnv1a64 stream")
        check(out.get("adler-mid")
              == format(zlib.adler32(b"Wiki"), "08x"),
              "adler stream midway")
        check(out.get("adler")
              == format(zlib.adler32(b"Wikipedia"), "08x"),
              "adler stream")
        check(out.get("checksum-bad-name") == "false",
              "checksum bad name")
        check(out.get("checksum-bad-byte") == "false",
              "checksum bad byte")
        check(out.get("crc-combine")
              == str(binascii.crc32(b"hello world")
                     & 0xFFFFFFFF), "crc32 combine")
        check(out.get("crc32c-combine")
              == str(int.from_bytes(
                  bytes.fromhex("e3069283"), "big")
                  if False else
                  _crc32c(b"hello world!")), "crc32c combine")
        check(out.get("adler-combine")
              == str(zlib.adler32(b"hello world")),
              "adler combine")
        check(out.get("crc-combine-empty")
              == str(binascii.crc32(b"abc") & 0xFFFFFFFF),
              "crc combine empty")
        check(out.get("crc32-hex") == "cbf43926", "crc32 hex")
        check(out.get("fnv32-hex")
              == format(fnv1a(b"hello", 32), "08x"),
              "fnv32 hex")
        signed = fnv1a(b"hello", 64)
        if signed >= 1 << 63:
            signed -= 1 << 64
        check(out.get("fnv64-bytes") == str(signed),
              "fnv64 bytes")

        # ---- hash: ParallelHash clone/non-consuming, wide
        body = """
fn show(label: &String, value: &String) -> Unit {
    println(label + "=" + value);
}
fn hex_of(value: Option<String>) -> String {
    return match value {
        Some(v) => v, None => "none"
    };
}
fn digest_summary(label: &String,
        value: Option<List<Int>>) -> Unit {
    match value {
        Some(digest) => {
            match hash_digest_hex(&digest) {
                Some(text) => {
                    show(label, &(to_string(digest.len())
                        + ":" + text.slice(0, 16) + ":"
                        + text.slice(text.len() - 16,
                            text.len())));
                },
                None => show(label, &"badhex")
            };
        },
        None => show(label, &"none")
    };
}
fn main() -> Int {
    let empty: List<Int> = [];
    var par = match parallelhash128_stream_new_wide(
            8, 32, &empty) {
        Some(s) => s,
        None => { return 1; }
    };
    let p1 = parallelhash_stream_update(&mut par,
        &"hello world, ");
    show(&"par-mid", &hex_of(
        parallelhash_stream_final_hex_ext(&par, 32)));
    let p2 = parallelhash_stream_update(&mut par,
        &"parallel hash!");
    show(&"par-final", &hex_of(
        parallelhash_stream_final_hex_ext(&par, 32)));
    show(&"par-final-again", &hex_of(
        parallelhash_stream_final_hex_ext(&par, 32)));
    var par_clone = parallelhash_stream_clone(&par);
    let p3 = parallelhash_stream_update(&mut par_clone,
        &" more");
    show(&"par-clone", &hex_of(
        parallelhash_stream_final_hex_ext(&par_clone, 32)));
    show(&"par-after-clone", &hex_of(
        parallelhash_stream_final_hex_ext(&par, 32)));
    // Wide output past the old 64 MiB cap is accepted by
    // the constructor; the one-shot wide forms produce
    // past the old 1 MiB squeeze cap.
    show(&"par-wide-ctor", &to_string(
        match parallelhash128_stream_new_wide(
                8, 67108865, &empty) {
            Some(s) => true, None => false }));
    show(&"par-wide-over", &to_string(
        match parallelhash128_stream_new_wide(
                8, 268435457, &empty) {
            Some(s) => true, None => false }));
    show(&"tuple-wide-ctor", &to_string(
        match tuplehash128_stream_new_wide(67108865,
                &empty) {
            Some(s) => true, None => false }));
    digest_summary(&"shake128-wide",
        shake128_digest_wide(&hash_bytes_of_string(&"abc"),
            1048577));
    digest_summary(&"shake256-wide",
        shake256_digest_wide(&hash_bytes_of_string(&"abc"),
            1048577));
    digest_summary(&"cshake128-wide",
        cshake128_digest_wide(
            &hash_bytes_of_string(&"abc"), 1048577,
            &hash_bytes_of_string(&"N"),
            &hash_bytes_of_string(&"S")));
    digest_summary(&"tuple128-wide",
        tuplehash128_digest_wide(
            &[hash_bytes_of_string(&"hello"),
              hash_bytes_of_string(&"world")],
            1048577, &hash_bytes_of_string(&"custom")));
    digest_summary(&"kmac128-wide",
        kmac128_digest_wide(
            &hash_bytes_of_string(&"keykeykeykeykeyk"),
            &hash_bytes_of_string(&"abc"), 1048577,
            &empty));
    digest_summary(&"par128-wide",
        parallelhash128_digest_wide(
            &hash_bytes_of_string(&"hello world"), 8,
            1048577, &empty));
    // Wide squeeze in one call, and the old cap intact.
    var shake = shake128_stream_new();
    let s1 = hash_keccak_stream_update(&mut shake, &"abc");
    digest_summary(&"squeeze-wide",
        hash_keccak_stream_squeeze_wide(&mut shake, 1048577));
    var shake2 = shake128_stream_new();
    let s2 = hash_keccak_stream_update(&mut shake2, &"abc");
    digest_summary(&"squeeze-old-cap",
        hash_keccak_stream_squeeze(&mut shake2, 1048577));
    digest_summary(&"squeeze-wide-over",
        hash_keccak_stream_squeeze_wide(&mut shake,
            16777217));
    var xof = match hash_xof_stream_new(&"shake128", &"abc") {
        Some(s) => s,
        None => { return 1; }
    };
    digest_summary(&"xof-squeeze-wide",
        hash_xof_stream_squeeze_wide(&mut xof, 1048577));
    // SipHash wide rounds.
    var key: List<Int> = [];
    var i = 0;
    while i < 16 {
        key.push(i);
        i = i + 1;
    }
    show(&"sip-17-33", &hex_of(siphash_hex_wide(
        &hash_bytes_to_string(&key), &"hello world",
        17, 33)));
    show(&"sip-64-64", &hex_of(siphash_hex_wide(
        &hash_bytes_to_string(&key), &"hello world",
        64, 64)));
    show(&"sip-1024-1", &hex_of(siphash_hex_wide(
        &hash_bytes_to_string(&key), &"abc", 1024, 1)));
    show(&"sip128-17-33", &hex_of(siphash128_hex_wide(
        &hash_bytes_to_string(&key), &"hello world",
        17, 33)));
    show(&"sip-wide-over", &to_string(
        match siphash_stream_new_wide(&key, 1025, 4) {
            Some(s) => true, None => false }));
    show(&"sip-old-cap", &to_string(
        match siphash_stream_new(&key, 17, 4) {
            Some(s) => true, None => false }));
    var sip_stream = match siphash_stream_new_wide(
            &key, 17, 33) {
        Some(s) => s,
        None => { return 1; }
    };
    let w1 = siphash_stream_update(&mut sip_stream,
        &"hello ");
    show(&"sip-stream-mid",
        &siphash_stream_final_hex(&sip_stream));
    let w2 = siphash_stream_update(&mut sip_stream,
        &"world");
    show(&"sip-stream-final",
        &siphash_stream_final_hex(&sip_stream));
    return 0;
}
"""
        out = yev(td, "hashwide.yev", ["hash"], body)
        check(out.get("par-mid") == parallelhash(
            b"hello world, ", 8, 32, b"", 168).hex(),
            "parallel non-consuming midway")
        full = b"hello world, parallel hash!"
        check(out.get("par-final") == parallelhash(
            full, 8, 32, b"", 168).hex(),
            "parallel final after midway")
        check(out.get("par-final-again") == out.get("par-final"),
              "parallel final repeatable")
        check(out.get("par-clone") == parallelhash(
            full + b" more", 8, 32, b"", 168).hex(),
            "parallel clone")
        check(out.get("par-after-clone") == out.get("par-final"),
              "parallel clone independent")
        check(out.get("par-wide-ctor") == "true",
              "parallel wide output ctor")
        check(out.get("par-wide-over") == "false",
              "parallel wide cap enforced")
        check(out.get("tuple-wide-ctor") == "true",
              "tuplehash wide output ctor")

        def summary(data):
            text = data.hex()
            return f"{len(data)}:{text[:16]}:{text[-16:]}"

        check(out.get("shake128-wide") == summary(
            hashlib.shake_128(b"abc").digest(1048577)),
            "shake128 wide output")
        check(out.get("shake256-wide") == summary(
            hashlib.shake_256(b"abc").digest(1048577)),
            "shake256 wide output")
        check(out.get("cshake128-wide") == summary(
            cshake(b"abc", 1048577, b"N", b"S", 168)),
            "cshake128 wide output")
        check(out.get("tuple128-wide") == summary(
            tuplehash([b"hello", b"world"], 1048577,
                      b"custom", 168)),
            "tuplehash128 wide output")
        check(out.get("kmac128-wide") == summary(cshake(
            bytepad(encode_string(b"keykeykeykeykeyk"), 168)
            + b"abc" + right_encode(1048577 * 8),
            1048577, b"KMAC", b"", 168)),
            "kmac128 wide output")
        check(out.get("par128-wide") == summary(
            parallelhash(b"hello world", 8, 1048577, b"",
                         168)),
            "parallel128 wide output")
        check(out.get("squeeze-wide") == summary(
            hashlib.shake_128(b"abc").digest(1048577)),
            "keccak squeeze wide one call")
        check(out.get("squeeze-old-cap") == "none",
              "old squeeze cap unchanged")
        check(out.get("squeeze-wide-over") == "none",
              "wide squeeze cap enforced")
        check(out.get("xof-squeeze-wide") == summary(
            hashlib.shake_128(b"abc").digest(1048577)),
            "xof squeeze wide one call")
        key = bytes(range(16))
        check(out.get("sip-17-33")
              == siphash(key, b"hello world", 17, 33).hex(),
              "siphash 17-33")
        check(out.get("sip-64-64")
              == siphash(key, b"hello world", 64, 64).hex(),
              "siphash 64-64")
        check(out.get("sip-1024-1")
              == siphash(key, b"abc", 1024, 1).hex(),
              "siphash 1024-1")
        check(out.get("sip128-17-33")
              == siphash(key, b"hello world", 17, 33,
                         words=2).hex(),
              "siphash128 17-33")
        check(out.get("sip-wide-over") == "false",
              "siphash wide cap enforced")
        check(out.get("sip-old-cap") == "false",
              "siphash old round cap unchanged")
        check(out.get("sip-stream-mid")
              == siphash(key, b"hello ", 17, 33).hex(),
              "siphash wide stream midway")
        check(out.get("sip-stream-final")
              == siphash(key, b"hello world", 17, 33).hex(),
              "siphash wide stream final")

    print(f"closure24-d: {CHECKS} checks passed")
    return 0


def _crc32c(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


if __name__ == "__main__":
    sys.exit(main())
