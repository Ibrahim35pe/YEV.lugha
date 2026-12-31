# Closure batch 72-d — docs/CI/audit coherence

Base `7a5cc5d` (batch 71 merged), no push. Track D only: docs,
`.github/`, `scripts/run_checks.py`, plus this report and
`scripts/check_closure72_d.py`. No compiler/runtime/std/Studio/
example code changed.

## Audit (read-only first)

Current counts verified against the tree, all consistent:
162 std units, 162/162 with examples, 327 examples total
(165 root + 162 std), `docs/std/` 164 pages, audit status in
`docs/std-status.tsv` = **15 complete in full / 38 complete
except device proof / 109 incomplete**, summing to 162.
README, `docs/README.md` and CONTRIBUTING already quote these.

Inconsistencies found and fixed (closable here):

- `docs/README.md` still called `CLOSURE_PASS.md` "the running
  closure log through batch 69" and named `closure70.md` as the
  newest per-batch report; both now say batch 71.
- `docs/CLOSURE_PASS.md` jumped from Batch 69 to Batch 71 —
  batch 70 had no entry. Added, sourced from `docs/closure70.md`
  (fixed point 23,051,480 B, examples 143→162/162, Studio
  language layer, CI + runner, cargo test 174/174), in order.
- `scripts/check_closure71_a.py` (binary-slice + Option/bare-
  temporary RAII differential probes) gated nothing: only
  71_b/c/d were in the mandatory set. The runner now gates it
  with per-check env `SKIP_FIXED_POINT=1` (new `CHECK_ENV` in
  `run_checks.py`), so the probes gate every change while the
  fixed-point re-proof stays the manual per-batch proof, same
  as `closure70_a`. Timeout 1800s.
- CI arithmetic: adding 71_a (30m) + 72_d (5m) took the
  per-check timeout sum to 310m against a 300m job timeout —
  no room for fmt/clippy/cargo test/build before the suite.
  `timeout-minutes` 300 → 360; `check_closure72_d.py` pins
  job > sum + 30m headroom (71_d's inequality still holds).

## Verification

`scripts/check_closure72_d.py` pins all of the above plus
tree-derived counts and status sums. Targeted runs via
`scripts/run_checks.py --only …` are recorded in the batch
report to the parent; `closure_docs` (3600s gate) was not
re-run for this docs/scripts-only track.

## Remainders, categorised

Closable here, other tracks / later batches:

- Field/method temporary drop (batch 71-a remainder).
- Studio mui preview is static extraction, not the layout
  engine (batch 71-c remainder).
- The 109 status-(3) units' named code remainders, per
  `docs/std/STATUS.md`; chapters 0/31 in the specs' full sense.
- `closure70_a`/`71_a` fixed-point re-proofs stay manual
  per-batch proofs when the compiler changes.

External (not closable on this host):

- Device/platform proof for the 38 status-(2) units and phone
  proof of «تطبيق خارجي»/new paths (Ibrahim's phone).
- iOS proof (needs macOS/Xcode); hosted registry instance;
  live external services/codecs named in STATUS.md remainders.
- CI has still never run on GitHub (no push yet); the workflow
  is verified only by reading + timeout arithmetic here.
