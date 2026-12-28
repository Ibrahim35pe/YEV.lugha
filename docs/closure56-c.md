# Closure batch 56, track C — colors/graphics/text/layout/RTL quality

Scope: `std/gfx.yev`, `std/mobile_ui.yev`, `std/ui.yev`.
Additions only; old signatures kept (checked statically in
the check script; the only new helpers are
`ui_draw_fitted_text` / `ui_draw_centered_fitted_text`).
No push, no app. Every defect below was measured with a
probe built by a fresh `yevc` from this worktree before
fixing, then re-measured after. Host evidence only, no
phone proof claimed. Verification, run sequentially:
`scripts/check_closure56_c.py` 0 failures,
`tests/mobile/mobile_ui_test.yev` 323/323,
`tests/engines/gfx_ui.yev` 159/159, prior closure checks
55-c, 54-c, 53-c and 52-c 0 failures; 51-c (2 slider
expectations superseded by the closure54-c inset-knob
mapping) and 50-c (`big_curve_len`, pre-existing on the
baseline) unchanged from the closure55-c record.

## GFX

- **drawImage opaque alpha became 254**: bilinear+clamp
  resampling divided the alpha numerator by a fixed 1e6,
  but per-mille axis weights can sum to 999 or 1001 after
  rounding. An opaque black 3x3 drawn at 1x1 over white
  left pixel `0x010101` instead of `0`. Alpha now divides
  by the actual weight sum (colour already renormalised).
- **Canvas `draw_rect` thickness painted outside the
  rect**: the four inward edges used the raw thickness,
  so `draw_rect(10,10,20,10,black,15)` inked to y=24,
  5px past the rect bottom. Thickness clamps to
  `min(thickness,w,h)`, degenerating to a filled rect;
  `mui_stroke_dp` inherits the containment.
- **Bidi classes and W4**: NBSP was WS and narrow NBSP
  neutral; both are CS in UAX #9, so digit groups around
  an NBSP in RTL text resolved to the paragraph level and
  reversed (`000 NBSP 1` instead of `1 NBSP 000`). The
  Unicode WS spaces (U+1680, U+2000–U+200A, U+2028,
  U+205F, U+3000) were neutrals. Arabic range defaults
  were wrong for per-mille/per-ten-thousand (ET), comma
  (CS), semicolon/question (AL), decimal/thousands
  separators (AN), footnote/safha/samvat/number-mark and
  end-of-ayah (AN), and cube/fourth root, poetic verse,
  misra, rub-el-hizb and sajdah signs (ON). W4 turned ES
  between Arabic-Indic digits into AN; ES joins European
  numbers only, so an Arabic-Indic range now reverses
  around its hyphen in RTL text. Fullwidth white
  parentheses (U+FF5F/U+FF60) and small brackets
  (U+FE59–U+FE5E) now mirror.
- **Grapheme clusters**: `a+ZWNJ+combining mark` split
  the mark off (the extension loop did not repeat after
  consuming ZWNJ); virama and ZWJ pulled a following
  space/newline into the cluster, so backspace ate it
  with the letter; Hangul joining covered only L+V(+T)
  and LV+T, splitting L+L, V+T and LVT+T. GB6–GB8 now
  apply as a loop.
- **Lone CR joined lines**: Unicode measure, height,
  direct draw and wrap split only on LF, so `"a\rb"`
  measured as one line wider than either half, height
  one line, wrap one line (CRLF worked only via its LF).
  CR, LF and CRLF now each break exactly once in gfx,
  in MUI text height/word splitting, and in
  `ui_wrap_text`. The legacy ASCII bitmap font still
  documents CR as ignored and is unchanged.

## MUI

- **Stack/overlay/gesture padding ignored**: stack
  measure returned the bare child size and arrange
  placed children in the full rect, so an explicitly
  padded stack measured 50x20 instead of 90x60 and its
  child sat at (0,0) over the padding. Measure insets
  the available size and adds padding; arrange insets
  the rect. Gesture/drag/drop (stack arrange) and
  safe-area/keyboard-avoidance padding count the same
  way. Default stack padding is 0, so unpadded layout
  is unchanged.
- **Logical alignment in RTL**: column cross-axis and
  stack horizontal `MUI_ALIGN_START`/`END` stayed
  physical (start hugged the left in RTL, x=0 in a 200dp
  column with a 50dp child; end x=150). Start/end are
  logical — the stretch-fixed case already assumed so —
  and now swap in RTL (start x=150, end x=0).
- **Overlay anchoring**: menu/context-menu/tooltip
  anchored physical-left in RTL (menu x=132 where
  start-edge alignment gives x=120); they now align
  their right edge with the anchor's start edge in RTL.
  A tooltip flipped below its anchor could run past the
  bottom (bottom 52 on a 50dp screen; now clamped to
  42). An overlay wider than the screen is contained to
  screen−16 instead of overflowing the right edge.
- **`mui_fit_text_tail` pixel fit**: it compared
  dp-rounded widths while `mui_fit_text` compares
  pixels, so at fractional density the kept tail
  overflowed its field by a pixel (132px kept in a
  131px budget at density 2625, and 30 such cases over
  six densities). Fit checks are pixel-exact now; a
  full sweep of those densities/widths finds no
  overflow.
- **Tab heights clipped dynamic type**: tab, tab bar
  and navigation bar kept the 64dp token height while
  an icon tab needs 8+24+4+caption-line+4; at font
  scale 2.0 the caption line is 36dp, needing 76dp.
  Heights grow with the line and are exact (64) at
  scale 1.0, like the app bar/badge/tooltip before.

## UI

- **Long labels painted past widgets**: button labels
  centred without fitting (136 ink pixels outside an
  80px button), checkbox labels ran to x=163 in a box
  ending at 90, and panel titles, labels and progress
  percentages were likewise unfitted. They ellipsize to
  the box now (multiline labels clip to the box
  instead), matching switch/radio/dropdown. The
  checkbox box itself clamps into a small widget, with
  its check mark scaled to the clamped box.
- **Narrow slider knob outside / value stuck at 0**:
  knob radius came from height/text scale only, so a
  10x30 slider kept r=7, inked from x=45 in a box
  starting at 50, and travel went negative so every
  tap set value 0. Radius caps by width in render and
  `ui_slider_set_from_x` alike (ink 50..59, tap at the
  right edge sets 100).
- **Textfield tail split clusters**: trimming cut one
  codepoint at a time, starting the shown tail on a
  vowel mark, the alef half of a lam-alef, or half a
  flag. Trimming removes whole clusters; the caret
  clamps inside the field. Switch/radio focus outlines
  are drawn by `ui_render_extra` as well as
  `ui_render`.
- **Virtual-list labels overflowed**: row bands were
  clipped to the viewport but labels were not (ink to
  x=123 in a 50px-wide list; partial rows could ink
  above/below the viewport). Labels ellipsize to the
  list width and clip to the viewport rect.

## Limits

Host-only verification; nothing here is phone proof.
Bidi tables still cover the major BMP scripts rather
than every astral block. MUI grid children still arrange
at their own measured height (grid align/stretch is not
honoured), scroll arrange stretches children to the
inner width, and navigation-stack measure includes
non-top screens. UI switch/radio/dropdown geometry at
very small sizes and `ui_wrap_text`'s codepoint budget
are unchanged.
