# Closure 61-d — runtime/Android quality, round 13

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevLauncher`, `YevA11yTree`, both providers,
`YevHardwareSessions`, `YevSessionPolicy`), and
`src/mobile_tools.rs` template/manifest/permission
generation at d26c812, beyond closure48–60-d. Each
candidate verified in code (and, where possible, on the
host) before fixing. Additions only; no app built or
sent; generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform. No `std/` file and no app YEV source was
edited.

Check: `python3 scripts/check_closure61_d.py`
(0 failures; host logic test 131/131, Java host tests
26/26 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources).

## Fixed

### Bridge / logic header — hardware keyboard
- Text-key mapping covered only A–Z/0–9/space/period/
  comma/minus and honoured Shift only for letters:
  Caps Lock typed lowercase, Shift+1 typed `1` not `!`,
  the numpad and every other punctuation key were dead,
  and Ctrl/Alt/Meta+letter **inserted the letter** into
  the focused field (Ctrl+C typed `c`). New host-tested
  `yev_key_unicode(keycode, meta)` in the logic header
  (US layout, Caps Lock XOR Shift, shifted digits/
  punctuation, numpad digits gated on Num Lock like
  `KeyEvent.getUnicodeChar`, shortcut chords commit no
  text); the bridge now calls it with the event meta
  state. Keycode/meta values verified against the NDK
  `keycodes.h`/`input.h`.

### Java shim — YevA11yTree / YevActivity (a11y)
- `findAccessibilityNodeInfosByText` ignored its
  `virtualViewId` scope and returned matches from the
  whole tree; the platform contract is the subtree
  rooted at that id. New `findByText(query, rootIndex)`
  (host = whole tree, unknown root = no matches),
  host-tested.
- `STATE_EXPANDED` and `STATE_REQUIRED` were computed
  by every app, carried in the tree format and parsed,
  then dropped in `nodeInfo`: an open dropdown/dialog
  and a required field announced exactly like a
  closed/optional one. One host-tested
  `stateDescriptionFor(node)` now maps switch/checkable/
  tab (as before) plus expanded (موسّع) and required
  (مطلوب); `nodeInfo` uses it on API 30+. No collapse
  action was advertised: `is_open` also covers modal
  dialogs, so a click-toggle would be a lie there.
- A tree parse racing `yevA11yChanged` wrote its
  pre-change tree back over the invalidation, serving
  the stale tree until the 250 ms TTL expired; and the
  cache timestamp was taken before the parse, so a slow
  parse expired immediately. Invalidation-generation
  guard + post-parse timestamp.
- Export `OutOfMemoryError` read as `NOT_FOUND` while
  import OOM (closure58-d) reads as `TOO_BIG`; same
  failure now has the same name. (The closure58-d check
  script's source-pattern assertion was updated to the
  new two-catch form, as prior batches did for evolved
  assertions.)

### Java shim — YevHardwareSessions (shipped template,
still not wired, as documented in its header)
- The location listener implemented only
  `onLocationChanged`/`onProviderDisabled`.
  `LocationListener`'s default methods exist only on
  newer Android: `onProviderEnabled`/`onStatusChanged`
  are API 1 interface methods with no default on
  API 21–29 (minSdk 21; verified in the SDK
  `api-versions.xml` and by `javap` on android-34), so
  the framework calling either threw
  `AbstractMethodError` in the app process on older
  devices. The whole interface is now implemented
  explicitly (provider re-enabled reports `OUT_OK`,
  batched fixes deliver per fix, flush/status are
  no-ops).
- A null location fix NPE'd in the callback (the
  NFC/sensor null guards landed in closure60-d; this
  one was missed).

### Java shim — providers / launcher
- Both providers' `getType` bypassed the resolve-path
  caps (255-char name / 512-char share path) and
  lowercased/copied a caller-supplied segment of any
  length on the provider binder thread. Over-cap names
  now answer `application/octet-stream` uncopied.
- `YevLauncher.readFile` checked its 4096-byte cap
  before writing a whole 1024-byte chunk, so up to
  5119 bytes were read/copied; the cap is now exact.

### Template generation — mobile_tools.rs
- The bridge's permission-gated sensors check
  `BODY_SENSORS` (heart rate) and
  `ACTIVITY_RECOGNITION` (step counter) in
  `yev_sens_permission`, but the permission table had
  no way to declare either: declaring `body_sensors`
  was refused as unknown, so an app using those
  sensors could never be granted. Both are now
  declarable (with `heart_rate`/`step_counter`
  aliases, iOS motion usage key, health implied data,
  and the heartrate/stepcounter/stepdetector
  `uses-feature` entries, `required=false`).
- Permission dedup keyed on the raw declared name, so
  aliases of one permission (`mic` + `microphone`)
  both reached the manifest as duplicate
  `<uses-permission>` entries; and distinct
  declarations sharing one Android permission
  (`location` + `location_approximate` → COARSE) also
  duplicated it. Dedup is now by normalized name
  (keeping a declaration that carries a reason) and
  each Android permission emits once. Rust-tested.
- Generated `configChanges` lacked `keyboard` and
  `navigation`: attaching a Bluetooth keyboard (or a
  d-pad/trackball appearing) recreated the activity,
  joining the bridge thread and rebuilding the app
  mid-session. Added to the generated manifest and to
  the three shipped app manifests (`android/app`,
  تطبيق خارجي, تطبيق خارجي); the legacy plain-NativeActivity
  `android/AndroidManifest.xml` was left as is.

## Audited, deliberately unchanged
- Runtime exported surface and the three runtimes:
  re-read beyond closure48–60-d spot checks; no new
  defect verified this round beyond the bridge input
  path above.
- Sensor `setEventRate` failure is still ignored after
  a successful enable (the callback rate limit bounds
  delivery; reporting the sensor unavailable for a
  rate-only failure would be the larger lie).
- `is_open` expanded state is announced, not made
  actionable (modal dialogs share the bit; see above).
- Providers, session policy, secure storage, render
  path, crash handler: re-read; no new defect verified
  beyond the above. Design decisions named in
  closure50–60-d still stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules): the
  hardware-keyboard mapping, TalkBack subtree search
  and expanded/required announcements, the location
  listener on API 21–29, and BT-keyboard attach without
  recreation need the next phone build; تطبيق خارجي as
  installed is unaffected by this round.
- Expanded/required announcements ride the API 30+
  state description (same gate the existing switch/
  checkable/tab states already used); pre-30 TalkBack
  still gets the clickable toggle and label.

## Evidence
- `scripts/check_closure61_d.py`: 0 failures,
  including key-mapping/a11y/location/provider/
  launcher/permission/configChanges patterns, app-copy
  template-sync checks for bridge + logic header +
  seven Java files in both generated apps, host logic
  test compile+run (131 checks), Java shim javac vs
  android-34, Java host tests (a11y 26, session policy
  10), bridge NDK clang arm64 + x86_64 API 21
  `-Werror`, and aapt2 compile+link+dump of the external-app
  manifest/resources (night theme variant present).
- Prior check scripts 49-d…60-d re-run sequentially
  after the fixes: 0 failures each (one evolved
  source-pattern assertion in 58-d updated, above).
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 162 passed, 0 failed
  (includes the new
  `closure61d_sensor_permissions_and_dedup` test).
- Outside-user trial with the fresh `yevc`: `mobile
  init` in a scratch directory, declared
  `body_sensors`/`activity_recognition`/`mic`+
  `microphone`, `mobile android` generated a manifest
  with BODY_SENSORS + ACTIVITY_RECOGNITION and exactly
  one RECORD_AUDIO, `keyboard|navigation` in
  configChanges; `mobile check` correctly demanded the
  iOS motion usage description for the new permissions.
- Defect verification before fixing: the key mapping
  read in `handle_input_event` against the NDK
  keycode/meta constants; the a11y scope/state drops
  read in `YevNodeProvider`/`nodeInfo` against the
  apps' state-bit computation; the location-listener
  interface checked in SDK `api-versions.xml` +
  `javap`; the undeclared sensor permissions found by
  comparing `yev_sens_permission` against the
  `permission_info` table; duplicate manifest entries
  read in `dedup_permissions`/the manifest writer.
