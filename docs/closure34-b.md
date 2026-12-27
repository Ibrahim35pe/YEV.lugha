# Closure batch 34 track B — yev.device / yev.media (§20.14)

Base `f2ace2c` (batch 33 merged), branch `closure34-b`,
worktree `~/workspace/yev-wt34b`. Ibrahim explicitly
confirmed `yev.device`/`yev.media` by name, unblocking the
track held since batch 26. Additions only in existing units
(`std/device_adapters.yev`, `std/media.yev`), the existing
Android adapter (`YevHardwareSessions.java`), one check
script, this doc, and the SPEC_COVERAGE row. No new std
units, no push. Backup:
`~/workspace/backups-2026-12-27-yev-closure34b/`.

Counters, honestly: **118 std units** (none added), **5
complete in full here**, **32 complete except deferred
device proof** at base. This track does not by itself move
the counter: Device/Media as a component can only be
reclassified by the batch audit once it re-enumerates
against this evidence; what closes here is every named
closable-here remainder of the track (below). Chapters
stay **0/31**, no stage fully closed in the documents'
full sense, hardware proof last.

## What the documents require

- Spec §20.14: `ImageDecoder.decode`,
  `ImageEncoder.encode`, `AudioPlayer.play/pause/stop`,
  `AudioRecorder.start/stop`,
  `VideoPlayer.open/play/pause`, `VideoEncoder.encode`,
  `Camera.capture`, `MediaPicker.pick`,
  `location.current`, `camera.request`,
  `sensors.subscribe`, `haptics.vibrate`,
  `clipboard.read/write`, `share.open`,
  `notifications.schedule`, `biometrics.authenticate`,
  `device.info` — all under OS permissions and user
  consent.
- Mobile Extensions ch. 6: unified Device Capability
  Layer over per-platform adapters; every operation
  returns success / refusal / cancellation / unavailable /
  system failure; Permission Broker (6.1) and ask-at-need
  with reason, refusal disables only the feature, every
  sensitive use recorded (6.2); camera/media/audio/video/
  location/maps/sensors/bluetooth-NFC/biometric/contacts/
  files/haptics engines.
- Mobile §9.2 image/document processing, §9.3 media
  session (interruptions, headphones, output switching,
  lock-screen controls, pause/resume on calls), ch. 8
  lifecycle, device tests on real hardware last.

## Enumeration

Status: **done-here** = real code + tests in tree before
this track; **closed-34b** = closed by this track;
**device** = deferred hardware/platform proof (named,
last); **external** = not closable by code here.

| # | Requirement | Evidence | Status |
|---|---|---|---|
| 1 | ImageDecoder.decode | JPEG (baseline/progressive/arithmetic/hierarchical/lossless, ICC), PNG, BMP in `std/media.yev`; **GIF87a/89a decode** (GCT/LCT, interlace, transparency, extensions, first frame on logical screen) closed-34b vs PIL oracle | done-here + closed-34b |
| 2 | ImageEncoder.encode | JPEG/PNG/BMP encode; **GIF encode** (exact palette ≤256 colours, else 3-3-2 cube; LZW growth + clear reset) closed-34b, PIL reads it back pixel-identical | done-here + closed-34b |
| 3 | Animated GIF compositing (disposal modes, later frames) | `media_gif_info` counts frames/loop/delay; only first frame composited | closable-here, **open** (named) |
| 4 | WebP/HEIC/AVIF codecs | none in tree; `dm34_image_format_supported` says so, never guesses | closable-here, **open** (named) |
| 5 | AudioPlayer.play/pause/stop | session/queue/interruption/output model `std/media_session.yev` (71 fns); codecs WAV/FLAC/MP3 I+II+III/AAC-LC/G.711/MIDI `std/audio.yev`; **Android AudioTrack PCM playback + pause/resume/stop** closed-34b (javac-verified) | logic done; adapter closed-34b; device |
| 6 | AudioRecorder.start/stop | **recorder state machine** (idle/recording/paused/stopped/cancelled/error, logical clock, max duration/size auto-stop named, meter peak clamp, illegal transitions counted) closed-34b; Android AudioRecord stream existed | closed-34b; device |
| 7 | VideoPlayer.open/play/pause | session/ABR/HLS/DASH/subtitle/DRM-decision model `std/video.yev` (179 fns); **Android MediaPlayer open/play/pause/seek/position/duration** closed-34b | logic done; adapter closed-34b; device |
| 8 | VideoEncoder.encode | recorder/config/bitrate model `std/video.yev` + camera recording model; **Android MediaRecorder H.264/AAC MP4 prepare→surface→start→stop** closed-34b | logic done; adapter closed-34b; device |
| 9 | Camera.capture / camera.request | session model `std/camera.yev` (66 fns), adapter decisions, Android Camera2 preview existed; still-capture ImageReader path not in adapter | logic done; **open** adapter tail (named); device |
| 10 | MediaPicker.pick | picker model `std/photo.yev` + files_share SAF; **strategy decision** (photo picker API 33+, SAF below/files, no permission) + **selection validation** + **Android picker intent** closed-34b | closed-34b; device |
| 11 | location.current | `std/location.yev` (62 fns) + Android LocationManager existed | done-here; device |
| 12 | sensors.subscribe | `std/sensors.yev` model; **Android SensorManager subscribe/unsubscribe** closed-34b | closed-34b; device |
| 13 | haptics.vibrate | `std/haptics.yev` (61 fns); **Android Vibrator waveform/amplitude** closed-34b | closed-34b; device |
| 14 | clipboard.read/write | **policy** (focus-only read API 29+, sensitive expiry) + **Android ClipboardManager read/write with IS_SENSITIVE** closed-34b | closed-34b; device |
| 15 | share.open | files_share + YevActivity share text/file + share provider existed | done-here; device |
| 16 | notifications.schedule | `std/mobile.yev` notification centre + android_decisions permission/FGS; **schedule decision** (POST_NOTIFICATIONS 33+, exact-alarm inexact fallback named) closed-34b; no AlarmManager adapter yet | decision closed-34b; **open** adapter tail (named); device |
| 17 | biometrics.authenticate | `std/biometric.yev` + Android BiometricPrompt (verdict only, no raw data) existed | done-here; device |
| 18 | device.info / Device.capabilities | `std/device.yev` host info (76 fns, real /proc); **capability summary aggregate** + **Android deviceInfo map** (manufacturer/model/sdk/abi/features, no identifiers) closed-34b | closed-34b; device |
| 19 | Unified §20.14 catalog + Permission Broker | **17-interface table** (permission, consent, foreground, background FGS type, min SDK, sensitivity) + **broker decision** (declared/reason/ask-at-need/denied-forever→Settings/limited/no-hardware-never-prompts) + **manifest least-privilege + over-declaration audit** closed-34b | closed-34b |
| 20 | Lifecycle forcing (Mobile ch. 8) | **background/ low-memory / revoke / destroy action per interface** (continue under FGS, pause playback, stop capture/sensors, release on revoke) closed-34b; Android `stopAll` now also stops playback/video/sensors/vibration | closed-34b; device |
| 21 | Media Session §9.3 | `std/media_session.yev`: queue/shuffle/repeat/seek/speed/volume/interruptions/output switching/lock view/remote commands/persistence | done-here (logic); device |
| 22 | Bluetooth/NFC, maps, contacts/calendar, secure storage | own units, already (2) in counter | done-here; device |
| 23 | AAC profile tails, MPEG-2 MC, encoders (audio rows 12–15, closure33-d) | unchanged by this track | closable-here, **open** (named there) |
| 24 | Hardware proof: camera/mic/speaker/sensors/haptics/biometric/picker/clipboard/notifications on a real phone; iOS adapter (macOS/Xcode) | — | device/external, last |

Rows 3, 4, 9 (adapter tail), 16 (adapter tail) and 23 are
the remaining closable-here tails, named honestly; none
was silently absorbed. Everything else the documents name
for device/media is implemented and tested here, with
only hardware proof deferred.

## Closed here

- `std/device_adapters.yev` `dm34_*`: catalog, broker,
  lifecycle, manifest audit, recorder machine, picker,
  clipboard, notification and codec-format decisions,
  capability summary.
- `std/media.yev` `media_gif_*`: info/decode/encode/
  load/save. Two real defects were caught by the PIL
  oracle during development and fixed: LZW code-size
  growth is `>=` in the decoder and `>` in the encoder
  (dictionary one entry ahead), and the bit-reader refill
  must be byte-wise for code sizes over 8.
- `YevHardwareSessions.java`: AudioTrack playback,
  MediaPlayer file playback, MediaRecorder video encode,
  media-picker intent, clipboard, vibrator, sensors,
  device info; `stopAll`/`activeKinds` cover the new
  sessions. Compile-verified against android.jar API 34;
  not device-proven.

## Verification

`scripts/check_closure34_b.py` — **97/97 checks**: 73
probe lines (catalog/broker/lifecycle/manifest/recorder/
picker/clipboard/notifications/formats/GIF), PIL-generated
GIF + interlaced GIF decoded pixel-identical (sum oracle),
animated GIF info (2 frames, loop 3, 120 ms), malformed
inputs fail closed, PIL decodes the YEV-encoded GIF to the
same pixels, Android adapter compiles and exposes all 17
entry points. `cargo fmt --check` clean; `cargo test
--release` result recorded in the commit/report.
