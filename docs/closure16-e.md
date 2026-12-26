# Closure batch 16, track E — language/compiler/chapters audit

Base `34bf7cc`, branch `closure16-e`. No new std units.
Blocked tracks untouched: yev.net runtime (UTS #46/DNSSEC in
the resolver), yev.device/media. Additions only; the one
behaviour change to existing programs is that deprecation is
no longer silently dropped under alias/names imports (a bug).

## Method

`docs/SPEC_COVERAGE.md` (31 chapters) was re-audited against
the tree at `34bf7cc` by probing the built `yevc`, because
several rows are stale in the *pessimistic* direction: octal
literals, the pipeline operator, loop labels, import
alias/names/re-export/cfg, named/default/variadic arguments
(including on imported functions and methods), spread,
`Array<T, N>`, extension blocks, record/union, derive on
generic types and method overloading all already work,
although the matrix still lists some as missing. The audit
therefore picked the smallest *actually missing* remainders
that are closable here, in chapters 5 and 14, and closed
them. No chapter is reclassified: the evidence does not
support closing any technical chapter in full.

## Closed here (chapters 5/14)

1. **Variadic macros** — `macro m(first, rest...) => rest;`
   The last parameter may be `name...`; it collects the
   remaining arguments and substitutes as a list literal of
   them (possibly empty), so `f(...rest)` spreads them into
   a variadic call. Non-last variadic parameter and too few
   arguments are E205.
2. **Macro export across imports** — a macro is exported
   like a declaration. Plain/`pub import`: own name,
   transitive through plain imports, diamond dedupes by
   defining file. Names import `import "x" { m as n };`:
   only listed macros, renamed. Alias import:
   `lib::m!(...)`, body references to the defining file's
   declarations renamed to the loader's `lib$decl` form.
   Two imports exporting one name, or an imported macro
   colliding with a local declaration, are E205 naming the
   remedy. The loader harvests macros per file (cached,
   cycle-safe, cfg-gated imports skipped, `pkg:` resolved)
   and seeds the importing file's parse; expansion itself
   is unchanged.
3. **`@deprecated` on types, fields, variants** — struct,
   enum, class, record, union, trait, type alias, struct
   field, enum variant. Enforced E205 (the established
   deprecation semantics; there is no warning channel) at
   type references in signatures and bodies, struct
   literals, field reads/writes, variant construction and
   patterns, and trait implementation. The owner's own
   methods (derive-generated included) and
   `@allow(deprecated)` functions are exempt. Declaration
   registration is not a use, so a deprecated type can
   still declare itself, recursive fields included. The
   formatter preserves field/variant annotations instead
   of dropping them.
4. **Bug fix**: `$meta$…` renaming under alias/names
   imports split the synthetic name wrongly (`meta` taken
   as the kind), so `@deprecated`/`@must_use` on imported
   declarations was silently lost. Fixed; display names
   now read `lib::old_fn`, not `lib$old_fn`.

Named remainders inside these items: a macro body invoking
a sibling macro works under plain import only (alias/names
do not seed the sibling under the name the body uses);
annotations on class fields and trait methods stay
rejected; an empty variadic-macro list needs a type
annotation like any empty list literal.

## Chapter audit (31)

Counter unchanged: documentary chapters 2/29/30 done,
chapter 13 complete except device proof, every other
technical chapter partial, 0/31 complete in the documents'
full sense, no stage fully closed. Smallest remainder per
chapter and whether it is closable here:

| # | Chapter | Smallest named remainder | Closable here |
|---|---|---|---|
| 1 | Vision | declarative UI / platforms at vision scale | no (device) |
| 2 | Reference study | — documentary | done |
| 3 | Design decisions | lifetimes/NLL, async executor decision | partly |
| 4 | Ecosystem | public hosted registry | no (hosting) |
| 5 | Files/modules/imports | `.yevi/.yepkg/.yevo/.yevmod` artefacts, full visibility | partly; macro export closed here |
| 6 | Grammar/keywords | full reserved-word list of the document | yes, small |
| 7 | Types | Int128/UInt128 arithmetic, Float16, Decimal, Slice/Span | yes, medium |
| 8 | Functions/expressions | operator overloading by convention | yes, medium |
| 9 | OOP/interfaces | full constructors/destructors (RAII drop), runtime reflection | partly |
| 10 | Control/match | lazy iterators as language (Seq is std) | partly |
| 11 | Memory/ownership | full lifetimes/NLL, audited unsafe, leak tools | partly |
| 12 | Errors/contracts | throws/try/catch, static contract proof | partly |
| 13 | Concurrency | device proof only | complete except device |
| 14 | Metaprogramming | procedural macros, runtime reflection | partly; variadic macros, macro export, @deprecated types/fields/variants closed here |
| 15 | Packages/supply chain | hosted registry, 2FA, web UI, rate limits | no (hosting) |
| 16 | Compiler/IR/optimisation | inlining/devirtualisation/escape/vectorisation/LTO/PGO, Profile/Sanitized/Reproducible modes | yes, large |
| 17 | Runtime | Embedded/WASM/Plugin environments, dynamic modules | partly |
| 18 | Engines | real window/GPU/device adapters | no (device) |
| 19 | UI | real window, mouse/keyboard, Arabic text rendering | partly |
| 20 | Standard library | catalogue breadth beyond 118 units | yes, but no new units this track |
| 21 | Interop | full C FFI surface, JVM/Swift/Kotlin bindings, WASM | partly |
| 22 | CLI/Studio | visual designer, package viewer, perf graphs, sandbox | partly |
| 23 | Test/debug/perf | ptrace/DWARF debugger, fuzz/UI/snapshot/ABI test kinds | partly |
| 24 | Security/privacy/a11y | least-privilege permission model, plugin isolation | partly |
| 25 | Platforms | iOS (macOS/Xcode), Windows/macOS/Web/WASM/Embedded, device proof | no |
| 26 | Governance | release channels, deprecation/migration policy, name/trademark check | partly (legal external) |
| 27 | Roadmap/acceptance | full acceptance criteria of the document | no |
| 28 | Risks/open decisions | licence/name/platform decisions | owner decision |
| 29 | Glossary | — documentary | done |
| 30 | References | — documentary | done |
| 31 | Technical independence | full self-hosting (self-host compiler covers a subset), independent debugger/disassembler/dynamic linker | partly |

## Self-host parity

Not touched, deliberately: the self-host meta preprocessor
is copied into `selfhost/parser.yev`, `checker.yev` and
`compiler.yev` (~120k lines total), and changing it
requires a fixed-point rebuild. Parity gap named plainly:
the self-host compiler does not yet implement variadic
macros, macro export across imports, or `@deprecated` on
types/fields/variants. Existing differential/fixed-point
evidence is unaffected because no self-host source changed.
Stage 0 differential evidence for the new forms is in
`scripts/check_closure16_e.py` (plain vs alias vs names vs
transitive import print identical output; variadic results
compared against hand-written equivalents).

## Verification

`scripts/check_closure16_e.py` (builds and runs programs,
error cases, formatter idempotence, std-import regression),
plus `cargo test`, `cargo fmt --check` on touched files and
clippy. Results recorded in the commit message / report.
