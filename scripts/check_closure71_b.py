#!/usr/bin/env python3
"""Closure71-b: libraries track.

Oracle/differential verification, sequentially:
- PDF: Python-zlib fixture (FlateDecode, ASCII85+Flate
  chain, PNG-predictor Flate, hex strings, TJ kern word
  space, ToUnicode bfchar/bfrange with per-font tracking)
  extracted by YEV and cross-checked with pdftotext;
  YEV's pdf_render_compressed output read by pdftotext.
- Image: PIL-written TGA (raw truecolor, palette, grey)
  and a hand-built RLE TGA validated by PIL, decoded by
  YEV with pixel checksums compared to PIL; YEV's TGA
  encode opened by PIL, checksum compared.
- font_world: script detection table + base direction.
- H.264: FFmpeg-generated Baseline stream (AUD + x264
  SEI user data, SAR 2:1); YEV SPS/codec-string/display
  size compared with ffprobe, SEI UUID/x264 payload read.
- Touched unit examples exact stdout; gen_std_docs fresh;
  162 units, no unit added/renamed.

yevc from YEV_YEVC, target/debug/yevc, or PATH.
Oracle tools (PIL, ffmpeg/ffprobe, pdftotext) are
required: a missing oracle is a failure, not a skip.
"""
import base64
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name
          + (f" [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))
check("162 std units (no new unit)", len(units) == 162)
check("pdf flate/tounicode API present",
      all(s in read("std/pdf.yev") for s in (
          "fn pdf_render_compressed(", "fn pdf_streams(",
          "fn pdf_parse_cmap(", "fn pdf_ascii85_decode(",
          "fn pdf_unpredict(")))
check("image TGA/HEIC/AVIF present",
      all(s in read("std/image.yev") for s in (
          "IMG_FORMAT_TGA", "IMG_FORMAT_HEIC",
          "IMG_FORMAT_AVIF", "fn img_tga_decode(",
          "fn img_tga_encode(", "fn img_ftyp_brand(")))
check("font scripts/direction present",
      all(s in read("std/font_world.yev") for s in (
          "WORLD_SCRIPT_TAMIL", "WORLD_SCRIPT_KHMER",
          "fn world_base_direction(", "fn world_is_rtl(")))
check("h264 SEI/codec present",
      all(s in read("std/h264.yev") for s in (
          "fn h264_parse_sei(", "fn h264_codec_string(",
          "fn h264_display_width(",
          "fn h264_aud_primary_pic_type(")))
check("closure doc present",
      (ROOT / "docs/closure71-b.md").exists())

r = subprocess.run(
    [sys.executable, "scripts/gen_std_docs.py", "--check"],
    cwd=ROOT, capture_output=True, text=True)
check("gen_std_docs --check: "
      + (r.stdout + r.stderr).strip(), r.returncode == 0)

yevc = (os.environ.get("YEV_YEVC")
        or (str(ROOT / "target" / "debug" / "yevc")
            if (ROOT / "target" / "debug" / "yevc").exists()
            else shutil.which("yevc")))
check("yevc available", bool(yevc))
for tool in ("ffmpeg", "ffprobe", "pdftotext"):
    check(f"oracle {tool} available", bool(shutil.which(tool)))
try:
    from PIL import Image
    check("oracle PIL available", True)
except ImportError:
    check("oracle PIL available", False)
    Image = None

if yevc and Image and not fails:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="yev71b-"))

    # ---- oracle PDF fixture ----
    cmap = (
        b"/CIDInit /ProcSet findresource begin\n"
        b"12 dict begin\nbegincmap\n"
        b"1 begincodespacerange\n<0000> <FFFF>\n"
        b"endcodespacerange\n"
        b"1 beginbfchar\n<0001> <0645>\nendbfchar\n"
        b"1 beginbfrange\n<0002> <0003> <0631>\n"
        b"endbfrange\nendcmap\nend end\n")
    content1 = (
        b"BT /F1 12 Tf 56 792 Td (Hello) Tj T* "
        b"<486578> Tj T* [(Wor) -300 (ld)] TJ T* "
        b"/F2 12 Tf <000100020003> Tj T* "
        b"(\\000\\001\\000\\002) Tj ET\n")
    content2 = b"BT /F1 12 Tf 56 792 Td (Ascii85 chain) Tj ET\n"
    content3_raw = b"BT /F1 12 Tf 56 792 Td (Predictor ok) Tj ET\n"
    cols = 16
    padded = content3_raw + b" " * (
        (-len(content3_raw)) % cols)
    predicted = b"".join(
        b"\x00" + padded[i:i + cols]
        for i in range(0, len(padded), cols))

    def stream_obj(dict_extra, body):
        return (b"<< /Length " + str(len(body)).encode()
                + dict_extra + b" >>\nstream\n" + body
                + b"\nendstream")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R 9 0 R 10 0 R] "
        b"/Count 3 >>",
        b"<< /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Page /Parent 2 0 R "
        b"/MediaBox [0 0 595 842] /Resources << /Font "
        b"<< /F1 3 0 R /F2 7 0 R >> >> /Contents 5 0 R >>",
        stream_obj(b" /Filter /FlateDecode",
                   zlib.compress(content1)),
        b"<< /Title (Oracle) >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /Fake "
        b"/Encoding /Identity-H /ToUnicode 8 0 R >>",
        stream_obj(b" /Filter /FlateDecode",
                   zlib.compress(cmap)),
        b"<< /Type /Page /Parent 2 0 R "
        b"/MediaBox [0 0 595 842] /Resources << /Font "
        b"<< /F1 3 0 R >> >> /Contents 11 0 R >>",
        b"<< /Type /Page /Parent 2 0 R "
        b"/MediaBox [0 0 595 842] /Resources << /Font "
        b"<< /F1 3 0 R >> >> /Contents 12 0 R >>",
        stream_obj(
            b" /Filter [/ASCII85Decode /FlateDecode]",
            base64.a85encode(zlib.compress(content2))
            + b"~>"),
        stream_obj(
            b" /Filter /FlateDecode /DecodeParms "
            b"<< /Predictor 12 /Columns 16 >>",
            zlib.compress(predicted)),
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode()
    pdf += b"0000000000 65535 f \n"
    for off in offsets:
        pdf += f"{off:010d} 00000 n \n".encode()
    pdf += (f"trailer\n<< /Size {len(objects) + 1} "
            f"/Root 1 0 R /Info 6 0 R >>\nstartxref\n"
            f"{xref}\n%%EOF\n").encode()
    (tmp / "oracle.pdf").write_bytes(pdf)

    # ---- oracle TGA fixtures ----
    def checksum(im):
        rgb = im.convert("RGB")
        return sum(r * 3 + g * 5 + b * 7
                   for r, g, b in rgb.getdata())

    w, h = 37, 23
    base = Image.new("RGB", (w, h))
    base.putdata([((x * 7 + y * 3) % 256,
                   (x * 5 + y * 11) % 256,
                   (x * 13 + y * 17) % 256)
                  for y in range(h) for x in range(w)])
    base.save(tmp / "pil_raw.tga")
    base.convert("P", palette=Image.ADAPTIVE).save(
        tmp / "pil_palette.tga")
    base.convert("L").save(tmp / "pil_grey.tga")
    # Hand-built RLE truecolor (type 10, top origin),
    # validated by opening it with PIL below.
    rle = bytearray(struct.pack(
        "<BBBHHBHHHHBB", 0, 0, 10, 0, 0, 0, 0, 0,
        w, h, 24, 0x20))
    pixels = list(base.getdata())
    for y in range(h):
        row = pixels[y * w:(y + 1) * w]
        rle.append(0x80 | 9)  # run of 10
        r, g, b = row[0]
        rle += bytes([b, g, r])
        # NOTE: run repeats row[0]; rebuild row to match
        pixels[y * w:y * w + 10] = [row[0]] * 10
        rest = row[10:]
        rle.append(len(rest) - 1)
        for r, g, b in rest:
            rle += bytes([b, g, r])
    (tmp / "pil_rle.tga").write_bytes(bytes(rle))
    tga_expected = {}
    for name in ("pil_raw.tga", "pil_rle.tga",
                 "pil_palette.tga", "pil_grey.tga"):
        with Image.open(tmp / name) as im:
            tga_expected[name] = (
                f"{name} {im.width}x{im.height} "
                f"{checksum(im)}")

    # ---- oracle H.264 fixture ----
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi",
         "-i", "gradients=size=96x64:rate=1",
         "-frames:v", "1", "-vf", "setsar=2/1",
         "-c:v", "libx264", "-profile:v", "baseline",
         "-pix_fmt", "yuv420p", "-qp", "30",
         "-x264-params", "cabac=0:ref=1:bframes=0:aud=1",
         "-f", "h264", "-y", str(tmp / "oracle.h264")],
        capture_output=True, text=True)
    check("ffmpeg oracle stream", r.returncode == 0,
          r.stderr[:200])
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=profile,level,width,height,codec_tag_string",
         "-of", "json", str(tmp / "oracle.h264")],
        capture_output=True, text=True).stdout)
    stream = probe["streams"][0]

    # ---- run YEV probe ----
    r = subprocess.run(
        [yevc, "run", "examples/closure71_b.yev", "--", str(tmp)],
        cwd=ROOT, capture_output=True, text=True,
        timeout=300)
    out = r.stdout
    print(out)
    check("closure71_b probe fails=0",
          r.returncode == 0
          and "closure71_b fails=0" in out,
          r.stderr[:300])
    m = re.search(r"oracle_pdf_text_begin\n(.*?)"
                  r"\noracle_pdf_text_end", out, re.S)
    extracted = m.group(1) if m else ""
    expected_text = ("Hello\nHex\nWor ld\nمرز\nمر\n"
                     "Ascii85 chain\nPredictor ok")
    check("pdf oracle extraction exact",
          extracted == expected_text, repr(extracted))
    check("pdf oracle pages=3",
          "oracle_pdf_pages=3" in out)
    for name, line in tga_expected.items():
        check(f"tga {name} matches PIL", line in out,
              line)
    check("font scripts table",
          "scripts=gurmukhi,gujarati,tamil,telugu,"
          "kannada,malayalam,sinhala,lao,tibetan,myanmar,"
          "ethiopic,khmer" in out)
    # ffprobe says "Constrained Baseline" for profile_idc
    # 66 + constraint flags; YEV names the profile_idc.
    check("h264 profile matches ffprobe",
          "h264_profile=" + stream["profile"].replace(
              "Constrained ", "") in out, str(stream))
    level = stream["level"]
    check("h264 level matches ffprobe",
          f"h264_level={level // 10}.{level % 10}" in out)
    check("h264 size matches ffprobe",
          f"h264_size={stream['width']}x"
          f"{stream['height']}" in out)
    check("h264 display SAR 2:1",
          f"h264_display={stream['width'] * 2}x"
          f"{stream['height']}" in out)
    check("h264 codec string avc1.42",
          re.search(r"h264_codec=avc1\.42[0-9A-F]{4}",
                    out) is not None)
    check("h264 SEI x264 user data",
          "sei_has_x264=true" in out
          and "sei_type=5 uuid=" in out)
    check("h264 AUD present", "aud_type=0" in out)

    # ---- differential: pdftotext / PIL on YEV output ----
    r = subprocess.run(
        ["pdftotext", str(tmp / "yev71_out.pdf"), "-"],
        capture_output=True, text=True)
    check("pdftotext reads YEV compressed PDF",
          r.returncode == 0
          and "Total (paid)" in r.stdout
          and "Page two" in r.stdout, r.stdout[:200])
    r = subprocess.run(
        ["pdftotext", str(tmp / "oracle.pdf"), "-"],
        capture_output=True, text=True)
    check("pdftotext agrees on oracle PDF basics",
          "Hello" in r.stdout and "Ascii85 chain" in r.stdout,
          r.stdout[:200])
    m = re.search(r"pattern_checksum=(\d+)", out)
    with Image.open(tmp / "yev71_out.tga") as im:
        check("PIL reads YEV TGA, checksum matches",
              m is not None
              and checksum(im) == int(m.group(1))
              and (im.width, im.height) == (37, 23))

    # ---- touched examples exact stdout, sequentially ----
    for unit in ("pdf", "image", "font_world", "h264"):
        src = read(f"examples/std/{unit}.yev")
        m = re.search(
            r"// Expected stdout:\n((?://.*\n)*?)import ",
            src)
        expected = "\n".join(
            line[3:] if line.startswith("// ") else ""
            for line in m.group(1).rstrip("\n").splitlines())
        r = subprocess.run(
            [yevc, "run", f"examples/std/{unit}.yev"],
            cwd=ROOT, capture_output=True, text=True,
            timeout=300)
        check(f"example {unit} exact stdout",
              r.returncode == 0
              and r.stdout.rstrip("\n") == expected,
              r.stdout + r.stderr[:200])

print(f"check_closure71_b: "
      f"{'FAIL ' + str(fails) if fails else 'all ok'}")
sys.exit(1 if fails else 0)
