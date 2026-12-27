# Closure batch 36 — track B: `yevc mobile build` + general Android bridge template

Base: `c5775af` (closure batch 35b), branch `closure36-b`,
isolated worktree. Items 19 + 20. No push.

## Item 19 — yevc builds signed APK/AAB itself

`yevc mobile build <dir> [--out <dir>] [--version-code N]
[--version-name X] [--keystore <path>] [--abi arm64-v8a,x86_64]
[--no-aab]` ports the proven `scripts/build_android_app.py`
pipeline into `src/mobile_tools.rs`, one command from
`yevc mobile init`:

- **Tool discovery with named errors.** SDK
  (`ANDROID_HOME`/`ANDROID_SDK_ROOT`, else `~/Android/sdk`,
  `~/Library/Android/sdk`), newest complete build-tools
  (aapt2/zipalign/apksigner/d8), platform `android.jar` at or
  above target, NDK (`ANDROID_NDK_HOME`/`NDK_HOME`, else
  `ndk/<newest>`/`ndk-bundle`) with host-tag check
  (linux/darwin/windows-x86_64), JDK 17+ (`JAVA_HOME`
  authoritative when set, else `~/Android/jdk-*`,
  `/usr/lib/jvm`, PATH) with version parsing, bundletool
  (`BUNDLETOOL_JAR`, PATH, or the Gradle-cache library jar by
  main class). All problems are collected and reported in one
  message with the `sdkmanager` install command for each.
- **Pipeline.** `yevc emit-asm-aarch64`/`emit-asm` (self-exec)
  per ABI → NDK clang `-shared -O2 -Wall -Wextra -Werror
  -fno-ident -Wdate-time -Wl,-Bsymbolic` → `llvm-strip` →
  undefined-symbol audit against the bionic stubs at min API
  (the closure35 load-crash guard) → javac (`-g:none`, sorted
  sources) + d8 → aapt2 compile/link (APK + proto variant) →
  classes.dex/libyev.so appended → zipalign → apksigner sign +
  verify → SBOM (CycloneDX 1.5) + privacy report derived from
  the packaged APK/manifest → bundletool build-bundle/validate
  + jarsigner for the AAB when bundletool is present (absence
  is a named note; the APK still completes).
- **ZIP/DEFLATE in-tree.** yevc has zero dependencies, so the
  APK append, proto-APK read-back and SBOM listing use a
  hand-written stored-ZIP writer (fixed 1980 timestamps,
  reproducible bytes), ZIP reader with CRC verification, and
  an RFC 1951 inflate (stored/fixed/dynamic Huffman), unit
  tested against a zlib vector. Stored native libs are paired
  with `extractNativeLibs="true"` in the generated manifest.
- **Signing.** `--keystore`/`$YEV_KEYSTORE` with passwords and
  alias from the environment only (`YEV_KEYSTORE_PASSWORD`,
  `YEV_KEY_PASSWORD`, `YEV_KEY_ALIAS`; never flags, never
  echoed — apksigner/jarsigner/keytool get `env:` references).
  Without a keystore, the project's stable
  `android/debug.keystore` is generated once and reused, with
  a printed note that publishing needs a release key.
- **Contract check.** The entry's assembly is checked for the
  28 `yev_android_*` bridge functions: all present → build as
  is; none → the default template app is injected for this
  build (combined file beside the entry so relative imports
  resolve, removed after) with a printed note; partial → a
  named error listing every missing function.

## Item 20 — general bridge template, not `com.yev.tasks`

The proven bridge/shim sources (`android/yev_android_bridge.c`,
`yev_android_logic.h`, the six `Yev*.java` shim files) are
embedded in yevc via `include_str!` and re-parameterised per
project from `yev.toml [mobile]` only:

- package id → Java package + directory, JNI symbol prefix
  (`Java_<jni-escaped>_YevActivity_…`, `_` → `_1`), manifest
  activity/providers/authorities, notification action;
- display name → `app_name` strings (values + values-ar),
  notification title, share subject, accessibility host label;
- package name → deep-link scheme (`<slug>://app`), keystore
  alias, state file; notification routes/labels genericised
  (`/`, `/open`, `/done`, Open/Done);
- icon → generated vector adaptive icon in `icon_color`
  (deterministic palette pick from name+id, frozen into
  yev.toml by `mobile init`, overridable), or a declared PNG
  (`icon = "assets/icon.png"`, validated) as
  `mipmap-xxxhdpi/ic_launcher.png`;
- permissions → exactly the declared ones with reasons as
  manifest comments; optional `uses-feature` entries only for
  declared hardware permissions, all `required=false`. New
  catalogue entry: `vibration`/`haptics` → `VIBRATE`.

`yevc mobile android <dir>` and `mobile init` now generate the
whole template (manifest, bridge, logic header, shim under the
app's own package, resources); `mobile build` regenerates it
into its work directory from yev.toml, so the packaged app
always matches the declarations. The init scaffold's
`src/main.yev` includes a real self-contained default app
implementing all 28 contract functions (accent frame, tap
counter, accessibility tree naming the app; no imports), and
still passes `yevc check`, host `yevc build` and
`mobile check`.

The existing Tasks app is untouched: `android/` sources,
manifest and `scripts/build_android_app.py` are unchanged and
still build it (evidence below).

## Evidence (this machine: SDK 34.0.0, NDK 26.3.11579264, JDK 17)

- Two packages, one command each from init:
  - `متجر فازي` `com.example.store` (internet+notifications+
    camera): APK 500,586 B sha256 `3d069be6…`, AAB 228,360 B
    sha256 `ae04b434…`; badging: label متجر فازي, permissions
    INTERNET/POST_NOTIFICATIONS/CAMERA only, launchable
    `com.example.store.YevActivity`; apksigner verify OK
    (v2+v3); symbol audit clean at API 24 both ABIs.
    Rebuild `--no-aab` produced the identical APK sha256
    (reproducible).
  - `Notes` `org.sample.notes` (vibration+notifications only,
    main-only entry → default contract injected with note,
    `--version-code 3 --version-name 2.0.0`): APK 496,490 B
    sha256 `79961445…`, AAB 228,206 B sha256 `678b9532…`;
    badging: VIBRATE/POST_NOTIFICATIONS only (no INTERNET, no
    CAMERA), `org.sample.notes.YevActivity`; generated tree
    contains zero `com.yev.tasks`/`yevtasks` strings.
  - Custom release keystore + declared PNG icon build:
    verifies, signer DN `CN=Notes Release`, badging icon
    `res/mipmap-xxxhdpi-v4/ic_launcher.png`; custom keystore
    without env passwords refused by name.
- Error paths: isolated HOME/no SDK → exit 2 naming the SDK
  gap + install hint; bad `ANDROID_HOME` and bad `JAVA_HOME`
  each named authoritatively; partial contract → exit 1
  listing all 27 missing functions.
- Existing app: `scripts/build_android_app.py` still builds
  YEV Tasks APK (1,155,946 B, `756659a8…`) + AAB
  (1,150,930 B), symbol audit clean at API 21, badging
  `com.yev.tasks` unchanged.
- `cargo fmt --check` clean; `cargo clippy --all-targets`
  only pre-existing warnings (none in mobile_tools);
  `cargo test` 150/150 (incl. 2 new: ZIP/inflate vector,
  template parameterisation for two packages);
  `tests/mobile_tools_e2e.py` all sections pass, including
  the new build section (missing-tools report always; real
  signed APK/AAB + badging when an SDK is present).

## Honest limits

- Device/emulator run of the two generated apps was not done
  here (no device in this environment); the bridge/shim code
  is the same proven code as the Tasks app, re-parameterised,
  and the APKs pass apksigner/aapt2/symbol-audit checks.
- AAB needs bundletool present (jar/PATH/Gradle cache); it is
  not vendored into yevc. iOS build remains macOS/Xcode-only.
- APK entries are stored uncompressed (larger APK, ~0.5 MB
  for the template app) in exchange for zero dependencies and
  reproducible bytes; `extractNativeLibs="true"` covers
  loading. DEFLATE compression of entries is a possible
  follow-up, not required for correctness.
- Debug-keystore signing is the default for a first build;
  publishing still needs the developer's own release key and
  store accounts, which `mobile release` continues to name.
