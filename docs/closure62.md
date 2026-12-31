# Closure batch 62 — language/library/engine quality

Base `bd1079d`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler/runtime:** slice bound 0 is always a boundary in all
  3 runtimes (batch-61 trap broke mobile_ui_test render/ppm on any
  pixel chunk starting with byte 128-191; interior bounds still
  trap); debugger Arabic locals; self-host lexer/parser/checker/
  compiler byte-slice sites fixed — Arabic programs compile, fixed
  point byte-identical. Detail: docs/closure62-a.md.
- **B libraries (http/net/regex):** IP classification (short IPv6
  trap, fe80::/10, IPv4-mapped private, reserved ranges), strict
  IPv4 octets; HTTP qvalue/Accept/ETag/header validity, SameSite
  case, tchar names; regex (?i) negated class. Detail:
  docs/closure62-b.md.
- **C graphics/text/UI:** Arabic formless-letter segment joining/
  measured ink, thick-line cap milli-pixel, triangle AA edge
  length, rotated non-uniform drawCircle, transformed bitmap
  origin, bidi mirroring (≤/⊂/∈…), chart rounding/seams.
  Detail: docs/closure62-c.md.
- **D runtime/Android:** DPAD arrows/center + Shift+Tab, Kashmiri
  RTL, launcher ClipData, BLUETOOTH_ADVERTISE declarable,
  configChanges mcc|mnc|touchscreen, iOS duplicate plist keys/
  privacy entries, TOML unicode escapes. App copies re-synced.
  Detail: docs/closure62-d.md.
- **Merge fix:** Android template `yev_template_escape` byte-slice
  replaced with byte_string (Arabic app name would trap).

Verification merged sequentially: fresh release yevc,
check_closure62_{a,b,c,d} 0 failures, mobile_ui_test 323/323,
cargo fmt clean, clippy clean, cargo test --release (see
CLOSURE_PASS). Pre-existing: check_closure51_c 2, 50_c 1.
Remainders: std single-byte slice sites in ASCII-oriented helpers
(named, audit next), formless Arabic glyphs fallback, bidi mirror
subset, self-host runtime slice-trap parity.
