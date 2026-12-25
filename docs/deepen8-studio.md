# Wave 8 Track 4 — Studio/IDE + LSP completion

Audit of `yevc lsp` and the YEV Studio web IDE against what a
developer expects from a language server / IDE (the
rust-analyzer + VS Code baseline), the gaps closed end to end,
and what remains honestly open. Verified by
`scripts/check_deepen8_studio.py` (real LSP JSON-RPC over stdio
plus real Studio HTTP), `cargo test` in both crates, and the
pre-existing `scripts/check_m9.py` / `tests/tools_wave/run_all.py`.

## Declared criteria

LSP: lifecycle handshake, incremental sync with versions, live
diagnostics on the buffer, hover, definition/declaration, type
definition, implementation, context-aware completion, signature
help, document + workspace symbols, references, rename with
prepare, document highlight, folding, document links, inlay
hints, code actions, formatting with editor options, semantic
tokens — all with UTF-16 positions (Arabic identifiers, emoji)
and useful behaviour while code is mid-typing (unparseable).

Studio: Arabic RTL editing with syntax highlighting, check /
format / build / test / run through the real `yevc`, structured
diagnostics you can click to jump, examples that actually run,
draft persistence, file open/download, and an API that a web
page the user visits cannot drive (CSRF) and that is not an
open code-execution endpoint when bound beyond loopback.

## Defects found by probing and fixed

1. **Definition of a short name landed inside the keyword**:
   `fn f(...)` resolved to character 0 (the `f` in `fn`) because
   declaration lookup was a line-prefix scan + `str::find`.
   Replaced by an AST declaration model.
2. **Rename/references touched shadowed locals**: renaming
   top-level `f` also renamed `return f + 1;` where `f` was a
   shadowing `let`. Occurrences are now scope-aware (parameters,
   let/var, loop, pattern and closure bindings shadow).
3. **Hover/definition were top-level-line-prefix only**: async
   fns, classes, locals, parameters, fields, variants, methods
   and imported names all returned null. All resolve now
   (receiver type from annotation/`self`, inheritance chain,
   direct imports into the declaring file, builtin signatures,
   doc comments, word range in hover).
4. **Sync was advertised as Full (`change: 1`)** although
   incremental edits were implemented, and stale/replayed
   `didChange` versions were applied blindly. Now `change: 2`,
   versions tracked, stale changes ignored, diagnostics carry
   the document version and underline the whole token without
   splitting surrogate pairs.
5. **Requests before `initialize` were served** and a second
   `initialize` was accepted. Now `-32002` before the handshake,
   pre-initialize notifications dropped, second initialize
   refused, oversized frames refused.
6. **Completion was context-blind**: the same ~100 keywords and
   builtins after `.`, inside strings/comments, with every
   declaration kinded as Function. Now member completion after
   `.` (fields/methods of the receiver type, builtin methods
   for String/List/Task/Channel/…), variants after `::`, import
   path completion, nothing in strings/comments, locals in scope
   first, correct CompletionItemKinds — including in
   unparseable mid-typing code via a token-based fallback model.
7. **Workspace symbols only saw open buffers.** Workspace
   folders/rootUri are now scanned on disk (bounded, skipping
   `target`/`.git`/hidden dirs); open buffers override disk.
8. **Imported-file diagnostic URIs were not percent-encoded**
   (spaces/Arabic names produced invalid URIs) and
   `file://localhost/...` paths decoded wrong. Both fixed;
   closing one document no longer clears another document's
   imported-file diagnostics.
9. **Studio CSRF (confirmed by probe)**: a cross-origin
   `text/plain` POST to `/api/run` executed code. The API now
   refuses cross-origin/`Sec-Fetch-Site: cross-site` requests
   (403) and non-JSON content types (415), and when a token is
   configured every `/api` call requires it (401 otherwise) —
   previously a token-protected registry bind still exposed
   unauthenticated code execution.
10. **Studio stdin deadlock**: stdin was written on the request
    thread before stdout was drained; a program filling its
    stdout pipe without reading stdin could deadlock until the
    timeout. Stdin is written on its own thread.
11. Word lookup clamped past end-of-line, so hover far right of
    a line could resolve to its last word. Positions in
    whitespace, past EOL, or inside a surrogate pair now
    resolve to nothing.

## Gaps closed (new capability)

LSP: signature help (innermost call, active parameter, also in
unparseable code), document highlight (read/write), folding
ranges (brace blocks + comment runs), document links for
imports, inlay hints (parameter names, inferred `let` types),
code actions (source.formatAll + unknown-name quick fix to the
closest known name), declaration/type-definition/implementation
providers, rename + references for locals and for members whose
name is unique in the file (ambiguous members and cross-file
renames are refused with a reason), formatting honours
`tabSize`/`insertSpaces`, semantic tokens gained comment and
parameter types plus contextual keywords and declaration
modifiers for locals/members, opt-in lint diagnostics
(`initializationOptions: {"lintDiagnostics": true}`, severity 2
from the real `yevc lint` rules; off by default so existing
clients see no new noise).

Studio: `POST /api/build` (build only, reports `binary_size`)
and `POST /api/test` (buffer + expected stdout through real
`yevc test`); every API result carries structured `diagnostics`
(file/line/column/severity/code/message) and the UI lists them
click-to-jump; syntax-highlighting editor overlay (Unicode
identifiers), line numbers, cursor position, draft autosave to
localStorage, open/download `.yev`, multiline stdin, expected
output field, build/test buttons, Ctrl+Enter/Ctrl+S/
Ctrl+Shift+F, Tab/Shift+Tab indent, format preserves cursor and
scroll, token prompt + Authorization header when the server
requires one. All five bundled examples are run through the API
in the check.

## Classification

- **LSP core editing loop: complete to the declared criteria
  above** for single-file plus direct-import resolution.
- **Studio single-file IDE: complete to the declared criteria
  above.**
- **Partial / remaining gaps (honest):** cross-file references
  and rename (definition/hover into imports work; rename there
  is refused with a reason), call/type hierarchy, range and
  on-type formatting, selection ranges, code lens, debugger
  (DAP), multi-file/project editing in Studio (single buffer;
  no file tree, no package/dependency UI, no stop button —
  runaway programs are timeout-killed), receiver-type inference
  beyond annotations/`self`/field chains (e.g. method-call
  results), pattern-binding types in hover, and lint
  diagnostics are opt-in rather than default. Semantic-token
  legend grew by appending `comment`/`parameter` (indices of
  the original eight unchanged).

## Existing-check impact (for the coordinator)

`tests/tools_wave/run_all.py` asserts three behaviours this wave
intentionally superseded, so those checks need updating when
merging: the exact 8-entry semantic-token legend (now 10,
append-only), `prepareRename null on local`, and `rename of a
local refused` (locals are renameable now). Its two
`examples/supervision.yev` formatter failures are pre-existing
at the wave base (`src/fmt.rs` untouched here; formatted output
contains `$` names for generic actors).
