# Closure batch 53 track A — language/compiler quality

Audit of the checker (place mutation), lexer/formatter
(comments, postfix parentheses) and lint against
differential probes (plain vs `--opt`, mutation forms,
comment forms, formatter round-trip). Every candidate
was reproduced against the base compiler (6293eb3)
before fixing. Additions only; no new std units; no
push, no app.

## Defects found and fixed

1. **Mutating a temporary value was accepted and
   silently lost** (checker). `make().x = 9`,
   `make_list()[0] = 9`, `[1, 2].push(3)`,
   `P { x: 1 }.x = 9`, `make().xs.push(3)`, compound
   forms, tuple-element assignment, closure-call and
   match-expression places all compiled and did nothing
   observable — the same lost-mutation shape closure52-a
   closed for consts and computed properties, one root
   further out: a place with no variable root fell
   through `check_mutable_base` silently. Assignment and
   the Unit-returning list mutators
   (push/insert/resize/clear) on a provably temporary
   place now draw E104 (`cannot push on a temporary
   value; the change would be lost — bind it to a var
   first`). Not rejected: places rooted in a variable,
   places whose field/index chain crosses a class
   (classes are reference values, so `holder.get().x = 9`
   and `holder.wrap().c.x = 7` mutate the shared object
   and still print the new value), `if`/`match` places
   that can yield a real place, `&mut self` methods and
   `pop`/`remove` on a temporary (observable through
   the return value), and anything whose chain type
   cannot be guessed (overloaded class-returning calls,
   type parameters, `dyn`, handle types) — the rule only
   fires where the loss is provable. All 141 examples
   still check.
2. **Block comments did not nest** (lexer, formatter,
   LSP). Commenting out a region containing a block
   comment ended at the inner `*/` and then failed on
   the trailing `*/`. The lexer, the f-string hole
   scanner, every formatter comment scanner (comment
   collector, wrap passes, source-range scans) and the
   LSP comment scanners now count nesting, so
   `/* outer /* inner */ still comment */` is one
   comment and survives `yevc fmt` idempotently instead
   of being truncated into an unterminated comment.
   An unterminated nested comment still draws E001.
3. **`yevc lint` missed dead code and ignored errors**
   (lint). An unreachable match arm (after a catch-all,
   a duplicate literal/variant, or a literal inside an
   earlier integer range), a pure expression statement
   (`a == 2;`, `a + 1;`) and a discarded `Result` from a
   same-file function all reported "ok: no warnings".
   All three now warn, in function, impl and class
   method bodies. Guarded arms cover nothing for later
   arms, trap-capable operations (index/div/mod/shift)
   are not called effect-free, a name with a
   non-`Result` overload is not guessed, and a handled
   `Result` stays quiet.
4. **The formatter dropped postfix parentheses**
   (formatter). `(if c { a } else { b }).x = 9`
   formatted to code that no longer parsed, and
   `(|v| v + 1)(41)` formatted to `|v| v + 1(41)`,
   calling the lambda body instead of the lambda.
   Block-like and lambda expressions in postfix
   position (field/index/call/`?` receiver) now keep
   their parentheses, and an assignment's effective
   start is its place's start, so formatting a
   multi-line place no longer invents a blank line on
   the second format.

## Audited, not defects / kept semantics

- Unsuffixed literals are `Int`/`Float` with no literal
  type inference (GRAMMAR.ebnf): `var x: Int8 = -1`
  needs `-1i8`, exactly like `1` needs `1i8`. Negative
  `Int::MIN`, suffixed `UInt64`/`Int128`/`UInt128`
  maxima, and out-of-range suffixes already behave.
- Closure captures are copies (a captured `n` mutated
  after closure creation is not seen inside; loop
  captures are per-iteration); `pop`/`remove` out of
  bounds return `None`; trait completeness, duplicate
  impls, generic bounds, overload ambiguity, named/
  default/variadic argument errors, move/borrow rules
  (partial moves, branch moves, closure move-out,
  spawn/async borrow escape) and match exhaustiveness
  already diagnose correctly.
- Differential fuzzing: 60 generated control-flow/list
  programs and the earlier arithmetic forms matched
  plain vs `--opt` exactly; argument evaluation order,
  short-circuiting, compound-index evaluation-once,
  defer order and range bounds are already correct.
- Self-host parity: the self-host compiler does not yet
  reject temporary mutation, nest block comments, warn
  on the new lints, or keep postfix parentheses;
  declared remainder, not hidden.

## Verification

- `scripts/check_closure53_a.py`: structural checks
  plus a behavioural probe (nested comments incl. an
  f-string hole, class-crossing and `if`-place
  mutation, temporary `&mut` method/`pop`/`remove`,
  lambda-call and match/if postfix forms) built and run
  in plain and `--opt` modes with identical exact
  output, YIR/x86-64/AArch64 emission in both modes,
  formatter round-trip (nested comment kept, idempotent,
  formatted form runs identically), 15 diagnostic cases
  each asserted exactly once, and the lint probe
  (exactly 1 discarded-`Result`, 2 pure-statement and
  3 unreachable-arm warnings). 59 checks, PASS
  (AArch64 emission checked, not executed on AArch64
  hardware).
- All 141 examples still pass `yevc check`.
- Regression: `check_closure52_a.py`,
  `check_closure51_a.py`, `check_closure50_a.py` PASS,
  and the formatter corpus sweep
  `check_closure21_a.py` 93/93 (idempotence and comment
  preservation over examples/, std/ and selfhost/).
- `cargo fmt --check` clean; `cargo clippy --release
  --all-targets -D warnings` clean; `cargo test
  --release` 154 passed, 0 failed. Fresh
  `cargo build --release` yevc used throughout
  (stale-yevc gate).
