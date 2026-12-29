# Closure batch 66, track B (libraries)

Base `1009b33`, branch `closure66-b`, worktree
`~/workspace/yev-66b`. No push, no app. 118 std units,
additions only, no new units.

Units audited: `math` and `ini` (the two remainders
closure65-b named), plus `zip`, `maps`,
`maps_pluscode14` and `location` (not in the batch
60–65 library tracks' lists). Differential oracles:
Python `math`, `configparser`, `zipfile` naming rules.
Every defect below was reproduced by running it (trap,
hang or wrong value) before fixing.

## Causes and fixes

1. **math** — `sin_float`/`cos_float`/`tan_float` past
   `1e17` returned NaN, and at `1.4e17` the Cody–Waite
   residue was already wrong in the second decimal.
   A Payne–Hanek reduction now handles `|x| > 1e12`:
   the 53-bit mantissa is multiplied (26-bit limbs, so
   no `Int` overflow) by the first `s + 128` binary
   digits of `2/pi` from a 1196-digit table, pinning
   the quadrant and residue to `2^-75` for every finite
   Float, `1.7976931348623157e308` included. Verified
   against Python `math.sin`/`cos` at 24 magnitudes
   from `1e15` to the Float maximum: within
   `1e-15` absolute (a few ulp, as documented).
   Infinity still returns NaN, like Python.
2. **ini** — the parser trimmed and measured indent in
   ASCII only, so NBSP/em-space/formfeed padding
   differed from `configparser`: `a =<NBSP>x<NBSP>`
   stored the NBSPs, a NBSP-indented line became a new
   option with whitespace in its key instead of a
   continuation, and a NBSP-indented `[s]` errored as
   an option outside any section. `ini_trim` and
   `ini_indent_of` are Unicode-whitespace based now
   (indent counts characters, tabs still expand to a
   multiple of 8, matching `expandtabs` + `lstrip`),
   and `\x1c`–`\x1f` joined the whitespace set Python
   strips. Section names inside the brackets stay
   verbatim, as `configparser` keeps them.
3. **zip** — `zip_validate_entry_name("مر.txt")`
   trapped: the reserved-name prefix test
   `base.slice(0, 3)` cut inside the second Arabic
   letter of a 4-byte stem, so building or reading an
   archive with such a name crashed instead of
   validating. The test is byte-wise now. `COM0`,
   `LPT0`, `CONIN$` and `CONOUT$` were accepted as
   entry names although `std/files_share.yev` already
   records them reserved on Windows; they are refused.
4. **maps** — `maps_normalize_lon(1e30)`,
   `maps_normalize_bearing(1e30)` and camera clamp
   with a huge bearing trapped in `toInt(v / 360)`.
   An exact `maps_fmod_360` (Sterbenz subtraction, as
   `geo_fmod_360`) gives the Python `math.fmod`
   residue (`16` for `1e30`) for every finite value.
   `maps_atan2(inf, inf)` returned NaN from `inf / inf`
   instead of `pi/4`; IEEE infinities and signed zeros
   are handled. Arabic tile URL templates trapped
   `maps_count_occurrences`/`maps_replace_all` byte
   slices, an Arabic subdomain trapped
   `slice(at, at + 1)`, and an Arabic GeoJSON property
   trapped the `"coordinates"` scan; all are byte-wise
   now, and subdomains rotate by codepoint.
5. **maps_pluscode14** — `maps14_normalize_lon(inf)`
   looped forever subtracting 360, and huge finite
   longitudes effectively hung. It delegates to the
   exact `maps_normalize_lon` (NaN for non-finite).
6. **location** — `loc_atan2(inf, inf)` returned NaN
   instead of `pi/4` (same IEEE fix as maps). GPX
   elevation junk in multi-byte text
   (`<ele>3😀😀</ele>`) trapped the 6-byte
   `</ele>` slice test instead of returning
   `bad-elevation`; the test is byte-wise now.

## Verification

- Fresh release `yevc` built in the worktree
  (`cargo build --release`).
- `python3 scripts/check_closure66_b.py` — 0 failures
  (fix markers, 118 units, Python oracles, one exact-
  output probe per audited unit).
- Regression: `scripts/check_closure_math.py` PASSED
  (901 REF comparisons, max ulp observed 3);
  `scripts/check_closure64_b.py` — 0 failures.
  `scripts/check_closure65_b.py`'s math probe expects
  `NaN` for `sin_float(1e30)`; that expectation is
  superseded by fix 1 above, which is the remainder
  closure65-b named for this batch.
- `cargo fmt --check` clean; `cargo clippy --release`
  clean (no Rust source changed in this track).

## Honest remainders

- `geo_sin`/`geo_cos` (closure64-b) and the
  `maps_sin`/`loc_sin` family still return NaN past
  `1e15` rather than sharing math's Payne–Hanek
  reduction; their inputs are angles in radians from
  coordinate work, where that range is not reached in
  honest use, and each unit is self-contained by
  design. Named here rather than silently left.
- `loc_normalize_lon` still returns NaN past `1e15`
  by its documented cap instead of the exact residue
  maps now computes.
- Phone/device proof unchanged; nothing here was
  phone-tested.
