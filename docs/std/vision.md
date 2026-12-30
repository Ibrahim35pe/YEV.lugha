# `std/vision.yev`

YEV standard library: grayscale image processing (written in YEV).

A VisionImage is width x height pixels, row-major, each an Int
in 0 (black) .. 255 (white). Operations return NEW images and
never mutate their input (vision_set is the one exception, for
building images pixel by pixel). Neighbourhood operations
(blur, Sobel) clamp coordinates at the border -- edge pixels
replicate outward -- so output size always equals input size
and there is no darkened frame.

PGM files (vision_save_pgm / vision_load_pgm) are the portable
interchange format: binary P5 written, P5 and ASCII P2 read,
maxval up to 65535 scaled to 0..255, '#' comments accepted.

Coverage (wave-3 completion bar, docs/WAVE3_ENGINES.md):
point operations (threshold/invert/brightness/contrast/gamma/
stretch/equalize), filters (box/Gaussian/median/generic
convolution), edges (Sobel/Laplacian/Canny), morphology
(erode/dilate/open/close/gradient/top-hat/black-hat),
geometry (flip/rotate90/rotate/crop/translate/resize nearest
+ bilinear), analysis (histogram/percentile/Otsu/adaptive
threshold/connected components/integral image/template
matching/distance transform). Closure stage 3 adds colour
(VisionColorImage RGB, BT.601 luma conversion, channel
split/merge, HSV), PPM P6/P3 IO, bilateral filtering,
Harris corners, Hough lines and normalised-cross-correlation
template matching. Closure batch 10 stage 3 adds
SIFT-style scale-space keypoints with 128-d descriptors
and Lowe-ratio descriptor matching, FFT cross-correlation
template matching with exact NCC scoring, and phase
correlation. Closure batch 11 adds sub-pixel/sub-scale
Taylor-refined SIFT with optional initial doubling,
float-centre descriptors, and multi-scale + sub-pixel
FFT template matching. Honest limits: no PNG/JPEG
codec here (JPEG decode is in std/media.yev), no
camera capture (device backend).
Empty/invalid images never crash: every operation tolerates
0x0 and documents its fallback.

## Status

**(3) not yet complete in the documents' full sense** — component `vision`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/vision.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/vision.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/vision.yev (see docs/std/vision.md).
// Build and run: yevc run examples/std/vision.yev
// Expected stdout:
// valid=true
// pixel=200
// mean=125
import "../../std/vision.yev";

fn main() -> Int {
    var image = vision_new(2, 2, 100);
    vision_set(&mut image, 0, 0, 200);
    println("valid=" + to_string(vision_is_valid(&image)));
    println("pixel=" + to_string(vision_get(&image, 0, 0)));
    println("mean=" + to_string(vision_mean(&image)));
    return 0;
}
```

Output:

```output
valid=true
pixel=200
mean=125
```

## Types

- `struct VisionImage`
- `struct VisionScan`
- `struct VisionComponent`
- `struct VisionLabeling`
- `struct VisionMatch`
- `struct VisionColorImage`
- `struct VisionHsv`
- `struct VisionPoint`
- `struct VisionLine`
- `struct VisionKeypoint`
- `struct VisionDescriptorMatch`
- `struct VisionShift`
- `struct VisionKeypointF`
- `struct VisionMatchF`
- `struct VisionKdNode`
- `struct VisionKdBest`
- `struct VisionSimilarity`

## Functions

150 top-level functions. Methods on the types above are documented by their declarations in `std/vision.yev` and by `yevc doc std/vision.yev`.

```text
fn vision_slice_boundary(data: &String, at: Int) -> Bool
fn vision_byte_slice(data: &String, start: Int, end: Int) -> String
fn vision_clamp_pixel(v: Int) -> Int
fn vision_new(width: Int, height: Int, fill: Int) -> VisionImage
fn vision_from_rows(rows: &List<List<Int> >) -> VisionImage
fn vision_is_valid(img: &VisionImage) -> Bool
fn vision_get(img: &VisionImage, x: Int, y: Int) -> Int
fn vision_get_clamped(img: &VisionImage, x: Int, y: Int) -> Int
fn vision_set(img: &mut VisionImage, x: Int, y: Int, v: Int) -> Bool
fn vision_clone(img: &VisionImage) -> VisionImage
fn vision_luma(r: Int, g: Int, b: Int) -> Int
fn vision_map(img: &VisionImage, mode: Int, param: Int) -> VisionImage
fn vision_threshold(img: &VisionImage, t: Int) -> VisionImage
fn vision_invert(img: &VisionImage) -> VisionImage
fn vision_brightness(img: &VisionImage, delta: Int) -> VisionImage
fn vision_contrast(img: &VisionImage, per_mille: Int) -> VisionImage
fn vision_histogram(img: &VisionImage) -> List<Int>
fn vision_mean(img: &VisionImage) -> Int
fn vision_min(img: &VisionImage) -> Int
fn vision_max(img: &VisionImage) -> Int
fn vision_otsu_threshold(img: &VisionImage) -> Int
fn vision_binarize_otsu(img: &VisionImage) -> VisionImage
fn vision_blur_box(img: &VisionImage, radius: Int) -> VisionImage
fn vision_blur_gaussian3(img: &VisionImage) -> VisionImage
fn vision_edge_sobel(img: &VisionImage) -> VisionImage
fn vision_edge_laplacian(img: &VisionImage) -> VisionImage
fn vision_flip_horizontal(img: &VisionImage) -> VisionImage
fn vision_flip_vertical(img: &VisionImage) -> VisionImage
fn vision_rotate90(img: &VisionImage) -> VisionImage
fn vision_crop(img: &VisionImage, x0: Int, y0: Int, w: Int, h: Int) -> VisionImage
fn vision_resize_nearest(img: &VisionImage, new_w: Int, new_h: Int) -> VisionImage
fn vision_join_pieces(parts: List<String>) -> String
fn vision_to_ascii(img: &VisionImage) -> String
fn vision_pgm_encode(img: &VisionImage) -> String
fn vision_save_pgm(path: &String, img: &VisionImage) -> Bool
fn vision_scan_uint(data: &String, pos: Int) -> VisionScan
fn vision_pgm_decode(data: &String) -> Option<VisionImage>
fn vision_load_pgm(path: &String) -> Option<VisionImage>
fn vision_label_components(img: &VisionImage, threshold: Int) -> VisionLabeling
fn vision_component_count(img: &VisionImage, threshold: Int) -> Int
fn vision_largest_component(img: &VisionImage, threshold: Int) -> Option<VisionComponent>
fn vision_component_centroid_milli(c: &VisionComponent) -> (Int, Int)
fn vision_morph(img: &VisionImage, dilate: Bool) -> VisionImage
fn vision_erode(img: &VisionImage) -> VisionImage
fn vision_dilate(img: &VisionImage) -> VisionImage
fn vision_open(img: &VisionImage) -> VisionImage
fn vision_close(img: &VisionImage) -> VisionImage
fn vision_median3(img: &VisionImage) -> VisionImage
fn vision_equalize(img: &VisionImage) -> VisionImage
fn vision_integral(img: &VisionImage) -> List<Int>
fn vision_rect_sum(img: &VisionImage, table: &List<Int>, x: Int, y: Int, w: Int, h: Int) -> Int
fn vision_rect_mean_milli(img: &VisionImage, table: &List<Int>, x: Int, y: Int, w: Int, h: Int) -> Int
fn vision_percentile(img: &VisionImage, p_milli: Int) -> Int
fn vision_abs_float(x: Float) -> Float
fn vision_sin(x: Float) -> Float
fn vision_cos(x: Float) -> Float
fn vision_exp(x: Float) -> Float
fn vision_ln(x: Float) -> Float
fn vision_pow(base: Float, exponent: Float) -> Float
fn vision_gamma(img: &VisionImage, gamma: Float) -> VisionImage
fn vision_stretch(img: &VisionImage, lo: Int, hi: Int) -> VisionImage
fn vision_stretch_auto(img: &VisionImage) -> VisionImage
fn vision_convolve(img: &VisionImage, kernel: &List<Int>, size: Int, divisor: Int, offset: Int) -> VisionImage
fn vision_resize_bilinear(img: &VisionImage, new_w: Int, new_h: Int) -> VisionImage
fn vision_rotate(img: &VisionImage, degrees: Float, fill: Int) -> VisionImage
fn vision_translate(img: &VisionImage, dx: Int, dy: Int, fill: Int) -> VisionImage
fn vision_adaptive_threshold(img: &VisionImage, radius: Int, offset: Int) -> VisionImage
fn vision_template_match(img: &VisionImage, template: &VisionImage) -> VisionMatch
fn vision_distance_transform(img: &VisionImage) -> List<Int>
fn vision_morph_gradient(img: &VisionImage) -> VisionImage
fn vision_tophat(img: &VisionImage) -> VisionImage
fn vision_blackhat(img: &VisionImage) -> VisionImage
fn vision_canny(img: &VisionImage, low: Int, high: Int) -> VisionImage
fn vision_color_new(width: Int, height: Int, r: Int, g: Int, b: Int) -> VisionColorImage
fn vision_color_is_valid(img: &VisionColorImage) -> Bool
fn vision_color_to_gray(img: &VisionColorImage) -> VisionImage
fn vision_gray_to_color(img: &VisionImage) -> VisionColorImage
fn vision_color_channel(img: &VisionColorImage, channel: Int) -> VisionImage
fn vision_color_merge(r: &VisionImage, g: &VisionImage, b: &VisionImage) -> VisionColorImage
fn vision_rgb_to_hsv(r: Int, g: Int, b: Int) -> VisionHsv
fn vision_hsv_to_rgb(hsv: &VisionHsv) -> VisionColorImage
fn vision_ppm_encode(img: &VisionColorImage) -> String
fn vision_ppm_decode(data: &String) -> Option<VisionColorImage>
fn vision_save_ppm(path: &String, img: &VisionColorImage) -> Bool
fn vision_load_ppm(path: &String) -> Option<VisionColorImage>
fn vision_bilateral(img: &VisionImage, radius: Int, sigma_space: Float, sigma_range: Float) -> VisionImage
fn vision_harris_response(img: &VisionImage, k_milli: Int) -> List<Float>
fn vision_harris_corners(img: &VisionImage, k_milli: Int, threshold_milli: Int, max_points: Int) -> List<VisionPoint>
fn vision_hough_empty() -> List<VisionLine>
fn vision_hough_lines(edges: &VisionImage, min_votes: Int, max_lines: Int) -> List<VisionLine>
fn vision_template_match_ncc(img: &VisionImage, template: &VisionImage) -> VisionMatch
fn vision_sqrt_float(x: Float) -> Float
fn vision_atan(x: Float) -> Float
fn vision_atan2(y: Float, x: Float) -> Float
fn vision_gaussian_blur_float(src: &List<Float>, w: Int, h: Int, sigma: Float) -> List<Float>
fn vision_sample_float(img: &List<Float>, w: Int, h: Int, x: Float, y: Float) -> Float
fn vision_gradient(img: &List<Float>, w: Int, h: Int, x: Int, y: Int) -> List<Float>
fn vision_sift_descriptor(img: &List<Float>, w: Int, h: Int, cx: Int, cy: Int, spacing: Float, orientation: Float) -> List<Float>
fn vision_sift_orientations(img: &List<Float>, w: Int, h: Int, cx: Int, cy: Int, sigma: Float) -> List<Float>
fn vision_sift_keypoints(img: &VisionImage, max_points: Int) -> List<VisionKeypoint>
fn vision_sift_keypoints_lowe(img: &VisionImage, max_points: Int) -> List<VisionKeypoint>
fn vision_sift_keypoints_spacing( img: &VisionImage, max_points: Int, spacing_milli: Int) -> List<VisionKeypoint>
fn vision_descriptor_distance(a: &List<Float>, b: &List<Float>) -> Float
fn vision_match_descriptor_vectors( query: &List<List<Float>>, train: &List<List<Float>>, ratio_milli: Int, cross_check: Bool) -> List<VisionDescriptorMatch>
fn vision_match_keypoints(query: &List<VisionKeypoint>, train: &List<VisionKeypoint>, ratio_milli: Int, cross_check: Bool) -> List<VisionDescriptorMatch>
fn vision_next_pow2(n: Int) -> Int
fn vision_fft1d(re: &mut List<Float>, im: &mut List<Float>, offset: Int, stride: Int, n: Int, inverse: Bool) -> Unit
fn vision_fft2d(re: &mut List<Float>, im: &mut List<Float>, w: Int, h: Int, inverse: Bool) -> Unit
fn vision_float_integral(img: &VisionImage, squared: Bool) -> List<Float>
fn vision_float_rect_sum(img: &VisionImage, table: &List<Float>, x: Int, y: Int, w: Int, h: Int) -> Float
fn vision_template_match_fft(img: &VisionImage, template: &VisionImage) -> VisionMatch
fn vision_phase_correlation(a: &VisionImage, b: &VisionImage) -> VisionShift
fn vision_gradient_f(img: &List<Float>, w: Int, h: Int, x: Float, y: Float) -> List<Float>
fn vision_sift_refine(dogs: &List<List<Float>>, w: Int, h: Int, level0: Int, x0: Int, y0: Int) -> List<Float>
fn vision_sift_orientations_f(img: &List<Float>, w: Int, h: Int, cx: Float, cy: Float, sigma: Float) -> List<Float>
fn vision_sift_descriptor_f(img: &List<Float>, w: Int, h: Int, cx: Float, cy: Float, spacing: Float, orientation: Float) -> List<Float>
fn vision_sift_keypoints_refined( img: &VisionImage, max_points: Int, double_initial: Bool) -> List<VisionKeypointF>
fn vision_sift_keypoints_refined_lowe( img: &VisionImage, max_points: Int, double_initial: Bool) -> List<VisionKeypointF>
fn vision_sift_keypoints_refined_spacing( img: &VisionImage, max_points: Int, double_initial: Bool, spacing_milli: Int) -> List<VisionKeypointF>
fn vision_match_keypoints_f( query: &List<VisionKeypointF>, train: &List<VisionKeypointF>, ratio_milli: Int, cross_check: Bool) -> List<VisionDescriptorMatch>
fn vision_ncc_score_at(img: &VisionImage, template: &VisionImage, x: Int, y: Int) -> Int
fn vision_parabolic_offset(left: Float, centre: Float, right: Float) -> Float
fn vision_template_match_fft_subpixel( img: &VisionImage, template: &VisionImage) -> VisionMatchF
fn vision_template_match_fft_multiscale( img: &VisionImage, template: &VisionImage, scales_milli: &List<Int>) -> VisionMatchF
fn vision_kd_sort(train: &List<List<Float>>, indices: &mut List<Int>, axis: Int) -> Unit
fn vision_kd_build(train: &List<List<Float>>, indices: &List<Int>, dim: Int, nodes: &mut List<VisionKdNode>) -> Int
fn vision_kd_consider(best: &mut VisionKdBest, index: Int, dist_sq: Float) -> Unit
fn vision_kd_search(train: &List<List<Float>>, nodes: &List<VisionKdNode>, node_id: Int, query: &List<Float>, best: &mut VisionKdBest) -> Unit
fn vision_match_descriptor_vectors_kdtree( query: &List<List<Float>>, train: &List<List<Float>>, ratio_milli: Int, cross_check: Bool) -> List<VisionDescriptorMatch>
fn vision_match_keypoints_kdtree( query: &List<VisionKeypoint>, train: &List<VisionKeypoint>, ratio_milli: Int, cross_check: Bool) -> List<VisionDescriptorMatch>
fn vision_fm_floor(x: Float) -> Int
fn vision_fm_bilinear(data: &List<Float>, w: Int, h: Int, x: Float, y: Float) -> Float
fn vision_fm_logpolar(img: &VisionImage, size: Int) -> List<Float>
fn vision_fm_phase_shift(a: &List<Float>, b: &List<Float>, w: Int, h: Int) -> List<Float>
fn vision_rotate_scale(img: &VisionImage, angle_milli: Int, scale_milli: Int, dx: Int, dy: Int) -> VisionImage
fn vision_fourier_mellin(a: &VisionImage, b: &VisionImage) -> VisionSimilarity
fn vision_sift_descriptor_spacing_milli( scale_milli: Int) -> Int
fn vision_sift_descriptor_window_milli( scale_milli: Int) -> Int
fn vision_sift_keypoints_canonical( img: &VisionImage, max_points: Int) -> List<VisionKeypointF>
fn vision_sift_keypoints_spacing_checked( img: &VisionImage, max_points: Int, spacing_milli: Int) -> List<VisionKeypoint>
fn vision_sift_keypoints_refined_spacing_checked( img: &VisionImage, max_points: Int, double_initial: Bool, spacing_milli: Int) -> List<VisionKeypointF>
fn vision_thumbnail(img: &VisionImage, max_w: Int, max_h: Int) -> VisionImage
fn vision_color_thumbnail(img: &VisionColorImage, max_w: Int, max_h: Int) -> VisionColorImage
fn vision_redact_region(img: &VisionImage, x0: Int, y0: Int, w: Int, h: Int, fill: Int) -> VisionImage
fn vision_color_redact_region(img: &VisionColorImage, x0: Int, y0: Int, w: Int, h: Int, r: Int, g: Int, b: Int) -> VisionColorImage
fn vision_pixelate_region(img: &VisionImage, x0: Int, y0: Int, w: Int, h: Int, block: Int) -> VisionImage
fn vision_strip_jpeg_metadata(data: &String) -> String
fn vision_png_chunk_kept(data: &String, at: Int) -> Bool
fn vision_strip_png_metadata(data: &String) -> String
fn vision_hog_features(img: &VisionImage, cell: Int, bins: Int) -> List<Float>
```
