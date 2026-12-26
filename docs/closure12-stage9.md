# Closure batch 12 track B — stage 9

Base `6b55dcf` (closure batch 11), branch `closure12-stage9`.
Additions only. Blocked tracks untouched: `yev.net` runtime
(UTS #46 / DNSSEC) and `yev.device` / `yev.media` were not
attempted. No phone/device proof in this batch. No push.

Evidence: `scripts/check_closure12_stage9.py` — 34/34
(formatter preservation + intra-expression comments with
idempotence, comment-multiset and run-identically checks;
package graph against a local registry fixture).
Regressions: `cargo test` (see batch report);
`scripts/check_deepen9_fmt.py` 329 checks (four expectations
that asserted the old comment relocation updated to the
in-place positions); `scripts/check_deepen9_pkg.py` 56/56;
`scripts/check_closure_stage9.py` 66/66.

Counters unchanged from batch 11: **5 libraries complete
here, 29+ complete except deferred device proof, chapters
0/31 in the documents' full sense, 103 std units, no stage
1–13 fully closed.** This batch closes named remainders
inside stage 9; it does not close the stage.

## Formatter canonicalizations

`if let` / `while let` chains (multi-segment, with trailing
conditions), pattern `let ... else`, `guard let`,
interpolated strings (nested, escaped braces, Arabic) and
the `interface` keyword (including generic interfaces)
already printed as written since closure10; this batch
locks them in with harder cases in the check script and
fixes two preservation defects found by probing:

- A comment inside an interpolation hole
  (`f"v={/* hole */ v}"`) was **dropped** by formatting:
  the comment extractor skipped the whole f-string. It now
  scans holes as code (nested strings/f-strings, `{{`/`}}`
  literal braces), so hole comments are collected and print
  back inside the hole. Comment markers in f-string text
  are still not comments.
- A pattern `let ... else` followed by another statement
  was not idempotent: the statement span ends at the value,
  so the blank-line logic invented a blank line after the
  else block on the second format. Statement end lines now
  include their blocks (`stmt_end_line`).

## Intra-expression comments

The one declared relocation from `docs/deepen9-fmt.md` is
closed. A comment inside an expression, argument list,
parameter list (function, lambda and trait/interface
method), match guard/arm, condition, if-let scrutinee,
struct/list literal or interpolation hole now stays inside
it instead of moving to trailing position on the enclosing
statement:

- Block comments print inline before the sub-expression or
  parameter that followed them (`1 + /* plus */ 2`,
  `Point { x: /* px */ 3 }`, `fn add(a: Int, /* second */ b: Int)`).
  Attachment keys off the effective expression start, so a
  comment before an operator stays inside the operation.
- Line comments print inline too, with the rest of the
  expression continuing on the next line one indent level
  deeper (`compute(10, // ten` then `20);`), so they cannot
  swallow code.
- A same-line intra-expression comment is no longer stolen
  as the previous statement's/arm's/item's trailing comment
  (`let a = 1; let b = /* c */ 2;` keeps `/* c */` with `b`):
  trailing attachment is bounded by the next construct.

Remainders, honestly: a comment after the last
sub-expression of a construct (`compute(10, 20 /* c */)`)
still prints as that construct's trailing comment; a
comment inside a type (`List</* c */ Int>`) or pattern
prints before the value/body that follows it, inside the
same construct; member-level (struct field / enum variant /
class member) trailing attachment is not yet bounded by the
next member, so a same-line comment inside the next member
can still attach to the previous one. Long expressions are
still not wrapped except by the existing bracket wrapping.

## Package multi-version graph

Multiple versions, lock pins and the per-importer loader
pick landed in closure10; this batch closes:

- **0.0.x patch classes**: under `0.0.x` every patch is its
  own semver-incompatible class (cargo's rule), so
  `^0.0.3` and `^0.0.4` now resolve side by side (they
  previously conflicted in one `(0, 0)` class), pin both
  versions in the lockfile, and build `--locked`.
- **Transitive two-version graph** proven end to end:
  `wrap` 1.x → `core` 1.x and `wrap` 2.x → `core` 2.x in
  one build, each importer loading its own line.

Remainder: two versions imported plainly still collide on
duplicate names; alias one import
(`import "pkg:x" as x1;`). There is no renamed-dependency
(`package = "real"`) declaration yet.

## Target dependencies

- **`cfg(...)` target expressions**:
  `[target.'cfg(all(target_os = "linux", not(target_os = "windows")))'.dependencies]`
  with `all`/`any`/`not`, bare names (`unix`, `windows`,
  `debug_assertions`, the plain target names) and
  `target_os` / `target_family` / `target_arch` /
  `target_pointer_width` / `target_endian` predicates.
  Unknown predicates, keys and values are refused by name
  at parse time, as unknown plain targets already were.
- **Optional target dependencies**:
  `[target.linux.dependencies] tlib = { version = "^1.0.0", optional = true }`
  joins resolution only when an enabled feature names it
  (previously `optional` there was silently ignored and the
  dependency always joined on a matching host). The loader
  uses its requirement to pick the version to load.
- **Feature requests union over declarations**: every
  declaration of a dependency (normal or target) records
  its feature request; unification unions the participating
  ones on this host. A target declaration's `features`
  now apply alongside the normal declaration, a plain
  declaration allows the default feature despite a target
  `default-features = false`, and a non-matching target's
  request does not leak onto this host.
- A published package's own target dependencies resolve
  for its dependents (proven in the check).

Remainders: no `[target.*.dev-dependencies]` or
build-dependencies; a dependency declared for two
host-matching targets with incompatible requirements
resolves as two versions and the import is then ambiguous
(loader refuses by name) rather than a manifest error.

## Feature unification

- **Per resolved version**: when several versions of a
  package resolve side by side, features unify only from
  dependents whose requirement that version satisfies.
  Previously the union over all dependents was demanded of
  every version's manifest, so `helper` 1.x (feature `a`)
  and 2.x (feature `b`) in one graph failed with
  "no feature `b`" on the 1.x manifest.
- **`dep/feature` members**: `extra = ["optlib/extra"]`
  enables the optional dependency and requests `extra` on
  it, transitively through the graph.
- **Weak `dep?/feature` members**: request the feature only
  if the dependency is enabled by something else; alone
  they enable nothing.
- **Implicit features**: an optional dependency answers to
  a feature of its own name (including `--features optlib`
  on a root), unless a feature enables it with
  `dep:<name>` (cargo's rule).
- A `dep/feature` member naming a non-dependency, and a
  weak member naming a non-optional dependency, are
  refused by name.
- Unification across dependents of one version (union of
  requested features, default allowed if any dependent
  allows it) is locked in by the check.

Remainder: features cannot be requested on a dependency
from the command line (`--features` names root features
only, as before).
