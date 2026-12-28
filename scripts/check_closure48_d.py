#!/usr/bin/env python3
"""Closure48-d: full std library quality/completeness pass.

Audit of all 118 std units (examples run 118/118, no stub
bodies, no TODO/FIXME, every unit has an example + doc page)
found four closable-here defects, all fixed in the language
itself, additions only:

1. bluetooth_nfc: btn_byte_string replaced every non-ASCII
   byte with "?", destroying Arabic UTF-8 NDEF text
   ("سلام" -> "????????"). Now exact via byte_string.
   The RTD_URI prefix table was a subset (sip:, news:,
   urn:epc: ... stored in full, foreign tags decoded to
   ""); now the complete 0x00..0x23 table with longest-
   prefix encoding. Chunked NDEF records (CF +
   TNF_UNCHANGED) were rejected; decode now reassembles
   them and btn_ndef_encode_chunked writes them. UTF-16
   Text records (status bit 7) were rejected; they decode
   now (BE default, BOM honoured, surrogate pairs).
2. geo: geo_json_string_value turned every non-ASCII
   \\uXXXX escape into "?" (Arabic GeoJSON names corrupted).
   Now full UTF-8 with surrogate-pair combining; lone
   surrogates become U+FFFD, never invalid UTF-8.
3. cloud: cloud_json_string_field did not combine
   surrogate pairs, emitting invalid UTF-8 for emoji.
   Now combined; a lone surrogate is not-found.
4. text: text_title_case_words added (Don't / O'Brien /
   Mary-Jane); the documented Python-quirk text_title_case
   is preserved unchanged for pinned callers.

Checks: the fixes are present in source, and a probe
program exercising each one compiles and prints the exact
expected output (yevc located in target/, ../yev/target/,
or PATH; static checks still run without it).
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


btn = (ROOT / "std/bluetooth_nfc.yev").read_text()
check("btn_byte_string exact, no printable table",
      "return byte_string(b);" in btn
      and "printable.slice" not in btn)
check("full RTD_URI table present",
      '"urn:nfc:"' in btn and '"btl2cap://"' in btn
      and '"ftp://anonymous:anonymous@"' in btn)
check("chunked decode reassembly + chunked encode",
      "fn btn_ndef_encode_chunked" in btn
      and "in_chunk" in btn)
check("UTF-16 text decode present",
      "fn btn_utf16_decode" in btn)

geo = (ROOT / "std/geo.yev").read_text()
check("geo \\u full UTF-8, no '?' loss",
      "fn geo_codepoint_string" in geo
      and 'out += "?";' not in geo)

cloud = (ROOT / "std/cloud.yev").read_text()
check("cloud surrogate pairs combined",
      "surrogate pairs combine" in cloud
      and "advance = 12" in cloud)

text = (ROOT / "std/text.yev").read_text()
check("text_title_case_words added, old preserved",
      "fn text_title_case_words" in text
      and "fn text_title_case(s: &String)" in text)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/bluetooth_nfc.yev";
import "{root}/std/geo.yev";
import "{root}/std/cloud.yev";
import "{root}/std/text.yev";
fn main() -> Int {{
    let rec = btn_ndef_text_record(&"ar", &"سلام");
    println("arabic=" + btn_ndef_text_value(&rec));
    let uri = btn_ndef_uri_record(&"sip:alice@example.com");
    println("sip_code=" + to_string(uri.payload[0]));
    println("sip_rt=" + btn_ndef_uri_value(&uri));
    let uri2 = btn_ndef_uri_record(&"urn:epc:id:1234");
    println("epc_code=" + to_string(uri2.payload[0]));
    println("epc_rt=" + btn_ndef_uri_value(&uri2));
    var records: List<BtnNdefRecord> = [rec, uri];
    let wire = btn_ndef_encode_chunked(&records, 3);
    let back = btn_ndef_decode(&wire);
    println("chunk_ok=" + to_string(back.ok));
    println("chunk_n=" + to_string(back.records.len()));
    println("chunk_text=" + btn_ndef_text_value(&back.records[0]));
    println("chunk_uri=" + btn_ndef_uri_value(&back.records[1]));
    var payload: List<Int> = [130, 101, 110];
    payload.push(254); payload.push(255);
    payload.push(0); payload.push(83);
    payload.push(216); payload.push(61);
    payload.push(222); payload.push(0);
    let u16 = BtnNdefRecord {{ tnf: 1, record_type: "T",
        payload: payload }};
    println("utf16=" + btn_ndef_text_value(&u16));
    println("geo=" + geo_json_string_value(
        &"\\"a\\\\u0633\\\\ud83d\\\\ude00b\\"", 0));
    let f = cloud_json_string_field(
        &"{{\\"x\\":\\"\\\\ud83d\\\\ude00\\\\u0633\\"}}", &"x");
    println("cloud=" + f.value);
    let lone = cloud_json_string_field(
        &"{{\\"x\\":\\"\\\\ud83dX\\"}}", &"x");
    println("cloud_lone_found=" + to_string(lone.found));
    println("title=" + text_title_case_words(
        &"don't o'brien mary-jane WATSON"));
    println("title_old=" + text_title_case(&"don't"));
    return 0;
}}
"""

EXPECTED = [
    "arabic=سلام",
    "sip_code=21",
    "sip_rt=sip:alice@example.com",
    "epc_code=30",
    "epc_rt=urn:epc:id:1234",
    "chunk_ok=true",
    "chunk_n=2",
    "chunk_text=سلام",
    "chunk_uri=sip:alice@example.com",
    "utf16=S😀",
    "geo=aس😀b",
    "cloud=😀س",
    "cloud_lone_found=false",
    "title=Don't O'Brien Mary-Jane Watson",
    "title_old=Don'T",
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
        probe = pathlib.Path(td) / "probe48d.yev"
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
        check("probe output exact (15 lines)", got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
