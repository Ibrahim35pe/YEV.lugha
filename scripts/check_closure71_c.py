#!/usr/bin/env python3
"""Closure71-c: Studio mui preview parity + ExternalApp app.

Static contract checks (the behavioural proof is the Rust
unit tests preview_mui_* and the app host self-test):
- preview extracts every text-bearing mui constructor the
  real apps use, the engine theme, literal node colours,
  bottom-pinned RTL tabs, and keeps duplicate labels;
- ui.html renders mui previews in the engine theme
  (appbar/switch kinds, bg/fg) and keeps the studio
  identity for ui_add_* apps;
- apps/external is a complete product shape: 5 screens,
  error states, persistence format, settings, export/
  import, yev.toml mobile identity.
"""
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
ui = (root / "studio/src/ui.html").read_text()
rs = (root / "studio/src/studio.rs").read_text()
# apps/ removed 2027-01-01 (language repo only). The
# external-app shape checks below run only when it is present.
_app_p = root / "apps/external/src/main.yev"
_toml_p = root / "apps/external/yev.toml"
app = _app_p.read_text() if _app_p.exists() else None
toml = _toml_p.read_text() if _toml_p.exists() else None
fails = []


def chk(name, cond):
    print(("ok  " if cond else "FAIL"), name)
    if not cond:
        fails.append(name)


for kind in ["mui_app_bar(", "mui_input(", "mui_textarea(",
             "mui_search_field(", "mui_switch(", "mui_radio(",
             "mui_slider(", "mui_progress(", "mui_card(",
             "mui_avatar(", "mui_empty_state(",
             "mui_date_picker(", "mui_image("]:
    chk(f"preview knows {kind}", kind in rs)
chk("preview theme dark/light from engine schemes",
    "#020617" in rs and "#f8fafc" in rs and "#60a5fa" in rs
    and "#2563eb" in rs)
chk("preview reads dark/rtl/app size",
    "mui_set_dark_mode(" in rs and "mui_set_rtl(" in rs
    and "mui_app_new(" in rs)
chk("preview literal node colours",
    "mui_set_background(" in rs and "mui_set_color(" in rs
    and "gfx_rgb(" in rs)
chk("preview tabs bottom + RTL mirror",
    "y: 576" in rs and "360 - tab_w" in rs)
chk("preview keeps duplicate labels (cap 2)",
    "*seen > 2" in rs)
chk("preview theme in JSON", '\\"theme\\":{}' in rs)
chk("ui renders mui theme", 'liveData.theme.engine==="mui"' in ui)
chk("ui appbar/switch styles",
    ".lw.appbar" in ui and ".lw.switch" in ui)
chk("ui per-widget bg/fg", "w.bg" in ui and "w.fg" in ui)
chk("ui 8-language i18n arrays complete",
    all(len(re.findall(r'"(?:[^"\\]|\\.)*"', m)) == 8
        for m in re.findall(
            r'\w+:\[((?:"(?:[^"\\]|\\.)*"\s*,?\s*){2,})\]', ui)))

if app is not None and toml is not None:
    for screen in ["الرئيسية", "المنتجات", "منتج جديد",
                   "تقارير", "الإعدادات"]:
        chk(f"external-app screen {screen}",
            f'ui_screen(app, &"{screen}")' in app)
    for needle in ["ERR_NOT_ENOUGH", "ERR_DUPLICATE",
                   "serialize", "deserialize", "checksum",
                   "تصدير نسخة احتياطية", "استيراد نسخة محفوظة",
                   "ابحث عن منتج", "حفظ المنتج",
                   "preview:products=", "فحوص:"]:
        chk(f"external-app has {needle}", needle in app)
    chk("external-app mobile identity",
        'id = "com.yev.external"' in toml
        and 'name = "تطبيق خارجي"' in toml)
print("fails=", len(fails))
sys.exit(1 if fails else 0)
