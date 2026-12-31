# Closure 60-d — runtime/Android quality, round 12

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevLauncher`, `YevA11yTree`, both providers,
`YevHardwareSessions`, `YevSessionPolicy`), the three
runtimes' exported surface, and `src/mobile_tools.rs`
template generation at 77aac46, beyond closure48–59-d.
Each candidate verified in code (and, where possible, on
the host) before fixing. Additions only; no app built or
sent; generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform. No `std/` file and no app YEV source was
edited; `src/mobile_tools.rs` changed only for the
export-name transform and its template test.

Check: `python3 scripts/check_closure60_d.py`
(0 failures; host logic test 126/126, Java host tests
21/21 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources).

## Fixed

### Java shim — YevA11yTree / host
- `parse` measured an overlong line only after
  `substring` had copied it whole: one malformed line
  (the native copy allows 64 MiB) was still allocated
  in full on the TalkBack binder thread before the
  closure59-d 16384-char skip ran. The line is now
  measured in place and copied only when it will
  actually be parsed.
- `findByText` lowercased every node's label and value
  on every TalkBack search — up to 8192 nodes × 4096
  chars of allocation per query on a binder thread.
  Matching is now allocation-free `regionMatches`
  case folding (still locale-independent, the
  closure53-d Turkish I/i concern).
- `hostNodeInfo` advertised only `tree.root()` as the
  host's child. Orphans and cycle members are detached
  to roots by `parse`, so a malformed/stale tree could
  have several roots and every later subtree was
  unreachable to TalkBack. New `roots()`; the host
  advertises all of them. Host-tested with a
  multi-root tree and case-insensitive search.

### Java shim — YevLauncher
- `proceed()` wrote the starting marker, then a failed
  `startActivity` (caught since closure54-d) left it
  in place: the next launch showed a false "died while
  starting" crash report for a start that never
  happened. The marker is now truncated on that path.

### Java shim — YevHardwareSessions (shipped template,
still not wired, as documented in its header)
- A Bluetooth scan sighting that threw
  `SecurityException` (address needs BLUETOOTH_CONNECT
  on API 31+) delivered `OUT_PERMISSION_DENIED` but
  left the scan live: every later sighting
  re-delivered the outcome, and `activeKinds` kept
  reporting a working scan that could never report an
  address. The session now ends and delivers once.
- A null NFC tag and a null sensor event/values
  NPE'd inside their callbacks; both are guarded.
- Input validation order/honesty, continuing the
  closure59-d null checks: negative/NaN/infinite
  location cadence reached `requestLocationUpdates`
  only after `stopLocation()` had torn down the live
  subscription (a bad restart killed a working
  session); an out-of-range audio sample rate read as
  `OUT_UNAVAILABLE` instead of the caller error
  `playPcm` already names; video-recording inputs
  were checked after permission/BUSY and uncapped, so
  absurd sizes/rates reached
  `MediaRecorder.prepare()`. All now validate first
  with named outcomes and caps far above phone
  hardware (7680×4320, 100 Mbit/s, 240 fps).

### Bridge / logic header
- `refresh_sensors` trusted the app's wanted mask
  raw: a mask with only unknown bits (or negative)
  started the sensor thread, enabled nothing,
  reported no status, and the same-mask early return
  then treated that dead thread as live forever. New
  host-tested `yev_sens_wanted_mask` sanitises to the
  std types that exist (1..13).
- An empty announcement queued ahead of real ones
  stopped `drain_announcements`, leaving later
  announcements unsaid until the next flag word.
  Empty entries are skipped; the batch stays bounded
  at 8 polls (poll also returns "" for none, which
  cannot be told apart at this boundary).
- `nativeFileResult` passed `op`/`outcome` through
  unvalidated, and the apps treat an unknown op with
  `OUTCOME_OK` as an import — a stale/forged delivery
  could import text nobody picked. New host-tested
  `yev_file_result_valid` (ops 1..3, known outcomes)
  gates the entry.
- A warm intent carrying both a data URI and a
  notification route (the launcher forwards data +
  extras together) silently dropped the route behind
  an `else if`. Both allow-listed inputs are now
  delivered, like shared text already was.

### Template generation
- The SAF export default file name was
  `yev-tasks.txt` in every generated app — تطبيق خارجي and
  تطبيق خارجي exported under the Tasks name. The template
  transform now rewrites it to `<scheme>.txt`
  (`external-app.txt` / `external-app.txt` in the synced copies),
  and the parameterised-template test asserts no
  `yev-tasks` leak. Prior check scripts' template-sync
  transforms (49-d…59-d) gained the same replace;
  two evolved source-pattern assertions (52-d video
  guard, 53-d a11y locale, 59-d line bound) were
  updated to the new forms.

## Audited, deliberately unchanged
- Runtime exported surface: x86-64 libc/syscall label
  sets still differ only by `yev_libc_capture_args`;
  AArch64 differs by its documented platform helpers.
  Spot-checked `yev_rt_sleep_ms` (EINTR remainder),
  `yev_rt_input` (4096 cap, CR strip), `yev_rt_env`,
  `yev_rt_os_random` (cap + EINTR loop),
  `yev_rt_list_resize` / `yev_rt_string_slice`
  (closure56-d overflow guards intact): no new defect
  verified. `yev_rt_input`'s byte-at-a-time read and
  line-splitting at 4096 are documented behaviour,
  not changed in assembly this round.
- App-side clamping already covers OS-settings values
  (font scale range, safe-area clamps, `os_bits & 255`)
  and a11y action indices, so no duplicate bridge
  clamp was added there.
- Providers, session policy, secure storage, render
  path, crash handler, manifest generation: re-read
  beyond closure48–59-d; no new defect verified
  beyond the above.
- Design decisions named in closure50–59-d still
  stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules): the
  multi-root TalkBack tree, launcher marker clearing,
  Bluetooth/NFC/sensor callback guards and the
  warm-intent route+URI delivery need the next phone
  build; تطبيق خارجي as installed is unaffected by this
  round.

## Evidence
- `scripts/check_closure60_d.py`: 0 failures,
  including a11y parse/search/roots patterns, launcher
  marker, hardware validation/permission patterns,
  bridge guard patterns, per-app export names,
  app-copy template-sync checks for bridge + logic
  header + seven Java files in both generated apps,
  host logic test compile+run (126 checks), Java shim
  javac vs android-34, Java host tests (a11y 21,
  session policy 10), bridge NDK clang arm64 + x86_64
  API 21 `-Werror`, and aapt2 compile+link+dump of
  the external-app manifest/resources (night theme variant
  present).
- Prior check scripts 49-d…59-d re-run sequentially
  after the fixes: 0 failures each (template-sync
  transforms and the three evolved assertions above
  updated).
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 161 passed, 0 failed
  (includes the widened
  `android_template_is_parameterised_not_tasks`
  export-name assertion). Fresh `yevc mobile init`
  in a scratch directory generates the per-app export
  name (`notes.txt` for org.sample.notes, no
  `yev-tasks`); `yevc mobile check` passes
  (0 errors/warnings).
- Defect verification before fixing: the substring-
  before-length-check and per-query lowercasing read
  in `YevA11yTree.parse`/`findByText` against the
  64 MiB native copy cap and the 8192×4096 node/text
  caps; multi-root reachability read against parse's
  orphan/cycle detach; the launcher marker read
  against `proceed()`'s write-then-start order; the
  Bluetooth outcome spam read against the live
  `scanCallback`; location teardown order read in
  `startLocation`; the sensor-mask, file-result and
  warm-route paths read in the bridge against the
  apps' import fall-through and the launcher's
  data+extras forwarding; the export name found by
  grepping the generated app copies.
