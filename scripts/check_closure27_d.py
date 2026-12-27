#!/usr/bin/env python3
"""Closure batch 27 track D (stage 3 remainders).

Vision descriptor spacing (canonical Lowe geometry),
MP3/AAC frame index + gapless + MP4 container (PCM
synthesis still not claimed), FLAC libFLAC search
(full window/order/precision cross product), ML
higher derivatives (double backward, scalar+tensor),
ONNX training_info execution, ONNX Cast-to-string
shortest round-trip digits and bool true/false.
Oracles: NumPy astype(str), analytic derivatives,
hand-encoded ONNX protobuf with a Python SGD
simulation, embedded ffmpeg-generated MP3/ADTS/M4A
fixtures (sine 0.5s 44.1kHz stereo), FLAC decode
round-trip + size monotonicity. No new std units
(118). Blocked tracks untouched. Sequential; scratch
under target/check-tmp unless TMPDIR is set.
"""
import base64
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))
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


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900)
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
        timeout=900)
    if result.returncode != 0:
        raise RuntimeError(
            f"run {exe} {args} failed:\n"
            f"{result.stdout}{result.stderr}")
    return result.stdout


def parse_kv(out):
    kv = {}
    for line in out.strip().splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            kv[key.strip()] = value.strip()
    return kv


# ---------- ONNX protobuf encoding ----------
def varint(n):
    n &= (1 << 64) - 1
    out = b""
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out += bytes([byte | 0x80])
        else:
            out += bytes([byte])
            return out


def tag(field, wire):
    return varint((field << 3) | wire)


def ld(field, payload):
    if isinstance(payload, str):
        payload = payload.encode()
    return tag(field, 2) + varint(len(payload)) + payload


def vi(field, value):
    return tag(field, 0) + varint(value)


def tensor(name, dims, dtype, raw=b"", ints=None):
    out = b""
    for d in dims:
        out += vi(1, d)
    out += vi(2, dtype)
    if ints is not None:
        out += ld(7, b"".join(varint(v) for v in ints))
    out += ld(8, name)
    if raw:
        out += ld(9, raw)
    return out


def ftensor(name, dims, values):
    return tensor(name, dims, 1,
                  struct.pack(f"<{len(values)}f", *values))


def dtensor(name, dims, values):
    return tensor(name, dims, 11,
                  struct.pack(f"<{len(values)}d", *values))


def node(op, inputs, outputs, attrs=(), domain=None):
    out = b""
    for i in inputs:
        out += ld(1, i)
    for o in outputs:
        out += ld(2, o)
    out += ld(4, op)
    for a in attrs:
        out += ld(5, a)
    if domain:
        out += ld(7, domain)
    return out


def attr_int(name, value):
    return ld(1, name) + vi(3, value) + vi(20, 2)


def graph(nodes, inits, inputs, outputs):
    out = b""
    for n in nodes:
        out += ld(1, n)
    out += ld(2, "g")
    for t in inits:
        out += ld(5, t)
    for i in inputs:
        out += ld(11, ld(1, i))
    for o in outputs:
        out += ld(12, ld(1, o))
    return out


def model(graph_bytes, extra=b""):
    return (vi(1, 8) + ld(7, graph_bytes)
            + ld(8, vi(2, 18)) + extra)


ML_PROBE = r"""
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn read_all(path: String) -> String {
    match read_file(&path) {
        Ok(v) => { return v; },
        Err(e) => { return ""; }
    };
}

fn print_micros(label: String, xs: &List<Float>) -> Unit {
    print(label);
    print("=");
    var i = 0;
    while i < xs.len() {
        if i > 0 { print(","); }
        print(micro(xs[i]));
        i = i + 1;
    }
    println("");
}

fn cast_mode() -> Int {
    let bytes = read_all(arg(2));
    let parsed = ml_onnx_parse(&bytes);
    print("parse_ok=");
    println(parsed.ok);
    var names: List<String> = ["x"];
    var shapes: List<List<Int>> = [[2]];
    var datas: List<List<Float>> = [[0.1, 0.3333333333333333]];
    let r = ml_onnx_run_output(
        &parsed, &names, &shapes, &datas, &"out");
    print("ok=");
    println(r.ok);
    print("error=");
    println(r.error);
    print("is_string=");
    println(r.is_string);
    print("strings=");
    var i = 0;
    while i < r.strings.len() {
        if i > 0 { print("|"); }
        print(r.strings[i]);
        i = i + 1;
    }
    println("");
    return 0;
}

fn train_mode() -> Int {
    let bytes = read_all(arg(2));
    let parsed = ml_onnx_parse(&bytes);
    print("training_count=");
    println(parsed.training_info_count);
    var names: List<String> = ["x"];
    var shapes: List<List<Int>> = [[2]];
    var datas: List<List<Float>> = [[3.0, 5.0]];
    let steps = ml_onnx_parse_decimal(&arg(3));
    let r = ml_onnx_training_run(
        &parsed, &names, &shapes, &datas, steps, &"w");
    print("ok=");
    println(r.ok);
    print("error=");
    println(r.error);
    print("detail=");
    println(r.detail);
    print("steps_done=");
    println(r.steps_done);
    print_micros("w", &r.data);
    if r.names.len() > 0 {
        print("param0=");
        println(r.names[0]);
        print_micros("param0_data", &r.datas[0]);
    }
    // Inference still runs the main graph.
    let inf = ml_onnx_run_output(
        &parsed, &names, &shapes, &datas, &"y");
    print("infer_ok=");
    println(inf.ok);
    print_micros("y", &inf.data);
    return 0;
}

fn higher_mode() -> Int {
    // f(x,y) = x^3*y + exp(x*y) + sin(x) - log(y)
    var tape = ml_tape_new();
    let x = ml_tape_var(&mut tape, 0.7);
    let y = ml_tape_var(&mut tape, 1.3);
    let x3 = ml_tape_pow(&mut tape, x, 3.0);
    let t1 = ml_tape_mul(&mut tape, x3, y);
    let xy = ml_tape_mul(&mut tape, x, y);
    let t2 = ml_tape_exp(&mut tape, xy);
    let t3 = ml_tape_sin(&mut tape, x);
    let t4 = ml_tape_log(&mut tape, y);
    let s1 = ml_tape_add(&mut tape, t1, t2);
    let s2 = ml_tape_add(&mut tape, s1, t3);
    let f = ml_tape_sub(&mut tape, s2, t4);
    print("f=");
    println(micro(ml_tape_value(&tape, f)));
    let ok = ml_tape_backward(&mut tape, f);
    print("backward_ok=");
    println(ok);
    var grads: List<Float> = [ml_tape_grad(&tape, x),
        ml_tape_grad(&tape, y)];
    print_micros("grad", &grads);
    var wrts: List<Int> = [x, y];
    let hess = ml_tape_hessian(&mut tape, f, &wrts);
    print_micros("hess0", &hess[0]);
    print_micros("hess1", &hess[1]);
    var vec: List<Float> = [0.3, 0.0 - 0.8];
    let hv = ml_tape_hessian_vector(
        &mut tape, f, &wrts, &vec);
    print_micros("hv", &hv);
    // Third derivatives: differentiate the gradient
    // node for x again.
    let adj = ml_tape_gradient_nodes(&mut tape, f);
    print("adj_len=");
    println(adj.len());
    var unit: List<Float> = [1.0, 0.0];
    let third = ml_tape_hessian_vector(
        &mut tape, adj[x], &wrts, &unit);
    print_micros("third_x", &third);

    // Tensor: loss = sum((A x - b)^2) + sum(exp(x))
    var tt = ml_tt_new();
    var xshape: List<Int> = [2];
    var xdata: List<Float> = [0.5, 0.0 - 1.2];
    let tx = ml_tt_var(&mut tt, &xshape, &xdata);
    var ashape: List<Int> = [2, 2];
    var adata: List<Float> = [1.0, 2.0, 0.0 - 0.5, 3.0];
    let ta = ml_tt_const(&mut tt, &ashape, &adata);
    var bdata: List<Float> = [0.3, 0.0 - 0.7];
    let tb = ml_tt_const(&mut tt, &xshape, &bdata);
    let ax = ml_tt_matmul(&mut tt, ta,
        ml_tt_reshape(&mut tt, tx, &[2, 1]));
    let diff = ml_tt_sub(&mut tt,
        ml_tt_reshape(&mut tt, ax, &xshape), tb);
    let sq = ml_tt_mul(&mut tt, diff, diff);
    let loss1 = ml_tt_sum(&mut tt, sq);
    let loss2 = ml_tt_sum(&mut tt,
        ml_tt_exp(&mut tt, tx));
    let loss = ml_tt_add(&mut tt, loss1, loss2);
    var twrts: List<Int> = [tx];
    var tvec: List<List<Float>> = [[0.4, 0.0 - 0.9]];
    let thv = ml_tt_hessian_vector(
        &mut tt, loss, &twrts, &tvec);
    print("thv_len=");
    println(thv.len());
    if thv.len() > 0 {
        print_micros("thv", &thv[0]);
    }

    // Tensor softmax: loss = sum(softmax(z) * c)
    var st = ml_tt_new();
    var zshape: List<Int> = [3];
    var zdata: List<Float> = [0.2, 1.1, 0.0 - 0.6];
    let z = ml_tt_var(&mut st, &zshape, &zdata);
    var cdata: List<Float> = [1.0, 0.0 - 2.0, 0.5];
    let c = ml_tt_const(&mut st, &zshape, &cdata);
    let sm = ml_tt_softmax(&mut st, z, 0);
    let sloss = ml_tt_sum(&mut st,
        ml_tt_mul(&mut st, sm, c));
    var swrts: List<Int> = [z];
    var svec: List<List<Float>> = [[0.7, 0.0 - 0.2, 1.3]];
    let shv = ml_tt_hessian_vector(
        &mut st, sloss, &swrts, &svec);
    if shv.len() > 0 {
        print_micros("shv", &shv[0]);
    }

    // Broadcast: loss = sum((x * w)^2), w shape [1]
    var bt = ml_tt_new();
    var bxshape: List<Int> = [3];
    var bxdata: List<Float> = [1.5, 0.0 - 0.5, 2.0];
    let bx = ml_tt_var(&mut bt, &bxshape, &bxdata);
    var bwshape: List<Int> = [1];
    var bwdata: List<Float> = [0.8];
    let bw = ml_tt_var(&mut bt, &bwshape, &bwdata);
    let prod = ml_tt_mul(&mut bt, bx, bw);
    let bloss = ml_tt_sum(&mut bt,
        ml_tt_mul(&mut bt, prod, prod));
    var bwrts: List<Int> = [bx, bw];
    var bvec: List<List<Float>> = [
        [0.1, 0.2, 0.0 - 0.3], [0.6]];
    let bhv = ml_tt_hessian_vector(
        &mut bt, bloss, &bwrts, &bvec);
    if bhv.len() == 2 {
        print_micros("bhv_x", &bhv[0]);
        print_micros("bhv_w", &bhv[1]);
    }

    // Conv adjoint graph: refused, not guessed.
    var ct = ml_tt_new();
    var cshape: List<Int> = [1, 1, 3, 3];
    var cdata2: List<Float> = [1.0, 2.0, 3.0, 4.0,
        5.0, 6.0, 7.0, 8.0, 9.0];
    let cx = ml_tt_var(&mut ct, &cshape, &cdata2);
    var kshape: List<Int> = [1, 1, 2, 2];
    var kdata: List<Float> = [0.5, 0.25, 0.125, 1.0];
    let ck = ml_tt_var(&mut ct, &kshape, &kdata);
    let conv = ml_tt_conv2d(&mut ct, cx, ck,
        1, 1, 0, 0, 1, 1, 1);
    let closs = ml_tt_sum(&mut ct, conv);
    let cadj = ml_tt_gradient_nodes(&mut ct, closs);
    print("conv_adj_len=");
    println(cadj.len());
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "cast" {
        return cast_mode();
    }
    if mode == "train" {
        return train_mode();
    }
    return higher_mode();
}
"""

AUDIO_PROBE = r"""
fn read_all(path: String) -> String {
    match read_file(&path) {
        Ok(v) => { return v; },
        Err(e) => { return ""; }
    };
}

fn index_mode() -> Int {
    let data = read_all(arg(2));
    let index = audio_codec_frame_index(&data);
    print("ok=");
    println(index.ok);
    print("format=");
    println(index.format);
    print("sample_rate=");
    println(index.sample_rate);
    print("channels=");
    println(index.channels);
    print("profile=");
    println(index.profile);
    print("frames=");
    println(index.offsets.len());
    print("total_samples=");
    println(index.total_samples);
    print("delay=");
    println(index.delay);
    print("padding=");
    println(index.padding);
    print("trimmed=");
    println(audio_frame_index_trimmed_samples(&index));
    print("reason=");
    println(index.reason);
    if index.offsets.len() > 0 {
        print("first_offset=");
        println(index.offsets[0]);
        print("first_length=");
        println(index.lengths[0]);
        let last = index.offsets.len() - 1;
        print("last_end=");
        println(index.offsets[last]
            + index.lengths[last]);
    }
    let decision = audio_codec_decide(&data);
    print("decide_ok=");
    println(decision.ok);
    print("supported_decode=");
    println(decision.supported_decode);
    return 0;
}

fn mp4_mode() -> Int {
    let data = read_all(arg(2));
    let info = audio_mp4_inspect(&data);
    print("ok=");
    println(info.ok);
    print("reason=");
    println(info.reason);
    print("codec=");
    println(info.codec);
    print("sample_rate=");
    println(info.sample_rate);
    print("channels=");
    println(info.channels);
    print("object_type=");
    println(info.object_type);
    print("max_bitrate=");
    println(info.max_bitrate);
    print("avg_bitrate=");
    println(info.avg_bitrate);
    print("sample_count=");
    println(info.sample_count);
    print("timescale=");
    println(info.timescale);
    print("duration_ms=");
    println(info.duration_ms);
    print("data_bytes=");
    println(info.data_bytes);
    return 0;
}

fn flac_mode() -> Int {
    // Deterministic mono signal: two sines + LCG
    // noise, 2048 frames at 44100 Hz.
    var buf = audio_buffer_new(44100, 1);
    var state = 123456789;
    var i = 0;
    while i < 2048 {
        state = (state * 1103515245 + 12345)
            & 2147483647;
        let noise = state % 4001 - 2000;
        let t = toFloat(i) / 44100.0;
        let left = toInt(12000.0
            * audio_sin(6.283185307179586 * 440.0 * t)
            + 5000.0
            * audio_sin(6.283185307179586 * 1320.0 * t))
            + noise;
        let right = toInt(9000.0
            * audio_sin(6.283185307179586 * 554.0 * t
                + 0.7)) - noise;
        buf.samples.push(audio_clamp_sample(
            left + right / 2));
        i = i + 1;
    }
    let exhaustive = audio_flac_encode_lpc_apodization(&buf);
    print("exhaustive_len=");
    println(exhaustive.len());
    let search = audio_flac_encode_libflac_search(&buf);
    print("search_len=");
    println(search.len());
    match audio_flac_decode(&search) {
        Some(decoded) => {
            print("roundtrip_frames=");
            println(audio_frames(&decoded));
            var same = decoded.samples.len()
                == buf.samples.len();
            var j = 0;
            while same && j < buf.samples.len() {
                if decoded.samples[j] != buf.samples[j] {
                    same = false;
                }
                j = j + 1;
            }
            print("roundtrip_same=");
            println(same);
        },
        None => {
            println("roundtrip_frames=-1");
            println("roundtrip_same=false");
        }
    };
    if arg_count() >= 3 {
        let wrote_wav = write_file(&arg(2),
            &audio_wav_encode(&buf));
        let wrote_flac = write_file(&arg(3), &search);
        print("wrote=");
        println(wrote_wav && wrote_flac);
    }
    let ogg = audio_flac_encode_ogg_libflac_search(&buf);
    print("ogg_len=");
    println(ogg.len());
    match audio_flac_decode_ogg(&ogg) {
        Some(decoded) => {
            print("ogg_frames=");
            println(audio_frames(&decoded));
        },
        None => {
            println("ogg_frames=-1");
        }
    };
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "index" {
        return index_mode();
    }
    if mode == "mp4" {
        return mp4_mode();
    }
    return flac_mode();
}
"""

VISION_PROBE = r"""
fn scene(dx: Int, dy: Int) -> VisionImage {
    var img = vision_new(96, 96, 30);
    // Deterministic blobs / corners at varied places.
    var blobs: List<List<Int>> = [
        [18, 20, 9, 220], [55, 16, 7, 180],
        [74, 42, 11, 240], [30, 58, 8, 160],
        [62, 74, 10, 210], [16, 80, 6, 190],
        [84, 82, 7, 150], [44, 38, 5, 255]];
    var b = 0;
    while b < blobs.len() {
        let cx = blobs[b][0] + dx;
        let cy = blobs[b][1] + dy;
        let r = blobs[b][2];
        let v = blobs[b][3];
        var y = cy - r;
        while y <= cy + r {
            var x = cx - r;
            while x <= cx + r {
                let ddx = x - cx;
                let ddy = y - cy;
                if ddx * ddx + ddy * ddy <= r * r
                        && x >= 0 && y >= 0
                        && x < 96 && y < 96 {
                    let fall = v - (ddx * ddx
                        + ddy * ddy) * 120 / (r * r);
                    let ok = vision_set(
                        &mut img, x, y, fall);
                }
                x = x + 1;
            }
            y = y + 1;
        }
        b = b + 1;
    }
    return img;
}

fn descriptors(points: &List<VisionKeypointF>)
        -> List<List<Float>> {
    var out: List<List<Float>> = [];
    var i = 0;
    while i < points.len() {
        var copy: List<Float> = [];
        var j = 0;
        while j < points[i].descriptor.len() {
            copy.push(points[i].descriptor[j]);
            j = j + 1;
        }
        out.push(copy);
        i = i + 1;
    }
    return out;
}

fn main() -> Int {
    print("spacing_milli=");
    println(vision_sift_descriptor_spacing_milli(1600));
    print("window_milli=");
    println(vision_sift_descriptor_window_milli(1600));
    let img = scene(0, 0);
    let moved = scene(3, 0 - 2);
    let canonical = vision_sift_keypoints_canonical(
        &img, 200);
    print("canonical_count=");
    println(canonical.len());
    let canonical_moved =
        vision_sift_keypoints_canonical(&moved, 200);
    print("canonical_moved_count=");
    println(canonical_moved.len());
    if canonical.len() > 0 {
        var norm = 0.0;
        var i = 0;
        while i < canonical[0].descriptor.len() {
            norm = norm + canonical[0].descriptor[i]
                * canonical[0].descriptor[i];
            i = i + 1;
        }
        print("descriptor_len=");
        println(canonical[0].descriptor.len());
        print("descriptor_norm_milli=");
        println(toInt(vision_sqrt_float(norm)
            * 1000.0 + 0.5));
    }
    let matches = vision_match_descriptor_vectors(
        &descriptors(&canonical),
        &descriptors(&canonical_moved), 750, true);
    print("matches=");
    println(matches.len());
    let legacy = vision_sift_keypoints(&img, 200);
    print("legacy_count=");
    println(legacy.len());
    let checked = vision_sift_keypoints_spacing_checked(
        &img, 200, 750);
    print("checked_count=");
    println(checked.len());
    let bad = vision_sift_keypoints_spacing_checked(
        &img, 200, 100);
    print("bad_spacing_count=");
    println(bad.len());
    let bad_refined =
        vision_sift_keypoints_refined_spacing_checked(
            &img, 200, true, 5000);
    print("bad_refined_count=");
    println(bad_refined.len());
    return 0;
}
"""

# ffmpeg-generated fixtures: sine 440 Hz, 0.5 s,
# 44.1 kHz stereo; MP3 libmp3lame 128k, AAC 96k.
MP3_B64 = (
    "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"
    "OH2YQ4E5gVAtmEQFXldAyt0D96wMOeACJrUBzTYGGKgbVuBpn4BI4FBy8DXjQGkIGTOgZsKBgCYC4QBgMGEfBEgAFEgDGwGDAYTB"
    "vMDY0QcOiBu74DAMBQYM6G3gHABoi4hPQXPB8w6g1d+LLBuwWAi4YoE6GgauI4QsHxHBlg+L+IUEoEQGMEoDgJQUAMgxDhCxiWBZ"
    "xiaDlf8iwrQZglxlBwDvIAOAcZQJk1JomSdMiiTrFEiv/yCDNmRODNmxgOeT6BAyLpk2RcumJFSdMSKkVWTJFZiRWY//83MyLlf/"
    "//8iqSyZTEFNRTMuMTAwVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVV//uSZP+ABYRrQQV9AAIAAA0goAABINHZFBnqAAAAADSDAAAAVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVUxBTUUzLjEw"
    "MFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVf/7kmRAj/AAAGkHAAAIAAANIOAAAQAAAaQAAAAg"
    "AAA0gAAABFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV"
    "VVVVVVVVVVVVVVVVVVU=")
AAC_B64 = (
    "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"
    "wHv7+/v7kMnx8fHxmCff39/cAD4PkAAAOA==")
M4A_B64 = (
    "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"
    "Ni4xMDA=")


def micros(values):
    return ",".join(str(int(round(v * 1_000_000)))
                    for v in values)


def close_micros(got, values, tol=3):
    if got is None:
        return False
    parts = [int(p) for p in got.split(",") if p != ""]
    if len(parts) != len(values):
        return False
    return all(abs(p - round(v * 1_000_000)) <= tol
               for p, v in zip(parts, values))


def cast_model(tmp, exe, name, model_bytes):
    path = tmp / f"{name}.onnx"
    path.write_bytes(model_bytes)
    return parse_kv(run(exe, "cast", str(path)))


def main():
    check(len(list((ROOT / "std").glob("*.yev"))) == 118,
          "std.units_118")
    parent = os.environ.get("TMPDIR")
    if not parent:
        parent = str(ROOT / "target" / "check-tmp")
        Path(parent).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        tmp = Path(td)
        ml_exe = build(imp(tmp, "ml.yev") + ML_PROBE,
                       tmp, "ml_probe")
        audio_exe = build(imp(tmp, "audio.yev")
                          + AUDIO_PROBE, tmp, "audio_probe")
        vision_exe = build(imp(tmp, "vision.yev")
                           + VISION_PROBE, tmp,
                           "vision_probe")

        # ---- Cast-to-string / bool ----
        bool_init = tensor("b", [3], 9, ints=[1, 0, 1])
        kv = cast_model(tmp, ml_exe, "bool_cast", model(
            graph([node("Cast", ["b"], ["out"],
                        [attr_int("to", 8)])],
                  [bool_init], [], ["out"])))
        check(kv.get("strings") == "true|false|true",
              "onnx.cast.bool_initializer", str(kv))

        kv = cast_model(tmp, ml_exe, "less_cast", model(
            graph([node("Less", ["a", "c"], ["lt"]),
                   node("Cast", ["lt"], ["out"],
                        [attr_int("to", 8)])],
                  [ftensor("a", [3], [1.0, 5.0, 2.0]),
                   ftensor("c", [3], [2.0, 5.0, 1.0])],
                  [], ["out"])))
        check(kv.get("strings") == "true|false|false",
              "onnx.cast.bool_comparison", str(kv))

        f32_values = [0.1, 1.0 / 3.0, 42.0, 1234567.0,
                      1e20, 0.00001, -0.5, 2.5]
        kv = cast_model(tmp, ml_exe, "f32_cast", model(
            graph([node("Cast", ["b"], ["out"],
                        [attr_int("to", 8)])],
                  [ftensor("b", [len(f32_values)],
                           f32_values)],
                  [], ["out"])))
        expect = "|".join(
            np.array(f32_values, dtype=np.float32)
            .astype(str))
        check(kv.get("strings") == expect,
              "onnx.cast.float32_shortest",
              f"{kv.get('strings')} != {expect}")

        f64_values = [0.1, 1.0 / 3.0, 42.0, 1e16, 1e15,
                      0.0001, 0.00001,
                      123456789.123456789, 2.5, -7.0,
                      5e-324, 1.7976931348623157e308]
        kv = cast_model(tmp, ml_exe, "f64_cast", model(
            graph([node("Cast", ["b"], ["out"],
                        [attr_int("to", 8)])],
                  [dtensor("b", [len(f64_values)],
                           f64_values)],
                  [], ["out"])))
        expect = "|".join(
            np.array(f64_values, dtype=np.float64)
            .astype(str))
        check(kv.get("strings") == expect,
              "onnx.cast.float64_shortest",
              f"{kv.get('strings')} != {expect}")

        kv = cast_model(tmp, ml_exe, "int_cast", model(
            graph([node("Cast", ["b"], ["out"],
                        [attr_int("to", 8)])],
                  [tensor("b", [3], 7,
                          ints=[42, (1 << 64) - 7, 0])],
                  [], ["out"])))
        check(kv.get("strings") == "42|-7|0",
              "onnx.cast.int64", str(kv))

        # Cast double input -> float32 -> string: the
        # intermediate rounding and type must carry.
        kv = cast_model(tmp, ml_exe, "chain_cast", model(
            graph([node("Cast", ["x"], ["f"],
                        [attr_int("to", 1)]),
                   node("Cast", ["f"], ["out"],
                        [attr_int("to", 8)])],
                  [], ["x"], ["out"])))
        expect = "|".join(
            np.array([0.1, 1.0 / 3.0], dtype=np.float32)
            .astype(str))
        check(kv.get("strings") == expect,
              "onnx.cast.float32_chain",
              f"{kv.get('strings')} != {expect}")

        kv = cast_model(tmp, ml_exe, "bool_chain", model(
            graph([node("Cast", ["x"], ["f"],
                        [attr_int("to", 9)]),
                   node("Cast", ["f"], ["out"],
                        [attr_int("to", 8)])],
                  [], ["x"], ["out"])))
        check(kv.get("strings") == "true|true",
              "onnx.cast.bool_chain", str(kv))

        # ---- higher derivatives ----
        kv = parse_kv(run(ml_exe, "higher"))
        x, y = 0.7, 1.3
        f = x ** 3 * y + math.exp(x * y) + math.sin(x) \
            - math.log(y)
        gx = 3 * x ** 2 * y + y * math.exp(x * y) \
            + math.cos(x)
        gy = x ** 3 + x * math.exp(x * y) - 1.0 / y
        hxx = 6 * x * y + y ** 2 * math.exp(x * y) \
            - math.sin(x)
        hxy = 3 * x ** 2 + math.exp(x * y) \
            + x * y * math.exp(x * y)
        hyy = x ** 2 * math.exp(x * y) + 1.0 / y ** 2
        check(close_micros(kv.get("f"), [f]),
              "ml.higher.f", str(kv))
        check(close_micros(kv.get("grad"), [gx, gy]),
              "ml.higher.grad", str(kv))
        check(close_micros(kv.get("hess0"), [hxx, hxy]),
              "ml.higher.hess_row_x", str(kv))
        check(close_micros(kv.get("hess1"), [hxy, hyy]),
              "ml.higher.hess_row_y", str(kv))
        hv = [hxx * 0.3 - hxy * 0.8,
              hxy * 0.3 - hyy * 0.8]
        check(close_micros(kv.get("hv"), hv),
              "ml.higher.hessian_vector", str(kv))
        fxxx = 6 * y + y ** 3 * math.exp(x * y) \
            - math.cos(x)
        fyxx = 6 * x + 2 * y * math.exp(x * y) \
            + x * y ** 2 * math.exp(x * y)
        check(close_micros(kv.get("third_x"),
                           [fxxx, fyxx], tol=5),
              "ml.higher.third_derivative", str(kv))

        a_mat = np.array([[1.0, 2.0], [-0.5, 3.0]])
        tx = np.array([0.5, -1.2])
        thess = 2 * a_mat.T @ a_mat \
            + np.diag(np.exp(tx))
        thv = thess @ np.array([0.4, -0.9])
        check(close_micros(kv.get("thv"), list(thv)),
              "ml.higher.tensor_matmul", str(kv))

        z = np.array([0.2, 1.1, -0.6])
        s = np.exp(z) / np.exp(z).sum()
        cvec = np.array([1.0, -2.0, 0.5])
        jac = np.diag(s) - np.outer(s, s)
        v = np.array([0.7, -0.2, 1.3])
        ds = jac @ v
        shv = ds * (cvec - s @ cvec) - s * (ds @ cvec)
        check(close_micros(kv.get("shv"), list(shv)),
              "ml.higher.tensor_softmax", str(kv))

        bx = np.array([1.5, -0.5, 2.0])
        bw = 0.8
        bhv_x = 2 * bw ** 2 * np.array([0.1, 0.2, -0.3]) \
            + 4 * bw * bx * 0.6
        bhv_w = [4 * bw * bx @ np.array([0.1, 0.2, -0.3])
                 + 2 * (bx @ bx) * 0.6]
        check(close_micros(kv.get("bhv_x"), list(bhv_x)),
              "ml.higher.tensor_broadcast_x", str(kv))
        check(close_micros(kv.get("bhv_w"), bhv_w),
              "ml.higher.tensor_broadcast_w", str(kv))
        check(kv.get("conv_adj_len") == "0",
              "ml.higher.conv_refused", str(kv))

        # ---- training execution ----
        init_graph = graph(
            [node("Identity", ["w0"], ["w_init"])],
            [ftensor("w0", [2], [0.0, 0.0])],
            [], ["w_init"])
        algo_graph = graph(
            [node("Mul", ["w", "x"], ["pred"]),
             node("Sub", ["pred", "target"], ["diff"]),
             node("Mul", ["diff", "x"], ["grad"]),
             node("Mul", ["grad", "lr"], ["step"]),
             node("Sub", ["w", "step"], ["w_new"])],
            [ftensor("target", [2], [6.0, 10.0]),
             ftensor("lr", [1], [0.02])],
            ["x", "w"], ["w_new"])
        entry = lambda k, v: ld(1, k) + ld(2, v)
        training_info = (
            ld(1, init_graph) + ld(2, algo_graph)
            + ld(3, entry("w", "w_new"))
            + ld(4, entry("w", "w_init")))
        train_bytes = model(
            graph([node("Identity", ["w"], ["y"])],
                  [ftensor("w", [2], [1.0, 1.0])],
                  [], ["y"]),
            extra=ld(10, training_info))
        path = tmp / "train.onnx"
        path.write_bytes(train_bytes)
        kv = parse_kv(run(ml_exe, "train", str(path), "0"))
        check(kv.get("ok") == "true"
              and close_micros(kv.get("w"), [0.0, 0.0]),
              "onnx.train.initialization", str(kv))
        kv = parse_kv(run(ml_exe, "train", str(path),
                          "100"))
        w = np.zeros(2)
        for _ in range(100):
            w = w - 0.02 * (w * np.array([3.0, 5.0])
                            - np.array([6.0, 10.0])) \
                * np.array([3.0, 5.0])
        check(kv.get("ok") == "true"
              and kv.get("steps_done") == "100"
              and close_micros(kv.get("w"), list(w)),
              "onnx.train.sgd_100_steps",
              f"{kv} vs {w}")
        check(kv.get("param0") == "w"
              and close_micros(kv.get("param0_data"),
                               list(w)),
              "onnx.train.updated_params", str(kv))
        check(kv.get("infer_ok") == "true"
              and close_micros(kv.get("y"), [1.0, 1.0]),
              "onnx.train.inference_unchanged", str(kv))

        no_train = model(graph(
            [node("Identity", ["w"], ["y"])],
            [ftensor("w", [2], [1.0, 1.0])], [], ["y"]))
        path.write_bytes(no_train)
        kv = parse_kv(run(ml_exe, "train", str(path), "5"))
        check(kv.get("ok") == "false"
              and kv.get("error") == "3",
              "onnx.train.absent_fails_closed", str(kv))

        preview_algo = graph(
            [node("Adam", ["w"], ["w_new"],
                  domain="ai.onnx.preview.training")],
            [], ["w"], ["w_new"])
        preview_info = (ld(2, preview_algo)
                        + ld(3, entry("w", "w_new")))
        path.write_bytes(model(
            graph([node("Identity", ["w"], ["y"])],
                  [ftensor("w", [2], [1.0, 1.0])],
                  [], ["y"]),
            extra=ld(10, preview_info)))
        kv = parse_kv(run(ml_exe, "train", str(path), "1"))
        check(kv.get("ok") == "false"
              and kv.get("error") == "3"
              and kv.get("detail") == "Adam",
              "onnx.train.preview_op_fails_closed",
              str(kv))

        # ---- MP3 / AAC / MP4 ----
        mp3 = base64.b64decode(MP3_B64)
        aac = base64.b64decode(AAC_B64)
        m4a = base64.b64decode(M4A_B64)
        (tmp / "tone.mp3").write_bytes(mp3)
        (tmp / "tone.aac").write_bytes(aac)
        (tmp / "tone.m4a").write_bytes(m4a)
        kv = parse_kv(run(audio_exe, "index",
                          str(tmp / "tone.mp3")))
        check(kv.get("ok") == "true"
              and kv.get("format") == "1"
              and kv.get("sample_rate") == "44100"
              and kv.get("channels") == "2"
              and kv.get("frames") == "22"
              and kv.get("total_samples") == "24192"
              and kv.get("delay") == "576"
              and kv.get("padding") == "1566"
              and kv.get("trimmed") == "22050"
              and kv.get("last_end") == str(len(mp3)),
              "audio.mp3.frame_index_gapless", str(kv))
        # Superseded by closure29-a: MP3 Layer III PCM
        # synthesis now decodes here.
        check(kv.get("supported_decode") == "true",
              "audio.mp3.pcm_decodes", str(kv))
        kv = parse_kv(run(audio_exe, "index",
                          str(tmp / "tone.aac")))
        frames = int(kv.get("frames", "0"))
        check(kv.get("ok") == "true"
              and kv.get("format") == "2"
              and kv.get("sample_rate") == "44100"
              and kv.get("channels") == "2"
              and kv.get("profile") == "1"
              and frames > 0
              and int(kv.get("total_samples", "0"))
                  == frames * 1024
              and kv.get("last_end") == str(len(aac)),
              "audio.aac.frame_index", str(kv))
        # Superseded by closure batch 28 track B: AAC-LC
        # PCM synthesis is implemented and verified
        # against ffmpeg fixtures there.
        check(kv.get("supported_decode") == "true",
              "audio.aac.pcm_decodable", str(kv))
        (tmp / "bad.mp3").write_bytes(mp3[:len(mp3) - 10])
        kv = parse_kv(run(audio_exe, "index",
                          str(tmp / "bad.mp3")))
        check(kv.get("ok") == "false",
              "audio.mp3.truncated_fails_closed", str(kv))
        kv = parse_kv(run(audio_exe, "mp4",
                          str(tmp / "tone.m4a")))
        check(kv.get("ok") == "true"
              and kv.get("codec") == "mp4a"
              and kv.get("sample_rate") == "44100"
              and kv.get("channels") == "2"
              and kv.get("object_type") == "64"
              and int(kv.get("sample_count", "0")) > 0
              and int(kv.get("duration_ms", "0")) > 400
              and int(kv.get("avg_bitrate", "0")) > 0,
              "audio.mp4.aac_container", str(kv))

        # ---- FLAC libFLAC search ----
        kv = parse_kv(run(audio_exe, "flac",
                          str(tmp / "signal.wav"),
                          str(tmp / "signal.flac")))
        exhaustive = int(kv.get("exhaustive_len", "0"))
        search = int(kv.get("search_len", "0"))
        check(0 < search <= exhaustive,
              "audio.flac.libflac_search_not_larger",
              str(kv))
        check(kv.get("roundtrip_frames") == "2048"
              and kv.get("roundtrip_same") == "true",
              "audio.flac.libflac_roundtrip", str(kv))
        check(kv.get("ogg_frames") == "2048",
              "audio.flac.ogg_libflac_roundtrip", str(kv))
        # Independent decoder/encoder cross-check when
        # ffmpeg is available: our stream must decode
        # to the same PCM, and its size is compared
        # with ffmpeg FLAC at compression level 12
        # (within 10%; byte parity is not claimed).
        import shutil
        if shutil.which("ffmpeg"):
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i",
                 str(tmp / "signal.flac"),
                 str(tmp / "decoded.wav")],
                check=True, timeout=300)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i",
                 str(tmp / "signal.wav"), "-codec:a",
                 "flac", "-compression_level", "12",
                 str(tmp / "ffmpeg.flac")],
                check=True, timeout=300)
            def wav_pcm(path):
                data = path.read_bytes()
                at = data.find(b"data")
                size = struct.unpack(
                    "<I", data[at + 4:at + 8])[0]
                return data[at + 8:at + 8 + size]
            check(wav_pcm(tmp / "decoded.wav")
                  == wav_pcm(tmp / "signal.wav"),
                  "audio.flac.ffmpeg_decodes_ours")
            def flac_frame_bytes(path):
                # Exclude metadata blocks (ffmpeg writes
                # an 8 KiB padding block); compare the
                # compressed frame sections.
                data = path.read_bytes()
                assert data[:4] == b"fLaC"
                pos = 4
                while True:
                    last = data[pos] >> 7
                    length = int.from_bytes(
                        data[pos + 1:pos + 4], "big")
                    pos += 4 + length
                    if last:
                        return len(data) - pos
            ours_frames = flac_frame_bytes(
                tmp / "signal.flac")
            ffmpeg_frames = flac_frame_bytes(
                tmp / "ffmpeg.flac")
            print(f"flac frame bytes: ours={ours_frames} "
                  f"ffmpeg12={ffmpeg_frames} "
                  f"(ours total={search})")
            check(ours_frames
                  <= int(ffmpeg_frames * 1.10),
                  "audio.flac.within_10pct_ffmpeg12",
                  f"ours={ours_frames} "
                  f"ffmpeg={ffmpeg_frames}")

        # ---- vision spacing ----
        kv = parse_kv(run(vision_exe))
        check(kv.get("spacing_milli") == "1200"
              and kv.get("window_milli") == "19200",
              "vision.spacing_geometry", str(kv))
        check(int(kv.get("canonical_count", "0")) > 0
              and kv.get("descriptor_len") == "128"
              and kv.get("descriptor_norm_milli")
                  == "1000",
              "vision.canonical_keypoints", str(kv))
        check(int(kv.get("matches", "0")) >= 3,
              "vision.canonical_matching_translated",
              str(kv))
        check(int(kv.get("checked_count", "0")) > 0
              and kv.get("bad_spacing_count") == "0"
              and kv.get("bad_refined_count") == "0",
              "vision.spacing_checked", str(kv))

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
