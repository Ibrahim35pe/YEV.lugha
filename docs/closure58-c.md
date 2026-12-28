# Closure batch 58, track C — graphics/text/UI quality

Base `9c79b0f` (batch 57), branch `closure58-c`, worktree
`~/workspace/yev-wt58-c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification;
no phone proof is claimed — the next app Ibrahim runs on his
phone is the device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure58_c.py`.

## Graphics (`std/gfx.yev`)

- **Fill+stroke blends its union once.** One paint with
  `GFX_PAINT_FILL_STROKE` ran a fill pass then a stroke
  pass, so every border pixel blended twice: at alpha 128
  a rect/circle/path read 63 at the edge against 127 in
  the interior, and a stroke thicker than the diameter
  double-blended the whole disc. Rect: axis-aligned the
  stroke lies inside the fill (fill alone is the union),
  rotated/sheared shapes go through the path union.
  Circle/ellipse: one pass taking max(fill, stroke)
  coverage with the same formulas as the separate passes.
  Path: both coverages rendered opaque into scratches,
  per-pixel max blended once at the paint alpha (the
  stroke's outside extent is preserved). Degenerate
  ellipse axes (rx or ry 0) keep the old two passes.
- **Triangle AA samples the pixel centre.** Signed distance
  was taken at the pixel's top-left corner, shifting the
  triangle half a pixel north-west: the fully-inside
  corner pixel of a right triangle read 127 (half
  coverage) instead of opaque, and ink measured 801.2
  against the exact area 800 (now 800.1; the closure49
  triangle now inks exactly its 1250 area, was 1251 —
  that script's one expectation updated with a note).
  Dropdown arrows and pie wedges sat half a pixel off the
  geometry the pie/rounded-rect fills use.

## Text (`std/gfx.yev`, `std/mobile_ui.yev`, `std/ui.yev`)

- **Unicode break spaces break.** Only ASCII space/tab
  were word separators, so `hello<em-space>world`
  hard-split mid-word in gfx wrap (`hello␣w` / `orld`)
  and ui wrap, `mui_words` glued the words into one
  token, and editor word-jump crossed the space to the
  line start. New `gfx_is_break_space` (U+1680,
  U+2000–200A, U+205F, U+3000, space, tab) is used by gfx
  wrap/ellipsize, ui wrap (which also missed tab),
  `mui_words` (now codepoint-based) and the editor word
  boundary. NBSP and narrow NBSP stay no-break, verified
  glued in the check.

## Interaction (`std/mobile_ui.yev`)

- **Wheel fallback honours the modal.** The point-over
  path refused scrollables outside an open dialog, but
  the focused-scrollable fallback did not: wheeling over
  the dialog scrolled the list behind it (scroll 0 → 50).
  The fallback now requires the focused scrollable to be
  inside the top modal, like the point path.

## Chart data (`std/mobile_ui.yev`)

- **Max/min/sum are the true data values.** They clamped
  through zero / dropped negatives, so an all-negative
  chart reported max 0 — including its screen-reader
  value ("chart, 2 values, max 0") — an all-positive
  chart min 0, and sum ignored negative values. The zero
  baseline the renderer and bar heights need is now
  clamped at the scale sites; pie shares use the positive
  total explicitly. Bar geometry is unchanged
  (all-negative [-10,-5] bar 100/100, [5,10] bar 50/100).
- **Negative palette index wraps**: -2 fell through to
  the last series colour instead of slot 4.

## Accessibility (`std/accessibility.yev`)

- **Reading order groups rows by the row's first centre.**
  The pairwise insertion chained proximity: centres
  0/9/18 with tolerance 10 read A,C,B (C joined B's row
  and jumped ahead) instead of the documented A,B,C.
  Now: sort by vertical centre, group within tolerance
  of the row's first centre, sort each row by x
  (descending in RTL: B,A,C for the same fixture).
- **Blank labels include Unicode spaces/zero-width.** A
  label of one NBSP, em space or ZWSP passed the byte
  check, so the audit never flagged the unlabelled
  button and `a11y_accessible_label` accepted a label a
  screen reader speaks as nothing.
- **Label length counts characters, not bytes.** The
  >80 "too long to speak" limit flagged an Arabic label
  at 41 characters (82 UTF-8 bytes); a 50-character
  Arabic label is now fine, 81 still flags.

## Verification (sequential)

- `YEVC=~/workspace/yev/target/release/yevc python3
  scripts/check_closure58_c.py` — OK (rect/path/circle
  edge 127 = interior, triangle ink 800078 milli-px,
  em-space wrap breaks at the space, wheel scroll behind
  modal stays 0, chart max -5, reading order 0,1,2).
  The compiler is unchanged in this track, so the base
  `yevc` builds the probe against this worktree's std.
- `check_closure57_c.py`, `56`, `55`, `54`, `53`, `52`,
  `49`, `48` — 0 failures each (49's triangle-ink
  expectation updated 1251 → 1250, the exact area, with
  a note in the script).
- `check_closure51_c.py` (2 failures) and
  `check_closure50_c.py` (1 failure) fail identically on
  the untouched base — pre-existing, noted in batch 57.
- `tests/mobile/mobile_ui_test.yev` built and run:
  **323 checks passed, 0 failed**.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Degenerate fill+stroke ellipse (a zero axis) still
  uses the old two passes and can double-blend its rim.
- Explicit bidi embeddings (LRE..PDF) remain zero-width
  controls, as before; isolates are the implemented part.
