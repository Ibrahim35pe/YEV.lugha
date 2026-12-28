# Closure batch 62 track A — language/compiler quality

Audit of the closure61-a UTF-8 slice trap's fallout
(the named prefix-slice remainder), with every defect
reproduced against the base compiler (bd1079d) before
fixing. Additions only; no new std units; no push, no
app. Priority item from track C included first.

## Defects found and fixed

1. **Identity/empty slice of a binary string trapped**
   (runtime, all three). The closure61-a boundary check
   looked at the byte *at* each bound, so bound 0 counted
   as "inside a character" whenever the first byte was a
   UTF-8 continuation byte (128..191):
   `byte_string(150).slice(0, 1)` and `.slice(0, 0)`
   trapped. That broke `tests/mobile/mobile_ui_test.yev`
   and `check_closure48_c` at render/ppm on the base:
   `mui_save_ppm` copies pixel-row chunks with
   `mui_copy = s.slice(0, s.len())` (std/mobile_ui.yev),
   and a chunk whose first red byte was 128..191 died
   with "string slice is not on a UTF-8 character
   boundary" (the same identity-copy pattern is in
   `gfx_join_pieces`, std/gfx.yev, and all over std).
   Bound 0 — and an end bound of 0 — is always a
   boundary; interior bounds inside a multi-byte
   character still trap exactly as before, and
   character-boundary slices keep their byte meaning.
   No std change was needed: the exact std sites were
   `mui_copy` and `gfx_join_pieces`, both correct code
   once the runtime check is sound.
2. **Debugger snapshot trapped on Arabic locals**
   (src/debugger.rs injected helpers). `esc` copied
   `s.slice(i, i + 1)` byte by byte, `parse_int`/
   `parse_float` sliced single bytes, and `is_set`
   prefix-sliced the host reply — so pausing in a
   function with an Arabic `String`/`List<String>` local
   killed the debugged program with the slice trap.
   The helpers now use `byte_at`/`byte_string` and the
   `starts_with` builtin; `set_rest`'s slice is only
   evaluated inside the `is_set` branch, where its bound
   sits just past `set\t<name>\t`, a real boundary even
   for an Arabic name.
3. **Self-hosted compiler trapped on Arabic programs**
   (selfhost/lexer|parser|checker|compiler.yev). The
   prefix/suffix helpers (`starts_with`, `ends_with`,
   `text_starts_with`, `lt_dyn_ends`), the lexer's
   fixed-width symbol scans (`src.slice(start, start+3)`
   — on `let s="سلام";` the three bytes `="س` cut inside
   س), the search/replace/type-text fixed-width
   comparisons, and ~117 single-byte `slice(i, i + 1)`
   copies all trapped whenever a multi-byte character
   sat near the bound: the self-host parser and checker
   died on `println("سلام")`. Those sites now compare
   bytes via a new `bytes_at_eq` helper or copy one byte
   with `byte_string(x.byte_at(i))` (identical bytes to
   the pre-trap slice). Token/range slices whose bounds
   sit on ASCII separators or token boundaries are
   unchanged, as are ASCII-only truncations
   (`slice(0, 32)` of a hex digest).

## Audited, not defects

- Compiler-generated code (derive, contracts, macros)
  contains no `.slice(` at all; the only other embedded
  YEV slice site in src/ is the Android template's
  `yev_template_escape` (src/mobile_tools.rs) — track
  D's file, named here for merge: it byte-slices the app
  name, so an Arabic display name would trap the same
  way.
- Runtime `starts_with`/`ends_with`/`contains`/`trim`/
  `upper`/`lower`/`repeat` are byte operations and do
  not manufacture invalid UTF-8; `byte_string` is the
  documented raw-byte constructor.
- Lexer/parser/checker/fmt/LSP on Arabic identifiers,
  strings, comments and emoji (columns are char-based,
  LSP positions UTF-16), integer/shift/division traps,
  float formatting, list/string method edges, formatter
  idempotence over all 148 examples — behaved as
  documented (differential probes plain vs `--opt`).

## Limits / remainders

- std/* prefix-slice sites beyond the identity copies
  (e.g. `s.slice(0, prefix.len()) == prefix` in std
  units) remain the other tracks' audit; they can still
  trap when the compared text starts with a multi-byte
  character and the prefix length cuts inside it.
- Self-host parity: the self-host generated runtime
  still has no slice boundary trap of its own, and the
  closure57–61 parity list (nested patterns, method
  values, debug escaping, …) is unchanged. What changed
  here is that the self-host tools themselves no longer
  trap on Arabic source under the Stage 0 runtime.
- `String.upper`/`lower`/`trim` stay ASCII-only and
  float `to_string` stays `%g`-style, as before.

## Verification

- `scripts/check_closure62_a.py`: structural checks
  plus a probe (binary identity/empty slice, boundary
  slices) built and run plain and `--opt` with identical
  exact output, YIR and x86-64/AArch64 emission,
  formatter round-trip, 4 interior-bound trap cases, a
  debugger session snapshotting Arabic locals, the
  self-host lexer/parser/checker on an Arabic program,
  and the mobile UI suite (323 checks, render/ppm).
  Example: `examples/closure62_a.yev`.
- Self-host compiler built by Stage 0 compiles an
  Arabic program to assembly that assembles and runs
  with the expected Arabic output; fixed-point result
  is recorded in the batch report.
- `cargo fmt`, clippy and relevant existing closure
  checks are recorded in the batch report.
