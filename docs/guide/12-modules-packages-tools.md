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

The lockfile pins the whole graph for every platform:
normal, dev, build and optional dependencies, including
`[target.<name>.dependencies]` (and the dev/build forms)
declared for other operating systems, so one `yev.lock`
serves every target while a build only sees its own
platform's packages. Workspace members inherit
`[workspace.dependencies]` with `{ workspace = true }`
(requirement, features, `default-features`, `optional`),
and a member feature may name an inherited optional
dependency. A package may declare a build script —
`[package] build = "build.yev"`, `[build] script`, or
`[scripts] build` — a YEV program that imports
`[build-dependencies]` and writes generated files to
`build/build-out/<name>-<version>` (`$YEV_BUILD_OUT_DIR`).
Build scripts run only with explicit approval
(`yevc build --allow-build-scripts`), with a cleared
environment and the `[build] permissions` the manifest
declares. `yevc sbom` (CycloneDX/SPDX) and `yevc audit`
cover the full pinned graph, marked by scope, with
dependency edges keyed by resolved name, version and
scope.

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
