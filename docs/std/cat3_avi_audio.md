# `std/cat3_avi_audio.yev`

YEV cat3 AVI-with-audio muxer (written in YEV, group3).
Public name: `avi_audio` (closure70-b alias; the file
and API keep their historical `cat3_avi_audio` names for
compatibility -- import `std/cat3_avi_audio.yev`).

std/video_frames.yev honestly states its AVI has "no audio
track yet (video-only stream)". This unit muxes the same
MJPEG frames together with a real 16-bit PCM audio stream
into one RIFF AVI (vids + auds streams, interleaved
00dc/01wb chunks, idx1 index) that ffmpeg/VLC/ffprobe read
as a two-stream file. Frames come from a VfClip, samples
from an AudioBuffer; nothing is transcoded or invented.

## Status

**(3) not yet complete in the documents' full sense** — component `media`; audit basis: category-sweep group 3; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_avi_audio.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat3_avi_audio.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat3_avi_audio.yev (see docs/std/cat3_avi_audio.md).
// Build and run: yevc run examples/std/cat3_avi_audio.yev
// Expected stdout:
// riff=true
// video_chunks=1
// audio_chunks=1
import "../../std/cat3_avi_audio.yev";
fn main() -> Int {
    var clip = vf_clip_new(16, 16, 10);
    var frame = gfx_canvas_new(16, 16, gfx_rgb(200, 40, 40));
    let _ok = vf_clip_add_canvas(&mut clip, &frame, 85);
    let tone = audio_tone(440.0, 100, 8000, 500, 0);
    let avi = cat3_avi_encode_with_audio(&clip, &tone);
    println("riff=" + to_string(avi.len() > 100));
    println("video_chunks=" + to_string(cat3_avi_video_chunks(&avi)));
    println("audio_chunks=" + to_string(cat3_avi_audio_chunks(&avi)));
    return 0;
}
```

Output:

```output
riff=true
video_chunks=1
audio_chunks=1
```

## Functions

4 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_avi_audio.yev` and by `yevc doc std/cat3_avi_audio.yev`.

```text
fn cat3avi_count_chunks(data: &String, wanted: &String) -> Int
fn cat3_avi_audio_chunks(data: &String) -> Int
fn cat3_avi_video_chunks(data: &String) -> Int
fn cat3_avi_encode_with_audio(clip: &VfClip, audio: &AudioBuffer) -> String
```
