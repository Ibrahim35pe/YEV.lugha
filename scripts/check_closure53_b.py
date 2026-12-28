#!/usr/bin/env python3
"""Closure53-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-52
(gfx/mobile_ui, glob/ini/validation/url/datetime/markdown,
observability/animation/resource/audio/vision/ai,
websocket/zip/http/smtp/json, server/random/testkit/
proptest/graphics3d/ml): differential probes against
Python float() / datetime oracles and known vectors
(NFC Forum NDEF record layout, RFC 8216 HLS, ISO-8601 /
xsd:duration as DASH writes it, GNU POSIX classes) over
geo, regex_bytes, bluetooth_nfc and video, with
sensors/camera formulas and media BMP checked and found
correct. Each candidate was verified in code and by
running it before any fix. Additions only, no new units:

1. geo: geo_scan_numbers looped exp times (1e999999999
   hung the GeoJSON scanner -- the leftover closure52-b
   named), 0e400 = NaN, 5e-324 = 0. Capped exponent,
   exact 1e22 chunk scaling, stop at 0/inf.
2. regex_bytes: [[:ascii:]] / [[:^ascii:]] compiled to
   "unknown POSIX class", the one GNU name missing while
   regex/glob accept it.
3. bluetooth_nfc: NDEF decode skipped the ID before the
   type (layout is TYPE, ID, PAYLOAD), so an IL record's
   type came back as the ID tail and Text records read
   empty; MB on a non-first record and TNF_EMPTY /
   TNF_UNKNOWN shape violations were accepted, and the
   encoders emitted the latter.
4. video: ISO-8601 duration accepted only PT..., so
   DASH "P0DT0H0M30.000S" / "P1DT2H" / "P2D" / "P1W"
   failed the manifest; HLS program-date-time accepted
   Feb 30 (rolling into March); cue chars-per-second
   counted UTF-8 bytes (Arabic read at 2x); an HLS media
   playlist without the required TARGETDURATION parsed
   ok with target 0, a BOM before #EXTM3U was rejected,
   and a malformed VERSION was stored as -1.

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix compiles and prints the exact expected output
(yevc in target/, ../yev/target/, or PATH; static checks
still run without it).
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


geo = (ROOT / "std/geo.yev").read_text()
check("geo capped chunked exponent",
      "closure53-b" in geo
      and "10000000000000000000000.0" in geo
      and "exp < 100000" in geo)

rb = (ROOT / "std/regex_bytes.yev").read_text()
check("regex_bytes ascii class",
      'if name == "ascii"' in rb and "return [0, 127];" in rb)

btn = (ROOT / "std/bluetooth_nfc.yev").read_text()
check("ndef type before id",
      "closure53-b: the record layout is TYPE, then ID" in btn
      and "cursor = cursor + type_len + id_len;" in btn
      and "cursor = cursor + id_len;" not in btn)
check("ndef shape rules both sides",
      "fn btn_ndef_record_shape_ok" in btn
      and btn.count("!btn_ndef_record_shape_ok(rec)") == 2
      and "(!first && mb)" in btn)

vid = (ROOT / "std/video.yev").read_text()
check("video duration date part",
      "closure53-b: the old parser accepted only" in vid
      and "factor = 604800;" in vid
      and "factor = 86400;" in vid)
check("video pdt days in month",
      "closure53-b: the day must exist in its month" in vid)
check("video cue cps characters",
      "count characters, not UTF-8 bytes" in vid)
check("video hls target/bom/version",
      "missing TARGETDURATION" in vid
      and "fn vid_hls_header_ok" in vid
      and "malformed VERSION" in vid)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/geo.yev";
import "{root}/std/regex_bytes.yev";
import "{root}/std/bluetooth_nfc.yev";
import "{root}/std/video.yev";
fn main() -> Int {{
    let nums = geo_scan_numbers(
        &"[0e400, 5e-324, 1.5e3, 1e-3, 1e999999999, 1e-999999999, 31.2357]", 0);
    var i = 0;
    while i < nums.len() {{
        println("geo=" + to_string(nums[i]));
        i = i + 1;
    }}
    let re = rb_compile(&"[[:ascii:]]+");
    println("rb_ascii=" + to_string(re.ok) + "/"
        + to_string(rb_is_full_match(&re, &"abc123")));
    let re2 = rb_compile(&"[[:^ascii:]]");
    println("rb_not_ascii=" + to_string(re2.ok) + "/"
        + to_string(rb_is_full_match(&re2, &byte_string(200)))
        + "/" + to_string(rb_is_full_match(&re2, &"a")));
    let re3 = rb_compile(&"[a[:^digit:]]");
    println("rb_mixed=" + to_string(rb_is_full_match(&re3, &"a"))
        + "/" + to_string(rb_is_full_match(&re3, &"5")));
    // IL record: MB|ME|SR|IL|TNF=1, type "T", id "xy",
    // payload status=2 "en" + "hi".
    let bytes: List<Int> = [217, 1, 5, 2, 84, 120, 121,
                            2, 101, 110, 104, 105];
    let dec = btn_ndef_decode(&bytes);
    println("ndef_il=" + to_string(dec.ok) + "/"
        + dec.records[0].record_type + "/"
        + btn_ndef_text_language(&dec.records[0]) + "/"
        + btn_ndef_text_value(&dec.records[0]));
    // Second record carrying MB again.
    let mb2: List<Int> = [145, 1, 0, 84, 209, 1, 0, 84];
    println("ndef_mb2=" + to_string(btn_ndef_decode(&mb2).ok));
    // TNF_EMPTY with a type; and the valid empty message.
    let bad_empty: List<Int> = [208, 1, 0, 120];
    println("ndef_bad_empty="
        + to_string(btn_ndef_decode(&bad_empty).ok));
    let empty_msg: List<Int> = [208, 0, 0];
    let dec_empty = btn_ndef_decode(&empty_msg);
    println("ndef_empty=" + to_string(dec_empty.ok) + "/"
        + to_string(dec_empty.records.len()));
    let bad_rec = BtnNdefRecord {{
        tnf: 0, record_type: "", payload: [65] }};
    println("ndef_encode_empty_payload="
        + to_string(btn_ndef_encode(&[bad_rec]).len()));
    let bad_rec2 = BtnNdefRecord {{
        tnf: 5, record_type: "x", payload: [65] }};
    println("ndef_encode_unknown_type="
        + to_string(btn_ndef_encode(&[bad_rec2]).len()));
    let good_rec = BtnNdefRecord {{
        tnf: 0, record_type: "", payload: [] }};
    let enc = btn_ndef_encode(&[good_rec]);
    println("ndef_encode_empty=" + to_string(enc.len())
        + "/" + to_string(enc[0]));
    println("dur_pt=" + to_string(
        vid_parse_iso8601_duration_ms(&"PT1H30M")));
    println("dur_dash=" + to_string(
        vid_parse_iso8601_duration_ms(&"P0DT0H0M30.000S")));
    println("dur_p1dt2h=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1DT2H")));
    println("dur_p2d=" + to_string(
        vid_parse_iso8601_duration_ms(&"P2D")));
    println("dur_p1w=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1W")));
    println("dur_comma=" + to_string(
        vid_parse_iso8601_duration_ms(&"PT0,5S")));
    println("dur_year=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1Y")));
    println("dur_month=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1M")));
    println("dur_order=" + to_string(
        vid_parse_iso8601_duration_ms(&"PT1S2H")));
    println("dur_dup=" + to_string(
        vid_parse_iso8601_duration_ms(&"PT1H1H")));
    println("dur_week_mix=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1W2D")));
    println("dur_bare_t=" + to_string(
        vid_parse_iso8601_duration_ms(&"P1DT")));
    println("dur_overflow=" + to_string(
        vid_parse_iso8601_duration_ms(&"PT999999999999H")));
    let dash = vid_dash_parse(&"<MPD type=\\"static\\" mediaPresentationDuration=\\"P0DT0H1M30S\\"><Period><AdaptationSet><Representation id=\\"v1\\" bandwidth=\\"800000\\" width=\\"640\\" height=\\"360\\"/></AdaptationSet></Period></MPD>");
    println("dash=" + to_string(dash.ok) + "/"
        + to_string(dash.duration_ms) + "/"
        + to_string(dash.representations.len()));
    println("pdt_feb30=" + to_string(vid_hls_program_date_time_ms(
        &"#EXT-X-PROGRAM-DATE-TIME:2024-02-30T00:00:00Z")));
    println("pdt_feb29_2023=" + to_string(
        vid_hls_program_date_time_ms(
            &"#EXT-X-PROGRAM-DATE-TIME:2023-02-29T00:00:00Z")));
    println("pdt_feb29_2024=" + to_string(
        vid_hls_program_date_time_ms(
            &"#EXT-X-PROGRAM-DATE-TIME:2024-02-29T00:00:00Z")));
    let cue = VidCue {{ start_ms: 0, end_ms: 1000,
                        text: "اباباباباب", id: "" }};
    println("cps_arabic=" + to_string(
        vid_cue_chars_per_second(&cue)));
    let cue2 = VidCue {{ start_ms: 0, end_ms: 2000,
                         text: "hello world!", id: "" }};
    println("cps_ascii=" + to_string(
        vid_cue_chars_per_second(&cue2)));
    let no_target = vid_hls_media_parse(
        &"#EXTM3U\\n#EXTINF:6.0,\\nseg.ts\\n#EXT-X-ENDLIST\\n");
    println("hls_no_target=" + to_string(no_target.ok) + "/"
        + no_target.problem);
    let bom = byte_string(239) + byte_string(187)
        + byte_string(191);
    let bom_media = vid_hls_media_parse(
        &(bom + "#EXTM3U\\n#EXT-X-TARGETDURATION:6\\n#EXTINF:6.0,\\nseg.ts\\n#EXT-X-ENDLIST\\n"));
    println("hls_bom_media=" + to_string(bom_media.ok) + "/"
        + to_string(bom_media.target_duration_ms));
    let bom_master = vid_hls_master_parse(
        &(bom + "#EXTM3U\\n#EXT-X-VERSION:6\\n#EXT-X-STREAM-INF:BANDWIDTH=800000\\nlow.m3u8\\n"));
    println("hls_bom_master=" + to_string(bom_master.ok) + "/"
        + to_string(bom_master.version) + "/"
        + to_string(bom_master.variants.len()));
    let bad_version = vid_hls_master_parse(
        &"#EXTM3U\\n#EXT-X-VERSION:x\\n#EXT-X-STREAM-INF:BANDWIDTH=800000\\nlow.m3u8\\n");
    println("hls_bad_version=" + to_string(bad_version.ok)
        + "/" + bad_version.problem);
    return 0;
}}
"""

EXPECTED = [
    "geo=0",
    "geo=4.940656e-324",
    "geo=1500",
    "geo=0.001",
    "geo=inf",
    "geo=0",
    "geo=31.2357",
    "rb_ascii=true/true",
    "rb_not_ascii=true/true/false",
    "rb_mixed=true/false",
    "ndef_il=true/T/en/hi",
    "ndef_mb2=false",
    "ndef_bad_empty=false",
    "ndef_empty=true/1",
    "ndef_encode_empty_payload=0",
    "ndef_encode_unknown_type=0",
    "ndef_encode_empty=3/208",
    "dur_pt=5400000",
    "dur_dash=30000",
    "dur_p1dt2h=93600000",
    "dur_p2d=172800000",
    "dur_p1w=604800000",
    "dur_comma=500",
    "dur_year=-1",
    "dur_month=-1",
    "dur_order=-1",
    "dur_dup=-1",
    "dur_week_mix=-1",
    "dur_bare_t=-1",
    "dur_overflow=-1",
    "dash=true/90000/1",
    "pdt_feb30=-1",
    "pdt_feb29_2023=-1",
    "pdt_feb29_2024=1709164800000",
    "cps_arabic=10",
    "cps_ascii=6",
    "hls_no_target=false/missing TARGETDURATION",
    "hls_bom_media=true/6000",
    "hls_bom_master=true/6/1",
    "hls_bad_version=false/malformed VERSION",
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
        probe = pathlib.Path(td) / "probe53b.yev"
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
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
