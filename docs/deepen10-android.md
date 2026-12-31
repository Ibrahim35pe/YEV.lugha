# YEV deepen wave 10 — Android track

## Classification: PARTIAL (not complete in full)

Measured against **every** Android/mobile requirement in both
specification documents — `YEV_Mobile_Extensions_Specification_0_1_AR.pdf`
(32 pp, cited as MOB §n) and `YEV_Specification_Draft_0_2_AR.pdf`
(cited as MAIN §n) — plus competitor parity (Flutter/Kotlin
build-level deliverables). This is not a self-declared subset:
the full enumeration is below, with each requirement marked
**met / partial / unmet**, and every unmet item classified as

- **(a) closable here** — implementable in this environment,
  not yet done; or
- **(b) externally blocked** — needs a real device, a store
  account, or macOS/Xcode.

The honest counter is unchanged: **0 of 31 spec chapters and
0 engines/libraries are complete in the full sense of the two
documents** (`docs/SPEC_COVERAGE.md`). No on-device run is
claimed: no Android device or emulator exists in this
environment, and Ibrahim's phone verdict on earlier APKs is
still pending.

## What was built this wave

A real app, not hello-world: **YEV Tasks «تطبيق خارجي»**, an Arabic
RTL task manager written only in YEV
(`android/app/yev_tasks.yev`), adapted to Android by a
toolchain-internal C embedder (`android/yev_android_bridge.c`,
the same role Flutter's engine shell plays for Dart; the app
developer writes no Kotlin/Java — MOB §3.1).

- Declarative UI from `std/mobile_ui.yev`: AppBar, summary,
  Input + add Button, TabBar (الكل/المتبقية/المنجزة),
  Checkbox task rows in a Scroll, EmptyState, dark-mode
  Switch, permission Button, Toast, accessibility
  announcements + semantic tree.
- App model, lifecycle engine, permission broker and
  deep-link router from `std/mobile.yev`, all actually wired:
  lifecycle events save state before backgrounding; the
  notifications permission is declared with a reason and
  requested only at the moment of need; denial disables only
  reminders; deep links `yevtasks://app/tasks[/open|/done]`
  are validated against declared routes.
- Durable state in internal storage: versioned,
  length-prefixed, checksummed format; survives process
  death/restart (host-verified), corrupt state is detected
  and recovered to defaults instead of crashing.
- Arabic entry without IME: NativeActivity has no
  `InputConnection`, so IME commit text cannot reach native
  code. The app ships an in-YEV Arabic on-screen keyboard
  (32 letters + space/backspace-by-code-point/done),
  host-tested. Hardware keycodes are mapped by the adapter.
- Adapter (`yev_android_bridge.c`, `-Wall -Wextra -Werror`
  clean): full `ANativeActivityCallbacks` filled **in place**
  (the old asm bridge replaced `activity->callbacks`, which
  the NDK header forbids — fixed in both bridges), input
  queue on a looper thread, window rendering (YEV frame →
  RGBA_8888/RGB_565 blit, frame size capped), density /
  locale-RTL / night-mode from `AConfiguration`, soft-input
  show/hide, real runtime-permission prompt via JNI
  `requestPermissions` with the outcome read back via
  `checkSelfPermission` on focus return (NativeActivity
  delivers no result callback — platform truth, surfaced to
  YEV explicitly), local notification with channel via JNI,
  haptic tick via JNI, cold-start deep link from the intent.
- Packaging (`scripts/build_android_app.py`): signed
  **APK and AAB**, ABIs **arm64-v8a + x86_64** (emulator),
  adaptive icon + pre-API-26 fallback, Arabic/English labels,
  `supportsRtl`, least-privilege permissions
  (POST_NOTIFICATIONS + VIBRATE only, no INTERNET),
  `hasCode=false`, minSdk 21 / targetSdk 34, **reproducible**
  (two builds byte-identical APK; AAB contents identical,
  jarsigner timestamp aside), bundletool `validate` passes.

Artifacts (in this tree, not published):
`android/app/build/yev-tasks.apk` (475,953 bytes,
sha256 `27f008565df5b2913626f4370dd36ba9b189e629098512739f74d1499ac005c5`)
and `android/app/build/yev-tasks.aab` (~469 KB; jarsigner timestamp varies).
Signed with the stable debug key; a release key is the
developer's own (`--keystore`).

### Adapter contract (MOB §3, §14)

YEV exports `yev_android_create/resize/lifecycle/touch/key/
text/permission_result/deep_link/frame/state_info/save`.
Inputs are Int codes + one String (state path / URI / IME
text); output is Int flag bits (redraw, show/hide keyboard,
request permission, saved, notify, haptic) and one
`List<Int>` RGB frame. The app handle is opaque to the
adapter. All YEV calls are serialised by one mutex.

## Verification (this environment)

`python3 scripts/check_deepen10_android.py` — **36 checks
passed**: host app logic **39/39** through the exact adapter
entry points (add/toggle/tab/dark/permission grant+denial/
deep link valid+rejected/pause-save/restart-restore/corrupt
recovery/rotation-draft/Arabic keyboard/frame pixels/
semantics), reproducible APK sha256 across two builds, aapt2
badging (package `com.yev.tasks`, v1.0.0, SDK 21/34, Arabic
label تطبيق خارجي, icon, ABIs), exact permission set, apksigner
v2+v3 verified, ELF machine + exported symbols + system-only
imports per ABI, AAB structure, AArch64 asm exports.
Also: `cargo test` 78/78, `scripts/check_m6.py` passed,
`scripts/check_mobile.py` passed. **Not verified:** anything
on a real device or emulator (b).

## Full requirement enumeration

### MOB §1–§2 — scope and principles

| Requirement | Status |
|---|---|
| Real usable app, not a prototype (§1.1) | Partial — real tasks app built+signed; device use unverified (b) |
| Android APK for install/test + AAB for bundle channels (§1.2) | **Met** (build level) |
| Signing/key management, target SDK requirements (§1.2) | Partial — stable debug key + `--keystore`; release key/Play signing (b: developer account) |
| iOS archive/IPA (§1.2) | Unmet (b: macOS/Xcode/account) |
| Tablet adaptive layouts (§1.2) | Partial — dp layout + resize/rotation logic host-tested; no tablet device proof (b); size-class UI variants (a) |
| Full multi-screen app, navigation, data state (§1.3) | Partial — one screen + tabs + deep links; multi-screen stack in app (a) |
| Camera/mic/photos/files/location/sensors/nearby (§1.3) | Unmet adapters — see §6 (a, device proof b) |
| Local storage/DB/network/sync/notifications (§1.3) | Partial — local persistence + local notification; DB/network/sync in app (a) |
| Security/privacy/consent/permissions (§1.3) | Partial — broker + least privilege + no cleartext; MASVS report (a) |
| Unit/UI/device/emulator tests, perf analysis (§1.3) | Partial — host unit/UI-logic tests; device/emulator/perf (b) |
| Install/distribution files + version management (§1.3) | Partial — APK/AAB + version flags; store release management (b) |
| One source, platform config only (§2) | Partial — one YEV source for Android; iOS from same source (b) |
| Native integration via documented adapters, real-device integration tests (§2) | Partial — adapter documented; device tests (b) |
| Platform differences shown, not faked (§2) | **Met** in this track (permission/IME/deep-link limits explicit) |
| Least privilege, explicit consent, secure storage, no embedded secrets (§2) | Partial — first two met; secure storage adapter (a) |
| No heavy work on UI thread, cancellation/timeouts (§2) | Partial — render/input thread + mutex; frame cap; async app work (a) |
| Every engine testable with substitutes (§2) | Partial — logic engines host-tested; adapter substitutes (a) |
| Minimal data, documented reasons (§2) | **Met** for this app (offline, 2 permissions with reasons) |
| Availability grades P0/P1/P2 + per-feature platform support (§2.1) | Partial — graded in this doc; per-feature matrix in tooling (a) |

### MOB §3 — architecture

| Requirement | Status |
|---|---|
| App Model / Frontend / Mobile IR / Optimizer / Native Backend / Platform Adapter / Runtime / Packaging layers | Partial — AppModel, frontend, AArch64+x86_64 backends, Android adapter, packaging exist; a distinct stable Mobile IR and platform-specialising optimizer are not separate artifacts (a) |
| ARM64 primary, emulators as needed | **Met** at build level (arm64-v8a + x86_64) |
| Developer writes only YEV; no Kotlin/Java/Swift required (§3.1) | **Met** for Android app development |
| High-level UI, native-or-custom rendering choice, mixed modes without confusing semantics (§3.2) | Partial — custom-rendered retained tree with semantic tree; native-widget mode and mixed mode (a) |

### MOB §4 — language and compile-time analysis

| Requirement | Status |
|---|---|
| Nullable/Result/Capability/Platform-Conditional/Generics/Resource-Aware/Data-Validation types (§4.1) | Partial — Option/Result/generics/contracts exist in the language; capability & platform-conditional & resource-aware types as such (a). Generic classes are blocked pending Ibrahim's confirmation — not worked around |
| Macros/annotations/compile-time constants, bounded, no network/secrets at compile time (§4.2) | Partial — macros/annotations exist; resource bounds proof (a) |
| Static analyzer: permission use without check, UI update from wrong context, resource leak, ignored error, cleartext, unavailable API (§4.3) | Partial — `yevc mobile check` covers permission-reason/cleartext/secret/sensitive-notification; the rest (a) |
| Contracts & bounded verification, unproven parts shown (§4.4) | Partial — contracts exist; mobile-specific verification report (a) |
| Bounded reflection, disableable in production (§4.5) | Partial — reflection exists; production stripping switch (a) |
| Versioned serialization schemas, size/depth limits, untrusted-data safety (§4.5) | Partial — app state format is versioned/checksummed/bounded; general schema system (a). YAML/Markdown/Template tracks blocked pending confirmation |
| Unicode normalisation/comparison/direction, RTL, Arabic shaping, emoji (§4.5) | Partial — RTL layout + Arabic text storage/keyboard; shaping is geometric, not typographic; full bidi/emoji (a) |
| Localization: plurals/gender, time/number/currency formats (§4.5) | Partial — ar/en labels; format engines exist in std, not wired into app (a) |

### MOB §5 — UI engines

| Requirement | Status |
|---|---|
| All component groups: basic/layout/composite/input/content/theming (§5.1) | **Met** as logic+rendering in `std/mobile_ui.yev` (host-tested); on-device rendering unverified (b) |
| Adaptive layout: sizes, densities, orientation, keyboard, safe areas, dynamic type, system settings (§5.1) | Partial — density/orientation/RTL/night wired from `AConfiguration`; safe-area insets and font-scale from the OS not yet fed by the adapter (a); keyboard inset with real IME (a/b) |
| State engine: local/shared/derived, unidirectional flow, no needless updates (§5.2) | Partial — `std/state.yev` logic; app rebuilds tree per change (a: diffing) |
| Navigation: hierarchical/tab/stack/multi-step, typed params/results, deep/universal/app links, back/gestures/history, state restore (§5.3) | Partial — tabs + validated deep links + persisted tab; stack/params/back-gesture/history in app+adapter (a); verified App Links need a domain + assetlinks hosting (b) |
| Animation/graphics, GPU when needed, reduced-motion, power/thermal limits, quality degradation (§5.4) | Partial — 2D canvas rendering, frame cap; GPU path, transitions, reduced-motion from OS (a) |
| Accessibility: name/role/value/state per element, screen reader, voice control, switch, text scaling, contrast, focus order, custom labels, announced errors; semantic-tree tests (§5.5) | Partial — semantic tree + announcements + focus order in logic, host-tested; **no TalkBack bridge**: custom-drawn UI is invisible to Android accessibility services until an `AccessibilityNodeProvider` JNI bridge exists (a); device a11y test (b) |

### MOB §6 — device capability engines

Logic/state engines exist in `std/` for all of these
(host-tested in earlier waves). **Android adapters** are the
gap. Each adapter is (a) closable here via JNI/NDK, with
device proof (b).

| Engine | Adapter status |
|---|---|
| Camera (discover/preview/capture/video/flash/lens/quality, session+lifecycle) | Unmet (a/b) |
| Media & Photo (picker, thumbnails, metadata, share) | Unmet (a/b) |
| Audio (record/play, volume, sessions, routing, interruptions) | Unmet (a/b) |
| Video (play/stream, subtitles, quality, processing, HW codec) | Unmet (a/b) |
| Location (current/updates/accuracy, fg/bg permissions, geofence) | Unmet (a/b) |
| Maps (display/markers/routes/pick; external provider terms) | Unmet (a; provider key/terms b) |
| Sensors (accel/gyro/orientation/proximity/light) | Unmet (a/b) — NDK `ASensorManager` is the path |
| Bluetooth/NFC (discover/connect/exchange, NFC read/write) | Unmet (a/b) |
| Biometric (OS prompt, secure fallback, no raw data) | Unmet adapter (a/b); logic engine met earlier |
| Contacts & Calendar (limited picker preferred) | Unmet (a/b) |
| Files & Share (system pickers, scoped access) | Unmet (a/b) |
| Haptics (patterns, user settings/hardware) | Partial — single tick via JNI; patterns/settings (a) |
| Permission Broker: reason+manifest+state+timing review, 7 states (§6.1) | **Met** for notifications end-to-end at build/logic level; other permissions once their adapters exist (a) |
| Ask at moment of need, explain first, denial ≠ fatal, audit (§6.2) | **Met** in app logic + adapter prompt; rationale UI before prompt (a) |

### MOB §7 — data, network, offline

| Requirement | Status |
|---|---|
| Local DB: transactions, migrations, indexes, relations, parameterised queries, size monitoring, encryption/backup/retention policy (§7.1) | Partial — SQLite engines in std; app uses a state file, not the DB; Android-side DB wiring + policy (a) |
| Secure storage: settings/files/secrets split, OS keystore, no secrets in logs/config (§7.2) | Unmet adapter (a: Android Keystore via JNI); app stores no secrets |
| Network: HTTP/HTTPS streaming, WebSocket, cancellation, TLS+cert verification default, timeouts/retry/backoff/jitter, connectivity as hint, resumable upload/download, data-usage/metered preference (§7.3) | Partial — engines in std; Android connectivity/metered signals + app wiring (a); app is offline by design |
| Offline-first sync: local queue, resumable, per-model conflict policy, no global latest-wins (§7.4) | Partial — logic engine met; Android background sync adapter (a/b) |
| Typed APIs `Network.request`, `Database.transaction`, `Sync.enqueue/observeStatus`, `SecureStore.get/set` (§7 table) | Partial — equivalents in std under `mob_*`/engine names; exact API surface (a) |

### MOB §8 — lifecycle, background, notifications

| Requirement | Status |
|---|---|
| Lifecycle contract per state incl. memory pressure, termination, permission change (§8.1) | Partial — launch/active/inactive/background/low-memory/terminate wired + save-on-pause; permission-change re-evaluation on resume (a); device lifecycle proof (b) |
| Background scheduler: declared task types, platform model, no free-running promise (§8.2) | Partial — logic + `none-best-effort` honesty; WorkManager/JobScheduler adapter (a, needs Java-side worker class or JobService via JNI — design decision), device proof (b) |
| Push: registration after consent, token management (§8.3) | Unmet (a for local; b for FCM project/account) |
| Notification channels/categories/priorities/actions (§8.3) | Partial — channel + local notification; categories/actions (a) |
| Open-from-notification/deep-link with parameter validation (§8.3) | Partial — cold-start deep link validated; warm-start `onNewIntent` not delivered to NativeActivity (a: needs a Java activity shim or singleTop workaround); notification tap intent (a) |
| No sensitive data on lock screen (§8.3) | **Met** for this app (generic text; redaction engine in std) |

### MOB §9 — on-device AI and media

| Requirement | Status |
|---|---|
| On-device AI: CPU/GPU/NPU discovery, model integrity/version/size, memory/thermal/power measurement, degrade/stop, no silent exfiltration (§9.1) | Unmet adapter (a/b); logic in std |
| Image/document processing: crop/resize/compress/metadata/OCR, metadata/face protection (§9.2) | Partial — JPEG decode etc. in std; Android pipeline (a) |
| Media session: interruptions, headphones, output switching, lock-screen controls, call pause/resume (§9.3) | Unmet adapter (a/b); logic engine met earlier |

### MOB §10 — security, privacy, trust

| Requirement | Status |
|---|---|
| No home-grown crypto; standard algorithms, safe APIs (§10.1) | **Met** in this track (none introduced) |
| Storage encryption + OS keystore; no raw passwords | Unmet adapter (a); app stores no secrets |
| Passkeys/system auth where available, session management | Unmet (a/b) |
| TLS + certificate verification, never disabled in production | Partial — std TLS verifies; app has no network |
| Validate intents/deep links/incoming files/inputs | Partial — deep links validated; incoming files (a) |
| Privacy: data inventory, minimisation, SDK review (§10.2) | Partial — `yevc mobile privacy` report exists; per-build inventory for this app (a) |
| Log minimisation, errors leak no secrets | Partial — adapter logs state counts only; redaction in std |
| Supply chain: signed packages, pinned deps, SBOM, vuln/license scan, verifiable build record, obfuscation ≠ security (§10.3) | Partial — signed APK/AAB, reproducible build, SBOM tooling exists; per-release SBOM+scan attached to artifacts (a) |
| OWASP MASVS as reference; no compliance claim without a real test report (§10.4) | **Met** as honesty rule — no claim made; report itself (a/b) |

### MOB §11 — tools and testing

| Requirement | Status |
|---|---|
| Studio Mobile, Formatter, Linter, LSP, Debugger, Profiler, Memory Inspector, UI Test Engine, Device Farm, Snapshot Tester, Fuzzer, Crash Diagnostics, Documentation Engine | Partial — formatter/linter/LSP/debugger/profile/bench/fuzz exist from earlier waves; mobile-specific Studio/preview, device farm, snapshot tester, crash diagnostics (a; device farm b) |
| Mandatory test types: unit/integration/UI/lifecycle/device/performance/security/localization (§11.1) | Partial — unit/UI-logic/lifecycle/localization host tests met for this app; integration with real adapters (a), device/performance (b) |
| Diagnostics: levels, redaction, trace ids, local export; remote reporting opt-in only (§11.2) | Partial — redaction engine + logcat; levels/trace/export (a) |

### MOB §12 — packages and plugins

| Requirement | Status |
|---|---|
| Package classification + mandatory manifest (identity, semver, platform matrix, permissions, privacy, deps, integrity, build metadata, license/support) (§12.1) | Partial — package manager + `[mobile]` declarations exist; full manifest enforcement (a) |
| Plugin framework: least privilege, declared interfaces, host isolation choice, no arbitrary network code (§12.2) | Partial — plugin logic in std; Android isolation enforcement (a) |
| Compatibility: ABI/API rules, lockfile, migration tool, deprecation policy, pinned toolchain build (§12.3) | Partial — lockfile/semver exist; migration tool + toolchain pinning for Android builds (a) |

### MOB §13 — build, signing, distribution

| Requirement | Status |
|---|---|
| Android: APK + AAB, application ID, OS versions, icons/resources, manifest, signing, resource splitting (§13.1) | Partial — all met except resource splitting/config splits in AAB (a: bundletool config) and Play delivery proof (b) |
| iOS build target (§13.2) | Unmet (b) |
| No bypassing Apple/Google requirements (§13.3) | **Met** |
| Release manager: versions/channels, pre-delivery checks, release notes/changelog/SBOM, build records+hashes, per-platform readiness report (§13.4) | Partial — version flags, hashes printed, readiness report exists in `yevc mobile release`; channels/notes/SBOM per release (a) |

### MOB §14 — proposed APIs

Design names only, signatures to be frozen in a separate API
spec before implementation — by the document's own terms this
section is **not yet implementable as written** (a: write the
API spec). Equivalents exist: `App.lifecycle/saveState` →
lifecycle engine + app save; `Permissions.request` → broker;
`Device.capabilities` → capability registry;
`Notifications.requestAuthorization` → broker + adapter;
`Background.schedule`, `Database.open`, `Network.request`,
`Sync.enqueue`, `Accessibility.describe`, `Haptics.perform`
(partial), `AI.loadModel`, `Diagnostics.capture`,
`Camera.open`, `MediaPicker.select`, `Location.current`,
`Sensors.subscribe`, `Biometric.authenticate` — logic-level
equivalents in std, adapters per §6 status above.

### MOB §15 — quality and performance

| Requirement | Status |
|---|---|
| Device performance classes with declared memory/graphics/task limits | Unmet (a: define classes; b: measure on devices) |
| Cold/warm start, frame budget, memory, energy, network, thermal, accessibility, stability criteria | Unmet as measurements (b: reference devices); frame-size cap + thread split are the current mitigations |
| Resource budgets with warnings, no silent data loss (§15.1) | Partial — task/frame/state bounds enforced with user-visible refusal; tooling warnings (a) |

### MOB §16 — phases

M0 (app model/IR/UI/state/navigation/lifecycle/adapter/
permissions; exit: multi-screen app on Android **and iOS**) —
partial, iOS (b), multi-screen (a). M1 (network/DB/secure
storage/camera/media/notifications/files; exit: real
integration + permission tests) — partial. M2 (debugger/test/
profiler/analyzer/package verification/privacy; exit: test
matrix + security report) — partial. M3 (audio/video/location/
maps/sensors/bluetooth/NFC/haptics/offline sync) — logic only.
M4 (on-device AI/document/advanced animation/meta/contracts)
— partial. M5 (release manager/signing/store readiness/
migration/reproducible builds; exit: signed deliverable
packages per both platforms) — Android half met at build
level, iOS (b), store readiness (b).

### MOB §17 — acceptance

| Criterion | Status |
|---|---|
| Success/failure/cancel/unavailable documented per device API | Partial — broker/lifecycle/deep-link yes; other APIs with their adapters (a) |
| Test on Android and iOS where both claimed | Unmet (b) — neither device-tested; iOS unbuilt |
| Platform differences shown to developer | **Met** in docs/tooling honesty |
| UI testable without pixels only | **Met** (semantic tree + logic tests) |
| No unnecessary permissions; denial + revocation tested | Partial — denial tested on host; revocation on device (b), revocation handling on resume (a) |
| State saved across process death/restart | **Met** at logic level (host restart test); device proof (b) |
| Privacy/components/dependencies report per production build | Partial (a) |
| Signed outputs via official platform tools | **Met** (apksigner/bundletool/jarsigner) |
| Minimum OS/device limits documented | **Met** (minSdk 21, arm64/x86_64, this doc) |
| Performance/energy tests on reference devices | Unmet (b) |
| Reference app §17.1: login, navigation, data form, local DB, network, photo/camera, notification, secure storage, sync, accessibility, permission-denial, offline, restart; same source both platforms | Partial — navigation (tabs/deep links), data form, local persistence, notification, accessibility semantics, denial, offline-by-design, restart met; login/DB/network/camera/secure storage/sync (a), iOS build (b) |

### MOB §18 — open decisions

Native/custom/hybrid UI choice, SDK support policy,
background model, permission degradation policy, media/AI
resource limits, package trust policy, reference-device
matrix, developer-independence guarantee — still open
decisions for Ibrahim; this wave implements custom-rendered
UI + documented degradation and records the rest here rather
than deciding silently. Appendix B (what must not be
claimed) is honoured throughout this document.

### MAIN document — Android/mobile requirements

| Requirement | Status |
|---|---|
| Android+iOS first, then desktop/web (MAIN §1/§2) | Partial — Android build path real; iOS (b) |
| UI framework + platform integration respecting Android/iOS lifecycle, signing, publishing (MAIN §2) | Partial — lifecycle/signing met at build level; publishing (b) |
| AOT default; no forced JIT on iOS (MAIN §3) | **Met** (AOT native libs) |
| C ABI: call C libraries, export stable-ABI functions, explicit compat types, ownership/memory verification, no unstable internals across ABI (MAIN §21.1) | Partial — adapter contract is narrow and documented, but it passes YEV String/List layouts (ABI 0 internals) to toolchain-internal code; a public stable C ABI surface (a) |
| Android: native linking, components, ABI config, signing, resources; bridge to SDK/JVM when needed; NDK/JNI interfaces; platform layer for lifecycle/notifications/permissions/UI (MAIN §21.2) | Partial — all present for lifecycle/notifications/permissions/UI/haptics/deep links; general JVM bridge/bindings generation (a) |
| Apple platforms via Xcode/certs/provisioning/App Store (MAIN §21.3) | Unmet (b) |
| C++/ObjC/Swift/Kotlin/Java interop layers, generated bindings where possible, recorded compat type/source/ABI/memory requirements (MAIN §21.4) | Partial — JNI calls hand-written in adapter; binding generator (a) |
| Studio: signing/build management for Android+iOS (MAIN §22.2) | Partial — CLI build script; Studio integration (a) |
| Tests: unit/integration/UI/snapshot/property/fuzz/ABI-compat/sanitizer/reproducible-build/energy-thermal-performance on real devices (MAIN §23.1) | Partial — unit/UI-logic/reproducible met here; sanitizer run for adapter (a), device perf/energy (b) |
| Accessibility in UI: semantics/roles/focus, screen readers, zoom, contrast, reduced motion, automated a11y tests as platform allows (MAIN §24.3) | Partial — logic met; TalkBack bridge (a), device test (b) |
| Localization: multilingual, RTL, fallback fonts, numerals, currencies, dates, plurals, flexible layout (MAIN §24.4) | Partial — RTL + ar/en; typographic Arabic shaping/fallback fonts (a) |
| Android outputs: APK+AAB+native libs per ABI; SDK/NDK, system bridge, manifest, signing, device testing (MAIN §25) | Partial — all except device testing (b) |
| Android build: compile YEV, link native, resources, manifest, merge components, choose ABI, sign; docs state native vs YEV-rendered vs mixed UI (MAIN §25.1) | **Met** — UI is YEV-rendered (custom), stated here and in code |
| iOS outputs via Apple tools (MAIN §25.2) | Unmet (b) |
| M6 milestone: Android native bridge + UI basics + APK/AAB (MAIN §27) | Partial — bridge/UI/APK/AAB exceed "basics" at build level; device proof (b) |
| ARM64 first for phones, x86-64 for dev tools (MAIN §28) | **Met** (arm64-v8a device + x86_64 emulator/dev) |
| High-level YEV alternatives for common phone capabilities: lifecycle, camera, notifications, storage (MAIN §31.9) | Partial — lifecycle/notifications/storage wired; camera (a) |
| Android/Apple integration without losing independence; native files per ABI in a signed package; iOS output linkable in Xcode flow (MAIN §31.10) | Partial — Android met at build level; iOS (b) |

### Competitor parity (Flutter/Kotlin, build level)

Met: single-source app, declarative UI, hot state restore,
runtime permission prompt, local notifications, haptics,
deep links, adaptive icon, ar/en localisation, RTL, dark
mode from system, signed APK+AAB, multi-ABI, reproducible
build, min/target SDK. Not met: hot reload (a), TalkBack/
accessibility bridge (a), IME text input (a: needs Java shim
activity — in-YEV keyboard is the current path), GPU
rendering/60fps animation (a), plugin ecosystem (a),
Play publishing (b), device/emulator testing (b).

## Remaining work, classified

**(a) Closable here, not yet done** (next Android work, in
dependency order): TalkBack accessibility bridge; safe-area
+ font-scale from OS; permission rationale UI + revocation
re-check on resume; notification tap intent + actions;
warm-start deep links (Java shim decision); device adapters
— sensors (NDK), location, camera, photo picker, files/share,
audio, video, biometric prompt, contacts/calendar pickers,
bluetooth/NFC, secure storage (Keystore), background work
(JobScheduler design); reference-app completion (login, DB,
network, sync); AAB config splits; per-release SBOM/privacy
report; static-analyzer rules; API spec for MOB §14;
performance classes definition; binding generator; Studio
mobile integration; snapshot tester.

**(b) Externally blocked:** real-device run and lifecycle/
permission/a11y/performance/energy proof (needs Ibrahim's
phone or an emulator image — none here); Play publishing
(developer account + release key); verified App Links
(domain hosting); FCM push (Firebase project); maps provider
key/terms; **all of iOS** (macOS/Xcode/Apple account).

## Changed files

- `android/app/yev_tasks.yev` — the YEV app + host self-test
- `android/app/AndroidManifest.xml`, `android/app/res/**` —
  manifest, ar/en strings, adaptive icon
- `android/app/build/yev-tasks.apk`, `yev-tasks.aab` —
  signed artifacts (debug key)
- `android/yev_android_bridge.c` — Android platform adapter
- `android/yev_android_bridge.s` — callbacks-in-place fix
- `scripts/build_android_app.py` — reproducible APK+AAB build
- `scripts/check_deepen10_android.py` — verification (36 checks)
- `docs/deepen10-android.md` — this enumeration
