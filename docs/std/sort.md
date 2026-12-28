# `std/sort.yev`

YEV standard library: sorting and searching (written in YEV).
Lists are sorted in place through &mut; search returns an index or -1.

## Status

**(3) not yet complete in the documents' full sense** — component `sort`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/sort.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/sort.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/sort.yev (see docs/std/sort.md).
// Build and run: yevc run examples/std/sort.yev
// Expected stdout:
// sorted=1,2,5,7,9
// first=ali
import "../../std/sort.yev";

fn main() -> Int {
    var xs = [5, 2, 9, 1, 7];
    sort_ints(&mut xs);
    println("sorted=" + to_string(xs[0]) + "," + to_string(xs[1]) + "," + to_string(xs[2]) + ","
        + to_string(xs[3]) + "," + to_string(xs[4]));
    var names = ["sara", "ali", "omar"];
    sort_strings(&mut names);
    println("first=" + names[0]);
    return 0;
}
```

Output:

```output
sorted=1,2,5,7,9
first=ali
```

## Types

- `struct SortSearchResult`

## Functions

89 top-level functions. Methods on the types above are documented by their declarations in `std/sort.yev` and by `yevc doc std/sort.yev`.

```text
fn string_compare(a: &String, b: &String) -> Int
fn sort_swap_ints(xs: &mut List<Int>, i: Int, j: Int) -> Unit
fn sort_ints_insertion(xs: &mut List<Int>, lo: Int, hi: Int) -> Unit
fn sort_ints_range(xs: &mut List<Int>, lo: Int, hi: Int, depth: Int) -> Unit
fn sort_ints(xs: &mut List<Int>) -> Unit
fn sort_swap_strings(xs: &mut List<String>, i: Int, j: Int) -> Unit
fn sort_strings_insertion(xs: &mut List<String>, lo: Int, hi: Int) -> Unit
fn sort_strings_range(xs: &mut List<String>, lo: Int, hi: Int, depth: Int) -> Unit
fn sort_strings(xs: &mut List<String>) -> Unit
fn reverse_ints(xs: &mut List<Int>) -> Unit
fn reverse_strings(xs: &mut List<String>) -> Unit
fn sort_ints_desc(xs: &mut List<Int>) -> Unit
fn sort_strings_desc(xs: &mut List<String>) -> Unit
fn is_sorted_ints(xs: &List<Int>) -> Bool
fn is_sorted_strings(xs: &List<String>) -> Bool
fn binary_search_int(xs: &List<Int>, target: Int) -> Int
fn binary_search_string(xs: &List<String>, target: &String) -> Int
fn index_of_int(xs: &List<Int>, target: Int) -> Int
fn index_of_string(xs: &List<String>, target: &String) -> Int
fn contains_int(xs: &List<Int>, target: Int) -> Bool
fn contains_string(xs: &List<String>, target: &String) -> Bool
fn dedup_ints(xs: &List<Int>) -> List<Int>
fn dedup_strings(xs: &List<String>) -> List<String>
fn sort_lower_bound_int(xs: &List<Int>, target: Int) -> Int
fn sort_upper_bound_int(xs: &List<Int>, target: Int) -> Int
fn sort_lower_bound_string(xs: &List<String>, target: &String) -> Int
fn sort_upper_bound_string(xs: &List<String>, target: &String) -> Int
fn sort_count_in_sorted_int(xs: &List<Int>, target: Int) -> Int
fn sort_kth_smallest_int(xs: &List<Int>, k: Int) -> Option<Int>
fn sort_smallest_n_ints(xs: &List<Int>, n: Int) -> List<Int>
fn is_sorted_desc_ints(xs: &List<Int>) -> Bool
fn sort_pairs_by_key(keys: &mut List<Int>, values: &mut List<String>) -> Bool
fn sort_strings_by_length(xs: &mut List<String>) -> Unit
fn sort_floats(xs: &mut List<Float>) -> Unit
fn sort_merge_sorted_ints(a: &List<Int>, b: &List<Int>) -> List<Int>
fn sort_intersection_sorted_ints(a: &List<Int>, b: &List<Int>) -> List<Int>
fn sort_union_sorted_ints(a: &List<Int>, b: &List<Int>) -> List<Int>
fn sort_rotate_ints(xs: &mut List<Int>, k: Int) -> Unit
fn sort_next_permutation_ints(xs: &mut List<Int>) -> Bool
fn sort_argsort_ints(xs: &List<Int>) -> List<Int>
fn sort_is_permutation_ints(a: &List<Int>, b: &List<Int>) -> Bool
fn sort_binary_search_int_result(xs: &List<Int>, target: Int) -> SortSearchResult
fn sort_binary_search_string_result(xs: &List<String>, target: &String) -> SortSearchResult
fn sort_count_in_sorted_string(xs: &List<String>, target: &String) -> Int
fn sort_ints_stable(xs: &mut List<Int>) -> Unit
fn sort_strings_stable(xs: &mut List<String>) -> Unit
fn sort_by<T>(xs: &mut List<T>, cmp: fn(&T, &T) -> Int) -> Unit
fn sorted_by<T>(xs: &List<T>, cmp: fn(&T, &T) -> Int) -> List<T>
fn sort_binary_search_by<T>(xs: &List<T>, target: &T, cmp: fn(&T, &T) -> Int) -> SortSearchResult
fn sort_float_total_compare(a: Float, b: Float) -> Int
fn sort_floats_total(xs: &mut List<Float>) -> Unit
fn reverse_floats(xs: &mut List<Float>) -> Unit
fn sort_floats_desc(xs: &mut List<Float>) -> Unit
fn is_sorted_floats(xs: &List<Float>) -> Bool
fn sort_lower_bound_float(xs: &List<Float>, target: Float) -> Int
fn sort_upper_bound_float(xs: &List<Float>, target: Float) -> Int
fn sort_binary_search_float_result(xs: &List<Float>, target: Float) -> SortSearchResult
fn sort_argsort_strings(xs: &List<String>) -> List<Int>
fn sort_argsort_floats(xs: &List<Float>) -> List<Int>
fn sort_distinct_ints(xs: &List<Int>) -> List<Int>
fn sort_distinct_strings(xs: &List<String>) -> List<String>
fn sort_largest_n_ints(xs: &List<Int>, n: Int) -> List<Int>
fn sort_median_int(xs: &List<Int>) -> Option<Float>
fn sort_merge_sorted_strings(a: &List<String>, b: &List<String>) -> List<String>
fn sort_intersection_sorted_strings(a: &List<String>, b: &List<String>) -> List<String>
fn sort_union_sorted_strings(a: &List<String>, b: &List<String>) -> List<String>
fn sort_rotate_strings(xs: &mut List<String>, k: Int) -> Unit
fn sort_prev_permutation_ints(xs: &mut List<Int>) -> Bool
fn sort_index_merge_by<T>(xs: &List<T>, order: &mut List<Int>, cmp: fn(&T, &T) -> Int) -> Unit
fn sort_identity_order(n: Int) -> List<Int>
fn sort_by_fast<T>(xs: &mut List<T>, cmp: fn(&T, &T) -> Int) -> Unit
fn sorted_by_fast<T>(xs: &List<T>, cmp: fn(&T, &T) -> Int) -> List<T>
fn sort_argsort_by<T>(xs: &List<T>, cmp: fn(&T, &T) -> Int) -> List<Int>
fn sort_by_key_int<T>(xs: &mut List<T>, key: fn(&T) -> Int) -> Unit
fn sort_cmp_ints_asc(a: &Int, b: &Int) -> Int
fn sort_cmp_strings_asc(a: &String, b: &String) -> Int
fn sort_cmp_floats_asc(a: &Float, b: &Float) -> Int
fn sort_by_key_string<T>(xs: &mut List<T>, key: fn(&T) -> String) -> Unit
fn sort_by_key_float<T>(xs: &mut List<T>, key: fn(&T) -> Float) -> Unit
fn sort_ints_radix(xs: &mut List<Int>) -> Unit
fn sort_floats_fast(xs: &mut List<Float>) -> Unit
fn sort_argsort_ints_fast(xs: &List<Int>) -> List<Int>
fn sort_argsort_strings_fast(xs: &List<String>) -> List<Int>
fn sort_cmp_floats_total(a: &Float, b: &Float) -> Int
fn sort_argsort_floats_fast(xs: &List<Float>) -> List<Int>
fn sort_codepoint_len(s: &String) -> Int
fn sort_strings_by_codepoint_length(xs: &mut List<String>) -> Unit
fn sort_group_runs_ints(xs: &List<Int>) -> List<(Int, Int)>
fn sort_group_runs_strings(xs: &List<String>) -> List<(String, Int)>
```
