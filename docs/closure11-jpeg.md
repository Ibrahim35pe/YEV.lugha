# Closure batch 11 track A — stages 2/7 JPEG + LSP

Worktree `yev-closure11-jpeg`, branch `closure11-jpeg`,
from `c609300`. Additions only; nothing pushed;
phone/device proof stays last. Blocked `yev.net`
(UTS #46 / DNSSEC) and `yev.device` / `yev.media`
device tracks were not attempted.

Batch 10 had already closed the headline items
(SOF11 decode/encode, hierarchical/differential decode,
hierarchical lossless encode, progressive arithmetic
encode, LSP on-type/code-lens/receiver inference in
basic form). This batch closes the closable remainders
named in `docs/closure10-stage2.md`.

Evidence: `scripts/check_closure11_jpeg.py` — **38/38**
(from-spec Python QM model imported from the batch-10
check, Python-constructed hierarchical files,
Pillow/libjpeg, LSP JSON-RPC, outside-developer example
`examples/closure11_jpeg.yev`). Regressions:
`cargo test --release` 102/102, `check_closure10_stage2`
51/51, `check_jpeg_decode` / `check_jpeg_progressive` /
`check_jpeg_arith12` passed (the arith12 corrupt-SOF5/
SOF13 expectation now names the real error, "without
DHP", since differential frames are supported inside a
hierarchical stream), `cargo fmt --check` and
`cargo clippy --release` clean.

## JPEG (`std/media.yev`)

Closed:

- **SOF11 encoder with DAC conditioning bounds**:
  `media_jpeg_encode_lossless_arith_planes_dac` /
  `..._ids_dac` write a DAC segment for non-default
  `L,U` and classify neighbouring differences with those
  bounds, exactly as the decoder does. Verified exact
  for (2,5), (0,3), (1,1); invalid bounds refused; the
  Python QM model with (2,5) bounds decodes YEV's file
  sample-exact. Default bounds write no DAC and are
  byte-identical to the plain encoder.
- **Hierarchical DCT encoder** (the batch-10 remainder
  "no hierarchical DCT encoder"):
  `media_jpeg_encode_hierarchical_dct_planes` /
  `media_jpeg_encode_hierarchical_dct` — DHP +
  half-resolution sequential frame (SOF0/SOF1 Huffman
  or SOF9 arithmetic) + EXP + differential frame (SOF5
  Huffman or SOF13 arithmetic), gray and colour,
  8/12-bit. Differential samples are the original minus
  the bilinear upsampling of the *decoded* base frame,
  so encoder and decoder subtract from the same
  reference. Huffman differential coefficients are
  clamped to the Annex K table range (DC category 11,
  AC size 10). Verified by YEV decode (smooth-image
  max diff ≤ 6 at quality 90) and Python marker-order
  analysis (DHP < base SOF < EXP < differential SOF).
  Pillow/libjpeg refuses hierarchical streams (observed
  in the check: "broken data stream"), so no Pillow
  comparison exists for this format — named, not hidden.
- **Progressive arithmetic restart intervals** (the
  batch-10 remainder "writes no restart intervals"):
  `media_jpeg_encode_progressive_arithmetic_planes_restart`
  / `..._restart` write DRI and restart the arithmetic
  coder, DC predictors and contexts every N MCUs in
  every scan, cycling RST0..RST7. Interval 0 is
  byte-identical to the plain encoder. Pillow/libjpeg
  decodes the restart output and agrees with YEV
  (≤ 2 per sample on the check row).
- **Hierarchical decoder: subsampled and
  per-component-group frames** (the batch-10 remainder
  "same components at 1x1 sampling"): reference state
  is per component with its own plane dimensions; EXP
  upsamples each plane and crops to the differential
  plane size (odd sizes included); a later
  non-differential frame may introduce new components
  and a differential frame may update a subset.
  Component order follows DHP; a non-differential frame
  repeating a component, a differential frame for an
  unknown component, and a missing/incomplete DHP
  component are named errors. Verified sample-exact
  against Python-constructed subsampled (Y 2x2 + chroma
  1x1) and per-component-group files. Two-component
  frames now decode in all three decoders (canvas is
  gray from the first plane; both planes are in
  `plane_samples`), which per-component groups need.

Named remainders:

- No external SOF11 or hierarchical reference exists in
  the local tools (libjpeg/Pillow decode neither), so
  both are cross-checked against the from-spec Python
  model / Python-constructed files and marker analysis,
  not a third-party decoder.
- Hierarchical DCT encode is two levels (half, then
  full) at 4:4:4; no progressive differential encoder
  (SOF6/SOF14 decode only), no subsampled hierarchical
  encoder (decoder handles subsampled frames).
- SOF11 encoder restart intervals must still be a
  multiple of the MCU-row length, per Annex H.

## LSP (`src/lsp.rs`)

Closed:

- **Generic type-parameter substitution** (the batch-10
  remainder "no generic substitution beyond a bare
  parameter"): declarations carry their type parameters;
  `Box<Point>.value` types as `Point` in hover,
  definition, completion detail and field/method chains
  (`b.value.x` resolves to `Point.x`); generic struct
  literals infer `Box<Point>` from field values; generic
  functions infer parameters by unifying parameter types
  against argument types (`identity(p)` -> `Point`,
  `wrap(p)` -> `List<Point>`, `first(xs)`-style
  `List<T>` patterns, `Pair<T,U>`), and explicit type
  arguments substitute through the whole return type
  (`wrap<Point>(p)` -> `List<Point>`), including
  call receivers (`wrap<Point>(p)[0].x`). Unbound or
  conflicting parameters stay unknown. The mid-typing
  fallback model does the same for struct-literal and
  call initializers, so completion after `b.` shows
  `value: Point` while the file does not parse.
- **Code lens attributed by receiver type** (the
  batch-10 remainder "member lenses only when unique"):
  every member gets a lens; `.name` occurrences count
  only when the receiver's inferred type resolves to
  that declaration (subclasses included), `Type::name`
  only for the owning type, `name:` only inside that
  type's literal/pattern. Two types sharing `x` get
  separate counts (A.x = 3, B.x = 2 in the check);
  unknown receivers are not guessed unless the name is
  unique.
- **On-type formatting for unclosed blocks**: `{` is a
  trigger; when the document does not parse yet (the
  usual mid-typing state), newline/`}`/`{` still fix
  the line indent from lexer brace depth (strings and
  comments do not count) instead of doing nothing.
  Parseable code keeps the local-hunk reformat;
  non-structural triggers stay a no-op.

Named remainders: references/rename for non-unique
members still require a unique member name (attribution
is used for lens counts, not yet for cross-file rename);
inference is intra-file (imported declarations resolve
through the existing imported-decl path, not full
cross-file type inference); generic method parameters
infer from arguments but not from an expected return
type.

## Counters

Unchanged, honestly: chapters **0/31** complete in the
documents' full sense, **5** libraries complete in full
here, **29+** complete except deferred device proof,
**103** std units, and no stage 1–13 fully closed.
