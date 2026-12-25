# YEV deepen wave 10 — engines track (camera / location / haptics)

Standard (Ibrahim, sharpened 2026-12-25): each stage completes
its thing **entirely** against both specification documents
plus competitor parity — not a self-declared subset. This file
therefore enumerates **every** document requirement for the
three engines, marks it met/unmet, and splits unmet into
(a) closable here — finished in this wave, none left knowingly
in the enumeration below — and (b) externally blocked (real
device hardware, platform adapters, macOS/Xcode, device tests).

Honest counter unchanged: **0 of 31 spec chapters and 0
engines/libraries are complete in the full sense of the two
documents**, because every engine below still lacks its real
platform adapter and on-device proof. Nothing here claims a
phone camera, GPS or vibrator was driven.

Sources: Mobile Extensions 0.1 ch.6 (device capability
engines table + §6.1 permission broker + §6.2 permission
principles), ch.8 lifecycle (permission changed), ch.11.1
mandatory test types, ch.14 proposed APIs
(`Camera.open`, `Location.current`, `Haptics.perform`);
main Specification Draft 0.2 (least-privilege capability
declaration; high-level phone capabilities list; graphics
chapter types are the separate gfx engine). Competitor parity:
CameraX / Camera2 / AVFoundation (camera), Android
FusedLocationProvider + `LocationRequest` + GeofencingClient /
iOS CoreLocation (location), Android `VibrationEffect` /
iOS CHHaptics + `UIFeedbackGenerator` (haptics).

Verification: `python3 scripts/check_deepen10_engines.py` —
**156 YEV checks + 40 independent Python reference
verifications** (haversine/bearing/midpoint, EV/FOV/hyperfocal/
DOF, size-selection brute force, orientation table, waveform
amplitude conversion, envelope sampling, GPX formatting,
serialisation round-trip) plus an outside-developer trial
flow. Regression: `check_engines.py` PASSED (1295 checks,
80-module coexistence), `check_mobile.py` PASSED,
`check_deepen.py` PASSED, `check_deepen9_engines.py` PASSED,
`cargo test` 78 passed. No Rust changes; no new std units
(80 total).

## Defects found by probing, then fixed (all verified first)

Camera: exposure carried unclamped onto a narrower lens on
switch (+3.5 EV onto a ±1 EV front camera); same-lens switch
reported OK with permission revoked/unavailable; close left
stale zoom/flash/exposure visible; `cam_zoom_crop_width` and
`cam_gcd(i64::MIN)` overflow-panicked, megapixel/raw-frame/
preview-crop products overflowed on absurd dimensions;
`cam_log2(+inf)` looped forever; absurd device records
(100001-px sensor, 100000 fps) accepted; **VIDEO mode existed
with no recording lifecycle at all**.

Location: NaN speed/bearing/altitude and infinite accuracy
passed `loc_fix_is_valid`; an invalid fix (lat 999) came back
`LOC_OK` from `loc_apply_permission`; a 5 km-accuracy fix
ENTERED a 100 m geofence (accuracy ignored); smoothing
179.9/-179.9 averaged to longitude 0 (other side of Earth);
dead reckoning with NaN bearing produced NaN coordinates and
kept claiming original accuracy; `loc_sin(1e20)` panicked
(conversion overflow), `loc_normalize_lon(1e20)` silently
returned 0; unknown-accuracy acceptance reported misleading
`LOC_INACCURATE`; request check accepted permission 99;
`max_updates` and desired `interval_ms` were dead fields —
nothing enforced them.

Haptics: alarm preemption was defeated by the 50 ms minimum
interval (alarm 10 ms after a tap was rate-limited); regressed
clock reported "playing" and counted future plays in the
window; a fresh engine claimed to be playing at negative
times; hardware loss / user disable / silent mode left the
engine claiming a pattern was still playing;
`hap_pattern_concat` silently truncated at 64 segments and
reported a valid shorter pattern; scaling tap to 1% deleted
the segment (pure pause, invalid); energy/amplitude queries
on invalid patterns returned plausible numbers (energy could
overflow).

## std/camera.yev (777 → 1351 lines) — requirement enumeration

| Requirement | State |
|---|---|
| Discover cameras (registry, lens kinds, limits, flash, zoom/exposure ranges; add/remove, duplicate/invalid refused, fixed while open) | met |
| Preview (session state machine closed→open→preview→capturing, configure vs device limits, preview crop fill, mirroring rule) | met (decision layer) |
| Capture photos (begin/finish/cancel, OS outcome explicit, success needs bytes, counter only on real success) | met (decision layer) |
| Video (mode + fps floor, recording begin/pause/resume/finish, duration excl. pause, bitrate, empty success = error) | met (decision layer) |
| Flash (off/auto/on/torch, unavailable without hardware, forced off on lens switch) | met |
| Switch lens (config kept or dropped honestly, zoom+exposure clamped, flash reconciled, permission re-checked incl. same lens) | met |
| Choose quality (LOW/MEDIUM/HIGH/ULTRA presets capped to device, even dimensions; supported-size selection smallest-≥-target else largest-below) | met |
| Session/surface/lifecycle/permissions managed (explicit permission+availability inputs, close from any state cancels capture, controls reset, whole-session invariant query) | met (decision layer; broker states live in `std/mobile.yev`) |
| `Camera.open(configuration)` returns closable/cancellable session with platform errors (§14) | met as model; real session is adapter (b) |
| Focus/exposure/zoom controls validated, never silently clamped; manual ISO/shutter/WB/f-number + EV; burst plan; orientation output rotation; EV/FOV/hyperfocal/DOF optics | met |
| Explicit result: success/denial/cancel/unavailable/system failure (ch.6 preamble) | met (outcome codes + names) |
| Real Android (Camera2/CameraX) adapter driving sensor/preview surface | **unmet (b)** — needs device + platform code |
| Real iOS (AVFoundation) adapter | **unmet (b)** — needs macOS/Xcode + device |
| Device tests on a real phone (ch.11.1) | **unmet (b)** — needs Ibrahim's phone proof |
| RAW/HDR computational capture pipeline | unmet — needs real image data from adapter (b); planning values (raw frame bytes, burst storage) are met |

Remaining (a) closable-here: none known in this enumeration.

## std/location.yev (827 → 1403 lines) — requirement enumeration

| Requirement | State |
|---|---|
| Current location (`Location.current`: coordinates, accuracy, age, permission state; best-fix selection under freshness/accuracy ceiling/mock policy) | met (decision layer) |
| Updates (desired interval, fastest interval, displacement, max_updates enforced by delivery state with exhaustion + next-due; acceptance policy mirroring Android isBetterLocation) | met |
| Required accuracy (priority levels, minimum permission per priority, provider recommendation from availability, accuracy classes) | met |
| Geofence where platform allows (hysteresis, dwell once per entry, accuracy-circle certainty in/out/uncertain, multi-fence evaluation) | met (decision layer) |
| Foreground/background permissions separate, requested when needed (background check distinct from fine; coarse fuzzing really degrades coordinates/accuracy and strips altitude/speed/bearing; denial zeroes the fix) | met (decision layer; broker in `std/mobile.yev`) |
| Explicit outcomes (ok/denied/unavailable/invalid/stale/inaccurate/mock/not-better) | met |
| Plausibility (teleport/spoof implied-speed bound), smoothing (antimeridian-safe), dead reckoning with accuracy growth, track length/mean speed/bounds (shortest longitude arc), midpoint, GPX 1.1 export | met |
| Protect location metadata per user settings (ch.9.2 principle applied here: coarse degradation enforced in model) | met |
| Real Android (FusedLocationProvider/GeofencingClient) adapter | **unmet (b)** — needs device |
| Real iOS (CoreLocation) adapter | **unmet (b)** — macOS/Xcode + device |
| Device tests on a real phone (ch.11.1) | **unmet (b)** |
| Reverse geocoding / place names | unmet — external service + keys/terms (b) |
| Background execution guarantees | unmet — OS contract, adapter (b); the permission separation is met |

Remaining (a) closable-here: none known in this enumeration.
Note: haversine on a spherical Earth (~0.5%) is declared in
the file — right for geofences/delivery, not surveying.

## std/haptics.yev (517 → 869 lines) — requirement enumeration

| Requirement | State |
|---|---|
| Vibrations, haptic feedback, system patterns (11 presets incl. Android tick/click/heavy-click + iOS-style selection/success/warning/error; custom bounded patterns) | met |
| Respect user settings (enable + intensity percent, silent mode, alarm-through-silent opt-in; disabling/silencing stops current play) | met |
| Respect hardware (no vibrator = explicit suppression; no amplitude control = timeline quantised to on/off honestly; hardware loss stops play) | met |
| `Haptics.perform(pattern)` confirms availability or returns unsupported (§14) | met as verdict codes + names |
| Pattern model parity: intensity+sharpness segments (CHHaptics), Android waveform timings/amplitudes conversion both ways, repeat index validity, repeat/concat/scale refused whole past bounds | met |
| Safety: segment/total bounds, rate limiting (min interval + per-minute cap), priority preemption (alarm exempt from min interval, not from cap), regressed-clock refusal | met |
| Serialisation round-trip, envelope sampling for UI preview, pacing queries (next allowed, plays remaining) | met |
| Real Android (`Vibrator`/`VibrationEffect`) adapter | **unmet (b)** — needs device |
| Real iOS (CHHaptics/`UIFeedbackGenerator`) adapter | **unmet (b)** — macOS/Xcode + device |
| Device tests / felt-quality tuning on a real phone | **unmet (b)** |
| Apple AHAP file import/export | unmet (a→deferred): closable here in principle, not done; own text serialisation is met instead. Named honestly rather than claimed |

## Classification

All three: **decision/state/computation layer complete
against the enumeration above; partial in the documents' full
sense** until real platform adapters exist and pass device
tests on a real phone. The gap is now exactly the adapter +
device proof, plus the two named items (AHAP files, reverse
geocoding service) — no silent stubs remain in these files.
