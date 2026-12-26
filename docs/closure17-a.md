# Closure batch 17, track A — self-host macro/deprecated parity

Base `7d03e19`, branch `closure17-a`. No new std units
(118 before and after). Blocked tracks untouched: yev.net
runtime (UTS #46/DNSSEC in the resolver), yev.device/media.
Additions only in the three self-host tools
(`selfhost/parser.yev`, `selfhost/checker.yev`,
`selfhost/compiler.yev`); no Stage 0 (Rust) changes.

## Closed here

The remainder named in `docs/closure16-e.md` — "the
self-host compiler does not yet implement variadic macros,
macro export across imports, or `@deprecated` on
types/fields/variants" — is closed in all three self-host
tools, in parity with Stage 0:

1. **Variadic macros** — `macro m(first, rest...) => ...;`
   in the shared meta preprocessor: the last parameter may
   be `name...`, collecting the remaining arguments and
   substituting as a list literal (so `f(...rest)` spreads
   into a variadic call). Too few arguments and a non-last
   variadic parameter are E205 with Stage 0's wording.
2. **Macro export across imports** — the meta preprocessor
   harvests each imported file's exported macros (own plus
   plain/`pub`-import transitive re-exports, diamond dedupe
   by defining file, cfg-gated imports skipped, `pkg:`
   resolved, cycle-safe, cached per expansion) and seeds
   the importing file before its prescan. Plain imports
   seed under the macro's own name; names imports seed only
   the listed macros, renamed ones under a mangled name
   the langtools desugar rewrites `alias!(` invocations to;
   alias imports seed under a mangled name the desugar
   rewrites `lib::m!(` invocations to, so the plain name
   stays unknown under alias/names exactly as Stage 0.
   F-string holes, which the desugar cannot rewrite,
   resolve renamed/alias invocations by display name in
   the meta expansion. Two imports exporting one name, an
   imported macro colliding with a local declaration, and
   a local macro duplicating a renamed import are E205
   with Stage 0's messages, including when the macro is
   never invoked. A grouped-import marker selecting a
   macro is dropped by the meta expansion (macros are not
   declarations); the self-host compiler now also rejects
   a grouped import selecting an unknown name, like Stage 0
   and the self-host checker already did.
3. **`@deprecated` on types, fields, variants** — the meta
   preprocessor accepts and records it on struct/enum/
   class/record/union/trait/interface/type-alias, struct
   fields and enum variants (cross-file through the
   synthetic meta constants). The checker and compiler
   cores enforce E205 with Stage 0's messages at type
   references in signatures and bodies (including generic
   heads, `List<Old>`, turbofish, const types), struct/
   class/generic literals, field reads/writes/literals,
   variant construction (unit, payload, generic) and
   patterns, associated functions, and trait/interface
   implementation. Owner methods (derive-generated
   included) and `@allow(deprecated)` declarations are
   exempt; declaration registration is not a use, so
   recursive fields, field types, alias right-hand sides,
   trait signatures, generic bounds, `impl T for Old`,
   class extension and struct/field patterns stay allowed,
   as in Stage 0. The parser accepts deprecated programs
   (enforcement is checker/compiler). Annotations on class
   fields, trait/actor methods and actors stay rejected,
   as in Stage 0.

## Evidence

`scripts/check_closure17_a.py` (sequential): builds the
three self-host tools with Stage 0, then 65 differential
cases against Stage 0 — accept cases byte-identical stdout
under Stage 0 and the self-host compiler (linked
`cc -nostdlib -static`) with parser/checker accepting;
reject cases failing in Stage 0 and self-host
checker/compiler with the same message fragment, parser
accepting deprecated uses and rejecting macro errors —
plus `examples/closure17_a.yev` under both compilers.
68 checks, 0 failures.

Regressions: `scripts/check_closure10_selfhost.py` PASS
(208 checks, including fragment sync and the std/core
import recheck); `cargo fmt --check` clean; `cargo test`
113 passed (no Rust changes). Self-host fixed point is
*not* verified: the Stage 0-built self-host compiler
compiling `selfhost/parser.yev`/`compiler.yev` fails with
an empty-list inference error in the merged program, and
the baseline compiler at `7d03e19` segfaults compiling
the baseline `parser.yev`, so the fixed point was already
broken before this batch; it remains a named stage 1
self-host remainder, not a regression this batch
introduces or closes.

## Counters and remainders

Counters unchanged, honestly: 118 std units, no new unit;
5 libraries complete in full here, 29+ complete except
deferred device proof; chapters 0/31 complete in the
documents' full sense; no stage 1–13 fully closed. This
batch closes a named self-host parity remainder inside
stages 1–3; it does not close a stage.

Named remainders: a macro body invoking a sibling macro
works under plain import (and under names import when the
sibling is also listed) but not under alias import or
names import without the sibling listed — the same named
remainder Stage 0 has, kept in parity rather than
exceeded; rich-import visibility for ordinary declarations
remains the pre-existing self-host superset (alias/names
imports still register the file's declarations under plain
names in the checker/compiler cores); an empty
variadic-macro list needs a type annotation like any empty
list literal; the parser does not validate a grouped
import selecting an unknown declaration name (checker and
compiler do). Larger stage 2/3 remainders (TLS
constant-time audit, actor `brutal_kill`, markdown/YAML/
CommonMark official suites, ONNX control flow, GPU, hosted
registry) are untouched, as are the blocked tracks.
