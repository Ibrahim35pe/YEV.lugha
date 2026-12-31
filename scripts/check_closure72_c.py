#!/usr/bin/env python3
"""Closure72-c: Studio mui preview measure/arrange layout.

Static contract checks (behavioural proof is the Rust unit
tests preview_mui_layout_* plus the live /api/preview probe
of apps/external + apps/external recorded in docs/closure72-c.md):
- the literal mui tree is rebuilt with parent nesting and
  layout setters, then measured/arranged like the engine
  (column/row/grid/scroll/wrap/stack, flex, RTL mirror,
  scroll clipping + content height, overflow shrink);
- engine theme/tokens/colours reach the preview, ui.html
  renders tab/tabbar/scroll/divider/avatar/badge with the
  engine resolved colours and clip-path;
- default-state branches + loop templates + dynamic text
  boxes keep the layout honest;
- apps/external still builds/checks as a complete product
  (shape needles carried from closure71-c, which this
  script supersedes for the mui preview contract).
"""
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
ui = (root / "studio/src/ui.html").read_text()
rs = (root / "studio/src/studio.rs").read_text()
mui = (root / "studio/src/mui_preview.rs").read_text()
lib = (root / "studio/src/lib.rs").read_text()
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


chk("studio wires mui_preview module",
    "pub mod mui_preview;" in lib
    and "crate::mui_preview::mui_preview" in rs)
for kind in ["mui_app_bar", "mui_input", "mui_textarea",
             "mui_search_field", "mui_switch", "mui_radio",
             "mui_slider", "mui_progress", "mui_card",
             "mui_avatar", "mui_empty_state",
             "mui_date_picker", "mui_image", "mui_column",
             "mui_row", "mui_grid", "mui_scroll", "mui_wrap",
             "mui_tab_bar", "mui_divider", "mui_spacer"]:
    chk(f"preview knows {kind}", f'"{kind}"' in mui)
for setter in ["mui_set_flex", "mui_set_padding", "mui_set_gap",
               "mui_set_align", "mui_set_justify",
               "mui_set_pref_size", "mui_set_margin",
               "mui_set_columns", "mui_set_scroll",
               "mui_set_visible", "mui_set_background",
               "mui_set_color", "mui_select_tab"]:
    chk(f"preview honours {setter}", f'"{setter}"' in mui)
for fn in ["fn measure(", "fn measure_column", "fn measure_row",
           "fn measure_grid", "fn measure_wrap",
           "fn arrange_column", "fn arrange_row",
           "fn arrange_grid", "fn arrange_scroll",
           "fn arrange_wrap", "fn arrange_stack",
           "fn flex_sizes", "fn shrink_overflow"]:
    chk(f"layout engine {fn}", fn in mui)
chk("engine tokens appbar/tabbar/touch",
    r'\"appbar_h\":56' in mui and r'\"tabbar_h\":64' in mui
    and r'\"touch_target\":48' in mui)
chk("engine schemes light+dark full",
    all(c in mui for c in ["#2563eb", "#60a5fa", "#f8fafc",
                           "#020617", "#dbeafe", "#1e3a8a",
                           "#e2e8f0", "#26344a", "#dc2626"]))
chk("layout contract in theme JSON",
    '\\"layout\\":\\"measure-arrange\\"' in mui
    and "scroll_content_h" in mui and "dynamic_text" in mui)
chk("scroll clipping emitted",
    r'\"clipped\"' in mui and "clip_top" in mui
    and "clip_bottom" in mui and "content_h" in mui)
chk("RTL row mirror + column logical align",
    "ctx.rtl" in mui and "360 - tab_w" in mui)
chk("default-state branches + loop templates",
    "default_env" in mui and "keyboard_open" in mui
    and "clone_subtree" in mui and "loop_count" in mui)
chk("dynamic text keeps its box",
    r'\"dynamic\"' in mui and "eval_string" in mui)
chk("duplicate root labels capped at 2", "*seen > 2" in mui)
chk("bare tabs pin to canvas bottom", "576" in mui)
for test in ["preview_mui_layout_row_flex_rtl_and_tab_bar_flow",
             "preview_mui_layout_grid_scroll_card_and_branches",
             "preview_mui_layout_loop_template_and_dynamic_text"]:
    chk(f"unit test {test}", test in rs)

chk("ui renders mui theme", 'liveData.theme.engine==="mui"' in ui)
chk("ui appbar/switch/tab/scroll styles",
    ".lw.appbar" in ui and ".lw.switch" in ui
    and ".lw.tab" in ui and ".lw.tabbar" in ui
    and ".lw.scroll" in ui and ".lw.divider" in ui
    and ".lw.avatar" in ui and ".lw.badge" in ui)
chk("ui engine resolved colours",
    "theme.primary_container" in ui
    and "theme.on_primary_container" in ui
    and "theme.surface_variant" in ui)
chk("ui per-widget bg/fg + clip-path",
    "w.bg" in ui and "w.fg" in ui and "clipPath" in ui)
chk("ui preview full-strength, no pale wash or dots",
    'opacity=".45"' not in ui and ".lw.dynamic{opacity" not in ui
    and 'w.dynamic?"···"' not in ui and "skel" not in ui)
chk("ui preview pane is the app only (no chrome text)",
    all(x not in ui for x in [
        "live-head", "live-screens", "live-status", "live-empty",
        "live-diag", "liveEmpty", "liveWidgets", "computedBadge",
        "livePreview"])
    and 'id="live-dots"' in ui
    and 'b.setAttribute("aria-label",name)' in ui
    and "b.textContent=name" not in ui)
chk("ui real tab bar + app identity accents",
    "tabbar-ui" in ui and "studio-ui" in ui and "--acc" in ui
    and "studio_ui_identity_theme" in rs and '"*"' in rs)
chk("ui phone fills pane, refits on stage resize",
    "ResizeObserver" in ui and "visibleH" in ui
    and "Math.min(1,avail/360" not in ui)
chk("mui Arabic measure wider + 1.6 leading",
    "0.64" in mui and "* 8 + 2) / 5" in mui)
chk("ui field label + empty-state label",
    "w.label" in ui and 'class="fld"' in ui
    and 'class="empty"' in ui)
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
