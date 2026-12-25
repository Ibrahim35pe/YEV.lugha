# YEV deepen wave 11 — Android accessibility + hardware adapters

## Classification: PARTIAL (not complete in full)

This track closes the wave-10 Android **(a) closable-here**
remainders named for it — TalkBack/accessibility bridge,
safe-area + font-scale from the OS, notification
categories/actions/tap intent, warm deep links, and the
hardware adapter decision layer (sensors, secure storage,
files/share pickers, haptic patterns/settings) — as far as
is genuinely closable without a device. Measured against
both specification documents (MOB = Mobile Extensions 0.1,
MAIN = Specification Draft 0.2) plus Flutter/Kotlin parity.

The honest counter is unchanged: **0 of 31 spec chapters
and 0 engines/libraries are complete in the full sense of
the two documents**. No on-device run is claimed: no
Android device or emulator exists in this environment.
Everything below is build-verified and host-tested; device
proof is (b) throughout.

## The Java shim, and why it is truly required

Wave 10 shipped pure `NativeActivity` with `hasCode=false`.
Three platform surfaces cannot be reached from native code:

1. `AccessibilityNodeProvider` must be **subclassed** for
   TalkBack to see custom-drawn UI as a virtual view
   hierarchy. JNI can instantiate classes; it cannot create
   a subclass with overridden `createAccessibilityNodeInfo`
   / `performAction`.
2. `NativeActivity` never forwards `onNewIntent`, so warm
   deep links, notification taps and incoming shares are
   lost.
3. `onActivityResult` / `onRequestPermissionsResult` have
   no native delivery (file pickers, permission outcome).

So the embedder now includes a minimal toolchain Java shim,
`android/java/com/yev/tasks/YevActivity.java` (extends
`NativeActivity`, compiled to `classes.dex` by javac + d8
in `scripts/build_android_app.py`) — the same role
FlutterActivity plays for Dart. It contains **no app
logic**: it forwards platform events to native code and
renders the YEV semantic tree to the accessibility
framework. The app developer still writes only YEV
(MOB §3.1). `hasCode` is now `true`; the wave-10 check's
`hasCode=false` assertion is superseded by
`scripts/check_deepen11_android.py`.

Permissions are unchanged and least-privilege:
`POST_NOTIFICATIONS` + `VIBRATE` only, **no INTERNET**.
Sensors (accelerometer/light/proximity), system pickers,
share sheet and Keystore need no permission and declare
none. Sensor hardware features are declared
`required=false`.

## What was built

### Accessibility bridge (MOB §5.5, MAIN §24.3)

- YEV exports its semantic tree
  (`yev_android_a11y_tree`): one escaped line per node —
  index, parent, mui id, role (std `A11Y_ROLE_*`), label,
  value, hint, state bits (enabled/focusable/clickable/
  long-clickable/editable/password/checkable/checked/
  selected/input-focused/a11y-focused/scrollable/heading/
  required/invalid/expanded), dp bounds, live-region level,
  heading level. Presentational containers are flattened,
  as in `mui_semantic_tree_text`.
- The shim's `AccessibilityNodeProvider` turns that into
  `AccessibilityNodeInfo` objects: widget class by role,
  content description / text / hint / error, checked/
  selected/enabled/focused state, Arabic state descriptions
  (API 30+), heading (API 28+), live region, collection
  info, bounds in parent and screen (dp→px + host offset),
  parent/children, and only the actions YEV implements for
  that node's state (disabled nodes never advertise click).
- Actions round-trip into YEV (`yev_android_a11y_action`):
  click and long-click synthesize the same touch path a
  finger takes; accessibility focus, input focus, scroll
  forward/backward (nearest scrollable ancestor), and
  `ACTION_SET_TEXT` for voice control. Invalid actions
  return failure to the service instead of faking success.
  `findFocus` and `findAccessibilityNodeInfosByText` are
  implemented; content-changed events are coalesced.
- Announcements: YEV toasts/errors/shake queue through
  `mui_announce`; the adapter drains them to
  `announceForAccessibility`. Toast nodes are polite live
  regions, validation assertive.
- The pure-Java tree parser (`YevA11yTree.java`, no Android
  imports) is host-tested on the JVM.

### OS settings inputs (MOB §5.1, §5.4, §5.5)

The shim reports, on create/resume/config-change/insets:
font scale (`Configuration.fontScale`), safe-area insets
(system window insets + display cutout, edge-to-edge
surface so insets are real), and bits for high text
contrast (Settings.Secure + UiModeManager contrast API
34+), reduced motion (animator duration scale = 0), touch
exploration, accessibility enabled, colour inversion,
bold text (API 31+). YEV applies font scale and insets via
`mui_set_font_scale_milli` / `mui_set_safe_insets`, a
black/white/yellow scheme under high contrast, and longer
non-animated toasts under reduced motion. Colour inversion
is applied by the system compositor itself; it is recorded,
not emulated. Shim callbacks that race native app creation
are queued and applied at the end of `onCreate`.

### Notifications, deep links, permissions (MOB §6, §8.3)

- Two channels (reminders default importance, updates
  low), `CATEGORY_REMINDER`, private lock-screen
  visibility, generic text, tap `PendingIntent` to the
  open-tasks route, and two actions (المتبقية / المنجزة)
  with immutable pending intents. Routes are allow-listed
  in the bridge and re-validated in YEV; a forged intent
  cannot navigate elsewhere.
- Warm deep links, notification taps and incoming shared
  text arrive via `onNewIntent`; cold-start extras are
  forwarded once (rotation does not re-import). Incoming
  `ACTION_SEND` text/plain becomes a bounded, validated
  task.
- Permission flow now explains first (in-app rationale
  with the declared reason, then the OS prompt at the
  moment of need), receives the real
  `onRequestPermissionsResult`, and silently re-syncs
  grant/revocation made in system Settings on resume/focus
  (including "not asked yet" as distinct from denial).

### Hardware adapters (MOB §6, §7.2)

Pure mapping/policy logic lives in
`android/yev_android_logic.h` and is host-tested; the
bridge supplies platform facts. All adapters are opt-in
from YEV, foreground-only where relevant, and report
explicit outcomes mirroring the std engines
(`SENS_*`, `HAP_*`, `FSH_*`, `SEC_*`, plus 11 unavailable
and 20 user-cancelled).

- **Sensors** via NDK `ASensorManager` (preferred path):
  capability mask pushed to YEV, wanted-mask subscription
  from YEV, dedicated looper thread, per-type rate
  limiting, milli-unit values with std type mapping for
  all 13 std sensor types. The app subscribes only to
  accelerometer/light/proximity (no permission), shows a
  readout, and detects shake with debounce. Heart-rate /
  step-counter are permission-gated in the adapter
  (`BODY_SENSORS` / `ACTIVITY_RECOGNITION`) and refused
  with a denied status unless declared and granted — the
  tasks app does neither. Queue stops on pause/stop/
  destroy, restarts on resume if still wanted. Platform
  truth: NDK `ASensorEvent` carries no accuracy field, so
  accuracy is reported as unknown (0), not guessed.
- **Secure storage** via Android Keystore: AES-256-GCM,
  non-exportable key, unlocked-device-required from
  API 28, only ciphertext+IV in internal storage
  (`yev_secure_backup.bin`, temp-file + rename), payload
  never logged, buffers zeroized. Wired to a real use:
  encrypted backup/restore of the task state
  (نسخة سرية / استعادة سرية), with integrity, not-found,
  locked/key-invalidated and too-big outcomes.
- **Files & share** via system pickers (scoped storage,
  per-URI grants, no storage permission, no persistable
  grant taken): share sheet (`ACTION_SEND`), import
  (`ACTION_OPEN_DOCUMENT`, 256 KiB cap enforced while
  reading), export (`ACTION_CREATE_DOCUMENT`). YEV owns
  the format (`- [ ]` / `- [x]` lines, plain lines also
  accepted), validation, bounds and state; cancellation
  is a distinct outcome, not an error.
- **Haptics**: all 11 std presets compiled to
  `VibrationEffect` waveforms (legacy `vibrate(long[])`
  pre-API-26), amplitudes scaled or full-strength without
  amplitude control, suppressed by hardware absence, the
  user's haptic-feedback setting, or silent ringer mode
  (alarm category may pass silent only when opted in).
  The app selects success/selection/warning patterns per
  action instead of one fixed tick.

### Adapter contract additions

New flags: `SHARE 128`, `IMPORT_FILE 256`,
`EXPORT_FILE 512`, `SECURE_BACKUP 1024`,
`SECURE_RESTORE 2048`, `SENSORS_CHANGED 4096`.
New YEV exports: `os_settings`, `permission_state`,
`a11y_tree`, `a11y_action`, `a11y_set_text`,
`poll_announcement`, `haptic_pattern`, `share_text`,
`file_result`, `shared_text`, `secure_payload`,
`secure_restore`, `secure_result`, `sensors_wanted`,
`sensor_capabilities`, `sensor_status`, `sensor_event`.
New JNI entries: `nativeWarmIntent`,
`nativePermissionResult`, `nativeFileResult`,
`nativeOsSettings`, `nativeA11yTree`, `nativeA11yAction`,
`nativeExportText`.

## Verification (this environment)

`python3 scripts/check_deepen11_android.py` — **83 checks
passed**: YEV host logic **79/79** (40 new wave-11 checks),
C adapter logic **29/29**, Java a11y parser **17/17**,
bridge `-Wall -Wextra -Werror` clean for arm64-v8a and
x86_64, reproducible APK (two builds byte-identical) and
AAB contents, aapt2 badging (package `com.yev.tasks`,
launchable `YevActivity`, SDK 21/34, Arabic label, ABIs,
optional sensor features), exact permission set with no
INTERNET, apksigner v2+v3, ELF machine + JNI/YEV exports +
system-only imports + `ASensorManager` symbols per ABI,
dex in APK and AAB with provider classes and native
methods (dexdump), manifest/source contracts. Also
`cargo test` 78/78 and `scripts/check_mobile.py` passed.

Artifacts (gitignored `android/app/build/`, debug key):
`yev-tasks.apk` 541,546 bytes, sha256
`49d9f8dc352991f8b59f05eb945422de1da29298e4f20e089081c69b9bd07f74`;
`yev-tasks.aab` ~535.6 KB (jarsigner timestamp varies;
contents reproducible). **Not verified:** anything on a
real device or emulator — TalkBack traversal, sensor
delivery, Keystore behaviour, picker flows (b).

## Requirement status for this track's scope

| Requirement | Status |
|---|---|
| TalkBack bridge: name/role/value/state/actions/focus (MOB §5.5) | **Met** at build/logic level; device test (b) |
| Announcements, live regions, announced errors | **Met** build/logic; device (b) |
| Text scaling from OS | **Met** build/logic; device (b) |
| Contrast / reduced-motion inputs | **Met** build/logic; foreground contrast-change listener (a) |
| Safe-area insets from OS | **Met** build/logic; device (b) |
| Notification channels/categories/actions/tap intent (MOB §8.3) | **Met** build/logic; device (b) |
| Warm deep links | **Met** build/logic; device (b) |
| Permission rationale + revocation re-check (MOB §6.2) | **Met** build/logic; device (b) |
| Sensors adapter (MOB §6) | **Met** for permission-free types build/logic; accuracy unavailable in NDK (platform), body/activity sensors opt-in only, device (b) |
| Secure storage / Keystore (MOB §7.2, §10) | **Met** build/logic; pre-API-28 key usable while locked (platform), device (b) |
| Files/share pickers (MOB §6) | **Met** text import/export/share build/logic; binary/file share via FileProvider (a), device (b) |
| Haptic patterns + settings (MOB §6) | **Met** build/logic; device (b) |
| Least privilege, no INTERNET, developer writes YEV only | **Met** |

## Remaining work, classified

**(a) Closable here, not done in this track:** camera,
location, audio, video, biometric prompt, contacts/
calendar pickers, bluetooth/NFC, maps, media session,
on-device AI and background-work adapters; IME
`InputConnection` text input (in-YEV Arabic keyboard
remains the entry path); slider/progress range info in
the a11y provider; file (binary) sharing via FileProvider
and persistable URI grants; foreground contrast-change
listener; scheduled/exact-alarm reminders (needs a
permission decision); reference-app login/DB/network/sync;
AAB config splits; per-release SBOM/privacy report;
static-analyzer rules; MOB §14 API spec; performance
classes; binding generator; Studio mobile integration;
snapshot tester; multi-screen app stack; size-class
tablet variants.

**(b) Externally blocked:** real-device/emulator proof of
everything above (TalkBack, sensors, Keystore, pickers,
lifecycle, performance/energy); Play publishing (developer
account + release key); verified App Links (domain
hosting); FCM push (Firebase project); maps provider
key/terms; **all of iOS** (macOS/Xcode/Apple account).

Blocked tracks were not attempted: generic classes,
YAML/Markdown/Template, docs/examples.

## Changed files

- `android/app/yev_tasks.yev` — OS settings, a11y tree/
  actions/announcements, share/import/export, secure
  contract, sensors, haptic patterns, rationale/revocation,
  host tests (79)
- `android/yev_android_bridge.c` — sensors, Keystore,
  notifications/actions, haptics, JNI entries, flag routing
- `android/yev_android_logic.h` — pure mapping/policy logic
- `android/java/com/yev/tasks/YevActivity.java` — shim:
  a11y provider, warm intents, pickers, OS settings
- `android/java/com/yev/tasks/YevA11yTree.java` — pure
  semantic-tree parser
- `android/tests/test_android_logic.c`,
  `android/tests/YevA11yTreeTest.java` — host tests
- `android/app/AndroidManifest.xml` — shim activity,
  share intent, optional sensor features (permissions
  unchanged)
- `scripts/build_android_app.py` — javac+d8 dex in APK/AAB
- `scripts/check_deepen11_android.py` — verification (83)
- `docs/deepen11-android.md` — this enumeration
