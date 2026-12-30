# `std/test.yev`

YEV standard library: yev.test (spec chapter 20.15,
testing and observability; ch.23 test kinds; Mobile
Extensions 11.1 mandatory test kinds, 11 snapshot/fuzz
tools).

The catalog surface, pinned to this language (spec ch.20:
signatures are preliminary and are pinned here):

test(name, body), suite(name, body),
assertTrue(value), assertFalse(value),
assertEqual(actual, expected), assertThrows(operation),
assertSnapshot(value), propertyTest(generator, body),
fuzz(target), benchmark(name, body),
mock<T>(), fake<T>(), fixture(name, setup)

Pinning decisions, stated plainly:
* There is no hidden global test registry. suite(name,
body) creates a TestContext and hands it to body;
test(ctx, name, body) and every assertion take that
context (assertTrue(ctx, value), or ctx.assertTrue(v)).
Assertions record outcomes and never abort the run, so
one failure never hides the rest; a test with no
assertions is a failure, an empty suite is not green,
and skips alone are not green.
* assertThrows(operation) takes an operation returning
Result<T, E> -- "throws" in YEV is a typed Result (the
same pinning as yev.io). A panic is by design
unrecoverable in-process (spec 12.4, exit 101), so
expecting a panic is a runner-level check: a test file
that must panic is run by `yevc test` / the harness
and its exit code and stderr are the assertion. This
unit never pretends to catch a panic.
* assertEqual<T> is for scalar and String values (the
types with value equality); lists and structs use the
typed assertEqualListInt / assertEqualListString /
field-wise assertions, floats use assertNear (NaN is
never equal, including to itself).
* assertSnapshot(ctx, name, value) compares against a
golden file <snapshot_dir>/<name>.snap. A missing
snapshot is a failure, not a silent creation; writing
snapshots requires update mode (ctx.update_snapshots
or YEV_UPDATE_SNAPSHOTS=1), so CI cannot bless its own
output. assertSnapshotNear adds a line-similarity
threshold for outputs with tolerated drift (the text
analogue of the Mobile snapshot diff threshold).
* propertyTest(generator, body) is deterministic: the
suite seed drives generation, a failure reports seed +
case index, and replaying the same seed regenerates
the same inputs. Typed helpers (Int/String/List<Int>)
shrink counterexamples via std/proptest.yev. Passing
N cases is evidence, not proof, and the report says so
by naming the case count and seed.
* fuzz(target) is seeded mutation fuzzing over a corpus
with dictionary tokens, splicing and a minimiser for
the failing input. It has no coverage feedback --
coverage guidance needs compiler instrumentation,
which is tooling (ch.23), not this library; the result
never claims coverage it did not measure.
* benchmark(name, body) warms up, calibrates batch size
against the monotonic clock, and reports min/median/
mean/p95/max ns-per-op over samples plus the method
(batching, sample count, checksum of body results so
the work cannot be optimised away silently). The
clock resolution is milliseconds, made honest by
batching each sample to at least ~20ms.
* mock<T>() / fake<T>(): YEV has no runtime interface
generation, so these are typed test doubles, not
generated proxies. Mock<T> is a recording stub with a
queue of stubbed returns and call verification;
Fake<T> is a working in-memory keyed store (the
repository-fake pattern). A trait-shaped double is
written by hand against the trait, using these for
recording and storage.
* fixture(name, setup) builds a fresh value per run and
always runs teardown afterwards (assertions record,
they do not abort, so teardown is not skipped on a
failed assertion; a panic still ends the process).
The shared form sets up once and is closed explicitly.

Effect / errors / cost / permissions (ch.20 general rule):
assertions and runners are in-memory; snapshots read/write
golden files under the process's own permissions;
benchmark/fuzz/property run caller code repeatedly, so
their cost is the body's cost times the case count, and a
body that hangs hangs the suite (per-file timeouts are
`yevc test`'s job, YEV_TEST_TIMEOUT_MS). No network, no
ambient authority beyond the snapshot directory.

## Status

**(2) complete except deferred device/platform proof** — component `log/test`; audit basis: closure16-d (2) list #21. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/test.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/test.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/test.yev (see docs/std/test.md).
// Build and run: yevc run examples/std/test.yev
// Expected stdout:
// passed=2
// failed=0
import "../../std/test.yev";

fn checks(ctx: & mut TestContext) -> Unit {
    assertTrue(ctx, 1 + 1 == 2);
    assertFalse(ctx, 1 == 2);
}

fn main() -> Int {
    let report = suite(&"arithmetic", checks);
    println("passed=" + to_string(report.passed));
    println("failed=" + to_string(report.failed));
    return 0;
}
```

Output:

```output
passed=2
failed=0
```

## Types

- `struct TestContext`
- `struct TestReport`
- `struct FuzzResult`
- `struct BenchmarkResult`
- `struct Mock`
- `struct Fake`
- `struct Fixture`

## Functions

77 top-level functions. Methods on the types above are documented by their declarations in `std/test.yev` and by `yevc doc std/test.yev`.

```text
fn test_slice_boundary(data: &String, at: Int) -> Bool
fn test_byte_slice(data: &String, start: Int, end: Int) -> String
fn test_context_new(name: &String, seed: Int) -> TestContext
fn test_contains(haystack: &String, needle: &String) -> Bool
fn test_record(ctx: &mut TestContext, name: &String, ok: Bool, detail: &String) -> Bool
fn suite(name: &String, body: fn(&mut TestContext) -> Unit) -> TestReport
fn suite_seeded(name: &String, seed: Int, body: fn(&mut TestContext) -> Unit) -> TestReport
fn test_report(ctx: &TestContext) -> TestReport
fn test(ctx: &mut TestContext, name: &String, body: fn(&mut TestContext) -> Unit) -> Bool
fn test_skip(ctx: &mut TestContext, name: &String, reason: &String) -> Unit
fn assertTrue(ctx: &mut TestContext, value: Bool) -> Bool
fn assertFalse(ctx: &mut TestContext, value: Bool) -> Bool
fn assert_true_named(ctx: &mut TestContext, name: &String, value: Bool) -> Bool
fn assertEqual<T>(ctx: &mut TestContext, actual: &T, expected: &T) -> Bool
fn assertNotEqual<T>(ctx: &mut TestContext, actual: &T, expected: &T) -> Bool
fn assertEqualInt(ctx: &mut TestContext, actual: Int, expected: Int) -> Bool
fn assertEqualString(ctx: &mut TestContext, actual: &String, expected: &String) -> Bool
fn assertEqualBool(ctx: &mut TestContext, actual: Bool, expected: Bool) -> Bool
fn assertNear(ctx: &mut TestContext, actual: Float, expected: Float, tolerance: Float) -> Bool
fn assertEqualListInt(ctx: &mut TestContext, actual: &List<Int>, expected: &List<Int>) -> Bool
fn assertEqualListString(ctx: &mut TestContext, actual: &List<String>, expected: &List<String>) -> Bool
fn assertContains(ctx: &mut TestContext, haystack: &String, needle: &String) -> Bool
fn assertThrows<T, E>(ctx: &mut TestContext, operation: fn() -> Result<T, E>) -> Bool
fn assertOk<T, E>(ctx: &mut TestContext, operation: fn() -> Result<T, E>) -> Option<T>
fn assertSome<T>(ctx: &mut TestContext, value: Option<T>) -> Option<T>
fn assertNone<T>(ctx: &mut TestContext, value: Option<T>) -> Bool
fn assertEventually(ctx: &mut TestContext, name: &String, timeout_ms: Int, condition: fn() -> Bool) -> Bool
fn test_snapshot_name_ok(name: &String) -> Bool
fn test_snapshot_path(ctx: &TestContext, name: &String) -> String
fn test_first_diff_line(actual: &String, expected: &String) -> Int
fn test_line_similarity_milli(actual: &String, expected: &String) -> Int
fn test_split_lines(s: &String) -> List<String>
fn assertSnapshot(ctx: &mut TestContext, name: &String, value: &String) -> Bool
fn assertSnapshotNear(ctx: &mut TestContext, name: &String, value: &String, similarity_milli: Int) -> Bool
fn propertyTest<T>(ctx: &mut TestContext, name: &String, generator: fn(&mut TestkitRng, Int) -> T, body: fn(&T) -> Bool) -> Bool
fn propertyTestCases<T>(ctx: &mut TestContext, name: &String, cases: Int, generator: fn(&mut TestkitRng, Int) -> T, body: fn(&T) -> Bool) -> Bool
fn propertyTestInt(ctx: &mut TestContext, name: &String, lo: Int, hi: Int, body: fn(Int) -> Bool) -> Bool
fn propertyTestString(ctx: &mut TestContext, name: &String, alphabet: &String, max_len: Int, body: fn(&String) -> Bool) -> Bool
fn propertyTestListInt(ctx: &mut TestContext, name: &String, lo: Int, hi: Int, max_len: Int, body: fn(&List<Int>) -> Bool) -> Bool
fn test_join_pieces(parts: List<String>) -> String
fn test_escape(s: &String) -> String
fn test_fuzz_dictionary() -> List<String>
fn test_fuzz_mutate(rng: &mut TestkitRng, input: &String, pool: &List<String>) -> String
fn test_fuzz_minimize(input: &String, target: fn(&String) -> Bool) -> String
fn fuzz(ctx: &mut TestContext, name: &String, corpus: &List<String>, iterations: Int, target: fn(&String) -> Bool) -> Bool
fn fuzz_run(name: &String, corpus: &List<String>, iterations: Int, seed: Int, target: fn(&String) -> Bool) -> FuzzResult
fn test_sorted_ints(xs: &List<Int>) -> List<Int>
fn test_percentile_sorted(sorted: &List<Int>, percent: Int) -> Int
fn test_bench_stats(name: &String, per_op_ns: &List<Int>, iterations_per_sample: Int, warmup_iterations: Int, total_ms: Int, checksum: Int) -> BenchmarkResult
fn benchmark(name: &String, body: fn() -> Int) -> BenchmarkResult
fn benchmark_samples(name: &String, samples_wanted: Int, body: fn() -> Int) -> BenchmarkResult
fn benchmark_report(result: &BenchmarkResult) -> String
fn assertBenchmark(ctx: &mut TestContext, name: &String, body: fn() -> Int, budget_ns_per_op: Int) -> BenchmarkResult
fn mock<T: Default>() -> Mock<T>
fn mock_named<T: Default>(name: &String) -> Mock<T>
fn mock_with<T>(value: T) -> Mock<T>
fn mock_expect<T>(m: &mut Mock<T>, value: T) -> Unit
fn mock_strict<T>(m: &mut Mock<T>, strict: Bool) -> Unit
fn mock_call<T: Clone>(m: &mut Mock<T>, arg: &String) -> T
fn mock_calls<T>(m: &Mock<T>) -> Int
fn mock_unexpected<T>(m: &Mock<T>) -> Int
fn mock_verify<T>(ctx: &mut TestContext, m: &Mock<T>, expected_calls: Int) -> Bool
fn mock_verify_arg<T>(ctx: &mut TestContext, m: &Mock<T>, index: Int, expected_arg: &String) -> Bool
fn fake<T>() -> Fake<T>
fn fake_named<T>(name: &String) -> Fake<T>
fn fake_index<T>(f: &Fake<T>, key: &String) -> Int
fn fake_put<T>(f: &mut Fake<T>, key: &String, value: T) -> Unit
fn fake_get<T: Clone>(f: &mut Fake<T>, key: &String) -> Option<T>
fn fake_remove<T>(f: &mut Fake<T>, key: &String) -> Bool
fn fake_contains<T>(f: &Fake<T>, key: &String) -> Bool
fn fake_len<T>(f: &Fake<T>) -> Int
fn fake_keys<T>(f: &Fake<T>) -> List<String>
fn fixture<T>(name: &String, setup: fn() -> T) -> Fixture<T>
fn fixture_with_teardown<T>(name: &String, setup: fn() -> T, teardown: fn(&mut T) -> Unit) -> Fixture<T>
fn fixture_run<T>(ctx: &mut TestContext, fx: &mut Fixture<T>, body: fn(&mut TestContext, &mut T) -> Unit) -> Bool
fn fixture_run_shared<T>(ctx: &mut TestContext, fx: &mut Fixture<T>, body: fn(&mut TestContext, &mut T) -> Unit) -> Bool
fn fixture_close<T>(fx: &mut Fixture<T>) -> Bool
```
