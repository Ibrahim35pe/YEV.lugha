# `std/generator.yev`

YEV standard library: lazy generator combinators
(spec 8.2 Generator Functions, 10.2 lazy sequences /
generators, 13 Stream). Every combinator is itself a
`lazy generator fn`, so composition stays pull-based:
nothing is produced until the consumer pulls, infinite
sources work with gen_take, and closing/breaking out of
the composed generator closes the whole chain (producer
defers run, innermost first as each `for` unwinds).

Function arguments are plain fn values (named functions
or closures). There is no async generator: a lazy
generator already runs its producer on its own thread
(see docs/LANG_WAVE.md); bridging to Stream is
gen_to_stream below, which forwards values over a
channel from the producer thread.

## Status

**(3) not yet complete in the documents' full sense** — component `generator`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/generator.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/generator.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/generator.yev (see docs/std/generator.md).
// Build and run: yevc run examples/std/generator.yev
// Expected stdout:
// total=120
// count=5
import "../../std/generator.yev";

fn square(x: Int) -> Int {
    return x * x;
}

fn is_even(x: &Int) -> Bool {
    return x % 2 == 0;
}

fn add(a: Int, b: Int) -> Int {
    return a + b;
}

fn main() -> Int {
    let total = gen_fold(
        gen_take(gen_map(gen_filter(gen_range(0, 1000000, 1), is_even), square), 5),
        0,
        add
    );
    println("total=" + to_string(total));
    println("count=" + to_string(gen_count(gen_take(gen_range(0, 100, 1), 5))));
    return 0;
}
```

Output:

```output
total=120
count=5
```

## Types

- `struct GenPair`

## Functions

12 top-level functions. Methods on the types above are documented by their declarations in `std/generator.yev` and by `yevc doc std/generator.yev`.

```text
fn gen_fold<T, S>(src: Generator<T>, seed: S, step: fn(S, T) -> S) -> S
fn gen_count<T>(src: Generator<T>) -> Int
fn gen_any<T>(src: Generator<T>, pred: fn(&T) -> Bool) -> Bool
fn gen_all<T>(src: Generator<T>, pred: fn(&T) -> Bool) -> Bool
fn gen_find<T>(src: Generator<T>, pred: fn(&T) -> Bool) -> Option<T>
fn gen_to_stream<T>(src: Generator<T>, capacity: Int, token: CancelToken) -> Stream<T>
fn gen_async_cap(capacity: Int) -> Int
fn gen_async_range(start: Int, end: Int, step: Int, delay_ms: Int, capacity: Int, token: CancelToken) -> Stream<Int>
fn gen_async_map<T, U>(src: Stream<T>, f: fn(T) -> U, capacity: Int, token: CancelToken) -> Stream<U>
fn gen_async_filter<T>(src: Stream<T>, keep: fn(&T) -> Bool, capacity: Int, token: CancelToken) -> Stream<T>
fn gen_async_take<T>(src: Stream<T>, count: Int, capacity: Int, token: CancelToken) -> Stream<T>
fn gen_async_collect<T>(src: Stream<T>) -> List<T>
```
