# Closure batch 51, track C — engines graphics/text/UI quality

Scope: `std/gfx.yev` (graphics + text engine), `std/mobile_ui.yev`,
`std/ui.yev`. Additions only; old signatures kept. No push, no app.
Verification: `scripts/check_closure51_c.py` (0 failures),
`scripts/check_closure50_c.py` and `check_closure49_c.py` still
pass, `tests/mobile/mobile_ui_test.yev` 323/323,
`tests/engines/gfx_demo.yev` DEMO OK — all host evidence only,
no phone proof claimed. (`scripts/check_closure_ui.py` reports
a pre-existing `blend_multiply` reference mismatch, identical on
clean HEAD 7556928, untouched by this track.)

## GFX

- **Bidi script classes**: only Latin/Greek/Cyrillic/Armenian were
  strong L and only Hebrew strong R. Georgian, Indic, Thai/Lao,
  Tibetan, Myanmar, Ethiopic, Cherokee, Khmer, Mongolian, Hangul
  jamo and CJK-extension letters were neutrals, so inside an
  Arabic paragraph they resolved to the RTL direction and drew
  reversed (`مرحبا აბგ عالم` flipped the Georgian word; Hindi
  likewise). Syriac/Thaana/NKo/Samaritan/Mandaic words inside
  Latin text drew in logical (backwards) order. Arabic
  Extended-B (U+08A0..) is now AL. All measured before/after via
  `gfx_bidi_visual_text`.
- **Combining marks**: Hebrew points were strong R (anchoring
  neutrals/numbers as if letters); Indic/Thai vowel signs were
  neutrals that could reorder away from their base.
  `gfx_is_combining_mark` (major Mn/Me blocks) now drives NSM
  class, zero advance and cluster membership; a mark with no
  glyph is skipped instead of drawing a spacing `?` over its
  base letter. Clusters also keep CRLF and Hangul jamo
  syllables whole.
- **Tab stops**: a fixed 4-space tab misaligned columns
  (`a\tb` vs `aa\tb` second columns at different x). Tabs advance
  to the next 4-space stop in both measure and draw
  (`gfx_tab_advance_milli`); they agree except for a tab inside
  an RTL run, where drawn columns align visually.
- **Frame timing**: `gfx_should_render` truncated the vsync
  interval (`1000/60 = 16ms`, rendering at 62.5fps on a 60Hz
  display; 144Hz read 6ms for 6.94). Exact scaled comparison;
  `gfx_frame_fps_mille` rounds instead of truncating.

## MUI

- **Flex/grid distribution**: remainder-to-the-last gave leftover
  2 over three equal growers as 0/0/2 and 101dp over three 1fr
  tracks as 33/33/35, so the last item jumped on 1dp resizes.
  `mui_distribute` does largest-remainder (1/1/0, 34/34/33);
  shrink cuts use the same distribution.
- **Fling**: per-frame truncation of distance and velocity plus
  no tail landed a 1000dp/s fling (friction 920) at 169dp
  instead of the geometric-series 208dp — every scroll fling
  ~19% short. Milli-dp accumulation at a true 60fps frame plus
  the analytic tail; negative velocities symmetric.
- **Pinch**: the atan series `t - t^3/3` diverges for |t| > 1 —
  a 45° pinch read 38.2°, an 80° pinch read -3326677
  milli-degrees. Exact CORDIC `gfx_atan2_milli_deg` now (45° →
  45000, 80.16° → 80160); scale uses milli-pixel distances
  (3px→2.83px read 666 per-mille, now 943); centroid rounds.
- **Editor**: backspace/delete/cursor-move stepped one
  codepoint — deleting a flag left a lone regional indicator,
  Arabic vowel marks stripped one at a time, the cursor could
  sit inside a cluster. All steps land on cluster boundaries.
  Word-left/right only knew the space (`hello,world` word-left
  jumped to 0); Latin/Arabic punctuation, tabs and newlines are
  boundaries now, marks stay part of their word.

## UI

- **Ancestor state**: hiding a panel left its children drawn
  (1440 differing pixels vs an empty app), hit-testable and
  focusable; disabling a panel left children enabled-looking.
  `ui_effectively_visible`/`ui_effectively_enabled` walk parents
  (cycle-safe) and are used by render, render-extra, hit test
  and focus cycling.
- **Rounding**: slider value truncated (a tap at exactly 0.5%
  read 0, at 1.5% read 1) and widget centring always lost the
  odd pixel; both round half-away now.

## Limits kept honest

- Arabic Extended-A/B letters still have no glyphs or joining
  forms in the embedded font (source fonts lack them); their
  bidi order is now correct but they render as `?`.
- Indic/Thai shaping (conjuncts, reordering vowel signs) is not
  implemented; those scripts now order and cluster correctly
  but draw as separate glyphs where the font has them.
- Bidi isolates/embeddings remain zero-width controls
  (unchanged from batch 50).
- No phone proof: frame cost and feel of the corrected
  fling/pinch/editor paths on device are unmeasured.
