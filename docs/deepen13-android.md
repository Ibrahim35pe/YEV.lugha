# YEV deepen wave 13 — Android hardware-session decision/state layer

## Classification: PARTIAL (not complete in full)

This track completes the **hardware session decision/state
layer** for every device-capability adapter enumerated in
the two specification documents (MOB = Mobile Extensions
0.1 ch. 6 engines; MAIN = Specification Draft 0.2), as far
as is genuinely closable without a device: camera capture
sessions, location updates, audio record/playback sessions,
biometric prompts, **bluetooth and NFC sessions** (both in
the MOB ch. 6 enumeration), permission flows, lifecycle
interruption/recovery, and one error taxonomy.

The honest counter is unchanged: **0 of 31 spec chapters
and 0 engines/libraries are complete in the full sense of
the two documents**. No on-device run is claimed: no
Android device or emulator exists in this environment.
This layer decides and tracks state; it does not itself
open a camera, subscribe to GPS, record audio, show a
biometric prompt, scan/connect bluetooth, or read an NFC
tag. The real hardware sessions behind the layer remain
(a) below, and device proof remains (b). Nothing here is
presented as hardware proof.

The developer still writes only YEV (MOB §3.1). Non-YEV
code is toolchain embedder only: the C mirror in
`android/yev_android_logic.h`, the pure-Java policy mirror
`YevSessionPolicy.java` (used by the shim for permission
result classification), and bridge fact probing.

## Enumeration against the documents

| Requirement (source) | State after this wave |
|---|---|
| MOB §6 camera | Session layer complete here: config validation vs device caps (size/fps/format/flash), zoom range, preview→capturing→processing→preview work machine (capture while processing rejected, not queued), capture-failure mapping (flushed = cancelled), foreground/FGS gate, video = camera+mic sequencing. Real Camera2 capture/preview session = (a) |
| MOB §6 location | Subscription config validation (interval/min-interval/distance/batch/priority/background grant), fix acceptance (precision cap, mock, stale, out-of-order, accuracy, throttle, min-distance), provider status mapping, background sequencing. Real provider subscription = (a) |
| MOB §6 audio record/playback | Record config (rate/channels/bits/buffer vs minimum), byte/duration caps, playback audio-focus policy (gain/loss/transient/duck), position clamp. Real AudioRecord/AudioTrack streams = (a) |
| MOB §6 biometric | Prompt config (negative-button vs device-credential exclusivity, STRONG+CryptoObject for sensitive ops), lockout/enrollment gates, enrollment change invalidates authorizations, **no raw biometric data ever reaches app code**. Real prompt + Keystore crypto binding = (a) |
| MOB §6 bluetooth | Permission per SDK (BLUETOOTH_SCAN/CONNECT/ADVERTISE runtime API 31+; legacy BLUETOOTH/ADMIN normal + location for legacy scan), scan window cap + OS scan throttling (5/30 s), sighting acceptance (RSSI/dedup), MTU clamp, GATT property gate, scan-failure/GATT-status mapping, bonded reconnect policy. Real radio scan/connect/GATT = (a) |
| MOB §6 NFC | NFC normal permission, reader mode foreground-only, tag write capacity/read-only gates, tag-lost = interrupted. Real reader-mode/tag session = (a) |
| MOB §6 permission broker | Flow machine (wave 12) + result classification (granted / denied-with-rationale / denied-forever / interrupted-is-cancelled-not-denied), per-SDK runtime classification, sequencing gates, revocation forces immediate stop |
| MOB §6/§8 lifecycle | Interruption matrix per kind (capture stops in background unless matching FGS; prompt cancels; NFC stops; location pauses without background grant; playback may continue; config change reconfigures camera; destroy stops), recovery gates + capped deterministic backoff + recovery cap, process-death restore never auto-restarts camera/mic/prompt/NFC |
| Session integrity | Unified state machine (idle/opening/active/paused/interrupted/recovering/closing/error), open only on READY/LIMITED_READY, work only after configure, generation-tagged callbacks (stale callback rejected, counted, state unchanged), session deadline (scan/recording/prompt bound), resource arbitration (location merges, camera+mic pair, prompt/NFC never preempted, priority preemption otherwise) |
| Error taxonomy | One outcome vocabulary + category (user/permission/hardware/os-service/config/transient/fatal/security) + retryable + recovery decision; OS codes mapped per kind; unknown codes are ERROR/fatal, never OK and never retryable by default; SecurityException = denied |
| MOB §10 privacy | Precision cap, capture foreground gate, biometric no-raw-data + binding, least-privilege manifest planning per SDK + over-declaration audit (INTERNET never justified) |
| MOB §13 build/signing | APK+AAB rebuilt reproducibly (below); permission audit exact |
| MOB §17.1 reference app | «تطبيق خارجي» records bridge-probed bluetooth/NFC facts; opts into no session, declares none of their permissions |

## What was built

- `std/hardware_sessions.yev` (new, 1504 lines): the seven
  session kinds on top of `std/device_adapters.yev`
  (extended with bluetooth/NFC adapter ids, permission/
  feature/min-SDK/runtime/capability tables and fact bits
  2048/4096/8192/16384). Unified session struct and state
  machine, arbitration, lifecycle/recovery/restore
  matrices, per-kind config and event gates, permission
  sequencing, error taxonomy, manifest planning.
- `android/yev_android_logic.h`: C mirror (`yev_hs_*`,
  same codes), host-tested; adapter tables extended for
  bluetooth/NFC.
- `android/java/com/yev/tasks/YevSessionPolicy.java` (new,
  pure Java, no Android imports): shim-side mirror of
  permission-result classification, lifecycle/restore
  matrices, stale-callback gate, backoff and taxonomy.
  `YevActivity.onRequestPermissionsResult` now classifies
  through it (behaviour unchanged; empty grant array still
  forwards nothing). Host-tested on the JVM.
- `android/yev_android_bridge.c`: fact probe extended with
  bluetooth/NFC hardware presence and bluetooth scan/
  connect grant bits. Probing starts nothing and requests
  nothing; the bridge contains no hardware-session class
  reference — asserted by the check.
- `android/app/AndroidManifest.xml`: bluetooth,
  bluetooth_le and nfc features `required=false`. **No new
  permissions**: exact set stays `POST_NOTIFICATIONS` +
  `VIBRATE`; no INTERNET, CAMERA, ACCESS_*_LOCATION,
  RECORD_AUDIO, USE_BIOMETRIC/USE_FINGERPRINT, BLUETOOTH*
  or NFC. An app that opts into a session declares exactly
  `hs_manifest_permissions(...)` for its kinds/SDK.
- `android/app/yev_tasks.yev`: host checks for the new
  fact bits (recorded only, no permission bit implied).

## Verification (numbers)

`python3 scripts/check_deepen13_android.py` — **62 checks
passed**:

- YEV session unit on host: **145 checks**, including an
  outside-developer trial (opt into camera+location,
  moment-of-need permission, capture, background
  interruption, foreground recovery, revocation stop)
- YEV app host logic: **83 checks** (incl. bluetooth/NFC
  fact recording)
- C mirror host test: **73 checks** (`-Werror` clean)
- Java policy mirror: **10 checks** on the JVM
- Bridge `-Wall -Wextra -Werror` clean for arm64-v8a and
  x86_64
- APK built twice **byte-identical**: 562,026 bytes,
  sha256
  `70481e41fe2e13becaf850e74424a1ab8d80999e10d5f9b876107ee8922cd1cf`;
  AAB contents reproducible (555,537 bytes; zip timestamps
  vary, contents identical), v2+v3 signing verified
- Permission audit exact (above); optional features
  present incl. bluetooth/bluetooth_le/nfc; dex contains
  the session-policy mirror; both ABI libs export the
  adapter-facts entry, import only system libs, contain
  no hot-reload symbol

Regressions, all passing: `check_deepen12_android.py`
(58 checks), `check_deepen11_android.py` (83),
`check_deepen10_android.py` (36), `check_mobile.py`.

## Remaining work, classified

**(a) Closable here, not done in this track:** the real
hardware sessions behind this decision layer — Camera2
capture/preview/video, LocationManager/fused subscription,
AudioRecord/AudioTrack streams, biometric prompt +
Keystore CryptoObject binding, bluetooth scan/connect/
GATT, NFC reader-mode/tag I/O (each behind the gates
above, in the embedder, developer still writes YEV only);
contacts/calendar pickers, maps, media session, on-device
AI, background work; hot-reload transport in a dev build;
GLES3/Vulkan renderer; IME `InputConnection`; FileProvider
binary sharing; scheduled/exact-alarm reminders;
reference-app login/DB/network/sync; AAB config splits;
per-release SBOM/privacy report; MOB §14 API spec;
performance classes; binding generator; snapshot tester;
multi-screen stack; tablet size classes.

**(b) Externally blocked:** real-device/emulator proof of
everything above (camera, GPS, mic, biometric prompt,
bluetooth radio, NFC tag, TalkBack, GPU frame rates, hot
reload on a phone, performance/energy); Play publishing
(developer account + release key); verified App Links
(domain hosting); FCM push (Firebase project); maps
provider key/terms; **all of iOS** (macOS/Xcode/Apple
account).

## Changed files

- `std/hardware_sessions.yev` — new session layer (YEV only)
- `std/device_adapters.yev` — bluetooth/NFC tables + fact bits
- `android/yev_android_logic.h` — C mirror (`yev_hs_*`)
- `android/java/com/yev/tasks/YevSessionPolicy.java` — new
  pure-Java policy mirror; `YevActivity.java` uses it
- `android/yev_android_bridge.c` — bluetooth/NFC fact probe
- `android/app/AndroidManifest.xml` — optional bluetooth/
  NFC features; permissions unchanged (least privilege)
- `android/app/yev_tasks.yev` — wave-13 host checks
- `android/tests/test_android_logic.c`,
  `android/tests/YevSessionPolicyTest.java` — mirror tests
- `scripts/check_deepen13_android.py` — verification (62)
- `docs/deepen13-android.md` — this enumeration
