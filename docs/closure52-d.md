# Closure 52-d — runtime/Android quality, round 4

Audit of `runtime/` (x86-64 clone spawn, GC/thread
registration, depth guard), the Android bridge
(`android/yev_android_bridge.c`, Java shim incl.
`YevLauncher`, `YevHardwareSessions`) at 754d670, beyond
closure48–51. Each candidate verified in code (and, for
the spawn leak, by execution) before fixing. Additions
only; no app built or sent; generated app copies under
`apps/*/android` re-synced through the exact
`android_template_source` transform (bridge, Activity,
HardwareSessions and Launcher — all verified byte-sync
before applying).

Check: `python3 scripts/check_closure52_d.py` (0 failures;
host logic test 108/108).

## Fixed

### Runtime: clone spawn stack leak (both x86-64 runtimes)
- `yev_rt_spawn` mmap'd an 8 MiB stack per task and never
  released it — not on join, not on clone failure. Every
  spawn/join leaked 8 MiB of address space. Measured with
  a real YEV program (3000 spawn/join of a trivial task,
  then sleep): **VmSize 5,555,576 kB**. A long-running
  program spawning tasks eventually fails mmap/clone.
  The child now munmaps its own stack after publishing
  `done` and waking the joiner (register-only exit
  sequence; the joiner cannot do it — `done` is published
  before exit, so it could unmap a stack still executing;
  the heap handle cannot be consulted either, the joiner
  may have released it to the GC). Clone/mprotect failure
  munmaps in the parent. The mapping base rides in
  callee-saved r13 for the task's life.
- The stack also had **no guard page**: large frames
  exhaust 8 MiB before the 60000 depth guard, so overflow
  wrote silently into the neighbouring mapping — often
  another task's stack. A PROT_NONE page below the stack
  (pthread stacks already have one) makes it a clean
  SIGSEGV. Same program after the fix (patched runtime
  spliced into `yevc emit-asm` output, gcc-linked):
  VmSize **4,344 kB**, result 3000, exit 0. Nested spawn
  + allocation churn (100 × spawn(work(20)) with nested
  spawns and string growth): 802000, exit 0.

### Crash handler cross-thread race
- `crash_in_handler` was a plain global. ART implicit
  null checks are handled (previous handler returns) and
  frequent; a real crash on another thread during one
  saw the flag set and took the re-entry path — default
  disposition, raise, `_exit` — with **no crash record
  and no chaining** to debuggerd, after which the first
  thread cleared whatever record existed. Entry is now
  an atomic claim: a concurrent thread spins boundedly
  (an implicit check returns quickly), then records and
  chains anyway rather than dying unrecorded; only the
  owner clears the record/releases. `crash_write_message`
  (die/panic) takes the same claim so a handled check
  cannot clear its record before exit(101).
- `crash_install` on recreation rewrote `crash_path` and
  closed/reopened `crash_fd` unconditionally, racing a
  handler reading the path (torn string) or using the fd
  (closed then reused by an unrelated open — record
  written into that file). Path written only when it
  changes; first pre-opened fd kept for the process life.

### Bridge
- Sensor thread had no alt stack (main and bridge got
  one in closure44): a stack-overflow SIGSEGV in a YEV
  sensor-event call ran the crash handler on the
  exhausted stack and left no record. Added.
- Cold-start deep-link URI (`intent_data_uri`) was
  `strdup`'d unbounded — the one sender-controlled
  inbound string closure51-d's cap missed. Capped like
  warm-intent strings.
- `px_to_dp` cast the float coordinate straight to int:
  NaN/Inf/huge is UB (INT_MIN in practice on AArch64), so
  an out-of-range stylus/digitiser coordinate teleported
  the touch. Clamped finite first, NaN → 0.
- `yev_string_dup` trusted `len` unbounded: `malloc(len+1)`
  wraps on a corrupt length, and an enormous
  share/export/a11y string was copied whole (then again
  by `NewStringUTF`) with no cap, unlike every inbound
  string. Refused above 64 MiB (far above the 16 MiB
  file cap), never silently truncated.
- Pending route/shared/OS slots were written by shim
  threads unlocked, consumed in `onCreate` unlocked and
  freed in `on_destroy` unlocked: racing warm intents
  double-freed, the OS tuple could be read torn. All
  pending-slot access is under `g.mutex` with `g.app`
  rechecked inside the lock.

### Java shim
- **Export truncated the destination before fetching the
  text**: `openOutputStream(uri, "wt")` empties the
  user's chosen file immediately; the old order then
  called `nativeExportText()`, so a destroyed/stale
  instance (native returns "") left the file emptied and
  still reported success. Text is fetched (and destroyed
  rechecked) before opening.
- Shared text and a11y set-text were `toString()`-copied
  whole before the native caps ran — a sender/service
  could OOM the shim with a multi-megabyte extra.
  Length checked before copying; a11y arguments
  unparcel-guarded (`BadParcelableException`), warm URI
  length-dropped here too.
- Import/export worker **error** paths delivered via
  `nativeFileResult` from a destroyed instance (only
  success paths checked). All delivery goes through a
  destroyed-guarded helper; workers are daemon threads
  so a slow provider cannot keep the process alive.
- `YevLauncher`: sender extras unparcel crashed the
  launcher itself (exported activity; the exact failure
  it exists to survive) — guarded like `forwardIntent`.
  The crash dialog was never dismissed (window leak +
  stacked dialog on rotation); `proceed()` had no
  single-shot guard (double start of YevActivity).

### HardwareSessions (compile-verified adapter layer)
- Playback callbacks had no identity check: a prepared
  listener queued before `stopPlayback()` called
  `mp.start()` on a **released** MediaPlayer
  (IllegalStateException crash), and stale marker/
  completion callbacks delivered OUT_OK for a superseded
  playback. `playbackGeneration` + player identity guard
  every listener, like `cameraGeneration` (closure51-d).
- `AudioTrack.write` partial/error result was ignored
  while the marker stayed at `samples.length`: it never
  fired, no outcome was delivered, track held. Now an
  error outcome; `play()` IllegalState guarded.
- Second `startBiometric` overwrote `biometricCancel`,
  orphaning the first prompt (uncancellable, both
  callbacks live) → OUT_BUSY; empty title/negative text
  threw from `Builder.build()` → OUT_ERROR; cancel
  cleared on every terminal callback.
- Bluetooth: `getAddress()` needs BLUETOOTH_CONNECT on
  API 31+ (start checked only SCAN) and crashed in the
  scan callback; `startScan`/`stopScan`
  IllegalStateException (Bluetooth toggled mid-call)
  uncaught. NFC enable/disable IllegalState (not
  resumed) uncaught. `vibrate` negative timings /
  amplitudes outside 0..255 threw from `createWaveform`.
  `prepareVideoRecording` IllegalArgumentException from
  `set*` uncaught, non-positive bit/frame rate
  unchecked. All return outcomes now.

## Audited, deliberately unchanged
- Call-depth counter is global across threads (documented
  in the AArch64 runtime): concurrent deep recursion can
  hit the 60000 limit at half depth each. A correct fix
  needs per-thread depth (TLS in three asm runtimes +
  recover saved-depth semantics) on the hottest path;
  that is a design change, not taken here. Named for a
  future track.
- Double-join / self-join of a Task: unreachable — the
  checker consumes the handle on join (use-after-move),
  and a closure cannot capture its own not-yet-returned
  handle. No runtime guard added.
- GC stop-the-world, ticket lock, recover lock, sensor
  lifecycle, render lock: re-read, no new defect beyond
  the items above. `yev_android_bridge.s` is the old M6
  entry, referenced only by the legacy build script, not
  the template path.
- Residual from closure51-d stands: a JNI worker entry
  racing the `memset(&g)` in a recreated `onCreate`
  (lifecycle rwlock contract decision).

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`), Java shim + launcher +
  hardware sessions compile with javac against
  android-34, AArch64 runtime assembles with NDK clang.
  Crash-claim behaviour under a real ART implicit check
  and the export-order fix need the next phone build.

## Evidence
- `scripts/check_closure52_d.py`: 0 failures, including
  host logic test compile+run (108 checks), both x86-64
  runtimes assembling, and app-copy template-sync checks
  for bridge + three Java files.
- Spawn leak measured before/after by execution (above):
  VmSize 5,555,576 kB → 4,344 kB over 3000 spawn/joins,
  correct results in both, nested-spawn churn correct.
- `scripts/check_closure49_d.py`,
  `scripts/check_closure50_d.py` and
  `scripts/check_closure51_d.py` still pass (0 failures).
