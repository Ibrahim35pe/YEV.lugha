# `std/navigation.yev`

YEV navigation engine (written in YEV): route patterns with
parameters and wildcards, a navigation stack with guards and
events, deep-link parsing, URL percent coding, path
normalisation, and per-tab stacks.

Routes are patterns like "/users/:id/posts/:postId" or
"/files/*" (wildcard captures the rest of the path, possibly
empty, under the parameter name "*"). Matching precedence is
deterministic: at the first segment where two matching routes
differ, static beats :param beats *; an exact-length route beats
a wildcard that captured nothing. Query strings (?a=1&b=2) and
fragments (#top) are parsed separately and never affect which
route matches. Parameter and query values are percent-decoded
("+" means space in the query only, per URL convention).

The stack holds concrete paths. push/replace/reset validate the
destination against the route table and the blocked-prefix
guards; a rejected navigation changes nothing and queues a
NAV_EVENT_BLOCKED event. Every successful change queues an
event the app can poll (for analytics, transitions, ...).
There is no OS/browser integration here: deep links arrive as
strings the platform layer hands in, and the "current screen"
is whatever the app renders from nav_current_name/params.

Wave 6 (declared criteria in docs/WAVE6_ENGINES.md): segments
are percent-decoded before normalisation, matching and guard
checks, so an encoded path (/%61dmin, /users/%2e%2e/admin)
cannot bypass a blocked prefix or miss its static route, while
%2F stays inside its segment. Optional (:id?) and constrained
(:id([0-9]+)) parameters, named wildcards (*rest), redirects,
navigation guards, a forward history stack, full-URL stack
entries (query/fragment preserved), RFC 3986 relative
resolution, strict UTF-8 percent-decoding and deep-link
authority (userinfo/host/port) parsing complete the engine.

## Status

**(2) complete except deferred device/platform proof** — component `navigation`; audit basis: closure16-d (2) list #25. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/navigation.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/navigation.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/navigation.yev (see docs/std/navigation.md).
// Build and run: yevc run examples/std/navigation.yev
// Expected stdout:
// routes=1
// id=42
import "../../std/navigation.yev";

fn main() -> Int {
    var nav = nav_new();
    nav_add_route(&mut nav, &"/users/:id", &"user");
    let matched = nav_match(&nav, &"/users/42");
    println("routes=" + to_string(nav_route_count(&nav)));
    match nav_match_param(&matched, &"id") {
        Some(id) => println("id=" + id),
        None => println("no match"),
    };
    return 0;
}
```

Output:

```output
routes=1
id=42
```

## Types

- `struct NavRoute`
- `struct NavMatch`
- `struct NavEvent`
- `struct Navigator`
- `struct NavDeepLink`
- `struct NavConstraint`
- `struct NavTabs`
- `struct NavQuery`
- `struct NavUri`
- `struct NavFlow`
- `struct NavResultBox`
- `struct NavPresentation`
- `struct NavAuditIssue`
- `struct NavScrollStore`
- `struct NavLoader`
- `struct NavAsyncGuard`

## Constants

`NAV_EVENT_PUSH`, `NAV_EVENT_POP`, `NAV_EVENT_REPLACE`, `NAV_EVENT_RESET`, `NAV_EVENT_BLOCKED`, `NAV_EVENT_TAB`, `NAV_EVENT_FORWARD`, `NAV_FLOW_ACTIVE`, `NAV_FLOW_FINISHED`, `NAV_FLOW_CANCELLED`, `NAV_TYPE_STRING`, `NAV_TYPE_INT`, `NAV_TYPE_BOOL`, `NAV_TYPE_FLOAT`, `NAV_TYPE_ENUM`, `NAV_GESTURE_IGNORE`, `NAV_GESTURE_CANCEL`, `NAV_GESTURE_COMMIT`, `NAV_PRESENT_SHEET`, `NAV_PRESENT_DIALOG`, `NAV_PRESENT_DRAWER`, `NAV_LINK_REJECT`, `NAV_LINK_CUSTOM_SCHEME`, `NAV_LINK_VERIFIED_HTTPS`, `NAV_LINK_UNVERIFIED_HTTPS`, `NAV_AUDIT_DUP_PATTERN`, `NAV_AUDIT_DUP_NAME`, `NAV_AUDIT_SHADOWED`, `NAV_LOADER_IDLE`, `NAV_LOADER_LOADING`, `NAV_LOADER_READY`, `NAV_LOADER_ERROR`, `NAV_GUARD_ALLOW`, `NAV_GUARD_DENY`, `NAV_GUARD_PENDING`, `NAV_TRANSITION_NONE`, `NAV_TRANSITION_SLIDE_FORWARD`, `NAV_TRANSITION_SLIDE_BACK`, `NAV_TRANSITION_FADE`

## Functions

171 top-level functions. Methods on the types above are documented by their declarations in `std/navigation.yev` and by `yevc doc std/navigation.yev`.

```text
fn nav_slice_boundary(data: &String, at: Int) -> Bool
fn nav_byte_slice(data: &String, start: Int, end: Int) -> String
fn nav_starts_with(s: &String, prefix: &String) -> Bool
fn nav_index_of(s: &String, needle: &String) -> Int
fn nav_join_pieces(parts: List<String>) -> String
fn nav_split(s: &String, sep: &String) -> List<String>
fn nav_hex_value(b: Int) -> Int
fn nav_url_decode(s: &String, plus_as_space: Bool) -> String
fn nav_url_encode(s: &String, keep_slash: Bool) -> String
fn nav_split_path(path: &String) -> List<String>
fn nav_encode_segment(decoded: &String) -> String
fn nav_canonical_segment(raw: &String) -> String
fn nav_normalize_path(path: &String) -> String
fn nav_dummy_guard(from_path: &String, to_path: &String) -> String
fn nav_new() -> Navigator
fn nav_constraint_parse(pat: &String) -> NavConstraint
fn nav_class_valid(spec: &String) -> Bool
fn nav_constraint_valid(pat: &String) -> Bool
fn nav_constraint_alternatives(pat: &String) -> List<String>
fn nav_constraint_group_wraps(pat: &String) -> Bool
fn nav_escape_class_match(spec: &String, b: Int) -> Bool
fn nav_class_match(spec: &String, b: Int) -> Bool
fn nav_constraint_atom_match(c: &NavConstraint, at: Int, b: Int) -> Bool
fn nav_constraint_match_from(c: &NavConstraint, ti: Int, text: &String, si: Int) -> Bool
fn nav_constraint_match(pat: &String, text: &String) -> Bool
fn nav_is_name_start(b: Int) -> Bool
fn nav_is_name_char(b: Int) -> Bool
fn nav_valid_param_name(name: &String) -> Bool
fn nav_param_name(seg: &String) -> String
fn nav_param_optional(seg: &String) -> Bool
fn nav_param_constraint(seg: &String) -> String
fn nav_segment_valid(seg: &String, is_final: Bool) -> Bool
fn nav_canonical_pattern_segment(seg: &String) -> String
fn nav_canonical_pattern(pattern: &String) -> String
fn nav_add_route(nav: &mut Navigator, pattern: &String, name: &String) -> Bool
fn nav_route_count(nav: &Navigator) -> Int
fn nav_segment_kind(seg: &String) -> Int
fn nav_try_route_rec(route: &NavRoute, ri: Int, path_segs: &List<String>, pi: Int, names: &mut List<String>, values: &mut List<String>, score: &mut List<Int>) -> Bool
fn nav_try_route(route: &NavRoute, path_segs: &List<String>, names: &mut List<String>, values: &mut List<String>) -> List<Int>
fn nav_score_better(a: &List<Int>, b: &List<Int>) -> Bool
fn nav_empty_match(path: &String) -> NavMatch
fn nav_match_routes(nav: &Navigator, url: &String) -> NavMatch
fn nav_match_copy(m: &NavMatch) -> NavMatch
fn nav_match(nav: &Navigator, url: &String) -> NavMatch
fn nav_match_depth(nav: &Navigator, url: &String, depth: Int) -> NavMatch
fn nav_add_redirect(nav: &mut Navigator, from_pattern: &String, to_pattern: &String) -> Bool
fn nav_redirect_count(nav: &Navigator) -> Int
fn nav_remove_redirect(nav: &mut Navigator, from_pattern: &String) -> Bool
fn nav_set_guard(nav: &mut Navigator, guard_fn: fn(&String, &String) -> String) -> Unit
fn nav_clear_guard(nav: &mut Navigator) -> Unit
fn nav_set_route_guard(nav: &mut Navigator, route_name: &String, guard_fn: fn(&String, &String) -> String) -> Unit
fn nav_clear_route_guard(nav: &mut Navigator, route_name: &String) -> Bool
fn nav_resolve_destination(nav: &Navigator, url: &String) -> NavMatch
fn nav_match_param(m: &NavMatch, name: &String) -> Option<String>
fn nav_match_query(m: &NavMatch, name: &String) -> Option<String>
fn nav_match_query_or(m: &NavMatch, name: &String, fallback: &String) -> String
fn nav_emit(nav: &mut Navigator, kind: Int, path: &String) -> Unit
fn nav_event_count(nav: &Navigator) -> Int
fn nav_poll_event(nav: &mut Navigator) -> Option<NavEvent>
fn nav_clear_events(nav: &mut Navigator) -> Unit
fn nav_block_prefix(nav: &mut Navigator, prefix: &String) -> Unit
fn nav_unblock_prefix(nav: &mut Navigator, prefix: &String) -> Bool
fn nav_is_blocked(nav: &Navigator, path: &String) -> Bool
fn nav_set_max_depth(nav: &mut Navigator, max_depth: Int) -> Unit
fn nav_depth(nav: &Navigator) -> Int
fn nav_can_go_back(nav: &Navigator) -> Bool
fn nav_current_path(nav: &Navigator) -> String
fn nav_current_name(nav: &Navigator) -> String
fn nav_current_url(nav: &Navigator) -> String
fn nav_can_go_forward(nav: &Navigator) -> Bool
fn nav_forward_depth(nav: &Navigator) -> Int
fn nav_forward_path(nav: &Navigator) -> String
fn nav_breadcrumb(nav: &Navigator) -> List<String>
fn nav_validate(nav: &Navigator, url: &String) -> NavMatch
fn nav_push(nav: &mut Navigator, url: &String) -> Bool
fn nav_replace(nav: &mut Navigator, url: &String) -> Bool
fn nav_pop(nav: &mut Navigator) -> Option<String>
fn nav_back(nav: &mut Navigator) -> Option<String>
fn nav_forward(nav: &mut Navigator) -> Option<String>
fn nav_go(nav: &mut Navigator, delta: Int) -> Int
fn nav_pop_to(nav: &mut Navigator, name: &String) -> Int
fn nav_reset(nav: &mut Navigator, url: &String) -> Bool
fn nav_lowercase(s: &String) -> String
fn nav_parse_deep_link(url: &String) -> NavDeepLink
fn nav_parse_port(text: &String) -> Int
fn nav_default_port(scheme: &String) -> Int
fn nav_deep_link_url(link: &NavDeepLink) -> String
fn nav_match_deep_link(nav: &Navigator, url: &String) -> NavMatch
fn nav_open_deep_link(nav: &mut Navigator, url: &String) -> Bool
fn nav_tabs_new(names: &List<String>) -> NavTabs
fn nav_tabs_count(tabs: &NavTabs) -> Int
fn nav_tabs_selected(tabs: &NavTabs) -> Int
fn nav_tabs_select(tabs: &mut NavTabs, index: Int) -> Bool
fn nav_tabs_select_by_name(tabs: &mut NavTabs, name: &String) -> Bool
fn nav_tabs_push(tabs: &mut NavTabs, path: &String) -> Bool
fn nav_tabs_pop(tabs: &mut NavTabs) -> Option<String>
fn nav_tabs_current(tabs: &NavTabs) -> String
fn nav_tabs_depth(tabs: &NavTabs, index: Int) -> Int
fn nav_build_path(pattern: &String, names: &List<String>, values: &List<String>) -> String
fn nav_build_query(path: &String, names: &List<String>, values: &List<String>) -> String
fn nav_int_to_string(n: Int) -> String
fn nav_snapshot_entry(pieces: &mut List<String>, path: &String, name: &String, url: &String) -> Unit
fn nav_stack_snapshot(nav: &Navigator) -> String
fn nav_read_length(s: &String, at: Int) -> (Int, Int)
fn nav_stack_restore(nav: &mut Navigator, snapshot: &String) -> Bool
fn nav_match_query_all(m: &NavMatch, name: &String) -> List<String>
fn nav_match_query_has(m: &NavMatch, name: &String) -> Bool
fn nav_match_query_count(m: &NavMatch, name: &String) -> Int
fn nav_parse_query(query: &String) -> NavQuery
fn nav_query_string(names: &List<String>, values: &List<String>, plus_for_space: Bool) -> String
fn nav_query_encode(s: &String, plus_for_space: Bool) -> String
fn nav_encode_component(s: &String) -> String
fn nav_url_decode_strict(s: &String, plus_as_space: Bool) -> Option<String>
fn nav_utf8_valid(bytes: &List<Int>) -> Bool
fn nav_utf8_cont(b: Int) -> Bool
fn nav_route_names(nav: &Navigator) -> List<String>
fn nav_has_route(nav: &Navigator, name: &String) -> Bool
fn nav_remove_route(nav: &mut Navigator, pattern: &String) -> Bool
fn nav_tabs_reselect(tabs: &mut NavTabs, index: Int) -> Bool
fn nav_tabs_clear(tabs: &mut NavTabs, index: Int) -> Bool
fn nav_uri_parse(uri: &String) -> NavUri
fn nav_remove_last_segment(path: &String) -> String
fn nav_remove_dot_segments(path: &String) -> String
fn nav_merge_paths(base: &NavUri, ref_path: &String) -> String
fn nav_resolve_url(base: &String, ref: &String) -> String
fn nav_key_sensitive(key: &String) -> Bool
fn nav_redact_query(query: &String) -> String
fn nav_mask_userinfo(userinfo: &String) -> String
fn nav_redact_url(url: &String) -> String
fn nav_flow_new(steps: &List<String>, optional: &List<Bool>) -> NavFlow
fn nav_flow_set_valid(flow: &mut NavFlow, step: Int, valid: Bool, value: &String) -> Bool
fn nav_flow_can_advance(flow: &NavFlow) -> Bool
fn nav_flow_next(flow: &mut NavFlow) -> Bool
fn nav_flow_back(flow: &mut NavFlow) -> Bool
fn nav_flow_skip(flow: &mut NavFlow) -> Bool
fn nav_flow_cancel(flow: &mut NavFlow) -> Bool
fn nav_flow_go_to(flow: &mut NavFlow, step: Int) -> Bool
fn nav_flow_progress_milli(flow: &NavFlow) -> Int
fn nav_value_typed(value: &String, kind: Int) -> Bool
fn nav_value_is_enum(value: &String, allowed: &List<String>) -> Bool
fn nav_param_typed(m: &NavMatch, name: &String, kind: Int) -> Bool
fn nav_result_new(caller: &String, kind: Int) -> NavResultBox
fn nav_result_deliver(box: &mut NavResultBox, value: &String) -> Bool
fn nav_result_cancel(box: &mut NavResultBox) -> Bool
fn nav_back_gesture_decision(progress_milli: Int, velocity_milli: Int, can_go_back: Bool, modal_open: Bool) -> Int
fn nav_presentation_new() -> NavPresentation
fn nav_present(stack: &mut NavPresentation, kind: Int, name: &String, dismissible: Bool, focus_return_id: Int) -> Bool
fn nav_dismiss(stack: &mut NavPresentation, user_gesture: Bool) -> Bool
fn nav_presentation_depth(stack: &NavPresentation) -> Int
fn nav_presentation_top(stack: &NavPresentation) -> String
fn nav_link_trust(url: &String, allowed_hosts: &List<String>, os_verified: Bool) -> Int
fn nav_safe_return_to(target: &String, fallback: &String) -> String
fn nav_route_audit(nav: &Navigator) -> List<NavAuditIssue>
fn nav_current_url_safe(nav: &Navigator) -> String
fn nav_add_nested_route(nav: &mut Navigator, parent_pattern: &String, child_pattern: &String, name: &String) -> String
fn nav_route_ancestors(name: &String) -> List<String>
fn nav_tabs_snapshot(tabs: &NavTabs) -> String
fn nav_tabs_restore(tabs: &mut NavTabs, snapshot: &String) -> Bool
fn nav_scroll_new(capacity: Int) -> NavScrollStore
fn nav_scroll_save(store: &mut NavScrollStore, key: &String, offset_milli: Int) -> Unit
fn nav_scroll_restore(store: &NavScrollStore, key: &String) -> Int
fn nav_scroll_forget(store: &mut NavScrollStore, key: &String) -> Bool
fn nav_loader_new() -> NavLoader
fn nav_loader_begin(loader: &mut NavLoader) -> Int
fn nav_loader_complete(loader: &mut NavLoader, generation: Int, data: &String) -> Bool
fn nav_loader_fail(loader: &mut NavLoader, generation: Int, error: &String) -> Bool
fn nav_loader_cancel(loader: &mut NavLoader) -> Unit
fn nav_async_guard_new() -> NavAsyncGuard
fn nav_async_guard_begin(gate: &mut NavAsyncGuard, from_path: &String, to_path: &String) -> Int
fn nav_async_guard_resolve(gate: &mut NavAsyncGuard, generation: Int, decision: Int) -> Int
fn nav_transition_decide(kind: Int, reduced_motion: Bool) -> Int
```
