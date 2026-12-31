# Closure batch 64, track C — graphics/text/UI quality

Base `219b411` (batch 63), branch `closure64-c`, worktree
`~/workspace/yev-wt64c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev64c-target`); no phone proof is
claimed — تطبيق خارجي on Ibrahim's phone is the device check for
the next app built on this branch. Nothing pushed, no app
sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure64_c.py`.

## Graphics (`std/gfx.yev`)

- **HSL/HSV channels are exact rationals.** Chroma was
  rounded to whole per-mille before the channels were
  derived, so hsl(0, 111, 777) read r=205 against the
  exact 204 (chroma 49.5 per-mille rounded to 50, then
  amplified into the byte) and hsv(0, 37, 259) read g=63
  against 64 — about 12% of a sampled grid was a full
  LSB off. Hi/lo/mid channels now come from the exact
  fractions (chroma × 1000 carried through), rounded
  once, half-up at exact ties (hsl(22640, 200, 875)
  r=230 for the exact 229.5).
- **Path circle kappa to six digits.** `gfx_path_circle`
  used 552/1000 for κ = 0.5522847498, putting the
  45-degree point of an r=10000 circle at radius 9998.5,
  1.5px inside the rim it approximates. It now lands on
  the rim (7071, 7071; radius 10000.08).

## Arabic text (`std/gfx.yev`)

- **U+0677 no longer shapes into a different letter.**
  ARABIC LETTER U WITH HAMZA ABOVE is right-joining but
  Unicode gives it only the isolated form U+FBDD, so
  base+final read U+FBDE — ARABIC LETTER VE — in shaped
  text, measurement and drawing alike ("بٷ" shaped to
  beh-initial + ve). A new `gfx_arabic_form_cp` keeps the
  letter's own codepoint (embedded glyph, same advance)
  in final position; every other letter is unchanged.

## Text (`std/gfx.yev`)

- **Embedded-glyph compositions complete.** The font
  carries Cyrillic breve/diaeresis/macron letters
  (U+04D0..U+04F9), Greek upsilon-hook and
  dialytika-tonos, and ≠/≢, but composition only knew
  short-i, io and the tonos set, so decomposed Cyrillic
  (А + U+0306) drew the bare letter and dropped the
  mark. A flat triple table adds those pairs, and the
  canonical tone marks U+0340/U+0341 now compose as
  grave/acute. The font gate still applies: a pair
  whose glyph is not embedded stays uncomposed.
- **Indic/Tibetan/Myanmar marks join their cluster.**
  The combining/spacing tables missed 235 marks of
  those blocks, including every virama except
  Devanagari's: a Bengali, Tamil or Myanmar conjunct
  cluster ended before its virama, so wrap/backspace
  split the ligature, the virama read as a strong-L
  bidi letter and charged a full '?' advance. Tibetan
  subjoined consonants (U+0F8D..U+0FBC) split the same
  way. The tables now cover the blocks' Mn/Me/Mc marks
  (range-gated so Latin/Arabic text never scans them),
  and the Brahmi prepend signs U+110BD/U+110CD no
  longer split from the number they prefix.

## Contrast (`std/accessibility.yev`)

- **WCAG thresholds compare the unrounded ratio.**
  `a11y_meets_aa`/`aaa`/`non_text` and the suggest-fg
  search compared the rounded per-mille ratio, so
  0x008580 on white — true 4.49995:1, rounding to
  4500 — read as AA and suggest-fg left it unchanged,
  and 0x24A5A5 (2.99983:1) read as large-text AA.
  Thresholds now test the exact ratio
  (`a11y_contrast_at_least`); `a11y_contrast_milli`
  stays the rounded reporting value, and suggest-fg
  moves the edge colour to 0x008480, which truly meets
  4.5:1. Theme audits through `mui_theme_contrast_ok`
  inherit the exact test.

## MUI (`std/mobile_ui.yev`)

- **Min size wins over max size.** Measure clamped min
  first and max second, so min 100x80 with max 50x40
  measured 50x40 — below the floor the author set. The
  CSS rule (min wins) now applies in `mui_measure` and
  in the flex-arrange clamp: the same node measures
  100x80 and a flex child with min_h 150 / max_h 60
  arranges at 150.

## Verification (sequential)

- Fresh compiler: `CARGO_TARGET_DIR=/tmp/yev64c-target
  cargo build --release` in this worktree, then
  `YEVC=/tmp/yev64c-target/release/yevc python3
  scripts/check_closure64_c.py` — OK (hsl r=204, hsv
  g=64, U+0677 final = itself, contrast edge fails AA
  while milli still reports 4500, suggest 33920 meets,
  Cyrillic/Greek/overlay/tone compositions, Bengali/
  Tamil/Myanmar/Tibetan clusters whole, virama NSM with
  zero advance, MUI min-over-max 100x80 measure and
  150 flex height, circle 45-degree point 7071,7071).
- `check_closure63_c.py`, `62`, `61`, `60`, `59`, `58`,
  `57`, `56`, `55`, `54`, `53`, `52`, `49`, `48` — 0
  failures each.
- `check_closure51_c.py` (2 failures, the known slider
  pair) and `check_closure50_c.py` (1 failure,
  big_curve_len) — the known pre-existing failures,
  unchanged counts.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**. `tests/wave7_engines/
  engines7_test.yev`: **ENGINES7 TEST PASSED**.
- `cargo fmt --check` clean.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Formless Arabic letters still draw through the
  fallback glyph (the embedded font has no forms for
  them), as noted in closure62-c/63-c; U+0677's final
  now draws its own isolated glyph rather than ve, but
  it still has no true final form in the font.
- Mark tables now cover the Indic/Tibetan/Myanmar
  blocks, but other scripts' marks (e.g. Hebrew-adjacent
  and astral-plane combining marks) remain a subset, and
  spacing marks still class as bidi NSM rather than the
  L some carry in UAX #9 — the existing convention.
- Bidi mirroring still covers a subset of the 553
  Bidi_Mirrored codepoints, as noted in closure63-c.
