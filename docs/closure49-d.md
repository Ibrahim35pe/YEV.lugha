# Closure 49-d — runtime/Android engine robustness

Audit of `runtime/`, the Android bridge (`android/yev_android_bridge.c`,
`yev_android_logic.h`, Java shim) and `src/mobile_tools.rs` at
270e595 (تطبيق خارجي working on device after the closure45 a11y guard
and closure46 bridge self-deadlock fix). Each candidate was
verified in code (and, where applicable, NDK headers /
disassembly / host execution) before fixing. Additions only;
no app built or sent; generated app copies under `apps/*/android`
re-synced through the exact `android_template_source` transform
(verified byte-identical against HEAD before applying).

Check: `python3 scripts/check_closure49_d.py` (0 failures;
host logic test 105/105).

## Fixed

### Input (bridge)
- **Input-queue use-after-free race.** The bridge thread captured
  `g.input_queue`, unlocked, polled up to 250 ms, then drained the
  captured pointer. The framework frees the queue after
  `on_input_queue_destroyed` returns, so a destroy during the poll
  was a UAF. Drain now runs under a new `input_mutex` after
  revalidating the queue is still live; the destroyed callback
  waits on the same mutex (lock order input → app mutex).
- **Multi-touch pointer jumps.** Input always read pointer index
  0 and ignored `POINTER_UP`: a second finger, or the first
  lifting while a second remained, teleported the reported
  position mid-gesture (scroll/slider jumps, taps completing
  where no finger released). New pure policy
  `yev_touch_decide` (logic header, host-tested): first pointer
  owns the gesture, others ignored, gesture ends when the owner
  lifts; CANCEL always ends. Coordinates come from the owner's
  current index (`AMotionEvent_getPointerId` lookup).
- **MOVE flood.** Every queued MOVE called YEV plus
  `handle_flags` (JNI a11y notify + announcement poll). MOVEs now
  coalesce to the latest position, flushed before any non-MOVE
  event and at drain end, preserving ordering.

### Frame pacing / rendering
- A redraw that `render_locked` itself re-dirtied (letterbox
  during rotation) waited out the unconditional 250 ms poll.
  Poll timeout is now `yev_poll_timeout_ms` (host-tested):
  immediate when dirty with a window, heartbeat otherwise.
- An unusable YEV frame (NULL/short) posted the untouched buffer
  and cleared dirty — stale/black window until next input. It now
  re-dirties with `render_blocked`, retrying on the heartbeat
  (same for unwritable buffer formats) instead of spinning
  lock/post/setGeometry. Window created/redraw-needed clears
  the blocked flag.

### Sensors / lifecycle
- `refresh_sensors` ran on the main thread every `on_resume`
  (JNI adapter probe = PackageManager IPCs, plus sensor
  join/create — jank/ANR risk), and from the sensor thread
  itself via `FLAG_SENSORS_CHANGED`, where `stop_sensors` cannot
  join itself and refresh then overwrote `g.sensor_thread` while
  the old thread still owned the queue/looper globals (two
  sensor threads racing). Refresh is now deferred to the bridge
  thread (`request_sensor_refresh`), gated by a `foreground`
  flag so a deferred refresh landing after pause cannot restart
  sensors in the background.
- `ASensorManager_createEventQueue` NULL was passed to
  `enableSensor`. Now reported unavailable, thread exits cleanly.
- NaN/Inf sensor readings: `(int64_t)(x * 1000.0f)` is UB and
  produced INT64_MIN on AArch64. `yev_sensor_milli`
  (host-tested) maps non-finite to 0 and clamps finite values.
- **Launcher marker false positive.** Tapping the icon while the
  app already runs rewrites `yev_starting.txt` and starts the
  singleTop activity; with no following redraw the marker
  survived a normal exit and the next launch showed a false
  "died while starting" dialog. Marker now also clears on
  resume.

### Error paths / races
- `g.app` check-then-lock race: JNI/lifecycle entries checked
  `g.app` unlocked, then called YEV under the mutex without
  rechecking; `on_destroy` nulls it under the mutex, so a racing
  a11y/JNI thread could call the contract with NULL. All such
  sites recheck inside the lock.
- Secure backup renamed without fsync (power loss could leave
  the renamed backup empty/partial → GCM failure on restore);
  now fflush+fsync before rename. Oversized restore files
  truncated silently and reported as integrity failures; now
  reported too-big distinctly.
- Java SAF import/export did up to 16 MiB of provider I/O on the
  main thread in `onActivityResult` (ANR). Now on worker threads;
  `nativeFileResult` already serialises YEV access under the
  bridge mutex from any thread.

### Runtime (all three: `yev_rt.s`, `yev_rt_syscall.s`,
### `yev_rt_aarch64.s`)
- **Allocator size wrap.** A negative/huge size (corrupt length,
  overflowed `cap*8`) rounded up through the wrap to a tiny block
  the caller then wrote through — heap corruption instead of a
  clean OOM. Sizes above 2^42 (far above any single YEV object;
  frame lists are ~12 MiB) now die as OOM in `yev_gc_alloc_core`.
- **Negative `string_from` length** allocated 0 bytes then
  memcpy'd a huge `size_t`. Now a clean OOM die. (The syscall
  runtime has no `.Loom` label; it uses `.Laz_oom` — caught by
  building a real YEV program, see Evidence.)
- **AArch64 spawn stack.** `yev_rt_spawn` used a NULL pthread
  attr, inheriting bionic's 1 MiB default on Android versus the
  8 MiB bridge/host stacks — deep recursion in a spawned task
  SIGSEGV'd long before the depth guard. Now sets an 8 MiB stack
  via `pthread_attr_*` (verified present at API 21), falling
  back to the default attr if init fails.

### mobile_tools.rs
- **Stale-yevc gate gap.** The gate watched `runtime/*.s` and
  codegen, but yevc also embeds the bridge C, logic header, Java
  shim and `mobile_tools.rs` itself via `include_str!` — a bridge
  fix could be silently lost by building with a pre-fix yevc
  (the closure46 class of failure). All join the freshness set;
  unit test extended.
- Failed Android builds left the injected-contract
  `.yev-android-entry-<pid>.yev` beside the project entry
  (cleanup only ran after the ABI loop succeeded). Now removed
  on every path.

## Audited, deliberately unchanged
- `yev_gc_thread_exit` takes no allocator lock — deliberate
  (comment in runtime): the collector may hold the lock waiting
  for this thread to park or exit; taking the lock could stall
  it into the 5 s abandon path and permanently disable GC if
  SIGUSR2 is blocked on the exiting thread.
- GC stop-the-world, ticket lock, root-box/transient-root scheme,
  crash handler chaining, secure-storage JNI ref discipline:
  no defect found beyond the items above.
- Toast/animation expiry has no bridge tick contract (dirty-driven
  rendering); adding a periodic redraw would burn a full frame
  4×/s. Left as an app/contract decision, not a bridge fix.

## Remaining / not closable here
- x86_64 Android spawn stack: the pthread spawn asm lives in
  `src/codegen.rs` (outside this track's scope); glibc default is
  8 MiB on host, bionic x86_64 would inherit 1 MiB. Same attr fix
  should be applied there by the compiler track.
- No device proof for this batch (no app sent, per track rules):
  bridge/Java compile with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`) and javac against android-34;
  touch/sensor/lifecycle behaviour needs the next phone build.
- Deep-link/share entry bypasses the launcher crash dialog
  (VIEW/SEND go straight to YevActivity); a stale crash record
  can surface at the next launcher entry. Pre-existing, cosmetic.

## Evidence
- `scripts/check_closure49_d.py`: 0 failures, including host
  logic test compile+run (105 checks; 14 new for touch policy,
  sensor milli, poll timeout) and app-copy template-sync checks.
- Bridge compiles clean: NDK 26.3 `aarch64-linux-android21-clang`
  and `x86_64-linux-android21-clang`, `-O2 -Wall -Wextra -Werror`.
  Java shim compiles with javac (JDK 17) against android-34.
- All three runtimes assemble clean (NDK clang arm64, gcc x86_64).
- `cargo test closure39_stale_yevc_gate`: pass (extended set).
- Real YEV program (200k list churn + 10k string concat) built
  with the worktree yevc and run: `200000 / abcd`, exit 0. This
  caught the syscall-runtime `.Loom` label mistake above.
- Emitted AArch64 asm assembles; disassembly of `yev_rt_spawn`
  shows attr init → setstacksize(8<<20) → create → destroy with
  the NULL-attr fallback; bridge+runtime link as a shared lib at
  API 21 with `pthread_attr_*@LIBC` resolved.
- A hand-rolled C harness linking `yev_rt.s` segfaulted
  identically with the HEAD runtime (invalid harness: bss scan
  bounds are generated-code-owned), so it was discarded as
  evidence; the yevc-built program above is the runtime proof.
