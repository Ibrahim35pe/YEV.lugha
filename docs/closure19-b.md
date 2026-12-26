# Closure batch 19, track B — stages 4–7 remainders

Worktree `yev-wt19b`, branch `closure19-b`, from
`d252129` (closure batch 18 merged). **No new std
units** (still 118). Additions only; existing entry
points keep their behaviour (plain INSERT/UPDATE/
DELETE, plain `yevc check`, linear contract clauses,
fully-in-front painter rendering). Local commit only,
**no push**. Blocked tracks not attempted:
`yev.net` runtime UTS #46/DNSSEC, `yev.device` /
`yev.media`. Phone/device proof remains last.

Evidence: `scripts/check_closure19_b.sh` (thin wrapper
over `scripts/check_closure19_b.py`, the repo's Python
check convention) **194/194**, sequential, scratch
under `target/check-tmp`, with Python `sqlite3` as
the independent SQLite reference — each scenario runs
the same statement through the YEV writer (inside a
trigger body, its SQL DML surface) and directly in
sqlite3 on an identical database, comparing outcome,
exact error text, full table contents and
`integrity_check` — plus the outside trial
`examples/closure19_b.yev`. `cargo test --release`
**124 passed, 0 failed**, `cargo fmt` clean,
`cargo clippy --release` 8 warnings, all in
pre-existing code (none introduced by this batch).
Regressions, sequential:
`scripts/check_closure18_stage47.py` **204/204**,
`scripts/check_closure17_b.py` **128/128**,
`scripts/check_closure16_b.py` **73/73**,
`scripts/check_sqlite_write.py` **511 YEV scenario
checks + 341 Python external checks, 0 failures**,
`scripts/check_inheritance.py` **60 checks passed**,
`scripts/check_contracts7.py` **65/65**,
`scripts/check_closure11_stage4.py` **104 checks,
0 failures**. Two older contract cases were updated
to the stronger prover they now assert: closure17's
and closure18's `result > x` square clause is now
proven by the magnitude bounds below, so both cases
use the still-undecided `result > x + 1` form.

One pre-existing failure found, not caused or fixed
here: `scripts/check_engines7.py` (wave-7 script, uses
`target/debug/yevc`) fails its all-std coexistence
probe because `std/regex.yev` and `std/regex_bytes.yev`
both define a struct named `RegexBytes` with different
fields — already true at base `d252129`, neither file
touched by this batch. Renaming either is an API
change for its owning track.

Counters unchanged: complete here **5**, complete
except device proof **30 by name**, spec chapters
**0/31**, std units **118**, no stage fully closed.
This batch closes named remainders inside stages
4–7; it does not close a stage, and no component is
reclassified without the evidence below.

## Stage 4/6 — SQLite view/conflict DML

In `std/sqlite_write.yev`'s trigger-body DML engine,
closing "INSERT OR / ON CONFLICT into views" and
"complex-view OLD-row enumeration" from batch 18:

- **INSERT OR `<conflict>` / REPLACE into a view**
  now run through its INSTEAD OF INSERT trigger, row
  by row, exactly as sqlite3 does; `INSERT ... ON
  CONFLICT ...` into a view is refused with SQLite's
  exact `cannot UPSERT a view`. A view with no
  INSTEAD OF trigger still errors `cannot modify
  <view> because it is a view` first — including for
  zero-row INSERT/UPDATE/DELETE, as in SQLite.
- **UPDATE OR IGNORE / REPLACE / ABORT / FAIL /
  ROLLBACK** on tables and through views: IGNORE
  skips rows rejected by UNIQUE / CHECK / NOT NULL
  after their BEFORE triggers fire; REPLACE deletes
  the conflicting rows (FK cascades and delete
  triggers included) and then updates; FAIL keeps
  earlier rows of the statement, ABORT rolls the
  statement back. FK violations are never ignored or
  replaced, as in SQLite.
- **Statement-global conflict algorithm**: an
  explicit conflict clause on the outer statement
  governs its whole trigger subprogram and overrides
  explicit clauses written inside trigger bodies
  (nearest enclosing explicit clause wins when
  nested); a plain outer statement leaves inner
  clauses effective, and an inner upsert tail still
  applies under any outer clause. This matches
  sqlite3 probes in both directions (outer REPLACE
  over inner IGNORE and vice versa).
- **BEFORE triggers fire for rows then rejected**
  by NOT NULL / UNIQUE / CHECK under OR IGNORE and
  the other modes; AFTER triggers do not. NOT NULL
  failures now carry the would-be row image so
  `NEW.*` is readable in those BEFORE triggers.
- **Complex-view OLD rows**: UPDATE/DELETE through
  an INSTEAD OF trigger on a join / GROUP BY /
  window / aggregate / subquery view enumerate the
  view's own rows (snapshot taken before triggers
  fire, the existing simple-view model) in view
  order. To make that order match SQLite, GROUP BY
  output is now emitted sorted by the group keys
  and window output in the first window's
  PARTITION/ORDER sort when no outer ORDER BY
  overrides it.
- CREATE TRIGGER validation now accepts REPLACE
  and INSERT OR `<conflict>` (including `... SELECT`)
  in trigger bodies, which the engine executes.

Named model limit, unchanged: view rows are a
snapshot materialisation, not a live scan, so a
trigger that mutates the view's base tables does not
change the remaining OLD rows; the recursive-CTE row
cap also remains.

## Stage 4 — graphics3d painter clipping

`g3_render` in `std/graphics3d.yev` no longer drops
triangles crossing the near/far planes whole. Each
triangle is clipped in view space (the existing
`g3_clip_polygon`), the clipped polygon is drawn as
a filled fan or a wireframe outline (no fan
diagonals), painter sorting uses the average clipped
depth, backface culling uses the clipped polygon's
signed area, and the return count is the number of
source triangles with a visible part. Fully-behind
triangles still draw nothing; fully-in-front
rendering is unchanged. Verified by marker and
coloured-pixel counts for crossing / wireframe /
far-plane / front / backface cases in the check
script.

## Stage 4/5 — compile-time reflection across files

Closing "compile-time reflection same-file limit":
reflection (`field_names!`, `has_field!`, variant
reflection) now sees struct/enum/class types
imported into the file, transitively, including
names-import renames, and a local subclass of an
imported parent flattens inherited fields
root-to-leaf. The loader harvest that already seeds
contract state now also carries reflection type
lists; local declarations win over seeded ones of
the same name (a duplicate across files remains the
checker's error). The unknown-type error now reads
"…defined in this file or imported into it".
Trade-off, stated plainly: every imported file is
now pre-parsed for the harvest, not only files
mentioning contracts/`extends` — one extra parse per
imported file. Self-host parity for reflection
remains named; rich alias imports were not
specifically checked.

## Stage 7 — contracts: imported files, magnitudes, variable divisors

`yevc check --prove-contracts` (`src/contract_prove.rs`,
`src/main.rs`) now closes three of the four named
remainders beyond the batch-18 relaxation:

- **Imported files**: the root file and every
  transitively imported file are proven (deduplicated
  by canonical path); imported owners are reported
  as `<file>::<owner>`, and a refuted imported clause
  fails the run.
- **Product magnitudes**: the product auxiliary
  carries magnitude bounds (sign-case forms of
  `xy >= x + y - 1` and kin), so e.g. `x > 1`
  proves `x * x > x`.
- **Variable divisors**: division/remainder by a
  variable divisor is relaxed with one shared
  product auxiliary for `d * q`, pinning quotient and
  remainder bounds as for constant divisors.
- Auxiliary conditions generated while reading
  hypotheses/goals are absorbed to a fixed point.

Soundness boundary unchanged: a clause the
relaxation proves is proven; one it cannot decide is
`unproven`, never `refuted`. Overflow remains
unmodelled and runtime checks are retained. Loops /
invariants proving remains named.

## Audit notes (no code change, evidence only)

- MQTT clustering, geo polygon/gazetteer data and
  services, and game NAT traversal/matchmaking stay
  as named in batch 18: external data, operator
  protocol, and application work respectively, not
  closable here without inventing a protocol or
  dataset.
- Plugin runtime isolation, HTTP/2 0-RTT (never
  sent by design), and the registry public hosted
  instance/accounts remain as named.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, `-shm`
  wal-index, whole-image storage; snapshot view
  materialisation and the recursive-CTE row cap as
  named model limits. MQTT: clustering; bridge PLUS
  binding data is operator-supplied, not
  auto-derived from the peer certificate. Game: NAT
  traversal/matchmaking (application). Geo:
  polygon/gazetteer data and services (external).
  Inheritance: self-host parity (incl. virtual
  associated methods, downcast struct-pattern
  `let ... else`, async/by-value, reflection),
  separately-compiled vtable ABI.
- **Stage 5** — HTTP/2 0-RTT (never sent by design);
  self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance;
  constant-time audit beyond fixed comparisons;
  Ed448 is TLS 1.3-only.
- **Stage 7** — registry hosted instance/accounts
  (external); JPEG SOF11/hierarchical/
  progressive-arithmetic (media track, untouched);
  plugin runtime isolation; contracts proving for
  loops/invariants (overflow unmodelled, runtime
  checks retained).
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
