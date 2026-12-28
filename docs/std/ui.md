# `std/ui.yev`

YEV UI engine (written in YEV): retained-mode widgets, layout,
and an event queue, rendered onto a gfx canvas (std/gfx.yev).

Honest scope: there is no OS window and no real mouse/keyboard
backend yet. Input is injected programmatically --
ui_pointer_move/down/up and ui_key -- exactly the calls a future
platform backend (X11/Wayland/Android) would make, and exactly
what tests drive. Output is pixels on a GfxCanvas, exportable as
a real PPM image (ui_render_to_ppm). The widget/layout/event
model itself is complete and backend-independent.

Model: a UiApp owns a flat list of widgets; add order is z-order
(later widgets draw and hit-test on top). Every widget has a
stable id (never reused). Panels can auto-layout their direct
children (vbox/hbox with padding and gap) via ui_relayout, and
free-standing layout helpers position explicit id lists.
Text: every widget label renders through the gfx text engine
(gfx_draw_text_unicode: Arabic shaping, bidi ordering,
anti-aliased rasterization). The byte-wise ASCII draw_text is
never used for widget text -- it turned Arabic labels into
'?' glyphs (closure34-d audit).

Events queue up in the app; the program polls them with
ui_poll_event (the SDL-style model -- closures cannot be stored
in lists and called in current YEV, so callbacks are not used).

## Status

**(2) complete except deferred device/platform proof** — component `ui`; audit basis: closure16-d (2) list #15. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/ui.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/ui.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/ui.yev (see docs/std/ui.md).
// Build and run: yevc run examples/std/ui.yev
// Expected stdout:
// widgets=2
import "../../std/ui.yev";

fn main() -> Int {
    var app = ui_app_new(320, 240);
    ui_add_label(&mut app, 10, 10, 200, 24, &"Hello YEV");
    ui_add_button(&mut app, 10, 50, 120, 40, &"Save");
    println("widgets=" + to_string(ui_widget_count(&app)));
    return 0;
}
```

Output:

```output
widgets=2
```

## Types

- `struct UiWidget`
- `struct UiEvent`
- `struct UiApp`
- `struct UiVirtualList`
- `struct UiRecyclePool`

## Constants

`UI_PANEL`, `UI_LABEL`, `UI_BUTTON`, `UI_CHECKBOX`, `UI_SLIDER`, `UI_PROGRESS`, `UI_TEXTFIELD`, `UI_LAYOUT_NONE`, `UI_LAYOUT_VBOX`, `UI_LAYOUT_HBOX`, `UI_EVENT_CLICK`, `UI_EVENT_PRESS`, `UI_EVENT_RELEASE`, `UI_EVENT_HOVER`, `UI_EVENT_CHANGE`, `UI_EVENT_FOCUS`, `UI_EVENT_KEY`, `UI_KEY_BACKSPACE`, `UI_KEY_TAB`, `UI_KEY_ENTER`, `UI_KEY_ESCAPE`, `UI_KEY_SPACE`, `UI_KEY_LEFT`, `UI_KEY_RIGHT`, `UI_KEY_UP`, `UI_KEY_DOWN`, `UI_KEY_HOME`, `UI_KEY_END`, `UI_KEY_DELETE`, `UI_SWITCH`, `UI_RADIO`, `UI_DROPDOWN`, `UI_ALIGN_START`, `UI_ALIGN_CENTER`, `UI_ALIGN_END`, `UI_ALIGN_NEAREST`, `UI_EVENT_APPEAR`, `UI_EVENT_DISAPPEAR`, `UI_EVENT_BLUR`, `UI_EVENT_SUBMIT`, `UI_EVENT_LONG_PRESS`

## Functions

123 top-level functions. Methods on the types above are documented by their declarations in `std/ui.yev` and by `yevc doc std/ui.yev`.

```text
fn ui_sat_add(a: Int, b: Int) -> Int
fn ui_sat_sub(a: Int, b: Int) -> Int
fn ui_sat_mul(a: Int, b: Int) -> Int
fn ui_app_new(w: Int, h: Int) -> UiApp
fn ui_theme_light(app: &mut UiApp) -> Unit
fn ui_theme_dark(app: &mut UiApp) -> Unit
fn ui_index(app: &UiApp, id: Int) -> Int
fn ui_exists(app: &UiApp, id: Int) -> Bool
fn ui_widget_count(app: &UiApp) -> Int
fn ui_add_widget(app: &mut UiApp, kind: Int, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_panel(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int) -> Int
fn ui_add_label(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_button(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String) -> Int
fn ui_add_checkbox(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, checked: Bool) -> Int
fn ui_add_slider(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, value: Int) -> Int
fn ui_add_progress(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, value: Int) -> Int
fn ui_add_textfield(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, max_len: Int) -> Int
fn ui_set_text(app: &mut UiApp, id: Int, text: &String) -> Unit
fn ui_get_text(app: &UiApp, id: Int) -> String
fn ui_set_visible(app: &mut UiApp, id: Int, visible: Bool) -> Unit
fn ui_set_enabled(app: &mut UiApp, id: Int, enabled: Bool) -> Unit
fn ui_set_checked(app: &mut UiApp, id: Int, checked: Bool) -> Unit
fn ui_get_checked(app: &UiApp, id: Int) -> Bool
fn ui_set_value(app: &mut UiApp, id: Int, value: Int) -> Unit
fn ui_get_value(app: &UiApp, id: Int) -> Int
fn ui_set_position(app: &mut UiApp, id: Int, x: Int, y: Int) -> Unit
fn ui_set_size(app: &mut UiApp, id: Int, w: Int, h: Int) -> Unit
fn ui_get_x(app: &UiApp, id: Int) -> Int
fn ui_get_y(app: &UiApp, id: Int) -> Int
fn ui_get_w(app: &UiApp, id: Int) -> Int
fn ui_get_h(app: &UiApp, id: Int) -> Int
fn ui_set_colors(app: &mut UiApp, id: Int, fg: Int, bg: Int) -> Unit
fn ui_set_text_scale(app: &mut UiApp, id: Int, scale: Int) -> Unit
fn ui_set_parent(app: &mut UiApp, id: Int, parent: Int) -> Unit
fn ui_set_layout(app: &mut UiApp, id: Int, layout: Int, padding: Int, gap: Int) -> Unit
fn ui_remove(app: &mut UiApp, id: Int) -> Int
fn ui_relayout_panel(app: &mut UiApp, panel_id: Int, depth: Int) -> Unit
fn ui_relayout(app: &mut UiApp) -> Unit
fn ui_fit_panel(app: &mut UiApp, id: Int) -> Bool
fn ui_layout_hbox(app: &mut UiApp, ids: &List<Int>, x: Int, y: Int, gap: Int) -> Unit
fn ui_layout_vbox(app: &mut UiApp, ids: &List<Int>, x: Int, y: Int, gap: Int) -> Unit
fn ui_layout_grid(app: &mut UiApp, ids: &List<Int>, x: Int, y: Int, cols: Int, cell_w: Int, cell_h: Int, gap: Int) -> Unit
fn ui_center_widget(app: &mut UiApp, id: Int, rx: Int, ry: Int, rw: Int, rh: Int) -> Unit
fn ui_emit(app: &mut UiApp, kind: Int, widget_id: Int, x: Int, y: Int, key: Int, value: Int) -> Unit
fn ui_event_count(app: &UiApp) -> Int
fn ui_poll_event(app: &mut UiApp) -> Option<UiEvent>
fn ui_clear_events(app: &mut UiApp) -> Unit
fn ui_is_interactive(kind: Int) -> Bool
fn ui_is_descendant_or_self(app: &UiApp, id: Int, ancestor: Int) -> Bool
fn ui_effectively_visible(app: &UiApp, at: Int) -> Bool
fn ui_effectively_enabled(app: &UiApp, at: Int) -> Bool
fn ui_hit_test(app: &UiApp, x: Int, y: Int) -> Int
fn ui_set_focus(app: &mut UiApp, id: Int) -> Unit
fn ui_focused(app: &UiApp) -> Int
fn ui_slider_set_from_x(app: &mut UiApp, id: Int, x: Int) -> Unit
fn ui_activate(app: &mut UiApp, id: Int) -> Unit
fn ui_dropdown_list_y(app: &UiApp, at: Int, count: Int) -> Int
fn ui_dropdown_option_at(app: &UiApp, x: Int, y: Int) -> (Int, Int)
fn ui_close_open_dropdowns(app: &mut UiApp, except_id: Int) -> Unit
fn ui_pointer_move(app: &mut UiApp, x: Int, y: Int) -> Unit
fn ui_pointer_down(app: &mut UiApp, x: Int, y: Int) -> Unit
fn ui_pointer_up(app: &mut UiApp, x: Int, y: Int) -> Unit
fn ui_key(app: &mut UiApp, key: Int) -> Unit
fn ui_widget_fg(app: &UiApp, at: Int) -> Int
fn ui_widget_bg(app: &UiApp, at: Int) -> Int
fn ui_maybe_disabled(color: Int, enabled: Bool) -> Int
fn ui_draw_text(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale: Int) -> Unit
fn ui_draw_centered_text(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, text: &String, color: Int, scale: Int) -> Unit
fn ui_draw_fitted_text(canvas: &mut GfxCanvas, x: Int, y: Int, max_w: Int, text: &String, color: Int, scale: Int) -> Unit
fn ui_draw_centered_fitted_text(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, text: &String, color: Int, scale: Int) -> Unit
fn ui_render_widget(app: &UiApp, at: Int, canvas: &mut GfxCanvas) -> Unit
fn ui_render(app: &UiApp, canvas: &mut GfxCanvas) -> Unit
fn ui_render_to_ppm(app: &UiApp, path: &String) -> Bool
fn ui_is_interactive2(kind: Int) -> Bool
fn ui_add_switch(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, on: Bool) -> Int
fn ui_switch_toggle(app: &mut UiApp, id: Int) -> Bool
fn ui_add_radio(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, text: &String, parent: Int) -> Int
fn ui_radio_select(app: &mut UiApp, id: Int) -> Bool
fn ui_radio_selected(app: &UiApp, parent: Int) -> Int
fn ui_dropdown_options(app: &UiApp, id: Int) -> List<String>
fn ui_add_dropdown(app: &mut UiApp, x: Int, y: Int, w: Int, h: Int, options: &List<String>) -> Int
fn ui_dropdown_is_open(app: &UiApp, id: Int) -> Bool
fn ui_dropdown_toggle(app: &mut UiApp, id: Int) -> Bool
fn ui_dropdown_select(app: &mut UiApp, id: Int, index: Int) -> Int
fn ui_dropdown_selected_text(app: &UiApp, id: Int) -> String
fn ui_wrap_text(text: &String, max_chars: Int) -> List<String>
fn ui_cps_to_string(cps: &List<Int>) -> String
fn ui_mirror_rtl(app: &mut UiApp) -> Unit
fn ui_render_extra(app: &UiApp, canvas: &mut GfxCanvas) -> Unit
fn ui_vlist_rebuild(vl: &mut UiVirtualList) -> Unit
fn ui_vlist_new(heights: &List<Int>, viewport_h: Int, overscan: Int) -> UiVirtualList
fn ui_vlist_uniform(count: Int, item_h: Int, viewport_h: Int, overscan: Int) -> UiVirtualList
fn ui_vlist_count(vl: &UiVirtualList) -> Int
fn ui_vlist_total_height(vl: &UiVirtualList) -> Int
fn ui_vlist_max_scroll(vl: &UiVirtualList) -> Int
fn ui_vlist_set_viewport(vl: &mut UiVirtualList, viewport_h: Int) -> Unit
fn ui_vlist_set_scroll(vl: &mut UiVirtualList, scroll: Int) -> Int
fn ui_vlist_scroll_by(vl: &mut UiVirtualList, delta: Int) -> Int
fn ui_vlist_page_down(vl: &mut UiVirtualList) -> Int
fn ui_vlist_page_up(vl: &mut UiVirtualList) -> Int
fn ui_vlist_item_top(vl: &UiVirtualList, index: Int) -> Int
fn ui_vlist_item_height(vl: &UiVirtualList, index: Int) -> Int
fn ui_vlist_index_at(vl: &UiVirtualList, y: Int) -> Int
fn ui_vlist_first_visible(vl: &UiVirtualList) -> Int
fn ui_vlist_last_visible(vl: &UiVirtualList) -> Int
fn ui_vlist_window(vl: &UiVirtualList) -> (Int, Int)
fn ui_vlist_window_count(vl: &UiVirtualList) -> Int
fn ui_vlist_ensure_visible(vl: &mut UiVirtualList, index: Int, align: Int) -> Int
fn ui_vlist_scroll_fraction(vl: &UiVirtualList) -> Int
fn ui_vlist_set_fraction(vl: &mut UiVirtualList, per_mille: Int) -> Int
fn ui_vlist_set_height(vl: &mut UiVirtualList, index: Int, height: Int) -> Bool
fn ui_vlist_insert(vl: &mut UiVirtualList, index: Int, height: Int) -> Bool
fn ui_vlist_remove(vl: &mut UiVirtualList, index: Int) -> Bool
fn ui_vlist_render(vl: &UiVirtualList, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, labels: &List<String>, fg: Int, band_a: Int, band_b: Int) -> Int
fn ui_pool_new(capacity: Int) -> UiRecyclePool
fn ui_pool_capacity(pool: &UiRecyclePool) -> Int
fn ui_pool_slot_of(pool: &UiRecyclePool, item: Int) -> Int
fn ui_pool_item_at(pool: &UiRecyclePool, slot: Int) -> Int
fn ui_pool_assign(pool: &mut UiRecyclePool, first: Int, last: Int) -> Int
fn ui_theme_high_contrast(app: &mut UiApp) -> Unit
fn ui_appear(app: &mut UiApp, id: Int) -> Unit
fn ui_disappear(app: &mut UiApp, id: Int) -> Unit
fn ui_render_dirty(app: &UiApp, canvas: &mut GfxCanvas, previous: &GfxCanvas) -> (Int, Int, Int, Int)
```
