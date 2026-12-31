# Closure71-c — Studio/app proof

Base `fe24f98`, branch `closure71-c`, additions only, no push.

## Studio editor proof
Built and ran `yev-studio` locally; editor-open screenshot
(Arabic RTL, designer dock + one phone live preview visible)
at `~/workspace/your_files/yev-studio-editor-b71.png`
(host-rendered headless Chromium, not a device capture).

## Preview/design parity audit + fixes
Audit found the mui preview half-empty for real apps:
only `mui_text/button/tab/checkbox/textfield` were known
(`mui_textfield` does not even exist; apps use
`mui_input`), no engine theme/colours, duplicate labels
silently dropped, tabs stacked mid-screen.

Fixed in `studio/src/studio.rs` + `studio/src/ui.html`:
- Every text-bearing mui constructor: app_bar, text,
  text_styled, button, input, textarea, search_field,
  checkbox, radio, switch, slider, progress, card,
  avatar, badge, empty/loading state, date/time picker,
  validation message, image, chart, dialog, bottom
  sheet, drawer, menu item, list.
- Engine theme in preview JSON: `mui_set_dark_mode`,
  `mui_set_rtl`, `mui_app_new(w,h)`, colours copied
  value-for-value from `mui_color_scheme_light/dark`
  in `std/mobile_ui.yev`; ui.html renders mui previews
  in that theme (appbar/switch styles, surface/outline)
  while `ui_add_*` apps keep the studio identity their
  APK draws.
- Per-node literal colours: `var x = mui_button(...)`
  then `mui_set_background/color(app, x, gfx_rgb(...))`
  reaches the preview widget as `bg`/`fg`.
- Tabs pin to the bottom row, equal widths, RTL-mirrored.
- Duplicate labels kept (cap 2 per kind+text).
- Trailing literal state (checkbox/switch bool,
  slider/progress value) extracted.
- Language layer audited: 161 i18n keys × 8 languages
  complete (checked in `scripts/check_closure71_c.py`);
  Arabic default, selectable, RTL/LTR sync intact.

Honest remainder: mui preview is still a static literal
extraction stacked in source order — it does not run the
mui layout engine (measure/arrange, rows/columns, scroll)
or evaluate non-literal text; the exact engine pixels
remain `mui_render_to_ppm` on host / the phone itself.
Percent-sign bidi placement in rendered labels (`٪83`)
is an engine text-shaping trait, unchanged here.

## Real app: تطبيق خارجي (ExternalApp)
New complete product under `apps/external/` (not a
demo): Arabic RTL shop inventory — products/categories,
buy/sell prices in integer piastres, stock + low-stock
thresholds, sell/restock/remove with named Arabic error
states, dashboard (value, margin, availability, alerts),
search + category chips, add form with validation,
reports (category share, revenue, best seller),
settings (dark/alerts/vibration/threshold) with
export/import, versioned checksummed local save format,
offline, data on device only. 5 screens / 83 widgets,
computed preview values from the real core.

Proof:
- Host self-test 14/14 (`yevc build` + run, exit 0).
- `yevc mobile check apps/external`: 0 errors
  (3 warnings: min_android 23, unknown store data-type
  mapping, generated manifest not committed).
- Signed APK via `studio/scripts/build-apk.sh`
  (apksigner + aapt2 verified inside): package
  `com.yev.external`, 1.0.0, min 23 / target 34,
  6,767,951 B, sha256
  `ee3e81ff3cd68beee345bb81908d3910e2bddcea75d19a2bac4a7e37e71d9f5c`,
  copy at `~/workspace/your_files/external-app-1.0.0.apk`
  (debug-signed; not committed).
- All-5-screens contact sheet (host-rendered by the
  same studio_ui engine the APK uses, not a device
  capture): `~/workspace/your_files/yev-app-b71.png`.
  Phone install/feel still awaits Ibrahim's device.

## Verification
- `cargo test --manifest-path studio/Cargo.toml --
  --test-threads=1`: 29/29 (incl. 2 new preview_mui_*
  unit tests).
- `python3 scripts/check_closure71_c.py`: fails=0.
- Live `/api/preview` checked for a mui source (theme +
  kinds + bg colour) and for ExternalApp (71 widgets,
  5 screens, computed values).
