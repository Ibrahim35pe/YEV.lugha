#!/usr/bin/env python3
"""Wave-3 engines completion check (vision/audio/ml).

1. Builds and runs tests/wave3_engines/engines3_test.yev
   (per-unit check counts, REF values).
2. Verifies the REF values against independent Python
   references: numpy for median/equalize/gamma/convolution/
   bilinear/percentile/FFT/PCA/naive-Bayes/k-means/log-loss.
3. External format verification both directions: Python writes
   24-bit PCM, 32-bit float and WAVE_FORMAT_EXTENSIBLE WAVs and
   PGM images that YEV must decode; YEV writes a WAV and a PGM
   that Python's wave module and Pillow must read back.
4. Builds and runs the outside-developer example
   examples/vision_audio_ml.yev.
5. All-std coexistence probe (every std module in one program).
"""
import math
import os
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def close(name, got, want, tol):
    if abs(got - want) > tol:
        print(f"REF MISMATCH {name}: yev={got} reference={want} "
              f"tol={tol}")
        sys.exit(1)
    print(f"ref {name}: OK ({got} vs {want})")


def exact(name, got, want):
    if got != want:
        print(f"REF MISMATCH {name}: yev={got} reference={want}")
        sys.exit(1)
    print(f"ref {name}: OK ({got})")


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = float(value)
    return refs


def vision_references(refs):
    img = np.array([[(x * 37 + y * 61) % 256 for x in range(8)]
                    for y in range(8)], dtype=np.int64)
    padded = np.pad(img, 1, mode="edge")
    median = np.zeros_like(img)
    for y in range(8):
        for x in range(8):
            median[y, x] = np.median(padded[y:y + 3, x:x + 3])
    exact("vision_median_sum", refs["vision_median_sum"],
          int(median.sum()))

    hist = np.bincount(img.ravel(), minlength=256)
    cdf = np.cumsum(hist)
    cdf_min = cdf[hist > 0][0]
    n = img.size
    lut = np.zeros(256, dtype=np.int64)
    for v in range(256):
        if cdf[v] > cdf_min:
            lut[v] = int(round((cdf[v] - cdf_min) * 255
                               / (n - cdf_min)))
    exact("vision_equalize_sum", refs["vision_equalize_sum"],
          int(lut[img].sum()))

    gamma_lut = np.clip(np.round(
        255 * (np.arange(256) / 255) ** 0.5), 0, 255).astype(int)
    exact("vision_gamma_sum", refs["vision_gamma_sum"],
          int(gamma_lut[img].sum()))

    kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
    conv = np.zeros_like(img)
    for y in range(8):
        for x in range(8):
            conv[y, x] = int(np.sum(
                kernel * padded[y:y + 3, x:x + 3]))
    exact("vision_sharpen_sum", refs["vision_sharpen_sum"],
          int(np.clip(conv, 0, 255).sum()))

    # Bilinear, pixel-centre alignment.
    src = img.astype(float)
    out = np.zeros((16, 16))
    for y in range(16):
        sy = (y + 0.5) * 8 / 16 - 0.5
        y0 = math.floor(sy)
        fy = sy - y0
        for x in range(16):
            sx = (x + 0.5) * 8 / 16 - 0.5
            x0 = math.floor(sx)
            fx = sx - x0
            def px(xx, yy):
                return src[min(max(yy, 0), 7), min(max(xx, 0), 7)]
            top = px(x0, y0) + (px(x0 + 1, y0) - px(x0, y0)) * fx
            bot = px(x0, y0 + 1) + (px(x0 + 1, y0 + 1)
                                    - px(x0, y0 + 1)) * fx
            # YEV rounds half up (toInt(v + 0.5)), not banker's.
            out[y, x] = math.floor(top + (bot - top) * fy + 0.5)
    exact("vision_bilinear_sum", refs["vision_bilinear_sum"],
          int(out.sum()))

    rank = math.ceil(0.9 * 64)
    exact("vision_percentile90", refs["vision_percentile90"],
          int(np.sort(img.ravel())[rank - 1]))
    if not 10 <= refs["vision_canny_edge_pixels"] <= 48:
        print("REF MISMATCH canny edge pixels out of range")
        sys.exit(1)
    print("ref vision_canny_edge_pixels: OK "
          f"({refs['vision_canny_edge_pixels']})")


def audio_references(refs):
    sr = 8000
    t = np.arange(2000) / sr
    sine = 0.8 * np.sin(2 * np.pi * 440 * t)
    # Goertzel = single-bin DFT magnitude, 2|X|/N.
    for freq, key in [(440, "audio_goertzel440"),
                      (880, "audio_goertzel880_on440")]:
        x = np.sum(sine * np.exp(-2j * np.pi * freq * t))
        close(key, refs[key], 2 * abs(x) / len(sine), 0.01)
    close("audio_pitch440", refs["audio_pitch440"], 440.0, 6.0)
    close("audio_centroid440", refs["audio_centroid440"], 440.0,
          25.0)
    windowed = np.zeros(1024)
    windowed[:1024] = sine[:1024] * np.hanning(1024)
    mags = np.abs(np.fft.rfft(windowed))[:512] * 4 / 1024
    exact("audio_fft_peak_bin", refs["audio_fft_peak_bin"],
          int(np.argmax(mags)))
    close("audio_fft_peak_mag", refs["audio_fft_peak_mag"],
          float(mags.max()), 0.05)


def ml_references(refs):
    x = np.array([
        [1.0, 2.0], [5.0, 6.0], [1.2, 2.1], [5.2, 5.9],
        [0.9, 1.8], [4.8, 6.2], [1.1, 1.9], [5.1, 6.1],
        [1.3, 2.2], [4.9, 5.8], [0.8, 2.0], [5.3, 6.0]])
    y = np.array([0, 1] * 6)
    # Root split: feature 0 midpoint between class ranges.
    exact("ml_tree_nodes", refs["ml_tree_nodes"], 3)
    exact("ml_tree_root_feature", refs["ml_tree_root_feature"], 0)
    close("ml_tree_root_threshold",
          refs["ml_tree_root_threshold"],
          (x[y == 0, 0].max() + x[y == 1, 0].min()) / 2, 1e-6)

    points = np.array([[0.0, 0.0], [0.2, 0.1], [0.1, 0.3],
                       [10.0, 10.0], [10.2, 9.9], [9.8, 10.1]])
    inertia = 0.0
    for group in (points[:3], points[3:]):
        inertia += float(((group - group.mean(axis=0)) ** 2).sum())
    close("ml_kmeans_inertia", refs["ml_kmeans_inertia"], inertia,
          1e-4)

    # Gaussian naive Bayes log scores at [1, 2].
    probe = np.array([1.0, 2.0])
    for cls, key in [(0, "ml_nb_score0"), (1, "ml_nb_score1")]:
        rows = x[y == cls]
        mean = rows.mean(axis=0)
        var = np.maximum(rows.var(axis=0), 1e-9)
        score = math.log(len(rows) / len(x)) + float(np.sum(
            -0.5 * np.log(2 * np.pi * var)
            - (probe - mean) ** 2 / (2 * var)))
        close(key, refs[key], score, 0.01)

    cov = np.cov(x.T, bias=True)
    eig = np.sort(np.linalg.eigvalsh(cov))[::-1]
    close("ml_pca2_ratio0", refs["ml_pca2_ratio0"],
          float(eig[0] / eig.sum()), 1e-4)
    close("ml_pca_ratio0", refs["ml_pca_ratio0"], 1.0, 1e-6)

    probs = [0.9, 0.2, 0.7]
    labels = [1, 0, 1]
    loss = -sum(math.log(p) if lab else math.log(1 - p)
                for p, lab in zip(probs, labels)) / 3
    close("ml_log_loss", refs["ml_log_loss"], loss, 1e-4)


def write_wav(path, fmt, bits, channels, rate, frames_bytes,
              extensible=False):
    block = channels * bits // 8
    if extensible:
        fmt_chunk = struct.pack(
            "<HHIIHHH", 65534, channels, rate, rate * block,
            block, bits, 22)
        fmt_chunk += struct.pack("<HI", bits, 3)
        fmt_chunk += struct.pack("<H", fmt)
        fmt_chunk += bytes.fromhex("000000001000800000aa00389b71")
    else:
        fmt_chunk = struct.pack("<HHIIHH", fmt, channels, rate,
                                rate * block, block, bits)
    data = frames_bytes
    riff_size = 4 + (8 + len(fmt_chunk)) + (8 + len(data))
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", riff_size) + b"WAVE")
        f.write(b"fmt " + struct.pack("<I", len(fmt_chunk)))
        f.write(fmt_chunk)
        f.write(b"data" + struct.pack("<I", len(data)))
        f.write(data)


def external_formats(td):
    # Python -> YEV: 24-bit PCM, float32, extensible WAV, PGM.
    samples24 = [0, 4194304, -4194304, 8388607, -8388608]
    raw24 = b"".join(struct.pack("<i", s)[:3] for s in samples24)
    write_wav(td / "in24.wav", 1, 24, 1, 8000, raw24)
    floats = [0.0, 0.5, -0.5, 1.0, -1.0, 2.0]
    write_wav(td / "infloat.wav", 3, 32, 1, 8000,
              struct.pack("<6f", *floats))
    write_wav(td / "inext.wav", 1, 16, 1, 8000,
              struct.pack("<3h", 1000, -2000, 3000),
              extensible=True)
    Image.fromarray(np.array([[0, 128], [255, 64]],
                             dtype=np.uint8)).save(td / "in.pgm")

    rel = os.path.relpath(ROOT / "std", td)
    prog = td / "decode_probe.yev"
    prog.write_text(f'''
import "{rel}/audio.yev";
import "{rel}/vision.yev";
fn show_wav(path: &String) -> Unit {{
    match audio_wav_load(path) {{
        Some(buf) => {{
            print("wav ");
            print(buf.sample_rate);
            print(" ");
            print(buf.channels);
            var i = 0;
            while i < buf.samples.len() {{
                print(" ");
                print(buf.samples[i]);
                i = i + 1;
            }}
            println("");
        }},
        None => {{ println("wav NONE"); }}
    }};
}}
fn main() -> Int {{
    show_wav(&"{td}/in24.wav");
    show_wav(&"{td}/infloat.wav");
    show_wav(&"{td}/inext.wav");
    match vision_load_pgm(&"{td}/in.pgm") {{
        Some(img) => {{
            print("pgm ");
            print(img.width);
            print(" ");
            print(img.height);
            var i = 0;
            while i < img.pixels.len() {{
                print(" ");
                print(img.pixels[i]);
                i = i + 1;
            }}
            println("");
        }},
        None => {{ println("pgm NONE"); }}
    }};
    let tone = audio_tone(440.0, 100, 8000, 500, AUDIO_WAVE_SINE);
    println(audio_wav_save(&"{td}/out.wav", &tone));
    let img = vision_from_rows(&[[0, 128], [255, 64]]);
    println(vision_save_pgm(&"{td}/out.pgm", &img));
    return 0;
}}
''')
    exe = td / "decode_probe"
    run([str(YEVC), "build", str(prog), "-o", str(exe)])
    out = run([str(exe)])
    lines = out.splitlines()
    # 24-bit scaled >>8 (arithmetic): 4194304>>8=16384,
    # 8388607>>8=32767, -8388608>>8=-32768.
    exact("wav24 decode", lines[0],
          "wav 8000 1 0 16384 -16384 32767 -32768")
    # Float clamped to [-1,1] * 32767 truncated.
    exact("wavfloat decode", lines[1],
          "wav 8000 1 0 16383 -16383 32767 -32767 32767")
    exact("wavext decode", lines[2], "wav 8000 1 1000 -2000 3000")
    exact("pgm decode", lines[3], "pgm 2 2 0 128 255 64")
    exact("wav save ok", lines[4], "true")
    exact("pgm save ok", lines[5], "true")

    # YEV -> Python: wave module + Pillow read the files back.
    with wave.open(str(td / "out.wav")) as w:
        exact("wav out channels", w.getnchannels(), 1)
        exact("wav out rate", w.getframerate(), 8000)
        exact("wav out width", w.getsampwidth(), 2)
        exact("wav out frames", w.getnframes(), 800)
        frames = np.frombuffer(w.readframes(800), dtype="<i2")
    if not 15000 < int(np.abs(frames).max()) <= 16384:
        print("REF MISMATCH wav out peak", int(np.abs(frames).max()))
        sys.exit(1)
    print("ref wav out peak: OK")
    with Image.open(td / "out.pgm") as im:
        exact("pgm out size", im.size, (2, 2))
        exact("pgm out pixels", list(im.getdata()),
              [0, 128, 255, 64])


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td_str:
        td = Path(td_str)
        src = ROOT / "tests" / "wave3_engines" / "engines3_test.yev"
        exe = td / "engines3_test"
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        out = run([str(exe)])
        print(out)
        if "ALL CHECKS PASSED" not in out:
            print("engines3_test did not pass")
            sys.exit(1)
        refs = parse_refs(out)
        vision_references(refs)
        audio_references(refs)
        ml_references(refs)
        external_formats(td)

        # Outside-developer example.
        example = ROOT / "examples" / "vision_audio_ml.yev"
        exe2 = td / "vision_audio_ml"
        run([str(YEVC), "build", str(example), "-o", str(exe2)])
        out2 = run([str(exe2)])
        print(out2)
        for needle in ("vision: square outline edge pixels =",
                       "audio: first note pitch Hz =",
                       "ml: tree cross-validation per-mille = 1000",
                       "ml: restored tree predicts class 1"):
            if needle not in out2:
                print(f"example missing: {needle}")
                sys.exit(1)
        print("example: OK")

        # All-std coexistence.
        mods = sorted(p.name for p in (ROOT / "std").glob("*.yev"))
        probe = ROOT / ".all_std_probe.yev"
        lines = [f'import "std/{m}";' for m in mods]
        lines.append('fn main() -> Int { println("all std ok");'
                     ' return 0; }')
        probe.write_text("\n".join(lines) + "\n")
        exe3 = td / "all_std"
        try:
            run([str(YEVC), "build", str(probe), "-o", str(exe3)],
                cwd=ROOT)
        finally:
            probe.unlink(missing_ok=True)
        out3 = run([str(exe3)])
        assert "all std ok" in out3, out3
        print(f"all_std coexistence: OK ({len(mods)} modules)")
    print("CHECK ENGINES3 PASSED")


if __name__ == "__main__":
    main()
