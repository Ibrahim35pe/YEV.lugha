# `std/image.yev`

YEV image library (written in YEV): one door for every
still-image format the media engine speaks, plus the
filters and analysis a photo app actually needs.

std/media.yev owns the codecs (PNG/JPEG/BMP/GIF encode and
decode, all real); this unit adds what was missing above
them: format sniffing from magic bytes, decode/encode/
load/save dispatch by format, convolution filters (box
blur, sharpen, Sobel edges), colour grades (sepia,
posterize, saturation, contrast, vignette), histogram /
average / dominant colour analysis, fit-inside-box and
square thumbnails, blending and overlay compositing.

Honest scope: no WebP/HEIC/AVIF codec exists in YEV yet,
so those sniff as IMG_FORMAT_UNKNOWN and decode refuses
(None) instead of guessing. Alpha is flattened onto the
canvas RGB model of std/gfx.yev. Every filter returns a
new canvas and never mutates its input.

## Status

**(3) not yet complete in the documents' full sense** — component `media`; audit basis: media expansion: host-verified codecs/filters; device display proof pending. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/image.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/image.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/image.yev (see docs/std/image.md).
// Build and run: yevc run examples/std/image.yev
// Expected stdout:
// sniff=png
// roundtrip=32x24
// thumb=16x16
// brightness_milli=501
import "../../std/image.yev";

fn main() -> Int {
    let pattern = img_test_pattern(32, 24);
    let png = img_encode(&pattern, IMG_FORMAT_PNG, 0);
    println("sniff=" + img_format_name(img_sniff(&png)));
    match img_decode(&png) {
        Some(back) => println("roundtrip="
            + to_string(back.w) + "x" + to_string(back.h)),
        None => println("roundtrip=failed"),
    };
    let thumb = img_thumbnail_square(&pattern, 16);
    println("thumb=" + to_string(thumb.w) + "x"
        + to_string(thumb.h));
    var gray = gfx_canvas_new(4, 4, gfx_rgb(128, 128, 128));
    println("brightness_milli="
        + to_string(img_brightness_milli(&gray)));
    return 0;
}
```

Output:

```output
sniff=png
roundtrip=32x24
thumb=16x16
brightness_milli=501
```

## Constants

`IMG_FORMAT_UNKNOWN`, `IMG_FORMAT_PNG`, `IMG_FORMAT_JPEG`, `IMG_FORMAT_BMP`, `IMG_FORMAT_GIF`, `IMG_FORMAT_PPM`

## Functions

30 top-level functions. Methods on the types above are documented by their declarations in `std/image.yev` and by `yevc doc std/image.yev`.

```text
fn img_clamp_byte(v: Int) -> Int
fn img_abs(v: Int) -> Int
fn img_luminance(c: Int) -> Int
fn img_sniff(data: &String) -> Int
fn img_format_name(format: Int) -> String
fn img_format_extension(format: Int) -> String
fn img_decode(data: &String) -> Option<GfxCanvas>
fn img_encode(canvas: &GfxCanvas, format: Int, quality: Int) -> String
fn img_load(path: &String) -> Option<GfxCanvas>
fn img_save(canvas: &GfxCanvas, path: &String, format: Int, quality: Int) -> Bool
fn img_map_pixels(canvas: &GfxCanvas, kind: Int, amount: Int) -> GfxCanvas
fn img_sepia(canvas: &GfxCanvas) -> GfxCanvas
fn img_posterize(canvas: &GfxCanvas, levels: Int) -> GfxCanvas
fn img_saturation(canvas: &GfxCanvas, per_mille: Int) -> GfxCanvas
fn img_contrast(canvas: &GfxCanvas, per_mille: Int) -> GfxCanvas
fn img_temperature(canvas: &GfxCanvas, shift: Int) -> GfxCanvas
fn img_vignette(canvas: &GfxCanvas, strength: Int) -> GfxCanvas
fn img_convolve(canvas: &GfxCanvas, kernel: &List<Int>, divisor: Int, bias: Int) -> GfxCanvas
fn img_blur(canvas: &GfxCanvas, passes: Int) -> GfxCanvas
fn img_sharpen(canvas: &GfxCanvas) -> GfxCanvas
fn img_edges(canvas: &GfxCanvas) -> GfxCanvas
fn img_histogram(canvas: &GfxCanvas) -> List<Int>
fn img_average_color(canvas: &GfxCanvas) -> Int
fn img_dominant_color(canvas: &GfxCanvas) -> Int
fn img_brightness_milli(canvas: &GfxCanvas) -> Int
fn img_fit(canvas: &GfxCanvas, max_w: Int, max_h: Int, allow_upscale: Bool) -> GfxCanvas
fn img_thumbnail_square(canvas: &GfxCanvas, size: Int) -> GfxCanvas
fn img_blend(a: &GfxCanvas, b: &GfxCanvas, alpha: Int) -> GfxCanvas
fn img_overlay(base: &GfxCanvas, top: &GfxCanvas, x: Int, y: Int, alpha: Int) -> GfxCanvas
fn img_test_pattern(w: Int, h: Int) -> GfxCanvas
```
