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
template matching. Honest limits: no PNG/JPEG codec here
(JPEG decode is in std/media.yev), no SIFT/descriptors or
FFT-based matching, no camera capture (device backend).
Empty/invalid images never crash: every operation tolerates
0x0 and documents its fallback.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

## Functions

89 top-level functions. Methods on the types above are documented by their declarations in `std/vision.yev` and by `yevc doc std/vision.yev`.

```text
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
```
