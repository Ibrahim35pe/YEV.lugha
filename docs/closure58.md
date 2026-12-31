# Closure batch 58 — language/library/engine quality

Base `9c79b0f`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler:** annotations on local functions parse/enforce/
  round-trip; sibling type inference (`x == Option::None`, `xs == []`,
  if/match/list first element, `Option::None ?? 7`) with no internal
  name leaks; bare function name as value; trait-method
  `@must_use`/`@deprecated` enforced on concrete calls;
  `Option<String>`/`Result` cross-variant equality segfault fixed
  (payloads compared only on equal tags). Self-host parity named.
- **B libraries (7 audited):** crypto MGF1 hang, HKDF/PBKDF2 byte
  truncation, bignum shift normalisation; db float/float compare
  (`5.0 > 5.0`, `WHERE price=5.0` matched nothing), decode infinity;
  secure_storage clock extremes + redaction leaks (colon/spaced/JSON/
  Authorization); security forged-Bytes truncation refused;
  storage LIKE `_` codepoint-wise (Arabic), AVG of two INT_MAX widens
  like SQLite; ui geometry saturation; device per-mille/percent
  traps and junk-suffixed readings.
- **C graphics/text/UI:** FILL_STROKE double-blend (edge 63 vs 127)
  now union coverage blends once; triangle AA pixel-centre sampling
  (ink 800.1 vs exact 800); Unicode break spaces in wrap/words/
  editor (NBSP still no-break); wheel fallback honours modal;
  chart max/min/sum true for all-negative data incl. screen-reader
  value; accessibility reading-order row grouping, blank labels
  (NBSP/em/ZWSP), label length in characters not UTF-8 bytes.
- **D runtime/Android:** cold-start intent flags honoured, deep link
  not re-delivered on recreation; pre-API-33 notification truth via
  areNotificationsEnabled/AppOps (no fabricated grant); announce
  destroyed guard + cap, SAF OOM named outcome; launcher forwards
  action/data/type/categories; BLE pre-31 permission checks,
  vibrate amplitude mismatch, activeKinds completeness; mobile_tools
  template entry-name newline injection sanitised. App copies
  re-synced. Named remainder: system dark/RTL change while running.

Merge-found defect: track A's match sibling-result retyped every
match result slot from the first arm's guess when no arm needed a
hint — std/storage `execute(CREATE TABLE)` segfaulted with the
merged compiler (base std too). Guarded to hint-needing arms only;
storage probe then passes. This is why merged verification runs
before reporting.

Verification merged sequentially: fresh release yevc,
check_closure58_{a,b,c,d} 0 failures, cargo fmt clean, clippy
`--all-targets -D warnings` clean, cargo test --release 160/160.
Pre-existing on base (per track docs): check_closure51_c 2 failures,
check_closure50_c 1, check_closure_ui blend_multiply mismatch.
