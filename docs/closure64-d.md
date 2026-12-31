# Closure 64-d — runtime/Android quality, round 16

Audit of the Android bridge (`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the Java shim, and
`src/mobile_tools.rs` template/manifest/permission
generation at 219b411, beyond closure48–63-d. Each
candidate verified in code (and, where possible, on the
host) before fixing. Additions only; no app built or
sent; generated copies under `apps/*/android` were
re-synced through the exact `android_template_source`
transform. No `std/` file and no app YEV source was
edited.

Check: `python3 scripts/check_closure64_d.py`
(0 failures; host logic test 138/138, Java host tests
29/29 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21,
`-Wall -Wextra -Werror`, aapt2 compile+link of the
تطبيق خارجي manifest/resources).

## Fixed

### Java shim — locale honesty, a11y class
- The crash-report dialog (`YevLauncher`) and the
  TalkBack state description (`YevA11yTree.
  stateDescriptionFor`: On/Off, Done, Selected,
  Expanded, Required) were Arabic in every generated
  app. The template transform localises the
  notification/share strings to English but never
  reached these two files, so the one screen meant to
  be photographed and sent to the developer — and
  every spoken switch/tab state — was Arabic on a
  non-Arabic phone. Host-reproduced before fixing
  (English default locale still produced the Arabic
  state word). Both are now locale-aware: Arabic
  stays for Arabic locales (تطبيق خارجي/تطبيق خارجي on an
  Arabic phone are unchanged), English otherwise,
  matching the rest of the generated template.
  Host-tested in both locales.
- `ROLE_PROGRESSBAR` announced class
  `android.widget.SeekBar`, telling TalkBack the node
  is adjustable; no scroll/adjust action is
  advertised or implemented for it. It now reports
  `android.widget.ProgressBar`; sliders keep SeekBar.

### HardwareSessions — permission honesty
- `startSensor(TYPE_STEP_DETECTOR)` never checked
  `ACTIVITY_RECOGNITION`: the step detector needs
  the same API 29+ grant as the step counter
  (closure59-d checked only the counter), so it
  registered, reported OUT_OK and silently never
  delivered a step. Checked the same way now.
- BLE scan sightings deliver the device address,
  which needs `BLUETOOTH_CONNECT` from API 31
  (closure52-d caught the callback
  SecurityException) and `BLUETOOTH` pre-31 — but
  that was only discovered on the first sighting.
  With SCAN granted and CONNECT denied the scan
  started, reported OUT_OK, and ran indefinitely
  sighting nothing it could report. Both are now
  refused up front with OUT_PERMISSION_DENIED, like
  SCAN/ADMIN already were.
- Biometric availability checks `BIOMETRIC_STRONG`
  (API 30+) but the prompt defaulted to
  `BIOMETRIC_WEAK`, so a weak face unlock satisfied
  a session the decision layer believed was
  strong-only. The prompt now sets
  `setAllowedAuthenticators(BIOMETRIC_STRONG)` on
  API 30+ (method `since="30"` in the SDK
  `api-versions.xml`); below that
  `canAuthenticate()` has no strength split.
- `playPcm` called `stopPlayback()` before the
  `getMinBufferSize` check, so a restart the device
  could not serve killed the live playback and then
  reported OUT_UNAVAILABLE — the closure60-d
  location order, still present here. Validation
  now runs first; only a servable restart replaces
  the current playback.

### Template generation — mobile_tools.rs
- `background_location` declared alone could never
  be granted: Android (API 29+) auto-denies a
  background request until a foreground location
  grant exists, and iOS Always authorization needs
  the WhenInUse usage key — the generated
  manifest/plist contained neither, with no named
  error. Generation now refuses a background-only
  declaration by name, requiring `location`,
  `location_precise` or `location_approximate`
  alongside it (silently adding an undeclared
  foreground grant would expand the declared
  permission set). Rust-tested both ways. The
  outside-user trial below caught `mobile init`
  scaffolding the manifest directly, bypassing
  `ensure_generatable`; the check is now shared by
  both paths and init refuses before writing.

### Bridge / logic header — input
- `SYSTEM_NAVIGATION_LEFT/RIGHT/UP/DOWN`
  (280–283, TV / system-navigation remotes; values
  verified against the NDK `keycodes.h`) were
  consumed (`handled=1`) and mapped nowhere. They
  are the same four directions as DPAD and now map
  to the same MUI arrow codes (1001–1004) in
  `yev_key_control`, host-tested.

### Providers
- `YevShareProvider.mimeForPath` fell through to
  `application/octet-stream` for common share types
  (svg, heic, avif, csv, md, html, wav, m4a, opus,
  ogg, webm, mov) that `YevFileProvider`
  (MimeTypeMap) names correctly, so the same file
  previewed through one provider and was refused as
  unknown through the other. The list now covers
  them.

## Audited, deliberately unchanged
- Predictive back: `target_android` is capped at 35
  and the KEYCODE_BACK dispatch change is tied to
  target 36 / the opt-in flag, so in-app back is
  not silently unplugged at any generatable target.
  Verified against the Android 15/16 behaviour
  changes; no manifest change made.
- Slider TalkBack adjustment: advertising
  ACTION_SCROLL_* for sliders would be a lie today —
  the native action scrolls the nearest scrollable
  ancestor, it does not adjust the slider (read in
  the app contract). Left unadvertised; adjusting
  needs a contract addition in the app/std layer,
  not invented here.
- Mouse wheel / media / brightness keys: still no
  honest contract to deliver them (closure62/63-d
  reasoning stands).
- Providers, session policy, secure storage, render
  path, crash handler, lifecycle callbacks:
  re-read; no new defect verified beyond the above.
  Design decisions named in closure50–63-d still
  stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  English-locale crash dialog and TalkBack state,
  step-detector permission outcome, BLE
  CONNECT-denied refusal, strong-only biometric
  prompt, and system-navigation keys need the next
  phone build. تطبيق خارجي as installed works and is
  unaffected by this round; every new path above is
  host-proven only.
- HardwareSessions remains compile-verified and
  unwired (closure36-c status unchanged).

## Evidence
- `scripts/check_closure64_d.py`: 0 failures,
  including locale/progressbar/step-detector/BLE/
  biometric/playPcm/background-location/system-nav/
  mime patterns, app-copy template-sync checks for
  bridge + logic header + seven Java files in both
  generated apps, host logic test compile+run
  (138 checks), Java shim javac vs android-34, Java
  host tests (a11y 29, session policy 10), bridge
  NDK clang arm64 + x86_64 API 21 `-Werror`, and
  aapt2 compile+link+dump of the external-app
  manifest/resources.
- Prior check script 63-d re-run after the fixes:
  0 failures.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev64d-target`):
  `cargo fmt --check` clean, `cargo test --release`
  165 passed, 0 failed (includes the new
  `closure64d_background_location_needs_foreground`
  test), `cargo clippy --release --all-targets`
  clean, `cargo build --release` clean.
- Outside-user trial with the fresh `yevc`:
  `mobile init` declaring only
  `background_location` is refused by name before
  any file is written; with `location` declared
  alongside it, init + `mobile android` generate a
  manifest with both grants and a launcher carrying
  the locale-aware crash dialog.
- Defect verification before fixing: Arabic strings
  enumerated across all template sources against
  the `android_template_source` replacement list
  (launcher/a11y strings absent), and
  `stateDescriptionFor` host-run under an English
  default locale returning the Arabic word;
  step-detector grant read against the
  motion-sensors permission contract; BLE address
  permission from the closure52-d callback evidence
  re-read in `startBluetoothScan`;
  `setAllowedAuthenticators` API level read in
  `api-versions.xml`; background-location
  foreground-first rule read against the Android
  location-permissions guide; SYSTEM_NAVIGATION
  values read in the NDK `keycodes.h`.
