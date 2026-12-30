# `std/mobile_ui.yev`

YEV mobile UI engine (written in YEV): the phone-interface
section of the specification -- a retained-mode component tree
with real measure/arrange layout, touch/focus events, form
validation, theming, and per-node accessibility semantics,
rendered onto a gfx canvas (std/gfx.yev) and exportable as a
real PPM image, plus a testable textual semantic tree and an
export into the std/accessibility.yev tree a screen-reader
bridge would consume.

Honest scope: there is no OS window and no real touch/keyboard
backend yet. Input is injected programmatically --
mui_touch_down/move/up, mui_key, mui_keyboard_show/hide,
mui_rotate -- exactly the calls a future platform backend
(Android/iOS) would make, and exactly what tests drive. Output
is pixels on a GfxCanvas (mui_render / mui_render_to_ppm) and
semantic data (mui_semantic_tree_text / mui_export_a11y). The
component/layout/event model itself is complete and
backend-independent.

Units: all geometry is in density-independent points (dp).
mui_dp_to_px converts with the app density (per-mille, so 2000
is a 2x retina-class display); text sizes are in sp and scale
with the dynamic-type font scale (per-mille, 1000 = default).
Layout honours safe-area insets, the on-screen keyboard inset,
orientation, and RTL row/drawer mirroring. Call mui_layout
after building or mutating the tree (touch/key injection lays
out first, so injected input always sees fresh bounds).

Components:
basic      Text Icon Image Button Input TextArea Checkbox
Radio Switch Slider
layout     Column Row Stack Grid Scroll List LazyList
Overlay SafeArea
composite  AppBar TabBar NavigationBar Drawer Dialog
BottomSheet Menu Toast (Tab / MenuItem children)
input      DatePicker TimePicker SearchField Form
ValidationMessage + keyboard handling
content    Card Avatar Badge Progress Chart EmptyState
LoadingState
theming    Themes (light/dark/system) DesignTokens
Typography ColorScheme DynamicType DarkMode

Events queue in the app (the SDL-style model of std/ui.yev --
closures cannot be stored in lists and called in current YEV,
so callbacks are not used); poll them with mui_poll_event.

## Status

**(2) complete except deferred device/platform proof** — component `android`; audit basis: closure16-d (2) list #30. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/mobile_ui.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/mobile_ui.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/mobile_ui.yev (see docs/std/mobile_ui.md).
// Build and run: yevc run examples/std/mobile_ui.yev
// Expected stdout:
// clamp=100
// max=9
// text=42
import "../../std/mobile_ui.yev";

fn main() -> Int {
    println("clamp=" + to_string(mui_clamp(150, 0, 100)));
    println("max=" + to_string(mui_max(3, 9)));
    println("text=" + mui_int_to_string(42));
    return 0;
}
```

Output:

```output
clamp=100
max=9
text=42
```

## Types

- `struct MuiTokens`
- `struct MuiTypography`
- `struct MuiColorScheme`
- `struct MuiNode`
- `struct MuiEvent`
- `struct MuiApp`
- `struct MuiHostInputs`
- `struct MuiSectionList`
- `struct MuiLifecycle`
- `struct MuiPointerEvent`
- `struct MuiPinch`
- `struct MuiShortcut`
- `struct MuiDragSession`
- `struct MuiDesc`
- `struct MuiPatch`
- `struct MuiTextEditor`
- `struct MuiCanvasRegistry`

## Constants

`MUI_TEXT`, `MUI_ICON`, `MUI_IMAGE`, `MUI_BUTTON`, `MUI_INPUT`, `MUI_TEXTAREA`, `MUI_CHECKBOX`, `MUI_RADIO`, `MUI_SWITCH`, `MUI_SLIDER`, `MUI_COLUMN`, `MUI_ROW`, `MUI_STACK`, `MUI_GRID`, `MUI_SCROLL`, `MUI_LIST`, `MUI_LAZY_LIST`, `MUI_OVERLAY`, `MUI_SAFE_AREA`, `MUI_APP_BAR`, `MUI_TAB_BAR`, `MUI_NAVIGATION_BAR`, `MUI_DRAWER`, `MUI_DIALOG`, `MUI_BOTTOM_SHEET`, `MUI_MENU`, `MUI_TOAST`, `MUI_TAB`, `MUI_MENU_ITEM`, `MUI_DATE_PICKER`, `MUI_TIME_PICKER`, `MUI_SEARCH_FIELD`, `MUI_FORM`, `MUI_VALIDATION_MESSAGE`, `MUI_CARD`, `MUI_AVATAR`, `MUI_BADGE`, `MUI_PROGRESS`, `MUI_CHART`, `MUI_EMPTY_STATE`, `MUI_LOADING_STATE`, `MUI_SCREEN`, `MUI_COMPONENT`, `MUI_SECURE_FIELD`, `MUI_RADIO_GROUP`, `MUI_TABLE`, `MUI_NAVIGATION_STACK`, `MUI_TAB_VIEW`, `MUI_LIST_VIEW`, `MUI_CANVAS_NODE`, `MUI_FLOW`, `MUI_WRAP`, `MUI_SPACER`, `MUI_DIVIDER`, `MUI_RICH_TEXT`, `MUI_LABEL`, `MUI_SELECTABLE_TEXT`, `MUI_PICKER`, `MUI_GESTURE_AREA`, `MUI_DRAG_AREA`, `MUI_DROP_ZONE`, `MUI_CONTEXT_MENU`, `MUI_TOOLTIP`, `MUI_ROUTE`, `MUI_PANEL`, `MUI_COLLECTION`, `MUI_STATUS_BAR`, `MUI_KEYBOARD_AVOIDANCE`, `MUI_WINDOW`, `MUI_VIDEO_NODE`, `MUI_MAP_VIEW`, `MUI_SHEET`, `MUI_ALIGN_START`, `MUI_ALIGN_CENTER`, `MUI_ALIGN_END`, `MUI_ALIGN_STRETCH`, `MUI_JUSTIFY_START`, `MUI_JUSTIFY_CENTER`, `MUI_JUSTIFY_END`, `MUI_JUSTIFY_SPACE_BETWEEN`, `MUI_JUSTIFY_SPACE_AROUND`, `MUI_PORTRAIT`, `MUI_LANDSCAPE`, `MUI_THEME_LIGHT`, `MUI_THEME_DARK`, `MUI_THEME_SYSTEM`, `MUI_TEXT_BODY`, `MUI_TEXT_DISPLAY`, `MUI_TEXT_TITLE`, `MUI_TEXT_SUBTITLE`, `MUI_TEXT_CAPTION`, `MUI_TEXT_BUTTON`, `MUI_TEXT_HEADLINE`, `MUI_CHART_BAR`, `MUI_CHART_LINE`, `MUI_CHART_PIE`, `MUI_VALIDATE_NONE`, `MUI_VALIDATE_REQUIRED`, `MUI_VALIDATE_EMAIL`, `MUI_VALIDATE_NUMBER`, `MUI_VALIDATE_INTEGER`, `MUI_VALIDATE_PHONE`, `MUI_VALIDATE_DATE`, `MUI_VALIDATE_TIME`, `MUI_EVENT_TAP`, `MUI_EVENT_PRESS`, `MUI_EVENT_RELEASE`, `MUI_EVENT_LONG_PRESS`, `MUI_EVENT_SWIPE`, `MUI_EVENT_SCROLL`, `MUI_EVENT_CHANGE`, `MUI_EVENT_FOCUS`, `MUI_EVENT_BLUR`, `MUI_EVENT_SUBMIT`, `MUI_EVENT_SELECT`, `MUI_EVENT_DISMISS`, `MUI_EVENT_OPEN`, `MUI_EVENT_VALIDATION`, `MUI_EVENT_KEYBOARD`, `MUI_EVENT_ORIENTATION`, `MUI_EVENT_APPEAR`, `MUI_EVENT_DISAPPEAR`, `MUI_EVENT_DRAG_START`, `MUI_EVENT_DRAG`, `MUI_EVENT_DROP`, `MUI_EVENT_WHEEL`, `MUI_EVENT_PINCH`, `MUI_EVENT_HOVER`, `MUI_EVENT_ROTATE_GESTURE`, `MUI_SWIPE_LEFT`, `MUI_SWIPE_RIGHT`, `MUI_SWIPE_UP`, `MUI_SWIPE_DOWN`, `MUI_KEY_BACKSPACE`, `MUI_KEY_TAB`, `MUI_KEY_ENTER`, `MUI_KEY_ESCAPE`, `MUI_KEY_SPACE`, `MUI_KEY_LEFT`, `MUI_KEY_RIGHT`, `MUI_KEY_UP`, `MUI_KEY_DOWN`, `MUI_KEY_SHIFT_TAB`, `MUI_ICON_NONE`, `MUI_ICON_HOME`, `MUI_ICON_SEARCH`, `MUI_ICON_SETTINGS`, `MUI_ICON_BACK`, `MUI_ICON_CLOSE`, `MUI_ICON_CHECK`, `MUI_ICON_HEART`, `MUI_ICON_STAR`, `MUI_ICON_PERSON`, `MUI_ICON_MENU`, `MUI_ICON_ADD`, `MUI_ICON_CALENDAR`, `MUI_ICON_CLOCK`, `MUI_LONG_PRESS_MS`, `MUI_SWIPE_MIN_DP`, `MUI_DEFAULT_KEYBOARD_DP`, `MUI_ELEVATION_NONE`, `MUI_ELEVATION_LOW`, `MUI_ELEVATION_MEDIUM`, `MUI_ELEVATION_HIGH`, `MUI_SIZE_COMPACT`, `MUI_SIZE_MEDIUM`, `MUI_SIZE_EXPANDED`, `MUI_GESTURE_TAP`, `MUI_GESTURE_LONG_PRESS`, `MUI_GESTURE_SWIPE_LEFT`, `MUI_GESTURE_SWIPE_RIGHT`, `MUI_GESTURE_SWIPE_UP`, `MUI_GESTURE_SWIPE_DOWN`, `MUI_GESTURE_FLING_LEFT`, `MUI_GESTURE_FLING_RIGHT`, `MUI_GESTURE_FLING_UP`, `MUI_GESTURE_FLING_DOWN`, `MUI_LIFECYCLE_CREATED`, `MUI_LIFECYCLE_STARTED`, `MUI_LIFECYCLE_RESUMED`, `MUI_LIFECYCLE_PAUSED`, `MUI_LIFECYCLE_STOPPED`, `MUI_LIFECYCLE_DESTROYED`, `MUI_RENDER_NATIVE`, `MUI_RENDER_CUSTOM`, `MUI_POINTER_TOUCH`, `MUI_POINTER_PEN`, `MUI_POINTER_MOUSE`, `MUI_POINTER_ERASER`, `MUI_PAD_UP`, `MUI_PAD_DOWN`, `MUI_PAD_LEFT`, `MUI_PAD_RIGHT`, `MUI_PAD_A`, `MUI_PAD_B`, `MUI_PAD_L1`, `MUI_PAD_R1`, `MUI_MOD_SHIFT`, `MUI_MOD_CTRL`, `MUI_MOD_ALT`, `MUI_MOD_META`, `MUI_PATCH_CREATE`, `MUI_PATCH_REMOVE`, `MUI_PATCH_UPDATE`, `MUI_PATCH_MOVE`

## Functions

447 top-level functions. Methods on the types above are documented by their declarations in `std/mobile_ui.yev` and by `yevc doc std/mobile_ui.yev`.

```text
fn mui_default_tokens() -> MuiTokens
fn mui_default_typography() -> MuiTypography
fn mui_color_scheme_light() -> MuiColorScheme
fn mui_color_scheme_dark() -> MuiColorScheme
fn mui_clamp(v: Int, lo: Int, hi: Int) -> Int
fn mui_max(a: Int, b: Int) -> Int
fn mui_min(a: Int, b: Int) -> Int
fn mui_abs(v: Int) -> Int
fn mui_copy(s: &String) -> String
fn mui_int_to_string(n: Int) -> String
fn mui_pad2(n: Int) -> String
fn mui_pad4(n: Int) -> String
fn mui_app_new(w: Int, h: Int) -> MuiApp
fn mui_root(app: &MuiApp) -> Int
fn mui_set_root(app: &mut MuiApp, id: Int) -> Unit
fn mui_dp_to_px(app: &MuiApp, dp: Int) -> Int
fn mui_dp_edge_px(app: &MuiApp, x: Int, w: Int) -> Int
fn mui_px_to_dp(app: &MuiApp, px: Int) -> Int
fn mui_set_density_milli(app: &mut MuiApp, density: Int) -> Unit
fn mui_set_font_scale_milli(app: &mut MuiApp, scale: Int) -> Unit
fn mui_set_safe_insets(app: &mut MuiApp, l: Int, t: Int, r: Int, b: Int) -> Unit
fn mui_set_rtl(app: &mut MuiApp, rtl: Bool) -> Unit
fn mui_rotate(app: &mut MuiApp) -> Unit
fn mui_is_landscape(app: &MuiApp) -> Bool
fn mui_apply_theme_mode(app: &mut MuiApp) -> Unit
fn mui_set_theme_mode(app: &mut MuiApp, mode: Int) -> Unit
fn mui_set_dark_mode(app: &mut MuiApp, dark: Bool) -> Unit
fn mui_set_system_dark(app: &mut MuiApp, dark: Bool) -> Unit
fn mui_is_dark(app: &MuiApp) -> Bool
fn mui_set_bold_text(app: &mut MuiApp, bold: Bool) -> Unit
fn mui_effective_weight(app: &MuiApp, weight: Int) -> Int
fn mui_apply_high_contrast(app: &mut MuiApp) -> Unit
fn mui_host_inputs_phone(w_dp: Int, h_dp: Int, density_milli: Int, rtl: Bool, system_dark: Bool) -> MuiHostInputs
fn mui_apply_host_inputs(app: &mut MuiApp, inputs: &MuiHostInputs) -> Unit
fn mui_app_new_with_inputs(inputs: &MuiHostInputs) -> MuiApp
fn mui_theme_contrast_ok(app: &MuiApp) -> Bool
fn mui_pressed_color(app: &MuiApp, color: Int) -> Int
fn mui_disabled_container(app: &MuiApp) -> Int
fn mui_disabled_label(app: &MuiApp) -> Int
fn mui_base_font_size(app: &MuiApp, style: Int) -> Int
fn mui_font_size(app: &MuiApp, style: Int) -> Int
fn mui_text_width(app: &MuiApp, text: &String, style: Int) -> Int
fn mui_text_width_weighted(app: &MuiApp, text: &String, style: Int, weight: Int) -> Int
fn mui_text_fits_px(app: &MuiApp, text: &String, style: Int, weight: Int, max_w_dp: Int) -> Bool
fn mui_line_height(app: &MuiApp, style: Int) -> Int
fn mui_has_newline(text: &String) -> Bool
fn mui_text_height(app: &MuiApp, text: &String, style: Int, avail_w: Int) -> Int
fn mui_index(app: &MuiApp, id: Int) -> Int
fn mui_exists(app: &MuiApp, id: Int) -> Bool
fn mui_node_count(app: &MuiApp) -> Int
fn mui_kind_of(app: &MuiApp, id: Int) -> Int
fn mui_parent_of(app: &MuiApp, id: Int) -> Int
fn mui_kind_name(kind: Int) -> String
fn mui_is_overlay_kind(kind: Int) -> Bool
fn mui_is_modal_kind(kind: Int) -> Bool
fn mui_is_field_kind(kind: Int) -> Bool
fn mui_is_text_entry_kind(kind: Int) -> Bool
fn mui_is_interactive_kind(kind: Int) -> Bool
fn mui_is_container_kind(kind: Int) -> Bool
fn mui_add(app: &mut MuiApp, parent: Int, kind: Int, text: &String) -> Int
fn mui_text(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_text_styled(app: &mut MuiApp, parent: Int, text: &String, style: Int) -> Int
fn mui_icon(app: &mut MuiApp, parent: Int, icon: Int, label: &String) -> Int
fn mui_image(app: &mut MuiApp, parent: Int, label: &String, w: Int, h: Int) -> Int
fn mui_button(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_input(app: &mut MuiApp, parent: Int, label: &String, placeholder: &String) -> Int
fn mui_textarea(app: &mut MuiApp, parent: Int, label: &String, placeholder: &String) -> Int
fn mui_checkbox(app: &mut MuiApp, parent: Int, text: &String, checked: Bool) -> Int
fn mui_radio(app: &mut MuiApp, parent: Int, text: &String, group_id: Int, checked: Bool) -> Int
fn mui_switch(app: &mut MuiApp, parent: Int, text: &String, checked: Bool) -> Int
fn mui_slider(app: &mut MuiApp, parent: Int, label: &String, min_value: Int, max_value: Int, value: Int) -> Int
fn mui_column(app: &mut MuiApp, parent: Int) -> Int
fn mui_row(app: &mut MuiApp, parent: Int) -> Int
fn mui_stack(app: &mut MuiApp, parent: Int) -> Int
fn mui_grid(app: &mut MuiApp, parent: Int, columns: Int) -> Int
fn mui_scroll(app: &mut MuiApp, parent: Int) -> Int
fn mui_list(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_lazy_list(app: &mut MuiApp, parent: Int, label: &String, item_count: Int, item_h: Int) -> Int
fn mui_overlay(app: &mut MuiApp, parent: Int) -> Int
fn mui_safe_area(app: &mut MuiApp, parent: Int) -> Int
fn mui_app_bar(app: &mut MuiApp, parent: Int, title: &String) -> Int
fn mui_tab_bar(app: &mut MuiApp, parent: Int) -> Int
fn mui_navigation_bar(app: &mut MuiApp, parent: Int) -> Int
fn mui_tab(app: &mut MuiApp, parent: Int, text: &String, icon: Int) -> Int
fn mui_drawer(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_dialog(app: &mut MuiApp, parent: Int, title: &String) -> Int
fn mui_bottom_sheet(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_menu(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_menu_item(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_toast(app: &mut MuiApp, parent: Int) -> Int
fn mui_date_picker(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_time_picker(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_search_field(app: &mut MuiApp, parent: Int, placeholder: &String) -> Int
fn mui_form(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_validation_message(app: &mut MuiApp, parent: Int, field_id: Int) -> Int
fn mui_card(app: &mut MuiApp, parent: Int) -> Int
fn mui_avatar(app: &mut MuiApp, parent: Int, initials: &String, label: &String) -> Int
fn mui_badge(app: &mut MuiApp, parent: Int, count: Int, label: &String) -> Int
fn mui_progress(app: &mut MuiApp, parent: Int, label: &String, value: Int) -> Int
fn mui_chart(app: &mut MuiApp, parent: Int, label: &String, chart_type: Int) -> Int
fn mui_empty_state(app: &mut MuiApp, parent: Int, title: &String, message: &String) -> Int
fn mui_loading_state(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_set_text(app: &mut MuiApp, id: Int, text: &String) -> Unit
fn mui_get_text(app: &MuiApp, id: Int) -> String
fn mui_set_label(app: &mut MuiApp, id: Int, label: &String) -> Unit
fn mui_set_hint(app: &mut MuiApp, id: Int, hint: &String) -> Unit
fn mui_set_placeholder(app: &mut MuiApp, id: Int, placeholder: &String) -> Unit
fn mui_set_visible(app: &mut MuiApp, id: Int, visible: Bool) -> Unit
fn mui_set_enabled(app: &mut MuiApp, id: Int, enabled: Bool) -> Unit
fn mui_set_checked(app: &mut MuiApp, id: Int, checked: Bool) -> Unit
fn mui_get_checked(app: &MuiApp, id: Int) -> Bool
fn mui_set_selected(app: &mut MuiApp, id: Int, selected: Bool) -> Unit
fn mui_get_selected(app: &MuiApp, id: Int) -> Bool
fn mui_set_clickable(app: &mut MuiApp, id: Int, clickable: Bool) -> Unit
fn mui_set_pref_size(app: &mut MuiApp, id: Int, w: Int, h: Int) -> Unit
fn mui_set_flex(app: &mut MuiApp, id: Int, flex: Int) -> Unit
fn mui_set_padding(app: &mut MuiApp, id: Int, padding: Int) -> Unit
fn mui_set_gap(app: &mut MuiApp, id: Int, gap: Int) -> Unit
fn mui_set_columns(app: &mut MuiApp, id: Int, columns: Int) -> Unit
fn mui_set_align(app: &mut MuiApp, id: Int, align: Int) -> Unit
fn mui_set_justify(app: &mut MuiApp, id: Int, justify: Int) -> Unit
fn mui_set_icon(app: &mut MuiApp, id: Int, icon: Int) -> Unit
fn mui_set_text_style(app: &mut MuiApp, id: Int, style: Int) -> Unit
fn mui_set_colors(app: &mut MuiApp, id: Int, fg: Int, bg: Int) -> Unit
fn mui_set_parent(app: &mut MuiApp, id: Int, parent: Int) -> Unit
fn mui_set_range(app: &mut MuiApp, id: Int, min_value: Int, max_value: Int, step: Int) -> Unit
fn mui_set_value(app: &mut MuiApp, id: Int, value: Int) -> Unit
fn mui_get_value(app: &MuiApp, id: Int) -> Int
fn mui_set_indeterminate(app: &mut MuiApp, id: Int, indeterminate: Bool) -> Unit
fn mui_set_required(app: &mut MuiApp, id: Int, required: Bool) -> Unit
fn mui_set_obscure(app: &mut MuiApp, id: Int, obscure: Bool) -> Unit
fn mui_set_validator(app: &mut MuiApp, id: Int, validator: Int, min_len: Int, max_len: Int) -> Unit
fn mui_get_error(app: &MuiApp, id: Int) -> String
fn mui_is_open(app: &MuiApp, id: Int) -> Bool
fn mui_get_x(app: &MuiApp, id: Int) -> Int
fn mui_get_y(app: &MuiApp, id: Int) -> Int
fn mui_get_w(app: &MuiApp, id: Int) -> Int
fn mui_get_h(app: &MuiApp, id: Int) -> Int
fn mui_content_w(app: &MuiApp, id: Int) -> Int
fn mui_content_h(app: &MuiApp, id: Int) -> Int
fn mui_set_lazy_items(app: &mut MuiApp, id: Int, item_count: Int, item_h: Int) -> Unit
fn mui_chart_set_data(app: &mut MuiApp, id: Int, data: &List<Int>) -> Unit
fn mui_chart_count(app: &MuiApp, id: Int) -> Int
fn mui_chart_max(app: &MuiApp, id: Int) -> Int
fn mui_chart_min(app: &MuiApp, id: Int) -> Int
fn mui_chart_sum(app: &MuiApp, id: Int) -> Int
fn mui_chart_bar_height(app: &MuiApp, id: Int, index: Int, plot_h: Int) -> Int
fn mui_children(app: &MuiApp, id: Int) -> List<Int>
fn mui_flow_children(app: &MuiApp, id: Int) -> List<Int>
fn mui_is_descendant(app: &MuiApp, id: Int, ancestor: Int) -> Bool
fn mui_remove(app: &mut MuiApp, id: Int) -> Int
fn mui_clone_node(app: &MuiApp, at: Int) -> MuiNode
fn mui_emit(app: &mut MuiApp, kind: Int, node_id: Int, x: Int, y: Int, value: Int) -> Unit
fn mui_event_count(app: &MuiApp) -> Int
fn mui_poll_event(app: &mut MuiApp) -> Option<MuiEvent>
fn mui_clear_events(app: &mut MuiApp) -> Unit
fn mui_announce(app: &mut MuiApp, message: &String) -> Unit
fn mui_announcement_count(app: &MuiApp) -> Int
fn mui_poll_announcement(app: &mut MuiApp) -> Option<String>
fn mui_measure(app: &MuiApp, id: Int, avail_w: Int, avail_h: Int) -> (Int, Int)
fn mui_badge_text(app: &MuiApp, id: Int) -> String
fn mui_measure_wrap(app: &MuiApp, id: Int, avail_w: Int) -> (Int, Int)
fn mui_measure_column(app: &MuiApp, id: Int, avail_w: Int, avail_h: Int) -> (Int, Int)
fn mui_measure_row(app: &MuiApp, id: Int, avail_w: Int, avail_h: Int) -> (Int, Int)
fn mui_grid_cell_w(app: &MuiApp, id: Int, avail_w: Int) -> Int
fn mui_measure_grid(app: &MuiApp, id: Int, avail_w: Int, avail_h: Int) -> (Int, Int)
fn mui_set_rect(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int) -> Unit
fn mui_align_place(align: Int, start: Int, extent: Int, size: Int) -> (Int, Int)
fn mui_justify_place(justify: Int, leftover: Int, count: Int) -> (Int, Int)
fn mui_justify_start(justify: Int, leftover: Int, count: Int) -> Int
fn mui_justify_gap_after(justify: Int, leftover: Int, count: Int, index: Int) -> Int
fn mui_shrink_floor(app: &MuiApp, id: Int, vertical: Bool, size: Int) -> Int
fn mui_shrink_overflow(app: &MuiApp, children: &List<Int>, sizes: &mut List<Int>, overflow: Int, vertical: Bool) -> Unit
fn mui_flex_main_sizes(app: &MuiApp, children: &List<Int>, weights: &List<Int>, bases: &List<Int>, available: Int, vertical: Bool) -> List<Int>
fn mui_arrange_column(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange_row(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange_grid(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange_stack(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange_scroll(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_lazy_first_visible(app: &MuiApp, id: Int) -> Int
fn mui_lazy_visible_count(app: &MuiApp, id: Int) -> Int
fn mui_lazy_materialized_count(app: &MuiApp, id: Int) -> Int
fn mui_arrange_lazy(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange_wrap(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_arrange(app: &mut MuiApp, id: Int, x: Int, y: Int, w: Int, h: Int, depth: Int) -> Unit
fn mui_keyboard_inset(app: &MuiApp) -> Int
fn mui_safe_rect(app: &MuiApp) -> (Int, Int, Int, Int)
fn mui_layout(app: &mut MuiApp) -> Unit
fn mui_set_scroll(app: &mut MuiApp, id: Int, scroll_y: Int) -> Unit
fn mui_get_scroll(app: &MuiApp, id: Int) -> Int
fn mui_max_scroll(app: &MuiApp, id: Int) -> Int
fn mui_is_clipped(app: &MuiApp, id: Int) -> Bool
fn mui_is_effectively_visible(app: &MuiApp, id: Int) -> Bool
fn mui_is_effectively_enabled(app: &MuiApp, id: Int) -> Bool
fn mui_is_shown(app: &MuiApp, id: Int) -> Bool
fn mui_focused(app: &MuiApp) -> Int
fn mui_set_focus(app: &mut MuiApp, id: Int) -> Unit
fn mui_blur(app: &mut MuiApp) -> Unit
fn mui_focus_order(app: &MuiApp) -> List<Int>
fn mui_collect_focus(app: &MuiApp, id: Int, out: &mut List<Int>, depth: Int) -> Unit
fn mui_focus_move(app: &mut MuiApp, step: Int) -> Int
fn mui_focus_next(app: &mut MuiApp) -> Int
fn mui_focus_prev(app: &mut MuiApp) -> Int
fn mui_keyboard_show(app: &mut MuiApp, height_dp: Int) -> Unit
fn mui_keyboard_hide(app: &mut MuiApp) -> Unit
fn mui_keyboard_is_visible(app: &MuiApp) -> Bool
fn mui_ensure_visible(app: &mut MuiApp, id: Int) -> Bool
fn mui_select_radio(app: &mut MuiApp, id: Int) -> Unit
fn mui_selected_radio(app: &MuiApp, group_id: Int) -> Int
fn mui_select_tab(app: &mut MuiApp, bar_id: Int, index: Int) -> Bool
fn mui_selected_tab(app: &MuiApp, bar_id: Int) -> Int
fn mui_open(app: &mut MuiApp, id: Int) -> Unit
fn mui_close(app: &mut MuiApp, id: Int) -> Unit
fn mui_toggle_open(app: &mut MuiApp, id: Int) -> Unit
fn mui_open_menu(app: &mut MuiApp, menu_id: Int, anchor_id: Int) -> Unit
fn mui_show_toast(app: &mut MuiApp, toast_id: Int, text: &String, duration_ms: Int) -> Unit
fn mui_dismiss_toast(app: &mut MuiApp, toast_id: Int) -> Unit
fn mui_tick(app: &mut MuiApp, dt_ms: Int) -> Unit
fn mui_now_ms(app: &MuiApp) -> Int
fn mui_top_modal(app: &MuiApp) -> Int
fn mui_contains(app: &MuiApp, id: Int, x: Int, y: Int) -> Bool
fn mui_point_in_viewports(app: &MuiApp, id: Int, x: Int, y: Int) -> Bool
fn mui_hit_test(app: &MuiApp, x: Int, y: Int) -> Int
fn mui_slider_set_from_x(app: &mut MuiApp, id: Int, x: Int) -> Unit
fn mui_activate(app: &mut MuiApp, id: Int, x: Int, y: Int) -> Unit
fn mui_touch_down(app: &mut MuiApp, x: Int, y: Int) -> Unit
fn mui_touch_move(app: &mut MuiApp, x: Int, y: Int) -> Unit
fn mui_touch_move_visual(app: &mut MuiApp, x: Int, y: Int) -> Bool
fn mui_touch_up(app: &mut MuiApp, x: Int, y: Int) -> Unit
fn mui_tap(app: &mut MuiApp, x: Int, y: Int) -> Unit
fn mui_tap_node(app: &mut MuiApp, id: Int) -> Bool
fn mui_key(app: &mut MuiApp, key: Int) -> Unit
fn mui_insert_text(app: &mut MuiApp, id: Int, codepoint: Int) -> Unit
fn mui_type_text(app: &mut MuiApp, text: &String) -> Unit
fn mui_days_in_month(year: Int, month: Int) -> Int
fn mui_date_valid(year: Int, month: Int, day: Int) -> Bool
fn mui_time_valid(hour: Int, minute: Int) -> Bool
fn mui_format_date(year: Int, month: Int, day: Int) -> String
fn mui_format_time(hour: Int, minute: Int) -> String
fn mui_date_set(app: &mut MuiApp, id: Int, year: Int, month: Int, day: Int) -> Bool
fn mui_date_year(app: &MuiApp, id: Int) -> Int
fn mui_date_month(app: &MuiApp, id: Int) -> Int
fn mui_date_day(app: &MuiApp, id: Int) -> Int
fn mui_time_set(app: &mut MuiApp, id: Int, hour: Int, minute: Int) -> Bool
fn mui_time_hour(app: &MuiApp, id: Int) -> Int
fn mui_time_minute(app: &MuiApp, id: Int) -> Int
fn mui_is_digit(byte: Int) -> Bool
fn mui_trimmed_len(text: &String) -> Int
fn mui_trimmed(text: &String) -> String
fn mui_email_valid(text: &String) -> Bool
fn mui_number_valid(text: &String, integer_only: Bool) -> Bool
fn mui_parse_int(text: &String) -> Int
fn mui_phone_valid(text: &String) -> Bool
fn mui_validate_field(app: &mut MuiApp, id: Int) -> Bool
fn mui_collect_fields(app: &MuiApp, id: Int, out: &mut List<Int>, depth: Int) -> Unit
fn mui_validate_form(app: &mut MuiApp, form_id: Int) -> Int
fn mui_collect_kind(app: &MuiApp, id: Int, kind: Int, out: &mut List<Int>, depth: Int) -> Unit
fn mui_form_is_valid(app: &mut MuiApp, form_id: Int) -> Bool
fn mui_submit_form(app: &mut MuiApp, form_id: Int) -> Bool
fn mui_submit_field(app: &mut MuiApp, id: Int) -> Unit
fn mui_lower_byte(b: Int) -> Int
fn mui_contains_ci(haystack: &String, needle: &String) -> Bool
fn mui_filter_list(app: &mut MuiApp, list_id: Int, query: &String) -> Int
fn mui_apply_search(app: &mut MuiApp, search_id: Int, list_id: Int) -> Int
fn mui_role_of(app: &MuiApp, id: Int) -> Int
fn mui_semantic_label(app: &MuiApp, id: Int) -> String
fn mui_semantic_value(app: &MuiApp, id: Int) -> String
fn mui_semantic_state(app: &MuiApp, id: Int) -> String
fn mui_describe(app: &MuiApp, id: Int) -> String
fn mui_semantic_line(app: &MuiApp, id: Int, depth: Int) -> String
fn mui_semantic_walk(app: &MuiApp, id: Int, depth: Int, out: &mut List<String>, seen: &mut List<Int>) -> Unit
fn mui_semantic_tree_text(app: &mut MuiApp) -> String
fn mui_export_a11y(app: &mut MuiApp) -> A11yTree
fn mui_export_walk(app: &MuiApp, id: Int, parent_a11y: Int, tree: &mut A11yTree, mui_ids: &mut List<Int>, a11y_ids: &mut List<Int>, depth: Int) -> Unit
fn mui_a11y_issue_count(app: &mut MuiApp) -> Int
fn mui_resolved_fg(app: &MuiApp, id: Int) -> Int
fn mui_resolved_bg(app: &MuiApp, id: Int) -> Int
fn mui_maybe_disabled(color: Int, enabled: Bool) -> Int
fn mui_render_scale_milli(app: &MuiApp, style: Int) -> Int
fn mui_render_text_scale(app: &MuiApp, style: Int) -> Int
fn mui_cp_byte_offset(text: &String, k: Int) -> Int
fn mui_fit_text(app: &MuiApp, text: &String, style: Int, max_w: Int) -> String
fn mui_fit_text_weighted(app: &MuiApp, text: &String, style: Int, max_w: Int, weight: Int) -> String
fn mui_fit_text_tail(app: &MuiApp, text: &String, style: Int, max_w: Int) -> String
fn mui_words(text: &String) -> List<String>
fn mui_wrap_line_count(app: &MuiApp, text: &String, style: Int, max_w: Int) -> Int
fn mui_draw_wrapped(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, text: &String, color: Int, style: Int, align: Int, max_lines: Int) -> Unit
fn mui_draw_wrapped_weighted(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, text: &String, color: Int, style: Int, align: Int, max_lines: Int, weight: Int) -> Unit
fn mui_draw_fitted(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, max_w: Int, text: &String, color: Int, style: Int) -> Unit
fn mui_wrap_lines(app: &MuiApp, text: &String, style: Int, max_w: Int) -> List<String>
fn mui_wrap_lines_weighted(app: &MuiApp, text: &String, style: Int, max_w: Int, weight: Int) -> List<String>
fn mui_draw_text_dp(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, style: Int) -> Unit
fn mui_draw_text_dp_weighted(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, style: Int, weight: Int) -> Unit
fn mui_draw_centered(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, text: &String, color: Int, style: Int) -> Unit
fn mui_draw_centered_weighted(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, text: &String, color: Int, style: Int, weight: Int) -> Unit
fn mui_fill_dp(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, color: Int) -> Unit
fn mui_stroke_dp(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, color: Int) -> Unit
fn mui_default_radius_dp(app: &MuiApp, kind: Int, h: Int) -> Int
fn mui_node_radius_dp(app: &MuiApp, at: Int) -> Int
fn mui_elevation_level(kind: Int, enabled: Bool, pressed: Bool) -> Int
fn mui_arc_inset_px(r: Int, h: Int, yy: Int) -> Int
fn mui_fill_rounded_dp(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius_dp: Int, color: Int) -> Unit
fn mui_stroke_rounded_dp(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius_dp: Int, color: Int, thickness_dp: Int) -> Unit
fn mui_stroke_corner_px(canvas: &mut GfxCanvas, px: Int, py: Int, pw: Int, ph: Int, r_mille: Int, r_in: Int, t: Int, rx: Int, yy: Int, side: Int, color: Int) -> Unit
fn mui_draw_elevation(app: &MuiApp, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius_dp: Int, level: Int) -> Unit
fn mui_draw_icon(app: &MuiApp, canvas: &mut GfxCanvas, icon: Int, x: Int, y: Int, size: Int, color: Int) -> Unit
fn mui_chart_color(app: &MuiApp, index: Int) -> Int
fn mui_render_chart(app: &MuiApp, id: Int, canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int) -> Unit
fn mui_render_node(app: &MuiApp, id: Int, canvas: &mut GfxCanvas, depth: Int) -> Unit
fn mui_render_node_inner(app: &MuiApp, id: Int, canvas: &mut GfxCanvas, depth: Int) -> Unit
fn mui_render(app: &mut MuiApp, canvas: &mut GfxCanvas) -> Unit
fn mui_render_over(app: &mut MuiApp, canvas: &mut GfxCanvas) -> Unit
fn mui_save_ppm(canvas: &GfxCanvas, path: &String) -> Bool
fn mui_render_to_ppm(app: &mut MuiApp, path: &String) -> Bool
fn mui_size_class(width_dp: Int) -> Int
fn mui_app_size_class(app: &MuiApp) -> Int
fn mui_adaptive_columns(width_dp: Int, min_cell_dp: Int, gap_dp: Int) -> Int
fn mui_adaptive_cell_width(width_dp: Int, columns: Int, gap_dp: Int) -> Int
fn mui_pager_snap(offset_dp: Int, page_width_dp: Int, velocity_dp_s: Int, page_count: Int) -> Int
fn mui_classify_gesture(dx_dp: Int, dy_dp: Int, duration_ms: Int, velocity_x: Int, velocity_y: Int) -> Int
fn mui_sections_rebuild(sl: &mut MuiSectionList) -> Unit
fn mui_sections_new(section_counts: &List<Int>, header_h: Int, item_h: Int, viewport_h: Int, overscan: Int) -> MuiSectionList
fn mui_sections_row_count(sl: &MuiSectionList) -> Int
fn mui_sections_total_height(sl: &MuiSectionList) -> Int
fn mui_sections_max_scroll(sl: &MuiSectionList) -> Int
fn mui_sections_set_scroll(sl: &mut MuiSectionList, scroll: Int) -> Int
fn mui_sections_row_height(sl: &MuiSectionList, row: Int) -> Int
fn mui_sections_row_top(sl: &MuiSectionList, row: Int) -> Int
fn mui_sections_row_section(sl: &MuiSectionList, row: Int) -> Int
fn mui_sections_row_item(sl: &MuiSectionList, row: Int) -> Int
fn mui_sections_row_at(sl: &MuiSectionList, y: Int) -> Int
fn mui_sections_window(sl: &MuiSectionList) -> (Int, Int)
fn mui_sections_header_row(sl: &MuiSectionList, section: Int) -> Int
fn mui_sections_item_row(sl: &MuiSectionList, section: Int, item: Int) -> Int
fn mui_sections_sticky_section(sl: &MuiSectionList) -> Int
fn mui_sections_sticky_offset(sl: &MuiSectionList) -> Int
fn mui_sections_ensure_visible(sl: &mut MuiSectionList, section: Int, item: Int) -> Int
fn mui_sections_set_count(sl: &mut MuiSectionList, section: Int, count: Int) -> Bool
fn mui_vgrid_window(item_count: Int, columns: Int, cell_h: Int, gap: Int, viewport_h: Int, scroll: Int, overscan_rows: Int) -> (Int, Int)
fn mui_vgrid_total_height(item_count: Int, columns: Int, cell_h: Int, gap: Int) -> Int
fn mui_screen(app: &mut MuiApp, parent: Int, title: &String) -> Int
fn mui_component(app: &mut MuiApp, parent: Int, name: &String) -> Int
fn mui_secure_field(app: &mut MuiApp, parent: Int, label: &String, placeholder: &String) -> Int
fn mui_text_field(app: &mut MuiApp, parent: Int, label: &String, placeholder: &String) -> Int
fn mui_toggle(app: &mut MuiApp, parent: Int, text: &String, checked: Bool) -> Int
fn mui_radio_group(app: &mut MuiApp, parent: Int, label: &String, group_id: Int) -> Int
fn mui_radio_group_add(app: &mut MuiApp, group_node: Int, text: &String, checked: Bool) -> Int
fn mui_table(app: &mut MuiApp, parent: Int, columns: Int) -> Int
fn mui_table_cell(app: &mut MuiApp, table: Int, text: &String) -> Int
fn mui_table_rows(app: &MuiApp, table: Int) -> Int
fn mui_navigation_stack(app: &mut MuiApp, parent: Int) -> Int
fn mui_nav_push(app: &mut MuiApp, stack: Int, screen: Int) -> Int
fn mui_nav_pop(app: &mut MuiApp, stack: Int) -> Bool
fn mui_nav_depth(app: &MuiApp, stack: Int) -> Int
fn mui_nav_top(app: &MuiApp, stack: Int) -> Int
fn mui_tab_view(app: &mut MuiApp, parent: Int) -> Int
fn mui_list_view(app: &mut MuiApp, parent: Int) -> Int
fn mui_canvas_node(app: &mut MuiApp, parent: Int, label: &String, w: Int, h: Int) -> Int
fn mui_flow(app: &mut MuiApp, parent: Int) -> Int
fn mui_wrap(app: &mut MuiApp, parent: Int) -> Int
fn mui_spacer(app: &mut MuiApp, parent: Int, size: Int) -> Int
fn mui_divider(app: &mut MuiApp, parent: Int) -> Int
fn mui_rich_text(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_label_node(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_selectable_text(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_picker(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_picker_set_options(app: &mut MuiApp, id: Int, count: Int) -> Unit
fn mui_picker_select(app: &mut MuiApp, id: Int, index: Int) -> Bool
fn mui_gesture_area(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_drag_area(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_drop_zone(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_context_menu(app: &mut MuiApp, parent: Int) -> Int
fn mui_tooltip(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_route(app: &mut MuiApp, parent: Int, path: &String) -> Int
fn mui_panel(app: &mut MuiApp, parent: Int) -> Int
fn mui_collection(app: &mut MuiApp, parent: Int, columns: Int) -> Int
fn mui_status_bar(app: &mut MuiApp, parent: Int, text: &String) -> Int
fn mui_keyboard_avoidance(app: &mut MuiApp, parent: Int) -> Int
fn mui_window(app: &mut MuiApp, parent: Int, title: &String) -> Int
fn mui_video_node(app: &mut MuiApp, parent: Int, label: &String, w: Int, h: Int) -> Int
fn mui_map_view(app: &mut MuiApp, parent: Int, label: &String, w: Int, h: Int) -> Int
fn mui_sheet(app: &mut MuiApp, parent: Int, label: &String) -> Int
fn mui_scroll_view(app: &mut MuiApp, parent: Int) -> Int
fn mui_set_margin(app: &mut MuiApp, id: Int, l: Int, t: Int, r: Int, b: Int) -> Unit
fn mui_set_min_size(app: &mut MuiApp, id: Int, w: Int, h: Int) -> Unit
fn mui_set_max_size(app: &mut MuiApp, id: Int, w: Int, h: Int) -> Unit
fn mui_set_border(app: &mut MuiApp, id: Int, width: Int, color: Int) -> Unit
fn mui_set_radius(app: &mut MuiApp, id: Int, radius: Int) -> Unit
fn mui_set_shadow(app: &mut MuiApp, id: Int, dx: Int, dy: Int, color: Int) -> Unit
fn mui_set_opacity(app: &mut MuiApp, id: Int, opacity: Int) -> Unit
fn mui_get_opacity(app: &MuiApp, id: Int) -> Int
fn mui_set_font(app: &mut MuiApp, id: Int, family: Int, weight: Int, style: Int) -> Unit
fn mui_set_background(app: &mut MuiApp, id: Int, color: Int) -> Unit
fn mui_set_color(app: &mut MuiApp, id: Int, color: Int) -> Unit
fn mui_set_accessibility_label(app: &mut MuiApp, id: Int, label: &String) -> Unit
fn mui_set_aspect_ratio(app: &mut MuiApp, id: Int, aspect_mille: Int) -> Unit
fn mui_set_flex_shrink(app: &mut MuiApp, id: Int, shrink: Int) -> Unit
fn mui_set_flex_basis(app: &mut MuiApp, id: Int, basis: Int) -> Unit
fn mui_lifecycle_can(from_state: Int, to_state: Int) -> Bool
fn mui_lifecycle_new() -> MuiLifecycle
fn mui_lifecycle_move(lc: &mut MuiLifecycle, to_state: Int) -> Bool
fn mui_appear(app: &mut MuiApp, id: Int) -> Unit
fn mui_disappear(app: &mut MuiApp, id: Int) -> Unit
fn mui_color_scheme_high_contrast() -> MuiColorScheme
fn mui_set_high_contrast(app: &mut MuiApp, enabled: Bool) -> Unit
fn mui_render_mode_for(kind: Int, needs_a11y_semantics: Bool, needs_custom_pixels: Bool) -> Int
fn mui_pointer_event(kind: Int, x: Int, y: Int, pressure_mille: Int) -> MuiPointerEvent
fn mui_pointer_down(app: &mut MuiApp, ev: &MuiPointerEvent) -> Int
fn mui_pointer_up(app: &mut MuiApp, ev: &MuiPointerEvent) -> Unit
fn mui_pointer_hover(app: &mut MuiApp, x: Int, y: Int) -> Int
fn mui_tooltip_anchor(app: &mut MuiApp, tooltip: Int, anchor: Int) -> Unit
fn mui_wheel(app: &mut MuiApp, x: Int, y: Int, delta_dp: Int) -> Int
fn mui_pinch_recognize(x0: Int, y0: Int, x1: Int, y1: Int, nx0: Int, ny0: Int, nx1: Int, ny1: Int) -> MuiPinch
fn mui_focus_direction(app: &mut MuiApp, direction: Int) -> Int
fn mui_controller_button(app: &mut MuiApp, button: Int) -> Int
fn mui_shortcut_match(shortcuts: &List<MuiShortcut>, modifiers: Int, key: Int) -> Int
fn mui_drag_start(app: &mut MuiApp, source: Int, x: Int, y: Int) -> MuiDragSession
fn mui_drag_move(app: &mut MuiApp, session: &mut MuiDragSession, x: Int, y: Int) -> Int
fn mui_drag_drop(app: &mut MuiApp, session: &mut MuiDragSession, x: Int, y: Int) -> Int
fn mui_drag_cancel(app: &mut MuiApp, session: &mut MuiDragSession) -> Unit
fn mui_fling_distance(velocity_dp_s: Int, friction_mille: Int) -> Int
fn mui_overscroll(offset: Int, max_offset: Int) -> Int
fn mui_distribute(total: Int, weights: &List<Int>) -> List<Int>
fn mui_flex_resolve(bases: &List<Int>, grows: &List<Int>, shrinks: &List<Int>, available: Int, gap: Int) -> List<Int>
fn mui_grid_tracks(tracks: &List<Int>, available: Int, gap: Int) -> List<Int>
fn mui_desc(key: &String, kind: Int, text: &String, parent: Int) -> MuiDesc
fn mui_desc_index(descs: &List<MuiDesc>, key: &String) -> Int
fn mui_desc_parent_same(old: &List<MuiDesc>, old_at: Int, new: &List<MuiDesc>, new_at: Int) -> Bool
fn mui_reconcile(old: &List<MuiDesc>, new: &List<MuiDesc>) -> List<MuiPatch>
fn mui_materialize(app: &mut MuiApp, parent: Int, descs: &List<MuiDesc>) -> List<Int>
fn mui_editor_new(text: &String) -> MuiTextEditor
fn mui_editor_cps(ed: &MuiTextEditor) -> List<Int>
fn mui_editor_set_text(ed: &mut MuiTextEditor, cps: &List<Int>) -> Unit
fn mui_editor_selection(ed: &MuiTextEditor) -> (Int, Int)
fn mui_editor_insert(ed: &mut MuiTextEditor, insert: &String) -> Unit
fn mui_editor_cluster_start(cps: &List<Int>, at: Int) -> Int
fn mui_editor_backspace(ed: &mut MuiTextEditor) -> Unit
fn mui_editor_delete(ed: &mut MuiTextEditor) -> Unit
fn mui_editor_move(ed: &mut MuiTextEditor, delta: Int, extend: Bool) -> Unit
fn mui_editor_is_word_cp(cp: Int) -> Bool
fn mui_editor_word_left(ed: &MuiTextEditor) -> Int
fn mui_editor_word_right(ed: &MuiTextEditor) -> Int
fn mui_editor_selected_text(ed: &MuiTextEditor) -> String
fn mui_canvas_registry_new() -> MuiCanvasRegistry
fn mui_canvas_attach(reg: &mut MuiCanvasRegistry, node: Int, w: Int, h: Int, bg: Int) -> Int
fn mui_canvas_index(reg: &MuiCanvasRegistry, node: Int) -> Int
fn mui_canvas_composite(app: &MuiApp, reg: &MuiCanvasRegistry, canvas: &mut GfxCanvas) -> Int
```
