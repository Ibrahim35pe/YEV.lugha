# `std/debugger.yev`

YEV debugger engine (written in YEV): cooperative, in-process
debugging -- programmatic breakpoints, variable watches and a
bounded event trace, all inside the running program.

var dbg = debugger_new(1000);
dbg_breakpoint(&mut dbg, &"loop-top");
...
if dbg_hit(&mut dbg, &"loop-top") {
println(dbg_snapshot(&dbg));
}
dbg_watch_int(&mut dbg, &"total", total);

A breakpoint "fires" (dbg_hit returns true) when it is enabled
and under its hit limit; the program decides what to do then
(print a snapshot, dump the trace, wait for input...). Watches
record a variable's rendered value and count how often it
actually changed. Every hit, watch change, assertion and
explicit trace point appends to a ring-bounded event log with
monotonically increasing sequence numbers, so a long run keeps
the most recent events instead of growing without bound.

Honest boundary: this unit is not a process debugger. There
is no ptrace and no attaching to another process; the program
cooperates by calling dbg_hit / dbg_watch_* where it wants
observability. For interactive debugging of a whole program
(line/function breakpoints, stepping, locals, watchpoints,
set variable) use `yevc debug` -- see docs/deepen8-debugger.md.
What this unit gives in return is breakpoints, watches, frames
and traces that work inside any YEV program today, including
in tests, with deterministic output.

## Status

**(3) not yet complete in the documents' full sense** — component `debugger`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/debugger.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/debugger.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/debugger.yev (see docs/std/debugger.md).
// Build and run: yevc run examples/std/debugger.yev
// Expected stdout:
// hit=true
// hits=1
import "../../std/debugger.yev";

fn main() -> Int {
    var dbg = debugger_new(100);
    dbg_breakpoint(&mut dbg, &"loop-top");
    println("hit=" + to_string(dbg_hit(&mut dbg, &"loop-top")));
    println("hits=" + to_string(dbg_hits(&dbg, &"loop-top")));
    return 0;
}
```

Output:

```output
hit=true
hits=1
```

## Types

- `struct DbgBreakpoint`
- `struct DbgFrame`
- `struct DbgWatchpoint`
- `struct DbgWatch`
- `struct DbgEvent`
- `struct Debugger`
- `struct DbgParsedInt`

## Functions

45 top-level functions. Methods on the types above are documented by their declarations in `std/debugger.yev` and by `yevc doc std/debugger.yev`.

```text
fn dbg_copy(s: &String) -> String
fn debugger_new(max_events: Int) -> Debugger
fn dbg_record(dbg: &mut Debugger, kind: &String, label: &String, detail: &String) -> Int
fn dbg_breakpoint_index(dbg: &Debugger, label: &String) -> Int
fn dbg_breakpoint(dbg: &mut Debugger, label: &String) -> Int
fn dbg_breakpoint_limited(dbg: &mut Debugger, label: &String, hit_limit: Int) -> Int
fn dbg_set_breakpoint_enabled(dbg: &mut Debugger, label: &String, enabled: Bool) -> Bool
fn dbg_set_enabled(dbg: &mut Debugger, enabled: Bool) -> Unit
fn dbg_hit(dbg: &mut Debugger, label: &String) -> Bool
fn dbg_hits(dbg: &Debugger, label: &String) -> Int
fn dbg_breakpoint_count(dbg: &Debugger) -> Int
fn dbg_watch_index(dbg: &Debugger, name: &String) -> Int
fn dbg_watch(dbg: &mut Debugger, name: &String, rendered: &String) -> Bool
fn dbg_watch_int(dbg: &mut Debugger, name: &String, value: Int) -> Bool
fn dbg_watch_bool(dbg: &mut Debugger, name: &String, value: Bool) -> Bool
fn dbg_watch_string(dbg: &mut Debugger, name: &String, value: &String) -> Bool
fn dbg_format_float(value: Float) -> String
fn dbg_watch_float(dbg: &mut Debugger, name: &String, value: Float) -> Bool
fn dbg_watch_value(dbg: &Debugger, name: &String) -> String
fn dbg_watch_changes(dbg: &Debugger, name: &String) -> Int
fn dbg_trace(dbg: &mut Debugger, label: &String, detail: &String) -> Int
fn dbg_assert(dbg: &mut Debugger, label: &String, cond: Bool) -> Bool
fn dbg_event_count(dbg: &Debugger) -> Int
fn dbg_event_text(dbg: &Debugger, i: Int) -> String
fn dbg_dump_trace(dbg: &Debugger) -> String
fn dbg_clear_trace(dbg: &mut Debugger) -> Unit
fn dbg_snapshot(dbg: &Debugger) -> String
fn dbg_hit_at_least(dbg: &Debugger, label: &String, threshold: Int) -> Bool
fn dbg_trace_filtered(dbg: &Debugger, kind: &String) -> String
fn dbg_changed_watches(dbg: &Debugger) -> List<String>
fn dbg_assert_pass_milli(dbg: &Debugger) -> Int
fn dbg_enter(dbg: &mut Debugger, name: &String, detail: &String) -> Int
fn dbg_exit(dbg: &mut Debugger, name: &String, detail: &String) -> Bool
fn dbg_depth(dbg: &Debugger) -> Int
fn dbg_backtrace(dbg: &Debugger) -> String
fn dbg_parse_int(s: &String) -> DbgParsedInt
fn dbg_condition_holds(op: &String, current: &String, want: &String) -> Bool
fn dbg_breakpoint_if(dbg: &mut Debugger, label: &String, var_name: &String, op: &String, value: &String) -> Int
fn dbg_hit_if(dbg: &mut Debugger, label: &String, current_value: &String) -> Bool
fn dbg_ignore(dbg: &mut Debugger, label: &String, count: Int) -> Bool
fn dbg_delete_breakpoint(dbg: &mut Debugger, label: &String) -> Bool
fn dbg_watchpoint_index(dbg: &Debugger, name: &String) -> Int
fn dbg_watchpoint(dbg: &mut Debugger, name: &String, rendered: &String) -> Bool
fn dbg_watchpoint_int(dbg: &mut Debugger, name: &String, value: Int) -> Bool
fn dbg_watchpoint_triggers(dbg: &Debugger, name: &String) -> Int
```
