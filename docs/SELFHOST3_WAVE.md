# Self-host wave 3: contracts and eager generators (2026-12-25)

Track 4 of deepen wave 3. Depth over breadth: one slice
finished properly against completion criteria declared up
front, instead of several features sketched.

## Completion criteria (declared before implementation)

1. **Contracts** (`requires` / `ensures` / `old()` / `result`)
   and **eager generators** (`generator fn`, `yield`,
   `yield from`) work in all three self-hosted tools with
   Stage-0 semantics: same accepted programs, same output,
   same exit codes, and byte-identical contract-violation
   panic messages (including the declared-at position rule:
   the clause's top-level operator, else the call paren, else
   the expression head). `ensures` runs on every exit path,
   including `?` propagation and generator early return.
2. **Lazy generators, actors, cooperative cancellation**
   (`CancelToken` and friends) are understood by the
   self-hosted parser (documented S-expression forms) and
   checker (accept/reject parity with Stage 0 on the tested
   surface: handler shape, tell/ask typing, spawn/state,
   Generator move semantics, reserved names, cancellation
   builtin signatures). The self-hosted compiler rejects them
   with a clear subset error: their execution needs the
   thread-backed runtime, which the compiler subset does not
   have yet. A clear rejection, not a stub.
3. Differential tests against Stage 0 for valid, invalid and
   subset-rejected programs; an outside-developer example
   (`examples/contracts_generators.yev`) through all tools;
   the byte-identical fixed point re-verified, with the
   generation-2 compiler compiling a contracts/generator
   program.

## Result

`tests/selfhost3/test_selfhost3.py` (run by
`scripts/check_selfhost3.py`): **213/213 checks passed**
(~30 s), including parser forms and 12 grammar rejections,
checker 13 valid + 21 invalid differential programs,
compiler 21 valid programs byte-identical in stdout/stderr/
exit code, 11 rejected by both, 7 explicit subset
rejections, selfhost-source parse/check regression, and the
fixed point: self compiler compiles `compiler.yev`, the
result compiles the same source to byte-identical assembly
(**1,212,923 bytes**).

Classification: **complete by the criteria above.** Named
remaining gaps (not part of this slice): executing lazy
generators/actors/cancellation/async in the self compiler
(thread runtime), async/await/defer/select/guard in the
self parser/checker, and the pre-existing compiler subset
exclusions (Float, closures, user generics, impl/trait/
class methods, tuples, imports, spawn/channels, TCP, type
aliases, composite equality) — see `selfhost/README.md`.

One enabling fix: the bump-allocator arena grew from
256 MiB to 1 GiB (virtual mmap, only touched pages resident)
in the Stage-0 syscall runtime and in the self compiler's
generated runtime. Checking or compiling the selfhost
sources themselves (~260 KB after this wave) exceeded
256 MiB of cumulative allocations and OOMed; the old tools
OOM on the new sources too, so this is input-size scaling,
not a regression in the new code. `at_word` in all three
tools also became allocation-free byte comparison, since it
now runs on every statement (yield check).
