# Closure batch 28 track C — stage 9 remainders

Base `6f6b6e2` (closure batch 27 merged), branch
`closure28-c`, worktree `~/workspace/yev-wt28c`.
Additions only, **no new std units** (118), local
commit, no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`, stage-1
self-host) not attempted. Phone/device proof last,
as ordered.

Evidence: `scripts/check_closure28_c.py` —
**36/36**. Example: `examples/closure28_c.yev`.
Verification results are recorded at the end of
this file.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This track
works the stage-9 list from
`docs/closure26-audit.md`; it does not close
stage 9.

## Remaining before this batch (stage 9, 13 true)

1. Pinning restart cap (256 pinned/forced names;
   more distinct pinned names stay unpinned).
2. Plain type/const/macro name collisions keep
   first-provider/mangling semantics.
3. Annotations on trait methods unsupported.
4. Purity surface (no `pure` trait-method form,
   `dyn Trait` call from `pure fn` refused,
   closure-parameter purity untracked).
5. Reflection plain form on a generic type
   accepted without type-argument checking.
6. `yevc fmt` refuses an imported macro/reflection
   type from an import that does not resolve.
7. Alias re-export chained qualifier through a
   rich import (`m::lib::name`) refused, and
   same-alias different-entry collision message
   leaking the mangled name.
8. Landlock ABIs newer than 10 unhandled until
   they exist (reported `landlockN~10`).
9. Dist-tag proof needs a resolvable channel;
   optional/target-only dist-tag declarations keep
   pinning unproven.
10. `yevc check` uses existing generated output as
    it stands (staleness not regenerated).
11. Xml exact-match deferred legality
    (enumeration/NOTATION/ENTITY/ENTITIES) past the
    cap when size does not decide it.
12. Decimal Ziv loop pathological rounding-boundary
    case (libmpdec exact boundary analysis not
    replicated).
13. Decimal plain renderer materialises a wide
    exponent (Python-style renderer is the safe
    form; high-precision transcendentals correct
    but slow is the same surface's performance
    face).

## Closed here

1. **Pinning restart cap removed.** The restart
   loop in `frontend_opts_preferred` no longer
   stops at 256 pinned/forced names. Termination
   does not need the cap: every restart strictly
   grows the forced/pinned sets (newly discovered
   entries are a set difference, newly pinned names
   are filtered to not-yet-pinned), and both are
   bounded by the program's finite entries and
   referenced names. Check: 300 names declared in
   two files, every one referenced qualified from
   both sides, all bind their own provider.
2. **Plain type/const/macro collisions are
   ambiguous, not first-provider.** A plain
   reference in a file to a type/const name that
   two of its plain imports provide as different
   declarations (and the file does not itself
   declare) is refused by name with the qualified /
   alias / renamed-names remedy; a plain macro
   invocation exported by two different plain
   imports likewise. Free functions keep
   overload-set semantics. An unreferenced
   collision, a qualified reference, an own
   declaration, and a file importing only one
   provider (plain scope already exact) are
   untouched.
3. **Trait-method annotations.** `@deprecated` /
   `@must_use` on a trait method parse, record
   under `Trait$method` (the key dyn/bound dispatch
   already enforced), govern `dyn Trait` and
   bound dispatch, and format as written.
   `@allow(deprecated)` on a trait method is
   refused (no body to exempt; annotate the
   caller); annotations on associated types are
   refused by name.
4. **Purity surface.** `pure fn` trait methods
   (incl. `pure async fn`): implementations must
   be declared `pure` (refused by name otherwise),
   `&mut` parameters are refused, and a `dyn
   Trait`/bound call from a `pure fn` is allowed
   exactly when the trait method is `pure`.
   Closure-parameter purity is tracked with a
   `pure fn(A) -> R` parameter/local type: calling
   it from a `pure fn` is allowed, and passing a
   value where it is required accepts a `pure fn`
   by name, a pure-typed local, or a lambda with a
   pure body — an impure function or lambda is
   refused at the argument. The formatter prints
   the type as written.
5. **Reflection plain form on a generic type
   refused.** `field_count!(Box)` for generic
   `Box` now errors naming the arity and the
   written-instantiation form; `Box<Int>` keeps
   working with its type arguments checked.
6. **`yevc fmt` with an unresolved import.** When
   a cfg-matching import does not resolve on disk,
   formatter validation (CLI and LSP) preserves an
   unknown macro invocation / reflection type as
   written instead of refusing — it may come from
   that import. Without an unresolved import an
   unknown macro is still refused, and compilation
   never tolerates either.
7. **Chained alias qualifier + collision message.**
   `m::lib::helper()`, `m::lib::K`,
   `let t: m::lib::Thing`, struct literals,
   patterns and `m::lib::twice!(...)` bind through
   a rich import into its alias re-exports (longest
   chained key wins; enum-variant remainders
   preserved). Two different entries imported
   under one alias with colliding members are
   refused at the second import naming the alias,
   the colliding members, both imports and the
   rename remedy; same entry twice and disjoint
   members keep working. Diagnostics also display
   alias/mangled declarations as `lib::helper`,
   never the internal `lib$helper`.
10. **`yevc check` generated staleness.** Existing
    generated output (declared includes and
    `generated:` imports) is compared against the
    manifest, build script and package sources:
    stale output is regenerated first under the
    same explicit `--allow-build-scripts`
    approval, and without approval the error names
    it stale instead of silently checking the old
    generated declarations. Fresh output and
    non-entry/non-package files are untouched.
11. **Xml exact-match deferred legality past the
    cap.** ENUM/NOTATION/ENTITY defaults are
    decided by streaming compare against each
    candidate (work bounded by candidate lengths
    plus the entity graph); ENTITIES streams in
    token mode against the unparsed-entity names
    with entity walks memoised by token state, so
    a nested-entity token expansion is decided
    over the graph, not its expanded size. The
    verdict is computed while the entity state is
    at hand and read by the validity pass; ID
    defaults also decide from the token shape. No
    deferred legality is left unestablishable, and
    nothing is materialised or charged. Legal and
    illegal cases for all four types past a 50 cap
    are checked, `expanded:0` throughout.
13. **Decimal bounded plain renderer.**
    `decimal_plain_len` computes the plain length
    from the exponent without materialising it;
    `decimal_to_string_limited` /
    `decimalx_to_string_limited` return `None`
    past a caller cap before building anything
    (`1E+100000000` reports length 100000001 and
    refuses a 1000 cap). `decimal_to_string` keeps
    its plain-notation contract for callers that
    ask by name; zero runs build by binary
    doubling instead of 16-zero appends.

## Narrowed, not closed

12. **Decimal Ziv boundary.** Guard work now grows
    to 20000 digits (was 5000) with more Ziv
    levels before the last level is answered, so a
    true value must land within ~10^-20000 of a
    rounding boundary to settle wrong. That is a
    narrowing, not libmpdec's exact boundary
    analysis, which is still not replicated; the
    pathological case remains named. `exp(1)` at
    precision 50 matches Python's decimal exactly.

## Declared / external, justified (not faked)

8. **Landlock ABIs newer than 10.** The rights a
    future ABI would add do not exist yet, so there
    is nothing to handle by name today. What the
    code does is the honest forward-compatible
    form: every known right (through ABI 10) is
    handled on a newer kernel, and the unknown
    remainder is reported (`landlockN~10` in
    `$YEV_BUILD_SANDBOX`, `landlock_known=10` in
    the probe, named in the approval/run-log
    description), never silently claimed. Closing
    this needs the future ABI to exist and a kernel
    offering it to test on — external, like the
    macOS/Windows sandbox layers.
9. **Dist-tag channel proof.** A proof needs the
    registry channel to resolve; an unresolvable
    channel keeps the normal resolution error
    (there is no version to prove against).
    Optional/target-only declarations are not part
    of the host graph being resolved: proving them
    would require resolving channels for scopes
    not being built, and an optional dependency may
    legitimately be unresolvable where it is not
    enabled. Host-visible dist-tag declarations
    are already proven against channel and lock
    (closure24-b). This stays declared/external
    until a build actually selects that scope, at
    which point the host-visible proof applies.

## Remaining after this batch (stage 9)

True remainders: **1** — item 12 narrowed above
(exact Ziv boundary analysis). Items 8 and 9 move
to declared/external with the justification above.
The 9 previously declared items and the
device/external/hosted list (D1–D5, macOS/Windows
sandbox application) are unchanged. Blocked,
untouched: `yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`, stage-1 self-host.
Phone/device proof last.

## Verification

Sequential, `TMPDIR` under `target/`:

- `scripts/check_closure28_c.py`: **36/36**.
- `cargo test --release`: **148 passed, 0 failed**.
- `cargo fmt --check`: clean.
- `cargo clippy --release`: 9 warnings, all
  pre-existing locations (contract_prove, debugger,
  yir, main fn_provider_name / slice), none in this
  track's new code.
- Regressions touching changed paths:
  `check_closure24_a.py` 52/52,
  `check_closure24_c.py` 192/192 (xml),
  `check_closure26_a.py` 35/35.
