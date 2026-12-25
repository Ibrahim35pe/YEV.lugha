# Deepening wave 8 — debugger completion

Track 3 of wave 8. Worktree `yev-w8-debugger`, based on head
`2b0868d`. No push; coordinator merges.

## What existed

- `yevc debug`: function-entry breakpoints only, step/next at
  call granularity, stack of bare function names. No line
  breakpoints, no arguments, no locals, no return values, no
  conditional breakpoints, no watchpoints, no `set`.
- `yevc trace` / `profile`: call tree, counts, coverage,
  inclusive times — but no argument or return values.
- `std/debugger.yev`: cooperative in-process breakpoints with
  hit limits, watches, bounded trace, assertions, snapshot.

## Declared completion criteria

The bar is the gdb/lldb basics a developer expects from a
source-level debugger, demonstrated on real compiled programs:

1. Breakpoints by function **and by line**; conditional
   breakpoints (`break 10 if i == 3`); ignore counts;
   enable/disable/delete; hit counts (`info breakpoints`).
2. `step` (into), `next` (over), `finish` (out, return value
   shown), `continue`, `quit`; EOF on the REPL runs the program
   to completion instead of hanging it.
3. Frame inspection: backtrace with arguments and current line
   per frame, `up`/`down`/`frame` selection, `locals`, `args`,
   `print <var>` with real rendered values.
4. Watchpoints that pause on value change (`old -> new`).
5. `set <var> <value>` on mutable locals, changing real
   program behaviour.
6. Source listing around the paused line.
7. `trace`/`profile` carry arguments and return values, human
   and `--json`.
8. `std/debugger.yev` gains the in-process equivalents: frame
   stack/backtrace, conditional breakpoints, ignore, delete,
   watchpoints.
9. Previous debugger behaviour keeps working (the
   `tests/tools_spec_e2e.py` debug shape: break outer, stack,
   step into inner, initial pause, quit).

All nine are proven by `scripts/check_deepen8_debugger.py`,
which drives scripted REPL sessions against real instrumented
native binaries — including an outside-developer session
(break on a loop line, inspect locals, step into a call, check
frames, finish out) — and asserts the actual values the
program computed. It also covers recursion backtraces,
struct/list/Option/tuple/String rendering, string escaping
across the marker protocol, Bool/String `set`, a panicking
program's exit status, `--all` debugging into an imported
file, and a compiled `std/debugger.yev` program.

## Architecture — and its honest boundary

This is **instrumentation debugging, not ptrace**. The native
backend emits no DWARF/line table and keeps no stable
local-variable locations, so an external process debugger
cannot map machine state back to YEV source today; building
that (debug-info emission in both backends + a ptrace host)
is a separate, larger project, named as a gap below rather
than faked.

Instead, `yevc debug` compiles an instrumented native binary
from the same source (`src/debugger.rs::instrument`):

- Each wrapped free function is renamed and wrapped: the
  wrapper emits an `enter` event with rendered arguments,
  calls the original, emits an `exit` event with the rendered
  return value.
- In debug mode every statement in a wrapped function first
  emits a `line` event carrying a snapshot of the in-scope
  variables (params + locals, innermost binding wins), then
  blocks reading host commands (`go`, or `set\t<var>\t<value>`
  lines then `go`). The host REPL (`run_session`) owns
  breakpoints, stepping, watchpoints and frame state.
- Rendering never moves a value: Strings/lists/Options render
  through `&` helpers spliced into the program (written in
  YEV, parsed by the real parser, collision-free prefix).
  Rendered: all integer types, Float/Float32, Bool, Char,
  String (quoted, escaped), `List<Int|Float|Bool|String>`
  (first 16 elements), `Option<Int|Float|Bool>`,
  `Option<String>` as `Some(<String>)`/`None` (the language
  cannot match a String out of a borrowed Option — verified),
  tuples of renderable elements, structs one field level
  deep. Anything else renders as `<Type>`, and a local whose
  type could not be inferred renders as `?` — never a fake
  value.
- Local types come from annotations plus a small inference
  (literals, arithmetic/comparison, known function returns,
  struct fields, list indexing, `for`/`for-each` variables).
- `set` works on mutable `Int`/`Bool`/`String` locals at a
  line pause; the generated wait block applies assignments
  before resuming. Invalid sets are refused with the reason.
- `trace`/`profile` use the same instrumentation without line
  events or waiting, so their output gained arguments and
  return values (`> add(a=3, b=3)`, `< add = 6`; JSON events
  gained `args` and `return` fields, existing fields kept).

The debugged program is a real compiled YEV binary executing
real code. Its stdin belongs to the debugger, so `input()` in
the program is unavailable while debugging (stated at session
start, as before).

## Commands

```
yevc debug <file.yev> [--break <fn|line>]... [--all] [-- args...]
```

REPL: `continue|c`, `step|s`, `next|n`, `finish|fin`,
`break|b <fn|line> [if <var> <op> <value>]`,
`delete|d <id>`, `disable|enable <id>`, `ignore <id> <n>`,
`info breakpoints|functions|locals`, `print|p <var>`,
`locals`, `args`, `stack|bt`, `up`, `down`, `frame <i>`,
`list|l [line]`, `watch <var>`, `set <var> <value>`,
`help`, `quit|q`.

Notes: a line breakpoint set while paused in an imported file
(with `--all`) binds to that file; CLI line breakpoints bind
to the root file. `step` from a function-entry pause enters
the call on that line rather than pausing again on the same
line. Watchpoints are checked at statement boundaries in the
frame where the variable was first observed.

## std/debugger.yev additions

Additions only; existing API and test output unchanged
(`tests/engines2/debugger_test.expected` still matches byte
for byte). New: `dbg_enter`/`dbg_exit`/`dbg_depth`/
`dbg_backtrace` (frame mismatch is traced and reported, not
hidden), `dbg_breakpoint_if` + `dbg_hit_if` (numeric
comparison when both sides parse as integers, string
equality otherwise), `dbg_ignore`, `dbg_delete_breakpoint`,
`dbg_watchpoint`/`dbg_watchpoint_int`/
`dbg_watchpoint_triggers`.

## Classification

**Partial — a working source-level debugger to the declared
criteria above, not a complete debugger in the documents'
full sense.** The chapter stays partial: no ptrace/attach, no
DWARF, no machine-level stepping, and the coverage limits
below are real.

## Remaining gaps (named, not hidden)

- No attaching to a running process, no core dumps, no
  instruction-level step, no register/memory inspection —
  needs debug-info emission (DWARF or YDI) in the native
  backends plus a ptrace host.
- Methods, generic functions, async functions and
  reference-returning functions are not wrapped (reported as
  skipped at session start, as before). Calls into them run
  unobserved; breakpoints inside them do not exist.
- Statements inside expression-position blocks, match arms,
  closures, `defer`/`guard`/`select` bodies get no line
  event; stepping treats them as part of the enclosing
  statement.
- No expression evaluation in `print` (variables only), no
  `set` for params (immutable), struct fields, Float or
  other types; no conditional breakpoints on function entry
  beyond argument values (that part works — conditions see
  args at entry and locals at lines).
- Value rendering limits listed above (`<Type>` / `?` /
  `Some(<String>)`); lists truncate at 16 elements.
- A program that prints the marker prefixes
  (`@@YEVTRACE@@`/`@@YEVDBG@@` + tab) itself can confuse the
  host (same caveat as the previous trace marker).
- Multi-threaded/async programs: events from spawned threads
  would interleave on one stream; not addressed.
- `tools::instrument_program` in `src/tools.rs` is now unused
  (superseded by `src/debugger.rs`); left in place to keep
  this track's merge surface small — coordinator may delete.

## Files

- `src/debugger.rs` (new): instrumentation + REPL host +
  unit tests.
- `src/main.rs` (hunks for merge): `mod debugger;`; usage
  line; `BuiltInstrumented` + `build_instrumented` now takes
  `debugger::Mode`; `parse_trace_marker` deleted;
  `cmd_trace` reads `debugger::parse_event` (args/return in
  human + JSON output); `cmd_debug` + `DebugMode` replaced by
  a delegation to `debugger::run_session`.
- `std/debugger.yev`: additions above.
- `scripts/check_deepen8_debugger.py` (new): proof script.
- `docs/deepen8-debugger.md` (this file).

## Verification

- `cargo build`, `cargo clippy` clean, `cargo fmt` applied.
- `cargo test`: 64 passed (incl. 2 new debugger unit tests).
- `python3 scripts/check_deepen8_debugger.py`: ALL PASS
  (13 sections).
- Existing related suites: `tests/engines2/run_all.py`
  (7/7, debugger expected output unchanged),
  `tests/deepen_pkg/run_all.py` (pass; imports
  std/debugger.yev). `tests/tools_spec_e2e.py` was not run
  end-to-end here (needs the studio binary, excluded from
  this worktree copy); its debug/trace assertions are
  reproduced in the new check script's compat + trace
  sections and pass there.
