# Closure batch 63, track C — graphics/text/UI quality

Base `426234e` (batch 62), branch `closure63-c`, worktree
`~/workspace/yev-wt63c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev63c-target`); no phone proof is
claimed — the next app Ibrahim runs on his phone is the
device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure63_c.py`.

## Graphics (`std/gfx.yev`)

- **`gfx_atan2_milli_deg` is accurate to half a
  milli-degree.** The CORDIC table truncated every entry
  (atan(1/32) is 1789.91 milli-deg, tabled 1789) and the
  shift divisions truncated toward zero, so the result
  was off by up to 4.3 milli-degrees over the circle
  (atan2(52681, 84998) read 31786 against the true
  31790.26) — enough to flip arc/pie boundary
  classification early at large radii. The angle now
  accumulates in nano-degrees with rounded divisions
  and inputs are scaled down before the CORDIC gain can
  overflow; the same input reads 31790. The pinch
  rotation expectation in `check_closure51_c.py` is
  corrected to the true 80159 (was 80160, the old
  error).
- **Rotated/sheared `fillRect` anti-aliases at the pixel
  centre.** The general path inverse-mapped the pixel's
  top-left corner through the inverse transform's
  whole-pixel translation and painted full alpha: a
  20x10 rect rotated 45° inked 203 hard pixels for
  200px of area, shifted half a pixel north-west, with
  a staircase edge. Coverage is now analytic from the
  source-space signed distance to the rect, scaled by
  sqrt(|det|) like the tilted-ellipse path: ink reads
  198.93px, the edge pixel on the boundary is
  half-covered and the pixel just past the corner is
  empty. Axis-aligned fills are unchanged.

## Text (`std/gfx.yev`)

- **Remaining relation pairs mirror in RTL text.** The
  not-less / precedes / square-image / curly-logic
  families (U+2268–2269, U+226E–2281, U+228F–2292,
  U+22B0–22B1, U+22D6–22E3, U+22E6–22ED) kept their
  LTR glyph inside Arabic formulas, so ⊏, ⋖ and ≮ read
  backwards. Pairs are the Unicode
  Bidi_Mirroring_Glyph values.
- **Hangul extended jamo join their syllable.** Only
  the main jamo block took part in GB6–GB8 cluster
  joining, so a syllable spelled with L-extended
  U+A960, V-extended U+D7B0 and T-extended U+D7FB
  split into three clusters (wrap/backspace could
  strand each letter). The extended blocks are the
  same GCB classes and now join identically.

## 3D (`std/graphics3d.yev`)

- **Sine folds to [-π/2, π/2].** This copy of the sine
  never got the closure61-c fold animation received:
  the Taylor series at |r| near π cancelled terms of
  size ~5 down to ~0, so `g3_sin(π)` and `g3_cos(π/2)`
  read 7.7e-7 instead of 0 and every 90° rotation
  matrix carried that shear. Both read 0 now;
  sin(2.5) is unchanged at 0.598472.
- **`g3_atan` survives huge and infinite arguments.**
  The half-angle reduction squares its argument, so
  atan(1e200) read 0, atan(inf) read NaN, and
  atan2(1e200, 1) / atan2(1, 1e-200) — whose ratio
  overflows — read 0 instead of π/2. Arguments above 1
  go through the reciprocal identity; atan2 handles
  infinite arguments directly (atan2(inf, inf) is π/4,
  was 0 through inf/inf = NaN).
- **Small vector angles are exact.** `g3_vec_angle_deg`
  used acos(dot), which loses the angle entirely below
  ~1e-8 rad (dot rounds to 1: (1,0,0) vs (1,1e-8,0)
  read 0° instead of 5.73e-7°) and was already 0.04%
  off at 1e-6. It now uses atan2(|cross|, dot) on the
  unit vectors: 573 nano-degrees for the 1e-8 case,
  exact at 180°, and the huge-scale cases from
  closure60-c still read 0/0/45 (that check's probe now
  rounds instead of truncating 44.999999999°).
- **Matrix inverse is scale-invariant.** The pivot test
  was an absolute 1e-12, so diag(1e-13) — and
  diag(1e-13, 1, 1, 1) — reported singular and
  returned identity, silently making the normal matrix
  of a tiny-scaled model identity too. Rows are scaled
  to unit max before Gauss-Jordan (scaled partial
  pivoting) and the inverse's columns rescaled after;
  diag(1e-13) inverts to 1e13 and a truly singular
  matrix still reports `ok=false`.
- **Decompose survives huge columns.** Column lengths
  were a plain sum of squares: a 1e200 column read
  scale inf and its rotation collapsed to 0. Lengths
  go through the scaled `g3_vec_length` and the mirror
  test is the triple product of the unit columns;
  scale reads 1e200 with identity rotation, and a
  mirrored matrix still folds the sign into scale.x.

## Verification (sequential)

- Fresh compiler: `CARGO_TARGET_DIR=/tmp/yev63c-target
  cargo build --release` in this worktree, then
  `YEVC=/tmp/yev63c-target/release/yevc python3
  scripts/check_closure63_c.py` — OK (atan2 31790,
  rotated-rect ink 19893 centi-px with half-covered
  edge pixel, mirror pairs both directions, Hangul-ext
  cluster end 3, sin(π)/cos(π/2) 0, atan/atan2 π/2 at
  extremes, tiny angle 573 nano-deg, diag(1e-13)
  inverse ok with m00 = 1e13, decompose finite).
- `check_closure62_c.py`, `61`, `60` (probe rounding
  note above), `59`, `58`, `57`, `56`, `55`, `54`,
  `53`, `52`, `49`, `48` — 0 failures each.
- `check_closure51_c.py` (2 failures, the known slider
  pair; the pinch expectation corrected as above) and
  `check_closure50_c.py` (1 failure, big_curve_len) —
  the known pre-existing failures, unchanged counts.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**. `tests/wave7_engines/
  engines7_test.yev`: **ENGINES7 TEST PASSED**.
  `tests/wave5_engines/engines5_test.yev` still stops
  with "string slice is not on a UTF-8 character
  boundary"; verified identical on the untouched base
  `426234e`, so it is not a regression from this track.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- The rotated-rect coverage scale sqrt(|det|) is the
  area scale, not the exact directional scale, so the
  AA transition width varies slightly around the rim
  (same limit as the tilted ellipse); inside/outside
  at pixel centres is exact.
- Bidi mirroring still covers a subset of the 553
  Bidi_Mirrored codepoints (brackets, relations and
  the common operators); exotic math operators whose
  mirror is a distinct glyph remain unmirrored, and
  formless Arabic letters still draw through the
  fallback glyph as noted in closure62-c.
