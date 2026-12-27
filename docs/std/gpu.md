# `std/gpu.yev`

YEV GPU decision layer (written in YEV): capability tiers,
fallback chain, frame-budget accounting and adaptive
quality. Codes mirror android/yev_android_logic.h (yev_gpu_*).

Honest scope: this layer renders nothing. The current
Android renderer is software (an RGB frame from YEV); this
layer decides which tier a device should use, how failure
falls back, and how frame time maps to quality steps, so
the GLES/Vulkan renderers plug into tested policy instead
of ad-hoc checks. No fps claim is made for any device:
budgets are arithmetic, proof needs a real device.

Rules:
* Vulkan only with a new-enough API and enough RAM for
driver + pipeline cache; GLES3 is the safe accelerated
tier; GLES2 below that; software always works.
* Fallback is strictly down the chain and a failed tier
is never retried in the same session (init failure,
device lost and shader-compile failure all count).
* Quality steps down fast (over-budget EMA, thermal
pressure, battery saver) and up slow (well under
budget plus a cooldown) -- hysteresis, no oscillation.
* Texture caps per tier are respected before allocation.

Adapter status (closure36-c): DECISION LAYER ONLY. The C
bridge probes GLES version and Vulkan feature presence and
computes a tier ceiling; the renderer is software RGB.
No GLES/Vulkan renderer exists yet, so no tier above
software is ever actually selected for drawing.

## Adapter status

Adapter status (closure36-c): DECISION LAYER ONLY. The C
bridge probes GLES version and Vulkan feature presence and
computes a tier ceiling; the renderer is software RGB.
No GLES/Vulkan renderer exists yet, so no tier above
software is ever actually selected for drawing.

## Status

**(3) not yet complete in the documents' full sense** — component `gpu`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/gpu.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/gpu.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/gpu.yev (see docs/std/gpu.md).
// Build and run: yevc run examples/std/gpu.yev
// Expected stdout:
// tier=vulkan
// budget_us=16666
// max_texture=4096
import "../../std/gpu.yev";

fn main() -> Int {
    println("tier=" + gpu_tier_name(gpu_tier_from_facts(3200, 13, 8192)));
    println("budget_us=" + to_string(gpu_frame_budget_us(60)));
    println("max_texture=" + to_string(gpu_max_texture(2)));
    return 0;
}
```

Output:

```output
tier=vulkan
budget_us=16666
max_texture=4096
```

## Types

- `struct GpuDevice`
- `struct GpuSession`

## Constants

`GPU_SOFTWARE`, `GPU_GLES2`, `GPU_GLES3`, `GPU_VULKAN`, `GPU_THERMAL_NONE`, `GPU_THERMAL_LIGHT`, `GPU_THERMAL_MODERATE`, `GPU_THERMAL_SEVERE`, `GPU_QUALITY_MAX`, `GPU_QUALITY_COOLDOWN_FRAMES`

## Functions

16 top-level functions. Methods on the types above are documented by their declarations in `std/gpu.yev` and by `yevc doc std/gpu.yev`.

```text
fn gpu_device_new(gles_milli: Int, vulkan_x10: Int, ram_mb: Int, refresh_hz: Int) -> GpuDevice
fn gpu_tier_from_facts(gles_milli: Int, vulkan_x10: Int, ram_mb: Int) -> Int
fn gpu_fallback_next(tier: Int) -> Int
fn gpu_tier_name(tier: Int) -> String
fn gpu_frame_budget_us(fps: Int) -> Int
fn gpu_jank_class(frame_us: Int, fps: Int) -> Int
fn gpu_max_texture(tier: Int) -> Int
fn gpu_texture_bytes(width: Int, height: Int, tier: Int) -> Int
fn gpu_initial_quality(tier: Int) -> Int
fn gpu_quality_step(quality: Int, max_quality: Int, ema_frame_us: Int, fps: Int, thermal: Int, battery_saver: Bool, frames_since_change: Int) -> Int
fn gpu_session_new(device: &GpuDevice) -> GpuSession
fn gpu_record_frame(s: &mut GpuSession, frame_us: Int) -> Int
fn gpu_adapt(s: &mut GpuSession, thermal: Int, battery_saver: Bool) -> Int
fn gpu_tier_failed(s: &mut GpuSession) -> Int
fn gpu_render_scale_milli(quality: Int) -> Int
fn gpu_scaled_dimension(pixels: Int, quality: Int) -> Int
```
