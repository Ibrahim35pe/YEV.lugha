# Closure batch 65 — compiler/self-host parity priority

Base `ef38148`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.
Priority (Ibrahim): full compiler in YEV itself — "كل حاجه بلغتنا";
external reviewer called the self-host compiler incomplete.

- **A self-host compiler/checker/parser parity:** bound method
  values (`let f = p.get;` &mut/owning/async/generic/builtin/
  associated/`Option::Some`/builtin fn values), joint
  exhaustiveness via pattern-matrix coverage (nested
  Option/Result/enum/Bool/int/Char, tuple/struct), generic alias
  bounds enforced in compiler, const traps in blocks/matches/
  structs, sibling/complementary inference + composite equality
  (Option/Result/List/tuple), local-fn annotation enforcement,
  slice/byte_at boundary traps exit 101, derive import hints.
  Fresh: if/else block-tail typing, else-if expression chains,
  diverging tails. 10 dual-compiler parity probes stdout-compared,
  14 negative probes rejected by all three tools.
  Detail: docs/closure65-a.md.
- **B libraries (math/ini/csv/time/datetime; sort/diff clean):**
  radians/erf/sin-cos extremes, ini/csv Unicode Nd digits +
  whitespace, Arabic MMM/EEE/pattern/locale byte-slice traps.
  Detail: docs/closure65-b.md.
- **C graphics/text/UI:** resample/gradient/gamma/smoothstep exact
  rounding, tag-char/VS bidi classes, Syriac/Thaana AL, astral RTL
  scripts, combining-mark clusters, suggest-fg distance, reflow,
  48dp touch floors. Detail: docs/closure65-c.md.
- **D runtime/Android:** empty-slice no-trap all 3 runtimes,
  AArch64 IDNA stack-overwrite cap + hyphen labels, location
  provider fallback, a11y findByText O(n), provider
  getStreamTypes. Merge fix: a11y_lower_text byte-wise (Arabic
  labels no longer trap). Detail: docs/closure65-d.md.

Verification merged sequentially: fresh release yevc,
check_closure65_{a,b,c,d} 0 failures, cargo fmt clean, clippy
--release --all-targets -D warnings clean, cargo test --release
165/165. Pre-existing: check_closure51_c 2, 50_c 1.
Remainders: self-host fixed-point re-run interrupted by runtime
restart — NOT claimed verified this batch (three attempts each
exposed and fixed a real bug); overloaded/trait/dyn bound methods
not probe-covered; sin/cos past 1e17 NaN (Payne–Hanek); ini parser
ASCII trim; A64 IDNA non-ASCII gap; formless-Arabic glyph fallback.
