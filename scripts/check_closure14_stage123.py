#!/usr/bin/env python3
"""Closure batch 14, track stages 1-3 remainder checks.

Stage 2: LSP cross-file type inference (imported and
transitively imported generic functions/types, hover /
definition / completion / inlay / attributed references
and rename, shadowing, import cycles) over JSON-RPC
against `yevc lsp`.
Stage 3: Fourier-Mellin rotation/scale/translation
estimation (NumPy- and Pillow-warped scenes), FLAC
apodization search (ffmpeg decode, sample-exact, never
larger than the Hann-only LPC encoder), convolution +
max-pooling inside the tensor autograd tape (NumPy
forward, finite-difference gradients), ONNX Resize
cubic and training-mode BatchNormalization (NumPy
references, hand-encoded ONNX protobuf).
Stage 1 has no code change in this batch (see
docs/closure14-stage123.md); nothing here touches the
blocked yev.net / yev.device / yev.media tracks.
"""
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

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


PROBE = r'''
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn print_micros(label: String, values: &List<Float>)
        -> Int {
    print(label);
    var i = 0;
    while i < values.len() {
        print(" ");
        print(micro(values[i]));
        i = i + 1;
    }
    println("");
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

fn fm_mode() -> Int {
    var a = vision_new(0, 0, 0);
    var b = vision_new(0, 0, 0);
    match vision_load_pgm(&arg(2)) {
        Some(img) => { a = img; },
        None => { println("fm load_a_failed"); }
    };
    match vision_load_pgm(&arg(3)) {
        Some(img) => { b = img; },
        None => { println("fm load_b_failed"); }
    };
    let est = vision_fourier_mellin(&a, &b);
    print("fm ");
    print(est.found); print(" ");
    print(est.angle_milli); print(" ");
    print(est.scale_milli); print(" ");
    print(est.dx); print(" ");
    print(est.dy); print(" ");
    println(est.score_milli);
    return 0;
}

fn write_pcm(path: &String, buf: &AudioBuffer) -> Int {
    var pieces: List<String> = [];
    var i = 0;
    while i < buf.samples.len() {
        var v = buf.samples[i];
        if v < 0 {
            v = v + 65536;
        }
        pieces.push(byte_string(v & 255));
        pieces.push(byte_string((v >> 8) & 255));
        i = i + 1;
    }
    if write_file(path, &audio_join_pieces(pieces)) {
        return buf.samples.len() * 2;
    }
    return 0 - 1;
}

fn audio_signal(kind: Int) -> AudioBuffer {
    if kind == 2 {
        var stereo = audio_buffer_new(44100, 2);
        var state = 987654;
        var i = 0;
        var filtered = 0.0;
        while i < 4096 {
            state = (state * 1103515245 + 12345)
                % 2147483648;
            let noise = toFloat(state % 20000 - 10000);
            filtered = 0.82 * filtered + 0.18 * noise;
            let tone = 6000.0 * audio_sin(
                6.283185307179586 * 220.0
                    * toFloat(i) / 44100.0);
            stereo.samples.push(
                toInt(tone + filtered));
            stereo.samples.push(
                toInt(tone * 0.7 + filtered * 0.9));
            i = i + 1;
        }
        return stereo;
    }
    var mono = audio_buffer_new(44100, 1);
    var state = 24680;
    var filtered = 0.0;
    var i = 0;
    while i < 8192 {
        var v = 0.0;
        if kind == 0 {
            let freq = 200.0 + 1800.0
                * toFloat(i) / 8192.0;
            v = 9000.0 * audio_sin(
                6.283185307179586 * freq
                    * toFloat(i) / 44100.0)
                + 4000.0 * audio_sin(
                    6.283185307179586 * 97.0
                        * toFloat(i) / 44100.0);
            if i % 1024 == 0 {
                v = v + 14000.0;
            }
        } else {
            state = (state * 1103515245 + 12345)
                % 2147483648;
            let noise = toFloat(state % 30000 - 15000);
            filtered = 0.65 * filtered + 0.35 * noise;
            v = filtered + 3000.0 * audio_sin(
                6.283185307179586 * 554.0
                    * toFloat(i) / 44100.0);
        }
        if v > 32000.0 { v = 32000.0; }
        if v < 0.0 - 32000.0 { v = 0.0 - 32000.0; }
        mono.samples.push(toInt(v));
        i = i + 1;
    }
    return mono;
}

fn audio_mode() -> Int {
    let dir = arg(2);
    print("windows");
    let names = audio_flac_apodization_windows();
    var i = 0;
    while i < names.len() {
        print(" ");
        print(names[i]);
        i = i + 1;
    }
    println("");
    var kind = 0;
    while kind < 3 {
        let buf = audio_signal(kind);
        let plain = audio_flac_encode_lpc(&buf);
        let searched = audio_flac_encode_lpc_apodization(
            &buf);
        let base = dir + "/sig" + to_string(kind);
        write_file(&(base + ".flac"), &searched);
        write_pcm(&(base + ".pcm"), &buf);
        print("audio ");
        print(kind); print(" ");
        print(plain.len()); print(" ");
        print(searched.len()); print(" ");
        println(buf.channels);
        if kind == 0 {
            let ogg = audio_flac_encode_ogg_apodization(
                &buf);
            write_file(&(dir + "/sig0.ogg"), &ogg);
            print("ogg ");
            println(ogg.len());
        }
        kind = kind + 1;
    }
    let bad = audio_buffer_new(0, 1);
    print("bad ");
    println(audio_flac_encode_lpc_apodization(
        &bad).len());
    return 0;
}

fn conv_mode() -> Int {
    var tape = ml_tt_new();
    var x_data: List<Float> = [];
    var i = 0;
    while i < 2 * 4 * 5 * 6 {
        x_data.push(toFloat((i * 37) % 13 - 6) / 7.0);
        i = i + 1;
    }
    var w_data: List<Float> = [];
    i = 0;
    while i < 4 * 2 * 3 * 2 {
        w_data.push(toFloat((i * 29) % 11 - 5) / 9.0);
        i = i + 1;
    }
    let x = ml_tt_var(&mut tape, &[2, 4, 5, 6], &x_data);
    let w = ml_tt_var(&mut tape, &[4, 2, 3, 2], &w_data);
    let conv = ml_tt_conv2d(&mut tape, x, w,
        2, 1, 1, 0, 1, 2, 2);
    print("conv_shape");
    let shape = ml_tt_shape(&tape, conv);
    i = 0;
    while i < shape.len() {
        print(" ");
        print(shape[i]);
        i = i + 1;
    }
    println("");
    print_micros("conv_out", &ml_tt_data(&tape, conv));
    var seed: List<Float> = [];
    i = 0;
    while i < ml_tt_data(&tape, conv).len() {
        seed.push(toFloat((i * 17) % 7 - 3) / 5.0);
        i = i + 1;
    }
    ml_tt_backward_seed(&mut tape, conv, &seed);
    print_micros("conv_grad_x", &ml_tt_grad(&tape, x));
    print_micros("conv_grad_w", &ml_tt_grad(&tape, w));
    print("conv_bad ");
    println(ml_tt_conv2d(&mut tape, x, w,
        1, 1, 0, 0, 1, 1, 3));

    var tape2 = ml_tt_new();
    var p_data: List<Float> = [
        1.0, 3.0, 3.0, 0.0 - 1.0,
        2.0, 0.0, 3.0, 5.0,
        0.0 - 2.0, 4.0, 1.0, 1.0,
        4.0, 0.0 - 3.0, 2.0, 6.0];
    let px = ml_tt_var(&mut tape2, &[1, 1, 4, 4],
        &p_data);
    let pool = ml_tt_maxpool2d(&mut tape2, px,
        2, 2, 2, 2, 0, 0);
    print_micros("pool_out", &ml_tt_data(&tape2, pool));
    let pool_seed: List<Float> = [1.0, 2.0, 3.0, 4.0];
    ml_tt_backward_seed(&mut tape2, pool, &pool_seed);
    print_micros("pool_grad", &ml_tt_grad(&tape2, px));
    return 0;
}

fn onnx_mode() -> Int {
    let bytes = read_or_empty(&arg(2));
    let spec = read_or_empty(&arg(3));
    var numbers: List<Int> = [];
    var current = 0;
    var sign = 1;
    var in_number = false;
    var i = 0;
    while i <= spec.len() {
        var byte = 32;
        if i < spec.len() {
            byte = spec.byte_at(i);
        }
        if byte >= 48 && byte <= 57 {
            current = current * 10 + (byte - 48);
            in_number = true;
        } else if byte == 45 {
            sign = 0 - 1;
            in_number = true;
        } else if in_number {
            numbers.push(sign * current);
            current = 0;
            sign = 1;
            in_number = false;
        }
        i = i + 1;
    }
    let rank = numbers[0];
    var shape: List<Int> = [];
    i = 0;
    while i < rank {
        shape.push(numbers[1 + i]);
        i = i + 1;
    }
    let count = numbers[1 + rank];
    var data: List<Float> = [];
    i = 0;
    while i < count {
        data.push(toFloat(numbers[2 + rank + i])
            / 1000000.0);
        i = i + 1;
    }
    let result = ml_onnx_import_run(
        &bytes, &"X", &shape, &data);
    print("onnx ");
    print(result.ok); print(" ");
    print(result.error); print(" ");
    println(result.detail);
    print("shape");
    i = 0;
    while i < result.shape.len() {
        print(" "); print(result.shape[i]);
        i = i + 1;
    }
    println("");
    print_micros("data", &result.data);
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "fm" {
        return fm_mode();
    }
    if mode == "audio" {
        return audio_mode();
    }
    if mode == "conv" {
        return conv_mode();
    }
    if mode == "onnx" {
        return onnx_mode();
    }
    println("unknown mode");
    return 1;
}
'''


# --- vision -------------------------------------------------

def scene(n=128, seed=7):
    rng = np.random.default_rng(seed)
    img = np.zeros((n, n))
    yy, xx = np.mgrid[0:n, 0:n]
    for _ in range(60):
        x, y = rng.uniform(20, n - 20, 2)
        s = rng.uniform(2, 6)
        amp = rng.uniform(80, 255)
        img += amp * np.exp(
            -((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))
    return np.clip(img, 0, 255)


def warp_numpy(img, phi_deg, scale, dx, dy):
    n = img.shape[0]
    phi = math.radians(phi_deg)
    yy, xx = np.mgrid[0:n, 0:n]
    px = xx - n / 2 - dx
    py = yy - n / 2 - dy
    sx = (math.cos(phi) * px + math.sin(phi) * py) / scale + n / 2
    sy = (-math.sin(phi) * px + math.cos(phi) * py) / scale + n / 2
    x0 = np.floor(sx).astype(int)
    y0 = np.floor(sy).astype(int)
    fx, fy = sx - x0, sy - y0
    out = np.zeros_like(img)
    for ox, oy, w in ((0, 0, (1 - fx) * (1 - fy)),
                      (1, 0, fx * (1 - fy)),
                      (0, 1, (1 - fx) * fy),
                      (1, 1, fx * fy)):
        xi, yi = x0 + ox, y0 + oy
        valid = (xi >= 0) & (xi < n) & (yi >= 0) & (yi < n)
        out += np.where(
            valid,
            img[np.clip(yi, 0, n - 1), np.clip(xi, 0, n - 1)] * w,
            0)
    return out


def warp_pillow(img, phi_deg, scale, dx, dy):
    n = img.shape[0]
    phi = math.radians(phi_deg)
    # M = R(-phi)/scale; out(p) = img(M(p-c-d)+c)
    m = np.array([[math.cos(phi), math.sin(phi)],
                  [-math.sin(phi), math.cos(phi)]]) / scale
    c = np.array([n / 2, n / 2])
    offset = c - m @ (c + np.array([dx, dy], dtype=float))
    coeffs = (m[0, 0], m[0, 1], offset[0],
              m[1, 0], m[1, 1], offset[1])
    pil = Image.fromarray(img.astype(np.uint8), mode="L")
    out = pil.transform((n, n), Image.AFFINE, coeffs,
                        resample=Image.BILINEAR)
    return np.asarray(out, dtype=float)


def write_pgm(path, img):
    h, w = img.shape
    path.write_bytes(
        f"P5\n{w} {h}\n255\n".encode()
        + np.clip(np.rint(img), 0, 255).astype(np.uint8).tobytes())


def angle_diff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def vision_checks(exe, tmp):
    base = scene()
    write_pgm(tmp / "scene.pgm", base)
    cases = [
        ("numpy 25deg/1.3", warp_numpy(base, 25, 1.3, 6, -4),
         25, 1.3, 6, -4),
        ("numpy -40deg/0.75", warp_numpy(base, -40, 0.75, -5, 7),
         -40, 0.75, -5, 7),
        ("numpy 120deg/1.15", warp_numpy(base, 120, 1.15, 3, 2),
         120, 1.15, 3, 2),
        ("numpy -15deg/0.85", warp_numpy(base, -15, 0.85, 4, 4),
         -15, 0.85, 4, 4),
        ("pillow 30deg/1.2", warp_pillow(base, 30, 1.2, -3, 5),
         30, 1.2, -3, 5),
        ("identity", base.copy(), 0, 1.0, 0, 0),
    ]
    for label, moved, phi, scale, dx, dy in cases:
        write_pgm(tmp / "moved.pgm", moved)
        out = parse_kv(run(exe, "fm", str(tmp / "scene.pgm"),
                           str(tmp / "moved.pgm")))
        f = out["fm"][0]
        found = f[0] == "true"
        angle = int(f[1]) / 1000.0
        est_scale = int(f[2]) / 1000.0
        est_dx, est_dy, score = int(f[3]), int(f[4]), int(f[5])
        check(found and angle_diff(angle, phi) <= 2.5
              and abs(est_scale - scale) <= 0.04
              and abs(est_dx - dx) <= 2
              and abs(est_dy - dy) <= 2 and score > 80,
              f"vision: fourier-mellin {label}",
              f"angle={angle} scale={est_scale} "
              f"d=({est_dx},{est_dy}) score={score}")
    write_pgm(tmp / "flat.pgm", np.full((128, 128), 100.0))
    out = parse_kv(run(exe, "fm", str(tmp / "scene.pgm"),
                       str(tmp / "flat.pgm")))
    check(out["fm"][0][0] == "false",
          "vision: fourier-mellin flat refused", str(out))
    write_pgm(tmp / "small.pgm", scene(64, seed=3))
    out = parse_kv(run(exe, "fm", str(tmp / "scene.pgm"),
                       str(tmp / "small.pgm")))
    check(out["fm"][0][0] == "false",
          "vision: fourier-mellin size mismatch refused",
          str(out))


# --- audio --------------------------------------------------

def audio_checks(exe, tmp):
    out = parse_kv(run(exe, "audio", str(tmp)))
    check(out["windows"][0] == [
        "hann", "hamming", "blackman",
        "blackman_harris_4term", "bartlett", "welch",
        "tukey", "rectangular", "flattop", "gaussian"],
        "audio: apodization window set", str(out.get("windows")))
    smaller = 0
    for kind in range(3):
        row = [int(v) for v in out["audio"][kind]]
        _, plain, searched, channels = row
        check(0 < searched <= plain,
              f"audio: apodization never larger sig{kind}",
              f"plain={plain} searched={searched}")
        if searched < plain:
            smaller += 1
        decoded = tmp / f"sig{kind}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i",
             str(tmp / f"sig{kind}.flac"), "-c:a", "pcm_s16le",
             "-f", "s16le", str(decoded)],
            check=True, timeout=120)
        check(decoded.read_bytes()
              == (tmp / f"sig{kind}.pcm").read_bytes(),
              f"audio: ffmpeg decodes apodization flac exact sig{kind}")
    check(smaller >= 1,
          "audio: apodization strictly smaller somewhere",
          f"smaller={smaller}")
    decoded = tmp / "sig0_ogg.pcm"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i",
         str(tmp / "sig0.ogg"), "-c:a", "pcm_s16le",
         "-f", "s16le", str(decoded)],
        check=True, timeout=120)
    check(decoded.read_bytes() == (tmp / "sig0.pcm").read_bytes(),
          "audio: ffmpeg decodes apodization ogg-flac exact")
    check(out["bad"][0][0] == "0",
          "audio: invalid buffer apodization refused")


# --- ml tape ------------------------------------------------

def conv_ref(x, w, stride, pad, dil, group):
    n, c, h, wd = x.shape
    m, cg, kh, kw = w.shape
    oh = (h + 2 * pad[0] - dil[0] * (kh - 1) - 1) // stride[0] + 1
    ow = (wd + 2 * pad[1] - dil[1] * (kw - 1) - 1) // stride[1] + 1
    out = np.zeros((n, m, oh, ow))
    per_in, per_out = c // group, m // group
    for ni in range(n):
        for mi in range(m):
            g = mi // per_out
            for oy in range(oh):
                for ox in range(ow):
                    acc = 0.0
                    for ci in range(per_in):
                        for ky in range(kh):
                            iy = oy * stride[0] - pad[0] + ky * dil[0]
                            if not 0 <= iy < h:
                                continue
                            for kx in range(kw):
                                ix = (ox * stride[1] - pad[1]
                                      + kx * dil[1])
                                if 0 <= ix < wd:
                                    acc += (x[ni, g * per_in + ci, iy, ix]
                                            * w[mi, ci, ky, kx])
                    out[ni, mi, oy, ox] = acc
    return out


def ml_tape_checks(exe):
    out = parse_kv(run(exe, "conv"))
    check([int(v) for v in out["conv_shape"][0]] == [2, 4, 3, 4],
          "ml: tape conv shape", str(out.get("conv_shape")))
    x = np.array([((i * 37) % 13 - 6) / 7.0
                  for i in range(2 * 4 * 5 * 6)]).reshape(2, 4, 5, 6)
    w = np.array([((i * 29) % 11 - 5) / 9.0
                  for i in range(4 * 2 * 3 * 2)]).reshape(4, 2, 3, 2)
    seed = np.array([((i * 17) % 7 - 3) / 5.0
                     for i in range(2 * 4 * 3 * 4)]).reshape(2, 4, 3, 4)
    expected = conv_ref(x, w, (2, 1), (1, 0), (1, 2), 2)
    got = np.array([int(v) / 1e6 for v in out["conv_out"][0]])
    check(np.allclose(got, expected.flatten(), atol=2e-6),
          "ml: tape conv forward vs numpy",
          f"max err {np.max(np.abs(got - expected.flatten()))}")
    # Finite-difference gradients of sum(out * seed).
    eps = 1e-6

    def loss(xx, ww):
        return float(np.sum(
            conv_ref(xx, ww, (2, 1), (1, 0), (1, 2), 2) * seed))

    grad_x = np.zeros_like(x)
    for idx in np.ndindex(x.shape):
        old = x[idx]
        x[idx] = old + eps
        hi = loss(x, w)
        x[idx] = old - eps
        lo = loss(x, w)
        x[idx] = old
        grad_x[idx] = (hi - lo) / (2 * eps)
    grad_w = np.zeros_like(w)
    for idx in np.ndindex(w.shape):
        old = w[idx]
        w[idx] = old + eps
        hi = loss(x, w)
        w[idx] = old - eps
        lo = loss(x, w)
        w[idx] = old
        grad_w[idx] = (hi - lo) / (2 * eps)
    got_gx = np.array([int(v) / 1e6 for v in out["conv_grad_x"][0]])
    got_gw = np.array([int(v) / 1e6 for v in out["conv_grad_w"][0]])
    check(np.allclose(got_gx, grad_x.flatten(), atol=2e-5),
          "ml: tape conv grad_x vs finite differences",
          f"max err {np.max(np.abs(got_gx - grad_x.flatten()))}")
    check(np.allclose(got_gw, grad_w.flatten(), atol=2e-5),
          "ml: tape conv grad_w vs finite differences",
          f"max err {np.max(np.abs(got_gw - grad_w.flatten()))}")
    check(out["conv_bad"][0][0] == "-1",
          "ml: tape conv invalid group refused")
    pool_out = [int(v) / 1e6 for v in out["pool_out"][0]]
    check(pool_out == [3.0, 5.0, 4.0, 6.0],
          "ml: tape maxpool forward", str(pool_out))
    pool_grad = [int(v) / 1e6 for v in out["pool_grad"][0]]
    # Ties route to the first maximum: (0,1)=3 before (0,2)=3
    # is in another window; window (0,0) max 3 at (0,1) and
    # (1,2) -- first is (0,1). Window (1,0) max 4 at (2,1)
    # before (3,0).
    expected_grad = [0, 1, 0, 0,
                     0, 0, 0, 2,
                     0, 3, 0, 0,
                     0, 0, 0, 4]
    check(pool_grad == [float(v) for v in expected_grad],
          "ml: tape maxpool grad first-max routing",
          str(pool_grad))


# --- ONNX ---------------------------------------------------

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


def attr_string(name, v):
    return field_str(1, name) + field_str(4, v) \
        + field_var(20, 3)


def node(op, inputs, outputs, attrs=()):
    body = b"".join(field_str(1, i) for i in inputs)
    body += b"".join(field_str(2, o) for o in outputs)
    body += field_str(4, op)
    body += b"".join(field_len(5, a) for a in attrs)
    return body


def model(nodes, initializers, output="Y"):
    graph = b"".join(field_len(1, n) for n in nodes)
    graph += field_str(2, "g")
    graph += b"".join(field_len(5, t) for t in initializers)
    graph += field_len(11, field_str(1, "X"))
    graph += field_len(12, field_str(1, output))
    return (field_var(1, 8) + field_len(7, graph)
            + field_len(8, field_var(2, 13)))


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
    fields = out["onnx"][0]
    ok, error = fields[0], fields[1]
    detail = fields[2] if len(fields) > 2 else ""
    shape = [int(v) for v in out["shape"][0]] \
        if out.get("shape") and out["shape"][0] else []
    data = np.array([int(v) / 1e6 for v in out["data"][0]]) \
        if out.get("data") and out["data"][0] else np.array([])
    return ok, int(error), detail, shape, data


def cubic_weight(t, a):
    t = abs(t)
    if t <= 1:
        return (a + 2) * t ** 3 - (a + 3) * t ** 2 + 1
    if t < 2:
        return a * t ** 3 - 5 * a * t ** 2 + 8 * a * t - 4 * a
    return 0.0


def resize_cubic_ref(x, out_shape, a=-0.75, ctm="half_pixel",
                     exclude_outside=0):
    coords = []
    for in_size, out_size in zip(x.shape, out_shape):
        scale = out_size / in_size
        axis = []
        for o in range(out_size):
            if ctm == "align_corners":
                axis.append(o * (in_size - 1) / (out_size - 1)
                            if out_size > 1 else 0.0)
            elif ctm == "asymmetric":
                axis.append(o / scale)
            else:
                axis.append((o + 0.5) / scale - 0.5)
        coords.append(axis)
    out = np.zeros(out_shape)
    for index in np.ndindex(*out_shape):
        total = 0.0
        weight_sum = 0.0
        # 4 taps per axis.
        tap_ranges = []
        for axis, o in enumerate(index):
            base = math.floor(coords[axis][o])
            tap_ranges.append(range(base - 1, base + 3))
        for taps in np.ndindex(*[4] * x.ndim):
            weight = 1.0
            src = []
            usable = True
            for axis, tap in enumerate(taps):
                i = tap_ranges[axis][tap]
                weight *= cubic_weight(
                    coords[axis][index[axis]] - i, a)
                if i < 0 or i >= x.shape[axis]:
                    if exclude_outside:
                        usable = False
                    i = min(max(i, 0), x.shape[axis] - 1)
                src.append(i)
            if usable and weight != 0:
                total += weight * x[tuple(src)]
                weight_sum += weight
        if exclude_outside and weight_sum > 0:
            total /= weight_sum
        out[index] = total
    return out


def onnx_checks(exe, tmp):
    rng = np.random.default_rng(11)
    x = rng.normal(size=(1, 1, 4, 4))
    sizes = tensor_i64("sizes", [4], [1, 1, 5, 7])
    roi = tensor_f32("roi", [8], [0.0] * 8)
    for label, attrs, kwargs in (
            ("cubic default", [attr_string("mode", "cubic")], {}),
            ("cubic a=-0.5 exclude",
             [attr_string("mode", "cubic"),
              attr_float("cubic_coeff_a", -0.5),
              attr_int("exclude_outside", 1)],
             {"a": -0.5, "exclude_outside": 1}),
            ("cubic align_corners",
             [attr_string("mode", "cubic"),
              attr_string("coordinate_transformation_mode",
                          "align_corners")],
             {"ctm": "align_corners"})):
        m = model([node("Resize", ["X", "roi", "", "sizes"],
                        ["Y"], attrs)], [roi, sizes])
        ok, err, detail, shape, data = onnx_result(
            run_onnx(exe, tmp, "resize_" + label.replace(" ", "_")
                     .replace("=", "").replace("-", "_"),
                     m, [1, 1, 4, 4], list(x.flatten())))
        expected = resize_cubic_ref(x, (1, 1, 5, 7), **kwargs)
        check(ok == "true" and shape == [1, 1, 5, 7]
              and np.allclose(data, expected.flatten(),
                              atol=2e-6),
              f"ml: onnx Resize {label} vs numpy",
              f"ok={ok} err={err} {detail} shape={shape} "
              f"maxerr="
              f"{np.max(np.abs(data - expected.flatten())) if data.size else 'none'}")
    x8 = rng.normal(size=(1, 2, 8, 8))
    sizes3 = tensor_i64("sizes", [4], [1, 2, 3, 3])
    m = model([node("Resize", ["X", "roi", "", "sizes"], ["Y"],
                    [attr_string("mode", "cubic")])],
              [roi, sizes3])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_cubic_down", m,
                 [1, 2, 8, 8], list(x8.flatten())))
    expected = resize_cubic_ref(x8, (1, 2, 3, 3))
    check(ok == "true" and shape == [1, 2, 3, 3]
          and np.allclose(data, expected.flatten(), atol=2e-6),
          "ml: onnx Resize cubic downscale vs numpy",
          f"ok={ok} err={err} {detail}")
    m = model([node("Resize", ["X", "roi", "", "sizes"], ["Y"],
                    [attr_string("mode", "cubic"),
                     attr_int("antialias", 1)])],
              [roi, sizes])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_antialias", m,
                 [1, 1, 4, 4], list(x.flatten())))
    check(ok == "false" and err == 5 and detail == "Resize",
          "ml: onnx Resize antialias still refused by name",
          f"ok={ok} err={err} {detail}")

    # Training-mode BatchNormalization.
    xb = rng.normal(size=(2, 3, 2, 2)) * 2 + 0.5
    scale = np.array([1.5, 0.5, 2.0])
    bias = np.array([0.1, -0.2, 0.3])
    mean = np.array([0.0, 1.0, -1.0])
    var = np.array([1.0, 4.0, 0.25])
    momentum, eps = 0.8, 1e-5
    inits = [tensor_f32("scale", [3], list(scale)),
             tensor_f32("bias", [3], list(bias)),
             tensor_f32("mean", [3], list(mean)),
             tensor_f32("var", [3], list(var))]
    batch_mean = xb.mean(axis=(0, 2, 3))
    batch_var = xb.var(axis=(0, 2, 3))
    count = xb.shape[0] * xb.shape[2] * xb.shape[3]
    unbiased = batch_var * count / (count - 1)
    expected_bn = {
        "Y": ((xb - batch_mean[None, :, None, None])
              / np.sqrt(batch_var[None, :, None, None] + eps)
              * scale[None, :, None, None]
              + bias[None, :, None, None]),
        "RM": momentum * mean + (1 - momentum) * batch_mean,
        "RV": momentum * var + (1 - momentum) * unbiased,
        "SM": batch_mean,
        "SIS": 1.0 / np.sqrt(batch_var + eps),
    }
    for output, expected in expected_bn.items():
        m = model([node(
            "BatchNormalization",
            ["X", "scale", "bias", "mean", "var"],
            ["Y", "RM", "RV", "SM", "SIS"],
            [attr_int("training_mode", 1),
             attr_float("momentum", momentum),
             attr_float("epsilon", eps)])],
            inits, output=output)
        ok, err, detail, shape, data = onnx_result(
            run_onnx(exe, tmp, f"bn_train_{output}", m,
                     [2, 3, 2, 2], list(xb.flatten())))
        check(ok == "true"
              and shape == list(expected.shape)
              and np.allclose(data, expected.flatten(),
                              atol=2e-6),
              f"ml: onnx BatchNorm training {output} vs numpy",
              f"ok={ok} err={err} {detail} shape={shape}")
    # Inference form unchanged.
    m = model([node(
        "BatchNormalization",
        ["X", "scale", "bias", "mean", "var"], ["Y"],
        [attr_float("epsilon", eps)])], inits)
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "bn_infer", m,
                 [2, 3, 2, 2], list(xb.flatten())))
    expected = ((xb - mean[None, :, None, None])
                / np.sqrt(var[None, :, None, None] + eps)
                * scale[None, :, None, None]
                + bias[None, :, None, None])
    check(ok == "true"
          and np.allclose(data, expected.flatten(), atol=2e-6),
          "ml: onnx BatchNorm inference unchanged",
          f"ok={ok} err={err} {detail}")
    # Per-channel count 1: no unbiased variance, refused.
    m = model([node(
        "BatchNormalization",
        ["X", "scale", "bias", "mean", "var"],
        ["Y", "RM", "RV", "SM", "SIS"],
        [attr_int("training_mode", 1)])], inits)
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "bn_train_one", m,
                 [1, 3, 1, 1], [1.0, 2.0, 3.0]))
    check(ok == "false" and err == 5
          and detail == "BatchNormalization",
          "ml: onnx BatchNorm training count=1 refused",
          f"ok={ok} err={err} {detail}")


# --- LSP ----------------------------------------------------

class LspClient:
    def __init__(self):
        self.proc = subprocess.Popen(
            [str(YEVC), "lsp"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE)
        self.next_id = 1

    def send(self, payload):
        body = json.dumps(payload).encode()
        self.proc.stdin.write(
            b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.proc.stdin.flush()

    def read_message(self):
        length = None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("lsp closed")
            line = line.strip()
            if not line:
                break
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        return json.loads(self.proc.stdout.read(length))

    def request(self, method, params):
        request_id = self.next_id
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": request_id,
                   "method": method, "params": params})
        while True:
            message = self.read_message()
            if message.get("id") == request_id:
                return message

    def notify(self, method, params):
        self.send({"jsonrpc": "2.0", "method": method,
                   "params": params})

    def close(self):
        try:
            self.request("shutdown", {})
            self.notify("exit", {})
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


LSP_LIB = """struct Point {
    x: Int,
    y: Int
}
struct Box<T> {
    value: T,
    tag: Int
}
struct Other {
    value: Int
}
fn make_box<T>(value: T) -> Box<T> {
    return Box { value: value, tag: 1 };
}
"""

LSP_MID = """import "lib.yev";
struct Crate<T> {
    item: Box<T>
}
fn make_crate<T>(value: T) -> Crate<T> {
    return Crate { item: make_box(value) };
}
"""

LSP_MAIN = """import "lib.yev";
import "mid.yev";
fn main() -> Int {
    let p = Point { x: 3, y: 4 };
    let b = make_box(p);
    let c = make_crate(p);
    let o = Other { value: 9 };
    return b.value.x + c.item.value.y + o.value;
}
"""

LSP_TYPING = """import "lib.yev";
fn main() -> Int {
    let b = make_box(Point { x: 1, y: 2 });
    println(b.
    return 0;
}
"""

LSP_SHADOW = """import "lib.yev";
struct Box {
    value: String
}
fn main() -> Int {
    let b = make_box(Point { x: 1, y: 2 });
    println(b.value);
    return 0;
}
"""

LSP_CYC_A = """import "cyc_b.yev";
struct Alpha {
    n: Int
}
fn make_alpha() -> Alpha {
    return Alpha { n: 1 };
}
"""

LSP_CYC_B = """import "cyc_a.yev";
fn use_alpha() -> Int {
    let a = make_alpha();
    return a.n;
}
"""


def pos_of(text, needle, occurrence=0):
    at = -1
    for _ in range(occurrence + 1):
        at = text.index(needle, at + 1)
    line = text.count("\n", 0, at)
    col = at - (text.rfind("\n", 0, at) + 1)
    return {"line": line, "character": col}


def hover_text(client, uri, position):
    result = client.request("textDocument/hover", {
        "textDocument": {"uri": uri},
        "position": position}).get("result") or {}
    contents = result.get("contents") or {}
    if isinstance(contents, dict):
        return contents.get("value", "")
    return str(contents)


def lsp_checks(tmp):
    files = {
        "lib.yev": LSP_LIB, "mid.yev": LSP_MID,
        "main.yev": LSP_MAIN, "typing.yev": LSP_TYPING,
        "shadow.yev": LSP_SHADOW,
        "cyc_a.yev": LSP_CYC_A, "cyc_b.yev": LSP_CYC_B,
    }
    uris = {}
    for name, text in files.items():
        path = tmp / name
        path.write_text(text)
        uris[name] = path.as_uri()
    client = LspClient()
    try:
        client.request("initialize", {
            "processId": None,
            "rootUri": tmp.as_uri(),
            "capabilities": {}})
        client.notify("initialized", {})
        for name, text in files.items():
            client.notify("textDocument/didOpen", {
                "textDocument": {
                    "uri": uris[name], "languageId": "yev",
                    "version": 1, "text": text}})
        main_uri = uris["main.yev"]
        # let b = make_box(p): imported generic fn types b.
        p = pos_of(LSP_MAIN, "let b")
        p["character"] += 4
        text = hover_text(client, main_uri, p)
        check("Box<Point>" in text,
              "lsp: cross-file let type from imported generic fn",
              text)
        p = pos_of(LSP_MAIN, "let c")
        p["character"] += 4
        text = hover_text(client, main_uri, p)
        check("Crate<Point>" in text,
              "lsp: transitive import let type", text)
        # b.value hover: substituted, from lib.
        p = pos_of(LSP_MAIN, "b.value")
        p["character"] += 2
        text = hover_text(client, main_uri, p)
        check("value: Point" in text,
              "lsp: cross-file member hover substituted", text)
        # Definition of b.value lands in lib.yev.
        definition = client.request(
            "textDocument/definition", {
                "textDocument": {"uri": main_uri},
                "position": p}).get("result") or {}
        if isinstance(definition, list):
            definition = definition[0] if definition else {}
        check(definition.get("uri") == uris["lib.yev"],
              "lsp: cross-file member definition in lib",
              str(definition))
        # c.item.value: transitive chain.
        p = pos_of(LSP_MAIN, "c.item.value")
        p["character"] += len("c.item.")
        text = hover_text(client, main_uri, p)
        check("value: Point" in text,
              "lsp: transitive member chain hover", text)
        # Inlay hints: inferred types + parameter names.
        hints = client.request("textDocument/inlayHint", {
            "textDocument": {"uri": main_uri},
            "range": {
                "start": {"line": 0, "character": 0},
                "end": {"line": 20, "character": 0}}})
        labels = [h.get("label", "")
                  for h in hints.get("result") or []]
        check(": Box<Point>" in labels
              and ": Crate<Point>" in labels,
              "lsp: cross-file inlay inferred types",
              str(labels))
        check("value:" in labels,
              "lsp: cross-file inlay parameter name",
              str(labels))
        # References/rename of Box.value: lib declaration
        # + b.value + c.item.value in main; o.value (Other)
        # excluded even though the name is shared.
        p = pos_of(LSP_LIB, "value: T")
        refs = client.request("textDocument/references", {
            "textDocument": {"uri": uris["lib.yev"]},
            "position": p,
            "context": {"includeDeclaration": True}})
        by_uri = {}
        for loc in refs.get("result") or []:
            by_uri.setdefault(loc["uri"], []).append(
                loc["range"]["start"]["line"])
        main_lines = sorted(by_uri.get(main_uri, []))
        expected_line = LSP_MAIN[:LSP_MAIN.index(
            "return b.value")].count("\n")
        check(by_uri.get(uris["lib.yev"]) is not None
              and main_lines == [expected_line, expected_line],
              "lsp: Box.value references attributed cross-file",
              str(by_uri))
        rename = client.request("textDocument/rename", {
            "textDocument": {"uri": uris["lib.yev"]},
            "position": p, "newName": "payload"})
        changes = (rename.get("result") or {}).get(
            "changes") or {}
        counts = {uri: len(edits)
                  for uri, edits in changes.items()}
        check(counts.get(main_uri) == 2
              and counts.get(uris["lib.yev"], 0) >= 1,
              "lsp: Box.value rename cross-file, Other excluded",
              str(counts))
        # Completion after b. while typing (unparseable).
        typing_uri = uris["typing.yev"]
        p = pos_of(LSP_TYPING, "println(b.")
        p["character"] += len("println(b.")
        completion = client.request(
            "textDocument/completion", {
                "textDocument": {"uri": typing_uri},
                "position": p})
        items = completion.get("result") or []
        if isinstance(items, dict):
            items = items.get("items") or []
        by_label = {i.get("label"): i for i in items}
        check("value" in by_label and "tag" in by_label
              and "Point" in str(
                  by_label["value"].get("detail", "")),
              "lsp: cross-file member completion mid-typing",
              str([i.get("label") for i in items][:20]))
        # Shadowing: a local Box wins over the imported one.
        p = pos_of(LSP_SHADOW, "b.value")
        p["character"] += 2
        text = hover_text(client, uris["shadow.yev"], p)
        check("value: String" in text,
              "lsp: local type shadows imported type", text)
        # Import cycle: inference terminates and resolves.
        p = pos_of(LSP_CYC_B, "a.n")
        p["character"] += 2
        text = hover_text(client, uris["cyc_b.yev"], p)
        check("n: Int" in text,
              "lsp: import cycle inference resolves", text)
    finally:
        client.close()


def example_checks(tmp):
    # Build the example in place (its imports are
    # relative to examples/).
    out_path = tmp / "closure14_example"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure14_stage123.yev"),
         "-o", str(out_path)],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 0,
          "example: builds", result.stdout + result.stderr)
    if result.returncode != 0:
        return
    text = run(out_path)
    print(text)
    fm = {}
    for line in text.splitlines():
        if line.startswith("vision:"):
            for part in line.replace(",", " ").split():
                if "=" in part:
                    pass
            words = line.replace(",", " ").split()
            for i, word in enumerate(words[:-2]):
                if words[i + 1] == "=":
                    fm[word] = words[i + 2]
    check(fm.get("found") == "true"
          and abs(int(fm.get("angle_milli", 0)) - 25000) <= 2500
          and abs(int(fm.get("scale_milli", 0)) - 1300) <= 40
          and abs(int(fm.get("dx", 99)) - 6) <= 2
          and abs(int(fm.get("dy", 99)) + 4) <= 2,
          "example: fourier-mellin estimate near truth", text)
    check("decode sample-exact = true" in text,
          "example: apodization decode exact", text)
    losses = [line for line in text.splitlines()
              if "cnn loss" in line]
    ok = False
    if losses:
        parts = losses[0].replace(",", " ").split()
        nums = [int(p) for p in parts
                if p.lstrip("-").isdigit()]
        ok = len(nums) >= 2 and nums[-1] < nums[-2]
    check(ok, "example: cnn tape loss decreases", text)


def main():
    if not YEVC.exists():
        print("build first: cargo build --release")
        return 2
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        source = (imp(tmp, "vision.yev")
                  + imp(tmp, "audio.yev")
                  + imp(tmp, "ml.yev") + PROBE)
        exe = build(source, tmp, "probe14")
        vision_checks(exe, tmp)
        audio_checks(exe, tmp)
        ml_tape_checks(exe)
        onnx_checks(exe, tmp)
        lsp_checks(tmp)
        example_checks(tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
