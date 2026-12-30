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

closure70-b: QOI is a first-class format here (spec-exact
encode/decode, the codec cat3_image_extra pioneered --
that unit now delegates to img_qoi_*), and WebP sniffs as
IMG_FORMAT_WEBP so callers can route it to the container
probe in std/cat3_image_extra.yev.
closure71-b: TGA is a real codec here (uncompressed and
RLE truecolor/greyscale/colour-mapped decode, RLE
truecolor encode), and HEIC/AVIF sniff by their ISO-BMFF
ftyp brand so callers can route them to the platform
decoder. closure72-b: the whole Netpbm family decodes
here (P1/P4 bitmap, P2/P5 greymap, P3/P6 pixmap,
P7 PAM with grey/RGB and alpha depths, maxval scaling
incl. 16-bit samples, header comments); P3/P6 keep
sniffing as IMG_FORMAT_PPM, the rest as
IMG_FORMAT_PNM, whose encode is PAM. Honest scope: no WebP/HEIC/AVIF pixel codec
exists in YEV yet, so their decode refuses (None)
instead of guessing. Alpha is flattened
onto the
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
// qoi_sniff=qoi
// qoi_roundtrip=32x24
// webp_sniff=webp
// ext=jpeg
// brightness_milli=501
// tga_sniff=tga
// tga_roundtrip=32x24
// heic_sniff=heic
// avif_sniff=avif
// pnm_sniff=pnm
// pam_roundtrip=32x24
// pgm_sniff=pnm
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
    let qoi = img_encode(&pattern, IMG_FORMAT_QOI, 0);
    println("qoi_sniff=" + img_format_name(img_sniff(&qoi)));
    match img_decode(&qoi) {
        Some(back) => println("qoi_roundtrip="
            + to_string(back.w) + "x" + to_string(back.h)),
        None => println("qoi_roundtrip=failed"),
    };
    println("webp_sniff=" + img_format_name(img_sniff(
        &"RIFFxxxxWEBPVP8 ")));
    println("ext=" + img_format_name(
        img_format_from_extension(&".JPG")));
    var gray = gfx_canvas_new(4, 4, gfx_rgb(128, 128, 128));
    println("brightness_milli="
        + to_string(img_brightness_milli(&gray)));
    let tga = img_encode(&pattern, IMG_FORMAT_TGA, 0);
    println("tga_sniff=" + img_format_name(img_sniff(&tga)));
    match img_decode(&tga) {
        Some(back) => println("tga_roundtrip="
            + to_string(back.w) + "x" + to_string(back.h)),
        None => println("tga_roundtrip=failed"),
    };
    let heic = byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(24)
        + "ftypheic" + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(0) + "mif1heic";
    println("heic_sniff=" + img_format_name(
        img_sniff(&heic)));
    let avif = byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(24)
        + "ftypavif" + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(0) + "avifmif1";
    println("avif_sniff=" + img_format_name(
        img_sniff(&avif)));
    let pam = img_encode(&pattern, IMG_FORMAT_PNM, 0);
    println("pnm_sniff=" + img_format_name(
        img_sniff(&pam)));
    match img_decode(&pam) {
        Some(back) => println("pam_roundtrip="
            + to_string(back.w) + "x"
            + to_string(back.h)),
        None => println("pam_roundtrip=failed"),
    };
    println("pgm_sniff=" + img_format_name(img_sniff(
        &img_pgm_encode(&pattern))));
    return 0;
}
```

Output:

```output
sniff=png
roundtrip=32x24
thumb=16x16
qoi_sniff=qoi
qoi_roundtrip=32x24
webp_sniff=webp
ext=jpeg
brightness_milli=501
tga_sniff=tga
tga_roundtrip=32x24
heic_sniff=heic
avif_sniff=avif
pnm_sniff=pnm
pam_roundtrip=32x24
pgm_sniff=pnm
```

## Types

- `struct ImgPnmScan`

## Constants

`IMG_FORMAT_UNKNOWN`, `IMG_FORMAT_PNG`, `IMG_FORMAT_JPEG`, `IMG_FORMAT_BMP`, `IMG_FORMAT_GIF`, `IMG_FORMAT_PPM`, `IMG_FORMAT_QOI`, `IMG_FORMAT_WEBP`, `IMG_FORMAT_TGA`, `IMG_FORMAT_HEIC`, `IMG_FORMAT_AVIF`, `IMG_FORMAT_PNM`

## Functions

55 top-level functions. Methods on the types above are documented by their declarations in `std/image.yev` and by `yevc doc std/image.yev`.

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
fn img_u32be(v: Int) -> String
fn img_read_u32be(data: &String, at: Int) -> Int
fn img_qoi_is_qoi(data: &String) -> Bool
fn img_qoi_hash(r: Int, g: Int, b: Int, a: Int) -> Int
fn img_qoi_encode(canvas: &GfxCanvas) -> String
fn img_qoi_decode(data: &String) -> Option<GfxCanvas>
fn img_format_from_extension(ext: &String) -> Int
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
fn img_ftyp_brand(data: &String) -> String
fn img_u16le(data: &String, at: Int) -> Int
fn img_tga_looks_valid(data: &String) -> Bool
fn img_tga_pixel(data: &String, at: Int, depth: Int, cmap: &List<Int>, cmap_start: Int, mapped: Bool, grey: Bool) -> Int
fn img_tga_decode(data: &String) -> Option<GfxCanvas>
fn img_tga_encode(canvas: &GfxCanvas) -> String
fn img_pnm_is_space(b: Int) -> Bool
fn img_pnm_skip(data: &String, at: Int) -> Int
fn img_pnm_uint(data: &String, at: Int) -> ImgPnmScan
fn img_pnm_scale(v: Int, maxval: Int) -> Int
fn img_pnm_dims_ok(w: Int, h: Int) -> Bool
fn img_pam_decode(data: &String) -> Option<GfxCanvas>
fn img_pnm_raster(data: &String, at: Int, w: Int, h: Int, depth: Int, maxval: Int) -> Option<GfxCanvas>
fn img_pnm_decode(data: &String) -> Option<GfxCanvas>
fn img_pam_encode(canvas: &GfxCanvas) -> String
fn img_pgm_encode(canvas: &GfxCanvas) -> String
fn img_pbm_encode(canvas: &GfxCanvas) -> String
fn img_join_pieces(parts: &List<String>) -> String
```
