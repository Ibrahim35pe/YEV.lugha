# Closure 67-d — runtime/Android quality, round 19

Audit of the runtime/Android bridge/template at
53191db, beyond closure48–66-d: ANR/deadlock
classes, accessibility guards, lifecycle,
permission truth, JNI UTF-8/exception handling,
caps, template generation, and the closure66-d
remainders (AArch64 IDNA non-ASCII). Each candidate
verified in code (and, where possible, on the host)
before fixing. Additions only; no app built or
sent; generated copies under `apps/*/android` were
re-synced through the exact
`android_template_source` transform. No `std/` file
and no app YEV source was edited.

Check: `python3 scripts/check_closure67_d.py`
(0 failures; host logic test 142/142, Java host
tests 31/31 + 10/10, Java shim compiles against
android-34, bridge compiles with NDK clang arm64 +
x86_64 at API 21 `-Wall -Wextra -Werror`, AArch64
runtime assembles with NDK clang, aapt2
compile+link of the تطبيق خارجي manifest/resources).

## Fixed

### HardwareSessions — failed restart killed the live session (rest)
- closure66-d fixed openMedia's synchronous open,
  Bluetooth scan, sensor and NFC. The same order
  was still present in three places:
  `startLocation` removed the live subscription
  before `requestLocationUpdates`, so a refused
  restart (provider vanished / permission revoked
  between the checks and the request) killed a
  working subscription and reported `OUT_ERROR`;
  `playPcm` stopped the live playback before track
  construction, state check, `write()` and marker
  setup (closure64-d had moved only the buffer-size
  check ahead of the stop); and `openMedia` stopped
  the old playback before `prepareAsync`, so an
  async prepare failure (unreachable host,
  unsupported codec, grant revoked after
  `setDataSource`) silenced a working player.
  Location now requests first and restores the old
  listener as live on failure; playPcm builds and
  loads the new track before stopping anything;
  openMedia prepares the new player as
  `pendingMediaPlayer` while the live playback
  keeps playing and promotes it only once prepared
  (a pause requested during prepare is honoured at
  promotion; `stopPlayback` releases the pending
  player too; a superseded pending player is
  released and identity-gated).
- Biometric terminal callbacks delivered
  unconditionally: a prompt cancelled and replaced
  still delivered its stale error to the old caller
  (every other session drops stale callbacks by
  identity), and the negative button plus a
  following error 13 could each deliver — the
  second as `OUT_ERROR`, although the logic header
  maps 13 (NEGATIVE_BUTTON, no public framework
  constant) to CANCELLED. One delivery per prompt,
  only while it is the live one;
  `cancelBiometric()` delivers nothing, like the
  other `stop*` calls.

### Permission truth — biometric/NFC/Bluetooth capability
- `yev_adapter_capability` returned READY for
  biometric and NFC at every permission state:
  they have no *runtime* permission, but they do
  have a manifest one (`USE_BIOMETRIC` / `NFC`,
  install-time), so an app declaring neither was
  told READY for sessions the framework then
  refuses (`enableReaderMode` / `authenticate`
  throw `SecurityException`) — the closure66-d
  Bluetooth truth class. `yev_hs_capability_from_facts`
  likewise assumed both grants. New fact bits
  `YEV_FACT_BIOMETRIC_PERM` (32768) and
  `YEV_FACT_NFC_PERM` (65536), probed by the bridge
  like the other permission facts; a declared
  install-time grant reads GRANTED, so correctly
  declared apps are unchanged. Playback (no
  permission ever) still reads READY.
- Pre-API-31 Bluetooth capability said READY with
  the legacy scan/connect pair but no location
  grant, although scan *results* are location-gated
  there and the session refuses without one
  (closure58-d). A location fact (fine or coarse)
  is now also required below API 31.
- The `std/device_adapters.yev` /
  `std/hardware_sessions.yev` mirrors have the same
  assumed grants (and the Bluetooth OR named in
  closure66-d); they are std-track files, not
  edited here, named so the mirrors converge.

### Logic header — px_to_dp wrap, legacy Yiddish
- `yev_px_to_dp` cast its int64 quotient to `int`
  unclamped — the closure66-d letterbox class,
  still present here: host-verified
  `yev_px_to_dp(INT_MAX, 1) == -1000` and
  `yev_px_to_dp(INT_MIN, 1) == 0`. It now clamps in
  int64; results are unchanged for every real
  density.
- `yev_language_rtl` handled the legacy Hebrew
  code `iw` but not the legacy Yiddish code `ji`,
  which Android's Java locale still reports (like
  `iw`/`in`); a Yiddish phone laid out LTR.

### Template — Java-reserved app ids, version-code cap
- `valid_android_id` accepted a Java reserved word
  as a segment (`com.example.class`,
  `com.new.app`): generation then emitted
  `package com.example.class;` into every shim
  file, which javac rejects ("<identifier>
  expected", host-verified) — a declared-valid id
  produced an unbuildable app with the failure far
  from its cause. Reserved segments (JLS keywords
  + true/false/null) are now refused at
  init/check/generate; contextual keywords
  (var/record/yield/sealed/permits) are legal
  package segments and stay allowed.
- `--version-code` was checked only `>= 1`, so
  `3000000000` was accepted and failed much later
  in aapt2 ("invalid android:versionCode",
  host-verified) after the whole build. The store
  maximum 2100000000 is now enforced at parse and
  at build validation.

### Runtime — AArch64 IDNA punycode decode validation
- The closure66-d label-shape check still accepted
  A-labels x86-64 UTS #46 rejects (host-verified
  against the x86-64 runtime): incomplete punycode
  (`xn--zzzz.com`, `xn--999.com`, `xn--a-b.com`,
  `xn--a--b.com` → `[]` on x86-64), encodings
  decoding to control codepoints (`xn--abc.com` →
  U+0082 U+0081 U+0080, `xn--aaa.com` → U+0080×3)
  and to a hyphen-edged label
  (`xn--bcher--kva.ch`). The `xn--` encoding is now
  punycode-decoded (RFC 3492, overflow-bounded)
  and the decoded label sanity-checked: at least
  one non-ASCII codepoint, no hyphen edge, ASCII
  part LDH, no controls, surrogates, U+FFFD,
  noncharacters or private-use codepoints. Valid
  A-labels (`xn--9ca`, `xn--fiq228c`,
  `xn--bcher-kva`, `xn--fa-hia`, uppercase forms)
  still pass, as on x86-64. The decode algorithm
  was verified in a host mirror against the x86-64
  oracle cases and valid A-labels before
  transcription; the AArch64 path itself is
  assemble-verified (no AArch64 executor here),
  the same proof level as closure65/66-d.
- Non-ASCII label *encoding* remains the declared
  AArch64 gap, deliberately: encode-only punycode
  without the UTS #46 mapping/validation tables
  would resolve mapped or disallowed names
  (fullwidth, snowman, bidi violations) to a
  *different* domain instead of failing, which is
  worse than the current refusal. `std/net.yev`'s
  UTS #46 layer covers non-ASCII IDNA in YEV
  itself on AArch64. Full IDNA2008
  derived-property/bidi/joiner validation of
  decoded labels (e.g. `xn--n3h`, ☃, still accepted
  here and refused by the resolver path) remains
  the narrowed remainder.
- Runtime symbol parity re-audited: x86-64 libc vs
  syscall identical (258 symbols); AArch64 differs
  only by the known declared set (x86-64-only
  DNSSEC/IDNA-encode/signature harness symbols;
  AArch64 stdio/errno vars).

## Audited, deliberately unchanged
- Accessibility event guards, TalkBack tree
  parse/caps/KMP search, provider containment and
  typed-open, launcher crash dialog, session
  policy, secure storage, render path, crash
  handler, lifecycle callbacks, JNI modified-UTF-8
  transcoding and exception discipline: re-read;
  design decisions named in closure50–66-d still
  stand, no new defect verified beyond the above.
- Heading `level` is parsed from the semantic tree
  but not surfaced: `AccessibilityNodeInfo` has no
  heading-level API (only the API 28+ heading
  flag, already set), so there is nothing truthful
  to map it to.
- SAF import of non-UTF-8 text replaces malformed
  sequences (Java `String` UTF-8 decode) rather
  than refusing the file; the picker is
  `text/plain` and the app validates the imported
  format, so this stays a lenient-import decision,
  not a silent-corruption path into storage.
- `std/hardware_sessions.yev` /
  `std/device_adapters.yev` capability mirrors:
  see Permission truth above; std-track files,
  named for the owning track.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  HardwareSessions restart order and pending-media
  promotion, biometric single-delivery, the new
  permission facts, and the AArch64 IDNA decode
  refusals need the next phone build. تطبيق خارجي as
  installed works and is unaffected; every new
  path above is host-proven only. AArch64 has no
  qemu here, so the IDNA decode is
  assemble-verified plus algorithm-mirror-verified,
  as stated above.
- AArch64 IDNA non-ASCII encoding and full
  derived-property/bidi/joiner validation of
  decoded A-labels (`xn--n3h` class): the declared
  gap stands, narrowed as above.
- HardwareSessions remains compile-verified and
  unwired (closure36-c status unchanged).

## Evidence
- `scripts/check_closure67_d.py`: 0 failures,
  including HardwareSessions/logic/bridge/template/
  IDNA patterns, the punycode-decode algorithm
  mirror against oracle cases, runtime symbol
  parity, app-copy template-sync checks for bridge
  + logic header + seven Java files in both
  generated apps, host logic test compile+run
  (142/142), both x86 runtimes assembling, Java
  shim javac vs android-34, Java host tests
  (a11y 31/31, session policy 10/10), bridge NDK
  clang arm64 + x86_64 API 21 `-Werror`, AArch64
  runtime assembling with NDK clang, and aapt2
  compile+link of the external-app manifest/resources.
- Defect verification before fixing: logic probe
  (`yev_px_to_dp(INT_MAX,1) == -1000`,
  `yev_language_rtl("ji") == 0`, biometric/NFC
  capability READY at UNKNOWN, pre-31 Bluetooth
  READY without a location fact); javac rejecting
  `package com.example.class;`; aapt2 rejecting
  `android:versionCode="3000000000"`; IDNA cases
  run against the x86-64 runtime (`xn--abc.com`/
  `xn--zzzz.com`/`xn--a-b.com`/
  `xn--bcher--kva.ch` → `[]`,
  `xn--9ca.com`/`xn--fiq228c.com`/
  `xn--bcher-kva.ch` accepted) and the decode
  mirror checked against valid A-labels for
  Arabic/Chinese/Japanese/Korean/Greek/Russian/
  Indic labels with none rejected.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev67d-target`,
  `-j2`): `cargo fmt --check` clean, `cargo test
  --release` 166 passed / 0 failed, `cargo clippy
  --release --all-targets` clean, `cargo build
  --release` clean. `yevc mobile android` on a copy
  of تطبيق خارجي regenerated a manifest, rules file,
  Java shim and bridge byte-identical to the
  re-synced app copy (the only diff in the tree is
  the pre-existing closure55-d `formatted="false"`
  strings drift, untouched here), `yevc mobile
  check` on it reports 0 errors, `mobile init
  --id com.example.class` and `mobile build
  --version-code 3000000000` are refused with named
  errors. Prior check script 66-d re-run after the
  fixes: 0 failures.
