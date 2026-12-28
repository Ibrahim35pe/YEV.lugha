# `std/testkit.yev`

YEV testkit (written in YEV): a small test framework --
assertions, groups, skips, a report, and a deterministic
seeded generator for reproducible randomised cases.

Honest scope: assertions record outcomes, they do not abort
the run, so one failure never hides the rest. There is no
test discovery, no parallelism, no mocking and no coverage:
a suite is code that calls assertions and then reports. An
empty suite is not green (exit code 1): "no tests ran" must
never look like success. The generator is a 31-bit LCG chosen
for reproducibility, not statistical quality or security;
the same seed always yields the same sequence on every run.

## Status

**(3) not yet complete in the documents' full sense** — component `testkit`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/testkit.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/testkit.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/testkit.yev (see docs/std/testkit.md).
// Build and run: yevc run examples/std/testkit.yev
// Expected stdout:
// suite arithmetic: passed=2 failed=0 skipped=0 groups=0 seed=42
//   RESULT: PASS
import "../../std/testkit.yev";

fn main() -> Int {
    var suite = testkit_suite_new(&"arithmetic", 42);
    testkit_assert_eq_int(&mut suite, &"one plus one", 1 + 1, 2);
    testkit_assert_true(&mut suite, &"truth", true);
    println(testkit_report(&suite));
    return 0;
}
```

Output:

```output
suite arithmetic: passed=2 failed=0 skipped=0 groups=0 seed=42
  RESULT: PASS
```

## Types

- `struct TestkitRng`
- `struct TestkitSuite`

## Constants

`TESTKIT_RNG_MODULUS`

## Functions

55 top-level functions. Methods on the types above are documented by their declarations in `std/testkit.yev` and by `yevc doc std/testkit.yev`.

```text
fn testkit_rng_new(seed: Int) -> TestkitRng
fn testkit_rng_reseed(rng: &mut TestkitRng, seed: Int) -> Unit
fn testkit_rng_next(rng: &mut TestkitRng) -> Int
fn testkit_rng_range(rng: &mut TestkitRng, lo: Int, hi: Int) -> Int
fn testkit_rng_range_inclusive(rng: &mut TestkitRng, lo: Int, hi: Int) -> Int
fn testkit_rng_float01(rng: &mut TestkitRng) -> Float
fn testkit_rng_bool(rng: &mut TestkitRng) -> Bool
fn testkit_rng_shuffle_ints(rng: &mut TestkitRng, xs: &mut List<Int>) -> Unit
fn testkit_rng_pick_int(rng: &mut TestkitRng, xs: &List<Int>) -> Option<Int>
fn testkit_alphabet_chars(s: &String) -> List<String>
fn testkit_rng_string(rng: &mut TestkitRng, len: Int, alphabet: &String) -> String
fn testkit_copy(s: &String) -> String
fn testkit_suite_new(name: &String, seed: Int) -> TestkitSuite
fn testkit_group(suite: &mut TestkitSuite, name: &String) -> Unit
fn testkit_qualified(suite: &TestkitSuite, name: &String) -> String
fn testkit_record(suite: &mut TestkitSuite, name: &String, ok: Bool, detail: &String) -> Bool
fn testkit_assert(suite: &mut TestkitSuite, name: &String, condition: Bool) -> Bool
fn testkit_assert_true(suite: &mut TestkitSuite, name: &String, condition: Bool) -> Bool
fn testkit_assert_false(suite: &mut TestkitSuite, name: &String, condition: Bool) -> Bool
fn testkit_assert_eq_int(suite: &mut TestkitSuite, name: &String, got: Int, want: Int) -> Bool
fn testkit_assert_ne_int(suite: &mut TestkitSuite, name: &String, got: Int, unwanted: Int) -> Bool
fn testkit_assert_eq_string(suite: &mut TestkitSuite, name: &String, got: &String, want: &String) -> Bool
fn testkit_contains(s: &String, needle: &String) -> Bool
fn testkit_assert_contains(suite: &mut TestkitSuite, name: &String, haystack: &String, needle: &String) -> Bool
fn testkit_abs_float(x: Float) -> Float
fn testkit_assert_near(suite: &mut TestkitSuite, name: &String, got: Float, want: Float, tolerance: Float) -> Bool
fn testkit_assert_in_range(suite: &mut TestkitSuite, name: &String, value: Int, lo: Int, hi: Int) -> Bool
fn testkit_assert_list_int_eq(suite: &mut TestkitSuite, name: &String, got: &List<Int>, want: &List<Int>) -> Bool
fn testkit_skip(suite: &mut TestkitSuite, name: &String, reason: &String) -> Unit
fn testkit_for_all_int(suite: &mut TestkitSuite, name: &String, count: Int, lo: Int, hi: Int, predicate: fn(Int) -> Bool) -> Bool
fn testkit_next_int(suite: &mut TestkitSuite, lo: Int, hi: Int) -> Int
fn testkit_total(suite: &TestkitSuite) -> Int
fn testkit_is_green(suite: &TestkitSuite) -> Bool
fn testkit_exit_code(suite: &TestkitSuite) -> Int
fn testkit_pass_rate_milli(suite: &TestkitSuite) -> Int
fn testkit_report(suite: &TestkitSuite) -> String
fn testkit_assert_ne_string(suite: &mut TestkitSuite, name: &String, got: &String, unwanted: &String) -> Bool
fn testkit_starts_with(s: &String, prefix: &String) -> Bool
fn testkit_assert_starts_with(suite: &mut TestkitSuite, name: &String, s: &String, prefix: &String) -> Bool
fn testkit_assert_ends_with(suite: &mut TestkitSuite, name: &String, s: &String, suffix: &String) -> Bool
fn testkit_assert_list_string_eq(suite: &mut TestkitSuite, name: &String, got: &List<String>, want: &List<String>) -> Bool
fn testkit_assert_option_int_eq(suite: &mut TestkitSuite, name: &String, got: Option<Int>, want: Option<Int>) -> Bool
fn testkit_assert_in_range_float(suite: &mut TestkitSuite, name: &String, value: Float, lo: Float, hi: Float) -> Bool
fn testkit_assert_sorted_ints(suite: &mut TestkitSuite, name: &String, xs: &List<Int>) -> Bool
fn testkit_assert_unique_ints(suite: &mut TestkitSuite, name: &String, xs: &List<Int>) -> Bool
fn testkit_assert_snapshot(suite: &mut TestkitSuite, name: &String, got: &String, want: &String) -> Bool
fn testkit_for_all_string(suite: &mut TestkitSuite, name: &String, count: Int, len: Int, alphabet: &String, predicate: fn(&String) -> Bool) -> Bool
fn testkit_shrink_failing_int(value: Int, predicate: fn(Int) -> Bool) -> Int
fn testkit_eventually(suite: &mut TestkitSuite, name: &String, timeout_ms: Int, condition: fn() -> Bool) -> Bool
fn testkit_time_ms(body: fn() -> Int) -> (Int, Int)
fn testkit_rng_int_list(rng: &mut TestkitRng, n: Int, lo: Int, hi: Int) -> List<Int>
fn testkit_rng_pick_string(rng: &mut TestkitRng, xs: &List<String>) -> Option<String>
fn testkit_absorb(suite: &mut TestkitSuite, other: &TestkitSuite) -> Unit
fn testkit_assert_list_int_contains(suite: &mut TestkitSuite, name: &String, xs: &List<Int>, want: Int) -> Bool
fn testkit_assert_option_string_eq(suite: &mut TestkitSuite, name: &String, got: Option<String>, want: Option<String>) -> Bool
```
