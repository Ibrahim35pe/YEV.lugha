# Closure batch 13 track B — stages 1–3 remainders

Worktree `yev-closure13-b`, branch `closure13-stage123`,
from `484543d`. Additions only; nothing pushed;
phone/device proof stays last. Blocked tracks were not
attempted: `yev.net` runtime UTS #46 / DNSSEC in the
resolver, and `yev.device` / `yev.media` (so
`std/media.yev` was not touched).

Evidence: `scripts/check_closure13_stage123.py`
(Python brute-force descriptor matching, Python FLAC
block parser + ffmpeg decode and ffmpeg-written
attached picture, NumPy ONNX references from
hand-encoded protobuf, LSP JSON-RPC against
`yevc lsp`) plus the outside-developer example
`examples/closure13_stage123.yev`. Older checks that asserted
these remainders (`check_closure10_stage3`,
`check_closure11_vam`: Resize as the unsupported op,
Pad reflect and pool ceil_mode rejected by name) now
assert the supported behaviour, exactly as batch 11
swapped Conv for Resize when Conv landed.

## Stage 1 — audit, no code change

The stage-1 closable items named in
`docs/closure9-stages.md` were already closed by
batches 9–10 (self-host `pkg:` resolution, arena
collection in the libc/AArch64 runtimes). What remains
named for stage 1 is either blocked (`yev.net`,
`yev.device/media`) or the larger self-host parity
tail from `docs/closure10-selfhost.md` (associated
types, `Array<T, N>` length checking, boxed
`dyn Trait`, `Int128`/`UInt128`/`Float16`, RAII
destructors, generic-owner static/lazy fields,
rich-import visibility restriction, imported-body
filename prefix). Those are compiler-core work with
fixed-point consequences, not closable honestly as a
side item of this track; they stay named, unchanged.
No stage-1 claim is made here.

## Stage 2 — LSP attributed references/rename

Batch 11 closed receiver-attributed code-lens counts
but named: "references/rename for non-unique members
still require a unique member name". Closed now
(`src/lsp.rs`):

- References, rename, prepareRename and document
  highlight for a member name shared by several types
  use receiver-type attribution: `.x` counts only when
  the receiver's inferred type resolves to the owning
  type (including through a subclass), `Type::x` only
  for the owning type, and `x:` only inside that
  type's literal/pattern. Unknown receivers are never
  guessed for a shared name.
- Cross-file: the declaring file plus importers; an
  importer that declares its own type with the
  container's name shadows the import and is skipped.
  Renaming from a use site in an importer edits the
  declaration and every attributed use; resolving a
  `.member` whose receiver type is imported now falls
  through to the imported declaration (hover and
  definition included), as `Type::member` already
  did.
- Unique members keep the previous by-name behaviour,
  so existing counts/edits do not regress.

Named remainders: inference is still intra-file
(imported declarations resolve through the existing
imported-decl path, not full cross-file type
inference); generic method parameters still do not
infer from an expected return type; Studio
Android/iOS signing/build management and drag
reparenting, TLS constant-time audit, 0-RTT (never
sent by design) and the actor limits (`brutal_kill`,
panic ends the process) are unchanged.

## Stage 3 — vision / audio / ml

### vision (`std/vision.yev`)

Batch 11 named "descriptor matching is brute force
(no kd-tree)". Closed:
`vision_match_descriptor_vectors_kdtree` and
`vision_match_keypoints_kdtree` return exactly the
brute-force matches (same best/second-best, Lowe
ratio, cross-check, lowest-index tie-breaking) via
an exact branch-and-bound kd-tree (widest-spread
axis, median split; the far subtree is pruned only
when the splitting-plane distance already exceeds
the current second-best, so nothing that could
change the result is skipped). Mixed descriptor
dimensions fall back to the brute-force matcher.
Verified equal to brute force in YEV and to an
independent Python brute force on 300×128-d
descriptors, plus duplicate/tie and mixed-dimension
cases.

Remainders: descriptor sample spacing is still one
octave sigma, no Fourier-Mellin rotation/scale FFT
matching, camera capture / phone proof last.

### audio (`std/audio.yev`)

Batch 11 named "no seek table / cuesheet / picture
writing". Closed, per the FLAC format specification:

- `audio_flac_seektable`, `audio_flac_pictures`,
  `audio_flac_cuesheet` parse those metadata blocks
  (placeholder seek points report
  `sample_number = -1`).
- `audio_flac_with_metadata` writes seek table /
  cuesheet / picture blocks after STREAMINFO,
  replacing existing blocks of those types and
  preserving every other metadata block and all
  frames byte for byte; invalid input returns `""`
  rather than a corrupt stream. Seek-point offsets
  are caller-supplied byte offsets from the first
  frame, as the spec defines.
- Verified: Python parses the written blocks field
  by field, ffmpeg decodes the tagged stream
  sample-exact, and YEV parses an ffmpeg-written
  attached picture (mime, dimensions, data length).

Remainders: MP3/AAC PCM decoding itself (still a
decision layer, not claimed), no apodization search
parity with libFLAC `-12`, playback/recording device
sessions last.

### ml (`std/ml.yev`)

Batch 11 named Resize as the unsupported-op example
and refused pool `ceil_mode=1` and Pad
reflect/edge by name. All three closed:

- **Resize**: nearest and linear (N-d multilinear),
  sizes input or scales, `axes` subset,
  coordinate modes half_pixel / asymmetric /
  align_corners / tf_half_pixel_for_nn, nearest
  modes round_prefer_floor / floor / ceil /
  round_prefer_ceil, `exclude_outside` weight
  renormalisation. Cubic, antialias,
  tf_crop_and_resize and non-stretch
  keep_aspect_ratio_policy are refused by name
  (code 5), never approximated.
- **MaxPool/AveragePool `ceil_mode=1`**: output size
  rounds up, with the spec's correction dropping a
  trailing window that would start at or beyond the
  input edge.
- **Pad reflect/edge**: NumPy semantics (reflect
  mirrors without repeating the border value, edge
  clamps), any rank.

Verified against NumPy references for every mode
above. Remainders: GPU, higher derivatives,
convolution inside the autograd tape (ONNX Conv
exists), full ONNX (control flow/subgraphs,
string/sequence tensors, external data,
training-mode BatchNorm — refused closed), phone
proof last.

## Counters

Unchanged, honestly: chapters **0/31** complete in
the documents' full sense, **5** libraries complete
in full here, **29+** complete except deferred
device proof, **110** std units (no new unit), and
no stage 1–13 fully closed. Registry hosted
instance / accounts (stage 3 external items) and
phone/device proof remain last/external.
