# Closure72-b — libraries track

Base: `7a5cc5d` (162 std units; audit 15 complete /
38 complete-except-device / 109 incomplete). Additions
only; no unit added or renamed, no API removed, audit
statuses unchanged — this batch closes named functional
gaps inside units that stay (3) for their remaining
external/device/codec remainders. Priorities are the
remainders named in `docs/closure71-b.md` and the unit
headers that are closable on this host: importing files
real tools produce (an LZW PDF from an older producer, a
streamed/ZIP64 archive from Java or Python, a Netpbm
image from a scanner/toolchain).

## What closed

1. **`std/pdf.yev` reads LZW and RunLength streams.**
   `pdf_lzw_decode` implements LZWDecode with both
   EarlyChange values (clear/end codes, 9→12-bit width
   growth, KwKwK case, truncated or past-the-table codes
   refused, 64 MiB output cap) and
   `pdf_runlength_decode` implements RunLengthDecode;
   both join the filter chain in dictionary order
   (`/LZW`, `/RL` abbreviations included), so extraction
   no longer skips those pages. DecodeParms predictors
   generalise via `pdf_unpredict_ex`: TIFF predictor 2
   and PNG predictors now honour `/Colors` and
   `/BitsPerComponent` layouts instead of only
   1-component 8-bit (predictor 2 was previously treated
   as a PNG layout). Honest remainders: no decryption,
   no object/xref streams, no embedded-font rendering or
   Arabic shaping of page text, TIFF predictor with
   BitsPerComponent ≠ 8 is refused, CCITT/JBIG2/JPX/DCT
   image filters still yield no invented text.
2. **`std/zip.yev` reads and writes ZIP64 and reads
   streamed archives.** New `zip_parse_any` handles the
   ZIP64 EOCD record + locator, 0x0001 extra fields
   resolving sentinel size/compressed-size/offset/disk
   in central and local headers, and data descriptors
   (flag bit 3: zeroed local sizes, descriptor with or
   without signature, 4- or 8-byte sizes) — verifying
   the descriptor against the central directory, so a
   lying descriptor is refused. `zip_build_zip64` writes
   the forced-ZIP64 form (sentinels + extras + EOCD64)
   that Python zipfile reads back, comment included;
   `zip_is_zip64_or_streamed` classifies an archive
   without extracting it. The original
   `zip_parse`/`zip_parse_full` keep their contract and
   still refuse ZIP64/descriptors by name. Honest
   remainders: encryption and multi-disk archives are
   refused everywhere; values ≥ 2^63 are refused, never
   wrapped; the duplicate-name check is quadratic like
   the existing builders, so >65535-entry writing is
   format-supported but not exercised at that count.
3. **`std/image.yev` speaks the whole Netpbm family.**
   `img_pnm_decode` decodes P1/P4 bitmap, P2/P5 greymap,
   P3/P6 pixmap and P7 PAM (depth 1/2/3/4, alpha
   flattened as QOI/TGA here), with header comments,
   maxval 1..65535 scaling with rounding and 16-bit
   big-endian samples; malformed/truncated input and
   samples above maxval are refused. P3/P6 keep sniffing
   as `IMG_FORMAT_PPM`; the rest sniff as the new
   `IMG_FORMAT_PNM`, whose encode is PAM
   (`img_pam_encode`), with `img_pgm_encode` /
   `img_pbm_encode` for the grey/bitmap forms and
   pbm/pnm/pam extension routing. Honest remainders: no
   WebP/HEIC/AVIF pixel codec (decode still refuses so
   callers route to the platform decoder), PAM tuple
   types beyond depth/maxval layout are advisory.

## Honest remainders (unchanged, not faked)

- The 109 (3) units stay (3): live providers/hosting,
  device proof (camera, biometric, BLE/NFC, sensors,
  GPU fps, phone codecs), and named codec/format
  remainders (WebP/HEIC/AVIF pixels, H.264 CABAC +
  inter prediction, PDF decryption/object streams/
  embedded fonts, full OpenType shaping, rarer CJK
  glyphs) remain exactly as each unit header states.
- Audit counter unchanged: 15 / 38 / 109 units. Nothing
  in this batch promotes a unit: pdf, zip and image each
  still carry named remainders above.
- `docs/std/` pages for pdf/zip/image are stale after
  the header/example changes; regeneration
  (`python3 scripts/gen_std_docs.py`) is outside this
  track's edit scope and is required at integration,
  after which `gen_std_docs.py --check` should pass.

## Verification

`python3 scripts/check_closure72_b.py` — oracle/
differential, sequential: LZW PDF fixtures for both
EarlyChange values (300 lines, crossing the 9→12-bit
width boundaries) extracted line-exact by YEV and by
pdftotext, RunLength and TIFF/PNG-predictor
(/Colors 3) pages likewise; Python zipfile forced-ZIP64,
non-seekable data-descriptor, combined and plain
archives parsed by `zip_parse_any` with entry
size/content checksums matching Python, a mutated
descriptor refused, and Python zipfile reading YEV's
`zip_build_zip64` output (contents, comment, CRC);
PIL-written PPM/PGM/PBM plus hand-built PAM RGBA,
16-bit PGM and ASCII P3 fixtures decoded by YEV with
pixel checksums matching the oracle, ffmpeg decoding
YEV's PAM encode to raw RGB with matching checksum and
PIL opening its PGM/PBM encodes; the three touched unit
examples run with exact-stdout comparison; 162 units.
