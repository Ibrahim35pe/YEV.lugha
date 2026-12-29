# `std/scene.yev`

YEV scene painter (written in YEV): layered,
shaded landscapes for image/video apps — multi-stop
skies, radial sun/moon glow, volumetric shaded
clouds, faceted mountain ridges with snow and haze,
a reflective lake with animated ripples, pine
foregrounds and birds. phase_mille 0..1000 animates
sun arc, cloud parallax, water and birds, so one
painter serves a still image and a moving video.
Palettes: 0 sunrise, 1 moonlit night, 2 golden
desert, 3 turquoise sea. Everything is drawn with
the anti-aliased primitives of std/gfx.yev; render
at 2x and blit smooth for supersampled edges.

## Status

**(1) complete in full here** — component `media`; audit basis: layered landscape scene painter in YEV; host-tested example. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/scene.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/scene.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/scene.yev (see docs/std/scene.md).
// Build and run: yevc run examples/std/scene.yev
// Expected stdout:
// scene=160x100
// pixels=16000
import "../../std/scene.yev";

fn main() -> Int {
    let canvas = scene_canvas(160, 100, 0, 420);
    println("scene=" + to_string(canvas.w) + "x"
        + to_string(canvas.h));
    println("pixels=" + to_string(canvas.pixels.len()));
    return 0;
}
```

Output:

```output
scene=160x100
pixels=16000
```

## Functions

6 top-level functions. Methods on the types above are documented by their declarations in `std/scene.yev` and by `yevc doc std/scene.yev`.

```text
fn scene_lerp3(a: Int, b: Int, c: Int, t: Int) -> Int
fn scene_cloud(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, light: Int, shade: Int, alpha: Int) -> Unit
fn scene_ridge(canvas: &mut GfxCanvas, x0: Int, y0: Int, w: Int, h: Int, base_y: Int, peaks: &List<Int>, color: Int, light: Int, snow: Bool) -> Unit
fn scene_pine(canvas: &mut GfxCanvas, x: Int, y: Int, size: Int, color: Int) -> Unit
fn scene_paint(canvas: &mut GfxCanvas, x0: Int, y0: Int, w: Int, h: Int, palette: Int, phase_milli: Int) -> Unit
fn scene_canvas(w: Int, h: Int, palette: Int, phase_milli: Int) -> GfxCanvas
```
