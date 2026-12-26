# Wave 3 engines: vision / audio / ml completion

Standard (Ibrahim, 2026-12-25): real completeness over breadth —
finish components to a defensible complete bar, nothing just for
show. This wave therefore touched **three** units only
(`std/vision.yev`, `std/audio.yev`, `std/ml.yev`) and brought each
to the criteria below. (Geohash/steering additions drafted for
maps/game under the earlier breadth brief were reverted
uncommitted rather than spread thin.)

## Where the criteria come from

- **Spec documents.** Draft 0.2 §20.17 names `yev.ml`, `yev.audio`,
  `yev.vision` as specialised packages admitted only after need,
  API stability, dependency policy, licence and security are
  proven; the engine table defines Media Engine as
  audio/video/images/codecs/capture and ML Engine as running ML
  models via trusted backends; an engine counts as YEV's only with
  a defined API, ownership, tests, documentation and independent
  maintenance. Mobile Extensions 0.1 adds audio
  recording/playback/sessions/routing/interruptions as platform
  behaviour. Hardware/session/backend parts cannot be completed
  in this environment and are classified as gaps below, not
  claimed.
- **Parity bar.** What a developer expects from the equivalent
  library in a competing ecosystem: imageproc/OpenCV-imgproc core
  for vision, hound + a DSP basics set for audio,
  linfa/smartcore/scikit-learn core for ml. Scoped to what a
  pure-YEV, dependency-free, deterministic library can honestly
  be: no GPU, no codecs beyond WAV/PGM here, no external runtime.
- **Every criterion is tested** in
  `tests/wave3_engines/engines3_test.yev` (165 checks) and
  `scripts/check_engines3.py`, which verifies results against
  independent numpy/Pillow/`wave`-module references and external
  file fixtures in both directions, plus the outside-developer
  example `examples/vision_audio_ml.yev`.

## std/vision.yev — grayscale image processing

Criteria and status:

| Area | Criterion | Status |
|---|---|---|
| IO | PGM P5 write, P5/P2 read, comments, maxval scaling | done (pre-existing) |
| Point ops | threshold, invert, brightness, contrast, gamma, stretch, histogram equalization | done |
| Filters | box, Gaussian, median, generic odd-kernel convolution | done |
| Edges | Sobel, Laplacian, Canny (NMS + hysteresis) | done |
| Morphology | erode, dilate, open, close, gradient, top-hat, black-hat | done |
| Geometry | flip, rotate90, arbitrary rotate, crop, translate, resize nearest + bilinear | done |
| Analysis | histogram, percentile, Otsu, adaptive threshold, connected components + centroid, integral image, template matching, distance transform | done |
| Robustness | 0x0/invalid input never crashes; documented fallbacks | done, tested |

**Classification: complete for the grayscale-CV core criteria
above; partial against the full spec Media Engine / OpenCV.**
Named gaps: colour images (RGB lives in `std/media.yev` /
`std/gfx.yev`), PNG/JPEG codecs in this unit (baseline JPEG
decode is in `std/media.yev`), feature detectors (Harris/SIFT),
Hough transforms, bilateral filter, FFT-based matching
(template match is brute-force SSD).

## std/audio.yev — synthesis, WAV, DSP, analysis

| Area | Criterion | Status |
|---|---|---|
| IO | WAV write 16-bit PCM; read 8/16/24/32-bit PCM, 32-bit float, WAVE_FORMAT_EXTENSIBLE, extra chunks skipped | done |
| Synthesis | sine/square/saw/triangle/noise tones, MIDI melody | done (pre-existing) |
| Mixing/editing | mix, concat, gain, fades, ADSR, reverse, normalize, channel extract, stereo join, trim, silence trim, equal-power crossfade, constant-power pan, DC removal | done |
| DSP | biquad low/high-pass, feedback echo, compressor (envelope follower), limiter, linear resampling | done |
| Analysis | peak, RMS, Goertzel probe + dominant frequency, FFT magnitude spectrum, spectral centroid, autocorrelation pitch, zero-crossing rate | done |
| Robustness | invalid buffers/parameters clone or return documented sentinels, never crash | done, tested |

**Classification: complete for the sample-domain audio criteria
above; partial against the spec Audio/Media engines.** Named
gaps: playback/recording, audio sessions, routing,
interruption/focus policy (platform backend;
`std/media_session.yev` is the policy model, not a device),
MP3/AAC/FLAC codecs, MIDI file IO, anti-aliased resampling
(linear only, documented), band-pass/notch biquads, pitch
accuracy ~0.3% on pure tones (autocorrelation + parabolic
refinement).

## std/ml.yev — classical machine learning

| Area | Criterion | Status |
|---|---|---|
| Algebra | dense matrix add/scale/transpose/multiply, dot/norm/distance | done (pre-existing) |
| Regression | least-squares linear, multi-feature gradient descent, logistic | done (pre-existing) |
| Classification | kNN, CART decision tree (Gini, depth/min-leaf, zero-gain splits for XOR), Gaussian naive Bayes | done |
| Clustering / reduction | k-means (deterministic farthest-point init), PCA (power iteration + deflation + orthogonalisation, explained variance) | done |
| Preprocessing | fitted standard scaler (fit/transform/inverse), polynomial features, seeded split | done |
| Evaluation | MSE/RMSE/MAE/R², accuracy, confusion, precision/recall/F1, log loss, k-fold CV (tree, kNN) | done |
| Persistence | decision tree text serialisation with validating parser | done |
| Robustness | ragged/empty/mismatched input → `trained=false` / documented sentinels, never crash; fully deterministic | done, tested |

**Classification: complete for the classical-ML core criteria
above; partial against the spec ML Engine.** Named gaps: no
neural networks/autograd/GPU, no SVM or ensemble methods
(random forest/gradient boosting), no sparse data, no external
model runtime (ONNX / trusted backends), serialisation only for
decision trees (thresholds recovered to 1e-6), no hyperparameter
search.

## Honest overall statement

These three units are complete **by the scoped criteria in this
document** and verified against external references. They do not
make the spec's Media, Audio or ML engines complete in the
documents' full sense: capture/playback hardware, codecs beyond
WAV/PGM, colour vision, and ML backends remain open, as do all
other engines/libraries (unchanged this wave, still partial).
Total std units: 73, every named engine/library still has its
standalone `std/*.yev` file.

## Update — closure stage 3 (2026-12-26)

The named gaps above that were closable here are now closed
(verified in `scripts/check_closure_stage3.py`, 83/83 with the
TLS/registry tracks): vision gained colour RGB + HSV, PPM
P6/P3, bilateral filtering, Harris corners, Hough lines and
NCC template matching; audio gained the full RBJ biquad set
(band-pass/notch/peaking/shelves), Blackman windowed-sinc
anti-aliased resampling, G.711 mu-law/A-law, Standard MIDI
File read/write and MFCCs; ml gained an MLP, linear and RBF
kernel SVMs, random forest (bagged CART + OOB, no per-split
feature subsampling), gradient boosting, sparse vectors,
grid search and linear/SVM/k-means/MLP serialisation.
Remaining named gaps: SIFT/descriptors and FFT matching,
PNG/JPEG in the vision unit, camera/playback/recording
device backends, MP3/AAC/FLAC, GPU, general autograd,
ONNX/trusted external model runtime, sparse training beyond
vector ops. Classification stays partial against the full
spec engines; see `docs/closure-stage3.md`.
