#!/usr/bin/env python3
"""Closure batch 28 track A checks.

Stage 2 (1 remainder before): official CommonMark suite
proof. The official CommonMark 0.31.2 spec.json (652
examples, CC-BY-SA 4.0, obtained from
spec.commonmark.org) is vendored unmodified in
tests/commonmark-0.31.2/ and run in full against
std/markdown.yev. Result: 651/652 pass exactly (heading
id attributes normalized away); the sole difference is
example 611, YEV's documented GFM bare-autolink
extension. Baseline at base 6f6b6e2 was 590/652; the 61
genuine failures fixed are grouped in docs/closure28-a.md.

Stage 3 start: MP4/M4A gapless trimming info
(audio_mp4_gapless: iTunSMPB + edit list). MP3/AAC PCM
synthesis itself is NOT implemented and not claimed;
it remains the one stage-3 closable-here remainder.

Run:  python3 scripts/check_closure28_a.py
Env:  YEVC=<yevc binary>
      COMMONMARK_SPEC=<spec.json> (override vendored)
"""
import collections
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure28-a"
CHECKS = 0
FAILURES = []


def run(cmd, timeout=300):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(cmd, capture_output=True,
                       text=True, timeout=timeout, env=env)
    return r.returncode, r.stdout, r.stderr


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def build_run(name, src, args=(), timeout=180):
    d = TMP / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    prog = d / "main.yev"
    prog.write_text(src.replace("__ROOT__", str(ROOT)))
    rc, out, err = run([str(YEVC), "build", str(prog),
                        "-o", str(d / "main")])
    if rc != 0:
        return rc, out, "build: " + err
    return run([str(d / "main"), *args], timeout=timeout)


def normalize_html(html):
    html = re.sub(r'<h([1-6]) id="[^"]*"', r"<h\1", html)
    return html.strip("\n")


def render_cases(cases):
    lines = [f'import "{ROOT}/std/markdown.yev";',
             "fn main() -> Int {"]
    for md in cases:
        lit = json.dumps(md, ensure_ascii=False)
        lines.append(f"    println(md_to_html(&{lit}));")
        lines.append('    println("@@@CASE@@@");')
    lines.append("    return 0;")
    lines.append("}")
    rc, out, err = build_run("commonmark", "\n".join(lines))
    if rc != 0:
        return None, err
    parts = out.split("@@@CASE@@@\n")
    return [normalize_html(p) for p in parts[:len(cases)]], ""


def check_commonmark():
    spec_path = Path(os.environ.get(
        "COMMONMARK_SPEC",
        ROOT / "tests" / "commonmark-0.31.2" / "spec.json"))
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    check("official suite has 652 examples",
          len(spec) == 652, f"got {len(spec)}")
    got, err = render_cases([c["markdown"] for c in spec])
    if got is None:
        check("official suite renders", False, err[-400:])
        return
    fails = []
    per_section = collections.Counter()
    section_total = collections.Counter()
    for case, actual in zip(spec, got):
        section_total[case["section"]] += 1
        if actual == normalize_html(case["html"]):
            per_section[case["section"]] += 1
        else:
            fails.append(case["example"])
            print(f"  example {case['example']} "
                  f"[{case['section']}] "
                  f"md={case['markdown']!r}\n"
                  f"    want={normalize_html(case['html'])!r}\n"
                  f"    got ={actual!r}")
    for section in sorted(section_total):
        print(f"  {section}: {per_section[section]}/"
              f"{section_total[section]}")
    print(f"official CommonMark 0.31.2 suite: "
          f"{len(spec) - len(fails)}/{len(spec)} pass; "
          f"differences: {fails}")
    # Example 611 is the documented GFM bare-autolink
    # extension; every other example must pass exactly.
    check("commonmark 651/652, sole diff is #611 extension",
          fails == [611], f"fails={fails}")


EXTENSIONS = r"""
import "__ROOT__/std/markdown.yev";
fn main() -> Int {
    println(md_to_html(&"see https://example.com and www.example.com\n"));
    println(md_to_html(&"| a | b |\n|---|---|\n| 1 | 2 |\n"));
    println(md_to_html(&"~~gone~~ ==hi== H~2~O x^2^\n"));
    println(md_to_html(&"- [x] done\n- [ ] todo\n"));
    println(md_to_html(&":rocket: :+1:\n"));
    println(md_to_html(&"note[^1]\n\n[^1]: the footnote\n"));
    println(md_to_html(&"> [!NOTE]\n> careful\n"));
    return 0;
}
"""


def check_extensions():
    rc, out, err = build_run("extensions", EXTENSIONS)
    want = [
        '<p>see <a href="https://example.com">'
        'https://example.com</a> and '
        '<a href="http://www.example.com">'
        'www.example.com</a></p>',
        "<table>",
        "<p><del>gone</del> <mark>hi</mark> "
        "H<sub>2</sub>O x<sup>2</sup></p>",
        '<input checked="" disabled="" type="checkbox"> done',
        '<input disabled="" type="checkbox"> todo',
        "🚀 👍",
        'note<sup><a href="#fn-1" id="fnref-1">1</a></sup>',
        '<div class="markdown-alert markdown-alert-note">',
    ]
    missing = [w for w in want if w not in out]
    check("documented extensions still work",
          rc == 0 and not missing,
          f"rc={rc} missing={missing} err={err[-200:]!r}")


def box(kind, payload):
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def fullbox(kind, payload):
    return box(kind, b"\x00\x00\x00\x00" + payload)


def synthetic_m4a(with_itun):
    """Minimal valid-enough M4A: mp4a track, 23 AAC frames,
    mdhd 23552 units at 44100, elst priming 1024 / segment
    22050, optionally an iTunSMPB item (delay 0x400,
    padding 0x1de, total 0x5622)."""
    ftyp = box(b"ftyp", b"M4A \x00\x00\x02\x00M4A isomiso2")
    mvhd = fullbox(b"mvhd", struct.pack(
        ">IIII", 0, 0, 44100, 22050) + b"\x00" * 80)
    elst = fullbox(b"elst", struct.pack(
        ">IIII", 1, 22050, 1024, 0x00010000))
    edts = box(b"edts", elst)
    mdhd = fullbox(b"mdhd", struct.pack(
        ">IIII", 0, 0, 44100, 23552) + b"\x55\xc4\x00\x00")
    # mp4a sample entry: 28 bytes fixed + rate<<16, then esds.
    esds = fullbox(b"esds", bytes([
        3, 0x19, 0, 1, 0, 4, 0x11, 64, 0x15, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 5, 2, 0x12, 0x10, 6, 1, 2]))
    entry_body = (b"\x00" * 6 + b"\x00\x01" + b"\x00" * 8
                  + struct.pack(">HH", 1, 16) + b"\x00" * 4
                  + struct.pack(">I", 44100 << 16) + esds)
    entry = box(b"mp4a", entry_body)
    stsd = fullbox(b"stsd", struct.pack(">I", 1) + entry)
    stsz = fullbox(b"stsz", struct.pack(">II", 0, 23)
                   + b"\x00" * (23 * 4))
    stbl = box(b"stbl", stsd + stsz)
    minf = box(b"minf", stbl)
    mdia = box(b"mdia", mdhd + minf)
    trak = box(b"trak", edts + mdia)
    udta = b""
    if with_itun:
        mean = fullbox(b"mean", b"com.apple.iTunes")
        name = fullbox(b"name", b"iTunSMPB")
        text = (b" 00000000 00000400 000001DE "
                b"0000000000005622 00000000")
        data = box(b"data", b"\x00\x00\x00\x01"
                   b"\x00\x00\x00\x00" + text)
        ilst = box(b"ilst", box(b"----", mean + name + data))
        meta = fullbox(b"meta", ilst)
        udta = box(b"udta", meta)
    moov = box(b"moov", mvhd + trak + udta)
    mdat = box(b"mdat", b"\x00" * 64)
    return ftyp + mdat + moov


GAPLESS = r"""
import "__ROOT__/std/audio.yev";
fn read_all(path: String) -> String {
    match read_file(&path) {
        Ok(v) => { return v; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let data = read_all(arg(1));
    let info = audio_mp4_inspect(&data);
    print("inspect_ok=");
    println(info.ok);
    print("codec=");
    println(info.codec);
    print("sample_count=");
    println(info.sample_count);
    let g = audio_mp4_gapless(&data);
    print("found=");
    println(g.found);
    print("source=");
    println(g.source);
    print("delay=");
    println(g.delay_samples);
    print("padding=");
    println(g.padding_samples);
    print("total=");
    println(g.total_samples);
    print("raw=");
    println(g.raw_samples);
    let decision = audio_codec_decide(&data);
    print("supported_decode=");
    println(decision.supported_decode);
    return 0;
}
"""


def gapless_run(name, blob):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    fixture = d / "fixture.m4a"
    fixture.write_bytes(blob)
    rc, out, err = build_run(name + "-prog", GAPLESS,
                             args=(str(fixture),))
    fields = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k] = v
    return rc, fields, err


def check_gapless():
    # Edit-list form (what ffmpeg writes).
    rc, f, err = gapless_run("gapless-elst",
                             synthetic_m4a(False))
    check("mp4 gapless via edit list",
          rc == 0 and f.get("inspect_ok") == "true"
          and f.get("codec") == "mp4a"
          and f.get("sample_count") == "23"
          and f.get("found") == "true"
          and f.get("source") == "2"
          and f.get("delay") == "1024"
          and f.get("padding") == "478"
          and f.get("total") == "22050"
          and f.get("raw") == "23552",
          f"rc={rc} fields={f} err={err[-200:]!r}")
    # iTunSMPB form wins when present.
    rc, f, err = gapless_run("gapless-itun",
                             synthetic_m4a(True))
    check("mp4 gapless via iTunSMPB",
          rc == 0 and f.get("found") == "true"
          and f.get("source") == "1"
          and f.get("delay") == "1024"
          and f.get("padding") == "478"
          and f.get("total") == "22050"
          and f.get("raw") == "23552",
          f"rc={rc} fields={f} err={err[-200:]!r}")
    # PCM synthesis is not claimed for AAC/MP3.
    check("aac pcm decode not claimed",
          f.get("supported_decode") == "false",
          f"fields={f}")
    # ffmpeg oracle: a real AAC/M4A encode of 0.5 s must
    # report the same trimmed length.
    if shutil.which("ffmpeg"):
        d = TMP / "gapless-ffmpeg"
        d.mkdir(parents=True, exist_ok=True)
        fixture = d / "sine.m4a"
        rc, _, err = run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "sine=frequency=440:duration=0.5"
                  ":sample_rate=44100",
            "-c:a", "aac", "-b:a", "64k", str(fixture)])
        if rc == 0:
            rc, f, err = gapless_run(
                "gapless-ffmpeg-prog", fixture.read_bytes())
            check("ffmpeg m4a gapless oracle",
                  rc == 0 and f.get("found") == "true"
                  and f.get("delay") == "1024"
                  and f.get("total") == "22050"
                  and f.get("raw") == "23552"
                  and f.get("padding") == "478",
                  f"rc={rc} fields={f} err={err[-200:]!r}")
        else:
            check("ffmpeg m4a gapless oracle", False, err[-200:])
    else:
        print("[skip] ffmpeg not available for oracle check")


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first")
        return 2
    check_commonmark()
    check_extensions()
    check_gapless()
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
