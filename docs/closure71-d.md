# Closure batch 71-d — CI/docs/counts/runner coherence

Base `fe24f98` (batch 70 merged: 162 std units, 162/162 with
examples, 323 examples total), branch `closure71-d`, no push.
Track D only: no compiler, runtime, std, Studio or example code
changed.

- **Counts:** `docs/README.md` still quoted the pre-70-b tree
  (143 of 162 units with examples, "the other 19 explicitly
  marked"); it now says all 162 with a runnable example and 323
  examples in total (161 root + 162 std), and its dated-snapshot
  list names `closure70.md`. README's Documentation section now
  points at `docs/README.md` and `docs/guide/` and labels
  `SPEC_COVERAGE.md` / `CLOSURE_PASS.md` / the per-batch closure
  reports / wave reports as dated snapshots instead of current
  references. CONTRIBUTING now requires a runnable,
  output-verified example for every new unit (the "or the
  explicit no-example note" alternative ended when 70-b closed
  the last 19) and names `docs/README.md` among the count-bearing
  files. `check_closure70_d.py`'s header counts (143/302) were
  corrected to 162/323; its assertions were already current.
- **`check_closure_docs.py` (closable D issues):** it still
  asserted `with_example == 143`, so it failed on today's
  162/162 tree before checking anything else; it now asserts
  every unit has an example. Its library-guide guard expected
  wording ("162 of the 162 units") the guide no longer contains
  — fixed to the guide's "All 162 units have a runnable …". The
  documented-example floor rose 156 → 187 (162 std pages + 25
  guide blocks), and it now also guards the `docs/README.md`
  counts. It honours `YEVC` when the runner sets it instead of
  always picking `target/release/yevc`. A compile that times out
  is reported as a `compile-timeout` failure instead of raising
  and hiding every other result. Documented-example run timeout
  30s → 120s (compute-heavy examples timed out under the
  4-worker parallel load).
- **SQLite trial examples:** eight root examples
  (`closure11_stage4`, `closure15_b`, `closure17_b`,
  `closure18_c`, `closure19_b`, `closure28_d`, `closure25_a`,
  `closure26_a_sqlite`) document a database-path (and mode)
  argument in their headers but were run bare, failing with
  "cannot write database file" / "unknown mode" — an invocation
  bug in the check, not in the examples. They now run with their
  documented arguments, database in the job's scratch directory.
  `closure26_a_sqlite` is `check_closure26_a.py`'s foreign-
  connection helper whose insert mode writes into table `t`;
  the check now prepares that table first, as its own harness
  does, instead of reporting "no such table: t".
- **Runner:** `scripts/run_checks.py` now gates `closure70_b`
  and `closure70_c` (batch 70's checks other than 70_d gated
  nothing) plus this batch's `closure71_d`, and exports both
  `YEVC` and `YEV_YEVC` (checks read different spellings;
  exporting one let the other fall back to whatever binary it
  found). `closure70_a` (self-host fixed-point re-proof) stays
  out deliberately and the header now says why: it recompiles
  the self-host compiler twice (3600s internal timeout per
  generation) and is a per-batch manual proof when the compiler
  changes, not a per-change gate.
- **CI:** the job timeout was 180 minutes while the runner's
  per-check timeouts already summed to more than that (230m
  before this batch, 255m after adding 70_b/70_c/71_d), so CI
  could be killed by the job limit before the suite could
  report. `timeout-minutes` is now 300, and
  `check_closure71_d.py` pins job-timeout > per-check sum.
  CONTRIBUTING and README now name exactly the gates CI runs,
  `-j2` and `cargo build --release -j2` included; README's stale
  "`scripts/check_*.py` suite" claim is gone.
- **Audit:** `scripts/check_closure71_d.py` (85 checks) pins all
  of the above: counts in every current-facing file, no stale
  143/302/19 counts, closure_docs invocation details, mandatory
  set and timeouts, CI timeout arithmetic, exact gate wording.

Verification (sequential, via `scripts/run_checks.py --only …`):
`closure71_d` 85/85, `closure70_d` 87/87, `closure70_c` clean,
`closure70_b` all ok. `closure_docs`: 1620 checks, 18 failures
— every one an example trapping with "string slice is not on a
UTF-8 character boundary" (exit 101); all documented
std/guide examples, the counts, links, license and `yevc doc`
checks pass, and none of the eight SQLite trials fails on
invocation any more (the ones still listed trap later on the
slice issue). Named remainders, not hidden: those 18 slice
traps (std join-helpers copying byte fragments via
`slice(0, len)` against the runtime's boundary validation) are a
runtime/std issue for their own track, so CI stays red on
`closure_docs` until that track lands; `closure70_a` remains a
manual per-batch proof; CI itself has not run on GitHub from
this branch (no push). No Rust changed, so fmt/clippy/cargo
test were not re-run for this docs/scripts-only batch.
