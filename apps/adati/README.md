# عاداتي (Adati)

Arabic RTL habit tracker written only in YEV
(`src/main.yev`, using `std/mobile_ui.yev` + `std/mobile.yev`
via relative imports). Package `com.yev.adati`, version
1.0.0. Fully offline: the only declared permission is
vibration (haptic tap); habits stay in app-private storage
in a versioned, checksummed state file.

Features: three seeded example habits on first launch (none
marked done, deletable, never re-seeded), add a habit with
the in-app Arabic keyboard (letters + digit row), tap a
habit to mark/unmark it done today, current streak
(consecutive days ending today or yesterday), total
completions, last-7-days strip per habit, filter tabs
(الكل / اليوم = still to do today / منجزة = done today),
delete per habit, dark-mode toggle, deep links
(`adati://app/`, `/today`, `/done`), share/export and import
of the plain-text habit format, TalkBack tree, crash
self-report banner.

"Today" is the real day from the `time_ms()` builtin
(epoch milliseconds / 86400000, UTC). The bridge supplies no
timezone offset, so the day rolls over at UTC midnight
(02:00 in Egypt), not local midnight.

Build (from the repo root, with a fresh yevc):

    cargo build --release
    ./target/release/yevc mobile check apps/adati
    ./target/release/yevc mobile build apps/adati \
        --version-code 1 --version-name 1.0.0

Host self-test (73 checks, drives the same `yev_android_*`
entry points the adapter calls):

    ./target/release/yevc build apps/adati/src/main.yev \
        -o /tmp/adati-host && /tmp/adati-host
