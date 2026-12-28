# Closure batch 38 track B — text measure/render clipping

App works (batch 37), clipping remains. Audit of `std/gfx.yev`
text drawing by rendering proof images at scale_milli
1000/2000/3500 and inspecting ink bounding boxes against the
measured box programmatically (ink outside the box / touching
the supersampling coverage edge = clip), plus a tight-canvas
comparison (canvas exactly the measured box).

## Found and fixed (all in std/gfx.yev, additions only)

1. **Measured height cut the letters.** Height was 11 units
   with the baseline at 7. Real glyph ink (1000-unit em,
   9.6px per scale unit): hamza-alef أ rises 882 (8.5 units),
   accented capitals 878, lam-alef madda لآ 754, stacked
   shadda+fatha ~782 — all above the box top (ink at y-2..y-5
   in the proof); final yeh ي descends 434 (4.2 units) past
   the 4-unit descent. Any caller allocating/clipping to
   `gfx_text_height_milli` cut tops and descenders. Now:
   13-unit line box, baseline at 8.5, height rounded up at
   fractional scales, line step accumulated in exact
   milli-pixels (integer truncation drifted later lines up).
   After: zero ink outside the measured box for the common
   Arabic/Latin/bidi sample set at all three scales.
2. **Supersampling edge crop.** Uniform 3-unit coverage pad
   cropped four stacked vowel marks exactly at the coverage
   edge at every scale (ink min-y = -pad). Asymmetric pads:
   top 4 units, bottom/sides 2 — no larger coverage area,
   stacked marks now render whole above the box.
3. **Glyph x shift.** Scanline fill used
   ceil(left)..ceil(right) while y centre-sampled, shifting
   ink up to one supersample pixel right; f, _ and tatweel
   ink landed past the measured width. Centre sampling in x
   too.
4. **ZWJ measure != draw.** ب‍ب measured as joined forms but
   drew two isolated letters, ink ~30% wider than measured:
   the ZWJ's BN bidi class took the paragraph level and
   split the run, and Arabic segment detection stopped at
   the ZWJ. BN now inherits the previous level (it is removed
   for ordering) and ZWJ/ZWNJ stay inside the segment,
   including as shaping context at segment edges. Drawn ink
   now identical to بب.
5. **Context clip ignored by text.** `drawText` noted bounds
   for dirty-rect accounting and drew unclipped through
   `ctx.clip` (ink to x=205 under a 30px clip). New
   `gfx_draw_text_milli_clipped`; `drawText` passes the clip.
6. **Background/legacy boxes too small.** `draw_text_bg`
   sized its background with the 7-unit bitmap height while
   drawing unicode text (ink 46..76 vs bg 48..72 at scale 3);
   legacy `gfx_draw_arabic` ink spilled above y and below its
   16-unit cell. Background uses the unicode height; legacy
   run draws one unit down with new
   `gfx_arabic_text_height` = 19 units containing the ink.
7. **No measured wrap/ellipsis.** Fitting text to a box
   meant overflow (clipped by screen/next widget) or
   character-count trimming (wrong by script, can split a
   letter from its marks or a lam-alef). Added
   `gfx_wrap_text_milli` and `gfx_ellipsize_milli`: fit by
   measured advance width, break only between clusters
   (base+marks, lam-alef, ZWJ sequence), candidate lines
   re-measured as drawn so shaping at breaks is accounted.

## Checked, not real / not changed

- Bidi line width (mixed Arabic/Latin/numbers, brackets):
  measure == draw return == ink inside box, before and after.
- Lam-alef advance and ellipsis glyph: already correct;
  only the madda top overflowed (fixed by the baseline).
- Side-bearing ink (f/j/_) can overhang the advance box by
  ~1px: normal typography, advance width is the correct
  measure, and the coverage pad keeps it uncropped.
- Latin combining marks (U+0300..) are absent from the
  embedded font subset, so e + U+0301 renders as plain e —
  glyph loss, not clipping; adding them is a font-data
  regeneration (`scripts/gen_font_data.py` ranges), left out.
- U+06DD end-of-ayah ornament is treated as a transparent
  mark and not drawn; its glyph is designed to enclose
  following digits, so half-fixing it would clip worse.
  Left as a known limit.
- Three-or-more stacked vowel marks still rise above the
  13-unit box top (by design — no fixed box contains
  arbitrary stacks) but are no longer cropped.

## Verification

- `scripts/check_closure38_b.py`: 0 failures (static +
  behavioural: 27 renders ink-inside-box, draw==measure,
  stacked-mark pad, ZWJ, clip, wrap, ellipsis, legacy).
- `tests/engines/gfx_ui.yev`: 159/159 ALL CHECKS PASSED.
- `tests/deepen_eng/deepen_test.yev`: 161 passed / 5 failed,
  identical on the base commit (pre-existing navigation
  snapshot failures, unrelated).
- `scripts/check_closure37.py`: 0 failures.
- Proof image rendered at 3 scales with measured boxes
  outlined: ink inside boxes except the 4-mark stack, which
  is visible whole above its box.

Note for callers: text height is now 13 units/line instead
of 11 and the baseline sits 1.5 units lower in the box, so
centred text (mui/ui) shifts slightly and multi-line text
takes ~18% more height — that space is where the ascenders
and descenders actually are. No push until Ibrahim says ارفع.
