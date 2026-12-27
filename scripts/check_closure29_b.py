#!/usr/bin/env python3
"""Closure batch 29 track B checks (stage 9 decimal
Ziv exact boundary, docs/closure28-c.md item 12).

The signal/wide transcendental context operations
(exp/ln/log10/power) and the older context surface
now answer through a Ziv loop over rigorous interval
arithmetic: both interval endpoints must finalise to
the same context form with the same signals, and an
exactly rational power on a rounding boundary is
detected and finalised exactly. Every case below is
compared, value and flags, against Python's decimal
(libmpdec, correctly rounded); the near-boundary
arguments are constructed with mpmath at 140 digits
so the true value sits a known 10^-80 above or below
a precision-2 halfway point. Sequential; scratch
under target/check-tmp. No new std units (118).
"""
import os
import shutil
import subprocess
import sys
from decimal import (Context, Decimal, ROUND_05UP,
                     ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR,
                     ROUND_HALF_DOWN, ROUND_HALF_EVEN,
                     ROUND_HALF_UP, ROUND_UP)
from pathlib import Path

sys.set_int_max_str_digits(100000)
ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target/release/yevc"
TMP = ROOT / "target/check-tmp/closure29_b"
CHECKS = []

MODES = [
    ("DECIMAL_ROUND_HALF_EVEN", ROUND_HALF_EVEN),
    ("DECIMAL_ROUND_HALF_UP", ROUND_HALF_UP),
    ("DECIMAL_ROUND_HALF_DOWN", ROUND_HALF_DOWN),
    ("DECIMAL_ROUND_DOWN", ROUND_DOWN),
    ("DECIMAL_ROUND_UP", ROUND_UP),
    ("DECIMAL_ROUND_FLOOR", ROUND_FLOOR),
    ("DECIMAL_ROUND_CEILING", ROUND_CEILING),
    ("DECIMAL_ROUND_05UP", ROUND_05UP),
]
FLAG_ORDER = ["InvalidOperation", "FloatOperation",
              "DivisionByZero", "Overflow", "Underflow",
              "Subnormal", "Inexact", "Rounded", "Clamped"]


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def run(args, timeout=600):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP / "tmp")
    proc = subprocess.run([str(YEVC)] + args, cwd=TMP,
                          capture_output=True, text=True,
                          env=env, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


# Cases: (label, op, a, b, precision, mode_index,
#         emin, emax, clamp). op in exp/ln/log10/power
# (signal surface) or ctx_exp/ctx_ln/ctx_log10/
# ctx_power (older context surface, value only).
CASES = []


def add(label, op, a, b=None, prec=28, mode=0,
        emin=-999999, emax=999999, clamp=False):
    CASES.append((label, op, a, b, prec, mode,
                  emin, emax, clamp))


def build_cases():
    # General grid vs libmpdec.
    for prec in (1, 2, 5, 28, 50):
        add(f"exp1-p{prec}", "exp", "1", prec=prec)
        add(f"exp-neg-p{prec}", "exp", "-3.7", prec=prec)
        add(f"ln2-p{prec}", "ln", "2", prec=prec)
        add(f"ln-small-p{prec}", "ln", "0.00123", prec=prec)
        add(f"log10-2-p{prec}", "log10", "2", prec=prec)
        add(f"pow-sqrt2-p{prec}", "power", "2", "0.5",
            prec=prec)
        add(f"pow-frac-p{prec}", "power", "123.456",
            "-2.75", prec=prec)
    add("exp1-p200", "exp", "1", prec=200)
    add("ln2-p200", "ln", "2", prec=200)
    add("pow-p200", "power", "2", "0.5", prec=200)
    # exp/ln/log10 round to nearest whatever the
    # context mode (Python); power uses the mode.
    for mi, (mname, _) in enumerate(MODES):
        add(f"exp-mode{mi}", "exp", "1", prec=5, mode=mi)
        add(f"ln-mode{mi}", "ln", "2", prec=5, mode=mi)
        add(f"pow-mode{mi}", "power", "2", "0.5",
            prec=5, mode=mi)
    # Exact rational boundary powers, every mode:
    # 1.1025**0.5 = 1.05 (halfway at precision 2),
    # 6.25**0.5 = 2.5 (halfway at precision 1),
    # 1.3225**0.5 = 1.15, 0.25**-0.5 = 2,
    # 32**0.2 = 2, 1024**0.1 = 2, 4**0.5 = 2.
    for mi in range(len(MODES)):
        add(f"boundary-105-m{mi}", "power", "1.1025",
            "0.5", prec=2, mode=mi)
        add(f"boundary-25-m{mi}", "power", "6.25",
            "0.5", prec=1, mode=mi)
        add(f"boundary-115-m{mi}", "power", "1.3225",
            "0.5", prec=2, mode=mi)
    add("exact-neg-exp", "power", "0.25", "-0.5", prec=5)
    add("exact-32", "power", "32", "0.2", prec=5)
    add("exact-1024", "power", "1024", "0.1", prec=5)
    add("exact-4", "power", "4", "0.5", prec=10)
    add("exact-105-p10", "power", "1.1025", "0.5", prec=10)
    # Boundary value padded with 30000 zeros: the
    # coefficient cap applies after zero-stripping.
    add("boundary-padded", "power",
        "1.1025" + "0" * 30000, "0.5", prec=2)
    # Large exact boundary: (10^3000 + 5)^2 ** 0.5 is
    # halfway at precision 3000 (coefficient of the
    # base has 6001 digits, past the old 5000 cap).
    big_x = str((10 ** 3000 + 5) ** 2)
    add("boundary-big-he", "power", big_x, "0.5",
        prec=3000, mode=0)
    add("boundary-big-hu", "power", big_x, "0.5",
        prec=3000, mode=1)
    # Near-boundary irrational powers: sqrt(x) is
    # 1.05 +- 10^-80 exactly, by construction.
    for sgn, tag in ((1, "plus"), (-1, "minus")):
        v = Decimal("1.05") + sgn * Decimal(10) ** -80
        add(f"near-pow-{tag}", "power",
            format(v * v, "f"), "0.5", prec=2)
    # Near-boundary exp/ln/log10/power arguments from
    # mpmath: true result 1.05 +- 10^-80.
    from mpmath import mp, mpf, log, exp as mexp
    mp.dps = 140
    for sgn, tag in ((1, "plus"), (-1, "minus")):
        target = mpf("1.05") + sgn * mpf(10) ** -80
        add(f"near-exp-{tag}", "exp",
            mp.nstr(log(target), 120), prec=2)
        add(f"near-ln-{tag}", "ln",
            mp.nstr(mexp(target), 120), prec=2)
        add(f"near-log10-{tag}", "log10",
            mp.nstr(mpf(10) ** target, 120), prec=2)
        add(f"near-pow2-{tag}", "power", "2",
            mp.nstr(log(target) / log(2), 120), prec=2)
    # Huge / tiny arguments and results.
    add("exp-1000", "exp", "1000", prec=50)
    add("exp-neg1000", "exp", "-1000", prec=50)
    add("ln-huge", "ln", "1E+100000", prec=50)
    add("ln-tiny", "ln", "1E-100000", prec=50)
    add("log10-huge", "log10", "123E+99999", prec=50)
    add("pow-huge-base", "power", "1E+1000", "0.5",
        prec=50)
    add("pow-tiny-base", "power", "0.001", "-0.5",
        prec=50)
    add("exp-tiny-arg", "exp", "1E-50", prec=28)
    add("ln-near1-plus", "ln", "1.00000000000000000000000000000000000000000000000001",
        prec=28)
    add("ln-near1-minus", "ln", "0.99999999999999999999999999999999999999999999999999",
        prec=28)
    add("log10-near1", "log10",
        "1.0000000000000000000000000000000000000001",
        prec=28)
    add("ln-exact10", "ln", "10", prec=50)
    add("log10-exact", "log10", "1E+37", prec=10)
    add("exp-zero", "exp", "0", prec=10)
    add("ln-one", "ln", "1", prec=10)
    add("pow-one-frac", "power", "1", "0.5", prec=10)
    # Overflow / underflow / subnormal contexts.
    add("exp-overflow", "exp", "100", prec=10, emax=10)
    add("exp-underflow", "exp", "-100", prec=10,
        emin=-10)
    add("pow-overflow", "power", "10", "10.5", prec=10,
        emax=10)
    add("pow-underflow", "power", "10", "-10.5",
        prec=10, emin=-10)
    add("ln-subnormal", "ln", "1.0000000001", prec=5,
        emin=-10)
    add("exp-clamp", "exp", "20", prec=5, emax=10,
        clamp=True)
    # Older context surface: same Ziv loop, traps off.
    add("ctx-boundary", "ctx_power", "1.1025", "0.5",
        prec=2)
    add("ctx-boundary-hu", "ctx_power", "1.1025", "0.5",
        prec=2, mode=1)
    add("ctx-exp-floor", "ctx_exp", "1", prec=5, mode=5)
    add("ctx-ln10", "ctx_ln", "10", prec=50)
    add("ctx-log10", "ctx_log10", "2", prec=50)
    add("ctx-pow-frac", "ctx_power", "2", "0.5", prec=50)


def expected(case):
    label, op, a, b, prec, mi, emin, emax, clamp = case
    # Python's Context.power is documented as not
    # correctly rounded in all cases ("almost always
    # correctly rounded"), and libmpdec indeed misses
    # these two: the exact halfway (10^3000+5) under
    # HALF_UP, and 2^y sitting 10^-80 above the
    # precision-2 halfway point (mpmath-verified in
    # build_cases' construction). Exact arithmetic /
    # the construction decides these expectations;
    # YEV's interval proof answers them correctly.
    if label == "boundary-big-he":
        return "1." + "0" * 2999 + "E+3000", \
            "Inexact,Rounded"
    if label == "boundary-big-hu":
        return "1." + "0" * 2998 + "1E+3000", \
            "Inexact,Rounded"
    if label == "near-pow2-plus":
        return "1.1", "Inexact,Rounded"
    if label == "near-pow2-minus":
        return "1.0", "Inexact,Rounded"
    ctx = Context(prec=prec, rounding=MODES[mi][1],
                  Emin=emin, Emax=emax, clamp=1 if clamp else 0,
                  traps=[])
    da = Decimal(a)
    if op in ("exp", "ctx_exp"):
        value = ctx.exp(da)
    elif op in ("ln", "ctx_ln"):
        value = ctx.ln(da)
    elif op in ("log10", "ctx_log10"):
        value = ctx.log10(da)
    else:
        value = ctx.power(da, Decimal(b))
    flags = ",".join(
        name for name in FLAG_ORDER
        if ctx.flags[[k for k in ctx.flags
                      if k.__name__ == name][0]])
    return str(value), flags


def yev_program():
    lines = [f'import "{ROOT}/std/decimal.yev";',
             "fn dx(s: &String) -> DecimalX {",
             "    return match decimalx_parse_wide(s,"
             " 100000000) {",
             "        Some(v) => v,",
             "        None => decimalx_nan(false)",
             "    };",
             "}",
             "fn show(label: &String,"
             " v: Option<DecimalX>, flags: Int) -> Unit {",
             "    match v {",
             '        Some(r) => println(label + "="'
             " + decimalx_to_string_python(&r)"
             ' + "|" + decimal_signal_names(flags)),',
             '        None => println(label + "=none|'
             '" + decimal_signal_names(flags))',
             "    }",
             "}",
             "// op: 0 exp, 1 ln, 2 log10, 3 power,"
             " 4..7 the older context surface.",
             "fn one(label: &String, op: Int, a: &String,"
             " b: &String, prec: Int, mode: Int,"
             " emin: Int, emax: Int, clamp: Bool)"
             " -> Unit {",
             "    var ctx ="
             " decimal_signal_context_default();",
             "    ctx.traps = 0;",
             "    ctx.base.precision = prec;",
             "    ctx.base.rounding = mode;",
             "    ctx.base.emin = emin;",
             "    ctx.base.emax = emax;",
             "    ctx.base.clamp = clamp;",
             "    if op == 0 {",
             "        let r = decimalx_ctx_exp_sig("
             "&mut ctx, &dx(a));",
             "        show(label, r, ctx.flags);",
             "    } else if op == 1 {",
             "        let r = decimalx_ctx_ln_sig("
             "&mut ctx, &dx(a));",
             "        show(label, r, ctx.flags);",
             "    } else if op == 2 {",
             "        let r = decimalx_ctx_log10_sig("
             "&mut ctx, &dx(a));",
             "        show(label, r, ctx.flags);",
             "    } else if op == 3 {",
             "        let r = decimalx_ctx_power_sig("
             "&mut ctx, &dx(a), &dx(b));",
             "        show(label, r, ctx.flags);",
             "    } else if op == 4 {",
             "        show(label, decimalx_ctx_exp("
             "&ctx.base, &dx(a)), 0);",
             "    } else if op == 5 {",
             "        show(label, decimalx_ctx_ln("
             "&ctx.base, &dx(a)), 0);",
             "    } else if op == 6 {",
             "        show(label, decimalx_ctx_log10("
             "&ctx.base, &dx(a)), 0);",
             "    } else {",
             "        show(label, decimalx_ctx_power("
             "&ctx.base, &dx(a), &dx(b)), 0);",
             "    }",
             "}",
             "fn main() -> Int {"]
    op_code = {"exp": 0, "ln": 1, "log10": 2,
               "power": 3, "ctx_exp": 4, "ctx_ln": 5,
               "ctx_log10": 6, "ctx_power": 7}
    for case in CASES:
        label, op, a, b, prec, mi, emin, emax, clamp = case
        lines.append(
            f'    one(&"{label}", {op_code[op]},'
            f' &"{a}", &"{b or "0"}", {prec},'
            f' {MODES[mi][0]}, {emin}, {emax},'
            f' {"true" if clamp else "false"});')
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    (TMP / "tmp").mkdir(parents=True)

    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)

    rc, out, err = run(
        ["run", str(ROOT / "examples/closure29_b.yev")])
    check("example runs", rc == 0 and out.splitlines() == [
        "boundary-half-even=1.0",
        "boundary-half-up=1.1",
        "exp-1=2.7182818284590452353602874713526624977572470937000",
        "ln-2=0.69314718055994530941723212145817656807550013436026",
        "log10-2=0.30102999566398119521373889472449302676818988146211",
        "sqrt2-power=1.4142135623730950488016887242096980785696718753769",
    ], out + err)

    build_cases()
    (TMP / "cases.yev").write_text(yev_program())
    rc, out, err = run(["run", "cases.yev"])
    got = {}
    for line in out.splitlines():
        if "=" in line:
            label, rest = line.split("=", 1)
            got[label] = rest
    check("case program runs", rc == 0
          and len(got) == len(CASES),
          f"rc={rc} got={len(got)}/{len(CASES)} {err}")
    for case in CASES:
        label, op = case[0], case[1]
        want_value, want_flags = expected(case)
        want = want_value if op.startswith("ctx_") \
            else want_value + "|" + want_flags
        if op.startswith("ctx_"):
            want = want_value + "|"
        check(label, got.get(label) == want,
              f"got {got.get(label)} want {want}")

    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
