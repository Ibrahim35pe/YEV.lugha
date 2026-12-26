#!/usr/bin/env python3
"""Closure batch 15 track A (stages 1-3 remainders).

Stage 2: LSP pattern-binding hover types (generic struct
and enum-variant patterns, match guard, tuple-let,
if-let/while-let) and cross-file call/type hierarchy
(prepare into imports, incoming from importers with
shadowing, outgoing to imported callees, supertypes
resolved in imports, subtypes in importers) over
JSON-RPC against `yevc lsp`.
Stage 3: Lowe-geometry SIFT descriptors (matching a
Pillow-warped scene), exhaustive FLAC search (ffmpeg
decode sample-exact, never larger than apodization),
new ONNX ops (NumPy references, hand-encoded protobuf).
Studio: stop button job registry (a runaway program
stopped via /api/stop well before its timeout) and the
signing/build decision layer (/api/build-plan, secret
fields refused) against the real yev-studio server.
Blocked tracks are not touched: yev.net runtime
UTS #46/DNSSEC, yev.device/media.
"""
import json
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"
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
        capture_output=True, text=True, timeout=600)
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
        timeout=600)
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

fn vision_mode() -> Int {
    var a = vision_new(0, 0, 0);
    var b = vision_new(0, 0, 0);
    match vision_load_pgm(&arg(2)) {
        Some(img) => { a = img; },
        None => { println("vision load_a_failed"); }
    };
    match vision_load_pgm(&arg(3)) {
        Some(img) => { b = img; },
        None => { println("vision load_b_failed"); }
    };
    let qa = vision_sift_keypoints_refined(&a, 300, false);
    let ta = vision_sift_keypoints_refined(&b, 300, false);
    let qb = vision_sift_keypoints_refined_lowe(
        &a, 300, false);
    let tb = vision_sift_keypoints_refined_lowe(
        &b, 300, false);
    let plain = vision_match_keypoints_f(&qa, &ta, 750, true);
    let lowe = vision_match_keypoints_f(&qb, &tb, 750, true);
    print("vision ");
    print(qa.len()); print(" ");
    print(qb.len()); print(" ");
    print(plain.len()); print(" ");
    println(lowe.len());
    // Same detection, different descriptors: norm of the
    // strongest Lowe descriptor and its distance to the
    // plain descriptor at the same keypoint.
    if qa.len() > 0 && qb.len() > 0 {
        var norm = 0.0;
        var dist = 0.0;
        var i = 0;
        while i < 128 {
            norm = norm + qb[0].descriptor[i]
                * qb[0].descriptor[i];
            let d = qb[0].descriptor[i]
                - qa[0].descriptor[i];
            dist = dist + d * d;
            i = i + 1;
        }
        print("desc ");
        print(micro(vision_sqrt_float(norm)));
        print(" ");
        println(micro(vision_sqrt_float(dist)));
    }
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
    print("blocksizes");
    let sizes = audio_flac_exhaustive_blocksizes();
    var i = 0;
    while i < sizes.len() {
        print(" ");
        print(sizes[i]);
        i = i + 1;
    }
    println("");
    var kind = 0;
    while kind < 3 {
        let buf = audio_signal(kind);
        let apodized =
            audio_flac_encode_lpc_apodization(&buf);
        let exhaustive =
            audio_flac_encode_exhaustive(&buf);
        let base = dir + "/sig" + to_string(kind);
        write_file(&(base + ".flac"), &exhaustive);
        write_pcm(&(base + ".pcm"), &buf);
        print("audio ");
        print(kind); print(" ");
        print(apodized.len()); print(" ");
        print(exhaustive.len()); print(" ");
        println(buf.channels);
        if kind == 0 {
            let ogg_apod =
                audio_flac_encode_ogg_apodization(&buf);
            let ogg =
                audio_flac_encode_ogg_exhaustive(&buf);
            write_file(&(dir + "/sig0.ogg"), &ogg);
            print("ogg ");
            print(ogg_apod.len()); print(" ");
            println(ogg.len());
        }
        kind = kind + 1;
    }
    let bad = audio_buffer_new(0, 1);
    print("bad ");
    println(audio_flac_encode_exhaustive(&bad).len());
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
    // Outputs are the graph outputs in order; the probe
    // asks for up to three by name Y, Z, W.
    let names: List<String> = ["X"];
    let shapes: List<List<Int>> = [shape];
    let datas: List<List<Float>> = [data];
    let model = ml_onnx_parse(&bytes);
    let outs: List<String> = ["Y", "Z", "W"];
    var oi = 0;
    while oi < outs.len() {
        let result = ml_onnx_run_output(
            &model, &names, &shapes, &datas,
            &outs[oi]);
        print("onnx ");
        print(outs[oi]); print(" ");
        print(result.ok); print(" ");
        print(result.error); print(" ");
        println(result.detail);
        print("shape");
        i = 0;
        while i < result.shape.len() {
            print(" ");
            print(result.shape[i]);
            i = i + 1;
        }
        println("");
        print_micros("data", &result.data);
        oi = oi + 1;
    }
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "vision" {
        return vision_mode();
    }
    if mode == "audio" {
        return audio_mode();
    }
    if mode == "onnx" {
        return onnx_mode();
    }
    println("unknown mode");
    return 1;
}
'''


# --- vision -------------------------------------------------

def scene(n=160, seed=7):
    rng = np.random.default_rng(seed)
    img = np.zeros((n, n))
    yy, xx = np.mgrid[0:n, 0:n]
    for _ in range(60):
        cx, cy = rng.uniform(25, n - 25, 2)
        radius = rng.uniform(2, 7)
        img += 200 * np.exp(
            -((xx - cx) ** 2 + (yy - cy) ** 2)
            / (2 * radius ** 2))
    return np.clip(img, 0, 255)


def write_pgm(path, img):
    h, w = img.shape
    path.write_bytes(
        f"P5\n{w} {h}\n255\n".encode()
        + np.clip(img, 0, 255).astype(np.uint8).tobytes())


def vision_checks(exe, tmp):
    base = scene()
    # Rotate 20 degrees, scale 1.2, translate: Pillow
    # affine with the inverse mapping.
    pil = Image.fromarray(base.astype(np.uint8))
    angle = math.radians(20)
    scale = 1.2
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    # forward: p' = scale * R * (p - c) + c + t
    # inverse for Pillow: p = R^T (p' - c - t)/scale + c
    c = np.array([80.0, 80.0])
    t = np.array([5.0, -3.0])
    rot = np.array([[cos_a, -sin_a], [sin_a, cos_a]])
    inv = rot.T / scale
    offset = c - inv @ (c + t)
    moved = pil.transform(
        pil.size, Image.AFFINE,
        (inv[0, 0], inv[0, 1], offset[0],
         inv[1, 0], inv[1, 1], offset[1]),
        resample=Image.BILINEAR)
    write_pgm(tmp / "scene_a.pgm", base)
    write_pgm(tmp / "scene_b.pgm",
              np.asarray(moved, dtype=float))
    out = parse_kv(run(exe, "vision",
                       str(tmp / "scene_a.pgm"),
                       str(tmp / "scene_b.pgm")))
    q_plain, q_lowe, m_plain, m_lowe = (
        int(v) for v in out["vision"][0])
    check(q_plain == q_lowe and q_plain > 10,
          "vision: Lowe variant detects same keypoints",
          f"{out['vision']}")
    check(m_lowe >= 8,
          "vision: Lowe descriptors match warped scene",
          f"lowe={m_lowe} plain={m_plain}")
    check(m_lowe >= m_plain - 2,
          "vision: Lowe matching not worse than plain",
          f"lowe={m_lowe} plain={m_plain}")
    norm, dist = (int(v) / 1e6 for v in out["desc"][0])
    check(abs(norm - 1.0) < 0.01,
          "vision: Lowe descriptor unit norm", f"{norm}")
    check(dist > 0.01,
          "vision: Lowe descriptor differs from plain",
          f"{dist}")


# --- audio --------------------------------------------------

def audio_checks(exe, tmp):
    out = parse_kv(run(exe, "audio", str(tmp)))
    check(out["blocksizes"][0] ==
          ["4096", "512", "1024", "2048", "8192",
           "16384"],
          "audio: exhaustive block sizes named",
          f"{out.get('blocksizes')}")
    strictly = False
    for kind in range(3):
        fields = out["audio"][kind]
        apodized, exhaustive = int(fields[1]), int(fields[2])
        channels = int(fields[3])
        check(exhaustive <= apodized,
              f"audio: exhaustive never larger (kind {kind})",
              f"{exhaustive} vs {apodized}")
        strictly = strictly or exhaustive < apodized
        decoded = subprocess.run(
            ["ffmpeg", "-v", "error", "-i",
             str(tmp / f"sig{kind}.flac"),
             "-f", "s16le", "-ac", str(channels),
             "-ar", "44100", "-"],
            capture_output=True, timeout=120)
        expected = (tmp / f"sig{kind}.pcm").read_bytes()
        check(decoded.returncode == 0
              and decoded.stdout == expected,
              f"audio: ffmpeg decodes exhaustive FLAC "
              f"sample-exact (kind {kind})")
    check(strictly,
          "audio: exhaustive strictly smaller somewhere")
    ogg_apod, ogg_exh = (int(v) for v in out["ogg"][0])
    check(ogg_exh <= ogg_apod,
          "audio: exhaustive Ogg never larger",
          f"{ogg_exh} vs {ogg_apod}")
    decoded = subprocess.run(
        ["ffmpeg", "-v", "error", "-i",
         str(tmp / "sig0.ogg"), "-f", "s16le",
         "-ac", "1", "-ar", "44100", "-"],
        capture_output=True, timeout=120)
    check(decoded.returncode == 0
          and decoded.stdout ==
          (tmp / "sig0.pcm").read_bytes(),
          "audio: ffmpeg decodes exhaustive Ogg-FLAC "
          "sample-exact")
    check(out["bad"][0] == ["0"],
          "audio: invalid buffer encodes as empty")


# --- onnx ---------------------------------------------------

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


def attr_ints(name, values):
    body = field_str(1, name)
    body += b"".join(field_var(8, v) for v in values)
    return body + field_var(20, 7)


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


def model(nodes, initializers, outputs=("Y",)):
    graph = b"".join(field_len(1, n) for n in nodes)
    graph += field_str(2, "g")
    graph += b"".join(field_len(5, t) for t in initializers)
    graph += field_len(11, field_str(1, "X"))
    for output in outputs:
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
    out = parse_kv(run(exe, "onnx", str(model_path),
                       str(spec_path)))
    results = {}
    for fields, shape_fields, data_fields in zip(
            out["onnx"], out["shape"], out["data"]):
        results[fields[0]] = (
            fields[1] == "true", int(fields[2]),
            fields[3] if len(fields) > 3 else "",
            [int(v) for v in shape_fields],
            np.array([int(v) / 1e6 for v in data_fields]))
    return results


def expect_onnx(exe, tmp, name, model_bytes, shape, data,
                expected, label, tol=2e-5):
    results = run_onnx(exe, tmp, name, model_bytes,
                       shape, data)
    ok, error, detail, out_shape, out_data = results["Y"]
    expected = np.asarray(expected, dtype=float)
    good = (ok and out_shape == list(expected.shape)
            and out_data.size == expected.size
            and np.allclose(out_data, expected.ravel(),
                            atol=tol, rtol=1e-4))
    check(good, label,
          f"ok={ok} err={error} {detail} "
          f"shape={out_shape} data={out_data} "
          f"want {expected.shape} {expected.ravel()}")
    return results


def onnx_checks(exe, tmp):
    from math import erf
    x = np.array([[-1.5, -0.5, 0.0, 0.5, 1.5, 2.5]])
    flat = x.ravel().tolist()
    shape = list(x.shape)

    def single(op, attrs=(), inits=(), inputs=("X",),
               outputs=("Y",)):
        return model([node(op, list(inputs),
                           list(outputs), attrs)],
                     list(inits), outputs)

    expect_onnx(exe, tmp, "erf", single("Erf"), shape,
                flat, np.vectorize(erf)(x), "onnx: Erf")
    expect_onnx(
        exe, tmp, "gelu", single("Gelu"), shape, flat,
        0.5 * x * (1 + np.vectorize(erf)(x / math.sqrt(2))),
        "onnx: Gelu exact")
    expect_onnx(
        exe, tmp, "gelu_tanh",
        single("Gelu", [attr_string("approximate",
                                    "tanh")]),
        shape, flat,
        0.5 * x * (1 + np.tanh(
            math.sqrt(2 / math.pi)
            * (x + 0.044715 * x ** 3))),
        "onnx: Gelu tanh approximation")
    expect_onnx(
        exe, tmp, "elu",
        single("Elu", [attr_float("alpha", 2.0)]),
        shape, flat,
        np.where(x > 0, x, 2.0 * (np.exp(x) - 1)),
        "onnx: Elu alpha")
    expect_onnx(
        exe, tmp, "selu", single("Selu"), shape, flat,
        1.0507009873554805 * np.where(
            x > 0, x,
            1.673263192176818 * (np.exp(x) - 1)),
        "onnx: Selu defaults")
    expect_onnx(
        exe, tmp, "hardsigmoid", single("HardSigmoid"),
        shape, flat, np.clip(0.2 * x + 0.5, 0, 1),
        "onnx: HardSigmoid")
    expect_onnx(
        exe, tmp, "softplus", single("Softplus"),
        shape, flat, np.log1p(np.exp(x)),
        "onnx: Softplus")
    expect_onnx(
        exe, tmp, "mish", single("Mish"), shape, flat,
        x * np.tanh(np.log1p(np.exp(x))), "onnx: Mish")
    expect_onnx(
        exe, tmp, "floorceil",
        model([node("Floor", ["X"], ["F"]),
               node("Ceil", ["X"], ["C"]),
               node("Add", ["F", "C"], ["Y"])], []),
        shape, flat, np.floor(x) + np.ceil(x),
        "onnx: Floor/Ceil")
    rounds = np.array([[0.5, 1.5, 2.5, -0.5, -1.5, 3.4]])
    expect_onnx(
        exe, tmp, "round", single("Round"), shape,
        rounds.ravel().tolist(), np.round(rounds),
        "onnx: Round half-to-even")
    expect_onnx(
        exe, tmp, "sign", single("Sign"), shape, flat,
        np.sign(x), "onnx: Sign")
    expect_onnx(
        exe, tmp, "trig",
        model([node("Sin", ["X"], ["S"]),
               node("Cos", ["X"], ["C"]),
               node("Mul", ["S", "C"], ["Y"])], []),
        shape, flat, np.sin(x) * np.cos(x),
        "onnx: Sin/Cos")
    expect_onnx(
        exe, tmp, "sinhcosh",
        model([node("Sinh", ["X"], ["S"]),
               node("Cosh", ["X"], ["C"]),
               node("Div", ["S", "C"], ["Y"])], []),
        shape, flat, np.tanh(x), "onnx: Sinh/Cosh")
    expect_onnx(
        exe, tmp, "reciprocal", single("Reciprocal"),
        shape, (x + 3).ravel().tolist(), 1.0 / (x + 3),
        "onnx: Reciprocal")

    a = np.arange(6, dtype=float).reshape(2, 3) - 2
    b = np.array([[1.0, -1.0, 4.0]])
    expect_onnx(
        exe, tmp, "minmax",
        model([node("Min", ["X", "B", "C"], ["M"]),
               node("Max", ["X", "B"], ["N"]),
               node("Add", ["M", "N"], ["Y"])],
              [tensor_f32("B", [1, 3], b.ravel()),
               tensor_f32("C", [1], [0.5])]),
        [2, 3], a.ravel().tolist(),
        np.minimum(np.minimum(a, b), 0.5)
        + np.maximum(a, b),
        "onnx: Min/Max variadic broadcast")

    cube = np.arange(24, dtype=float).reshape(2, 3, 4) % 7 - 3
    expect_onnx(
        exe, tmp, "reducemax",
        single("ReduceMax",
               [attr_ints("axes", [1]),
                attr_int("keepdims", 0)]),
        list(cube.shape), cube.ravel().tolist(),
        cube.max(axis=1), "onnx: ReduceMax axes input/attr")
    expect_onnx(
        exe, tmp, "reduceprod",
        single("ReduceProd",
               [attr_ints("axes", [0, 2])]),
        list(cube.shape), cube.ravel().tolist(),
        cube.prod(axis=(0, 2), keepdims=True),
        "onnx: ReduceProd")
    expect_onnx(
        exe, tmp, "reducel2",
        single("ReduceL2", [attr_ints("axes", [2]),
                            attr_int("keepdims", 0)]),
        list(cube.shape), cube.ravel().tolist(),
        np.sqrt((cube ** 2).sum(axis=2)),
        "onnx: ReduceL2")
    expect_onnx(
        exe, tmp, "reducel1_noop",
        single("ReduceL1",
               [attr_int("noop_with_empty_axes", 1)]),
        list(cube.shape), cube.ravel().tolist(), cube,
        "onnx: Reduce noop_with_empty_axes")
    expect_onnx(
        exe, tmp, "argmax",
        single("ArgMax", [attr_int("axis", 1),
                          attr_int("keepdims", 0)]),
        list(cube.shape), cube.ravel().tolist(),
        cube.argmax(axis=1), "onnx: ArgMax")
    ties = np.array([[1.0, 3.0, 3.0, 2.0]])
    expect_onnx(
        exe, tmp, "argmin_last",
        single("ArgMin",
               [attr_int("axis", 1),
                attr_int("select_last_index", 1)]),
        [1, 4], ties.ravel().tolist(),
        np.array([[0.0]]), "onnx: ArgMin select_last")
    expect_onnx(
        exe, tmp, "argmax_last",
        single("ArgMax",
               [attr_int("axis", 1),
                attr_int("select_last_index", 1)]),
        [1, 4], ties.ravel().tolist(),
        np.array([[2.0]]), "onnx: ArgMax select_last")

    results = expect_onnx(
        exe, tmp, "split",
        model([node("Split", ["X", "S"], ["Y", "Z"],
                    [attr_int("axis", 1)])],
              [tensor_i64("S", [2], [1, 2])],
              ("Y", "Z")),
        [2, 3], a.ravel().tolist(), a[:, :1],
        "onnx: Split first output")
    ok, _, _, zshape, zdata = results["Z"]
    check(ok and zshape == [2, 2]
          and np.allclose(zdata, a[:, 1:].ravel()),
          "onnx: Split second output via named run",
          f"{zshape} {zdata}")
    expect_onnx(
        exe, tmp, "tile",
        model([node("Tile", ["X", "R"], ["Y"])],
              [tensor_i64("R", [2], [2, 3])]),
        [2, 3], a.ravel().tolist(), np.tile(a, (2, 3)),
        "onnx: Tile")
    expect_onnx(
        exe, tmp, "expand",
        model([node("Expand", ["X", "S"], ["Y"])],
              [tensor_i64("S", [3], [4, 2, 3])]),
        [1, 3], b.ravel().tolist(),
        np.broadcast_to(b, (4, 2, 3)),
        "onnx: Expand prepend + stretch")
    expect_onnx(
        exe, tmp, "cumsum",
        model([node("CumSum", ["X", "A"], ["Y"],
                    [attr_int("exclusive", 1),
                     attr_int("reverse", 1)])],
              [tensor_i64("A", [], [1])]),
        [2, 3], a.ravel().tolist(),
        np.array([[a[i, 1] + a[i, 2], a[i, 2], 0.0]
                  for i in range(2)]),
        "onnx: CumSum exclusive reverse")

    img = np.arange(2 * 8 * 4 * 4,
                    dtype=float).reshape(2, 8, 4, 4)
    for mode in ("DCR", "CRD"):
        block = 2
        n, c, h, w = img.shape
        if mode == "DCR":
            ref = img.reshape(
                n, block, block, c // 4, h, w)
            ref = ref.transpose(0, 3, 4, 1, 5, 2)
        else:
            ref = img.reshape(
                n, c // 4, block, block, h, w)
            ref = ref.transpose(0, 1, 4, 2, 5, 3)
        ref = ref.reshape(n, c // 4, h * block, w * block)
        expect_onnx(
            exe, tmp, f"d2s_{mode.lower()}",
            single("DepthToSpace",
                   [attr_int("blocksize", block),
                    attr_string("mode", mode)]),
            list(img.shape), img.ravel().tolist(), ref,
            f"onnx: DepthToSpace {mode}")
    expect_onnx(
        exe, tmp, "s2d",
        single("SpaceToDepth",
               [attr_int("blocksize", 2)]),
        [1, 2, 4, 4],
        np.arange(32, dtype=float).tolist(),
        np.arange(32, dtype=float).reshape(1, 2, 2, 2, 2, 2)
        .transpose(0, 1, 3, 5, 2, 4).reshape(1, 8, 2, 2),
        "onnx: SpaceToDepth")

    nchw = np.random.default_rng(3).normal(
        size=(2, 3, 2, 2))
    scale = np.array([1.0, 2.0, 0.5])
    bias = np.array([0.1, -0.2, 0.3])
    mean = nchw.mean(axis=(2, 3), keepdims=True)
    var = nchw.var(axis=(2, 3), keepdims=True)
    expect_onnx(
        exe, tmp, "instnorm",
        model([node("InstanceNormalization",
                    ["X", "S", "B"], ["Y"],
                    [attr_float("epsilon", 1e-5)])],
              [tensor_f32("S", [3], scale),
               tensor_f32("B", [3], bias)]),
        list(nchw.shape), nchw.ravel().tolist(),
        (nchw - mean) / np.sqrt(var + 1e-5)
        * scale[None, :, None, None]
        + bias[None, :, None, None],
        "onnx: InstanceNormalization", tol=1e-4)

    rows = np.random.default_rng(4).normal(size=(2, 3, 4))
    lmean = rows.mean(axis=-1, keepdims=True)
    lvar = rows.var(axis=-1, keepdims=True)
    results = expect_onnx(
        exe, tmp, "layernorm",
        model([node("LayerNormalization",
                    ["X", "S", "B"], ["Y", "Z", "W"],
                    [attr_int("axis", -1),
                     attr_float("epsilon", 1e-5)])],
              [tensor_f32("S", [4], [1, 2, 1, 0.5]),
               tensor_f32("B", [4], [0, 0.1, 0, -0.1])],
              ("Y", "Z", "W")),
        list(rows.shape), rows.ravel().tolist(),
        (rows - lmean) / np.sqrt(lvar + 1e-5)
        * np.array([1, 2, 1, 0.5])
        + np.array([0, 0.1, 0, -0.1]),
        "onnx: LayerNormalization", tol=1e-4)
    ok, _, _, zshape, zdata = results["Z"]
    check(ok and zshape == [2, 3, 1]
          and np.allclose(zdata, lmean.ravel(),
                          atol=1e-4),
          "onnx: LayerNormalization mean output",
          f"{zshape} {zdata}")
    ok, _, _, wshape, wdata = results["W"]
    check(ok and wshape == [2, 3, 1]
          and np.allclose(
              wdata, (1 / np.sqrt(lvar + 1e-5)).ravel(),
              atol=1e-4),
          "onnx: LayerNormalization inv-std output",
          f"{wshape} {wdata}")

    expect_onnx(
        exe, tmp, "cast_int",
        single("Cast", [attr_int("to", 7)]),
        shape, flat, np.trunc(x),
        "onnx: Cast to int64 truncates")
    expect_onnx(
        exe, tmp, "cast_bool",
        single("Cast", [attr_int("to", 9)]),
        shape, flat, (x != 0).astype(float),
        "onnx: Cast to bool")
    results = run_onnx(
        exe, tmp, "cast_string",
        single("Cast", [attr_int("to", 8)]),
        shape, flat)
    check(not results["Y"][0] and results["Y"][1] == 5,
          "onnx: Cast to string refused by name",
          f"{results['Y']}")
    expect_onnx(
        exe, tmp, "shape_op",
        single("Shape", [attr_int("start", 1)]),
        [2, 3, 4], np.zeros(24).tolist(),
        np.array([3.0, 4.0]), "onnx: Shape start")
    expect_onnx(
        exe, tmp, "size_op", single("Size"),
        [2, 3, 4], np.zeros(24).tolist(),
        np.array(24.0), "onnx: Size")

    topk_in = np.array([[5.0, 1.0, 4.0, 2.0],
                        [0.0, 9.0, 9.0, 3.0]])
    results = expect_onnx(
        exe, tmp, "topk",
        model([node("TopK", ["X", "K"], ["Y", "Z"],
                    [attr_int("axis", 1)])],
              [tensor_i64("K", [1], [2])],
              ("Y", "Z")),
        [2, 4], topk_in.ravel().tolist(),
        np.array([[5.0, 4.0], [9.0, 9.0]]),
        "onnx: TopK values")
    ok, _, _, zshape, zdata = results["Z"]
    check(ok and zshape == [2, 2]
          and np.allclose(zdata, [0, 2, 1, 2]),
          "onnx: TopK indices (ties lower first)",
          f"{zshape} {zdata}")
    expect_onnx(
        exe, tmp, "gather_elements",
        model([node("GatherElements", ["X", "I"], ["Y"],
                    [attr_int("axis", 1)])],
              [tensor_i64("I", [2, 2], [2, 0, 1, 1])]),
        [2, 4], topk_in.ravel().tolist(),
        np.array([[4.0, 5.0], [9.0, 9.0]]),
        "onnx: GatherElements")
    results = run_onnx(
        exe, tmp, "unknown_op", single("NoSuchOp15"),
        shape, flat)
    check(not results["Y"][0] and results["Y"][1] == 3,
          "onnx: unknown op still refused closed",
          f"{results['Y']}")


# --- lsp ----------------------------------------------------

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


PATTERN_SRC = """struct Point { x: Int, y: Int }
struct Box<T> { value: T, tag: Int }
enum Wrap<T> { Full(T), Empty }
fn main() -> Int {
    let b = Box { value: Point { x: 1, y: 2 }, tag: 3 };
    let w: Wrap<Point> = Wrap::Full(Point { x: 5, y: 6 });
    let opt: Option<Point> = Option::Some(
        Point { x: 7, y: 8 });
    var total = 0;
    match b {
        Box { value, tag } => {
            total = total + value.x + tag;
        }
    };
    match w {
        Full(p) => { total = total + p.y; },
        Empty => {}
    };
    if let Some(q) = opt {
        total = total + q.x;
    }
    while let Some(r) = opt {
        total = total + r.y;
        break;
    }
    match opt {
        Some(s) if s.x > 0 => { total = total + s.y; },
        _ => {}
    };
    let (first, second) = (Point { x: 9, y: 10 }, 42);
    return total + first.x + second;
}
"""

HIER_LIB = """class Shape {
    fn area(self: &Self) -> Int { return 0; }
}
fn helper(n: Int) -> Int { return n * 2; }
fn compute(n: Int) -> Int { return helper(n) + 1; }
"""

HIER_MAIN = """import "lib.yev";
class Circle extends Shape {
    fn area(self: &Self) -> Int { return 3; }
}
fn caller() -> Int { return compute(4); }
fn main() -> Int { return caller(); }
"""

HIER_SHADOW = """import "lib.yev";
fn compute(n: Int) -> Int { return n; }
fn shadow_caller() -> Int { return compute(1); }
class Shape {
    fn area(self: &Self) -> Int { return 9; }
}
class Square extends Shape {
    fn area(self: &Self) -> Int { return 4; }
}
"""


def lsp_checks(tmp):
    client = LspClient()
    try:
        root_uri = tmp.as_uri()
        client.request("initialize", {
            "rootUri": root_uri, "capabilities": {}})
        client.notify("initialized", {})

        def open_doc(name, text):
            path = tmp / name
            path.write_text(text)
            uri = path.as_uri()
            client.notify("textDocument/didOpen", {
                "textDocument": {
                    "uri": uri, "languageId": "yev",
                    "version": 1, "text": text}})
            return uri

        pattern_uri = open_doc("pattern.yev", PATTERN_SRC)
        for needle, want, label in [
                ("value.x", "match binding value: Point",
                 "generic struct pattern binding"),
                ("p.y", "match binding p: Point",
                 "generic enum variant binding"),
                ("q.x", "binding q: Point",
                 "if-let binding"),
                ("r.y", "binding r: Point",
                 "while-let binding"),
                ("s.x", "match binding s: Point",
                 "match guard binding"),
                ("s.y", "match binding s: Point",
                 "match arm binding"),
                ("first.x", "let first: Point",
                 "tuple-let binding"),
                ("second;", "let second: Int",
                 "tuple-let second binding")]:
            text = hover_text(
                client, pattern_uri,
                pos_of(PATTERN_SRC, needle))
            check(want in text, f"lsp hover: {label}",
                  f"got {text!r}")

        lib_uri = open_doc("lib.yev", HIER_LIB)
        main_uri = open_doc("main.yev", HIER_MAIN)
        shadow_uri = open_doc("shadow.yev", HIER_SHADOW)

        def prepare(method, uri, text, needle):
            return client.request(method, {
                "textDocument": {"uri": uri},
                "position": pos_of(text, needle)}
            ).get("result")

        # Prepare at a use site in the importer resolves
        # the imported declaration.
        items = prepare(
            "textDocument/prepareCallHierarchy",
            main_uri, HIER_MAIN, "compute(4)")
        check(items and items[0]["uri"] == lib_uri
              and items[0]["name"] == "compute",
              "lsp hierarchy: prepare call into import",
              f"{items}")
        compute_item = items[0]
        incoming = client.request(
            "callHierarchy/incomingCalls",
            {"item": compute_item}).get("result") or []
        from_names = sorted(
            (entry["from"]["name"],
             entry["from"]["uri"].rsplit("/", 1)[-1])
            for entry in incoming)
        check(from_names == [("caller", "main.yev")],
              "lsp hierarchy: incoming from importer, "
              "shadow file skipped",
              f"{from_names}")
        outgoing = client.request(
            "callHierarchy/outgoingCalls",
            {"item": compute_item}).get("result") or []
        to_names = [(entry["to"]["name"],
                     entry["to"]["uri"]
                     .rsplit("/", 1)[-1])
                    for entry in outgoing]
        check(to_names == [("helper", "lib.yev")],
              "lsp hierarchy: outgoing in declaring file",
              f"{to_names}")

        # Outgoing from a local caller reaches the
        # imported callee.
        items = prepare(
            "textDocument/prepareCallHierarchy",
            main_uri, HIER_MAIN, "caller() -> Int")
        outgoing = client.request(
            "callHierarchy/outgoingCalls",
            {"item": items[0]}).get("result") or []
        to_names = [(entry["to"]["name"],
                     entry["to"]["uri"]
                     .rsplit("/", 1)[-1])
                    for entry in outgoing]
        check(to_names == [("compute", "lib.yev")],
              "lsp hierarchy: outgoing to imported callee",
              f"{to_names}")

        # Type hierarchy across files.
        items = prepare(
            "textDocument/prepareTypeHierarchy",
            main_uri, HIER_MAIN, "Circle extends")
        check(items and items[0]["name"] == "Circle",
              "lsp hierarchy: prepare type local",
              f"{items}")
        supers = client.request(
            "typeHierarchy/supertypes",
            {"item": items[0]}).get("result") or []
        check(len(supers) == 1
              and supers[0]["name"] == "Shape"
              and supers[0]["uri"] == lib_uri,
              "lsp hierarchy: supertype resolved in import",
              f"{supers}")
        subtypes = client.request(
            "typeHierarchy/subtypes",
            {"item": supers[0]}).get("result") or []
        sub_names = sorted(
            (entry["name"],
             entry["uri"].rsplit("/", 1)[-1])
            for entry in subtypes)
        check(sub_names == [("Circle", "main.yev")],
              "lsp hierarchy: subtypes in importers, "
              "shadow type skipped",
              f"{sub_names}")
        # Prepare type at the use site in the importer.
        items = prepare(
            "textDocument/prepareTypeHierarchy",
            main_uri, HIER_MAIN, "extends Shape")
        # pos_of finds "extends"; move onto Shape.
        pos = pos_of(HIER_MAIN, "Shape {")
        items = client.request(
            "textDocument/prepareTypeHierarchy", {
                "textDocument": {"uri": main_uri},
                "position": pos}).get("result")
        check(items and items[0]["uri"] == lib_uri,
              "lsp hierarchy: prepare type into import",
              f"{items}")
    finally:
        client.close()


# --- studio -------------------------------------------------

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def studio_checks(tmp):
    if not STUDIO.exists():
        check(False, "studio: binary built",
              f"missing {STUDIO} (cargo build "
              "--manifest-path studio/Cargo.toml)")
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--host", "127.0.0.1",
         "--port", str(port), "--no-registry",
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 30
        while True:
            try:
                with urllib.request.urlopen(
                        base + "/api/health",
                        timeout=2) as response:
                    if response.status == 200:
                        break
            except Exception:
                if time.time() > deadline:
                    raise RuntimeError("studio did not start")
                time.sleep(0.1)

        def post(path, payload, headers=None):
            request = urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type":
                         "application/json",
                         **(headers or {})},
                method="POST")
            try:
                with urllib.request.urlopen(
                        request, timeout=60) as response:
                    return response.status, json.loads(
                        response.read())
            except urllib.error.HTTPError as err:
                return err.code, json.loads(err.read())

        # Build-plan decision layer.
        status, plan = post("/api/build-plan", {
            "platform": "android", "profile": "release",
            "sdk_present": True, "ndk_present": True,
            "bundletool_present": True,
            "application_id": "com.example.app",
            "signing": {"mode": "auto",
                        "keystore_present": True,
                        "alias_present": True}})
        check(status == 200 and plan["ready"]
              and plan["artifact"] == "aab"
              and plan["signing_mode"]
              == "release-keystore"
              and any("build_android_app.py"
                      in step["command"]
                      for step in plan["steps"]),
              "studio: android release plan ready",
              f"{status} {plan}")
        status, plan = post("/api/build-plan", {
            "platform": "android", "profile": "release",
            "sdk_present": True, "ndk_present": True})
        codes = [b["code"] for b in plan["blockers"]]
        check(status == 200 and not plan["ready"]
              and "release-keystore" in codes,
              "studio: android release without keystore "
              "blocked", f"{codes}")
        status, plan = post("/api/build-plan", {
            "platform": "ios", "profile": "release",
            "host_os": "linux"})
        codes = [b["code"] for b in plan["blockers"]]
        check(not plan["ready"] and "macos-host" in codes,
              "studio: ios on linux blocked, not simulated",
              f"{codes}")
        status, plan = post("/api/build-plan", {
            "platform": "desktop", "profile": "debug"})
        check(plan["ready"]
              and plan["signing_mode"] == "none",
              "studio: desktop plan ready", f"{plan}")
        status, plan = post("/api/build-plan", {
            "platform": "android",
            "signing": {"keystore_password": "hunter2"}})
        check(status == 400
              and "never accepts passwords"
              in plan.get("error", ""),
              "studio: secret field refused",
              f"{status} {plan}")
        status, plan = post("/api/build-plan", {
            "platform": "amiga"})
        check(status == 400,
              "studio: unknown platform refused")

        # Stop button: runaway program stopped via
        # /api/stop well before the 5s run timeout.
        result = {}

        def run_loop():
            started = time.time()
            status, data = post(
                "/api/run",
                {"source":
                 "fn main() -> Int { loop { } "
                 "return 0; }"},
                headers={"X-Yev-Job": "check15-stop"})
            result["status"] = status
            result["data"] = data
            result["elapsed"] = time.time() - started

        thread = threading.Thread(target=run_loop)
        thread.start()
        # Wait until the job is registered, then stop it.
        deadline = time.time() + 30
        stopped = False
        while time.time() < deadline:
            with urllib.request.urlopen(
                    base + "/api/jobs", timeout=5) as resp:
                jobs = json.loads(resp.read())["jobs"]
            if "check15-stop" in jobs:
                status, data = post(
                    "/api/stop", {"job": "check15-stop"})
                stopped = data.get("stopped") is True
                break
            time.sleep(0.05)
        thread.join(timeout=60)
        check(stopped, "studio: stop accepted for job")
        check(result.get("data", {}).get("stopped") is True
              and result["data"].get("timed_out") is False,
              "studio: run reports stopped, not timed out",
              f"{result}")
        check(result.get("elapsed", 99) < 4.5,
              "studio: stop lands before run timeout",
              f"elapsed={result.get('elapsed')}")
        status, data = post("/api/stop",
                            {"job": "no-such-job"})
        check(status == 200
              and data.get("stopped") is False,
              "studio: stopping unknown job is a no-op")
        with urllib.request.urlopen(
                base + "/api/jobs", timeout=5) as resp:
            jobs = json.loads(resp.read())["jobs"]
        check("check15-stop" not in jobs,
              "studio: finished job deregistered")
        with urllib.request.urlopen(base + "/",
                                    timeout=5) as resp:
            html = resp.read().decode()
        check('id="btn-stop"' in html
              and 'id="btn-build-plan"' in html,
              "studio: UI has stop and build-plan buttons")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


def example_checks(tmp):
    exe = build(
        (ROOT / "examples" / "closure15_a.yev")
        .read_text().replace(
            '"../std/', f'"{ROOT}/std/'),
        tmp, "closure15_a_example")
    out = run(exe)
    print(out)
    check("lowe keypoints" in out and "matches" in out,
          "example: lowe matching runs")
    fields = out.splitlines()[1].split()
    check(int(fields[4]) <= int(fields[2]),
          "example: exhaustive flac not larger",
          out)
    check("erf(0.5) x1000000 520500" in out,
          "example: erf value", out)


def main():
    if not YEVC.exists():
        print(f"missing {YEVC}; cargo build --release")
        return 1
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        source = (imp(tmp, "vision.yev")
                  + imp(tmp, "audio.yev")
                  + imp(tmp, "ml.yev") + PROBE)
        exe = build(source, tmp, "closure15_a_probe")
        vision_checks(exe, tmp)
        audio_checks(exe, tmp)
        onnx_checks(exe, tmp)
        lsp_checks(tmp)
        studio_checks(tmp)
        example_checks(tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks "
          "passed")
    if FAILURES:
        print("failures:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
