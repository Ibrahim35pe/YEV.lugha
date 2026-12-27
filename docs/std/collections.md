# `std/collections.yev`

YEV standard library: collections (written in YEV).
Simple linear-scan structures over List: correct and dependency-free,
O(n) lookup. The spelled-out element-type maps below predate generics;
the generic Map<K, V> / Set<T> / Seq<T> catalogue surface (spec 20.3)
is further down this file (see docs/closure-collections.md).

## Status

**(1) complete in full here** — component `collections`; audit basis: closure16-d ch.20 (1); closure-collections.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/collections.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/collections.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/collections.yev (see docs/std/collections.md).
// Build and run: yevc run examples/std/collections.yev
// Expected stdout:
// ali=90
// size=2
// has_sara=true
import "../../std/collections.yev";

fn main() -> Int {
    var scores = map_new();
    map_put(&mut scores, &"ali", 90);
    map_put(&mut scores, &"sara", 95);
    println("ali=" + to_string(map_get_or(&scores, &"ali", 0)));
    println("size=" + to_string(map_size(&scores)));
    println("has_sara=" + to_string(map_has(&scores, &"sara")));
    return 0;
}
```

Output:

```output
ali=90
size=2
has_sara=true
```

## Types

- `struct StrIntMap`
- `struct StrStrMap`
- `struct IntSet`
- `struct StrSet`
- `struct IntStack`
- `struct StrStack`
- `struct IntQueue`
- `struct StrQueue`
- `struct IntHeap`
- `struct IntRingBuffer`
- `struct IntDeque`
- `struct StrDeque`
- `struct StrLruCache`
- `struct StrPriorityQueue`
- `enum Ordering`
- `trait Comparable`
- `trait Hashable`
- `struct Map`
- `struct SearchResult`
- `struct SortedList`
- `struct Seq`
- `struct SeqOnceState`
- `struct SeqIterateState`
- `struct SeqRepeatState`
- `struct SeqMapState`
- `struct SeqFilterState`
- `struct SeqTakeState`
- `struct SeqSkipState`
- `struct SeqEnumerateState`
- `struct SeqZipState`
- `struct SeqFlatMapState`
- `struct SeqChunkedState`
- `struct SeqDistinctState`
- `struct SeqScanState`
- `struct Set`
- `struct Range`
- `struct Slice`
- `struct Vector`
- `struct StringView`
- `struct Buffer`

## Functions

261 top-level functions. Methods on the types above are documented by their declarations in `std/collections.yev` and by `yevc doc std/collections.yev`.

```text
fn map_new() -> StrIntMap
fn map_index_keys(keys: &List<String>, key: &String) -> Int
fn map_put(m: &mut StrIntMap, key: &String, value: Int) -> Bool
fn map_get(m: &StrIntMap, key: &String) -> Option<Int>
fn map_get_or(m: &StrIntMap, key: &String, fallback: Int) -> Int
fn map_has(m: &StrIntMap, key: &String) -> Bool
fn map_remove(m: &mut StrIntMap, key: &String) -> Bool
fn map_size(m: &StrIntMap) -> Int
fn map_keys(m: &StrIntMap) -> List<String>
fn map_clear(m: &mut StrIntMap) -> Unit
fn strmap_new() -> StrStrMap
fn strmap_index_keys(keys: &List<String>, key: &String) -> Int
fn strmap_put(m: &mut StrStrMap, key: &String, value: &String) -> Bool
fn strmap_get(m: &StrStrMap, key: &String) -> Option<String>
fn strmap_has(m: &StrStrMap, key: &String) -> Bool
fn strmap_remove(m: &mut StrStrMap, key: &String) -> Bool
fn strmap_size(m: &StrStrMap) -> Int
fn strmap_clear(m: &mut StrStrMap) -> Unit
fn int_set_new() -> IntSet
fn int_set_contains(items: &List<Int>, value: Int) -> Bool
fn int_set_has(s: &IntSet, value: Int) -> Bool
fn int_set_add(s: &mut IntSet, value: Int) -> Bool
fn int_set_remove(s: &mut IntSet, value: Int) -> Bool
fn int_set_size(s: &IntSet) -> Int
fn int_set_clear(s: &mut IntSet) -> Unit
fn str_set_new() -> StrSet
fn str_set_contains(items: &List<String>, value: &String) -> Bool
fn str_set_has(s: &StrSet, value: &String) -> Bool
fn str_set_add(s: &mut StrSet, value: &String) -> Bool
fn str_set_remove(s: &mut StrSet, value: &String) -> Bool
fn str_set_size(s: &StrSet) -> Int
fn str_set_clear(s: &mut StrSet) -> Unit
fn int_stack_new() -> IntStack
fn int_stack_push(s: &mut IntStack, value: Int) -> Unit
fn int_stack_pop(s: &mut IntStack) -> Option<Int>
fn int_stack_peek(s: &IntStack) -> Option<Int>
fn int_stack_size(s: &IntStack) -> Int
fn int_stack_is_empty(s: &IntStack) -> Bool
fn int_stack_clear(s: &mut IntStack) -> Unit
fn str_stack_new() -> StrStack
fn str_stack_push(s: &mut StrStack, value: &String) -> Unit
fn str_stack_pop(s: &mut StrStack) -> Option<String>
fn str_stack_peek(s: &StrStack) -> Option<String>
fn str_stack_size(s: &StrStack) -> Int
fn str_stack_is_empty(s: &StrStack) -> Bool
fn str_stack_clear(s: &mut StrStack) -> Unit
fn int_queue_new() -> IntQueue
fn int_queue_enqueue(q: &mut IntQueue, value: Int) -> Unit
fn int_queue_size(q: &IntQueue) -> Int
fn int_queue_is_empty(q: &IntQueue) -> Bool
fn int_queue_compact(q: &mut IntQueue) -> Unit
fn int_queue_dequeue(q: &mut IntQueue) -> Option<Int>
fn int_queue_peek(q: &IntQueue) -> Option<Int>
fn int_queue_clear(q: &mut IntQueue) -> Unit
fn str_queue_new() -> StrQueue
fn str_queue_enqueue(q: &mut StrQueue, value: &String) -> Unit
fn str_queue_size(q: &StrQueue) -> Int
fn str_queue_is_empty(q: &StrQueue) -> Bool
fn str_queue_compact(q: &mut StrQueue) -> Unit
fn str_queue_dequeue(q: &mut StrQueue) -> Option<String>
fn str_queue_peek(q: &StrQueue) -> Option<String>
fn str_queue_clear(q: &mut StrQueue) -> Unit
fn collections_add_saturating(a: Int, b: Int) -> Int
fn list_sum_int(xs: &List<Int>) -> Int
fn list_min_int(xs: &List<Int>) -> Option<Int>
fn list_max_int(xs: &List<Int>) -> Option<Int>
fn list_average_int(xs: &List<Int>) -> Option<Float>
fn map_values(m: &StrIntMap) -> List<Int>
fn map_merge_into(dst: &mut StrIntMap, src: &StrIntMap) -> Int
fn map_increment(m: &mut StrIntMap, key: &String, delta: Int) -> Int
fn strmap_keys(m: &StrStrMap) -> List<String>
fn strmap_values(m: &StrStrMap) -> List<String>
fn strmap_get_or(m: &StrStrMap, key: &String, fallback: &String) -> String
fn strmap_merge_into(dst: &mut StrStrMap, src: &StrStrMap) -> Int
fn int_set_to_list(s: &IntSet) -> List<Int>
fn int_set_union(a: &IntSet, b: &IntSet) -> IntSet
fn int_set_intersection(a: &IntSet, b: &IntSet) -> IntSet
fn int_set_difference(a: &IntSet, b: &IntSet) -> IntSet
fn int_set_is_subset(a: &IntSet, b: &IntSet) -> Bool
fn int_set_equals(a: &IntSet, b: &IntSet) -> Bool
fn str_set_to_list(s: &StrSet) -> List<String>
fn str_set_union(a: &StrSet, b: &StrSet) -> StrSet
fn str_set_intersection(a: &StrSet, b: &StrSet) -> StrSet
fn str_set_difference(a: &StrSet, b: &StrSet) -> StrSet
fn str_set_is_subset(a: &StrSet, b: &StrSet) -> Bool
fn list_unique_ints(xs: &List<Int>) -> List<Int>
fn list_unique_strings(xs: &List<String>) -> List<String>
fn list_count_int(xs: &List<Int>, value: Int) -> Int
fn collections_mul_saturating(a: Int, b: Int) -> Int
fn list_product_int(xs: &List<Int>) -> Int
fn list_median_int(xs: &List<Int>) -> Option<Float>
fn list_mode_int(xs: &List<Int>) -> Option<Int>
fn list_chunk_ints(xs: &List<Int>, size: Int) -> List<List<Int> >
fn list_prefix_sums(xs: &List<Int>) -> List<Int>
fn list_window_sums(xs: &List<Int>, window: Int) -> List<Int>
fn list_range_ints(lo: Int, hi: Int, step: Int) -> List<Int>
fn int_heap_new() -> IntHeap
fn int_heap_size(h: &IntHeap) -> Int
fn int_heap_is_empty(h: &IntHeap) -> Bool
fn int_heap_peek(h: &IntHeap) -> Option<Int>
fn int_heap_push(h: &mut IntHeap, value: Int) -> Unit
fn int_heap_pop(h: &mut IntHeap) -> Option<Int>
fn int_heap_from_list(xs: &List<Int>) -> IntHeap
fn int_heap_clear(h: &mut IntHeap) -> Unit
fn int_ring_new(capacity: Int) -> IntRingBuffer
fn int_ring_push(r: &mut IntRingBuffer, value: Int) -> Bool
fn int_ring_size(r: &IntRingBuffer) -> Int
fn int_ring_is_full(r: &IntRingBuffer) -> Bool
fn int_ring_to_list(r: &IntRingBuffer) -> List<Int>
fn int_ring_clear(r: &mut IntRingBuffer) -> Unit
fn list_map_ints(xs: &List<Int>, f: fn(Int) -> Int) -> List<Int>
fn list_filter_ints(xs: &List<Int>, keep: fn(Int) -> Bool) -> List<Int>
fn list_fold_ints(xs: &List<Int>, init: Int, f: fn(Int, Int) -> Int) -> Int
fn list_any_ints(xs: &List<Int>, pred: fn(Int) -> Bool) -> Bool
fn list_all_ints(xs: &List<Int>, pred: fn(Int) -> Bool) -> Bool
fn list_running_max_ints(xs: &List<Int>) -> List<Int>
fn str_set_equals(a: &StrSet, b: &StrSet) -> Bool
fn int_set_is_superset(a: &IntSet, b: &IntSet) -> Bool
fn str_set_is_superset(a: &StrSet, b: &StrSet) -> Bool
fn int_set_is_disjoint(a: &IntSet, b: &IntSet) -> Bool
fn str_set_is_disjoint(a: &StrSet, b: &StrSet) -> Bool
fn int_set_symmetric_difference(a: &IntSet, b: &IntSet) -> IntSet
fn str_set_symmetric_difference(a: &StrSet, b: &StrSet) -> StrSet
fn map_get_or_insert(m: &mut StrIntMap, key: &String, fallback: Int) -> Int
fn strmap_get_or_insert(m: &mut StrStrMap, key: &String, fallback: &String) -> String
fn map_pop(m: &mut StrIntMap, key: &String) -> Option<Int>
fn strmap_pop(m: &mut StrStrMap, key: &String) -> Option<String>
fn list_contains_int(xs: &List<Int>, value: Int) -> Bool
fn list_index_of_int(xs: &List<Int>, value: Int) -> Int
fn list_contains_string(xs: &List<String>, value: &String) -> Bool
fn list_index_of_string(xs: &List<String>, value: &String) -> Int
fn list_reverse_ints(xs: &List<Int>) -> List<Int>
fn list_reverse_strings(xs: &List<String>) -> List<String>
fn list_is_sorted_ints(xs: &List<Int>) -> Bool
fn list_binary_search_ints(xs: &List<Int>, value: Int) -> Int
fn list_zip_ints(a: &List<Int>, b: &List<Int>) -> List<(Int, Int)>
fn list_count_strings(xs: &List<String>) -> StrIntMap
fn map_most_common(m: &StrIntMap, limit: Int) -> List<(String, Int)>
fn int_deque_new() -> IntDeque
fn int_deque_size(d: &IntDeque) -> Int
fn int_deque_is_empty(d: &IntDeque) -> Bool
fn int_deque_grow(d: &mut IntDeque) -> Unit
fn int_deque_push_back(d: &mut IntDeque, value: Int) -> Unit
fn int_deque_push_front(d: &mut IntDeque, value: Int) -> Unit
fn int_deque_pop_front(d: &mut IntDeque) -> Option<Int>
fn int_deque_pop_back(d: &mut IntDeque) -> Option<Int>
fn int_deque_peek_front(d: &IntDeque) -> Option<Int>
fn int_deque_peek_back(d: &IntDeque) -> Option<Int>
fn int_deque_to_list(d: &IntDeque) -> List<Int>
fn int_deque_clear(d: &mut IntDeque) -> Unit
fn str_deque_new() -> StrDeque
fn str_deque_size(d: &StrDeque) -> Int
fn str_deque_is_empty(d: &StrDeque) -> Bool
fn str_deque_grow(d: &mut StrDeque) -> Unit
fn str_deque_push_back(d: &mut StrDeque, value: &String) -> Unit
fn str_deque_push_front(d: &mut StrDeque, value: &String) -> Unit
fn str_deque_pop_front(d: &mut StrDeque) -> Option<String>
fn str_deque_pop_back(d: &mut StrDeque) -> Option<String>
fn str_deque_peek_front(d: &StrDeque) -> Option<String>
fn str_deque_peek_back(d: &StrDeque) -> Option<String>
fn str_deque_to_list(d: &StrDeque) -> List<String>
fn str_deque_clear(d: &mut StrDeque) -> Unit
fn str_lru_new(capacity: Int) -> StrLruCache
fn str_lru_size(c: &StrLruCache) -> Int
fn str_lru_touch(c: &mut StrLruCache, at: Int) -> Unit
fn str_lru_get(c: &mut StrLruCache, key: &String) -> Option<String>
fn str_lru_peek(c: &StrLruCache, key: &String) -> Option<String>
fn str_lru_put(c: &mut StrLruCache, key: &String, value: &String) -> Option<String>
fn str_lru_remove(c: &mut StrLruCache, key: &String) -> Bool
fn str_lru_keys(c: &StrLruCache) -> List<String>
fn str_pq_new() -> StrPriorityQueue
fn str_pq_size(q: &StrPriorityQueue) -> Int
fn str_pq_is_empty(q: &StrPriorityQueue) -> Bool
fn str_pq_before(q: &StrPriorityQueue, a: Int, b: Int) -> Bool
fn str_pq_swap(q: &mut StrPriorityQueue, a: Int, b: Int) -> Unit
fn str_pq_push(q: &mut StrPriorityQueue, priority: Int, value: &String) -> Unit
fn str_pq_peek(q: &StrPriorityQueue) -> Option<String>
fn str_pq_pop(q: &mut StrPriorityQueue) -> Option<String>
fn ordering_reverse(o: Ordering) -> Ordering
fn ordering_to_int(o: Ordering) -> Int
fn ordering_from_int(n: Int) -> Ordering
fn compare_floats(a: &Float, b: &Float) -> Ordering
fn compare_floats_total(a: &Float, b: &Float) -> Ordering
fn collections_hash_mix(h: Int, x: Int) -> Int
fn gmap_new<K, V>() -> Map<K, V>
fn gmap_index<K, V>(m: &Map<K, V>, key: &K) -> Int
fn gmap_get<K, V>(m: &Map<K, V>, key: &K) -> Option<V>
fn gmap_put<K, V>(m: &mut Map<K, V>, key: K, value: V) -> Bool
fn gmap_has<K, V>(m: &Map<K, V>, key: &K) -> Bool
fn gmap_remove<K, V>(m: &mut Map<K, V>, key: &K) -> Bool
fn gmap_size<K, V>(m: &Map<K, V>) -> Int
fn gmap_keys<K, V>(m: &Map<K, V>) -> List<K>
fn gmap_values<K, V>(m: &Map<K, V>) -> List<V>
fn map<T, U>(xs: &List<T>, f: fn(&T) -> U) -> List<U>
fn filter<T>(xs: &List<T>, p: fn(&T) -> Bool) -> List<T>
fn flat_map<T, U>(xs: &List<T>, f: fn(&T) -> List<U>) -> List<U>
fn flatMap<T, U>(xs: &List<T>, f: fn(&T) -> List<U>) -> List<U>
fn reduce<T>(xs: &List<T>, f: fn(T, &T) -> T) -> Option<T>
fn fold<T, A>(xs: &List<T>, initial: A, f: fn(A, &T) -> A) -> A
fn first<T>(xs: &List<T>) -> Option<T>
fn last<T>(xs: &List<T>) -> Option<T>
fn any<T>(xs: &List<T>, p: fn(&T) -> Bool) -> Bool
fn all<T>(xs: &List<T>, p: fn(&T) -> Bool) -> Bool
fn group_by<T, K>(xs: &List<T>, key: fn(&T) -> K) -> Map<K, List<T> >
fn groupBy<T, K>(xs: &List<T>, key: fn(&T) -> K) -> Map<K, List<T> >
fn sorted<T>(xs: &List<T>, by: fn(&T, &T) -> Ordering) -> List<T>
fn sorted_natural<T: Comparable>(xs: &List<T>) -> List<T>
fn distinct<T>(xs: &List<T>) -> List<T>
fn distinct_hashed<T: Hashable>(xs: &List<T>) -> List<T>
fn distinct_by<T>(xs: &List<T>, eq: fn(&T, &T) -> Bool) -> List<T>
fn distinct_floats_total(xs: &List<Float>) -> List<Float>
fn zip<A, B>(a: &List<A>, b: &List<B>) -> List<(A, B)>
fn chunked<T>(xs: &List<T>, size: Int) -> List<List<T> >
fn sorted_list_new<T: Comparable>(xs: &List<T>) -> SortedList<T>
fn sorted_list_from_sorted_by<T>(xs: &List<T>, by: fn(&T, &T) -> Ordering) -> Option<SortedList<T> >
fn sorted_list_len<T>(xs: &SortedList<T>) -> Int
fn sorted_list_get<T>(xs: &SortedList<T>, index: Int) -> Option<T>
fn binary_search<T: Comparable>(xs: &SortedList<T>, value: &T) -> SearchResult
fn binarySearch<T: Comparable>(xs: &SortedList<T>, value: &T) -> SearchResult
fn binary_search_by<T>(xs: &List<T>, value: &T, by: fn(&T, &T) -> Ordering) -> SearchResult
fn find<T>(xs: &List<T>, p: fn(&T) -> Bool) -> Option<T>
fn count_where<T>(xs: &List<T>, p: fn(&T) -> Bool) -> Int
fn enumerate<T>(xs: &List<T>) -> List<(Int, T)>
fn seq_next<T>(s: &mut Seq<T>) -> Option<T>
fn seq_empty<T>() -> Seq<T>
fn seq_once<T>(value: T) -> Seq<T>
fn seq_once_next<T>(s: &mut SeqOnceState<T>) -> Option<T>
fn seq_from_list<T>(xs: List<T>) -> Seq<T>
fn seq_range(lo: Int, hi: Int) -> Seq<Int>
fn seq_iterate<T>(seed: T, f: fn(&T) -> T) -> Seq<T>
fn seq_iterate_next<T>(s: &mut SeqIterateState<T>) -> Option<T>
fn seq_repeat<T>(value: T) -> Seq<T>
fn seq_repeat_next<T>(s: &mut SeqRepeatState<T>) -> Option<T>
fn seq_map_next<T, U>(s: &mut SeqMapState<T, U>) -> Option<U>
fn seq_map<T, U>(src: Seq<T>, f: fn(&T) -> U) -> Seq<U>
fn seq_filter_next<T>(s: &mut SeqFilterState<T>) -> Option<T>
fn seq_filter<T>(src: Seq<T>, p: fn(&T) -> Bool) -> Seq<T>
fn seq_take_next<T>(s: &mut SeqTakeState<T>) -> Option<T>
fn seq_take<T>(src: Seq<T>, count: Int) -> Seq<T>
fn seq_skip_next<T>(s: &mut SeqSkipState<T>) -> Option<T>
fn seq_skip<T>(src: Seq<T>, count: Int) -> Seq<T>
fn seq_enumerate_next<T>(s: &mut SeqEnumerateState<T>) -> Option<(Int, T)>
fn seq_enumerate<T>(src: Seq<T>) -> Seq<(Int, T)>
fn seq_zip_next<A, B>(s: &mut SeqZipState<A, B>) -> Option<(A, B)>
fn seq_zip<A, B>(left: Seq<A>, right: Seq<B>) -> Seq<(A, B)>
fn seq_flat_map_next<T, U>(s: &mut SeqFlatMapState<T, U>) -> Option<U>
fn seq_flat_map<T, U>(src: Seq<T>, f: fn(&T) -> List<U>) -> Seq<U>
fn seq_chunked_next<T>(s: &mut SeqChunkedState<T>) -> Option<List<T> >
fn seq_chunked<T>(src: Seq<T>, size: Int) -> Seq<List<T> >
fn seq_distinct_next<T>(s: &mut SeqDistinctState<T>) -> Option<T>
fn seq_distinct<T>(src: Seq<T>) -> Seq<T>
fn seq_scan_next<T, A>(s: &mut SeqScanState<T, A>) -> Option<A>
fn seq_scan<T, A>(src: Seq<T>, initial: A, f: fn(A, &T) -> A) -> Seq<A>
fn seq_collect<T>(src: Seq<T>) -> List<T>
fn seq_fold<T, A>(src: Seq<T>, initial: A, f: fn(A, &T) -> A) -> A
fn seq_first<T>(src: Seq<T>) -> Option<T>
fn seq_any<T>(src: Seq<T>, p: fn(&T) -> Bool) -> Bool
fn seq_all<T>(src: Seq<T>, p: fn(&T) -> Bool) -> Bool
fn seq_find<T>(src: Seq<T>, p: fn(&T) -> Bool) -> Option<T>
fn seq_count<T>(src: Seq<T>) -> Int
fn seq_for_each<T>(src: Seq<T>, f: fn(&T) -> Unit) -> Unit
```
