# Closure batch 23 track A — stage 9 formatter/LSP tails

Base `6084a04` (closure batch 22 merged), branch
`closure23-a`, worktree `~/workspace/yev-wt23a`.
Additions only, **no new std units** (118); local commit,
no push. Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media` — untouched.
Phone/device proof last, as ordered.

Evidence: `scripts/check_closure23_a.py` — **84/84**
(exact-placement assertions, idempotence, comment
multiset, run-the-formatted-output, LSP range formatting
+ `FormattingOptions` + CRLF over the real protocol, a
corpus sweep over `examples/` + `std/` + `selfhost/` —
**218 files, 0 refused**, every file idempotent with its
comment multiset preserved — an outside `fmt -w` /
`--check` / run trial, and the committed example).
`examples/closure23_a.yev` is the formatted form of a
program using the placements below; it runs with the
same output before and after formatting (`7 30 6 0`).
`cargo test --release` **140 passed** (3 new tests:
trait-use/`where`-bound placement, pattern trailing
comma + keyword-to-name, LSP formatting options/CRLF),
`cargo fmt --check` clean, clippy clean in the touched
files (6 pre-existing warnings elsewhere unchanged).
Regressions: `scripts/check_closure21_a.py` **93/93**;
`scripts/check_closure22_a.py` **74/74** with its one
superseded remainder assertion updated to the exact
placement closed here (`Sized<Int /* impl-arg */>`;
as committed it asserts the old after-the-trait
placement and fails on that needle only).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track closes
the named formatter/LSP remainders inside stage 9; it
does not by itself close stage 9 (packages and the
device/external items are other tracks' work), and no
library is reclassified upward.

## Remaining count, before and after

Before this batch the formatter/LSP surface had the 3
remainders named in `docs/closure22-a.md`, and an audit
(comment-insertion fuzz over 243 token boundaries of a
representative program, plus crafted probes of trait
uses, headers and the LSP protocol) found 11 more
closable-here groups — **14 groups in total**:

1. Pattern alignment fell back to after-the-pattern
   placement when the alignment needed an untrusted
   operation (e.g. a dropped trailing comma).
2. A comment inside a generic implemented trait's
   arguments printed after the trait (or in the body).
3. A comment inside a `where` bound's trait name was
   not claimed into the canonicalized bound.
4. Trait-use argument rendering was corrupt for nested
   arguments: `Sized<Box<Int>>` → `Sized<Box, Int>`,
   `Sized<Result<Int, String>>` → a Rust `Debug` dump
   that no longer parsed, tuple/fn arguments likewise,
   `&mut` lost its `mut`.
5. Trait-use comments in other positions relocated:
   inline bounds, function/abstract `where` bounds,
   `impl` headers, `dyn` trait uses, an implements
   lead comment after a comma.
6. Type-parameter-list interior comments collected
   before the closing `>` instead of their exact slot.
7. Written header parts were dropped: a trait
   type-parameter bound (`trait Conv<T: Named>` →
   `trait Conv<T>`), generic `extension`/`companion`/
   inherent-`impl` type parameters.
8. An enum variant's leading comment was
   non-idempotent (moved on every format).
9. Keyword-to-name comments relocated (`struct /* c */
   Point`, `fn /* c */ name`, `let /* c */ p`,
   `import /* c */ "path"`, `get /* c */ total`, …).
10. Operator-before comments moved after the operator
    (`w /* c */ + h` → `w + /* c */ h`).
11. Struct-literal header/field-lead comments moved
    (`Point /* c */ {…}`, `{x: 1, /* c */ y: 2}`).
12. After-`else` / after-`=>` comments moved inside
    the following block.
13. LSP `FormattingOptions` beyond tabSize/insertSpaces
    were ignored (`trimTrailingWhitespace`,
    `insertFinalNewline`, `trimFinalNewlines`).
14. LSP formatting rewrote CRLF documents to LF, and
    range formatting could not edit a final-newline-only
    difference.

After this batch: **2 named remainders**, both adjacent
placements rather than relocations or corruption:

- A comment before a pipeline operator
  (`x /* c */ |> f()`) prints before the desugared call
  (`/* c */ f(x)`); the operator itself does not survive
  canonicalization, so there is no exact slot.
- A comment between a modifier and its declaration
  keyword (`abstract /* c */ class Shape`,
  `abstract /* c */ fn area…`) prints adjacent to the
  declaration (before the name, or as its leading
  comment), not in the exact modifier slot.

Declared canonicalizations (not counted, as in
closure22): `interface` → `trait`, `record` → `struct`
with `@derive`, `union` → `enum`, interpolated strings,
`fn f() async`, `defer expr;`, `where` bounds moving
into the type-parameter list (a comment right after
`where` keeps its established after-header placement),
`?T` → `Option<T>`, pipeline desugaring, and one
unbreakable long element (literal/comment) staying over
100 columns rather than being split.

## What changed

- **Total alignment.** The closure22 pattern alignment
  is now a total token alignment (`align_tokens`):
  exact match, same-literal-class substitution,
  identifier/`:`/`,` deletion and punctuation insertion
  are cheapest; any other deletion/insertion/substitution
  is allowed at higher cost, so a comment always maps to
  its nearest rendered slot and never falls back to
  after the whole construct. A greedy aligner covers
  constructs too large for the quadratic table. The
  same alignment now serves trait uses, type-parameter
  lists, `where` segments, `impl`/`extension`/
  `companion` headers, `dyn` trait uses and imports.
- **Trait uses in display form.** A source-preserving
  (formatter) parse stores a trait use as written
  (`Converter<List<Int>>`) instead of the lossy
  `$`-encoding; a normal parse is unchanged, so checker
  identity is untouched. Nested generic, tuple, fn,
  `Result`, `&mut` and `?T` arguments render exactly,
  and comments inside them stay inside — in
  `implements` lists, inline and `where` bounds
  (class, function, abstract method), `impl` headers
  and `dyn` types. `where` segments are lifted out of
  the comment queue and aligned into the
  type-parameter list they canonicalize into, in
  parameter order regardless of clause order.
- **Headers preserved.** Trait type-parameter bounds
  and generic `extension`/`companion`/inherent-`impl`
  parameter lists survive formatting (preserving parse
  only; the body is still parsed under the base name).
- **Exact slots elsewhere.** Keyword-to-name,
  operator-before, struct-literal header/field-lead,
  after-`else`/`=>`, import-interior and `get`/`set`
  name comments keep their place; the enum payload
  comment boundary is the variant's own span end, so a
  variant's leading comment is stable.
- **LSP options and CRLF.** `trimTrailingWhitespace`
  trims each line; `insertFinalNewline: false` does not
  add a final newline the source lacks;
  `trimFinalNewlines: false` keeps the source's extra
  final newlines, `true` collapses them. Document,
  range, on-type and code-action formatting preserve a
  CRLF document's newline convention, and range
  formatting reaching EOF edits a final-newline-only
  difference (without double-deleting blank lines the
  line diff already removes). The stale module doc
  (call/type hierarchy "not implemented") is corrected;
  they are implemented, the debugger is not.
