# Closure batch 49 — language/library/engine quality + completeness

Ibrahim: تطبيق خارجي works; improve the language itself, libraries and
engines at highest accuracy, complete anything missing without
him having to say. No app sent; report causes/improvements.
4 parallel tracks from 270e595, merged locally, no push.

## A Language/compiler (docs/closure49-a.md)
- Option/Result `==` crashed the compiler (unterminated YIR
  block) though `yevc check` accepted it — fixed, 25-case truth
  table plain+opt, x86-64+AArch64.
- Overload diagnostics leaked mangled `$scope$<hash>$` names.
- One bad comparison produced two diagnostics.
- Did-you-mean for unknown name/function/type/field/variant
  (Arabic-safe edit distance).
check_closure49_a 99/99.

## B Libraries (docs/closure49-b.md, 118 audited)
glob POSIX classes `[[:word:]]`/`[[:^digit:]]`; ini UTF-8 BOM;
validation slugify transliteration (Café→cafe); url IPv6 RFC 5952
canonical in normalize; datetime ISO week/ordinal dates;
markdown md_slug Unicode lowercase. Differential vs Python
oracles + RFC vectors. check_closure49_b 0 failures.
Pre-existing stale markdown test expectation (61/62, both
before/after) documented, untouched.

## C Engines graphics/text/UI (docs/closure49-c.md)
AA circle/ellipse/triangle/ring (SDF coverage, ink = exact
area), SDF UI corners + smoothstep elevation, smooth blit
scaling (box-average/bilinear, centre-aligned), HSL rounding,
grid/space-between remainder (no dead strip), frame cost
102→27 ms/frame host (text-height fast path, joining-table
range gate, isqrt guess). check_closure49_c 52/52.
Merge: mobile_ui_test grid 114/122→115/123 and check48c
progress-pill corner updated (true-circle pixel, was staircase).

## D Runtime/Android (docs/closure49-d.md)
Input-queue UAF race, multi-touch pointer policy, MOVE
coalescing, frame-pacing dirty/blocked retry, sensor refresh
off main thread + foreground gate, NaN sensor guard, JNI
NULL races, backup fsync, SAF I/O off main thread, allocator
size-wrap + negative string_from clean OOM, AArch64 spawn
8 MiB stack, stale-yevc gate covers bridge templates.
check_closure49_d 0 failures, host logic 105/105.

## Merge fixes
- x86-64 pthread spawn 8 MiB stack (src/codegen.rs), matching
  AArch64/bridge.
- Spawned-task clone stack 1 MiB → 8 MiB in both syscall
  runtimes: recursion 50000 in a spawned task SIGSEGV'd while
  main thread was fine; now prints 50000, exit 0.
- cargo fmt on mobile_tools.rs (49-d).

## Verification merged (sequential)
check_closure49_{a,b,c,d} 0 failures, check_closure48_c OK,
mobile_ui_test 323/323, cargo fmt clean, clippy --all-targets
-D warnings clean, cargo test --release 153/153, fresh yevc
rebuilt before checks. Phone proof of new rendering/input
paths pending Ibrahim's next app build; host evidence only.
