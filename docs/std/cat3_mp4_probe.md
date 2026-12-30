# `std/cat3_mp4_probe.yev`

YEV cat3 MP4 probe (written in YEV, group3 sweep).

std/video.yev models playback/HLS/DASH and std/video_frames
.yev writes real MJPEG-AVI/GIF, but nothing in YEV could even
open a real .mp4 and say what is inside it. This unit walks
the ISO-BMFF box tree of a real MP4/MOV file and reports the
facts a player UI needs before playback: major brand,
duration, display dimensions, track kinds, video/audio codec
fourccs and sample counts. It is a probe, honestly: it does
not decode H.264/HEVC/AAC samples -- on a phone that is the
platform codec's job through std/media_player.yev, exactly
as other languages delegate to ExoPlayer/AVFoundation.
Malformed boxes fail closed with a named error.

## Status

**(3) not yet complete in the documents' full sense** — component `media`; audit basis: category-sweep group 3; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_mp4_probe.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat3_mp4_probe.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat3_mp4_probe.yev (see docs/std/cat3_mp4_probe.md).
// Build and run: yevc run examples/std/cat3_mp4_probe.yev
// Expected stdout:
// brand=isom
// faststart=true
// ok=false
// error=no audio or video track
import "../../std/cat3_mp4_probe.yev";

fn main() -> Int {
    // Minimal ftyp + empty moov: the probe reads the brand
    // and faststart, then fails closed (no tracks).
    var data = byte_string(0) + byte_string(0) + byte_string(0) + byte_string(16)
        + "ftypisom" + byte_string(0) + byte_string(0) + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(0) + byte_string(0) + byte_string(8) + "moov";
    let info = cat3_mp4_probe(&data);
    println("brand=" + info.major_brand);
    println("faststart=" + to_string(info.has_faststart));
    println("ok=" + to_string(info.ok));
    println("error=" + info.error);
    return 0;
}
```

Output:

```output
brand=isom
faststart=true
ok=false
error=no audio or video track
```

## Types

- `struct Cat3Mp4Info`

## Functions

8 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_mp4_probe.yev` and by `yevc doc std/cat3_mp4_probe.yev`.

```text
fn cat3mp4_bad(error: &String) -> Cat3Mp4Info
fn cat3mp4_u32be(data: &String, at: Int) -> Int
fn cat3mp4_u64be(data: &String, at: Int) -> Int
fn cat3mp4_tag(data: &String, at: Int) -> String
fn cat3mp4_is_container(tag: &String) -> Bool
fn cat3mp4_walk(data: &String, info: &mut Cat3Mp4Info, start: Int, end: Int, depth: Int, track_kind: Int) -> Bool
fn cat3mp4_finish(info: &Cat3Mp4Info, ok: Bool, error: &String) -> Cat3Mp4Info
fn cat3_mp4_probe(data: &String) -> Cat3Mp4Info
```
