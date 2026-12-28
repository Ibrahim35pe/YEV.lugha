# Closure 53-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batches 48–52 (gfx/mobile_ui text; glob/ini/validation/url/
datetime/markdown; observability/animation/resource/audio/
vision/ai; websocket/zip/http/smtp/json; server/random/
testkit/proptest/graphics3d/ml). Method: differential probes
against Python oracles (`float()`, `datetime`) and known
vectors (NFC Forum NDEF record layout, RFC 8216 HLS,
ISO-8601 / xsd:duration as DASH writes it, GNU POSIX
classes) over geo, regex_bytes, bluetooth_nfc and video,
with sensors/camera formulas and media BMP spot-checked.
Each candidate was verified in code and by running it before
any fix. Additions only, no new units, no app, no push.

## Fixed (4 libraries)

1. **geo** — `geo_scan_numbers` scaled by looping `exp`
   times: `[1e999999999]` hung the GeoJSON scanner (the
   leftover closure52-b named for its own pass), the
   exponent itself overflowed on many digits, `0e400` gave
   NaN (0 × ∞) and `5e-324` gave 0 (division by an infinite
   factor), where Python `float()` gives `inf`, `0.0` and
   the smallest subnormal `4.940656e-324`. The exponent is
   capped while reading, scaling runs in exact 1e22 chunks
   and stops at 0/∞; ordinary coordinates are unchanged
   (`31.2357`, `1.5e3` = 1500, `1e-3` = 0.001).
2. **regex_bytes** — `[[:ascii:]]` and `[[:^ascii:]]`
   compiled to `unknown POSIX class`: the one GNU class
   name missing from `rb_posix_ranges`, while `std/regex.yev`
   and `std/glob.yev` both accept it (glob gained it in
   closure49-b). It is `[0, 127]` now, and the negated form
   complements over 0..255 through the existing caller, so
   it also composes inside a mixed class.
3. **bluetooth_nfc** — NDEF decode skipped the ID before
   reading the type, but the record layout is TYPE, then
   ID, then PAYLOAD. A record written with an ID (IL set,
   as other NFC stacks write) decoded with the ID tail as
   its type: a Text record (type `T`, id `xy`) came back
   type `y`, and its text/language read as empty. The type
   is read first and the ID skipped after it (the ID itself
   is still not carried in `BtnNdefRecord`). MB on a
   non-first record is now malformed, TNF_EMPTY must carry
   no type/payload/ID and TNF_UNKNOWN no type, and both
   encoders refuse those shapes instead of emitting
   messages other stacks reject (the valid empty message
   `D0 00 00` still encodes and decodes).
4. **video** — four defects in the manifest/subtitle layer:
   - `vid_parse_iso8601_duration_ms` accepted only `PT…`,
     so a DASH `mediaPresentationDuration` written the
     common way (`P0DT0H0M30.000S`, `P1DT2H`, `P2D`, `P1W`)
     failed the whole manifest as "malformed duration".
     The date part (weeks alone, or days) and the `T` time
     part parse now, fractions may use the ISO comma
     separator, components must be in order without
     duplicates, and an overflowing total is rejected
     instead of wrapping. Years/months stay rejected: they
     have no fixed length in ms.
   - `vid_hls_program_date_time_ms` checked only
     `day <= 31`, so `2024-02-30`, `2023-02-29` and
     `2024-04-31` were accepted and the civil conversion
     silently rolled them into the next month, shifting
     every segment's wall-clock time. The day must exist
     in its month (leap-aware); `2024-02-29` still parses
     to the exact epoch ms.
   - `vid_cue_chars_per_second` counted UTF-8 bytes, so an
     Arabic cue read at twice its real rate (10 letters in
     1 s reported 20 cps) and readable captions were
     flagged. It counts characters now; ASCII is unchanged.
   - HLS: a media playlist without the required
     `EXT-X-TARGETDURATION` (RFC 8216 §4.3.3.1) parsed ok
     with `target_duration_ms = 0`, a value downstream
     buffer math reads as real — it is a parse problem
     now. A UTF-8 BOM before `#EXTM3U` (Windows editors,
     some packagers; `vid_vtt_parse` already tolerated it)
     is accepted in both master and media playlists, and a
     malformed `EXT-X-VERSION` is a problem instead of
     being stored as −1.

## Audited, no defect found (documented semantics kept)

- **sensors / camera** — Magnus dew point, barometric
  altitude (44330·(1−(p/p0)^0.1903)), 16-point cardinal
  rounding, FOV `2·atan(w/2f)` and the front/back output
  rotation formulas matched the Python references.
- **media** — BMP decode already handles top-down
  (negative height) rows, 24/32-bit, row padding and
  truncation; no change.
- **photo** — EXIF orientation rotation/mirroring and
  effective-size swap for orientations 5–8 matched the
  EXIF table.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- The geo scanner still accumulates the mantissa in a
  double, so a mantissa that itself overflows (hundreds of
  digits) with a large negative exponent can still yield
  inf/NaN instead of the finite value — the same limit
  closure52-b recorded for graphics3d/ml. Correctly-rounded
  parsing lives in `std/text.yev`'s `parse_float`.
- NDEF record IDs are skipped, not surfaced: `BtnNdefRecord`
  has no ID field, and adding one would change the struct
  for every caller. The type/payload are now correct.
- ISO-8601 durations with years/months (`P1Y`, `P1M`) are
  rejected rather than converted at 365/30 days; a DASH
  manifest using them for a presentation duration still
  needs the caller to handle it.
- HLS parsing remains the documented subset (no
  `EXT-X-MEDIA` rendition groups, no LL-HLS parts); only
  the required-tag, BOM and version defects above changed.

## Verify

`python3 scripts/check_closure53_b.py` — static checks plus
a probe asserting the four fixes with exact output
(40 lines), 0 failures (yevc from `../yev/target/release`,
std imported from this worktree; the compiler is unchanged
by this pass). The four touched units' examples
(geo/regex_bytes/bluetooth_nfc/video) run clean. Existing
suites, sequentially: `tests/deepen_pkg/deepen_pkg_test.yev`
197/197, `tests/engines3/device_secure_test.yev` 377/377
and `tests/engines3/device_media_test.yev` 475/475, all
"ALL CHECKS PASSED".
