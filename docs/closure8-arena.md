# Closure batch 8 — arena freeing (gen-1 fixed point memory)

Problem: the gen-1 self-host compiler (Stage 0-built
`selfhost/compiler.yev`) compiling its own source was
OOM-killed on this machine. Measured baseline at
`99e2b5e`, sequential, `TMPDIR` under `target/`, peak RSS
from child `ru_maxrss`: **killed after 80.2 s at
4,990.5 MiB peak RSS** and still growing. The allocator
was a bump arena that never freed (Stage 0 syscall
runtime: exact-size free list only, fed by a handful of
explicit frees; self-compiler runtime: pure bump, free
was a no-op), so peak RSS was total allocation volume —
every token, `Res` box, and intermediate string
concatenation in a 1.6 MB source compile.

## Implementation

Conservative mark-sweep arena freeing in both allocators
on the fixed-point path, same design in both:

- `runtime/yev_rt_syscall.s` (gen-1, every Stage 0-built
  program) and the `runtime_asm()` text in
  `selfhost/compiler.yev` (gen-2 and every self-compiled
  program; `yev_rt_free` there was a no-op, now real).
- Blocks tile each 1 GiB mmap chunk contiguously with a
  16-byte header `[size|flags][next_all]` (bit0 mark,
  bit1 free). 128 size-class bins (exact to 1 KiB, then
  log2 classes); allocation reuses a bin block first,
  splitting a large remainder back into its bin, before
  bump-allocating. Explicit free returns a block to its
  bin (double free ignored).
- Collection triggers on a bin miss after allocation
  churn since the last collection exceeds
  `live/2 + 16 MiB`, and before mmap'ing a new chunk.
  Roots: the machine stack up to the entry stack
  (`yev_stack_base`, saved by `_start` / `yev_init`),
  every register saved by the allocator entry (so a
  pointer held only in a caller-saved register is
  visible), and `.bss` outside the allocator's internal
  globals (`yev_bss_start`/`yev_bss_end` emitted by
  `src/codegen.rs` `emit_asm` and by `compile_program`;
  static fields are roots). A word pointing into a live
  block, start or interior, marks it; payload words are
  scanned transitively via an mmap'd mark stack
  (mremap-grown, with a rescan fallback if growth
  fails). Pointer-to-block lookup uses a per-chunk
  granule table (one entry per 256 bytes).
- Values are plain 8-byte slots with no pointer tagging
  and there is no FFI, so conservative marking cannot
  miss a reachable block; it can only retain a dead
  block whose address appears as data.
- Safety fallbacks, previous behaviour preserved:
  collection is disabled when no entry stack was
  recorded (custom `_start`), if the mark stack cannot
  be mmap'd, and permanently once a thread spawns
  (`yev_rt_spawn` / `yev_task_start`), because other
  threads' stacks are not scanned. Bump + explicit-free
  bin reuse still applies then.
- AArch64: the self compiler's translator stubs
  `yev_gc_collect` to a `ret` (bump + bin reuse only,
  the pre-GC behaviour) rather than mistranslating the
  stack/.bss scan; verified by assembling the
  translated stress program with clang. Stage 0's
  AArch64 and libc runtimes still use calloc/free with
  explicit frees only (named remainder below).

Semantics/output: allocation returns the same zeroed
payload contract; no language or codegen change beyond
bss boundary labels and register saving in the thread
alloc wrapper. Emitted assembly bytes change only
because the runtime text itself changed; gen-1 and
gen-2 emit identical bytes (below).

## Measurements (sequential, TMPDIR under target/)

| run | before | after |
|---|---|---|
| gen-1 compiles `compiler.yev` | OOM-killed, 4,990.5 MiB peak, 80.2 s | **693.5 MiB peak**, 31.2 s |
| gen-2 compiles `compiler.yev` | (never reached) | **446.2 MiB peak**, 8.9 s |
| fixed point | — | gen-1.s == gen-2.s, **11,139,098 bytes**, `cmp` identical |
| GC churn stress (720k garbage nodes/strings, 2,000 live strings verified) | — | 11.2 MiB (Stage 0 runtime), 16.6 MiB (self runtime), live data intact |

Threshold tuning measured along the way (gen-1/gen-2
peak): collect after `live + 32 MiB` churn →
853.8/514.7 MiB; after `live/4 + 16 MiB` →
636.0/443.9 MiB with much longer wall time under
parallel-batch contention; shipped `live/2 + 16 MiB`
→ 693.5/446.2 MiB at 31.2/8.9 s on a quiet
machine. Wall times during tuning were
contention-dominated and are not claimed as
comparisons.

## Verification

- `scripts/check_closure8_arena.py`: **11/11** — churn
  stress through both allocators with bounded RSS and
  live-data verification, differential examples
  (hello, fibonacci, inheritance, generic_structs,
  contracts_generators) Stage 0 vs self compiler,
  threaded churn differential (collection disabled
  after spawn), AArch64 translation assembles.
- `scripts/check_closure_stage5.py`: **48/48**,
  including differential corpus, subset rejection,
  byte-identical fixed point (11,139,098 bytes), and
  gen-2 compiling/running the u64 program.
- `cargo test --release --bin yevc -- assembler
  codegen`: 5 passed.

## Defect exposed by the timing change, fixed

With arena freeing the stage-5 HTTP/2 scheduler check
failed deterministically (baseline at `99e2b5e` passed
8/8 isolated runs; GC build failed 8/8): the client now
sends and closes before the server drains buffered DATA,
the server died with SIGPIPE writing WINDOW_UPDATE, and
closing with unread received data made the kernel RST
and discard queued request data. Fixes, both correct
independent of the allocator: the runtimes ignore
SIGPIPE at entry (syscall `_start`, self-compiler
`yev_init`, libc init; closed-socket writes return
EPIPE, which `yev_rt_write_checked` already reports),
and `http2_conn_close` half-closes and briefly drains
(bounded: 64 reads, 250 ms timeout) before close.
Scheduler check then passed 10/10 isolated and inside
the 48/48 stage-5 run. TLS close still does not drain
(close_notify then close); named here, not hidden.

## Remaining, named honestly

- Libc runtime (`runtime/yev_rt.s`, `--linker=cc`) and
  Stage 0 AArch64 runtime (`runtime/yev_rt_aarch64.s`)
  still leak temporaries (calloc + explicit free only);
  self-compiled AArch64 programs get bin reuse but no
  collection. Neither is on the gen-1 fixed-point path.
- Collection is stop-the-world and disabled after any
  spawn, so long-running threaded programs still grow
  by total allocation volume (minus explicit frees).
  A threaded collector needs stack maps or
  stop-the-world handshakes for every thread.
- Conservative retention: dead blocks referenced only
  by stale stack slots or address-shaped data survive
  until those words are overwritten; peak is therefore
  live set plus a churn window, not live set alone.
- No compaction: fragmentation is bounded by bin reuse
  and splitting, not eliminated; chunk pages are never
  returned to the OS (munmap of empty chunks is future
  work), so RSS is the heap high-water footprint.
- Spec chapters unchanged: 0 of 31 complete in full;
  self-host remains stage-5 classification (3) with its
  parity remainders. This batch closes the memory
  blocker for re-proving the fixed point on this
  machine, nothing more.
