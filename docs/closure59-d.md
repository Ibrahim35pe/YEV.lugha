# Closure 59-d — runtime/Android quality, round 11

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevLauncher`, `YevA11yTree`, both providers,
`YevHardwareSessions`, `YevSessionPolicy`), the three
runtimes' exported surface, `src/mobile_tools.rs` template
generation, and the three apps' OS-settings handling at
1c9a21e, beyond closure48–58-d. Each candidate verified in
code (and, where possible, on the host) before fixing.
Additions only; no app built or sent; تطبيق خارجي phone path
gains only these fixes through the shared bridge/shim
sources, whose generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform. No `src/` compiler file other than
`src/mobile_tools.rs` and no `std/` file was edited; the
app sources (`android/app/yev_tasks.yev`,
`apps/*/src/main.yev`) changed only for the
apply-on-change handling closure58-d named.

Check: `python3 scripts/check_closure59_d.py`
(0 failures; host logic test 122/122, Java host tests
19/19 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources with a night theme variant).

## Fixed

### System dark/RTL change while running (closure58-d remainder)
- Dark and RTL were seeded only at create
  (`read_configuration` in the bridge; `g.night` was
  write-only afterwards), and the manifest
  `configChanges` includes `uiMode|locale|layoutDirection`,
  so flipping the system theme or language while the app
  ran was delivered without recreation and then dropped:
  the canvas kept the create-time theme/direction until
  process restart.
- New OS-settings bits `OS_SYSTEM_DARK=64` /
  `OS_SYSTEM_RTL=128` (shim, logic header mirror
  `YEV_OS_*`, each app's `YEV_OS_*`) ride the existing
  OS-settings push. `pushOsSettings` is forced fresh on
  `onConfigurationChanged` and `onResume`, so a change
  made in system Settings while paused also lands; the
  tuple dedup includes the bits, so a changed value is
  never swallowed as an unchanged push. The dark bit is
  the same night fact the bridge seeds at create
  (`uiMode` night == YES; undefined reads as not-dark on
  both sides), so the first push is never a spurious
  change. RTL is the platform's own
  `Configuration.getLayoutDirection()` truth.
- Each app (تطبيق خارجي / تطبيق خارجي / تطبيق خارجي) and the default
  template contract in `mobile_tools.rs` now track the
  last system values (`system_dark` / `system_rtl`,
  seeded from the create arguments) and apply a value
  only when it actually changes
  (`yev_os_system_change` in the logic header is the
  host-tested pure mirror). A routine insets push
  therefore never overrides the user's own dark toggle
  or a persisted choice that differs from the system;
  a genuine system flip is followed both ways, after
  which the manual toggle works as before. The
  `os_bits` mask widened from 63 to 255.
- Host proof in each app's own self-test (created
  light+RTL, dark toggled manually): routine push
  keeps manual dark, system dark off/on followed,
  system RTL off/on followed — tasks 96/96, external-app
  77/77, external-app 74/74 via `yevc run`.

### Theme resources
- The generated manifest theme was the fixed dark
  `@android:style/Theme.Material.NoActionBar`, so the
  starting window and the launcher crash dialog were
  dark even in system light mode, and a system theme
  flip could never restyle them. The generator now
  emits a `values/themes.xml` (Light parent) /
  `values-night/themes.xml` (dark parent) `YevTheme`
  pair and the manifest (application + launcher)
  references `@style/YevTheme`; the tasks/external-app/
  external-app manifests and `res/` copies were synced the
  same way. Verified with aapt2 compile+link and
  `dump resources` showing the `(night)` variant with
  a different parent. YEV's own canvas follows the
  dark bit above, not the platform theme.

### Bridge — permission truth
- `request_notification_permission`'s already-granted
  path (API 33+) was the one permission-result
  delivery that did not record `perm_known_code`
  (the pre-33 path, the shim result and the poll all
  do). With a stale denied-forever code left behind —
  grant in Settings, re-ask, then revoke in Settings —
  `poll_permission_result` computed the same code and
  swallowed the revocation as "unchanged": the broker
  kept reporting granted after the user turned
  notifications off. The known state is now recorded
  before delivering the result.

### Java shim — YevA11yTree
- `parse` bounded only valid nodes (8192, closure53-d)
  and stopped materialising every line (closure57-d),
  but a tree string full of malformed lines — the
  native copy allows 64 MiB — was still walked line by
  line with a substring allocation each, unbounded, on
  the TalkBack binder thread; and an overlong line was
  split/unescaped whole before the 4096-char spoken
  cap ran. Lines scanned are now capped at 32768
  (4× the node cap) and lines over 16384 chars are
  skipped without splitting (no legitimate line, with
  three capped text fields, is near that). Host-tested
  with a 40000-line malformed flood and a 20000-char
  line followed by a valid node.

### Java shim — YevHardwareSessions (shipped template,
still not wired, as documented in its header)
- A null surface/callback was discovered only
  asynchronously — after the camera opened, or as an
  NPE inside a main-handler/binder callback — in
  camera, location, audio record, biometric,
  bluetooth scan, NFC, PCM playback, media playback
  and sensor sessions. All now refuse with `OUT_ERROR`
  before touching hardware.
- NFC never checked its permission: an undeclared NFC
  permission surfaced as `OUT_ERROR` from
  `enableReaderMode`'s `SecurityException` instead of
  the permission truth every other session reports.
  Permission-gated sensors likewise reported
  `OUT_ERROR` (registerListener `SecurityException`):
  heart rate now checks `BODY_SENSORS`, step counter
  checks `ACTIVITY_RECOGNITION` from API 29 only
  (before that it needed no permission, so it is not
  refused for a permission that did not exist). Both
  return `OUT_PERMISSION_DENIED`.

## Audited, deliberately unchanged
- Runtime exported surface: x86-64 libc/syscall symbol
  sets identical (257 each); AArch64 (258) differs only
  by the documented platform-getaddrinfo DNS path (no
  `yev_w12/w34` exports) and its libc-variable helpers.
  All three runtimes assemble (x86-64 libc + syscall
  via gcc, AArch64 via NDK clang).
- The legacy plain-NativeActivity
  `android/AndroidManifest.xml` (hasCode=false, no
  shim) keeps its narrow `configChanges`: a uiMode/
  locale change recreates it and re-seeds dark/RTL at
  create, which is correct for a host with no shim to
  deliver the bits; widening it without delivery would
  make it stale instead.
- Providers, launcher, session policy, secure storage,
  sensors, input drain, render path, crash handler:
  re-read beyond closure48–58-d; no new defect verified
  beyond the above.
- Design decisions named in closure50–58-d
  (`memset(&g)` recreation race, `on_destroy` joining
  the bridge thread on the main thread, call-depth
  counter global across threads, `run_tool` without
  timeout, `target_android` capped at 35) still stand.
- A genuine system dark flip overrides a manual dark
  choice made earlier in the same run (the app then
  follows the system until the user toggles again).
  Persisting a separate follow-system preference would
  need a state-format addition in each app; the
  apply-on-change rule above is the closure58-d named
  design and keeps routine pushes from overriding the
  toggle, which was the named hazard.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  system dark/RTL flip while running and while paused,
  the light/night starting window and launcher dialog,
  the permission-revocation sync and the hardware
  session refusals need the next phone build; تطبيق خارجي
  as installed is unaffected by this round.

## Evidence
- `scripts/check_closure59_d.py`: 0 failures, including
  shim/logic/app/template dark-RTL patterns, theme
  manifest+res patterns, perm-known recording, a11y
  bounds, hardware validation/permission patterns,
  app-copy template-sync checks for bridge + logic
  header + seven Java files in both generated apps,
  host logic test compile+run (122 checks), Java shim
  javac vs android-34, Java host tests (a11y 19,
  session policy 10), bridge NDK clang arm64 + x86_64
  API 21 `-Werror`, and aapt2 compile+link+dump of
  the external-app manifest/resources (night theme variant
  present).
- App host self-tests via `yevc run`: tasks 96/96,
  external-app 77/77, external-app 74/74, including the new
  routine-push / system-flip checks in each.
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 161 passed, 0 failed
  (includes the new
  `closure59d_system_dark_rtl_and_theme` test).
- Prior check scripts 49-d…58-d re-run sequentially
  after the fixes: 0 failures each, no source-pattern
  assertion needed updating this round.
- Fresh `yevc mobile init` in a scratch directory
  generates the theme pair and the apply-on-change
  default contract; `yevc check` on its entry and
  `yevc mobile check` both pass (0 errors/warnings).
- Defect verification before fixing: the write-only
  `g.night` and create-only seeding read in the bridge
  against the manifest `configChanges`; the fixed dark
  theme read in the generated manifest and confirmed
  by aapt2 dump after the fix; the missing
  `perm_known_code` assignment found by enumerating
  every assignment/delivery path; the a11y parse bound
  read against the 64 MiB native copy cap and proven
  by the new host-test flood/overlong cases; NFC/
  sensor permission outcomes read against the other
  sessions' checks.
