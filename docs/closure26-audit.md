# Closure batch 26 track E — stage 9 tails + exact audit recount

Base `3bd8f89` (closure batch 25 merged), branch
`closure26-e`, worktree `~/workspace/yev-wt26e`,
backup bundle
`~/workspace/backups-2026-12-27-yev-batch26e/yev-3bd8f89.bundle`.
Additions only, no new std units, no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.
This recount is at base plus this track only;
parallel batch-26 tracks are not included.

Counters, unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.**

Evidence: `scripts/check_closure26_e.py` — **46/46**
(loader fixtures + xml deferred-default cases),
outside trial `examples/closure26_e.yev`.
Regressions and `cargo test` are recorded at the
end of this document.

## Stage 9 tails closed here

### 1. `pub import "x" as alias;` — alias re-export

Closure24-a left this refused by the parser. It now
works end to end (`ImportKind::ReexportAlias` in
parser/formatter, `ScannedKind::ReexportAlias` in
the loader): the declaring file uses `alias::name`
as with a plain alias import, and importers of the
declaring file reach the same rich copy as
`alias::name` — function (overloads included),
const, type with methods, and macro (sibling macro
and sibling declaration references bind the copy).
Plain names are not brought in. A plain
`pub import` of the declaring file re-exports the
alias further; a private import does not. The
contract seed merges under the `alias$` owners.
Hyphenated aliases and `if cfg` forms work; the
formatter preserves the form idempotently.

Found while probing, also closed: two files
alias-importing (or alias-re-exporting) one entry
under one alias emitted the `alias$` copy twice
and died in the assembler with a duplicate label
(pre-existing for plain alias imports too). Alias
copies are now deduplicated by (entry, sanitized
alias), snapshot-restored across rich subtrees so
a copy renamed again by an outer rich import does
not count as emitted.

Still named, not claimed: a chained qualifier
through a rich import of the declaring file
(`import "mid.yev" as m;` then `m::lib::helper()`)
is refused as an unknown name; two *different*
entries re-exported under one alias collide as a
duplicate overload naming the mangled `lib$helper`
(the qualifier is genuinely ambiguous, the message
leaks the internal name); self-host langtools
parity for the new form is not proven here (it
belongs to the stage-5 parity tail).

### 2. xml deferred ATTLIST defaults

Closure24-c left two tails in `std/xml.yev`'s strict
surface; both are closed without materialising a
default past `max_expanded` and without charging
it (`expanded:0` in every check case):

- **Legality shape.** The entity summary now also
  carries the collapsed token shape (every
  non-space byte a name char, first token starts
  with a name-start byte, every later token does
  too, collapsed internal space count). A deferred
  NMTOKEN/NMTOKENS/IDREF/IDREFS default's legality
  is decided exactly from that summary: a legal
  100-`x` NMTOKEN default past a 50 cap is now
  valid (closure24-c reported it unestablishable),
  a bad char, an internal space in NMTOKEN, and a
  digit-started IDREF/IDREFS token are validity
  errors naming the attribute.
- **`#FIXED` past the cap.** An instance carrying
  the attribute no longer fails the parse. The
  deferred default is compared by streaming
  expansion against the instance value (collapsed
  form for tokenized types, raw expansion for
  CDATA): fed bytes compare in place, space-only
  entities prune by summary, an entity whose core
  would pass the target length mismatches without
  being walked, so work is bounded by the instance
  length plus the entity graph, never the expanded
  size. Unequal instance values are recorded and
  reported by the validity pass; an instance that
  would *take* the default still fails against the
  cap, as any applied default does.

Still named: exact-match deferred legality
(enumeration/NOTATION/ENTITY/ENTITIES) when size
alone does not decide it remains reported
unestablishable past the cap, and nothing is
fetched, ever (external subset/entities), as
before. `scripts/check_closure24_c.py` expectations
for the two superseded cases were updated.

## Exact recount, all stages

Method as in the batch-24/25 audits: sources are
`docs/closure24-stage-audit.md` (before-batch-24
counts), the batch-24 track docs (stage 9),
`docs/closure25-audit.md` plus the batch-25 track
docs (stages 6/5/10), and this track. Each named
surface once; sub-examples of one surface are one
item; **[declared]** is by design, not work owed;
device/external/hosted items are listed but
excluded from the closable-here count; a surface
shared by two stages counts in each stage it
blocks. This counts *named* remainders, not
spec-chapter completeness (chapters remain 0/31).

| Stage | Closable here | Declared | Excluded (device/external) |
|---|---|---|---|
| 1 | 4 | 0 | blocked `yev.net`/`yev.device`/`yev.media` |
| 2 | 5 | 1 (0-RTT) | — |
| 3 | 7 | 0 | GPU; hosted registry/mail/witness/OAuth; camera/playback device |
| 4 | 14 | 0 | matchmaking (application); geo data/services |
| 5 | 14 | 1 (0-RTT) | — |
| 6 | 3 | 1 (Ed448) | codegen/hardware constant-time |
| 7 | 5 | 0 | hosted registry/accounts |
| 8 | 8 | 0 | device sensors/display/input + phone |
| 9 | 13 | 9 | D1–D5 (below); macOS/Windows sandbox layers |
| 10 | 0 | 0 | DNS GSS-API stack; camera/location/haptics + phone |
| 11 | 6 | 0 | blocked runtime UTS #46/DNSSEC; device adapters; iOS/Play/FCM |
| 12 | 4 | 0 | maps/contacts adapters + device |
| 13 | 4 | 0 | video/sensors adapters + device |

Per-stage named remainders, closable here:

- **Stage 1 (4, narrowed):** self-host `dyn Trait`
  tails (copyable wrapper, generic traits/methods
  and `Self`-mentioning signatures E205, untyped
  coercion not inferred — closure25-c; the boxed
  form itself closed there); self-host unused
  generic templates unchecked; compound-assignment
  place base evaluated twice; operator-method
  overload choice by table entry.
- **Stage 2 (5, narrowed):** Markdown emoji
  shortcode subset; official CommonMark suite
  proof; TLS constant-time item narrowed by
  closure25-b to AES S-box table lookups and
  bit-serial GHASH (codegen/hardware constant-time
  excluded above); actor `brutal_kill`; actor panic
  ends process.
- **Stage 3 (7, unchanged):** vision descriptor
  spacing; MP3/AAC PCM decoding; libFLAC-exact
  encoder search; ML higher derivatives; ML
  training execution; ONNX Cast-to-string last
  digits; ONNX bool cast `1`/`0`.
- **Stage 4 (14):** the 11 left after closure25-a
  closed the `-shm` wal-index item (SQLite FTS
  index DML; whole-image storage; snapshot view
  materialisation; recursive-CTE row cap; MQTT
  clustering; bridge PLUS binding auto-derivation;
  game TURN; hole-punch orchestration; geo Feature
  properties preserved; inheritance self-host
  parity; separately-compiled vtable ABI), plus
  closure25-a's three new closable `-shm` tails,
  shared with stage 6: lock waits never block (no
  busy-timeout retry); a YEV reader handle does not
  register a read mark; a big-endian wal-index is
  rebuilt rather than maintained in place. (Its
  fourth tail, AArch64 fd builtins assemble-only,
  is deferred device proof.)
- **Stage 5 (14):** closure25-c's ten named
  remainders — `Int128`/`UInt128`/`Float16` in the
  self-host tools; RAII destructors; compiler
  `impl List` / std-core subset; Array length
  through variables/untyped positions (plus
  imported `Array` shadowing); associated-type
  tails (gradual placeholder compatibility,
  generic-owner/inherited/`dyn` forms unproven);
  `dyn Trait` tails (shared with stage 1);
  rich-import visibility conservative scan;
  compiler accepting an unknown function in a
  never-instantiated generic template; compiler
  imported syntax errors with balanced delimiters
  reporting at the merged position; lazy-field
  `@derive(Serialize, Deserialize)` broken in
  Stage 0 itself — plus its four further Stage 0
  defects found while probing (grouped-plus-plain
  import assembler crash; `@derive(Eq)` nested-list
  runtime crash; self-compiled `tailrec` stack
  overflow; `check_closure_langtools2.py`
  rich-import failure in `std/core.yev`). The three
  umbrellas of the batch-24 count are decomposed
  into these; none is closed.
- **Stage 6 (3):** both batch-24 remainders closed
  in batch 25 (live `-shm` maintenance,
  closure25-a; bignum/scalar constant-time at
  source level, closure25-b). Remaining are the
  three new `-shm` tails shared with stage 4
  (above). Ed448 TLS 1.3-only [declared];
  codegen/hardware constant-time is not closable
  here and is excluded, not claimed.
- **Stage 7 (5, unchanged):** JPEG SOF11; JPEG
  hierarchical; JPEG progressive-arithmetic
  encoder; plugin runtime isolation; contracts
  loop/invariant proving.
- **Stage 8 (8, unchanged):** cloud pooled
  concurrent multiplexing; live mTLS+h2 proof;
  debugger generator methods; per-thread event
  identity; `self`/reference-param `set`; trace
  method-exit return value; generic return-only
  type parameter; generic value rendering `<T>`.
- **Stage 9 (13 true, 9 declared, D1–D5):**
  before this track 15 true (batch 24's remainder
  lists; batch 25 did not touch stage 9); this
  track closed the alias re-export and the
  `#FIXED`-past-cap items and narrowed deferred
  legality, and named one new tail, net **13**:
  1. pinning restart cap (256 pinned/forced names;
     more distinct pinned names stay unpinned);
  2. plain type/const/macro name collisions keep
     first-provider/mangling semantics;
  3. annotations on trait methods unsupported;
  4. purity surface (no `pure` trait-method form,
     `dyn Trait` call from `pure fn` refused,
     closure-parameter purity untracked);
  5. reflection plain form on a generic type
     accepted without type-argument checking;
  6. `yevc fmt` refuses an imported macro/reflection
     type from an import that does not resolve;
  7. alias re-export chained qualifier through a
     rich import (`m::lib::name`) refused, and
     same-alias different-entry collision message
     leaking the mangled name (new, this track);
  8. Landlock ABIs newer than 10 unhandled until
     they exist (reported `landlockN~10`);
  9. dist-tag proof needs a resolvable channel;
     optional/target-only dist-tag declarations
     keep pinning unproven;
  10. `yevc check` uses existing generated output
      as it stands (staleness not regenerated);
  11. xml exact-match deferred legality
      (enumeration/NOTATION/ENTITY/ENTITIES) past
      the cap when size does not decide it;
  12. decimal Ziv loop pathological rounding-
      boundary case (libmpdec exact boundary
      analysis not replicated);
  13. decimal plain renderer materialises a
      wide exponent (Python-style renderer is the
      safe form; high-precision transcendentals
      correct but slow is the same surface's
      performance face).
  Declared (9): formatter canonicalizations print
  as written; one unbreakable long element stays
  over 100 columns; dev-dependencies of non-root
  packages never participate; Studio viewer fetches
  nothing; xml fetches nothing (external subset/
  entities refused or recorded-not-fetched);
  decimal wide resource caps; hash wide output/
  parameter caps (incl. BLAKE2b `node_offset`
  < 2^63); scrypt/Argon2 live in
  `std/security.yev`; toml caller-chosen
  materialisation caps. Device/external/hosted:
  D1 biometric adapters + phone, D2 photo
  gallery/picker + phone, D3 media-session +
  phone, D4 Studio lockfile UI real-window/device
  proof, D5 hosted public registry; plus macOS
  Seatbelt / Windows Job Object+token sandbox
  layers decided and reported but not applied
  until device-tested on those platforms.
- **Stage 10 (0 closable):** all three regex
  remainders closed in closure25-d. Excluded only:
  DNS GSS-API stack for TKEY (external), camera/
  location/haptics adapters + phone proof. The
  stage is not closed; nothing closable here is
  named.
- **Stage 11 (6, narrowed):** runtime NSS;
  getaddrinfo sorting; unbound-socket V6ONLY; batch
  recv senders; Happy Eyeballs error aggregation;
  self-host builtin parity (narrowed by
  closure25-c, its `Int128`/`Float16` face counted
  in stage 5).
- **Stages 12 and 13 (4 each, unchanged, shared):**
  QUIC live connection loop adopting loss/CC
  decisions; ECN marking on a live socket; DNS
  Ed448 signing; Kerberos stack for TKEY.

Closest to closed is stage 10 (0 closable here,
excluded items only), then stage 6 (3, all shared
with stage 4). No stage is closed and no counter
moves: 118 std units, 5 complete in full here, 30
complete except device proof, chapters 0/31.
Blocked, untouched: `yev.net` runtime UTS
#46/DNSSEC, `yev.device`/`yev.media`. Phone/device
proof last.

## Verification

Sequential: `scripts/check_closure26_e.py` **46/46**;
`examples/closure26_e.yev` runs as documented;
regressions `scripts/check_closure24_a.py` **52/52**
and `scripts/check_closure24_c.py` **192/192**
(two expectations updated for the superseded
deferred-default cases above); `cargo test
--release` **145 passed**; `cargo fmt --check`
clean; `cargo clippy --release` 7 warnings, all
pre-existing, none in this track's code. No push.
