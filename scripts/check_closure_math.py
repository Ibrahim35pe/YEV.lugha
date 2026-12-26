#!/usr/bin/env python3
"""Closure pass for yev.math (spec ch20.4 + ch20 general rule).

Enumerates EVERY catalogued requirement of ch20.4 (27 functions)
plus the ch20 general requirement (each std function states its
effect, errors, approximate cost and permission requirements),
verifies each against an independent Python `math` reference with
edge cases (signed zeros, NaN, infinities, subnormals, Int
extremes, domain errors), and runs an outside-developer trial
that uses only the catalogued API surface.

YEV has no overloading and ch20 signatures are preliminary, so the
catalogued names map to: plain name = Int form, `*_float` = Float
form, `math_is_finite`/`math_is_nan` for isFinite/isNaN, and
`random()` / `random_int(min, max)` for random/randomInt.
"""
import math
import os
import random as pyrandom
import re
import struct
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
INT_MIN = -9223372036854775808
INT_MAX = 9223372036854775807

# ch20.4 catalogue: (catalogued name, YEV functions that realise it)
CATALOGUE = [
    ("abs", ["abs", "abs_float"]),
    ("min", ["min", "min_float"]),
    ("max", ["max", "max_float"]),
    ("clamp", ["clamp", "clamp_float"]),
    ("sign", ["sign_int", "sign_float"]),
    ("floor", ["floor_float"]),
    ("ceil", ["ceil_float"]),
    ("round", ["round_float"]),
    ("trunc", ["trunc_float"]),
    ("sqrt", ["sqrt_float"]),
    ("pow", ["pow", "pow_float", "powf_float"]),
    ("exp", ["exp_float"]),
    ("ln", ["ln_float"]),
    ("log10", ["log10_float"]),
    ("sin", ["sin_float"]),
    ("cos", ["cos_float"]),
    ("tan", ["tan_float"]),
    ("asin", ["asin_float"]),
    ("acos", ["acos_float"]),
    ("atan2", ["atan2_float"]),
    ("radians", ["radians_float"]),
    ("degrees", ["degrees_float"]),
    ("lerp", ["lerp_float"]),
    ("random", ["random"]),
    ("randomInt", ["random_int"]),
    ("isFinite", ["math_is_finite"]),
    ("isNaN", ["math_is_nan"]),
]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def fail(msg):
    print("REF MISMATCH", msg)
    sys.exit(1)


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        fail(f"{name}: yev={got!r} reference={want!r}")


def exact_float_bits(name, got_text, want):
    """Bit-exact, so -0.0 != 0.0 and NaN matches NaN."""
    REF_COUNT[0] += 1
    got = float(got_text.replace("Infinity", "inf"))
    if math.isnan(want):
        if not math.isnan(got):
            fail(f"{name}: yev={got!r} reference=nan")
        return
    if struct.pack("<d", got) != struct.pack("<d", want):
        fail(f"{name}: yev={got!r} reference={want!r}")


def ulp_diff(a, b):
    if math.isnan(a) and math.isnan(b):
        return 0
    if a == b:
        return 0
    if math.isinf(a) or math.isinf(b):
        return 10 ** 9
    ia = struct.unpack("<q", struct.pack("<d", a))[0]
    ib = struct.unpack("<q", struct.pack("<d", b))[0]
    if ia < 0:
        ia = -(ia & 0x7FFFFFFFFFFFFFFF)
    if ib < 0:
        ib = -(ib & 0x7FFFFFFFFFFFFFFF)
    return abs(ia - ib)


MAX_ULP = [0]


def close_float(name, got_text, want, max_ulp):
    REF_COUNT[0] += 1
    got = float(got_text.replace("Infinity", "inf"))
    d = ulp_diff(got, want)
    MAX_ULP[0] = max(MAX_ULP[0], d if d < 10 ** 9 else 0)
    if d > max_ulp:
        fail(f"{name}: yev={got!r} reference={want!r} "
             f"ulp={d} allowed={max_ulp}")


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def yev_float(x):
    if math.isnan(x):
        return "(0.0 / 0.0)"
    if math.isinf(x):
        return "(1.0 / 0.0)" if x > 0 else "(0.0 - 1.0 / 0.0)"
    if x == 0.0 and math.copysign(1.0, x) < 0:
        return "((0.0 - 1.0) * 0.0)"
    return repr(x)


def yev_int(n):
    if n == INT_MIN:
        return "(0 - 9223372036854775807 - 1)"
    if n < 0:
        return f"(0 - {-n})"
    return str(n)


def saturate(n):
    return max(INT_MIN, min(INT_MAX, n))


def build_program():
    p = [f'import "{ROOT}/std/math.yev";',
         f'import "{ROOT}/std/random.yev";',
         f'import "{ROOT}/std/text.yev";']
    p.append("""
struct Checks { passed: Int, failed: Int }
fn check(c: &mut Checks, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else { c.failed = c.failed + 1; println("FAIL: " + name); }
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn ref_int(name: &String, value: Int) -> Unit {
    print("REF " + name + "=");
    println(value);
}
fn ref_float(name: &String, value: Float) -> Unit {
    ref(name, &float_to_string_exact(value));
}
fn ref_bool(name: &String, value: Bool) -> Unit {
    if value { ref_int(name, 1); } else { ref_int(name, 0); }
}
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
    let nan = 0.0 / 0.0;
    let inf = 1.0 / 0.0;
""")
    int_cases = []    # (name, expr, want)
    exact_cases = []  # (name, expr, want float) bit-exact
    close_cases = []  # (name, expr, want float, max_ulp)
    bool_cases = []   # (name, expr, want bool)

    # ---- Int forms: abs/min/max/clamp/sign/pow ----
    for x in [0, 1, -1, 42, -42, INT_MAX, INT_MIN, INT_MIN + 1]:
        int_cases.append((f"abs({x})", f"abs({yev_int(x)})",
                          saturate(abs(x))))
        int_cases.append((f"sign({x})", f"sign_int({yev_int(x)})",
                          (x > 0) - (x < 0)))
    for a, b in [(1, 2), (2, 1), (-5, -9), (0, 0), (INT_MIN, INT_MAX),
                 (INT_MAX, INT_MIN)]:
        int_cases.append((f"min({a},{b})",
                          f"min({yev_int(a)}, {yev_int(b)})", min(a, b)))
        int_cases.append((f"max({a},{b})",
                          f"max({yev_int(a)}, {yev_int(b)})", max(a, b)))
    for x, lo, hi in [(5, 0, 10), (-5, 0, 10), (15, 0, 10),
                      (5, 10, 0), (0, 0, 0), (INT_MIN, -10, 10),
                      (INT_MAX, INT_MIN, INT_MAX)]:
        low, high = min(lo, hi), max(lo, hi)  # inverted swapped
        int_cases.append((f"clamp({x},{lo},{hi})",
                          f"clamp({yev_int(x)}, {yev_int(lo)}, "
                          f"{yev_int(hi)})",
                          max(low, min(x, high))))
    for base, exp in [(2, 10), (2, 62), (2, 63), (-2, 63), (-2, 64),
                      (0, 0), (0, 5), (5, 0), (1, -100), (-1, -3),
                      (-1, -4), (2, -1), (0, -1), (10, 18), (10, 19),
                      (INT_MIN, 1), (INT_MIN, 2), (3, INT_MAX)]:
        if exp < 0:
            want = {1: 1}.get(base, (-1 if exp % 2 else 1)
                               if base == -1 else 0)
        else:
            want = saturate(base ** exp) if exp < 10000 else \
                (INT_MAX if base > 1 else INT_MIN if base < -1
                 and exp % 2 else INT_MAX)
        int_cases.append((f"pow({base},{exp})",
                          f"pow({yev_int(base)}, {yev_int(exp)})", want))

    # ---- Float exact forms ----
    nz = -0.0
    for x in [0.0, nz, 1.5, -1.5, -42.25, 1e300, -1e300,
              float("inf"), float("-inf"), float("nan"), 5e-324]:
        exact_cases.append((f"abs_float({x})",
                            f"abs_float({yev_float(x)})",
                            abs(x) if not math.isnan(x) else x))
        exact_cases.append((f"sign_float({x})",
                            f"sign_float({yev_float(x)})",
                            x if math.isnan(x) or x == 0
                            else math.copysign(1.0, x)))
    for a, b in [(1.5, 2.5), (2.5, 1.5), (nz, 0.0), (0.0, nz),
                 (nz, nz), (float("inf"), 1.0), (1.0, float("-inf")),
                 (float("nan"), 1.0), (1.0, float("nan"))]:
        exact_cases.append((f"min_float({a},{b})",
                            f"min_float({yev_float(a)}, {yev_float(b)})",
                            float("nan") if math.isnan(a) or math.isnan(b)
                            else nz if a == b == 0 and
                            (math.copysign(1, a) < 0 or
                             math.copysign(1, b) < 0) else min(a, b)))
        exact_cases.append((f"max_float({a},{b})",
                            f"max_float({yev_float(a)}, {yev_float(b)})",
                            float("nan") if math.isnan(a) or math.isnan(b)
                            else 0.0 if a == b == 0 and
                            not (math.copysign(1, a) < 0 and
                                 math.copysign(1, b) < 0) else max(a, b)))
    for x, lo, hi in [(5.0, 0.0, 10.0), (-5.0, 0.0, 10.0),
                      (5.0, 10.0, 0.0), (nz, 0.0, 1.0),
                      (5.0, float("-inf"), float("inf")),
                      (float("inf"), 0.0, 10.0),
                      (float("nan"), 0.0, 1.0), (5.0, float("nan"), 1.0)]:
        low, high = min(lo, hi), max(lo, hi)
        want = float("nan") if any(math.isnan(v) for v in (x, lo, hi)) \
            else max(low, min(x, high)) if x != 0 else x
        exact_cases.append((f"clamp_float({x},{lo},{hi})",
                            f"clamp_float({yev_float(x)}, "
                            f"{yev_float(lo)}, {yev_float(hi)})", want))
    # floor/ceil/trunc/round: exact vs Python (float result)
    round_xs = [0.0, nz, 0.4, -0.4, 0.5, -0.5, 1.5, 2.5, 3.5, -1.5,
                -2.5, 123456.789, -123456.789, 4503599627370496.0,
                1e300, -1e300, float("inf"), float("-inf"),
                float("nan"), 5e-324, -5e-324, 9223372036854775808.0]
    for x in round_xs:
        for fname, pyfn in [("floor_float", math.floor),
                            ("ceil_float", math.ceil),
                            ("trunc_float", math.trunc)]:
            if math.isfinite(x):
                want = float(pyfn(x)) if abs(x) < 1e308 else x
                if want == 0 and x < 0 or (x == 0 and
                                           math.copysign(1, x) < 0):
                    want = nz if fname != "ceil_float" or x == nz \
                        or x > -1 else want
                    if fname == "floor_float" and x < 0 and x != nz:
                        want = float(pyfn(x))
            else:
                want = x
            exact_cases.append((f"{fname}({x})",
                                f"{fname}({yev_float(x)})", want))
        if math.isfinite(x) and abs(x) < 4503599627370496.0:
            want = float(round(x))  # Python round: half to even
            if want == 0 and math.copysign(1.0, x) < 0:
                want = nz
        else:
            want = x
        exact_cases.append((f"round_float({x})",
                            f"round_float({yev_float(x)})", want))
    # lerp: exact endpoint/opposite-sign cases + close general
    for a, b, t, want in [(3.0, 7.0, 0.0, 3.0), (3.0, 7.0, 1.0, 7.0),
                          (3.0, float("inf"), 0.0, 3.0),
                          (float("inf"), 7.0, 1.0, 7.0),
                          (1e308, -1e308, 0.5, 0.0),
                          (-1e308, 1e308, 0.5, 0.0),
                          (float("inf"), float("inf"), 0.5,
                           float("inf")),
                          (2.0, 4.0, 0.25, 2.5), (2.0, 4.0, 2.0, 6.0),
                          (2.0, 4.0, -1.0, 0.0)]:
        exact_cases.append((f"lerp({a},{b},{t})",
                            f"lerp_float({yev_float(a)}, "
                            f"{yev_float(b)}, {yev_float(t)})", want))
    exact_cases.append(("lerp nan t",
                        "lerp_float(3.0, 7.0, nan)", float("nan")))
    # isFinite / isNaN
    for x in [0.0, nz, 1.5, float("inf"), float("-inf"),
              float("nan"), 5e-324, 1.7976931348623157e308]:
        bool_cases.append((f"isFinite({x})",
                           f"math_is_finite({yev_float(x)})",
                           math.isfinite(x)))
        bool_cases.append((f"isNaN({x})",
                           f"math_is_nan({yev_float(x)})",
                           math.isnan(x)))

    # ---- Float transcendentals: seeded sweep vs Python ----
    rng = pyrandom.Random(20261225)
    sweep = [0.0, nz, 0.1, 0.5, 1.0, 1.5, 2.0, 3.7, 10.0, 100.0]
    sweep += [rng.uniform(-20, 20) for _ in range(30)]
    sweep += [rng.uniform(-1, 1) for _ in range(20)]
    pos = [x for x in sweep if x > 0] + [5e-324, 1e-300, 1e300,
                                         0.9999999999999999]
    unary = [
        ("sqrt_float", math.sqrt, pos, 2),
        ("exp_float", math.exp,
         [x for x in sweep if x < 100] + [709.0, 709.782712893384,
                                          -740.0, -744.0, -745.0,
                                          -746.0, float("inf"),
                                          float("-inf"), float("nan")], 4),
        ("ln_float", math.log, pos + [1.0, float("inf")], 4),
        ("log10_float", math.log10, pos + [1000.0, float("inf")], 4),
        ("sin_float", math.sin, sweep + [1e6, 1e12, 1e15, 1e16], 8),
        ("cos_float", math.cos, sweep + [1e6, 1e12, 1e15, 1e16], 8),
        ("tan_float", math.tan,
         [x for x in sweep if abs(x) < 1.4] + [1.5707963267948966], 16),
        ("asin_float", math.asin,
         [x for x in sweep if -1 <= x <= 1] + [1.0, -1.0], 4),
        ("acos_float", math.acos,
         [x for x in sweep if -1 <= x <= 1] + [1.0, -1.0], 4),
        ("radians_float", math.radians, sweep + [180.0, 360.0], 2),
        ("degrees_float", math.degrees, sweep + [math.pi], 2),
    ]
    for fname, pyfn, xs, ulp in unary:
        for x in xs:
            try:
                want = pyfn(x)
            except (ValueError, OverflowError):
                want = float("nan") if fname != "exp_float" \
                    else float("inf")
            close_cases.append((f"{fname}({x})",
                                f"{fname}({yev_float(x)})", want, ulp))
    # domain errors -> NaN / -inf, never abort
    for expr, want in [("sqrt_float(0.0 - 1.0)", float("nan")),
                       ("ln_float(0.0)", float("-inf")),
                       ("ln_float(0.0 - 1.0)", float("nan")),
                       ("log10_float(0.0)", float("-inf")),
                       ("log10_float(0.0 - 5.0)", float("nan")),
                       ("asin_float(2.0)", float("nan")),
                       ("acos_float(0.0 - 2.0)", float("nan")),
                       ("sin_float(inf)", float("nan")),
                       ("cos_float(inf)", float("nan")),
                       ("tan_float(inf)", float("nan")),
                       ("exp_float(1000.0)", float("inf"))]:
        exact_cases.append((expr, expr, want))
    # atan2 quadrants incl. signed zeros and infinities
    for y, x in [(1.0, 1.0), (1.0, -1.0), (-1.0, -1.0), (-1.0, 1.0),
                 (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (nz, 1.0),
                 (0.0, -1.0), (nz, -1.0), (0.0, 0.0), (nz, nz),
                 (float("inf"), float("inf")),
                 (float("inf"), float("-inf")),
                 (float("-inf"), float("inf")),
                 (1.0, float("inf")), (1.0, float("-inf")),
                 (float("inf"), 1.0), (float("nan"), 1.0)]:
        close_cases.append((f"atan2({y},{x})",
                            f"atan2_float({yev_float(y)}, "
                            f"{yev_float(x)})", math.atan2(y, x), 4))
    # pow: Float^Int exact-ish and Float^Float vs math.pow
    for base, exp in [(2.0, 10), (2.0, -2), (-2.0, 3), (0.0, 0),
                      (0.0, -1), (nz, -1), (nz, -2), (1.5, 100),
                      (10.0, 308), (10.0, 309)]:
        try:
            want = math.pow(base, exp)
        except (ValueError, OverflowError):
            want = float("inf") if base == 0 else float("inf")
            if base == 0 and math.copysign(1.0, base) < 0 and exp == -1:
                want = float("-inf")
        close_cases.append((f"pow_float({base},{exp})",
                            f"pow_float({yev_float(base)}, "
                            f"{yev_int(exp)})", want, 4))
    for x, y in [(9.0, 0.5), (2.0, 0.5), (2.0, 1024.0), (10.0, 400.0),
                 (0.5, 1e9), (-8.0, 1.0 / 3.0), (0.0, -1.0),
                 (nz, -3.0), (1.0, float("nan")), (float("nan"), 0.0),
                 (2.0, -1074.0), (10.0, -320.0), (1e308, 2.0),
                 (5.0, 3.0), (-2.0, 3.0), (-2.0, 4.0)]:
        try:
            want = math.pow(x, y)
        except (ValueError, OverflowError):
            want = float("nan")
            if x == 0.0 and y < 0:
                want = float("inf")
            if x == 0 and math.copysign(1.0, x) < 0 and y == -3.0:
                want = float("-inf")
            if y > 0 and x > 1:
                want = float("inf")
        close_cases.append((f"powf({x},{y})",
                            f"powf_float({yev_float(x)}, "
                            f"{yev_float(y)})", want, 32))
    # lerp general accuracy
    for _ in range(20):
        a, b, t = (rng.uniform(-100, 100), rng.uniform(-100, 100),
                   rng.uniform(-0.5, 1.5))
        close_cases.append((f"lerp({a},{b},{t})",
                            f"lerp_float({yev_float(a)}, "
                            f"{yev_float(b)}, {yev_float(t)})",
                            a + (b - a) * t, 4))

    for i, (name, expr, want) in enumerate(int_cases):
        p.append(f'    ref_int(&"i_{i}", {expr});')
    for i, (name, expr, want) in enumerate(exact_cases):
        p.append(f'    ref_float(&"e_{i}", {expr});')
    for i, (name, expr, want, ulp) in enumerate(close_cases):
        p.append(f'    ref_float(&"f_{i}", {expr});')
    for i, (name, expr, want) in enumerate(bool_cases):
        p.append(f'    ref_bool(&"b_{i}", {expr});')

    # ---- random() / random_int(): range, endpoints, spread ----
    p.append("""
    var seen_lo = false;
    var seen_hi = false;
    var sum = 0.0;
    var distinct = 0;
    var prev = 0.0 - 1.0;
    var i = 0;
    while i < 2000 {
        let v = random();
        check(&mut c, &"random in [0,1)", v >= 0.0 && v < 1.0);
        sum = sum + v;
        if v != prev { distinct = distinct + 1; }
        prev = v;
        i = i + 1;
    }
    check(&mut c, &"random mean", sum / 2000.0 > 0.4
        && sum / 2000.0 < 0.6);
    check(&mut c, &"random distinct", distinct > 1990);
    var counts: List<Int> = [0, 0, 0, 0, 0, 0];
    i = 0;
    while i < 6000 {
        match random_int(1, 6) {
            Some(v) => {
                check(&mut c, &"random_int die range",
                    v >= 1 && v <= 6);
                counts[v - 1] = counts[v - 1] + 1;
                if v == 1 { seen_lo = true; }
                if v == 6 { seen_hi = true; }
            },
            None => { check(&mut c, &"random_int die some", false); }
        };
        i = i + 1;
    }
    check(&mut c, &"random_int endpoints reachable",
        seen_lo && seen_hi);
    i = 0;
    while i < 6 {
        check(&mut c, &"random_int die spread",
            counts[i] > 700 && counts[i] < 1300);
        i = i + 1;
    }
    match random_int(5, 5) {
        Some(v) => check(&mut c, &"random_int single", v == 5),
        None => check(&mut c, &"random_int single some", false)
    };
    match random_int(10, 1) {
        Some(v) => check(&mut c, &"random_int inverted swapped",
            v >= 1 && v <= 10),
        None => check(&mut c, &"random_int inverted some", false)
    };
    match random_int(0 - 9223372036854775807 - 1,
                     9223372036854775807) {
        Some(v) => check(&mut c, &"random_int full range", true),
        None => check(&mut c, &"random_int full range some", false)
    };
    match random_int(9223372036854775807 - 2,
                     9223372036854775807) {
        Some(v) => check(&mut c, &"random_int near max",
            v >= 9223372036854775807 - 2),
        None => check(&mut c, &"random_int near max some", false)
    };
    // Seeded generator (std/random): deterministic per seed.
    var r1 = rng_new(42);
    var r2 = rng_new(42);
    i = 0;
    while i < 100 {
        check(&mut c, &"rng deterministic",
            rng_next_u64(&mut r1) == rng_next_u64(&mut r2));
        i = i + 1;
    }
    var r3 = rng_new(7);
    i = 0;
    while i < 1000 {
        let f = rng_float01(&mut r3);
        check(&mut c, &"rng_float01 range", f >= 0.0 && f < 1.0);
        let n = rng_range(&mut r3, 0 - 5, 5);
        check(&mut c, &"rng_range bounds", n >= 0 - 5 && n < 5);
        i = i + 1;
    }
    print("CHECKS passed=");
    print(c.passed);
    print(" failed=");
    println(c.failed);
    if c.failed == 0 { println("CLOSURE MATH TEST PASSED"); }
    return c.failed;
}
""")
    return "\n".join(p), int_cases, exact_cases, close_cases, bool_cases


TRIAL = """
import "{root}/std/math.yev";
// Outside-developer trial: only the catalogued ch20.4 surface
// (Int plain names, *_float forms, random/random_int,
// math_is_finite/math_is_nan). A projectile + pricing widget.
fn main() -> Int {
    let angle = radians_float(30.0);
    let vx = 20.0 * cos_float(angle);
    let vy = 20.0 * sin_float(angle);
    let flight = 2.0 * vy / 9.8;
    let range_m = vx * flight;
    let height = pow_float(vy, 2) / (2.0 * 9.8);
    let back = degrees_float(atan2_float(vy, vx));
    let check_sin = asin_float(sin_float(angle));
    let check_cos = acos_float(cos_float(angle));
    let slope = tan_float(angle);
    let root = sqrt_float(144.0);
    let growth = exp_float(ln_float(2.0));
    let digits = floor_float(log10_float(98765.0)) + 1.0;
    let price = clamp_float(lerp_float(10.0, 20.0, 0.25), 0.0, 15.0);
    let rounded = round_float(2.5) + round_float(3.5);
    let parts = trunc_float(7.9) + ceil_float(7.1);
    let spread = max_float(3.0, 9.0) - min_float(3.0, 9.0)
        + abs_float(0.0 - 4.0) + sign_float(0.0 - 8.0);
    let int_part = abs(0 - 5) + min(3, 9) + max(3, 9)
        + clamp(99, 0, 10) + sign_int(0 - 2) + pow(2, 5);
    print("range="); println(range_m);
    print("height="); println(height);
    print("angle_back="); println(back);
    print("asin_sin="); println(check_sin);
    print("acos_cos="); println(check_cos);
    print("tan30="); println(slope);
    print("root="); println(root);
    print("growth="); println(growth);
    print("digits="); println(digits);
    print("price="); println(price);
    print("rounded="); println(rounded);
    print("parts="); println(parts);
    print("spread="); println(spread);
    print("int_part="); println(int_part);
    let roll_ok = match random_int(1, 6) {
        Some(v) => v >= 1 && v <= 6,
        None => false
    };
    let unit = random();
    print("random_ok=");
    println(roll_ok && unit >= 0.0 && unit < 1.0
        && math_is_finite(unit) && !math_is_nan(unit));
    return 0;
}
"""


def main():
    # Source audit: every catalogued function exists in std/math.yev
    src = (ROOT / "std" / "math.yev").read_text(encoding="utf-8")
    defined = set(re.findall(r"^fn ([a-zA-Z0-9_]+)\(", src, re.M))
    for catalogued, yev_names in CATALOGUE:
        for name in yev_names:
            REF_COUNT[0] += 1
            if name not in defined:
                fail(f"catalogued {catalogued}: fn {name} missing "
                     f"from std/math.yev")
    # ch20 general: closure doc tabulates effect/errors/cost/
    # permissions for every catalogued function.
    doc = (ROOT / "docs" / "closure-math.md").read_text(
        encoding="utf-8")
    for word in ["Effect", "Errors", "Cost", "Permissions"]:
        REF_COUNT[0] += 1
        if word not in doc:
            fail(f"docs/closure-math.md lacks {word} column")
    for catalogued, _ in CATALOGUE:
        REF_COUNT[0] += 1
        if f"`{catalogued}`" not in doc:
            fail(f"docs/closure-math.md lacks row for {catalogued}")

    program, int_cases, exact_cases, close_cases, bool_cases = \
        build_program()
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "probe.yev"
        exe = Path(td) / "probe"
        src_path.write_text(program, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
    if "CLOSURE MATH TEST PASSED" not in out:
        print(out[-4000:])
        sys.exit(1)
    refs = parse_refs(out)
    for i, (name, expr, want) in enumerate(int_cases):
        exact(f"int {name}", int(refs[f"i_{i}"]), want)
    for i, (name, expr, want) in enumerate(exact_cases):
        exact_float_bits(f"exact {name}", refs[f"e_{i}"], want)
    for i, (name, expr, want, ulp) in enumerate(close_cases):
        close_float(f"float {name}", refs[f"f_{i}"], want, ulp)
    for i, (name, expr, want) in enumerate(bool_cases):
        exact(f"bool {name}", int(refs[f"b_{i}"]), 1 if want else 0)

    # Outside-developer trial, catalogued API only.
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "trial.yev"
        exe = Path(td) / "trial"
        src_path.write_text(TRIAL.replace("{root}", str(ROOT)), encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)],
            cwd=ROOT)
        trial_out = run([str(exe)], cwd=ROOT)
    got = {}
    for line in trial_out.split("\n"):
        if "=" in line:
            k, _, v = line.partition("=")
            got[k] = v
    vx = 20 * math.cos(math.radians(30))
    vy = 20 * math.sin(math.radians(30))
    want_trial = {
        "range": vx * 2 * vy / 9.8,
        "height": vy ** 2 / (2 * 9.8),
        "angle_back": 30.0,
        "asin_sin": math.radians(30),
        "acos_cos": math.radians(30),
        "tan30": math.tan(math.radians(30)),
        "root": 12.0, "growth": 2.0, "digits": 5.0, "price": 12.5,
        "rounded": 6.0, "parts": 15.0, "spread": 9.0,
    }
    for key, want in want_trial.items():
        REF_COUNT[0] += 1
        if abs(float(got[key]) - want) > 5e-6 * max(1.0, abs(want)):  # println display precision
            fail(f"trial {key}: yev={got[key]} reference={want}")
    exact("trial int_part", int(got["int_part"]), 5 + 3 + 9 + 10 - 1 + 32)
    exact("trial random_ok", got["random_ok"], "true")

    print(f"check_closure_math PASSED ({REF_COUNT[0]} REF comparisons, "
          f"{len(CATALOGUE)} catalogued requirements, "
          f"max ulp observed {MAX_ULP[0]})")


if __name__ == "__main__":
    main()
