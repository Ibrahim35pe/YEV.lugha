# Closure batch 17, track E — language/compiler parity + counter audit

Base `7d03e19` (118 std units), branch `closure17-e`. No new
std units. Blocked tracks untouched: yev.net runtime
(UTS #46/DNSSEC in the resolver), yev.device/media.
Additions only: every program that compiled before compiles
with the same meaning (the new forms were all E102 before,
and the AArch64/libc entry changes only remove a crash/kill
path); no existing test expectation was changed.

## Method

Probed the built `yevc` at base for checker/codegen/runtime
parity gaps instead of trusting the coverage matrix (several
rows are stale in the pessimistic direction — Int128/
UInt128/Float16, `Array<T,N>`, record/union, pipeline,
method overloading and most of operator overloading already
work). Three real, closable gaps were found and closed:
the operator-overloading set was incomplete, and AArch64
lacked two x86-64 runtime behaviours.

## Closed here

1. **Operator overloading completed (chapter 8).** Binary
   `& | ^ << >>` now call `bitand`/`bitor`/`bitxor`/`shl`/
   `shr` and unary `~` calls `bitnot`, joining the existing
   add/sub/mul/div/rem/eq/ne/lt/le/gt/ge/neg/not and index
   `get`. One shared table (`checker::operator_method_name`)
   feeds checker and YIR so they cannot drift. Builtin
   numeric/String operands are unaffected.
2. **Compound assignment through the operator method**
   (including the previously unlexable `&= |= ^= <<= >>=`).
   `place op= v` is `place = place.method(v)` with the
   place evaluated once (name, field, computed-property and
   user-index places). The method must take `self: &Self`
   and return the place type — a by-value receiver would
   consume, and a `&mut Self` receiver could alias, the old
   value the store then drops — otherwise E102 with the
   guidance to write the binary form out (which keeps
   working with any receiver form). No method: E102 naming
   the method to define. `@deprecated` on the method is
   honoured.
3. **Index assignment through `set`.** `g[i] = v` is
   `g.set(i, v)`, base and index evaluated once, mirroring
   index reads through `get`; index/value types are the
   method's, so String keys work. `set` must take
   `self: &mut Self` and return Unit (E102 otherwise).
   Compound index assignment additionally needs `get`
   returning the value type `set` takes. Generic owners
   substitute type parameters (`method_sig_for`, the same
   substitution `property_sig` applies); class owners get
   virtual dispatch through the same `method_call_temp`
   path property places use.
4. **AArch64 call-depth guard.** Every AArch64 function now
   calls `yev_rt_depth_enter` in its prologue (after params
   are stored) and `yev_rt_depth_exit` at every return,
   with the same global counter, 60000 limit and clean
   exit-101 message as both x86-64 runtimes. The helpers
   clobber only x9–x12, preserving argument registers
   x0–x7/d0–d7 and return registers x0/d0; the die path
   branches, never returns. Before this, deep recursion on
   AArch64 ran into the raw stack with no diagnostic.
5. **SIGPIPE ignored at every entry.** AArch64 entry and
   the x86-64 libc entry now call `yev_rt_ignore_sigpipe`
   (raw `rt_sigaction`, SIG_IGN) before GC init, like the
   x86-64 syscall `_start` already did. Writes to a closed
   pipe/socket fail with EPIPE, which the write helpers
   report, instead of killing the process. Verified on
   x86-64 for both entries (reader closes early; process
   does not die by signal 13); AArch64 assemble-verified.

Runtime symbol parity: every `yev_rt_*` referenced by name
from the checker/YIR/codegens is now defined in both the
x86-64 (libc ∪ syscall) and AArch64 runtimes; the only
remaining x86-only definitions are internal helpers
(`memcpy`/`send_checked`/`write_all`/`write_checked`) whose
AArch64 equivalents call libc directly or use internal
names, and nothing references them by name. Checked in the
check script.

Named remainders inside these items: operator dispatch
through `dyn Trait` or a generic type-parameter bound;
overload choice among several same-name operator methods
for compound/index forms uses the method-table entry (the
binary form's lookup), not argument-type overload
resolution; the self-host compiler does not yet implement
bitwise/shift/bitnot operator methods, compound assignment
through operator methods, index `set`, or the depth guard
in its emitted code (see Self-host parity).

## Counter audit (exact, by name)

Re-audited against the tree at `7d03e19` + this track
(118 std units, unchanged; check script asserts the count
and the file-backed names below). **Nothing is promoted**:
operator completion and runtime parity do not close any
component below — chapter 8 stays partial (dyn/bound
operator dispatch and a full-document audit remain), the
Compiler engine still lacks the document's optimisation
set/modes, and the Runtime engine still lacks
Embedded/WASM/Plugin environments and dynamic modules.

**(1) Complete in full here = 5, exactly:**
`yev.collections` (20.3), `yev.time` (20.5),
`yev.data`/`yev.json` (20.8), `yev.localization` (20.16),
`yev.text` (20.2).

**(2) Logic complete and tested here, only platform
adapter / device proof deferred = 30, by name:**
1. `yev.math` 20.4, 2. `yev.core` 20.1, 3. camera,
4. location, 5. haptics, 6. secure_storage, 7. files_share,
8. maps, 9. contacts_calendar, 10. video, 11. sensors,
12. `yev.io` 20.6, 13. State, 14. Animation, 15. `yev.ui`
20.12, 16. `yev.graphics` 20.13, 17. UI engine, 18. Layout,
19. Rendering, 20. Input, 21. `yev.log`/`yev.test` 20.15,
22. `yev.storage`/`yev.db` 20.11, 23. `yev.security`/
`yev.crypto` 20.9, 24. `yev.concurrent` 20.10 (+ ch.13
Task), 25. Navigation, 26. Resource, 27. Accessibility,
28. Observability, 29. docs/examples, 30. Android
(GATT queue, hot-reload transport, IME/exact-alarm/AAB
decisions, BLE AD; adapter + phone proof only).

**Chapters complete in the documents' full sense: 0/31**
(documentary 2/29/30 done; chapter 13 complete except
device proof; every other technical chapter partial).
Std units: **118**. No stage 1–13 fully closed yet.
Phone/device proof remains last, by Ibrahim's ordering;
AArch64 evidence here is assemble-only (clang), not
device-run, and is not counted as device proof.

## Self-host parity

Not touched, deliberately: the self-host meta preprocessor
is copied into `selfhost/parser.yev`, `checker.yev` and
`compiler.yev` (~120k lines total), and changing it
requires a fixed-point rebuild. Parity gaps named plainly,
cumulative: the self-host compiler does not yet implement
variadic macros, macro export across imports,
`@deprecated` on types/fields/variants (closure16-e), nor
this track's bitwise/shift/bitnot operator methods,
compound assignment through operator methods, index `set`
assignment, or the call-depth guard/SIGPIPE entry in its
emitted code. Existing differential/fixed-point evidence
is unaffected because no self-host source changed. Stage 0
differential evidence for the new forms is in
`scripts/check_closure17_e.py` (operator form vs explicit
method form print identical output; compound/index results
compared against hand-computed values; index evaluated
exactly once).

## Verification

`scripts/check_closure17_e.py` (sequential; builds and runs
programs, error cases, SIGPIPE on both x86-64 entries,
AArch64 asm contents + clang assemble, runtime symbol
parity, counter names/count, std regression), plus
`cargo test` and `cargo fmt --check`. Results recorded in
the commit message / report.
