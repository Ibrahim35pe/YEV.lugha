# Closure batch 56 track A — language/compiler quality

Audit of local functions against the guide ("Local named
functions are hoisted and can recurse"), plus differential
probes (plain vs `--opt`) over numeric types, checker
soundness, class/trait rules, traps, and formatter
round-trip. Every candidate was reproduced against the
base compiler (1fe6223) before fixing. Additions only; no
new std units; no push, no app.

## Defects found and fixed

1. **Local functions were not hoisted** (parser). Only
   self-recursion worked: a sibling calling an earlier
   local (`fn f …; fn g { return f(x); }`) was
   `unknown function f`, mutual recursion was impossible,
   a forward reference in the block was unknown, a nested
   local could not call an enclosing local, and a sibling
   call to a name that also exists at top level silently
   resolved to the top-level function (1001 instead of 2).
   The cause was the renaming mechanism: each declaration
   renamed only its own body and the statements after it,
   so hoisted sibling bodies — already lifted out of the
   block — were never renamed. Declarations are now
   registered in a per-block frame; uses before and after
   a declaration are renamed through the visible frame
   chain (an inner local shadows an enclosing one, and any
   local shadows a top-level function throughout its
   block), and bodies are renamed at the end of the parse
   when every frame is complete. Generic, named/default,
   variadic/spread, async, contract-carrying and
   trait-default/method/actor-handler locals all resolve
   through the same path; the named-argument candidate
   moves under the mangled name so it neither resolves
   nor is shadowed by a same-named top-level function.
2. **Local overloads silently collapsed** (parser/
   checker). Each overload got a distinct mangled name
   and the last declaration won every call (`f(1)` after
   `fn f(Int)` and `fn f(String)` demanded a String); a
   duplicate signature silently replaced the first.
   Overloads in one block now share the mangled name, so
   they resolve by parameter types exactly like top-level
   overloads and a duplicate is diagnosed — under the
   written name (`duplicate overload of f`), never the
   mangled form.
3. **Modifiers were parse errors on locals** (parser/
   formatter). `pure fn`, `inline fn`, `tailrec fn`,
   `generator fn` and `lazy generator fn` inside a block
   failed with `expected ; or }, found fn`; only plain
   `fn`/`async fn` were recognised. They are recognised
   now, and the formatter round-trips them. `static`
   stays an error with its existing diagnostic.
4. **A binding shadowing a local function broke the
   program** (parser). A match, `for`, for-each,
   let-pattern or let-tuple binding named like the local
   had its uses renamed to the mangled function name and
   failed with `unknown name $local$1$f`. The rename
   walker now respects every binding form (pattern,
   loop, select, let-chain), loop invariants/variants,
   and spread/named/safe-nav/coalesce/pipeline/interp
   expressions, and preserves the use-site span.
5. **Contract companions collided** (parser/diagnostics).
   Two same-named contract-carrying locals in different
   blocks shared the synthetic `$contract$f` inner and
   failed with a duplicate-overload diagnostic leaking
   the internal name. Companions (contract inner, lazy
   producer) are named after the mangled local, and
   `fn_display_name` decodes `$local$…` forms.

## Audited, not defects / kept semantics

- Numeric types including `Int128`/`UInt128`/`Float16`
  (arithmetic, printing at the extremes, division/
  remainder signs, shifts, comparisons, conversions and
  their overflow traps, checked/wrapping/saturating
  forms, `MIN % -1` trapping like `MIN / -1`, derive,
  const, generics, closures, f-strings) match plain and
  `--opt` exactly; narrow-type overflow, shift, index
  and conversion traps are identical in both modes.
- Checker soundness: trait-impl signature/self/extra/
  missing/duplicate rules, struct/enum/tuple literal
  checks, assignment/argument/return/match-arm/if-branch
  type checks, `main` signature, abstract/final/private/
  protected class rules, pure enforcement (including
  through `&mut Self`), operator-overload result types
  (an `eq` returning `Int` is typed `Int` and rejected
  in Bool positions), closure/generic/where-clause
  checks, and condition/operand Bool checks all diagnose
  correctly.
- Defer on break/continue/return, match forms (string,
  char, Bool exhaustiveness, tuple, guards), overload
  exact-vs-subtype preference, short-circuit side
  effects, recursive types through `List`, spawn capture,
  and literal forms/ranges behave correctly.
- Formatter: 35 constructs (labels, while-let, at-binding,
  type alias, turbofish, where clause, contracts, actor,
  macro, derive, class, dyn, `?`, comments, variadic,
  named/default, extension, if-let, …) round-trip
  idempotently and run identically.
- Declared remainders: annotations on a local function
  (`@must_use fn` in a block) are still a parse error;
  self-host parity for local-function hoisting, overloads
  and modifiers. (`docs/NUMERIC_TYPES.md` still says
  Int128/Float16 do not exist; they do and were audited
  above — the doc text was left for its owning track.)

## Verification

- `scripts/check_closure56_a.py`: structural checks plus
  a behavioural probe (forward reference, top-level
  shadowing, mutual recursion, overloads direct and from
  a sibling, pure/generic/named-default/variadic-spread/
  generator siblings, nested local calling a
  later-declared enclosing local, same-named contract
  locals in two blocks, match/for/let-tuple shadowing)
  built and run in plain and `--opt` modes with identical
  exact output, YIR/x86-64/AArch64 emission in both
  modes, formatter round-trip (modifiers kept, idempotent,
  formatted form runs identically), lint with no mangled
  names, a cross-file mutual-recursion local pair in both
  modes, and 4 diagnostic cases asserted exactly once
  with no internal name leaking. 28 checks, PASS (AArch64 emission
  checked, not executed on AArch64 hardware).
- All 143 examples still pass `yevc check` (including
  the new `examples/closure56_a.yev`); regression
  scripts for closure55-a/54-a/53-a PASS and the
  formatter corpus sweep `check_closure21_a.py` 93/93.
- `cargo fmt --check` clean; `cargo clippy --release
  --all-targets -- -D warnings` clean; `cargo test
  --release` 157 passed, 0 failed. Fresh
  `cargo build --release` yevc used throughout
  (stale-yevc gate).
