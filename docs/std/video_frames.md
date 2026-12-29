# `std/video_frames.yev`

YEV video-frames library (written in YEV): real moving
pictures above the media engine.

std/video.yev is the platform-independent decision model
(codec/container rules, recorder/playback state) and by
design holds no media bytes. This unit is the missing
media layer: a clip is a sequence of JPEG frames (the
std/media.yev codec), it encodes to and decodes from a
real RIFF AVI file with MJPG video (playable by ffmpeg/
VLC and friends), exports an animated GIF89a with a
NETSCAPE loop, and carries a pure playback timeline
(play/pause/seek/loop/tick) a player UI drives.

Honest scope: there is no H.264/HEVC/VP9/AV1 encoder or
decoder in YEV and no MP4/WebM muxer yet -- claiming
them would be a lie; MJPEG-in-AVI and animated GIF are
the real, verifiable formats today. No audio track in
the AVI yet (video-only stream). Frame dimensions are
fixed per clip; adding a different size is refused.

## Status

**(3) not yet complete in the documents' full sense** — component `video`; audit basis: media expansion: host-verified AVI-MJPEG/GIF; device playback proof pending. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/video_frames.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/video_frames.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/video_frames.yev
// (see docs/std/video_frames.md).
// Build and run: yevc run examples/std/video_frames.yev
// Expected stdout:
// frames=3
// duration_ms=250
// avi_roundtrip=3
// player_frame=1
import "../../std/video_frames.yev";

fn main() -> Int {
    var clip = vf_clip_new(32, 24, 12);
    var f = 0;
    while f < 3 {
        var frame = gfx_canvas_new(32, 24,
            gfx_rgb(40 + f * 60, 80, 160));
        let _ok = vf_clip_add_canvas(&mut clip, &frame, 85);
        f = f + 1;
    }
    println("frames=" + to_string(vf_clip_frame_count(&clip)));
    println("duration_ms="
        + to_string(vf_clip_duration_ms(&clip)));
    let avi = vf_avi_encode(&clip);
    match vf_avi_decode(&avi) {
        Some(back) => println("avi_roundtrip="
            + to_string(vf_clip_frame_count(&back))),
        None => println("avi_roundtrip=failed"),
    };
    var player = vf_player_new(3, 12, false);
    vf_player_play(&mut player);
    println("player_frame="
        + to_string(vf_player_tick(&mut player, 100)));
    return 0;
}
```

Output:

```output
frames=3
duration_ms=250
avi_roundtrip=3
player_frame=1
```

## Types

- `struct VfClip`
- `struct VfPlayer`

## Functions

34 top-level functions. Methods on the types above are documented by their declarations in `std/video_frames.yev` and by `yevc doc std/video_frames.yev`.

```text
fn vf_clip_new(w: Int, h: Int, fps: Int) -> VfClip
fn vf_clip_is_valid(clip: &VfClip) -> Bool
fn vf_clip_frame_count(clip: &VfClip) -> Int
fn vf_clip_duration_ms(clip: &VfClip) -> Int
fn vf_clip_total_bytes(clip: &VfClip) -> Int
fn vf_clip_add_canvas(clip: &mut VfClip, canvas: &GfxCanvas, quality: Int) -> Bool
fn vf_clip_add_jpeg(clip: &mut VfClip, jpeg: &String) -> Bool
fn vf_clip_frame_jpeg(clip: &VfClip, index: Int) -> String
fn vf_clip_frame_canvas(clip: &VfClip, index: Int) -> Option<GfxCanvas>
fn vf_clip_frame_at_ms(clip: &VfClip, ms: Int) -> Int
fn vf_u16le(v: Int) -> String
fn vf_u32le(v: Int) -> String
fn vf_read_u32le(data: &String, at: Int) -> Int
fn vf_tag_at(data: &String, at: Int, tag: &String) -> Bool
fn vf_chunk(tag: &String, payload: &String) -> String
fn vf_list(kind: &String, payload: &String) -> String
fn vf_avi_encode(clip: &VfClip) -> String
fn vf_avi_decode(data: &String) -> Option<VfClip>
fn vf_avi_save(clip: &VfClip, path: &String) -> Bool
fn vf_avi_load(path: &String) -> Option<VfClip>
fn vf_is_avi(data: &String) -> Bool
fn vf_gif_indices(canvas: &GfxCanvas) -> List<Int>
fn vf_gif_encode(clip: &VfClip) -> String
fn vf_gif_save(clip: &VfClip, path: &String) -> Bool
fn vf_player_new(frame_count: Int, fps: Int, loop_playback: Bool) -> VfPlayer
fn vf_player_duration_ms(player: &VfPlayer) -> Int
fn vf_player_frame(player: &VfPlayer) -> Int
fn vf_player_play(player: &mut VfPlayer) -> Unit
fn vf_player_pause(player: &mut VfPlayer) -> Unit
fn vf_player_toggle(player: &mut VfPlayer) -> Bool
fn vf_player_seek_ms(player: &mut VfPlayer, ms: Int) -> Int
fn vf_player_seek_frame(player: &mut VfPlayer, frame: Int) -> Int
fn vf_player_tick(player: &mut VfPlayer, elapsed_ms: Int) -> Int
fn vf_player_progress_milli(player: &VfPlayer) -> Int
```
