# `std/decimal.yev`

YEV standard library: exact decimal arithmetic (written in YEV).

A Decimal is sign * coefficient * 10^exp, where the coefficient is a
string of decimal digits with no leading zeros ("0" for zero). This
is the same model as Python's decimal.Decimal, and the semantics
below follow it (including trailing-zero preservation in add/sub
and the ROUND_* modes), with these documented differences:

* Finite values only in Decimal itself: "Infinity"/"NaN" are
rejected by decimal_parse. closure21-c adds DecimalX, the
explicit extended surface holding Infinity/NaN/signed zero.
* No context precision: add/sub/mul/pow are EXACT at any size
(Python rounds to the context precision, default 28 digits).
Division and negative powers take an explicit precision.
* There is no negative zero in Decimal: -0 parses to 0 and
results that are zero always have sign 0. DecimalX keeps it.
* decimal_to_string always uses plain notation (Python switches
to scientific notation for large positive exponents); use
decimal_to_scientific_string for the Python-style form.
* Underscores in numeric literals are rejected.

Coefficient length is bounded only by memory for add/sub/mul;
division precision is capped at 10000 significant digits and the
exponent magnitude at parse time at 1000000, so a hostile literal
cannot force an unbounded allocation in to_string.

## Status

**(3) not yet complete in the documents' full sense** — component `decimal`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/decimal.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/decimal.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/decimal.yev (see docs/std/decimal.md).
// Build and run: yevc run examples/std/decimal.yev
// Expected stdout:
// sum=0.3
// zero=0
import "../../std/decimal.yev";

fn main() -> Int {
    match decimal_parse(&"0.1") {
        Some(a) => {
            match decimal_parse(&"0.2") {
                Some(b) => println("sum=" + decimal_to_string(&decimal_add(&a, &b))),
                None => println("parse failed"),
            };
        },
        None => println("parse failed"),
    };
    println("zero=" + decimal_to_string(&decimal_zero()));
    return 0;
}
```

Output:

```output
sum=0.3
zero=0
```

## Types

- `struct Decimal`
- `struct DecimalX`
- `struct DecimalContext`
- `struct DecimalScaled`
- `struct DecimalTuple`
- `struct DecimalRatio`
- `struct DecimalSignalContext`
- `struct DecimalQuantized`
- `struct DecimalInterval`
- `struct DecimalExactPower`

## Constants

`DECIMAL_ROUND_HALF_EVEN`, `DECIMAL_ROUND_HALF_UP`, `DECIMAL_ROUND_DOWN`, `DECIMAL_ROUND_UP`, `DECIMAL_ROUND_FLOOR`, `DECIMAL_ROUND_CEILING`, `DECIMAL_ROUND_HALF_DOWN`, `DECIMAL_ROUND_05UP`, `DECIMALX_FINITE`, `DECIMALX_INFINITY`, `DECIMALX_NAN`, `DECIMALX_SNAN`, `DECIMAL_SIGNAL_INVALID_OPERATION`, `DECIMAL_SIGNAL_FLOAT_OPERATION`, `DECIMAL_SIGNAL_DIVISION_BY_ZERO`, `DECIMAL_SIGNAL_OVERFLOW`, `DECIMAL_SIGNAL_UNDERFLOW`, `DECIMAL_SIGNAL_SUBNORMAL`, `DECIMAL_SIGNAL_INEXACT`, `DECIMAL_SIGNAL_ROUNDED`, `DECIMAL_SIGNAL_CLAMPED`, `DECIMAL_SIGNAL_ALL`, `DECIMAL_SIGNAL_DEFAULT_TRAPS`, `DECIMAL_WIDE_MAX_PRECISION`, `DECIMAL_WIDE_MAX_EMIN_EMAX`, `DECIMAL_WIDE_MAX_PARSE_EXPONENT`, `DECIMAL_WIDE_MAX_INTERMEDIATE`, `DECIMAL_WIDE_MAX_MUL_PAIRS`, `DECIMAL_WIDE_MAX_WORK`

## Functions

398 top-level functions. Methods on the types above are documented by their declarations in `std/decimal.yev` and by `yevc doc std/decimal.yev`.

```text
fn decimal_zero() -> Decimal
fn decimal_clone(d: &Decimal) -> Decimal
fn decimal_make(sign: Int, digits: &String, exp: Int) -> Decimal
fn decimal_is_zero(d: &Decimal) -> Bool
fn decimal_sign(d: &Decimal) -> Int
fn decimal_neg(d: &Decimal) -> Decimal
fn decimal_abs(d: &Decimal) -> Decimal
fn decimal_from_int(n: Int) -> Decimal
fn decimal_digits_cmp(a: &String, b: &String) -> Int
fn decimal_digits_add(a: &String, b: &String) -> String
fn decimal_digits_sub(a: &String, b: &String) -> String
fn decimal_digits_mul_small(a: &String, m: Int) -> String
fn decimal_digits_mul(a: &String, b: &String) -> String
fn decimal_digits_divmod(a: &String, b: &String) -> (String, String)
fn decimal_zeros(n: Int) -> String
fn decimal_parse(s: &String) -> Option<Decimal>
fn decimal_is_valid(s: &String) -> Bool
fn decimal_to_string(d: &Decimal) -> String
fn decimal_plain_len(d: &Decimal) -> Int
fn decimal_to_string_limited(d: &Decimal, max_len: Int) -> Option<String>
fn decimalx_to_string_limited(x: &DecimalX, max_len: Int) -> Option<String>
fn decimal_to_scientific_string(d: &Decimal) -> String
fn decimal_normalize(d: &Decimal) -> Decimal
fn decimal_adjusted_exp(d: &Decimal) -> Int
fn decimal_compare(a: &Decimal, b: &Decimal) -> Int
fn decimal_eq(a: &Decimal, b: &Decimal) -> Bool
fn decimal_min(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_max(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_add(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_sub(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_mul(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_mul_int(a: &Decimal, n: Int) -> Decimal
fn decimal_add_int(a: &Decimal, n: Int) -> Decimal
fn decimal_should_round_up(mode: Int, sign: Int, kept_last: Int, first_dropped: Int, rest_nonzero: Bool) -> Bool
fn decimal_mode_valid(mode: Int) -> Bool
fn decimal_quantize(d: &Decimal, target_exp: Int, mode: Int) -> Option<Decimal>
fn decimal_round_places(d: &Decimal, places: Int, mode: Int) -> Option<Decimal>
fn decimal_div(a: &Decimal, b: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_rem(a: &Decimal, b: &Decimal) -> Option<Decimal>
fn decimal_pow_int(d: &Decimal, n: Int, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_sqrt(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_to_int_trunc(d: &Decimal) -> Option<Int>
fn decimal_is_integer(d: &Decimal) -> Bool
fn decimal_to_float(d: &Decimal) -> Float
fn decimal_floor_div(a: &Decimal, b: &Decimal) -> Option<Decimal>
fn decimal_mod(a: &Decimal, b: &Decimal) -> Option<Decimal>
fn decimal_to_integral(d: &Decimal, mode: Int) -> Option<Decimal>
fn decimal_scaleb(d: &Decimal, n: Int) -> Decimal
fn decimal_copy_sign(d: &Decimal, other: &Decimal) -> Decimal
fn decimal_const(s: &String) -> Decimal
fn decimal_round_sig(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_fma(a: &Decimal, b: &Decimal, c: &Decimal) -> Decimal
fn decimal_ln(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_log10(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_exp(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimalx_finite(d: &Decimal) -> DecimalX
fn decimalx_zero(negative: Bool) -> DecimalX
fn decimalx_infinity(negative: Bool) -> DecimalX
fn decimalx_nan(negative: Bool) -> DecimalX
fn decimalx_from_int(n: Int) -> DecimalX
fn decimalx_clone(x: &DecimalX) -> DecimalX
fn decimalx_parse(s: &String) -> Option<DecimalX>
fn decimalx_to_string(x: &DecimalX) -> String
fn decimalx_is_finite(x: &DecimalX) -> Bool
fn decimalx_is_infinite(x: &DecimalX) -> Bool
fn decimalx_is_nan(x: &DecimalX) -> Bool
fn decimalx_is_zero(x: &DecimalX) -> Bool
fn decimalx_is_signed_zero(x: &DecimalX) -> Bool
fn decimalx_is_negative(x: &DecimalX) -> Bool
fn decimalx_neg(x: &DecimalX) -> DecimalX
fn decimalx_abs(x: &DecimalX) -> DecimalX
fn decimalx_copy_sign(x: &DecimalX, other: &DecimalX) -> DecimalX
fn decimalx_to_decimal_checked(x: &DecimalX) -> Option<Decimal>
fn decimalx_add(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_sub(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_mul(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_div(a: &DecimalX, b: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_compare(a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_eq(a: &DecimalX, b: &DecimalX) -> Bool
fn decimalx_compare_total(a: &DecimalX, b: &DecimalX) -> Int
fn decimalx_max(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_min(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_sqrt(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_exp(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_ln(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_log10(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_pow_int(x: &DecimalX, n: Int, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_payload_ok(payload: &String) -> Bool
fn decimalx_payload_canonical(payload: &String) -> String
fn decimalx_nan_payload(negative: Bool, payload: &String) -> Option<DecimalX>
fn decimalx_snan(negative: Bool) -> DecimalX
fn decimalx_snan_payload(negative: Bool, payload: &String) -> Option<DecimalX>
fn decimalx_is_signalling_nan(x: &DecimalX) -> Bool
fn decimalx_is_quiet_nan(x: &DecimalX) -> Bool
fn decimalx_nan_payload_of(x: &DecimalX) -> String
fn decimalx_quieten(x: &DecimalX) -> DecimalX
fn decimalx_to_string_ext(x: &DecimalX) -> String
fn decimalx_parse_extended(s: &String) -> Option<DecimalX>
fn decimalx_propagated_nan(a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_add_mode(a: &DecimalX, b: &DecimalX, mode: Int) -> Option<DecimalX>
fn decimalx_sub_mode(a: &DecimalX, b: &DecimalX, mode: Int) -> Option<DecimalX>
fn decimalx_quantize(x: &DecimalX, target_exp: Int, mode: Int) -> Option<DecimalX>
fn decimalx_fma(a: &DecimalX, b: &DecimalX, c: &DecimalX) -> DecimalX
fn decimalx_logb(x: &DecimalX) -> DecimalX
fn decimalx_is_nan_ext(x: &DecimalX) -> Bool
fn decimalx_is_finite_ext(x: &DecimalX) -> Bool
fn decimalx_is_infinite_ext(x: &DecimalX) -> Bool
fn decimalx_is_zero_ext(x: &DecimalX) -> Bool
fn decimalx_is_signed_zero_ext(x: &DecimalX) -> Bool
fn decimalx_is_signed_ext(x: &DecimalX) -> Bool
fn decimalx_exponent_of(x: &DecimalX) -> Option<Int>
fn decimalx_neg_ext(x: &DecimalX) -> DecimalX
fn decimalx_abs_ext(x: &DecimalX) -> DecimalX
fn decimalx_copy_negate(x: &DecimalX) -> DecimalX
fn decimalx_copy_abs(x: &DecimalX) -> DecimalX
fn decimalx_copy_sign_ext(x: &DecimalX, other: &DecimalX) -> DecimalX
fn decimalx_add_ext(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_sub_ext(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_mul_ext(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_div_ctx(a: &DecimalX, b: &DecimalX, precision: Int, mode: Int, emin: Int) -> Option<DecimalX>
fn decimalx_div_ext(a: &DecimalX, b: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_compare_ext(a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_eq_ext(a: &DecimalX, b: &DecimalX) -> Bool
fn decimalx_payload_cmp(a: &DecimalX, b: &DecimalX) -> Int
fn decimalx_compare_total_ext(a: &DecimalX, b: &DecimalX) -> Int
fn decimalx_max_ext(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_min_ext(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_sqrt_ext(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_exp_ext(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_ln_ext(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_log10_ext(x: &DecimalX, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_pow_int_ext(x: &DecimalX, n: Int, precision: Int, mode: Int) -> Option<DecimalX>
fn decimalx_compare_signal_ext(a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_to_string_python(x: &DecimalX) -> String
fn decimal_context_default() -> DecimalContext
fn decimal_context_valid(ctx: &DecimalContext) -> Bool
fn decimal_context_new(precision: Int, rounding: Int, emin: Int, emax: Int, clamp: Bool) -> Option<DecimalContext>
fn decimal_context_clone(ctx: &DecimalContext) -> DecimalContext
fn decimal_context_etiny(ctx: &DecimalContext) -> Int
fn decimal_context_etop(ctx: &DecimalContext) -> Int
fn decimal_context_radix(ctx: &DecimalContext) -> Int
fn decimalx_ctx_finalize(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_plus(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_apply(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_minus(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_abs(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_create_decimal(ctx: &DecimalContext, s: &String) -> Option<DecimalX>
fn decimalx_ctx_create_decimal_int(ctx: &DecimalContext, n: Int) -> Option<DecimalX>
fn decimalx_ctx_operands_ok(a: &DecimalX, b: &DecimalX) -> Bool
fn decimalx_ctx_scale_to(x: &DecimalX, target_exp: Int) -> DecimalScaled
fn decimalx_ctx_add_window(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_add(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_sub(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_mul(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_div(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_fma(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX, c: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_sqrt(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_exp(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_ln(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_log10(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_power_int(ctx: &DecimalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_power(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_max(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_min(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_mag_winner(a: &DecimalX, b: &DecimalX, want_max: Bool) -> DecimalX
fn decimalx_ctx_max_mag(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_min_mag(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_representable(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_next(ctx: &DecimalContext, x: &DecimalX, toward_plus: Bool) -> Option<DecimalX>
fn decimalx_ctx_next_plus(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_next_minus(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_next_toward(ctx: &DecimalContext, x: &DecimalX, other: &DecimalX) -> Option<DecimalX>
fn decimalx_trunc_quotient(a: &DecimalX, b: &DecimalX, max_digits: Int) -> Option<Decimal>
fn decimalx_ctx_divide_int(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_remainder_near_flag(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX, near: Bool) -> Option<DecimalX>
fn decimalx_ctx_remainder(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_remainder_near(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_rotate_shift(ctx: &DecimalContext, x: &DecimalX, n: Int, rotate: Bool) -> Option<DecimalX>
fn decimalx_ctx_rotate(ctx: &DecimalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_shift(ctx: &DecimalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_scaleb(ctx: &DecimalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_scaleb_decimal(ctx: &DecimalContext, x: &DecimalX, n: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_quantize(ctx: &DecimalContext, x: &DecimalX, target_exp: Int) -> Option<DecimalX>
fn decimalx_ctx_quantize_to(ctx: &DecimalContext, x: &DecimalX, quantum: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_integral(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_integral_exact(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_integral_value(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_normalize(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logb(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_is_normal(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_subnormal(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_canonical(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_canonical(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_number_class(ctx: &DecimalContext, x: &DecimalX) -> String
fn decimalx_adjusted_ext(x: &DecimalX) -> Int
fn decimalx_same_quantum(a: &DecimalX, b: &DecimalX) -> Bool
fn decimalx_compare_total_mag_ext(a: &DecimalX, b: &DecimalX) -> Int
fn decimalx_ctx_compare(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_ctx_compare_signal(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_ctx_compare_total(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_ctx_compare_total_mag(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_logical_digits(ctx: &DecimalContext, x: &DecimalX) -> Option<String>
fn decimalx_logical_result(digits: &String) -> DecimalX
fn decimalx_ctx_logical(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX, op: Int) -> Option<DecimalX>
fn decimalx_ctx_logical_and(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_or(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_xor(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_invert(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_sci_string(ctx: &DecimalContext, x: &DecimalX) -> String
fn decimalx_ctx_to_eng_string(ctx: &DecimalContext, x: &DecimalX) -> String
fn decimalx_as_tuple(x: &DecimalX) -> DecimalTuple
fn decimal_digits_div_small(digits: &String, divisor: Int) -> (String, Int)
fn decimalx_as_integer_ratio(x: &DecimalX) -> Option<DecimalRatio>
fn decimalx_from_float(value: Float) -> DecimalX
fn decimalx_conjugate(x: &DecimalX) -> DecimalX
fn decimalx_radix(x: &DecimalX) -> Int
fn decimalx_default_unwrap(value: Option<DecimalX>) -> DecimalX
fn decimalx_next_plus(x: &DecimalX) -> DecimalX
fn decimalx_next_minus(x: &DecimalX) -> DecimalX
fn decimalx_next_toward(x: &DecimalX, other: &DecimalX) -> DecimalX
fn decimalx_max_mag(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_min_mag(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_remainder(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_remainder_near(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_divide_int(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_rotate(x: &DecimalX, n: Int) -> DecimalX
fn decimalx_shift(x: &DecimalX, n: Int) -> DecimalX
fn decimalx_scaleb_ext(x: &DecimalX, n: Int) -> DecimalX
fn decimalx_to_integral_exact(x: &DecimalX) -> DecimalX
fn decimalx_normalize_ext(x: &DecimalX) -> DecimalX
fn decimalx_number_class(x: &DecimalX) -> String
fn decimalx_is_normal(x: &DecimalX) -> Bool
fn decimalx_is_subnormal(x: &DecimalX) -> Bool
fn decimalx_is_canonical(x: &DecimalX) -> Bool
fn decimalx_canonical(x: &DecimalX) -> DecimalX
fn decimalx_logical_and(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_logical_or(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_logical_xor(a: &DecimalX, b: &DecimalX) -> DecimalX
fn decimalx_logical_invert(x: &DecimalX) -> DecimalX
fn decimalx_to_eng_string(x: &DecimalX) -> String
fn decimalx_apply_default(x: &DecimalX) -> DecimalX
fn decimalx_real(x: &DecimalX) -> DecimalX
fn decimalx_imag(x: &DecimalX) -> DecimalX
fn decimalx_ctx_is_finite(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_infinite(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_nan(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_qnan(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_snan(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_signed(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimalx_ctx_is_zero(ctx: &DecimalContext, x: &DecimalX) -> Bool
fn decimal_signal_name(bit: Int) -> String
fn decimal_signal_names(mask: Int) -> String
fn decimal_signal_mask_valid(mask: Int) -> Bool
fn decimal_context_valid_wide(ctx: &DecimalContext) -> Bool
fn decimal_context_new_wide(precision: Int, rounding: Int, emin: Int, emax: Int, clamp: Bool) -> Option<DecimalContext>
fn decimal_signal_context_valid(ctx: &DecimalSignalContext) -> Bool
fn decimal_signal_context_default() -> DecimalSignalContext
fn decimal_signal_context_new(precision: Int, rounding: Int, emin: Int, emax: Int, clamp: Bool, traps: Int) -> Option<DecimalSignalContext>
fn decimal_signal_context_from(base: &DecimalContext, traps: Int) -> Option<DecimalSignalContext>
fn decimal_signal_context_clone(ctx: &DecimalSignalContext) -> DecimalSignalContext
fn decimal_signal_clear_flags( ctx: &mut DecimalSignalContext) -> Unit
fn decimal_signal_set_trap(ctx: &mut DecimalSignalContext, bit: Int, trapped: Bool) -> Bool
fn decimal_signal_raise(ctx: &mut DecimalSignalContext, signals: Int) -> Bool
fn decimal_join_pieces(pieces: &List<String>) -> String
fn decimal_repeat_digit(digit: Int, count: Int) -> String
fn decimal_zeros_wide(count: Int) -> String
fn decimal_digits_add_wide(a: &String, b: &String) -> String
fn decimal_digits_sub_wide(a: &String, b: &String) -> String
fn decimal_digits_mul_small_wide(a: &String, m: Int) -> String
fn decimal_digits_mul_wide(a: &String, b: &String) -> String
fn decimal_digits_mul_small_cmp(b: &List<Int>, q: Int, rem: &List<Int>, rem_offset: Int, prod: &mut List<Int>) -> Int
fn decimal_digits_divmod_wide(a: &String, b: &String) -> (String, String)
fn decimal_add_wide(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_mul_wide(a: &Decimal, b: &Decimal) -> Decimal
fn decimal_quantize_wide_info(d: &Decimal, target_exp: Int, mode: Int) -> Option<DecimalQuantized>
fn decimal_quantize_wide(d: &Decimal, target_exp: Int, mode: Int) -> Option<Decimal>
fn decimal_round_sig_wide_info(d: &Decimal, precision: Int, mode: Int) -> Option<DecimalQuantized>
fn decimal_round_sig_wide(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_div_wide_info(a: &Decimal, b: &Decimal, precision: Int, mode: Int) -> Option<DecimalQuantized>
fn decimal_div_wide(a: &Decimal, b: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_parse_wide(s: &String, max_exponent: Int) -> Option<Decimal>
fn decimalx_parse_wide(s: &String, max_exponent: Int) -> Option<DecimalX>
fn decimalx_ctx_finalize_wide_info(ctx: &DecimalContext, x: &DecimalX, prior_signals: Int) -> (Option<DecimalX>, Int)
fn decimalx_ctx_finalize_wide(ctx: &DecimalContext, x: &DecimalX) -> Option<DecimalX>
fn decimal_signal_finish(ctx: &mut DecimalSignalContext, result: Option<DecimalX>, signals: Int) -> Option<DecimalX>
fn decimalx_ctx_operands_ok_wide(a: &DecimalX, b: &DecimalX) -> Bool
fn decimalx_add_exact_wide(a: &DecimalX, b: &DecimalX, mode: Int) -> Option<DecimalX>
fn decimalx_ctx_add_window_wide(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> (Option<DecimalX>, Int)
fn decimalx_ctx_add_sig_inner(ctx: &DecimalContext, a: &DecimalX, b: &DecimalX) -> (Option<DecimalX>, Int)
fn decimalx_ctx_add_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_sub_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_plus_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_apply_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_minus_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_abs_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_create_decimal_sig( ctx: &mut DecimalSignalContext, s: &String) -> Option<DecimalX>
fn decimalx_ctx_create_decimal_int_sig( ctx: &mut DecimalSignalContext, n: Int) -> Option<DecimalX>
fn decimalx_ctx_create_decimal_float_sig( ctx: &mut DecimalSignalContext, value: Float) -> Option<DecimalX>
fn decimalx_ctx_mul_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_fma_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX, c: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_div_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimal_sqrt_wide_info(d: &Decimal, precision: Int, mode: Int) -> Option<DecimalQuantized>
fn decimal_sqrt_wide(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimalx_ctx_sqrt_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimal_ln10_wide(precision: Int) -> Decimal
fn decimal_ln_wide(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_log10_wide(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_exp_wide(d: &Decimal, precision: Int, mode: Int) -> Option<Decimal>
fn decimal_transcendental_guard(kind: Int, x: &DecimalX, y: &DecimalX, work: Int) -> Option<Decimal>
fn decimal_interval_clone(a: &DecimalInterval) -> DecimalInterval
fn decimal_interval_zero() -> DecimalInterval
fn decimal_interval_round_lo(d: &Decimal, work: Int) -> Option<Decimal>
fn decimal_interval_round_hi(d: &Decimal, work: Int) -> Option<Decimal>
fn decimal_interval_make(lo: &Decimal, hi: &Decimal, work: Int) -> Option<DecimalInterval>
fn decimal_interval_point(d: &Decimal, work: Int) -> Option<DecimalInterval>
fn decimal_interval_exact(d: &Decimal) -> DecimalInterval
fn decimal_interval_neg(a: &DecimalInterval) -> DecimalInterval
fn decimal_interval_abs_bound(a: &DecimalInterval) -> Decimal
fn decimal_interval_quantize_lo(d: &Decimal, target: Int) -> Option<Decimal>
fn decimal_interval_quantize_hi(d: &Decimal, target: Int) -> Option<Decimal>
fn decimal_interval_add(a: &DecimalInterval, b: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_sub(a: &DecimalInterval, b: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_mul(a: &DecimalInterval, b: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_div(a: &DecimalInterval, b: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_mul_int(a: &DecimalInterval, n: Int, work: Int) -> Option<DecimalInterval>
fn decimal_div_int_directed(d: &Decimal, n: Int, ceiling: Bool) -> Option<Decimal>
fn decimal_interval_div_int(a: &DecimalInterval, n: Int, work: Int) -> Option<DecimalInterval>
fn decimal_interval_widen(a: &DecimalInterval, bound: &Decimal, work: Int) -> Option<DecimalInterval>
fn decimal_interval_shift_pow10(a: &DecimalInterval, k: Int) -> DecimalInterval
fn decimal_interval_sqrt(a: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_atanh(t: &DecimalInterval, work: Int) -> Option<DecimalInterval>
fn decimal_interval_ln(a: &DecimalInterval, work: Int, ln10: &DecimalInterval, have_ln10: Bool) -> Option<DecimalInterval>
fn decimal_interval_ln10(work: Int) -> Option<DecimalInterval>
fn decimal_interval_width_adj(a: &DecimalInterval) -> Int
fn decimal_interval_ln10_at(work: Int, hint: &DecimalInterval, have_hint: Bool) -> Option<DecimalInterval>
fn decimal_int_digits(n: Int) -> Int
fn decimal_interval_exp(a: &DecimalInterval, work: Int, ln10: &DecimalInterval, have_ln10: Bool) -> Option<DecimalInterval>
fn decimal_interval_log10(a: &DecimalInterval, work: Int, ln10: &DecimalInterval, have_ln10: Bool) -> Option<DecimalInterval>
fn decimal_interval_power(x: &Decimal, y: &Decimal, work: Int, ln10: &DecimalInterval, have_ln10: Bool) -> Option<DecimalInterval>
fn decimal_exact_none() -> DecimalExactPower
fn decimal_exact_large() -> DecimalExactPower
fn decimal_digits_divmod_small(a: &String, m: Int) -> (String, Int)
fn decimal_digits_strip_prime(a: &String, prime: Int) -> (String, Int, Bool)
fn decimal_digits_mul_prime_pow(a: &String, prime: Int, exp: Int, cap: Int) -> String
fn decimal_digits_pow_cap(a: &String, exp: Int, cap: Int) -> String
fn decimal_digits_root_exact(c: &String, q: Int, cand: &String) -> (String, Int)
fn decimal_digits_perfect_power(c: &String, q: Int) -> (String, Int)
fn decimal_power_exact(x: &Decimal, y: &Decimal, precision: Int) -> DecimalExactPower
fn decimal_power_exact_value(x: &Decimal, y: &Decimal) -> Option<Decimal>
fn decimalx_same_form(a: &DecimalX, b: &DecimalX) -> Bool
fn decimal_transcendental_interval(kind: Int, x: &DecimalX, y: &DecimalX, work: Int, ln10: &DecimalInterval, have_ln10: Bool) -> Option<DecimalInterval>
fn decimal_transcendental_ziv(ctx: &DecimalContext, kind: Int, x: &DecimalX, y: &DecimalX) -> (Option<DecimalX>, Int)
fn decimal_exp_overflow_result(ctx: &DecimalContext, negative: Bool) -> (Option<DecimalX>, Int)
fn decimal_exp_underflow_result(ctx: &DecimalContext) -> (Option<DecimalX>, Int)
fn decimal_exp_threshold(exp_bound: Int) -> Decimal
fn decimalx_ctx_exp_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_ln_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_log10_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_power_int_sig( ctx: &mut DecimalSignalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_power_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_quantize_sig(ctx: &mut DecimalSignalContext, x: &DecimalX, target_exp: Int) -> Option<DecimalX>
fn decimalx_ctx_quantize_to_sig( ctx: &mut DecimalSignalContext, x: &DecimalX, quantum: &DecimalX) -> Option<DecimalX>
fn decimalx_trunc_quotient_wide(a: &DecimalX, b: &DecimalX, max_digits: Int) -> Option<Decimal>
fn decimalx_ctx_divide_int_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_remainder_sig_inner( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX, near: Bool) -> Option<DecimalX>
fn decimalx_ctx_remainder_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_remainder_near_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_extreme_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX, which: Int) -> Option<DecimalX>
fn decimalx_ctx_max_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_min_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_max_mag_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_min_mag_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_next_sig(ctx: &mut DecimalSignalContext, x: &DecimalX, toward_plus: Bool) -> Option<DecimalX>
fn decimalx_ctx_next_plus_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_next_minus_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_next_toward_sig( ctx: &mut DecimalSignalContext, x: &DecimalX, other: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_rotate_shift_sig( ctx: &mut DecimalSignalContext, x: &DecimalX, n: Int, rotate: Bool) -> Option<DecimalX>
fn decimalx_ctx_rotate_sig(ctx: &mut DecimalSignalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_shift_sig(ctx: &mut DecimalSignalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_logical_digits_wide(precision: Int, x: &DecimalX) -> Option<String>
fn decimalx_ctx_logical_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX, op: Int) -> Option<DecimalX>
fn decimalx_ctx_logical_and_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_or_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_xor_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logical_invert_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_scaleb_sig(ctx: &mut DecimalSignalContext, x: &DecimalX, n: Int) -> Option<DecimalX>
fn decimalx_ctx_scaleb_decimal_sig( ctx: &mut DecimalSignalContext, x: &DecimalX, n: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_normalize_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_logb_sig(ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_integral_sig_inner( ctx: &mut DecimalSignalContext, x: &DecimalX, exact_form: Bool) -> Option<DecimalX>
fn decimalx_ctx_to_integral_exact_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_to_integral_value_sig( ctx: &mut DecimalSignalContext, x: &DecimalX) -> Option<DecimalX>
fn decimalx_ctx_compare_sig(ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimalx_ctx_compare_signal_sig( ctx: &mut DecimalSignalContext, a: &DecimalX, b: &DecimalX) -> Option<Int>
fn decimal_digits_pow_small(base_digit: Int, exponent: Int) -> String
fn decimalx_as_integer_ratio_wide(x: &DecimalX) -> Option<DecimalRatio>
fn decimal_signal_context_basic() -> DecimalSignalContext
fn decimal_signal_context_extended() -> DecimalSignalContext
```
