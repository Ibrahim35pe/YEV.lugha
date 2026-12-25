# YEV deepen wave 13 — engines track (video / sensors)

Standard (Ibrahim, sharpened 2026-12-25): each stage completes
its thing **entirely** against both specification documents
plus competitor parity — not a self-declared subset. This wave
finished the two engines wave 12 named next: **video** and
**sensors**.

Honest counter unchanged: **0 of 31 spec chapters and 0
engines/libraries are complete in the full sense of the two
documents**, because both engines below still lack their real
platform adapter and on-device proof. Decision/state/
computation-layer complete ≠ document complete.

Sources: Mobile Extensions 0.1 ch.6 engine table (Video:
play/stream video, subtitles, quality selection, basic
processing, hardware encode/decode when available; Sensors:
acceleration, rotation, orientation, proximity, light,
available sensors, availability/rates vary by device),
§6.1–6.2 permission broker, §8 lifecycle/background, §9.3
media session (interruptions, lock-screen controls), §11.1
test types, ch.14 proposed APIs (`Sensors.subscribe(type,
rate)` returning a cancellable stream); main Specification
Draft 0.2 ch.18 (Media/Device engines), §19.2 Video
component, §20.14 `VideoPlayer.open/play/pause`,
`VideoEncoder.encode`, `sensors.subscribe`, §20.17
`yev.video`. Competitor parity: ExoPlayer/Media3,
AVFoundation/AVPlayer, hls.js (ABR, load control, DRM,
PiP/background, playlists, trickplay, error recovery,
WebVTT/SRT, HLS RFC 8216, DASH-IF); Android SensorManager,
iOS CoreMotion (sensor types incl. uncalibrated/wake-up/
one-shot triggers, FIFO batching, rotation vector, fusion,
calibration, activity recognition).

Verification: `python3 scripts/check_deepen13_engines.py` —
**395 YEV checks + 13 independent Python reference
verifications** (tilted heading/inclination via cross
products, quaternion slerp, trig vs `math`, Magnus dew point,
absolute humidity, HRV vs `statistics`, barometric altitude,
Mahony fusion convergence to the true pitch, circular heading
mean), plus an outside-developer trial (HLS master → ABR
quality from a measured bandwidth sample → Arabic WebVTT cue
→ PiP-on-Home decision → compass heading). Existing checks
re-run in this worktree: `check_engines.py` 1,295 checks PASS
(incl. all-84-std coexistence), `check_mobile.py` PASS,
`check_deepen12_engines.py` 158+19 PASS, `cargo test` 78/78
PASS, `yevc lint` clean on both files. (`yevc fmt --check`
already failed on both files at the wave-12 base; not
reformatted wholesale, additions only.)

## Defects found by probing (all reproduced, then fixed)

Video: looping advance counted **one** ended event however
many loops it crossed (25 s over a 10 s loop reported 1, now
2; the existing engines test encoded the wrong count and was
corrected); a timecode with a huge field overflow-panicked;
estimated-bytes/max-duration/recommended-bitrate/frame math
could overflow on absurd inputs (now saturating or refused);
`vid_stop`/`vid_cancel`/`vid_tick` with a backwards clock
silently produced a plausible zero-duration result (now
`VID_INVALID`, recorder state preserved); buffered/progress
ratios could overflow at extreme durations.

Sensors: **`sens_ln(inf)` looped forever**; `sens_exp` of a
large argument looped/overflowed instead of returning
inf/0; `sens_pow(0, -1)` returned 0 instead of inf;
pitch/roll of a zero vector faked 0° instead of NaN; a shake
detector with a negative threshold fired on a resting device,
and out-of-order hit timestamps were kept; NaN samples
poisoned the low-pass and moving-average state forever;
median/outlier/complementary-filter accepted NaN or a zero
outlier factor silently; the registry accepted a resolution
larger than the sensor's range; power estimation could
overflow; `sens_alpha_for_tau` could overflow.

## std/video.yev — requirement enumeration (785 → 3,343 lines, 46 → 157 fns)

| Requirement | State |
|---|---|
| Play video (ch.6, §19.2, §20.14): recorder + player models (existing), plus a checked playback **session state machine** (idle/loading/ready/playing/paused/buffering/seeking/ended/error/released, play-when-ready autoplay intent, illegal transitions refused and counted, release terminal) | met (decision layer) |
| Stream video (ch.6): **HLS** master/media playlist parsing (RFC 8216 subset: variants, BANDWIDTH vs AVERAGE-BANDWIDTH, quoted CODECS, target duration, media sequence, discontinuity, EXT-X-KEY/MAP, live vs ENDLIST, segment-at-position), **DASH** MPD subset (representations, SegmentTemplate timing, ISO-8601 duration, dynamic=live), live DVR window + catch-up speed | met |
| Quality selection (ch.6): rendition ladder validation, EWMA bandwidth estimation from segment downloads, ABR selection with safety factor + height/bitrate caps, buffer-based (BOLA-style) selection, switch hysteresis (dwell + buffer health, immediate downgrade), standard 144p–2160p ladder generation, quality labels | met |
| Buffering: merged buffered ranges (add/ahead/total/discard), buffer health classes, stall prediction, load-control decisions (start/rebuffer/max-buffer, ExoPlayer shape) | met |
| Subtitles (ch.6): **WebVTT** parse (header/BOM, NOTE/STYLE/REGION, cue ids, settings, overlaps) + **SRT** parse, active/next cue, validation (sorted/overlap/past-media), sync shift, VTT/SRT export roundtrip, reading-speed check; audio/subtitle **track selection** (language primary-subtag match, SDH, forced, default, subtitles-off honesty) | met |
| Basic processing (ch.6): chapters/trim/export planning (existing), display fit contain/cover/stretch, rotation-metadata effective dimensions, storyboard sprite planning + tile rectangles, skip-intro/credits ranges, A-B loop, keyframe seek resolution, seek-bar mapping, tap-seek steps | met |
| Media session/lifecycle (§9.3, ch.8): PiP decision + Android aspect-ratio clamping, background-playback decision (policy + notification), Home/background action, memory-pressure buffer reduction | met |
| DRM decision layer: Widevine/FairPlay/PlayReady/ClearKey, hardware/software security levels with SD downgrade instead of refusal, HDCP requirement, offline-license expiry + renewal window | met (decisions only; no keys) |
| Playlist/queue: add/remove/move, repeat off/one/all, deterministic seeded shuffle (current first), previous-restarts-item, total duration | met |
| Error recovery: error taxonomy + retryability, exponential backoff with deterministic jitter, recovery policy (retry → downgrade → give up, resume position preserved), stall watchdog, QoE counters/ratios/health bars | met |
| Offline download decision (space/metered/expiry); explicit named outcomes throughout | met |
| Real encoder/decoder, hardware codec use (ch.6 note), rendering surface, network fetching of manifests/segments | **unmet (b)** — platform adapter + device |
| DRM license acquisition, key handling, HDCP enforcement | **unmet (b)** — license server + platform DRM |
| Device tests on a real phone (§11.1), incl. PiP/background behaviour | **unmet (b)** |

Remaining (a) closable-here: none known in this enumeration.
Named honestly inside the layer: DASH parsing is the
representation/template subset players decide on (full XML is
`std/xml`); ISO-8601 durations beyond PT#H#M#S are refused, not
guessed.

## std/sensors.yev — requirement enumeration (973 → 2,887 lines, 60 → 174 fns)

| Requirement | State |
|---|---|
| Available sensors (ch.6): capability registry (existing) extended to the full platform vocabulary — 23 types incl. step-detector, significant-motion, game/geomagnetic rotation, uncalibrated gyro/mag/accel, stationary/motion/tilt detectors; categories (motion/environment/position/body) for privacy review; availability/rates per device honoured (clamped periods reported, absent = UNAVAILABLE) | met (decision layer) |
| Subscribe (ch.14 `Sensors.subscribe(type, rate)`): subscriptions with honest effective period (existing), permission-broker states (§6.1: granted/denied/permanent/limited/unavailable/needs-settings/cancelled → decision), rate→period conversion, subscription manager (duplicates refused, total power estimate, background pause) | met |
| Acceleration/rotation/orientation (ch.6): pitch/roll/tilt (existing), **tilt-compensated compass heading** (accel+magnetometer, undefined in free fall / field parallel to gravity), true heading with declination, magnetic inclination, rotation matrix + azimuth/pitch/roll, display-rotation remap, cardinal names, circular heading mean | met |
| Fusion: quaternion algebra (multiply/conjugate/axis-angle/rotation-vector/slerp/angle/Euler), gyro integration, gyro bias estimation from still samples, uncalibrated-minus-bias, **Mahony complementary fusion** (accel correction guarded against linear acceleration), drift-rate estimate | met |
| Calibration: hard-iron magnetometer calibration from min/max sweep (tiny sweep refused), field-strength plausibility (25–65 µT), six-position accelerometer calibration, calibration validity, accuracy-change events + recalibration decision | met |
| Sampling/batching: FIFO batch plan (capacity by latency/FIFO, flush decision, wake-ups/hour), wake-up vs non-wake-up background rule, timing-quality stats (mean period, max gap, dropped estimate), decimation, interpolation/resampling, monotonic-timestamp guard | met |
| Motion semantics: step counter with reboot detection (existing), step-**detector** events with refractory, significant-motion one-shot + rearm, shake/free-fall/at-rest (existing), activity recognition (still/walking/running/cycling/vehicle + confidence), cadence, stride/distance, floors from barometric change, device-orientation classification + screen-rotation hysteresis | met |
| Filters: low-pass/moving-average/median/complementary/outlier (existing), high-pass, 1-D Kalman, RBJ biquad low-pass (Nyquist refused), gravity separation (gravity + linear acceleration), median window; NaN never poisons state | met |
| Light/proximity/environment (ch.6): light classes + brightness recommendation curve, proximity hysteresis, barometric altitude (existing) + pressure trend, dew point (Magnus), absolute humidity | met |
| Body: heart-rate plausibility/zones/max estimate, HRV RMSSD/SDNN from RR intervals | met |
| Stream statistics (Welford mean/variance/stddev/range); explicit named outcomes throughout | met |
| Real sensor hardware, sensor-hub FIFO/wake-up delivery, OS permission prompts | **unmet (b)** — platform adapter + device |
| Device tests on a real phone (§11.1), incl. real compass/fusion behaviour | **unmet (b)** |

Remaining (a) closable-here: none known in this enumeration.
Named honestly inside the layer: trig range reduction refuses
|x| > 1e6 as NaN rather than returning garbage; activity
recognition is a feature-threshold classifier, not a trained
model.

## Classification

Both engines: **decision/state/computation layer complete
against the enumeration above; partial in the documents'
full sense** until real platform adapters exist and pass
device tests on a real phone. No silent stubs remain in
these files; every refusal is named.

No other trees touched; nothing pushed.
