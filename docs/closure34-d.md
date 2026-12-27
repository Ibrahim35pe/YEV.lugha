# Closure 34-D — Text engine: Arabic shaping, bidi, outline-font rendering

Trigger: an external tester built an app from the repo and
reported the text engine as old/low-quality — Arabic and English
not clean, Arabic letters separated in a dot-matrix style
(Samsung screenshot of a YEV tester app).

## Audit findings (what was actually wrong)

1. **std/ui widgets drew through the byte-wise ASCII font.**
   Every label/button/checkbox/textfield/dropdown/list row called
   `canvas.draw_text`, which draws one `?` glyph per UTF-8 byte.
   Arabic widget text was literally question marks.
2. **mobile_ui Arabic was tiny and hairline.** The Arabic scale
   mapping (`scale * 7 / 16`) made Arabic about half the Latin
   height with 1-unit strokes and a small letter body, so
   connected letters read as separated dot-matrix symbols.
3. **No bidi ordering in the drawing path.** Runs were laid out
   in logical order left-to-right, so an RTL paragraph read
   backwards and embedded English/numbers landed on the wrong
   side. (std/localization already had a full UAX #9
   implementation, but the renderer never used bidi at all.)
4. **Measurement disagreed with ink.** Vowel marks and lam-alef
   were counted as extra glyphs; `mui_text_width` was a
   3/5-of-font-size estimate that understated the drawn width
   by ~40%, so labels overflowed buttons and centering drifted.
5. **Byte-based wrap/trim.** `ui_wrap_text` and the textfield
   tail-trim cut UTF-8 sequences mid-letter.
6. **No platform font on Android.** The bridge blits YEV canvas
   pixels from the NativeActivity surface; there is no
   Paint/StaticLayout text layer. On-device text quality is
   exactly the std software renderer's quality — so the fix had
   to land in std, which also makes headless proof identical to
   on-device rendering.

## What changed

- **Real outline-font rendering** (`std/gfx.yev`): an embedded
  glyph subset (680 glyphs) of **Noto Naskh Arabic** and
  **Liberation Sans** (both SIL Open Font License 1.1; notices in
  `scripts/gen_font_data.py`, which regenerates the packed data
  section from system font files). Outlines are flattened to
  polygons in a 1000-unit em, scanline-filled with the nonzero
  winding rule at 4x supersampling, and alpha-blended down —
  clean anti-aliased edges at any scale, fractional milli-scale
  (`gfx_draw_text_milli`) so UI layers pick a true font size.
- **Arabic shaping**: contextual isolated/final/initial/medial
  presentation forms, lam-alef ligatures, tatweel, ZWJ/ZWNJ,
  transparent vowel marks centred over their letter with
  stacking for shadda+fatha etc. Letters connect on a shared
  baseline at the same em size as Latin.
- **Bidi (UAX #9 subset)**: level resolution for L/R/AL/EN/AN/
  ES/ET/CS/NSM/WS/ON, first-strong paragraph direction, L2
  visual reordering, bracket mirroring. Numbers keep digit
  order and sit on the correct side of Arabic runs.
  `gfx_bidi_visual_text` exposes the visual order.
- **Coverage**: Arabic base + extended (Persian/Urdu) letters
  and their presentation forms, vowel/Quranic marks,
  Arabic-Indic and Extended Arabic-Indic digits, Arabic
  punctuation (، ؛ ؟ ٪), Latin + Latin-1, common punctuation
  and symbols. Unknown codepoints render as one `?`.
- **Routing**: std/ui (all widgets, dropdown, virtual list),
  std/mobile_ui (true measured widths, milli-scale from dp font
  size), gfx `drawText`/`draw_text_bg`, and the gfx demo now all
  render through the engine. The byte-wise `draw_text` remains
  as a documented legacy ASCII fast path only.
- **Codepoint-safe** wrap and textfield trimming; caret and
  centering use true measured widths.
- The old stroke Arabic renderer (`gfx_draw_arabic`) is kept
  for compatibility, with a taller letter body and bolder
  strokes, but no UI surface uses it.

## Verification

- `scripts/check_closure34_d.py` — 10 checks: shaping forms and
  lam-alef, bidi visual order (RTL paragraph, LTR paragraph,
  embedded numbers, mirrored brackets), measurement (marks
  zero-width, lam-alef one glyph), outline coverage, connected
  anti-aliased rendering (ink + AA colour levels, differs from
  `?` rendering), ui button Arabic ink, codepoint wrap, mobile
  measured width, and a full app-style proof render
  (mobile_ui + ui, 780x1400) written as PNG.
- Proof image: `~/workspace/your_files/yev-text-proof.png`
  (regenerate with
  `python3 scripts/check_closure34_d.py --proof-out <path>`).
- Existing suites: gfx_ui 159/159, mobile_ui 315/315 (5 width
  expectations updated to true outline measurements);
  deepen_eng 161 passed / 5 failed, identical on the base
  commit (pre-existing navigation-restore failures, untouched).
- `cargo clippy --release`: 10 warnings before and after; no
  Rust code was touched in this track, and none of the 10 are
  in touched code.

## Honest limits

- This is a **subset** font: Arabic, Latin/Latin-1 and common
  punctuation only. Hebrew, CJK, emoji and other scripts render
  as `?` in the canvas path (bidi classes for them exist, glyphs
  do not). No colour emoji.
- No OpenType kerning or ligatures beyond lam-alef (no fi/fl,
  no contextual alternates); mark positioning is centred with
  stacking, not GPOS anchor-based, so heavily vocalised text is
  legible but not calligraphic.
- Bidi in the renderer is the UI subset above: explicit
  embeddings/isolates (LRE..PDI) are treated as zero-width
  controls. std/localization `loc_bidi_*` remains the full
  algorithm for text processing.
- One weight (Regular) and one Arabic face (Naskh). Bold is not
  synthesized; a second weight would need another embedded
  subset (~120 KB packed per face at current coverage).
- Rendering cost: 4x supersampling of the text box only; very
  large text (>8192px box) falls back to direct (still shaped
  and bidi-ordered, not anti-aliased) rendering.
