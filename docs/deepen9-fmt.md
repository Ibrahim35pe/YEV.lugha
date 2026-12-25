# Deepening wave 9 — formatter completion

Track 3 of wave 9. Worktree `yev-w9-fmt`, based on head
`9198ca7`. No push; coordinator merges.

## What existed

- `yevc fmt` (and LSP formatting) printed the AST canonically,
  preserved comment *text*, and was idempotent over the corpus
  it accepted.
- It **refused** every file using a metaprogramming form the
  parser expands away (annotation/`@derive`, macro definition
  or invocation, reflection, named argument, default
  parameter, contract clause, loop invariant/variant, class
  invariant, actor declaration) — safely, but a file with one
  `@derive` could not be formatted at all.
- Probing found worse defects outside that refusal, where
  formatting *destroyed* source (`fmt -w` would write output
  that does not re-parse):
  - `generator fn` / `lazy generator fn` printed the rewritten
    body with synthetic `$yielded` / `$lazy$…` / `$ch` names.
  - `impl` methods with `pub`/`private`/`final`/`override`
    printed the synthetic `$meta$vis$…` constants as source
    and dropped the modifiers.
  - A computed property in an `impl` printed as
    `fn $get$name(…)`.
  - A plain `class` was rewritten to `struct` + `impl`.
- Comment positions were weak: a comment on the same line as
  an item, inside an expression, or inside an empty block
  migrated to the end of the file or the next statement;
  block-comment interior indentation was stripped; blank
  lines between statements were dropped.
- String escaping emitted raw control characters; tiny/huge
  float literals rendered as hundreds of decimal digits.

## Declared completion criteria

The bar is what a developer expects from `rustfmt`/`gofmt`
applied to every YEV source form, proven by
`scripts/check_deepen9_fmt.py`:

1. **No metaprogramming refusal.** Files using annotations
   (`@derive`, `@deprecated`, `@must_use`, `@allow`),
   macro definitions and invocations, reflection forms,
   named arguments, default parameters, `requires`/`ensures`
   (free fn, method, abstract method, trait method),
   loop `invariant`/`variant`, class `invariant`, and
   `actor` declarations format to canonical source that
   re-parses with the same meaning. The same holds for the
   previously destructive forms: `generator fn`,
   `lazy generator fn` (incl. `yield from`), plain and
   inheritance `class` (visibility as written, field
   defaults, abstract/final/override, properties),
   `impl` modifiers and properties, and `loop`.
2. **Comment preservation with positions.** Line, block and
   doc (`///`) comments keep their text (multiset equality
   over the corpus) and their attachment: standalone
   comments stay before the following construct at its
   indent, trailing same-line comments stay trailing,
   comments at the end of a block (or in an empty
   block/struct/enum/impl/trait/class/actor) stay inside
   it, and a blank line separating statements or a comment
   group is preserved (collapsed to one). A comment inside
   an expression or argument list moves to trailing
   position on the enclosing statement — the one declared
   relocation, since the printer does not break expressions
   across lines. Comment markers inside strings and
   interpolated strings are not comments.
3. **Arabic.** Arabic identifiers (including macro names),
   Arabic strings, char literals and comments format
   unchanged in content and the program runs identically.
4. **Idempotence.** `fmt(fmt(x)) == fmt(x)` byte for byte
   over the corpus: every `examples/*.yev`, `selfhost/*.yev`
   and `std/*.yev` file, every `tests/meta/valid/*.yev`
   file, plus crafted edge cases.
5. **Semantic preservation.** For every corpus file that
   builds and runs standalone, the formatted copy (placed
   beside the original so imports resolve) builds and
   produces identical stdout and exit code. Files that do
   not build standalone (library units, servers, missing
   imports) are counted and reported, not silently skipped;
   for them criteria 4 plus re-parse is the proof. Crafted
   edge programs additionally assert exact expected output.
6. **Outside trial.** A messy, unformatted program using
   several metaprogramming forms at once is formatted with
   `fmt -w`, `--check` then passes, and the program still
   runs with the same output — the exact workflow a
   developer adopting the formatter would run.
7. **No regression.** `cargo test` and the existing
   formatter-related checks pass; the one existing check
   that asserted the old refusal (`tests/tools_wave`) is
   updated to assert formatting instead.

## Architecture

The parser gains a **source-preserving mode**
(`Parser::preserve_source`, used only by `yevc fmt` and LSP
formatting). In that mode the desugarings that erase source
form are skipped and the written form is recorded in the
AST: annotations on declarations, parameter defaults,
contract clauses, generator kind, class invariants and
written visibility, loop clauses, `Item::Macro`,
`Item::Actor`, `ExprKind::MacroCall`, `ExprKind::NamedArg`,
`ExprKind::YieldFrom`. Normal parsing is unchanged, so
checking/codegen never see these nodes; exhaustive matches
elsewhere treat them as unreachable/ignored. Validation
that normal parsing performs (unknown annotation, bad
derive, duplicate macro, actor handler rules, …) still runs
in preserve mode, so `fmt` rejects the same invalid files
`build` rejects at parse time. Spans gain an end position
(`end_line`/`end_col`, zero when unknown) recorded for
items, statements, members and blocks, which is what lets
the printer attach trailing and end-of-block comments.

Declared canonicalizations (semantics-preserving, idempotent,
not source-form-preserving): `if let`/`while let`/let-else
chains print as the `match` they desugar to; interpolated
strings print as concatenation; `interface` prints as
`trait`; `fn f() async` prints as `async fn f()`;
`defer expr;` prints as `defer { expr; }`. No line wrapping:
a long expression stays on one line.

## Results

All seven criteria are met, proven by
`scripts/check_deepen9_fmt.py` (**273 checks, 0 failures**):

- **Corpus** (`examples/*.yev` 19 + `selfhost/*.yev` 4 +
  `std/*.yev` 80 + `tests/meta/valid/*.yev` 8 = **111
  files**): every file formats, idempotently, with its
  comment multiset preserved. **30 programs** (all examples,
  all selfhost units, 7 meta programs) build and run with
  identical stdout and exit code before/after formatting;
  the other **81** are library units with no entry point
  (80 std units + `lib_meta.yev`), counted as build-fail
  with idempotence + comment preservation as their proof.
  No timeouts, no nondeterministic outputs.
- **Whole repository** (the `tests/tools_wave` sweep, 578
  checks): 250 `.yev` files, 237 format idempotently with
  comments preserved, 13 are intentional invalid fixtures,
  **0 refused**; formatted-semantics corpus 38 programs
  run identically, including the contract/generator/actor
  examples that were previously refused.
- **Crafted edge cases** (19 programs): every form in
  criterion 1, comment positions, Arabic, each built and
  run before/after with exact expected stdout.
- **Outside trial**: a messy Arabic shop program using
  `@derive`, a macro, `@must_use`, defaults, named
  arguments, contracts and an actor: `fmt --check` fails,
  `fmt -w` formats it as written, `--check` passes, a
  second `-w` is a no-op, output unchanged.
- **Invalid metaprogramming** (unknown macro/annotation,
  bad derive, wrong named argument, duplicate macro,
  `@derive` on an extended class) is still rejected, and
  `fmt -w` leaves those files byte-identical — the
  preserving parse validates with a normal parse first.
- `cargo test` 73 passed (4 new formatter unit tests),
  `cargo fmt --check` and `cargo clippy` clean;
  `scripts/check_m7.py`, `tests/inheritance`,
  `tests/numeric` pass. `tests/tools_wave` was updated from
  asserting the old refusal to asserting formatting.

Defects fixed beyond the refusal itself: generator/lazy
generator, `impl` modifiers, `impl` properties and plain
classes no longer print synthetic `$…` names or rewritten
forms; same-line/intra-expression/end-of-block/empty-block
comments no longer migrate to the end of the file; several
trailing line comments on one construct no longer swallow
each other; block-comment interior indentation and blank
lines between statements are preserved; string escaping no
longer emits raw control characters; tiny/huge float
literals render in exponential form (`5e-324`).

Classification: **complete against the declared criteria.**
Remaining gaps, honestly: the declared canonicalizations
above (`if let`/`while let`/let-else → `match`,
interpolated strings → concatenation, `interface` →
`trait`, `fn f() async` → `async fn f()`, `defer expr;` →
block form); no line wrapping, so a long expression stays
on one line; a comment inside an expression or signature
relocates to trailing position on the enclosing statement
or the top of the body; several trailing line comments on
one construct keep the first trailing and group the rest
after a blank line. Range formatting in the LSP remains
unimplemented (pre-existing).
