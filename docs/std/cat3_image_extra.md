# `std/cat3_image_extra.yev`

YEV cat3 image-extra library (written in YEV, group3 sweep).

std/image.yev honestly states: no WebP/HEIC/AVIF codec
exists in YEV yet, so WebP sniffs as unknown. This unit
closes the parts that are real, verifiable computation:
* a complete QOI codec (the simple lossless format other
ecosystems ship in their image stacks): encode a canvas
to spec-exact QOI bytes and decode them back pixel-exact,
fail-closed on truncated/malformed input;
* a WebP container probe: RIFF/WEBP recognition plus
dimensions/alpha/animation facts from VP8X, VP8L and
lossy VP8 headers, so a photo app can identify and lay
out a real .webp before any pixel decode. Pixel decoding
of WebP/HEIC/AVIF is NOT claimed here.

## Status

**(3) not yet complete in the documents' full sense** — component `image`; audit basis: category-sweep group 3; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_image_extra.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat3_image_extra.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat3WebpInfo`

## Functions

11 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_image_extra.yev` and by `yevc doc std/cat3_image_extra.yev`.

```text
fn cat3img_tag(data: &String, at: Int, tag: &String) -> Bool
fn cat3img_u32be(v: Int) -> String
fn cat3img_read_u32be(data: &String, at: Int) -> Int
fn cat3img_read_u24le(data: &String, at: Int) -> Int
fn cat3_qoi_is_qoi(data: &String) -> Bool
fn cat3_qoi_hash(r: Int, g: Int, b: Int, a: Int) -> Int
fn cat3_qoi_encode(canvas: &GfxCanvas) -> String
fn cat3_qoi_decode(data: &String) -> Option<GfxCanvas>
fn cat3_webp_bad(error: &String) -> Cat3WebpInfo
fn cat3_webp_probe(data: &String) -> Cat3WebpInfo
fn cat3_img_format_name(data: &String) -> String
```
