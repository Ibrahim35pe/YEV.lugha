# Closure 53-d — runtime/Android quality, round 5

Audit of `runtime/yev_rt_aarch64.s` (spawn), the Android
bridge (`android/yev_android_bridge.c`), the Java shim
(`YevActivity`, `YevA11yTree`, both content providers)
and `YevHardwareSessions` at 6293eb3, beyond
closure48–52. Each candidate verified in code before
fixing. Additions only; no app built or sent; generated
app copies under `apps/*/android` re-synced through the
exact `android_template_source` transform (bridge,
Activity, HardwareSessions, A11yTree and both providers
— transform verified byte-sync on the unchanged
Launcher/SessionPolicy before applying).

Check: `python3 scripts/check_closure53_d.py`
(0 failures; host logic test 108/108, A11yTree host
behaviour test for duplicate/cycle/clamp).

## Fixed

### Bridge lifecycle (window / input queue exactly-once)
- A window replaced by `on_window_created` was released
  there (closure51-d) and released **again** when its
  destroyed callback arrived later: refcount underflow
  on the framework's `ANativeWindow`. Destroyed now
  releases only the live window.
- Destroy without a window-destroyed callback leaked
  the acquire ref; the next `onCreate` memset lost the
  pointer. `on_destroy` releases the live window.
- An input queue replaced by a created callback stayed
  attached to the bridge looper; its destroyed callback
  saw a different `g.input_queue` and never detached,
  so the looper held a queue the framework then freed.
  Replacement detaches the old queue under
  `input_mutex` (same lock order as destroyed).

### Bridge races / secure storage / input
- `pending_permission` / `perm_known_code` were plain
  ints written by `handle_flags` on any thread and by
  the shim result on the main thread, read/cleared by
  the main-thread poll: a result could be consumed
  twice or a pending request lost. Atomics now.
- Secure backup fsynced the file before rename
  (closure49-d) but not the directory: the rename is
  directory metadata, so power loss could resurrect
  the old backup despite a reported-ok write. Directory
  fsynced after rename (best effort).
- The managed `byte[]` plaintext copies (backup and
  restore) lived on the Java heap until GC; overwritten
  after use. Restore also ignored a
  `GetByteArrayRegion` exception and handed
  uninitialised heap to YEV as the restored state;
  it now fails closed.
- Empty motion event read pointer index 0 out of
  contract; held BACK/ENTER/TAB auto-repeat navigated
  or submitted repeatedly (one long press exited
  several screens). Character/DEL repeats still type.
- AArch64 spawn ignored `pthread_attr_setstacksize`
  failure and silently spawned on bionic's 1 MiB
  default — the overflow closure49-d fixed. The spawn
  now fails instead (null handle joins as 0).

### Java shim
- SAF import zero-read error path still called
  `nativeFileResult` directly from a possibly destroyed
  instance — the one delivery closure52-d's guard
  missed. Routed through `deliverFileResult`.
- `yevShareFile` rejected legit names containing `..`
  while backslash, control characters and a symlink
  inside `share/` pointing outside all passed. Same
  rules as the provider now: plain name, canonical
  containment.
- Accessibility cache went stale when TalkBack was
  turned on after changes made while it was off
  (closure46 skipped invalidation with the event), and
  `findFocus`/host/`findByText` forced full tree
  regeneration in YEV under the bridge mutex on every
  TalkBack query (binder thread contending with
  rendering/input). Cache always invalidated on
  redraw; queries serve it within a 250 ms TTL
  (a cache miss in `createAccessibilityNodeInfo` still
  forces a refresh).

### YevA11yTree / providers
- Duplicate node indices linked children to the first
  node; a parent cycle (A→B→A) passed the self-parent
  check and TalkBack's hierarchy walk looped; bounds
  were unclamped so `x + w` overflowed the shim's Rect
  math; `byIndex` was O(n) per node (O(n²) parse, per
  query walk); search lowercased in the default locale
  (Turkish I/i) with an unbounded query. First index
  wins, cycles detached, bounds clamped to ±100000 dp,
  hash index, `Locale.ROOT`, node/query caps.
- Both providers ignored `projection`: index-based
  readers asking for one column read the wrong one.
  Requested columns are honoured.
- `YevFileProvider` accepted control characters
  (including NUL from a `%00` segment): the Java path
  kept them while native open/stat truncated at the
  NUL, resolving a different file than the URI named.
  Rejected, with a 255-char name cap (the share
  provider already rejected these).

### HardwareSessions (compile-verified adapter layer)
- Stale callbacks clobbered/delivered against new
  sessions: camera disconnect/error cleared
  `cameraOpening` for a new open (BUSY guard fell) and
  delivered `OUT_ERROR` as current; queued location
  fixes, Bluetooth sightings, NFC tags and sensor
  samples from stopped/replaced subscriptions
  delivered as live; a cancelled biometric prompt's
  error callback nulled the **new** prompt's
  cancellation signal (uncancellable, further start
  allowed over it). Generation/identity guards on all
  of them, like playback (closure52-d).
- A configured preview session stayed assigned/open
  after a failed repeating request: camera held,
  preview dead, start BUSY until explicit stop. Closed
  and cleared on failure; stale configure-failed no
  longer errors the new preview.
- Location: `isProviderEnabled` throws for a provider
  the device does not have (GPS-only/network-only) —
  uncaught crash instead of `OUT_UNAVAILABLE`; a
  precise request with only the coarse grant picked
  GPS and died on `SecurityException` instead of
  falling back to network.
- Unguarded argument/state crashes returning outcomes
  now: AudioTrack pause/resume `IllegalStateException`,
  MediaPlayer `IllegalStateException` in `openMedia`,
  clipboard write past the binder limit
  (`TransactionTooLargeException`) and unbounded clip
  read copy, vibrate pattern length/timing overflow,
  negative sensor delay out of contract, video
  `getSurface` before prepare, recorder leak on
  non-`IllegalState` stop failure, photo-picker max
  of 1 on a capped device.

## Audited, deliberately unchanged
- Call-depth counter global across threads and the
  JNI-worker vs `memset(&g)` recreation race: design
  decisions named in closure52-d/51-d, still standing.
- `handle_flags` concurrency (notification/haptic/
  share from several threads): Java entry points post
  to the UI thread and re-check `destroyed` there;
  secure storage is serialised (closure50-d). No new
  defect found.
- Provider `getType` answering for a non-existent
  name, share-provider root resolution, launcher
  extras-only forwarding (its filter is MAIN/LAUNCHER;
  deep links target YevActivity directly): contract-
  consistent, left alone.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`), whole Java shim compiles
  with javac against android-34, AArch64 runtime
  assembles with NDK clang. Window/queue replacement
  ordering, TalkBack cache TTL behaviour and the
  location fallback need the next phone build.

## Evidence
- `scripts/check_closure53_d.py`: 0 failures, including
  host logic test compile+run (108 checks), A11yTree
  host test (duplicate skipped, cycle cut, bounds
  clamped) and app-copy template-sync checks for
  bridge + five Java files.
- `scripts/check_closure49_d.py`,
  `scripts/check_closure50_d.py`,
  `scripts/check_closure51_d.py` and
  `scripts/check_closure52_d.py` still pass
  (0 failures), run sequentially.
- `cargo test --release`: 154 passed, 0 failed.
- Bridge `-O2 -Wall -Wextra -Werror` clean on
  `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang` (NDK 26.3); Java shim
  javac vs android-34 (pre-existing deprecation notes
  only); AArch64 runtime assembles.
