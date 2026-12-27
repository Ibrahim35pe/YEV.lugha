#!/usr/bin/env python3
"""Closure batch 10, track C, stage 3 checks.

Vision SIFT/descriptors/FFT matching, audio FLAC codec
plus MP3/AAC decision layer, ML general autograd plus
ONNX import subset. References independent of the
implementation: known scene geometry (translation /
1.5x scale / 90-degree rotation), brute-force NCC,
ffmpeg as the reference FLAC encoder/decoder in both
directions and as MP3/AAC/MP2 encoder, analytic and
finite-difference gradients, and NumPy evaluation of
hand-encoded ONNX protobuf models.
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

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def run(exe, *args):
    result = subprocess.run(
        [str(exe), *args], capture_output=True, text=True,
        timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"run {exe} {args} failed:\n"
            f"{result.stdout}{result.stderr}")
    return result.stdout


def parse_kv(text):
    out = {}
    for line in text.strip().splitlines():
        parts = line.split()
        if parts:
            out[parts[0]] = parts[1:]
    return out


PROBE_BODY = r'''
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn scene(ox: Int, oy: Int, num: Int, den: Int,
         size: Int) -> VisionImage {
    var img = vision_new(size, size, 30);
    var blobs: List<List<Int>> = [
        [20, 22, 6, 220], [58, 18, 4, 180],
        [36, 55, 8, 240], [72, 62, 5, 200],
        [18, 78, 4, 160]];
    var b = 0;
    while b < blobs.len() {
        let cx = ox + blobs[b][0] * num / den;
        let cy = oy + blobs[b][1] * num / den;
        let r = blobs[b][2] * num / den;
        var y = cy - r - 2;
        while y <= cy + r + 2 {
            var x = cx - r - 2;
            while x <= cx + r + 2 {
                let d2 = (x - cx) * (x - cx)
                    + (y - cy) * (y - cy);
                if d2 <= r * r && x >= 0 && y >= 0
                    && x < size && y < size {
                    img.pixels[y * size + x] = blobs[b][3];
                }
                x = x + 1;
            }
            y = y + 1;
        }
        b = b + 1;
    }
    return img;
}

fn print_matches(tag: &String, ka: &List<VisionKeypoint>,
                 kb: &List<VisionKeypoint>) -> Unit {
    let m = vision_match_keypoints(ka, kb, 750, true);
    print(tag);
    print(" count ");
    println(m.len());
    var i = 0;
    while i < m.len() {
        print(tag);
        print(" match ");
        print(ka[m[i].query].x);
        print(" ");
        print(ka[m[i].query].y);
        print(" ");
        print(kb[m[i].train].x);
        print(" ");
        print(kb[m[i].train].y);
        print(" ");
        print(m[i].distance_milli);
        print(" ");
        println(m[i].ratio_milli);
        i = i + 1;
    }
}

fn vision_mode() -> Int {
    let a = scene(0, 0, 1, 1, 96);
    let translated = scene(7, 0 - 5, 1, 1, 96);
    let ka = vision_sift_keypoints(&a, 100);
    print("kp_a ");
    println(ka.len());
    if ka.len() > 0 {
        print("descriptor_len ");
        println(ka[0].descriptor.len());
        var norm = 0.0;
        var i = 0;
        while i < ka[0].descriptor.len() {
            norm = norm + ka[0].descriptor[i]
                * ka[0].descriptor[i];
            i = i + 1;
        }
        print("descriptor_norm_micro ");
        println(micro(vision_sqrt_float(norm)));
    }
    print_matches(&"translate", &ka,
        &vision_sift_keypoints(&translated, 100));
    let scaled = scene(4, 2, 3, 2, 144);
    print_matches(&"scale", &ka,
        &vision_sift_keypoints(&scaled, 100));
    let rotated = vision_rotate90(&a);
    print_matches(&"rotate", &ka,
        &vision_sift_keypoints(&rotated, 100));
    // FFT template matching on a deterministic texture,
    // template brightness-shifted (NCC invariance).
    var img = vision_new(64, 48, 0);
    var state = 12345;
    var i = 0;
    while i < 64 * 48 {
        state = (state * 1103515245 + 12345) % 2147483648;
        img.pixels[i] = (state >> 16) % 180 + 20;
        i = i + 1;
    }
    var tmpl = vision_crop(&img, 37, 29, 13, 11);
    i = 0;
    while i < tmpl.pixels.len() {
        tmpl.pixels[i] = tmpl.pixels[i] / 2 + 60;
        i = i + 1;
    }
    let fm = vision_template_match_fft(&img, &tmpl);
    let nm = vision_template_match_ncc(&img, &tmpl);
    print("fft_match ");
    print(fm.x); print(" "); print(fm.y);
    print(" "); println(fm.score_milli);
    print("ncc_match ");
    print(nm.x); print(" "); print(nm.y);
    print(" "); println(nm.score_milli);
    // Phase correlation, cyclic shift dx=9, dy=-6.
    let base = vision_crop(&a, 0, 0, 64, 64);
    var shifted = vision_new(64, 64, 0);
    var y = 0;
    while y < 64 {
        var x = 0;
        while x < 64 {
            let sx = ((x - 9) % 64 + 64) % 64;
            let sy = ((y + 6) % 64 + 64) % 64;
            shifted.pixels[y * 64 + x]
                = base.pixels[sy * 64 + sx];
            x = x + 1;
        }
        y = y + 1;
    }
    let sh = vision_phase_correlation(&base, &shifted);
    print("phase ");
    print(sh.dx); print(" "); print(sh.dy);
    print(" "); println(sh.score_milli);
    return 0;
}

fn read_or_empty(path: &String) -> String {
    var result = "";
    match read_file(path) {
        Ok(data) => { result = data; },
        Err(e) => { result = ""; }
    };
    return result;
}

fn flac_enc_mode() -> Int {
    let data = read_or_empty(&arg(2));
    match audio_wav_decode(&data) {
        Some(buf) => {
            let flac = audio_flac_encode(&buf);
            let written = write_file(&arg(3), &flac);
            print("encoded ");
            print(flac.len());
            print(" ");
            print(audio_frames(&buf));
            print(" ");
            println(written);
        },
        None => { println("encoded -1 0 false"); }
    };
    return 0;
}

fn flac_dec_mode() -> Int {
    let data = read_or_empty(&arg(2));
    let info = audio_flac_info(&data);
    print("info ");
    print(info.ok); print(" ");
    print(info.sample_rate); print(" ");
    print(info.channels); print(" ");
    print(info.bits_per_sample); print(" ");
    println(info.total_samples);
    match audio_flac_decode(&data) {
        Some(buf) => {
            let written = write_file(
                &arg(3), &audio_wav_encode(&buf));
            print("decoded ");
            print(audio_frames(&buf));
            print(" ");
            print(buf.channels);
            print(" ");
            println(written);
        },
        None => { println("decoded -1 0 false"); }
    };
    return 0;
}

fn inspect_mode() -> Int {
    let data = read_or_empty(&arg(2));
    let d = audio_codec_decide(&data);
    print("decision ");
    print(d.format); print(" ");
    print(d.ok); print(" ");
    print(d.supported_decode); print(" ");
    print(d.sample_rate); print(" ");
    print(d.channels); print(" ");
    print(d.bitrate_kbps); print(" ");
    print(d.frames); print(" ");
    print(d.duration_ms); print(" ");
    println(d.reason);
    return 0;
}

fn ml_mode() -> Int {
    // f(x,y,z) with shared subexpressions.
    var tape = ml_tape_new();
    let x = ml_tape_var(&mut tape, 0.7);
    let y = ml_tape_var(&mut tape, 0.0 - 0.4);
    let z = ml_tape_var(&mut tape, 1.3);
    let t1 = ml_tape_mul(&mut tape,
        ml_tape_sin(&mut tape, x), ml_tape_exp(&mut tape, y));
    let t2 = ml_tape_mul(&mut tape,
        ml_tape_pow(&mut tape, x, 2.0), y);
    let t3 = ml_tape_log(&mut tape, z);
    let t4 = ml_tape_sigmoid(&mut tape,
        ml_tape_sub(&mut tape, x, y));
    let t5 = ml_tape_tanh(&mut tape, y);
    let t6 = ml_tape_sqrt(&mut tape,
        ml_tape_add(&mut tape, z, x));
    let t7 = ml_tape_relu(&mut tape,
        ml_tape_sub(&mut tape, x, ml_tape_const(&mut tape, 2.0)));
    let t8 = ml_tape_div(&mut tape,
        ml_tape_cos(&mut tape, y),
        ml_tape_add(&mut tape, z, ml_tape_const(&mut tape, 1.0)));
    var parts: List<Int> = [t1, t2, t4, t5, t6, t8];
    let partial = ml_tape_sum(&mut tape, &parts);
    let f = ml_tape_add(&mut tape,
        ml_tape_sub(&mut tape, partial, t3), t7);
    let ok = ml_tape_backward(&mut tape, f);
    print("autograd ");
    print(ok); print(" ");
    print(micro(ml_tape_value(&tape, f))); print(" ");
    print(micro(ml_tape_grad(&tape, x))); print(" ");
    print(micro(ml_tape_grad(&tape, y))); print(" ");
    println(micro(ml_tape_grad(&tape, z)));
    // Gradient descent through the tape: fit y = 2.5x - 1.
    var w = 0.0;
    var b = 0.0;
    var loss = 0.0;
    var iter = 0;
    while iter < 300 {
        var t = ml_tape_new();
        let wv = ml_tape_var(&mut t, w);
        let bv = ml_tape_var(&mut t, b);
        var pred: List<Int> = [];
        var target: List<Float> = [];
        var i = 0;
        while i < 8 {
            let xv = toFloat(i) / 2.0 - 1.5;
            let xv_node = ml_tape_const(&mut t, xv);
            pred.push(ml_tape_add(&mut t,
                ml_tape_mul(&mut t, wv, xv_node), bv));
            target.push(2.5 * xv - 1.0);
            i = i + 1;
        }
        let mse = ml_tape_mse(&mut t, &pred, &target);
        let done = ml_tape_backward(&mut t, mse);
        loss = ml_tape_value(&t, mse);
        w = w - 0.1 * ml_tape_grad(&t, wv);
        b = b - 0.1 * ml_tape_grad(&t, bv);
        iter = iter + 1;
    }
    print("fit ");
    print(micro(w)); print(" ");
    print(micro(b)); print(" ");
    println(micro(loss));
    return 0;
}

fn parse_ints(text: &String) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < text.len() {
        let c = text.byte_at(i);
        if c == 45 || (c >= 48 && c <= 57) {
            var sign = 1;
            if c == 45 {
                sign = 0 - 1;
                i = i + 1;
            }
            var value = 0;
            var any = false;
            while i < text.len() && text.byte_at(i) >= 48
                && text.byte_at(i) <= 57 {
                value = value * 10 + text.byte_at(i) - 48;
                any = true;
                i = i + 1;
            }
            if any {
                out.push(sign * value);
            }
        } else {
            i = i + 1;
        }
    }
    return out;
}

fn onnx_mode() -> Int {
    let bytes = read_or_empty(&arg(2));
    let spec = read_or_empty(&arg(3));
    // spec: rank dims... count micro-values...
    let ints = parse_ints(&spec);
    let model = ml_onnx_parse(&bytes);
    print("onnx_model ");
    print(model.ok); print(" ");
    print(model.error); print(" ");
    print(model.ir_version); print(" ");
    print(model.opset); print(" ");
    print(model.nodes.len()); print(" ");
    println(model.initializers.len());
    var shape: List<Int> = [];
    var data: List<Float> = [];
    var at = 1;
    var i = 0;
    while i < ints[0] {
        shape.push(ints[at]);
        at = at + 1;
        i = i + 1;
    }
    let count = ints[at];
    at = at + 1;
    i = 0;
    while i < count {
        data.push(toFloat(ints[at]) / 1000000.0);
        at = at + 1;
        i = i + 1;
    }
    let result = ml_onnx_run(&model, &"X", &shape, &data);
    print("onnx_result ");
    print(result.ok); print(" ");
    print(result.error); print(" ");
    if result.detail.len() == 0 {
        print("-");
    } else {
        print(result.detail);
    }
    print(" ");
    print(result.shape.len());
    i = 0;
    while i < result.shape.len() {
        print(" ");
        print(result.shape[i]);
        i = i + 1;
    }
    print(" ");
    print(result.data.len());
    i = 0;
    while i < result.data.len() {
        print(" ");
        print(micro(result.data[i]));
        i = i + 1;
    }
    println("");
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "vision" { return vision_mode(); }
    if mode == "flac_enc" { return flac_enc_mode(); }
    if mode == "flac_dec" { return flac_dec_mode(); }
    if mode == "inspect" { return inspect_mode(); }
    if mode == "ml" { return ml_mode(); }
    if mode == "onnx" { return onnx_mode(); }
    println("unknown mode");
    return 1;
}
'''


def check_vision(exe):
    out = run(exe, "vision")
    lines = [line.split() for line in out.strip().splitlines()]
    kv = {row[0]: row[1:] for row in lines if len(row) >= 2
          and row[1] != "match" and row[1] != "count"}
    check(int(kv["kp_a"][0]) >= 10, "vision: SIFT keypoints found",
          out)
    check(kv["descriptor_len"] == ["128"],
          "vision: descriptor is 128-d")
    check(abs(int(kv["descriptor_norm_micro"][0]) - 1000000) < 2000,
          "vision: descriptor L2-normalised",
          kv["descriptor_norm_micro"])
    matches = {}
    for row in lines:
        if len(row) == 8 and row[1] == "match":
            matches.setdefault(row[0], []).append(
                tuple(int(v) for v in row[2:]))
    counts = {row[0]: int(row[2]) for row in lines
              if len(row) == 3 and row[1] == "count"}
    # Translation: matched pairs must agree on (7, -5).
    good = [m for m in matches.get("translate", [])
            if abs(m[2] - m[0] - 7) <= 1
            and abs(m[3] - m[1] + 5) <= 1]
    check(counts.get("translate", 0) >= 5
          and len(good) >= 5,
          "vision: SIFT matches recover translation (7,-5)",
          f"counts={counts} good={len(good)}")
    # Scale 1.5x: pair distances between matched keypoints
    # scale by ~1.5 (scene offset (4,2) included).
    sm = matches.get("scale", [])
    ratios = []
    for i in range(len(sm)):
        for j in range(i + 1, len(sm)):
            da = math.hypot(sm[i][0] - sm[j][0],
                            sm[i][1] - sm[j][1])
            db = math.hypot(sm[i][2] - sm[j][2],
                            sm[i][3] - sm[j][3])
            if da > 15:
                ratios.append(db / da)
    ratios.sort()
    median = ratios[len(ratios) // 2] if ratios else 0
    check(len(sm) >= 4 and abs(median - 1.5) < 0.12,
          "vision: SIFT matches recover 1.5x scale",
          f"matches={len(sm)} median ratio={median}")
    # Rotation by 90 degrees (either direction formula).
    rm = matches.get("rotate", [])
    def rot_good(m):
        x, y, u, v = m[:4]
        return (abs(u - (95 - y)) <= 2 and abs(v - x) <= 2) or \
               (abs(u - y) <= 2 and abs(v - (95 - x)) <= 2)
    check(len([m for m in rm if rot_good(m)]) >= 4,
          "vision: SIFT matches survive 90-degree rotation",
          f"matches={rm}")
    check(kv["fft_match"][:2] == ["37", "29"]
          and int(kv["fft_match"][2]) > 990,
          "vision: FFT matching finds shifted-brightness "
          "template", str(kv.get("fft_match")))
    check(kv["fft_match"][:2] == kv["ncc_match"][:2]
          and abs(int(kv["fft_match"][2])
                  - int(kv["ncc_match"][2])) <= 2,
          "vision: FFT score agrees with brute-force NCC")
    check(kv["phase"][:2] == ["9", "-6"]
          and int(kv["phase"][2]) > 900,
          "vision: phase correlation recovers cyclic shift",
          str(kv.get("phase")))


def write_wav(path, samples, channels, rate, sampwidth=2):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sampwidth)
        w.setframerate(rate)
        if sampwidth == 2:
            w.writeframes(struct.pack(
                f"<{len(samples)}h", *samples))
        elif sampwidth == 3:
            frames = b"".join(
                int(s).to_bytes(3, "little", signed=True)
                for s in samples)
            w.writeframes(frames)


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        params = (w.getnchannels(), w.getframerate(),
                  w.getsampwidth(), w.getnframes())
        raw = w.readframes(w.getnframes())
    if params[2] == 2:
        samples = list(struct.unpack(
            f"<{len(raw) // 2}h", raw))
    elif params[2] == 3:
        samples = [int.from_bytes(raw[i:i + 3], "little",
                                  signed=True)
                   for i in range(0, len(raw), 3)]
    else:
        samples = list(raw)
    return params, samples


def ffmpeg(*args):
    result = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg {args}:\n{result.stderr}")


def check_audio(exe, tmp):
    rng = np.random.default_rng(7)
    t = np.arange(44100) / 44100
    left = (12000 * np.sin(2 * np.pi * 440 * t)
            + 3000 * np.sin(2 * np.pi * 1234 * t)).astype(int)
    right = (9000 * np.sin(2 * np.pi * 554 * t + 0.3)).astype(int)
    stereo = np.empty(88200, dtype=int)
    stereo[0::2] = left
    stereo[1::2] = right
    cases = {
        "stereo_sine": (stereo.tolist(), 2, 44100),
        "mono_noise": (rng.integers(-20000, 20000, 22050)
                       .tolist(), 1, 22050),
        "constant": ([5000] * 5000, 1, 8000),
        "silence": ([0] * 4097, 1, 16000),
        "tiny": ([100, -200, 300, -400, 500], 1, 8000),
    }
    for name, (samples, channels, rate) in cases.items():
        wav_path = tmp / f"{name}.wav"
        write_wav(wav_path, samples, channels, rate)
        # YEV encode -> ffmpeg decode must be exact.
        flac_path = tmp / f"{name}_yev.flac"
        out = parse_kv(run(exe, "flac_enc", str(wav_path),
                           str(flac_path)))
        check(int(out["encoded"][0]) > 0,
              f"audio: FLAC encode {name}", str(out))
        back_path = tmp / f"{name}_back.wav"
        ffmpeg("-i", str(flac_path), str(back_path))
        _, back = read_wav(back_path)
        check(back == samples,
              f"audio: ffmpeg decodes YEV FLAC exactly ({name})",
              f"len {len(back)} vs {len(samples)}")
        if len(samples) // channels < 16:
            # ffmpeg's encoder refuses block sizes below 16;
            # YEV encodes it and ffmpeg decodes it (above).
            continue
        # ffmpeg encode (max compression) -> YEV decode exact.
        ff_flac = tmp / f"{name}_ff.flac"
        ffmpeg("-i", str(wav_path), "-c:a", "flac",
               "-compression_level", "12", str(ff_flac))
        dec_path = tmp / f"{name}_dec.wav"
        out = parse_kv(run(exe, "flac_dec", str(ff_flac),
                           str(dec_path)))
        check(out["info"][0] == "true"
              and int(out["decoded"][0]) * channels
              == len(samples),
              f"audio: FLAC info/decode {name}", str(out))
        _, decoded = read_wav(dec_path)
        check(decoded == samples,
              f"audio: YEV decodes ffmpeg FLAC exactly ({name})")
    # Compression actually happens on tonal material.
    yev_size = (tmp / "stereo_sine_yev.flac").stat().st_size
    check(yev_size < 88200,
          "audio: FLAC compresses sine below raw PCM size",
          f"{yev_size} bytes vs 176400 raw")
    # 24-bit ffmpeg FLAC decodes scaled to 16-bit (>>8).
    deep = [int(3000000 * math.sin(i / 20)) for i in range(8000)]
    write_wav(tmp / "deep.wav", deep, 1, 48000, sampwidth=3)
    ffmpeg("-i", str(tmp / "deep.wav"), "-c:a", "flac",
           str(tmp / "deep.flac"))
    out = parse_kv(run(exe, "flac_dec", str(tmp / "deep.flac"),
                       str(tmp / "deep_dec.wav")))
    _, decoded = read_wav(tmp / "deep_dec.wav")
    check(out["info"][3] == "24"
          and decoded == [s >> 8 for s in deep],
          "audio: 24-bit FLAC decodes scaled to 16-bit",
          str(out))
    # Corruption fails closed.
    raw = bytearray((tmp / "stereo_sine_ff.flac").read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    (tmp / "corrupt.flac").write_bytes(raw)
    out = parse_kv(run(exe, "flac_dec", str(tmp / "corrupt.flac"),
                       str(tmp / "corrupt.wav")))
    check(out["decoded"][0] == "-1",
          "audio: corrupted FLAC rejected (CRC)", str(out))
    # MP3 / AAC decision layer against ffmpeg encodes.
    ffmpeg("-i", str(tmp / "stereo_sine.wav"),
           "-c:a", "libmp3lame", "-b:a", "128k",
           str(tmp / "tone.mp3"))
    ffmpeg("-i", str(tmp / "stereo_sine.wav"),
           "-c:a", "aac", "-b:a", "128k", "-f", "adts",
           str(tmp / "tone.aac"))
    ffmpeg("-i", str(tmp / "stereo_sine.wav"),
           "-c:a", "mp2", "-b:a", "128k", str(tmp / "tone.mp2"))
    # Superseded by closure28-b (AAC-LC) and
    # closure29-a (MP3 Layer III): both decode here.
    for name, fmt, supported in [("tone.mp3", "1", "true"),
                                 ("tone.aac", "2", "true")]:
        out = parse_kv(run(exe, "inspect", str(tmp / name)))
        d = out["decision"]
        check(d[0] == fmt and d[1] == "true"
              and d[2] == supported and d[3] == "44100"
              and d[4] == "2" and 900 <= int(d[7]) <= 1150
              and d[8] == "0",
              f"audio: {name} decision layer",
              str(d))
    # Superseded by closure33-d: Layer II decodes here.
    out = parse_kv(run(exe, "inspect", str(tmp / "tone.mp2")))
    check(out["decision"][1] == "true"
          and out["decision"][2] == "true"
          and out["decision"][8] == "0",
          "audio: MP2 Layer II supported variant",
          str(out["decision"]))
    mp3 = (tmp / "tone.mp3").read_bytes()
    (tmp / "trunc.mp3").write_bytes(mp3[:len(mp3) // 2])
    out = parse_kv(run(exe, "inspect", str(tmp / "trunc.mp3")))
    check(out["decision"][1] == "false"
          and out["decision"][8] == "2",
          "audio: truncated MP3 rejected", str(out["decision"]))
    (tmp / "junk.bin").write_bytes(b"not audio at all" * 4)
    out = parse_kv(run(exe, "inspect", str(tmp / "junk.bin")))
    check(out["decision"][0] == "0"
          and out["decision"][8] == "1",
          "audio: unknown signature named", str(out["decision"]))
    out = parse_kv(run(exe, "inspect",
                       str(tmp / "stereo_sine_yev.flac")))
    check(out["decision"][0] == "3"
          and out["decision"][2] == "true",
          "audio: FLAC decision reports decodable here",
          str(out["decision"]))


def check_ml(exe):
    out = parse_kv(run(exe, "ml"))
    x, y, z = 0.7, -0.4, 1.3

    def f(x, y, z):
        return (math.sin(x) * math.exp(y) + x * x * y
                - math.log(z) + 1 / (1 + math.exp(-(x - y)))
                + math.tanh(y) + math.sqrt(z + x)
                + max(0.0, x - 2.0)
                + math.cos(y) / (z + 1.0))

    eps = 1e-6
    grads = [(f(x + eps, y, z) - f(x - eps, y, z)) / (2 * eps),
             (f(x, y + eps, z) - f(x, y - eps, z)) / (2 * eps),
             (f(x, y, z + eps) - f(x, y, z - eps)) / (2 * eps)]
    got = [int(v) / 1e6 for v in out["autograd"][1:]]
    check(out["autograd"][0] == "true"
          and abs(got[0] - f(x, y, z)) < 2e-5,
          "ml: autograd graph value", f"{got} vs {f(x, y, z)}")
    check(all(abs(g - e) < 2e-5
              for g, e in zip(got[1:], grads)),
          "ml: autograd gradients match finite differences",
          f"{got[1:]} vs {grads}")
    w, b, loss = (int(v) / 1e6 for v in out["fit"])
    check(abs(w - 2.5) < 0.01 and abs(b + 1.0) < 0.01
          and loss < 0.001,
          "ml: tape gradient descent fits y=2.5x-1",
          f"w={w} b={b} loss={loss}")


# --- minimal ONNX protobuf encoder (reference side) ---
def varint(v):
    out = b""
    v &= (1 << 64) - 1
    while True:
        byte = v & 0x7F
        v >>= 7
        if v:
            out += bytes([byte | 0x80])
        else:
            return out + bytes([byte])


def field_len(num, payload):
    return varint((num << 3) | 2) + varint(len(payload)) + payload


def field_str(num, s):
    return field_len(num, s.encode())


def field_var(num, v):
    return varint((num << 3) | 0) + varint(v)


def tensor_f32(name, dims, values):
    raw = struct.pack(f"<{len(values)}f", *values)
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 1)
    body += field_str(8, name)
    body += field_len(9, raw)
    return body


def tensor_i64(name, dims, values):
    raw = struct.pack(f"<{len(values)}q", *values)
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 7)
    body += field_str(8, name)
    body += field_len(9, raw)
    return body


def tensor_f16(name, dims, values):
    raw = np.array(values, dtype=np.float16).tobytes()
    body = b"".join(field_var(1, d) for d in dims)
    body += field_var(2, 10)
    body += field_str(8, name)
    body += field_len(9, raw)
    return body


def attr_int(name, v):
    return field_str(1, name) + field_var(3, v) + field_var(20, 2)


def attr_float(name, v):
    return (field_str(1, name)
            + varint((2 << 3) | 5) + struct.pack("<f", v)
            + field_var(20, 1))


def attr_ints(name, values):
    packed = b"".join(varint(v) for v in values)
    return field_str(1, name) + field_len(8, packed) \
        + field_var(20, 7)


def attr_tensor(name, tensor_body):
    return field_str(1, name) + field_len(5, tensor_body) \
        + field_var(20, 4)


def node(op, inputs, outputs, attrs=()):
    body = b"".join(field_str(1, i) for i in inputs)
    body += b"".join(field_str(2, o) for o in outputs)
    body += field_str(4, op)
    body += b"".join(field_len(5, a) for a in attrs)
    return body


def value_info(name):
    return field_str(1, name)


def model(nodes, initializers, inputs=("X",), outputs=("Y",)):
    graph = b"".join(field_len(1, n) for n in nodes)
    graph += field_str(2, "g")
    graph += b"".join(field_len(5, t) for t in initializers)
    graph += b"".join(field_len(11, value_info(i))
                      for i in inputs)
    graph += b"".join(field_len(12, value_info(o))
                      for o in outputs)
    opset = field_var(2, 13)
    return (field_var(1, 8) + field_len(7, graph)
            + field_len(8, opset))


def run_onnx(exe, tmp, name, model_bytes, shape, data):
    model_path = tmp / f"{name}.onnx"
    model_path.write_bytes(model_bytes)
    spec = " ".join(
        [str(len(shape))] + [str(d) for d in shape]
        + [str(len(data))]
        + [str(round(v * 1e6)) for v in data])
    spec_path = tmp / f"{name}.spec"
    spec_path.write_text(spec)
    out = parse_kv(run(exe, "onnx", str(model_path),
                       str(spec_path)))
    return out


def onnx_result(out):
    row = out["onnx_result"]
    ok, error, detail = row[0], int(row[1]), row[2]
    rank = int(row[3])
    shape = [int(v) for v in row[4:4 + rank]]
    count = int(row[4 + rank])
    data = [int(v) / 1e6
            for v in row[5 + rank:5 + rank + count]]
    return ok, error, detail, shape, data


def check_onnx(exe, tmp):
    rng = np.random.default_rng(3)
    # M1: Gemm -> Relu -> Softmax.
    x = rng.normal(size=(2, 3)).astype(np.float32)
    w = rng.normal(size=(3, 4)).astype(np.float32)
    b = rng.normal(size=4).astype(np.float32)
    m1 = model(
        [node("Gemm", ["X", "W", "b"], ["h"]),
         node("Relu", ["h"], ["r"]),
         node("Softmax", ["r"], ["Y"], [attr_int("axis", 1)])],
        [tensor_f32("W", [3, 4], w.flatten().tolist()),
         tensor_f32("b", [4], b.tolist())])
    h = np.maximum(x @ w + b, 0)
    e = np.exp(h - h.max(axis=1, keepdims=True))
    expected = e / e.sum(axis=1, keepdims=True)
    out = run_onnx(exe, tmp, "m1", m1, [2, 3],
                   x.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(out["onnx_model"][:4] == ["true", "0", "8", "13"],
          "ml: ONNX model parsed (ir/opset)", str(out))
    check(ok == "true" and shape == [2, 4]
          and np.allclose(data, expected.flatten(), atol=2e-5),
          "ml: ONNX Gemm+Relu+Softmax matches NumPy",
          f"{data} vs {expected.flatten()}")
    # M2: batched MatMul, broadcast Add, Transpose, Reshape
    # (int64 shape), Concat(Constant), Clip, Gather,
    # ReduceMean, Unsqueeze, Squeeze.
    x2 = rng.normal(size=(2, 3, 4)).astype(np.float32)
    w2 = rng.normal(size=(4, 2)).astype(np.float32)
    bias = np.array([0.5, -0.25], dtype=np.float32)
    const = np.array([[10.0, -10.0], [0.25, 0.75]],
                     dtype=np.float32)
    m2 = model(
        [node("MatMul", ["X", "W"], ["mm"]),
         node("Add", ["mm", "bias"], ["ab"]),
         node("Transpose", ["ab"], ["tr"],
              [attr_ints("perm", [0, 2, 1])]),
         node("Reshape", ["tr", "shape"], ["rs"]),
         node("Constant", [], ["c"],
              [attr_tensor("value", tensor_f32(
                  "", [2, 2], const.flatten().tolist()))]),
         node("Concat", ["rs", "c"], ["cc"],
              [attr_int("axis", 1)]),
         node("Clip", ["cc"], ["cl"],
              [attr_float("min", 0.0),
               attr_float("max", 1.5)]),
         node("Gather", ["cl", "idx"], ["ga"],
              [attr_int("axis", 1)]),
         node("ReduceMean", ["ga"], ["rm"],
              [attr_ints("axes", [1]),
               attr_int("keepdims", 0)]),
         node("Unsqueeze", ["rm"], ["un"],
              [attr_ints("axes", [1])]),
         node("Squeeze", ["un"], ["Y"],
              [attr_ints("axes", [1])])],
        [tensor_f32("W", [4, 2], w2.flatten().tolist()),
         tensor_f32("bias", [2], bias.tolist()),
         tensor_i64("shape", [2], [2, 6]),
         tensor_i64("idx", [3], [0, 7, 3])])
    step = (x2 @ w2 + bias).transpose(0, 2, 1).reshape(2, 6)
    step = np.concatenate([step, const], axis=1)
    step = np.clip(step, 0.0, 1.5)[:, [0, 7, 3]]
    expected2 = step.mean(axis=1)
    out = run_onnx(exe, tmp, "m2", m2, [2, 3, 4],
                   x2.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "true" and shape == [2]
          and np.allclose(data, expected2, atol=2e-5),
          "ml: ONNX op chain matches NumPy",
          f"ok={ok} err={error} {detail} {data} vs {expected2}")
    # M3: float16 initializer, Div, Flatten.
    x3 = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    w3 = np.array([[2.0, 0.5], [1.5, 4.0]], dtype=np.float16)
    m3 = model(
        [node("Div", ["X", "W"], ["d"]),
         node("Flatten", ["d"], ["Y"], [attr_int("axis", 1)])],
        [tensor_f16("W", [2, 2], w3.flatten().tolist())])
    expected3 = (x3 / w3.astype(np.float32)).flatten()
    out = run_onnx(exe, tmp, "m3", m3, [2, 2],
                   x3.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "true" and shape == [2, 2]
          and np.allclose(data, expected3, atol=2e-5),
          "ml: ONNX float16 initializer + Div + Flatten",
          f"{data} vs {expected3}")
    # Unsupported op fails closed with its name.
    # (Conv was the example here until batch 11 added it
    # to the subset; RoiAlign is still outside it.
    # Resize joined the subset in closure batch 13.)
    m4 = model([node("RoiAlign", ["X", "W"], ["Y"])],
               [tensor_f32("W", [1, 1, 1, 1], [1.0])])
    out = run_onnx(exe, tmp, "m4", m4, [1, 1, 2, 2],
                   [1.0, 2.0, 3.0, 4.0])
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "false" and error == 3 and detail == "RoiAlign",
          "ml: unsupported ONNX op named, not faked",
          str(out["onnx_result"]))
    # Malformed protobuf fails closed.
    out = run_onnx(exe, tmp, "m5", m1[:len(m1) // 2],
                   [2, 3], x.flatten().tolist())
    check(out["onnx_model"][0] == "false",
          "ml: truncated ONNX rejected", str(out["onnx_model"]))


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        source = (imp(tmp, "vision.yev") + imp(tmp, "audio.yev")
                  + imp(tmp, "ml.yev") + PROBE_BODY)
        exe = build(source, tmp, "probe")
        check_vision(exe)
        check_audio(exe, tmp)
        check_ml(exe)
        check_onnx(exe, tmp)
        # Outside-developer example builds and runs.
        example = ROOT / "examples" / "closure10_stage3.yev"
        if example.exists():
            exe2 = tmp / "example"
            result = subprocess.run(
                [str(YEVC), "build", str(example),
                 "-o", str(exe2)],
                capture_output=True, text=True, timeout=300)
            check(result.returncode == 0,
                  "example builds", result.stderr)
            if result.returncode == 0:
                out = run(exe2)
                print(out)
                check("sift matches" in out
                      and "flac roundtrip diff = 0" in out,
                      "example runs with expected markers")
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
