# Closure batch 29 track A — Stage 3: MP3 PCM synthesis

Base `a4123da`, branch `closure29-a`, worktree
`~/workspace/yev-wt29a`. Additions only in the existing
audio unit, no new std units (118 units unchanged), no
push, device proof last. Blocked tracks untouched:
`yev.net` UTS #46/DNSSEC, `yev.device`/`yev.media`,
Stage 1 self-host track. Backup before the large edit:
`~/workspace/backups-2026-12-27-yev-closure29a/audio.yev.base`.

## Remaining before / after

Before (docs/closure28-b.md): Stage 3 closable-here
remainders = **1**, narrowed to **MP3 PCM synthesis
only**: Huffman spectral tables/decoding,
requantization, stereo MS/intensity, alias reduction,
scalefactor band tables, polyphase synthesis
filterbank, MPEG-2/2.5 LSF scalefactor extraction.

After this batch: **MP3 PCM synthesis is closed** for
MPEG-1 / MPEG-2 / MPEG-2.5 Layer III as below. Stage 3
closable-here remainders go **1 → 0**. Stage 3 is not
claimed fully closed in the documents' full sense: the
previously excluded/deferred items (GPU, hosted
registry/mail/witness/OAuth, camera/playback device
proof) are unchanged.

Counters unchanged: 118 std units, 5 libraries complete
in full here, 30 complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage
1–13 fully closed.

## MP3 (`std/audio.yev`, existing unit)

Public API:

- `audio_mp3_decode(data) -> Option<AudioBuffer>` —
  MPEG-1/2/2.5 Layer III to interleaved 16-bit PCM;
  full stream including encoder delay/padding. A
  Xing/Info header frame contributes reservoir bytes
  but no PCM.
- `audio_mp3_decode_trimmed(data)` — gapless-trimmed
  decode when the LAME tag carries delay/padding. The
  LAME delay excludes the 529-sample Layer III decoder
  (filterbank) delay, so trimming starts at
  `delay + 529` and keeps `total - delay - padding`
  samples, matching ffmpeg's gapless output. Without
  LAME delay/padding the full stream is returned.
- `audio_mp3_info(data) -> AudioMp3Info` — version
  (3 MPEG-1, 2 MPEG-2, 0 MPEG-2.5), sample rate,
  channels, frames, total samples (Xing frame
  excluded, delay/padding included), delay/padding
  (-1 when unknown), Xing flag. Reason codes: 0 ok,
  1 unknown, 2 malformed/truncated, 3 unsupported,
  4 inconsistent.
- `audio_codec_decide` now reports MP3 Layer III
  `supported_decode=true` (including ID3-prefixed
  streams); Layer I/II, free-format and malformed
  streams still report false. Superseded regression
  expectations were updated in
  `scripts/check_closure28_b.py`,
  `scripts/check_closure27_d.py`,
  `scripts/check_closure10_stage3.py` and
  `examples/closure28_b.yev`.

Implemented tools: scalefactor-band tables for every
sample-rate row (long/short/mixed); Huffman spectral
decoding (ISO/IEC 11172-3 Table B.7 codebooks in
compact multi-level lookup form, linbits, both count1
quadruple tables); requantization (global gain,
scalefactor bands, preflag/pretab, subblock gains);
MPEG-1 scalefactors with scfsi reuse and MPEG-2/2.5
LSF scalefactor layouts including intensity-stereo
right-channel layouts and illegal-position markers;
MS and intensity stereo (MPEG-1 pan positions, LSF
positions, MS+intensity); short-block reordering;
alias-reduction butterflies; IMDCT with overlap
(long/start/stop/short and mixed blocks, 2 long
subbands, 4 at 8 kHz); frequency inversion; 32-band
polyphase synthesis filterbank. The bit reservoir is
assembled across frames; mono is synthesized through
both lanes internally and only the mono lane is
returned.

The normative constant tables (scalefactor-band
widths, Huffman lookups, synthesis window) are the
ISO/IEC 11172-3 / 13818-3 values; the compact lookup
encoding follows the public-domain (CC0) minimp3
formulation, reimplemented here in YEV.

Named tails (fail closed): free-format streams (the
existing inspector already declines to size them),
Layer I/II, and CRC verification (CRC bytes are
skipped, not verified, as with ADTS). A stream whose
reservoir underflows, whose granule lengths overrun
the available main data, or that uses the unused
Huffman tables 4/14 is rejected, not guessed.

## Verification

`scripts/check_closure29_a.py` — **69/69 checks**.
Embedded ffmpeg-9.1/libmp3lame-generated fixtures;
when ffmpeg is present each fixture is also decoded
by ffmpeg and compared with YEV trimmed PCM
(correlation/RMS/max-diff). Every oracle comparison
below is exact: corr 1.000000000 (mixed handcrafted:
0.999999998), max diff 1 LSB, RMS equal.

- Mono MPEG-1 44.1 kHz sweep/harmonics: 22 frames,
  24192 PCM frames, delay 576 / padding 1566, trimmed
  22050, RMS 12631.6/12631.6.
- Stereo plain (mode 0) and joint/MS (mode 1,
  extension 2 on 2 frames, extension 0 on 20):
  trimmed 22050, RMS 11572.0/11572.0 and
  11569.7/11569.7.
- Intensity and MS+intensity (handcrafted from a
  plain-stereo encode with silent right channel by
  flipping headers to joint stereo extension 1 / 3;
  ffmpeg decodes the same modified bytes): trimmed
  22050, RMS 10441.9/10441.9 both.
- LSF MPEG-2 22.05 kHz joint/MS, intensity and
  MS+intensity (handcrafted the same way): delay 47 /
  padding 1071, trimmed 11554, RMS 10448.0/10448.0
  and 10323.7/10323.7.
- MPEG-2.5 11.025 kHz and 8 kHz stereo: trimmed
  6042 (RMS 9519.9/9519.9) and 4529
  (RMS 9824.6/9824.6).
- Short blocks: transient fixtures at 44.1 kHz
  (14 short granule rows of 44), 22.05 kHz LSF
  (20 of 23) and 8 kHz (7 of 10), all exact vs
  ffmpeg.
- Mixed blocks: the local LAME/Shine encoders
  produced no mixed granules in the searched settings,
  so mixed fixtures are handcrafted valid Layer III
  frames (mixed granules, table-1 Huffman pairs, zero
  scalefactors). MPEG-1 mixed (40/40 granule rows)
  and LSF mixed (30/30) are exact vs ffmpeg
  (corr 0.999999998, max diff 1, RMS 567.0/567.0 and
  564.3/564.3). The 8 kHz mixed stream (30/30 mixed
  rows, 17280 PCM frames, peak 3036, RMS 690) is
  deterministic-only: ffmpeg reports its 8 kHz switch
  point as not implemented, so it is not used as an
  oracle there.
- Gapless: trimmed output matches ffmpeg frame-for-
  frame on every LAME-tagged fixture above, including
  the 529-sample decoder-delay offset.
- Fail closed: garbage (reason 2), truncated MP3,
  Layer II headers (reason 3, not advertised),
  free-format headers (reason 3, not advertised),
  and a crafted reservoir-underflow stream
  (main_data_begin beyond the assembled reservoir)
  all return no PCM.

`examples/closure29_a.yev` builds and runs: embedded
MPEG-2.5 8 kHz mono transient decodes to 5184 PCM
frames (peak 29836, RMS 4907), trimmed 4529 frames,
decide supported_decode=true.

Regressions (sequential, `TMPDIR` under `target/`):
`scripts/check_closure28_b.py` 78/78,
`scripts/check_closure27_d.py` 40/40,
`examples/closure28_b.yev` builds and runs (MP3
decide now supported_decode=true).
`scripts/check_closure10_stage3.py` 46/47 — the one
failure is the pre-existing ML ONNX unsupported-op
expectation (`RoiAlign`, error 4 vs expected 3),
untouched by this track; all audio checks in it pass,
including the MP3 decision layer now reporting
supported=true.

`cargo test --release` passed (final suite 148 passed,
0 failed) and `cargo fmt --check` passed, run
sequentially with `TMPDIR` under `target/`.
