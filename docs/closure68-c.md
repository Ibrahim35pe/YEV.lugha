# Closure batch 68, track C — graphics/text/UI quality

Base `281019c` (batch 67), branch `closure68-c`, worktree
`~/workspace/yev-wt68c`. Additions only: no public signature
changed, no new std unit (still 118). Host-only verification
with `~/workspace/yev/target/release/yevc`; no phone proof is
claimed. Nothing pushed, no app sent.

Every item below was measured before the fix with a numeric
probe on the base, then pinned in
`scripts/check_closure68_c.py`. Cluster tables were checked
against the UCD 15.1 GraphemeBreakProperty tables already in
`std/regex.yev`.

## Text clusters (`std/gfx.yev`)

- **Prepend table is the exact UAX #29 set.** The Kaithi
  number sign was listed at 69757 (U+1107D, unassigned —
  it glued itself to the next letter) instead of U+110BD
  (69821), so the real sign split from its number
  (cluster length 1, now 2). Sharada om/danda
  (70084/70085) are not Prepend and were glued to the
  following letter (2, now 1). The Dives Akuru (71999,
  72001), Zanabazar (72250), Soyombo (72324..72329),
  Masaram Gondi (73030) and Kawi (73474) prefixed signs
  were missing and split from their base. This also
  corrects the closure64-c check script, which pinned
  the wrong 69757 codepoint as "Brahmi prepend"; its
  probe now uses 69821.
- **Hangul T-extended jamo range was shifted.** It read
  U+D7FB..D7FF instead of U+D7CB..D7FB (55243..55291),
  so an LV syllable plus an extended trailing jamo
  split (cluster 1, now 2; L+V+T extended is one
  cluster of 3), while four unassigned codepoints
  joined as trailing jamo (2, now 1).
- **GCB Control breaks apply (UAX #29 GB4/GB5).** Only
  C0/C1 counted, so a combining mark after an LRM,
  ZWSP, BOM, ALM or soft hyphen joined the format
  character's cluster (2, now 1 — backspace at a line
  start ate the mark with the invisible control), a
  Prepend glued itself to an LRM, and virama/ZWJ
  pulled a following control into the conjunct. New
  internal `gfx_is_gcb_control` carries the exact
  GraphemeBreakProperty Control ranges.
- **Halfwidth katakana voiced marks join their kana.**
  U+FF9E/U+FF9F are GCB Extend but category Lm, so the
  Mn/Me/Mc tables never covered them and they split
  from their base (1, now 2). Cluster-only: bidi class
  stays L and they keep their own advance, as UAX #9
  has them.

## Colour (`std/gfx.yev`)

- **HSL interpolation carries exact coordinates.**
  `gfx_lerp_color_hsl` interpolated the per-mille-rounded
  (h, s, l): ~23% of 20,000 sampled midpoints were a
  full LSB off the exact HSL interpolation
  (rgb(194,107,48) → rgb(249,14,199) at t=443 read
  green 31 against the exact 30). New internal
  `gfx_hsl_exact` carries exact hue/s/l doubles (as
  closure67-c did for OKLab) and only the final channel
  rounds; endpoints return the exact input colour,
  red→blue still passes through magenta (255,0,255),
  and grey→red borrows the red hue ((191,64,64) at the
  midpoint). A float simulation of the new path matched
  exact rational HSL on all 20,000 sampled cases.
  `gfx_color_to_hsl` keeps its rounded reporting values.

## Animation / accessibility (`std/animation.yev`, `std/accessibility.yev`)

- **Overdamped spring slow root is stable.** `r1 = s -
  alpha` cancels catastrophically when alpha ≫ omega:
  stiffness 1, damping 2e8 (alpha 1e8, true slow rate
  −5e-9/s) rounded `s` to exactly alpha, so r1 read 0
  and the spring never moved — value 0 after 1e9 s
  against the exact 0.993. The roots' product is
  omega2, so `r1 = -omega2 / (s + alpha)` keeps every
  digit; the normal spring anchor (k=100, c=10, 0.340
  at 0.1 s) is unchanged.
- **Range position and spoken percent round.**
  `a11y_range_milli` truncated (2 of 3 read 666
  per-mille) and the spoken percent truncated again, so
  a slider at two thirds announced "66 percent" instead
  of 67. Both now round to nearest (667, "67 percent";
  1 of 3 stays 333, full stays 1000).

## Mobile UI (`std/mobile_ui.yev`)

- **Chart bar width rounds to nearest.** Two-thirds of
  the slot was truncated: a 7dp slot drew a 4dp bar
  against the exact 4.67 → 5, and a 4dp slot drew 2
  against 3, so narrow charts' bars sat visibly thinner
  than the proportion wider charts keep (measured ink
  width 4 → 5 and 2 → 3).
- **Negative align extent is empty.** `mui_align_place`
  under stretch returned the negative extent as a
  negative size (−5) and end-align placed the child
  before the start edge; a node arranged into a
  collapsed parent now gets size 0 at the start edge.
  Normal centring is unchanged (101 extent, 50 size →
  offset 25).

## Verification

- `scripts/check_closure68_c.py` — **closure68-c OK**
  (0 failures; prepend/Hangul/control/halfwidth cluster
  lengths with lam-alef and flag-pair sanity, HSL exact
  midpoint/endpoints/magenta/grey-red, range 667 and
  "67 percent", spring 993 with normal anchor 340,
  chart ink widths 5 and 3, align negative extent 0).
- `check_closure67_c.py` through `check_closure63_c.py`
  — 0 failures each, run sequentially (64's prepend
  probe corrected as described above).
- `tests/mobile/mobile_ui_test.yev`: **323 checks
  passed, 0 failed**.
- `tests/engines/spec_engines.yev` exits 101 in its
  localization section (UTF-8 slice boundary) with
  output identical on the unmodified base `281019c`;
  not caused by this batch, and outside track C.

## Honest limits

- Host-only: phone rendering/responsiveness of these
  paths is unproven until Ibrahim tries an app built on
  this branch.
- Formless Arabic letters still draw through the
  fallback glyph (closure62-c..67-c): the embedded font
  has no presentation forms for them and no existing
  font data covers them, so this remains a font-data
  remainder. Joining, clustering and measured width
  treat them correctly.
- Cluster segmentation is still a hand-rolled UAX #29
  subset: GB9c Indic conjuncts are approximated by the
  virama list, GB11 emoji ZWJ sequences pull the next
  base regardless of Extended_Pictographic, and
  regional-indicator pairing only pairs from a cluster
  boundary. The tables audited this batch (Prepend,
  Control, Hangul jamo, Extend leftovers) now match
  the in-repo UCD tables.
- HSL lerp now computes in double precision (like the
  OKLab lerp); a channel whose exact value sits within
  ~1e-9 of a .5 tie rounds up by the epsilon, which is
  the documented tie rule.
- Clickable text/card nodes can still measure under the
  touch token (closure67-c remainder); icon and avatar
  buttons are floored.
