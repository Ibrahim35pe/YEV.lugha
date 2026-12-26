# The YEV language guide

YEV is an independent programming language: its own grammar,
compiler, intermediate representation (YIR), x86-64 and AArch64
code generators, assembler, ELF linker, ABI, standard library and
tools. Programs compile ahead-of-time to a static native executable
— no libc, no garbage collector by default, no default null.

This guide describes the language **as implemented** by the Stage 0
compiler (`yevc`) in this repository. Every `yev` code block in the
guide is a complete program; `scripts/check_closure_docs.py`
extracts each one, compiles it, runs it and compares its stdout
with the `output` block that follows it, so the guide cannot drift
from the compiler. Import paths are relative to the file that
contains them; guide examples that import the standard library use
`../../std/...` because the guide lives in `docs/guide/`.

## Chapters

1. [Getting started](01-getting-started.md) — build, run, projects
2. [Values and types](02-values-and-types.md)
3. [Functions and closures](03-functions-and-closures.md)
4. [Control flow and pattern matching](04-control-flow.md)
5. [Ownership and borrowing](05-ownership.md)
6. [Structs, enums and traits](06-structs-enums-traits.md)
7. [Classes and inheritance](07-classes.md)
8. [Generics](08-generics.md)
9. [Errors and contracts](09-errors-and-contracts.md)
10. [Concurrency: tasks, channels, actors, async](10-concurrency.md)
11. [Metaprogramming: derive, macros, reflection](11-metaprogramming.md)
12. [Modules, packages and tools](12-modules-packages-tools.md)
13. [The standard library](13-standard-library.md)

The full standard-library reference — one page per unit, each with
a runnable example — is in [docs/std/](../std/README.md). The
formal grammar is [docs/GRAMMAR.ebnf](../GRAMMAR.ebnf).
