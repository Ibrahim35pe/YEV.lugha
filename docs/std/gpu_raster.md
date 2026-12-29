# `std/gpu_raster.yev`

YEV software rasterizer with a GPU-shaped pipeline
(written in YEV): vertex/index buffers, a programmable-
style fragment stage, depth buffer, scissor, blending
and textures, rasterised on the CPU with deterministic
integer arithmetic.

Honest scope: this is NOT a hardware GPU and does not
call GLES/Vulkan. std/gpu.yev is the decision layer that
picks a tier per device; this unit is the software tier
actually drawing -- the fallback that always works, and
the reference the accelerated tiers must match. Speed is
whatever the CPU gives (measured in the category-sweep
check, host numbers only, no device fps claim).

Pipeline shape, mirroring a GPU:
* Vertex buffer: interleaved Int attributes, stride 9:
[x, y, z, r, g, b, a, u, v]
x/y are fixed point, 256 units per pixel, origin at
the top-left, y down. z is depth 0 (near) .. 65535
(far). r/g/b/a are 0..255. u/v are fixed point,
65536 = the full texture width/height.
* Index buffer: triangle vertex indices; an empty
index buffer means sequential vertices.
* Fragment stage ("software shader"), selected by
pipeline.shader:
GPU_RASTER_FLAT     first vertex colour
GPU_RASTER_GOURAUD  interpolated vertex colour
GPU_RASTER_CHECKER  procedural checker from u/v
GPU_RASTER_UV       u/v gradient (r=u, g=v, b=128)
GPU_RASTER_TEXTURE  nearest-neighbour texture
GPU_RASTER_BILINEAR bilinear-filtered texture
Texture colour is modulated by the interpolated
vertex colour (so alpha fades work with textures).
* Depth test (less / less-equal / always) + depth
write flag, scissor rectangle, and blending:
replace, alpha-over, additive, multiply.

Coverage rule: a pixel centre inside all three edges
(edge function >= 0) is shaded. Shared edges between
adjacent triangles can therefore be shaded twice; with
alpha blending that shows as a brighter seam, so use
replace blending or opaque colours for watertight
meshes. Winding order does not matter (back faces are
drawn; there is no culling switch yet).

## Status

**(3) not yet complete in the documents' full sense** — component `gpu`; audit basis: software rasterizer with GPU-shaped pipeline on CPU; hardware GLES/Vulkan tier and device fps proof remain (new unit 2026-12-29). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/gpu_raster.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/gpu_raster.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/gpu_raster.yev (see docs/std/gpu_raster.md).
// Build and run: yevc run examples/std/gpu_raster.yev
// Expected stdout:
// checksum=4268219314
// center=2678177279
// shaded=1450 written=1450
import "../../std/gpu_raster.yev";

fn push_vertex(verts: &mut List<Int>, v: &List<Int>) -> Int {
    var i = 0;
    while i < 9 {
        verts.push(v[i]);
        i = i + 1;
    }
    return 0;
}
fn main() -> Int {
    var fb = gpu_raster_new(64, 48);
    gpu_raster_clear(
        &mut fb, gpu_raster_pack(10, 20, 30, 255), 65535);
    // One Gouraud triangle: red, green, blue corners.
    var verts: List<Int> = [];
    push_vertex(&mut verts, &gpu_raster_vertex(
        4, 4, 100, 255, 0, 0, 255, 0, 0));
    push_vertex(&mut verts, &gpu_raster_vertex(
        60, 8, 100, 0, 255, 0, 255, 65536, 0));
    push_vertex(&mut verts, &gpu_raster_vertex(
        32, 44, 100, 0, 0, 255, 255, 32768, 65536));
    var no_indices: List<Int> = [];
    let pipe = gpu_raster_pipeline(
        GPU_RASTER_GOURAUD, GPU_RASTER_BLEND_REPLACE);
    gpu_raster_draw(&mut fb, &pipe, &verts, &no_indices);
    // A translucent white quad over the middle (alpha-over).
    var quad: List<Int> = [];
    push_vertex(&mut quad, &gpu_raster_vertex(
        20, 16, 50, 255, 255, 255, 128, 0, 0));
    push_vertex(&mut quad, &gpu_raster_vertex(
        44, 16, 50, 255, 255, 255, 128, 65536, 0));
    push_vertex(&mut quad, &gpu_raster_vertex(
        44, 32, 50, 255, 255, 255, 128, 65536, 65536));
    push_vertex(&mut quad, &gpu_raster_vertex(
        20, 32, 50, 255, 255, 255, 128, 0, 65536));
    var quad_idx = [0, 1, 2, 0, 2, 3];
    let alpha_pipe = gpu_raster_pipeline(
        GPU_RASTER_GOURAUD, GPU_RASTER_BLEND_ALPHA);
    gpu_raster_draw(&mut fb, &alpha_pipe, &quad, &quad_idx);
    println("checksum=" + to_string(gpu_raster_checksum(&fb)));
    println("center=" + to_string(gpu_raster_pixel(&fb, 32, 24)));
    println("shaded=" + to_string(fb.pixels_shaded)
        + " written=" + to_string(fb.pixels_written));
    return 0;
}
```

Output:

```output
checksum=4268219314
center=2678177279
shaded=1450 written=1450
```

## Types

- `struct GpuRaster`
- `struct GpuRasterPipeline`

## Constants

`GPU_RASTER_FLAT`, `GPU_RASTER_GOURAUD`, `GPU_RASTER_CHECKER`, `GPU_RASTER_UV`, `GPU_RASTER_TEXTURE`, `GPU_RASTER_BILINEAR`, `GPU_RASTER_BLEND_REPLACE`, `GPU_RASTER_BLEND_ALPHA`, `GPU_RASTER_BLEND_ADD`, `GPU_RASTER_BLEND_MULTIPLY`, `GPU_RASTER_DEPTH_ALWAYS`, `GPU_RASTER_DEPTH_LESS`, `GPU_RASTER_DEPTH_LESS_EQUAL`, `GPU_RASTER_VERTEX_STRIDE`

## Functions

22 top-level functions. Methods on the types above are documented by their declarations in `std/gpu_raster.yev` and by `yevc doc std/gpu_raster.yev`.

```text
fn gpu_raster_pack(r: Int, g: Int, b: Int, a: Int) -> Int
fn gpu_raster_clip255(v: Int) -> Int
fn gpu_raster_red(packed: Int) -> Int
fn gpu_raster_green(packed: Int) -> Int
fn gpu_raster_blue(packed: Int) -> Int
fn gpu_raster_alpha(packed: Int) -> Int
fn gpu_raster_vertex(x_px: Int, y_px: Int, z: Int, r: Int, g: Int, b: Int, a: Int, u: Int, v: Int) -> List<Int>
fn gpu_raster_new(width: Int, height: Int) -> GpuRaster
fn gpu_raster_pipeline(shader: Int, blend: Int) -> GpuRasterPipeline
fn gpu_raster_clear(fb: &mut GpuRaster, packed_rgba: Int, depth_value: Int) -> Int
fn gpu_raster_set_scissor(fb: &mut GpuRaster, x: Int, y: Int, w: Int, h: Int) -> Int
fn gpu_raster_pixel(fb: &GpuRaster, x: Int, y: Int) -> Int
fn gpu_raster_blend(dst: Int, src: Int, mode: Int) -> Int
fn gpu_raster_texel(pipe: &GpuRasterPipeline, tx: Int, ty: Int) -> Int
fn gpu_raster_shade(pipe: &GpuRasterPipeline, r: Int, g: Int, b: Int, a: Int, u: Int, v: Int, flat_rgba: Int) -> Int
fn gpu_raster_triangle(fb: &mut GpuRaster, pipe: &GpuRasterPipeline, v0: &List<Int>, v1_in: &List<Int>, v2_in: &List<Int>) -> Int
fn gpu_raster_fetch(vertices: &List<Int>, index: Int) -> List<Int>
fn gpu_raster_draw(fb: &mut GpuRaster, pipe: &GpuRasterPipeline, vertices: &List<Int>, indices: &List<Int>) -> Int
fn gpu_raster_fill_rect(fb: &mut GpuRaster, x: Int, y: Int, w: Int, h: Int, packed_rgba: Int, blend: Int) -> Int
fn gpu_raster_checksum(fb: &GpuRaster) -> Int
fn gpu_raster_ppm(fb: &GpuRaster) -> String
fn gpu_raster_join(parts: List<String>) -> String
```
