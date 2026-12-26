# Modules, packages and tools

A file imports another file by relative path, or a package with
`import "pkg:name";`:

```text
import "../std/math.yev";
import "pkg:yev-tools";
```

Projects carry a `yev.toml` manifest and a `yev.lock` lockfile
with SHA-256 fingerprints. The package manager resolves semantic
versions, detects lockfile tampering, supports workspaces and
offline vendoring, and publishes to a registry over TLS with
mandatory Ed25519 signing, ownership, yank, self-service
accounts, and an audit chain with signed transparency
checkpoints (`docs/REGISTRY.md`). There is no public hosted registry instance
yet; that needs hosting, a domain and a public certificate.

The `yevc` toolset is one binary:

```text
yevc check|build|run|test|fmt|lint|doc <file.yev>
yevc new|init|add|remove|update|lock|vendor|package|publish
yevc inspect|doctor|clean|generate|sign|sbom|audit
yevc bench|trace|profile|debug
yevc emit-yir|emit-asm|emit-asm-aarch64|disasm
yevc mobile init|check|privacy|release|android|ios
yevc lsp
```

`yevc doc <file.yev>` generates API documentation from
declarations and `///` doc comments. `yevc fmt` is the one
official formatter; it preserves comments and every language
form. The Arabic RTL Studio (`studio/`) edits and runs programs
through the real `yevc`, and `yevc lsp` serves editors with
diagnostics, hover, definition and completion.

Diagnostics carry a frozen error code and a `file:line:col`
location, with a suggested fix where one is known; an invalid
program never crashes the compiler.
