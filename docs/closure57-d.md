# Closure 57-d — runtime/Android quality, round 9

Audit of all three runtimes (`runtime/yev_rt_aarch64.s`,
`yev_rt.s`, `yev_rt_syscall.s`), the Android bridge
(`android/yev_android_bridge.c`,
`android/yev_android_logic.h`), the whole Java shim
(`YevActivity`, `YevA11yTree`, `YevFileProvider`,
`YevShareProvider`, `YevHardwareSessions`,
`YevLauncher`, `YevSessionPolicy`) and
`src/mobile_tools.rs` (template/manifest/strings
generation) at f2f1999, beyond closure48–56-d. Each
candidate verified in code (and, where possible, by
reproduction) before fixing. Additions only; no app
built or sent; تطبيق خارجي phone path untouched except
through the shared bridge/shim sources, whose
generated copies under `apps/*/android` were re-synced
through the exact `android_template_source` transform.

Check: `python3 scripts/check_closure57_d.py`
(0 failures; host logic test 115/115, UBSan transcoder
probe, A11yTree host test 17/17, aapt2 link of the
fixed manifest-comment form).

## Fixed

### Bridge / logic header — JNI modified UTF-8
- `GetStringUTFChars`/`NewStringUTF` speak JNI
  *modified* UTF-8, not the standard UTF-8 YEV strings
  hold: U+0000 is `C0 80` and a supplementary character
  is two 3-byte CESU-8 surrogate encodings
  (`ED A0 BD ED B8 80` for U+1F600, verified against
  Java `writeUTF` bytes; standard is `F0 9F 98 80`).
  Both directions passed through untranscoded, so
  shared/imported/a11y-set-text emoji entered YEV as
  surrogate bytes its strict UTF-8 decoders reject,
  and YEV emoji/NUL left through `NewStringUTF`
  truncated at the NUL or as bytes the modified
  decoder is not required to accept. BMP text (Arabic)
  is identical in both encodings, which is why تطبيق خارجي
  never showed it. New pure transcoder in the logic
  header (`yev_utf8_to_modified_utf8`,
  `yev_modified_utf8_to_utf8_inplace`, host-tested:
  emoji+NUL+Arabic round-trip, lone surrogate →
  U+FFFD, invalid byte → U+FFFD/`?`, short cap
  refused); the bridge transcodes every inbound
  jstring and every outbound YEV string (announce,
  share, a11y tree, export) and plumbs exact lengths
  through warm intent, file result, a11y set-text,
  cold-start URI and the pending pre-create slots, so
  embedded NULs survive instead of truncating at
  `strlen`.

### Bridge / Java shim — permission checks
- `check_permission` returned -1 for both
  `PERMISSION_DENIED` and JNI failure, and
  `poll_permission_result` treated -1 as "unknown"
  (closure54-d), so a real denial never synced: a
  grant revoked in system Settings left the broker
  believing notifications were still granted. Unknown
  is now -2; denial (-1) syncs, unknown syncs nothing.
- `Activity.checkSelfPermission` is API 23+ and
  minSdk is 21 (verified in the SDK's
  `api-versions.xml`): closure56-d guarded the other
  newer APIs but missed this one. In the bridge,
  `GetMethodID` failed on API 21–22, every check read
  unknown, and install-time grants never reached the
  adapter facts; in `YevHardwareSessions.granted()`
  (called first by every session entry point) it
  would have thrown `NoSuchMethodError`. Both now use
  `PackageManager.checkPermission(perm, package)`
  (API 1+) below API 23.

### Runtime (all three)
- `"".repeat(huge)` looped `count` times copying
  0 bytes — an unbounded hang. Reproduced before
  fixing with the host `yevc`:
  `"".repeat(9000000000000000000)` never returned
  (3 s timeout, exit 124). Empty source now returns
  the empty string immediately in all three runtimes.

### Java shim — caps
- `clipboardRead`'s 512K cap could split a surrogate
  pair (the defect closure55-d fixed in the a11y text
  cap), leaving a lone surrogate to paste/speak. The
  cap backs off one char in that case.
- Both providers hashed the whole caller-supplied
  projection array even after the 128-column cap
  (closure56-d) was full and every further column was
  dropped anyway. The loop stops at the cap.
- `YevA11yTree.parse` did `encoded.split("\n")`,
  materialising every line before its 8192-node cap
  (closure53-d) could stop the loop — an unbounded
  list screen allocated the whole tree's lines on a
  TalkBack binder thread. Lines are walked in place
  and parsing stops at the cap; semantics unchanged
  (host test 17/17).

### mobile_tools.rs
- `xml_comment` replaced `--` once, so `"---"` became
  `"- --"` — still containing the illegal `--` inside
  an XML comment. A permission reason or display name
  with three hyphens broke the generated manifest.
  Replacement now repeats until no `--` remains
  (aapt2 link of the fixed form checked).
- `xml_escape` kept U+FFFE/U+FFFF, which are not
  valid XML 1.0 characters at all; a hand-edited
  `yev.toml` name/reason carrying one made aapt2
  reject the generated manifest/strings. They are
  dropped like the other unrepresentable controls.
  Unit-tested (`closure57d_xml_comment_and_escape`).

## Audited, deliberately unchanged
- GC, allocator bins, spawn/join, secure storage,
  sensor/notification/haptic paths, launcher and
  session policy: re-read beyond closure48–56-d; no
  new defect verified beyond the above.
- `YevHardwareSessions` is still shipped/generated
  but not instantiated or wired into `YevActivity`
  or the C bridge (documented in its header). Its
  fixes above are shipped-template defects, not
  currently exercised phone paths.
- Design decisions named in closure50–56-d
  (`memset(&g)` recreation race, call-depth counter
  global across threads, double/self-join of a Task,
  `run_tool` without timeout, `target_android`
  capped at 35, destroyed-instance outcome drops)
  still stand.

## Remaining / not closable here
- No device proof (no app sent, per track rules):
  bridge compiles with NDK clang (arm64 + x86_64,
  `-Wall -Wextra -Werror`, hardening flags), whole
  Java shim compiles with javac against android-34,
  all three runtimes assemble. Emoji/NUL transcoding
  on the real share/import/a11y paths, permission
  revocation sync and the API 21–22 fallbacks need
  the next phone build; تطبيق خارجي as installed is
  unaffected by this round.

## Evidence
- `scripts/check_closure57_d.py`: 0 failures,
  including transcoder/plumbing patterns, permission
  -2/pre-23 patterns, empty-repeat markers in all
  three runtimes, xml fixes, shim caps, host logic
  test compile+run (115 checks), a UBSan transcoder
  round-trip probe, A11yTree host test (17 checks),
  aapt2 link of the fixed manifest-comment form, and
  app-copy template-sync checks for bridge + logic
  header + seven Java files in both generated apps.
- Defect reproduction before fixing: empty-string
  repeat hung under the host `yevc` (timeout 124);
  modified-vs-standard UTF-8 bytes shown with Java
  `writeUTF` (`ed a0 bd ed b8 80 c0 80` vs
  `f0 9f 98 80 00`); `checkSelfPermission` API 23 read
  from the SDK's `api-versions.xml` against
  `minSdkVersion="21"`; `xml_comment("---")` =
  `"- --"` by inspection of the single replace.
- Bridge `-O2 -Wall -Wextra -Werror
  -fstack-protector-strong -D_FORTIFY_SOURCE=2` clean
  on `aarch64-linux-android21-clang` and
  `x86_64-linux-android21-clang` (NDK 26.3); Java
  shim javac `-encoding UTF-8` vs android-34
  (37 classes, pre-existing deprecation notes only);
  AArch64, x86-64 libc and syscall runtimes assemble.
- Fresh `yevc`: `cargo fmt --check` clean,
  `cargo test --release` 159 passed, 0 failed
  (includes the new
  `closure57d_xml_comment_and_escape` test).
- Prior check scripts 49-d…56-d re-run sequentially
  after the fixes: 0 failures each. Two
  source-pattern assertions were superseded by these
  fixes and updated with the reason noted inline
  (51-d capped-dup call count, 54-d unknown-code
  comparison).
- Outside-user trial with the fresh yevc: the
  `"".repeat(9000000000000000000)` program now prints
  `0` immediately; `"ab".repeat(3)` prints `ababab`.
