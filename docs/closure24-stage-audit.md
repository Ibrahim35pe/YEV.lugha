# Closure batch 24 track E — stage 9 recount + next-stage audit

Base `afb4666` (closure batch 23, both rounds, merged),
branch `closure24-e`, worktree `~/workspace/yev-wt24e`.
Additions only, no new std units, no push. Blocked tracks
untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Counters at base, unchanged by this audit: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**

## 1. Stage 9 remaining BEFORE batch 24 — exact recount

Sources, exhaustively: the remainder sections of
`docs/closure23-a.md` … `docs/closure23-e.md` and
`docs/closure23r2-a.md` … `docs/closure23r2-e.md`,
reconciled against `docs/closure23-stage9-audit.md` (the
before-batch-23 count: 38 = 23 true + 10 [declared] +
5 device/external/hosted D1–D5). Counting rule as in that
audit: each named surface once; sub-examples of one
surface are one item; **[declared]** is a by-design limit,
not work owed; D1–D5 need a device, a real window, or
hosting.

**35 remaining items: 21 true remainders, 9 [declared]
limits, and 5 device/external/hosted (D1–D5).** Of the
21 true, 20 are closable here and 1 is platform-external
(P1, a non-Linux sandbox cannot be built or proven on
this Linux machine). Itemised:

### Formatter / LSP — 0 true, 2 declared (23-a, 23r2-a)

23r2-a ends at **0 named remainders** on the audited
comment-placement surface (its 14 groups, incl. the two
23-a left, all closed).

- F1. **[declared]** Canonicalizations print as written
  by design (`interface` → `trait`, `record` → `struct`
  with `@derive`, interpolated strings, modifier order,
  inserted trailing commas, dropped redundant
  semicolons, …) — one surface, as counted before.
- F2. **[declared]** One unbreakable long element
  (literal/comment) stays over 100 columns; wrapping
  never splits it.

(The before-23 declared F5, pattern-alignment fallback,
was closed by 23-a's total token alignment.)

### Packages — 4 true, 1 declared (23-b, 23r2-b)

- P1. The build-script OS sandbox is Linux-only here
  (Landlock+seccomp+namespaces); macOS/Windows have no
  layer and are reported unsandboxed. Platform-external.
- P2. Landlock rights newer than the known ABI set are
  not handled.
- P3. A dist-tag requirement beside a host-matching
  target requirement cannot be proven incompatible
  without a registry and keeps the old resolution
  behaviour.
- P4. Checking an entry before its build script has run
  reports the missing generated file.
- P5. **[declared]** Dev-dependencies of non-root
  packages never participate (cargo's rule).

### Plain imports / loader — 7 true, 0 declared (23-c, 23r2-c)

- I1. Only a qualified reference pins its file's
  overload; a plain reference inside a defining or
  importing file (incl. macro bodies and contract
  clauses) resolves through the global plain overload
  set.
- I2. A qualified reference inside a macro defined in
  one file and expanded in another that does not import
  the qualifier (macro-scope limitation).
- I3. A names-imported declaration is not re-exportable
  under its renamed name.
- I4. `@deprecated`/`@must_use` records are keyed by
  function name, so same-file overloads share one record
  (the cross-file pinned case is exact).
- I5. `pure` validation is syntactic and pre-selection:
  a plain call from a `pure fn` is accepted when any
  overload of that name is pure.
- I6. Reflection type arguments are parsed, displayed
  and arity-checked but not type-checked.
- I7. `yevc fmt` validates a single file without its
  imports, so an imported macro invocation or imported
  reflection type is refused by the validator.

(The before-23 declared I5, sanitized hyphen qualifier,
is superseded: 23r2-c made `core-lib::name` itself work.)

### Format units — 15 (10 true + 5 declared; 23-d/e, 23r2-d/e)

url / ini / random / encoding: **0** (23-e closed their
last named tails and named none new).

- U1. xml: deterministic (1-unambiguous) content models
  are not checked; an ambiguous model is accepted and
  matched.
- U2. xml: `xml:space`/`xml:lang`/`xml:id` special
  attribute rules are not enforced.
- U3. xml: standalone-declaration consistency with an
  external subset is not enforced.
- U4. xml: each declared ATTLIST default must fit
  `max_expanded` on its own (resolving materialises it).
- U5. xml: declaration whitespace grammar is lenient
  (the tokeniser skips whitespace the grammar requires).
- U6. **[declared]** xml: no external DTD subset /
  unparsed entities are refused, nothing is fetched, so
  ENTITY/ENTITIES validity can never be satisfied here.
- U7. decimal: fractional-exponent power and
  exp/ln/log10 are accurate to guard precision, not
  correctly rounded like libmpdec.
- U8. decimal: traps/flags are not modelled; the
  surface is traps-off semantics throughout.
- U9. decimal: the older renderers print a
  far-negative-exponent zero in full (use
  `decimalx_to_string_python`) — carried from 23-d,
  closed by neither round.
- U10. **[declared]** decimal: resource caps
  (precision ≤ 10000, |Emin|/|Emax| ≤ 1000000, exact-
  intermediate ceilings, parse exponent cap) — one
  surface, as resource caps were counted before.
- U11. hash: the non-registry checksums (crc32/crc32c,
  fnv1a, adler32) are one-shot only.
- U12. hash: ParallelHash stream finalisation is
  consuming (finalise once).
- U13. **[declared]** hash: output/parameter caps
  (Keccak squeeze 1 MiB per call, TupleHash/
  ParallelHash/KMAC 64 MiB, BLAKE2b node_offset < 2^63,
  SipHash rounds ≤ 16) — one surface.
- U14. **[declared]** hash: scrypt/Argon2 live in
  `std/security.yev` where the documents put them, not
  duplicated in the hash unit.
- U15. **[declared]** toml: a caller-chosen cap remains
  wherever a bigint result is materialised (digit/byte/
  exponent/step ceilings); work follows the cap used.

(The before-23 declared U8, keyed registry
BLAKE2-only, was superseded by 23-d's HMAC/KMAC
registries; its U11 SHAKE cap is now inside U13.)

### Studio viewer / device-decision / test tooling — 0 true, 1 declared

S1 (build/optional pin visibility) was closed by 23-b.
Device-decision and test-tooling re-audits in the
before-23 audit found no closable tail and neither round
named a new one.

- S1. **[declared]** The Studio viewer fetches nothing;
  it verifies only bytes the user supplies.

### Device/external/hosted — 5 (unchanged)

- D1. Biometric OS adapters + phone proof.
- D2. Photo gallery/picker adapters + phone proof.
- D3. Media-session OS adapters + phone proof.
- D4. Studio lockfile UI real-window/device proof.
- D5. Hosted public registry instance.

### Reconciliation

Before batch 23: 38 = 23 true + 10 declared + 5 D.
Batch 23 + round 2 closed all **23** named true
remainders (formatter 2+12 audit groups, packages
5+1+3, plain imports 4+3, format 11+6, Studio S1 —
group counts as itemised in the track docs; the audit
groups discovered inside the batch are not in the 23).
The rounds named **21 new true remainders** beyond them
(packages 4, plain imports 7, format 10) — smaller
tails of the same surfaces, honestly not zero. Declared:
10 − 3 superseded/closed (pattern fallback, keyed
registry, hyphen qualifier) + 2 newly named (decimal
caps U10, scrypt/Argon2 location U14) = **9**.
38 − 23 + 21 − 1 = **35 = 21 true + 9 declared + 5 D**.
Stage 9 is not closed.

## 2. Stages 1–8, 10–13 — closable-here counts

Sources: `docs/CLOSURE_PASS.md` (stage table and batch
entries through batch 23), the per-stage docs
`docs/closure*-stage*.md`, and `docs/SPEC_COVERAGE.md`,
reconciled against the later grouped remainder lists
that supersede them (batches 15–20 track docs; batches
21–23 touched stage 9 only, so other stages stand as
batch 20 left them). SPEC_COVERAGE and the early stage
docs are stale snapshots — items they name that later
batches closed are counted closed, never double-counted.
Counting rule: named surfaces in the latest remainder
list for the stage, each once; a surface shared by two
stages (QUIC/DNS in 12+13, constant-time in 2+6) counts
in each stage it blocks; [declared], device, hosting
and other external items are listed but excluded from
the closable-here count. This counts *named* remainders,
not spec-chapter completeness (chapters remain 0/31).

| Stage | Closable here | Named remainders (closable) | Excluded |
|---|---|---|---|
| 1 | 4 | self-host `dyn Trait`; self-host unused generic templates unchecked; compound-assignment place base evaluated twice; operator-method overload choice by table entry (20-e) | blocked `yev.net` UTS #46/DNSSEC, `yev.device/media` |
| 2 | 5 | Markdown emoji shortcode subset; official CommonMark suite proof; TLS constant-time audit; actor `brutal_kill`; actor panic ends process (20-a) | 0-RTT never sent [declared] |
| 3 | 7 | vision descriptor spacing; MP3/AAC PCM decoding; libFLAC-exact encoder search; ML higher derivatives; ML training execution; ONNX Cast-to-string last digits; ONNX bool cast `1`/`0` (20-a, 14-stage123) | GPU; registry hosted/mail/witness/OAuth/advisory-sync (external); camera/playback device |
| 4 | 12 | SQLite FTS index DML; `-shm` wal-index; whole-image storage; snapshot view materialisation; recursive-CTE row cap; MQTT clustering; bridge PLUS binding auto-derivation; game TURN; hole-punch orchestration; geo Feature properties preserved; inheritance self-host parity; separately-compiled vtable ABI (20-b) | matchmaking (application); geo data/services (external) |
| 5 | 3 | self-host langtools parity tail; checker gradual-typing gaps; imported-body rechecking (20-b) | HTTP/2 0-RTT [declared] |
| 6 | **2** | SQLite `-shm` live maintenance; constant-time audit beyond fixed comparisons (20-b) | Ed448 TLS 1.3-only [declared] |
| 7 | 5 | JPEG SOF11; JPEG hierarchical; JPEG progressive-arithmetic encoder; plugin runtime isolation; contracts loop/invariant proving (20-b) | registry hosted/accounts (external) |
| 8 | 8 | cloud pooled concurrent multiplexing; live mTLS+h2 proof; debugger generator methods; per-thread event identity; `self`/reference-param `set`; trace method-exit return value; generic return-only type parameter; generic value rendering `<T>` (16-c, 17-c, 18-d, 20-c) | device sensors/display/input + phone proof |
| 10 | 3 | regex mixed byte/Unicode NFA; regex POSIX tag DFA; regex worst-case search shape (20-c) | DNS GSS-API stack (external, token ferrying only); camera/location/haptics adapters + phone |
| 11 | 6 | runtime NSS; getaddrinfo sorting; unbound-socket V6ONLY; batch recv senders; Happy Eyeballs error aggregation; self-host builtin parity (closure-stage11, not closed since) | blocked runtime UTS #46/DNSSEC; secure_storage/files_share/Android adapters + device; iOS/Play/FCM (external) |
| 12 | 4 | QUIC live connection loop adopting loss/CC decisions; ECN marking on a live socket; DNS Ed448 signing; Kerberos stack for TKEY (20-d) | maps/contacts adapters + device |
| 13 | 4 | same QUIC/DNS four as stage 12 (20-d) | video/sensors adapters + device |

## 3. Next closest stage: 6

**Stage 6, with 2 named closable-here remainders**, is
the next closest after stage 9 (stage 5 and 10 have 3
each, but theirs are compiler-core / regex-engine work;
stage 6's two are the smallest surfaces left anywhere).
Neither stage-6 item is honestly closable *in full*
here — live `-shm` maintenance needs POSIX byte-range
locking against a concurrent foreign connection, and a
full constant-time guarantee needs codegen-level audit —
so this track closes their smallest named tails without
spreading (see `docs/closure24-e.md`):

- `-shm`: read-only wal-index inspection (header,
  duplicate, read marks, salt/mxFrame cross-check) plus
  removal of a *provably stale* index (invalid header or
  foreign salts), which previously blocked writes
  forever with no way to tell it from a live one. Live
  maintenance remains named.
- Constant-time: the audit found secret comparisons
  already constant-time (TLS finished/binders/PSK/cookie,
  QUIC tags/tokens, TSIG, SCRAM, SigV4, registry tokens)
  except two short-circuits — MQTT broker username
  skipping the password compare, and no constant-time
  check helper for HTTP Basic/bearer credentials. Both
  are fixed/added. Bignum/scalar-multiplication timing
  remains named.

After this track stage 6 still has the same 2 named
remainders, narrowed; no stage is closed and no counter
moves.
