# Closure batch 60, track C — graphics/text/UI quality

Base `77aac46` (batch 59), branch `closure60-c`, worktree
`~/workspace/yev-wt60c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree; no phone proof
is claimed — the next app Ibrahim runs on his phone is the
device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure60_c.py`.

## Graphics (`std/gfx.yev`)

- **Wu AA line intercept is exact.** The anti-aliased line
  accumulated a truncated per-mille gradient, drifting by
  the division remainder: a 10000×3333 line ended 3px
  short of its endpoint (full ink at y=3330, none at the
  true y=3333) and sat 1.5px low at its midpoint, despite
  the "exact endpoints" comment. Each step now
  floor-divides the exact rational intercept; endpoints
  and midpoint read full ink exactly on the line.

## Arabic shaping (`std/gfx.yev`)

- **Main-block and Extended-B letters join.** Joining
  types came only from the presentation-form table, so
  every Arabic letter the embedded font has no forms for
  — U+0620, the U+066E..U+06FF groups (wavy-hamza alefs,
  high-hamza forms, dal/reh/seen/kaf/heh variants,
  U+06D5, U+06EE..) and all of Arabic Extended-B
  (U+0870..U+088E) — returned NONE and a beh either side
  shaped isolated (forms 0,0,0 instead of 2,1,0 or
  2,3,1). Joining now follows ArabicShaping.txt for the
  whole block; the form table still wins where it lists
  a letter, since its glyphs bound the usable forms
  (U+0649/U+06BA stay right-joining for that reason).
- **Wrong types corrected.** U+075A (dal group) was dual,
  U+077A/U+077B (yeh barree with digit) were right,
  U+08AD/U+08C9 (non-joining) were right, and the ext
  table listed U+0677 as non-joining instead of right.
- **U+0674 high hamza is a letter, not a mark.** It is
  Lo / Joining_Type U / bidi AL in Unicode, but it was
  treated as a transparent combining mark: neighbours
  joined through it (forms 2,0,1) and it measured zero
  width. It now breaks joining, reads AL, and advances
  by its real glyph. This corrects the closure59-c
  claim; that check's two expectations are updated with
  a note.

## Bidi (`std/gfx.yev`)

- **Extended-B is Arabic.** The block was absent from
  `gfx_text_is_arabic`, so its letters were bidi neutrals
  (ON) and its marks unclassed; they now read AL/NSM,
  with U+0890/U+0891 as AN prepends.
- **AN/ON cases that never ran.** U+0600/U+0601 were AL
  instead of AN, and U+06DD (AN) / U+06DE (ON) read NSM
  because the combining-mark and joining-transparent
  ranges swallowed them before their AN/ON cases.
  U+06E5/U+06E6 small waw/yeh were AL instead of NSM.
- **Extended Arabic-Indic digits are EN.** Persian/Urdu
  digits (U+06F0..U+06F9) were classed AN like
  Arabic-Indic digits, putting "a ۱۲ b" at embedding
  level 2 in an LTR paragraph; UAX #9 classes them EN,
  so W7 applies and they sit at level 0. Arabic-Indic
  digits stay AN at level 2.

## 3D (`std/graphics3d.yev`)

- **Angle, projection and quaternions survive extreme
  scales.** Closure59-c scaled `g3_vec_length`, but
  `g3_vec_angle_deg` still formed dot(a,b)/(la·lb) —
  parallel (1e200,0,0) and (1e-200,0,0) pairs both read
  90° (inf/inf and 0/0 through the NaN clamp) instead of
  0°, and a huge 45° pair read 90°. `g3_vec_project`
  read NaN at 1e200 and zero at 1e-200. Quaternion
  length/normalize/inverse used the plain sum of
  squares: normalising (1e200,0,0,1e200) gave the zero
  quaternion (rotation collapsed to identity) and
  (1e-200,0,0,1e-200) gave identity. All now go through
  component-scaled lengths and unit vectors; normalize
  divides per component so subnormal lengths cannot
  overflow through 1/len. Measured after: angles
  0/0/45°, quaternion x = 707 milli both ways, rotation
  (0,1,0) -> (0,0,1), inverse x = -5.0e-201.

## MUI (`std/mobile_ui.yev`)

- **Fling tail survives the frame cap.** The analytic
  geometric tail was only added when the simulation loop
  stopped on velocity, not when the 600-frame cap
  stopped it: at friction 999 a 1000dp/s fling still
  moves at ~549dp/s after 600 frames, and the dropped
  tail read 7522dp against the exact total of 16667dp
  (friction 990: 1666 -> 1667 with the rounded per-frame
  step). The tail now always applies.

## Verification (sequential)

- Fresh compiler: `cargo build --release` in this
  worktree, then `python3 scripts/check_closure60_c.py`
  — OK (Wu endpoint/midpoint exact, joining forms
  2,1,0 / 2,3,1 / 0,0,0 as pinned, Persian digits at
  level 0, g3 angles 0/0/45000 milli-deg, fling 16667).
- `check_closure59_c.py` (with the two high-hamza
  expectations corrected as above), `58`, `57`, `56`,
  `55`, `54`, `53`, `52`, `49`, `48` — 0 failures each.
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
- Letters that now join but have no embedded glyph
  (Extended-B, many U+06xx variants) shape by form and
  draw through the existing fallback, as with the
  Supplement/Extended-A letters in closure59-c.
- U+0649 alef maksura and U+06BA noon ghunna are
  dual-joining in Unicode but stay right-joining here:
  the presentation-form block and embedded font only
  carry isolated/final glyphs for them, and medial
  would alias another letter's glyph.
