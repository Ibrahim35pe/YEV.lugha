# مخزوني (Makhzouni)

Arabic RTL shop-inventory app written only in YEV
(`src/main.yev`). Package `com.yev.makhzouni`, version
1.0.0. Fully offline: the only declared permission is
vibration (haptic tap); inventory data never leaves the
device.

A real working product for a small shop, not a demo:
products with categories, buy/sell prices (integer
piastres, no floats in shop money), stock and per-product
low-stock thresholds; sell and restock operations with
named Arabic error states (empty name, zero price,
duplicate, not enough stock, not found); dashboard with
stock value at sell price, expected margin, availability
and low-stock alerts; product list with live search and
category filter chips; add-product form with validation
hints; reports (category distribution, sales revenue,
best seller, out-of-stock count); settings (dark mode,
low-stock alerts, vibration, default alert threshold)
with export/import of a backup. State persists on the
phone through the bridge secure backup (Android
Keystore), and the YEV core serializes to a stable
versioned text format (`makhzouni/1`) with a checksum
line so a corrupt file is rejected instead of loaded.

The five screens are declared with `ui_add_*` at
360×640 design coordinates: YEV Studio previews them
live beside the code, and `std/studio_ui.yev` renders
the same design on the phone (bottom navigation,
search/filter, add-and-save, export/import, TalkBack
labels from the widget texts).

Build the signed APK (from the repo root, fresh yevc):

    cargo build --release
    studio/scripts/build-apk.sh apps/makhzouni/src/main.yev \
        "مخزوني" --slug makhzouni \
        --package com.yev.makhzouni \
        --accent "#0D9488" --accent2 "#F59E0B" \
        --icon-style cart --out-dir /tmp/makhzouni-apk

Host self-test (14 checks: seed, every error state,
sell/restock, low-stock, search, money math,
save/load roundtrip, corrupt-file rejection, UI shape):

    ./target/release/yevc build apps/makhzouni/src/main.yev \
        -o /tmp/makhzouni-host && /tmp/makhzouni-host
