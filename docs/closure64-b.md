# Closure batch 64, track B (libraries)

Base `219b411`, branch `closure64-b`, worktree
`~/workspace/yev-wt64b`. No push, no app. 118 std units,
additions only, no new units.

Units audited (not in the recent batches' lists):
`glob`, `encoding`, `json`, `decimal`, `geo`,
`collections`, `hash`. Differential oracles: Python
`fnmatch`, `base64`/`urllib`/`codecs`, `json` + RFC 6901,
`decimal`, `math.fmod`/`atan2`, `hashlib`. Every defect
below was reproduced by running it (trap or wrong
acceptance) before fixing.

## Causes and fixes

1. **Multi-byte slice traps** (`slice(i, i + 1)` copies a
   byte only when the byte is a whole character; inside
   Arabic text it traps):
   - `glob_escape("مرحبا*?")` trapped.
   - `encoding_rot13`, `form_url_decode` and
     `base64_url_decode` / `base64_url_decode_no_pad` of
     Arabic text trapped (the last two must return
     `None`, matching Python's ASCII-only base64).
   - `json_pointer_get` / `json_pointer_tokens` with an
     Arabic key trapped; `json_validate("tمرحبا")` (and
     `nul…`/`fals…`) trapped on the literal prefix slice
     instead of returning `false`.
   - Geo helpers trapped on Arabic: `geo_json_escape`,
     `geo_ascii_lower/upper` (so `geo_geocode`),
     `geo_wkt_parse`, `geo_wkt_parse_empty`,
     `geo_geojson_parse` with an Arabic property,
     `geo_find_substring`, GeoJSON string values,
     altitude stripping and WKT dimension cleaning.
   Fix: copy bytes with `byte_string(byte_at(i))`;
   prefix tests are byte-wise (`json_bytes_eq_at`,
   `geo_bytes_eq_at`).
2. **Decimal overflow traps**: `decimal_quantize` with
   target exponent `INT_MIN`/`INT_MAX` and
   `decimal_round_places(d, INT_MIN, …)` trapped on
   integer overflow instead of returning `None` past the
   documented digit cap. Fix: saturating shift check;
   `INT_MIN` places refused up front.
3. **Geo `toInt` conversion traps** for huge finite and
   infinite inputs: `geo_normalize_lon(1e30)`,
   `geo_normalize_lon(inf)`, `geo_bearing_normalize(1e30)`,
   `geo_sin(1e30)`, `geo_format_coord(1e30)` (its guard
   ran after the trapping conversion and would have
   printed `0.000000`), `geo_format_dms(1e30, …)`, and
   `geo_destination` with a `1e30` bearing.
   Fix: `geo_trunc_float` (no conversion past 2^52),
   exact `geo_fmod_360` (Sterbenz subtraction, so
   `1e30` normalizes to exactly `16`, matching
   `math.fmod`), NaN for infinite longitude/bearing and
   for `geo_sin` past 1e15 where the residue is not
   pinned, bearing normalized inside `geo_destination`,
   and IEEE `geo_atan2` infinities
   (`atan2(inf, inf) = pi/4`; was NaN from `inf/inf`).
4. **WKT/GeoJSON invalid-input honesty**:
   `POINTX (1 2)`, `POINT (1a 2)`, `POINT (1, 2)`,
   `POINT (1 2) junk`, a second `(3 4)` group, and
   GeoJSON `"{...} junk"` all parsed `ok`. Letters
   inside GeoJSON coordinates were silently skipped.
   Fix: only whitespace may precede/follow the WKT
   geometry, only number/structure bytes inside it,
   Point coordinates are space-separated, GeoJSON text
   must be a single object, coordinate charset checked.

`collections` and `hash` were audited with no defect
found: `chunked(xs, INT_MAX)`, `seq_range` at `INT_MAX`,
Arabic map keys, `sha256_hex("مرحبا")` and PBKDF2 all
match the Python oracles (probes in the check script).
`hash_bytes_to_string` still wraps out-of-range bytes;
its callers document the 0..255 guarantee and the
checked entry points return `None`, so it was left as
documented rather than changed silently.

## Verification

- Fresh release `yevc` built in the worktree
  (`cargo build --release`, sequential).
- `python3 scripts/check_closure64_b.py` — 0 failures
  (fix markers, 118 units, Python oracles, one exact-
  output probe per audited unit).
- Regression: `scripts/check_closure61_b.py` (json /
  encoding surface) — 0 failures.
- `cargo fmt --check` clean. `yevc fmt --check` on the
  touched std files fails identically at base `219b411`
  (hand-formatted std), so they were not reformatted.
- Pre-existing, not touched: `examples/closure20_b.yev`
  and `examples/closure28_d.yev` trap with a UTF-8
  slice error at base as well as here (outside the
  audited units).

## Honest remainders

- `geo_sin`/`geo_cos` past 1e15 return NaN rather than
  a correctly rounded residue (needs Payne–Hanek
  reduction); `geo_format_coord`/`geo_format_dms` past
  their exact ranges print the Float itself instead of
  a fixed-point rendering.
- The basic `geo_geojson_parse` is still a substring
  scanner: a `"Point"`/`"coordinates"` appearing inside
  a properties string can still mislead it. The strict
  `geo_geojson_parse_any` path is the one to prefer.
- Phone/device proof unchanged (تطبيق خارجي already works);
  nothing here was phone-tested.
