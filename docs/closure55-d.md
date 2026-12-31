# Closure 55-d — runtime/Android quality, round 7

Audit of `runtime/yev_rt_aarch64.s` + `yev_rt.s` (builtin
parity, GC, spawn), the Android bridge
(`android/yev_android_bridge.c`), the Java shim
(`YevActivity`, `YevA11yTree`, both providers) and
`src/mobile_tools.rs` (template generation) at ca71e94,
beyond closure48–54. Each candidate verified in code
(and, where possible, by reproduction) before fixing.
Additions only; no app built or sent; تطبيق خارجي phone path
untouched except through the shared bridge/shim sources,
whose generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform (verified byte-sync on the unchanged
`YevSessionPolicy` before applying).

Check: `python3 scripts/check_closure55_d.py`
(0 failures; host logic test 109/109, A11yTree host
behaviour test for cycle/deep-chain/surrogate cap,
aapt2 compile+link of the generated strings.xml forms).

## Fixed

### Runtime (AArch64)
- `yev_rt_net_dnssec_last_status` was never defined in
  the AArch64 runtime, although `net_dnssec_last_status()`
  is a language builtin on every target (checker.rs).
  Verified: `yevc emit-asm-aarch64` on a program using it
  emitted `bl yev_rt_net_dnssec_last_status` with no
  definition in the emitted file — an Android build
  failed the symbol audit (or dlopen). It was the only
  checker builtin missing from either runtime (parity
  now checked in the check script). The AArch64 resolver
  is the platform `getaddrinfo`, which does no DNSSEC
  validation, so the status is honestly 4 ("off"), never
  secure/insecure, which only the x86-64 validating
  resolver may report.
- Spawned task threads had no signal alt stack. Main,
  bridge and sensor threads install one so the
  SA_ONSTACK crash handler can run after a stack
  overflow and write its record; a task thread overflow
  faulted inside the handler and died unrecorded. The
  runtime now weak-calls `yev_rt_android_thread_start`
  first in every task thread (same pattern as the log
  sinks; host builds leave it NULL), and the bridge
  installs a per-thread 64 KiB alt stack released by a
  TLS destructor at thread exit.

### Bridge races / ANR / crash classes
- Cross-thread flags were plain ints: `dirty`,
  `render_blocked`, `foreground`,
  `pending_sensor_refresh/stop`, `density_milli`,
  `night`, `pending_probe` are written on the main/JNI
  threads (several without `g.mutex`) and read/cleared
  on the bridge thread. A redraw or sensor refresh
  requested between the bridge's read and its clear was
  lost (stale/black window until the next event,
  sensors silently dead). All are `_Atomic` now
  (initialised in onCreate like the existing atomics);
  the bridge claims the sensor flags with
  `atomic_exchange`.
- `pending_size` restore race: when the app did not
  exist yet, the bridge exchanged the pending size out
  and stored it back with a plain atomic store,
  overwriting a newer size `resize_to_window` had just
  published — layout stuck at the stale size until the
  next resize event. Restore is now compare-exchange,
  only if still empty.
- A11y set-text: an oversized (>16 MiB) set-text became
  `""` at both layers (Java shim cap and native
  `jstring_dup_capped` too_big, which was explicitly
  ignored) and CLEARED the field, reporting success to
  the accessibility service. Refused at both layers;
  a null text still clears, per the platform contract.
- `handle_flags` follow-up recursion: each level masks
  only its own bit, so an app answering a share failure
  with SECURE_BACKUP and a secure result with SHARE
  ping-ponged until the thread stack overflowed.
  Depth-capped at 8 (legitimate chains are 1–2 deep),
  excess logged and dropped.
- Panic log: `__android_log_print("%.*s", (int)len)`
  truncated a >INT_MAX length to a negative precision,
  which printf reads as print-to-NUL over a
  non-NUL-terminated YEV string. Shown length capped.

### Java shim
- Both providers: a caller projection with duplicate
  columns made `MatrixCursor` throw, crashing the
  provider query. Columns deduped, order preserved.
- `YevA11yTree.parse` cycle check walked every node's
  full ancestor chain — O(n²) HashMap lookups on the
  TalkBack binder thread (8000-node chain is the cap
  region; measured 59 ms after the fix). One marking
  pass is O(n); cycle/orphan/self-parent detach
  semantics preserved and host-tested.
- Text cap (4096) could split a surrogate pair, leaving
  a lone surrogate to parcel/speak. Cap backs off one
  char in that case.

### mobile_tools.rs
- Generated `strings.xml` app name was only
  XML-escaped. Verified against aapt2 compile+link:
  a display name like `@string/foo` or `?attr/foo` was
  read as a resource reference (link failure),
  `@android:string/ok` silently became the app name
  "OK", leading/trailing spaces were trimmed, and a
  name with `%`-substitutions ("50% off %s sale")
  failed aapt2 compile outright. The value is now
  double-quoted when it could be misread (quoted
  string resources are literal and keep spaces;
  backslashes/quotes escaped for aapt2) and the string
  carries `formatted="false"`. Unit-tested
  (`closure55d_android_string_value`) and aapt2
  compile+link checked in the check script.

## Audited, deliberately unchanged
- GC mark/sweep, allocator bins, stop-the-world
  bounds validation, spawn/join, secure storage,
  notification/haptic/sensor paths, HardwareSessions:
  re-read; no new defect verified beyond the above.
  Unregistered-thread collection still skips safely
  (own stack top unknown), and YEV execution stays
  serialised by `g.mutex`, so worker-thread roots
  remain covered by the transient root slot.
- `memset(&g)` recreation race, call-depth counter
  global across threads, double/self-join of a Task,
  config-change rtl/night contract limit: design
  decisions named in closure50–54-d, still standing.
- `run_tool` has no timeout: a hung build tool hangs
  `mobile build` with piped output. A timeout risks
  killing legitimate slow d8/aapt2 runs on weak
  machines; left as-is, named here.
- `target_android` capped at 35 in `build_android`:
  raising it needs device proof at API 36, not done
  in this track.
- Destroyed-instance share/pick outcomes are dropped
  rather than delivered to the recreated instance
  (stale-instance guard, closure51-d); unchanged.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`, hardening flags), whole
  Java shim compiles with javac against android-34,
  AArch64 runtime assembles and exports the new
  symbols. Task-thread alt-stack crash recording,
  atomic-flag behaviour and the a11y set-text refusal
  need the next phone build.

## Evidence
- `scripts/check_closure55_d.py`: 0 failures, including
  checker-builtin parity for both runtimes, host logic
  test compile+run (109 checks), A11yTree host test
  (cycle broken once, self/orphan detached, 8000-node
  chain linked in 59 ms, surrogate cap), aapt2
  compile+link for percent/reference/padded app names,
  and app-copy template-sync checks for bridge + logic
  header + seven Java files.
- Defect reproduction before fixing: emitted AArch64
  asm called the undefined dnssec symbol; aapt2
  rejected the %-name, failed to link `@string/foo`,
  resolved `@android:string/ok` to a reference, and
  trimmed the padded name.
- Bridge `-O2 -Wall -Wextra -Werror
  -fstack-protector-strong -D_FORTIFY_SOURCE=2` clean
  on `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang` (NDK 26.3); Java shim
  javac vs android-34 (pre-existing deprecation notes
  only); AArch64 runtime assembles,
  `yev_rt_net_dnssec_last_status` defined (T),
  `yev_rt_android_thread_start` weak (w).
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 157 passed, 0 failed
  (includes the new `closure55d_android_string_value`
  test).
- Prior check scripts 49-d…54-d re-run sequentially
  after the fixes: 0 failures each. Two source-pattern
  assertions were superseded by these fixes and updated
  with the reason noted inline (53-d cycle-walk pattern;
  52-d set-text pattern kept by formatting).
- Outside-user trial with the fresh yevc: a program
  calling `net_dnssec_last_status()` now emits AArch64
  asm that defines the symbol; `mobile init` +
  `mobile android` for a %-named app generates the
  `formatted="false"` strings.xml.
