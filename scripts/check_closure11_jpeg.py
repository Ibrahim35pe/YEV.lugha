#!/usr/bin/env python3
"""Closure batch 11 track A (stages 2/7) independent checks.

JPEG: SOF11 DAC conditioning encoder, hierarchical DCT
encoder (SOF5/SOF13), progressive arithmetic restart
intervals, hierarchical decoder with subsampled and
per-component-group frames. LSP: generic receiver-type
substitution/inference, code lens attributed by receiver
type, on-type indent for unclosed blocks.

References: the from-spec Python QM model of
check_closure10_stage2.py (imported, not re-derived),
Python-constructed hierarchical files (subsampled and
per-component-group, lossless Huffman), Pillow/libjpeg
decoding the progressive-arithmetic-with-restarts output
(libjpeg does not decode hierarchical or SOF11 streams;
those are checked against the Python model / marker
analysis and YEV's decoder, and the limit is named).
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "closure10", ROOT / "scripts" / "check_closure10_stage2.py")
closure10 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(closure10)

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, timeout=300, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd)


def probe(td, name, body):
    src = ROOT / f".closure11-{name}.yev"
    src.write_text('import "std/media.yev";\n' + body)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r
        return run([str(out)], timeout=120, cwd=td)
    finally:
        src.unlink(missing_ok=True)


def segment(marker, payload):
    return (b"\xff" + bytes([marker])
            + (len(payload) + 2).to_bytes(2, "big") + payload)


def markers(data):
    """Top-level marker walk: (marker, segment payload or
    None) in order; entropy data is skipped by scanning
    for the next real marker after SOS."""
    out = []
    pos = 0
    while pos + 1 < len(data):
        assert data[pos] == 0xFF, (pos, data[pos])
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            out.append((marker, None))
            if marker == 0xD9:
                break
            continue
        length = int.from_bytes(data[pos:pos + 2], "big")
        out.append((marker, data[pos + 2:pos + length]))
        pos += length
        if marker == 0xDA:  # SOS: skip entropy + RSTn
            while pos + 1 < len(data):
                if data[pos] == 0xFF and data[pos + 1] not in (0, 0xFF) \
                        and not 0xD0 <= data[pos + 1] <= 0xD7:
                    break
                pos += 2 if data[pos] == 0xFF else 1
    return out


# ---------- Python hierarchical constructors ----------

class BitWriter:
    def __init__(self):
        self.bits = []

    def write(self, value, count):
        for i in range(count - 1, -1, -1):
            self.bits.append((value >> i) & 1)

    def diff(self, v):
        cat = abs(v).bit_length()
        self.write(cat, 5)
        if cat and cat < 16:
            self.write(v if v > 0 else v - 1, cat)

    def finish(self):
        while len(self.bits) % 8:
            self.bits.append(1)
        out = bytearray()
        for i in range(0, len(self.bits), 8):
            byte = 0
            for bit in self.bits[i:i + 8]:
                byte = (byte << 1) | bit
            out.append(byte)
            if byte == 0xFF:
                out.append(0)
        return bytes(out)


DHT5 = segment(196, bytes([0] + [0, 0, 0, 0, 17] + [0] * 11
                          + list(range(17))))


def upsample(plane, w, h):
    rows = []
    for y in range(h):
        row = []
        for x in range(w * 2):
            if x % 2 == 0:
                row.append(plane[y * w + x // 2])
            else:
                a = plane[y * w + x // 2]
                b = plane[y * w + min(x // 2 + 1, w - 1)]
                row.append((a + b) >> 1)
        rows.append(row)
    out = []
    for y in range(h * 2):
        if y % 2 == 0:
            out.extend(rows[y // 2])
        else:
            a = rows[y // 2]
            b = rows[min(y // 2 + 1, h - 1)]
            out.extend((p + q) >> 1 for p, q in zip(a, b))
    return out


def lossless_frame(marker, w, h, comps, predictor):
    """comps: [(id, sampling_byte, plane, plane_w, plane_h)]
    interleaved scan, predictor 1 (or 0 differential)."""
    sof_payload = bytes([8]) + h.to_bytes(2, "big") \
        + w.to_bytes(2, "big") + bytes([len(comps)])
    for cid, sampling, _p, _pw, _ph in comps:
        sof_payload += bytes([cid, sampling, 0])
    sos_payload = bytes([len(comps)])
    for cid, _s, _p, _pw, _ph in comps:
        sos_payload += bytes([cid, 0])
    sos_payload += bytes([predictor, 0, 0])
    hmax = max(s >> 4 for _i, s, _p, _w, _h in comps)
    vmax = max(s & 15 for _i, s, _p, _w, _h in comps)
    units_x = -(-w // hmax) if len(comps) > 1 else comps[0][3]
    units_y = -(-h // vmax) if len(comps) > 1 else comps[0][4]
    bw = BitWriter()
    for uy in range(units_y):
        for ux in range(units_x):
            for cid, sampling, plane, pw, ph in comps:
                sub_w = sampling >> 4 if len(comps) > 1 else 1
                sub_h = sampling & 15 if len(comps) > 1 else 1
                for sy in range(sub_h):
                    for sx in range(sub_w):
                        x = ux * sub_w + sx if len(comps) > 1 else ux
                        y = uy * sub_h + sy if len(comps) > 1 else uy
                        value = plane[y * pw + x]
                        if predictor == 0:
                            bw.diff(value)
                        else:
                            if x == 0 and y == 0:
                                px = 128
                            elif x > 0:
                                px = plane[y * pw + x - 1]
                            else:
                                px = plane[(y - 1) * pw + x]
                            diff = (value - px) % 256
                            if diff >= 128:
                                diff -= 256
                            bw.diff(diff)
    return (segment(marker, sof_payload)
            + segment(218, sos_payload) + bw.finish())


def python_hier_subsampled():
    """DHP 16x16 Y 2x2 + Cb/Cr 1x1; low frame 8x8
    (Y 8x8, chroma 4x4), EXP, differential 16x16."""
    y_plane = [(x * 7 + y * 11) % 256
               for y in range(16) for x in range(16)]
    cb_plane = [(x * 31 + y * 17 + 40) % 256
                for y in range(8) for x in range(8)]
    cr_plane = [(x * 13 + y * 41 + 90) % 256
                for y in range(8) for x in range(8)]
    finals = [(1, 0x22, y_plane, 16, 16),
              (2, 0x11, cb_plane, 8, 8),
              (3, 0x11, cr_plane, 8, 8)]
    low_comps, diff_comps = [], []
    for cid, sampling, plane, pw, ph in finals:
        lw, lh = pw // 2, ph // 2
        low = [plane[(y * 2) * pw + x * 2]
               for y in range(lh) for x in range(lw)]
        up = upsample(low, lw, lh)
        diffs = [plane[y * pw + x] - up[y * (lw * 2) + x]
                 for y in range(ph) for x in range(pw)]
        low_comps.append((cid, sampling, low, lw, lh))
        diff_comps.append((cid, sampling, diffs, pw, ph))
    dhp = segment(222, bytes([8]) + (16).to_bytes(2, "big")
                  + (16).to_bytes(2, "big")
                  + bytes([3, 1, 0x22, 0, 2, 0x11, 0, 3, 0x11, 0]))
    data = (b"\xff\xd8" + dhp + DHT5
            + lossless_frame(195, 8, 8, low_comps, 1)
            + segment(223, bytes([0x11]))
            + lossless_frame(199, 16, 16, diff_comps, 0)
            + b"\xff\xd9")
    expected = y_plane + cb_plane + cr_plane
    return data, expected, (16, 16, 3, [16, 8, 8])


def python_hier_per_component():
    """Component groups: comp 1 expands first, then
    comps 2+3; a final subset differential frame updates
    comp 2 only (zero diffs)."""
    w, h = 12, 10
    planes = {}
    for cid, seed in ((1, 3), (2, 57), (3, 121)):
        planes[cid] = [(x * 9 + y * 23 + seed) % 256
                       for y in range(h) for x in range(w)]

    def group(cids):
        low_comps, diff_comps = [], []
        for cid in cids:
            plane = planes[cid]
            lw, lh = w // 2, h // 2
            low = [plane[(y * 2) * w + x * 2]
                   for y in range(lh) for x in range(lw)]
            up = upsample(low, lw, lh)
            diffs = [plane[y * w + x] - up[y * (lw * 2) + x]
                     for y in range(h) for x in range(w)]
            low_comps.append((cid, 0x11, low, lw, lh))
            diff_comps.append((cid, 0x11, diffs, w, h))
        return (lossless_frame(195, w // 2, h // 2, low_comps, 1)
                + segment(223, bytes([0x11]))
                + lossless_frame(199, w, h, diff_comps, 0))

    dhp = segment(222, bytes([8]) + h.to_bytes(2, "big")
                  + w.to_bytes(2, "big")
                  + bytes([3, 1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0]))
    zero = [(2, 0x11, [0] * (w * h), w, h)]
    data = (b"\xff\xd8" + dhp + DHT5 + group([1]) + group([2, 3])
            + lossless_frame(199, w, h, zero, 0)
            + b"\xff\xd9")
    expected = planes[1] + planes[2] + planes[3]
    return data, expected, (w, h, 3, [w, w, w])


def python_hier_repeat():
    """A non-differential frame repeating a component."""
    w, h = 4, 4
    plane = [100] * (w * h)
    dhp = segment(222, bytes([8]) + h.to_bytes(2, "big")
                  + w.to_bytes(2, "big") + bytes([1, 1, 0x11, 0]))
    frame = lossless_frame(195, w, h, [(1, 0x11, plane, w, h)], 1)
    return b"\xff\xd8" + dhp + DHT5 + frame + frame + b"\xff\xd9"


# ---------- JPEG checks ----------

JPEG_BODY = r'''
fn expect(name: &String, ok: Bool) -> Unit {
    if ok { println("ok " + name); } else { println("BAD " + name); }
}
fn max_mean_diff(img: &MediaJpegImage, samples: &List<Int>) -> (Int, Int) {
    var maxd = 0;
    var sum = 0;
    var i = 0;
    while i < samples.len() {
        var d = img.plane_samples[i] - samples[i];
        if d < 0 { d = 0 - d; }
        if d > maxd { maxd = d; }
        sum = sum + d;
        i = i + 1;
    }
    return (maxd, sum / samples.len());
}
fn main() -> Int {
    var samples: List<Int> = [];
    var y = 0;
    while y < 29 {
        var x = 0;
        while x < 37 {
            samples.push(40 + x * 3 + y * 2);
            x = x + 1;
        }
        y = y + 1;
    }
    // SOF11 DAC encoder, two bound pairs, exact.
    var bounds: List<Int> = [2, 5, 0, 3, 1, 1];
    var bi = 0;
    while bi < bounds.len() {
        let data = media_jpeg_encode_lossless_arith_planes_dac(
            37, 29, 1, 8, 4, 0, 0, &samples, bounds[bi], bounds[bi + 1]);
        match media_jpeg_decode_result(&data) {
            Ok(img) => {
                var bad = 0;
                var i = 0;
                while i < samples.len() {
                    if img.plane_samples[i] != samples[i] { bad = bad + 1; }
                    i = i + 1;
                }
                expect(&("sof11 dac exact " + to_string(bounds[bi])
                    + " " + to_string(bounds[bi + 1])), bad == 0);
                if bi == 0 {
                    write_file(&"dac.jpg", &data);
                }
            },
            Err(e) => { expect(&"sof11 dac exact", false); },
        };
        bi = bi + 2;
    }
    expect(&"sof11 dac invalid bounds refused",
        media_jpeg_encode_lossless_arith_planes_dac(
            37, 29, 1, 8, 4, 0, 0, &samples, 5, 2).len() == 0);
    // Hierarchical DCT, Huffman and arithmetic, gray.
    var arith = false;
    var round = 0;
    while round < 2 {
        let data = media_jpeg_encode_hierarchical_dct_planes(
            37, 29, 1, 8, arith, 90, &samples);
        match media_jpeg_decode_result(&data) {
            Ok(img) => {
                let (maxd, mean) = max_mean_diff(&img, &samples);
                expect(&("hier dct gray arith=" + to_string(arith)),
                    img.width == 37 && img.height == 29
                    && maxd <= 6 && mean <= 2);
                if arith {
                    write_file(&"hier_dct_arith.jpg", &data);
                } else {
                    write_file(&"hier_dct_huff.jpg", &data);
                }
            },
            Err(e) => { expect(&"hier dct gray", false); },
        };
        arith = true;
        round = round + 1;
    }
    // Hierarchical DCT colour planes (YCbCr ids 1,2,3).
    var colour: List<Int> = [];
    var c = 0;
    while c < 3 {
        y = 0;
        while y < 24 {
            var x = 0;
            while x < 32 {
                colour.push(60 + x * 2 + y + c * 30);
                x = x + 1;
            }
            y = y + 1;
        }
        c = c + 1;
    }
    let cdata = media_jpeg_encode_hierarchical_dct_planes(
        32, 24, 3, 8, false, 90, &colour);
    match media_jpeg_decode_result(&cdata) {
        Ok(img) => {
            let (maxd, mean) = max_mean_diff(&img, &colour);
            expect(&"hier dct colour",
                img.components == 3 && maxd <= 8 && mean <= 2);
            write_file(&"hier_dct_colour.jpg", &cdata);
        },
        Err(e) => { expect(&"hier dct colour", false); },
    };
    // 12-bit hierarchical DCT.
    var samples12: List<Int> = [];
    y = 0;
    while y < 18 {
        var x = 0;
        while x < 22 {
            samples12.push(400 + x * 40 + y * 25);
            x = x + 1;
        }
        y = y + 1;
    }
    let data12 = media_jpeg_encode_hierarchical_dct_planes(
        22, 18, 1, 12, true, 90, &samples12);
    match media_jpeg_decode_result(&data12) {
        Ok(img) => {
            let (maxd, mean) = max_mean_diff(&img, &samples12);
            expect(&"hier dct 12bit",
                img.precision == 12 && maxd <= 96 && mean <= 32);
        },
        Err(e) => { expect(&"hier dct 12bit", false); },
    };
    // Progressive arithmetic with restart intervals.
    var intervals: List<Int> = [1, 2, 5];
    var ii = 0;
    while ii < intervals.len() {
        let data = media_jpeg_encode_progressive_arithmetic_planes_restart(
            37, 29, 1, 8, 90, &samples, intervals[ii]);
        match media_jpeg_decode_result(&data) {
            Ok(img) => {
                let (maxd, mean) = max_mean_diff(&img, &samples);
                expect(&("sof10 restart " + to_string(intervals[ii])),
                    maxd <= 12 && mean <= 3);
                if intervals[ii] == 2 {
                    write_file(&"prog_restart.jpg", &data);
                    var row = "prog-row";
                    var i = 0;
                    while i < 37 {
                        row = row + " " + to_string(img.plane_samples[i]);
                        i = i + 1;
                    }
                    println(row);
                }
            },
            Err(e) => { expect(&"sof10 restart", false); },
        };
        ii = ii + 1;
    }
    // Restart 0 equals the plain progressive encoder.
    let plain = media_jpeg_encode_progressive_arithmetic_planes(
        37, 29, 1, 8, 90, &samples);
    let zero = media_jpeg_encode_progressive_arithmetic_planes_restart(
        37, 29, 1, 8, 90, &samples, 0);
    expect(&"sof10 restart0 identical", plain == zero);
    return 0;
}
'''


def decode_file_check(td, name, blob, expected, shape):
    path = Path(td) / (name.replace(" ", "_") + ".jpg")
    path.write_bytes(blob)
    body = r'''
fn main() -> Int {
    var data = "";
    match read_file(&"PATH") {
        Ok(bytes) => { data = bytes; },
        Err(e) => { println("error read"); return 1; },
    };
    match media_jpeg_decode_result(&data) {
        Ok(img) => {
            println("shape " + to_string(img.width) + " "
                + to_string(img.height) + " "
                + to_string(img.components));
            var widths = "widths";
            var c = 0;
            while c < img.components {
                widths = widths + " " + to_string(img.plane_widths[c]);
                c = c + 1;
            }
            println(widths);
            var line = "plane";
            var i = 0;
            while i < img.plane_samples.len() {
                line = line + " " + to_string(img.plane_samples[i]);
                i = i + 1;
            }
            println(line);
        },
        Err(e) => { println("error " + e); },
    };
    return 0;
}
'''.replace("PATH", str(path))
    r = probe(td, name.replace(" ", "_"), body)
    out = r.stdout or ""
    plane = None
    shape_seen = None
    widths_seen = None
    for line in out.splitlines():
        if line.startswith("plane "):
            plane = [int(v) for v in line.split()[1:]]
        elif line.startswith("shape "):
            shape_seen = tuple(int(v) for v in line.split()[1:])
        elif line.startswith("widths "):
            widths_seen = [int(v) for v in line.split()[1:]]
    check(f"yev decodes {name}",
          plane == expected and shape_seen == shape[:3]
          and widths_seen == shape[3],
          f"shape={shape_seen} widths={widths_seen} "
          f"plane_match={plane == expected} out={out[:200]}")


def jpeg_checks(td):
    r = probe(td, "jpeg11", JPEG_BODY)
    out = r.stdout or ""
    for line in out.splitlines():
        if line.startswith("ok "):
            check("yev " + line[3:], True)
        elif line.startswith("BAD "):
            check("yev " + line[4:], False, out[-500:])
    if r.returncode != 0:
        check("jpeg probe ran", False, (r.stderr or out)[-500:])
        return
    # Marker analysis of the hierarchical DCT files.
    for fname, sof_base, sof_diff in (
            ("hier_dct_huff.jpg", 192, 197),
            ("hier_dct_arith.jpg", 201, 205),
            ("hier_dct_colour.jpg", 192, 197)):
        data = (Path(td) / fname).read_bytes()
        seq = [m for m, _p in markers(data)]
        check(f"{fname} marker order DHP/base/EXP/diff",
              seq[0] == 0xD8 and 222 in seq and sof_base in seq
              and 223 in seq and sof_diff in seq
              and seq.index(222) < seq.index(sof_base)
              < seq.index(223) < seq.index(sof_diff)
              and seq[-1] == 0xD9,
              str(seq))
    # DAC segment carries L=2, U=5; Python QM model with
    # those bounds decodes the YEV SOF11 file exactly.
    data = (Path(td) / "dac.jpg").read_bytes()
    dac = [p for m, p in markers(data) if m == 204]
    check("sof11 DAC segment L=2 U=5",
          dac == [bytes([0, 2 | 5 << 4])], str(dac))
    samples = [40 + x * 3 + y * 2
               for y in range(29) for x in range(37)]
    sos_at = data.index(b"\xff\xda")
    seg_len = int.from_bytes(data[sos_at + 2:sos_at + 4], "big")
    dec = closure10.QmDecoder(data, sos_at + 2 + seg_len)
    diffs = [0] * (37 * 29)
    decoded = [0] * (37 * 29)
    for y in range(29):
        for x in range(37):
            da = diffs[y * 37 + x - 1] if x else 0
            db = diffs[(y - 1) * 37 + x] if y else 0
            diff = closure10.qm_decode_diff(dec, da, db, 2, 5)
            diffs[y * 37 + x] = diff
            if x == 0 and y == 0:
                px = 128
            elif y == 0:
                px = decoded[y * 37 + x - 1]
            elif x == 0:
                px = decoded[(y - 1) * 37 + x]
            else:
                px = closure10.predict(
                    4, decoded[y * 37 + x - 1],
                    decoded[(y - 1) * 37 + x],
                    decoded[(y - 1) * 37 + x - 1])
            decoded[y * 37 + x] = (px + diff) & 255
    check("python QM model (DAC bounds) decodes yev sof11",
          decoded == samples)
    # Progressive restart: DRI present, RST markers in
    # entropy, Pillow/libjpeg decodes and agrees.
    data = (Path(td) / "prog_restart.jpg").read_bytes()
    dri = [p for m, p in markers(data) if m == 221]
    check("sof10 DRI segment = 2",
          dri == [(2).to_bytes(2, "big")], str(dri))
    rst_count = sum(1 for i in range(len(data) - 1)
                    if data[i] == 0xFF and 0xD0 <= data[i + 1] <= 0xD7)
    check("sof10 RST markers present", rst_count >= 10,
          str(rst_count))
    try:
        from PIL import Image
        im = Image.open(Path(td) / "prog_restart.jpg")
        im.load()
        row = list(im.getdata())[:37]
        yev_row = None
        for line in out.splitlines():
            if line.startswith("prog-row"):
                yev_row = [int(v) for v in line.split()[1:]]
        check("pillow decodes sof10+restart, agrees with yev",
              im.size == (37, 29) and yev_row is not None
              and max(abs(a - b) for a, b in zip(row, yev_row)) <= 2,
              f"{row} vs {yev_row}")
        # Named limit, observed: libjpeg has no
        # hierarchical decoder.
        try:
            him = Image.open(Path(td) / "hier_dct_huff.jpg")
            him.load()
            hier_pillow = f"decoded {him.size}"
        except Exception as e:  # noqa: BLE001
            hier_pillow = f"refused: {e}"
        print(f"note pillow hierarchical: {hier_pillow}")
    except Exception as e:  # noqa: BLE001
        check("pillow decodes sof10+restart, agrees with yev",
              False, str(e))
    # Python-constructed hierarchical files.
    data, expected, shape = python_hier_subsampled()
    decode_file_check(td, "python hier subsampled", data,
                      expected, shape)
    data, expected, shape = python_hier_per_component()
    decode_file_check(td, "python hier per-component", data,
                      expected, shape)
    # Repeated non-differential component is refused.
    path = Path(td) / "hier_repeat.jpg"
    path.write_bytes(python_hier_repeat())
    body = r'''
fn main() -> Int {
    var data = "";
    match read_file(&"PATH") {
        Ok(bytes) => { data = bytes; },
        Err(e) => { println("error read"); return 1; },
    };
    match media_jpeg_decode_result(&data) {
        Ok(img) => { println("decoded"); },
        Err(e) => { println("error " + e); },
    };
    return 0;
}
'''.replace("PATH", str(path))
    r = probe(td, "hier_repeat", body)
    check("hier repeat component refused by name",
          "repeats a component" in (r.stdout or ""),
          (r.stdout or "")[:200])


# ---------- LSP checks ----------

LSP_SRC = """struct Point {
    x: Int
}
struct Box<T> {
    value: T
}
struct A {
    x: Int
}
struct B {
    x: Int
}
fn identity<T>(v: T) -> T {
    return v;
}
fn wrap<T>(v: T) -> List<T> {
    return [v];
}
fn main() -> Int {
    let p = Point { x: 1 };
    let b = Box { value: p };
    let q = b.value;
    let r = identity(p);
    let xs = wrap(p);
    let a = A { x: 1 };
    let bb = B { x: 2 };
    return q.x + r.x + xs[0].x + b.value.x + a.x + a.x + bb.x;
}
fn test_main() -> Int {
    return main();
}
"""


def lsp_checks():
    uri = "file:///tmp/closure11-lsp/main.yev"
    client = closure10.LspClient()
    try:
        init = client.request("initialize", {
            "processId": None, "rootUri": "file:///tmp/closure11-lsp",
            "capabilities": {}})
        caps = init["result"]["capabilities"]
        triggers = caps["documentOnTypeFormattingProvider"][
            "moreTriggerCharacter"]
        check("lsp onType triggers include {", "{" in triggers,
              str(triggers))
        client.send("initialized", {}, request=False)
        client.send("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": 1,
            "text": LSP_SRC}}, request=False)
        lines = LSP_SRC.splitlines()

        def hover(needle, offset=0):
            for i, line in enumerate(lines):
                at = line.find(needle)
                if at >= 0:
                    resp = client.request("textDocument/hover", {
                        "textDocument": {"uri": uri},
                        "position": {"line": i,
                                     "character": at + offset}})
                    return json.dumps(resp.get("result") or {})
            raise AssertionError(needle)

        check("lsp hover b.value substituted Point",
              "value: Point" in hover("b.value", offset=2),
              hover("b.value", offset=2)[:200])
        check("lsp hover q.x (generic field chain)",
              "x" in hover("q.x", offset=2), hover("q.x", offset=2)[:200])
        check("lsp hover r.x (generic call inferred)",
              "x" in hover("r.x", offset=2), hover("r.x", offset=2)[:200])
        check("lsp hover xs[0].x (List<T> return)",
              "x" in hover("xs[0].x", offset=len("xs[0].")),
              hover("xs[0].x", offset=len("xs[0]."))[:200])
        check("lsp hover b.value.x (direct chain)",
              "x" in hover("b.value.x", offset=len("b.value.")),
              hover("b.value.x", offset=len("b.value."))[:200])
        # Definition of b.value.x lands on Point.x.
        for i, line in enumerate(lines):
            at = line.find("b.value.x")
            if at >= 0:
                resp = client.request("textDocument/definition", {
                    "textDocument": {"uri": uri},
                    "position": {"line": i,
                                 "character": at + len("b.value.")}})
                result = resp.get("result") or {}
                point_x_line = next(
                    j for j, l in enumerate(lines)
                    if l.strip() == "x: Int")
                check("lsp definition b.value.x -> Point.x",
                      result.get("range", {}).get("start", {})
                      .get("line") == point_x_line,
                      json.dumps(resp)[:300])
                break
        # Member completion on b. shows substituted detail.
        completion_src = LSP_SRC.replace(
            "return q.x", "b.\n    return q.x")
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2},
            "contentChanges": [{"text": completion_src}]},
            request=False)
        comp_lines = completion_src.splitlines()
        comp_line = next(i for i, l in enumerate(comp_lines)
                         if l.strip() == "b.")
        resp = client.request("textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": comp_line, "character": 6}})
        items = resp.get("result") or []
        if isinstance(items, dict):
            items = items.get("items") or []
        details = {item.get("label"): item.get("detail")
                   for item in items}
        check("lsp completion b. value: Point",
              details.get("value") == "value: Point",
              json.dumps(details)[:300])
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 3},
            "contentChanges": [{"text": LSP_SRC}]}, request=False)
        # Code lens: A.x and B.x attributed separately.
        resp = client.request("textDocument/codeLens",
                              {"textDocument": {"uri": uri}})
        lenses = resp.get("result") or []
        by_line = {}
        for lens in lenses:
            by_line.setdefault(
                lens["range"]["start"]["line"], []).append(
                    lens["command"]["title"])
        a_x_line = next(i for i, l in enumerate(lines)
                        if i > 5 and l.strip() == "x: Int"
                        and "struct A" in lines[i - 1])
        b_x_line = next(i for i, l in enumerate(lines)
                        if i > 5 and l.strip() == "x: Int"
                        and "struct B" in lines[i - 1])
        # A.x: literal + a.x + a.x = 3; B.x: literal + bb.x = 2.
        check("lsp codeLens A.x attributed 3",
              "3 references" in by_line.get(a_x_line, []),
              json.dumps(by_line))
        check("lsp codeLens B.x attributed 2",
              "2 references" in by_line.get(b_x_line, []),
              json.dumps(by_line))
        commands = [lens["command"]["command"] for lens in lenses]
        check("lsp codeLens run/test still present",
              "yev.run" in commands and "yev.runTest" in commands,
              json.dumps(commands))
        # On-type indent in an unclosed block.
        messy = "fn main() -> Int {\nreturn 0;\n"
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 4},
            "contentChanges": [{"text": messy}]}, request=False)
        resp = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 1, "character": 0},
            "ch": "\n", "options": {"tabSize": 4,
                                     "insertSpaces": True}})
        edits = resp.get("result") or []
        check("lsp onType newline indents unclosed block",
              len(edits) == 1 and edits[0]["newText"] == "    "
              and edits[0]["range"]["start"]["line"] == 1,
              json.dumps(edits)[:300])
        messy2 = "fn main() -> Int {\n    return 0;\n        }\n"
        client.send("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 5},
            "contentChanges": [{"text": messy2}]}, request=False)
        resp = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 2, "character": 9},
            "ch": "}", "options": {"tabSize": 4,
                                    "insertSpaces": True}})
        edits = resp.get("result") or []
        # Parseable code: local reformat must dedent line 2.
        check("lsp onType } dedents",
              any(e["range"]["start"]["line"] == 2 for e in edits),
              json.dumps(edits)[:300])
        resp = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 0, "character": 0},
            "ch": "x", "options": {"tabSize": 4,
                                    "insertSpaces": True}})
        check("lsp onType non-structural is no-op",
              resp.get("result") == [], json.dumps(resp)[:200])
    finally:
        client.close()


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC}")
        return 1
    parent = None
    if not os.environ.get("TMPDIR"):
        parent = os.path.join(ROOT, "target", "check-tmp")
        os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        jpeg_checks(td)
        lsp_checks()
        out = Path(td) / "closure11_jpeg"
        r = run([str(YEVC), "build",
                 str(ROOT / "examples" / "closure11_jpeg.yev"),
                 "-o", str(out)])
        ran = run([str(out)], cwd=td) if r.returncode == 0 else r
        check("example closure11_jpeg runs",
              r.returncode == 0
              and "sof11-dac bytes" in ran.stdout
              and "mismatches 0" in ran.stdout
              and "hierarchical-dct bytes" in ran.stdout
              and "sof10-restart bytes" in ran.stdout,
              (r.stderr or "")[-300:] + (ran.stdout or "")[-300:])
    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
