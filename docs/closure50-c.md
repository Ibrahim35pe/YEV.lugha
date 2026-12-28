# Closure batch 50, track C — engines graphics/text/UI quality

Scope: `std/gfx.yev` (graphics + text engine), `std/mobile_ui.yev`,
`scripts/gen_font_data.py`. Additions only; old signatures kept
(`gfx_draw_arc`/`gfx_fill_pie` now delegate to AA versions with the
same geometry). No push. Verification:
`scripts/check_closure50_c.py` (pixel/measure probe) plus
`tests/mobile/mobile_ui_test.yev`, run sequentially on a fresh
`yevc`. Host evidence only — phone responsiveness of the new AA
paths is unproven until an app built on them is tried on a device.

## GFX

- **AA primitives**: arc, pie/wedge, path fill (4×4 supersample),
  thick line, path stroke (coverage-max buffer, dash butt cuts,
  round joins; miter/bevel approximated round), ellipse outline,
  integer CORDIC `gfx_atan2_milli_deg`. Before: 0 partial pixels
  on all of these; arc ink 344 vs true 283 + caps, quarter pie
  730 vs 707. After: arc 290, quarter pie 707, 1% slice ink 31.
- **Alpha single-blend**: thick alpha line and path stroke
  composite through a mask/coverage buffer. Alpha 128, width 5:
  centre 7/255 → 127, joins included.
- **Context**: `drawLine` thick AA clipped; `drawRect` stroke
  single-blend (corner 63 vs edge 127 → both 127); `drawCircle`
  AA and ellipse under non-uniform scale (y scale was ignored);
  `drawPath` AA fill + AA stroke honouring clip (stroke painted
  at x=50 under a 30px clip before).
- **Paths**: adaptive flattening (24 fixed steps → size-scaled,
  cap 256; 1000px cubic chord error 1.3px → <0.05px, length
  1999 → 1996 of true 2000 with 126 points); `gfx_fill_path`
  flattens once instead of per pixel.
- **Bitmaps**: bilinear works on 1×N/N×1 (midpoint 255 → 128);
  `drawImage` bilinear+clamp resamples with exact area (box)
  weights when shrinking and a bilinear tent when growing,
  premultiplied (8×8 checker at 4×4: white → 128). Nearest and
  tiling wraps keep point sampling.
- **Colour/gradient**: gradient fills sample pixel centres
  (0..100 fill first/last 0/252 → 1/254; `gfx_gradient_t_at`
  point semantics unchanged); `#RGBA` hex; HSV conversion with
  exact roundtrip on the 17-step grid; HSL shortest-arc lerp
  (red→blue midpoint is magenta, not muddy grey-purple).
- **Bidi**: LRM=L, RLM=R, ALM=AL, word joiner=BN, `+` is ES;
  UAX #9 W7 implemented, so `مرحبا abc 123 عالم` keeps the
  embedded LTR phrase in order. Explicit embeddings/isolates
  remain zero-width controls (documented limit, unchanged).
- **Wrap/clusters**: break opportunities after hyphen, slash,
  Arabic comma/semicolon, soft hyphen and at ZWSP (digit–digit
  dates/ranges do not break); tab is whitespace. Clusters keep
  skin-tone modifiers, variation selectors, regional-indicator
  flag pairs, keycap/enclosing marks and tag characters.
- **Font coverage**: 680 → 1477 glyphs (45563 outline points)
  via `scripts/gen_font_data.py`: Arabic signs 0600–060F,
  06D4–06FF, ligatures FDF0–FDFF (Allah, basmala, salla),
  FE70–FE7F marks; Latin Extended-A, Hebrew, Greek, Cyrillic,
  general punctuation, currency, letterlike, arrows, math,
  geometric shapes, dingbats — only codepoints the OFL source
  fonts actually contain. Still missing because the sources
  lack them: ruble sign, double arrow, ballot X, white star,
  some presentation forms. Probe build time unchanged (~1.1s).
- **Synthetic bold**: `gfx_*_weighted` measure/draw; weight
  ≤500 is the regular face exactly, heavier weights redraw the
  cached coverage offset by a scale-proportional dx and measure
  wider by the same offset (measure = draw).

## MUI

- **dp seams**: `mui_dp_edge_px` edge-difference spans in fill,
  stroke, rounded fill/stroke, centred text, elevation, shadow,
  image, tooltip/panel, border. Three adjacent 10dp tiles at
  density 2625: 1px white gap → no gap, edges at 0/26/53/79.
- **Group opacity**: every kind, children included, nested
  opacity composes (snapshot + blend-back only when <255).
  Button at opacity 0: 9356 primary px → 0. Tooltip/panel fills
  no longer double-apply opacity.
- **Font weight** reaches text nodes, buttons, app-bar title and
  avatar initials (measure/wrap/fit/draw weighted variants).
  Weight 900 vs 400 Arabic+Latin: 0 → 243 differing px.
- **Progress/slider**: indeterminate segment clipped to the
  track (spill over a 60-tick sweep 2208px left + 244 right →
  0); determinate width rounded; slider thumb travels inset by
  its radius and `mui_slider_set_from_x` uses the same travel
  range (edge taps still give min/max; spill at both ends → 0).
- **Charts**: exact AA pie wedges (data [98,1,1] slice areas
  14152/0/0 → small slices ≈115px each); bar slot remainder
  distributed across the plot, rounded bar tops square at the
  baseline, bar height rounded (54 → 55); line chart thick AA;
  negative values render on a zero baseline (`mui_chart_min`)
  instead of clamping to invisibility.
- **Icons/avatar/app bar**: AA icon strokes (back arrow 0 →
  128 partial px), back arrow mirrors in RTL (was identical),
  real 5-point star (was a hexagram), menu/add/calendar/clock
  AA; avatar is an ellipse when non-square (80×40 spilled
  outside its box before); app-bar title avoids leading action
  children in RTL as well as LTR (overlapped the back icon by
  ~8dp before).
- **Elevation/scroll**: shadow strip fades horizontally at its
  ends instead of hard vertical edges; scroll/root clipping
  restores spill on all four sides including shadow expansion
  (was top/bottom bands only), skipping the copy when the
  viewport covers the canvas.
- **Text fitting**: wrap/fit decisions compare drawn pixels to
  the pixel budget (dp rounding could overflow by 1px at
  fractional density); `mui_wrap_lines` delegates to the gfx
  measured wrap and `mui_draw_wrapped` uses the same lines the
  measure pass reserved height for.

## Limits kept honest

- Synthetic bold is not a real bold face; light weights
  (100–500) render as regular.
- AA path stroke joins are round; miter/bevel are approximated.
- Bidi isolates/embeddings are still zero-width controls.
- Font gaps listed above remain where source fonts lack glyphs.
- No phone proof: frame cost of AA chart/icon/opacity paths on
  device is unmeasured.

## Stale prior expectations

- `check_closure48_a.py`: `rgrad_top_r == 255` now reads 252 —
  the rounded-rect gradient samples the pixel centre (y=10.5 on
  a 10..50 gradient), which is the correct area sample.
- `check_closure48_b.py`: static count of `gfx_text_cluster_end`
  in mobile_ui dropped below 2 because `mui_wrap_lines` now
  delegates to the cluster-safe gfx wrap; behaviour is covered
  by the 50-c probe cluster checks.
- `check_closure49_c.py` and `check_closure48_c.py` pass as-is.
