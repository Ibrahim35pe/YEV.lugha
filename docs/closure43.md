# Closure batch 43 — new app «تطبيق خارجي» replaces «تطبيق خارجي»

Ibrahim's order: delete تطبيق خارجي, make a new app. The تطبيق خارجي
reference app sources stay in the repo (additions only,
original preserved; it is also the bridge/shim template
source), but the deliverable app is now تطبيق خارجي.

## App
- «تطبيق خارجي» `com.yev.external` v1.0.0 vc1, Arabic RTL
  expense/income tracker at `apps/external/` (yevc mobile
  init structure: `yev.toml`, `src/main.yev` importing
  `std/mobile_ui.yev` + `std/mobile.yev` by relative path,
  generated `android/`).
- Features: add expense/income with amount + Arabic label
  (numeric pad for amount, Arabic keyboard for label, IME
  text path too), 8 categories (طعام/مواصلات/سكن/فواتير/
  تسوق/صحة/راتب/أخرى), balance + income/expense totals +
  per-category total, filter tabs, entry list, tap-to-delete,
  dark-mode toggle, deep links, share/export/import text
  format, secure-storage payload, TalkBack a11y tree.
- Amounts are integer cents; parser accepts ASCII and
  Arabic-Indic digits and `.`/`,`/`٫` separators, rejects
  zero/negative/garbage/3+ fraction digits.
- Persistence: `YEVHISAB1` versioned, length-prefixed,
  checksummed (`mob_checksum`) state file at the adapter's
  `state_path`; corrupt/tampered state recovers to empty
  with a counter, never crashes; pause/stop/destroy save.
- Permissions: VIBRATE only (haptic tap). No INTERNET, no
  notifications — the init defaults were removed from
  `yev.toml`; privacy inventory declares on-device entries.
- First run is empty (no fake seed data).

## Template/generator audit
- Generated bridge = `include_str!` of
  `android/yev_android_bridge.c` re-parameterised (package,
  JNI prefix, scheme, state file), so with a fresh yevc it
  carries every batch37-42 fix; verified markers
  (closure37/38/39/42, `current_stack_top`,
  `yev_gc_spawn_begin`) in the generated copy, and the
  stale-yevc gate + fixed-`string_from` audit + API-21
  symbol audit + `-mno-outline-atomics` + 16 KiB LOAD
  alignment all run inside `yevc mobile build`.
- One generator divergence found and fixed in
  `src/mobile_tools.rs`: the generated manifest lacked
  `android:windowLayoutInDisplayCutoutMode="shortEdges"`
  (closure38-a, present in the تطبيق خارجي manifest). Generated
  manifests now match.
- Selection marker `✓` does not exist in the UI font
  (rendered `?` in the host screenshot); the app uses
  parentheses `(مصروف)` instead.

## Verification (sequential)
- Host self-test: 70/70 checks (`YEV EXTERNAL HOST TEST
  PASSED`), incl. UI add/delete, totals, filters, both
  keyboards, restart persistence, corrupt/tamper recovery,
  import/export round-trip, frame + semantics + a11y.
- `yevc mobile check apps/external`: 0 errors
  (2 warnings: min_android 21 old, custom privacy type).
- `scripts/check_closure43.py`: 0 failures.
- cargo fmt clean; cargo clippy --release -D warnings
  clean; cargo test --release 153/153.
- APK signed (project debug keystore, gitignored),
  apksigner verify v1/v2/v3 true; aapt badging
  `com.yev.external` vc1 `1.0.0`, label «تطبيق خارجي»,
  launchable `com.yev.external.YevActivity`, only VIBRATE;
  dex contains `loadLibrary("yev")`; arm64 lib exports
  `ANativeActivity_onCreate` + all 7 JNI natives under the
  external-app prefix; LOAD align 0x4000 (16 KiB).
- Rebuild from the same tree reproduces the identical APK
  sha256 `c1d51f3db86fa2431c6e6b5d94dd34616ba51c9daba99809956773fd06eb066e`.
- Screenshot: host-rendered mui frame (780x1688), NOT a
  device capture.

## Crash self-report (addition, same batch)
Ibrahim cannot read logcat, so the app reports its own
crash on screen:
- Bridge installs a signal handler at the very start of
  `ANativeActivity_onCreate` (before GC registration) for
  SIGSEGV/SIGABRT/SIGBUS/SIGILL/SIGFPE/SIGTRAP on an
  alternate signal stack (stack-overflow safe), SIGUSR2
  (GC) untouched. It writes `YEVCrash1 signal=<n>
  stage=<n>` to `<internal>/yev_crash.txt` using only
  async-signal-safe calls (open/write/lseek/ftruncate/
  fsync/close/signal/raise/_exit) with a precomputed path
  and pre-opened fd (no O_TRUNC, so an undismissed report
  survives until read). Previous handlers are chained
  (ART implicit-check SIGSEGV, debuggerd SIGABRT); if the
  previous handler returns, the record is cleared so no
  false report shows. Otherwise the default disposition is
  restored and the signal re-raised (Android crash dialog
  + tombstone still happen).
- Breadcrumb stages 0-12 (entered, GC registration, app
  create, created, window, first frame, running, input,
  pause, destroy, render, lifecycle, Java) in
  `yev_android_logic.h`, updated at each milestone.
- Runtime die/panic and uncaught Java exceptions write the
  same record with signal=0 and a sanitised `msg=`.
- Next launch: تطبيق خارجي reads the file at create and shows
  a prominent Arabic banner (reason + last stage + detail
  + "صوّر هذه الشاشة وأرسلها للمطوّر") with an
  «إخفاء تقرير العطل» button that truncates the file.
- Host-verified: simulated crash file -> banner + rendered
  screenshot, dismiss clears and stays gone, panic-format
  record, empty/garbage file ignored (70/70 host checks);
  crash-record formatter host-tested in
  android/tests/test_android_logic.c (92/92); handler audit
  (no unsafe calls) in check_closure43.

Phone verdict pending Ibrahim. Not pushed.
