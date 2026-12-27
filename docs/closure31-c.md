# Closure batch 31 track C — vision enumeration audit

Base `53ae557` (closure batch 30 merged), branch
`closure31-c`, worktree `~/workspace/yev-wt31c`.
No push, no new std units, additions only.
Blocked content untouched (`selfhost/`, `yev.net`
runtime UTS #46/DNSSEC, `yev.device`/`yev.media`
track — `std/media.yev` read for evidence only,
not edited). Phone/device proof last.

Counters **unchanged: 118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31, no stage 1–13 fully
closed.** Vision **stays (3) partial** under the
`docs/CLOSURE_PASS.md` / `docs/closure30-audit.md`
definitions — (1) every document item implemented
and tested here; (2) logic complete and tested
here, only platform adapter/device proof deferred;
(3) named remainders remain. The enumeration below
is why: real closable-here gaps were closed this
batch, but named logic, governance, model and
blocked remainders remain, so promotion to (1) or
(2) would be assertion, not audit.

## What the documents actually require

The main specification names vision exactly once,
in 20.17 (future specialised packages): `yev.vision`
*may be added* alongside ai/ml/game/audio/video/
geo/server/cloud, and such packages do **not**
enter the minimal standard library until five
gates are met — need proven, API stability,
dependency policy, licensing, and security. There
is no Vision Engine row in the chapter-18 engine
table (Media P2, Device P2, ML P3, Resource P1 and
Graphics 3D P2 are the neighbours), and no vision
function list anywhere in either document. The
Mobile Extensions document never names `yev.vision`
either; its vision-adjacent requirements are
9.1 (on-device AI), 9.2 (image & document
processing) and chapter 6 (Camera / Media & Photo
engines). Every such item is enumerated below.

## Enumeration table

Status: done-here = implemented and tested here;
closed-31c = closed this batch; partial = real
logic with a named remainder; declared = by design
in the documents; device/external/blocked as named.

| # | Document item | Evidence | Status |
|---|---|---|---|
| 1 | Spec 20.17: `yev.vision` may be added as a future specialised package | `std/vision.yev`, 148 functions: point ops, filters, Canny/Sobel/Laplacian, morphology, geometry, colour/HSV, PGM/PPM IO, bilateral, Harris, Hough, template matching (SSD/NCC/FFT/sub-pixel/multi-scale), phase + Fourier-Mellin, SIFT keypoints/descriptors/matching (incl. refined, kd-tree) | done-here, far beyond the document's one line |
| 2 | Spec 20.17 gate: need proven before entering minimal stdlib | No recorded gate decision in repo docs | declared/governance — unmet |
| 3 | Spec 20.17 gate: API stability | API is broad and still growing (this batch adds 8 functions); no stability declaration | declared/governance — unmet |
| 4 | Spec 20.17 gate: dependency policy | Vision has zero dependencies (pure YEV, no imports); policy itself not recorded for this package | partial (fact holds, decision unrecorded) |
| 5 | Spec 20.17 gate: licensing | Repo MIT licence covers the tree; no per-package licence decision recorded | declared/governance — unrecorded |
| 6 | Spec 20.17 gate: security | Fail-closed metadata stripping added this batch; no security review recorded for the package | partial |
| 7 | Spec ch.18: no Vision Engine; Media Engine P2 (audio/video/images/codec/capture) | `std/media.yev` BMP/PNG/JPEG codecs (256 functions, read-only evidence) | partial — belongs to (3) Media/`yev.media`, blocked track |
| 8 | Spec ch.18: Device Engine P2 (camera/location/sensors/haptics/share) | `std/camera.yev` session/decision logic (66 functions), component (2) camera | device proof deferred |
| 9 | Spec ch.18: ML Engine P3 (run ML models via trusted backends) | `std/ml.yev` (293 functions) incl. ONNX import subset; header states no GPU, no external model runtime | partial — GPU/large-model runtime external |
| 10 | Spec ch.18: Resource Engine P1 (images/fonts/audio, multi-resolution) | Thumbnail/resize now in vision; resource component already (2) | done-here (logic) |
| 11 | Spec 20.14: `ImageDecoder.decode`, `ImageEncoder.encode` | JPEG/PNG/BMP decode+encode in `std/media.yev`; PGM/PPM in vision | partial — `yev.media` blocked track |
| 12 | Spec 20.14: `Camera.capture`, `MediaPicker.pick`, all under OS permissions/user consent | Camera session logic done; capture/picker are platform adapters | device + blocked track |
| 13 | Spec 20.13: `Bitmap`, `drawImage`, `loadTexture` | `yev.graphics` component (2), not vision | done-here (logic), other component |
| 14 | Mobile 9.2: crop images | `vision_crop` | done-here |
| 15 | Mobile 9.2: resize images | `vision_resize_nearest`, `vision_resize_bilinear`, rotate/translate/flip | done-here |
| 16 | Mobile 9.2: compress images | JPEG/PNG encode in `std/media.yev` (quality parameter) | partial — blocked track owns the codec |
| 17 | Mobile 9.2: extract metadata | `media_jpeg_metadata`: JFIF density, EXIF orientation, ICC, comment; no GPS/full-EXIF fields, no PNG text-chunk reading | partial — named logic remainder in blocked `std/media.yev` |
| 18 | Mobile 9.2: OCR when a suitable engine is available | No OCR engine; condition in the document is explicitly conditional | declared-conditional + model/external |
| 19 | Mobile 9.2: protect location metadata per user settings | `vision_strip_jpeg_metadata` (APP1–APP15 incl. EXIF/GPS + COM removed, scan verbatim), `vision_strip_png_metadata` (tEXt/zTXt/iTXt/eXIf/tIME removed), both fail closed on malformed input | closed-31c |
| 20 | Mobile 9.2: protect faces and sensitive content per user settings | `vision_redact_region`, `vision_color_redact_region`, `vision_pixelate_region` destroy caller-supplied rectangles | closed-31c (destruction); face/sensitive *detection* is model/device |
| 21 | Mobile 9.1: classification, recognition on text/images/audio, local summarisation | `std/ml.yev` classifiers (kNN/tree/naive Bayes/MLP/CNN ops), SIFT descriptors, `vision_hog_features` added this batch as the image feature vector a local classifier consumes; no trained model, no OCR/speech recogniser | partial — model/external |
| 22 | Mobile 9.1: explicit local-vs-remote choice, declare data leaving to network | `std/ai.yev` placement + declared-transfer logic (41 functions) | done-here (logic) |
| 23 | Mobile 9.1: detect CPU/GPU/Neural Accelerator capability safely | Capability is reported by platform adapter; no probe here | device |
| 24 | Mobile 9.1: model loading, integrity, version, size management | `std/ai.yev` fingerprint/version/size verification | done-here (logic); model distribution external |
| 25 | Mobile 9.1: measure memory/thermal/power, stop or degrade | `std/ai.yev` budget degrade/stop logic; real sensors are adapter-reported | partial — device sensors |
| 26 | Mobile 9.1: privacy interfaces, no local data leaves without explicit permission | `std/ai.yev` undeclared-transfer refusal; strip/redact above | done-here (logic) |
| 27 | Mobile ch.6: Camera Engine (discover, preview, capture photo/video, flash, lens switch, quality) | `std/camera.yev` decision/session logic; sensor/preview surface absent by design | device proof deferred, component (2) |
| 28 | Mobile ch.6: Media & Photo Engine — pick photos/video, share media | Platform picker/share adapters | device |
| 29 | Mobile ch.6: create/read thumbnails | `vision_thumbnail`, `vision_color_thumbnail` (aspect-preserving, never upscale); reading embedded JPEG thumbnails not implemented | closed-31c (create); embedded-thumbnail read partial in blocked media |
| 30 | Mobile ch.6: media information | JPEG info/metadata in `std/media.yev` (see #17) | partial — blocked track |
| 31 | Mobile ch.6: every operation returns explicit success/deny/cancel/unavailable/system-failure | Camera/AI outcome logic | done-here (logic) |
| 32 | Mobile ch.10: least privilege, input validation, dependency updates (general) | Fail-closed parsers in vision strip functions; permissions are OS adapters | partial — device/platform |

## Closed this batch (closable-here, real code + oracle tests)

Additions only to `std/vision.yev` (+8 functions,
148 total), example `examples/closure31_c.yev`,
checks `scripts/check_closure31_c.py` with
independent Python oracles (bilinear thumbnail
values, redact/pixelate means, JPEG/PNG strip
byte-equality, HOG milli values within tolerance):

- `vision_thumbnail` / `vision_color_thumbnail` —
  Mobile ch.6 thumbnail creation (#29).
- `vision_redact_region` / `vision_color_redact_region`
  / `vision_pixelate_region` — Mobile 9.2 face and
  sensitive-content protection (#20).
- `vision_strip_jpeg_metadata` /
  `vision_strip_png_metadata` — Mobile 9.2 location
  metadata protection, fail closed (#19).
- `vision_hog_features` — Mobile 9.1 image
  classification feature vector (#21).

## Remaining, classified by name

- **Declared/governance:** 20.17 gates #2/#3/#5
  (need proven, API stability, licensing decision)
  and the unrecorded halves of #4/#6; OCR's
  "when a suitable engine is available" condition
  (#18).
- **Device:** camera sensor/preview/capture, media
  picker, sharing, CPU/GPU/NPU probing, thermal/
  power/memory sensors, OS permissions (#8, #12,
  #23, #25, #27, #28, #32).
- **External/model:** trained classification/
  recognition models, OCR engine, face/sensitive
  detection model, GPU/large-model runtime, model
  distribution (#9, #18, #20 detection, #21, #24).
- **Blocked:** `yev.device`/`yev.media` track owns
  the codec/metadata remainders #7, #11, #16, #17
  (GPS/full-EXIF extraction, PNG text reading),
  #29 embedded-thumbnail reading, #30. Not
  attempted here by instruction.
- **Closable-here logic remainders:** none named
  left in `std/vision.yev` itself against the two
  documents — the document surface for vision is
  one conditional line plus the 9.1/9.2/ch.6 items
  above, and each is now done, declared, device,
  external/model, or blocked. That is exactly why
  the verdict is still (3), not (2): (2) allows
  only deferred device proof, and vision also
  carries unmet 20.17 governance gates, model/
  external items, and blocked-track remainders.
  Promoting it would redefine the counter.

## Verification

`scripts/check_closure31_c.py` — see run report in
the batch summary (x/x). Release build sequential
with `TMPDIR=target/check-tmp`. No push.
