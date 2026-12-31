# Closure 58-d — runtime/Android quality, round 10

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevLauncher`, `YevA11yTree`, both providers,
`YevHardwareSessions`, `YevSessionPolicy`), the three
runtimes' exported surface, and `src/mobile_tools.rs`
template generation at 9c79b0f, beyond closure48–57-d. Each
candidate verified in code (and, where possible, against
the SDK's `api-versions.xml` / platform docs) before
fixing. Additions only; no app built or sent; تطبيق خارجي phone
path gains only these fixes through the shared bridge/shim
sources, whose generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform.

Check: `python3 scripts/check_closure58_d.py`
(0 failures; host logic test 118/118, Java shim compiles
against android-34, bridge compiles with NDK clang
arm64 + x86_64 at API 21, `-Wall -Wextra -Werror`).

## Fixed

### Bridge — cold-start delivery
- `ANativeActivity_onCreate` discarded the flag words
  returned by the cold deep-link, pending URI/route,
  pending OS-settings and pending shared-text deliveries.
  The warm-intent path honours them, so a cold start that
  asked for NOTIFY/HAPTIC/SHARE/SECURE work silently never
  did it. Flags are accumulated and handled once the
  bridge thread exists.
- The intent data URI was re-delivered on every
  recreation (`saved_state` was cast to void): the Java
  shim guards shared text with `savedInstanceState`, but
  this read had no guard, so a process-death restore
  re-navigated the original deep link. The URI is now
  read only on a fresh create (`saved_state == NULL`).

### Bridge / logic header — pre-API-33 notifications
- `POST_NOTIFICATIONS` is a runtime permission only from
  API 33. Before that, `request_notification_permission`
  fabricated "granted" and `poll_permission_result` read
  the nonexistent permission as denied/not-asked (then
  overwrote a granted broker state back to not-asked).
  A user who had turned the app's notifications off in
  Settings was told reminders were on while the system
  silently dropped every post. The pre-33 truth is now
  read from `NotificationManager.areNotificationsEnabled()`
  (API 24+, verified in the SDK's `api-versions.xml`),
  with the AppOps `OP_POST_NOTIFICATION` route on
  API 21–23. Enabled → granted; disabled →
  denied-with-rationale (re-enable in Settings is the
  remedy, not denied-forever); JNI failure → unknown,
  nothing synced or delivered. Decision is pure in the
  logic header (`yev_notif_pre33_state/result`,
  host-tested).

### Java shim — YevActivity
- `yevAnnounce` was the one shim callback with no
  destroyed check (closure51-d added them elsewhere): a
  queued announcement spoke through a destroyed
  instance's detached host. It also had no cap — the
  native copy allows 64 MiB, parcelled whole to the a11y
  service. Destroyed/null guard plus the 512K
  surrogate-safe cap the share/clipboard paths use.
- `yevA11yChanged`'s queued runnable and its delayed
  event now check `destroyed`, like the other callbacks.
- SAF import/export: an `OutOfMemoryError` (16 MiB
  import plus its String copy on a low-memory device;
  `getBytes` on a huge export) killed the process
  instead of delivering the named outcome.

### Java shim — YevLauncher
- `proceed()` forwarded only the extras. The launcher is
  exported, so an explicit VIEW/SEND intent addressed to
  it (or a future manifest routing deep links/shares
  through the crash-report launcher) lost its action,
  data URI, MIME type and categories:
  `YevActivity.forwardIntent` keys shared text off
  ACTION_SEND + type and the bridge reads the data URI,
  so the deep link/share silently vanished. Action,
  data+type, categories and the URI-grant flags are now
  forwarded (not the activity-launch flags).

### Java shim — YevHardwareSessions (shipped template,
still not wired, as documented in its header)
- Pre-API-31 BLE scan checked neither `BLUETOOTH_ADMIN`
  nor the location grant scan results require
  (`ACCESS_FINE_LOCATION` for targetSdk 29+, coarse
  below that; platform docs verified): the scan started,
  reported OUT_OK and silently never sighted anything.
  Both are now checked, target-aware.
- `vibrate()` silently dropped a length-mismatched
  amplitude array and played at default amplitude with
  OUT_OK; it now returns OUT_ERROR.
- `activeKinds()` missed an opening camera, a live
  biometric prompt and an NFC reader session, reporting
  idle while hardware was held.
- `BiometricPrompt.Builder.build()` validation threw
  uncaught; only `authenticate()` was guarded
  (closure54-d).

### mobile_tools.rs
- The template entry file name was spliced raw in place
  of `yev_tasks.yev`, which occurs inside comments —
  including the shim's `//` line comment. An entry name
  containing a newline broke out of that comment and the
  rest of the name became Java code in the generated
  build. Control characters (and comment terminators,
  defence in depth) become `_`; ordinary names (spaces,
  Arabic) pass through. Unit-tested
  (`closure58d_template_entry_name`).

## Audited, deliberately unchanged
- Runtime exported surface: x86-64 libc/syscall symbol
  sets identical; AArch64 differs only by the documented
  platform-getaddrinfo DNS path (no `yev_w12/w34`
  exports) and its libc-variable helpers. Repeat/slice/
  concat/list bounds re-read; no new defect verified.
- Providers, A11yTree, session policy, secure storage,
  sensors, input drain, render path: re-read beyond
  closure48–57-d; no new defect verified beyond the
  above.
- Design decisions named in closure50–57-d
  (`memset(&g)` recreation race, `on_destroy` joining
  the bridge thread on the main thread, call-depth
  counter global across threads, `run_tool` without
  timeout, `target_android` capped at 35) still stand.
- System dark/RTL changes while running are still only
  seeded at create (`g.night` is write-only after
  `yev_android_create`; the OS-settings bits carry no
  dark/RTL bit). Fixing it honestly needs a new bit
  plus apply-on-change handling in each app so the
  user's own dark toggle is not overridden by routine
  insets pushes — named here, not half-done in this
  round.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  cold-start flag handling, deep-link non-redelivery,
  pre-33 notification truth (incl. the AppOps route),
  launcher forwarding and the BLE pre-31 checks need
  the next phone build; تطبيق خارجي as installed is
  unaffected by this round.

## Evidence
- `scripts/check_closure58_d.py`: 0 failures, including
  cold-flag/saved-state patterns, pre-33 decision +
  bridge plumbing, shim destroyed/cap/OOM patterns,
  launcher forwarding, hardware-session fixes, entry
  sanitisation, host logic test compile+run (118
  checks), Java shim javac vs android-34, bridge NDK
  clang arm64 + x86_64 API 21 `-Werror`, and app-copy
  template-sync checks for bridge + logic header +
  seven Java files in both generated apps.
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 160 passed, 0 failed
  (includes the new
  `closure58d_template_entry_name` test). All three
  runtimes assemble (x86-64 libc + syscall via gcc,
  AArch64 via NDK clang).
- Prior check scripts 49-d…57-d re-run sequentially
  after the fixes: 0 failures each. One source-pattern
  assertion was superseded by these fixes and updated
  with the reason noted inline (54-d
  state-from-result call count 3 → 4).
- Defect verification before fixing: flag discards and
  the `(void)saved_state` read directly in
  `ANativeActivity_onCreate` against the warm path's
  `handle_flags(result)`; `areNotificationsEnabled`
  since=24 read from the SDK's `api-versions.xml`
  against `minSdkVersion="21"`; BLE location/admin
  requirements from the platform `BluetoothLeScanner`
  docs; launcher extras-only forwarding and the
  announce/a11y/OOM gaps read in the shim sources.
