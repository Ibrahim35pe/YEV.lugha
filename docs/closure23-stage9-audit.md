# Closure batch 23 track E — stage 9 audit recount (before batch 23)

Base `6084a04` (closure batch 22 merged), branch
`closure23-e`, worktree `~/workspace/yev-wt23e`.
Audit only in this document; the format-unit tails it names
for this track are closed in `docs/closure23-e.md`.
Additions only, no new std units, no push. Blocked tracks
untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media` — note `std/media.yev` is the
blocked unit; `std/media_session.yev` below is a different,
stage-9 unit). Phone/device proof last, as ordered.

Sources, exhaustively: the remainders sections of
`docs/closure22-a.md` … `docs/closure22-e.md`, reconciled
against `docs/closure22-stage9-audit.md` (the before-batch-22
count), plus one tail found by re-auditing the Studio viewer
against what batch 22 track B added in parallel (marked
"discovered"; it existed at the batch-22 merge, so it is
counted in the before-count, not hidden by it). Where a
batch-22 track's remainder list restates another track's
items that the other track closed in parallel (22-b's plain
imports, 22-c's package list), the closed form wins and the
item is counted once, as closed.

Counting rule, as in the batch-22 audit: each named surface
counted once; sub-examples of one surface are one item. An
item marked **[declared]** is a by-design declared limit,
not a remainder — enumerated so "complete" is not read as
more than it is, and not work any batch owes. Everything
unmarked is a true remainder closable here. D1–D5 need a
device, a real window, or hosting.

Counters at base, unchanged by this audit: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**
Stage 9 is not closed; this audit counts exactly why.

## Exact remaining count BEFORE batch 23

**38 remaining items: 33 closable here and 5
device/external/hosted (D1–D5).** Of the 33, **10 are
[declared] by-design limits** and **23 true remainders**.
Itemised, each counted once, grouped:

### Formatter / LSP — 5 (2 remainders, 3 declared; 22-a)

- F1. A comment inside a generic implemented trait's
  argument list prints after that trait
  (`Sized<Int> /* c */`), not inside the angle brackets;
  trait uses are stored name-encoded without argument
  spans.
- F2. A comment inside a `where` bound's trait name
  (`where T: /* c */ Named`) is not claimed by the
  bound-shaped header claim and keeps its previous
  placement.
- F3. **[declared]** One unbreakable long element stays
  over width; wrapping never splits a literal or a
  comment.
- F4. **[declared]** Canonicalizations print as written
  by design (`interface` → `trait`, interpolated strings,
  `fn f() async`, `defer expr;`, …).
- F5. **[declared]** A pattern alignment needing an
  operation outside the trusted set (a future
  canonicalization renaming a binding or dropping a
  non-shorthand token) falls back to the after-the-pattern
  placement — no current canonicalization needs it.

### Packages — 6 (5 remainders, 1 declared; 22-b)

- P1. Non-host target dependencies (normal/dev/build,
  optional or not) are validated and excluded rather than
  pinned for all platforms as cargo's lock does.
- P2. Build-dependencies have no build-script execution
  or import surface: they resolve, pin, vendor and report,
  but nothing can run or import them at build time.
- P3. A workspace-inherited optional dependency cannot be
  named by a member `[features]` entry unless the member
  also declares it optional (parse-time feature
  validation).
- P4. SBOM dependency edges are name-keyed, so with
  several versions of one package an edge points at the
  first component of that name.
- P5. Carried (batch-22 audit P9, closed by neither 22-b
  nor 22-c and not re-named by either): a dependency
  declared for two host-matching targets with incompatible
  requirements resolves as two versions and the import is
  ambiguous (loader refuses by name) rather than a
  manifest error.
- P6. **[declared]** Dev-dependencies of non-root packages
  never participate (cargo's rule).

### Plain imports / loader — 5 (4 remainders, 1 declared; 22-c)

- I1. A declaration colliding with the importing file's
  own declaration still duplicate-errors (only
  import-vs-import collisions mangle).
- I2. A generic function and a non-generic overload of
  one name across plain file imports still
  duplicate-error.
- I3. Two workspace members declaring one package name
  still resolve as the first member (path-beside-workspace
  and path-beside-path are the closed forms).
- I4. Qualified access to a second copy is incomplete:
  reflection forms (`field_count!(T)` and friends) take a
  plain type name only, so a second copy's reflection data
  is not separately reachable qualified, and a qualified
  enum-variant pattern (`v2::Mood::Wild`) is not parser
  syntax in any import form.
- I5. **[declared]** A hyphenated package name's qualifier
  is its sanitized form (`core_lib::name` for
  `pkg:core-lib`).

### Format units — 15 (11 remainders, 4 declared; 22-d)

- U1. decimal: the pre-closure22 DecimalX operations
  (`decimalx_add`, `decimalx_compare_total`, …) do not
  recognise kind-3 sNaN — use the closure22 surfaces or
  `decimalx_quieten` first.
- U2. decimal: finite/Infinity is a signed zero with
  exponent 0 (Python's is context-dependent).
- U3. toml: no modular-inverse/shift surface for bigint
  (arithmetic proper is complete).
- U4. **[declared]** toml: bigint `pow` exponent capped
  at 10000 (a resource cap, like U11).
- U5. xml: ATTLIST defaults are validated, not applied
  to the tree.
- U6. xml: entity expansion charges stored-value bytes
  per expansion, bounding but not exactly equalling
  output size.
- U7. **[declared]** xml: no external DTD subset —
  nothing is fetched, by design.
- U8. **[declared]** hash: the keyed registry covers
  BLAKE2 only (the only keyed hashes in the unit).
- U9. url: IPv6 literals are validated and kept as
  written, not re-compressed to canonical form.
- U10. url: absolute URLs only; no base-URL WHATWG
  resolution state machine (relative resolution stays
  `url_resolve`).
- U11. **[declared]** hash: SHAKE output capped at
  1 MiB (a resource cap, like U4).
- U12. ini: a continuation after a bare key is refused
  rather than modelled.
- U13. ini: the older `ini_parse_with_options` /
  `ini_format_with_options` keep their exact previous
  behaviour (no continuation, bare stored as empty).
- U14. random: the original `rng_secure_shuffle_ints`
  still swaps as it draws (documented discard-on-false);
  the atomic forms are the rollback-safe surface.
- U15. encoding: streaming covers the block encodings;
  base85/ascii85/quoted-printable have no streaming form.

### Studio viewer — 2 (1 remainder, 1 declared)

- S1. Discovered in this recount: the viewer's lock
  parser understands `dependency` / `dev-dependency`
  lines (22-e) but not the `build-dependency` /
  `optional-dependency` lines (and their `-sha256` /
  `-signer` pins) batch 22-b added to `yev.lock` in
  parallel, so build-only and optional pins are invisible
  in the viewer and a supplied verify bundle for one
  matches no row.
- S2. **[declared]** The viewer fetches nothing; it
  verifies only bytes the user supplies (22-e). Fetching
  packages in the viewer remains by-design absent.

### Device-decision units — 0 closable remainders

Re-audited for this recount: `std/biometric.yev`,
`std/photo.yev` and `std/media_session.yev` were read
against their mutators for implied-but-unexposed decision
surfaces, the shape 22-e closed with
`bio_prompt_config_error`, `photo_selection_remaining` /
`photo_picker_max_pick` / `photo_picker_should_open` and
`msess_seek_target_ms`. No further closable tail was
found; what remains is OS adapters + device proof only
(D1–D3). This is a reading audit, not a proof that no
surface could ever be added.

### Test tooling — 0 closable remainders

Re-audited for this recount: `cmd_test`'s flag surface
was re-read against the classes 21-e/22-e closed
(`--list` combinations, empty `--filter`, duplicate value
flags, report-path collision, `--flag=value` forms). The
remaining combinations are refused or idempotent
(duplicate boolean flags); no further closable tail was
found. Studio's remainder is real-window proof (D4).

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

## Reconciliation with the before-batch-22 count

Before batch 22: **52 items — 47 closable here (43 true
remainders + 4 [declared]) and 5 device/external/hosted**
(`docs/closure22-stage9-audit.md`).

Batch 22 closed **37 of the 43 true remainders**:
formatter 5 (its F1, F2, F5, F6, F7), packages 8 (P1–P8),
plain imports 5 (I1–I5), format units 9 (U1, U3–U7, U11,
U13, U14 of that audit), and Studio/device-decision/test
10 (S1–S2, V1–V3, T1–T5). Six original surfaces remain:
packages P9 (= P5 above), decimal U2 (= U2), xml U9
(= U6), url U12 (split into U9 + U10 above — IPv6
canonical form and base-URL resolution are separate
surfaces), random U15 (= U14) and encoding U16 (= U15):
7 counted items. Batch 22's own remainder lists named
**15 further true remainders** beyond those (formatter 2,
packages 4, plain imports 4, format units 5: U1, U3, U5,
U12, U13 above), and this recount discovered **1** more
(S1). 7 + 15 + 1 = **23 true remainders**, as itemised.

Declared limits: 4 before batch 22; the hash
fixed-length-registry limit was superseded by the
closure22-d XOF/keyed registries (−1), and 7 declared
limits were named or recognised since (F5, P6, I5, U4,
U8, U11, S2 above): 4 − 1 + 7 = **10**. D1–D5 unchanged.
38 = 23 + 10 + 5.

## What batch 23 track E does to this count

Track E closes U9, U10, U12, U13, U14 and U15 (see
`docs/closure23-e.md`): **6 of the 23 true remainders**.
The other tracks of batch 23 own the formatter, packages,
plain-import, remaining format-unit and Studio groups;
this audit does not pre-claim their closures. After track
E alone the stage-9 remaining count is **32 items: 27
closable here** (17 true remainders + 10 [declared]
limits) **and 5 device/external/hosted** (D1–D5). The
global counters (118 units, 5 full, 30 except device
proof, chapters 0/31, no stage closed) are unchanged:
closing these format-unit tails does not close stage 9.
