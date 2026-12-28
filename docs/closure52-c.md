# Closure batch 52, track C — engines graphics/text/UI quality

Scope: `std/gfx.yev` (graphics + text engine), `std/mobile_ui.yev`,
`std/ui.yev`. Additions only; old signatures kept. No push, no app.
Verification: `scripts/check_closure52_c.py` (0 failures),
`scripts/check_closure51_c.py` and `check_closure49_c.py` still
pass, `tests/mobile/mobile_ui_test.yev` 323/323,
`tests/engines/gfx_demo.yev` DEMO OK — all host evidence only,
no phone proof claimed. (`check_closure50_c.py` has one stale
expectation, below; `check_closure_ui.py`'s pre-existing
`blend_multiply` reference mismatch and deepen_eng's 5 snapshot
failures are identical on clean HEAD 754d670, untouched here.)

## GFX

- **UTF-8 decode strictness**: any continuation bytes were
  accepted, so overlong/surrogate/out-of-range sequences decoded
  to real codepoints — `E0 80 80` → U+0000, `ED A0 80` → the
  surrogate U+D800, `F0 80 80 80` → U+0000, `F4 90 80 80` →
  U+110000 — and flowed into shaping/bidi/editor as letters.
  Strict second-byte ranges (E0: A0..BF, ED: 80..9F, F0: 90..BF,
  F4: 80..8F); invalid bytes decode to U+FFFD. Boundary-valid
  U+0800/U+D7FF/U+10000/U+10FFFF still decode exactly.
- **Path subpaths**: a quad/cubic with no preceding move had no
  subpath start (`starts=0`, first flattened point mid-curve),
  and a line after `close` joined the previous subpath
  (`starts=1`), so fill/contains/length connected shapes that
  should be separate. Drawing segments now open an implicit
  subpath at the current point ((0,0) initially, the closed
  start after a close), matching canvas semantics.
- **Path length**: per-segment rounding made 100 diagonal (1,1)
  steps read 100 instead of 141 — every many-small-segment
  curve read short. Milli-pixel accumulation, one final round;
  the batch-50 big cubic now reads exactly 2000 (its true
  length) instead of 1996.
- **Gradient hard stops**: two stops at one position sampled
  the earlier colour at exactly that position (red→blue hard
  stop at 500 read red at 500), so the boundary pixel of every
  hard-stop fill was wrong. The later stop wins at the stop
  position (CSS); 499/501 unchanged.

## MUI

- **Reconcile minimality**: parent and position were compared
  as raw list indices, so inserting one node at the front
  emitted a MOVE patch for every existing node (4 patches for
  1 insert) — a retained tree rebuilt/moved wholesale on the
  commonest list edit. Parent identity is by key and order is
  rank among surviving nodes; the same insert is now 1 CREATE,
  a real reorder still moves, and update+reparent emits both
  UPDATE and MOVE (the old else-if swallowed the move).
- **Validator length**: `min_len`/`max_len` counted UTF-8 bytes
  while text insert counted codepoints, so the 5-letter Arabic
  word مرحبا (10 bytes) passed `min_len 6` and failed
  `max_len 6`. Codepoints in both places now.
- **Email dots**: `.a@b.c`, `a.@b.c`, `a@.b.c` and `a@b..c` all
  validated. A dot may not lead, repeat, or sit next to `@`;
  control bytes rejected too.
- **Date format**: year 999 printed `999-01-02`, not the ISO
  form the picker round-trips. `mui_pad4` zero-pads the year
  (`0999-01-02`); modern dates unchanged.
- **Tail fit**: `mui_fit_text_tail` returned the ellipsis even
  when the ellipsis alone overflowed (24dp of ellipsis in a
  1dp field). Returns `""` then, like the head fit.
- **Pager snap**: nearest-page-plus-one double-counted a drag
  already past halfway — offset 350 on 200dp pages with a
  forward fling skipped to page 3 instead of settling on 2.
  A fling now settles on the next page from the page being
  left (floor+1 / ceil−1); slow-drag nearest and the existing
  deepen expectations (250+fling→2) unchanged.
- **Wheel fallback**: `mui_wheel` documented "else the focused
  one" but returned −1 when the point was over no scrollable.
  The focused, enabled, visible scrollable now takes it
  (measured: wheel at y=600 over a 200dp scroll view scrolled
  the focused view by the full 120dp).

## UI

- **Wrap cluster safety**: `ui_wrap_text` hard-split long words
  at exactly `max_chars` codepoints, stranding Arabic vowel
  marks at line starts (بَّبَّبَّ at width 2 split inside every
  cluster, 5 lines) and able to halve a flag/lam-alef. Whole
  clusters up to the budget now (3 lines, one cluster each; a
  cluster wider than the budget goes whole). A trailing
  newline also lost its final empty line (`"a\n"` → 1 line,
  `"\n"` → 1); both wrap to 2 now.

## Limits kept honest

- Invalid UTF-8 decodes byte-by-byte to U+FFFD (maximal-subpart
  style for these cases), not WHATWG's exact replacement count
  for every truncated sequence.
- Reconcile ranks are O(n²) in description count (same order as
  the existing key lookups); very large description lists are
  not benchmarked here.
- No phone proof: pager/wheel/wrap feel on device is unmeasured.

## Stale prior expectations

- `check_closure50_c.py`: `big_curve_len == 1996` now reads
  2000 — the exact length of that cubic; the old value encoded
  the per-segment rounding loss fixed above.
