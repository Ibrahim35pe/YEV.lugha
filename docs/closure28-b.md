# Closure batch 28 track B — Stage 3: AAC-LC PCM synthesis, MP3 narrowed

Base `6f6b6e2`, branch `closure28-b`, worktree
`~/workspace/yev-wt28b`. Additions only, no new std units
(118 units unchanged), no push, device proof last.
Blocked tracks untouched: `yev.net` UTS #46/DNSSEC,
`yev.device`/`yev.media`, Stage 1 self-host track.
Backup before the large edit:
`~/workspace/backups-2026-12-27-yev-closure28b/`
(base audio snapshot plus pre-refactor snapshots).

## Remaining before / after

Before (docs/closure27-d.md): Stage 3 closable-here
remainders = **1** — MP3/AAC PCM synthesis — plus the
ADTS gapless delay / iTunSMPB tails.

After this batch: **AAC-LC PCM synthesis is closed** for
the LC core tools below, and the gapless tails are
closed where the container carries them. Stage 3
closable-here remainders remain **1**, narrowed to
**MP3 PCM synthesis only**, with the exact named tails
in the MP3 section. Stage 3 is therefore not fully
closed; the previously excluded/deferred items (GPU,
hosted registry/mail/witness/OAuth, camera/playback
device proof) are unchanged.

Counters unchanged: 118 std units, 5 libraries complete
in full here, 30 complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage
1–13 fully closed.

## AAC-LC (`std/audio.yev`, existing unit)

Public API:

- `audio_aac_decode(data) -> Option<AudioBuffer>` —
  ADTS, ADIF, and MP4/M4A (first AAC track); full stream
  including encoder delay/padding.
- `audio_aac_decode_trimmed(data)` — drops iTunSMPB
  delay/padding when present, else the full stream.
- `audio_aac_info(data) -> AudioAacInfo` — container,
  profile (AudioObjectType), rate, channels, frames,
  total samples, delay/padding (-1 when unknown).
  Reason codes: 0 ok, 1 unknown, 2 malformed/truncated,
  3 unsupported, 4 inconsistent.
- `audio_codec_decide` now reports AAC-LC
  `supported_decode=true` (ADTS incl. ID3-prefixed and
  PCE channel-config 0, ADIF, MP4/M4A). Main profile is
  not advertised as decodable. MP3 still reports false.
  Two superseded regression expectations were updated
  (`scripts/check_closure27_d.py`,
  `scripts/check_closure10_stage3.py`).

Containers: ADTS (ID3v2 prefix, CRC protection present
or absent — CRC bytes skipped, not verified — multiple
raw data blocks per frame), ADIF (header, copyright,
PCEs, raw blocks to EOF), MP4/M4A (recursive box walk,
`stsd/mp4a` + `esds` AudioSpecificConfig incl. extended
object type, explicit rate, SBR/PS extension parsing;
`stsz`/`stsc`/`stco`/`co64` sample extraction).

Core tools: SCE/CPE/LFE, PCE, common-window and
non-common-window CPE, MS stereo, intensity stereo
(including out-of-phase, codebook 14), PNS, pulse data,
TNS long/short, section/scalefactor/intensity/noise
syntax, Huffman spectral decoding (ISO/IEC 14496-3
codebook constants, books 1–11 plus scalefactor book;
book 11 sign bits precede escape sequences), inverse
quantization, long/start/stop/eight-short windows with
sine and KBD shapes and previous-shape transitions,
IMDCT with overlap-add, DSE/FIL skipping (SBR extension
payloads skipped so the LC core decodes). Standard
channel configurations 3–7 are reordered from AAC
element order to conventional interleaved order
(front L/R, center, LFE, surrounds); PCE-defined
layouts keep element order. Configuration 7 is 7.1
(8 channels).

Gapless: ADTS itself carries no delay, so untagged ADTS
reports delay/padding -1 rather than inventing values.
iTunSMPB is parsed from MP4 `udta/meta/ilst/----`
(`com.apple.iTunes`) and from ID3v2 COMM with
description `iTunSMPB`; trimmed decode drops exactly
delay+padding samples.

Named AAC tails (fail closed, reason 3 where
applicable): Main-profile prediction, LTP, SSR gain
control, SBR/PS synthesis (LC core still decodes at
core rate), channel coupling element (CCE), LATM/LOAS
framing, 960-sample frames. Pulse data is implemented
but has no encoder-forced fixture; ADIF is verified
against a handcrafted ADIF wrapping ffmpeg ADTS raw
blocks (ffmpeg here has no ADIF muxer).

## MP3 narrowing (PCM synthesis not claimed)

Implemented, table-free layers in the same unit:

- `audio_mp3_side_info(data) -> AudioMp3SideInfo` —
  complete side information for MPEG-1 and MPEG-2/2.5
  LSF (main_data_begin, private bits, scfsi, per
  granule/channel part2_3_length, big_values,
  global_gain, scalefac_compress, window switching,
  block type, mixed block, table selects, subblock
  gains, region counts, preflag, scalefac_scale,
  count1table_select), main-data reservoir assembly
  with underflow failing closed, Xing/LAME delay and
  padding, and MPEG-1 scalefactor extraction through
  the reservoir (long/short/mixed layouts, scfsi reuse).
- `audio_mp3_imdct(spec, block_type)` — Layer III IMDCT
  for one subband (18 spectral values in, 36 windowed
  values out; long/start/short/stop), perfect-
  reconstruction scaling for the unscaled forward MDCT.

Named MP3 tails (the remaining Stage 3 item): Huffman
spectral tables/decoding, requantization, stereo
processing (MS/intensity), alias reduction, scalefactor
band tables for requantization/Huffman regions,
polyphase synthesis filterbank, MPEG-2/2.5 LSF
scalefactor extraction. Free-format MP3 remains
declined by the existing inspector.

## Verification

`scripts/check_closure28_b.py` — **78/78 checks**.
Embedded ffmpeg-9.1-generated fixtures; when ffmpeg is
present each AAC fixture is also decoded by ffmpeg and
compared (correlation/RMS/max-diff):

- Exact vs ffmpeg (corr 1.000000, max diff 1 LSB):
  mono, stereo no-PNS, PCE, forced intensity stereo,
  ADTS CRC, ID3-gapless, 5.1 M4A (center channel in
  conventional position; ffmpeg trims 1024 delay
  samples, aligned before comparing).
- 22.05 kHz: corr 1.000000, max diff 55, RMS equal.
- PNS fixtures (different noise realization, judged on
  energy): RMS equal to ffmpeg (5790.6/5790.6,
  6065.8/6070.1), corr 0.71 / 0.93; M4A sine aligned by
  the 1024-sample encoder delay: corr 1.0000,
  RMS 7464.6/7464.6.
- Gapless: ID3 COMM and MP4 meta iTunSMPB both give
  delay 1024, padding 450, trimmed 22078 of 23552
  frames; untagged ADTS reports -1/-1.
- ADIF (handcrafted) info/decide/decode: 23 frames,
  23552 PCM frames, supported_decode=true.
- Fail closed: truncated AAC (reason 2), garbage
  (reason 1), reserved profile (reason 3, not
  advertised), truncated MP3 side info.
- MP3 MPEG-1 fixture: 22 frames, 88 granule rows,
  84 nonempty scalefactor rows, 1854 scalefactors,
  reservoir max 511, Xing delay 576 / padding 1566,
  decide supported_decode=false. LSF fixture: version 2,
  24 kHz, 24 frames, delay 47 / padding 672,
  scalefactors empty (named tail).
- MP3 IMDCT perfect reconstruction vs forward MDCT over
  long/long, long/start/short/stop/long, and
  long/start/short/short/stop/long sequences:
  max error < 1e-6.

`examples/closure28_b.yev` builds and runs: embedded
mono AAC decodes to 6144 frames (peak 14995, RMS 6849),
decide supported=true; embedded MP3 side info parses
(12 frames, delay 576, padding 1071), decide
supported=false; IMDCT impulse response printed.

Regressions (sequential, `TMPDIR` under `target/`):
`scripts/check_closure27_d.py` 40/40.
`scripts/check_closure10_stage3.py` 46/47 — the one
failure is the pre-existing ML ONNX unsupported-op
expectation (`RoiAlign`), untouched by this track
(only the AAC supported expectation changed there);
all audio checks in it pass.

`cargo test --release` passed (final suite 148 passed,
0 failed) and `cargo fmt --check` passed, run
sequentially with `TMPDIR` under `target/`.
