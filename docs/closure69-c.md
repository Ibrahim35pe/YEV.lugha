# Closure batch 69, track C — Arabic-safe char API

Base `448c7b1` (batch 68), branch `closure69-c`, worktree
`~/workspace/yev-wt69c`. Additions only: no existing
signature or semantics changed, no new std unit (still
118), Studio/editor untouched, nothing pushed, no app
sent, no phone proof claimed.

## Audit of the base

Measured on the base before the change:

- `String.len()` is **bytes**: `"سلام".len()` is 8, not 4.
  `byte_at` and `slice` are byte-based; `slice(0, 1)` on
  سلام traps (exit 101, "string slice is not on a UTF-8
  character boundary", closure61/62). `for b in s`
  iterates **bytes** (8 iterations, `Int` elements).
  `s[0]` is `error[E102]: cannot index String`. There was
  no `char_count`/`char_at` at all (`E101`).
- `std/text.yev` already had codepoint helpers
  (`text_codepoint_count`, `text_codepoints`,
  `text_slice_codepoints` with Python-style negative
  indices, `text_reverse_codepoints`, `text_codepoint_at`
  returning `Option<Int>`) and strict UAX #29 graphemes
  (`graphemes`, `grapheme_count`, `text_grapheme_at`,
  `text_slice_graphemes` clamp-only, `text_reverse_graphemes`)
  over the Unicode 15.1 tables in `text_unicode.yev`.
  Gaps: no `Char`-typed API (no first/last char, no
  `List<Char>` iteration), no lam-alef unit (لا is 2
  graphemes under UAX #29, 1 cluster in the gfx text
  engine), inconsistent slice index rules, and slicing
  invalid UTF-8 at a char offset could trap in the
  runtime byte slice (the middle byte of a surrogate
  encoding is a char boundary to the decoder but a
  continuation byte to `String.slice`).
- Core `Char` already had UCD classification/conversion
  (`is_alphabetic`, `to_uppercase`, `code_point`, …).

## Design: three named units

| unit | count | index | slice | iteration |
|---|---|---|---|---|
| byte | `len()` / `byte_len()` | `byte_at(i)` traps OOB | `slice` / `byte_slice` trap inside a character | `for b in s` (bytes, kept) |
| char (codepoint) | `char_count()` | `char_at(i) -> Option<Char>` | `slice_chars(a, b)` never traps | `for c in s.chars()` |
| cluster | `text_cluster_count(&s)` | `text_cluster_at(&s, i) -> Option<String>` | `text_slice_clusters(&s, a, b)` never traps | `for c in text_clusters(&s)` |

- **Byte** APIs keep their exact meaning; `byte_len` /
  `byte_slice` are explicit aliases so new code can say
  the unit. `len` is not renamed (compatibility).
- **Char** is one Unicode codepoint: combining marks
  (shadda, harakat) are their own chars. Core methods
  (Stage 0 + self-host parity): `byte_len`, `byte_slice`,
  `char_count`, `char_at`, `first_char`, `last_char`,
  `chars() -> List<Char>`, `slice_chars`, `is_valid_utf8`.
  They are builtin methods (cannot be redefined in
  `impl String`, like `len`), usable as bound values
  (`let f = s.char_count;`) and inside `pure fn`.
- **Cluster** is one user-perceived character for cursor
  movement, backspace, truncation and reversal: base +
  combining marks, lam-alef, emoji ZWJ sequence, flag
  pair, Indic virama conjunct. Implemented in
  `std/text.yev` as the UAX #29 grapheme boundaries with
  one Arabic addition — a boundary between lam (plus any
  transparent marks or ZWJ) and an alef variant
  (ا آ أ إ) is removed, mirroring `gfx_text_cluster_end`
  in `std/gfx.yev` without importing the graphics engine
  into text. `grapheme` remains the strict UAX #29 unit
  for interchange; the only difference is lam-alef
  (سلام: 4 chars, 4 graphemes, 3 clusters).
- Indexing rules are the same at every level: `*_at(i)`
  returns `Option`, negative `i` is `None` (like
  `List.get`); `slice_*(a, b)` never traps, negative
  indices count from the end and both ends clamp
  (Python-style, like the existing
  `text_slice_codepoints`; the older
  `text_slice_graphemes` keeps its clamp-only rule).
  `first_*`/`last_*` return `Option`, `None` on `""`.

`std/text.yev` additions (all `closure69-c` marked):
`text_char_count`, `text_is_valid_utf8`, `text_chars`,
`text_char_at`, `text_first_char`, `text_last_char`,
`text_slice_chars`, `text_reverse_chars`,
`text_char_offsets`, `text_cluster_boundaries`,
`text_clusters`, `text_cluster_count`,
`text_cluster_at`, `text_first_cluster`,
`text_last_cluster`, `text_slice_clusters`,
`text_reverse_clusters`, `text_byte_offset_of_cluster`,
`text_cluster_index_of_byte`, `text_first_grapheme`,
`text_last_grapheme`, plus internal
`text_safe_byte_slice`.

## Invalid UTF-8

Defined, identical in core, self-host and std: each
invalid byte is one char whose codepoint is the byte
value (the existing `text_decode_codepoint` rule:
stray continuations, overlong forms, UTF-16 surrogates,
values above U+10FFFF and truncated sequences all decode
byte by byte). Counting, indexing, slicing and reversal
never trap; slicing/reversal preserve the original bytes
exactly (a byte-slice bound that would land on a
continuation byte is built byte by byte instead —
`text_safe_byte_slice` in std, the same path in the core
lowering and the self-host runtime). `chars()` exposes
the byte value as a `Char`, which re-encodes as two
UTF-8 bytes, so joining chars does not round-trip
invalid input; `is_valid_utf8()` / `text_is_valid_utf8`
distinguishes the cases. The existing
`text_slice_codepoints`, `text_reverse_codepoints`,
grapheme segmentation and `text_slice_graphemes` now go
through the safe slice, so they no longer trap on
invalid interior offsets either.

## Implementation

- Stage 0 checker (`src/checker.rs`): method return
  types, `check_method_ex` arms, bound-method-value
  signatures, cannot-redefine list, `pure fn` allowance.
- Stage 0 lowering (`src/yir.rs`): inline over the
  existing byte runtime calls (`string_char_method` +
  a decoder mirroring `text_decode_codepoint`), so
  x86-64 and AArch64 share one semantics and no new
  runtime symbol or assembly was needed. Valid strings
  slice in one runtime slice; invalid strings build
  byte by byte.
- Self-host parity: `selfhost/checker.yev` (method
  types, bound values, cannot-redefine, `lt_infer`),
  `selfhost/compiler.yev` (dispatch, bound signatures,
  `is_builtin_method`, `lt_infer`, and a
  `yev_str_char_op` runtime helper in the embedded
  assembly, modes for count/valid/at/chars/slice),
  `selfhost/parser.yev` (`lt_infer` copy, kept identical
  across the three tools).

## Verification

- `scripts/check_closure69_c.py` — **closure69-c OK**
  (0 failures): markers, 118 std units, probe values
  (سلام bytes/chars/clusters/graphemes, first/last,
  char_at OOB/negative, slice by char/cluster with
  negative indices, reverse by cluster vs char,
  bound methods, `pure fn`, iteration, shadda,
  lam-alef all alef variants and marks between lam and
  alef, mixed Arabic/English/digits, emoji ZWJ, flag,
  combining Latin, Indic conjunct, empty, byte APIs
  unchanged, `for b in s` still bytes, invalid UTF-8
  incl. surrogate/overlong slicing), example
  build/run/fmt-idempotent, self-hosted
  parser/checker/compiler build, dual-compiler parity
  probe with identical stdout, and negative probes
  (redefine `char_count` E101, arity/type E102,
  `s[0]` E102) rejected by Stage 0, self-host checker
  and self-host compiler.
- `examples/closure69_c.yev` prints the unit table for
  سلام and بّ.
- Regressions: `check_closure68_c.py`,
  `check_closure61_a.py`, `check_closure62_a.py`,
  `check_closure65_d.py` — 0 failures each.
  `cargo fmt --check` clean,
  `cargo clippy --release --all-targets -- -D warnings`
  clean, `cargo test --release` 167 passed.

## Honest remainders

- Cluster segmentation inherits the UAX #29 tables'
  limits (see closure68-c for the gfx subset notes);
  the lam-alef merge covers ا آ أ إ with transparent
  marks/ZWJ between, matching gfx shaping — alef wasla
  (ٱ) and tatweel between lam and alef do not merge,
  as in gfx.
- `for b in s` still iterates bytes and `len()` is
  still bytes (compatibility); the named alternatives
  are the fix, not a silent semantic change.
- LSP completion/hover (`src/lsp.rs`) and the debugger
  were not touched (editor-adjacent, per track rules),
  so completion does not yet list the new methods.
- Host-only verification; no phone proof. AArch64
  shares the YIR lowering but was not executed here.
