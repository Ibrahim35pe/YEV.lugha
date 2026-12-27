# `std/sort_parallel.yev`

YEV standard library: parallel sort (written in YEV)
-- closure batch 11, stages 10-13.

docs/closure-stage10.md named parallel sort as sort's
remainder: "needs a thread-pool surface this unit does
not own". The surface exists in the language (spawn /
Task<T>.join, std/concurrent.yev); what sort.yev lacked
was a unit willing to own it. This unit does:

* sort_parallel_plan(n, workers, threshold) -- the
pure chunking decision: below the threshold (or
with one worker) one chunk, otherwise `workers`
contiguous chunks differing in size by at most one.
* sort_ints_parallel / sort_strings_parallel --
chunk, spawn one task per chunk sorting its own
copy, join in chunk order, k-way merge. The merge
is stable: equal elements keep their original
relative order (chunk order, then position inside
the chunk, whose sort is the stable merge sort).
* sort_argsort_ints_parallel -- parallel stable
argsort over precomputed Int keys, which is how a
generic element type parallel-sorts here: extract
keys once (sort_by_key_int's contract), argsort the
keys in parallel, permute. YEV fn values are
move-only, so a comparator closure cannot be
duplicated into N spawned tasks (the same limit
std/concurrent.yev documents for parallel map);
key extraction is the honest generic path and is
named as such, not faked with a comparator copy.

Workers are clamped to 1..64 and to the element count.
The default threshold (4096) keeps small sorts off the
thread path entirely; *_parallel_ex takes an explicit
threshold so tests (and callers with cheap elements)
can force the parallel path on small inputs.

## Status

**(3) not yet complete in the documents' full sense** — component `sort_parallel`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/sort_parallel.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/sort_parallel.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/sort_parallel.yev (see docs/std/sort_parallel.md).
// Build and run: yevc run examples/std/sort_parallel.yev
// Expected stdout:
// clamped=64
// chunks=2
import "../../std/sort_parallel.yev";

fn main() -> Int {
    println("clamped=" + to_string(sort_parallel_clamp_workers(100, 1000)));
    let plan: List<Int> = [0, 4, 4, 8];
    println("chunks=" + to_string(sort_parallel_chunk_count(&plan)));
    return 0;
}
```

Output:

```output
clamped=64
chunks=2
```

## Constants

`SORT_PARALLEL_DEFAULT_THRESHOLD`, `SORT_PARALLEL_MAX_WORKERS`

## Functions

10 top-level functions. Methods on the types above are documented by their declarations in `std/sort_parallel.yev` and by `yevc doc std/sort_parallel.yev`.

```text
fn sort_parallel_clamp_workers(workers: Int, n: Int) -> Int
fn sort_parallel_plan(n: Int, workers: Int, threshold: Int) -> List<Int>
fn sort_parallel_chunk_count(plan: &List<Int>) -> Int
fn sort_ints_parallel_ex(xs: &mut List<Int>, workers: Int, threshold: Int) -> Unit
fn sort_ints_parallel(xs: &mut List<Int>, workers: Int) -> Unit
fn sort_strings_parallel_ex(xs: &mut List<String>, workers: Int, threshold: Int) -> Unit
fn sort_strings_parallel(xs: &mut List<String>, workers: Int) -> Unit
fn sort_parallel_pairs_sort(pairs: &mut List<Int>) -> Unit
fn sort_argsort_ints_parallel_ex(keys: &List<Int>, workers: Int, threshold: Int) -> List<Int>
fn sort_argsort_ints_parallel(keys: &List<Int>, workers: Int) -> List<Int>
```
