# Closure 56-d — runtime/Android quality, round 8

Audit of all three runtimes (`runtime/yev_rt_aarch64.s`,
`yev_rt.s`, `yev_rt_syscall.s`), the Android bridge
(`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevA11yTree`, `YevFileProvider`,
`YevShareProvider`, `YevHardwareSessions`,
`YevLauncher`, `YevSessionPolicy`) and
`src/mobile_tools.rs` (template/manifest/strings
generation) at 1fe6223, beyond closure48–55-d. Each
candidate verified in code (and, where possible, by
reproduction) before fixing. Additions only; no app
built or sent; تطبيق خارجي phone path untouched except
through the shared bridge/shim sources, whose
generated copies under `apps/*/android` were re-synced
through the exact `android_template_source` transform
(verified byte-sync on the unchanged
`YevSessionPolicy` before applying).

Check: `python3 scripts/check_closure56_d.py`
(0 failures; host logic test 109/109, UBSan probe for
`yev_px_to_dp(INT_MIN)` + sensor-rate rebase, aapt2
compile+link+dump of apostrophe/backslash app names).

## Fixed

### Runtime (all three)
- `list_resize(n)` computed `n * 8` with no overflow
  guard. For `n >= 2^61` the byte size wrapped —
  `resize(2305843009213693952, 0)` realloc'd 0 bytes,
  the realloc succeeded, capacity became `n`, and the
  fill loop wrote through the heap. Reproduced before
  fixing with the host `yevc`: the program hung
  (timeout, heap corruption) instead of dying as OOM.
  Above `2^39` elements the byte size is past the
  allocator's existing `2^42` cap, so all three
  runtimes now die cleanly as OOM before realloc.
  `list_push` gets the matching guard: an existing
  capacity above `2^38` dies as OOM before the
  doubling / `cap * 8` can wrap.
- `yev_rt_realloc` copied the old block one byte at a
  time on every list growth. Frame pixel lists and
  other large lists are megabyte-scale, so growth was
  a multi-millisecond stall (jank/ANR pressure) on
  the phone. All three runtimes now `memcpy`
  (libc `memcpy` on AArch64 and x86-64 libc,
  `yev_rt_memcpy` on the syscall runtime).

### Runtime (AArch64)
- `sleep_ms` looped on ANY `nanosleep` failure,
  copying the `rem` timespec back as the next
  request — but `rem` is only written on EINTR, so a
  non-EINTR failure looped on garbage/uninitialised
  remaining time. The x86-64 twins already retry only
  on `-EINTR`; AArch64 now reads errno via
  `yev_rt_errno_location` and retries only on EINTR
  (4). Parity/robustness hardening: a normal-input
  non-EINTR trigger was not reproduced (the host
  kernel clamps a huge sleep instead of failing), so
  this is not claimed as a proven reachable hang.

### Bridge / logic header
- `yev_px_to_dp(INT_MIN, …)` negated `px` in `int`
  before casting — signed overflow (UB). Both
  negations now stay in `int64_t` (at density 1000
  the result is `-2147483648`, whose positive form
  does not fit `int`; UBSan caught the half-fix).
- Sensor rate limiting dropped an event when
  `event.timestamp - last < 150 ms`. If a sensor-hub
  reset / clock epoch change moved timestamps
  backwards, every event was dropped until the new
  epoch caught up with the old timestamp — sensors
  silently dead for up to the device uptime. New
  pure helper `yev_sensor_rate_ok(last, now)` in the
  logic header: first event accepts, a backwards
  timestamp accepts and rebases, otherwise the
  150 ms gate applies. The bridge uses it.

### Java shim
- `YevHardwareSessions` called newer Android APIs
  unguarded although generated apps declare
  `min_android = 21` (API levels verified in the
  SDK's `api-versions.xml`): `AudioTrack.Builder`
  (23), `VibrationEffect` /
  `Vibrator.hasAmplitudeControl()` (26),
  `BiometricPrompt` + `Activity.getMainExecutor()`
  (28), `BiometricManager` (29),
  `canAuthenticate(int)` (30). On an API 21–28
  device these paths would have thrown
  `NoSuchMethodError`/`NoClassDefFoundError`.
  `biometricAvailability()` now returns
  `OUT_UNAVAILABLE` below API 29 (`startBiometric`
  gates on it); `playPcm()` uses the deprecated
  `AudioTrack` constructor below API 23;
  `vibrate()` uses the deprecated
  `vibrate(pattern, -1)` below API 26 (amplitudes
  have no pre-26 equivalent and are dropped,
  timings honoured).
- Camera capture-session leak: `onDisconnected` /
  `onError` closed the device but left
  `captureSession` assigned and open, leaking the
  camera pipeline and making a later stop close the
  stale session. Both callbacks now close and null
  the session when it belongs to the dead device.
- Both providers deduped projection columns with
  `kept.contains(column)` inside the loop — O(n²) on
  a caller-supplied projection, with no column-count
  bound; a granted caller could stall the provider
  binder thread with tens of thousands of columns in
  one parcel. Dedupe is now a `HashSet` (first-seen
  order preserved in `kept`), capped at 128 columns.
- `YevActivity.onRequestPermissionsResult` forwarded
  EVERY permission result as the notification
  outcome; any other request's result could consume
  the native pending request and fabricate a
  notification grant/denial. It now ignores results
  whose request code is not `1001`, matching the
  bridge's `requestPermissions(..., 1001)`.

### mobile_tools.rs
- Generated `strings.xml` app names with an
  apostrophe, backslash or interior whitespace were
  still misread by aapt2 (closure55-d covered
  reference-looking, padded and `%` names). Verified
  against real aapt2 (build-tools 34.0.0):
  `Bob's App` failed compile ("unescaped apostrophe
  in string"), `C:\path` silently shipped as
  `C:path` (backslash eaten as an escape), interior
  newline/tab could be collapsed.
  `android_string_value()` now also double-quotes
  when the name contains `'`, `\`, `\n`, `\r` or
  `\t`; the quoted path already escapes backslashes
  and quotes for aapt2. Unit-tested
  (`closure56d_android_string_value`) and aapt2
  compile+link+dump checked in the check script.

## Audited, deliberately unchanged
- GC, allocator bins, spawn/join, secure storage,
  notification/haptic paths, a11y tree, launcher and
  session policy: re-read beyond closure48–55-d; no
  new defect verified beyond the above.
- `YevHardwareSessions` is shipped/generated but
  still not instantiated or wired into `YevActivity`
  or the C bridge (documented in its header since it
  landed). Its fixes above are shipped-template
  defects, not currently exercised phone paths;
  wiring it up is feature work, not this track.
- AArch64 `sleep_ms` non-EINTR path: parity
  hardening only (see above); no reachable trigger
  reproduced.
- Design decisions named in closure50–55-d
  (`memset(&g)` recreation race, call-depth counter
  global across threads, double/self-join of a Task,
  `run_tool` without timeout, `target_android`
  capped at 35, destroyed-instance outcome drops)
  still stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`, hardening flags), whole
  Java shim compiles with javac against android-34,
  all three runtimes assemble. Sensor-timestamp
  rebase, permission request-code filtering and the
  API-level guards need the next phone build; تطبيق خارجي
  as installed is unaffected by this round.

## Evidence
- `scripts/check_closure56_d.py`: 0 failures,
  including runtime guard/memcpy patterns in all
  three runtimes, AArch64 sleep EINTR-only retry,
  HardwareSessions API guards, camera session close,
  provider HashSet dedupe + 128 cap, permission
  request-code check, host logic test compile+run
  (109 checks), a UBSan host probe
  (`yev_px_to_dp(INT_MIN, 1000) == -2147483648`,
  normal conversions, sensor gate first/too-soon/
  accepted/backwards-rebase), aapt2
  compile+link+dump for apostrophe and backslash
  app names, and app-copy template-sync checks for
  bridge + logic header + seven Java files in both
  generated apps.
- Defect reproduction before fixing: huge
  `list_resize` hung with heap corruption under the
  host `yevc` (5 s timeout); aapt2 rejected
  `Bob's App` and ate the backslash in `C:\path`;
  API levels read from the SDK's `api-versions.xml`
  against `min_android = 21` in both generated apps.
- Bridge `-O2 -Wall -Wextra -Werror
  -fstack-protector-strong -D_FORTIFY_SOURCE=2` clean
  on `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang` (NDK 26.3); Java
  shim javac `-encoding UTF-8` vs android-34
  (37 classes, pre-existing deprecation notes only);
  AArch64 runtime assembles (`memcpy`/`nanosleep`
  undefined as expected, `yev_rt_list_push` /
  `yev_rt_list_resize` / `yev_rt_errno_location`
  defined), x86-64 libc and syscall runtimes
  assemble with host `cc`.
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 158 passed, 0 failed
  (includes the new `closure56d_android_string_value`
  test).
- Prior check scripts 49-d…55-d re-run sequentially
  after the fixes: 0 failures each. One
  source-pattern assertion was superseded by these
  fixes and updated with the reason noted inline
  (55-d provider dedupe: `kept.contains` → HashSet
  `seen.add`).
- Outside-user trials with the fresh yevc: the huge
  `list_resize(2305843009213693952, 0)` program now
  dies cleanly and immediately as OOM (exit 101,
  `yev: out of memory`) instead of hanging; a normal
  list program (100k pushes, resize down/up) prints
  the correct lengths/elements; `mobile init` +
  `mobile android` for `Bob's App` generates the
  quoted `strings.xml`, and aapt2 compile+link+dump
  of the generated resources shows the label as
  `Bob's App` (default and `ar`).
