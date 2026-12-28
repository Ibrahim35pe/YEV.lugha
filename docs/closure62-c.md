# Closure batch 62, track C — graphics/text/UI quality

Base `bd1079d` (batch 61), branch `closure62-c`, worktree
`~/workspace/yev-wt62c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with a fresh `yevc` built in this worktree
(`CARGO_TARGET_DIR=/tmp/yev62c-target`); no phone proof is
claimed — the next app Ibrahim runs on his phone is the
device check. Nothing pushed, no app sent.

Every item below was measured before the fix with an exact
numeric/pixel oracle, then pinned in
`scripts/check_closure62_c.py`.

## Arabic text (`std/gfx.yev`)

- **Formless letters no longer split a shaped segment.**
  The draw path required a presentation-form base to join
  an Arabic segment, so U+0620, U+0750 and Extended-B
  letters between two behs broke the segment in two: each
  beh drew isolated while measurement shaped
  initial/final, and the ink ran 5px past the measured
  box ("بؠب" measured 32px at scale 2000, ink to x=47
  drawn at x=10). A dual/right-joining Arabic letter now
  belongs to the segment and advances/draws through the
  same fallback measurement charges; ink ends at x=40,
  inside the box, neighbours joined. Digits and
  punctuation (joining NONE) stay outside the segment.

## Graphics (`std/gfx.yev`)

- **Thick-line caps end at the endpoint on long
  segments.** The projection was a per-mille parameter
  `t`, whose resolution is len/1000: on a 3000px width-3
  line the pixel 2px past the endpoint still read
  `t == 1000` (inside) and painted full ink, round and
  butt caps alike. Axial position is now computed in
  milli-pixels in both `gfx_line_cov_mille` and
  `gfx_segment_dist_mille` (pie boundary rays shared the
  defect); the 2px-past pixel is empty, the butt cap
  ends exactly at the endpoint plane.
- **Triangle AA edge length is exact.** Edge lengths
  floored to whole pixels inflated every signed distance
  by len/floor(len) — 12% on a sqrt(20) edge, so a pixel
  at sd 0.224px read alpha 191 instead of the
  exact-coverage 185 (and 64 instead of 70 outside).
  Lengths are milli-pixels and the distance division
  rounds instead of truncating toward zero.
- **`drawCircle` under a rotated non-uniform scale is a
  tilted ellipse.** rx/ry are only the transform column
  lengths, so scale(2,1)+rotate(45) at r=10 drew an
  axis-aligned ellipse: the major-axis pixel (14,14 from
  centre, true radius 20) was empty and a pixel 19px
  along the x-axis, outside the true ellipse, inked at
  alpha 128. The general case (rotation/shear that is
  not a pure uniform rotation) now inverse-maps pixel
  centres, with coverage from the source signed distance
  scaled by sqrt(|det|); fill, stroke and fill+stroke
  blend once. Axis-aligned and pure-rotation paths are
  unchanged.
- **Transformed bitmaps map relative to the exact
  origin.** Inverse mapping used the inverse transform's
  whole-pixel translation, shifting a 45°-rotated bitmap
  by 0.43 source pixels: a one-texel black column
  painted two destination pixels wide, one where the
  exact mapping is white. Mapping is now relative to the
  exact transformed origin (the same correction inside
  the new `drawCircle` path, where it read alpha 200 at
  a pixel 0.64px inside the rim).

## Bidi (`std/gfx.yev`)

- **Relations and remaining brackets mirror.** ≤/≥,
  ≦/≧, ≪/≫, ∈/∋, ∉/∌, ⊂/⊃, ⊆/⊇, ⊢/⊣, ceil/floor,
  ⟨⟩, CJK white lenticular brackets 〚〛, small and
  fullwidth ＜/＞ and halfwidth corner brackets kept
  their LTR glyph inside RTL text, so an Arabic
  inequality read backwards. Pairs are the Unicode
  Bidi_Mirroring_Glyph values; "م ≤ ن" now visuals as
  "ن ≥ م".

## MUI (`std/mobile_ui.yev`)

- **Chart geometry rounds instead of truncating.**
  Baseline, bar tops and line points truncated toward
  zero, biasing every bar/point up to 1dp low: data
  [2,3] in a 100dp plot rendered the first bar 66dp
  tall where `mui_chart_bar_height` (rounded since
  closure50-c) reports 67. Rendered height now equals
  the API. Pie slice boundaries are rounded cumulative
  values and each sweep is their difference, so slices
  meet exactly and sum to a full turn instead of ending
  up to 2 milli-degrees short.

## Verification (sequential)

- Fresh compiler: `CARGO_TARGET_DIR=/tmp/yev62c-target
  cargo build --release` in this worktree, then
  `YEVC=/tmp/yev62c-target/release/yevc python3
  scripts/check_closure62_c.py` — OK (Arabic ink maxx
  40 inside the 32px box, long-line cap empty 2px past
  the endpoint, triangle alpha 185/70, tilted ellipse
  diagonal inked and axis pixels empty, rotated bitmap
  column one pixel wide, mirror ≤→≥, rendered bar
  height 67 = API).
- `check_closure61_c.py`, `60`, `59`, `58`, `57`, `56`,
  `55`, `54`, `53`, `52`, `49` — 0 failures each.
- `check_closure51_c.py` (2 failures) and
  `check_closure50_c.py` (1 failure) — the known
  pre-existing failures, unchanged counts.
- `check_closure48_c.py` and
  `tests/mobile/mobile_ui_test.yev` both stop with
  "string slice is not on a UTF-8 character boundary"
  (the mobile test at its render/ppm section). Verified
  identical on the untouched base `bd1079d` built and
  run the same way (byte-identical output), so neither
  is a regression from this track; the isolated
  render-section app renders cleanly. The same crash
  ends `tests/wave5_engines/engines5_test.yev`, also
  outside this track's files. This contradicts the
  batch-61 report of 323 mobile checks passing and is
  worth a compiler/runtime look by the owning track.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Formless Arabic letters still draw through the
  fallback glyph (the embedded font has no forms for
  them); what changed is that they no longer break
  their neighbours' joining or the measured width.
- The tilted-ellipse coverage scale sqrt(|det|) is the
  area scale, not the exact directional scale, so the
  AA transition width varies slightly around the rim;
  inside/outside at pixel centres is exact.
- Bidi mirroring still covers a subset of the 553
  Bidi_Mirrored codepoints (the common brackets and
  relations); exotic math operators remain unmirrored.
