# Closure batch 38 — track C: mobile_ui layout/RTL/button clipping

Audit method: rendered «تطبيق خارجي» frames headlessly through the
`mui_render` path at 1080x1920 (360x640dp @3x), 1080x2400 and
720x1600 (360x800dp), plus dark mode, notes tab, Arabic
keyboard open, 12 long tasks, long toast, sensors line, font
scale 1.5 with safe insets, system-keyboard inset, landscape
640x360 with keyboard, and the empty state. Node rects and
edge ink were checked programmatically before and after.

## Found and fixed

- **Bottom overflow at 360x640**: tool row 2 hung 28dp below
  the screen and the keyboard toggle was entirely off-screen.
  Column layout now shrinks Scroll/LazyList viewports first
  (to 48dp, then 0) so fixed controls stay on screen.
- **Row overflow in RTL**: the sensors button clipped 9dp
  past the left edge; the 8-key keyboard row (64dp minimum
  buttons) ran 208dp off-screen, with keyboard rows 2-5 below
  the fold at both heights. Rows now shrink fixed children
  proportionally to fit; the app also hides secondary controls
  while the Arabic keyboard is open (or usable height < 560dp,
  e.g. system keyboard / landscape) and uses 38dp keys on
  short screens. All 34 keys are visible and tappable at
  360x640, 360x800 and 640x360.
- **No side margins**: summary (ink touching the right edge —
  the batch34 note), input, checkbox rows, switch and buttons
  sat on the screen edges. App content now keeps 16dp side
  margins (app/tab bars stay full-bleed) and a 16dp bottom
  margin; the input flexes to the row's leftover width
  instead of a fixed 240dp with a dead trailing gap; tool
  rows flex to fill the width.
- **RTL mirroring missing in render**: checkbox/radio box and
  switch track sat on the left edge, input label/hint/value
  were left-aligned, menu/dialog/status text likewise. All
  now mirror to the start (right) edge; switch thumb travels
  toward the end edge when on; caret sits at the logical end
  of RTL text; progress fill and list dividers mirror too.
- **Long text overflowed its box**: task labels ran past the
  right edge, the seed note button text (384dp in a 360dp
  button) clipped both ends, the long rationale toast
  (326dp text in a 328dp toast, fixed 48dp height) touched
  both edges, and app-bar/tab/empty-state text could spill.
  Text now ellipsizes by codepoints (`mui_fit_text`), text
  nodes and toasts word-wrap (`mui_draw_wrapped`, toast
  height grows), and input values keep their tail visible
  measured in real dp instead of the old width-of-"M"
  estimate. Field height scales with dynamic type (label and
  value overlapped at font scale 1.5).
- **Scroll viewport did not clip**: a partly visible row
  painted its full height over the controls below the list
  and was tappable in the spill band. Rendering now
  snapshots/restores the spill bands (the canvas has no clip
  rect) and hit-testing requires the point inside every
  scroll viewport ancestor. Content fully outside the root
  rect (system-keyboard inset) is likewise neither painted
  nor tappable, and root children clip to the root rect.
- **Keyboard inset double-raise**: tapping an in-YEV keyboard
  key focused the input, which raised the mui system-keyboard
  inset and pushed the keys below the shrunken root. The app
  now hides that inset after focus in the in-YEV keyboard
  path.

## Not real / pre-existing

- `scripts/check_closure34_d.py` AA-colour failures and
  `scripts/check_closure_ui.py` `text_measure_ar` mismatch
  reproduce identically with the pre-batch `mobile_ui.yev`
  (stale thresholds from the batch37 2x supersampling and the
  batch34 real text measurement). Untouched here.
- App-bar/tab-bar ink on the left/right edges is full-bleed
  by design; the remaining edge ink is exactly those bars.
- At font scale 1.5 the tool-row labels ellipsize (full text
  remains in the accessibility tree); nothing clips.

## Verification

- `scripts/check_closure38_c.py`: 0 failures (static checks,
  layout probe at 360x640/360x800/320x640 with and without
  keyboard, fit/wrap/toast rects, scroll spill pixels + hit
  test, app host self-test).
- App host self-test: **89/89**.
- `scripts/check_mobile.py`: PASSED (mobile + mobile_ui +
  reference app + tools e2e). `scripts/check_closure37.py`:
  0 failures.
- Re-rendered frames: zero out-of-screen nodes in every
  scenario above (scroll children below the viewport are
  clipped by design); visually verified light/dark/notes/
  keyboard/many-tasks/toast/font-1.5/system-keyboard/empty.
- No push.
