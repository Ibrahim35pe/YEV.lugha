# `std/math.yev`

YEV standard library: math (written in YEV).

Catalogued surface (spec ch20.4 yev.math; signatures there are
preliminary; Int forms keep the plain name and Float forms take
the _float suffix, a naming split kept from before free-function
overloading existed so existing callers do not break):
abs/min/max/clamp/sign/pow          Int, plus *_float forms
floor/ceil/round/trunc/sqrt/exp/ln/log10/sin/cos/tan/asin/
acos/atan2/radians/degrees/lerp     *_float (round_float is
round-half-to-even)
random() / random_int(min, max)     OS-entropy, see below
isFinite / isNaN                    math_is_finite / math_is_nan
Every catalogued function is pure and permission-free except
random/random_int (OS entropy syscall, no permission prompt);
domain errors follow IEEE-754 (NaN / +-Infinity results, never
an abort) and Int overflow saturates. Per-function effect,
errors, approximate cost and permissions are tabulated in
docs/closure-math.md.

Overflow policy: Int arithmetic in YEV aborts on overflow, so every
function here that can overflow SATURATES to Int::MAX / Int::MIN
instead of crashing or wrapping. The one exception is a result that
is exactly representable (e.g. pow(-2, 63) == Int::MIN).

## Status

**(2) complete except deferred device/platform proof** — component `math`; audit basis: closure16-d (2) list #1. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/math.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/math.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/math.yev (see docs/std/math.md).
// Build and run: yevc run examples/std/math.yev
// Expected stdout:
// abs=7
// clamp=100
// pow=1024
// gcd=12
import "../../std/math.yev";

fn main() -> Int {
    println("abs=" + to_string(abs(0 - 7)));
    println("clamp=" + to_string(clamp(150, 0, 100)));
    println("pow=" + to_string(pow(2, 10)));
    println("gcd=" + to_string(gcd(48, 36)));
    return 0;
}
```

Output:

```output
abs=7
clamp=100
pow=1024
gcd=12
```

## Constants

`MATH_INT_MAX`, `MATH_INT_MIN`, `MATH_LN2`, `MATH_PI`, `MATH_TAU`, `MATH_E`, `MATH_PI_2`, `MATH_PI_4`

## Functions

91 top-level functions. Methods on the types above are documented by their declarations in `std/math.yev` and by `yevc doc std/math.yev`.

```text
fn abs(x: Int) -> Int
fn min(a: Int, b: Int) -> Int
fn max(a: Int, b: Int) -> Int
fn clamp(x: Int, lo: Int, hi: Int) -> Int
fn math_mul_saturating(a: Int, b: Int) -> Int
fn pow(base: Int, exp: Int) -> Int
fn gcd(a: Int, b: Int) -> Int
fn sign_int(x: Int) -> Int
fn is_even(x: Int) -> Bool
fn is_odd(x: Int) -> Bool
fn lcm(a: Int, b: Int) -> Int
fn factorial(n: Int) -> Int
fn is_prime(n: Int) -> Bool
fn math_is_nan(x: Float) -> Bool
fn abs_float(x: Float) -> Float
fn math_is_neg_zero(x: Float) -> Bool
fn min_float(a: Float, b: Float) -> Float
fn max_float(a: Float, b: Float) -> Float
fn sign_float(x: Float) -> Float
fn clamp_float(x: Float, lo: Float, hi: Float) -> Float
fn pow_float(base: Float, exp: Int) -> Float
fn sqrt_float(x: Float) -> Float
fn math_floor_div(a: Int, b: Int) -> Option<Int>
fn math_floor_mod(a: Int, b: Int) -> Option<Int>
fn math_isqrt(n: Int) -> Option<Int>
fn math_comb(n: Int, k: Int) -> Int
fn math_perm(n: Int, k: Int) -> Int
fn math_egcd(a: Int, b: Int) -> (Int, Int, Int)
fn math_add_mod(a: Int, b: Int, m: Int) -> Int
fn math_mul_mod(a: Int, b: Int, m: Int) -> Int
fn math_mod_pow(base: Int, exp: Int, m: Int) -> Option<Int>
fn math_mod_inv(a: Int, m: Int) -> Option<Int>
fn math_is_power_of_two(n: Int) -> Bool
fn math_log2_floor(n: Int) -> Option<Int>
fn math_digit_count(n: Int) -> Int
fn math_digit_sum(n: Int) -> Int
fn trunc_float(x: Float) -> Float
fn floor_float(x: Float) -> Float
fn ceil_float(x: Float) -> Float
fn math_is_inf(x: Float) -> Bool
fn math_is_finite(x: Float) -> Bool
fn copysign_float(x: Float, y: Float) -> Float
fn round_half_even_float(x: Float) -> Float
fn round_float(x: Float) -> Float
fn hypot_float(a: Float, b: Float) -> Float
fn lerp_float(a: Float, b: Float, t: Float) -> Float
fn ln_float(x: Float) -> Float
fn log2_float(x: Float) -> Float
fn log10_float(x: Float) -> Float
fn exp_float(x: Float) -> Float
fn math_sin_kernel(x: Float) -> Float
fn math_cos_kernel(x: Float) -> Float
fn math_reduce_pi2(x: Float) -> (Float, Int)
fn math_ph_two_over_pi() -> List<Int>
fn math_reduce_pi2_huge(x: Float) -> (Float, Int)
fn math_reduce_pi2_any(x: Float) -> (Float, Int)
fn sin_float(x: Float) -> Float
fn cos_float(x: Float) -> Float
fn tan_float(x: Float) -> Float
fn atan_float(x: Float) -> Float
fn atan2_float(y: Float, x: Float) -> Float
fn asin_float(x: Float) -> Float
fn acos_float(x: Float) -> Float
fn sinh_float(x: Float) -> Float
fn cosh_float(x: Float) -> Float
fn tanh_float(x: Float) -> Float
fn expm1_float(x: Float) -> Float
fn log1p_float(x: Float) -> Float
fn cbrt_float(x: Float) -> Float
fn degrees_float(x: Float) -> Float
fn radians_float(x: Float) -> Float
fn math_fmod_reduce(ax: Float, ay: Float) -> (Float, Bool)
fn fmod_float(x: Float, y: Float) -> Float
fn remainder_float(x: Float, y: Float) -> Float
fn log_float(x: Float, base: Float) -> Float
fn powf_float(x: Float, y: Float) -> Float
fn math_lanczos_sum(z: Float) -> Float
fn gamma_float(x: Float) -> Float
fn lgamma_float(x: Float) -> Float
fn math_erfc_positive(x: Float) -> Float
fn math_erf_positive(x: Float) -> Float
fn erf_float(x: Float) -> Float
fn erfc_float(x: Float) -> Float
fn math_os_u64() -> Option<Int>
fn random() -> Float
fn math_wrap_add(a: Int, b: Int) -> Int
fn math_wrap_sub(a: Int, b: Int) -> Int
fn math_ult(a: Int, b: Int) -> Bool
fn math_umod(a: Int, m: Int) -> Int
fn math_random_offset(width: Int) -> Option<Int>
fn random_int(min: Int, max: Int) -> Option<Int>
```
