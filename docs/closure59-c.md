# Closure batch 59, track C — graphics/text/UI quality

Base `1c9a21e` (batch 58), branch `closure59-c`, worktree
`~/workspace/yev-wt59c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree; no phone proof
is claimed — the next app Ibrahim runs on his phone is the
device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure59_c.py`.

## Graphics (`std/gfx.yev`)

- **Path fill coverage uses the winding tie-break.** The
  fills sample pixel/sub-pixel centres, and a sample
  exactly on an edge counted as inside, biasing ink by
  half a sample along the whole edge: a diamond of exact
  area 3200 (diagonals 80×80) inked 3220 with the 4×4 AA
  fill and 3280 with the hard fill, because its 45°
  edges pass through sample centres. Coverage sampling
  now goes through `gfx_path_contains_flat_cov` with the
  consistent half-open rule and inks exactly 3200 both
  ways; hit-testing (`gfx_path_contains`) keeps the
  documented on-edge-inside convention, verified in the
  check.
- **Ellipse distance is the true signed distance.**
  `(q − 1) · min(rx, ry)` is the distance only on the
  minor axis; at the end of the major axis of a 30×15
  ellipse it halved the distance, so the 1px outline
  inked 188.9px against its 145.3px perimeter (the same
  ink as a radius-30 circle) and a pixel 1px outside the
  side read half coverage where the top read none. New
  `gfx_ellipse_sd_mille` computes `(q − 1) / |∇q|` and
  drives the outline, the fill, and the `drawCircle`
  annulus, fill+stroke union and clipped passes. Outline
  ink is now 144.6px, side/top outside pixels both read
  no coverage, and the 25×10 fill inks 785.96 against
  the exact π·250 = 785.40 (the closure49 expectation
  updated 786 → 785 with a note, as closure58 did for
  its triangle).

## Arabic shaping / bidi (`std/gfx.yev`)

- **Supplement and Extended-A letters join.**
  `gfx_text_is_arabic` and the bidi table covered
  U+0750–U+077F and U+08A0–U+08FF, but joining returned
  NONE for every letter there, so a beh either side of
  one shaped isolated instead of initial/final
  (forms 0,0,0 instead of 2,3,1). Right-joining are the
  dal/reh/alef/waw/zain/yeh-barree based letters, the
  rest dual, per Unicode joining types.
- **Extended-A marks are transparent/NSM.** Only
  U+08E3.. were transparent, so U+08CA–U+08E1 broke
  joining between dual letters and were strong AL in
  bidi; U+0674 (high hamza) did the same. U+08E2 is
  the exception: non-joining, bidi AN (it read NSM),
  still a grapheme prepend.

## Animation (`std/animation.yev`)

- **step-start jumps at t = 0.** CSS `step-start` is
  `steps(1, jump-start)`, but `anim_ease` read 0 at
  t = 0 while `anim_steps(1, ANIM_JUMP_START, 0)` read
  1. Both read 1 now; step-end still reads 0.
- **Angle lerp is O(1).** `anim_lerp_angle_deg` reduced
  by repeated subtraction, so an accumulated rotation
  of 3.6×10¹¹ degrees effectively hung (verified by
  timeout before the fix). Truncation-based reduction
  keeps the exact ranges: delta in (−180, 180], result
  in [0, 360); 0 → 360000000010 at t = 0.5 reads 5°.
- **sqrt/cbrt of ±inf return inf** instead of looping
  forever in the scale-down loop (inf/4 is still inf).

## 3D (`std/graphics3d.yev`)

- **Length is component-scaled.** The plain squared
  length overflowed to inf past ~1e154 components —
  normalising (1e200, 1e200, 0) hung in `g3_sqrt(inf)`
  (verified by timeout) — and underflowed to 0 below
  ~1e-162, so (1e-200, 0, 0) normalised to the zero
  vector. Scaling by the largest component gives
  (707, 707, 0) milli and (1000, 0, 0) milli
  respectively; `g3_sqrt(inf)` returns inf.

## Accessibility (`std/accessibility.yev`)

- **The touch-target minimum never shrinks.** At 0.5×
  text scale `a11y_min_touch_target_milli` read 22000,
  half the 44pt floor it exists to guarantee. It now
  floors at 44000 and still grows with scale (88000 at
  2×).

## Verification (sequential)

- Fresh compiler: `cargo build --release` in this
  worktree, then `python3 scripts/check_closure59_c.py`
  — OK (diamond ink exactly 3200000 milli-px AA and
  hard, ellipse outline 144564, supplement forms
  2,3,1, step-start 1000, huge angle 5000 milli-deg,
  g3 norm 707, touch floor 44000).
- `check_closure58_c.py`, `57`, `56`, `55`, `54`, `53`,
  `52`, `49`, `48` — 0 failures each (49's ellipse-ink
  expectation updated as above).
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
- Supplement/Extended-A letters now join and shape by
  form, but the embedded font still has no glyphs for
  them; they draw through the existing fallback.
- Explicit bidi embeddings (LRE..PDF) remain zero-width
  controls, as before; isolates are the implemented part.
