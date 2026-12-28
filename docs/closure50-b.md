# Closure 50-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batch49-b (glob/ini/validation/url/datetime/markdown). Method:
static stub/TODO scan over all 118, then differential probes
against oracles — W3C Trace Context versioning, CSS Easing
`linear()`, Python `audioop` G.711 values, IEEE 754 binary64,
Netpbm maxval rules, magic-byte signatures, UTF-8 rules, plus
Python `pathlib`, RFC 7541 HPACK Huffman and known values for
the no-defect areas below. Each candidate was verified in
code and by running it before any fix. Additions only, no new
units, no app, no push.

## Fixed (6 libraries)

1. **observability** — `obs_traceparent_parse` rejected a
   future-version header (`01-…-01-extra`). W3C Trace Context
   versioning requires a version-00 parser to ignore extra
   dash-separated fields on versions above `00`; version `00`
   itself still must have exactly four fields, and `ff` /
   all-zero ids stay invalid. Uppercase hex remains accepted
   and normalised, as documented before.
2. **animation** — CSS `linear()` duplicate-position stops
   (the sharp jump `linear(0, 0.2 50%, 0.8 50%, 1)`) were
   inexpressible: `anim_linear_add` replaces a stop at the
   same position (pinned by an existing test, kept). New
   `anim_linear_add_jump` inserts stably without replacing;
   values at 0.49/0.50/0.51 are 0.196/0.800/0.804, and a jump
   at position 0 yields the post-jump value at t=0 (the old
   `t <= first` shortcut returned the pre-jump value).
3. **resource** — `resource_detect_kind` called FLAC, BMP,
   TIFF, ICO, AVIF, HEIC, MP4, ZIP, gzip and SVG `text` or
   `binary`, and knew only the `FF FB` MP3 frame sync. All
   are detected now (ISO-BMFF `ftyp` brands avif/avis,
   heic/heix/hevc/mif1/msf1, isom/iso2/mp41/mp42/avc1/dash/
   M4V/qt; SVG bare or after an XML prolog; MP3 = ID3 or any
   MPEG-version Layer III sync, e.g. `FF F3`). BMP requires
   the reserved zero bytes so text starting "BM" stays text.
   `resource_kind_agrees` gains the `video` family.
4. **audio** — WAV decoding rejected G.711 mu-law (format
   tag 7) and A-law (tag 6) — the telephony encodings — and
   IEEE float64 (tag 3, 64-bit), and rejected a `fmt ` chunk
   that follows the `data` chunk. All decode now; mu-law
   255/0/128 → 0/−32124/32124 and A-law 213/85/0/255 →
   8/−8/−5504/848 match Python `audioop` exactly, float64
   0.5/−0.25 → 16383/−8191. New helpers
   `audio_mulaw_decode` / `audio_alaw_decode`.
5. **vision** — binary PGM (P5), binary PPM (P6) and ASCII
   PPM (P3) samples above `maxval` were silently clamped to
   255 (e.g. maxval 100, sample 200). Netpbm values must not
   exceed maxval; they now return `None`, as ASCII PGM (P2)
   already did. Valid scaling is unchanged (50/100 → 128).
6. **ai** — `ai_chunk_text` cut at byte offsets and split
   UTF-8 sequences: Arabic text chunked at 5 produced chunks
   ending/starting with half a letter (invalid UTF-8). Hard
   cuts now back off to a character boundary (a whole
   character is taken when `max_chars` is smaller than one
   character), and concatenating chunks reproduces the input.
   `ai_estimate_tokens` also charged UTF-8 bytes instead of
   the documented characters, doubling Arabic estimates; it
   now counts codepoints (8 Arabic letters = 2, as English).

## Audited, no defect found (documented semantics kept)

- **time** — Period/Duration ISO text (`-P1Y-2M` round-trips
  as `P-1Y2M`, `PT0.5S`/`PT1,5S`/`P2W` parse), negative
  period normalisation.
- **navigation / log / observability redaction** — repeated
  query keys (`nav_match_query_all` exists), flag/empty query
  values, Bearer/JWT scrubbing in both log and obs paths,
  baggage percent round-trip and property handling.
- **game / kv / proptest / contracts** — weighted A* does
  not cut diagonal corners through blocked cells; kv cache
  capacity ≤ 0 is the codebase's unbounded convention (as in
  the obs logger); shrink of `x >= 10` from 100 lands on 10;
  contract coverage/proven reporting.
- **x509 / http2 / dns / mqtt5 / io** — wildcard hostname
  matching rejects multi-label and partial wildcards; HPACK
  Huffman matches RFC 7541 §C.4.1 byte for byte
  (`www.example.com` → `f1e3c2e5f23a6ba0ab90f4ff`); DNS name
  encoding limits; `$sharex/…` rejection is pinned by an
  existing mqtt5 test; path parent/name/extension match
  Python `pathlib` on the probed edge cases.
- **Remaining units**: static scan found no stub bodies or
  TODO/FIXME beyond named placeholders in format code; the
  decision-only parts are the device/platform seams already
  named in `docs/std-status.tsv`. Examples and doc pages
  exist for 118/118 (checked). This pass did not re-probe
  every protocol state machine behaviourally.

## Honest limits

- `anim_linear_add` still replaces duplicate positions by
  design; the jump form is the new explicit function.
- EBML/WebM vs Matroska is not distinguished (not added, to
  avoid claiming the wrong kind); SVG detection scans only
  the first 512 bytes for `<svg` after a prolog.
- WAV `data` chunk size `0xFFFFFFFF` (streaming/RF64) is
  still rejected; G.711 is decode-only, encode stays PCM16.
- Token estimate remains a labelled estimate (~4
  chars/token), now per character rather than per byte.

## Verify

Fresh `cargo build --release`, then sequentially:
`python3 scripts/check_closure50_b.py` — static checks plus a
probe asserting the six fixes with exact output (34 lines),
0 failures. The six touched units' examples run clean.
Existing suites: `tests/wave5_engines/engines5_test.yev`
passed (localization 91/91), `tests/wave6_engines/
engines6_test.yev` passed (observability 74/74),
`tests/deepen_pkg/deepen_pkg_test.yev` 197/197.
`tests/packages2/packages2.yev` is 119/120 both before and
after this pass (verified on clean 2e0812f): its db
order-asc expectation fails identically on the base — a
pre-existing failure, untouched here.
