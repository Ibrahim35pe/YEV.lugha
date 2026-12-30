# Closure71-b — libraries track

Base: `fe24f98` (162 std units; audit 15 complete /
38 complete-except-device / 109 incomplete). Additions
only; no unit added or renamed, no API removed, audit
statuses unchanged — this batch closes named functional
gaps inside units that stay (3) for their remaining
external/device/codec remainders. Ibrahim's direction:
libraries must support real app paths, not demos — so
each closure below is the path a real app takes
(importing a user PDF/photo/video, laying out localised
text), verified against the reference tools those files
come from.

## What closed

1. **`std/pdf.yev` reads real producer PDFs.**
   `pdf_extract_text` now decodes stream filter chains
   in dictionary order — FlateDecode (zlib via
   `std/media.yev`, raw-deflate fallback), ASCII85Decode,
   ASCIIHexDecode, abbreviations included — with
   PNG-predictor unfiltering (`/DecodeParms /Predictor`
   ≥ 10, 1-component 8-bit layout). It reads hex strings
   as well as literal strings, treats a TJ kern ≤ −250
   as a word space (as pdftotext does), starts lines on
   `T*`/`'`/`"`, and applies ToUnicode CMaps
   (`beginbfchar`/`beginbfrange`, array and increment
   forms) tracked per font resource (`/Name … Tf` →
   font object → `/ToUnicode`), so a subset-font Arabic
   line extracts as Arabic, not glyph codes. Encrypted
   documents and unclaimed filters (LZWDecode, DCTDecode
   images) yield no invented text. `pdf_render_compressed`
   writes FlateDecode pages; pdftotext reads them back.
   Honest remainders: no decryption, no LZWDecode, no
   object/xref streams, no embedded-font rendering or
   Arabic shaping of page text, predictor layouts beyond
   1-component 8-bit are skipped.
2. **`std/image.yev` speaks TGA and routes HEIC/AVIF.**
   Real TGA codec: decode types 1/2/3/9/10/11
   (colour-mapped, truecolor 16/24/32, greyscale, raw
   and RLE, origin-bit flips), RLE truecolor encode with
   TRUEVISION-XFILE footer, wired into sniff/decode/
   encode/extension dispatch. TGA has no magic, so
   sniffing is strict structural validation (type, depth,
   dimensions, byte count) — random data does not sniff
   as TGA. HEIC/AVIF sniff by ISO-BMFF `ftyp` brand
   (`heic/heix/hevc/mif1/msf1/…`, `avif/avis`) with
   name/extension routing; decode still refuses `None`
   so callers route to the platform decoder — no
   WebP/HEIC/AVIF pixel codec is claimed.
3. **`std/font_world.yev`**: detection for twelve more
   scripts (Gurmukhi, Gujarati, Tamil, Telugu, Kannada,
   Malayalam, Sinhala, Lao, Tibetan, Myanmar, Ethiopic,
   Khmer) and paragraph direction for layout:
   `world_script_direction`, `world_base_direction`
   (first strong character; digits/punctuation skipped,
   so "123 مرحبا" is RTL), `world_is_rtl`. Detection is
   not coverage: `world_missing_cps` still measures what
   the embedded font can draw.
4. **`std/h264.yev`**: SEI parsing (`h264_parse_sei`
   message framing over RBSP, user-data-unregistered
   UUID, recovery-point frame count), AUD primary
   picture type, `h264_codec_string` (`avc1.PPCCLL`,
   the string MSE/HLS players negotiate with), and
   SAR display dimensions (`h264_display_width/height`).
   CABAC and inter prediction remain refused with the
   named platform-codec routing from closure70-b; no
   complete-decoder claim is made.

## Honest remainders (unchanged, not faked)

- The 109 (3) units stay (3): live providers/hosting,
  device proof (camera, biometric, BLE/NFC, sensors,
  GPU fps, phone codecs), and named codec/format
  remainders (WebP/HEIC/AVIF pixels, H.264 CABAC +
  inter prediction, PDF decryption/LZW/object streams/
  embedded fonts, full OpenType shaping, rarer CJK
  glyphs) remain exactly as each unit header states.
- Audit counter unchanged: 15 / 38 / 109 units.
- `std/pdf.yev` now imports `std/media.yev` for zlib
  (the same reuse `std/zip.yev` already makes), so a
  PDF-only binary also links the media/gfx units.

## Verification

`python3 scripts/check_closure71_b.py` — oracle/
differential, sequential: a Python-zlib PDF fixture
(Flate, ASCII85+Flate chain, predictor Flate, hex/TJ,
ToUnicode Arabic) extracted exactly by YEV and
cross-checked with pdftotext, which also reads YEV's
compressed output; PIL-written TGA files (raw, palette,
grey) plus a PIL-validated RLE TGA decoded by YEV with
pixel checksums equal to PIL's, and PIL opens YEV's TGA
encode with matching checksum; an FFmpeg Baseline stream
(AUD, x264 SEI user data, SAR 2:1) whose profile/level/
size YEV matches against ffprobe, SEI UUID and x264
payload read; font script/direction table; the four
touched unit examples run with exact-stdout comparison;
`gen_std_docs.py --check` fresh.
