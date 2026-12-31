# Closure batch 68 — compiler/self-host, external-report defects

Base `281019c`, 118 std units (no new), no push until ارفع, no app
sent. Phone: تطبيق خارجي works; new paths host-proven only. Studio/editor
untouched (Ibrahim's).

- **A compiler/self-host + external reports:** `@derive(Ord/Hash)`
  closed (batch-67 remainder) Stage 0 + self-host parity — `cmp`
  lexicographic/total-order, `hash` Eq-consistent, identical values
  dual-compiler. Debugger instrumentation type mismatch (نبض report)
  reproduced (`yevc debug --all` failed its own check: E201 moved
  heap locals/scrutinees, E102 async `Task` inference) and fixed in
  `src/debugger.rs` only. "Checker failed on big app": Stage 0 not
  reproduced (external-app/external-app ok ~1s CPU); real parity defects fixed —
  self-hosted checker non-Copy pattern bindings, missing
  `List.resize` in self-hosted checker/compiler (big apps could not
  be checked/compiled by them at all; self-hosted checker on external-app
  now ok, minutes-slow, documented). Preview draws constants: no
  preview renderer in `src/` — Studio-side boundary, not edited.
  Detail: docs/closure68-a.md.
- **B libraries (generator/log/net_idna/testkit/mqtt/io):**
  INT_MAX range trap, Arabic byte-slice trap in log, IDNA A-label
  refusal + symbol/emoji validation + ZWNJ context, testkit
  inf/deadline/full-range, MQTT forged packet acceptance, io
  `delete_recursive("sub/..")` sandbox escape + copy-into-itself.
  Detail: docs/closure68-b.md.
- **C graphics/text/UI:** grapheme cluster tables exact (Prepend,
  Hangul T-extended, GCB Control, halfwidth kana marks), HSL lerp
  double-rounding (~23% midpoints 1 LSB off), overdamped spring
  slow-root cancellation, a11y percent/chart bar truncation,
  negative-extent align. Detail: docs/closure68-c.md.
- **D runtime/Android:** stale crash record false "closed last
  time", secure-storage API 21/22 unguarded Keystore, SAF export
  encode-after-truncate, announcement binder crash, clipboard URI
  unbounded read, NFC first-tag race, capability mirrors
  (biometric/NFC/Bluetooth permission truth), mobile_tools
  blank-name/icon-colour/min_ios refusals. App copies re-synced.
  Detail: docs/closure68-d.md.

Verification merged sequentially (fresh release yevc):
check_closure68_{a,b,c,d} 0 failures, cargo fmt --check clean,
clippy `--release --all-targets -D warnings` clean,
cargo test --release 167/167.
Pre-existing: check_closure51_c 2, 50_c 1; spec_engines
localization slice identical on base; check_closure_logtest
identical on base; check_closure67_a derive negatives superseded.
Remainders: self-host fixed point not re-run this batch (tools +
dual probes agree); fn param patterns E002; formless-Arabic glyph
fallback (font data); A64 IDNA non-ASCII encoding; preview
constants Studio-side; no phone proof for new paths, no phone APK
produced/verified this batch.
Queued next (Ibrahim): process exec, Arabic-safe char API, raw
strings; phone-vs-preview design parity in engine/UI. Studio his.
