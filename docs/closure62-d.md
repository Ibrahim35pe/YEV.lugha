# Closure 62-d — runtime/Android quality, round 14

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the Java shim
(`YevLauncher` in particular this round), and
`src/mobile_tools.rs` template/manifest/permission/iOS
generation at bd1079d, beyond closure48–61-d. Each
candidate verified in code (and, where possible, on the
host) before fixing. Additions only; no app built or
sent; generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform. No `std/` file and no app YEV source was
edited; the runtime assembly surface was re-diffed
(x86-64 vs AArch64 vs syscall) with no new defect
verified beyond the documented AArch64 platform-DNS
difference.

Check: `python3 scripts/check_closure62_d.py`
(0 failures; host logic test 135/135, Java host tests
26/26 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources).

## Fixed

### Bridge / logic header — navigation keys, RTL
- DPAD arrows and DPAD_CENTER were dead: the bridge
  mapped only DEL/ENTER/TAB/BACK/ESCAPE inline, while
  the UI defines MUI_KEY_LEFT/RIGHT/UP/DOWN
  (1001–1004) for exactly those keys, and Shift+Tab
  sent plain TAB, moving focus forward instead of
  MUI_KEY_SHIFT_TAB (1008). New host-tested
  `yev_key_control(keycode, meta)` in the logic header
  (DPAD_CENTER activates like ENTER and is
  repeat-suppressed like it; arrow repeats are
  intended, like DEL; Ctrl/Alt/Meta+Tab is a chord
  and commits nothing). Keycode values verified
  against the NDK `keycodes.h`.
- Kashmiri (`ks`, Arabic script) was missing from the
  bridge's inline RTL language list and laid out LTR.
  The list is now host-tested `yev_language_rtl()` in
  the logic header, with `ks` added.

### Java shim — YevLauncher
- An incoming intent's ClipData was dropped at the
  launcher hop (action/data/type/categories/extras
  and URI-grant flags were forwarded since
  closure58-d): a shared stream riding in ClipData
  lost its payload while its grant flags pointed at
  nothing. ClipData is now forwarded too.

### Template generation — mobile_tools.rs
- `BLUETOOTH_ADVERTISE` was checked by the session
  layer (`yev_hs_permission`, advertise variant,
  API 31+) but the `bluetooth` declaration never
  emitted it — the same never-grantable class as
  closure61-d's sensor permissions. It is now part
  of the `bluetooth` permission set.
- Generated `configChanges` lacked `mcc|mnc|
  touchscreen`: a SIM swap / carrier change or a
  stylus/touchscreen change recreated the activity,
  joining the bridge thread and rebuilding the app
  mid-session. Added to the generated manifest and
  to the three shipped app manifests (`android/app`,
  تطبيق خارجي, تطبيق خارجي). All three values are API 1, safe
  at minSdk 21; aapt2 link verified.
- iOS Info.plist emitted a usage-description key
  once per permission, so permissions sharing a key
  (`body_sensors` + `activity_recognition` →
  `NSMotionUsageDescription`, `location` +
  `location_approximate` →
  `NSLocationWhenInUseUsageDescription`) produced a
  duplicate plist dict key where one reason silently
  won. Each key now emits once, joining the distinct
  reasons.
- The iOS privacy manifest emitted one collected-
  data entry per declaration, so declarations
  mapping to one Apple type (`email` +
  `account_email`, `photos` + `videos`) duplicated
  the entry. Entries now merge by Apple type,
  OR-ing linked/tracking so a merge never
  under-declares.
- TOML basic-string escapes `\uXXXX`, `\UXXXXXXXX`,
  `\b` and `\f` were not decoded (only `\n \t \r`):
  a hand-written `name = "\u0645\u0647\u0627\u0645\u064a"`
  generated an app literally named `u0645u0647...`.
  One shared `toml_escape_char` now decodes the full
  TOML escape set in both scalar and array strings;
  malformed escapes keep the previous lenient
  behaviour. Rust-tested.

## Audited, deliberately unchanged
- Runtime exported surface: `.globl` sets of the
  three runtimes diffed; AArch64 differs only by the
  documented platform-DNS/IDNA/signature symbols and
  its libc variable shims. No new defect verified.
- Mouse-wheel scroll (`ACTION_SCROLL`): there is no
  wheel-delta contract in `yev_android_touch`
  (begin/end/move only); synthesising focus keys
  would move focus instead of scrolling, a larger
  lie. Left for a contract addition, not invented
  here.
- `STATE_INVALID` is already announced via
  `setContentInvalid` + error text; collection-item
  info was not added because no producer emits
  `ROLE_LISTITEM` today (dead code otherwise).
- Providers, session policy, secure storage, render
  path, crash handler, hardware sessions: re-read;
  no new defect verified beyond the above. Design
  decisions named in closure50–61-d still stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  DPAD/Shift+Tab navigation, SIM-change without
  recreation, ClipData share through the launcher,
  and the Kashmiri RTL seed need the next phone
  build; تطبيق خارجي as installed is unaffected by this
  round.
- iOS generation is file generation only (no
  macOS/Xcode here): the plist/privacy dedup is
  verified by Rust tests on the generated text, not
  by an Apple toolchain.

## Evidence
- `scripts/check_closure62_d.py`: 0 failures,
  including key-control/RTL/launcher/bluetooth/
  configChanges/iOS-dedup/TOML patterns, app-copy
  template-sync checks for bridge + logic header +
  seven Java files in both generated apps, host
  logic test compile+run (135 checks), Java shim
  javac vs android-34, Java host tests (a11y 26,
  session policy 10), bridge NDK clang arm64 +
  x86_64 API 21 `-Werror`, and aapt2 compile+link+
  dump of the external-app manifest/resources (night theme
  variant present; new configChanges values link).
- Prior check script 61-d re-run after the fixes:
  0 failures.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev62d-target`):
  `cargo fmt --check` clean, `cargo test --release`
  163 passed, 0 failed (includes the new
  `closure62d_bluetooth_advertise_ios_dedup_toml_escapes`
  test), `cargo build --release` clean.
- Outside-user trial with the fresh `yevc`: `mobile
  init` in a scratch directory, declared
  `bluetooth`/`body_sensors`/`activity_recognition`
  and `email` + `account_email`, `mobile android`
  generated a manifest with exactly one
  BLUETOOTH_ADVERTISE and `touchscreen|mcc|mnc` in
  configChanges; `mobile ios` generated one
  NSMotionUsageDescription joining both reasons and
  one EmailAddress privacy entry.
- Defect verification before fixing: the dead DPAD
  path read in `handle_input_event` against
  `MUI_KEY_*` in `std/mobile_ui.yev` and the NDK
  keycode constants; `BLUETOOTH_ADVERTISE` found by
  comparing `yev_hs_permission` against the
  `permission_info` table; duplicate iOS keys/entries
  read in `ios_info_plist`/`ios_privacy_manifest`
  against the shared usage keys and Apple type
  mapping; TOML escapes read in `toml_string`/
  `toml_string_list` against the TOML escape set.
