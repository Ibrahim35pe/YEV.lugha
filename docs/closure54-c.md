# Closure batch 54, track C — engines graphics/text/UI quality

Scope: `std/gfx.yev` (graphics + text engine),
`std/mobile_ui.yev`, `std/ui.yev`. Additions only; old
signatures kept (checked statically). No push, no app.
Every defect below was measured with a probe built by a
fresh `yevc` from this worktree before fixing, then
re-measured after. Verification:
`scripts/check_closure54_c.py` (0 failures),
`tests/mobile/mobile_ui_test.yev` 323/323, prior closure
checks re-run sequentially: 52-c and 53-c 0 failures;
50-c has 1 pre-existing failure (`big_curve_len` 2000 vs
expected 1996, identical on the unmodified e1d6cc4
baseline); 51-c's two slider expectations are superseded
by the inset-knob mapping below (taps at x=5/15 on a
1001-wide slider now read 0/1 because the thumb centre
starts 7px in; tap and knob positions agree). All host
evidence only, no phone proof claimed.

## GFX

- **Gradient circle aliased rim**: radius-20 gradient
  circle had 0 partial-coverage pixels. Coverage now
  scales the sampled gradient alpha (112 partials, ink
  1257 → 1313); negative radius rejected.
- **Transformed bitmap shrank**: bounds used texel
  centres `(bw-1, bh-1)`, so a 2×2 bitmap at 2× covered
  3×3 = 9px with the last row/column missing. Bounds use
  the bitmap extent and destination pixel centres are
  inverse-mapped in milli-pixels (`gfx_transform_apply_milli`):
  4×4 = 16px, corner texels exact.
- **drawImage sampled the corner**: 1×1 destination from
  a 3×1 black/red/white bitmap read black (nearest/clamp
  and bilinear/repeat); pixel-centre sampling reads the
  centre texel, red.
- **Hard path fill off by one row/column**: pixel-corner
  sampling filled a 10×10 rect path as 11×11 = 121px;
  pixel centres fill 100px. Ellipse fill/outline
  normalised coordinates round instead of truncating
  toward zero.
- **Dirty bounds ignored stroke width**: a width-11 line
  and path stroke reported dirty height 1, so a presenter
  would leave most of the stroke stale. Bounds now
  include stroke radius (line 15,45 71×11; path y=44 h=13);
  thick circle stroke expands past the diameter, and the
  clipped stroke annulus matches the unclipped one.
- **Negative geometry mirrored**: `drawRect(50,50,-20,-10)`
  painted 200px and a negative clip became a positive
  20-wide clip painting 200px. Non-positive rect/clip is
  empty now (0 ink, clip width 0).
- **Controls and soft hyphen drew as glyphs**: `"a"+BEL`,
  `+ESC`, `+DEL` measured 11 vs `"a"` 5 and `"ab"` 11, ink
  38 vs 22; `"a"+U+00AD+"b"` measured 14. C0/C1 controls
  and soft hyphen are BN class with zero advance (measure
  5/11, ink equal). A taken soft-hyphen wrap break emits
  a real `-` (`gfx_wrap_line_string`, hyphen width
  reserved while fitting; `"abcd­efgh"` at width 30 wraps
  to `abcd-` measuring 24, untaken measures as plain
  `abcdefgh` 39); ellipsize trims trailing soft hyphens.
- **Clusters split real graphemes**: Hangul LV syllable +
  trailing jamo, Devanagari consonant + spacing mark
  (U+093E) and consonant + virama + consonant each ended
  early (1/1/2 → 2/2/3) via `gfx_is_spacing_mark` /
  `gfx_is_virama`; spacing marks are NSM for bidi and
  take zero advance when the embedded font has no glyph.
  Fullwidth digits U+FF10–FF19 were ON, now EN. Neutral
  bidi resolution looks through NSM/BN for its anchor;
  single guillemets U+2039/U+203A mirror.
- **Rect helpers**: expanding an empty rect resurrected
  it (width 10 → stays 0); disjoint intersection reported
  origin (0,0) instead of the would-be overlap origin.

## MUI

- **Disabled ancestor did not disable children**: a
  button inside a disabled card was hit-tested, focused,
  in focus order, tapped (1 tap event) and drawn at full
  strength — only the node's own flag was checked.
  `mui_is_effectively_enabled` now gates hit test, focus,
  focus order, activation, keys, slider, wheel, drag,
  controller tab cycling, rendering, semantic state and
  a11y export. Hiding/disabling a subtree clears
  focus/press inside it. `mui_is_shown` (visible chain +
  open modal ancestors, no scroll clipping) gates
  keyboard/activation so a focused scroll-clipped field
  still types, while hidden/closed-modal nodes do not.
- **Text entry inserted navigation keys**: Left inserted
  codepoint 1001, DEL inserted another. Reserved key
  codes and DEL are rejected; printable Unicode (Arabic)
  still inserts. Backspace deletes one whole cluster
  (flag 1→0 codepoints left, Arabic letter + two marks
  2→0), matching the editor.
- **Flex remainder to last child**: 100dp over three
  equal flex children arranged 33/33/34 in both column
  and row (tab/navigation bars too). Arrange now uses
  largest-remainder `mui_distribute`: 34/33/33.
- **App-bar trailing action erased the title**: leading
  inset was the maximum over all children, so spacer +
  trailing button counted as leading space and title ink
  measured 0. Leading/trailing insets are computed
  separately (LTR and RTL); title ink 884 (LTR) / 865
  (RTL) with a trailing action, no overlap either side.
- **Lazy list visible count ignored scroll phase**:
  viewport 100, item 100, offset 50 reported 1 visible;
  phase-aware count reports 2 (offset 0 still 1).
- **Slider step could not reach max**: 0..100 step 30
  snapped 100 → 90 and a range shrink left the value at
  90 outside 0..40. Endpoints are exact (100 stays 100,
  95 → 90) and `mui_set_range` re-clamps/re-snaps.
- **Selection/lifecycle guards**: disabled radio could be
  selected; disabled tab selected with an event;
  appear/disappear emitted events for missing ids and on
  repeats; `mui_tap_node` on a hidden button returned
  true. All guarded/idempotent now (programmatic radio
  initial state and hidden-tab selection remain
  state-setting; disabled is what blocks).
- **Diagonal swipe read as tap**: release at (34,34)
  (~48dp) emitted 0 swipes and 1 tap under per-axis
  slop; Euclidean distance now (1 swipe, 0 taps).

## UI

- **Focus/activation accepted ghosts**: `ui_set_focus`
  accepted missing ids (focus 9999 + event), labels and
  disabled widgets; `ui_activate` clicked disabled
  widgets and toggled hidden checkboxes; hiding the
  focused checkbox left focus on it and Space toggled
  it. Focus/activate/key now require a visible, enabled,
  interactive widget; hiding/disabling clears
  focus/hover/press in the subtree
  (`ui_is_descendant_or_self`).
- **Ancestor-disabled switch/dropdown toggled**: they
  checked only their own `enabled`; effective
  enabled/visible now, like `ui_dropdown_select`.
- **Textfield navigation keys typed glyphs**: Left/Home
  inserted reserved codepoints; excluded, with DEL,
  surrogates and out-of-range codepoints. Delete no
  longer acts as backspace (no cursor model to delete
  forward from).
- **Dropdown options drawn but not clickable**: clicking
  an open option cleared focus, selected nothing and
  left the list open. Options are hit-testable
  (`ui_dropdown_option_at`): press/release on the same
  row selects and closes, focus stays on the dropdown,
  outside click dismisses, the list flips above the
  field near the surface bottom (`ui_dropdown_list_y`),
  the selected row is highlighted and labels ellipsize.
- **Disabled dropdown drew raw theme colours** in
  `ui_render_extra` (field/border pixels equalled the raw
  theme); field, panel, border, label and arrow wash
  like every other kind.
- **Grid missing ids consumed a cell**: `[a, 9999, b]` in
  two columns put b on row 2; missing ids compact like
  hbox/vbox (b at (65,10)).
- **Slider knob painted outside the widget** at min/max
  (centre on the edge); track/knob inset by knob radius
  in both render and pointer mapping, so edge pixels are
  background and taps still land on the knob.
- **Appear/disappear repeated events**; idempotent now,
  matching MUI.

## Limits

Host-only verification; nothing here is phone proof.
Programmatic selection of a hidden MUI tab/radio remains
allowed state-setting (only disabled blocks). MUI flex
children still ignore `flex_basis`/min/max/aspect in
arrange, grid measure/arrange can disagree, and several
fixed-height MUI surfaces (tooltip/badge/tab) do not
scale with font scale — measured candidates left for a
later batch, not claimed fixed. UI dropdown options
containing `|` remain unrepresentable in the joined-text
storage.
