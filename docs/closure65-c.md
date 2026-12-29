# Closure batch 65, track C — graphics/text/UI quality

Base `ef38148` (batch 64), branch `closure65-c`, worktree
`~/workspace/yev-wt65c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev65c-target`); no phone proof is
claimed. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure65_c.py`.

## Graphics (`std/gfx.yev`)

- **Large downscales paint again.** Resample weights were
  normalised to per-mille, so once a destination footprint
  covered more than ~2000 texels every weight rounded to
  0: a 3000x1 black bitmap drawn at 1x1 (a photo
  thumbnail) painted nothing — white showed through where
  the exact area average is black — and a half-black /
  half-white strip read 255 instead of 128. Weights are
  now per-million exact area fractions (footprint edges
  carried as exact rationals in 1/dw-texel units, not
  milli-texels truncated toward zero); callers already
  divide by the actual weight sum. The same strip now
  reads black and 128, and the mixed-axis blit matches.
- **Gradient channels are exact rationals.** The local
  fraction inside a stop segment was rounded to per-mille
  before the channels were derived, so stops 6 per-mille
  apart, white to black, sampled at t=1 read 212 against
  the exact 212.5 → 213. The plain sample now carries
  the exact `(t-p0)/(p1-p0)` weights, rounded once; the
  eased sample still goes through per-mille smoothstep,
  which is its definition.
- **Gamma blend/lerp round once.** The squared average
  was rounded to an integer and then its root rounded
  again: black at alpha 128 over a 1/255 grey read 0
  against the exact root 0.71 → 1, and about 1.3% of the
  blend grid was a full LSB off. `gfx_isqrt_round_div`
  computes round(sqrt(n/d)) exactly from
  floor(2·sqrt(n/d)); the half-white midpoint stays 181.
- **Smoothstep rounds to nearest.** Truncation read 258
  at t=333 against the exact 258.81, biasing shadow
  falloffs and eased gradient segments dark.

## Text (`std/gfx.yev`)

- **Tag characters join their flag.** The bidi BN range
  held U+E0100..U+E01EF (variation-selector supplement)
  instead of the tag range U+E0020..U+E007F, so a
  subdivision flag's tags read as neutrals, charged a
  full '?' advance each, and the cluster split after the
  black flag (England flag cluster 1, now 7); a real
  variation selector, NSM in UAX #9, was classed BN and
  dropped from its base letter's level. Both ranges are
  now in their correct tables.
- **Syriac/Thaana are AL, astral RTL scripts are strong.**
  Syriac and Thaana were classed R, so the W2 rule never
  turned following European digits into AN; the NKo
  symbols/comma/exclamation were strong R instead of ON.
  The astral RTL scripts (Cypriot through Elymaic, Mende
  Kikakui, Adlam) were neutrals and drew in logical
  order inside Latin text; Hanifi Rohingya, Sogdian and
  the Siyaq/Arabic-mathematical blocks are AL.
  `scripts/check_closure51_c.py` pinned Syriac/Thaana as
  R; its expectation is corrected to AL with a note —
  that pin was the wrong class, verified against UAX #9.
- **Diacritical extended/supplement marks join their
  base.** U+1AB0..U+1ACE and U+1DC0..U+1DFF (phonetic
  transcription marks) split from their letter, read as
  bidi neutrals and charged a '?' advance, where the
  main combining block already joined. The astral marks
  of the RTL scripts above join theirs too.

## Contrast / accessibility (`std/accessibility.yev`)

- **Suggest-fg picks the nearer colour.** It compared
  blend steps toward black/white, not colour distance:
  0xBBBBBB on 0x888888 at 3:1 darkened to 0x3E3E3E
  (125 per channel, 171 steps) instead of lightening to
  0xECECEC (49 per channel, 183 steps). Candidates now
  compare by squared RGB distance; the closure64 edge
  suggestion (0x008480) is unchanged.
- **Reflow actually checks the fit.** `a11y_reflow_ok`
  returned true whenever the effective width reached
  320, so 1000px of content in a 1280px viewport at 400%
  zoom (320 effective) read as reflowing while needing
  2D scrolling. Content must now fit the effective
  width: 320 fits, 321 does not.
- **Scaled font size rounds.** 12.345pt at 1.5x read
  18517 against the exact 18517.5 → 18518.

## MUI (`std/mobile_ui.yev`)

- **Touch-target width floors.** An empty checkbox/radio
  measured 36dp wide and a one-letter tab 34dp — under
  the 48dp touch token their heights already honoured
  and under the 44dp floor the a11y audit flags. All
  three now measure at least the touch token wide;
  explicit pref sizes still override, as elsewhere.

## Verification (sequential)

- Fresh compiler: `CARGO_TARGET_DIR=/tmp/yev65c-target
  cargo build --release` in this worktree, then
  `YEVC=/tmp/yev65c-target/release/yevc python3
  scripts/check_closure65_c.py` — OK (3000→1 black and
  128 half-strip, weights 333/999000, upscale tent
  0/64/191/255, gamma 1/1/181, gradient 213/128/43,
  smoothstep 259, flag cluster 7, tag BN zero advance,
  VS NSM, Syriac/Thaana/Hanifi/Sogdian/Arabic-math AL,
  Adlam/Phoenician R, NKo comma ON, diacritical marks
  clustered NSM zero advance, reflow 0/1/0, scaled font
  18518, suggest 0xECECEC meeting 3:1, touch widths 48).
- `check_closure64_c.py` through `check_closure52_c.py`
  — 0 failures each.
- `check_closure51_c.py` — 2 failures, the known
  pre-existing slider pair, unchanged (after correcting
  its Syriac/Thaana expectation as noted above; before
  that correction this branch showed those 2 extra,
  caused by the intentional class fix).
  `check_closure50_c.py` — 1 failure, the known
  pre-existing big_curve_len, unchanged.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**. `tests/wave7_engines/
  engines7_test.yev`: **ENGINES7 TEST PASSED** (run from
  a directory containing `target/`, which its resource
  checks write into). `tests/wave5_engines/
  engines5_test.yev`: accessibility 54/54, animation
  88/88.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Resample weights are per-million, so a footprint over
  ~2M texels on one axis would again round individual
  weights toward 0; no real bitmap axis reaches that.
- Bidi classes are block ranges: unassigned codepoints
  inside an RTL block class with the block, and astral
  combining marks outside the RTL scripts (e.g. Indic
  astral blocks) remain a subset, as before. Bidi
  mirroring still covers a subset of the 553
  Bidi_Mirrored codepoints.
- Formless Arabic letters still draw through the
  fallback glyph, as noted in closure62-c/63-c/64-c.
