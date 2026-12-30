#!/usr/bin/env python3
"""Closure72-b: libraries track.

Oracle/differential verification, sequentially:
- PDF: LZWDecode fixtures (EarlyChange 1 and 0, content
  long enough to cross the 9->10->11->12-bit code-width
  boundaries) built by the LZW encoder below and
  cross-checked line-exact with pdftotext; a
  RunLengthDecode page; Flate pages with TIFF predictor
  2 /Colors 3 and PNG predictor /Colors 3. YEV extraction
  must equal the expected text and pdftotext's.
- ZIP: Python zipfile archives -- forced ZIP64 entry,
  data descriptors from a non-seekable stream, both
  combined, plain -- parsed by YEV zip_parse_any with
  entry sizes/content checksums matching Python's; a
  descriptor with lying sizes must be refused; YEV's
  zip_build_zip64 output read back by Python zipfile
  (contents + comment).
- Image: PIL-written PPM/PGM/PBM, a hand-built PAM RGBA
  and 16-bit PGM, an ASCII P3 with comments/maxval 100,
  decoded by YEV with pixel checksums matching PIL /
  the fixture formula; YEV's PAM encode decoded by
  ffmpeg to raw RGB with matching checksum, its PGM/PBM
  encodes opened by PIL.
- Touched unit examples exact stdout; 162 units, no unit
  added/renamed.

yevc from YEV_YEVC, target/release/yevc,
target/debug/yevc, or PATH. Oracle tools (PIL, ffmpeg,
pdftotext) are required: a missing oracle is a failure,
not a skip. docs/std regeneration is outside this
track's edit scope; the integrator regenerates it.
"""
import io
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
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
check("pdf lzw/runlength/predictor API present",
      all(s in read("std/pdf.yev") for s in (
          "fn pdf_lzw_decode(", "fn pdf_runlength_decode(",
          "fn pdf_unpredict_ex(")))
check("zip zip64/descriptor API present",
      all(s in read("std/zip.yev") for s in (
          "fn zip_parse_any(", "fn zip_build_zip64(",
          "fn zip_is_zip64_or_streamed(",
          "fn zip_parse_zip64_extra(")))
check("image pnm API present",
      all(s in read("std/image.yev") for s in (
          "IMG_FORMAT_PNM", "fn img_pnm_decode(",
          "fn img_pam_encode(", "fn img_pgm_encode(",
          "fn img_pbm_encode(")))
check("closure doc present",
      (ROOT / "docs/closure72-b.md").exists())

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in ("target/release/yevc", "target/debug/yevc"):
        if (ROOT / cand).exists():
            yevc = str(ROOT / cand)
            break
    else:
        yevc = shutil.which("yevc")
check("yevc available", bool(yevc))
for tool in ("ffmpeg", "pdftotext"):
    check(f"oracle {tool} available", bool(shutil.which(tool)))
try:
    from PIL import Image
    check("oracle PIL available", True)
except ImportError:
    check("oracle PIL available", False)
    Image = None


def byte_sum(data):
    return sum(b * (i % 251 + 1) for i, b in enumerate(data))


def checksum_rgb(pixels):
    return sum(r * 3 + g * 5 + b * 7 for r, g, b in pixels)


# ---------- PDF fixtures ----------

def lzw_encode(data, early):
    """PDF LZW encoder mirroring the decoder width rule:
    after the decoder appends an entry, width grows when
    table_len + early_change reaches 2**width."""
    table = {bytes([i]): i for i in range(256)}
    next_code = 258
    codes = []
    dec_len, dec_width, dec_prev = 258, 9, False

    def emit(code):
        nonlocal dec_len, dec_width, dec_prev
        codes.append((code, dec_width))
        if code == 256:
            dec_len, dec_width, dec_prev = 258, 9, False
            return
        if code == 257:
            return
        if not dec_prev:
            dec_prev = True
            return
        dec_len += 1
        if dec_len + early >= (1 << dec_width) \
                and dec_width < 12:
            dec_width += 1

    emit(256)
    w = b""
    for byte in data:
        wc = w + bytes([byte])
        if wc in table:
            w = wc
        else:
            emit(table[w])
            if next_code < 4096:
                table[wc] = next_code
                next_code += 1
            else:
                emit(256)
                table = {bytes([i]): i for i in range(256)}
                next_code = 258
            w = bytes([byte])
    if w:
        emit(table[w])
    emit(257)
    out = bytearray()
    acc = nbits = 0
    for code, width in codes:
        acc = (acc << width) | code
        nbits += width
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 255)
        acc &= (1 << nbits) - 1 if nbits else 0
    if nbits:
        out.append((acc << (8 - nbits)) & 255)
    return bytes(out), max(w for _, w in codes)


def runlength_encode(data):
    out = bytearray()
    i = 0
    while i < len(data):
        run = 1
        while i + run < len(data) \
                and data[i + run] == data[i] and run < 128:
            run += 1
        if run >= 3:
            out += bytes([257 - run, data[i]])
            i += run
        else:
            start = i
            i += run
            while i < len(data) and i - start < 128:
                r = 1
                while i + r < len(data) \
                        and data[i + r] == data[i] and r < 3:
                    r += 1
                if r >= 3:
                    break
                i += 1
            chunk = data[start:i]
            out.append(len(chunk) - 1)
            out += chunk
    out.append(128)
    return bytes(out)


def make_pdf(path, pages):
    """pages: list of (dict_extra_bytes, stream_body)."""
    kids = " ".join(f"{4 + 2 * i} 0 R"
                    for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] "
        f"/Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica >>",
    ]
    for i, (extra, body) in enumerate(pages):
        content_obj = 5 + 2 * i
        objects.append(
            b"<< /Type /Page /Parent 2 0 R "
            b"/MediaBox [0 0 595 842] /Resources "
            b"<< /Font << /F1 3 0 R >> >> /Contents "
            + str(content_obj).encode() + b" 0 R >>")
        objects.append(
            b"<< /Length " + str(len(body)).encode()
            + extra + b" >>\nstream\n" + body
            + b"\nendstream")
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
            f"/Root 1 0 R >>\nstartxref\n{xref}\n"
            f"%%EOF\n").encode()
    pathlib.Path(path).write_bytes(pdf)


def pdftotext_lines(path):
    r = subprocess.run(["pdftotext", str(path), "-"],
                       capture_output=True, text=True)
    return [l.strip() for l in r.stdout.splitlines()
            if l.strip()]


if yevc and Image and not fails:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="yev72b-"))

    # LZW pages: 300 lines crosses width boundaries.
    expected_lines = []
    parts = ["BT /F1 2 Tf 2 TL 56 800 Td"]
    for i in range(300):
        t = f"Line{i} quick{i * 7 % 997} fox{i}"
        expected_lines.append(t)
        parts.append(f"({t}) Tj T*")
    parts.append("ET")
    content = " ".join(parts).encode()
    for early in (1, 0):
        comp, max_width = lzw_encode(content, early)
        check(f"lzw early={early} fixture reaches "
              f"12-bit codes", max_width == 12)
        make_pdf(tmp / f"lzw{early}.pdf", [(
            b" /Filter /LZWDecode /DecodeParms "
            b"<< /EarlyChange " + str(early).encode()
            + b" >>", comp)])
        check(f"pdftotext agrees lzw early={early}",
              pdftotext_lines(tmp / f"lzw{early}.pdf")
              == expected_lines)

    rl_content = (b"BT /F1 12 Tf 14 TL 56 792 Td "
                  b"(Run length works) Tj T* "
                  b"(Second aaaa line) Tj ET")
    make_pdf(tmp / "rl.pdf", [(
        b" /Filter /RunLengthDecode",
        runlength_encode(rl_content))])
    check("pdftotext agrees runlength",
          pdftotext_lines(tmp / "rl.pdf")
          == ["Run length works", "Second aaaa line"])

    # Predictor pages, /Colors 3 both.
    def pad_rows(data, row_len):
        return data + b" " * (-len(data) % row_len)

    tiff_text = b"BT /F1 12 Tf 56 792 Td (TIFF pred) Tj ET"
    cols = 8                      # row = 8*3 = 24 bytes
    raw = pad_rows(tiff_text, cols * 3)
    enc = bytearray()
    for r in range(0, len(raw), cols * 3):
        row = raw[r:r + cols * 3]
        enc += bytes(
            (row[i] - (row[i - 3] if i >= 3 else 0)) & 255
            for i in range(len(row)))
    tiff_page = (
        b" /Filter /FlateDecode /DecodeParms "
        b"<< /Predictor 2 /Colors 3 /Columns 8 >>",
        zlib.compress(bytes(enc)))

    png_text = b"BT /F1 12 Tf 56 792 Td (PNG pred) Tj ET"
    raw = pad_rows(png_text, cols * 3)
    enc = bytearray()
    prev = bytes(cols * 3)
    for r in range(0, len(raw), cols * 3):
        row = raw[r:r + cols * 3]
        if r == 0:
            enc.append(1)         # Sub, bpp = 3
            enc += bytes(
                (row[i] - (row[i - 3] if i >= 3 else 0))
                & 255 for i in range(len(row)))
        else:
            enc.append(2)         # Up
            enc += bytes((row[i] - prev[i]) & 255
                         for i in range(len(row)))
        prev = row
    png_page = (
        b" /Filter /FlateDecode /DecodeParms "
        b"<< /Predictor 12 /Colors 3 /Columns 8 >>",
        zlib.compress(bytes(enc)))
    make_pdf(tmp / "pred.pdf", [tiff_page, png_page])
    check("pdftotext agrees predictors colors=3",
          pdftotext_lines(tmp / "pred.pdf")
          == ["TIFF pred", "PNG pred"])

    # ---------- ZIP fixtures (Python zipfile) ----------
    class NonSeekable(io.RawIOBase):
        def __init__(self):
            self.buf = bytearray()

        def write(self, b):
            self.buf += b
            return len(b)

        def seekable(self):
            return False

    zip_expected = {}

    def record(name):
        with zipfile.ZipFile(tmp / name) as z:
            zip_expected[name] = [
                (i.filename, i.file_size,
                 byte_sum(z.read(i.filename)))
                for i in z.infolist()]

    with zipfile.ZipFile(tmp / "py_zip64.zip", "w",
                         zipfile.ZIP_DEFLATED) as z:
        with z.open(zipfile.ZipInfo("a.txt"), "w",
                    force_zip64=True) as f:
            f.write(b"hello zip64 " * 100)
        z.writestr("b.txt", "stored-ish")
    record("py_zip64.zip")

    ns = NonSeekable()
    with zipfile.ZipFile(ns, "w",
                         zipfile.ZIP_DEFLATED) as z:
        z.writestr("x.txt", "descriptor data " * 50)
        z.writestr("y.txt", "second")
    (tmp / "py_dd.zip").write_bytes(bytes(ns.buf))
    record("py_dd.zip")

    ns = NonSeekable()
    with zipfile.ZipFile(ns, "w",
                         zipfile.ZIP_DEFLATED) as z:
        with z.open(zipfile.ZipInfo("big.txt"), "w",
                    force_zip64=True) as f:
            f.write(b"streamed zip64 " * 80)
        z.writestr("small.txt", "tiny")
    (tmp / "py_dd64.zip").write_bytes(bytes(ns.buf))
    record("py_dd64.zip")

    with zipfile.ZipFile(tmp / "py_plain.zip", "w") as z:
        z.writestr("plain.txt", "plain contents")
    record("py_plain.zip")

    # Descriptor with a lying size: mutate the first
    # descriptor's compressed-size field.
    bad = bytearray((tmp / "py_dd.zip").read_bytes())
    at = bad.find(b"PK\x07\x08")
    check("descriptor signature found in fixture", at > 0)
    bad[at + 8] = (bad[at + 8] + 1) & 255
    (tmp / "py_dd_bad.zip").write_bytes(bytes(bad))

    # ---------- image fixtures ----------
    w, h = 37, 23
    base = Image.new("RGB", (w, h))
    base.putdata([((x * 7 + y * 3) % 256,
                   (x * 5 + y * 11) % 256,
                   (x * 13 + y * 17) % 256)
                  for y in range(h) for x in range(w)])
    base.save(tmp / "pil.ppm")
    base.convert("L").save(tmp / "pil.pgm")
    base.convert("1").save(tmp / "pil.pbm")
    img_expected = {}
    for name in ("pil.ppm", "pil.pgm", "pil.pbm"):
        with Image.open(tmp / name) as im:
            img_expected[name] = (
                im.width, im.height,
                checksum_rgb(list(im.convert("RGB")
                                  .getdata())))
    # PAM RGBA by hand; alpha flattened (ignored).
    pam_pixels = [((x * 9) % 256, (y * 13) % 256, 200, 128)
                  for y in range(9) for x in range(11)]
    pam = (b"P7\nWIDTH 11\nHEIGHT 9\nDEPTH 4\n"
           b"MAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
           + bytes(v for px in pam_pixels for v in px))
    (tmp / "pam_rgba.pam").write_bytes(pam)
    img_expected["pam_rgba.pam"] = (
        11, 9, checksum_rgb([px[:3] for px in pam_pixels]))
    # 16-bit PGM by hand.
    samples = [(i * 4099) % 65536 for i in range(13 * 7)]
    grey16 = (b"P5\n13 7\n65535\n"
              + b"".join(struct.pack(">H", s)
                         for s in samples))
    (tmp / "grey16.pgm").write_bytes(grey16)
    img_expected["grey16.pgm"] = (
        13, 7, checksum_rgb(
            [(((s * 255 + 32767) // 65535),) * 3
             for s in samples]))
    # ASCII P3, comments, maxval 100.
    p3_pixels = [((x * 20) % 101, (y * 30) % 101, 50)
                 for y in range(4) for x in range(6)]
    p3 = ("P3\n# a comment\n6 4\n100\n"
          + "\n".join(f"{r} {g} {b}"
                      for r, g, b in p3_pixels) + "\n")
    (tmp / "ascii.ppm").write_text(p3)
    img_expected["ascii.ppm"] = (
        6, 4, checksum_rgb(
            [tuple((v * 255 + 50) // 100 for v in px)
             for px in p3_pixels]))

    # ---------- run YEV probe ----------
    r = subprocess.run(
        [yevc, "run", "examples/closure72_b.yev", "--",
         str(tmp)], cwd=ROOT, capture_output=True,
        text=True, timeout=300)
    out = r.stdout
    for line in out.splitlines():
        print(line if len(line) <= 200
              else line[:200] + "...[truncated]")
    check("closure72_b probe fails=0",
          r.returncode == 0
          and "closure72_b fails=0" in out,
          r.stderr[:300])

    for name, lines in (
            ("lzw1.pdf", expected_lines),
            ("lzw0.pdf", expected_lines),
            ("rl.pdf",
             ["Run length works", "Second aaaa line"]),
            ("pred.pdf", ["TIFF pred", "PNG pred"])):
        m = re.search(
            r"pdf_text_begin " + re.escape(name)
            + r"\n(.*?)\npdf_text_end " + re.escape(name),
            out, re.S)
        got = m.group(1).splitlines() if m else []
        check(f"yev extracts {name} exact",
              got == lines, repr(got[:3]))

    for name, entries in zip_expected.items():
        streamed = name != "py_plain.zip"
        check(f"yev parses {name}",
              f"zip {name} ok=true "
              f"entries={len(entries)} "
              f"streamed={str(streamed).lower()}" in out)
        for fname, size, total in entries:
            check(f"yev entry {name}:{fname}",
                  f"zipentry {name} {fname} {size} {total}"
                  in out)
    check("lying descriptor refused",
          "bad_descriptor_refused=true" in out)

    for name, (iw, ih, total) in img_expected.items():
        check(f"yev decodes {name} like oracle",
              re.search(r"img " + re.escape(name)
                        + r" \w+ " + f"{iw}x{ih} {total}"
                        + r"\b", out) is not None)

    # ---------- differential: oracles read YEV output --
    with zipfile.ZipFile(tmp / "yev72_zip64.zip") as z:
        check("python zipfile reads YEV zip64",
              z.read("a.txt")
              == b"zip64 hello zip64 hello"
              and z.read("dir/b.txt") == b"stored"
              and z.comment == b"c72"
              and z.testzip() is None)
    m = re.search(r"pattern_checksum=(\d+)", out)
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i",
         str(tmp / "yev72_out.pam"),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True)
    raw = r.stdout
    pixels = [tuple(raw[i:i + 3])
              for i in range(0, len(raw) - 2, 3)]
    check("ffmpeg reads YEV PAM, checksum matches",
          r.returncode == 0 and m is not None
          and len(pixels) == 37 * 23
          and checksum_rgb(pixels) == int(m.group(1)),
          r.stderr[:200].decode(errors="replace"))
    for name, mode in (("yev72_out.pgm", "L"),
                       ("yev72_out.pbm", "1")):
        with Image.open(tmp / name) as im:
            check(f"PIL reads YEV {name}",
                  im.size == (37, 23) and im.mode == mode,
                  f"{im.size} {im.mode}")

    # ---------- touched examples exact stdout ----------
    for unit in ("pdf", "zip", "image"):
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

print(f"check_closure72_b: "
      f"{'FAIL ' + str(fails) if fails else 'all ok'}")
sys.exit(1 if fails else 0)
