# Closure batch 30 track C — full audit recount + counter reclassification

Base `ba89c59` (closure batch 29 merged), branch
`closure30-c`, worktree `~/workspace/yev-wt30c`.
Audit only: no code changes, no new std units, no push.
Blocked content untouched (`selfhost/`, `yev.net`
runtime UTS #46/DNSSEC, `yev.device`/`yev.media`) —
read for counting only. Phone/device proof last.

Assumption given for this track: batch-30 tracks A/B
close the two Stage-0 stage-5 tails named in
`docs/closure29-d.md` (bound associated-type
constraints `T: Iter<Item = Int>`, and `dyn B` to
`dyn A` upcast), leaving only self-host parity
blocked. The table below is post-assumption; at
`ba89c59` alone stage 5 is 3 closable (1 blocked
umbrella + those 2), total 8 closable / 6 blocked /
2 unblocked. This track does not verify A/B.

Counters, re-audited below and **unchanged: 118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**
Why the counter cannot honestly move is stated
precisely in the reclassification section; it is not
a lack of closed work, it is the definition of the
counter plus named remainders on every candidate.

Method (as batch-24/25/26/29 audits): each named
surface once; sub-examples/sub-surfaces of one
surface are one item; **[declared]** is by design,
not work owed; device/external/hosted items are
listed but excluded from closable-here; a surface
shared by two stages counts in each stage it blocks;
blocked items count inside closable-here and in
their own column, so unblocked = closable − blocked.
This counts *named* remainders, not spec-chapter
completeness. Spot-verified in code at `ba89c59`
(`scripts/check_closure30_c.py` asserts symbols,
counts, and the evidence strings cited).

## Exact stage table (post batch-30 A/B assumption)

| Stage | Closable here | of which blocked | Declared | Excluded (device/external/hosted) |
|---|---|---|---|---|
| 1 | 4 | 4 | 0 | blocked `yev.net`/`yev.device`/`yev.media` |
| 2 | 0 | 0 | 1 (0-RTT) | self-host actor parity (blocked Stage 1 track); AArch64/device proof |
| 3 | 0 | 0 | 0 | GPU; hosted registry/mail/witness/OAuth; camera/playback device |
| 4 | 1 | 1 | 0 | device/phone proof; matchmaking (application); geo data/services |
| 5 | 1 | 1 | 4 | AArch64 device-run |
| 6 | 0 | 0 | 2 (Ed448 TLS 1.3-only; reader slot 1 unclaimed) | codegen/hardware constant-time; AArch64 device-run |
| 7 | 0 | 0 | 0 | hosted registry/accounts |
| 8 | 0 | 0 | 0 | device sensors/display/input + phone |
| 9 | 0 | 0 | 11 | D1–D5; macOS/Windows sandbox application |
| 10 | 0 | 0 | 0 | DNS GSS-API stack; camera/location/haptics + phone |
| 11 | 0 | 0 | 0 | blocked runtime UTS #46/DNSSEC; device adapters; iOS/Play/FCM |
| 12 | 0 | 0 | 0 | maps/contacts adapters + device |
| 13 | 0 | 0 | 0 | video/sensors adapters + device |
| **Total** | **6** | **6** | — | **unblocked closable: 0** |

Ten stages at **0 closable-here: 2, 3, 6, 7, 8, 9,
10, 11, 12, 13**. All 6 remaining closable-here
items are blocked: stage 1 (4, self-host), stage 4
(1, inheritance self-host parity), stage 5 (1,
self-host parity umbrella). 0 unblocked closable is
not a closed stage and not a complete component:
declared, device, external/hosted, and named
sub-surface tails remain in every stage.

## Per-stage verification

- **Stage 1 (4, all blocked):** unchanged from
  `closure26-audit.md`/`closure29-audit.md` —
  self-host `dyn Trait` tails; self-host unused
  generic templates unchecked; compound-assignment
  place base evaluated twice; operator-method
  overload choice by table entry. Self-host content,
  not re-probed beyond the documents, by instruction.
- **Stage 2 (0):** official CommonMark 0.31.2 suite
  vendored (`tests/commonmark-0.31.2/spec.json`, 652
  examples), 651/652 exact, sole diff example 611 =
  documented GFM bare-autolink extension
  (`closure28-a`). Declared `0-RTT` stands.
- **Stage 3 (0):** batch 29 closed the last item:
  MP3 PCM synthesis (`audio_mp3_decode` now exists
  in `std/audio.yev`, `closure29-a`, 69/69 vs ffmpeg)
  after AAC-LC (`audio_aac_decode`, `closure28-b`).
  Named sub-tails remain and matter for the counter
  below: free-format streams, Layer I/II, and CRC
  bytes skipped not verified (`closure29-a`); AAC
  profile tails fail closed. GPU/hosted/device
  excluded as before.
- **Stage 4 (1, blocked):** batch 29 closed the
  whole-image read half — paged/lazy reader
  `SqliteLazyDb` in `std/db.yev` (`closure29-c`,
  39/39). Remaining: inheritance self-host parity,
  blocked. Named sub-limits never counted closable:
  writer-handle materialisation for mutation, TURN
  IPv6/TCP/TLS/ICE, cluster TLS/relay/shared groups,
  SNI PLUS auto-derivation, FTS categories/
  languageid/compress/order/special-insert
  (`closure28-d`, `closure29-c`).
- **Stage 5 (1, blocked, 4 declared):** batch 29
  Stage-0 side closed `dyn` associated bindings,
  generic trait methods, trait inheritance, and
  float-to-wide exact 128-bit (`closure29-d`, 42/42);
  batch-30 A/B assumed to close bound associated
  constraints and `dyn` upcast. Remaining closable
  is the blocked self-host parity umbrella (new
  syntax/semantics parity plus the earlier faces:
  `Int128`/`UInt128`/`Float16` in self-host tools,
  compiler `impl List`/std-core subset, RAII/Array/
  associated/`dyn`/visibility/unknown-generic/
  imported-syntax/lazy-serialize parity), counted
  once here, its `dyn` face shared with stage 1.
  Declared (4): `dyn` + associated type without
  binding/constraint/default stays E205 naming the
  fix; Array/List printing stays E102; generic trait
  methods are not dispatchable through `dyn` (E205,
  object safety); trait method override/redeclaration
  is E101. Named sub-tail: generic associated
  functions through a bound are E205 and concrete
  generic associated functions remain unsupported
  (`closure29-d`) — a real limit, counted as
  sub-surface consistently with prior audits, and a
  blocker for any component promotion below.
- **Stage 6 (0):** `-shm` busy timeout
  (`sqlitew_set_busy_timeout`) and reader registration
  (`sqlitew_wal_reader_register`) in
  `std/sqlite_write.yev`, AES source-level
  constant-time (`crypto_aes_sbox_byte` in
  `std/crypto.yev`) — `closure26-a`. Declared:
  Ed448 TLS 1.3-only, reader slot 1. Codegen/hardware
  constant-time excluded.
- **Stage 7 (0):** JPEG SOF11/hierarchical/
  progressive-arithmetic sampled encoders
  (`media_jpeg_encode_lossless_arith_sampled` in
  `std/media.yev`), plugin runtime isolation
  (`std/plugin.yev`), contracts loop/invariant proving
  (`closure27-b`). Sub-tails: isolated plugins are
  self-contained (no imports, one entry); prover
  overflow unmodelled, for-each/non-integer-field/
  constructor invariants report `unproven`. Hosted
  registry/accounts excluded.
- **Stage 8 (0):** cloud pooled multiplexing
  (`http2_client_open_request` in `std/http2.yev`),
  debugger surfaces (`debug_render` in
  `src/debugger.rs`) — `closure27-e`. Sub-tails:
  shared `&self`/`&param` fields unsettable, cloud
  batch one attempt round (no retries/redirects),
  very large bodies not interleaved, trace return
  captured before defers. Device excluded.
- **Stage 9 (0 true, 11 declared):** batch 29 closed
  item 12, decimal Ziv exact boundary, via rigorous
  interval arithmetic (`decimal_transcendental_ziv`
  in `std/decimal.yev`, `closure29-b`, 135/135).
  Honest residue: at the 20000-digit work cap an
  unproven boundary value is refused (None) where
  libmpdec would eventually answer — a resource
  bound, not a wrong answer. 11 declared and D1–D5 +
  macOS/Windows sandbox application unchanged.
- **Stage 10 (0):** regex remainders closed
  (`std/regex.yev`, `std/regex_bytes.yev`,
  `closure25-d`). GSS-API + device excluded.
- **Stage 11 (0):** runtime NSS (`net_nss_hosts` in
  `std/net.yev`), RFC 6724 sorting, unbound sockets,
  batch senders, Happy Eyeballs aggregation
  (`closure27-c`). Blocked runtime UTS #46/DNSSEC,
  device adapters, iOS/Play/FCM excluded.
- **Stages 12 and 13 (0 each):** QUIC live loss/CC
  (`quic_is_persistent_congestion` in `std/quic.yev`),
  ECN live socket, DNS Ed448 alg 16 (`std/dns.yev`),
  Kerberos TKEY (`std/dns_closure11.yev`) —
  `closure26-d`. Adapters + device excluded.

## Counter reclassification (components, by name)

The counter counts *components* enumerated against
the two documents (`docs/CLOSURE_PASS.md` definitions:
(1) every document item implemented and tested here;
(2) logic complete and tested here, only platform
adapter/device proof deferred; (3) named remainders
closable here remain), last named in full in
`docs/closure16-d.md`. It does not count std units:
118 units include split parts of one component
(`dns_*` ×7, `quic_*` ×4, `android_*` ×2, …), so
promoting units would double-count and silently
change the denominator. Re-audited against batches
17–29 evidence:

**(1) Complete in full here: 5, unchanged.**
`yev.collections` (20.3), `yev.time` (20.5),
`yev.data`/`yev.json` (20.8), `yev.localization`
(20.16), `yev.text` (20.2). No sixth component meets
(1): every candidate below has at least one named
remainder, blocked item, or external item.

**(2) Complete except deferred device proof: 30,
unchanged.** 1. `yev.math` 20.4, 2. `yev.core` 20.1,
3. camera, 4. location, 5. haptics, 6. secure_storage,
7. files_share, 8. maps, 9. contacts_calendar,
10. video, 11. sensors, 12. `yev.io` 20.6, 13. State,
14. Animation, 15. `yev.ui` 20.12, 16. `yev.graphics`
20.13, 17. UI engine, 18. Layout, 19. Rendering,
20. Input, 21. `yev.log`/`yev.test` 20.15,
22. `yev.storage`/`yev.db` 20.11, 23. `yev.security`/
`yev.crypto` 20.9, 24. `yev.concurrent` 20.10
(+ ch.13 Task), 25. Navigation, 26. Resource,
27. Accessibility, 28. Observability, 29. docs/examples,
30. Android. None demoted: batches 17–29 only added
logic to these; none gained a named logic remainder.
None added, for the reasons below.

**(3) Partial — named remainders remain.** Chapter 18
engines: Compiler, Runtime, Memory, Package, Build,
Diagnostics, Native Bridge, Network, Media,
Graphics 3D, Device, Plugin, ML, Cloud, Native
Backend, Assembler, Linker, ABI, Debugger (19).
Chapter 20: `yev.net` (20.7, = Network), `yev.device`/
`yev.media` (20.14, = Device/Media), and 20.17 future
packages ai/ml/game/audio/geo/vision/server/cloud
(ml/cloud overlap the engine list; overlaps are not
double-counted). Evidence, one blocker each at least:

- Compiler/Runtime/Memory/Assembler/Linker/ABI/
  Native Backend/Build/Diagnostics: self-host parity
  is blocked and incomplete (stage 1's 4, stage 4
  inheritance parity, stage 5 umbrella, generic
  associated functions unsupported); AArch64 is
  assemble-verified, not device-run; iOS needs
  macOS/Xcode, Windows/macOS sandbox layers are
  decided/reported, not applied. That is more than
  device proof, so not (2), and plainly not (1).
- Package: logic is deep (signed publishing,
  self-service accounts, transparency witnessing,
  concurrent HTTP/2 serving), but there is no public
  hosted registry instance — an external/hosting
  remainder, not device proof. (2) as defined cannot
  absorb it without redefining the counter.
- Network/`yev.net`, Device/Media/`yev.device`/
  `yev.media`: blocked content (runtime UTS #46/
  DNSSEC; device/media track) plus audio sub-tails
  (Layer I/II, free-format, CRC unverified). Blocked
  is not deferred-device; these stay (3).
- Plugin: isolated plugins are self-contained, no
  imports, one entry per plugin (`closure27-b`).
- Cloud: batch is one attempt round, no retries or
  redirects; pooled HTTP/1.1 fallback is sequential;
  very large bodies not interleaved (`closure27-e`).
- Debugger: shared-reference fields unsettable,
  trace return pre-defer, `debug_render` self-host
  parity absent (`closure27-e`).
- ML/ai: GPU and large-model runtime absent; ai is
  decision/state logic, not a model runtime.
- Graphics 3D: software renderer; GPU/window
  presentation is the device stage, but the engine
  has never been re-enumerated item-by-item against
  chapter 18 since batch 16, so promoting it on
  stage-tail evidence alone would be assertion, not
  audit. Same for geo (data/services external),
  game (matchmaking is application), server, vision:
  candidates for a future enumeration audit, not
  promotions now.
- Contracts/proptest, markdown, regex, dns, quic,
  tls, http2, decimal, hash, xml/toml/yaml/template,
  sqlite/mqtt and similar units: real and deep, but
  they are sub-units of components above or of (2)
  components, not separately enumerated chapter
  18/20 components; several also carry named tails
  (prover overflow unmodelled, CommonMark diff 611,
  decimal cap refusal, declared resource caps,
  sqlite writer materialisation). Counting them
  would inflate by redefinition.

**Chapters 0/31, unchanged.** Chapters 18 and 20 are
themselves partial while (3) components remain;
chapters 2/29/30 are documentary and have never
counted toward the technical counter; no other
chapter has been re-enumerated in full against the
documents since `docs/SPEC_COVERAGE.md`, and several
(language/compiler/platform chapters) still contain
the blocked self-host, iOS/macOS/Windows, and hosted
items above.

### Why the counter cannot honestly move now

1. (1)/(2) require a component enumerated in full
   against the documents. Batches 17–29 closed
   *named stage tails*; no (3) component was
   re-enumerated item-by-item in that span. Stage
   tails reaching 0 unblocked therefore does not
   entail any component is complete — the sub-tails
   listed above are exactly the gap.
2. Every (3) candidate has at least one blocker that
   is not deferred device proof: blocked content,
   external hosting, a named logic sub-tail, or an
   unapplied platform layer.
3. The only way to move the number today would be
   redefining it (counting units, sub-units, or
   "except external hosting" as (2)). That is
   inflation by redefinition and is refused here.
   What would move it honestly: a per-component
   enumeration audit of a named candidate (Graphics
   3D, geo, vision, server are the closest), or
   closing a named blocker above, or unblocking the
   self-host / `yev.net` / `yev.device`/`yev.media`
   tracks — then recounting by name.

## Verification

`scripts/check_closure30_c.py` asserts: the stage
table parses, sums to 6 closable / 6 blocked / 0
unblocked (post-assumption) with exactly stages
2,3,6,7,8,9,10,11,12,13 at zero; batch-29 docs agree
(stage 3/9/4/5 outcomes, bound-assoc/upcast named at
base); code symbols named per stage exist; the (1)
list is 5 and the (2) list is 30 by name in this
document and in `closure16-d.md`; the partial-blocker
evidence strings exist in their source docs; 118 std
units. **39/39 passed** at `ba89c59` + this document.
No code changed, so no cargo run. No push.
