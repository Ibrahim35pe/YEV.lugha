# Closure batch 18, track C — stages 4–7 remainders

Worktree `yev-wt18c`, branch `closure18-c`, from
`00f1775` (closure batch 17 merged). **No new std
units** (still 118). Additions only; existing entry
points keep their behaviour (plain aggregates,
concrete associated functions still shadow without
`override`, plain `yevc check`, linear contract
clauses). Local commit only, **no push**. Blocked
tracks not attempted: `yev.net` runtime UTS #46/DNSSEC,
`yev.device` / `yev.media`. Phone/device proof
remains last.

Evidence: `scripts/check_closure18_stage47.py`
**204/204** (sequential, scratch under `target/`),
with Python `sqlite3` as the independent SQLite
reference — every window-query result and every
window error message compared against sqlite3 on the
same rows, dbstat rows compared row-for-row against
sqlite3's dbstat on the same file in both directions
(YEV-created and Python-created databases) — plus
the outside trial `examples/closure18_c.yev`.
`cargo test` **122 passed, 0 failed** (3 new
contract-prover tests), `cargo fmt` clean.
Regressions, sequential:
`scripts/check_closure17_b.py` **128/128**,
`scripts/check_closure16_b.py` **73/73**,
`scripts/check_closure11_stage4.py` **104 checks,
0 failures** (release `yevc`),
`scripts/check_inheritance.py` **60 checks passed**,
`scripts/check_contracts7.py` **65/65**.
Two older checks were updated to the new behaviour
they now assert: closure11's dbstat-rows refusal is
now dbstat rows readable, and closure17's
square-is-unproven contract case is now the
relaxation-undecided form (a square itself is
proven).

Counters unchanged: complete here **5**, complete
except device proof **30 by name**, spec chapters
**0/31**, std units **118**, no stage fully closed.
This batch closes named remainders inside stages
4–7; it does not close a stage, and no component is
reclassified without the evidence below.

## Stage 4/6 — SQLite window functions

In `std/sqlite_write.yev`'s subquery/trigger engine
(select items, ORDER BY, views, derived tables,
scalar subqueries):

- **Ranking**: `row_number`, `rank`, `dense_rank`,
  `percent_rank`, `cume_dist`, `ntile` (argument
  evaluated once per partition, as in SQLite).
- **Offset/value**: `lag` / `lead` (per-row offset
  expression, negative offset flips direction,
  non-integer offset yields NULL, default value),
  `first_value`, `last_value`, `nth_value`.
- **Aggregate window functions**: `count` (incl.
  `count(*)`), `sum`, `total`, `avg`, `min`, `max`,
  `group_concat`, `string_agg`, with `FILTER
  (WHERE ...)`; DISTINCT and aggregate ORDER BY are
  refused with SQLite's own messages, as SQLite
  refuses both for window aggregates.
- **Window specification**: `PARTITION BY`,
  `ORDER BY`, named `WINDOW` definitions including
  a window defined in terms of an earlier one, with
  SQLite's cannot-override PARTITION / ORDER BY /
  frame errors and `no such window`.
- **Frames**: `ROWS` / `RANGE` / `GROUPS`, `BETWEEN`
  and shorthand bounds, `UNBOUNDED PRECEDING /
  FOLLOWING`, `CURRENT ROW` (peer group for RANGE),
  offset `PRECEDING / FOLLOWING` (constant offsets,
  SQLite's non-negative integer/number errors, RANGE
  offset requiring one ORDER BY expression, DESC and
  NULL order values), `EXCLUDE CURRENT ROW / GROUP /
  TIES / NO OTHERS`, and the default frame (whole
  partition, or RANGE UNBOUNDED PRECEDING to the
  peer group when ORDER BY is present).
- **Placement**: evaluated over the output rows
  after GROUP BY / HAVING and before DISTINCT and
  the query ORDER BY; window functions in ORDER BY
  (named windows included); aggregates inside window
  arguments/specifications group the query
  (`sum(sum(x)) OVER ()`, `rank() OVER (ORDER BY
  sum(x))`); misuse in WHERE / GROUP BY / HAVING /
  aggregate arguments / nested window calls, and a
  window-only function without OVER, produce
  SQLite's `misuse of window function <name>()`;
  compound and VALUES ORDER BY window terms refuse
  with SQLite's messages.

This closes "window functions". Named model limits:
window aggregate arguments are evaluated per output
row (group), so a bare column argument under GROUP
BY reads the representative row, as SQLite's bare
columns do; frame offsets must be constant
expressions, as in SQLite.

## Stage 4/6 — SQLite dbstat rows

`sqlitew_rows` and subqueries over a `dbstat`
virtual table now compute SQLite's dbstat rows from
the page image (`std/sqlite_write.yev`): one row
per b-tree page of `sqlite_schema` and every schema
root in schema order (shadow tables and indexes
included) plus one row per overflow page, with
`name`, `path` (hex child indices, overflow chains
as `<cell>+<sequence>`), `pageno`, `pagetype`
(leaf/internal/overflow), `ncell`, `payload` (local
payload bytes), `unused`, `mx_payload` (largest
full cell payload), `pgoffset` and `pgsize`.
Freelist and pointer-map pages carry no row, as in
SQLite; the overflow `pgoffset` follows SQLite's
own dbstat quirk (first overflow page reports the
offset of the page holding its cell, later pages
the previous overflow page's offset). Verified
row-for-row against Python sqlite3 on the same
file in both directions, interior/index/overflow
pages included. This closes "dbstat rows".

## Stage 4/5 — inheritance: virtual associated methods

Abstract associated functions are now virtual
associated methods (`src/checker.rs`):
`abstract fn make() -> Shape;` in an abstract class
obliges every concrete subclass to implement it
with `override` (the existing abstract-obligation
check, per signature), dispatch is by subclass name
(`Circle::make()` returns the Circle implementation,
covariant return included), an intermediate abstract
class may leave it abstract, visibility narrowing
and async-effect mismatch are refused as for virtual
methods, and calling through the abstract class
(`Shape::make()`, `super::make()`) is refused by
name. Concrete associated functions still shadow
freely without `override`, exactly as before. This
closes "associated virtual methods" for the Stage 0
compiler; self-host parity remains named.

## Stage 7 — contracts: product/division relaxation

`yevc check --prove-contracts` (`src/contract_prove.rs`)
gains a sound relaxation for non-linear
multiplication and integer division/remainder by a
non-zero constant, beside the linear model:

- A product auxiliary carries the exact sign cases
  (strict sign cases plus the zero cases), so
  squares and same-sign products prove
  non-negative.
- A quotient/remainder auxiliary pair is pinned by
  `x == d*q + r`, the truncating remainder bounds
  and the quotient sign, so remainder bounds and
  quotient bounds (`x % 2` in [0, 1], `x / 2 >= 0`,
  `2 * (x / 2) <= x` for `x >= 0`) prove.
- Constant division/remainder folds exactly
  (truncating: `7 / 2 == 3`); compound assignment
  (`y *= y`, `x /= 2`) goes through the same model;
  sized integer parameter types (`Int32`, `UInt64`,
  …) join `Int` in the model.
- Soundness boundary, stated plainly: the relaxed
  model admits fractional quotients and sign-only
  products, so a clause it proves is proven, but a
  clause it cannot decide is `unproven
  (non-linear/division relaxation does not decide
  this clause)`, never `refuted`. The mathematical-
  integer model and retained runtime checks are
  unchanged.

This closes "contracts proving limited to linear
arithmetic" for products and constant division;
proving beyond the relaxation (magnitudes of
products, division by a variable, loops/invariants,
imported files) remains named.

## Audit notes (no code change, evidence only)

- MQTT clustering, geo polygon/gazetteer data and
  services, and game NAT traversal/matchmaking stay
  as named in batch 17: the bridge already syncs
  retained messages on subscribe and forwards live
  traffic both ways; the remaining cluster/session
  sharing, external data and application work are
  not closable here without inventing a protocol or
  dataset.
- Plugin runtime isolation remains a named
  remainder (no YEV std process-exec surface to run
  plugin source in a separate process from
  `std/plugin.yev`).
- HTTP/2 0-RTT early data is still never sent by
  design; registry public hosted instance/accounts
  remain external.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, `-shm`
  wal-index, whole-image storage, complex-view
  OLD-row enumeration, INSERT OR / ON CONFLICT into
  views; snapshot view materialisation and the
  recursive-CTE row cap as named model limits.
  MQTT: clustering; bridge PLUS binding data is
  operator-supplied, not auto-derived from the peer
  certificate. Game: NAT traversal/matchmaking
  (application). Geo: polygon/gazetteer data and
  services (external). Inheritance: self-host
  parity (incl. virtual associated methods,
  downcast struct-pattern `let ... else`,
  async/by-value), separately-compiled vtable ABI,
  compile-time reflection same-file limit.
- **Stage 5** — HTTP/2 0-RTT (never sent by design);
  self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance;
  constant-time audit beyond fixed comparisons;
  Ed448 is TLS 1.3-only.
- **Stage 7** — registry hosted instance/accounts
  (external); JPEG SOF11/hierarchical/
  progressive-arithmetic (media track, untouched);
  plugin runtime isolation; contracts proving
  beyond the product/division relaxation (product
  magnitudes, variable divisors, loops/invariants,
  imported files; overflow unmodelled, runtime
  checks retained).
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
