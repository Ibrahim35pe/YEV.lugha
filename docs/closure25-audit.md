# Closure batch 25 track E — stages 6, 5, 10 recount

Base `484f556` (closure batch 24 merged), branch
`closure25-e`, worktree `~/workspace/yev-wt25e`.
Audit only: no code changes, no new std units, no push.
Blocked tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Counters at base, unchanged by this audit: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**

## Method and reconciliation

Sources: `docs/closure24-stage-audit.md` §2 (the
before-batch-24 closable-here counts for stages 1–8 and
10–13), the five batch-24 track docs
`docs/closure24-a.md` … `docs/closure24-e.md`, and the
latest remainder lists those counts rest on
(`docs/closure20-b.md` for stages 5–6,
`docs/closure20-c.md` for stage 10), with
`docs/CLOSURE_PASS.md` confirming batches 21–23 touched
stage 9 only. Counting rule as in the batch-24 audit:
each named surface once; sub-examples of one surface are
one item; **[declared]** is a by-design limit, not work
owed; device/external/hosted items are listed but
excluded from the closable-here count; a surface shared
by two stages counts in each stage it blocks. This
counts *named* remainders, not spec-chapter completeness
(chapters remain 0/31).

Before batch 24 the three stages counted **stage 6: 2,
stage 5: 3, stage 10: 3** named closable-here
remainders. Batch 24 changed none of the three counts:

- Tracks A–D worked stage 9 only (plain imports/loader,
  packages, xml/toml, decimal/hash). Their remainder
  lists name no stage 5, 6 or 10 item, closed or new.
  In particular track A's Stage 0 checker exactness
  (annotations/purity post-selection, reflection type
  arguments) does not close stage 5's *self-host*
  umbrellas: the batch-24 diff (`afb4666`..`484f556`)
  touches no `selfhost/` file and no regex unit.
- Track E narrowed both stage-6 remainders (below) and
  states explicitly that stage 6 "keeps its 2 named
  remainders, narrowed"; it named no new one.
- Stages 5 and 10 were not touched at all, so they stand
  exactly as batch 20 left them.

**Before batch 25, therefore:**

| Stage | True remainders | [declared] | Excluded (device/external) | Named total |
|---|---|---|---|---|
| 6 | **2** | 1 | 0 in the latest list | 3 |
| 5 | **3** | 1 | 0 in the latest list | 4 |
| 10 | **3** | 0 | 2 groups (1 external, 1 device) | 5 groups |
| Total | **8** | 2 | 2 groups | — |

Shared surfaces (counted in each stage they block, so
the 8 is a per-stage count, not 8 unique work items):
stage 6's `-shm` item is also a stage-4 remainder and
its constant-time item is also a stage-2 remainder
(batch-24 audit §2); stage 5's self-host parity umbrella
overlaps stage 1's named self-host items (`dyn Trait`,
unused generic templates, compound-assignment place
base, operator-method overload choice — closure20-e).
None of stages 6, 5, 10 is closed, and closing a
sub-tail inside an umbrella below does not close the
umbrella, let alone the stage.

## Stage 6 — 2 true, 1 declared

Latest list: closure20-b, narrowed by closure24-e.
Both items were counted closable-here in the batch-24
audit, with its caveat standing: neither is honestly
closable *in full* here — live `-shm` maintenance needs
POSIX byte-range locking against a concurrent foreign
connection, and a full constant-time guarantee needs
codegen-level audit. Batch 25 can close named tails of
each; it should not claim either item, or stage 6,
closed on that evidence.

- 6.1. **SQLite `-shm` live wal-index maintenance.**
  Closed by 24-e: read-only wal-index inspection
  (header, duplicate, read marks, salt/mxFrame
  cross-check against the `-wal`), classification
  (`absent`/`current`/`stale-invalid`/`stale-salt`/
  `stale-beyond-wal`), and explicit removal of a
  provably stale index (`stale-invalid`/`stale-salt`
  only; SQLite rebuilds it on next open). Still named,
  one item with these sub-tails: live maintenance
  itself — POSIX byte-range locks, the hash table, and
  read-mark updates while a foreign connection is open;
  writing beside a live foreign connection still refuses
  by name; `stale-beyond-wal` is reported, not
  auto-recovered (a writer mid-append is not excluded).
  Also blocks stage 4.
- 6.2. **Constant-time audit beyond fixed comparisons.**
  Closed by 24-e: the audit itself (TLS
  finished/binders/PSK/cookie, QUIC tags/tokens, TSIG,
  SCRAM, SigV4, registry tokens already compared
  constant-time) plus its two gaps — MQTT broker
  username no longer short-circuits the password
  compare, and HTTP Basic/bearer gained constant-time
  check helpers. Still named, one item with these
  sub-tails: bignum / scalar-multiplication timing
  (double-and-add in RSA/EC paths) and any codegen-level
  side-channel guarantee; the comparisons are
  constant-time at source level only. Also blocks
  stage 2.
- 6.3. **[declared]** Ed448 is TLS 1.3-only (not offered
  in TLS 1.2). By design, not work owed.

## Stage 5 — 3 true, 1 declared

Latest list: closure20-b, repeated verbatim since
closure13-stage47 and untouched by batches 21–24. All
three true items are compiler-core umbrellas, not small
surfaces: the latest lists never decomposed them, so
the exact count is 3 named umbrellas whose internal
size the docs do not currently enumerate. A batch-25
track on any of them must probe and decompose first,
and report which sub-tails it closed, before any
umbrella is claimed closed.

- 5.1. **Self-host langtools parity tail** — full parity
  of `selfhost/parser.yev` + `checker.yev` +
  `compiler.yev` with the Stage 0 langtools surface.
  Last documented decomposition is
  `docs/closure10-selfhost.md` (associated types,
  `Array<T,N>` length checking, boxed `dyn Trait`,
  `Int128`/`UInt128`/`Float16`, RAII destructors,
  static/lazy fields on generic owners and generic
  companion objects, rich-import visibility restriction,
  lazy `@derive` exposing the hidden cache field,
  static-field visibility, the `impl List` subset
  limit), narrowed since by closure17-a (variadic
  macros, `@deprecated` parity), closure18-a
  (fixed-point inference forms), closure19-e/20-e
  (bound operators, impl-block bound scopes, call-depth
  guard) — and widened in one place by batch 24: 24-a
  closed Stage 0's macro-sibling-under-names/alias-import
  remainder, which closure17-a had kept in parity, so
  the self-host tools are now behind Stage 0 there.
  The closure10 list is a re-probe checklist, not a
  confirmed current sub-count; it is not added to the 3.
- 5.2. **Checker gradual-typing gaps** — Stage 0
  rejections the self-host checker still accepts.
  Closure10 closed the five then named (unknown enum
  variant, unknown associated name, trait-impl signature
  mismatch, nested generic bound violation, field access
  on a primitive); which gaps remain is not enumerated
  in any later doc, so this umbrella's current contents
  are unprobed, not zero.
- 5.3. **Imported-body rechecking** — closure10
  implemented transitive imported-body rechecking
  (including `pkg:` entries) in the self-host checker;
  the tails it left named were imported-body errors
  carrying line:col with no imported filename prefix,
  and the self-host parser accepting an imported file
  with a syntax error the checker/compiler/Stage 0
  reject. No later doc closes or re-probes them, and
  batch 24 touched no `selfhost/` file, so they stand
  as the documented contents of this umbrella.
- 5.4. **[declared]** HTTP/2 0-RTT early data is never
  sent, by design. Not work owed. (The older
  closure-stage5 device/external surfaces — OS
  accessibility bridges, on-phone HTTP/2 proof — remain
  deferred device proof, last as ordered, and are not
  in the latest remainder list or this count.)

## Stage 10 — 3 true, 0 declared, 2 excluded groups

Latest list: closure20-c ("Mixed byte/Unicode NFA,
POSIX tag DFA and worst-case search shape remain named
remainders"), unchanged since closure19-c closed
Turkish/Azeri locale folding; batches 21–24 touched no
regex unit. All three are regex-engine work.

- 10.1. **Regex mixed byte/Unicode NFA** — one NFA
  mixing byte-mode and Unicode-mode parts; today the
  byte engines (`std/regex_bytes.yev`, the `(?-u)`
  dispatcher route) and the Unicode engine are separate
  surfaces.
- 10.2. **Regex POSIX tag DFA** — POSIX
  submatch-longest captures are currently an exhaustive
  NFA walk with a step budget (`complete` is false when
  the budget is exhausted, so a truncated answer is
  never presented as the POSIX answer); worst case is
  exponential in pathological patterns. The named
  remainder is the tag-DFA construction that removes
  that shape.
- 10.3. **Regex worst-case search shape** — search tries
  each start position with a separate simulation,
  O(text² × states) worst case; the named remainder is
  the single-pass search shape that removes the
  quadratic factor.
- Excluded, not in the closable count: DNS GSS-API stack
  for TKEY (external; token ferrying only today), and
  camera/location/haptics OS adapters plus phone proof
  (device, last as ordered).

## What this means for batch 25

Stage 6 (2) remains the closest of the three by named
count, then stages 5 and 10 (3 each) — but the counts
are not like-for-like effort: stage 6's two are narrowed
tails with a full-closure caveat, stage 5's three are
undecomposed compiler-core umbrellas, and stage 10's
three are each a regex-engine construction. No counter
moves on this audit: 118 std units, 5 complete in full
here, 30 complete except device proof, chapters 0/31,
no stage closed. Blocked, untouched: `yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`.
