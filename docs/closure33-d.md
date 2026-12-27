# Closure batch 33 track D — Audio enumeration audit

Base `eb1518c` (batch 32 merged), branch `closure33-d`,
worktree `~/workspace/yev-wt33d`. Additions only in the
existing audio unit, no new std units, no push, device
proof last. Blocked tracks untouched: `yev.net`
UTS #46/DNSSEC, `yev.device`/`yev.media`. Backup before
the large edit:
`~/workspace/backups-2026-12-27-yev-closure33d/audio.yev.base`.

Counters unchanged, honestly: **118 std units** (none
added), **5 libraries complete in full here**,
**31 complete except deferred device proof**,
**chapters 0/31** in the documents' full sense, no
stage 1–13 fully closed. Audio stays **(3) partial**
(justification at the end); what moves is its named
closable-here tail list, which goes to the AAC/ADTS
items named below.

## What the documents actually require

Neither PDF names a codec. The requirements are:

- Spec ch.18: **Media Engine (P2)** — audio, video,
  images, codec (encoding/decoding) and media capture;
  **Resource Engine (P1)** — images/fonts/audio,
  multi-resolution.
- Spec §20.14 `yev.media`/`yev.device`:
  `AudioPlayer.play/pause/stop`,
  `AudioRecorder.start/stop`, `MediaPicker.pick`, all
  under OS permissions and user consent.
- Spec §20.17: `yev.audio` is a *future specialised
  package*; it enters the minimal standard library
  only after proven need, API stability, and
  dependency/licensing/security policy — governance
  gates, not code.
- Mobile Extensions: **Audio Engine** — record/play,
  volume control, audio sessions, audio routing, with
  interruption/focus behaviour and background policy
  shown; **Media Session Engine §9.3** — playback
  sessions, interruptions, headphones, output
  switching, lock-screen controls where the platform
  allows, pause/resume on calls and other apps;
  §6 permissions (ask at moment of need, explain,
  refusal disables only the feature); §9.1 on-device
  recognition on audio; device tests on real hardware
  for audio.

MP3/AAC/FLAC/WAV/MIDI/G.711 are therefore this
project's chosen codec surface for the Media Engine's
"codec" line, audited below as implemented; the
documents do not require any further named format.

## Enumeration

Status: **done-here** = real code + tests in this
repo; **closed-33d** = closed by this track;
**device** = deferred device/platform proof;
**blocked** = `yev.device`/`yev.media` track;
**external/governance** = not closable by code here.

| # | Requirement | Evidence | Status |
|---|---|---|---|
| 1 | PCM buffer model, synthesis (tones/melodies/waves), mixing/gain/fades/ADSR, editing (trim/crossfade/pan/DC), DSP (RBJ biquads, echo, compressor, limiter, sinc resampling), analysis (peak/RMS/Goertzel/FFT/centroid/pitch/ZCR/MFCC) | `std/audio.yev` (356 functions), `std/media.yev` audio half | done-here |
| 2 | WAV encode/decode (8/16/24/32-bit PCM, float, extensible, any channels) + file save/load | `audio_wav_*` | done-here |
| 3 | G.711 mu-law/A-law, Standard MIDI File read/write | `audio_g711_*`, `audio_midi_*` | done-here |
| 4 | FLAC encode (fixed/LPC/decorrelation/partitioned Rice/apodization/exhaustive + libFLAC-search, Ogg-FLAC, metadata blocks, MD5) and decode (CRC-8/16 verified, MD5 verified variant) | batches 10/11/15/27 | done-here |
| 5 | AAC-LC decode ADTS/ADIF/MP4-M4A, gapless iTunSMPB, info/decide | batch 28 (`closure28-b.md`) | done-here |
| 6 | MP3 Layer III decode MPEG-1/2/2.5, Xing/LAME gapless, side-info, frame index | batch 29 (`closure29-a.md`) | done-here |
| 7 | MPEG **Layer I** decode (384 samples/frame, mono/stereo/dual/joint intensity, MPEG-1/2) | this track | closed-33d |
| 8 | MPEG **Layer II** decode (1152, all five allocation tables a/b/c/d/LSF, grouped 3/5/9 coding, scfsi, joint intensity) | this track | closed-33d |
| 9 | **Free-format** streams (bitrate index 0) in Layers I/II/III, sized by chained next-header scan; Layer II table from derived bitrate | this track | closed-33d |
| 10 | MPEG-audio **CRC** verification (poly x^16+x^15+x^2+1, init 0xFFFF; header + allocation / allocation+scfsi / side info per layer), fail closed | this track | closed-33d |
| 11 | Codec decision/info/index layer reporting the above truthfully (`audio_codec_decide`, `audio_mp3_inspect`, `audio_mp3_frame_index`, new `audio_mpeg_info` with layer/free-format/CRC count) | this track | closed-33d |
| 12 | AAC tails: Main-profile prediction, LTP, SSR gain control, SBR/PS synthesis (LC core decodes), channel coupling (CCE), LATM/LOAS framing, 960-sample frames | `closure28-b.md` named tails, fail closed | closable-here, **open** |
| 13 | ADTS CRC verification; multi-raw-block ADTS CRC layout | CRC bytes skipped, not verified | closable-here, **open** |
| 14 | MPEG-2 multichannel extension (13818-3 ancillary MC data, 5.1 Layer II) | compatible stereo mix decodes; MC extension not decoded | closable-here, **open** |
| 15 | Encoders for MP3/AAC/Layer I/II (documents say "codec" without direction; FLAC/WAV/G.711/MIDI encode exist) | decode-only for MPEG/AAC | closable-here, **open** (scope decision) |
| 16 | `AudioPlayer.play/pause/stop`, `AudioRecorder.start/stop` (§20.14) | no audio device here | blocked (`yev.media`) + device |
| 17 | Audio sessions, routing, volume, interruption/focus, background policy (Mobile Audio Engine, §9.3) | policy model `std/media_session.yev` (71 functions: queue, shuffle/repeat, seek, speed, volume/mute, interruptions, output switching, lock view, remote commands, persistence) | logic done-here; real session/routing blocked + device |
| 18 | `MediaPicker.pick`, permission flow at moment of need (§20.14, Mobile §6) | decision logic in device/media units | blocked + device |
| 19 | Resource Engine audio resources, multi-resolution (ch.18 P1) | resource component already (2) in the counter | done-here (logic) |
| 20 | On-device audio recognition (Mobile §9.1) | MFCC/classifier logic; no trained model, no speech recogniser | external (model) |
| 21 | `yev.audio` package admission (§20.17 gates: proven need, API stability, dependency/licensing/security policy) | — | governance |
| 22 | Device tests: playback/recording on real phone, headphones/output switching, calls interruption, background playback | — | device, last |

Rows 12–15 are the remaining closable-here audio
tails, named honestly; none was silently absorbed.
Row 15 is a scope decision for Ibrahim (the documents
do not name an encoder), rows 12–14 are bounded codec
work for a later batch. This track closed rows 7–11,
the exact tails `closure32-audit.md` item 9 named
("MP3 Layer I/II, free-format, CRC verification; AAC
profile tails" — the AAC profile tails are row 12,
still open).

## Closed here (rows 7–11)

Public surface (additions only; the `audio_mp3_*`
names are historical and now cover all MPEG layers):

- `audio_mp3_decode` / `audio_mp3_decode_trimmed`:
  Layer I/II PCM through the same polyphase synthesis
  filterbank as Layer III, subband samples accumulated
  in 18-sample steps so Layer I frames (12 subband
  samples) keep exact QMF state across frames.
  Direct subband input needs no frequency inversion;
  the 1/2 factor is the filterbank normalisation
  (both verified exact against ffmpeg: correlation
  0.99999999, max diff 2 LSB).
- `audio_mpeg_info(data) -> AudioMpegInfo`: ok/reason,
  version, **layer**, rate, channels, frames, total
  samples, bitrate (derived for free-format),
  `free_format`, `crc_protected_frames`, delay/padding.
- `audio_mp3_inspect`, `audio_mp3_frame_index`,
  `audio_mp3_info`, `audio_codec_decide` accept
  Layer I/II and free-format and verify CRC;
  `supported_decode=true` for all three layers.
  `audio_mp3_side_info` stays Layer III only
  (reason 3 otherwise).
- Fail closed: CRC mismatch (reason 2), Layer I
  allocation 15, grouped code ≥ levels³, sample code
  ≥ levels, truncated/inconsistent streams.

Superseded regression expectations updated:
`scripts/check_closure29_a.py` Layer II / free-format
fail cases now decode (they were flipped-header
streams; the check asserts the new truth instead).

## Verification

`scripts/check_closure33_d.py` — **88/88 checks**. Embedded ffmpeg-9.1 fixtures
(native mp2 tables a/b/c/d, libtwolame LSF/joint/CRC,
libshine Layer III) and handcrafted Layer I frames
(ffmpeg has no Layer I encoder; its mp1 decoder is
the oracle). Free-format and Layer III CRC fixtures
are derived in-script (ffmpeg's probe rejects
free-format files, so PCM identity with the nominal
stream is the oracle there).

- Layer II tables a/b/c/d/LSF, mono, joint intensity:
  PCM exact vs ffmpeg (corr > 0.999999, max diff ≤ 2).
- Layer I stereo/mono/joint/CRC/LSF: exact vs ffmpeg.
- Free-format Layer I/II/III: PCM byte-identical to
  the nominal-bitrate stream.
- CRC: twolame Layer II, handcrafted Layer I and
  re-framed Layer III streams decode; a flipped
  protected bit fails closed in all three layers; a
  flipped sample bit (outside coverage) still decodes.
- ID3v2 prefix + ID3v1 suffix around Layer II.

Regressions (sequential, `TMPDIR` under `target/`):
`scripts/check_closure29_a.py` **71/71** (Layer II /
free-format expectations superseded as above; its
`frame_headers` helper learned free-format sizing),
`scripts/check_closure28_b.py` **78/78**,
`scripts/check_closure27_d.py` **40/40**,
`scripts/check_closure10_stage3.py` **46/47** — the
one failure is the pre-existing ML ONNX
unsupported-op expectation, untouched by this track
(its MP2 expectation was superseded: Layer II now
reports supported). `examples/closure33_d.yev`
builds and runs (Layer II mono: 16128 PCM frames,
peak 3804, RMS 2022). `cargo test --release`
**148 passed, 0 failed** and `cargo fmt --check`
clean. No Rust changed. No push.

## Counter recommendation: (3) partial

Audio/Media does **not** move to (2), even with rows
7–11 closed: (2) allows only deferred device proof,
and rows 12–15 (closable-here codec tails), 16–18
(blocked `yev.device`/`yev.media`, not merely
unproven on a device), 20 (external model) and 21
(§20.17 governance) are not device proof. Same
reasoning as server/geo/vision in
`closure32-audit.md`. Promotion needs the blocked
track unblocked plus a §20.17 decision by Ibrahim,
not only more codec code; rows 12–14 are the next
bounded code batch if he wants the tail list shorter.
