#!/usr/bin/env python3
"""Closure batch 11, track B, stage 3 checks.

Vision sub-pixel/sub-scale SIFT + initial doubling +
multi-scale/sub-pixel FFT matching, audio FLAC LPC
encoder (stereo decorrelation, partitioned Rice, wasted
bits, STREAMINFO MD5) + Ogg-FLAC, ML tensor autograd +
ONNX CNN op subset. References independent of the
implementation: known fractional scene geometry, ffmpeg
as reference FLAC/Ogg encoder/decoder in both
directions, hashlib MD5, analytic/NumPy gradients and
finite differences, NumPy evaluation of hand-encoded
ONNX protobuf models.
"""
import hashlib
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
            out.setdefault(parts[0], []).append(parts[1:])
    return out


PROBE_BODY = r'''
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn scene(ox: Int, oy: Int) -> VisionImage {
    var img = vision_new(96, 96, 30);
    var blobs: List<List<Int>> = [
        [20, 22, 6, 220], [58, 18, 4, 180],
        [36, 55, 8, 240], [72, 62, 5, 200],
        [18, 78, 4, 160]];
    var b = 0;
    while b < blobs.len() {
        let cx = ox + blobs[b][0];
        let cy = oy + blobs[b][1];
        let r = blobs[b][2];
        var y = cy - r - 2;
        while y <= cy + r + 2 {
            var x = cx - r - 2;
            while x <= cx + r + 2 {
                if (x - cx) * (x - cx)
                    + (y - cy) * (y - cy) <= r * r
                    && x >= 0 && y >= 0 && x < 96 && y < 96 {
                    img.pixels[y * 96 + x] = blobs[b][3];
                }
                x = x + 1;
            }
            y = y + 1;
        }
        b = b + 1;
    }
    return img;
}

fn print_matches_f(tag: &String,
                   ka: &List<VisionKeypointF>,
                   kb: &List<VisionKeypointF>) -> Unit {
    let m = vision_match_keypoints_f(ka, kb, 750, true);
    print(tag);
    print(" count ");
    println(m.len());
    var i = 0;
    while i < m.len() {
        print(tag);
        print(" match ");
        print(kb[m[i].train].x_milli
            - ka[m[i].query].x_milli);
        print(" ");
        print(kb[m[i].train].y_milli
            - ka[m[i].query].y_milli);
        print(" ");
        println(m[i].distance_milli);
        i = i + 1;
    }
}

fn vision_mode() -> Int {
    // Fractional Gaussian blob centre (30.4, 25.6).
    var blob = vision_new(64, 64, 20);
    var y = 0;
    while y < 64 {
        var x = 0;
        while x < 64 {
            let dx = toFloat(x) - 30.4;
            let dy = toFloat(y) - 25.6;
            let v = 20.0 + 220.0 * vision_exp(
                0.0 - (dx * dx + dy * dy) / 18.0);
            blob.pixels[y * 64 + x] = toInt(v);
            x = x + 1;
        }
        y = y + 1;
    }
    let kp = vision_sift_keypoints_refined(&blob, 50, false);
    print("blob_kp ");
    print(kp.len());
    if kp.len() > 0 {
        print(" ");
        print(kp[0].x_milli);
        print(" ");
        print(kp[0].y_milli);
        print(" ");
        print(kp[0].scale_milli);
        print(" ");
        print(kp[0].descriptor.len());
    }
    println("");
    // Refined matching across translation, with doubling.
    let a = scene(0, 0);
    let translated = scene(7, 0 - 5);
    let ka = vision_sift_keypoints_refined(&a, 100, true);
    print("kp_a ");
    println(ka.len());
    print_matches_f(&"translate", &ka,
        &vision_sift_keypoints_refined(
            &translated, 100, true));
    let rotated = vision_rotate90(&a);
    print_matches_f(&"rotate", &ka,
        &vision_sift_keypoints_refined(&rotated, 100, true));
    // Multi-scale FFT matching: template pasted at 1.5x.
    var base = vision_new(96, 80, 0);
    var state = 987654;
    var i = 0;
    while i < 96 * 80 {
        state = (state * 1103515245 + 12345) % 2147483648;
        base.pixels[i] = (state >> 16) % 200 + 20;
        i = i + 1;
    }
    let tmpl = vision_crop(&base, 10, 10, 16, 12);
    let scaled = vision_resize_bilinear(&tmpl, 24, 18);
    var img = vision_new(96, 80, 0);
    state = 13579;
    i = 0;
    while i < 96 * 80 {
        state = (state * 1103515245 + 12345) % 2147483648;
        img.pixels[i] = (state >> 16) % 200 + 20;
        i = i + 1;
    }
    y = 0;
    while y < 18 {
        var x = 0;
        while x < 24 {
            img.pixels[(30 + y) * 96 + 40 + x]
                = scaled.pixels[y * 24 + x];
            x = x + 1;
        }
        y = y + 1;
    }
    let scales: List<Int> = [500, 750, 1000, 1250, 1500, 2000];
    let ms = vision_template_match_fft_multiscale(
        &img, &tmpl, &scales);
    print("multiscale ");
    print(ms.found); print(" ");
    print(ms.x_milli); print(" ");
    print(ms.y_milli); print(" ");
    print(ms.score_milli); print(" ");
    println(ms.scale_milli);
    // Sub-pixel FFT peak on a fractional Gaussian.
    var gimg = vision_new(64, 64, 10);
    y = 0;
    while y < 64 {
        var x = 0;
        while x < 64 {
            let dx = toFloat(x) - 32.4;
            let dy = toFloat(y) - 30.6;
            gimg.pixels[y * 64 + x] = toInt(
                10.0 + 230.0 * vision_exp(
                    0.0 - (dx * dx + dy * dy) / 32.0));
            x = x + 1;
        }
        y = y + 1;
    }
    var gtmpl = vision_new(15, 15, 10);
    y = 0;
    while y < 15 {
        var x = 0;
        while x < 15 {
            let dx = toFloat(x) - 7.0;
            let dy = toFloat(y) - 7.0;
            gtmpl.pixels[y * 15 + x] = toInt(
                10.0 + 230.0 * vision_exp(
                    0.0 - (dx * dx + dy * dy) / 32.0));
            x = x + 1;
        }
        y = y + 1;
    }
    let sp = vision_template_match_fft_subpixel(
        &gimg, &gtmpl);
    print("subpixel ");
    print(sp.found); print(" ");
    print(sp.x_milli); print(" ");
    print(sp.y_milli); print(" ");
    println(sp.score_milli);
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

fn enc_mode(kind: &String) -> Int {
    let data = read_or_empty(&arg(2));
    match audio_wav_decode(&data) {
        Some(buf) => {
            var encoded = "";
            if kind == "lpc" {
                encoded = audio_flac_encode_lpc(&buf);
            } else if kind == "old" {
                encoded = audio_flac_encode(&buf);
            } else {
                encoded = audio_flac_encode_ogg(&buf);
            }
            let written = write_file(&arg(3), &encoded);
            print("encoded ");
            print(encoded.len());
            print(" ");
            println(written);
        },
        None => { println("encoded -1 false"); }
    };
    return 0;
}

fn dec_mode(kind: &String) -> Int {
    let data = read_or_empty(&arg(2));
    var decoded = audio_flac_decode_verified(&data);
    if kind == "ogg" {
        decoded = audio_flac_decode_ogg(&data);
    }
    match decoded {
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

fn md5_mode() -> Int {
    let data = read_or_empty(&arg(2));
    print("md5 ");
    println(audio_bytes_hex(
        &audio_flac_streaminfo_md5(&data)));
    let d = audio_codec_decide(&data);
    print("decision ");
    print(d.format); print(" ");
    print(d.ok); print(" ");
    print(d.supported_decode); print(" ");
    print(d.sample_rate); print(" ");
    println(d.channels);
    return 0;
}

fn ml_mode() -> Int {
    // Tensor graph with broadcast bias, matmul, relu,
    // softmax, sum-axis: gradients vs NumPy/finite diff.
    var tape = ml_tt_new();
    let x = ml_tt_var(&mut tape, &[2, 3],
        &[0.5, 0.0 - 1.0, 2.0, 1.5, 0.25, 0.0 - 0.75]);
    let w = ml_tt_var(&mut tape, &[3, 2],
        &[0.4, 0.0 - 0.6, 1.2, 0.3, 0.0 - 0.9, 0.8]);
    let bias = ml_tt_var(&mut tape, &[2], &[0.1, 0.0 - 0.2]);
    let h = ml_tt_relu(&mut tape, ml_tt_add(&mut tape,
        ml_tt_matmul(&mut tape, x, w), bias));
    let s = ml_tt_softmax(&mut tape, h, 1);
    let c = ml_tt_const(&mut tape, &[2, 2],
        &[1.0, 0.0 - 0.5, 0.25, 2.0]);
    let term1 = ml_tt_sum(&mut tape,
        ml_tt_mul(&mut tape, s, c));
    let term2 = ml_tt_mul(&mut tape,
        ml_tt_const(&mut tape, &[1], &[0.5]),
        ml_tt_mean(&mut tape,
            ml_tt_pow(&mut tape, h, 2.0)));
    let d = ml_tt_const(&mut tape, &[1, 2], &[0.3, 0.0 - 0.7]);
    let term3 = ml_tt_sum(&mut tape, ml_tt_mul(&mut tape,
        ml_tt_sum_axis(&mut tape, h, 0), d));
    let loss = ml_tt_add(&mut tape,
        ml_tt_add(&mut tape, term1, term2), term3);
    let ok = ml_tt_backward(&mut tape, loss);
    print("tt_loss ");
    print(ok); print(" ");
    println(micro(ml_tt_data(&tape, loss)[0]));
    print("tt_grad_x");
    var g = ml_tt_grad(&tape, x);
    var i = 0;
    while i < g.len() {
        print(" "); print(micro(g[i])); i = i + 1;
    }
    println("");
    print("tt_grad_w");
    g = ml_tt_grad(&tape, w);
    i = 0;
    while i < g.len() {
        print(" "); print(micro(g[i])); i = i + 1;
    }
    println("");
    print("tt_grad_bias");
    g = ml_tt_grad(&tape, bias);
    i = 0;
    while i < g.len() {
        print(" "); print(micro(g[i])); i = i + 1;
    }
    println("");
    // Train a 2-8-1 tanh MLP on y = sin(x1) + 0.5*x2^2
    // through the tensor tape, full-batch.
    var xs: List<Float> = [];
    var ys: List<Float> = [];
    i = 0;
    while i < 16 {
        let x1 = toFloat(i % 4) / 1.5 - 1.0;
        let x2 = toFloat(i / 4) / 1.5 - 1.0;
        xs.push(x1);
        xs.push(x2);
        ys.push(ml_sin(x1) + 0.5 * x2 * x2);
        i = i + 1;
    }
    var w1: List<Float> = [];
    i = 0;
    while i < 16 {
        w1.push(toFloat((i * 37) % 11 - 5) / 8.0);
        i = i + 1;
    }
    var b1: List<Float> = [];
    i = 0;
    while i < 8 {
        b1.push(0.0);
        i = i + 1;
    }
    var w2: List<Float> = [];
    i = 0;
    while i < 8 {
        w2.push(toFloat((i * 53) % 9 - 4) / 8.0);
        i = i + 1;
    }
    var b2: List<Float> = [0.0];
    var first_loss = 0.0;
    var last_loss = 0.0;
    var epoch = 0;
    while epoch < 3000 {
        var t = ml_tt_new();
        let xv = ml_tt_const(&mut t, &[16, 2], &xs);
        let w1v = ml_tt_var(&mut t, &[2, 8], &w1);
        let b1v = ml_tt_var(&mut t, &[8], &b1);
        let w2v = ml_tt_var(&mut t, &[8, 1], &w2);
        let b2v = ml_tt_var(&mut t, &[1], &b2);
        let hidden = ml_tt_tanh(&mut t, ml_tt_add(&mut t,
            ml_tt_matmul(&mut t, xv, w1v), b1v));
        let pred = ml_tt_add(&mut t,
            ml_tt_matmul(&mut t, hidden, w2v), b2v);
        let mse = ml_tt_mse(&mut t, pred, &ys);
        let done = ml_tt_backward(&mut t, mse);
        last_loss = ml_tt_data(&t, mse)[0];
        if epoch == 0 {
            first_loss = last_loss;
        }
        let lr = 0.08;
        let gw1 = ml_tt_grad(&t, w1v);
        i = 0;
        while i < w1.len() {
            w1[i] = w1[i] - lr * gw1[i];
            i = i + 1;
        }
        let gb1 = ml_tt_grad(&t, b1v);
        i = 0;
        while i < b1.len() {
            b1[i] = b1[i] - lr * gb1[i];
            i = i + 1;
        }
        let gw2 = ml_tt_grad(&t, w2v);
        i = 0;
        while i < w2.len() {
            w2[i] = w2[i] - lr * gw2[i];
            i = i + 1;
        }
        b2[0] = b2[0] - lr * ml_tt_grad(&t, b2v)[0];
        epoch = epoch + 1;
    }
    print("mlp ");
    print(micro(first_loss)); print(" ");
    println(micro(last_loss));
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
    let ints = parse_ints(&spec);
    let model = ml_onnx_parse(&bytes);
    print("onnx_model ");
    print(model.ok); print(" ");
    println(model.error);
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
    if mode == "flac_enc_lpc" { return enc_mode(&"lpc"); }
    if mode == "flac_enc_old" { return enc_mode(&"old"); }
    if mode == "ogg_enc" { return enc_mode(&"ogg"); }
    if mode == "flac_dec" { return dec_mode(&"flac"); }
    if mode == "ogg_dec" { return dec_mode(&"ogg"); }
    if mode == "md5" { return md5_mode(); }
    if mode == "ml" { return ml_mode(); }
    if mode == "onnx" { return onnx_mode(); }
    println("unknown mode");
    return 1;
}
'''


def check_vision(exe):
    out = parse_kv(run(exe, "vision"))
    row = out["blob_kp"][0]
    check(int(row[0]) >= 1 and row[4] == "128",
          "vision: refined SIFT keypoints + 128-d descriptor",
          str(row))
    x, y = int(row[1]) / 1000, int(row[2]) / 1000
    check(abs(x - 30.4) < 0.35 and abs(y - 25.6) < 0.35,
          "vision: sub-pixel centre near (30.4, 25.6)",
          f"({x}, {y})")
    check(150 < int(row[1]) % 1000 < 850,
          "vision: centre is genuinely fractional", str(row))
    for tag, want in [("translate", (7.0, -5.0))]:
        rows = [r for r in out[tag] if r and r[0] == "match"]
        good = [r for r in rows
                if abs(int(r[1]) / 1000 - want[0]) < 0.75
                and abs(int(r[2]) / 1000 - want[1]) < 0.75]
        check(len(good) >= 5,
              f"vision: refined+doubled SIFT {tag} matches",
              f"{len(good)}/{len(rows)} shifts "
              f"{[(r[1], r[2]) for r in rows]}")
    rows = [r for r in out["rotate"] if r and r[0] == "match"]
    check(len(rows) >= 4,
          "vision: refined SIFT rotation matches",
          f"{len(rows)} matches")
    ms = out["multiscale"][0]
    check(ms[0] == "true" and ms[1] == "40000"
          and ms[2] == "30000" and ms[4] == "1500"
          and int(ms[3]) > 950,
          "vision: multi-scale FFT finds 1.5x template",
          str(ms))
    sp = out["subpixel"][0]
    check(sp[0] == "true"
          and abs(int(sp[1]) / 1000 - 25.4) < 0.6
          and abs(int(sp[2]) / 1000 - 23.6) < 0.6
          and int(sp[3]) > 950,
          "vision: sub-pixel FFT peak near (25.4, 23.6)",
          str(sp))


def write_wav(path, samples, channels, rate):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(
            f"<{len(samples)}h", *samples))


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return list(struct.unpack(f"<{len(raw) // 2}h", raw))


def ffmpeg(*args):
    result = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg {args}:\n{result.stderr}")


def check_audio(exe, tmp):
    rng = np.random.default_rng(11)
    t = np.arange(44100) / 44100
    # Correlated stereo: decorrelation should win big.
    left = (11000 * np.sin(2 * np.pi * 330 * t)
            + 4000 * np.sin(2 * np.pi * 990 * t + 0.2)
            + 1500 * np.sin(2 * np.pi * 2470 * t)).astype(int)
    right = (left * 0.92
             + 300 * np.sin(2 * np.pi * 554 * t)).astype(int)
    stereo = np.empty(88200, dtype=int)
    stereo[0::2] = left
    stereo[1::2] = right
    # AR(2) speech-like mono: LPC should win.
    ar = np.zeros(22050)
    noise = rng.normal(0, 900, 22050)
    for i in range(2, 22050):
        ar[i] = 1.35 * ar[i - 1] - 0.55 * ar[i - 2] + noise[i]
    ar = np.clip(ar, -30000, 30000).astype(int)
    cases = {
        "stereo_corr": (stereo.tolist(), 2, 44100),
        "mono_ar": (ar.tolist(), 1, 22050),
        "wasted": ([int(256 * round(40 * math.sin(i / 9)))
                    for i in range(8192)], 1, 16000),
        "mono_noise": (rng.integers(-20000, 20000, 11025)
                       .tolist(), 1, 22050),
        "silence": ([0] * 4097, 1, 16000),
        "tiny": ([100, -200, 300, -400, 500], 1, 8000),
    }
    sizes = {}
    for name, (samples, channels, rate) in cases.items():
        wav_path = tmp / f"{name}.wav"
        write_wav(wav_path, samples, channels, rate)
        flac_path = tmp / f"{name}_lpc.flac"
        out = parse_kv(run(exe, "flac_enc_lpc", str(wav_path),
                           str(flac_path)))
        check(int(out["encoded"][0][0]) > 0,
              f"audio: FLAC LPC encode {name}", str(out))
        sizes[name] = flac_path.stat().st_size
        back_path = tmp / f"{name}_back.wav"
        ffmpeg("-i", str(flac_path), str(back_path))
        check(read_wav(back_path) == samples,
              f"audio: ffmpeg decodes YEV LPC FLAC ({name})")
        # STREAMINFO MD5 is the real s16le MD5.
        out = parse_kv(run(exe, "md5", str(flac_path)))
        want = hashlib.md5(struct.pack(
            f"<{len(samples)}h", *samples)).hexdigest()
        check(out["md5"][0][0] == want,
              f"audio: STREAMINFO MD5 correct ({name})",
              f"{out['md5']} vs {want}")
        if len(samples) // channels < 16:
            continue
        # ffmpeg max-compression -> YEV verified decode.
        ff_flac = tmp / f"{name}_ff.flac"
        ffmpeg("-i", str(wav_path), "-c:a", "flac",
               "-compression_level", "12", str(ff_flac))
        sizes[name + "_ffmpeg"] = ff_flac.stat().st_size
        dec_path = tmp / f"{name}_dec.wav"
        out = parse_kv(run(exe, "flac_dec", str(ff_flac),
                           str(dec_path)))
        check(int(out["decoded"][0][0]) * channels
              == len(samples)
              and read_wav(dec_path) == samples,
              f"audio: YEV verified-decodes ffmpeg FLAC ({name})",
              str(out))
    # LPC + decorrelation beats the batch-10 encoder and
    # is in ffmpeg -12's neighbourhood on correlated /
    # predictable material.
    for name in ["stereo_corr", "mono_ar"]:
        old_path = tmp / f"{name}_old.flac"
        run(exe, "flac_enc_old", str(tmp / f"{name}.wav"),
            str(old_path))
        old_size = old_path.stat().st_size
        check(sizes[name] < old_size,
              f"audio: LPC smaller than fixed-only ({name})",
              f"{sizes[name]} vs old {old_size}")
        check(sizes[name] <= sizes[name + "_ffmpeg"] * 1.25,
              f"audio: LPC within 25% of ffmpeg -12 ({name})",
              f"{sizes[name]} vs ffmpeg "
              f"{sizes[name + '_ffmpeg']}")
    # Tampered MD5 fails verified decode.
    raw = bytearray(
        (tmp / "stereo_corr_lpc.flac").read_bytes())
    raw[8 + 18] ^= 0xFF
    (tmp / "badmd5.flac").write_bytes(raw)
    out = parse_kv(run(exe, "flac_dec",
                       str(tmp / "badmd5.flac"),
                       str(tmp / "badmd5.wav")))
    check(out["decoded"][0][0] == "-1",
          "audio: MD5 mismatch rejected", str(out))
    # Ogg-FLAC both directions against ffmpeg.
    ogg_path = tmp / "stereo_corr_yev.ogg"
    run(exe, "ogg_enc", str(tmp / "stereo_corr.wav"),
        str(ogg_path))
    ffmpeg("-i", str(ogg_path), str(tmp / "ogg_back.wav"))
    check(read_wav(tmp / "ogg_back.wav")
          == cases["stereo_corr"][0],
          "audio: ffmpeg decodes YEV Ogg-FLAC exactly")
    out = parse_kv(run(exe, "md5", str(ogg_path)))
    check(out["decision"][0][:3] == ["3", "true", "true"],
          "audio: codec decision routes Ogg-FLAC",
          str(out["decision"]))
    ff_ogg = tmp / "stereo_corr_ff.ogg"
    ffmpeg("-i", str(tmp / "stereo_corr.wav"), "-c:a", "flac",
           "-f", "ogg", str(ff_ogg))
    out = parse_kv(run(exe, "ogg_dec", str(ff_ogg),
                       str(tmp / "ff_ogg_dec.wav")))
    check(int(out["decoded"][0][0]) == 44100
          and read_wav(tmp / "ff_ogg_dec.wav")
          == cases["stereo_corr"][0],
          "audio: YEV decodes ffmpeg Ogg-FLAC exactly",
          str(out))
    raw = bytearray(ogg_path.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    (tmp / "corrupt.ogg").write_bytes(raw)
    out = parse_kv(run(exe, "ogg_dec",
                       str(tmp / "corrupt.ogg"),
                       str(tmp / "corrupt.wav")))
    check(out["decoded"][0][0] == "-1",
          "audio: corrupted Ogg page rejected (CRC)",
          str(out))
    print(f"audio sizes: {sizes}")


def check_ml(exe):
    out = parse_kv(run(exe, "ml"))
    X = np.array([[0.5, -1.0, 2.0], [1.5, 0.25, -0.75]])
    W = np.array([[0.4, -0.6], [1.2, 0.3], [-0.9, 0.8]])
    bias = np.array([0.1, -0.2])
    C = np.array([[1.0, -0.5], [0.25, 2.0]])
    d = np.array([0.3, -0.7])

    def loss_fn(X, W, bias):
        H = np.maximum(X @ W + bias, 0)
        e = np.exp(H - H.max(axis=1, keepdims=True))
        S = e / e.sum(axis=1, keepdims=True)
        return (np.sum(S * C) + 0.5 * np.mean(H ** 2)
                + np.sum(H.sum(axis=0) * d))

    eps = 1e-6
    fd = {}
    for name, arr in [("x", X), ("w", W), ("bias", bias)]:
        grad = np.zeros_like(arr)
        it = np.nditer(arr, flags=["multi_index"])
        while not it.finished:
            idx = it.multi_index
            orig = arr[idx]
            arr[idx] = orig + eps
            plus = loss_fn(X, W, bias)
            arr[idx] = orig - eps
            minus = loss_fn(X, W, bias)
            arr[idx] = orig
            grad[idx] = (plus - minus) / (2 * eps)
            it.iternext()
        fd[name] = grad.flatten()
    got_loss = int(out["tt_loss"][0][1]) / 1e6
    check(out["tt_loss"][0][0] == "true"
          and abs(got_loss - loss_fn(X, W, bias)) < 2e-5,
          "ml: tensor tape loss value",
          f"{got_loss} vs {loss_fn(X, W, bias)}")
    for tag, name in [("tt_grad_x", "x"), ("tt_grad_w", "w"),
                      ("tt_grad_bias", "bias")]:
        got = np.array([int(v) / 1e6
                        for v in out[tag][0]])
        check(got.shape == fd[name].shape
              and np.allclose(got, fd[name], atol=2e-5),
              f"ml: tensor grad {name} matches finite diff",
              f"{got} vs {fd[name]}")
    first, last = (int(v) / 1e6 for v in out["mlp"][0])
    check(last < 0.01 and last < first / 20,
          "ml: tensor-tape MLP training converges",
          f"loss {first} -> {last}")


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


def attr_int(name, v):
    return field_str(1, name) + field_var(3, v) + field_var(20, 2)


def attr_float(name, v):
    return (field_str(1, name)
            + varint((2 << 3) | 5) + struct.pack("<f", v)
            + field_var(20, 1))


def attr_ints(name, values):
    packed = b"".join(varint(v) for v in values)
    return (field_str(1, name) + field_len(8, packed)
            + field_var(20, 7))


def attr_string(name, v):
    return field_str(1, name) + field_str(4, v) \
        + field_var(20, 3)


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
    return parse_kv(run(exe, "onnx", str(model_path),
                        str(spec_path)))


def onnx_result(out):
    row = out["onnx_result"][0]
    ok, error, detail = row[0], int(row[1]), row[2]
    rank = int(row[3])
    shape = [int(v) for v in row[4:4 + rank]]
    count = int(row[4 + rank])
    data = [int(v) / 1e6
            for v in row[5 + rank:5 + rank + count]]
    return ok, error, detail, shape, data


def conv2d_ref(x, w, bias, pads, strides):
    n, c, h, wd = x.shape
    oc, _, kh, kw = w.shape
    xp = np.pad(x, ((0, 0), (0, 0),
                    (pads[0], pads[2]), (pads[1], pads[3])))
    oh = (h + pads[0] + pads[2] - kh) // strides[0] + 1
    ow = (wd + pads[1] + pads[3] - kw) // strides[1] + 1
    out = np.zeros((n, oc, oh, ow))
    for o in range(oc):
        for i in range(oh):
            for j in range(ow):
                patch = xp[:, :, i * strides[0]:
                           i * strides[0] + kh,
                           j * strides[1]:
                           j * strides[1] + kw]
                out[:, o, i, j] = np.sum(
                    patch * w[o], axis=(1, 2, 3)) + bias[o]
    return out


def check_onnx(exe, tmp):
    rng = np.random.default_rng(5)
    # CNN: Conv -> BatchNorm -> LeakyRelu -> MaxPool ->
    # Flatten -> Gemm -> Softmax.
    x = rng.normal(size=(1, 2, 6, 6)).astype(np.float32)
    w = rng.normal(size=(3, 2, 3, 3)).astype(np.float32) * 0.5
    cb = rng.normal(size=3).astype(np.float32)
    scale = np.array([1.2, 0.7, 1.0], dtype=np.float32)
    bbias = np.array([0.1, -0.2, 0.05], dtype=np.float32)
    mean = np.array([0.3, -0.1, 0.0], dtype=np.float32)
    var = np.array([1.4, 0.6, 2.0], dtype=np.float32)
    gw = rng.normal(size=(27, 4)).astype(np.float32) * 0.3
    gb = rng.normal(size=4).astype(np.float32)
    cnn = model(
        [node("Conv", ["X", "W", "cb"], ["c"],
              [attr_ints("pads", [1, 1, 1, 1]),
               attr_ints("strides", [1, 1])]),
         node("BatchNormalization",
              ["c", "scale", "bbias", "mean", "var"], ["bn"],
              [attr_float("epsilon", 1e-5)]),
         node("LeakyRelu", ["bn"], ["lr"],
              [attr_float("alpha", 0.1)]),
         node("MaxPool", ["lr"], ["mp"],
              [attr_ints("kernel_shape", [2, 2]),
               attr_ints("strides", [2, 2])]),
         node("Flatten", ["mp"], ["fl"],
              [attr_int("axis", 1)]),
         node("Gemm", ["fl", "GW", "gb"], ["g"]),
         node("Softmax", ["g"], ["Y"],
              [attr_int("axis", 1)])],
        [tensor_f32("W", list(w.shape), w.flatten().tolist()),
         tensor_f32("cb", [3], cb.tolist()),
         tensor_f32("scale", [3], scale.tolist()),
         tensor_f32("bbias", [3], bbias.tolist()),
         tensor_f32("mean", [3], mean.tolist()),
         tensor_f32("var", [3], var.tolist()),
         tensor_f32("GW", list(gw.shape),
                    gw.flatten().tolist()),
         tensor_f32("gb", [4], gb.tolist())])
    h = conv2d_ref(x, w, cb, [1, 1, 1, 1], [1, 1])
    h = ((h - mean[None, :, None, None])
         / np.sqrt(var[None, :, None, None] + 1e-5)
         * scale[None, :, None, None]
         + bbias[None, :, None, None])
    h = np.where(h < 0, 0.1 * h, h)
    h = h.reshape(1, 3, 3, 2, 3, 2).max(axis=(3, 5))
    g = h.reshape(1, 27) @ gw + gb
    e = np.exp(g - g.max(axis=1, keepdims=True))
    expected = e / e.sum(axis=1, keepdims=True)
    out = run_onnx(exe, tmp, "cnn", cnn, list(x.shape),
                   x.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "true" and shape == [1, 4]
          and np.allclose(data, expected.flatten(),
                          atol=2e-5),
          "ml: ONNX CNN (Conv/BN/LeakyRelu/Pool/Gemm/"
          "Softmax) matches NumPy",
          f"ok={ok} err={error} {detail} {data} vs "
          f"{expected.flatten()}")
    # Depthwise Conv (group=2) + AveragePool with pads.
    x2 = rng.normal(size=(1, 2, 5, 5)).astype(np.float32)
    w2 = rng.normal(size=(2, 1, 3, 3)).astype(np.float32)
    m2 = model(
        [node("Conv", ["X", "W"], ["c"],
              [attr_int("group", 2),
               attr_ints("pads", [1, 1, 1, 1])]),
         node("AveragePool", ["c"], ["Y"],
              [attr_ints("kernel_shape", [3, 3]),
               attr_ints("strides", [2, 2]),
               attr_ints("pads", [1, 1, 1, 1]),
               attr_int("count_include_pad", 1)])],
        [tensor_f32("W", list(w2.shape),
                    w2.flatten().tolist())])
    h2 = np.stack([
        conv2d_ref(x2[:, i:i + 1], w2[i:i + 1],
                   np.zeros(1), [1, 1, 1, 1], [1, 1])[:, 0]
        for i in range(2)], axis=1)
    hp = np.pad(h2, ((0, 0), (0, 0), (1, 1), (1, 1)))
    exp2 = np.zeros((1, 2, 3, 3))
    for i in range(3):
        for j in range(3):
            exp2[:, :, i, j] = hp[:, :, 2 * i:2 * i + 3,
                                  2 * j:2 * j + 3].sum(
                                      axis=(2, 3)) / 9
    out = run_onnx(exe, tmp, "dw", m2, list(x2.shape),
                   x2.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "true" and shape == [1, 2, 3, 3]
          and np.allclose(data, exp2.flatten(), atol=2e-5),
          "ml: ONNX depthwise Conv + AveragePool(pad)",
          f"ok={ok} err={error} {detail}")
    # Slice (negative step) -> Pad -> Pow -> ReduceSum,
    # and GlobalAveragePool in a second model.
    x3 = np.arange(24, dtype=np.float32).reshape(2, 3, 4) / 7
    m3 = model(
        [node("Slice", ["X", "starts", "ends", "axes",
                        "steps"], ["sl"]),
         node("Pad", ["sl", "pads", "fill"], ["pd"]),
         node("Pow", ["pd", "expo"], ["pw"]),
         node("ReduceSum", ["pw"], ["Y"],
              [attr_ints("axes", [1]),
               attr_int("keepdims", 0)])],
        [tensor_i64("starts", [2], [0, 3]),
         tensor_i64("ends", [2], [2, -5]),
         tensor_i64("axes", [2], [0, 2]),
         tensor_i64("steps", [2], [1, -1]),
         tensor_i64("pads", [6], [0, 1, 0, 0, 0, 2]),
         tensor_f32("fill", [1], [0.5]),
         tensor_f32("expo", [1], [2.0])])
    exp3 = np.pad(x3[:, :, ::-1],
                  ((0, 0), (1, 0), (0, 2)),
                  constant_values=0.5) ** 2
    exp3 = exp3.sum(axis=1)
    out = run_onnx(exe, tmp, "slice", m3, list(x3.shape),
                   x3.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "true" and shape == list(exp3.shape)
          and np.allclose(data, exp3.flatten(), atol=2e-5),
          "ml: ONNX Slice/Pad/Pow/ReduceSum matches NumPy",
          f"ok={ok} err={error} {detail} {data} vs "
          f"{exp3.flatten()}")
    m4 = model([node("GlobalAveragePool", ["X"], ["Y"])], [])
    out = run_onnx(exe, tmp, "gap", m4, list(x.shape),
                   x.flatten().tolist())
    ok, error, detail, shape, data = onnx_result(out)
    exp4 = x.mean(axis=(2, 3), keepdims=True)
    check(ok == "true" and shape == [1, 2, 1, 1]
          and np.allclose(data, exp4.flatten(), atol=2e-5),
          "ml: ONNX GlobalAveragePool", f"{data}")
    # Named rejections, not plausible wrong answers.
    m5 = model([node("RoiAlign", ["X"], ["Y"])], [])
    out = run_onnx(exe, tmp, "resize", m5, [1, 1, 2, 2],
                   [1.0, 2.0, 3.0, 4.0])
    ok, error, detail, shape, data = onnx_result(out)
    check(ok == "false" and error == 3
          and detail == "RoiAlign",
          "ml: unsupported ONNX op named", str(out))
    m6 = model(
        [node("Pad", ["X", "pads"], ["Y"],
              [attr_string("mode", "reflect")])],
        [tensor_i64("pads", [8], [0, 0, 1, 1, 0, 0, 1, 1])])
    out = run_onnx(exe, tmp, "padrefl", m6, [1, 1, 2, 2],
                   [1.0, 2.0, 3.0, 4.0])
    ok, error, detail, shape, data = onnx_result(out)
    # Pad reflect joined the subset in closure batch 13.
    check(ok == "true" and shape == [1, 1, 4, 4]
          and list(data) == [4, 3, 4, 3, 2, 1, 2, 1,
                             4, 3, 4, 3, 2, 1, 2, 1],
          "ml: Pad reflect supported (batch 13)", str(out))
    m7 = model(
        [node("MaxPool", ["X"], ["Y"],
              [attr_ints("kernel_shape", [2, 2]),
               attr_int("ceil_mode", 1)])], [])
    out = run_onnx(exe, tmp, "ceil", m7, [1, 1, 3, 3],
                   list(range(9)))
    ok, error, detail, shape, data = onnx_result(out)
    # Pool ceil_mode joined the subset in batch 13.
    check(ok == "true" and shape == [1, 1, 2, 2]
          and list(data) == [4, 5, 7, 8],
          "ml: MaxPool ceil_mode supported (batch 13)",
          str(out))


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
        example = ROOT / "examples" / "closure11_vam.yev"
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
                check("refined matches" in out
                      and "ogg roundtrip diff = 0" in out
                      and "mlp loss" in out,
                      "example runs with expected markers")
        # Batch-10 example still works (additions only).
        old = ROOT / "examples" / "closure10_stage3.yev"
        if old.exists():
            exe3 = tmp / "example10"
            result = subprocess.run(
                [str(YEVC), "build", str(old), "-o", str(exe3)],
                capture_output=True, text=True, timeout=300)
            check(result.returncode == 0,
                  "batch-10 example still builds",
                  result.stderr)
            if result.returncode == 0:
                out = run(exe3)
                check("flac roundtrip diff = 0" in out,
                      "batch-10 example still runs")
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
