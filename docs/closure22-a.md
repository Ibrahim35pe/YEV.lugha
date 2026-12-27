# Closure batch 22 track A — stage 9 formatter/LSP tails

Base `8962177` (closure batch 21 merged), branch
`closure22-a`, worktree `~/workspace/yev-wt22a`.
Additions only, **no new std units** (118); local commit,
no push. Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media` — untouched.
Phone/device proof last, as ordered.

Evidence: `scripts/check_closure22_a.py` — **74/74**
(exact-placement assertions, idempotence, comment
multiset, run-the-formatted-output, LSP
`textDocument/rangeFormatting` over the real protocol, a
corpus sweep over `examples/` + `std/` + `selfhost/` —
**213 files, 0 refused**, every file idempotent with its
comment multiset preserved — an outside `fmt -w` /
`--check` / run trial, and the committed example).
`examples/closure22_a.yev` is the formatted form of a
program using the placements below; it runs with the
same output before and after formatting.
`cargo test --release` **136 passed** (4 new tests:
pattern canonicalization, dropped parentheses, class
header, range-formatting edits), `cargo fmt --check`
clean, clippy clean in the touched files (pre-existing
warnings elsewhere unchanged).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track closes
the named formatter/LSP remainders inside stage 9; it
does not by itself close stage 9 (packages P1–P4 and
the device/external items D1–D5 in
`docs/closure21-stage9-audit.md` are other tracks'
work), and no library is reclassified upward.

Closed here, against the batch-21 remainder list and
the stage-9 audit: the pattern-canonicalization slot,
the dropped-parenthesis comment, audit F5 (class
type-parameter claim with parent type arguments), and
the LSP range-formatting tails. Audit F6 (member
trailing attachment bounded by the next member) was
already closed in closure13 — the audit list was stale
on that item; it is verified here for struct fields,
enum variants, class/actor members and trait methods,
with no code change needed. That leaves the formatter
with no named closable-here remainder from batches
12–21; the stage-9 closable-here count drops from the
audit's post-batch-21 figure by F1–F6 (F1–F4 closed in
batch 21, F5 here, F6 already closed), leaving P1–P4.

## Pattern comment exact slot under canonicalization

The closure21 token match is now an alignment
(`align_pattern_tokens`): source pattern tokens (scanned
up to the `=>` / guard `if` / let `=` marker) are
aligned to the rendered tokens with trusted operations
only — exact match; substitution within one literal
class (string, char, number); deletion of an identifier
or `:`; insertion of punctuation. A comment's source
slot maps through the alignment to its rendered slot:

- Struct shorthand `x: x` → `x`: the field name and
  colon are deleted (deletion wins ties, so the binding
  is the surviving copy) — `Point { x: /* before */ x }`
  → `Point { /* before */ x }`, `Point { x /* mid */ : x }`
  → `Point { /* mid */ x }`, `Point { x: x /* after */ }`
  → `Point { x /* after */ }`, including `..` rest,
  let-patterns and guarded arms.
- Re-escaped / re-based literals: `"a\u{0009}b" /* tab */ | "z"`
  → `"a\tb" /* tab */ | "z"`, `0x10 /* hex */ | 1_000`
  → `16 /* hex */ | 1000`, `'\u{0061}' /* char */`
  → `'a' /* char */`.
- Inserted tuple comma: `let (only /* one */) = (7,);`
  → `let (only /* one */,)` (the comment stays before
  the inserted comma).

An alignment needing anything else is not trusted:
nothing is claimed by the alignment and the comment
keeps the closure16 after-the-pattern placement, never
lost and never moved into the arm body or scrutinee.

## Comment inside dropped parentheses prints in place

The source-preserving parser now records a grouped
expression's closing paren as its span end (a normal
parse is unchanged). When a comment sits inside the
dropped parentheses, the formatter re-prints the
parentheses around it instead of relocating the comment
after the `;` or before the following operator; without
such a comment the parentheses stay dropped, as before:

- `let total = (1 + 2 /* sum */);`,
  `let lead = (/* lead */ 10 + 20);`,
  `(10 + 20 /* tail */) * 2` (inside the precedence
  parens, not doubled), `add((3 /* arg */), 4)`,
  `(add(5, 6) /* call */)`, `(xs[1] /* index */) + 1`,
  `if (total > 0 /* cond */) {`, nested `((5 /* n */))`
  → `(5 /* n */)`, line comments included.
- A comment after a bracketed inner construct's own
  close (`(f(x) /* c */)`) is no longer pulled inside
  the brackets by the close-comment claim; it stays
  inside the re-printed parens. Comments inside the
  brackets (`(f(x /* c */))`) keep their exact place.

## Class header: F5 and the remaining header slots

The type-parameter comment claim is bounded by the
parent (or first implemented trait) instead of being
skipped when the parent takes type arguments, whose
closing `>` is now past the boundary:

- `class Derived<T /* tp */> /* after-tp */ extends
  /* before-parent */ Base /* before-args */<Int /* arg */>
  implements /* before-impl */ Named /* after-impl */ {`
  — every slot exact, in source order. The parent
  argument tail (`Base<Int /* arg */>`) previously
  relocated inside the class body.
- Implements list: `implements Named /* tail */,
  Sized<Int> /* arg */` (a comment inside a generic
  trait's arguments prints after that trait).
- `where` bounds canonicalize into the type-parameter
  list; a comment in the clause stays in the header:
  `class Box<T> where /* c */ T: Named` →
  `class Box<T: Named> /* c */ {`.

## LSP range formatting

`textDocument/rangeFormatting` was already implemented
(advertised, diff-based); the batch-21 note calling it
unimplemented was stale. Its tails are closed here,
reusing the formatter as before:

- A hunk with as many new lines as old (the common
  reindent/respace case) is split per line, so only
  selected lines are edited even when neighbouring
  lines in the same hunk would also change. A
  line-count-changing hunk that intersects the
  selection is still returned whole — it cannot be
  split safely.
- A selection ending at column 0 of a line no longer
  includes that line; a reversed range is normalized.
- Pure deletions remove the lines' newlines too (no
  blank line left behind, including at end of file);
  pure insertions carry their trailing newline,
  including an append at end of file without a final
  newline.
- The >4000-line fallback no longer slices the
  formatted text by the selected line numbers (wrong
  when the line count changes); it trims the common
  prefix/suffix and treats the middle as one hunk.
- `tabSize` / `insertSpaces` options, the
  already-formatted empty edit list, and the
  unparseable-document error are verified over the
  real protocol in the check script.

## Unbreakable long element: by design, declared

One unbreakable long element (a single long string
literal, one long name, a comment-only line) stays over
the 100-column width; wrapping never splits a literal
or a comment. This is the declared design from
closure21, verified here with a 120-character literal
(idempotent, comment multiset preserved, runs
identically) — not faked by splitting the literal.

## Remainders, honestly

- A pattern alignment needing an operation outside the
  trusted set (should a future canonicalization rename
  a binding or drop a non-shorthand token) falls back
  to the closure16 after-the-pattern placement.
- A comment inside a generic implemented trait's
  argument list prints after that trait
  (`Sized<Int> /* c */`), not inside the angle
  brackets; trait uses are stored name-encoded without
  argument spans.
- A comment inside a `where` bound's trait name
  (`where T: /* c */ Named`) is not claimed by the
  bound-shaped header claim and keeps its previous
  placement; the clause itself canonicalizes into the
  type-parameter list.
- Declared canonicalizations from earlier batches are
  unchanged (`interface` → `trait`, interpolated
  strings, `fn f() async`, `defer expr;`, …), and the
  unbreakable-long-element behaviour above is by
  design.
- Stage 9 as a whole is not claimed closed here: this
  track is the formatter/LSP only. Packages P1–P4 and
  device/external D1–D5 remain, per the audit.
