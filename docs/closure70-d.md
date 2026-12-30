# Closure batch 70-d — CI + docs

Base `98322ee` (162 std units), branch `closure70-d`, no push.

- **CI:** the repo had no `.github/` at all.
  `.github/workflows/ci.yml` now runs on push to `main` and on
  pull requests: `cargo fmt --all -- --check`,
  `cargo clippy --release --all-targets -j2 -- -D warnings`,
  `cargo test --release -j2`, `cargo build --release -j2`, then
  the mandatory check suite. Making those gates pass on the
  merged tree required a mechanical `cargo fmt` (7 files) and
  fixing 4 clippy errors in `src/debugger.rs` (two collapsible
  `Stmt::Return` matches, `&mut Vec` → `&mut [_]`, one needless
  borrow) — no behaviour change.
- **Unified runner:** `scripts/run_checks.py` runs the mandatory
  checks strictly sequentially, each with its own timeout
  (gen_std_docs, closure50_c, closure51_c, closure69_a–d,
  closure_docs, closure70_d), `--list`/`--only` supported, a
  missing/failing/timing-out check fails the run, and it refuses
  to start without `target/release/yevc`. The hundreds of dated
  `check_closure*.py`/`check_deepen*.py` probes are deliberately
  not mandatory: several assert the 118-unit tree of their day.
- **Counts:** README examples 295 (152+143) → **302 (159+143)**;
  library guide 131 units → **162 units, 143 with examples**,
  and it no longer claims every unit has an example (the other
  19 pages say "No runnable example yet"). 16 stale generated
  `docs/std/` pages regenerated (`gen_std_docs.py --check` was
  failing on the merged tree). `check_closure_docs.py` updated
  118 → 162 units / 143 examples and now also guards the README
  and guide counts, the license wording and the docs index; it
  prefers the release compiler instead of demanding a debug one.
- **Stale docs labelled:** new `docs/README.md` separates current
  references from dated historical reports (wave/closure reports,
  `CLOSURE_PASS.md`, `SPEC_COVERAGE.md`, …) and explains why
  their counts (e.g. 118 units) differ from today's; README's
  Documentation section says the same. Dated reports themselves
  were not rewritten.
- **CONTRIBUTING/license:** CONTRIBUTING named
  `python3 scripts/check_*.py` (a glob passed as arguments — it
  never ran the suite); it now names the exact fmt/clippy/test/
  run_checks gates CI runs. `Cargo.toml` said
  `MIT OR Apache-2.0` while `LICENSE`, README and CONTRIBUTING
  are MIT only and no Apache text exists in the repo;
  `Cargo.toml` now says `MIT`, consistent everywhere.
- **closure50_c/51_c reproduced, both stale, neither a
  regression:** 50c expected exactly 1477 font glyphs (font has
  since grown to 3619 — now a `>= 1477` floor) and curve length
  1996 (closure52-c milli-pixel accumulation made it the exact
  2000). 51c slider taps predated the closure54-c knob-radius
  track inset (taps moved +7px, inset tap pinned to minimum).
  Both scripts also lost their sibling-tree `../yev` compiler
  fallback and now fail instead of skipping when yevc is absent.
- **Audit:** `scripts/check_closure70_d.py` (78 checks) pins all
  of the above.

Verification (sequential, `-j2`): `cargo fmt --check` clean,
`cargo clippy --release --all-targets -- -D warnings` clean,
`cargo test --release` 174/174, `scripts/run_checks.py` 8/9 —
gen_std_docs, closure50_c, closure51_c, closure69_a–d and
closure70_d (78 checks) pass; `closure_docs` still fails with
22 pre-existing failures on the merged tree (24 before this
batch fixed the guide raw-string output order and the
studio_theme expected output): ~14 examples trap with
"string slice is not on a UTF-8 character boundary" (std
join-helpers copy byte fragments via `slice(0, len)` and the
runtime now validates boundaries — systemic, in
runtime/std, not docs), ~7 SQLite trial examples fail with
"cannot write database file"/"unknown mode" when run bare
without their documented arguments, and closure29_c needed
the per-example timeout raised (passes alone in ~35s).
Those are named here, not hidden: CI will be red on
`closure_docs` until the slice/SQLite-example issues are
fixed in their own tracks.
