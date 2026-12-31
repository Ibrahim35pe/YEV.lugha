# Closure batch 57 — language/library/engine quality

Base `f2f1999`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler:** for-each now iterates non-Copy elements
  (List<String>/struct/List<List>/Array<String>/fn/generic) by
  cloning like index reads; shared class/fn handle read out of a
  collection no longer frees the owner's box (was segfault);
  `@derive(Clone,Eq,Debug)` recurses through Option/Result/enum
  heap payloads and Array<T,N>, clean E205 for dyn/fn/ref.
  Self-host parity named remainder.
- **B libraries:** net_idna placeholder collision/noncharacters/
  punycode validation (Arabic مثال.com pinned), maps_pluscode14
  antimeridian shorten/recover, photo INT_MAX saturation/forged
  selection+access/DMS/GPS validity, log secret redaction in
  tags/keys/buffered lines + unknown sink honesty, test
  assertNear infinities/snapshot traversal/percentile/bench,
  data NaN schema bounds + misplaced constraints, cloud clock
  extremes.
- **C graphics/text/UI:** bidi isolates LRI/RLI/FSI/PDI nested,
  grapheme break after controls, lam-alef-safe ellipsize/wrap,
  accented-Latin kerning; narrow rounded-rect/stroke double-blend,
  ellipse annulus stroke, canvas-node smooth resample; grid/scroll/
  wrap alignment honored, nav-stack top-only measure; RTL slider
  arrows, radio/tab/picker arrow keys, paste-as-text, Escape
  dropdown; chart/border contrast raised.
- **D runtime/Android:** JNI modified UTF-8 transcoded both ways
  (emoji/NUL share/import/a11y), permission denial sync (-2
  unknown), checkSelfPermission API 21-22 fallback,
  `"".repeat(huge)` hang fixed in 3 runtimes, mobile_tools XML
  comment/escape validity, clipboard/provider/a11y caps.

Verification merged sequentially: fresh release yevc,
check_closure57_{a,b,c,d} 0 failures, cargo fmt clean, clippy
`--all-targets -D warnings` clean, cargo test --release 159/159.
Pre-existing on base (documented in track docs): check_closure51_c
2 failures, check_closure50_c 1 failure, check_closure_data probe
segfault — identical on untouched f2f1999.
