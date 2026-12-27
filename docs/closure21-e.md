# Closure batch 21 track E — stage 9 audit + test-tooling tails

Base `e815c2f` (closure batch 20 merged), branch
`closure21-e`, worktree `~/workspace/yev-wt21e`.
Additions only, **no new std units**, local commit, no
push. Blocked tracks (`yev.net` runtime UTS #46/DNSSEC,
`yev.device/media`) not attempted. Phone/device proof
last, as ordered.

`docs/closure21-stage9-audit.md` is the exhaustive
stage-9 audit: 15 components, 8 class (1) complete in
full here, 4 class (2) complete except
device/external proof, 3 class (3) with remainders.
**Exact remaining count before batch 21: 21 items —
16 closable here, 5 device/external/hosted.** This
track closes the 6 test-tooling items (T1–T6), leaving
stage 9 at **15 remaining: 10 closable here**
(formatter F1–F6, packages P1–P4) **and 5
device/external/hosted** (D1–D5).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** Test tooling
moves to class (1) within its stage-9/11 scope; stage
9 itself is not closed and no library is reclassified
upward.

Evidence: `scripts/check_closure21_e.py` (JUnit
error/failure split parsed back, exact vs substring
filter, timeout flag precedence over the env var,
LCOV records cross-checked LF/LH against DA,
near-miss/shadowed `--list` lines, refusals, audit
count, example). Example: `examples/closure21_e.yev`
imports stage-9 encoding/hash with discoverable
`test_*` functions beside `main` and runs.

## T1 — JUnit `<error>` vs `<failure>`

Batch 20's report counted every non-pass as a failure
and always wrote `errors="0"`. Now build, read,
harness-write, spawn and timeout cases are JUnit
`<error>`s; assertion (`return false`, property
failure) and stdout-mismatch and missing-`.expected`
cases stay `<failure>`s (the missing-`.expected`
classification is batch 20's, kept). `failures` and
`errors` counts are split on both `<testsuites>` and
`<testsuite>`. Unit test updated in `src/main.rs`.

## T2 — coverage LCOV export

`yevc test --coverage-lcov <path>` implies coverage
and additionally writes an LCOV tracefile
(`SF:`/`DA:line,hit`/`LF:`/`LH:`/`end_of_record` per
file) for CI coverage services. Hit counts are 1/0 —
coverage records covered lines, not execution counts,
and the doc comment says so. An unwritable path is
exit 2, never silently dropped; a no-tests run writes
an empty tracefile (same posture as `--junit`).

## T3 — `--timeout-ms`

`yevc test --timeout-ms <ms>` sets the per-test
timeout directly and overrides `YEV_TEST_TIMEOUT_MS`;
zero and non-integer values are refused by name. The
env var and the 10 s default are unchanged.

## T4 — `--exact` filter

`--filter` stays substring by default; with `--exact`
it matches a whole label, a whole test name
(`test_ok` no longer also selects `test_ok_extra`), or
a whole program-test file name. `--exact` without
`--filter` is refused.

## T5 — near-miss and shadowed tests visible in `--list`

`test_*`/`prop_*` functions that look like tests but
are not discovered — async, generic, taking
parameters, wrong return type — now print in `--list`
as `(not discovered: <reason>)`, and unit tests in a
`tests/` file with a sibling `.expected` (program
test wins, as before) print as `(not run: file is a
program test with .expected)`. Neither is counted in
"N tests discovered" and neither changes what runs;
a silently-absent test is now visible with its reason.

## T6 — `--list` refusals + stale coverage doc

`--list` combined with `--coverage`,
`--coverage-imports`, `--coverage-json` or
`--coverage-lcov` is refused (nothing runs), matching
the existing `--junit` refusal. The `cmd_test` doc
comment no longer claims generic/async/tail lines are
uncounted by coverage (superseded in batch 16), and
the usage line lists the new flags.

## Regression

- `scripts/check_closure21_e.py` — **24/24**.
- `cargo test --release` — **127 passed** (incl. the
  updated JUnit unit test); `cargo fmt --check` clean.
- Batch-20 JUnit expectations preserved by T1's
  classification (assertion + missing-`.expected`
  still count as failures=2; no-tests still writes an
  empty report); the full batch-20 track C check was
  not re-run in this worktree (it needs a Studio
  binary build).
- Std unit count verified 118; no new file under
  `std/`; blocked units untouched.
