# Closure batch 27 track D — stage 3 remainders

Base `4a0bfea` (closure batch 26 merged), branch
`closure27-d`, worktree `~/workspace/yev-wt27d`,
backup bundle
`~/workspace/backups-2026-12-27-yev-closure27d/yev-4a0bfea.bundle`.
Additions only, no new std units (118), no push.
Blocked tracks untouched (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`).
Phone/device proof last.

Stage 3 closable-here remainders: **7 before, 1
after** (MP3/AAC PCM synthesis, narrowed below).
Counters otherwise unchanged: **118 std units, 5
libraries complete in full here, 30 complete except
deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed**
(stage 3 still has GPU, hosted registry/mail/
witness/OAuth and camera/playback device items
excluded, plus the one PCM remainder).

Evidence: `scripts/check_closure27_d.py` (count at
the end), outside trial `examples/closure27_d.yev`.
Regressions and `cargo test` are recorded at the
end of this document.

## 1. Vision descriptor spacing — closed

Batch 15 had already closed this as an additive
variant (`vision_sift_keypoints_lowe` /
`vision_sift_keypoints_refined_lowe`: descriptor
sample spacing 0.75 sigma, 3-sigma cells, Lowe's
magnification factor 3); the batch-24/26 audits kept
listing it because the legacy entry points still
default to one-sigma spacing for descriptor
compatibility. It is now the canonical path:
`vision_sift_keypoints_canonical` (refined extrema,
initial doubling, Lowe spacing),
`vision_sift_descriptor_spacing_milli` /
`vision_sift_descriptor_window_milli` expose the
geometry, and
`vision_sift_keypoints_spacing_checked` /
`vision_sift_keypoints_refined_spacing_checked`
accept an explicit spacing (250–2000 milli-sigma,
out-of-range yields no keypoints instead of a
silently clamped geometry). Legacy one-sigma
descriptors are unchanged and must not be mixed
with canonical ones in matching. Verified:
canonical keypoints on a synthetic blob scene,
unit-norm 128-d descriptors, Lowe-ratio matching
against a translated scene, checked-spacing
accept/reject.

## 2. MP3/AAC PCM decoding — narrowed, still 1

PCM synthesis itself (Layer III Huffman/IMDCT/
polyphase filterbank, AAC Huffman/IMDCT) is **not**
implemented and not claimed;
`audio_codec_decide` still reports
`supported_decode=false` for both. What is added is
the complete frame/container layer around it, in
`std/audio.yev`:

- `audio_mp3_frame_index` / `audio_aac_adts_frame_index`
  / `audio_codec_frame_index`: per-frame byte offset,
  length and PCM sample count, stream rate/channels/
  profile, total samples; malformed, truncated,
  unsupported (free-format, Layer I/II, PCE channel
  config) and inconsistent streams fail closed with
  a reason code.
- Xing/Info + LAME/Lavc gapless tag: encoder delay
  and end padding parsed, and
  `audio_frame_index_trimmed_samples` gives the
  exact trimmed sample count (verified on an
  ffmpeg/libmp3lame fixture: 22 frames (the
  Xing/Info header frame contributes no samples),
  24192 raw samples, delay 576, padding 1566,
  trimmed 22050 =
  the original 0.5 s at 44.1 kHz).
- `audio_mp4_inspect`: MP4/M4A box walk (ftyp, moov/
  trak/mdia/minf/stbl, 64-bit box sizes) reporting
  the mp4a sample entry (rate/channels), esds object
  type and max/avg bitrates, stsz sample count,
  mvhd/mdhd timescale/duration and mdat size;
  verified on an ffmpeg AAC/M4A fixture.

Remaining tail, named: **MP3/AAC PCM synthesis**
(the one stage-3 closable-here remainder left),
plus ADTS gapless delay (not carried in ADTS;
reported unknown, -1) and iTunSMPB metadata.

## 3. libFLAC-exact encoder search — closed as a search

`audio_flac_encode_libflac_search` (and the Ogg
variant) runs the new mode-3 planner: the full
cross product of all ten apodization windows,
every LPC order 1–32 and coefficient
precisions 15/12/10/8, with constant/verbatim/fixed plans,
partitioned-Rice and stereo-decorrelation search,
over block sizes 512–32768, a superset of the
batch-15 exhaustive candidate space at every block
size, so it is never larger than that stream.
Exact bound pruning (header + minimum residual
code lengths) skips candidates that cannot beat
the incumbent without changing the result.
That is the complete search space libFLAC's high
levels explore (their presets are subsets).
Verified: never larger than the apodization stream on
the check signal, exact decode round-trip, ffmpeg decodes
the stream to identical PCM, and compressed frame section within
10% of ffmpeg FLAC `-compression_level 12` on the
same signal (3093 bytes total / 3051 frame bytes
vs ffmpeg's 3076 frame bytes, excluding its 8 KiB
padding block, on the check signal). Not
claimed: byte-identical output to a specific
libFLAC level — its coefficient quantisation uses
error feedback and its presets pick window subsets
per level. Opt-in and slow, like libFLAC -8.

## 4. ML higher derivatives — closed

Both tapes gain a differentiable backward pass in
`std/ml.yev`: `ml_tape_gradient_nodes` /
`ml_tt_gradient_nodes` build each node's adjoint as
new tape nodes with the same operations, so
backward on a gradient node gives second
derivatives and repeating the construction gives
third and higher orders. `ml_tape_hessian`,
`ml_tape_hessian_vector` and
`ml_tt_hessian_vector` contract and differentiate
again. Scalar tape: every op. Tensor tape: every
op except conv2d/maxpool2d, whose adjoint graph is
not constructed — `ml_tt_gradient_nodes` returns
`[]` rather than a wrong graph when the output
depends on them (named tail). Verified against
analytic derivatives: scalar Hessian/Hessian-vector/
third derivatives, tensor matmul+exp, softmax and
broadcast-mul Hessian-vectors.

## 5. ML training execution — closed

`training_info` is no longer only counted: the raw
TrainingInfoProto bytes are kept on the model
(`model.training_infos`) and executed by
`ml_onnx_training_run` / `ml_onnx_training_run_at`.
The initialization graph runs once in a child store
(outputs bound through `initialization_binding`),
then the algorithm graph runs for the requested
steps over the caller's inputs in one persistent
store, applying `update_binding` after every step
with all update values snapshotted before any is
applied. The result carries the updated parameters
and a wanted tensor; inference on the main graph is
unchanged. Verified: 100 explicit SGD steps match a
Python simulation exactly, initialization-only run,
absent training_info fails closed (error 3), and an
`ai.onnx.preview.training` Adam algorithm fails
closed naming the op — those preview ops
(Gradient/Adagrad/Adam/Momentum) are the named
tail; an algorithm graph written with ordinary ops
trains genuinely.

## 6+7. ONNX Cast-to-string digits and bool 1/0 — closed

The numeric store now tracks each tensor's ONNX
`data_type` (initializers incl. sparse values,
Constant, Cast target, comparison/logical bool,
Identity/shape-op preservation, subgraph clone and
copy). Cast-to-string therefore formats:

- bool tensors as `true`/`false` (initializer,
  comparison result, and Cast-to-bool chains);
- integer tensors as exact integers;
- float tensors as the shortest decimal that
  round-trips at their own precision (float16/
  float32/float64), computed from the exact decimal
  expansion of the binary value and verified
  against the exact neighbour midpoints with
  big-integer arithmetic — NumPy `astype(str)` /
  ONNX reference-evaluator semantics, including
  `42.0`, exponent placement and subnormals.
  Cast to float32/float16 now also rounds
  (round-to-nearest-even, subnormals) instead of
  being the identity, so a float64→float32→string
  chain formats the rounded value.

Verified against NumPy for float32/float64 value
sets including 0.1, 1/3, 1e15/1e16, 1e-4/1e-5,
5e-324 and DBL_MAX. Named store limits, unchanged:
int64 magnitudes past 2^53 were already rounded
when the tensor entered the float store, and
infinities enter as the 1e30 sentinel.
`scripts/check_closure19_a.py`'s one superseded
expectation was updated (`"42"` → `"42.0"`).

## Verification

Sequential: `scripts/check_closure27_d.py`
**40/40**; `examples/closure27_d.yev` runs as
documented; regressions
`scripts/check_closure19_a.py` **64/64** (one
expectation updated, above),
`scripts/check_closure20_a.py` **36/36**, and
`scripts/check_closure15_a.py` **77/79** — the same
77/79 at base `4a0bfea` (pre-existing: an outdated
Cast-to-string-refused expectation superseded by
batch 19, and the studio binary not built in this
worktree); `cargo test --release` **145 passed**;
`cargo fmt --check` clean. No Rust changed. No
push.
