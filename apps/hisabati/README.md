# حساباتي (Hisabati)

Arabic RTL expense/income tracker written only in YEV
(`src/main.yev`, using `std/mobile_ui.yev` + `std/mobile.yev`
via relative imports). Package `com.yev.hisabati`, version
1.0.0. Fully offline: the only declared permission is
vibration (haptic tap); entries stay in app-private storage
in a versioned, checksummed state file.

Features: add expense/income (amount + Arabic label, numeric
pad for the amount and Arabic keyboard for the label),
8 categories, balance/income/expense totals and per-category
total, filter tabs (all/expenses/income), tap an entry to
delete it, dark-mode toggle, deep links
(`hisabati://app/`, `/expenses`, `/income`), share/export and
import of the plain-text entry format, TalkBack tree.

Build (from the repo root, with a fresh yevc):

    cargo build
    ./target/debug/yevc mobile check apps/hisabati
    ./target/debug/yevc mobile build apps/hisabati \
        --version-code 1 --version-name 1.0.0 --no-aab

Host self-test (61 checks, drives the same `yev_android_*`
entry points the adapter calls):

    ./target/debug/yevc build apps/hisabati/src/main.yev \
        -o /tmp/hisabati-host && /tmp/hisabati-host
