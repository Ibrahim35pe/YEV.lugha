# Closure: Compiler/Runtime execution remainders

The remainders named in `docs/closure-engines1.md`
(Compiler/Runtime (3), blocked then on the execution-risk
check) and `docs/closure-langtools.md` (escape analysis,
vectorization, LTO/PGO, Profile/Sanitized/Reproducible
modes, DWARF/ptrace/attach/core dumps, Studio visual
designer), executed after Ibrahim confirmed the
language/compiler/tools track by name. The decision layer
was already closed in `std/compiler_runtime.yev`; this
track makes the compiler do what that layer describes.

Classification: **(1) complete here** for the items below
at their stated criteria; **(2)** AArch64 execution of the
new runtime paths (emission + `clang` assembly only, no
device/emulator here); **(3)** the named remainders at the
end. Chapter counts do not change: still **0 of 31** spec
chapters complete in the documents' full sense.

Evidence: `scripts/check_closure_compiler.py` (differential
output across all five modes and opt variants against a
Python-computed reference, optimizer stats proving each
pass fires, DWARF parsed by `readelf` and resolved by
`addr2line`, a real ptrace breakpoint hit with registers,
core-dump register report, reproducible byte-identity from
another directory, PGO round-trip, AArch64 assembly, Studio
designer code generated over HTTP then built and run),
unit tests in `src/opt.rs` / `src/native_debug.rs` /
`studio/src/designer.rs`, and the outside-developer trial
`examples/compiler_modes.yev`. Regressions:
`cargo test --release` 90/90, studio tests pass,
`cargo clippy` clean, `check_closure_langtools.py` PASS
(99 checks). Benchmark (50M-iteration counted loop + 2M
vectorised lane adds, same output): 0.283s unoptimised vs
0.255s `--mode=release` on this VM — the passes are proven
by stats and differential output, the timing is indicative
only.

## Optimizer passes (spec 16.3, `src/opt.rs`)

- **Devirtualisation**: an indirect call whose function box
  provably holds one `fn.addr` (slot 0 stored exactly once,
  never rewritten) becomes a direct call with the same env
  box. Single-target virtual-method dispatch was already
  devirtualised at lowering; this covers function values
  exposed by inlining a higher-order wrapper. A second or
  unknown slot-0 store blocks it (unit-tested).
- **Escape analysis + scalar replacement (stack
  allocation)**: a heap box that never escapes — allocated
  here, stored once into one local, every use a field
  load/store, all field types scalar, allocation-to-last-use
  straight-line — becomes one stack local per slot; the
  allocation, box store/loads and drop disappear. Returning
  or passing the box, taking its address, or a non-scalar
  field disqualifies it (unit-tested both ways).
- **Loop unrolling**: a counted `while` loop
  (`load ind; const bound; cmp.lt; br.cond`) with a
  straight-line local-only body is unrolled by 4 in guarded
  form — the condition is re-checked before every copy, so
  any trip count, trap order and every store are preserved
  exactly. Bodies with calls, field access, allocation or
  drops are not unrolled.
- **Vectorisation (SLP pairs)**: two lane operations on
  slots 0/1 of two boxes stored to slots 0/1 of a third
  become one SIMD runtime call — `movdqu`/`paddq`/`psubq`
  for wrapping i64 lanes, `movupd`/`addpd`/`subpd`/`mulpd`
  for f64 lanes, NEON equivalents on AArch64. The own
  assembler gained the packed encodings. Wrapping lanes are
  exact; f64 lanes keep IEEE results (NaN payload selection
  may differ from the scalar form, as across architectures
  generally). Checked integer arithmetic is never
  vectorised: its overflow trap has no packed form. All
  loads precede both operations and both stores, so box
  aliasing cannot change the result.
- **LTO** (`--lto`, implied by release/reproducible):
  whole-program optimisation at raised inline limits with
  the whole-program passes run to a fixed point, then
  dead-function elimination. YEV already lowers imports
  into one module, so LTO here is the link-time
  whole-program step over that module, not a separate
  object format — stated plainly rather than dressed up.
- **PGO** (`--pgo=<profile.json>`): consumes
  `yevc profile --json` call counts. A callee the locked
  profile never called is not inlined; hot callees
  (≥100 calls) inline at 8× the limit, warm (≥10) at 2×.
  Refused in sanitized mode, per the profile policy in
  `std/compiler_runtime.yev`; in reproducible mode the
  profile file is the locked input and the output hash is
  printed.
- **Size** (`--size`): smaller inline limit, no
  unrolling/vectorisation.

`--opt-stats` now reports `devirtualized=`,
`escape_stacked=`, `unrolled=` and `vectorized=` alongside
the existing counters.

## Build modes (spec 16.4, `yevc build --mode=…`)

Mirrors `crt_profile` in `std/compiler_runtime.yev`:

| Mode | Optimisation | Symbols | DWARF | Extra |
|---|---|---|---|---|
| `debug` | off | yes | yes | debug map |
| `release` | opt + LTO | stripped | no | |
| `profile` | opt | yes | yes | frame pointers (already emitted) |
| `sanitized` | opt | yes | yes | pointer checks (below) |
| `reproducible` | opt + LTO | stripped | no | relative paths only, prints `sha256:` of the output; byte-identical from another directory (checked) |

**Sanitized** inserts a runtime check before every field
load/store/address and indirect call that remains after
optimisation: the box pointer must be non-null and 8-byte
aligned (`yev_rt_sanitize_ptr` in all three runtimes),
otherwise it prints `yev sanitizer: null or misaligned box
pointer` and exits 102. YEV's checked arithmetic and
bounds checks already trap; this catches pointer-shape
violations from unsafe/FFI code. It is not a full
AddressSanitizer: no shadow memory, no use-after-free or
race detection — named under (3).

**DWARF** (`--debug-info`, implied by debug/profile/
sanitized): the own linker emits `.debug_abbrev`,
`.debug_info` and `.debug_line` (DWARF4) — one compile
unit, one subprogram DIE per function with decl file/line
and low/high pc, and a line program with one row per
function start. `readelf` parses it and `addr2line`
resolves `main` to its source file/line (checked).
Granularity is function-level: YIR carries no
per-instruction line table yet, and this does not pretend
otherwise. Comp-dir is `.` and file names are relative, so
no absolute path is embedded. The cc-linker path does not
emit DWARF yet (3).

## Native debugger (`yevc debug-native`)

ptrace host on Linux x86-64, the machine-level counterpart
of the instrumentation debugger: reads the ELF symbol table
the YEV linker emits, plants `int3` breakpoints at named
symbols (`--break main`, YEV or mangled names), reports all
registers and the containing symbol at each hit,
single-steps over the breakpoint, delivers other signals,
and runs to exit. `--attach <pid>` attaches to a running
YEV-built process with the same machinery. `--core <file>
[<executable>]` reports the killing signal and registers
from a core dump's `NT_PRSTATUS` note, resolving RIP
against the executable's symbols, without running anything.
Checked: breakpoint hit on `main` with registers, program
output, exit code; synthetic core report; unit test for
core parsing. Interactive stepping/inspection commands and
watchpoints are (3); the host is scriptable/non-interactive
by design for now.

## Studio visual designer

`yev-studio serve` gains a designer panel (المصمم):
palette (panel/label/button/checkbox/slider/progress/
textfield), drag on a canvas, property editing
(name/text/geometry/value/checked), delete, and
**توليد كود YEV** — generation is server-side
(`POST /api/design`, `studio/src/designer.rs`) so the code
comes from the same unit-tested codegen: a complete
program over `std/ui.yev` building the designed `UiApp`
(nested panels parent their children and get vbox layout),
printing the widget count. Invalid designs (unknown kind,
bad name, children on a non-panel, over-deep trees) are
refused with a named error. Checked end-to-end: the design
JSON the browser sends is POSTed to a real Studio server,
the generated source is built with `yevc` and run
(`widgets: 6`). The generated import is `std/ui.yev`, so
the file belongs at a project root — the UI says so.
There is still no OS window backend; the designer targets
the retained-mode UI engine and its PPM rendering, as
`std/ui.yev` already states.

## Classification

**(1) Complete here**: devirtualisation of known function
boxes; escape analysis with scalar replacement/stack
allocation; guarded loop unrolling by 4; SLP-pair
vectorisation (wrapping i64 + f64 lanes, x86-64 executed,
AArch64 emitted); LTO as whole-program optimisation; PGO
from locked profile data; size policy; the five build
modes as real `yevc` modes; sanitizer pointer checks;
DWARF4 emission in the own linker; ptrace breakpoint
debugger with attach and core-dump reporting; Studio
visual designer with server-side codegen.

**(2) Complete except device/external proof**: AArch64
execution of the SIMD/sanitizer runtime paths and of
programs built with the new passes (emission +
`clang`-assembled in the check; running needs an AArch64
device/emulator, unavailable here). Attach-mode debugging
against a long-running process on the user's machine
(launch-mode is proven here).

**(3) Remainders closable here, named honestly**:

- Vectorisation beyond SLP pairs: loop vectorisation over
  lists/arrays needs a vector type and wider temps in YIR
  plus both codegens; reduction reassociation for wrapping
  arithmetic is not done either.
- Escape analysis beyond straight-line scalar boxes:
  boxes live across branches/loops, non-scalar fields with
  drop glue, and true stack-slot allocation for escaping-
  to-callee boxes.
- Guarded devirtualisation with a runtime class-id check
  and a slow path (speculative), and profile-guided branch
  layout / function ordering.
- Sanitizer depth: shadow-memory ASan-style checks,
  use-after-drop tracking, data-race detection.
- DWARF per-instruction line rows (needs line info in
  YIR), variable/location DIEs, DWARF on the cc-linker
  path, and split debug files.
- Debugger interactivity: step/next/continue commands,
  watchpoints, memory inspection, expression evaluation;
  AArch64 ptrace host.
- Studio designer: nested editing on the canvas (the
  codegen supports nesting; the canvas is flat), undo,
  save/load design files, live PPM preview pane, and the
  package viewer named in `docs/closure-langtools.md`.
- Self-host parity for all of the above (the self compiler
  does not run these passes or modes yet) — the largest
  remaining piece, as before.
- Embedded/WASM/Plugin runtime environments and dynamic
  modules (named in `docs/closure-engines1.md`, not part
  of this track's named items).
