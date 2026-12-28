# Closure 54-d — runtime/Android quality, round 6

Audit of `runtime/yev_rt_aarch64.s` (spawn), the Android
bridge (`android/yev_android_bridge.c` +
`yev_android_logic.h`), the Java shim (`YevActivity`,
`YevLauncher`, `YevA11yTree`, both providers,
`YevHardwareSessions`) and `src/mobile_tools.rs`
(lifecycle/input/JNI/security/ANR surface) at e1d6cc4,
beyond closure48–53. Each candidate verified in code
before fixing. Additions only; no app built or sent;
generated app copies under `apps/*/android` re-synced
through the exact `android_template_source` transform
(bridge, logic header and six Java files — transform
verified byte-sync on the unchanged `YevSessionPolicy`
before applying). Prior check scripts 51-d/53-d had
three source-pattern assertions superseded by these
fixes; updated with the reason noted inline.

Check: `python3 scripts/check_closure54_d.py`
(0 failures; host logic test 109/109, A11yTree host
behaviour test for negative/orphan/live/text-cap).

## Fixed

### Bridge lifecycle / JNI / permission
- `create_bridge_thread` ignored `pthread_attr_init` /
  `setstacksize` failure and spawned bridge/sensor
  threads on bionic's 1 MiB default — the overflow the
  8 MiB stack exists to prevent. Create now fails;
  callers already handled that.
- Permission result exactly-once: poll and shim result
  both did check-then-clear on `pending_permission`, so
  one result could deliver twice. Both claim it with
  `atomic_exchange`. A result arriving with nothing
  pending (already consumed) is dropped.
- Result/state code spaces were mixed: denied-with-
  rationale is result 0 but state 3, and the raw result
  was stored as the known state, so every such denial
  re-synced the broker on the next poll.
  `yev_permission_state_from_result` (logic header,
  host-tested) maps at the boundary.
- `check_permission` JNI failure (-1, activity going
  away) read as "denied, no rationale" and fabricated
  a denied-forever result. Unknown syncs nothing.
- Already-granted / pre-33 permission paths discarded
  the follow flags; a granted result returns
  REDRAW|NOTIFY, so the notification just enabled never
  posted. Follow flags are handled (request bit masked
  against recursion). A prompt that failed to launch
  left `pending_permission` set for a fabricated poll
  result; cleared on exception.
- A warm-intent URI arriving before the app exists was
  freed and dropped while route/shared were queued.
  `pending_uri` queues and delivers it in onCreate,
  freed on destroy.
- First-frame marker: an unwritable buffer or unusable
  YEV frame still counted as a posted first frame,
  clearing the launcher starting marker and marking
  startup survived while the window stayed black. Only
  a usable blit counts now.
- Sensor `enableSensor` failure was ignored and
  SENS_OK reported for a sensor that would never
  stream. Failure reports SENS_UNAVAILABLE.
- Crash handler: a previous SIG_IGN disposition fell
  through to default+raise, converting an ignored
  signal into a fatal crash with a record; record
  writes were a single `write()` (short write = lost
  record). SIG_IGN returns after clearing; writes loop.
  Fortify also exposed mode bits on a non-O_CREAT
  `open()` in the clear path; removed.
- RTL layout missed Pashto/Sindhi/Uyghur/Divehi/
  Yiddish (`ps/sd/ug/dv/yi`).

### Secure storage / share / export
- Backup payload was measured with `strlen` after
  `yev_string_dup`: an embedded NUL silently truncated
  the plaintext before encryption, restored truncated,
  OK outcome both times. Exact YEV length now
  (`yev_string_dup_len`).
- Restore short read from an I/O error was
  indistinguishable from a short file and surfaced as
  GCM integrity failure. `ferror` names it unavailable.
- Share with a failed/oversized text opened the
  chooser with empty text and reported nothing; it now
  delivers the named unavailable outcome (op 3).
- `nativeExportText` failure returned `""`, so the
  shim truncated the user's chosen export file and
  reported success — the stale-instance case
  closure52-d tried to close, still reachable through
  the native stale guard. Failure returns NULL, which
  the shim already checks; a legit empty export is a
  non-NULL empty string.
- Secure-result follow flags beyond REDRAW (NOTIFY,
  HAPTIC, share) were dropped. All but the secure bits
  themselves are honoured (re-asking would loop).

### Java shim
- `yev_route` extra had no Java-side cap; a
  multi-megabyte sender extra was copied whole into
  JNI before the native 256-byte cap. Capped at 1024.
- Oversized share text threw
  `TransactionTooLargeException` from `startActivity`
  (binder limit) and crashed; refused with the named
  outcome at 512 K chars, like the clipboard cap.
  Chooser/picker launches catch `RuntimeException`,
  not only `ActivityNotFoundException`.
- Export reported success before `close()`; for cloud
  providers the upload happens at close, so a close
  failure was a lost export reported OK. Outcome is
  delivered after close; close failure is failure.
  Import/export worker `RuntimeException` from a
  misbehaving provider killed the thread uncaught
  (process death, no outcome); now a named outcome.
- `YevA11yTree`: negative index collided with
  HOST_VIEW_ID (-1); an orphan kept its missing parent
  id so `setParent` named a nonexistent virtual view;
  `live` was unclamped; label/value/hint were parcelled
  unbounded to the a11y service per query. Skipped /
  detached / clamped 0–2 / capped at 4096 chars.
- Both providers: empty projection or null columns
  built a `MatrixCursor` a reader could not index;
  sanitised to the default columns.
  `YevShareProvider.mimeForPath(null)` NPE'd.
- `YevLauncher`: dialog on a finishing activity
  (`BadTokenException`) and a throwing `startActivity`
  crashed the one activity that exists to survive
  crashes. Both guarded.

### HardwareSessions (compile-verified adapter layer)
- Stale camera `onOpened` cleared `cameraOpening` for
  the new open in progress (disconnect/error were
  guarded in closure53-d, onOpened was not): the BUSY
  guard fell and a third open raced. Generation check
  first now.
- Preview failure (configure-failed, repeating-request
  failure, `createCaptureSession` throw incl. invalid
  surface `IllegalArgumentException`) kept the camera
  assigned, so retry after the error outcome hit BUSY
  until an explicit stop. Camera released on failure.
- `BiometricPrompt.authenticate` throwing left
  `biometricCancel` set: BUSY forever, no prompt.
  Cleared, OUT_ERROR.
- NFC enable/disable, vibrate/cancel and sensor
  registration threw `SecurityException` when the
  permission was not declared/granted instead of an
  outcome (heart-rate sensors included).
- Bluetooth `onScanFailed` left the dead scan
  registered as live; null device/result NPE'd in the
  callback. Cleared / guarded.
- AudioTrack marker-position failure meant no outcome
  was ever delivered and the track sat held; checked.
  `samples.length * 2` overflowed for a huge array;
  capped. AudioRecord samples read before stop/restart
  delivered as live; identity-guarded.
- Location with no accuracy estimate reported 0 m (a
  perfect fix); -1 now means unknown.

### mobile_tools.rs
- Declared `bluetooth` generated only
  BLUETOOTH_CONNECT, but the session checks
  BLUETOOTH_SCAN (API 31+) and pre-31 scanning needs
  BLUETOOTH_ADMIN: a declared app could never scan.
  Full set declared; legacy BLUETOOTH/BLUETOOTH_ADMIN
  capped `maxSdkVersion=30`, READ_EXTERNAL_STORAGE
  (photos, pre-33) capped 32, USE_FINGERPRINT
  (biometrics, pre-28) capped 27.
- SDK levels were unvalidated at generation (`mobile
  android`): `min_android = "abc"` silently defaulted,
  0/999/target<min produced an uninstallable manifest
  with no named error; `mobile check` never checked
  `target_android` at all. Both validate now.
- `show_command` truncated at byte 300 and panicked
  inside a multi-byte character (Arabic project path
  in a tool command crashed yevc). Char-boundary cut.
- Zip reading accepted `../`/absolute entry names that
  flow into AAB module file writes (outside the bundle
  dir); inflate allocated `with_capacity` from the
  central-directory size and grew past the declared
  length before the final check (decompression bomb).
  Names validated; output capped during decompression.
- Build work dir was a predictable `/tmp` path
  (pid+slug) `remove_dir_all`'d and recreated — a
  pre-planted symlink made the build delete/write
  through it. A fresh unique directory is claimed with
  `create_dir`. The combined entry beside the project
  entry was written through a predictable name
  following symlinks; claimed with `create_new`.
- Shipped `libyev.so` had no stack protector, fortify
  or full RELRO flags. Added
  `-fstack-protector-strong -D_FORTIFY_SOURCE=2
  -Wl,-z,relro,-z,now` (bridge compiles clean with
  them at API 21, both ABIs).
- Launcher icon was read and embedded unbounded;
  capped at 8 MiB. Debug-keystore dname kept control
  characters from the display name; filtered.

### Runtime (AArch64)
- Spawn `pthread_attr_init` failure fell back to a
  NULL-attr `pthread_create` — bionic's 1 MiB default
  stack, the exact overflow closure49-d/53-d fixed
  for the setstacksize path. Spawn now fails (null
  handle joins as 0).

## Audited, deliberately unchanged
- `AInputQueue_attachLooper` returns void in the NDK;
  there is no failure to check (verified by compile).
- Call-depth counter global across threads, JNI-worker
  vs `memset(&g)` recreation race, `on_destroy` joining
  the bridge thread, double/self-join of a Task:
  design decisions named in closure50–53-d, still
  standing.
- Config-change RTL/night: the bridge records density
  and night but the YEV contract has no live rtl/night
  input (create-time only, `os_bits & 63`); extending
  the contract is a language-surface change, not done
  in this track. Named here as remaining.
- Icon/entry paths outside the project directory are
  the developer's own config (monorepo layouts);
  containment would break them. Size is capped.
- `prepareVideoRecording` output path is caller-owned
  in the unwired adapter; no containment imposed.
- Cold-start deep-link/pending follow flags in
  onCreate: window creation already dirties; handling
  share/notify before resume was left as-is.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`, hardening flags), whole
  Java shim compiles with javac against android-34,
  AArch64 runtime assembles with NDK clang.
  Permission exactly-once ordering, first-frame
  marker behaviour and the bluetooth manifest need
  the next phone build.

## Evidence
- `scripts/check_closure54_d.py`: 0 failures, including
  host logic test compile+run (109 checks), A11yTree
  host test (negative skipped, orphan detached, live
  clamped, label capped) and app-copy template-sync
  checks for bridge + logic header + seven Java files.
- `scripts/check_closure49_d.py` … `check_closure53_d.py`
  still pass (0 failures), run sequentially (51-d/53-d
  pattern assertions updated as noted above).
- Fresh `yevc` (`cargo build --release`, fmt-clean):
  `cargo test --release`: 156 passed, 0 failed
  (includes new closure54d SDK/manifest and
  show_command/zip tests).
- Outside-user trial with the fresh yevc: `mobile
  init` + declared bluetooth + `mobile android`
  generated BLUETOOTH_SCAN/CONNECT plus maxSdk-capped
  legacy pair in the manifest; `mobile check` then
  correctly demanded the iOS usage description.
- Bridge `-O2 -Wall -Wextra -Werror
  -fstack-protector-strong -D_FORTIFY_SOURCE=2` clean
  on `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang` (NDK 26.3); Java shim
  javac vs android-34 (pre-existing deprecation notes
  only); AArch64 runtime assembles.
