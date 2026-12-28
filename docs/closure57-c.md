# Closure batch 57, track C — colors/graphics/text/UI quality

Base `f2f1999` (batch 56), branch `closure57-c`, worktree
`~/workspace/yev-wt57c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification;
no phone proof is claimed — the next app Ibrahim runs on his
phone is the device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure57_c.py`.

## Text (`std/gfx.yev`)

- **Bidi isolates implemented.** LRI/RLI/FSI/PDI were plain
  BN, so `abc <RLI>م!<PDI>def` drew `م!` in logical order and
  an LRI Latin phrase with trailing punctuation inside Arabic
  text reversed around the punctuation. Isolates now resolve
  as nested sequences (UAX #9 X5a–X6a): the initiator/PDI act
  as one neutral object outside, the content resolves at the
  least level above with the isolate's parity, FSI takes its
  first strong (skipping nested isolates), an unclosed
  isolate runs to the end. Paragraph base direction also
  skips isolate content (P2/P3). Oracle: levels
  `0,0,0,0,0,1,1,0,0,0,0`, visual `abc !مdef`.
  Explicit embeddings (LRE..PDF) remain zero-width controls.
- **Grapheme clusters break after controls** (UAX #29
  GB4/GB5). LF+combining mark, LF+ZWJ+letter and BEL+mark
  were single clusters (backspace at a line start ate the
  newline with the mark); now the cluster ends after the
  control. CRLF stays one cluster; a prepend no longer
  consumes a following control.
- **Ellipsize / wrap hard-split / tail-fit survive
  non-monotonic width.** Adding the alef after a lam forms
  the ligature, narrower than the lam alone (`ل…` 8px vs
  `لا…` 7px at scale 500), so stopping at the first
  overflowing candidate returned a bare `…` for a budget the
  ligature fits. All three scans now continue while the
  overflow is within one lam advance (bounded, so long
  labels still stop early). `mui_fit_text_tail`'s binary
  search became the same bounded linear scan.
- **Accented Latin kerns as its base letter.** `ÁV`
  measured 26px where `AV` measured 24px at scale 2000;
  `gfx_kern_base` maps Latin-1 and Latin Extended-A accented
  letters to their base before the kern table. Arabic pairs
  still kern 0.

## Graphics (`std/gfx.yev`, `std/mobile_ui.yev`)

- **Narrow rounded-rect fill double-blended.** A 3px-wide
  alpha-128 rounded rect read 63 at the top centre against
  127 everywhere else: the left/right corner bands overlap.
  The right band now skips pixels the left band drew. The
  mui narrow stroke had the same defect (53 vs the
  single-coverage 106) and delegates to the per-pixel gfx
  stroke when either dimension is under twice the radius.
- **Mui radius half-pixel.** The integer `min/2` clamp
  truncated an odd pill's radius (3px wide, radius 2 became
  1 instead of the true 1.5 the gfx SDF keeps); the gfx
  milli-radius cap now decides.
- **Ellipse stroke is one annulus pass.** `drawCircle` under
  non-uniform scale stamped t 1px rings whose alpha
  compounded: an alpha-128 stroke measured 69/255 at its
  darkest instead of ~127. Coverage is now the signed
  distance to the stroke region, blended once per pixel.
  The clip test and clipped scan also include the
  thick-stroke pad, so a stroke wider than the diameter no
  longer paints outside a clip containing the nominal
  circle.
- **Canvas-node composite resamples smoothly.** Nearest
  `blit_scaled` aliased a downscaled canvas node: an 8×8
  checkerboard in a 2dp node read solid black instead of
  the true 128 grey. `gfx_blit_scaled_smooth` with the
  transparent key now area-averages downscale and
  bilinear-smooths upscale.

## Layout (`std/mobile_ui.yev`)

- **Grid align honored.** Align was stored but ignored: the
  default stretch left a 20dp cell at 20dp beside a 60dp
  row-mate, centre/end placed it at the row top. Stretch
  fills the cell; other aligns place the measured size
  inside it, start/end logical in RTL.
- **Navigation-stack measure uses the top screen only.**
  Arrange lays out the top full-size and zeroes the rest,
  but measure took the max over every screen: a 200×300
  screen under a 100×50 top reserved 200×300.
- **Scroll align honored**, with the column's rule: stretch
  fills except fixed-size kinds and explicit preferred
  widths; start/center/end use the measured width, logical
  in RTL. A centred short label measured x=174 w=12 in a
  360dp scroll instead of x=0 w=360.
- **Wrap justify/align per line.** Both were stored but
  ignored, so a centred chip row hugged the start edge.
  Lines are grouped with the measure wrap rule, then placed
  with the row's remainder-exact justification; align
  stretches/centres/ends within the line height, RTL
  mirrored.

## Interaction (`std/mobile_ui.yev`, `std/ui.yev`)

- **Slider Left/Right are visual in RTL.** In RTL the thumb
  sits at the right for the minimum, so Left must increase;
  it decreased (50→49). Up/Down stay value directions.
- **Arrow keys for radio groups, tab bars, pickers** (mui
  and ui radio). Only Space/Enter worked, so a keyboard user
  could focus a radio/tab but never move within the group.
  Arrows wrap (WAI pattern), left/right swap in RTL for the
  horizontal groups; picker up/down clamps via
  `mui_picker_select`.
- **Paste is text, not keystrokes.** `mui_type_text` routed
  through `mui_key`: a tab in pasted text moved focus to the
  next widget (the rest typed there), newlines vanished in
  a textarea, an escape byte blurred the field. Into a text
  entry, printable codepoints now insert directly; a
  textarea keeps newlines (CRLF as one) and tabs, a
  single-line field strips them, other controls drop. With
  no text entry focused the old keystroke path remains.
- **Ui Escape closes an open dropdown**, keeping focus on
  it; it used to clear focus and leave the option list
  drawn open with nothing focused to close it.

## Color / contrast

- **Chart yellow in light themes**: yellow-500 sat at
  1.92:1 on the light surface, under the 3:1 non-text floor
  every other series colour meets. Light themes now use
  amber-600 (3.19:1); on the dark surface the yellow is
  8.1:1 and stays.
- **Ui theme borders**: light 2.71:1 on the panel → slate-500
  4.76:1 (also ≥3:1 on the background); dark 2.60:1 →
  slate-400 6.05:1. `scripts/check_closure54_c.py`'s two
  exact border-colour expectations were updated to the new
  values with a note.

## Verification (sequential, fresh `yevc` from this worktree)

- `cargo build --release` — built in the worktree before
  checks.
- `python3 scripts/check_closure57_c.py` — OK (exact oracles
  above, incl. iso visual `abc !مdef`, ellipsize `لا…`,
  ellipse darkest 127, canvas grey 128, chart contrast
  3186 milli, ui border contrast 4759 milli).
- `check_closure56_c.py`, `check_closure55_c.py`,
  `check_closure54_c.py`, `check_closure53_c.py`,
  `check_closure52_c.py`, `check_closure49_c.py`,
  `check_closure48_c.py` — 0 failures each.
- `check_closure51_c.py` (2 failures: `slider_half`,
  `slider_1p5`) and `check_closure50_c.py` (1 failure:
  `big_curve_len`) fail identically on the untouched base
  `f2f1999` in `~/workspace/yev` — pre-existing, not from
  this batch, left for their owning track.
- `tests/mobile/mobile_ui_test.yev` built with the fresh
  `yevc` and run: **323 checks passed, 0 failed**.

## Honest limits

- Host-only: phone rendering/responsiveness of these paths
  is unproven until Ibrahim tries an app built on this
  branch.
- Explicit bidi embeddings (LRE/RLE/LRO/RLO/PDF) remain
  zero-width controls; isolates are the implemented part.
- Flex aspect on the main axis and other previously named
  layout limits were not touched in this batch.
