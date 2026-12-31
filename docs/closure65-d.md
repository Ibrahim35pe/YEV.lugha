# Closure 65-d — runtime/Android quality, round 17

Audit of all three runtimes (`runtime/yev_rt.s`,
`runtime/yev_rt_syscall.s`, `runtime/yev_rt_aarch64.s`,
symbol/string parity and slice traps), the Android
bridge/Java template, and lifecycle/permission/
accessibility/ANR classes at ef38148, beyond
closure48–64-d. Each candidate verified in code (and,
where possible, on the host) before fixing. Additions
only; no app built or sent; generated copies under
`apps/*/android` were re-synced through the exact
`android_template_source` transform. No `std/` file
and no app YEV source was edited.

Check: `python3 scripts/check_closure65_d.py`
(0 failures; host logic test 138/138, Java host tests
30/30 + 10/10, Java shim compiles against android-34,
bridge compiles with NDK clang arm64 + x86_64 at API 21
`-Wall -Wextra -Werror`, AArch64 runtime assembles with
NDK clang, aapt2 compile+link of the تطبيق خارجي
manifest/resources).

## Fixed

### Runtime — slice traps, all three runtimes
- `String.slice(k, k)` with `k` inside a multi-byte
  character trapped with "string slice is not on a
  UTF-8 character boundary" (host-reproduced:
  `"éx".slice(1, 1)` exited 101). An empty slice
  manufactures no content, so no bound can split a
  character — the closure61-a trap's rationale does
  not apply, and generic split-at-offset code
  (`slice(at, at)` on binary/UTF-8 data) died for a
  result that is always the empty string. All three
  runtimes now return the empty string for
  `start == end` (after the existing range checks,
  so reversed/out-of-range bounds still trap);
  non-empty interior bounds keep the boundary trap
  exactly. Symbol parity across the three runtimes
  was re-audited: the only differences are the known
  declared ones (x86-64-only DNSSEC/IDNA-encode/
  signature harness symbols; AArch64 stdio/errno
  vars).

### Runtime — AArch64 IDNA stack overwrite + parity
- `yev_rt_net_idna_to_ascii` (AArch64) accepted input
  up to 1024 bytes and copied it to `sp+48` in a
  640-byte frame — a 592-byte buffer. A 639-byte name
  (ten 63-byte labels, each individually legal)
  wrote 47 bytes past the frame over the caller's
  stack; up to 432 bytes past at the cap. x86-64
  rejects any result over 254 bytes; ASCII maps 1:1
  here, so the input cap is now 254.
- The same path accepted hyphen-edged labels
  (`-bad.com`, `bad-.com`, `bad-`) that x86-64
  UTS #46 rejects (host-verified against the x86-64
  runtime). Leading/trailing label hyphens are now
  refused; `_dmarc`-style underscore labels and a
  trailing root dot still pass, as on x86-64.

### HardwareSessions — location provider fallback
- `startLocation` wrapped the whole provider chain
  in one try: `isProviderEnabled(GPS)` throws
  `IllegalArgumentException` on a device with no GPS
  provider, the catch set `provider = null`, and the
  network fallback closure53-d added was never
  tried — a precise request on GPS-less hardware
  reported OUT_UNAVAILABLE with a working network
  provider present. Providers are now asked
  individually; a missing one reads as not enabled.

### Accessibility — scoped text search ANR class
- `YevA11yTree.findByText(query, rootIndex)` tested
  subtree membership by walking every node's full
  ancestor chain: O(n²) HashMap lookups on a deep
  tree (8192-node cap), on the TalkBack binder
  thread — the closure55-d cycle-check class, still
  present here. The subtree is collected once via
  the children links, O(n). Host-tested on a
  4000-node chain (scoped/unscoped/leaf scopes).

### Providers — typed open
- Neither share provider implemented
  `getStreamTypes`, whose `ContentProvider` default
  returns null — and `openTypedAssetFile` refuses
  when it returns null. A receiver opening the
  shared file by MIME type (typed open) always
  failed although `openFile`/`getType` worked. Both
  providers now advertise their file's one MIME
  type when it matches the caller's filter (exact,
  `type/*`, or `*/*`), and only for a file that
  actually resolves.

## Audited, deliberately unchanged
- Non-empty slice bounds inside a character, and
  binary-string slices at interior continuation
  bytes: the closure61-a/62-a trap/exemption design
  stands; only the empty case changed.
- AArch64 IDNA non-ASCII labels and `xn--` label
  validation: the declared gap stands (x86-64
  validates punycode/UTS #46 in full; AArch64 is
  ASCII-only). Rejecting every `xn--` label here
  would break already-encoded international names
  the resolver can use as-is.
- `std/accessibility.yev` `a11y_lower_text` copies
  bytes with `slice(i, i + 1)`, which traps on
  multi-byte labels — a std-track file, not edited
  here; named for the owning track. (The empty-slice
  change does not affect it.)
- Hardware-keyboard Home/End/PageUp/PageDown/
  ForwardDel: no MUI key codes exist for them in
  `std/mobile_ui.yev`, so there is no honest contract
  to deliver them to; inventing codes is a std
  change, not a bridge one.
- Predictive back, slider TalkBack adjustment,
  mouse wheel/media/brightness keys, NFC reader-mode
  foreground lifetime, session policy, secure
  storage, render path, crash handler, lifecycle
  callbacks: re-read; design decisions named in
  closure50–64-d still stand, no new defect verified
  beyond the above.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  empty-slice behaviour in an Android build, the
  AArch64 IDNA cap/hyphen refusals, GPS-less
  location fallback, scoped TalkBack search, and
  typed-open sharing need the next phone build.
  تطبيق خارجي as installed works and is unaffected; every
  new path above is host-proven only.
- Self-host runtime slice parity is the self-host
  track's surface (its generated runtime has its own
  string layout); the empty-slice result there was
  not changed here.
- HardwareSessions remains compile-verified and
  unwired (closure36-c status unchanged).

## Evidence
- `scripts/check_closure65_d.py`: 0 failures,
  including slice/IDNA/location/a11y/provider
  patterns, app-copy template-sync checks for bridge
  + logic header + seven Java files in both
  generated apps, host logic test compile+run, a
  slice harness linked against the libc runtime
  (empty interior slice returns length 0, boundary
  slices unchanged), both x86 runtimes assembling,
  Java shim javac vs android-34, Java host tests
  (a11y incl. the new deep-chain check, session
  policy), bridge NDK clang arm64 + x86_64 API 21
  `-Werror`, AArch64 runtime assembling with NDK
  clang, and aapt2 compile+link of the external-app
  manifest/resources.
- Defect verification before fixing: `"éx".slice(1, 1)`
  run against the base compiler exited 101 with the
  boundary message while `slice(0, 2)`/`slice(2, 3)`
  worked; AArch64 IDNA buffer arithmetic read in the
  assembly (1024 cap, `sp+48` in a 640 frame) and
  hyphen cases run against the x86-64 runtime
  (`-bad.com`/`bad-.com`/`a-`/`-a` rejected,
  `_dmarc.example.com`/`example.com.` accepted);
  location chain read against the
  `isProviderEnabled` missing-provider contract;
  `findByText` ancestor walk read in
  `YevA11yTree.java`; `getStreamTypes` default
  checked against the android-34 `ContentProvider`.
- Fresh `yevc` (`CARGO_TARGET_DIR=/tmp/yev65d-target`,
  `-j2`): `cargo fmt --check` clean, `cargo test
  --release` 165 passed / 0 failed, `cargo clippy
  --release --all-targets` clean, `cargo build
  --release` clean. YEV-level probe on both x86-64
  runtimes (default syscall `yevc run` and
  `--linker=cc` libc build): `slice(1, 1)` on `"éx"`
  returns length 0, boundary slices unchanged,
  `net_idna_to_ascii("-bad.com")` is `[]` and
  `"EXAMPLE.com."` is `example.com.`; the non-empty
  interior slice `"éx".slice(0, 1)` still exits 101
  with the boundary message.
- Prior check script 64-d re-run after the fixes:
  0 failures.
