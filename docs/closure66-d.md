# Closure 66-d — runtime/Android quality, round 18

Audit of the runtime/Android bridge/template at
1009b33, beyond closure48–65-d: ANR/deadlock classes,
accessibility guards, lifecycle, permission truth,
JNI UTF-8/exception handling, caps, template
generation, and the closure65-d remainders (AArch64
IDNA non-ASCII). Each candidate verified in code
(and, where possible, on the host) before fixing.
Additions only; no app built or sent; generated
copies under `apps/*/android` were re-synced through
the exact `android_template_source` transform. No
`std/` file and no app YEV source was edited.

Check: `python3 scripts/check_closure66_d.py`
(0 failures; host logic test 142/142, Java host
tests 31/31 + 10/10, Java shim compiles against
android-34, bridge compiles with NDK clang arm64 +
x86_64 at API 21 `-Wall -Wextra -Werror`, AArch64
runtime assembles with NDK clang, aapt2
compile+link of the تطبيق خارجي manifest/resources
including the new data-extraction rules).

## Fixed

### Accessibility — text search ANR class
- `YevA11yTree.findByText` matched by
  `regionMatches` at every offset of every node's
  label/value: O(text × query) per node. At the
  existing caps (4096-char field, 512-char query,
  8192 nodes) a label of `'a'×4096` against a query
  of `'a'×511+'b'` measured **12.2 s for 2000 nodes
  on the host** (~50 s at the node cap), on the
  TalkBack binder thread — the closure55/65-d ANR
  class, still present in the matcher itself. The
  search is now KMP over case-folded chars, linear
  in the text, failure table built once per query.
  Host-tested adversarially (same inputs, no-match
  and match) plus fold equivalence for Kelvin sign,
  long s, and dotless i. The a11y event guards
  themselves were re-read: every send/announce
  still checks `isEnabled()` first and swallows the
  off-race (closure45) — no unconditional
  accessibility event exists in the shim.

### HardwareSessions — failed restart killed the live session
- The closure60-d (location) / closure64-d (playPcm)
  restart order was still violated in four places:
  `openMedia` stopped the live playback before
  `setDataSource`, so an unopenable URI/grant killed
  playing media and then reported `OUT_ERROR`;
  `startBluetoothScan` stopped the live scan before
  `startScan`; `startSensor` unregistered the live
  listener before `registerListener`; and
  `startNfcReader` replaced the session token before
  `enableReaderMode`, so a failed restart gated off
  the still-registered old callback and then
  reported idle with reader mode still enabled. All
  four now configure/start the new session first and
  only replace the old one on success; a failed
  restart changes nothing.

### Permission truth — Bluetooth capability
- `yev_hs_capability_from_facts` read Bluetooth as
  granted with **either** `BLUETOOTH_SCAN` **or**
  `BLUETOOTH_CONNECT`, so capability said READY for
  a session `startBluetoothScan` refuses without
  both (closure64-d: sightings report addresses).
  Host-verified: scan-only and connect-only both
  returned `YEV_CAP_READY`. Both are now required.
  The `std/hardware_sessions.yev` mirror has the
  same OR and is named for the std track below; it
  was not edited here.

### Logic header — dead keys and int-overflow UB
- Numpad equals/paren keys (AKEYCODE 161–163,
  verified in the NDK `keycodes.h`) mapped nowhere
  in `yev_key_unicode` — the last printable
  hardware keys dead, after closure61-d's
  punctuation. They now commit `=`, `(`, `)`
  (not Num-Lock gated, like `NUMPAD_ADD`).
- Extreme inputs overflowed `int` before the
  existing clamps could run (UBSan-verified):
  `yev_frame_size(INT_MAX, …)` (`w * 3`),
  `yev_sens_period_us(INT_MAX, …)` (`period_ms *
  1000`), the letterbox/effective-density quotients
  cast to `int` before comparison (wrong rect /
  density, not just UB), and
  `yev_gpu_quality_step`'s `ema_frame_us * 5`.
  All now clamp/compare in `int64_t`; results are
  unchanged for every real input. Host-tested at
  the extremes.

### Template — backup / device-transfer truth
- The generated manifest set
  `allowBackup="false"` and nothing else. On
  Android 12+ (targetSdk 31+) that does not stop
  device-to-device transfer on some manufacturers'
  devices, so app data (habits, finances, state
  files) could move to a new phone despite the
  no-backup promise. The template now also ships
  `res/xml/data_extraction_rules.xml` excluding
  every domain (`root`, `file`, `database`,
  `sharedpref`, `external`, and the four
  `device_*` domains) from both `<cloud-backup>`
  and `<device-transfer>`, referenced from the
  manifest; `yevc mobile check` warns on a stale
  generated manifest without it. Applied to the
  template generator, the Tasks app manifest/res,
  and both generated apps; aapt2 compile+link
  verified, and the linked APK's manifest carries
  `dataExtractionRules` pointing at the rules file.

### Bridge — JNI exception discipline, deep-link log
- Fluent JNI setter sequences (notification
  builder, route PendingIntent intent, Keystore
  key-spec builder) ran the next JNI call with a
  possibly pending exception from the previous
  setter — undefined behaviour, abort under
  CheckJNI — and then posted/built the half-built
  object anyway. Each setter now clears after
  itself and failure refuses the post/build.
  `haptic_tick`'s `hasVibrator` call had the same
  missing clear. (JNI modified-UTF-8 transcoding,
  caps, and local-ref deletion were re-read;
  closure57-d's design stands.)
- The cold-start deep-link URI was logged whole
  (`LOGI("deep link %s …")`): sender-controlled,
  can carry tokens in its query, and logcat is
  readable by other tooling. Only the result is
  logged now, like the warm path already did.

### Runtime — AArch64 IDNA label shape parity
- The closure65-d remainder: AArch64
  `net_idna_to_ascii` accepted labels x86-64 UTS
  #46 rejects (host-verified against the x86-64
  runtime): reserved `"--"` in the third/fourth
  position (`ab--cd.com` → `[]` on x86-64, accepted
  on AArch64) and malformed A-labels (`xn--`,
  `xn--a`, `xn--invalid_puny`). A label-shape check
  now runs at every dot and at the final label:
  reserved `"--"` refused unless the label is
  `xn--`, and an `xn--` label needs at least 3
  encoding chars (the shortest valid IDNA
  encoding, e.g. `xn--9ca`), an alphanumeric first
  encoding char, and no underscore (outside the
  punycode alphabet). Valid A-labels
  (`xn--bcher-kva`, `xn--fa-hia`) and underscore
  service labels (`_dmarc`) still pass, as on
  x86-64. Full punycode decode and non-ASCII
  labels remain the declared AArch64 gap — an
  `xn--` label that decodes to a disallowed
  character (e.g. `xn--n3h`, ☃) is still accepted
  here and refused by the resolver path, exactly
  the closure65-d declared remainder, now narrowed
  to decode-level validity only.
- Runtime symbol parity re-audited: x86-64 libc
  vs syscall identical (258 symbols); AArch64
  differs only by the known declared set
  (x86-64-only DNSSEC/IDNA-encode/signature
  harness symbols; AArch64 stdio/errno vars).

## Audited, deliberately unchanged
- Provider `openFile` mode: only `"r"` is a
  documented read mode (`"rt"` is not a
  `ContentResolver`/`ParcelFileDescriptor` mode),
  so refusing everything else is correct, not a
  typed-open gap. `getType` by extension without
  an existence check matches AndroidX
  FileProvider behaviour.
- Predictive back, slider TalkBack adjustment,
  mouse wheel/media/brightness keys, Home/End/
  PageUp/PageDown/ForwardDel (still no MUI key
  codes in `std/mobile_ui.yev`), NFC reader-mode
  foreground lifetime, session policy, secure
  storage, render path, crash handler, lifecycle
  callbacks: re-read; design decisions named in
  closure50–65-d still stand, no new defect
  verified beyond the above.
- `std/hardware_sessions.yev`
  `hs_capability_from_facts` has the same
  Bluetooth OR fixed in the logic header — a
  std-track file, not edited here; named for the
  owning track so the mirrors converge.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  KMP TalkBack search, HardwareSessions restart
  order, data-extraction rules on an Android 12+
  device transfer, JNI fluent-failure paths, and
  the AArch64 IDNA label refusals need the next
  phone build. تطبيق خارجي as installed works and is
  unaffected; every new path above is host-proven
  only. AArch64 has no qemu here, so the IDNA
  check is assemble-verified plus logic-read, the
  same proof level as closure65-d's AArch64 fix.
- AArch64 IDNA non-ASCII labels and punycode
  decode-level validity (`xn--n3h` class): the
  declared gap stands, narrowed as above.
- HardwareSessions remains compile-verified and
  unwired (closure36-c status unchanged).

## Evidence
- `scripts/check_closure66_d.py`: 0 failures,
  including IDNA/HardwareSessions/a11y/logic/
  bridge/template patterns, backup-rules checks
  for the Tasks app and both generated apps,
  app-copy template-sync checks for bridge +
  logic header + seven Java files in both
  generated apps, host logic test compile+run
  (142/142), both x86 runtimes assembling, Java
  shim javac vs android-34, Java host tests
  (a11y 31/31 incl. the adversarial search check,
  session policy 10/10), bridge NDK clang arm64 +
  x86_64 API 21 `-Werror`, AArch64 runtime
  assembling with NDK clang, and aapt2
  compile+link of the external-app manifest/resources
  (linked manifest carries `dataExtractionRules`
  → `xml/data_extraction_rules`, verified by
  `aapt2 dump`).
- Defect verification before fixing: adversarial
  `findByText` timed at 12.2 s / 2000 nodes on
  the host JVM; Bluetooth capability probe
  returned READY for scan-only and connect-only;
  numpad keycodes 161–163 read in the NDK
  `keycodes.h` and `yev_key_unicode` returned 0
  for all three; logic-header overflows reproduced
  under `-fsanitize=undefined`
  (`yev_frame_size`, `yev_sens_period_us` signed
  overflow); IDNA cases run against the x86-64
  runtime (`ab--cd.com`/`xn--.com`/`xn--a.com`/
  `xn--invalid_puny.com` → `[]`,
  `xn--bcher-kva.ch`/`xn--fa-hia.de`/`a_b.com`/
  `_dmarc.example.com` accepted); backup/D2D
  behaviour checked against the Android 12
  behaviour-change documentation.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev66d-target`,
  `-j2`): `cargo fmt --check` clean, `cargo test
  --release` 166 passed / 0 failed (incl. the new
  `closure66d_data_extraction_rules` template
  test), `cargo clippy --release --all-targets`
  clean, `cargo build --release` clean.
  `yevc mobile android` on a copy of تطبيق خارجي
  regenerated a manifest, rules file, Java shim
  and bridge byte-identical to the re-synced app
  copy (the only diff in the tree is the
  pre-existing closure55-d `formatted="false"`
  strings drift, untouched here), and
  `yevc mobile check` on it reports 0 errors.
  Prior check script 65-d re-run after the fixes:
  0 failures.
