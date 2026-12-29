# `std/studio_ui.yev`

YEV Studio preview UI engine (written in YEV).

This is the phone-side half of the shared Studio design
system: it renders the ui_screen/ui_add_* design a
developer authored (360x640 coordinates) with exactly
the Studio live preview identity -- navy gradient
#0b1226/#101c3a/#14264d, cards, primary gradient
#0ea47a->#2563eb, bottom bar #0d1526 with active
#34d399, full nav labels and drawn icons -- directly
on std/gfx.yev (also YEV). What the developer sees in
the preview is what this engine draws on the phone.

Performance contract: the text-label cache is carried
across frames, fills are opaque row segments (no
per-pixel alpha/gradient sampling), and touch moves
that change nothing request no redraw. Measured on the
host at 607x1350: ~14ms/frame (the previous generic
light list renderer measured ~160ms at 810x1800).

The only non-YEV layer is the Android bridge
(android/yev_android_bridge.c + Java shim) that owns
the window, touch, keyboard and Keystore; it calls the
studio_android_* functions below through the generated
yev_android_* contract wrappers.

Live data: an app may bind a button to a real HTTPS JSON
API with ui_live_source/ui_live_field (see
std/live_api.yev). This file owns only the generic half
-- binding declaration, {key} template substitution,
loading/ok/error state and the refresh button -- so apps
without live data do not link the TLS stack. The fetch
itself runs on a spawned task in std/live_api.yev, which
build_apk.py imports only for apps that declare a live
source; results arrive on live_channel and are applied
by live_poll, called from the bridge poll loop.

## Status

**(2) complete except deferred device/platform proof** — component `studio_ui`; audit basis: preview-identical phone UI engine in YEV; device proof is the user phone test (studio fix). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/studio_ui.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/studio_ui.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/studio_ui.yev (see docs/std/studio_ui.md).
// Build and run: yevc run examples/std/studio_ui.yev
// Expected stdout:
// studio-apk screens: 1
// studio-apk widgets: 1
// studio-apk frame pixels: 230400
// studio-apk a11y bytes: 136
// studio-apk self-test ok
import "../../std/studio_ui.yev";

fn main() -> Int {
    return studio_ui_selftest();
}
```

Output:

```output
studio-apk screens: 1
studio-apk widgets: 1
studio-apk frame pixels: 230400
studio-apk a11y bytes: 136
studio-apk self-test ok
```

## Types

- `struct UiApp`
- `struct StudioAndroidApp`

## Constants

`STUDIO_FLAG_REDRAW`, `STUDIO_FLAG_SHOW_KEYBOARD`, `STUDIO_FLAG_HIDE_KEYBOARD`, `STUDIO_FLAG_HAPTIC`, `STUDIO_FLAG_SHARE`, `STUDIO_FLAG_IMPORT_FILE`, `STUDIO_FLAG_SECURE_BACKUP`, `STUDIO_FLAG_SECURE_RESTORE`, `STUDIO_FLAG_ANIMATE_START`, `STUDIO_FLAG_ANIMATE_STOP`, `STUDIO_LIVE_IDLE`, `STUDIO_LIVE_LOADING`, `STUDIO_LIVE_OK`, `STUDIO_LIVE_ERROR`, `STUDIO_TOUCH_DOWN`, `STUDIO_TOUCH_UP`, `STUDIO_TOUCH_MOVE`, `STUDIO_A11Y_CLICK`, `STUDIO_A11Y_LONG_CLICK`, `STUDIO_A11Y_FOCUS`, `STUDIO_A11Y_CLEAR_FOCUS`, `STUDIO_A11Y_INPUT_FOCUS`, `STUDIO_A11Y_CLEAR_INPUT_FOCUS`

## Functions

105 top-level functions. Methods on the types above are documented by their declarations in `std/studio_ui.yev` and by `yevc doc std/studio_ui.yev`.

```text
fn studio_ui_new() -> UiApp
fn studio_collector_copy(s: &String) -> String
fn studio_collect(app: &mut UiApp, kind: Int, x: Int, y: Int, w: Int, h: Int, text: &String, value: Int) -> Int
fn ui_screen(app: &mut UiApp, name: &String) -> Int
fn ui_add_panel(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_label(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_button(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_textfield(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_checkbox(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, checked: Int) -> Int
fn ui_add_slider(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, value: Int) -> Int
fn ui_add_progress(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, value: Int) -> Int
fn ui_live_source(app: &mut UiApp, url: &String) -> Int
fn ui_live_button(app: &mut UiApp, trigger: &String) -> Int
fn ui_live_field(app: &mut UiApp, key: &String, path: &String, format: &String) -> Int
fn studio_copy(s: &String) -> String
fn studio_join(pieces: List<String>) -> String
fn studio_contains(hay: &String, needle: &String) -> Bool
fn studio_clean(s: &String) -> String
fn studio_escape(s: &String) -> String
fn studio_unescape(s: &String) -> String
fn studio_screen_name(app: &StudioAndroidApp) -> String
fn studio_is_nav(app: &StudioAndroidApp, i: Int) -> Bool
fn studio_nav_labels(app: &StudioAndroidApp) -> List<String>
fn studio_screen_of_label(app: &StudioAndroidApp, label: &String) -> Int
fn studio_col(dark: Bool, dark_c: Int, light_c: Int) -> Int
fn studio_text_col(dark: Bool) -> Int
fn studio_muted_col(dark: Bool) -> Int
fn studio_faint_col(dark: Bool) -> Int
fn studio_card_fill(dark: Bool) -> Int
fn studio_card_alpha(dark: Bool) -> Int
fn studio_border_col(dark: Bool) -> Int
fn studio_px(canvas_w: Int, design: Int) -> Int
fn studio_top_px(app: &StudioAndroidApp, frame_w: Int) -> Int
fn studio_nav_inset_dp(app: &StudioAndroidApp) -> Int
fn studio_keyboard_dp(app: &StudioAndroidApp) -> Int
fn studio_ratio_milli(app: &StudioAndroidApp, frame_w: Int) -> Int
fn studio_nav_h_px(app: &StudioAndroidApp, frame_w: Int) -> Int
fn studio_keyboard_px(app: &StudioAndroidApp, frame_w: Int) -> Int
fn studio_widget_rect(app: &StudioAndroidApp, i: Int, frame_w: Int) -> (Int, Int, Int, Int)
fn studio_measure_cached(canvas: &GfxCanvas, text: &String, scale: Int, weight: Int) -> Int
fn studio_draw_text(font_scale_milli: Int, canvas: &mut GfxCanvas, text: &String, x: Int, y: Int, w: Int, h: Int, font_design: Int, color: Int, weight: Int, align: Int) -> Unit
fn studio_isqrt(n: Int) -> Int
fn studio_fill_rounded(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, r: Int, color: Int) -> Unit
fn studio_card(dark: Bool, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius_design: Int, fill_color: Int, border_color: Int, pressed: Bool) -> Unit
fn studio_primary_button(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, pressed: Bool, accent: Int, accent2: Int) -> Unit
fn studio_is_primary(text: &String) -> Bool
fn studio_nav_icon(canvas: &mut GfxCanvas, label: &String, cx: Int, cy: Int, size: Int, color: Int) -> Unit
fn studio_search_query(app: &StudioAndroidApp) -> String
fn studio_row_visible(app: &StudioAndroidApp, i: Int) -> Bool
fn studio_is_deleted(app: &StudioAndroidApp, i: Int) -> Bool
fn studio_deletable(app: &StudioAndroidApp, i: Int) -> Bool
fn studio_haptic_allowed(app: &StudioAndroidApp) -> Bool
fn studio_strip_haptic(app: &StudioAndroidApp, flags: Int) -> Int
fn studio_render(app: &mut StudioAndroidApp, canvas: &mut GfxCanvas) -> Unit
fn studio_toast(app: &mut StudioAndroidApp, message: &String) -> Unit
fn studio_goto(app: &mut StudioAndroidApp, screen: Int) -> Unit
fn studio_payload(app: &StudioAndroidApp) -> String
fn studio_parse_int(s: &String) -> Int
fn studio_split(s: &String, sep: Int) -> List<String>
fn studio_live_substitute(app: &StudioAndroidApp, template: &String) -> String
fn studio_live_apply(app: &mut StudioAndroidApp) -> Unit
fn studio_live_set_value(app: &mut StudioAndroidApp, key: &String, value: &String) -> Unit
fn studio_live_seed(app: &mut StudioAndroidApp, key: &String, value: &String) -> Int
fn studio_live_trigger(app: &StudioAndroidApp) -> String
fn studio_live_begin(app: &mut StudioAndroidApp) -> Int
fn studio_android_poll_flags(app: &mut StudioAndroidApp) -> Int
fn studio_button_action(app: &mut StudioAndroidApp, idx: Int) -> Int
fn studio_hit(app: &StudioAndroidApp, x_dp: Int, y_dp: Int) -> Int
fn studio_slider_set(app: &mut StudioAndroidApp, idx: Int, x_dp: Int) -> Unit
fn studio_identity_for(name: &String) -> (Int, Int, Int)
fn studio_set_identity(app: &mut StudioAndroidApp, accent: Int, accent2: Int, icon_style: Int) -> Unit
fn studio_motif(app: &StudioAndroidApp, canvas: &mut GfxCanvas, x: Int, y: Int, size: Int) -> Unit
fn studio_android_create(app_name: &String, collected: UiApp, state_path: &String, w_dp: Int, h_dp: Int, density_milli: Int, rtl: Int, system_dark: Int) -> StudioAndroidApp
fn studio_android_resize(app: &mut StudioAndroidApp, w_dp: Int, h_dp: Int, density_milli: Int) -> Int
fn studio_android_touch(app: &mut StudioAndroidApp, action: Int, x_dp: Int, y_dp: Int) -> Int
fn studio_android_key(app: &mut StudioAndroidApp, code: Int) -> Int
fn studio_android_text(app: &mut StudioAndroidApp, text: &String) -> Int
fn studio_android_lifecycle(app: &mut StudioAndroidApp, event: Int) -> Int
fn studio_android_permission_result(app: &mut StudioAndroidApp, granted: Int) -> Int
fn studio_android_permission_state(app: &mut StudioAndroidApp, granted: Int) -> Int
fn studio_android_deep_link(app: &mut StudioAndroidApp, uri: &String) -> Int
fn studio_android_frame(app: &mut StudioAndroidApp, w_px: Int, h_px: Int) -> List<Int>
fn studio_android_state_info(app: &StudioAndroidApp) -> Int
fn studio_android_semantics(app: &mut StudioAndroidApp) -> String
fn studio_android_os_settings(app: &mut StudioAndroidApp, font_scale_milli: Int, safe_l: Int, safe_t: Int, safe_r: Int, safe_b: Int, os_bits: Int) -> Int
fn studio_a11y_role(kind: Int) -> Int
fn studio_android_a11y_tree(app: &mut StudioAndroidApp) -> String
fn studio_android_a11y_action(app: &mut StudioAndroidApp, index: Int, action: Int) -> Int
fn studio_android_a11y_set_text(app: &mut StudioAndroidApp, index: Int, text: &String) -> Int
fn studio_android_poll_announcement(app: &mut StudioAndroidApp) -> String
fn studio_android_haptic_pattern(app: &StudioAndroidApp) -> Int
fn studio_android_share_text(app: &StudioAndroidApp) -> String
fn studio_index_of(hay: &String, needle: &String) -> Int
fn studio_android_file_result(app: &mut StudioAndroidApp, op: Int, outcome: Int, text: &String) -> Int
fn studio_android_shared_text(app: &mut StudioAndroidApp, text: &String) -> Int
fn studio_android_secure_payload(app: &StudioAndroidApp) -> String
fn studio_truncate_extras(app: &mut StudioAndroidApp) -> Unit
fn studio_android_secure_restore(app: &mut StudioAndroidApp, payload: &String) -> Int
fn studio_android_secure_result(app: &mut StudioAndroidApp, op: Int, outcome: Int) -> Int
fn studio_android_sensors_wanted(app: &StudioAndroidApp) -> Int
fn studio_android_sensor_capabilities( app: &mut StudioAndroidApp, mask: Int) -> Int
fn studio_android_sensor_status(app: &mut StudioAndroidApp, sensor_type: Int, outcome: Int) -> Int
fn studio_android_adapter_facts(app: &mut StudioAndroidApp, facts: Int, gles_milli: Int, sdk: Int) -> Int
fn studio_android_sensor_event(app: &mut StudioAndroidApp, sensor_type: Int, x: Int, y: Int, z: Int) -> Int
fn studio_ui_selftest() -> Int
```
