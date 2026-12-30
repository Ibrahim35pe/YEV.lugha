# `std/proptest.yev`

YEV property-based testing engine (written in YEV):
generators, shrinking, seed reproducibility and
counterexample reporting, in the QuickCheck/Hypothesis
tradition, integrated with std/testkit.yev.

Honest scope: a property that passes `cases` generated
inputs is evidence, not proof; the report says how many
cases ran and with which seed, never "proven". Shrinking
is a heuristic search for a smaller failing input: for
integers it binary-searches toward the simplest value in
range, so the result is locally minimal (the next simpler
neighbour passes) but not a proven global minimum for
non-monotonic predicates. Lists/strings shrink by chunk
removal plus element/character simplification. Generation
is edge-biased: the first cases are the range edges
(lo, hi-1, 0, 1, -1, ...), then seeded random values, so
boundary bugs fail fast and deterministically. The same
seed always generates the same sequence; a failure report
carries seed + case index, and prop_replay_* regenerates
the exact original failing input. Stage 7 adds
stateful/model-based testing, a failure database and
bucket-coverage-guided corpus feedback (value buckets,
not instrumented code coverage). Closure batch 16:
`yevc test` discovers zero-argument
`fn prop_*() -> PropResult` in src/, lib/ and
tests/, runs each in its own process and prints
this report; prop_assert into a testkit suite
remains available.

## Status

**(3) not yet complete in the documents' full sense** — component `proptest`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/proptest.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/proptest.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/proptest.yev (see docs/std/proptest.md).
// Build and run: yevc run examples/std/proptest.yev
// Expected stdout:
// property addition commutes: PASS cases=100 discarded=0 seed=42
// edges=5
import "../../std/proptest.yev";

fn main() -> Int {
    let config = prop_config_cases(42, 100);
    let result = prop_pass_result(&"addition commutes", &config, 100, 0);
    println(prop_result_report(&result));
    println("edges=" + to_string(prop_int_edges(0, 10).len()));
    return 0;
}
```

Output:

```output
property addition commutes: PASS cases=100 discarded=0 seed=42
edges=5
```

## Types

- `struct PropConfig`
- `struct PropResult`
- `struct PropPredInt`
- `struct PropPredListInt`
- `struct PropPredString`
- `struct PropPredPairInt`
- `struct PropStateful`
- `struct PropFailure`
- `struct PropPredRecord`

## Functions

51 top-level functions. Methods on the types above are documented by their declarations in `std/proptest.yev` and by `yevc doc std/proptest.yev`.

```text
fn prop_config(seed: Int) -> PropConfig
fn prop_config_cases(seed: Int, cases: Int) -> PropConfig
fn prop_result_report(r: &PropResult) -> String
fn prop_assert(suite: &mut TestkitSuite, r: &PropResult) -> Bool
fn prop_copy(s: &String) -> String
fn prop_copy_list(xs: &List<Int>) -> List<Int>
fn prop_fail_result(name: &String, cfg: &PropConfig, cases_run: Int, discarded: Int, failure_case: Int, original: String, counterexample: String, shrink_steps: Int, replay: String) -> PropResult
fn prop_pass_result(name: &String, cfg: &PropConfig, cases_run: Int, discarded: Int) -> PropResult
fn prop_gave_up_result(name: &String, cfg: &PropConfig, cases_run: Int, discarded: Int, reason: &String) -> PropResult
fn prop_int_midpoint(a: Int, b: Int) -> Int
fn prop_int_adjacent(a: Int, b: Int) -> Bool
fn prop_int_edges(lo: Int, hi: Int) -> List<Int>
fn prop_gen_int(rng: &mut TestkitRng, lo: Int, hi: Int, case_index: Int) -> Int
fn prop_gen_bool(rng: &mut TestkitRng, case_index: Int) -> Bool
fn prop_gen_float(rng: &mut TestkitRng, lo: Float, hi: Float, case_index: Int) -> Float
fn prop_alphabet_chars(s: &String) -> List<String>
fn prop_gen_string(rng: &mut TestkitRng, alphabet: &String, max_len: Int, case_index: Int) -> String
fn prop_gen_list_int(rng: &mut TestkitRng, lo: Int, hi: Int, max_len: Int, case_index: Int) -> List<Int>
fn prop_gen_choice_int(rng: &mut TestkitRng, xs: &List<Int>, case_index: Int) -> Option<Int>
fn prop_show_list_int(xs: &List<Int>) -> String
fn prop_int_target(lo: Int, hi: Int) -> Int
fn prop_shrink_int(value: Int, lo: Int, hi: Int, predicate: fn(Int) -> Bool, max_steps: Int) -> (Int, Int)
fn prop_shrink_int_with(value: Int, lo: Int, hi: Int, pred: &PropPredInt, max_steps: Int) -> (Int, Int)
fn prop_shrink_int_filtered(value: Int, lo: Int, hi: Int, assume: &PropPredInt, pred: &PropPredInt, max_steps: Int) -> (Int, Int)
fn prop_shrink_list_int(xs: &List<Int>, lo: Int, hi: Int, predicate: fn(&List<Int>) -> Bool, max_steps: Int) -> (List<Int>, Int)
fn prop_shrink_list_int_with(xs: &List<Int>, lo: Int, hi: Int, pred: &PropPredListInt, max_steps: Int) -> (List<Int>, Int)
fn prop_shrink_string(s: &String, alphabet: &String, predicate: fn(&String) -> Bool, max_steps: Int) -> (String, Int)
fn prop_join_chars(chars: &List<String>, from: Int, to: Int) -> String
fn prop_shrink_string_with(s: &String, alphabet: &String, pred: &PropPredString, max_steps: Int) -> (String, Int)
fn prop_shrink_pair_int(pred: &PropPredPairInt, a: Int, b: Int, lo: Int, hi: Int, max_steps: Int) -> (Int, Int, Int)
fn prop_for_all_int(cfg: &PropConfig, name: &String, lo: Int, hi: Int, predicate: fn(Int) -> Bool) -> PropResult
fn prop_for_all_int_filtered(cfg: &PropConfig, name: &String, lo: Int, hi: Int, assume: fn(Int) -> Bool, predicate: fn(Int) -> Bool) -> PropResult
fn prop_for_all_pair_int(cfg: &PropConfig, name: &String, lo: Int, hi: Int, predicate: fn(Int, Int) -> Bool) -> PropResult
fn prop_for_all_list_int(cfg: &PropConfig, name: &String, lo: Int, hi: Int, max_len: Int, predicate: fn(&List<Int>) -> Bool) -> PropResult
fn prop_for_all_string(cfg: &PropConfig, name: &String, alphabet: &String, max_len: Int, predicate: fn(&String) -> Bool) -> PropResult
fn prop_for_all_float(cfg: &PropConfig, name: &String, lo: Float, hi: Float, predicate: fn(Float) -> Bool) -> PropResult
fn prop_for_all_bool(cfg: &PropConfig, name: &String, predicate: fn(Bool) -> Bool) -> PropResult
fn prop_replay_int(seed: Int, case_index: Int, lo: Int, hi: Int) -> Int
fn prop_replay_list_int(seed: Int, case_index: Int, lo: Int, hi: Int, max_len: Int) -> List<Int>
fn prop_replay_string(seed: Int, case_index: Int, alphabet: &String, max_len: Int) -> String
fn prop_stateful_fails(model: &PropStateful, initial: Int, commands: &List<Int>) -> Bool
fn prop_commands_text(commands: &List<Int>) -> String
fn prop_shrink_commands(model: &PropStateful, initial: Int, commands: &List<Int>, max_steps: Int) -> List<Int>
fn prop_run_stateful(name: &String, cfg: &PropConfig, initial: Int, command_kinds: Int, max_commands: Int, model: &PropStateful) -> PropResult
fn prop_db_escape(s: &String) -> String
fn prop_db_unescape(s: &String) -> String
fn prop_failure_db_save(path: &String, result: &PropResult) -> Bool
fn prop_parse_int_text(s: &String) -> Int
fn prop_failure_db_load(path: &String) -> List<PropFailure>
fn prop_run_int_guided(name: &String, cfg: &PropConfig, lo: Int, hi: Int, buckets: Int, pred: &PropPredInt) -> PropResult
fn prop_run_record(name: &String, cfg: &PropConfig, lows: &List<Int>, highs: &List<Int>, pred: &PropPredRecord) -> PropResult
```
