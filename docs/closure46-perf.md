# Closure batch 46-perf — frame cost (engine, not app)

After the closure46 ANR fix, Audit C measured an 810x1800
تطبيق خارجي frame at 146ms host (phone est. 0.5–1.5s): text
supersampling ~75% of label cost with no glyph cache,
canvas new+clear double fill 35–43ms, GC churn ~30MB per
frame, letterbox re-dirty causing perpetual redraw, touch
MOVE always REDRAW, bilinear blit per pixel with no fast
path. Ibrahim's instruction stands: fix the language/
engine, do not send an app every minute. This batch is
built and verified locally, NOT sent, NOT pushed.

## Host measurement (same harness before/after)

Harness: تطبيق خارجي seeded with 6 entries, 810x1800 frame,
3 cold + 30 timed frames, checksum over sampled pixels.

- Before (29fbd5f): cold ~222ms, median 221ms, min 217ms.
- After: cold ~121ms (first frame rasterises labels),
  warm median 35ms, min 30–32ms — 6.3x faster steady
  state, pixel checksum identical (733993772), Arabic
  text unchanged (host screenshot re-rendered, clean).
- Bridge blit alone (810x1800 -> 1080x2400, host C):
  old bilinear 40.6ms/frame, new 15.2ms.
- Cache: 29 label entries, 1798 hits / 29 misses over
  33 frames.
- Remaining warm cost: layout ~11ms, render ~20ms
  (fills/blits/measure), canvas alloc+fill ~9ms. A frame
  cap cut was not justified: the cap already exists
  (810x1800) and lowering it costs sharpness; idle now
  costs zero frames (below).

## Fixes (additions only, Arabic quality unchanged)

1. Letterbox re-dirty only on pending resize (bridge,
   both copies): a capped frame letterboxing by a pixel
   permanently no longer re-renders forever. Bars only
   are filled (was whole-buffer fill then blit over it).
2. Label coverage cache in std/gfx: 2x supersampled
   coverage box-downsampled once to sparse alpha ink,
   keyed by (text, scale), colour/clip applied at blit,
   bounded at 256 entries, pixel-identical to the
   uncached path (same coverage, same blend rounding;
   verified by canvas equality + frame checksum).
   Canvas owns the cache in a one-element holder so
   per-frame canvases can take/set it across frames
   under YEV move semantics.
3. Canvas buffer pre-size + single fill: new
   `List.resize(n, value)` intrinsic (checker, YIR, x86
   libc + syscall runtimes, AArch64 runtime) allocates a
   frame buffer in one realloc instead of 1.46M pushes
   (~30ms host). `gfx_canvas_ensure_size` reuses a
   same-size buffer; `mui_render_over` skips the second
   background clear when the buffer was just filled with
   the background. تطبيق خارجي carries the label cache across
   frames; the pixel buffer still moves to the bridge
   each frame (ownership), now pre-sized and filled once.
4. Blit fast paths: 1:1 direct format convert, integer-
   scale replication, general bilinear with precomputed
   column mapping + integer SWAR weights (channel may
   differ by at most 1 vs the old float truncation).
5. Touch MOVE redraws only when pixels can change
   (`mui_touch_move_visual`: slider drags); down/up still
   redraw for pressed state.
6. Font meta binary dispatch: the linear if-chain
   scanned ~600 branches for Arabic presentation forms
   on every measure; same table, ~10 comparisons
   (generator script updated to match).
7. `mui_index` verified fast path (ids append from 1).

## Deliverable (built, NOT sent)

تطبيق خارجي v1.0.3 versionCode 4 rebuilt with fresh yevc,
same package/key. Screenshot host-rendered, not device
capture, UI unchanged. Phone verdict still pending; do
not claim responsiveness until Ibrahim confirms and
chooses to receive it. No push until ارفع.
