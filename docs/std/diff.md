# `std/diff.yev`

YEV standard library: line diffs and edit distance (written in
YEV).

diff_lines computes a minimal edit script (fewest deleted+inserted
lines) via a longest-common-subsequence dynamic program, so the
script length is optimal, unlike Python difflib's heuristic
SequenceMatcher. On inputs where several minimal scripts exist the
choice may differ from difflib; diff_unified follows difflib's
unified-diff format exactly (headers, hunk ranges, context
grouping), and for unambiguous inputs the output is byte-identical
to difflib.unified_diff.

The DP table is O(n*m) Ints. When n*m would exceed 4,000,000 cells
diff_lines falls back to delete-all + insert-all: still a correct
script (diff_apply reproduces the target), just not minimal. That
bound is deliberate and documented rather than a silent OOM.

## Status

**(3) not yet complete in the documents' full sense** — component `diff`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/diff.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/diff.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/diff.yev (see docs/std/diff.md).
// Build and run: yevc run examples/std/diff.yev
// Expected stdout:
// lcs=2
// similarity_milli=666
// joined=one
// 2
// three
import "../../std/diff.yev";

fn main() -> Int {
    let a = ["one", "two", "three"];
    let b = ["one", "2", "three"];
    println("lcs=" + to_string(diff_lcs_length(&a, &b)));
    println("similarity_milli=" + to_string(diff_similarity_milli(&a, &b)));
    println("joined=" + diff_join_lines(&b));
    return 0;
}
```

Output:

```output
lcs=2
similarity_milli=666
joined=one
2
three
```

## Types

- `struct DiffOp`

## Constants

`DIFF_EQUAL`, `DIFF_DELETE`, `DIFF_INSERT`

## Functions

20 top-level functions. Methods on the types above are documented by their declarations in `std/diff.yev` and by `yevc doc std/diff.yev`.

```text
fn diff_op_clone(op: &DiffOp) -> DiffOp
fn diff_ops_clone(ops: &List<DiffOp>) -> List<DiffOp>
fn diff_split_lines(s: &String) -> List<String>
fn diff_join_lines(lines: &List<String>) -> String
fn diff_lcs_table(a: &List<String>, b: &List<String>) -> List<Int>
fn diff_lcs_length(a: &List<String>, b: &List<String>) -> Int
fn diff_lines(a: &List<String>, b: &List<String>) -> List<DiffOp>
fn diff_texts(a: &String, b: &String) -> List<DiffOp>
fn diff_apply(a: &List<String>, ops: &List<DiffOp>) -> Option<List<String>>
fn diff_count_kind(ops: &List<DiffOp>, kind: Int) -> Int
fn diff_edit_distance_lines(a: &List<String>, b: &List<String>) -> Int
fn diff_similarity_milli(a: &List<String>, b: &List<String>) -> Int
fn diff_format_range(start: Int, length: Int) -> String
fn diff_unified(a: &List<String>, b: &List<String>, context: Int, a_name: &String, b_name: &String) -> String
fn diff_unified_impl(a: &List<String>, b: &List<String>, context: Int, a_name: &String, b_name: &String, a_no_nl: Bool, b_no_nl: Bool) -> String
fn diff_unified_texts(a: &String, b: &String, context: Int, a_name: &String, b_name: &String) -> String
fn diff_codepoints(s: &String) -> List<Int>
fn diff_levenshtein(a: &String, b: &String) -> Int
fn diff_common_prefix_lines(a: &List<String>, b: &List<String>) -> Int
fn diff_common_suffix_lines(a: &List<String>, b: &List<String>) -> Int
```
