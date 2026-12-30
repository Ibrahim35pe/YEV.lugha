# `std/cat3_mp4_probe.yev`

YEV cat3 MP4 probe (written in YEV, group3 sweep).
Public name: `mp4_probe` (closure70-b alias; the file
and API keep their historical `cat3_mp4_probe` names for
compatibility -- import `std/cat3_mp4_probe.yev`).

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
// ok=true
// brand=isom
// video_tracks=1
// video_codec=avc1
// bad=false
import "../../std/cat3_mp4_probe.yev";
fn box(tag: &String, body: &String) -> String {
    let size = 8 + body.len();
    var out = "";
    out = out + byte_string(size / 16777216 % 256);
    out = out + byte_string(size / 65536 % 256);
    out = out + byte_string(size / 256 % 256);
    out = out + byte_string(size % 256);
    return out + tag.slice(0, tag.len()) + body.slice(0, body.len());
}
fn zeros(n: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out = out + byte_string(0);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    // Minimal ISO-BMFF: ftyp + moov/trak/mdia(hdlr vide,
    // minf/stbl/stsd avc1) built box by box.
    let hdlr = box(&"hdlr", &(zeros(8) + "vide" + zeros(12)));
    let stsd = box(&"stsd", &(zeros(12) + "avc1" + zeros(16)));
    let stbl = box(&"stbl", &stsd);
    let minf = box(&"minf", &stbl);
    let mdia = box(&"mdia", &(hdlr + minf));
    let trak = box(&"trak", &mdia);
    let moov = box(&"moov", &trak);
    let mp4 = box(&"ftyp", &"isom0000isom") + moov;
    let info = cat3_mp4_probe(&mp4);
    println("ok=" + to_string(info.ok));
    println("brand=" + info.major_brand);
    println("video_tracks=" + to_string(info.video_tracks));
    println("video_codec=" + info.video_codec);
    println("bad=" + to_string(cat3_mp4_probe(&"junk").ok));
    return 0;
}
```

Output:

```output
ok=true
brand=isom
video_tracks=1
video_codec=avc1
bad=false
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
