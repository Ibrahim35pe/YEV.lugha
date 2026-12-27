# Closure batch 21 track A — stage 9 only (formatter)

Base `e815c2f` (closure batch 20 merged), branch
`closure21-a`, worktree `~/workspace/yev-wt21a`.
Additions only, **no new std units**; local commit, no
push. Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media` — untouched.
Phone/device proof last, as ordered.

Evidence: `scripts/check_closure21_a.py` — **93/93**
(exact-placement assertions, idempotence, comment
multiset, run-the-formatted-output, a corpus sweep over
`examples/` + `std/` + `selfhost/` — **208 files, 0
refused**, every file idempotent with its comment
multiset preserved — an outside `fmt -w` / `--check` /
run trial, and the committed example).
`examples/closure21_a.yev` is the formatted form of a
program using every placement below; it runs with the
same output before and after formatting.
`cargo test --release` **131 passed** (4 new formatter
tests; 3 older tests updated from the old relocated
placement to the exact placement they now assert).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track closes
the named formatter remainders inside stage 9; it does
not by itself close stage 9 (packages and the rest of
the stage are other tracks' work), and no library is
reclassified upward on this evidence.

## Comment inside a pattern — exact placement

Patterns still carry no spans in the AST, so placement
is reconstructed from the source: the rendered
pattern's token sequence is matched against the source
tokens (match arm from the arm span, let/let-tuple from
just after `let`/`var`, if-let/while-let from the
segment's new `let` span in `LetChainSeg::Pattern`),
and each comment between source tokens is re-inserted
between the same rendered tokens:

- `Circle(/* r */ r)`, `Rect(w /* w */, h)`,
  `Point { x: /* px */ px, y: py }`,
  `let (a /* a */, b) = pair;`,
  `1 /* one */ | 2`, `4 /* lo */ ..=9`,
  `m /* at */ @ 10..=20`, `if let Some(/* v */ v) = o`,
  `let Some(w /* w */) = o else { ... }` — all exact,
  line comments included (the pattern continues on the
  next line, as with intra-expression comments).
- When the token sequences differ — a canonicalization
  such as struct shorthand `x: x` → `x`, or a
  re-escaped string literal — nothing is claimed by the
  token match and the comment keeps the closure16
  placement after the whole pattern. It is never lost
  and never moves into the arm body or scrutinee.

## Comment after the last sub-expression

A comment after the last element of a construct, before
its closing punctuation, stays there instead of
relocating to trailing position after the `;` or inside
the following block (`take_tail_comment`, claimed only
when nothing but the comment sits between the last
element and the punctuation, so a comment inside the
next construct is never stolen):

- statements/items: `let total = 1 + 2 /* sum */;`,
  unary/call/index/coalesce tails, `return 0 /* r */;`,
  assignment target `counter /* c */ = call;`,
  const/macro/import `;` tails, block tail expressions;
- headers: `if cond /* c */ {`, `while cond /* c */ {`,
  for/foreach/if-let/while-let headers, loop and
  contract clause keywords, `} /* c */ else {`,
  `match total /* c */ {`, guard tail before `=>`,
  arm body tail before the comma, select arm
  header/body tails, `guard cond /* c */ else {`,
  `defer /* c */ {`, fn signature `-> Int /* c */ {`
  and abstract `-> Int /* c */;`, `fn f() /* c */ -> Int`
  (before the arrow, not after it).

## Comment inside a type

The parser now records each type's last token as its
span end (including the split `>>` of nested generics),
so type tails claim exactly:

- `List<Int /* last */>`, `Result<Int /* ok */, String
  /* err */>`, `(Int, String /* last */)`,
  `Map<String, List<Int /* nested */>>`,
  `Array<Int /* elem */, /* len */ 3>`,
  `fn(Int /* arg */) -> Int`, `fn(Int) /* c */ -> Int`,
  `& /* c */ Int`, `dyn /* c */ Trait`,
  `T /* c */ :: Out`, `T:: /* c */ Out`;
- after the type: `let x: Int /* c */ = 1;`, const,
  type alias, struct/class/actor fields, trait
  associated types and methods, enum payloads.

## Comment after a lambda closing pipe

Every body form keeps it: `|x| -> Int /* c */ x + 1`,
`|x| /* c */ -> Int { ... }`,
`|x| -> Int /* c */ { ... }`, `|x| /* c */ { ... }`,
`|| /* c */ 42`, async and argument-position lambdas.
It used to relocate after the arrow or inside the
block in the block/return forms.

## Long-expression wrapping beyond bracket wrapping

Wrapping now breaks, in order: bracket/brace/angle
lists with top-level commas, top-level operator chains
(then operators inside one bracket level, for dot-chain
continuations), dot chains, lambda parameter lists.
Still-long resulting lines (a long head or tail) wrap
recursively, depth-bounded.

- Brace lists: struct literals and patterns, import
  names — `Config {` one field per line. A brace
  holding a top-level `;` is a block, never wrapped.
- Generic angle lists: `Map<String, List<...>>` in
  signatures and aliases (the `<` must touch the type
  name, so spaced comparisons never break).
- Dot chains: `builder.add(1000).add(2000)...` breaks
  before `.add`, packed greedily; `?.` breaks before
  the `?`; ranges, spreads and floats never break.
- Lambda parameters: `let handler = |` one parameter
  per line, closing pipe starting the body line;
  or-patterns never break here (lambda position and
  parameter shape are both checked).
- A trailing line comment is detached, the code
  wrapped, and the comment re-attached to the last
  line, so a commented long line wraps like an
  uncommented one.
- A long block comment is never wrapped, and lines
  inside one are untouched. Wrapping comment text
  previously corrupted it (`compute(alpha, beta, ...)`
  inside a comment was split across lines) — fixed,
  with the corpus sweep as proof.
- Wrapping recursion is depth-bounded: a pathological
  line in `std/toml.yev` re-wrapped until the stack
  overflowed; it now formats in milliseconds,
  idempotently. A dot-wrapped statement also no longer
  invents a blank line before itself on the second
  format (effective statement start).

Regression: `scripts/check_deepen9_fmt.py` 379 checks,
2 failures, both timing nondeterminism under parallel
load, not output changes — `closure12_stage4` printed
its two MQTT broker-ready lines in swapped order, and
`gfx_demo` timed out on the formatted run. All crafted
edge cases and the outside trial pass.

## Remainders, honestly

- A comment inside a pattern whose rendered tokens
  differ from the source (struct shorthand, re-escaped
  literals) keeps the closure16 after-the-pattern
  placement, not the exact slot.
- A comment inside parentheses the AST drops
  (`let x = (1 + 2 /* c */);`) prints after the `;`:
  parentheses are not preserved as written.
- One unbreakable long element (a single long string
  literal, one long name, a comment-only line) stays
  over width; wrapping never splits a literal or a
  comment.
- Declared canonicalizations from earlier batches are
  unchanged (`interface` → `trait`, interpolated
  strings, `fn f() async`, `defer expr;`, …), and LSP
  range formatting remains unimplemented (pre-existing).
- Stage 9 as a whole is not claimed closed here: this
  track is the formatter only.
