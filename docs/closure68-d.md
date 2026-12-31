# Closure 68-d — runtime/Android quality, round 20

Audit of the runtime/Android bridge/template at
281019c, beyond closure48–67-d: crash self-report,
API-level truth in JNI paths, SAF export ordering,
announcement/clipboard caps, NFC callback race, the
closure67-d std capability mirrors, and mobile_tools
declaration validation. Each candidate verified in
code (and, where possible, on the host) before
fixing. Additions only; no app built or sent;
generated copies under `apps/*/android` were
re-synced through the exact
`android_template_source` transform. Std edits are
the capability mirrors named as the closure67-d
remainder (overlap noted for the std track).

Check: `python3 scripts/check_closure68_d.py`
(0 failures; host logic test 142/142, Java host
tests 31/31 + 10/10, Java shim compiles against
android-34, bridge compiles with NDK clang arm64 +
x86_64 at API 21 `-Wall -Wextra -Werror`, AArch64
runtime assembles with NDK clang, aapt2
compile+link of the تطبيق خارجي manifest/resources).

## Fixed

### Crash self-report — stale record after bypass entry
- An undismissed crash record was cleared only by
  the launcher dialog's Continue button. Entries
  that bypass the launcher — a deep link, an
  incoming share, a notification tap, all addressed
  to `YevActivity` directly — could run the app
  successfully, and the next icon launch still
  showed the old crash as "the app closed last
  time". The bridge now snapshots the record's
  identity (size + mtime) at first install in the
  process; once a usable frame has posted (the same
  proof of survival that clears the starting
  marker), a record byte-identical to the snapshot
  is cleared. A record written during this session
  (size/mtime changed — the Java uncaught handler,
  which does not take the native claim) is kept,
  and a non-spinning try-claim keeps a concurrent
  native handler's record safe: if it owns the
  claim, clearing is skipped and the launcher dialog
  remains the path, as before.

### Secure storage — API 23 truth on API 21/22
- AndroidKeyStore AES keys, `KeyGenParameterSpec`
  and `KeyPermanentlyInvalidatedException` are all
  API 23+ (`api-versions.xml`, host-verified) and
  minSdk is 21, but `secure_key` had no SDK guard
  (only the API 28 unlocked-device setter was
  guarded): a secure backup/restore on API 21/22
  ran a chain of JNI calls with the `FindClass`
  `NoClassDefFoundError` pending — the closure66-d
  exception-discipline class — before finally
  reporting unavailable. `secure_key` now returns
  UNAVAILABLE up front below API 23, and
  `secure_exception_outcome` no longer looks up the
  invalidated-key class there.

### Shim — export ordering, announcement cap, clipboard, NFC
- SAF export: closure52-d moved the text fetch
  ahead of the truncating `openOutputStream`, but
  `text.getBytes("UTF-8")` still ran after it, so
  an export large enough to OOM the encode left the
  user's chosen file emptied and then reported
  TOO_BIG. The encode now happens before the
  destination is opened; that failure leaves the
  previous export intact.
- Accessibility announcement: the 512K-char cap is
  still over 1 MiB parcelled as UTF-16, past the
  binder transaction limit, so the a11y IPC itself
  throws `TransactionTooLargeException`. Only
  `IllegalStateException` was caught, so a huge
  announcement crashed the app on the main thread
  instead of going unsaid. The catch is now
  `RuntimeException`, like the share path.
- Clipboard read (HardwareSessions): `coerceToText`
  on a URI clip opens the provider and reads the
  whole stream into memory on the calling thread
  before the 512K cap runs — a clip pointing at a
  multi-megabyte or slow/cloud text file was an
  unbounded load and ANR/OOM lever for any app that
  can set the clipboard. Only text the clip itself
  carries (plain or HTML) is read now; a
  URI/intent-only clip reads as null.
- NFC reader: closure66-d assigned the session
  token only after `enableReaderMode` returned, so
  a failed restart left the old session live — but
  the `ReaderCallback` runs on a binder thread, so
  a tag already in the field could be delivered
  before the assignment and was gated off as stale:
  the first read of a session could silently
  vanish. The token is now assigned before enabling
  (the closure67-d location order) and the previous
  token restored if enabling fails, so a failed
  restart still leaves the old session as it was.

### std capability mirrors (closure67-d remainder)
- `std/device_adapters.yev` `adp_capability`
  returned READY for biometric and NFC at every
  permission state (assumed install-time grants);
  only playback (no permission, ever) is
  unconditional now. New fact bits
  `ADP_FACT_BIOMETRIC_PERM` (32768) and
  `ADP_FACT_NFC_PERM` (65536) mirror the bridge's
  closure67-d facts.
- `std/hardware_sessions.yev`
  `hs_capability_from_facts` assumed both grants,
  read Bluetooth READY on either SCAN or CONNECT
  alone (the session refuses without both), and
  pre-31 without a location fact (scan results are
  location-gated there). All three now match
  `yev_hs_capability_from_facts`. Host-verified
  with a YEV probe: on base every case read READY
  (0), including no-permission biometric/NFC,
  scan-only Bluetooth and pre-31 Bluetooth without
  location; after the fix those read
  NEEDS_PERMISSION (4) and the granted cases still
  read READY. Overlap: these are std-track files,
  edited here only for the named mirror remainder.

### Template — display name, icon colour, min_ios, aliases
- `mobile init` validates the display name
  (1–64 chars, not blank, no controls) but a
  hand-edited yev.toml bypassed it: `name = "   "`
  generated a blank launcher label, notification
  title and accessibility host name with no error
  anywhere (host-verified), and an unbounded name
  was spliced whole into the manifest comment,
  strings and shim literals. Generation and
  `mobile check` now refuse it by name.
- A declared `icon_color` that is not `#RRGGBB`
  was silently replaced by a derived palette colour
  (`"red"` generated `#EF6C00`, no warning): the
  icon simply was not the declared colour.
  Generation/check now refuse it by name; empty
  (derive) and valid colours are unchanged.
- `mobile check` named `min_ios = "banana"` an
  error, but `mobile ios` generated an Info.plist
  with `MinimumOSVersion` "banana" anyway
  (host-verified, exit 0) — the closure54-d
  SDK-validation class on the iOS side. iOS
  generation and `mobile init` now refuse it.
- Two reasoned declarations of one permission
  (aliases included: `mic` + `microphone`) merged
  at parse time with the later reason silently
  overwriting the first and no warning anywhere.
  The parser now records reasoned duplicates and
  `mobile check` warns by name; the array-form +
  table-form merge (declare, then give the reason)
  is not a duplicate and stays silent.

## Audited, deliberately unchanged
- Logic header arithmetic under extreme inputs:
  host probe with UBSan/ASan over the numeric
  helpers (gpu budget/jank/quality/texture, sensor
  milli/rate, density/px-to-dp/letterbox/frame
  size, backoff, MTU clamp, key/touch mapping,
  crash format, UTF-8 transcoders on patterned
  bytes) — no UB found; NaN/Inf sensor values,
  degenerate ranges and legacy RTL codes behave as
  documented. No change.
- Bluetooth scan / sensor / location / camera /
  media callback identity ordering re-read: their
  callbacks are delivered on the main looper or an
  explicit main handler, so the assignment-after-
  start order there cannot drop a binder-thread
  delivery the way NFC could. No change.
- Providers (file/share), a11y tree parse/caps,
  session policy mirror vs logic header/std,
  notification/permission flow, sensor thread,
  input drain, secure backup/restore format:
  re-read; design decisions named in closure48–67-d
  still stand, no new defect verified beyond the
  above.
- AArch64 IDNA: non-ASCII encoding and full
  derived-property/bidi/joiner validation of
  decoded A-labels (`xn--n3h` class) remain the
  declared gap from closure67-d, deliberately:
  encode-only punycode without the UTS #46 tables
  would resolve mapped/disallowed names to a
  different domain instead of failing, and
  `std/net.yev`'s UTS #46 layer covers non-ASCII
  IDNA in YEV itself on AArch64. Runtime symbol
  parity re-audited in the check script: declared
  set only.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  stale-crash clearing at first frame, the API
  21/22 secure-storage refusal, export encode
  ordering, announcement binder failure, clipboard
  URI-clip null, and the NFC first-tag race need
  the next phone build. تطبيق خارجي as installed works
  and is unaffected; every new path above is
  host-proven only.
- AArch64 IDNA non-ASCII encoding and full
  derived-property/bidi/joiner validation of
  decoded A-labels: the declared gap stands.
- HardwareSessions remains compile-verified and
  unwired (closure36-c status unchanged); the
  clipboard/NFC fixes are in that adapter.
- Lifecycle `handle_flags` still runs on the main
  thread (secure backup Keystore+fsync included)
  when a lifecycle callback returns those flags;
  moving lifecycle delivery to the bridge thread is
  a redesign with destroy-join ordering risk, not
  attempted here. The shipped apps request no
  secure work from lifecycle.

## Evidence
- `scripts/check_closure68_d.py`: 0 failures,
  including bridge/shim/std-mirror/template
  patterns, the punycode-decode algorithm mirror,
  runtime symbol parity, app-copy template-sync
  checks for bridge + logic header + seven Java
  files in both generated apps, host logic test
  compile+run (142/142), both x86 runtimes
  assembling, Java shim javac vs android-34, Java
  host tests (a11y 31/31, session policy 10/10),
  bridge NDK clang arm64 + x86_64 API 21 `-Werror`,
  AArch64 runtime assembling with NDK clang, and
  aapt2 compile+link of the external-app
  manifest/resources.
- Defect verification before fixing: stale-crash
  path by inspection (only the launcher Continue
  truncated the record; first frame cleared only
  the marker; notification/deep-link/share target
  `YevActivity` directly); `api-versions.xml`
  since=23 for `KeyGenParameterSpec` and
  `KeyPermanentlyInvalidatedException` with no SDK
  guard in `secure_key`; export `getBytes` after
  `openOutputStream` by line order; std mirror
  probe on base reading READY for every
  no-permission case; mobile probe on base
  (`name = "   "`, `icon_color = "red"`,
  `min_ios = "banana"`, `mic` + `microphone`):
  check named only the min_ios error, Android
  generation produced a blank label and a derived
  `#EF6C00` icon, iOS generation wrote
  `MinimumOSVersion` "banana" with exit 0.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev68d-target`,
  `-j2`): `cargo fmt --check` clean, `cargo test
  --release` 167 passed / 0 failed (166 + the new
  closure68-d mobile validation test), clippy and
  release build clean. Post-fix probes: std mirror
  probe reads NEEDS_PERMISSION/READY as documented
  above; mobile probe refusals and external-app
  regeneration sync recorded in the batch report.
  Prior check script 67-d re-run after the fixes:
  0 failures.
