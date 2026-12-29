# Closure batch 67, track C — graphics/text/UI quality

Base `53191db` (batch 66), branch `closure67-c`, worktree
`~/workspace/yev-wt67c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev67c-target`); no phone proof is
claimed. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure67_c.py`. The mark/bidi audit dumped
`gfx_bidi_class` / combining / spacing / virama / advance /
mirror for all 1,114,112 codepoints and diffed it against
the Unicode data (Python `unicodedata`, Unicode 15.0).

## Graphics/text (`std/gfx.yev`)

- **Mark tables cover the exact Mn/Me/Mc sets.** The
  remaining 681 combining marks (Syriac superscript alaph,
  NKo dantayalan, Hebrew varika, Coptic/Cyrillic combining
  letters, kana voiced marks, combining half marks,
  Ethiopic marks, Kharoshthi/Sogdian marks, Arabic
  Extended-C, the astral Indic blocks) and 244 spacing
  marks split from their base cluster, read as strong or
  neutral bidi letters and charged a `?` advance. They now
  cluster, class NSM and advance 0. Remaining
  virama/halanta/killer signs (Malayalam, Lao, Tibetan
  halanta, Myanmar asat, Sundanese, Brahmi, Kaithi,
  Chakma, Sharada, Khojki, Grantha, Newa, Tirhuta,
  Siddham, Modi, Takri, Ahom, Dogra, Dives Akuru,
  Nandinagari, Zanabazar, Bhaiksuki, Gondi, Kawi,
  Kharoshthi) pull the subscript consonant into the
  conjunct cluster. Tables are range-gated so
  Latin/Hebrew/Arabic text never scans them.
- **Arabic Extended-C marks join transparently.**
  U+10EFD..U+10EFF broke joining (beh either side shaped
  isolated), classed strong R and charged a `?` advance;
  they are joining-transparent, NSM, clustered,
  zero-advance and stack below the baseline.
- **Bidi classes match UAX #9 for the audited families.**
  Semicolon was CS (ON in UAX #9, so `1;2` inside Arabic
  text resolved as one number) and vulgar fractions were
  EN (ON). Superscript/subscript digits and digit-full-
  stop forms are EN, number sign / degree / primes /
  script currency signs are ET, fraction slash and the
  small/fullwidth separators are CS, superscript and
  small plus/minus are ES, invisible operators and
  deprecated format controls are BN (they read as neutrals
  with a `?` advance), Syriac Malayalam letters are AL,
  Hanifi Rohingya and Rumi digits are AN, and CJK
  extensions G..I past U+2FFFF are L instead of neutral.
- **Bidi mirroring covers the supplemental math pairs.**
  Semidirect products, outer join, long tacks, wiggly
  fences and the U+2A79..U+2AFA less/precedes/subset
  families kept their LTR glyph inside RTL text
  (U+2A7D read as itself, now U+2A7E). Self-mirroring
  glyphs (arrows) correctly keep their codepoint.
- **Eased gradient weights are exact.** The smooth sample
  rounded the local fraction to per-mille, then the
  smoothstep to per-mille, then the channel — a triple
  rounding: a 16-per-mille black-to-white segment sampled
  at 13 read 232 against the exact smoothstep channel
  231. The eased weight `n*n*(3d-2n)/d^3` is carried
  whole and renormalised by the existing divisions.
- **Shadow falloff rounds once.** The rounded-rect shadow
  rounded the smoothstep to per-mille before deriving
  alpha: a blur-4 corner pixel read red 233 against the
  exact 232. Alpha now rounds once from the exact
  smoothstep fraction (blur is clamped to 256, so the
  numerator stays inside Int64).
- **Resample tent weights are exact fractions.** The
  upscale centre was floored to milli-texels before the
  tent weights were derived: a 2-texel strip drawn 37px
  wide read 8 at pixel 13 against the exact tent average
  8.5 → 9. Weights are now proportional to
  `2*dw - |2*dw*j - ((2i+1)*sw - dw)|`, carried whole.
- **Glyph advances round to the nearest milli-pixel.**
  Truncation biased every advance down by up to a
  milli-pixel (`?` is 5337.6 milli-px at scale 1000 and
  read 5337), so measured widths and drawn origins
  drifted left a fraction per glyph. Advances and kerns
  now round half away from zero; measure and draw use the
  same values, as before.

## Animation / accessibility (`std/animation.yev`, `std/accessibility.yev`)

- **OKLab interpolation carries exact coordinates.**
  `anim_lerp_color_oklab` interpolated the
  per-mille-rounded OKLab coordinates: ~38% of sampled
  midpoints were a full LSB off the exact OKLab midpoint
  (28,244,77 → 46,228,51 at t=0.0849 read red 29 against
  the exact 30). New internal `anim_oklab_component`
  carries the exact float; `anim_oklab_milli` keeps its
  rounded reporting value (red L still 628).
- **APCA guidance compares the unrounded Lc.**
  `a11y_apca_meets` compared the rounded per-mille value,
  so rgb(4,228,179) on black (exact Lc −74.99995, rounds
  to −75000 milli) passed the 75 body-text guidance.
  Thresholds now compare the exact Lc, as
  `a11y_contrast_at_least` does for WCAG; the milli value
  stays the reporting form (black-on-white 106041,
  white-on-black −107885, unchanged).

## Mobile UI (`std/mobile_ui.yev`)

- **Selected tab text meets AA.** The selected tab's
  label/icon painted `primary` on the `primary_container`
  pill: 4.24:1 light and 4.07:1 dark, under the 4.5:1 AA
  floor for the 12dp caption, and
  `mui_theme_contrast_ok` never audited the pair it
  paints. The selected foreground is now
  `on_primary_container` — 8.49:1 on the pill in both
  themes, a pair the theme audit already checks.
- **Clickable avatars meet the touch floor.** A clickable
  avatar — the profile-button pattern — measured 40x40dp,
  under the 48dp touch token and the 44dp floor the a11y
  audit flags. It now measures 48x48 (explicit pref size
  still overrides), the disc renders centred at its own
  size instead of inflating to fill the target, and it
  already exported as a button. A plain avatar still
  measures 40.

## Verification

- Fresh `yevc`: `cargo build --release` in this worktree
  (`CARGO_TARGET_DIR=/tmp/yev67c-target`), used for every
  probe below via `YEVC=/tmp/yev67c-target/release/yevc`.
- `scripts/check_closure67_c.py` — **closure67-c OK**
  (0 failures; OKLab exact midpoint, APCA boundary
  rejected with milli anchors unchanged, tab contrast
  8490 both themes, avatar 48x48 role button and plain
  40, Extended-C transparent/NSM/clustered, mark and
  virama clusters, bidi classes, mirror pairs with arrow
  unchanged, gradient smooth 231, shadow corner 232,
  resample 9, advance 5338).
- `check_closure66_c.py` through `check_closure52_c.py`
  — 0 failures each, run sequentially.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Formless Arabic letters still draw through the
  fallback glyph (closure62-c..66-c): the embedded font
  has no presentation forms for them, and the audit
  confirmed no existing font data covers them, so this
  remains a font-data remainder. Joining, clustering and
  measured width treat them correctly.
- Bidi classes remain block ranges outside the audited
  families: most LTR-script digits class EN by the
  closure55-c design (UAX #9 classes many of them L),
  modifier letters and astral scripts outside the added
  ranges can still class neutral, and spacing marks
  class NSM rather than the L some carry — the existing
  conventions. Bidi mirroring now covers the distinct-
  glyph pairs found by audit; self-mirroring glyphs
  correctly stay put.
- Resample weights are per-million after normalisation,
  so a footprint over ~2M texels on one axis would again
  round individual weights toward 0; no real bitmap axis
  reaches that.
- Clickable text/card nodes can still measure under the
  touch token; icon and avatar buttons are floored,
  since flooring text/cards changes layout semantics for
  every app.
