# YEV deepen wave 12 — Android adapters + hot reload + GPU decision layers

## Classification: PARTIAL (not complete in full)

This track closes the wave-10/11 Android **(a) closable-here**
remainders named for it — camera, location, audio and
biometric adapter decision layer; hot reload decision layer;
GPU decision layer — as far as is genuinely closable without
a device. Measured against both specification documents
(MOB = Mobile Extensions 0.1, MAIN = Specification Draft 0.2)
plus Flutter/Kotlin parity.

The honest counter is unchanged: **0 of 31 spec chapters
and 0 engines/libraries are complete in the full sense of
the two documents**. No on-device run is claimed: no Android
device or emulator exists in this environment. Everything
below is build-verified and host-tested; device proof is
(b) throughout. The decision layers decide; they do not
touch hardware, render with a GPU, or reload code on a
phone — the remaining (a) work that does those things is
named below, not hidden.

The developer still writes only YEV (MOB §3.1). The only
non-YEV code is the existing toolchain embedder (C bridge +
minimal Java shim from waves 10/11); this wave adds no new
shim surface.

## Enumeration against the documents

| Requirement (source) | State after this wave |
|---|---|
| MOB §6 device capabilities + permissions: camera | Decision layer complete here: permission table, capability verdict, session machine, Camera2 error mapping, foreground capture gate, manifest planning. Hardware capture session = (a) remaining |
| MOB §6 location | Decision layer: coarse/fine/background variants, precision capped by grant, background-after-foreground sequencing, provider/permission outcome distinction. Real provider subscription = (a) |
| MOB §6 audio (record/playback) | Decision layer: RECORD_AUDIO flow, playback needs no permission, AudioRecord/Track error mapping, foreground/FGS mic gate. Real AudioRecord/Track streams = (a) |
| MOB §6 biometric | Decision layer: USE_BIOMETRIC (normal, API 28+, never USE_FINGERPRINT), BiometricPrompt error mapping, STRONG+CryptoObject binding for sensitive ops, **no raw biometric data ever reaches app code**. Real prompt + Keystore crypto binding = (a) |
| MOB §6 permission broker behaviour | Flow machine: moment-of-need only, rationale before re-request, denied-forever → Settings only, limited grant used not nagged, revocation stops active capture |
| MOB §10 privacy | Precision cap, capture foreground gate, biometric no-raw-data + binding, least-privilege manifest planning + over-declaration audit (INTERNET never justified by these adapters) |
| MOB §11 tools: hot reload | Decision layer: protocol version, dev-only gate, loopback/token auth, monotonic generations, change classification (code/assets reload; native/manifest restart; breaking schema refused), checksummed bounded state snapshot, verify window with rollback + quarantine. Transport + bundle swap on device = (a) |
| MOB §5/§11 GPU rendering, frame budget | Decision layer: capability tiers (software/GLES2/GLES3/Vulkan), strict fallback chain with failed-tier memory, frame budget/jank classes, adaptive quality with hysteresis/cooldown, per-tier texture caps, render scale. GLES/Vulkan renderer itself = (a); current renderer stays software |
| MOB §13 build/signing/distribution | APK+AAB rebuilt reproducibly (below); permission audit exact |
| MOB §17.1 reference app | «تطبيق خارجي» records bridge-probed adapter/GPU facts; opts into no adapter, declares none of their permissions |

## What was built

### Adapter decision layer

- `std/device_adapters.yev` (new, 682 lines) and the mirror
  section in `android/yev_android_logic.h` (identical codes):
  adapter/variant tables (permission, `hasSystemFeature`
  string, min SDK, runtime-vs-normal classification),
  permission-flow state machine, capability verdicts ordered
  SDK → hardware → OS-enabled → permission (absence never
  triggers a prompt), OS error mapping (Camera2 1–5,
  BiometricPrompt 1–15, AudioRecord/Track, location provider
  facts; unknown codes are ERROR, never OK), privacy gates
  (location precision cap, background-location sequencing,
  mic/camera foreground-or-FGS gate, biometric STRONG+crypto
  binding), shared session state machine (biometric prompt
  cannot pause; invalid transitions rejected, state
  unchanged), revocation-forces-stop, and manifest
  declaration planning with over-declaration audit.
- Bridge wiring (`android/yev_android_bridge.c`):
  `push_adapter_facts()` probes hardware presence
  (`PackageManager.hasSystemFeature` for camera/location/GPS/
  mic/fingerprint/face/Vulkan), current permission grants
  (`checkSelfPermission`) and GLES version
  (`ActivityManager` `reqGlEsVersion`) via JNI on create and
  resume, and hands facts (not verdicts) to YEV through the
  new `yev_android_adapter_facts` entry point. Probing starts
  nothing and requests nothing. The bridge contains no
  `BiometricPrompt`/`CameraManager`/`AudioRecord` session —
  asserted by the check.
- Manifest: camera/location/GPS/microphone/fingerprint/face
  features declared `required=false` (installs everywhere,
  capability reported honestly). **No new permissions**: the
  app opts into no adapter, so it declares none of CAMERA /
  ACCESS_COARSE_LOCATION / ACCESS_FINE_LOCATION /
  ACCESS_BACKGROUND_LOCATION / RECORD_AUDIO / USE_BIOMETRIC,
  and still no INTERNET. An app that opts in declares exactly
  `adp_manifest_permissions(...)` for its adapters.

### Hot reload decision layer

- `std/hot_reload.yev` (new, 381 lines) + `yev_hr_*` mirror:
  protocol v1 negotiation, release-build refusal (checked
  first), loopback-or-token authentication, monotonic
  generations (replay = stale), change classification
  (code/assets/state-schema reload; native-bridge/ABI and
  manifest/permission changes are restart-required, never
  faked), schema compatibility (same/additive restore;
  newer snapshot into older code refused), versioned bounded
  (1 MiB) FNV-checksummed state snapshot validated
  whole-or-nothing, verify window (10 s): crash or unproven
  health rolls back to last-good and quarantines the bad
  generation; a fixed higher generation then applies.
- Bridge gate: `YEV_HOT_RELOAD_DEV` (default off) is the only
  reload entry in the embedder, and it is decision-only. The
  shipped release library contains no hot-reload symbol or
  string — asserted by the check on both ABIs. Hot reload
  must never become a code-delivery channel in a store build.

### GPU decision layer

- `std/gpu.yev` (new, 328 lines) + `yev_gpu_*` mirror: tiers
  software/GLES2/GLES3/Vulkan from facts (Vulkan needs API
  ≥1.1 and ≥2 GiB RAM; the bridge probe alone never claims
  the Vulkan tier without a RAM fact), strict fallback chain
  with per-session failed-tier memory (software terminal),
  frame budget (µs, clamped refresh), jank classes
  (in-budget/over/dropped/severe), integer EMA frame time,
  adaptive quality (down fast on over-budget EMA/thermal/
  battery-saver, up slow after 240-frame cooldown and EMA
  under 60% of budget), per-tier texture caps and render
  scale. No fps claim is made for any device.

## Verification (numbers)

`python3 scripts/check_deepen12_android.py` — **58 checks
passed**:

- YEV decision units on host: **93 checks** (adapters, hot
  reload incl. rollback/quarantine, GPU incl. fallback chain)
- YEV app host logic: **81 checks** (incl. adapter-facts
  recording; no adapter permission bit implied)
- C decision logic host test: **59 checks** (`-Werror` clean)
- Bridge `-Wall -Wextra -Werror` clean for arm64-v8a and
  x86_64, with and without `-DYEV_HOT_RELOAD_DEV`
- APK built twice **byte-identical**: 545,642 bytes,
  sha256 `668e6ac62f32f36c3ae3f1c48e610524c86936eb72fa8ce8683c09d14a670a33`;
  AAB contents reproducible (541,456 bytes; zip timestamps
  vary, contents identical), v2+v3 signing verified
- Permission audit exact: `POST_NOTIFICATIONS` + `VIBRATE`
  only; no INTERNET/CAMERA/LOCATION/RECORD_AUDIO/
  USE_BIOMETRIC/USE_FINGERPRINT; optional features present
- Both ABI libs export `_YEVyev__android__adapter__facts`,
  import only system libs, contain no hot-reload symbol/string

Regressions, all passing: `check_deepen11_android.py`
(83 checks), `check_deepen10_android.py` (36),
`check_mobile.py`, `cargo test` (**78 passed**).

## Remaining work, classified

**(a) Closable here, not done in this track:** real hardware
sessions behind the decision layer — Camera2 capture/preview,
LocationManager/fused subscription, AudioRecord/AudioTrack
streams, BiometricPrompt + Keystore CryptoObject binding,
video, contacts/calendar pickers, bluetooth/NFC, maps, media
session, on-device AI, background work; hot-reload transport
(loopback socket, pairing, bundle swap, Studio integration)
in a dev build; GLES3/Vulkan renderer plugging into the GPU
decision layer + 60 fps animation proof on host timings;
IME `InputConnection`; slider/progress a11y range info;
FileProvider binary sharing + persistable URI grants;
scheduled/exact-alarm reminders (permission decision);
reference-app login/DB/network/sync; AAB config splits;
per-release SBOM/privacy report; static-analyzer rules;
MOB §14 API spec; performance classes; binding generator;
snapshot tester; multi-screen stack; tablet size classes.

**(b) Externally blocked:** real-device/emulator proof of
everything above (camera, GPS, mic, biometric prompt,
TalkBack, GPU frame rates, hot reload on a phone,
performance/energy); Play publishing (developer account +
release key); verified App Links (domain hosting); FCM push
(Firebase project); maps provider key/terms; **all of iOS**
(macOS/Xcode/Apple account).

Blocked tracks were not attempted: generic classes,
YAML/Markdown/Template, docs/examples.

## Changed files

- `std/device_adapters.yev`, `std/hot_reload.yev`,
  `std/gpu.yev` — new decision units (YEV only)
- `android/yev_android_logic.h` — C mirror of the three
  decision layers (host-tested)
- `android/yev_android_bridge.c` — capability probe +
  adapter-facts push, dev-only hot-reload gate
- `android/app/yev_tasks.yev` — adapter-facts entry point +
  host checks
- `android/app/AndroidManifest.xml` — optional adapter
  features; permissions unchanged (least privilege)
- `android/tests/test_android_logic.c` — wave-12 C checks
- `scripts/check_deepen12_android.py` — verification (58)
- `docs/deepen12-android.md` — this enumeration
