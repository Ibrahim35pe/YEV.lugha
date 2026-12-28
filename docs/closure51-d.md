# Closure 51-d — runtime/Android hang/crash/ANR/leak, round 3

Audit of `runtime/`, the Android bridge
(`android/yev_android_bridge.c`, Java shim incl.
`YevHardwareSessions`) at 7556928, beyond closure49-d/50-d.
Each candidate verified in code before fixing. Additions
only; no app built or sent; generated app copies under
`apps/*/android` re-synced through the exact
`android_template_source` transform.

Check: `python3 scripts/check_closure51_d.py` (0 failures;
host logic test 108/108).

## Fixed

### Main-thread window lock (ANR)
- `on_window_created` still called `ANativeWindow_lock`
  and filled the buffer on the **main thread** — the exact
  indefinite-block ANR closure50-d removed from
  `render_locked`, still present on every window
  creation/rotation. It now only acquires, marks dirty,
  wakes the bridge thread (immediate poll when dirty with
  a window) and lets the bridge render the first frame.
  A created callback overwriting a live `g.window` also
  leaked the old window's acquire ref; it is released.

### Input mutex held across flag handling (ANR)
- The input drain held `input_mutex` (queue lifetime)
  while `handle_input_event`/`flush_pending_move` called
  `handle_flags`: JNI IPCs, notification posting, and
  secure-storage Keystore + fsync. `on_input_queue_
  destroyed` waits on `input_mutex` on the main thread,
  so rotating right after a tap that requested a secure
  backup blocked the main thread behind fsync — ANR.
  Input handling now returns flag words; the drain
  collects them in event order (bounded by the drain
  budget) and handles them after releasing `input_mutex`.
  Ordering and per-event flag semantics are preserved
  (no OR-coalescing).

### Sensor thread dead-but-marked-running (hang/leak)
- If `ASensorManager_createEventQueue` failed, the sensor
  thread exited with `sensors_running=1` and
  `sensor_thread_started=1`; the same-mask refresh
  early-return then treated the dead thread as live and
  sensors never restarted for the life of the process.
  The failure path now clears `sensors_running`, so the
  next refresh joins the exited thread and restarts.
  The enable loop also bails if a stop was requested
  during startup instead of enabling sensors after pause.

### Unbounded external JNI strings (OOM/crash)
- Shared text, deep-link URI, picked-file text and a11y
  set-text were `strdup`'d first and size-checked after:
  a sender app could force two full copies of a
  multi-megabyte string before rejection.
  `jstring_dup_capped` checks `GetStringUTFLength`
  against the existing caps (share/file) before copying;
  route capped at 256.

### Stale-activity callbacks (cross-instance corruption)
- Shim callbacks from a destroyed instance (import/export
  worker finishing after rotation, queued UI posts) acted
  on the recreated instance's app — old file/intent
  delivered into the new instance — and the pre-create
  pending path accepted them with no live activity at
  all. Every JNI entry now verifies `thiz` is the live
  activity (`IsSameObject`); once an instance has been
  destroyed, pending delivery is closed (the shim only
  calls native after `super.onCreate`, which creates the
  native side synchronously). Java side mirrors this:
  a `destroyed` flag stops worker delivery and
  share/pick/create starts from a dead activity.

### Java shim
- Crash reporter: installed on **every** `onCreate`,
  wrapping the previous handler each time. The chain grew
  per rotation, every link rewrote the crash file, and
  each link captured its Activity (`getFilesDir`) —
  leaking every destroyed instance for the process life.
  Now installed once, using the application context.
- `forwardIntent`: sender-controlled extras — a
  `yev_route` of the wrong type (`ClassCastException`) or
  a malformed parcel (`BadParcelableException`) crashed
  the app on a forged deep link/share. Unreadable extras
  are now treated as absent. Permission-result arrays
  null-guarded.
- SAF import: `read()==0` is not EOF (some providers
  return it transiently); `while (read > 0)` silently
  truncated the import there. Zero reads are tolerated
  boundedly, then fail named instead of spinning.

### HardwareSessions (compile-verified adapter layer)
- Camera: `openCamera` is async and `camera` stayed null
  until `onOpened`, so a second start opened a second
  device (leaking one) and `stopCamera` during the open
  did nothing — `onOpened` then started a preview nobody
  owned, camera left on. `cameraOpening` +
  `cameraGeneration` invalidate stopped/superseded
  callbacks (device/session closed, never started);
  `onConfigureFailed` now closes the session;
  `onConfigured` no longer dereferences the mutable
  `camera` field and catches `IllegalStateException`
  from a session closed mid-configure.
- AudioRecord: `audioRecord` was non-volatile while the
  record thread looped on it (stop could be invisible —
  thread spins on a stale reference); `read()==0`
  busy-spun a core; a `startRecording`/callback exception
  killed the thread and leaked the recorder still
  recording. Volatile flag, yield on zero read, and
  try/finally stop+release when still current.

## Audited, deliberately unchanged
- Runtime spawn/GC: AArch64 spawn stack (49-d), GC
  stop-the-world, recover lock — no new defect found;
  no runtime `.s` change this round.
- `on_destroy` joining the bridge thread on the main
  thread: still required before the next `onCreate`
  memsets `g`; the fixes above bound what the bridge can
  be stuck in (input-mutex flag work and the main-thread
  window lock were the remaining unbounded pieces).
- Residual race, named: a JNI worker entry racing the
  `memset(&g)` in a recreated `onCreate` can still touch
  `g` mid-reset; the stale-activity guard closes the
  realistic delivery paths, and fully closing this needs
  a lifecycle rwlock held across JNI entries (main-thread
  wait behind an in-flight secure backup) — a contract
  decision, not taken here.
- Toast/animation expiry, x86_64 Android spawn stack in
  `src/codegen.rs`: unchanged from closure49-d notes.

## Remaining / not closable here
- No device proof (no app sent, per track rules): bridge
  compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`), Java shim + hardware
  sessions compile with javac against android-34.
  Window-creation first-frame timing (bridge-rendered
  instead of main-filled) and rotation-during-import
  behaviour need the next phone build.

## Evidence
- `scripts/check_closure51_d.py`: 0 failures, including
  host logic test compile+run (108 checks) and app-copy
  template-sync checks for bridge + both Java files.
- `scripts/check_closure49_d.py` and
  `scripts/check_closure50_d.py` still pass (0 failures;
  50-d's whole-buffer-fill assertion updated for the
  removed main-thread fill, as 49-d's was in 50-d).
- Bridge compiles clean: NDK 26.3
  `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang`, `-O2 -Wall -Wextra
  -Werror`. Java compiles with javac `-encoding UTF-8`
  against android-34 (deprecation notes only, pre-existing).
