# `std/media_player.yev`

YEV embedded media player (written in YEV): the
developer-facing API for putting real video, audio and
images inside an app screen, the way other languages'
VideoView / AVPlayer / <video> widgets do.

import "media_player.yev";
var player = media_video(1, &"https://…/clip.mp4");
media_set_rect(&mut player, 16, 100, 328, 205);
return media_play(&mut player);   // flag word

Sources: http(s) URL, absolute file path, content://
URI, or asset:<name> from the app assets. Rects are in
the 360x640 design space every Studio app draws in;
fullscreen expands over the whole screen.

How it works, honestly: this unit owns the player
state, the command queue and the control logic in YEV.
Decoding is the phone's own codec (Android MediaPlayer
/ MediaCodec) reached through the bridge overlay view,
exactly as Flutter's video_player reaches ExoPlayer /
AVPlayer: no language ships an H.264 decoder in its
standard library. The app must expose two one-line
contract functions so the bridge can pull commands and
push state:

fn yev_android_media_command(app: &mut App) -> String {
return media_take_command(&mut app.player);
}
fn yev_android_media_event(app: &mut App, id: Int,
state: Int, position_ms: Int,
duration_ms: Int) -> Int {
return media_apply_event(&mut app.player, id,
state, position_ms, duration_ms);
}

Every control returns the flag word the app returns
from its touch handler. Several players (different
ids) can live in one app at once.

## Status

**(2) complete except deferred device/platform proof** — component `media`; audit basis: embedded video/audio/image player API in YEV; phone codec proof is the user device test. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/media_player.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/media_player.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/media_player.yev (see docs/std/media_player.md).
// Build and run: yevc run examples/std/media_player.yev
// Expected stdout:
// playing=true
// progress_mille=250
// clock=0:15
import "../../std/media_player.yev";

fn main() -> Int {
    var player = media_video(1, &"asset:clip.mp4");
    media_set_rect(&mut player, 16, 100, 328, 205);
    let _flags = media_play(&mut player);
    let _event = media_apply_event(&mut player, 1,
        MEDIA_STATE_PLAYING, 15000, 60000);
    println("playing=" + to_string(media_is_playing(&player)));
    println("progress_mille="
        + to_string(media_progress_mille(&player)));
    println("clock=" + media_clock(15000));
    return 0;
}
```

Output:

```output
playing=true
progress_mille=250
clock=0:15
```

## Types

- `struct MediaPlayer`

## Constants

`MEDIA_FLAG`, `MEDIA_REDRAW`, `MEDIA_KIND_VIDEO`, `MEDIA_KIND_AUDIO`, `MEDIA_KIND_IMAGE`, `MEDIA_STATE_IDLE`, `MEDIA_STATE_LOADING`, `MEDIA_STATE_READY`, `MEDIA_STATE_PLAYING`, `MEDIA_STATE_PAUSED`, `MEDIA_STATE_ENDED`, `MEDIA_STATE_ERROR`

## Functions

25 top-level functions. Methods on the types above are documented by their declarations in `std/media_player.yev` and by `yevc doc std/media_player.yev`.

```text
fn media_copy(s: &String) -> String
fn media_new(id: Int, kind: Int, source: &String) -> MediaPlayer
fn media_video(id: Int, source: &String) -> MediaPlayer
fn media_audio(id: Int, source: &String) -> MediaPlayer
fn media_image(id: Int, source: &String) -> MediaPlayer
fn media_set_rect(player: &mut MediaPlayer, x: Int, y: Int, w: Int, h: Int) -> Unit
fn media_command(player: &mut MediaPlayer, action: &String, arg: Int) -> Int
fn media_open(player: &mut MediaPlayer) -> Int
fn media_play(player: &mut MediaPlayer) -> Int
fn media_pause(player: &mut MediaPlayer) -> Int
fn media_toggle(player: &mut MediaPlayer) -> Int
fn media_seek(player: &mut MediaPlayer, position_ms: Int) -> Int
fn media_seek_ratio(player: &mut MediaPlayer, ratio_mille: Int) -> Int
fn media_forward(player: &mut MediaPlayer, delta_ms: Int) -> Int
fn media_set_volume(player: &mut MediaPlayer, volume_mille: Int) -> Int
fn media_set_speed(player: &mut MediaPlayer, speed_mille: Int) -> Int
fn media_set_loop(player: &mut MediaPlayer, on: Bool) -> Int
fn media_fullscreen(player: &mut MediaPlayer, on: Bool) -> Int
fn media_close(player: &mut MediaPlayer) -> Int
fn media_is_playing(player: &MediaPlayer) -> Bool
fn media_progress_mille(player: &MediaPlayer) -> Int
fn media_time_label(player: &MediaPlayer) -> String
fn media_clock(ms: Int) -> String
fn media_take_command(player: &mut MediaPlayer) -> String
fn media_apply_event(player: &mut MediaPlayer, id: Int, state: Int, position_ms: Int, duration_ms: Int) -> Int
```
