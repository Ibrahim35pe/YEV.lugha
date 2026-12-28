# Closure 57-b — std libraries completeness/correctness

Scope: 7 libraries not covered by the batch 48–56
library tracks — `net_idna`, `maps_pluscode14`,
`photo`, `log`, `test`, `data`, `cloud`. Method:
differential oracles (Python `idna` UTS #46 verdicts,
`math.isclose` infinity semantics, the Open Location
Code reference algorithm at the antimeridian), the
units' own documented contracts, Arabic/UTF-8 edge
cases, overflow/INT_MIN, invalid-input acceptance and
round-trips. Every defect below was verified by
running it before fixing. Additions only, no new
units (still 118).

## Fixed (7 libraries)

1. **net_idna** — an original U+E000/U+E001 label
   collided with the nontransitional ß/ς placeholders
   and came back as ß/ς, validating as `xn--zca.com`
   (Python `idna` refuses U+E000). Supplementary
   private use (U+F0000, U+100000 planes) and the
   U+FDD0..U+FDEF noncharacters were accepted.
   `ni_punycode_encode` accepted surrogates and
   codepoints past U+10FFFF, producing punycode its
   own decoder refuses. `ni_to_unicode` accepted
   `""`, a bare `xn--` and junk labels (`a b.._x`)
   as ok, and rejected the valid ß A-label
   `xn--zca` when the caller passed transitional
   options (re-encoding now always nontransitional).
   Arabic round-trip `مثال.com` ↔ `xn--mgbh0fb.com`
   was already correct and is pinned.
2. **maps_pluscode14** — antimeridian: `shorten`
   refused a reference at −179.99995 for a centre at
   +179.99995 (359.9999° on paper, 0.0001° in fact),
   and `recover_nearest` returned `""` when the
   prefix shift crossed ±180 instead of normalising
   longitude like the reference algorithm. Shorten
   across the wrap now gives `+2X` and recovery
   returns the original `6VGX2X2X+2X`.
3. **photo** — `photo_total_bytes` /
   `photo_selection_bytes` trapped on two valid
   INT_MAX-byte records (totals now saturate;
   `photo_average_bytes` accumulates
   quotient/remainder so the mean of two INT_MAX
   records is INT_MAX; the evict plan counts past
   INT_MAX instead of stopping at a saturated
   total). A forged selection holding one id twice
   double-counted its bytes. A forged access level
   (999) read/wrote freely because paths tested only
   `== NONE`. GPS: DMS conversion folded 90 minutes
   into degrees and trapped on INT_MIN (invalid
   components now return 999999999, which
   `photo_exif_valid` refuses), `photo_microdeg_to_dms`
   trapped on INT_MIN / accepted 200° (now `[]`),
   and `photo_gps_distance_m` invented a distance
   for a 999° latitude (now −1; Cairo pair still
   745 m).
4. **log** — only messages and field *values* were
   scrubbed: a registered secret in the tag, a field
   name or a context key rode into stored lines and
   JSON unredacted, and a secret registered after
   entries were buffered still rode out through
   `line()`/`dump()`/`dump_json()`. Tag, field names
   and context keys now go through the scrubber, and
   read paths apply exact-secret replacement. An
   unknown sink (999) silently swallowed entries;
   `set_sink` now keeps the old sink and a forged
   sink value counts as a sink error.
5. **test** — `assertNear` failed equal infinities
   (diff is NaN there; `math.isclose(inf, inf)` is
   true), `test_snapshot_path` handed back a
   traversal path (`snapshots/../../etc/passwd.snap`)
   for callers skipping the name check (now `""`),
   `assertSnapshotNear` accepted any snapshot under
   a negative similarity threshold (outside 0..1000
   is now a recorded failure), percentile trapped on
   an INT_MAX percent (clamped to p100 first), and
   bench stats let a negative ns/op sample drag
   min/mean below zero and trapped summing huge
   samples (clamped at 0; quotient/remainder mean).
6. **data** — NaN/infinite schema bounds passed
   `data_schema_check`, and a NaN minimum let every
   value validate (comparisons with NaN are false).
   Misplaced constraints were silently ignored
   despite the documented "misplaced constraints are
   Err": range bounds on a bool schema, length
   bounds on an int schema and `items` on a string
   schema now fail schema check, so validation
   reports them instead of constraining nothing.
7. **cloud** — `cloud_presign_valid` trapped on
   INT_MAX expiry vs INT_MIN now, and
   `cloud_signature_fresh_valid` trapped computing
   |now − timestamp| at clock extremes (including
   negating an INT_MIN skew). Both compare without
   overflow; a difference past INT_MAX beats every
   margin/window.

## Audited, no defect found (documented semantics kept)

- **maps_pluscode14** — code-area containment at the
  antimeridian is correct as-is: plus-code cells
  align to the −180 grid, so no cell crosses 180°
  and a wrapped point is genuinely outside.
- **photo** — EXIF orientation point/inverse
  round-trips, picker outcome normalisation and
  size planning were already hardened.
- **Remaining units**: examples and doc pages exist
  for 118/118 (checked). This pass did not re-probe
  every protocol state machine behaviourally.

## Honest limits

- Byte totals saturate at INT_MAX rather than
  reporting an exact unrepresentable sum; the
  average and evict plan stay exact.
- `photo_dms_to_microdeg` invalid input returns the
  out-of-range sentinel 999999999 (the signature has
  no error channel); callers must range-check, as
  `photo_exif_valid` does.
- `ni_to_unicode` validates plain labels in mapped
  form but returns the caller's spelling (so
  `EXAMPLE.com` stays upper-case, unlike Python
  `idna.decode`); changing that would break the
  existing surface for no safety gain.
- Saturation/clamping caps absurd clocks, percents
  and samples instead of rejecting them, matching
  the convention of batches 55–56.

## Verify

`python3 scripts/check_closure57_b.py` (needs
`target/release/yevc`, or `YEV_YEVC`): static checks
plus two probe programs (cloud imports `core`
transitively a second way, so it gets its own)
asserting each fix and the behaviour found correct.
Regression: `check_closure_stage11.py` 139/139,
`check_closure14_stage1213.py` 59/59,
`check_closure_logtest.py` PASS (127 REF
comparisons, 40 checks), photo checks inside
`check_closure_stage9.py` pass (that script then
fails in its package-registry section on a missing
registry directory, unrelated to this track).
`check_closure_data.py`'s probe segfaults in the
derived-codec `serialize` section — reproduced
identically against the clean f2f1999 tree, so it
is pre-existing and not caused by this track; all
schema REF lines before it match. Fresh `yevc` was
built in the worktree before checks; runs were
sequential.
