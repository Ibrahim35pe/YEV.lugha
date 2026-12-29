# `std/motion.yev`

YEV motion library (written in YEV): easing curves,
crossfades and Ken Burns camera moves for still images,
UI transitions and frame-based video. All progress
values are per-mille (0..1000) so animation timing is
exact integer arithmetic, independent of frame rate:
the caller maps elapsed time to progress and these
functions shape it. Resampling delegates to the smooth
(area/bilinear) blit in std/gfx.yev, never nearest.

## Status

**(1) complete in full here** — component `media`; audit basis: easing/crossfade/Ken Burns in YEV; host-tested example. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/motion.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/motion.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/motion.yev (see docs/std/motion.md).
// Build and run: yevc run examples/std/motion.yev
// Expected stdout:
// smoothstep_500=500
// ease_out_500=875
// lerp=75
// ping_pong_1500=500
import "../../std/motion.yev";

fn main() -> Int {
    println("smoothstep_500="
        + to_string(motion_smoothstep(500)));
    println("ease_out_500="
        + to_string(motion_ease_out_cubic(500)));
    println("lerp=" + to_string(motion_lerp(0, 100, 750)));
    println("ping_pong_1500="
        + to_string(motion_ping_pong(1500)));
    return 0;
}
```

Output:

```output
smoothstep_500=500
ease_out_500=875
lerp=75
ping_pong_1500=500
```

## Functions

10 top-level functions. Methods on the types above are documented by their declarations in `std/motion.yev` and by `yevc doc std/motion.yev`.

```text
fn motion_clamp(t: Int) -> Int
fn motion_smoothstep(t: Int) -> Int
fn motion_ease_out_cubic(t: Int) -> Int
fn motion_ease_in_out_cubic(t: Int) -> Int
fn motion_ease_out_back(t: Int) -> Int
fn motion_lerp(from: Int, to: Int, t: Int) -> Int
fn motion_ping_pong(t: Int) -> Int
fn motion_crossfade(from: &GfxCanvas, to: &GfxCanvas, t: Int) -> GfxCanvas
fn motion_ken_burns(src: &GfxCanvas, w: Int, h: Int, t: Int, zoom_mille: Int, pan_x: Int, pan_y: Int) -> GfxCanvas
fn motion_fade(canvas: &GfxCanvas, color: Int, t: Int) -> GfxCanvas
```
