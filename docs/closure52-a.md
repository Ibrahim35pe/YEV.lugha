# Closure batch 52 track A — language/compiler quality

Audit of the checker (const mutability, iteration
borrows, loop diagnostics) and parser (trailing
if-expressions) against differential probes (plain vs
`--opt`, mutation forms, iteration forms, block-value
forms). Every candidate was reproduced against the base
compiler (754d670) before fixing. Additions only; no new
std units; no push.

## Defects found and fixed

1. **Mutating a const aggregate was accepted and silently
   lost** (checker). `const XS: List<Int> = [1,2,3];
   XS.push(4); XS.len()` printed `3`, `XS[0] = 99; XS[0]`
   printed `1`, `Q.x = 2` on a const struct read back
   `1`, nested `Q.xs.push(3)` and `XN[0].push(9)` vanished,
   and `f(&mut XS)` mutated a fresh copy (`4` inside,
   `3` after). A const root is in no scope, so
   `check_mutable_base` and the `&mut` borrow check both
   returned silently where a `let` root draws E104. Both
   now draw E104 (`cannot push on const ...; copy it to
   a var first`) for push/pop/insert/remove, index and
   field assignment (plain and compound), nested places,
   and `&mut` borrows. Const reads and copying a const
   into a `var` are unchanged.
2. **Mutating a collection while iterating it compiled**
   (checker). `for x in xs { xs.push(x); }` looped
   forever (the lowering re-reads the live length) and
   `xs.remove(0)` in the body silently skipped elements;
   assigning, moving, index-assigning, field-rooted
   pushes (`for x in p.xs { p.xs.push(x); }`), string
   `+=` while iterating its bytes, and `f(&mut xs)` in
   the body were all accepted. Iteration now borrows the
   collection root for the body, so those draw E202
   (`cannot push on xs while it is borrowed by for loop
   over xs`), exactly like mutating under any other
   borrow. Reading the collection, mutating other
   collections, nested iteration over the same list,
   index loops (live length, caller's control), and
   generator iteration (consumed, not borrowed) are
   unchanged. No std/example code relied on mutating the
   iterated collection (searched; all 141 examples still
   check).
3. **A trailing `if .. { v } else { w }` was not the
   block's value, while a trailing `match` was** (parser).
   `fn f() -> Int { if c { 1 } else { 2 } }` drew
   "function f may finish without returning Int", an
   if-expression branch ending in an if-else drew
   "expected Unit, found Int", and trailing `if let` /
   `else if` chains failed the same way — despite the
   block parser's own comment promising "if-expression
   as tail". A plain if-expression also rejected
   `else if` outright (`expected {, found if`) and an
   `if let` expression allowed only one chain link.
   Value-producing trailing ifs (both branch blocks have
   a tail; `else if` chains recursively; `if let` via
   its match desugaring) now become the block tail, and
   `else if` chains of any depth parse in value position
   through one recursive helper. Statement ifs (branches
   ending in `;`/`return`, no `else`) and the
   formatter's preserve mode keep the statement form, so
   formatted output is unchanged and re-checks to the
   same value.
4. **A borrow conflict inside a loop body was printed
   twice, identically** (diagnostics). The two-pass loop
   check (while / for / for-each) kept the second pass's
   E201/E202 without deduplicating against the first
   pass, so e.g. pushing under a live borrow inside a
   `while` produced the same E202 line twice. Exact
   duplicates (span + code + message) are now dropped at
   all three sites; genuinely new second-pass errors
   (cross-iteration moves) still report.

## Audited, not defects / kept semantics

- `List::remove` out of bounds returns `None` — its
  `Option` return is the contract, unlike trapping
  `insert`/indexing.
- Closure captures are copies (`n` mutated inside a
  closure does not write back); documented capture
  semantics, and capture-move/borrow conflicts are
  already diagnosed.
- String iteration yields bytes and `slice` is
  byte-indexed (std scans bytes through it,
  closure51-a); float display is the short form
  (`0.1 + 0.2` prints `0.3`, `1.0/3.0` prints
  `0.333333`); `-0.0` prints `-0` and `1.0 / -0.0` is
  `-inf` in both modes.
- Numeric literal underscores are lax (`1__2` is 12,
  `1_` is 1, `0x_FF` is 255); leading zeros are decimal
  (`0123` is 123). Accepted spellings, not miscompiles.
- No bare block statement and no loop-as-value; both are
  clean parse errors, declared grammar shape.
- Differential arithmetic fuzzing (59 generated integer
  expressions × 3 input sets, plain vs `--opt` vs a
  Python model with truncating div/mod and overflow
  traps) matched exactly; width edges
  (checked/saturating/wrapping at i8/u8/i16/u64/i128),
  shifts, casts/conversions (overflow/NaN/inf/surrogate
  traps), defer order, generators, dyn dispatch, class
  override, operator/index overloads, and formatter
  round-trip over all 141 examples were already correct.
- Self-host parity: the self-host compiler does not yet
  reject const mutation or mutation while iterating,
  take a trailing if as block value, or deduplicate
  loop diagnostics; declared remainder, not hidden.

## Verification

- `scripts/check_closure52_a.py`: structural checks plus
  a behavioural probe (const reads + copy-to-var,
  iteration borrow with other-collection mutation,
  nested iteration, index-loop live length, trailing
  if/else-if/if-let values, deep `else if` chain,
  statement ifs) built and run in plain and `--opt`
  modes with identical exact output, YIR/x86-64/AArch64
  emission in both modes, formatter round-trip
  (idempotent, formatted form runs identically), and 16
  diagnostic cases (7 const-mutation forms, 8
  iterate-and-mutate forms, 1 pre-existing while-loop
  duplicate), each asserted to appear exactly once.
  52 checks, PASS (AArch64 emission checked, not
  executed on AArch64 hardware).
- All 141 examples still pass `yevc check`.
- Regression: `check_closure51_a.py` PASS,
  `check_closure50_a.py` PASS.
- `cargo fmt --check` clean; `cargo clippy --release`
  clean; `cargo test --release`: 154 passed, 0 failed.
  Fresh `cargo build --release` yevc used throughout
  (stale-yevc gate).
