# Closure70-b — libraries track

Base: `98322ee` (162 std units; audit 15 complete /
38 complete-except-device / 109 incomplete). Additions
only; no unit added or renamed, no API removed, audit
statuses unchanged (this batch closes named functional
gaps inside units that stay (3) for their remaining
external/device remainders — see the honest list below).

## What closed

1. **Every unit now has a runnable example.** The 19
   `cat*` units were the only ones without
   `examples/std/<unit>.yev`; all 19 were written against
   the real APIs (deterministic inputs, no host/device
   dependence — the device-probe example parses synthetic
   `/proc` text), build, run, and print exactly their
   documented stdout. 143 → 162 examples.
2. **`std/pdf.yev` is no longer writer-only.** New reader:
   `pdf_probe` (version, page-object count with `/Count`
   fallback, object count, info title, xref presence and
   *validity* — every in-use xref offset must point at its
   `N 0 obj` header — encryption and FlateDecode flags),
   `pdf_extract_text` (literal strings shown with
   `Tj`/`'`/`"` and inside `TJ` arrays, full PDF string
   unescaping incl. octal and nested parens), and
   non-ASCII titles now render as UTF-16BE hex strings
   and read back byte-exact (Arabic title round-trips).
   Honest remainder: FlateDecode stream text and
   ToUnicode CMap glyph mapping are reported, not
   extracted; no decryption, no embedded fonts, no Arabic
   shaping of page text.
3. **`std/image.yev` speaks QOI and recognises WebP.**
   The QOI codec that lived in `cat3_image_extra` is now
   canonical in `image` (`img_qoi_encode/decode`,
   `IMG_FORMAT_QOI` sniff/decode/encode dispatch;
   `cat3_qoi_*` delegate, API unchanged). Writing the
   pixel-exact probe found a real encoder bug: the index
   ignored alpha, so opaque black falsely hit the empty
   slot and decoder hash state diverged (95/432 pixels
   wrong on a 24×18 pattern); fixed by tracking alpha in
   the index, now pixel-exact. WebP sniffs as
   `IMG_FORMAT_WEBP` (route to the container probe in
   `cat3_image_extra`) and decode still refuses `None` —
   no WebP/HEIC/AVIF pixel codec is claimed.
   `img_format_from_extension` added.
4. **`std/font_world.yev`**: script-run segmentation
   (`world_runs`, whitespace attaches to the run in
   progress), `world_dominant_script`, `world_text_ready`
   (ship/no-ship from measured glyph coverage), and
   detection ids for Hebrew/Greek/Cyrillic/Armenian/
   Georgian/Bengali. Detection is not coverage: missing
   codepoints are still measured and named.
5. **`std/h264.yev`**: `h264_intra_capability` — the
   pre-decode routing decision with a named refusal
   reason (CABAC, 8×8 transform, non-4:2:0 chroma,
   separate colour planes, non-8 bit depth, interlaced,
   slice groups, bad SPS/PPS) so callers route to the
   platform codec honestly; `h264_level_name`.
6. **Internal names documented, not renamed.** 29 units
   (`cat1_*`…`cat4_*`, `dns_closure11`, `quic_ecn13`, …)
   carry a `Public name:` alias in their header
   (booking, money, chat, notifications, file_sync,
   auth_totp_jwt, dns_tsig_tkey, quic_congestion, …).
   File paths and function prefixes are unchanged, so no
   import breaks; the generated unit pages show the alias.

## Honest remainders (unchanged, not faked)

- The 109 (3) units stay (3): live providers/hosting
  (OAuth provider account, payment merchant contract,
  hosted sync, registry instance), device proof (camera,
  biometric, BLE/NFC, sensors, GPU fps, phone codecs),
  and named codec/format remainders (WebP/HEIC/AVIF
  pixels, H.264 CABAC + inter prediction, PDF compressed
  streams/embedded fonts, full OpenType shaping, rarer
  CJK glyphs) remain exactly as each unit header states.
  Hardware/hosting units keep complete decision/state
  logic with the adapter boundary named; nothing in this
  batch simulates hardware or a hosted service.
- Audit counter unchanged: 15 / 38 / 109 units.

## Verification

`python3 scripts/check_closure70_b.py` — static wiring,
alias presence, `gen_std_docs.py --check`, all 23 touched
examples (19 new + pdf/image/font_world/h264) run
sequentially with exact-stdout comparison, and
`examples/closure70_b.yev` probe (`fails=0`: PDF
negatives, QOI pixel-exactness, WebP refusal, font runs,
H.264 refusal reasons). Compiler built `cargo build -j2`.
