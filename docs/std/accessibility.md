# `std/accessibility.yev`

YEV accessibility engine (written in YEV): a semantic tree with
roles/labels/states, screen-reader descriptions, focus order and
traversal, polite/assertive announcements, WCAG contrast math,
and an audit pass (missing labels, small touch targets, low
contrast, heading-level skips).

This is the platform-neutral core a screen reader bridge would
consume: the app builds the tree from its widgets (std/ui.yev
kinds map onto these roles), the bridge reads traversal order
and descriptions, and user focus moves with a11y_focus_next /
a11y_focus_prev. No OS accessibility API is touched here --
there is no window or screen reader in this layer, the output
is data (ids, strings, ratios) any backend can present.

Colours are packed 0xRRGGBB like std/gfx.yev. Contrast follows
WCAG 2.x relative luminance; ratios are returned per-mille
(21000 = 21.0:1, black on white) so callers and tests compare
exact integers.
Wave 5 (docs/WAVE5_ENGINES.md): full common ARIA role set,
focus integrity + modal trap, tree mutation, contrast
tooling, extended audit.

## Status

**(2) complete except deferred device/platform proof** — component `accessibility`; audit basis: closure16-d (2) list #27. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/accessibility.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/accessibility.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/accessibility.yev (see docs/std/accessibility.md).
// Build and run: yevc run examples/std/accessibility.yev
// Expected stdout:
// role=button
// interactive=true
// nodes=2
// valid=true
import "../../std/accessibility.yev";

fn main() -> Int {
    var tree = a11y_new();
    let root = a11y_add(&mut tree, 0 - 1, A11Y_ROLE_MAIN, &"Home");
    let btn = a11y_add(&mut tree, root, A11Y_ROLE_BUTTON, &"Save");
    println("role=" + a11y_role_name(A11Y_ROLE_BUTTON));
    println("interactive=" + to_string(a11y_role_is_interactive(A11Y_ROLE_BUTTON)));
    println("nodes=" + to_string(a11y_node_count(&tree)));
    println("valid=" + to_string(a11y_valid(&tree, btn)));
    return 0;
}
```

Output:

```output
role=button
interactive=true
nodes=2
valid=true
```

## Types

- `struct A11yNode`
- `struct A11yTree`
- `struct A11yIssue`
- `struct A11ySettings`
- `struct A11ySemantics`
- `struct A11ySwitchScan`
- `struct A11ySemantics2`
- `struct A11yLiveQueue`

## Constants

`A11Y_ROLE_NONE`, `A11Y_ROLE_TEXT`, `A11Y_ROLE_BUTTON`, `A11Y_ROLE_LINK`, `A11Y_ROLE_HEADING`, `A11Y_ROLE_IMAGE`, `A11Y_ROLE_CHECKBOX`, `A11Y_ROLE_RADIO`, `A11Y_ROLE_SWITCH`, `A11Y_ROLE_SLIDER`, `A11Y_ROLE_TEXTFIELD`, `A11Y_ROLE_LIST`, `A11Y_ROLE_LISTITEM`, `A11Y_ROLE_TAB`, `A11Y_ROLE_NAVIGATION`, `A11Y_ROLE_MAIN`, `A11Y_ROLE_DIALOG`, `A11Y_ROLE_ALERT`, `A11Y_ROLE_PROGRESSBAR`, `A11Y_ROLE_MENU`, `A11Y_ROLE_MENUITEM`, `A11Y_ROLE_COMBOBOX`, `A11Y_ROLE_LISTBOX`, `A11Y_ROLE_OPTION`, `A11Y_ROLE_TABPANEL`, `A11Y_ROLE_TOOLBAR`, `A11Y_ROLE_SEPARATOR`, `A11Y_ROLE_STATUS`, `A11Y_ROLE_BANNER`, `A11Y_ROLE_CONTENTINFO`, `A11Y_ROLE_FORM`, `A11Y_ROLE_SEARCH`, `A11Y_ROLE_ARTICLE`, `A11Y_ROLE_REGION`, `A11Y_ROLE_METER`, `A11Y_ROLE_SPINBUTTON`, `A11Y_ROLE_SEARCHBOX`, `A11Y_ROLE_GRID`, `A11Y_ROLE_ROW`, `A11Y_ROLE_CELL`, `A11Y_ROLE_TREE`, `A11Y_ROLE_TREEITEM`, `A11Y_ROLE_RADIOGROUP`, `A11Y_ROLE_GROUP`, `A11Y_ROLE_ALERTDIALOG`, `A11Y_ROLE_TABLE`, `A11Y_ROLE_COLUMNHEADER`, `A11Y_ROLE_ROWHEADER`, `A11Y_ROLE_COMPLEMENTARY`, `A11Y_ROLE_DOCUMENT`, `A11Y_ROLE_FEED`, `A11Y_ROLE_FIGURE`, `A11Y_ROLE_LOG`, `A11Y_ROLE_MARQUEE`, `A11Y_ROLE_MATH`, `A11Y_ROLE_NOTE`, `A11Y_ROLE_SCROLLBAR`, `A11Y_ROLE_TERM`, `A11Y_ROLE_TIMER`, `A11Y_ROLE_TOOLTIP`, `A11Y_ROLE_APPLICATION`, `A11Y_ROLE_BLOCKQUOTE`, `A11Y_ROLE_CAPTION`, `A11Y_ROLE_CODE`, `A11Y_ROLE_DELETION`, `A11Y_ROLE_EMPHASIS`, `A11Y_ROLE_INSERTION`, `A11Y_ROLE_PARAGRAPH`, `A11Y_ROLE_STRONG`, `A11Y_ROLE_SUBSCRIPT`, `A11Y_ROLE_SUPERSCRIPT`, `A11Y_ROLE_TIME`, `A11Y_ROLE_GRIDCELL`, `A11Y_ROLE_MENUITEMCHECKBOX`, `A11Y_ROLE_MENUITEMRADIO`, `A11Y_ROLE_ROWGROUP`, `A11Y_ROLE_TABLIST`, `A11Y_ROLE_TREEGRID`, `A11Y_ROLE_GENERIC`, `A11Y_ROLE_PRESENTATION`, `A11Y_ROLE_DEFINITION`, `A11Y_ROLE_DIRECTORY`, `A11Y_LIVE_OFF`, `A11Y_LIVE_POLITE`, `A11Y_LIVE_ASSERTIVE`, `A11Y_ISSUE_MISSING_LABEL`, `A11Y_ISSUE_SMALL_TARGET`, `A11Y_ISSUE_LOW_CONTRAST`, `A11Y_ISSUE_HEADING_SKIP`, `A11Y_ISSUE_FOCUSABLE_HIDDEN`, `A11Y_ISSUE_DUPLICATE_LABEL`, `A11Y_ISSUE_MULTIPLE_MAIN`, `A11Y_ISSUE_HEADING_NO_LEVEL`, `A11Y_ISSUE_MISSING_VALUE`, `A11Y_ISSUE_TAB_NO_SELECTED`, `A11Y_MIN_TARGET`, `A11Y_DIR_LEFT`, `A11Y_DIR_RIGHT`, `A11Y_DIR_UP`, `A11Y_DIR_DOWN`, `A11Y_ISSUE_LABEL_NOT_IN_NAME`, `A11Y_ISSUE_INTERACTIVE_NO_ROLE`, `A11Y_ISSUE_IMAGE_NO_ALT`, `A11Y_ISSUE_TARGET_TOO_CLOSE`, `A11Y_ISSUE_INVALID_NO_ERROR`, `A11Y_KEY_NONE`, `A11Y_KEY_ACTIVATE`, `A11Y_KEY_NEXT`, `A11Y_KEY_PREV`, `A11Y_KEY_FIRST`, `A11Y_KEY_LAST`, `A11Y_KEY_CLOSE`, `A11Y_KEY_EXPAND`, `A11Y_KEY_COLLAPSE`, `A11Y_KEY_INCREMENT`, `A11Y_KEY_DECREMENT`, `A11Y_KEY_PAGE_UP`, `A11Y_KEY_PAGE_DOWN`, `A11Y_KEY_TOGGLE`, `A11Y_KEY_OPEN`, `A11Y_ISSUE_GENERIC_LINK`, `A11Y_ISSUE_ARIA_HIDDEN_FOCUSABLE`, `A11Y_ISSUE_POSITIVE_TABINDEX`, `A11Y_ISSUE_TARGET_22`, `A11Y_ISSUE_REDUNDANT_ALT`, `A11Y_ISSUE_EMPTY_HEADING`, `A11Y_ISSUE_NO_AUTOCOMPLETE`

## Functions

162 top-level functions. Methods on the types above are documented by their declarations in `std/accessibility.yev` and by `yevc doc std/accessibility.yev`.

```text
fn a11y_slice_boundary(data: &String, at: Int) -> Bool
fn a11y_byte_slice(data: &String, start: Int, end: Int) -> String
fn a11y_join_pieces(parts: List<String>) -> String
fn a11y_new() -> A11yTree
fn a11y_role_is_interactive(role: Int) -> Bool
fn a11y_role_name(role: Int) -> String
fn a11y_add(tree: &mut A11yTree, parent: Int, role: Int, label: &String) -> Int
fn a11y_valid(tree: &A11yTree, id: Int) -> Bool
fn a11y_node_count(tree: &A11yTree) -> Int
fn a11y_set_label(tree: &mut A11yTree, id: Int, label: &String) -> Bool
fn a11y_set_value(tree: &mut A11yTree, id: Int, value: &String) -> Bool
fn a11y_set_hint(tree: &mut A11yTree, id: Int, hint: &String) -> Bool
fn a11y_set_enabled(tree: &mut A11yTree, id: Int, enabled: Bool) -> Bool
fn a11y_set_visible(tree: &mut A11yTree, id: Int, visible: Bool) -> Bool
fn a11y_set_focusable(tree: &mut A11yTree, id: Int, focusable: Bool) -> Bool
fn a11y_set_checked(tree: &mut A11yTree, id: Int, checked: Int) -> Bool
fn a11y_set_level(tree: &mut A11yTree, id: Int, level: Int) -> Bool
fn a11y_set_bounds(tree: &mut A11yTree, id: Int, x: Int, y: Int, w: Int, h: Int) -> Bool
fn a11y_set_colors(tree: &mut A11yTree, id: Int, fg: Int, bg: Int) -> Bool
fn a11y_set_live(tree: &mut A11yTree, id: Int, live: Int) -> Bool
fn a11y_label(tree: &A11yTree, id: Int) -> String
fn a11y_parent(tree: &A11yTree, id: Int) -> Int
fn a11y_children(tree: &A11yTree, id: Int) -> List<Int>
fn a11y_is_effectively_visible(tree: &A11yTree, id: Int) -> Bool
fn a11y_describe(tree: &A11yTree, id: Int) -> String
fn a11y_int_to_string(n: Int) -> String
fn a11y_traversal(tree: &A11yTree) -> List<Int>
fn a11y_traverse_from(tree: &A11yTree, id: Int, out: &mut List<Int>, depth: Int) -> Unit
fn a11y_focus_order(tree: &A11yTree) -> List<Int>
fn a11y_focused(tree: &A11yTree) -> Int
fn a11y_set_focus(tree: &mut A11yTree, id: Int) -> Bool
fn a11y_clear_focus(tree: &mut A11yTree) -> Unit
fn a11y_focus_move(tree: &mut A11yTree, step: Int) -> Int
fn a11y_focus_next(tree: &mut A11yTree) -> Int
fn a11y_focus_prev(tree: &mut A11yTree) -> Int
fn a11y_announce(tree: &mut A11yTree, message: &String, assertive: Bool) -> Unit
fn a11y_announcement_count(tree: &A11yTree) -> Int
fn a11y_poll_announcement(tree: &mut A11yTree) -> Option<String>
fn a11y_pow24(x: Float) -> Float
fn a11y_channel_linear(byte: Int) -> Float
fn a11y_luminance_milli(color: Int) -> Int
fn a11y_luminance(color: Int) -> Float
fn a11y_contrast_milli(fg: Int, bg: Int) -> Int
fn a11y_contrast_at_least(fg: Int, bg: Int, target_milli: Int) -> Bool
fn a11y_meets_aa(fg: Int, bg: Int, large_text: Bool) -> Bool
fn a11y_meets_aaa(fg: Int, bg: Int, large_text: Bool) -> Bool
fn a11y_issue_name(code: Int) -> String
fn a11y_audit(tree: &A11yTree) -> List<A11yIssue>
fn a11y_issue_count(issues: &List<A11yIssue>) -> Int
fn a11y_issue_at(issues: &List<A11yIssue>, index: Int, want_code: Bool) -> Int
fn a11y_abs_int(v: Int) -> Int
fn a11y_focus_candidate(tree: &A11yTree, id: Int) -> Bool
fn a11y_focus_direction(tree: &A11yTree, from_id: Int, direction: Int) -> Int
fn a11y_focus_move_direction(tree: &mut A11yTree, direction: Int) -> Int
fn a11y_reading_order(tree: &A11yTree, rtl: Bool, row_tolerance: Int) -> List<Int>
fn a11y_find_by_label(tree: &A11yTree, needle: &String) -> Int
fn a11y_label_is_blank(label: &String) -> Bool
fn a11y_revalidate_focus(tree: &mut A11yTree) -> Unit
fn a11y_is_descendant(tree: &A11yTree, id: Int, ancestor: Int) -> Bool
fn a11y_focus_order_in(tree: &A11yTree, root: Int) -> List<Int>
fn a11y_focus_trap_move(tree: &mut A11yTree, root: Int, step: Int) -> Int
fn a11y_focus_trap_next(tree: &mut A11yTree, root: Int) -> Int
fn a11y_focus_trap_prev(tree: &mut A11yTree, root: Int) -> Int
fn a11y_focus_first(tree: &mut A11yTree) -> Int
fn a11y_focus_last(tree: &mut A11yTree) -> Int
fn a11y_remove(tree: &mut A11yTree, id: Int) -> Int
fn a11y_is_removed(tree: &A11yTree, id: Int) -> Bool
fn a11y_reparent(tree: &mut A11yTree, id: Int, new_parent: Int) -> Bool
fn a11y_position_text(tree: &A11yTree, id: Int) -> String
fn a11y_describe_full(tree: &A11yTree, id: Int) -> String
fn a11y_landmarks(tree: &A11yTree) -> List<Int>
fn a11y_headings(tree: &A11yTree) -> List<Int>
fn a11y_clear_announcements(tree: &mut A11yTree) -> Unit
fn a11y_is_large_text(size_pt_milli: Int, bold: Bool) -> Bool
fn a11y_meets_non_text(fg: Int, bg: Int) -> Bool
fn a11y_composite_over(fg: Int, alpha_milli: Int, bg: Int) -> Int
fn a11y_blend_channel(channel: Int, toward: Int, step: Int) -> Int
fn a11y_blend_toward(color: Int, toward: Int, step: Int) -> Int
fn a11y_contrast_suggest_fg(fg: Int, bg: Int, target_milli: Int) -> Int
fn a11y_accessible_label(tree: &mut A11yTree, component: Int, text: &String) -> Bool
fn a11y_announce_for_accessibility(tree: &mut A11yTree, text: &String) -> Unit
fn a11y_announce_assertive(tree: &mut A11yTree, text: &String) -> Unit
fn a11y_label_issue(tree: &A11yTree, id: Int) -> Int
fn a11y_role_name_ar(role: Int) -> String
fn a11y_describe_locale(tree: &A11yTree, id: Int, locale: &String) -> String
fn a11y_settings_default() -> A11ySettings
fn a11y_scaled_font_size(settings: &A11ySettings, base_pt_milli: Int) -> Int
fn a11y_animation_duration(settings: &A11ySettings, duration_ms: Int) -> Int
fn a11y_min_touch_target_milli(settings: &A11ySettings) -> Int
fn a11y_lower_text(s: &String) -> String
fn a11y_byte_text(bytes: &List<Int>) -> String
fn a11y_join_text(pieces: List<String>) -> String
fn a11y_contains_text(s: &String, needle: &String) -> Bool
fn a11y_label_is_secret(label: &String) -> Bool
fn a11y_scrub_auth_scheme(text: &String) -> String
fn a11y_scrub_text(text: &String) -> String
fn a11y_safe_value(tree: &A11yTree, id: Int) -> String
fn a11y_semantics_new() -> A11ySemantics
fn a11y_semantics_index(sem: &A11ySemantics, id: Int) -> Int
fn a11y_semantics_ensure(sem: &mut A11ySemantics, id: Int) -> Int
fn a11y_set_expanded(sem: &mut A11ySemantics, id: Int, value: Int) -> Unit
fn a11y_set_pressed(sem: &mut A11ySemantics, id: Int, value: Int) -> Unit
fn a11y_set_selected(sem: &mut A11ySemantics, id: Int, value: Int) -> Unit
fn a11y_set_invalid(sem: &mut A11ySemantics, id: Int, invalid: Bool, error: &String) -> Unit
fn a11y_set_required(sem: &mut A11ySemantics, id: Int, required: Bool) -> Unit
fn a11y_set_busy(sem: &mut A11ySemantics, id: Int, busy: Bool) -> Unit
fn a11y_set_secure(sem: &mut A11ySemantics, id: Int, secure: Bool) -> Unit
fn a11y_set_range(sem: &mut A11ySemantics, id: Int, min_value: Int, max_value: Int, now: Int) -> Bool
fn a11y_set_described_by(sem: &mut A11ySemantics, id: Int, description_id: Int) -> Unit
fn a11y_range_milli(sem: &A11ySemantics, id: Int) -> Int
fn a11y_describe_semantic(tree: &A11yTree, sem: &A11ySemantics, id: Int) -> String
fn a11y_announce_error(tree: &mut A11yTree, sem: &mut A11ySemantics, id: Int, error: &String) -> Bool
fn a11y_voice_matches(tree: &A11yTree, command: &String) -> List<Int>
fn a11y_switch_scan_new(tree: &A11yTree, interval_ms: Int) -> A11ySwitchScan
fn a11y_switch_scan_next(scan: &mut A11ySwitchScan) -> Int
fn a11y_switch_scan_select(scan: &A11ySwitchScan) -> Int
fn a11y_focus_restore(tree: &mut A11yTree, opener_id: Int) -> Int
fn a11y_audit_extended(tree: &A11yTree, sem: &A11ySemantics, visible_texts: &List<String>) -> List<A11yIssue>
fn a11y_ln(x: Float) -> Float
fn a11y_exp(x: Float) -> Float
fn a11y_powf(x: Float, y: Float) -> Float
fn a11y_apca_luminance(color: Int) -> Float
fn a11y_apca_clamp_black(y: Float) -> Float
fn a11y_apca_lc(text_color: Int, bg_color: Int) -> Float
fn a11y_apca_lc_milli(text_color: Int, bg_color: Int) -> Int
fn a11y_apca_required_lc_milli(size_pt_milli: Int, bold: Bool) -> Int
fn a11y_apca_meets(text_color: Int, bg_color: Int, size_pt_milli: Int, bold: Bool) -> Bool
fn a11y_semantics2_new() -> A11ySemantics2
fn a11y_semantics2_index(sem: &A11ySemantics2, id: Int) -> Int
fn a11y_semantics2_ensure(sem: &mut A11ySemantics2, id: Int) -> Int
fn a11y_set_current(sem: &mut A11ySemantics2, id: Int, current: &String) -> Bool
fn a11y_set_readonly(sem: &mut A11ySemantics2, id: Int, value: Bool) -> Unit
fn a11y_set_modal(sem: &mut A11ySemantics2, id: Int, value: Bool) -> Unit
fn a11y_set_multiline(sem: &mut A11ySemantics2, id: Int, value: Bool) -> Unit
fn a11y_set_orientation(sem: &mut A11ySemantics2, id: Int, value: &String) -> Bool
fn a11y_set_sort(sem: &mut A11ySemantics2, id: Int, value: &String) -> Bool
fn a11y_set_value_text(sem: &mut A11ySemantics2, id: Int, value: &String) -> Unit
fn a11y_set_keyshortcuts(sem: &mut A11ySemantics2, id: Int, value: &String) -> Unit
fn a11y_set_roledescription(sem: &mut A11ySemantics2, id: Int, value: &String) -> Unit
fn a11y_set_controls(sem: &mut A11ySemantics2, id: Int, target: Int) -> Unit
fn a11y_set_owns(sem: &mut A11ySemantics2, id: Int, target: Int) -> Unit
fn a11y_set_labelled_by(sem: &mut A11ySemantics2, id: Int, target: Int) -> Unit
fn a11y_set_flow_to(sem: &mut A11ySemantics2, id: Int, target: Int) -> Unit
fn a11y_set_aria_hidden(sem: &mut A11ySemantics2, id: Int, value: Bool) -> Unit
fn a11y_set_atomic(sem: &mut A11ySemantics2, id: Int, value: Bool) -> Unit
fn a11y_set_relevant(sem: &mut A11ySemantics2, id: Int, mask: Int) -> Unit
fn a11y_set_autocomplete(sem: &mut A11ySemantics2, id: Int, value: &String) -> Unit
fn a11y_set_tabindex(sem: &mut A11ySemantics2, id: Int, value: Int) -> Unit
fn a11y_accessible_name(tree: &A11yTree, sem: &A11ySemantics2, id: Int) -> String
fn a11y_describe_semantic2(tree: &A11yTree, sem: &A11ySemantics, sem2: &A11ySemantics2, id: Int) -> String
fn a11y_key_action(role: Int, key: &String, rtl: Bool) -> Int
fn a11y_roving_tabindex(tree: &A11yTree, parent: Int, active_id: Int) -> List<Int>
fn a11y_live_queue_new() -> A11yLiveQueue
fn a11y_live_queue_push(queue: &mut A11yLiveQueue, message: &String, assertive: Bool) -> Unit
fn a11y_live_queue_next(queue: &mut A11yLiveQueue) -> String
fn a11y_target_meets_22(w: Int, h: Int, spacing: Int) -> Bool
fn a11y_text_spacing_ok(line_height_milli: Int, paragraph_milli: Int, letter_milli: Int, word_milli: Int) -> Bool
fn a11y_reflow_ok(content_width_px: Int, viewport_px: Int, zoom_milli: Int) -> Bool
fn a11y_label_is_generic_link(label: &String) -> Bool
fn a11y_trim_text(s: &String) -> String
fn a11y_label_needs_autocomplete(label: &String) -> Bool
fn a11y_audit_stage5(tree: &A11yTree, sem2: &A11ySemantics2) -> List<A11yIssue>
```
