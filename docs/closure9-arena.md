# Closure batch 9 — arena/runtime remainders

Batch 8 (`docs/closure8-arena.md`) left three named
remainders: the libc runtime (`runtime/yev_rt.s`,
`--linker=cc`) and the Stage 0 AArch64 runtime
(`runtime/yev_rt_aarch64.s`) still leaked temporaries
(calloc/malloc + explicit free only); collection was
disabled permanently once a thread spawned, so threaded
programs grew by total allocation volume; and there was
no compaction — chunk pages were never returned to the
OS, so RSS was the heap high-water footprint. This batch
closes all three as far as they can be closed safely.

Measured baselines at `f900fce` on this machine
(sequential, peak RSS from child `ru_maxrss`; churn =
480k garbage strings/lists with 2,000 live strings
verified afterwards; threaded = 3 threads × 300k churn
with 1,000 live strings): libc churn **127.7 MiB**
(syscall runtime: 12.0 MiB), threaded syscall
**364.1 MiB**, threaded libc **249.8 MiB**.

## Implementation

One arena allocator design in every runtime: the
syscall and libc x86-64 runtimes and the self-compiler's
emitted runtime share the same assembly text (the self
variant keeps its spinlock entry wrappers and
`yev_alloc_core`/`yev_free_core` names), and the AArch64
runtime is a translation of the same design. Blocks tile
mmap chunks with 16-byte headers, size-class free bins
with splitting, and a conservative mark-sweep whose
roots are machine stacks, saved registers, spawn
handle/closure root boxes, and `.bss` outside the
allocator internals. Allocation always takes the
allocator lock (futex on Stage 0, spinlock in the self
runtime), so the previous codegen-level alloc-lock
wrapper for threaded syscall programs is gone.

- **libc temporaries.** Every `malloc`/`calloc`/
  `realloc`/`free` in the libc runtime now goes through
  the arena (`yev_rt_alloc_zero`, `yev_rt_realloc`,
  `yev_rt_free`); no YEV temporary uses glibc malloc any
  more. Libc-internal allocations (stdio buffers,
  resolver results) remain glibc's and are freed by the
  libc calls that own them. Codegen renames the user
  entry to `yev_user_main` and emits a `main` wrapper
  that records the entry stack bound and registers the
  main thread, which is what the root scan needs.
- **AArch64 temporaries.** Same replacement in
  `runtime/yev_rt_aarch64.s` (all 13 malloc, 3 calloc,
  3 realloc, and 16 free sites were paired YEV-owned
  buffers; `freeaddrinfo` is untouched), plus `.bss`
  bound labels and the same main wrapper in
  `codegen_aarch64`. The collector is real code there,
  not a stub. It is verified by assembling the emitted
  churn/threaded programs with
  `clang --target=aarch64-linux-gnu`; there is no
  AArch64 device or emulator on this machine, so it has
  not been run — named honestly below.
- **Collection after spawn.** Every spawned thread
  registers a slot (tid, stack top, root box) before
  running user code; the spawner announces the thread
  first so collection skips until registration
  completes. Collection stop-the-worlds the other
  registered threads with a SIGUSR2 handshake: the
  handler copies the interrupted registers and stack
  pointer into the slot (x86-64 ucontext gregs at +40,
  rsp at +160; AArch64 regs at +176, sp at +424), parks
  on a futex, and self-resumes if its collection ended
  without it. The collector scans parked stacks and
  registers plus every slot root, sweeps, and resumes
  everyone. SIGUSR2 is therefore reserved by the
  runtime. Safety fallbacks keep the previous
  bump+bin-reuse behaviour instead of hanging or
  collecting unsafely: collection skips while a thread
  is registering, with no recorded entry stack, after a
  fork (registry tids are stale), when the 128-slot
  thread table fills, or if a thread does not park
  within 5 s (then collection disables permanently; a
  late handler resets its slot and returns).
- **Compaction, as far as safely possible.** Moving
  compaction is not safe under conservative roots: an
  ambiguous word that looks like a pointer cannot be
  rewritten, and interior pointers are indistinguishable
  from data. The sweep instead coalesces adjacent free
  blocks into single runs per chunk (rebuilding that
  chunk's granule table), returns page-aligned interiors
  of large free runs to the OS with `MADV_DONTNEED`,
  trims a trailing free run in the current chunk back
  to the bump pointer, resets and releases a wholly
  empty current chunk, and munmaps wholly empty
  non-current chunks with their granule tables. Headers
  and bin links stay resident, so a stale word into a
  released region still resolves to a free block and is
  ignored.

Semantics/output: allocation returns the same zeroed
payload contract; no language change. Emitted assembly
bytes change because the runtime text changed; gen-1
and gen-2 still emit identical bytes (below).

## Measurements (sequential, TMPDIR under target/)

| run | before | after |
|---|---|---|
| churn, libc runtime | 127.7 MiB peak | **13.6 MiB** |
| churn, syscall / self runtime | 12.0 MiB | 12.1 / 16.7 MiB |
| threaded churn, syscall | 364.1 MiB peak | **11.8 MiB** |
| threaded churn, libc | 249.8 MiB peak | **13.8 MiB** |
| threaded churn, self runtime | (collection off) | **16.5 MiB** |
| drop ~64 MiB live set + churn, current RSS | high-water kept | **93.7 → 16.0 MiB** syscall, **94.9 → 17.9 MiB** libc |
| fixed point | 11,139,098 bytes identical | **12,688,514 bytes identical**, gen-1 peak 1018.0 MiB, gen-2 peak 606.0 MiB |

Collection is churn-triggered at allocation entry
(since-last-collection > live/2 + 16 MiB) and
allocations split coalesced free runs instead of
bump-allocating past them; both were needed — with
miss-only triggering the gen-1 compile grew past
4 GiB splitting nothing, and a stale-granule bug in
trailing trim (entries beyond the trimmed end were
not zeroed) segfaulted it until fixed and covered by
the big-live-set check. The frequent trigger trades
compile time for the lower RSS above.

## Verification

- `scripts/check_closure9_arena.py`: churn, threaded
  churn, stop-the-world with a sleeping worker whose
  live data is only on its stack (plus 300 spawn/join
  cycles for slot reuse), page-return RSS series,
  differential examples, Stage 0 AArch64 assembly with
  the real collector, self AArch64 translation assembly
  with the collector stubbed, and the byte-identical
  fixed point — all with bounded-RSS assertions and
  identical output across syscall/libc/self runtimes.
- `scripts/check_closure9_arena.py` passes 25/25.
  Existing arena check and cargo assembler/codegen
  tests re-run after the change (results in the batch
  report).

## Remaining, named honestly

- Self-compiled AArch64 programs still get bump + bin
  reuse with the collector stubbed by the translator
  (`translate_aarch64` stubs every GC entry point);
  Stage 0 AArch64 has the real collector but is
  assemble-verified only here, not run on a device or
  emulator.
- SIGUSR2 is reserved by the runtime in every program;
  a program that raises it itself gets the handshake
  handler (a no-op outside collection) instead of the
  default terminate action.
- At most 128 registered threads (main + spawned,
  including exited-but-unjoined detached tasks whose
  slots retain their handle roots until reused); beyond
  that, or after fork / handshake timeout / missing
  entry stack, collection disables and the allocator
  falls back to bump + explicit-free bin reuse.
- Conservative retention remains: dead blocks
  referenced by stale stack slots or address-shaped data
  survive until overwritten, and fragmentation is
  bounded by coalescing/bin reuse, not eliminated.
  RSS after page return is live set plus headers, bins,
  mark stack, and non-releasable partial pages.
- Spec chapters unchanged: 0 of 31 complete in full.
  This batch closes the batch-8 arena remainders, not a
  stage.
