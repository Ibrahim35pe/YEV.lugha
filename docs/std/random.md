# `std/random.yev`

YEV standard library: pseudo-random numbers (written in YEV).

Generator: xorshift64 (Marsaglia) with shifts 13/7/17 over a
64-bit state held in a signed Int. Only xor/shift are used, so
no multiplication can overflow-abort, and the sequence is fully
deterministic for a given seed on every platform. Period is
2^64 - 1 for any non-zero state. This is a fast statistical
PRNG for games, simulations, and shuffling -- it is NOT
cryptographically secure and must not be used for keys, tokens,
or gambling-grade draws. closure21-c adds the rng_secure_*
surface drawing from the OS CSPRNG (getrandom) with no
fallback, for exactly those uses.

Bounded integers use rejection sampling over 32-bit draws, so
rng_range is unbiased (no modulo bias) for ranges up to 2^32.

## Status

**(3) not yet complete in the documents' full sense** — component `random`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/random.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/random.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/random.yev (see docs/std/random.md).
// Build and run: yevc run examples/std/random.yev
// Expected stdout:
// roll=1
// deterministic=1
import "../../std/random.yev";

fn main() -> Int {
    var rng = rng_new(42);
    println("roll=" + to_string(rng_range_inclusive(&mut rng, 1, 6)));
    var again = rng_new(42);
    println("deterministic=" + to_string(rng_range_inclusive(&mut again, 1, 6)));
    return 0;
}
```

Output:

```output
roll=1
deterministic=1
```

## Types

- `struct Rng`

## Functions

64 top-level functions. Methods on the types above are documented by their declarations in `std/random.yev` and by `yevc doc std/random.yev`.

```text
fn rng_new(seed: Int) -> Rng
fn rng_from_time() -> Rng
fn rng_reseed(rng: &mut Rng, seed: Int) -> Unit
fn rng_next_u64(rng: &mut Rng) -> Int
fn rng_next_u32(rng: &mut Rng) -> Int
fn rng_wrap_add(a: Int, b: Int) -> Int
fn rng_wrap_sub(a: Int, b: Int) -> Int
fn rng_ult(a: Int, b: Int) -> Bool
fn rng_umod(a: Int, m: Int) -> Int
fn rng_offset_wide(rng: &mut Rng, width: Int) -> Int
fn rng_range(rng: &mut Rng, lo: Int, hi: Int) -> Int
fn rng_range_inclusive(rng: &mut Rng, lo: Int, hi: Int) -> Int
fn rng_float01(rng: &mut Rng) -> Float
fn rng_float_range(rng: &mut Rng, lo: Float, hi: Float) -> Float
fn rng_bool(rng: &mut Rng) -> Bool
fn rng_chance(rng: &mut Rng, percent: Int) -> Bool
fn rng_shuffle_ints(rng: &mut Rng, xs: &mut List<Int>) -> Unit
fn rng_shuffle_strings(rng: &mut Rng, xs: &mut List<String>) -> Unit
fn rng_choice_int(rng: &mut Rng, xs: &List<Int>) -> Option<Int>
fn rng_choice_string(rng: &mut Rng, xs: &List<String>) -> Option<String>
fn rng_bytes(rng: &mut Rng, n: Int) -> String
fn rng_hex(rng: &mut Rng, digits: Int) -> String
fn rng_ln(x: Float) -> Float
fn rng_sqrt(x: Float) -> Float
fn rng_normal(rng: &mut Rng, mean: Float, stddev: Float) -> Float
fn rng_exponential(rng: &mut Rng, rate: Float) -> Float
fn rng_triangular(rng: &mut Rng, lo: Float, hi: Float, mode: Float) -> Float
fn rng_geometric(rng: &mut Rng, p_milli: Int) -> Int
fn rng_sample_ints(rng: &mut Rng, xs: &List<Int>, k: Int) -> Option<List<Int> >
fn rng_weighted_choice_int(rng: &mut Rng, xs: &List<Int>, weights: &List<Int>) -> Option<Int>
fn rng_alphabet_chars(s: &String) -> List<String>
fn rng_string(rng: &mut Rng, len: Int, alphabet: &String) -> String
fn rng_shuffled_ints(rng: &mut Rng, xs: &List<Int>) -> List<Int>
fn rng_uuid_v4(rng: &mut Rng) -> String
fn rng_poisson(rng: &mut Rng, lambda: Float) -> Int
fn rng_binomial(rng: &mut Rng, n: Int, p: Float) -> Int
fn rng_exp_local(z: Float) -> Float
fn rng_lognormal(rng: &mut Rng, mu: Float, sigma: Float) -> Float
fn rng_weibull(rng: &mut Rng, alpha: Float, beta: Float) -> Float
fn rng_pow_positive(x: Float, y: Float) -> Float
fn rng_pareto(rng: &mut Rng, alpha: Float) -> Float
fn rng_gamma(rng: &mut Rng, alpha: Float, beta: Float) -> Float
fn rng_choices_ints(rng: &mut Rng, xs: &List<Int>, k: Int) -> Option<List<Int> >
fn rng_sample_strings(rng: &mut Rng, xs: &List<String>, k: Int) -> Option<List<String> >
fn rng_weighted_choice_float(rng: &mut Rng, xs: &List<Int>, weights: &List<Float>) -> Option<Int>
fn rng_wrap_mul(a: Int, b: Int) -> Int
fn rng_seed_from_string(s: &String) -> Rng
fn rng_clone(rng: &Rng) -> Rng
fn rng_state_export(rng: &Rng) -> String
fn rng_state_import(text: &String) -> Option<Rng>
fn rng_secure_bytes(n: Int) -> Option<String>
fn rng_secure_byte_list(n: Int) -> Option<List<Int> >
fn rng_secure_u64() -> Option<Int>
fn rng_secure_range(lo: Int, hi: Int) -> Option<Int>
fn rng_secure_bool() -> Option<Bool>
fn rng_secure_hex(digits: Int) -> Option<String>
fn rng_secure_uuid_v4() -> Option<String>
fn rng_new_secure() -> Option<Rng>
fn rng_secure_shuffle_ints(xs: &mut List<Int>) -> Bool
fn rng_secure_shuffle_strings(xs: &mut List<String>) -> Bool
fn rng_secure_shuffle_ints_atomic(xs: &mut List<Int>) -> Bool
fn rng_secure_shuffle_strings_atomic( xs: &mut List<String>) -> Bool
fn rng_secure_shuffled_ints(xs: &List<Int>) -> Option<List<Int> >
fn rng_secure_shuffled_strings(xs: &List<String>) -> Option<List<String> >
```
