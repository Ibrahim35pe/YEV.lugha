# `std/cat3_avi_audio.yev`

YEV cat3 AVI-with-audio muxer (written in YEV, group3).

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

No runnable example yet: `examples/std/cat3_avi_audio.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Functions

4 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_avi_audio.yev` and by `yevc doc std/cat3_avi_audio.yev`.

```text
fn cat3avi_count_chunks(data: &String, wanted: &String) -> Int
fn cat3_avi_audio_chunks(data: &String) -> Int
fn cat3_avi_video_chunks(data: &String) -> Int
fn cat3_avi_encode_with_audio(clip: &VfClip, audio: &AudioBuffer) -> String
```
