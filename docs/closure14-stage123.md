# Closure batch 14 track stages 1–3 remainders

Worktree `yev-closure14-stage123`, branch
`closure14-stage123`, from `bce66c0`. Additions only;
nothing pushed; phone/device proof stays last.
Blocked tracks were not attempted: `yev.net` runtime
UTS #46 / DNSSEC in the resolver, and `yev.device` /
`yev.media` (so `std/media.yev` was not touched; the
JPEG remainders named in batch 11 — progressive
differential encoder, subsampled hierarchical
encoder — stay named there).

Evidence: `scripts/check_closure14_stage123.py`
(**53/53**)
(NumPy- and Pillow-warped scenes for Fourier-Mellin,
ffmpeg decode of apodization-search FLAC/Ogg-FLAC,
NumPy forward + finite-difference gradients for tape
convolution, NumPy references for ONNX Resize cubic
and training-mode BatchNormalization from
hand-encoded protobuf, LSP JSON-RPC against
`yevc lsp`) plus the outside-developer example
`examples/closure14_stage123.yev`. Regressions:
`cargo test --release` 108/108, `cargo fmt --check`
clean, clippy clean in touched files (2 pre-existing
warnings in untouched files),
`check_closure13_stage123` 29/29 (its Resize-cubic
refusal assertion now asserts the still-refused
antialias form, since cubic landed here),
`check_closure11_vam` 55/55, `check_closure10_stage3`
47/47, `check_closure11_jpeg` 38/38.

## Stage 1 — audit, no code change

As in batch 13: the stage-1 closable items from
`docs/closure9-stages.md` were closed by batches
9–10, and what remains named for stage 1 is either
blocked (`yev.net`, `yev.device/media`) or the
self-host parity tail from `docs/closure10-selfhost.md`
(associated types, `Array<T, N>` length checking,
boxed `dyn Trait`, `Int128`/`UInt128`/`Float16`,
RAII destructors, generic-owner static/lazy fields,
rich-import visibility restriction, imported-body
filename prefix) — compiler-core work with
fixed-point consequences, not closable honestly as a
side item of this track. No stage-1 claim is made.

## Stage 2 — LSP cross-file type inference

Batches 11/13 named: "inference is intra-file
(imported declarations resolve through the existing
imported-decl path, not full cross-file type
inference)". Closed now (`src/lsp.rs`):

- `decls_with_imports` collects inference
  declarations from the file plus its imports,
  transitively (an imported function's return type
  may be declared in that file's own import), with
  closer declarations shadowing same-named ones
  further away (a shadowed type's members are not
  merged), an import-cycle visited set and a file
  cap. Open buffers win over disk, as before, and
  mid-typing files that do not parse still resolve
  their `import "...";` lines from tokens.
- Hover, definition, completion, inlay hints, code
  lens and attributed references/rename all infer
  receiver and initializer types against those
  declarations: `let b = make_box(p)` with an
  imported generic `make_box` types `b` as
  `Box<Point>`, `b.value` hovers as `value: Point`
  and defines into the imported file, transitive
  chains (`c.item.value`) resolve, member completion
  after `b.` mid-typing offers the imported members
  with substituted detail, and `Box.value`
  references/rename attribute receivers bound from
  imported functions while excluding a same-named
  member of another type. Struct-literal and call
  arguments now also type generic parameters in the
  token fallback model (`make_box(Point { ... })`
  binds `T = Point` while typing).
- Declaration identity is unchanged: inference
  declarations carry spans in their own files and are
  never used as definition/rename targets; those
  still resolve through the local/imported paths.
  Unknown receivers are still never guessed.

Named remainders: generic method parameters still do
not infer from an expected return type; Studio
Android/iOS signing/build management and drag
reparenting, TLS constant-time audit, 0-RTT (never
sent by design) and the actor limits (`brutal_kill`,
panic ends the process) are unchanged.

## Stage 3 — vision / audio / ml

### vision (`std/vision.yev`)

Batches 10–13 named "no Fourier-Mellin rotation/
scale FFT matching". Closed:
`vision_fourier_mellin(a, b)` estimates the
similarity transform between same-size images —
magnitude spectra resampled to log-polar coordinates
(256 angle × 128 log-radius bins, Hann window,
log compression, centre suppression), phase
correlation for angle + scale with parabolic sub-bin
refinement, the 180° magnitude ambiguity resolved by
warping both candidates and phase-correlating for
translation (which also yields `dx`/`dy` and the
score). `vision_rotate_scale` applies the same
transform convention, so an estimate can be replayed.
Verified against NumPy- and Pillow-warped scenes
(angles −40°…120°, scales 0.75…1.3, translations,
identity) within 2.5° / 0.04 scale / 2 px; flat and
size-mismatched inputs return `found = false`.

Remainders: descriptor sample spacing is still one
octave sigma, camera capture / phone proof last.

### audio (`std/audio.yev`)

Batches 11/13 named "no apodization search parity
with libFLAC `-12`". Closed as a search, honestly
without a byte-parity claim:
`audio_flac_encode_lpc_apodization` (and the Ogg
variant) plans every subframe under ten analysis
windows — Hann, Hamming, Blackman,
Blackman-Harris 4-term, Bartlett, Welch, Tukey,
rectangular, flat-top, Gaussian
(`audio_flac_apodization_windows`) — on top of the
existing predictor-order, Rice-partition and stereo
decorrelation search, keeping the smallest plan.
Hann is first, so the result is never larger than
`audio_flac_encode_lpc` (which is unchanged); it is
opt-in because it costs roughly one LPC analysis per
window. Verified: ffmpeg decodes the searched
native and Ogg streams sample-exact on mono chirp/
transient, filtered-noise and stereo signals, never
larger and strictly smaller on at least one;
invalid buffers encode as `""`.

Remainders: MP3/AAC PCM decoding itself (still a
decision layer, not claimed), playback/recording
device sessions last. Block size, LPC order set and
precision search still differ from libFLAC, so equal
file sizes at a given libFLAC level are not claimed.

### ml (`std/ml.yev`)

- **Convolution in the autograd tape** (batch 11/13
  remainder): `ml_tt_conv2d` is NCHW
  cross-correlation exactly as ONNX Conv (group,
  strides, pads, dilations; bias via broadcast add),
  with exact reverse-mode gradients for input and
  kernel; `ml_tt_maxpool2d` routes gradients to the
  first maximal input. Invalid geometry returns -1.
  Verified against a NumPy forward and
  finite-difference gradients (grouped, strided,
  padded, dilated), and a tiny CNN
  (conv → relu → maxpool → matmul) trains through
  the tape in the example.
- **ONNX Resize cubic** (batch 13 refusal): Keys
  kernel, `cubic_coeff_a` (default −0.75), 4 taps
  per axis, `exclude_outside` renormalisation, all
  coordinate modes. Antialias, tf_crop_and_resize
  and non-stretch keep_aspect_ratio_policy are still
  refused by name (code 5), never approximated.
- **ONNX training-mode BatchNormalization** (batch
  11/13 remainder): `training_mode = 1` normalises
  with batch statistics (biased variance), updates
  running mean/variance with `momentum` (unbiased
  variance for running_var, per spec) and writes the
  extra outputs running_mean, running_var,
  saved_mean, saved_inv_std. A per-channel count of
  1 has no unbiased variance and is refused by name
  (code 5). Inference form is unchanged. Verified
  against NumPy for every output.

Remainders: GPU, higher derivatives, full ONNX
(control flow/subgraphs, string/sequence tensors,
external data, Resize antialias — refused closed),
phone proof last.

## Counters

Unchanged, honestly: chapters **0/31** complete in
the documents' full sense, **5** libraries complete
in full here, **29+** complete except deferred
device proof, **112** std units (no new unit), and
no stage 1–13 fully closed. Registry hosted
instance / accounts (stage 3 external items) and
phone/device proof remain last/external.
