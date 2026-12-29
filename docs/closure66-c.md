# Closure batch 66, track C — graphics/text/UI quality

Base `1009b33` (batch 65), branch `closure66-c`, worktree
`~/workspace/yev-66c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev66c-target`); no phone proof is
claimed. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure66_c.py`.

## Graphics/text (`std/gfx.yev`)

- **Text coverage alpha is exact.** The 2x-supersample
  downsample truncated `cov = sum / 4` (63 for quarter
  coverage, exact 63.75) and then truncated the
  stem-darkening term again, so 1/4, 1/2 and 3/4 coverage
  read alpha 86/158/214 against the exact 88/159/215 —
  every partial text pixel (Arabic dots, Latin stems)
  washed out by 1–2 alpha levels. With `cov = sum/4` the
  formula is `sum*(3060-sum)/8160`, rounded once; partial
  reds on white are now 167/96/40, not 169/97/41.
- **Line AA coverage rounds independently.**
  `gfx_draw_line_aa` truncated `cover_hi` and gave
  `cover_lo` the remainder, biasing the pair: at frac 500
  the two half-covered pixels read red 127/128 on white
  where both are exactly half covered and round to alpha
  128 (red 127/127).
- **Canvas gradients are exact fractions.**
  `fill_gradient_v`/`fill_gradient_h` and their dithered
  twins rounded `row/(h-1)` to per-mille before deriving
  channels — a double rounding: a 7-row black-to-white
  gradient read 212 at row 5 against the exact
  212.5 → 213. New internal `gfx_lerp_color_frac` /
  `gfx_lerp_color_dithered_frac` carry the exact
  `num/den` fraction, rounded (or Bayer-dithered) once.
  Endpoints unchanged: first row is c1, last is c2, a
  1-row rect is c1.
- **Odd-width circle strokes sit on the rim.**
  `drawCircle` placed the stroke ring centre at
  `rx - t/2`, truncating for odd `t` and shifting the
  ring half a pixel outward: r=10, t=3 read full ink at
  the rim pixel (exact coverage 500, alpha 128, red 127)
  and none at the inner edge. The clipped path already
  used `sd + t*500`; the unclipped stroke and the
  fill+stroke union now use the milli-pixel centre
  `rx*1000 - t*500` the same way.
- **`blit_scaled` centre-samples.** It sampled the
  top-left texel of each destination footprint, unlike
  `drawImage`/`gfx_blit_scaled_smooth`: a 3-texel strip
  drawn 1px wide picked texel 0 instead of its centre,
  and texels 0/1 instead of 0/2 drawn 2px wide.
- **Smooth-blit weights are full products.**
  `gfx_blit_scaled_smooth` divided each texel weight
  product down (box/bilinear `/1000`, mixed axis
  `/1000000`), truncating small weights: a 13x11 → 9x7
  downscale read 201 at pixel 21 against the exact area
  average 202. The final division already renormalises
  by the actual weight sum, so the products now stay
  whole (mixed-axis products reach ~1e12, channel sums
  ~2.6e14, inside Int64). The 3x3 centre-white → 2x2
  sanity value stays 28.
- **Bidi mirroring covers the remaining distinct-glyph
  pairs.** Tibetan, Ogham feather, quill square
  brackets, white tortoise-shell brackets, curved angle
  brackets, open subset/bag delimiters, the
  not-subset / normal-subgroup / double-subset families
  and the editorial brackets kept their LTR glyph inside
  RTL text (U+204B read as itself, now U+204C).
  Self-mirroring glyphs (integrals, summation, arrows)
  correctly keep their codepoint.
- **SE-Asian and astral marks join their cluster.**
  Combining/spacing mark tables covered Indic, Tibetan,
  Myanmar and Khmer but not the Philippine scripts,
  Limbu, Buginese, Balinese, Sundanese, Lepcha, Vedic,
  Syloti, Saurashtra, Kayah, Rejang, Javanese, Cham, Tai
  Viet or Meetei Mayek, nor astral Glagolitic combining
  letters, Greek musical marks, Bassa Vah tones or the
  Toto tone: a Balinese vowel sign U+1B36 split from its
  base, read as a bidi neutral and charged a `?` advance
  (5337 milli-px); it now clusters, classes NSM and
  advances 0. Khmer coeng and the Tagalog/Saurashtra/
  Rejang/Javanese/Meetei viramas joined `gfx_is_virama`,
  so a Khmer conjunct cluster no longer splits before
  the subscript consonant (2 → 3). Tables are
  range-gated so Latin/Arabic text never scans them.

## Mobile UI (`std/mobile_ui.yev`)

- **Aspect heights round to nearest.** Image 4:3 and
  canvas/video/map 16:9 default heights truncated: at
  161dp wide they read 120dp (exact 120.75 → 121) and
  90dp (exact 90.56 → 91), so the reserved box was a dp
  short of the ratio. Caps that are intentional floors
  (drawer 80%, bottom sheet 90%, toast 50%) are
  unchanged.
- **Clickable icons meet the touch floor.** A clickable
  icon — the app-bar back-button pattern — measured
  24x24dp, half the 48dp touch token every other
  interactive kind honours, and exported as an image
  role so the a11y audit never checked its target. It
  now measures 48x48 (explicit pref size still
  overrides), the glyph renders centred at its own size
  instead of inflating to fill the target, and a
  clickable icon/image/avatar exports as a button. A
  plain icon still measures 24 and exports as an image.

## Verification

- Fresh `yevc`: `cargo build --release` in this worktree
  (`CARGO_TARGET_DIR=/tmp/yev66c-target`), used for every
  probe below via `YEVC=/tmp/yev66c-target/release/yevc`.
- `scripts/check_closure66_c.py` — **closure66-c OK**
  (0 failures; text reds 167/96/40 present and 169/97/41
  absent, line 127/127, gradient 213 with endpoints
  0/255, dithered row-5 sum 1487, circle rim/inner 127
  and outside 255, blit centre texels, smooth 202 and
  sanity 28, mirror pairs with arrow unchanged, Balinese/
  Glagolitic/Khmer clusters, Arabic shaping sanity,
  aspect 121/91, clickable icon 48x48 role button, plain
  icon 24 role image).
- `check_closure65_c.py` through `check_closure52_c.py`
  — 0 failures each.
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**.
- `cargo fmt --check` clean; `cargo clippy --release
  --all-targets -- -D warnings` clean.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Formless Arabic letters still draw through the
  fallback glyph (closure62-c/63-c/64-c/65-c): the
  embedded font has no presentation forms for them, and
  mapping them to a different letter's glyph would draw
  the wrong letter. Joining and measured width already
  treat them correctly; a real fix needs font data.
- Bidi mirroring now covers the distinct-glyph pairs
  found by audit, but the 553 Bidi_Mirrored codepoints
  include self-mirroring glyphs that correctly stay
  put; any pair outside the audited families would
  still keep its LTR glyph. Bidi classes remain block
  ranges, and mark tables remain a subset for scripts
  outside the ranges added here.
- Resample weights are per-million, so a footprint over
  ~2M texels on one axis would again round individual
  weights toward 0; no real bitmap axis reaches that.
  Smooth-blit box footprints still truncate edges to
  milli-texels.
- Clickable text/avatar/card nodes can still measure
  under the touch token; only the icon-button pattern
  was floored here, since flooring text/cards changes
  layout semantics for every app.
