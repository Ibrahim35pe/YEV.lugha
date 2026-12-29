# Closure69-a — raw string literals

## Gap

Verified on the base (`448c7b1`): `r"a\nb"` did not parse
(E002). The only string forms were plain `"..."` (escapes
`\" \\ \n \t \r \0 \u{...}`, one line), interpolated
`f"...{expr}..."` (`{{`/`}}` for literal braces, same
escapes), and char/byte literals (`'a'`, `b'a'`). There was
no multiline string and no way to write a Windows path or a
regex without doubling every backslash.

## Design

Rust-style hash-delimited raw strings, consistent with the
existing `f"..."` / `b'a'` prefix-literal convention:

- `r"..."` — every character is literal: no escape
  processing (`\n` is backslash + `n`, `\u{41}` is six
  characters), no interpolation (`{x}` is text).
- `r#"..."#`, `r##"..."##`, any hash count — the content
  may contain `"` (and `"#` with two hashes, and so on).
  The literal ends at the first `"` followed by the
  opening number of `#`s; a further `#` is a separate
  invalid character.
- Newlines are allowed as written (this is also YEV's
  multiline string form). A CRLF pair inside the literal
  normalizes to one LF, so the value does not depend on
  the file's line endings; a lone CR is kept.
- Type is plain `String`. The literal is usable everywhere
  a string literal is: expression, match/let pattern,
  `const`, default argument, annotation argument, import
  path, struct field value, list element, call argument.
- The `r` must touch the delimiter. `r` alone, `read`,
  `for` stay identifiers/keywords; `r "..."` is still an
  identifier followed by a string (an error, as before).
- **No raw interpolated form.** `rf"..."`, `fr"..."` and
  `f#"..."#` are diagnosed E001 with guidance (use
  `f"..."` with escapes, or `r"..." + to_string(x)`),
  instead of the old bare parse error. A raw literal
  *inside* an f-string hole is fine: `f"{r#"}"#}"`.
  There is likewise no byte-string form (`br"..."`);
  `b'a'` remains the only byte literal.

Diagnostics (E001, span at the opening `r`):
unterminated/mismatched delimiters name the expected
closing delimiter (``unterminated raw string literal:
expected closing `"#` ``); `r#` not followed by `"` explains
the delimiter shape; a stray `#` says it only appears in
raw delimiters.

## Implementation

Additions only; the value lowers to the existing string
token in every tool, so parser, checker (plain `String`),
codegen (x86-64/AArch64/YIR), const evaluation and pattern
matching needed no change:

- Stage 0 `src/lexer.rs`: raw branch before identifiers,
  `raw_string_hashes`/`raw_string_end` helpers (shared with
  the formatter), rf/fr/f# diagnostics, f-string hole
  scanner skips raw literals whole, stray-`#` hint, unit
  tests.
- Formatter `src/fmt.rs`: one `skip_string_literal` helper
  (plain / f-string with hole awareness / raw) replaces
  the per-scanner string skipping in line wrapping,
  trailing-comment detection and lambda/angle/operator/dot
  wrapping; cross-line state tracks block comments *and*
  multiline raw literals, and lines starting or ending
  inside a raw literal are emitted verbatim (never wrapped
  or reindented, so the value cannot change). The comment
  extractor skips raw content (comment markers inside are
  text) with line tracking. Expression literals keep their
  raw form exactly as written (source checked character
  for character against the decoded value); pattern
  literals keep it via token alignment. Annotation
  arguments and import paths canonicalize to the escaped
  plain form — same value, documented here.
- Self-hosted `selfhost/parser.yev`, `checker.yev`,
  `compiler.yev`: `lex_raw_string` producing the existing
  `K_STRING` decoded token, same rf/fr/f#/delimiter
  diagnostics, raw-aware f-string hole scans
  (`scan_fstring_end`, compiler `skip_fstring`), checker
  `skip_block`, compiler `skip_balanced`/`skip_to_semi`
  (which also learned to skip f-strings whole, so a raw
  literal containing `}` inside a hole no longer ends
  the enclosing block early),
  byte-scan `let_starts_pattern`, and the triplicated meta
  layer (`meta_needs_expand` does not trigger on raw
  content, `meta_tokenize` copies a raw literal as one
  kind-2 token verbatim, `meta_scan_fstring`/`mt_fstring`
  skip raw literals in holes, `meta_unescape_string`
  decodes raw annotation/import arguments verbatim with
  CRLF normalization).
- Standalone `selfhost/lexer.yev`: raw literal is one
  `string:` token printed exactly as written, same
  diagnostics, raw-aware f-string hole scan.
- Docs: `docs/GRAMMAR.ebnf` (`raw_string_lit`),
  `docs/guide/02-values-and-types.md` (raw strings with a
  runnable example), `examples/closure69_a.yev`.

Not touched, per track boundaries: Studio/editor
(including `src/lsp.rs` — see remainders), `std/`,
`runtime/`, `android/`, MUI/engine files.

## Verification

`scripts/check_closure69_a.py` (stale-yevc gate, sequential):
example builds plain and `--opt`, emit-yir/asm/aarch64,
formatter preservation + idempotence + unchanged output,
long-line/multiline raw formatter round-trip, self-hosted
parser/checker/compiler/lexer build, dual-compiler parity
probes with identical stdout (basic backslashes/Windows
path/regex/trailing backslash, hash-delimited quotes,
multiline Arabic with comment-like content, raw literals
in f-string holes, const/default/struct/list/pattern/
equality positions, macro/meta-triggering content,
contract clauses), CRLF normalization in both compilers,
raw import path + raw annotation argument, and nine
negatives rejected by Stage 0 (E001 with the expected
message), self-hosted parser, checker, compiler and
standalone lexer.

Results: `PASS closure69-a (0 failure(s))` — 53 checks.
Also: fresh release `yevc` build (`CARGO_BUILD_JOBS=2`),
`cargo fmt` clean, `cargo clippy --release --all-targets`
clean, and `cargo test --release --bin yevc -- lexer::
fmt::` 34 passed (including the new lexer and formatter
raw-string tests). The guide example above was run and
prints exactly its documented output.

## Remainders

- No raw interpolated strings (`rf"..."`): deliberate,
  diagnosed; revisit only if a real need appears.
- LSP (`src/lsp.rs`, editor-owned this batch): semantic
  token length and completion-in-string scanning do not
  know raw literals yet, so highlighting/completion inside
  a raw literal may be off. Compilation, checking and
  formatting are unaffected.
- Formatter: annotation arguments and import paths written
  raw canonicalize to the escaped plain form (same value);
  a long line that starts or ends inside a multiline raw
  literal is not wrapped.
- Hash count is unbounded; a pathological literal with
  thousands of hashes and many quote+hash runs scans
  quadratically in the hash count, as in Rust.
