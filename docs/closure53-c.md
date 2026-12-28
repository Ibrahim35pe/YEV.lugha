# Closure batch 53, track C — engines graphics/text/UI quality

Scope: `std/gfx.yev` (graphics + text engine),
`std/mobile_ui.yev`, `std/ui.yev`. Additions only; old
signatures kept. No push, no app. Verification:
`scripts/check_closure53_c.py` (0 failures),
`tests/mobile/mobile_ui_test.yev` 323/323, prior closure
checks re-run sequentially — all host evidence only, no
phone proof claimed.

## GFX

- **Radial shader was linear**: `createShader(RADIAL,
  black, white, 100)` sampled (0,100) as black — it built
  the same linear gradient as the linear kind. It builds
  a radial gradient of radius `cell` now ((0,100) white,
  (50,50) 180). Brush/shader fills sample pixel centres
  like gradient fills (ends 0/252 → 1/254).
- **Rotated clip bounds**: `gfx_context_clip_rect` used
  only the diagonal corners; a 100×10 clip rotated 45°
  read x 0..64 where the true bounds are −7..71, so the
  "conservative" clip cut the shape. Four corners now.
- **save/restore leaked paint**: the paint was not part
  of the saved state, so a scoped colour change survived
  restore. `saved_paints` joins transforms/clips.
- **drawText ignored alpha and transform scale**: paint
  alpha 0 drew 263 ink pixels; a 2× context scale drew
  text at 1× (ink to x=8, scaled advance 18). New
  `gfx_draw_text_milli_clipped_alpha` composites coverage
  at the paint alpha; glyph scale follows the transform's
  horizontal axis (glyphs stay axis-aligned under
  rotation, as documented).
- **Wrap trailing newline**: `gfx_wrap_text_milli("a\n")`
  returned 1 line while its own no-width path returned
  2 — the gfx twin of the closure52-c ui fix.
- **Composition beyond Latin**: Greek tonos/dialytika and
  Cyrillic breve/diaeresis dropped their marks (the font
  gained those scripts in closure50-c, composition stayed
  Latin-only); a second mark now chains onto the composed
  result (iota + dialytika + tonos = one glyph ΐ).
- **PPM strictness**: `"P61 1 255"` parsed as a 1×1 image
  (magic glued to the width); extra P3 sample tokens were
  silently ignored, cropping instead of failing.
- **Arc cap centres** truncated to whole pixels; they are
  milli-pixel now, like the pie fill.

## MUI

- **Flex shrink freeze**: one proportional pass clamped
  impossible cuts away — bases [10,100], shrinks [10,1],
  available 55 resolved to [0,73] instead of [0,55].
  Iterative freezing with redistribution (CSS rule).
  A 0 grid track became 1fr ([0,−1] over 100 → 50/50,
  now 0/100).
- **Controller shoulders**: L1/R1 documented as tab
  switch but returned −1. They cycle the first
  tab/navigation bar now, skipping disabled/hidden tabs.
- **Validation judged padding inconsistently**: `"  a  "`
  passed min_len 3 while `" a@b.c "` failed email.
  Trimmed text everywhere (`mui_trimmed`). `.5` is a
  number; `mui_parse_int` accepts the `+` the validator
  accepts (it read `+5` as 0); phone numbers need
  structure (`-------1234567` and `(((((1234567`
  validated); email domain labels reject underscores and
  edge hyphens (`a@b_c.d`, `a@-b.c`).
- **Gesture**: an (11,11) diagonal (15.6dp) read as a tap
  under per-axis slop — Euclidean now; +50dp displacement
  with −900dp/s release velocity read as fling-right
  from absolute velocity — fling needs velocity in the
  swipe direction.
- **Canvas registry**: re-attaching a node duplicated the
  entry, `mui_canvas_index` returned the stale canvas,
  and compositing drew both; replace in place now.
  Composite size uses edge-difference dp→px, closing the
  closure50-c 1px seam this path missed.
- **Chart bar height**: negative bars read 0
  ([−10,0,10] at plot 100 → 0/0/100) while the renderer
  drew them on a zero baseline; the helper now uses the
  renderer's range scale (50/0/50, all-negative works).

## UI

- **Switch/radio/dropdown were not interactive**:
  hit-test, Tab cycling and the focus outline used
  `ui_is_interactive`, which excludes them — they could
  not be clicked, tabbed to, or key-activated despite
  the comment claiming otherwise. Pointer and keyboard
  activation work now; dropdown arrows change selection.
- **Dropdown/disappear edges**: an empty option list had
  one phantom selectable option; a disabled dropdown
  still accepted `ui_dropdown_select`; `ui_disappear`
  left focus on the hidden widget (Space activated an
  invisible control) and both appear/disappear emitted
  events for missing ids.
- **render_extra**: ignored disabled state (full accent),
  never drew switch/radio labels, hard-edged shapes.
  AA shapes, washed disabled colours, labels drawn.
  Progress fill and slider knob rounding; checkbox check
  and slider knob are AA.
- **Textfield backspace** removes a whole cluster:
  deleting a flag left a lone regional indicator and an
  Arabic letter shed one vowel mark at a time (the mui
  editor fixed this in closure51-c; this field had not).

## Limits kept honest

- Translucent text renders through a scratch canvas per
  draw (coverage composite); opaque text keeps the cache
  path unchanged.
- drawText under rotation keeps axis-aligned glyphs at
  the transformed origin and scale; rotated glyphs are
  still not rendered.
- No phone proof: frame cost and feel of the corrected
  paths on device are unmeasured.
