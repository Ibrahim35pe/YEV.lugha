# Closure batch 29 track B — stage 9 decimal Ziv
# exact boundary

Base `a4123da` (closure batch 28 merged), branch
`closure29-b`, worktree `~/workspace/yev-wt29b`.
Additions only, **no new std units** (118), local
commit, no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`, stage-1
self-host) not attempted. Phone/device proof last,
as ordered.

Evidence: `scripts/check_closure29_b.py` (below).
Example: `examples/closure29_b.yev`.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track
works the one remaining true stage-9 item from
`docs/closure28-c.md`; it does not by itself close
stage 9 (declared/external and device items remain
as recorded there).

## Remaining before this batch (stage 9, 1 true)

12. Decimal Ziv loop pathological rounding-boundary
    case (libmpdec exact boundary analysis not
    replicated): guard work to 20000 digits, so a
    true value within ~10^-20000 of a rounding
    boundary could still settle wrong, and the last
    level was answered anyway.

## Closed here

1. **Rigorous interval (ball) arithmetic** in
   `std/decimal.yev`. Every interval operation
   rounds endpoints outward (FLOOR lo, CEILING hi)
   to the work precision; series tails are widened
   by a proven geometric bound (atanh ratio
   <= 0.5041, tail < 2.02x next term, widened 3x;
   exp Taylor ratio <= 0.0625, widened 2x); square
   roots are candidates verified by exact squaring
   (`lo^2 <= a.lo`, `hi^2 >= a.hi`), widening the
   margin until the verification holds; ln(10) is
   computed by the same machinery
   (`2 * ln(sqrt(10))`), no constant taken on trust.
   An interval therefore always contains the true
   value.
2. **Ziv loop answers only on proof.** Guard
   precision doubles until both interval endpoints
   finalise to the same context form with the same
   signals; every value in the interval, the true
   value included, then rounds to that form, so the
   answer is the correctly rounded one. Interval
   width is O(work * 10^-work) relative, so the loop
   settles for every true value not exactly on a
   rounding boundary. At the 20000-digit work cap
   it now **refuses** (None, no signals) instead of
   answering an unproven value: no wrong rounding
   is ever returned.
3. **Exact-boundary analysis.** exp/ln of a non-zero
   rational and log10 of a rational other than a
   power of ten are never a (rational) boundary
   value (e^r irrational for rational r != 0;
   ln(a) = r would give a = e^r; log10(a) = u/v in
   lowest terms forces a^v = 10^u, whose prime
   exponents force v = 1; powers of ten and 1 are
   already exact paths in the callers). A fractional
   power can be exactly rational
   (1.1025^0.5 = 1.05, halfway at precision 2), so
   power gets exact rational detection: with reduced
   exponent y = p/q and x = C * 2^e2 * 5^e5 (C
   coprime to 10), x^y is rational exactly when q
   divides e2 and e5 and C is a perfect q-th power
   (candidate root decided by exact power
   comparison). A terminating exact value within
   the digit budget around the context precision is
   finalised exactly, in every rounding mode. A
   proven-exact value outside that budget
   (non-terminating, or a coefficient longer than
   precision + 1 digits, which cannot be a boundary
   at that precision) is left to the interval loop,
   which settles it because it is not on the
   boundary. Detection budgets: coefficient caps
   apply after trailing-zero stripping (a boundary
   value padded with 30000 zeros is still detected),
   perfect-power test to a 20000-digit core, skipped
   only when the exact coefficient provably exceeds
   precision + 1 digits.
4. **Older context surface routed through the same
   loop.** `decimalx_ctx_exp/ln/log10` and the
   fractional path of `decimalx_ctx_power` previously
   used a guard form capped at 1000 digits of work;
   they now delegate to the signal forms with traps
   off, so they are correctly rounded too (and
   exp/ln/log10 round to nearest whatever the
   context mode, as Python does). The explicit-
   precision primitives (`decimal_exp` and friends)
   are unchanged.

## Remaining after this batch (stage 9)

True remainders: **0** closable here. Item 12 is
closed in the sense above: correctly rounded
whenever an answer is returned, exact on rational
boundaries within the detection budgets, and a
refusal rather than a wrong answer at the
20000-digit work cap. The honest residue is that
cap itself, a resource bound, not a correctness
gap: a true value within ~10^-20000 of a boundary
without being exactly on it (or an exact boundary
whose detection exceeds the budgets in item 3,
e.g. a base coefficient over 20000 significant
digits) is refused (None) where libmpdec would
eventually answer. Raising the cap is a performance
question (digit-string arithmetic is quadratic);
the previous item-13 performance face is unchanged.
The 9 declared items and the device/external/hosted
list (D1–D5, macOS/Windows sandbox application)
from `docs/closure28-c.md` are unchanged. Blocked,
untouched: `yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`, stage-1 self-host.
Phone/device proof last.

## Verification

Sequential, `TMPDIR` under `target/`:

- `scripts/check_closure29_b.py`: **135/135**.
  Value-and-flags comparison against Python's
  decimal (libmpdec) over a precision/mode grid,
  exact boundary powers in all 8 rounding modes,
  a 30000-zero-padded boundary, a 6001-digit-base
  exact boundary at precision 3000, near-boundary
  cases with the true value 10^-80 above/below a
  halfway point (arguments built with mpmath at
  140 digits), huge/tiny arguments, and
  overflow/underflow/subnormal/clamp contexts.
  Two expectations are decided by exact arithmetic
  rather than the oracle: Python's `Context.power`
  is documented as not correctly rounded in all
  cases, and libmpdec misses the exact halfway
  (10^3000+5) under HALF_UP and the 10^-80-above-
  halfway power; the interval proof answers both
  correctly.
- Regressions touching changed paths:
  `check_closure28_c.py` 36/36,
  `check_closure23r2_e.py` 498/498,
  `check_closure24_d.py` 256/256.
- `cargo test --release`: **148 passed, 0 failed**
  (no Rust changed). `cargo fmt --check`: clean.
