# Closure: yev.collections (spec ch20.3)

Verdict: **complete here for the ch20.3 catalog** (classification
1 for this component's logic; no device proof is involved —
pure computation, and phone/device testing is the deferred
final phase). All 13 catalog functions exist generically, the
types their signatures name exist (`Ordering`, `Map<K,V>`,
`SortedList<T>`, `SearchResult`, `Comparable`, `Hashable`),
the ch20 general rule (every function states effect / errors /
cost / permissions) is met by in-code contracts for the new
API plus the full-module table at the end of this document,
and the ch10.2 lazy-sequence requirement insofar as
collections needs it is met by the `Seq<T>` layer. Named
language-level limits outside this component are listed at
the end; none of them blocks a catalog function.

Evidence: `scripts/check_closure_collections.py` — 259 REF
comparisons against independent Python references (randomized
Int/String lists, Float NaN/inf/-0.0 semantics, Bool, a
user-defined `Comparable`+`Hashable` struct, stability,
binary-search insertion points vs `bisect_left`, short-circuit
and laziness call counters, panic contracts, legacy typed-API
regression, and the outside-developer trial
`examples/collections_catalog.yev`). Mobile Extensions
document checked: it contains no collections requirements.

## Requirement evidence

Spec signatures are preliminary ("توقيعات الدوال أولية"); the
adaptations below are the honest mapping onto the language as
it exists. `Iterable<T>` becomes `&List<T>` (there is no
Iterable trait in the language; generator functions return
`List<T>`, and lazy iteration is `Seq<T>`). Element callbacks
borrow (`fn(&T) -> U`) instead of taking ownership.

| # | spec requirement | implementation | semantics decided & tested |
|---|---|---|---|
| 1 | `map<T,U>(Iterable<T>, (T)->U) -> List<U>` | `map` generic | order preserved, input unmodified, f once per element in order; Int/String/Float/Bool/struct via REF |
| 2 | `filter<T>(Iterable<T>, (T)->Bool) -> List<T>` | `filter` generic | order preserved, p once per element |
| 3 | `flatMap<T,U>(Iterable<T>, (T)->Iterable<U>) -> List<U>` | `flat_map` + spec-spelling alias `flatMap` | encounter order; empty inner lists contribute nothing |
| 4 | `reduce<T>(Iterable<T>, (T,T)->T) -> Option<T>` | `reduce` generic | `None` on `[]`; single element returned without calling f; left fold |
| 5 | `fold<T,A>(Iterable<T>, A, (A,T)->A) -> A` | `fold` generic | initial on `[]`; accumulator type independent of element type (String fold over Int list tested via concat fold) |
| 6 | `first/last<T>(Iterable<T>) -> Option<T>` | `first`, `last` generic | `None` on `[]`, O(1) |
| 7 | `any/all<T>(Iterable<T>, (T)->Bool) -> Bool` | `any`, `all` generic | short-circuit proven by call counters; `all([]) == true`, `any([]) == false` |
| 8 | `groupBy<T,K>(Iterable<T>, (T)->K) -> Map<K,List<T>>` | `group_by` + alias `groupBy`, generic `Map<K,V>` + `gmap_*` | keys in first-appearance order, groups in encounter order (Python dict / Kotlin `groupBy` semantics); deterministic, no hash-order randomness (ch3.1) |
| 9 | `sorted<T>(Iterable<T>, (T,T)->Ordering) -> List<T>` | `sorted` generic + `Ordering` enum + `sorted_natural<T: Comparable>` | stable merge sort O(n log n), input unmodified; stability proven on 120 (key, index) pairs vs Python; inconsistent comparator = unspecified permutation, documented |
| 10 | `distinct<T: Hashable>(Iterable<T>) -> List<T>` | `distinct` (equality), `distinct_hashed<T: Hashable>`, `distinct_by` (caller equality), `distinct_floats_total` | first occurrences in order; `distinct_hashed` equals `distinct` on randomized input; Float: `==` semantics keeps every NaN, totalOrder variant dedups NaN and separates -0.0/+0.0 |
| 11 | `zip<A,B>(Iterable<A>, Iterable<B>) -> List<(A,B)>` | `zip` generic | truncates to shorter, both directions tested |
| 12 | `chunked<T>(Iterable<T>, Int) -> List<List<T>>` | `chunked` generic | last chunk may be short, `[]` for `[]`; `size <= 0` panics (Rust `chunks` / Kotlin `chunked` contract — signature has no Result channel), panic tested; legacy `list_chunk_ints` keeps its `[]`-on-bad-size contract unchanged |
| 13 | `binarySearch<T: Comparable>(SortedList<T>, T) -> SearchResult` | `binary_search` + alias `binarySearch`, `SortedList<T>`, `SearchResult`, `binary_search_by` | found = **first** matching index (deterministic with duplicates, unlike Rust/Java any-match); not found = insertion point; verified vs `bisect_left` on randomized sorted lists with duplicates, strings, and a user struct; `sorted_list_from_sorted_by` validates and returns `None` for unsorted input |
| 14 | ch20 general: each std function states effect, errors, cost, permissions | in-code contracts on every new function/type; full-module table below for all 261 functions | permissions are none throughout (pure computation, no I/O); callback effects and call counts documented per function |
| 15 | ch10.2: Iterable/Iterator protocol, lazy sequences, generators (collections-relevant part) | `Seq<T>` lazy layer: sources (`seq_from_list/range/iterate/repeat/once/empty`), combinators (`seq_map/filter/take/skip/enumerate/zip/flat_map/chunked/distinct/scan`), terminals (`seq_collect/fold/first/any/all/find/count/for_each`) | laziness proven by counters: zero callback calls before first pull, exact pull counts through map+filter+take over an infinite `seq_iterate`; no intermediate lists; short-circuiting terminals stop pulling |
| 16 | ch3.1: no undefined behaviour / undocumented random order in std interfaces | insertion-ordered `Map`/`group_by`, stable `sorted`, first-match `binary_search`, documented NaN ordering | all orderings deterministic and stated |
| 17 | Mobile Extensions collections requirements | none exist in that document | checked by full-text search |

Beyond-catalog additions (competitor-parity basics, same
contract style): `find`, `count_where`, `enumerate`,
`ordering_reverse/to_int/from_int`, `compare_floats`,
`compare_floats_total`, `Comparable`/`Hashable` impls for
Int/String/Float/Bool (Float has no `Hashable`, see limits).

Pre-existing typed API (178 functions: StrIntMap/StrStrMap,
sets, stacks, queues, deques, heap, ring buffer, LRU,
priority queue, Int/String list helpers) is unchanged —
additions only; regression spot-checks in the check script.

## Named limits outside this component

These are language/compiler matters, not missing collections
functions; each has a documented workaround in the API above.

- **No `Iterable`/`Iterator` trait and no `for-in` over user
  types** (ch10.2 language part). Catalog functions take
  `&List<T>`; lazy iteration is the concrete `Seq<T>`.
  Generators are eager and return `List<T>`, which the catalog
  functions accept directly.
- **Structs and tuples do not support `==`**, and generic
  `==` on such types is silently false (probed: two equal
  `Point` values compare unequal through generic code). So
  `distinct`/`group_by` keys/`gmap_*` keys need
  `==`-supporting types (Int/Float/Bool/String);
  `distinct_by` covers struct/tuple elements with caller
  equality. A derived-equality or `Eq` bound is language work.
- **Closure capture defects in codegen**: a closure capturing
  both a `Seq` and a function value segfaults (probed), and a
  captured plain `Int` mutated inside a closure passed as an
  argument is not visible to the caller (captured struct
  fields are). The `Seq` combinators are built to avoid the
  segfault pattern (state in a struct, capture only it).
- **No float bitcast**, so `Hashable` is not implemented for
  Float and NaN sign/payload are unobservable in
  `compare_floats_total` (same limit `std/sort.yev` documents).
- **`SortedList<T>` invariant can be bypassed** by direct
  struct construction, as with any YEV struct; the checked
  constructors are `sorted_list_new` /
  `sorted_list_from_sorted_by`.
- **`Map<K,V>` lookup is O(n)** (association list) in exchange
  for deterministic insertion order; `distinct_hashed` shows
  the hash-bucketed pattern where order of buckets is not
  observable. A hash map type is a possible future addition,
  not a catalog requirement.
- Generic classes remain blocked awaiting Ibrahim's
  confirmation; nothing here needed them (generic structs,
  generic functions, trait bounds and closures sufficed).

## Full-module function catalog

Effect / errors / cost / permissions for every function in
`std/collections.yev` (261 functions). New-API functions carry
the same contract in code comments at their definitions.

| function | effect | errors | cost | permissions |
|---|---|---|---|---|
| `map_new` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_index_keys` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_put` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_get` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_get_or` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_has` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_remove` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_size` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_keys` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_clear` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_new` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_index_keys` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_put` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_get` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_has` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_remove` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_size` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_clear` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `int_set_new` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_contains` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_has` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_add` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_remove` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_size` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_clear` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_new` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_contains` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_has` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_add` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_remove` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_size` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_clear` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_stack_new` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_push` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_pop` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_peek` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_size` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_is_empty` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_stack_clear` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_new` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_push` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_pop` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_peek` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_size` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_is_empty` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `str_stack_clear` | stack push/pop/peek | Option None on empty pop/peek | O(1) amortised | none |
| `int_queue_new` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_enqueue` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_size` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_is_empty` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_compact` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_dequeue` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_peek` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `int_queue_clear` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_new` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_enqueue` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_size` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_is_empty` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_compact` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_dequeue` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_peek` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `str_queue_clear` | queue enqueue/dequeue/peek (head index + compaction) | Option None on empty | O(1) amortised | none |
| `collections_add_saturating` | internal saturating/hash helper | none | O(1) | none |
| `list_sum_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_min_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_max_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_average_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `map_values` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_merge_into` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_increment` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_keys` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_values` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_get_or` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_merge_into` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `int_set_to_list` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_union` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_intersection` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_difference` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_is_subset` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_equals` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_to_list` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_union` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_intersection` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_difference` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_is_subset` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `list_unique_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_unique_strings` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_count_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `collections_mul_saturating` | internal saturating/hash helper | none | O(1) | none |
| `list_product_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_median_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_mode_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_chunk_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_prefix_sums` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_window_sums` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_range_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `int_heap_new` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_size` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_is_empty` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_peek` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_push` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_pop` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_from_list` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_heap_clear` | binary min-heap | Option None on empty pop/peek | push/pop O(log n), peek/size O(1) | none |
| `int_ring_new` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `int_ring_push` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `int_ring_size` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `int_ring_is_full` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `int_ring_to_list` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `int_ring_clear` | fixed-capacity ring buffer, overwrites oldest (reported) | capacity < 1 clamped to 1 | O(1); to_list O(n) | none |
| `list_map_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_filter_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_fold_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_any_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_all_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_running_max_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `str_set_equals` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_is_superset` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_is_superset` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_is_disjoint` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_is_disjoint` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `int_set_symmetric_difference` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `str_set_symmetric_difference` | Int/Str set operation | Bool for absent/duplicate; no panic | O(n) scan, algebra O(n*m) | none |
| `map_get_or_insert` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_get_or_insert` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `map_pop` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `strmap_pop` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `list_contains_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_index_of_int` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_contains_string` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_index_of_string` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_reverse_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_reverse_strings` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_is_sorted_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_binary_search_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_zip_ints` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `list_count_strings` | typed List<Int>/List<String> helper (pre-catalog API, unchanged) | Option None on empty where applicable; list_chunk_ints size<=0 -> []; saturating arithmetic where named | O(n) unless noted in code (median/mode/most-common O(n^2), window sums O(n*w), binary search O(log n)) | none |
| `map_most_common` | StrIntMap/StrStrMap operation (insertion-ordered) | None/Bool/false for absent key; no panic | O(n) scan; size/clear O(1)/O(1) | none |
| `int_deque_new` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_size` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_is_empty` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_grow` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_push_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_push_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_pop_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_pop_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_peek_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_peek_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_to_list` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `int_deque_clear` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_new` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_size` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_is_empty` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_grow` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_push_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_push_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_pop_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_pop_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_peek_front` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_peek_back` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_to_list` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_deque_clear` | double-ended queue (ring buffer) | Option None on empty pop/peek | O(1) amortised; to_list O(n) | none |
| `str_lru_new` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_size` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_touch` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_get` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_peek` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_put` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_remove` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_lru_keys` | LRU cache String->String | Option None absent; put returns evicted key; capacity < 1 clamped to 1 | O(n) per op (recency list) | none |
| `str_pq_new` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_size` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_is_empty` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_before` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_swap` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_push` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_peek` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `str_pq_pop` | stable priority queue (min-heap, ties FIFO) | Option None on empty pop/peek | push/pop O(log n) | none |
| `ordering_reverse` | reverse Ordering | see code contract; no I/O | O(n) plus callback | none |
| `ordering_to_int` | Ordering as -1/0/1 | see code contract; no I/O | O(n) plus callback | none |
| `ordering_from_int` | sign as Ordering | see code contract; no I/O | O(n) plus callback | none |
| `compare_floats` | Float order, NaN last, -0==+0 | see code contract; no I/O | O(n) plus callback | none |
| `compare_floats_total` | IEEE totalOrder (NaN sign unobservable) | see code contract; no I/O | O(n) plus callback | none |
| `collections_hash_mix` | internal saturating/hash helper | none | O(1) | none |
| `gmap_new` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_index` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_get` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_put` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_has` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_remove` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_size` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_keys` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `gmap_values` | generic Map<K,V> operation (insertion-ordered) | Option None/Bool for absent key | O(n) scan | none |
| `map` | catalog transform | see code contract; no I/O | O(n) plus callback | none |
| `filter` | catalog filter | see code contract; no I/O | O(n) plus callback | none |
| `flat_map` | catalog flatMap | see code contract; no I/O | O(n) plus callback | none |
| `flatMap` | alias of flat_map | see code contract; no I/O | O(n) plus callback | none |
| `reduce` | catalog reduce (None on empty) | see code contract; no I/O | O(n) plus callback | none |
| `fold` | catalog fold | see code contract; no I/O | O(n) plus callback | none |
| `first` | catalog first (None on empty) | see code contract; no I/O | O(1) | none |
| `last` | catalog last (None on empty) | see code contract; no I/O | O(1) | none |
| `any` | catalog any, short-circuits | see code contract; no I/O | O(n) plus callback | none |
| `all` | catalog all, short-circuits, vacuous true | see code contract; no I/O | O(n) plus callback | none |
| `group_by` | catalog groupBy, first-appearance key order | see code contract; no I/O | O(n*g) | none |
| `groupBy` | alias of group_by | see code contract; no I/O | O(n*g) | none |
| `sorted` | catalog sorted, stable merge sort | see code contract; no I/O | O(n log n) | none |
| `sorted_natural` | sorted by Comparable | see code contract; no I/O | O(n log n) | none |
| `distinct` | catalog distinct, first occurrences, == semantics | see code contract; no I/O | O(n^2) | none |
| `distinct_hashed` | distinct for Hashable, hash-bucketed | see code contract; no I/O | O(n) avg | none |
| `distinct_by` | distinct with caller equality (struct/tuple elements) | see code contract; no I/O | O(n^2) | none |
| `distinct_floats_total` | distinct under IEEE totalOrder | see code contract; no I/O | O(n^2) | none |
| `zip` | catalog zip, truncates to shorter | see code contract; no I/O | O(n) plus callback | none |
| `chunked` | catalog chunked; size<=0 panics | see code contract; no I/O | O(n) plus callback | none |
| `sorted_list_new` | sort into SortedList | see code contract; no I/O | O(n) plus callback | none |
| `sorted_list_from_sorted_by` | validate sortedness into SortedList, None if unsorted | see code contract; no I/O | O(n) plus callback | none |
| `sorted_list_len` | SortedList length | see code contract; no I/O | O(1) | none |
| `sorted_list_get` | SortedList element, None out of range | see code contract; no I/O | O(1) | none |
| `binary_search` | catalog binarySearch on SortedList, first match/insertion point | see code contract; no I/O | O(log n) | none |
| `binarySearch` | alias of binary_search | see code contract; no I/O | O(log n) | none |
| `binary_search_by` | binary search with explicit comparator | see code contract; no I/O | O(log n) | none |
| `find` | first match, short-circuits | see code contract; no I/O | O(n) plus callback | none |
| `count_where` | count matches | see code contract; no I/O | O(n) plus callback | none |
| `enumerate` | (index, element) pairs | see code contract; no I/O | O(n) plus callback | none |
| `seq_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_empty` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_once` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_once_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_from_list` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_range` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_iterate` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_iterate_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_repeat` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_repeat_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_map_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_map` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_filter_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_filter` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_take_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_take` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_skip_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_skip` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_enumerate_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_enumerate` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_zip_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_zip` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_flat_map_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_flat_map` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_chunked_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_chunked` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_distinct_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_distinct` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_scan_next` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_scan` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_collect` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_fold` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_first` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_any` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_all` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_find` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_count` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
| `seq_for_each` | lazy Seq source/combinator/terminal; work only when pulled | seq_chunked size<=0 panics; collecting infinite Seq never terminates | per-pull cost in code comments; terminals O(n) | none |
