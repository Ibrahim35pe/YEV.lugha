# Closure batch 47 — new app «تطبيق خارجي» (habit tracker)

Ibrahim wants a brand-new app, not تطبيق خارجي (finance) and not
تطبيق خارجي (tasks). تطبيق خارجي (ExternalApp, com.yev.external, v1.0.0
versionCode 1) is an Arabic RTL habit tracker at
apps/external/, scaffolded with `yevc mobile init` and built
with `yevc mobile build`. Additions only: no engine, std or
تطبيق خارجي file was modified.

## App

- First launch seeds three example habits (قراءة عشر صفحات،
  المشي ثلاثين دقيقة، شرب الماء), none marked done, all
  deletable; a `seeded` flag in the state file means
  deleting them all never re-seeds, and a corrupt state file
  recovers empty instead of re-seeding over user data.
- Add a habit by Arabic name (in-app Arabic keyboard with
  digit row; IME text and TalkBack set-text also work),
  duplicates and empty names refused.
- Tap a habit to mark/unmark it done today (haptic tap);
  per-habit current streak (consecutive days ending today,
  or yesterday while today is still open), total
  completions, and a last-7-days strip (X = done day; the
  check-mark glyph is not in the embedded font and renders
  as "?", found in the host screenshot, so the UI uses X —
  the plain-text export still uses ✓).
- Filter tabs الكل / اليوم (still to do today) / منجزة
  (done today), per-habit delete button, dark-mode switch,
  summary line (done today X of Y, longest streak).
- Persistence: app-private state file, YEVEXTERNAL1 format,
  length-prefixed names, completion log as (habit, epoch
  day) pairs, mob_checksum trailer; corruption rejected
  without mutating state. Temp-file-first save like تطبيق خارجي.
- Crash self-report banner, TalkBack/a11y tree + actions,
  deep links external-app://app/ + /today + /done, share/export +
  import of the plain-text format, secure-storage payload —
  all on the identical 30 `yev_android_*` entry points
  (names and signatures verified equal to تطبيق خارجي).
- yev.toml fixed after init: default internet/notifications
  permissions and account_email/app_usage privacy removed;
  platforms android only, min_android 21 (matching تطبيق خارجي),
  vibration only, privacy = habits on device only. Platform
  files regenerated with `yevc mobile android` so the
  manifest requests VIBRATE only. Generated bridge is
  byte-identical to تطبيق خارجي's modulo app name/package, so
  the batch45 accessibility guard and batch46 bridge
  self-deadlock fix are present; dex verified to contain
  loadLibrary, accessibilityEnabled and lastOsSettings.

## Date handling (honest)

"Today" is real: `time_ms()` (epoch milliseconds, present
in the AArch64 runtime) / 86400000 = days since the Unix
epoch. The bridge supplies no timezone offset, so the day
rolls over at UTC midnight (02:00 Egypt time), not local
midnight. Streaks/week strip are computed from stored
epoch days. A `today_override` field (default -1) pins
today only for the deterministic host self-test.

## Verification (sequential)

- cargo build --release: yevc already fresh (no rebuild);
  mobile build's own freshness gate also passed.
- `yevc check apps/external/src/main.yev` ok.
- Host self-test 73/73 (seed/no-reseed, toggle, streak
  alive/broken/extended, week strip, add/duplicate/empty,
  filters via deep links, dark mode, Arabic keyboard +
  digits, lifecycle, frame, semantics/a11y, restart,
  delete + history re-indexing, export/import, secure
  round-trip, corrupt + tampered state, rotation, crash
  banner dismiss/stays-gone/panic message, screenshot PPM).
- `yevc mobile check apps/external`: 0 errors, 2 warnings
  (min_android 21 old — same choice as تطبيق خارجي;
  `habits` privacy type has no store mapping, reported
  verbatim).
- `yevc mobile build apps/external --version-code 1
  --version-name 1.0.0`: signed APK
  apps/external/build/android/external-app.apk, 3,425,130 bytes,
  sha256 fb17b0e8…, apksigner v1/v2/v3 verified; aapt2
  badging: com.yev.external vc1 1.0.0, label تطبيق خارجي,
  sdkVersion 21, VIBRATE only. AAB also built.
- Screenshot host-rendered via mui_render (780x1688, NOT a
  device capture), visually verified: Arabic clean and
  connected, no clipping after moving stats to their own
  line. Copied to ~/workspace/your_files/yev-external-app.apk and
  ~/workspace/your_files/yev-external-app-screenshot.png.
- scripts/check_closure47.py: 0 failures.

Phone verdict pending — not claimed working on device.
No push until Ibrahim says ارفع.
