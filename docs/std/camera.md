# `std/camera.yev`

YEV camera engine (written in YEV): the platform-independent
model of a phone camera -- device registry, session state
machine, configuration validation and explicit capture outcomes.

Honest scope: this layer does NOT touch camera hardware. There
is no sensor, no preview surface and no image data here. The
platform adapter enumerates the real devices into CamDevice
records, asks the OS for permission, runs the real capture, and
feeds the OS outcome back in; this engine decides what may be
attempted, in which order, and records what happened. Every
place the OS or the user decides (permission granted, capture
cancelled, hardware busy/unavailable) is an explicit input and
an explicit outcome code, never a silent success.

Rules enforced here:
* a session moves closed -> open -> preview -> capturing only
through valid transitions; invalid attempts change nothing,
return a named outcome and are counted in `rejected`.
* configuration (resolution, fps, zoom, flash, focus point,
exposure) is validated against the selected device's declared
limits; out-of-range values are refused, not silently
clamped (cam_clamp_zoom exists for UIs that want clamping).
* a capture only counts when the OS reports success with a
positive byte count; denial/cancellation/busy are recorded
as last_outcome and never increment the capture counter.

## Adapter status

Adapter status (closure36-c): DECISION LAYER ONLY in std.
A real Camera2 preview session exists in
android/java/com/yev/tasks/YevHardwareSessions.java
(startCameraPreview, compile-verified against android.jar)
but nothing instantiates or calls it, the Tasks manifest
declares no CAMERA permission, and there is no generic
YEV-facing camera channel yet; the C bridge only probes
camera hardware/permission facts. No capture path is wired.

## Status

**(2) complete except deferred device/platform proof** — component `camera`; audit basis: closure16-d (2) list #3. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/camera.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/camera.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/camera.yev (see docs/std/camera.md).
// Build and run: yevc run examples/std/camera.yev
// Expected stdout:
// valid=true
// supports=true
// zoom=10000
// state=closed
import "../../std/camera.yev";

fn main() -> Int {
    let dev = cam_device_new(
        &"back",
        CAM_LENS_BACK,
        4032,
        3024,
        60,
        true,
        1000,
        10000,
        0 - 2000,
        2000
    );
    println("valid=" + to_string(cam_device_is_valid(&dev)));
    println("supports=" + to_string(cam_supports_resolution(&dev, 1920, 1080, 30)));
    println("zoom=" + to_string(cam_clamp_zoom(&dev, 99999)));
    println("state=" + cam_state_name(0));
    return 0;
}
```

Output:

```output
valid=true
supports=true
zoom=10000
state=closed
```

## Types

- `struct CamDevice`
- `struct CamSession`
- `struct CamCaptureResult`
- `struct CamAspect`
- `struct CamRect`
- `struct CamSize`
- `struct CamRecording`
- `struct CamManualControls`
- `struct CamBurstPlan`

## Constants

`CAM_OK`, `CAM_DENIED`, `CAM_CANCELLED`, `CAM_UNAVAILABLE`, `CAM_INVALID`, `CAM_BUSY`, `CAM_ERROR`, `CAM_NOT_READY`, `CAM_LENS_BACK`, `CAM_LENS_FRONT`, `CAM_LENS_EXTERNAL`, `CAM_MODE_PHOTO`, `CAM_MODE_VIDEO`, `CAM_FLASH_OFF`, `CAM_FLASH_AUTO`, `CAM_FLASH_ON`, `CAM_FLASH_TORCH`, `CAM_FOCUS_AUTO`, `CAM_FOCUS_CONTINUOUS`, `CAM_FOCUS_MANUAL`, `CAM_FOCUS_LOCKED`, `CAM_STATE_CLOSED`, `CAM_STATE_OPEN`, `CAM_STATE_PREVIEW`, `CAM_STATE_CAPTURING`, `CAM_QUALITY_LOW`, `CAM_QUALITY_MEDIUM`, `CAM_QUALITY_HIGH`, `CAM_QUALITY_ULTRA`

## Functions

66 top-level functions. Methods on the types above are documented by their declarations in `std/camera.yev` and by `yevc doc std/camera.yev`.

```text
fn cam_copy(s: &String) -> String
fn cam_is_blank(s: &String) -> Bool
fn cam_outcome_name(outcome: Int) -> String
fn cam_state_name(state: Int) -> String
fn cam_lens_name(lens: Int) -> String
fn cam_device_new(id: &String, lens: Int, max_width: Int, max_height: Int, max_fps: Int, has_flash: Bool, min_zoom_milli: Int, max_zoom_milli: Int, min_exposure_milli: Int, max_exposure_milli: Int) -> CamDevice
fn cam_device_is_valid(d: &CamDevice) -> Bool
fn cam_supports_resolution(d: &CamDevice, width: Int, height: Int, fps: Int) -> Bool
fn cam_clamp_zoom(d: &CamDevice, zoom_milli: Int) -> Int
fn cam_clamp_exposure(d: &CamDevice, exposure_milli: Int) -> Int
fn cam_session_new() -> CamSession
fn cam_device_count(s: &CamSession) -> Int
fn cam_find_device(s: &CamSession, id: &String) -> Int
fn cam_find_lens(s: &CamSession, lens: Int) -> Int
fn cam_add_device(s: &mut CamSession, device: CamDevice) -> Bool
fn cam_selected_device(s: &CamSession) -> Int
fn cam_reject(s: &mut CamSession, outcome: Int) -> Int
fn cam_open(s: &mut CamSession, id: &String, permission_granted: Bool, os_available: Bool) -> Int
fn cam_configure(s: &mut CamSession, width: Int, height: Int, fps: Int, mode: Int) -> Int
fn cam_is_configured(s: &CamSession) -> Bool
fn cam_start_preview(s: &mut CamSession) -> Int
fn cam_stop_preview(s: &mut CamSession) -> Int
fn cam_close(s: &mut CamSession) -> Int
fn cam_switch_lens(s: &mut CamSession, lens: Int, permission_granted: Bool, os_available: Bool) -> Int
fn cam_set_zoom(s: &mut CamSession, zoom_milli: Int) -> Int
fn cam_zoom_crop_width(sensor_width: Int, zoom_milli: Int) -> Int
fn cam_set_flash(s: &mut CamSession, flash: Int) -> Int
fn cam_set_focus(s: &mut CamSession, focus: Int, x_milli: Int, y_milli: Int) -> Int
fn cam_set_exposure(s: &mut CamSession, exposure_milli: Int) -> Int
fn cam_begin_capture(s: &mut CamSession) -> Int
fn cam_finish_capture(s: &mut CamSession, os_outcome: Int, bytes: Int) -> CamCaptureResult
fn cam_cancel_capture(s: &mut CamSession) -> Int
fn cam_capture(s: &mut CamSession, os_outcome: Int, bytes: Int) -> CamCaptureResult
fn cam_gcd(a: Int, b: Int) -> Int
fn cam_aspect_reduced(width: Int, height: Int) -> CamAspect
fn cam_megapixels_milli(width: Int, height: Int) -> Int
fn cam_raw_frame_bytes(width: Int, height: Int, bytes_per_pixel: Int) -> Int
fn cam_preview_crop(sensor_w: Int, sensor_h: Int, view_w: Int, view_h: Int) -> CamRect
fn cam_log2(x: Float) -> Float
fn cam_atan(x: Float) -> Float
fn cam_ev100_milli(f_number_x100: Int, shutter_den: Int) -> Int
fn cam_fov_milli_deg(focal_mm_x10: Int, sensor_width_mm_x10: Int) -> Int
fn cam_hyperfocal_mm(focal_mm_x10: Int, f_number_x100: Int, coc_um: Int) -> Int
fn cam_size(width: Int, height: Int) -> CamSize
fn cam_even_down(v: Int) -> Int
fn cam_quality_size(d: &CamDevice, quality: Int) -> CamSize
fn cam_choose_size(sizes: &List<CamSize>, target_w: Int, target_h: Int, max_w: Int, max_h: Int) -> Int
fn cam_output_rotation(sensor_deg: Int, device_deg: Int, lens: Int) -> Int
fn cam_preview_mirrored(lens: Int) -> Bool
fn cam_capture_mirrored(lens: Int) -> Bool
fn cam_frame_interval_milli_ms(fps: Int) -> Int
fn cam_dof_limits_mm(focal_mm_x10: Int, f_number_x100: Int, coc_um: Int, focus_mm: Int) -> List<Int>
fn cam_remove_device(s: &mut CamSession, id: &String) -> Bool
fn cam_lens_count(s: &CamSession, lens: Int) -> Int
fn cam_session_invariant_ok(s: &CamSession) -> Bool
fn cam_recording_new() -> CamRecording
fn cam_recording_begin(s: &CamSession, r: &mut CamRecording, now_ms: Int) -> Int
fn cam_recording_elapsed_ms(r: &CamRecording, now_ms: Int) -> Int
fn cam_recording_pause(r: &mut CamRecording, now_ms: Int) -> Int
fn cam_recording_resume(r: &mut CamRecording, now_ms: Int) -> Int
fn cam_recording_finish(r: &mut CamRecording, os_outcome: Int, bytes: Int, now_ms: Int) -> Int
fn cam_recording_bitrate_bps(r: &CamRecording) -> Int
fn cam_manual_new(iso: Int, shutter_den: Int, white_balance_kelvin: Int, f_number_x100: Int) -> CamManualControls
fn cam_manual_is_valid(m: &CamManualControls, min_iso: Int, max_iso: Int) -> Bool
fn cam_manual_ev_milli(m: &CamManualControls) -> Int
fn cam_burst_plan(frames: Int, interval_ms: Int, bytes_per_frame: Int) -> CamBurstPlan
```
