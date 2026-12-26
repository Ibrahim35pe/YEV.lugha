# Closure batch 15 track A — stages 1–3 remainders

Worktree `yev-closure15-a`, branch `closure15-a`, from
`c79ff2a`. Additions only; nothing pushed; phone/device
proof stays last. Blocked tracks were not attempted:
`yev.net` runtime UTS #46 / DNSSEC in the resolver, and
`yev.device` / `yev.media` (`std/media.yev` untouched).

Evidence: `scripts/check_closure15_a.py` (**90/90**;
vision matching on a Pillow-warped scene, ffmpeg decode
of exhaustive FLAC/Ogg-FLAC, NumPy ONNX references from
hand-encoded protobuf, LSP JSON-RPC against
`yevc lsp`, Studio stop/build-plan against the real
`yev-studio` server) plus the outside-developer example
`examples/closure15_a.yev`. Regressions:
`cargo test --release` 109/109, studio
`cargo test` 12 unit + 3 integration + 1 signing,
`cargo fmt --check` clean for the main crate and for
touched studio files (`studio/src/designer.rs` was
already unformatted at base and was left untouched),
clippy clean in touched files (2 pre-existing warnings
each in untouched main-crate and studio files),
`check_closure14_stage123` 53/53,
`check_closure11_vam` 55/55,
`check_closure10_stage3` 47/47.

## Stage 1 — audit, no code change

As in batches 13/14: the stage-1 closable items were
closed by batches 9–10; what remains named is either
blocked (`yev.net`, `yev.device/media`) or the
self-host parity tail from `docs/closure10-selfhost.md`
(associated types, `Array<T, N>` length checking,
boxed `dyn Trait`, `Int128`/`UInt128`/`Float16`, RAII
destructors, generic-owner static/lazy fields,
rich-import visibility restriction, imported-body
filename prefix) — compiler-core work with fixed-point
consequences, not closable honestly as a side item of
this track. No stage-1 claim is made.

## Stage 2 — LSP pattern bindings + cross-file hierarchy

Named remainders closed (`src/lsp.rs`):

- **Pattern-binding hover types.** Match bindings were
  typed, but a generic struct pattern showed the raw
  parameter (`Box<Point> { value }` hovered
  `value: T`), an enum-variant binding was untyped
  (`Full(p)` on `Wrap<Point>`), a binding used in the
  match guard did not resolve at all, and tuple-let
  bindings showed no type. Now: struct-pattern fields
  and variant payloads substitute the scrutinee's type
  arguments, bindings scope over guard and body,
  or-pattern alternatives all contribute, tuple-let
  detail carries the element type, and if-let /
  while-let / guard-let / let-pattern forms are typed
  by the same machinery (a normal parse desugars them
  to match; the source-preserving forms are wired too,
  with chained segments seeing earlier bindings).
  Unknown scrutinees stay unknown, never guessed.
- **Cross-file call/type hierarchy.** Prepare resolves
  a declaration in the file or its transitive imports
  (a use site of an imported function/type prepares the
  imported item, with its URI); incoming calls scan the
  declaring file plus workspace/open importers
  (transitive), skipping an importer that shadows the
  name with its own declaration (or its own type with
  the method's container name); outgoing calls resolve
  callees through the declaring file's imports;
  supertypes resolve parents in imports (unresolved
  parents still report at the use site); subtypes scan
  importers, skipping shadow types. Item `data` now
  carries the container, so a method target stays
  distinct from a free function; an item naming a file
  that is not open is read from disk.

Named remainders: generic method parameters still do
not infer from an expected return type; Studio drag
reparenting (designer), TLS constant-time audit, 0-RTT
(never sent by design) and the actor limits
(`brutal_kill`, panic ends the process) are unchanged.
Studio signing/build management and the stop button
are closed below as a decision layer + job registry.

## Stage 3 — vision / audio / ml

### vision (`std/vision.yev`)

Batch 13/14 named "descriptor sample spacing is still
one octave sigma". Closed as an additive variant:
`vision_sift_keypoints_lowe` and
`vision_sift_keypoints_refined_lowe` sample descriptors
at 0.75 sigma spacing, so each 4x4 cell is 3 sigma wide
(Lowe's magnification factor 3) instead of 4 sigma.
Detection is identical (same keypoints); only the
descriptor window changes, so descriptors from the two
variants must not be mixed in matching — the original
functions are unchanged. Verified: same keypoint count,
unit-norm descriptors that differ from the plain ones,
and matching a 20°/1.2x Pillow-warped scene at least
as well as the plain descriptors.

Remainders: camera capture / phone proof last.

### audio (`std/audio.yev`)

Batch 14 named: "Block size, LPC order set and
precision search still differ from libFLAC".
Closed as a search, honestly without a byte-parity
claim: `audio_flac_encode_exhaustive` (and the Ogg
variant) seeds with the apodization stream, then tries
block sizes 512/1024/2048/8192/16384 under a pruned
candidate set (Hann/Blackman-Harris/Tukey/Gaussian
windows, LPC orders 1..12/14/16/18/20/24/28/32,
coefficient precisions 15/12/10/8 at orders >= 16),
keeping the smallest stream — never larger than
`audio_flac_encode_lpc_apodization` by construction,
strictly smaller on the check signals. The full cross
product (every window x order x precision x block
size) took over ten minutes on the check signals in
this VM, so the candidate set is named honestly rather
than claimed exhaustive over all of it. It is opt-in
and slow. Verified: ffmpeg decodes the
exhaustive native and Ogg streams sample-exact on mono
chirp/transient, filtered-noise and stereo signals;
invalid buffers encode as `""`.

Remainders: MP3/AAC PCM decoding itself (still a
decision layer, not claimed), playback/recording
device sessions last. Equal file sizes at a given
libFLAC level are still not claimed (libFLAC's exact
search and heuristics differ).

### ml (`std/ml.yev`)

ONNX op tail closed additively in the executor:
elementwise Erf (Abramowitz–Stegun, |error| <= 1.5e-7),
Gelu (exact erf form and `approximate="tanh"`; other
approximations refused by name), Elu, Selu,
HardSigmoid, Softplus, Mish, Reciprocal, Floor, Ceil,
Round (half-to-even), Sign, Sin, Cos, Tan, Sinh, Cosh;
variadic Min/Max with broadcasting;
ReduceMax/Min/Prod/L1/L2 (axes input or attribute,
keepdims, `noop_with_empty_axes`);
ArgMax/ArgMin (`select_last_index`);
Split (sizes input or attribute; equal split only when
divisible, otherwise refused), Tile, Expand, CumSum
(exclusive/reverse), DepthToSpace (DCR and CRD),
SpaceToDepth, InstanceNormalization,
LayerNormalization (with mean/inv-std extra outputs),
Cast (float identity, integer truncate, bool;
string/complex refused by name), Shape (start/end),
Size, TopK (sorted, ties lower-index first; unsorted
refused), GatherElements. `ml_onnx_run_output` runs a
model and returns a named graph output, so multi-output
ops are reachable. All verified against NumPy
references from hand-encoded protobuf; unknown ops
still fail closed (code 3).

Remainders: GPU, higher derivatives, full ONNX
(control flow/subgraphs, string/sequence tensors,
external data, Resize antialias, ConvTranspose,
RoiAlign/NonMaxSuppression — refused closed), phone
proof last.

## Studio — stop button + signing/build decision layer

Named remainders closed (`studio/`):

- **Stop button.** A client sends `X-Yev-Job: <id>`
  with a run/check/build/test/debug/profile request;
  the server registers a cancel flag for the job, the
  process runner polls it and kills the child, and
  `POST /api/stop {"job": "<id>"}` from another
  connection sets it (one thread per connection, so the
  stop lands while the run is in flight). Results carry
  `stopped: true` (distinct from `timed_out`), stopping
  an unknown/finished job is a no-op reporting
  `stopped: false`, `GET /api/jobs` lists running jobs,
  and the UI has a ■ إيقاف button enabled only while
  work is running. The same origin/token guard as every
  `/api` route applies.
- **Signing/build decision layer.** `POST
  /api/build-plan` (new `studio/src/build_plan.rs`, UI
  panel خطة بناء/توقيع) decides, from platform
  (android/ios/desktop), profile, artifact, host OS,
  tool presence and *whether* signing material is
  present: the artifact (APK/AAB/IPA/binary defaults),
  the signing mode (debug key, release keystore, Play
  App Signing, iOS automatic/manual/none), ordered
  steps naming the real commands
  (`scripts/build_android.py`,
  `scripts/build_android_app.py`, `yevc build`,
  `apksigner verify`, Xcode archive/export on a Mac),
  warnings (debug key in release, keystore backup,
  Play upload-key loss) and named blockers (missing
  SDK/NDK/bundletool, no release keystore/alias, iOS on
  a non-Mac host, missing team/certificate/provisioning,
  bad version/application id). It runs nothing, reads
  no keystore, and refuses any request field that looks
  like secret material (password/private-key/token) —
  secrets never enter Studio. iOS building/signing
  itself still needs a Mac with Xcode and is named as a
  blocker, never simulated; Android/iOS device proof
  stays last.

## Counters

Unchanged, honestly: chapters **0/31** complete in the
documents' full sense, **5** libraries complete in
full here, **29+** complete except deferred device
proof, **112** std units (no new unit), and no stage
1–13 fully closed. Registry hosted instance / accounts
(stage 3 external items) and phone/device proof remain
last/external.
