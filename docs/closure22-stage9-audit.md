# Closure batch 22 track E — stage 9 audit recount (before batch 22)

Base `8962177` (closure batch 21 merged), branch
`closure22-e`, worktree `~/workspace/yev-wt22e`.
Audit only in this document; the Studio / device-decision /
test tails it names as S1–S2, V1–V3, T1–T5 are closed in
`docs/closure22-e.md`. Additions only, no new std units,
no push. Blocked tracks untouched (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media` — note
`std/media.yev` is the blocked unit;
`std/media_session.yev` below is a different, stage-9
unit). Phone/device proof last, as ordered.

Sources, exhaustively: the remainders sections of
`docs/closure21-a.md` … `docs/closure21-e.md`, plus
`docs/closure21-stage9-audit.md` for items it named that
batch 21 neither closed nor re-named (marked "carried"
below; F5/F6 were re-verified live against the base
formatter while writing this recount), plus tails found
by reading the code during this recount (marked
"discovered"; they existed before batch 22, so they are
counted in the before-count, not hidden by it).

Counting rule: each named surface counted once;
sub-examples of one surface are one item. An item
marked **[declared]** is a by-design declared limit,
not a remainder — it is enumerated so "complete" is
not read as more than it is, and it is not work batch
22 (or any batch) owes. Everything unmarked is a true
remainder closable here. D1–D5 need a device, a real
window, or hosting.

Counters at base, unchanged by this audit: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**
Stage 9 is not closed; this audit counts exactly why.

## Exact remaining count BEFORE batch 22

**52 remaining items: 47 closable here and 5
device/external/hosted (D1–D5).** Of the 47, **4 are
[declared] by-design limits** and **43 are true
remainders**. Itemised, each counted once, grouped:

### Formatter — 7 (5 remainders, 2 declared)

- F1. A comment inside a pattern whose rendered tokens
  differ from the source (struct shorthand `x: x` → `x`,
  re-escaped literals) keeps the after-the-pattern
  placement, not the exact slot (21-a; the exact-slot
  case itself closed in 21-a).
- F2. A comment inside parentheses the AST drops
  (`let x = (1 + 2 /* c */);`) prints after the `;`;
  parentheses are not preserved as written (21-a).
- F3. **[declared]** One unbreakable long element (a
  single long string literal, one long name, a
  comment-only line) stays over width; wrapping never
  splits a literal or a comment (21-a).
- F4. **[declared]** Canonicalizations print as written
  by design (`interface` → `trait`, interpolated
  strings, `fn f() async`, `defer expr;`, …) (21-a).
- F5. LSP range formatting is unimplemented
  (pre-existing, named in 21-a).
- F6. Carried (audit F5, not closed or re-named in
  21-a): the class type-parameter comment claim is
  skipped when the parent takes type arguments —
  re-verified live: `class Box<T /* tp */> extends
  Base<Int>` formats the comment into the parent's
  type arguments (`Base</* tp */ Int>`).
- F7. Carried (audit F6, not closed or re-named in
  21-a): member-level trailing attachment is not
  bounded by the next member — re-verified live: a
  `// about rect` comment between enum variants
  formats inside the previous variant's payload.

### Packages — 9 remainders

- P1. Optional dependencies no enabled feature names
  are not pinned in `yev.lock` (cargo pins all
  optionals), so a CLI-feature build's lock is stale
  for a later `--locked` build without those features
  (21-b, pre-existing).
- P2. `lock --features` is not offered (21-b).
- P3. Feature requests declared on
  `[workspace.dependencies]` at the root are not
  inherited (21-b).
- P4. No build-dependencies section (21-b; audit P4).
- P5. A registry dev-dependency on the root package
  itself is refused (21-b).
- P6. `add` has no `--path`/rename form (21-b).
- P7. SBOM/audit still report the normal graph only
  (audit ignores dev pins rather than calling them
  drift) (21-b).
- P8. Feature unification is resolver-v1 style: a
  dev-requested feature on a normal package can enable
  its optional dependency in the normal graph (21-b).
- P9. Carried (audit P3, not closed or re-named in
  21-b): a dependency declared for two host-matching
  targets with incompatible requirements resolves as
  two versions and the import is ambiguous (loader
  refuses by name) rather than a manifest error.

### Plain imports — 5 remainders (all 21-b)

- I1. Colliding plain *file* imports (non-`pkg:`)
  still duplicate-error.
- I2. Macros and contract declarations are harvested
  before loading and are not mangled, so a second
  version's macros/contracts are not separately
  reachable (alias import remains the route).
- I3. A re-export (`pub import`) of a second version
  is mangled, not re-exported plainly.
- I4. A third distinct entry of the same package under
  the same alias still duplicates the mangled names.
- I5. Two path/workspace sources of one package remain
  a single-version graph conflict.

### Format units — 16 (14 remainders, 2 declared; all 21-c)

- U1. decimal: signalling NaN is rejected, not
  represented.
- U2. decimal: finite/Infinity signed zero carries
  exponent 0 (Python's is context-dependent).
- U3. decimal: `decimalx_add` has no rounding-mode
  parameter, so the round-to−∞ exception for
  (−0)+(+0) is not modelled.
- U4. decimal: no DecimalX quantize/fma/logb surface.
- U5. toml: bigint has no arithmetic surface (compare
  and conversion only).
- U6. xml: markup-bearing entities are refused rather
  than parsed as replacement content.
- U7. xml: DTD declarations other than ENTITY are
  skipped unvalidated.
- U8. **[declared]** xml: no external DTD subset —
  nothing is fetched, by design.
- U9. xml: entity-expansion charging bounds but does
  not exactly equal output size.
- U10. **[declared]** hash: the algorithm registry is
  fixed-length only (SHAKE excluded by design; MD5/
  SHA-1 interoperability-only is likewise a property
  of the algorithms, closed as a gate in 21-c, not a
  remainder).
- U11. hash: BLAKE2 registry entries are unkeyed
  full-length (keyed forms stay on `*_digest_bytes`).
- U12. url: full WHATWG URL parsing (opaque hosts,
  credentials-in-URL rules, file URLs, per-component
  percent-encode sets) is not claimed; coverage is
  the IPv4 host parser plus stage-9 normalisation.
- U13. ini: the options parser
  (`ini_parse_with_options`) has no continuation-line
  support.
- U14. ini: writer options do not cover
  `allow_no_value` output.
- U15. random: `rng_secure_shuffle_ints` cannot roll
  back swaps already made if the OS source fails
  mid-shuffle (documented: discard the list).
- U16. encoding: no streaming/chunked encoder surface.

### Studio viewer — 2 remainders

- S1. The viewer fetches and verifies nothing:
  sha256/signer pins are displayed but never checked
  against any package bytes; integrity checking stays
  with `yevc build`/`doctor` (21-d). Fetching nothing
  is **[declared]** and stays; verifying bytes the
  user supplies is the closable remainder.
- S2. Discovered in this recount: the viewer's lock
  parser does not understand the `dev-dependency` /
  `dev-dependency-sha256` / `dev-dependency-signer`
  lines batch 21-b added to `yev.lock`, so dev-only
  pins are invisible in the viewer (and their pins
  would be orphan diagnostics if keyed like normal
  ones).

### Device-decision units — 3 remainders (discovered)

21-d named no closable remainder for biometric / photo /
media_session (adapters + device proof only, D1–D3).
Reading the three units for this recount found one
pure decision surface each that the existing mutators
imply but no query exposes — the same shape 21-d
closed with `msess_can_command`:

- V1. biometric: no prompt-configuration validation
  (title required; negative-button text required iff
  the device credential is not allowed, and forbidden
  when it is — the AndroidX PromptInfo rules), so an
  unpresentable prompt config is only discovered at
  OS prompt-build time.
- V2. photo: no remaining-slots query on a bounded
  selection, so the `max_pick` for the next picker
  round must be recomputed by every caller.
- V3. media_session: no pure relative-seek target
  preview agreeing with `msess_seek`'s clamp/gate, so
  a UI cannot show where ±10s lands without mutating
  (and a rejected preview would increment
  `rejected_commands`).

### Test tooling — 5 remainders (discovered)

21-e closed T1–T6 of the previous audit and named no
new remainder. Reading `cmd_test` for this recount
found the same classes surviving in other flags:

- T1. `--list` combined with `--timeout-ms`,
  `--offline`, or `--no-default-features` is silently
  accepted though nothing runs (21-e refused the
  `--coverage*`/`--junit`/`--locked`/`--features`
  combinations).
- T2. `--filter ""` is silently accepted: substring
  mode then matches everything, `--exact` matches
  nothing; neither says so.
- T3. Duplicate value flags (`--filter`, `--junit`,
  `--coverage-lcov`, `--timeout-ms` given twice) are
  silently last-wins.
- T4. `--junit <path>` and `--coverage-lcov <same
  path>` silently overwrite each other's report.
- T5. Value flags have no `--flag=value` form, though
  `--features=` exists.

### Device/external/hosted — 5

- D1. Biometric OS adapters (prompt / keystore
  CryptoObject) and phone proof — final phone stage.
- D2. Photo gallery/picker adapters and phone proof.
- D3. Media-session OS session/route adapters and
  phone proof.
- D4. Studio lockfile UI real-window/device proof
  (logic verified over HTTP here).
- D5. Hosted public registry instance (external
  hosting; the local registry, signing, accounts and
  transparency surfaces exist — a public hosted
  instance does not).

## What batch 22 track E does to this count

Track E closes S1–S2, V1–V3 and T1–T5 (see
`docs/closure22-e.md`): **10 of the 43 true remainders**.
The other tracks of batch 22 own the formatter,
packages, plain-import and format-unit groups; this
audit does not pre-claim their closures. After track E
alone the stage-9 remaining count is **42 items: 37
closable here** (33 true remainders + 4 [declared]
limits) **and 5 device/external/hosted** (D1–D5). The
global counters (118 units, 5 full, 30 except device
proof, chapters 0/31, no stage closed) are unchanged:
closing viewer/decision/test tails does not close
stage 9.
