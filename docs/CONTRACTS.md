# YEV runtime contracts + property-based testing

العقود وقت التشغيل في YEV: شروط قبلية وبعدية، ثوابت فئات
وحلقات، متغير حلقة متناقص، وراثة عقود، ومستويات فحص لكل
بناء — مع محرك اختبار خصائص (توليد، تقليص، بذرة قابلة
لإعادة الإنتاج) في `std/proptest.yev`.

Runtime design-by-contract (specification chapter 12) in the
Eiffel/D tradition, plus a QuickCheck/Hypothesis-style
property-based testing engine in `std/proptest.yev`.
`scripts/check_contracts7.py` is the acceptance suite;
`examples/contracts_proptest.yev` is the outside-developer
walkthrough.

## Declared criteria

Contracts are **complete** against these criteria when every
item is checked by the acceptance suite; anything not listed
is a named gap below, not an implied feature.

1. `requires`/`ensures` on free functions, methods, eager
   generators, trait implementations, `async fn` (stage 7),
   actor handlers and `lazy generator fn` (closure batch
   12); `result` in `ensures`; `old(expr)` snapshots taken
   on entry.
2. Class `invariant` clauses checked on entry to and exit
   from exported (pub/protected) instance methods and
   properties, and on exit from associated constructors
   returning the class; private helpers are exempt (Eiffel
   rule). Invariants accumulate down the hierarchy.
3. Loop `invariant` clauses checked before the loop
   (while/loop), at each iteration start and end, and on
   `break`/`return` exits; one `variant` Int expression per
   loop, >= 0 and strictly decreasing each iteration.
4. Contract inheritance: an `override` or trait
   implementation inherits the ancestor contract —
   precondition weakened (ancestor OR own), postcondition
   strengthened (ancestor AND own). Abstract and trait
   methods may declare the contract implementations must
   honor.
5. Violation diagnostics name the clause kind and index,
   the owning declaration, and the declared location as
   `file:line:col`; the process panics (exit 101).
6. Checking levels per build, cumulative:
   `--contracts=off|pre|ensure|invariant|all` (or
   `YEV_CONTRACTS`), default `all`. A disabled clause is
   still parsed and type-checked, never evaluated.
7. Property engine: edge-biased generators (int, pair,
   bool, float, string, list, choice), shrinking to a
   locally minimal counterexample, seed reproducibility
   with replay of the exact failing input, `assume`
   filtering with give-up semantics, and testkit-suite
   integration.

## Syntax and semantics

```yev
class Account {
    balance: Int,
    invariant self.balance >= 0
    fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        requires amount <= self.balance
        ensures result == old(self.balance) - amount
    {
        self.balance = self.balance - amount;
        return self.balance;
    }
}

while i < n
    invariant sum == i * (i - 1) / 2
    variant n - i
{ ... }
```

- Clauses are Bool expressions. `requires` reads the
  parameters (and `self`); `ensures` also reads `result`
  and `old(expr)`, snapshotted after `requires` passes and
  before the body runs. `old(...)` anywhere else is E002.
  Clauses should be pure: a clause may be evaluated more
  than once (loop invariants at iteration start and end),
  and a disabled clause is not evaluated at all.
- Recursion, function values, named/default arguments and
  dynamic dispatch all go through the checking wrapper, so
  a contract cannot be bypassed by calling the body
  directly. The synthetic inner names contain `$` and
  cannot be written in source.
- Class invariant: `invariant expr` is a class member
  (a field named `invariant` stays a field). It is checked
  around exported instance methods/properties and after
  construction through an associated function returning
  the class. A subclass check chains to the parent check,
  so parent and subclass invariants both hold. Direct
  field writes from outside (pub fields) and trait-method
  mutations are caught at the next exported method entry,
  not at the write. Async methods, lazy generators and
  owning-receiver (`self: Self`) methods check the
  invariant on entry only — there is no exit point where
  `self` is still usable. `@derive`-generated methods are
  not invariant-checked.
- Loop invariant/variant clauses sit between the header
  and the body of `while`, `loop`, `for .. in a..b` and
  `for x in xs` (not `while let`). A `for` invariant is
  first checked at the first iteration start, since it may
  read the loop variable. `continue` is covered by the
  next iteration-start check. The variant is an Int
  expression; a Float variant is a type error.
- Contract inheritance is resolved at parse time, with
  parameter renaming by position. Since closure batch 10
  track E the ancestor may live in a plain-imported file:
  its clauses, class invariant and parent link are
  harvested before the importing file is parsed, so the
  override inherits across files and the parent invariant
  chains through subclass methods. Not harvested: `pkg:`
  imports, rich alias/names imports and cfg-gated imports
  (renamed declarations would reference unrenamed names),
  and an ancestor declared later in the same file still
  contributes no clauses.
- `async fn` contracts (stage 7): `requires` is checked
  when the async function is called, `ensures` after the
  awaited body completes, with `result` the awaited value.
- Actor handler contracts (closure batch 12): the wrapper
  runs on the actor thread, so `requires`/`ensures` see
  the state the handler sees, including `old(self.field)`;
  a violation panics naming the handler. The synthetic
  contract inner is not a message — no handle/`try_*`
  method exists for it. Tell and ask handlers, and generic
  actors, are covered.
- `lazy generator fn` contracts (closure batch 12):
  `requires` is checked in the caller, before the producer
  thread spawns; `ensures` is checked in the producer for
  every yielded element, with `result` bound to that
  element and `old(...)` snapshotted at producer entry. A
  violating element is never delivered. There is no final
  `ensures` check on exhaustion (no final `result`
  exists). A class `lazy generator fn` method keeps its
  eager-body form (a class `self` cannot cross to a
  producer thread) with the same per-element `ensures`.
  Checking levels apply to all of these as usual.
- There is no static prover: a contract that passes is
  one that was checked on the inputs that ran.
- Levels: `off` (nothing evaluated), `pre` (requires),
  `ensure` (+ ensures/old snapshots), `invariant`
  (+ class/loop invariants), `all` (+ loop variants;
  default, the historical behavior). The level is per
  build, set by `--contracts=<level>` before any `--`
  separator or by `YEV_CONTRACTS`; an unknown level is a
  usage error (exit 2). `yevc fmt` formats files with
  contract clauses as written (source-preserving parse;
  see docs/deepen9-fmt.md).
- The self-hosted compiler (`selfhost/`) implements
  requires/ensures/old for its subset; class/loop
  invariants, variants and contract inheritance are
  Stage-0 only for now.

## Property-based testing (`std/proptest.yev`)

```yev
import "../std/proptest.yev";
let cfg = prop_config_cases(42, 200);
let r = prop_for_all_int(&cfg, &"lt100", 0, 10000,
    |x: Int| -> Bool { return x < 100; });
println(prop_result_report(&r));
// property lt100: FAIL counterexample=100 original=9999
//   seed=42 case=1 cases_run=2 discarded=0 shrink_steps=14
//   replay: prop_replay_int(42, 1, 0, 10000)
prop_assert(&mut suite, &r);   // into a testkit suite
```

- Runners: `prop_for_all_int`, `prop_for_all_int_filtered`
  (assume/discards), `prop_for_all_pair_int`,
  `prop_for_all_list_int`, `prop_for_all_string`,
  `prop_for_all_float`, `prop_for_all_bool`. Generators
  (`prop_gen_*`) are edge-biased: range edges first
  (lo, hi-1, 0, 1, -1, ...), then the seeded sequence
  (testkit's reproducible LCG).
- Shrinking: integers binary-search toward the simplest
  value in range (0 when in range), so a threshold bug
  shrinks to the exact boundary; lists/strings remove
  chunks then simplify elements/characters; pairs shrink
  component-wise; floats bisect. The result is locally
  minimal, not a proven global minimum for non-monotonic
  predicates. `prop_shrink_int`/`prop_shrink_list_int`/
  `prop_shrink_string` are public.
- Reproducibility: the report carries seed + case index;
  `prop_replay_int`/`prop_replay_list_int`/
  `prop_replay_string` regenerate the exact original
  failing input. Pair/float/bool failures replay by
  re-running with the same seed.
- Honesty: a pass reports cases run and seed, never
  "proven". Zero cases, an empty range/alphabet, or too
  many discarded inputs give up — a failure, not a pass.
- Gaps: no stateful/model-based testing, no coverage
  guidance, no shrinking of structured records beyond
  list/string/pair, no test discovery in `yevc test`
  (properties are ordinary code recorded into a suite).

## Classification

- Runtime contracts: **complete against the criteria
  above**, partial against Eiffel/D in full
  (entry-only invariant for async/lazy/owning receivers,
  no static verification; contract inheritance does not
  harvest `pkg:`/alias/cfg-gated imports).
- Property engine: **complete against the criteria
  above**, partial against Hypothesis in full (no
  stateful testing, no database of past failures, no
  coverage-guided generation).
- Chapter 12 overall stays **partial**: no
  throws/try/catch exception system.
