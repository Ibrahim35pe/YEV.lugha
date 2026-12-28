# Closure batch 61, track C — graphics/text/UI quality

Base `d26c812` (batch 60), branch `closure61-c`, worktree
`~/workspace/yev-wt61c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree; no phone proof
is claimed — the next app Ibrahim runs on his phone is the
device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure61_c.py`.

## Bidi (`std/gfx.yev`)

- **W7 runs after W4–W6 (UAX #9 order).** W7 ran before
  W5, so in RTL text the number in "abc 50%" became L
  before the percent sign could join it as a terminator;
  the sign stayed a neutral at the paragraph level and
  detached to the front of the phrase — visual order read
  "%abc 50" instead of "abc 50%" (same for "1$"). The
  weak-type rules now run W2, W4, W5, W6, W7.

## Text (`std/gfx.yev`)

- **Kern base parity for odd-capital ranges.** The Latin
  Extended-A ranges for L (U+0139–U+0142), N
  (U+0143–U+0148) and Z (U+0179–U+017E) start on odd
  codepoints, so the capital is the odd one; the
  even-capital rule mapped Ĺ to lowercase l and ĺ to L.
  "ĹY" missed the L-Y kern (measured 23px where "LY" is
  22px at scale 2000) and "ĺY" kerned like a capital.
  All 187 composition pairs were also verified against
  Unicode NFC — none wrong.

## Graphics (`std/gfx.yev`)

- **Pie apex coverage is the true fraction.** The signed
  distance at the apex is 0 (both boundary rays pass
  through it), so the centre pixel read half coverage for
  any sweep: 128 for a quarter pie (exact 64) and 128 for
  an eighth slice (exact 32), and a small pie inked 11%
  over its area (r=3 quarter 7.86px against 7.07px). The
  3×3 apex neighbourhood is now supersampled 10×10;
  centre reads 64 / 38 and the small pie 7.61px.
- **Integer sine is correctly rounded and monotonic.**
  At the old 1e5 fixed-point scale with truncating
  divisions, `gfx_sin_milli` was off by a full per-mille
  at 1780 of 360000 milli-degree steps and not monotonic
  in the first quadrant (992 at 82.518°, then 991 at
  82.519°), so a rotating shape's radius jittered as it
  crossed those angles. Now 1e6 scale with rounded
  divisions; monotonic over the quadrant, spot values
  exact (sin 30° = cos 60° = 500).

## Animation (`std/animation.yev`)

- **Sine folds to [-π/2, π/2].** The Taylor series at
  |r| near π cancelled terms of size ~5 down to ~0, so
  `anim_sin(π)` read -7.7e-7 instead of 0 and the sine
  easings ended at 0.999999 — a tween never quite reached
  its target. Max error over [0, 2π] is now ~1e-9 and
  easing endpoints read exactly 1.
- **Spring step is the exact solution.** Semi-implicit
  Euler in 1ms substeps read 0.3441 at t=0.1s for
  stiffness 100 / damping 10 against the exact 0.3403
  (1.1% fast, overshoot peak shifted), and stiff springs
  needed up to 200000 substeps per frame. The update now
  evaluates the closed-form damped-oscillator solution
  per regime (under / critical / over, plus the
  zero-stiffness coast/decay), so one step of any dt
  lands on the true value and velocity (0.340299 at
  100ms, critical 0.959572 and overdamped 0.826595 at
  500ms, all matching the analytic values).

## MUI (`std/mobile_ui.yev`)

- **Pie chart slices composite coverage-weighted.**
  Drawing each slice straight onto the canvas with
  alpha-over left a pale seam along every slice boundary:
  a pixel centred on a boundary is half covered by each
  neighbour, and two half-alpha blends compose to 75%, so
  25% of the surface showed through (four quarter slices
  inked 4989px against the disc's 5027px; the boundary
  pixel read (80,186,119) against the exact slice average
  (30,131,154)). Each slice's coverage is now rendered
  separately and blended once per pixel at the summed
  coverage with the coverage-weighted colour; the
  boundary pixel reads (30,131,155) and rim pixels still
  blend into the surface.

## Verification (sequential)

- Fresh compiler: `cargo build --release` in this
  worktree, then `python3 scripts/check_closure61_c.py`
  — OK (visual "abc 50%" intact, kern -70/0, pie centre
  64, sine monotonic, spring 340299 micro, seam pixel
  1999771).
- `check_closure60_c.py`, `59`, `58`, `57`, `56`, `55`,
  `54`, `53`, `52`, `49`, `48` — 0 failures each.
- `check_closure51_c.py` (2 failures) and
  `check_closure50_c.py` (1 failure) — the known
  pre-existing failures, unchanged counts.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**; `tests/wave5_engines/
  engines5_test.yev`: **ENGINES5 TEST PASSED**.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Adjacent AA shapes drawn separately elsewhere (two pie
  wedges via `gfx_fill_pie_aa` directly, triangle fans)
  still compose coverage by alpha-over, as in every
  mainstream renderer; the chart now composites its own
  slices exactly.
- The eighth-slice apex centre reads 38 against the
  exact 32: the 10×10 supersample counts the diagonal
  boundary samples as inside. Still far from the old 128.
