# Closure 63-d — runtime/Android quality, round 15

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the Java shim, the three
runtimes' exported surface, and `src/mobile_tools.rs`
template/manifest/permission generation at 426234e,
beyond closure48–62-d. This round also ran Android lint
(`NewApi`/`InlinedApi`, minSdk 21, against android-34)
over the shim — the compile checks alone cannot see
API-level errors. Each candidate verified in code (and,
where possible, on the host) before fixing. Additions
only; no app built or sent; generated copies under
`apps/*/android` were re-synced through the exact
`android_template_source` transform. No `std/` file and
no app YEV source was edited.

Check: `python3 scripts/check_closure63_d.py`
(0 failures; host logic test 137/137, Java host tests
26/26 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources).

## Fixed

### Java shim — API-level honesty (lint NewApi)
- `hostNodeInfo`/`nodeInfo` constructed
  `AccessibilityNodeInfo` with `new`. Those constructors
  are public only from API 30 (SDK `api-versions.xml`:
  `<init>(View)`/`<init>(View,int)` `since="30"`; lint
  flagged both): on API 21–29 every TalkBack query threw
  `NoSuchMethodError` in the app process. Both now use
  `AccessibilityNodeInfo.obtain(...)`, the public factory
  on every supported API (API 14/16+).
- `onRequestPermissionsResult` named
  `shouldShowRequestPermissionRationale` (API 23+)
  unguarded at minSdk 21. The only requester is the
  API 33+ notification prompt, so this was latent, but
  the callback no longer names a method that does not
  exist on API 21–22.
- The remaining lint NewApi errors are the biometric
  prompt calls in `YevHardwareSessions`, all behind the
  `biometricAvailability()` SDK ≥ 29 gate
  `startBiometric` checks first (closure56-d); lint
  cannot see through the gate. Verified by reading the
  call path, deliberately unchanged.

### Bridge / logic header — volume and gamepad keys
- Hardware volume keys were dead in-app: the bridge
  finishes every input event `handled=1`, neither the
  control nor the unicode mapping named
  VOLUME_UP/DOWN/MUTE, and NativeActivity input never
  reaches `Activity.onKeyDown` (whose default adjusts
  the volume). New host-tested `yev_key_volume_adjust`
  in the logic header; the bridge routes it to the
  shim's new `yevAdjustVolume`, which calls
  `AudioManager.adjustSuggestedStreamVolume` with
  `FLAG_SHOW_UI` (mute toggle gated to API 23+, where
  `ADJUST_TOGGLE_MUTE` exists). Hold-to-repeat is
  intended, like DEL.
- Gamepad `BUTTON_A`/`BUTTON_B` were dead while
  DPAD_CENTER/BACK (closure62-d) activate/go back.
  A now activates (13) and B goes back (27) in
  `yev_key_control`, repeat-suppressed like ENTER/BACK.
  Keycode values verified against the NDK `keycodes.h`.

### Template generation — mobile_tools.rs
- Generated `configChanges` still lacked `colorMode`
  (wide-gamut/HDR display change), `grammaticalGender`
  (API 34 locale preference) and `fontWeightAdjustment`
  (API 31 bold-text toggle — the very fact
  `YevActivity` reads for `OS_BOLD_TEXT` in
  `onConfigurationChanged`, which never fired because
  the activity was recreated instead). Added to the
  generated manifest and the three shipped app
  manifests (`android/app`, تطبيق خارجي, تطبيق خارجي); the list
  is now the complete SDK `configChanges` flag set
  (`attrs_manifest.xml`, android-34). aapt2 link at
  minSdk 21/target 34 verified.
- A declared-`bluetooth`-only app could never receive
  BLE scan results on any API: pre-31 the session
  returns `OUT_PERMISSION_DENIED` without a location
  grant (closure58-d check), and from API 31
  `BLUETOOTH_SCAN` without the `neverForLocation`
  assertion still requires `ACCESS_FINE_LOCATION` for
  results — neither was declarable through
  `bluetooth`. When (and only when) no location
  permission is declared, the manifest now asserts
  `android:usesPermissionFlags="neverForLocation"` on
  `BLUETOOTH_SCAN` and emits the legacy
  `ACCESS_FINE_LOCATION` capped at `maxSdkVersion=30`.
  An app that declares location keeps the uncapped
  grant and no assertion, so beacon-derived location
  stays possible for it. Rust-tested both ways.

## Audited, deliberately unchanged
- Runtime exported surface: `.globl` sets of the three
  runtimes re-diffed; x86-64 libc/syscall identical,
  AArch64 differs only by the documented platform
  DNS/IDNA/signature symbols and its libc variable
  shims. No new defect verified.
- Lint categories beyond NewApi (exported components,
  unsafe intent launch, PendingIntent mutability,
  notification permission, recycle, world-readable,
  cleartext, trust-manager/hostname-verifier): 0 errors
  over the shim + تطبيق خارجي manifest.
- Mouse-wheel scroll, media/headset keys: still no
  contract in `yev_android_touch`/the key mapping to
  deliver them honestly (closure62-d reasoning stands);
  not invented here.
- Providers, launcher, session policy, secure storage,
  render path, crash handler, hardware sessions:
  re-read; no new defect verified beyond the above.
  Design decisions named in closure50–62-d still stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  TalkBack on API 21–29, hardware volume keys, gamepad
  A/B, bold-text toggle without recreation, and BLE
  scan results for a bluetooth-only app need the next
  phone build. تطبيق خارجي as installed works and is
  unaffected by this round; every new path above is
  host-proven only.

## Evidence
- `scripts/check_closure63_d.py`: 0 failures, including
  obtain/rationale/volume/gamepad/configChanges/
  bluetooth-scan patterns, app-copy template-sync
  checks for bridge + logic header + seven Java files
  in both generated apps, host logic test compile+run
  (137 checks), Java shim javac vs android-34, Java
  host tests (a11y 26, session policy 10), bridge NDK
  clang arm64 + x86_64 API 21 `-Werror`, and aapt2
  compile+link+dump of the external-app manifest/resources
  (night theme variant present; complete configChanges
  list links at minSdk 21).
- Android lint (`NewApi`, minSdk 21, android-34
  classpath, minimal project in /tmp): before the fix
  12 errors — the two `AccessibilityNodeInfo`
  constructors, `shouldShowRequestPermissionRationale`,
  and 9 biometric calls behind the SDK ≥ 29 gate;
  after the fix only the 9 gated biometric errors
  remain (false positives, see above). A second lint
  pass over exported/unsafe-intent/PendingIntent/
  notification/recycle/cleartext categories: 0 errors.
- Prior check script 62-d re-run after the fixes:
  0 failures.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev63d-target`):
  `cargo fmt --check` clean, `cargo test --release`
  164 passed, 0 failed (includes the new
  `closure63d_bluetooth_scan_location_and_config_changes`
  test), `cargo build --release` clean.
- Outside-user trial with the fresh `yevc`: `mobile
  init` in a scratch directory declaring only
  `bluetooth`, `mobile android` generated
  `BLUETOOTH_SCAN` with
  `usesPermissionFlags="neverForLocation"`, legacy
  `ACCESS_FINE_LOCATION` capped at 30, and the
  complete configChanges list; the generated
  YevActivity/bridge carry `yevAdjustVolume` and
  `AccessibilityNodeInfo.obtain`. aapt2 compile+link
  of the generated manifest/resources at minSdk
  21/target 34 succeeded, and `aapt2 dump permissions`
  shows the flag and cap in the linked APK.
- Defect verification before fixing: constructor API
  levels read in the SDK `api-versions.xml` and
  confirmed by lint; the dead volume path read in
  `handle_input_event` (every event finished handled,
  no volume mapping, no Java `dispatchKeyEvent`);
  `configChanges` diffed against the full flag list in
  `attrs_manifest.xml`; the BLE scan gate read in
  `YevHardwareSessions.startBluetoothScan` against the
  `permission_info` table and the Android 12
  `neverForLocation` contract.
