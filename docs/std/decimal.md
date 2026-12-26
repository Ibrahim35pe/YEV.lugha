# `std/decimal.yev`

YEV standard library: exact decimal arithmetic (written in YEV).

A Decimal is sign * coefficient * 10^exp, where the coefficient is a
string of decimal digits with no leading zeros ("0" for zero). This
is the same model as Python's decimal.Decimal, and the semantics
below follow it (including trailing-zero preservation in add/sub
and the ROUND_* modes), with these documented differences:

* Finite values only: "Infinity"/"NaN" are rejected by the parser
instead of being representable values.
* No context precision: add/sub/mul/pow are EXACT at any size
(Python rounds to the context precision, default 28 digits).
Division and negative powers take an explicit precision.
* There is no negative zero: -0 parses to 0 and results that are
zero always have sign 0.
* decimal_to_string always uses plain notation (Python switches
to scientific notation for large positive exponents); use
decimal_to_scientific_string for the Python-style form.
* Underscores in numeric literals are rejected.

Coefficient length is bounded only by memory for add/sub/mul;
division precision is capped at 10000 significant digits and the
exponent magnitude at parse time at 1000000, so a hostile literal
cannot force an unbounded allocation in to_string.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

## Constants

`DECIMAL_ROUND_HALF_EVEN`, `DECIMAL_ROUND_HALF_UP`, `DECIMAL_ROUND_DOWN`, `DECIMAL_ROUND_UP`, `DECIMAL_ROUND_FLOOR`, `DECIMAL_ROUND_CEILING`, `DECIMAL_ROUND_HALF_DOWN`, `DECIMAL_ROUND_05UP`

## Functions

52 top-level functions. Methods on the types above are documented by their declarations in `std/decimal.yev` and by `yevc doc std/decimal.yev`.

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
```
