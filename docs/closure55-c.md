# Closure batch 55, track C — colors/graphics/text/UI quality

Scope: `std/mobile_ui.yev`, `std/gfx.yev`, `std/ui.yev`
(template probed, no defect found: `-inf`/`inf` render
correctly). Additions only; old signatures kept (checked
statically in the check script). No push, no app. Every
defect below was measured with a probe built by a fresh
`yevc` from this worktree before fixing, then re-measured
after. Verification: `scripts/check_closure55_c.py`
(0 failures), `tests/mobile/mobile_ui_test.yev` 323/323,
`tests/engines/gfx_ui.yev` 159/159,
`tests/auto2_std/04_template.yev` 45/45, prior closure
checks re-run sequentially: 54-c, 53-c and 52-c
0 failures; 51-c (2 slider expectations superseded by
the closure54-c inset-knob mapping) and 50-c
(`big_curve_len`, pre-existing on the baseline) unchanged
from the closure54-c record. Host evidence only, no
phone proof claimed.

## MUI

- **Flex arrange ignored basis/min/max**: `flex_basis`,
  `min_h`/`max_h` (and row twins) were honoured by
  measure and by the `mui_flex_resolve` solver but not by
  the actual column/row arrange, which split the whole
  leftover by weight from a zero base. Two flex children
  in 200dp arranged 100/100 with basis 50 on the first,
  with max 60, and with min 150. New
  `mui_flex_main_sizes` resolves explicit basis + grow
  shares with the CSS freeze/redistribute loop (a child
  crossing its min/max freezes at the clamp, the rest
  re-share): 125/75, 60/140, 150/50 in column, 125/75 in
  row; tab/navigation bars still divide equally, and
  basis 0 keeps the historical share-only behaviour.
- **Grid content height disagreed with measure**: arrange
  ran one gap past the last row and counted only the top
  padding, reporting content 66 against a measured 68
  (padding 10, gap 8, two rows of 20) — a scroll parent
  would clip 2dp. Content height now matches measure,
  and measure/arrange row heights use the arranged
  remainder-column widths instead of the floored cell
  width, so a wrapping cell in a 1dp-wider column no
  longer reserves a phantom line.
- **Fixed heights clipped dynamic type**: badge 20dp and
  tooltip 28dp against a 36dp caption line at font scale
  2.0, status bar 24dp, app bar 56dp against a 66dp
  title line. Heights now grow with the line height
  (badge 38, tooltip 46, status 42, app bar 82 at scale
  2.0) and are exact at scale 1.0.
- **Aspect ran before width constraints**: min_w 100 on
  a 2:1 node measured 100x16 (height of its unconstrained
  width) instead of 100x50, and an explicit `pref_h` was
  overwritten by the ratio. Width min/max apply first,
  aspect derives height from the constrained width
  (rounded, not truncated) unless `pref_h` is set, then
  height min/max clamp.

## GFX

- **Gradient brush/shader ignored alpha**: a gradient
  brush or shader set to alpha 128 sampled 255, so
  translucent gradient fills painted opaque while solid
  brushes and checker/stripes honoured opacity. Sample
  alpha now multiplies brush/shader alpha (point and
  pixel-centre paths).
- **Degenerate ellipse ignored alpha**: `rx == 0` or
  `ry == 0` delegated to the alpha-less AA line, painting
  opaque at alpha 128 (centre pixel 0). Translucent
  degenerate ellipses blend (centre 127, the exact
  128-over-white value); opaque keeps the AA line.
- **Mixed-scale blit aliased**: down on one axis, up on
  the other fell into the bilinear branch, so the
  downscaled axis point-sampled. An 8x1 strip
  `[0,0,0,255,255,255,255,255]` drawn 2x4 read 0/255
  instead of the area averages 64/255. Per-axis resample
  weights (box down, tent up) now compose for mixed
  scale; pure down/up paths are unchanged.
- **Bidi classes**: decimal digits of the major
  Indic/SE-Asian scripts (Devanagari, Bengali, Thai, …)
  were strong L instead of EN, so inside Arabic text a
  Hindi number anchored neutrals as a Latin word and
  W2/W7 never applied; superscripts/vulgar fractions are
  EN too. Fullwidth and per-mille terminators/separators
  were neutral and detached from their number. CJK,
  fullwidth, mathematical and ornamental bracket pairs
  (《》, ⟨⟩, （）, ❨❩, …) did not mirror in RTL text.
- **Clusters**: prepend characters (U+0600 Arabic number
  sign and kin, GB9b) split from their base;
  virama+ZWJ+consonant pulled the ZWJ in as if it were
  the consonant and split the real one off; a trailing
  ZWJ was left behind by cluster deletion to fuse with
  the next typed character. All three stay one cluster
  (`gfx_is_prepend` is the new helper).

## UI

- **Hidden widgets consumed layout slots**:
  `ui_layout_hbox`/`vbox`/`grid` placed hidden widgets,
  so a hidden middle button left a full-cell hole and
  pushed the visible third widget to x=120 (grid: row 2)
  instead of x=60. Hidden ids compact like missing ids,
  matching `ui_relayout_panel`.
- **Switch/radio labels painted past the box**: a long
  switch label inked to x=166 inside an 80px widget,
  over its neighbours. Labels ellipsize to the remaining
  width like the dropdown label already did (ink now
  ends at x=75).

## Limits

Host-only verification; nothing here is phone proof.
Flex children still ignore aspect ratio on the main axis
(cross-axis stretch can break the ratio), and a flex
child's `pref_h`/`pref_w` does not act as its basis
(explicit `flex_basis` does). Bidi digit/terminator
tables cover the major BMP scripts, not every astral
digit block. MUI tab/navigation bars keep their token
height at large font scale (the button line still fits
at scale 2.0).
