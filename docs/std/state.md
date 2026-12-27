# `std/state.yev`

YEV state engine (written in YEV): reactive signals, computed
values with automatic dependency tracking, and effects with
selective re-running -- the fine-grained reactivity model behind
declarative UI state.

var g = state_new();
let count = state_signal(&mut g, 0);
let doubled = state_computed(&mut g,
|gg: &mut StateGraph| -> Int { return state_get(gg, count) * 2; });
let fx = state_effect(&mut g,
|gg: &mut StateGraph| -> Int { return state_get(gg, doubled); });
state_set(&mut g, count, 21);   // effect re-runs, sees 42

How it works: while a computed/effect function runs it is the
"current observer"; every state_get during that run records a
dependency edge. Dependencies are re-collected on every run, so
conditional reads subscribe to exactly what was read last time.
Setting a signal marks dependent computeds dirty (lazily
recomputed on next read, memoised between changes) and schedules
dependent effects; effects flush synchronously before state_set
returns unless a batch is open. In a diamond (a -> b, a -> c,
effect reads b and c) the effect runs once per change and always
sees b and c from the same generation: no glitches.

Values are typed per node: Int (Bool rides as 0/1 via
state_get_bool / state_set_bool), Float and String cells live
in the same graph (closure pass, docs/closure-stateanim.md),
so a String computed can read an Int signal -- the spec's
`computed title: String = "Count: {count}"` -- and one effect
can observe all three. Reading a node through the wrong typed
accessor gives that type's zero and records no dependency;
writing through the wrong accessor returns false. Float
equality for the cutoff is `a == b` or both NaN (so NaN -> NaN
is a no-op and -0.0 == 0.0); String equality is by content.
There is no global graph: each StateGraph is an explicit value,
so independent graphs never interfere. Single-threaded: a graph
must not be mutated from two threads at once (channels in the
language are the cross-thread tool).

Cycles: a computed that (transitively) reads itself returns its
previous value (0 before the first evaluation) and increments
state_cycle_errors instead of recursing forever.

Wave 6 (declared criteria in docs/WAVE6_ENGINES.md): three-state
staleness (clean / check / dirty) with per-node versions gives an
equality cutoff -- a computed that recomputes to the same value
does not re-evaluate downstream computeds or re-run effects, the
behaviour Solid/Vue/Preact signals guarantee. Effects flush in
subscription order, cleanups run before a re-run and on dispose,
and a flush limit bounds self-triggering effects instead of
looping silently.

## Status

**(2) complete except deferred device/platform proof** — component `state`; audit basis: closure16-d (2) list #13. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/state.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/state.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/state.yev (see docs/std/state.md).
// Build and run: yevc run examples/std/state.yev
// Expected stdout:
// count=42
import "../../std/state.yev";

fn main() -> Int {
    var graph = state_new();
    let count = state_signal(&mut graph, 1);
    state_set(&mut graph, count, 42);
    println("count=" + to_string(state_get(&mut graph, count)));
    return 0;
}
```

Output:

```output
count=42
```

## Types

- `struct StateFloatCell`
- `struct StateGraph`
- `struct StateHistory`
- `struct StateScope`
- `struct StateBinding`
- `struct StateTextBinding`
- `struct StateStore`
- `struct StateSnapshot`
- `struct StateParseCursor`
- `struct StateDataSource`
- `struct StateEventBus`

## Constants

`STATE_SIGNAL`, `STATE_COMPUTED`, `STATE_EFFECT`, `STATE_DISPOSED`, `STATE_VALUE_INT`, `STATE_VALUE_FLOAT`, `STATE_VALUE_STRING`, `STATE_DATA_IDLE`, `STATE_DATA_LOADING`, `STATE_DATA_READY`, `STATE_DATA_ERROR`

## Functions

163 top-level functions. Methods on the types above are documented by their declarations in `std/state.yev` and by `yevc doc std/state.yev`.

```text
fn state_new() -> StateGraph
fn state_dummy_fn(g: &mut StateGraph) -> Int
fn state_dummy_float_fn(g: &mut StateGraph) -> Float
fn state_dummy_string_fn(g: &mut StateGraph) -> String
fn state_float_equal(a: Float, b: Float) -> Bool
fn state_add_node(g: &mut StateGraph, kind: Int, initial: Int, f: fn(&mut StateGraph) -> Int) -> Int
fn state_signal(g: &mut StateGraph, initial: Int) -> Int
fn state_computed(g: &mut StateGraph, f: fn(&mut StateGraph) -> Int) -> Int
fn state_effect(g: &mut StateGraph, f: fn(&mut StateGraph) -> Int) -> Int
fn state_valid(g: &StateGraph, id: Int) -> Bool
fn state_node_count(g: &StateGraph) -> Int
fn state_kind(g: &StateGraph, id: Int) -> Int
fn state_cycle_errors(g: &StateGraph) -> Int
fn state_dep_count(g: &StateGraph, id: Int) -> Int
fn state_dependent_count(g: &StateGraph, id: Int) -> Int
fn state_effect_runs(g: &StateGraph, id: Int) -> Int
fn state_is_dirty(g: &StateGraph, id: Int) -> Bool
fn state_list_contains(xs: &List<Int>, v: Int) -> Bool
fn state_list_remove_value(xs: &mut List<Int>, v: Int) -> Unit
fn state_track(g: &mut StateGraph, id: Int) -> Unit
fn state_run_observer(g: &mut StateGraph, id: Int) -> Int
fn state_refresh(g: &mut StateGraph, id: Int) -> Bool
fn state_effect_needs_run(g: &mut StateGraph, id: Int) -> Bool
fn state_get(g: &mut StateGraph, id: Int) -> Int
fn state_peek(g: &mut StateGraph, id: Int) -> Int
fn state_get_bool(g: &mut StateGraph, id: Int) -> Bool
fn state_propagate(g: &mut StateGraph, id: Int) -> Unit
fn state_set(g: &mut StateGraph, id: Int, value: Int) -> Bool
fn state_set_bool(g: &mut StateGraph, id: Int, value: Bool) -> Bool
fn state_update(g: &mut StateGraph, id: Int, f: fn(Int) -> Int) -> Bool
fn state_flush(g: &mut StateGraph) -> Int
fn state_batch_begin(g: &mut StateGraph) -> Unit
fn state_batch_end(g: &mut StateGraph) -> Int
fn state_pending_effects(g: &StateGraph) -> Int
fn state_dispose(g: &mut StateGraph, id: Int) -> Bool
fn state_history_new(signal_id: Int, limit: Int) -> StateHistory
fn state_history_push(stack: &mut List<Int>, value: Int, limit: Int) -> Unit
fn state_history_set(g: &mut StateGraph, h: &mut StateHistory, value: Int) -> Bool
fn state_history_can_undo(h: &StateHistory) -> Bool
fn state_history_can_redo(h: &StateHistory) -> Bool
fn state_history_undo_depth(h: &StateHistory) -> Int
fn state_history_redo_depth(h: &StateHistory) -> Int
fn state_history_undo(g: &mut StateGraph, h: &mut StateHistory) -> Option<Int>
fn state_history_redo(g: &mut StateGraph, h: &mut StateHistory) -> Option<Int>
fn state_history_clear(h: &mut StateHistory) -> Unit
fn state_on_cleanup(g: &mut StateGraph, id: Int, f: fn(&mut StateGraph) -> Int) -> Bool
fn state_cleanup_count(g: &StateGraph, id: Int) -> Int
fn state_effect_with_cleanup(g: &mut StateGraph, f: fn(&mut StateGraph) -> Int, cleanup: fn(&mut StateGraph) -> Int) -> Int
fn state_untracked(g: &mut StateGraph, f: fn(&mut StateGraph) -> Int) -> Int
fn state_batch(g: &mut StateGraph, f: fn(&mut StateGraph) -> Int) -> Int
fn state_watch(g: &mut StateGraph, source: Int, f: fn(&mut StateGraph, Int, Int) -> Int) -> Int
fn state_selector(g: &mut StateGraph, source: Int, key: Int) -> Int
fn state_scope_new() -> StateScope
fn state_scope_add(g: &mut StateGraph, scope: &mut StateScope, id: Int) -> Int
fn state_scope_signal(g: &mut StateGraph, scope: &mut StateScope, initial: Int) -> Int
fn state_scope_computed(g: &mut StateGraph, scope: &mut StateScope, f: fn(&mut StateGraph) -> Int) -> Int
fn state_scope_effect(g: &mut StateGraph, scope: &mut StateScope, f: fn(&mut StateGraph) -> Int) -> Int
fn state_scope_count(scope: &StateScope) -> Int
fn state_scope_dispose(g: &mut StateGraph, scope: &mut StateScope) -> Int
fn state_version(g: &StateGraph, id: Int) -> Int
fn state_runs(g: &StateGraph, id: Int) -> Int
fn state_stale_level(g: &StateGraph, id: Int) -> Int
fn state_dep_ids(g: &StateGraph, id: Int) -> List<Int>
fn state_dependent_ids(g: &StateGraph, id: Int) -> List<Int>
fn state_stats(g: &StateGraph) -> List<Int>
fn state_set_flush_limit(g: &mut StateGraph, limit: Int) -> Unit
fn state_flush_limit(g: &StateGraph) -> Int
fn state_flush_errors(g: &StateGraph) -> Int
fn state_history_new_coalescing(signal_id: Int, limit: Int, coalesce_ms: Int) -> StateHistory
fn state_history_set_at(g: &mut StateGraph, h: &mut StateHistory, value: Int, ts_ms: Int) -> Bool
fn state_history_undo_n(g: &mut StateGraph, h: &mut StateHistory, n: Int) -> Int
fn state_history_redo_n(g: &mut StateGraph, h: &mut StateHistory, n: Int) -> Int
fn state_value_kind(g: &StateGraph, id: Int) -> Int
fn state_write_blocked(g: &mut StateGraph) -> Bool
fn state_signal_float(g: &mut StateGraph, initial: Float) -> Int
fn state_computed_float(g: &mut StateGraph, f: fn(&mut StateGraph) -> Float) -> Int
fn state_effect_float(g: &mut StateGraph, f: fn(&mut StateGraph) -> Float) -> Int
fn state_get_float(g: &mut StateGraph, id: Int) -> Float
fn state_peek_float(g: &mut StateGraph, id: Int) -> Float
fn state_set_float(g: &mut StateGraph, id: Int, value: Float) -> Bool
fn state_update_float(g: &mut StateGraph, id: Int, f: fn(Float) -> Float) -> Bool
fn state_signal_string(g: &mut StateGraph, initial: &String) -> Int
fn state_computed_string(g: &mut StateGraph, f: fn(&mut StateGraph) -> String) -> Int
fn state_effect_string(g: &mut StateGraph, f: fn(&mut StateGraph) -> String) -> Int
fn state_get_string(g: &mut StateGraph, id: Int) -> String
fn state_peek_string(g: &mut StateGraph, id: Int) -> String
fn state_set_string(g: &mut StateGraph, id: Int, value: &String) -> Bool
fn state_update_string(g: &mut StateGraph, id: Int, f: fn(&String) -> String) -> Bool
fn state_watch_float(g: &mut StateGraph, source: Int, f: fn(&mut StateGraph, Float, Float) -> Int) -> Int
fn state_watch_string(g: &mut StateGraph, source: Int, f: fn(&mut StateGraph, &String, &String) -> Int) -> Int
fn state_selector_float(g: &mut StateGraph, source: Int, key: Float) -> Int
fn state_selector_string(g: &mut StateGraph, source: Int, key: &String) -> Int
fn state_map(g: &mut StateGraph, source: Int, f: fn(Int) -> Int) -> Int
fn state_map_float(g: &mut StateGraph, source: Int, f: fn(Float) -> Float) -> Int
fn state_map_string(g: &mut StateGraph, source: Int, f: fn(&String) -> String) -> Int
fn state_bind(g: &mut StateGraph, source: Int, target: Int) -> StateBinding
fn state_bind_float(g: &mut StateGraph, source: Int, target: Int) -> StateBinding
fn state_bind_string(g: &mut StateGraph, source: Int, target: Int) -> StateBinding
fn state_bind_two_way(g: &mut StateGraph, a: Int, b: Int) -> StateBinding
fn state_bind_two_way_float(g: &mut StateGraph, a: Int, b: Int) -> StateBinding
fn state_bind_two_way_string(g: &mut StateGraph, a: Int, b: Int) -> StateBinding
fn state_binding_dispose(g: &mut StateGraph, binding: &mut StateBinding) -> Int
fn state_binding_is_active(binding: &StateBinding) -> Bool
fn state_trim_ascii(s: &String) -> String
fn state_parse_int_text(s_in: &String) -> Option<Int>
fn state_parse_float_text(s_in: &String) -> Option<Float>
fn state_bind_text_int(g: &mut StateGraph, text_id: Int, value_id: Int, error_id: Int) -> StateTextBinding
fn state_bind_text_float(g: &mut StateGraph, text_id: Int, value_id: Int, error_id: Int) -> StateTextBinding
fn state_text_binding_dispose(g: &mut StateGraph, binding: &mut StateTextBinding) -> Int
fn state_text_binding_is_valid(g: &mut StateGraph, binding: &StateTextBinding) -> Bool
fn state_store_new(log_limit: Int) -> StateStore
fn state_store_id(store: &StateStore, key: &String) -> Int
fn state_store_has(store: &StateStore, key: &String) -> Bool
fn state_store_count(store: &StateStore) -> Int
fn state_store_keys(store: &StateStore) -> List<String>
fn state_store_add_int(g: &mut StateGraph, store: &mut StateStore, key: &String, initial: Int) -> Int
fn state_store_add_float(g: &mut StateGraph, store: &mut StateStore, key: &String, initial: Float) -> Int
fn state_store_add_string(g: &mut StateGraph, store: &mut StateStore, key: &String, initial: &String) -> Int
fn state_store_get_int(g: &mut StateGraph, store: &StateStore, key: &String) -> Int
fn state_store_get_float(g: &mut StateGraph, store: &StateStore, key: &String) -> Float
fn state_store_get_string(g: &mut StateGraph, store: &StateStore, key: &String) -> String
fn state_store_set_int(g: &mut StateGraph, store: &mut StateStore, key: &String, value: Int) -> Bool
fn state_store_set_float(g: &mut StateGraph, store: &mut StateStore, key: &String, value: Float) -> Bool
fn state_store_set_string(g: &mut StateGraph, store: &mut StateStore, key: &String, value: &String) -> Bool
fn state_store_dispatch(g: &mut StateGraph, store: &mut StateStore, action: Int, payload: Int, reducer: fn(&mut StateGraph, &mut StateStore, Int, Int) -> Bool) -> Bool
fn state_store_dispatch_count(store: &StateStore) -> Int
fn state_store_rejected_count(store: &StateStore) -> Int
fn state_store_log_count(store: &StateStore) -> Int
fn state_store_log_action(store: &StateStore, index: Int) -> Int
fn state_store_log_payload(store: &StateStore, index: Int) -> Int
fn state_store_clear_log(store: &mut StateStore) -> Unit
fn state_store_select_int(g: &mut StateGraph, store: &StateStore, name: &String, key: Int) -> Int
fn state_snapshot_new() -> StateSnapshot
fn state_snapshot(g: &mut StateGraph) -> StateSnapshot
fn state_snapshot_count(snap: &StateSnapshot) -> Int
fn state_snapshot_restore(g: &mut StateGraph, snap: &StateSnapshot) -> Bool
fn state_float_encode(value: Float) -> String
fn state_float_decode(mantissa: Int, exponent: Int) -> Float
fn state_snapshot_serialize(snap: &StateSnapshot) -> String
fn state_cursor_expect(cursor: &mut StateParseCursor, literal: &String) -> Bool
fn state_cursor_int(cursor: &mut StateParseCursor) -> Int
fn state_snapshot_parse(text: &String) -> Option<StateSnapshot>
fn state_store_snapshot(g: &mut StateGraph, store: &StateStore) -> String
fn state_store_restore(g: &mut StateGraph, store: &mut StateStore, text: &String) -> Bool
fn state_data_source_new(g: &mut StateGraph, value_id: Int) -> StateDataSource
fn state_data_begin(g: &mut StateGraph, ds: &mut StateDataSource) -> Int
fn state_data_token_valid(ds: &StateDataSource, token: Int) -> Bool
fn state_data_complete(g: &mut StateGraph, ds: &mut StateDataSource, token: Int, value: Int) -> Bool
fn state_data_complete_float(g: &mut StateGraph, ds: &mut StateDataSource, token: Int, value: Float) -> Bool
fn state_data_complete_string(g: &mut StateGraph, ds: &mut StateDataSource, token: Int, value: &String) -> Bool
fn state_data_fail(g: &mut StateGraph, ds: &mut StateDataSource, token: Int, message: &String) -> Bool
fn state_data_reset(g: &mut StateGraph, ds: &mut StateDataSource) -> Unit
fn state_data_status(g: &mut StateGraph, ds: &StateDataSource) -> Int
fn state_data_error(g: &mut StateGraph, ds: &StateDataSource) -> String
fn state_data_generation(ds: &StateDataSource) -> Int
fn state_event_bus_new() -> StateEventBus
fn state_event_on(bus: &mut StateEventBus, handler: fn(&mut StateGraph, Int) -> Int) -> Int
fn state_event_off(bus: &mut StateEventBus, id: Int) -> Bool
fn state_event_handler_count(bus: &StateEventBus) -> Int
fn state_event_emit(g: &mut StateGraph, bus: &mut StateEventBus, event: Int) -> Int
fn state_event_emit_count(bus: &StateEventBus) -> Int
fn state_live_count(g: &StateGraph) -> Int
fn state_dispose_all(g: &mut StateGraph) -> Int
```
