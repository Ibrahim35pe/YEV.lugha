# Closure 48-b — text/writing quality (std/gfx.yev, std/mobile_ui.yev)

Scope: Arabic shaping, kerning, line height, hinting/AA, and
measure = draw in the text path only. No graphics primitives
(shapes, gradients, blits) were touched; the two shared text
entry points edited are `gfx_draw_text_direct` (baseline
hinting, kerning, mark stacks) and the coverage downsample
inside `gfx_draw_text_milli_clipped` (stem darkening) — a
graphics track editing those same functions would conflict
there, everything else is text-only functions.

## Fixed (each verified in code/render before fixing)

1. **Kerning** — there was none; `AV`/`To`/`Wave` carried the
   full advance sum with a visible hole. `gfx_kern_em` is a
   hand table of the classic Latin pairs (−40…−90 em units).
   Arabic never kerns (joined strokes must stay touching).
   Measurement and drawing add the identical adjustment
   between the same adjacent glyphs, so measure = draw holds
   (asserted in the check script).
2. **Decomposed Latin accents dropped** — the embedded subset
   has no combining-mark glyphs, so `e + U+0301` drew a bare
   `e`. Base+mark now composes to the precomposed codepoint in
   both measurement and drawing; decomposed and precomposed
   render pixel-identically. Latin-1 composes today; Latin
   Extended pairs are tabled but guarded by glyph presence,
   so they activate only after a font-data regen and never
   degrade to `?`.
3. **Arabic mark stacking** — one counter served marks above
   and below the baseline, so a shadda pushed the same
   letter's kasra further below the line. Above/below stacks
   are independent; kasra depth is now unchanged by a shadda.
4. **Hinting** — the baseline sat at whatever fractional pixel
   the scale produced; stem phase and blur varied by line and
   y. The baseline snaps to a whole raster pixel (half an
   output pixel at the public 2× supersampling). X advances
   stay fractional, keeping spacing even.
5. **Anti-aliasing** — raw coverage blended in sRGB space
   washed out thin stems and Arabic dots at UI sizes. A gamma
   stem-darkening lift is applied to coverage (0 and 255
   unchanged).
6. **mui line height** — 1.4× font size while the drawn line
   box is 1.495×: wrapped lines stepped closer than their ink
   box (descenders into the next line's dots/ascenders) and
   reserved height understated drawn height. Now 1.5×.
7. **mui wrap counting** — `mui_text_height` /
   `mui_wrap_line_count` counted words only while the
   renderer hard-splits long words, so a long word reserved
   one line and drew on several, capped inside a too-short
   node. Counting uses the renderer's own `mui_wrap_lines`.
8. **Cluster-unsafe cutting** — `mui_fit_text`,
   `mui_fit_text_tail`, and `mui_wrap_lines` hard-split cut by
   codepoint, stranding vowel marks and splitting lam-alef
   (changing the letter's shape) or ZWJ sequences. All break
   only between clusters now.

## Honest limits

- No OpenType kern/GPOS data in the embedded subset: kerning
  is the hand table, Arabic mark positioning stays centred at
  the font's design height rather than anchor-fitted per
  letter.
- Latin Extended precomposed glyphs are absent from the
  subset, so e.g. `Z + U+030C` still drops its caron until a
  font-data regen (guarded, never `?`).
- Ink may overhang the advance box by ~1px on side bearings
  (f, j, tatweel) — normal typography, pad keeps it uncropped.

## Verify

`python3 scripts/check_closure48_b.py` (needs
`target/release/yevc`, or `YEV_YEVC`): static checks plus a
behavioural program asserting kern tightening, Arabic
non-kerning, measure = draw return, ink inside the measured
height, decomposed = precomposed, kasra depth stability,
1.5× line height, wrap-count/renderer agreement, and fitted
widths. Rendered proof was inspected visually (AVATAR/Wave/
To kerning, basmala marks, mixed bidi line, Café/naïve
composition, RTL wrapped paragraph).
