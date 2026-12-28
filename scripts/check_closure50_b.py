#!/usr/bin/env python3
"""Closure50-b: std libraries completeness/quality pass.

Audit areas deliberately different from batch49-b (which fixed
glob/ini/validation/url/datetime/markdown): observability,
animation, resource, audio, vision and ai, with differential
probes over time, navigation, log, game, kv, proptest,
contracts, x509, http2, dns, mqtt5 and io path semantics
(no defect found there; see docs/closure50-b.md). Oracles:
W3C Trace Context versioning rules, CSS Easing linear()
duplicate stops, Python audioop G.711 values, IEEE 754
binary64, Netpbm maxval rules, magic-byte signatures
(FLAC/BMP/TIFF/ICO/ISO-BMFF brands/ZIP/gzip/SVG/MP3 frame
sync) and UTF-8 boundary rules. Six closable defects/gaps
verified before fixing, additions only, no new units:

1. observability: obs_traceparent_parse rejected a future
   version ("01-...-01-extra"); W3C requires ignoring extra
   fields on versions above 00 (00 stays exactly 4 fields).
2. animation: CSS linear() duplicate-position stops (sharp
   jump) were inexpressible; anim_linear_add_jump added,
   anim_linear_add keeps replace semantics, and a jump at
   position 0 now yields the post-jump value at t=0.
3. resource: resource_detect_kind called FLAC/BMP/TIFF/ICO/
   AVIF/HEIC/MP4/ZIP/gzip/SVG "text"/"binary" and knew only
   the FF FB MP3 sync; all detected now, "video" is a
   kind_agrees family.
4. audio: WAV G.711 mu-law (tag 7) / A-law (tag 6) and
   float64 (tag 3, 64-bit) were rejected, as was a fmt chunk
   after the data chunk; all decode now.
5. vision: binary PGM/PPM and ASCII PPM samples above maxval
   were silently clamped to 255; they are rejected (None),
   as ASCII PGM already did.
6. ai: ai_chunk_text split UTF-8 sequences (Arabic chunks
   were invalid bytes) and ai_estimate_tokens charged bytes
   not characters; chunks now break on character boundaries
   and the estimate counts codepoints.

Checks: fixes present in source, 118 std units with example
+ doc page each, and a probe program exercising each fix
compiles and prints the exact expected output (yevc in
target/, ../yev/target/, or PATH; static checks still run
without it).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


obs = (ROOT / "std/observability.yev").read_text()
check("traceparent future-version extra fields ignored",
      "Forward compatibility (W3C Trace Context" in obs
      and "parts.len() >= 4" in obs)

anim = (ROOT / "std/animation.yev").read_text()
check("anim_linear_add_jump present, add keeps replace",
      "fn anim_linear_add_jump" in anim
      and "easing.stops[i].value = value;" in anim)

resource = (ROOT / "std/resource.yev").read_text()
check("resource detect FLAC/AVIF/HEIC/MP4/ZIP/gzip/SVG",
      all(k in resource for k in (
          '"audio/flac"', '"image/bmp"', '"image/avif"',
          '"image/heic"', '"video/mp4"', '"application/zip"',
          '"application/gzip"', '"image/svg+xml"',
          "fn resource_contains_svg")))

audio = (ROOT / "std/audio.yev").read_text()
check("audio G.711 + float64 WAV decode present",
      "fn audio_mulaw_decode" in audio
      and "fn audio_alaw_decode" in audio
      and "bits != 32 && bits != 64" in audio)

vision = (ROOT / "std/vision.yev").read_text()
check("vision samples above maxval rejected",
      vision.count("if raw > maxval") == 2
      and "scan.value > maxval" in vision)

ai = (ROOT / "std/ai.yev").read_text()
check("ai chunk UTF-8 boundary + codepoint token estimate",
      "Never split a UTF-8 sequence" in ai
      and "Counts characters" in ai)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/observability.yev";
import "{root}/std/animation.yev";
import "{root}/std/resource.yev";
import "{root}/std/audio.yev";
import "{root}/std/vision.yev";
import "{root}/std/ai.yev";
fn b(label: String, v: Bool) -> Unit {{
    println(label + "=" + to_string(v));
}}
fn milli(label: String, v: Float) -> Unit {{
    println(label + "=" + to_string(toInt(v * 1000.0 + 0.5)));
}}
fn wav(fmt: Int, bits: Int, data: String) -> String {{
    return "RIFF" + audio_u32le(36 + data.len()) + "WAVEfmt "
        + audio_u32le(16) + audio_u16le(fmt) + audio_u16le(1)
        + audio_u32le(8000) + audio_u32le(8000)
        + audio_u16le(1) + audio_u16le(bits)
        + "data" + audio_u32le(data.len()) + data;
}}
fn samples(label: String, data: String) -> Unit {{
    match audio_wav_decode(&data) {{
        Some(buf) => {{
            var out = label + "=";
            var i = 0;
            while i < buf.samples.len() {{
                if i > 0 {{ out += ","; }}
                out += to_string(buf.samples[i]);
                i = i + 1;
            }}
            println(out);
        }},
        None => println(label + "=None"),
    }};
}}
fn main() -> Int {{
    let tp = obs_traceparent_parse(
        &"01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra");
    b("tp_future", tp.valid && tp.sampled);
    b("tp_v00_extra", obs_traceparent_parse(
        &"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra").valid);
    b("tp_ff", obs_traceparent_parse(
        &"ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01").valid);
    b("tp_plain", obs_traceparent_parse(
        &"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01").valid);
    var lin = anim_linear_new();
    anim_linear_add(&mut lin, 0.0, 0.0);
    anim_linear_add_jump(&mut lin, 0.5, 0.2);
    anim_linear_add_jump(&mut lin, 0.5, 0.8);
    anim_linear_add(&mut lin, 1.0, 1.0);
    println("lin_count=" + to_string(anim_linear_count(&lin)));
    milli("lin_049", anim_linear_value(&lin, 0.49));
    milli("lin_050", anim_linear_value(&lin, 0.5));
    milli("lin_051", anim_linear_value(&lin, 0.51));
    var lin0 = anim_linear_new();
    anim_linear_add_jump(&mut lin0, 0.0, 0.0);
    anim_linear_add_jump(&mut lin0, 0.0, 0.7);
    anim_linear_add(&mut lin0, 1.0, 1.0);
    milli("lin_jump0", anim_linear_value(&lin0, 0.0));
    println("detect_flac=" + resource_detect_kind(&"fLaCxxxx"));
    println("detect_bmp=" + resource_detect_kind(
        &("BM" + byte_string(0) + byte_string(0)
          + byte_string(0) + byte_string(0)
          + byte_string(0) + byte_string(0)
          + byte_string(0) + byte_string(0) + "xxxxxxxxxxxxxxxx")));
    println("detect_bm_text=" + resource_detect_kind(&"BMxxxxxx"));
    println("detect_avif=" + resource_detect_kind(
        &(byte_string(0) + byte_string(0) + byte_string(0)
          + byte_string(24) + "ftypavifxxxx")));
    println("detect_heic=" + resource_detect_kind(
        &(byte_string(0) + byte_string(0) + byte_string(0)
          + byte_string(24) + "ftypheicxxxx")));
    println("detect_mp4=" + resource_detect_kind(
        &(byte_string(0) + byte_string(0) + byte_string(0)
          + byte_string(24) + "ftypisomxxxx")));
    println("detect_zip=" + resource_detect_kind(
        &(byte_string(80) + byte_string(75) + byte_string(3)
          + byte_string(4) + "xxxx")));
    println("detect_gzip=" + resource_detect_kind(
        &(byte_string(31) + byte_string(139) + "xxxxxx")));
    println("detect_svg=" + resource_detect_kind(
        &"<svg xmlns=\\"x\\"></svg>"));
    println("detect_svg_xml=" + resource_detect_kind(
        &"<?xml version=\\"1.0\\"?>\\n<svg></svg>"));
    println("detect_mp3_mpeg2=" + resource_detect_kind(
        &(byte_string(255) + byte_string(243) + "xxxxxx")));
    println("detect_text=" + resource_detect_kind(&"hello"));
    b("kind_video_family", resource_kind_agrees(&"video",
        &(byte_string(0) + byte_string(0) + byte_string(0)
          + byte_string(24) + "ftypisomxxxx")));
    samples("mulaw", wav(7, 8, byte_string(255)
        + byte_string(0) + byte_string(128)));
    samples("alaw", wav(6, 8, byte_string(213)
        + byte_string(85) + byte_string(0)
        + byte_string(255)));
    samples("f64", wav(3, 64,
        byte_string(0) + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(0) + byte_string(0)
        + byte_string(224) + byte_string(63)
        + byte_string(0) + byte_string(0) + byte_string(0)
        + byte_string(0) + byte_string(0) + byte_string(0)
        + byte_string(208) + byte_string(191)));
    let pcm = byte_string(232) + byte_string(3);
    let data_first = "RIFF" + audio_u32le(36 + pcm.len())
        + "WAVEdata" + audio_u32le(pcm.len()) + pcm
        + "fmt " + audio_u32le(16) + audio_u16le(1)
        + audio_u16le(1) + audio_u32le(8000)
        + audio_u32le(16000) + audio_u16le(2)
        + audio_u16le(16);
    samples("data_before_fmt", data_first);
    match vision_pgm_decode(&("P5\\n1 1\\n100\\n"
            + byte_string(200))) {{
        Some(img) => println("pgm_over=" + to_string(img.pixels[0])),
        None => println("pgm_over=None"),
    }};
    match vision_pgm_decode(&("P5\\n1 1\\n100\\n"
            + byte_string(50))) {{
        Some(img) => println("pgm_ok=" + to_string(img.pixels[0])),
        None => println("pgm_ok=None"),
    }};
    match vision_ppm_decode(&"P3\\n1 1\\n100\\n200 0 0\\n") {{
        Some(img) => println("ppm_over=" + to_string(img.pixels[0])),
        None => println("ppm_over=None"),
    }};
    let chunks = ai_chunk_text(&"اباباباباب", 5);
    var joined = "";
    var ci = 0;
    while ci < chunks.len() {{
        joined += chunks[ci];
        ci = ci + 1;
    }}
    println("chunks=" + to_string(chunks.len())
        + " joined_ok=" + to_string(joined == "اباباباباب")
        + " first_len=" + to_string(chunks[0].len()));
    let tiny = ai_chunk_text(&"اب", 1);
    println("tiny_chunks=" + to_string(tiny.len())
        + " first_len=" + to_string(tiny[0].len()));
    println("tokens_ar=" + to_string(
        ai_estimate_tokens(&"اباباباب")));
    println("tokens_en=" + to_string(
        ai_estimate_tokens(&"abcdabcd")));
    return 0;
}}
"""

EXPECTED = [
    "tp_future=true",
    "tp_v00_extra=false",
    "tp_ff=false",
    "tp_plain=true",
    "lin_count=4",
    "lin_049=196",
    "lin_050=800",
    "lin_051=804",
    "lin_jump0=700",
    "detect_flac=audio/flac",
    "detect_bmp=image/bmp",
    "detect_bm_text=text",
    "detect_avif=image/avif",
    "detect_heic=image/heic",
    "detect_mp4=video/mp4",
    "detect_zip=application/zip",
    "detect_gzip=application/gzip",
    "detect_svg=image/svg+xml",
    "detect_svg_xml=image/svg+xml",
    "detect_mp3_mpeg2=audio/mp3",
    "detect_text=text",
    "kind_video_family=true",
    "mulaw=0,-32124,32124",
    "alaw=8,-8,-5504,848",
    "f64=16383,-8191",
    "data_before_fmt=1000",
    "pgm_over=None",
    "pgm_ok=128",
    "ppm_over=None",
    "chunks=5 joined_ok=true first_len=4",
    "tiny_chunks=2 first_len=2",
    "tokens_ar=2",
    "tokens_en=2",
]

yevc = None
for cand in (ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc",
             ROOT.parent / "yev/target/release/yevc",
             ROOT.parent / "yev/target/debug/yevc"):
    if cand.exists() and os.access(cand, os.X_OK):
        yevc = str(cand)
        break
if yevc is None:
    yevc = shutil.which("yevc")

if yevc is None:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe50b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300)
        got = r.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs", r.returncode == 0)
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (34 lines)", got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
