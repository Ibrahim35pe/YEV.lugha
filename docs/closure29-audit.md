# Closure batch 29 track E — exact audit recount, stages 1–13

Base `a4123da` (closure batch 28 merged), branch
`closure29-e`, worktree `~/workspace/yev-wt29e`.
Audit only: no code changes, no new std units, no push.
Blocked tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`, Stage 1 self-host content) —
read for counting, not attempted. Phone/device proof last.

Counters unchanged: **118 std units, 5 libraries complete
in full here, 30 complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage 1–13
fully closed** (device/external/declared items remain in
every stage; 0 closable-here is not a closed stage).

Method (as batch-24/25/26 audits): sources are
`docs/CLOSURE_PASS.md` batch 28, `docs/closure28-*.md`,
and for stages batch 28 did not touch, the last track doc
that counted them (`closure27-b/c/e`, `closure26-a/d`,
`closure25-d`, `closure26-audit.md` for stage 1). Each
named surface once; sub-examples of one surface are one
item; **[declared]** is by design, not work owed;
device/external/hosted items are listed but excluded from
the closable-here count; a surface shared by two stages
counts in each stage it blocks. Blocked items are counted
inside closable-here and shown in their own column, so
"unblocked closable" = closable − blocked. This counts
*named* remainders, not spec-chapter completeness.
Every claimed 0 and every nonzero count below was spot-
verified in code at `a4123da` (symbols named per stage;
`scripts/check_closure29_e.py` asserts them).

## Exact table

| Stage | Closable here | of which blocked | Declared | Excluded (device/external/hosted) |
|---|---|---|---|---|
| 1 | 4 | 4 | 0 | blocked `yev.net`/`yev.device`/`yev.media` |
| 2 | 0 | 0 | 1 (0-RTT) | self-host actor parity (blocked Stage 1 track); AArch64/device proof |
| 3 | 1 | 0 | 0 | GPU; hosted registry/mail/witness/OAuth; camera/playback device |
| 4 | 2 | 1 | 0 | device/phone proof; matchmaking (application); geo data/services |
| 5 | 3 | 1 | 2 | — |
| 6 | 0 | 0 | 2 (Ed448 TLS 1.3-only; reader slot 1 unclaimed) | codegen/hardware constant-time; AArch64 device-run |
| 7 | 0 | 0 | 0 | hosted registry/accounts |
| 8 | 0 | 0 | 0 | device sensors/display/input + phone |
| 9 | 1 | 0 | 11 | D1–D5; macOS/Windows sandbox application |
| 10 | 0 | 0 | 0 | DNS GSS-API stack; camera/location/haptics + phone |
| 11 | 0 | 0 | 0 | blocked runtime UTS #46/DNSSEC; device adapters; iOS/Play/FCM |
| 12 | 0 | 0 | 0 | maps/contacts adapters + device |
| 13 | 0 | 0 | 0 | video/sensors adapters + device |
| **Total** | **11** | **6** | — | **unblocked closable: 5** |

Eight stages are at **0 closable-here: 2, 6, 7, 8, 10,
11, 12, 13**. The 5 unblocked closable remainders are
stage 3 (1), stage 4 (1 of 2), stage 5 (2 of 3), stage 9
(1). The 6 blocked are stage 1 (4), stage 4 (1), stage 5
(1 umbrella).

## Per-stage verification

- **Stage 1 (4, all blocked):** unchanged from
  `closure26-audit.md` — self-host `dyn Trait` tails;
  self-host unused generic templates unchecked;
  compound-assignment place base evaluated twice;
  operator-method overload choice by table entry. All
  are self-host content, i.e. the blocked Stage 1 track;
  batches 27–28 did not touch them (28-e explicitly
  excluded self-host). Not re-probed here beyond the
  documents, by instruction.
- **Stage 2 (0):** `closure28-a` — official CommonMark
  0.31.2 suite vendored (`tests/commonmark-0.31.2/
  spec.json`, 652 examples), 651/652 exact, sole diff
  example 611 = documented GFM bare-autolink extension;
  `scripts/check_closure28_a.py` asserts diff list `[611]`.
  Declared `0-RTT` stands.
- **Stage 3 (1):** MP3 PCM synthesis only
  (`closure28-b`). AAC-LC PCM closed vs ffmpeg oracle
  (corr 1.000000); in code `audio_aac_decode` exists in
  `std/audio.yev` and no `audio_mp3_decode` exists —
  MP3 has side-info/scalefactors/IMDCT, `supported_
  decode=false`. Named MP3 tails (Huffman, requant,
  stereo, alias, band tables, polyphase filterbank, LSF
  scalefactors) are sub-surfaces of this one item, as
  are the fail-closed AAC profile tails (Main/LTP/SSR/
  SBR-PS/CCE/LATM/960) — not separate counts.
- **Stage 4 (2, 1 blocked):** `closure28-d` —
  (1) inheritance self-host parity, blocked Stage 1
  track; (2) whole-image storage read half: opening
  still reads the whole main file/WAL into an in-memory
  page image (`std/sqlite_write.yev` says so at the
  page-image comment; no paged/lazy reader). Per-feature
  limits named there (TURN IPv6/TCP/TLS/ICE, cluster
  TLS/relay/shared groups, SNI PLUS auto-derivation,
  FTS categories/languageid/compress/order/special-
  insert) were never counted closable-here and stay
  excluded sub-surface limits, consistently with how
  stage 3's AAC tails are treated.
- **Stage 5 (3, 1 blocked, 2 declared):** recount of
  `closure28-e`'s five remaining bullet groups.
  (1) Blocked umbrella: self-host faces (`Int128`/
  `UInt128`/`Float16` in self-host tools, compiler
  `impl List`/std-core subset, self-host parity faces
  of RAII/Array/associated/`dyn`/visibility/unknown-
  generic/imported-syntax/lazy-serialize) — one blocked
  item, counted once here (its `dyn` face is also
  stage 1's first item; shared-surface rule).
  (2) Closable: trait inheritance with associated
  types has no Stage 0 syntax (`trait B: A` is E002).
  (3) Closable: float-to-wide beyond `Int` magnitude
  saturates through the 64-bit conversion.
  Declared, not work owed: `dyn` + associated type
  without a trait default stays E205 (concrete type
  unknowable through the trait object — sound refusal);
  Array/List printing stays E102, consistent with every
  non-scalar type. Stage 0 defects from the batch-26
  list of 14 are closed/pinned by `check_closure28_e.py`
  28/28; stage 5 is not claimed closed.
- **Stage 6 (0):** `closure26-a` closed the three
  `-shm` tails shared with stage 4 (busy timeout
  `sqlitew_set_busy_timeout`, reader registration
  `sqlitew_wal_reader_register`, both present in
  `std/sqlite_write.yev`) plus AES/GHASH source-level
  constant-time (`crypto_aes_sbox_byte` in
  `std/crypto.yev`). Its "zero, except reader slot 1"
  is recorded here as declared (slot 1 is the
  empty-snapshot slot; four YEV readers is the surface
  limit), alongside Ed448 [declared]. Big-endian `-shm`
  rebuild is justified there as correct for stale
  foreign state on a native-endian machine, not a
  remainder. Codegen/hardware constant-time excluded.
- **Stage 7 (0):** `closure27-b` 5→0 (JPEG SOF11/
  hierarchical/progressive-arithmetic encoders —
  `media_jpeg_encode_lossless_arith_sampled` in
  `std/media.yev` — plugin runtime isolation in
  `std/plugin.yev`, contracts loop/invariant proving in
  `std/contracts.yev`). Named tails there are
  sub-surfaces; hosted registry/accounts excluded.
- **Stage 8 (0):** `closure27-e` 8→0 (cloud pooled
  multiplexing `http2_client_open_request` in
  `std/http2.yev`/`std/cloud.yev`, debugger surfaces
  `debug_render`/`io_thread_id` in `src/debugger.rs`).
  Its named tails (shared `&self` unsettable, batch
  no-retry, trace-before-defer, `debug_render`
  self-host parity) are sub-surface/declared limits;
  the parity tail belongs to the blocked self-host
  track if ever counted. Device excluded.
- **Stage 9 (1 true, 11 declared):** `closure28-c`
  13→1 — item 12, decimal Ziv exact boundary analysis
  (`decimal_transcendental_ziv` in `std/decimal.yev`
  narrows by guard growth; libmpdec's exact boundary
  analysis not replicated). Items 8 (Landlock ABI >10)
  and 9 (dist-tag channel proof) moved to declared/
  external with justification, joining the previous 9
  declared = 11. D1–D5 + macOS/Windows sandbox
  application excluded, unchanged.
- **Stage 10 (0):** `closure25-d` closed the three
  regex remainders (`std/regex.yev`,
  `std/regex_bytes.yev`); nothing since named closable.
  GSS-API + device excluded.
- **Stage 11 (0):** `closure27-c` 6→0 (runtime NSS
  `net_nss_hosts` in `std/net.yev`, RFC 6724 sorting,
  unbound sockets, batch senders, Happy Eyeballs error
  aggregation, self-host builtin parity — its
  `Int128`/`Float16` face counted in stage 5's blocked
  umbrella, not double-counted here). Blocked runtime
  UTS #46/DNSSEC, device adapters, iOS/Play/FCM
  excluded.
- **Stages 12 and 13 (0 each):** `closure26-d` closed
  the four shared QUIC/DNS items (live loss/CC loop —
  `quic_is_persistent_congestion` in `std/quic.yev` —
  ECN live socket, DNS Ed448 alg 16 in `std/dns.yev`,
  Kerberos TKEY in `std/dns_closure11.yev`), taking
  both stages 4→0. Adapters + device excluded.

## Consistency notes

- `CLOSURE_PASS.md` batch 28 agrees with this table:
  stages 2,6,7,8,10,11,12,13 at 0; stage 3 = 1 (MP3);
  stage 9 = 1 true; stage 4 = 2 (1 blocked); stage 5
  Stage-0 defects closed, self-host items blocked;
  stage 1 blocked. The only sharpening here is stage 5
  given an exact number (3 = 1 blocked umbrella + 2
  closable, 2 declared) instead of "tails", and stage
  6's reader-slot limit recorded as declared.
- No stage is fully closed and no counter moves: 118
  std units, 5 complete in full here, 30 complete
  except device proof, chapters 0/31. Blocked,
  untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device`/`yev.media`, Stage 1 self-host.
  Phone/device proof last. No push.

## Verification

`scripts/check_closure29_e.py` asserts: the table above
parses and sums to 11 closable / 6 blocked / 5 unblocked
with exactly stages 2,6,7,8,10,11,12,13 at zero; the
batch-28 claims in `CLOSURE_PASS.md` and
`docs/closure28-*.md` match these counts; the code
symbols named per stage exist (and `audio_mp3_decode`
does not); 118 std units. **34/34 passed** at `a4123da` + this
document. No code changed, so no cargo run.
