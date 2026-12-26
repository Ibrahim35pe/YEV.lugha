# Closure batch 10 track B — stage 2

Worktree `yev-closure10-stage2`, branch `closure10-stage2`,
from `89e2391`. Additions only; nothing pushed; phone/device
proof stays last. Blocked `yev.net` (UTS #46 / DNSSEC) and
`yev.device` / `yev.media` device tracks were not attempted.

Evidence: `scripts/check_closure10_stage2.py` — **51/51**
(independent Python QM model, Python-constructed
hierarchical files, Pillow/libjpeg, LSP JSON-RPC, Studio
HTTP, outside-developer example
`examples/closure10_stage2.yev`).

## JPEG (`std/media.yev`)

Closed:

- **SOF11 lossless arithmetic decode + encode**
  (Annex H.1.2.3 two-dimensional statistical model:
  25 Da/Db conditioning contexts, 158 bins per table,
  DAC `L`/`U` bounds, predictors 0–7, point transform,
  restart intervals, precision 2–16, 1/3/4 components,
  interleaved and single-component scans).
  `media_jpeg_encode_lossless_arith_planes`,
  `media_jpeg_encode_lossless_arith` (RGB canvas).
- **Hierarchical / differential decode** (Annex J):
  DHP header, EXP bilinear upsampling (horizontal then
  vertical, truncation, edge replication), differential
  DCT frames SOF5/SOF6/SOF13/SOF14 (no level shift, DC
  coded directly, SSSS up to 15) and differential
  lossless frames SOF7/SOF15 (predictor 0, signed
  differences), reconstruction modulo 2^precision.
  A differential frame without DHP is a named error.
- **Hierarchical lossless encode**:
  `media_jpeg_encode_hierarchical_lossless_planes` /
  `media_jpeg_encode_hierarchical_lossless` — DHP +
  half-resolution SOF3/SOF11 frame + EXP + differential
  SOF7/SOF15 frame, exact reconstruction.
- **Progressive arithmetic (SOF10) encode**:
  `media_jpeg_encode_progressive_arithmetic_planes` /
  `media_jpeg_encode_progressive_arithmetic` — DC first
  (Al=1) + refinement, AC bands 1–5 / 6–20 with
  refinement, band 21–63 at Al=0, 8/12-bit, 1/3
  components. Pillow/libjpeg decodes the output and
  agrees with YEV's decoder (≤2 per sample on the check
  row).
- Lossless Huffman SSSS=16 now follows Table H.2 (the
  single value 32768, no additional bits) in decoder and
  encoder; the stage-2 Python reference encoder was
  corrected to modulo differences to match.
- QM encoder flush fix: both final bytes are always
  emitted; omitting a trailing byte truncated the last
  decisions of some scans (found by predictor-5 SOF11
  and restart-interval cases).

Named remainders:

- No external SOF11 reference exists in the local tools
  (libjpeg/Pillow do not decode lossless arithmetic), so
  SOF11 is cross-checked both directions against a
  from-spec Python model of Annex H.1.2.3 (QM tables are
  the T.81 Table F.1 values shared with the existing
  arithmetic codec). The Figure H.2 category ordering
  (0, +S, −S, +L, −L) is as read from the annex; an
  external SOF11 sample would be needed to prove it
  against another encoder.
- Hierarchical frames must all carry the same components
  at 1×1 sampling and the same precision; subsampled and
  per-component-group hierarchical frames are refused by
  name. No hierarchical DCT encoder (decoder only;
  lossless hierarchical encode is exact).
- Progressive arithmetic encoder writes no restart
  intervals; SOF11 encoder restart intervals must be a
  multiple of the MCU-row length (width), per Annex H.

## LSP (`src/lsp.rs`)

The stage-8 audit listed on-type formatting, code lens,
and receiver inference; the first two already existed in
basic form. Closed/deepened:

- **Receiver-type inference beyond annotations**: locals
  take the inferred type of their initializer (struct
  literal, call return, field/method/index chains,
  another local, list/tuple literals, `Option::Some`,
  `await`/`?` unwrapping, agreeing if arms); full type
  names (`List<Point>`) are kept so index and for-each
  element types resolve; match bindings take scrutinee /
  payload / field types; tuple-let takes element types.
  Receiver expressions may be identifier chains, call
  receivers (`make_point().x`, `p.shift().x`), and index
  receivers (`points[0].x`). Hover, definition, and
  member completion all use it; unknown stays unknown.
- **On-type formatting** returns only edit hunks around
  the trigger line (never a whole-document replacement);
  non-structural triggers and unparseable mid-typing code
  stay a no-op.
- **Code lens**: top-level reference counts (existing),
  plus unique-member reference counts and run / run-test
  lenses for `main` / `test_*`.

Named remainders: member reference lenses only when the
member name is unique in the file (otherwise `.name`
occurrences cannot be attributed honestly); inference is
intra-file (imported declarations resolve through the
existing imported-decl path, not full cross-file type
inference); no generic type-parameter substitution beyond
a bare-parameter return.

## Studio (`studio/src/designer.rs`, `studio.rs`, `ui.html`)

Closed: nested canvas designer decision layer.

- Server-side `designer::Session`: nested widget tree
  plus undo/redo history; validated operations
  add (optionally under a panel) / delete / set / move /
  reparent / resize / load / clear / undo / redo.
  Panel-only children, unique names, depth ≤ 16, and
  cycle refusal are enforced; a refused operation leaves
  the tree untouched.
- Canonical design/session JSON for save/load (design +
  history round-trip exactly).
- Live preview flattening with absolute coordinates
  accumulated through panel parents, depth, and parent
  name.
- `POST /api/designer` (stateless; the client carries
  the session) behind the existing origin/token guard,
  returning session, design, preview, generated source,
  and undo/redo availability.
- Browser UI: nested rendering inside panels, add into
  the selected panel, undo/redo buttons, save design
  JSON (download + localStorage), load from file,
  parent editing, and a live-preview pane updated from
  the server response after every operation.

Named remainders: Android/iOS signing/build management
(not in this track's scope); no drag-reparenting gesture
(reparent via the parent field / session op); the
generated program still prints the widget count rather
than opening a real window (device proof last).

## Counters

Unchanged, honestly: chapters **0/31** complete in the
documents' full sense, **5** libraries complete in full
here, **29+** complete except deferred device proof,
**103** std units, and no stage 1–13 fully closed —
stage 2's remaining named items (TLS constant-time
audit, 0-RTT never sent by design, actor limits,
phone/device proof) are outside this track.
