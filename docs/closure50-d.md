# Closure 50-d — runtime/Android engine robustness, round 2

Audit of `runtime/`, the Android bridge
(`android/yev_android_bridge.c`, `yev_android_logic.h`, Java
shim) and `src/mobile_tools.rs` at 2e0812f, beyond
closure49-d, focused on the hang/ANR/dead-button class:
locks, main-thread work, input draining, GC interaction and
lifecycle. Each candidate was verified in code before
fixing. Additions only; no app built or sent; generated app
copies under `apps/*/android` re-synced through the exact
`android_template_source` transform.

Check: `python3 scripts/check_closure50_d.py` (0 failures;
host logic test 108/108).

## Fixed

### Sensor lifecycle (main-thread join / double join)
- `on_pause`/`on_stop`/`on_destroy` still called
  `stop_sensors()` on the main thread after closure49-d
  deferred refresh to the bridge thread. That
  `pthread_join`s the sensor thread on the main thread —
  behind a sensor callback blocked on `g.mutex` held by a
  rendering frame, an ANR — and racing a bridge-thread
  refresh, both threads could `pthread_join` the same
  sensor thread (undefined behaviour), since
  `sensor_thread_started` was a plain racy flag.
  The main thread now only requests a stop
  (`request_sensor_stop`: clear `sensors_running`, wake the
  sensor looper, set `pending_sensor_stop`); the bridge
  thread performs every sensor join/start
  (`yev_sensor_lifecycle_decide`, host-tested: refresh
  subsumes a pending stop). `on_destroy` joins only the
  bridge thread, which reaps the sensor thread at exit
  (direct stop kept as fallback if the bridge never
  started).
- A refresh landing after a requested stop but before the
  join saw `sensor_thread_started` with the same wanted
  mask and returned, leaving sensors silently dead. The
  same-mask early return now also requires
  `sensors_running`; otherwise the stopping thread is
  joined and restarted.

### Render lock (mutex across ANativeWindow_lock)
- `render_locked` held `g.mutex` across
  `ANativeWindow_lock`/blit/post. The lock can block
  indefinitely when the compositor stops consuming buffers
  (surface teardown, full buffer queue); every main-thread
  lifecycle/window callback, a11y call and JNI entry then
  froze behind it, and `on_window_destroyed` could not run
  to abandon the surface and unblock the lock. The mutex is
  now released around lock/blit/post: the frame is rooted
  in GC root-box slot 2 while unlocked (a collection on
  another thread cannot free it mid-blit), the window is
  reference-held (`ANativeWindow_acquire`), and
  dirty/blocked results are applied after re-locking only
  if that window is still live. A failed lock now also
  re-dirties with `render_blocked` (heartbeat retry)
  instead of dropping the redraw the caller had cleared
  dirty for.
- `on_window_created` filled the whole buffer
  pixel-by-pixel (`buffer_put_pixel`: format branch + three
  clamps per pixel, ~2.6M pixels) on the main thread at
  every window creation/rotation. `buffer_fill_rect` now
  computes the packed pixel once and fills rows directly
  (also used for letterbox bars), with clipping.

### Bounded drains (input / sensor floods)
- The input drain looped until the queue was empty and
  the sensor callback until its queue was empty. Under an
  input flood (key repeat, stuck digitiser, synthetic
  events) the bridge thread never returned to rendering or
  its `running` check: frozen frame, dead buttons, and
  `on_destroy`'s join blocked the main thread into an ANR.
  Drains are now bounded batches
  (`YEV_INPUT_DRAIN_BUDGET` / `YEV_SENSOR_DRAIN_BUDGET`,
  host-tested); leftover input sets `input_backlog`, which
  makes the next poll immediate (`yev_poll_timeout_ms`
  gained the backlog input) so no event waits for the
  heartbeat even if the looper does not re-signal. No
  event is dropped at the budget boundary.

### Secure storage concurrency
- `handle_flags` runs concurrently on bridge, main, sensor
  and JNI-worker threads, and secure backup writes a fixed
  `<path>.tmp`: two concurrent backups interleaved writes
  to the same tmp file and raced the rename, corrupting
  the backup; restore could read a half-renamed state.
  Backup/restore are now serialised by `g.secure_mutex`
  (lock order secure → `g.mutex`). Restore follow-up flags
  are handled after the mutex is released, since handling
  them can re-request a backup and would self-deadlock.

### Java shim main thread
- `pushOsSettings` computed its tuple — three Settings
  provider IPCs plus AccessibilityManager calls — before
  the unchanged-tuple dedup, and it runs on every insets
  dispatch (each keyboard-animation frame on the main
  thread). The OS bits are now cached for one second
  between reads; create/resume/config-change force a fresh
  read, so a setting flipped in system Settings is still
  picked up on return.

### mobile_tools.rs
- `collect_source_files` and `collect_files` recursed
  through `path.is_dir()` (follows symlinks) with no depth
  bound: a symlinked directory cycle in a project or
  generated tree hung the build forever / overflowed the
  stack. Symlinked directories are no longer descended
  into and depth is capped at 32 (like `find_files`
  already was); unit test with a self-referential symlink.

## Audited, deliberately unchanged
- GC stop-the-world vs bridge mutex: every YEV allocation
  either runs on a GC-registered thread (main/bridge/
  sensor) or under `g.mutex` (JNI workers), and the
  collector always holds `g.mutex` when it can run, so an
  unregistered worker inside YEV cannot be collected
  around; the single transient root slot is only touched
  under `g.mutex`. No defect found.
- Recover lock (all runtimes): pure spin, but holders do
  short registry work, unlock before every longjmp, and a
  spinning registered thread parks on SIGUSR2 during a
  collection. Bounded; left as is.
- `on_destroy` still joins the bridge thread on the main
  thread: required before the next `onCreate` memsets `g`.
  The render-lock and drain fixes above bound what the
  bridge can be stuck in; a compositor that never returns
  a buffer can still delay destroy (no timed
  `ANativeWindow_lock` exists in the NDK).
- Toast/animation expiry, x86_64 Android spawn stack in
  `src/codegen.rs`: unchanged from closure49-d notes
  (contract decision / compiler track).

## Remaining / not closable here
- No device proof for this batch (no app sent, per track
  rules): bridge/Java compile with NDK clang (arm64 +
  x86_64, `-Wall -Wextra -Werror`) and javac against
  android-34; lifecycle/input/render behaviour needs the
  next phone build.

## Evidence
- `scripts/check_closure50_d.py`: 0 failures, including
  host logic test compile+run (108 checks; 3 new for
  backlog poll, drain budgets, sensor lifecycle decide)
  and app-copy template-sync checks.
- Bridge compiles clean: NDK 26.3
  `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang`, `-O2 -Wall -Wextra
  -Werror`. Java shim compiles with javac
  `-encoding UTF-8` against android-34.
- Fresh `yevc` built in this worktree
  (`cargo build --release`, 5m36s); real YEV program
  (200k list churn + 10k string assignment) built with it
  and run: `200000 / abcd`, exit 0.
- `cargo test --release
  collectors_do_not_follow_symlink_cycles`: pass.
  `cargo fmt --check`: clean after formatting the new
  code. `scripts/check_closure49_d.py` still passes
  (0 failures; its render-blocked assertion updated for
  the want_blocked mechanism).
