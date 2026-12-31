# Closure batch 61 — language/library/engine quality

Base `d26c812`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler/runtime:** `String.slice` bounds inside a multi-byte
  character now trap in all 3 runtimes (was invalid UTF-8 output);
  derive Debug/`debug_render` quote+escape String/Char; literal
  diagnostics no longer leak internal suffix; formatter idempotent
  after multi-line trailing block comments; `@derive(Serialize/
  Deserialize)` without std/data names the required import.
  Remainders + self-host parity in docs/closure61-a.md.
- **B libraries (8 audited):** url IDNA Unicode case folding
  (MÜNCHEN.DE), empty host, canonical IPv6 origin; validation
  codepoint length, Unicode blank, Arabic/Greek/Cyrillic slugify,
  email atext, semver big prerelease, #RGBA; random huge-weight
  scaling; observability scrubber query params + card fields;
  kv expired entries no longer exported; localization tag validity
  and ar-EG-u-nu-latn separators. json/encoding audited clean.
- **C graphics/text/UI:** bidi W5 before W7 ("abc 50%" in RTL),
  Latin Extended-A kern parity, pie apex coverage, integer/float
  sine accuracy, exact closed-form spring, chart pie seam
  compositing.
- **D runtime/Android:** hardware-keyboard mapping (Caps/Shift/
  numpad/chords no longer type letters), a11y findByText scope +
  expanded/required spoken, stale-tree cache guard, LocationListener
  full interface for API 21-29, provider/launcher caps,
  BODY_SENSORS/ACTIVITY_RECOGNITION declarable, manifest dedup,
  keyboard|navigation configChanges. App copies re-synced.
- **Merge-found defect:** track A's slice-boundary trap broke kv
  with Arabic keys (JSON escape/parser sliced single bytes;
  TTL-prefix check sliced at a non-boundary). Fixed whole-character
  slicing + byte compare in std/kv.yev; Arabic export/import probe
  passes. Similar prefix-slice patterns elsewhere in std are a
  named remainder to audit against the new trap.

Verification merged sequentially: fresh release yevc,
check_closure61_{a,b,c,d} 0 failures, all 118 std examples
build+run, cargo fmt clean, clippy `--release --all-targets
-D warnings` clean, cargo test --release 162/162.
Pre-existing on base: check_closure51_c 2 failures,
check_closure50_c 1.
