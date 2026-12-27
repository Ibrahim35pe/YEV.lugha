# Closure batch 32 track E — exact recount after the 6 approved items

Base `9ac2347` (batch 31 merged), branch `closure32-e`,
worktree `~/workspace/yev-wt32e`. Audit only: no code, no
new std units, no push. Blocked untouched (`yev.net`
runtime UTS #46/DNSSEC, `yev.device`/`yev.media`,
self-host). Phone/device proof last.

Assumption given for this track: the other batch-32 tracks
close the 6 approved items — the named closable-here server
tails of `docs/closure31-d.md`, counted as six:
(1) graceful shutdown for TLS/concurrent variants,
(2) statistics for TLS/concurrent variants,
(3) total request deadline (slow-drip),
(4) streaming over TLS/HTTP/2 + streaming static-file bodies,
(5) per-peer rate limiting inside the router path,
(6) automatic `Date` emission.
This track does not verify those tracks; the recount below
is post-assumption. At `9ac2347` alone those 6 are open
component sub-tails (see below), not stage items.

## Headline recount (post-assumption)

- **118 std units, 5 complete in full here** (collections,
  time, data/json, localization, text), **31 complete
  except deferred device proof** (30 + Graphics 3D,
  batch 31), **chapters 0/31**, **no stage 1–13 fully
  closed** in the documents' full sense.
- Stage closable-here: **6 total, 6 blocked, 0 unblocked**
  — unchanged by the 6 server closures, because those
  tails were component sub-surfaces, never stage-counted
  (same counting rule as batches 24–31: each named stage
  surface once; sub-surfaces of one component are named
  tails, not stage items). Closing them moves the server
  component's closable-here tails **6 → 0**, not any stage.
- Ten stages at 0 closable-here; stages 1/4/5 hold only
  blocked self-host items. 0 unblocked is not a closed
  stage and not a complete component.

## Exact stage table (post-assumption)

| Stage | Closable here | of which blocked | Declared | Excluded (device/external/hosted) |
|---|---|---|---|---|
| 1 | 4 | 4 | 0 | blocked `yev.net`/`yev.device`/`yev.media` |
| 2 | 0 | 0 | 1 (0-RTT) | self-host actor parity (blocked); AArch64/device |
| 3 | 0 | 0 | 0 | GPU; hosted registry/mail/witness/OAuth; camera/playback device |
| 4 | 1 | 1 | 0 | device/phone; matchmaking (application); geo data/services |
| 5 | 1 | 1 | 4 | AArch64 device-run |
| 6 | 0 | 0 | 2 (Ed448 TLS 1.3-only; reader slot 1) | codegen/hardware constant-time; AArch64 device-run |
| 7 | 0 | 0 | 0 | hosted registry/accounts |
| 8 | 0 | 0 | 0 | device sensors/display/input + phone |
| 9 | 0 | 0 | 11 | D1–D5; macOS/Windows sandbox application |
| 10 | 0 | 0 | 0 | DNS GSS-API stack; camera/location/haptics + phone |
| 11 | 0 | 0 | 0 | blocked runtime UTS #46/DNSSEC; device adapters; iOS/Play/FCM |
| 12 | 0 | 0 | 0 | maps/contacts adapters + device |
| 13 | 0 | 0 | 0 | video/sensors adapters + device |
| **Total** | **6** | **6** | **18** | **unblocked closable: 0** |

Per-stage remainders by name (unchanged from
`closure30-audit.md`/`closure31-audit.md`, re-verified
against batch-31 docs):

- **Stage 1 (4, blocked):** self-host `dyn Trait` tails;
  self-host unused generic templates unchecked;
  compound-assignment place base evaluated twice;
  operator-method overload choice by table entry.
- **Stage 4 (1, blocked):** inheritance self-host parity.
  Sub-limits never stage-counted: SQLite writer-handle
  materialisation, TURN IPv6/TCP/TLS/ICE, cluster
  TLS/relay/shared groups, SNI PLUS auto-derivation, FTS
  categories/languageid/compress/order/special-insert.
- **Stage 5 (1, blocked, 4 declared):** self-host parity
  umbrella. Declared: `dyn`+associated type without
  binding/constraint/default = E205; Array/List printing
  E102; generic trait methods not dispatchable via `dyn`
  (E205); trait method override/redeclaration E101.
  Sub-tail: generic associated functions unsupported.
- **Stages 2,3,6,7,8,9,10,11,12,13 (0):** declared and
  excluded items as tabled; named sub-tails remain inside
  components (audio Layer I/II/free-format/CRC, decimal
  20000-digit cap refusal, CommonMark example 611 GFM
  extension, plugin/cloud/debugger tails below) — exactly
  why 0 stage tails ≠ component completeness.

## Counter after the 6 closures: unchanged, by name

Server stays **(3) partial** even with its closable tails
at 0: remaining are §20.17 governance gates (proven need,
API stability, dependency/licensing/security policy),
containers/hosted deployment, public TLS certificates,
WAN/load proof, and AArch64/device-run proof
(`closure31-d.md`). (2) allows only deferred device
proof; governance + hosting are not device proof — same
reason Package and geo stayed (3). Promoting server, geo,
or vision now would redefine the counter; refused.

(1) = 5 and (2) = 31 lists are as named in
`closure30-audit.md` plus Graphics 3D (`closure31-a.md`).
No demotion: batch 31/32 work only added logic.

## Counter candidates next, ranked honestly

Components at 0 closable-here tails but blocked from (2)
by non-device remainders — code alone cannot promote
them; each needs a policy/external decision by Ibrahim:

1. **Server** — 0 closable after batch 32; blockers:
   §20.17 gates + hosted/containers/certs/WAN. Closest.
2. **Geo** — 0 closable (`closure31-b.md`); blockers:
   §20.17 gates + external datasets/services (timezone
   polygons, gazetteer, tiles, routing, CRS registry).
3. **Vision** — 0 closable in unit (`closure31-c.md`);
   blockers: gates + trained models/OCR/face detection +
   blocked device/media remainders.
4. **Package** — blockers: no public hosted registry
   instance (external/hosting).

Components with closable-here logic tails still open —
these are the next real code work, each needing a
per-component enumeration audit (batch-31 method) before
any promotion claim:

5. **Plugin** (ch.18 engine): isolated plugins are
   self-contained, no imports, one entry per plugin
   (`closure27-b.md`) — 2 closable tails; then only
   macOS/Windows sandbox layers (platform/device stage).
   Best next candidate: small, bounded, no external data.
6. **Cloud** (ch.18 + 20.17): batch one attempt round —
   no retries/redirects; HTTP/1.1 fallback sequential;
   very large bodies not interleaved (`closure27-e.md`)
   — 3 closable tails; then §20.17 gates + real cloud
   endpoints external.
7. **Debugger** (ch.18): shared `&self`/`&param` fields
   unsettable, inherited fields may not be settable,
   trace return captured before defers, `debug_render`
   self-host parity absent (blocked track)
   (`closure27-e.md`) — closable tails exist but the
   blocked parity item caps it at (3) regardless.
8. **Game** (20.17): never re-enumerated item-by-item
   since batch 16; signaling/matchmaking is application
   work (`closure28-d.md`), TURN sub-tails remain.
   Enumeration audit first, promotion unknown.
9. **Audio/Media** (20.17/ch.18): MP3 Layer I/II,
   free-format, CRC verification; AAC profile tails
   (`closure29-a.md`) — closable, but blocked
   `yev.device`/`yev.media` track caps Media at (3).
10. **AI/ML** (ch.18 + 20.17): GPU/large-model runtime
    absent, external; decision/state logic only.
11. **Compiler/Runtime/Memory/Build/Diagnostics/Native
    Bridge/Network/Device/Assembler/Linker/ABI/Native
    Backend**: blocked self-host / `yev.net` /
    `yev.device`/`yev.media`, iOS/macOS/Windows layers,
    AArch64 not device-run. No code path here until
    unblocked.

Recommended next batch order: Plugin enumeration +
tails (5), Cloud tails (6), Game enumeration audit (8),
Audio tails (9, knowing Media stays (3)). Server/geo/
vision/package promotion is a decision for Ibrahim
(settle §20.17 gates / hosting / datasets), not code.

## Verification

`scripts/check_closure32_e.py` asserts: stage table
parses to 6 closable / 6 blocked / 0 unblocked with
stages 2,3,6,7,8,9,10,11,12,13 at zero; the 6 approved
items are named in `closure31-d.md`; counter strings
(118 / 5 / 31 / 0/31); candidate evidence strings exist
in `closure27-b.md`, `closure27-e.md`, `closure28-d.md`,
`closure29-a.md`, `closure31-b/c/d.md`; 118 std units.
**21/21 passed.**
No code changed, so no cargo run. No push.
