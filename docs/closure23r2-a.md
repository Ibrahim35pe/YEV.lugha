# Closure batch 23 round 2 track A — stage 9 formatter/LSP tails

Base `43a194b` (batch 23 merged), branch
`closure23r2-a`, worktree `~/workspace/yev-wt23r2a`.
Additions only, **no new std units** (118); local commit,
no push. Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media` — untouched.
Phone/device proof last, as ordered.

Evidence: `scripts/check_closure23r2_a.py` — **125/125**
(exact-placement assertions, idempotence, comment
multiset, run-the-formatted-output, LSP document/range/
on-type/`source.formatAll` code-action formatting plus
CRLF and `FormattingOptions` regressions over the real
protocol, a corpus sweep over `examples/` + `std/` +
`selfhost/` — **223 files, 0 refused**, every file
idempotent with its comment multiset preserved — an
outside `fmt -w` / `--check` / run trial, and the
committed example). `examples/closure23r2_a.yev` is the
formatted form of a program using the placements below;
it runs with output `3 20 50 21 2 1`.
`cargo test --release` **143 passed** (2 new formatter
tests), `cargo fmt --check` clean, clippy clean in the
touched code (6 pre-existing bin warnings elsewhere
unchanged; test-target warnings are the pre-existing
items-after-test-module pattern).
Regressions: `scripts/check_closure23_a.py` **84/84**,
`scripts/check_closure21_a.py` **93/93**,
`scripts/check_closure22_a.py` **74/74** with its one
superseded remainder assertion updated to the exact
placement closed in closure23 (`Sized<Int /* impl-arg
*/>`; as committed it asserts the old after-the-trait
placement and fails on that needle only).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track closes
the named formatter/LSP remainders inside stage 9; it
does not by itself close stage 9, and no library is
reclassified upward.

## Remaining count, before and after

Before this round the formatter/LSP surface had the 2
remainders named in `docs/closure23-a.md`, and an audit
(comment-insertion fuzz over representative programs —
678 token boundaries in the final sweep — plus crafted
probes) found 12 more closable-here groups —
**14 groups in total**:

1. Pipeline-operator comment: `x /* c */ |> f()` printed
   before the desugared call (`/* c */ f(x)`).
2. Modifier-to-keyword comment: `abstract /* c */ class
   Shape`, `abstract /* c */ fn area…` printed adjacent
   to the declaration, not in the exact slot.
3. Annotation interiors relocated, and annotations on
   traits / type aliases were dropped entirely.
4. Keyword sequences relocated: `guard /* c */ let`,
   `if /* c */ let`, `while /* c */ let`, `&& /* c */
   let`, `outer: /* c */ while`, `break /* c */ outer`,
   `async /* c */ |x|`, `yield /* c */ from`, `type
   /* c */ Item`.
5. Property name slots relocated: `get total /* c */
   -> Int`, `set total /* c */ (v: Int)`.
6. Postfix slots relocated: `self /* c */.side`,
   `self. /* c */ side`, `xs /* c */[0]`, `f() /* c */?`,
   `a /* c */?.b`, `a?. /* c */ b`, `A /* c */::make`,
   generic-call head slots.
7. Head-to-bracket slots moved inside the brackets:
   `inc /* c */(1)`, `twice /* c */!(1)`, `twice!
   /* c */(1)`, `Circle /* c */(Int)`, `Option /* c */
   <Int>`.
8. A comment after a call's closing paren moved inside
   it: `println(1) /* c */;` → `println(1 /* c */);`.
9. Last-member-before-brace comments printed after the
   inserted comma; a comment after an arm comma moved
   before it.
10. After-type slots relocated: companion `static made:
    Int /* c */ = 0`, associated-type tails.
11. Macro-declaration parameter/arrow comments
    relocated before the body.
12. Grouped-expression lead comments escaped the
    parentheses in composite context (`(/* c */ 1 + 2)
    * 3`), and `let z /* c */ = (…)` moved after `=`.
13. Trailing comments after a guard-let else block and
    after a companion method were non-idempotent.
14. Select/invariant slots relocated (`select /* c */
    {`, arm bind/dot/paren/timeout/default, class
    `invariant /* c */ cond`), and a comment after a
    whole match/select was claimed inside it.

After this round: **0 named remainders** on the
formatter/LSP comment-placement surface audited here.
The final fuzz sweep's 13 strict-neighbor mismatches
are all declared canonicalizations below (inserted
trailing commas, modifier-order identity attachment,
a dropped guard-let `;`, a trailing comment after a
`;`), with no non-idempotent case.

Declared canonicalizations (not counted, as in
closure23): `interface` → `trait`, `record` → `struct`
with `@derive`, `union` → `enum`, interpolated strings,
`fn f() async`, `defer expr;`, `where` bounds moving
into the type-parameter list, `?T` → `Option<T>`, one
unbreakable long element staying over 100 columns,
modifier order (`inline pure` → `pure inline`, with a
comment following the modifier it was written after),
inserted trailing commas after a last member/arm (a
comment before the closing brace stays before the
comma), and dropped redundant semicolons after
guard-let. Pipeline desugaring is **no longer** a
formatter canonicalization: the pipeline prints as
written. A normal (non-formatter) parse still desugars
exactly as before.

## What changed

- **Pipeline preservation.** A formatter-only
  `ExprKind::Pipeline` node (the existing `Coalesce` /
  `SafeNav` precedent): the preserving parse validates
  the right-hand side structurally and keeps the
  operator, so comments before/after `|>` keep their
  exact slot in chains, grouped pipelines and lambda
  right-hand sides; long chains wrap at `|>`. Checker
  and YIR treat it as unreachable formatter-only; LSP
  walkers recurse into both sides and type inference
  returns none (the normal LSP parse desugars).
- **Modifier-head claiming.** Declaration heads
  (modifiers plus keyword, or modifiers plus a field
  name) are claimed as a unit against the source head
  tokens, mapping each comment to the rendered slot
  after the token it was written after — so modifier
  reordering keeps comment identity. Preserving-parse
  spans start at the first modifier so head comments
  are not stolen as leading lines. Covers class/fn/get/
  set/init/field/generator/async/trait/actor/companion/
  struct-special heads, annotation-to-declaration
  comments, and the keyword sequences above.
- **Annotations.** Interior comments align exactly
  (`@derive(/* c */ Clone, Eq /* c */)`, `@ /* c */
  derive(…)`); trait and type-alias annotations are
  stored in the preserving parse and printed (they were
  dropped).
- **Postfix and head slots.** Field/index/try/safe-nav/
  qualified/generic-call/macro-call/type heads claim
  their before/after-token comments by source position
  and code-between predicates; the close-comment claim
  now refuses a comment after the closing bracket, so
  after-call comments stay after the call.
- **Member/arm tails.** Last-member and last-arm
  comments before the closing brace stay before the
  inserted comma; a comment after a comma stays after
  it; a comment after a whole match/select stays
  outside it (own-close boundary, not the statement
  `;`).
- **Span ends.** Guard-let/let-pattern, companion
  method/static and struct special-field spans record
  their ends in the preserving parse, so trailing
  comments stay trailing and formatting is idempotent.
- **LSP.** No protocol change: document, range,
  on-type and `source.formatAll` formatting inherit the
  exact slots through the shared preserving parse and
  formatter, verified over the real protocol including
  CRLF documents.
