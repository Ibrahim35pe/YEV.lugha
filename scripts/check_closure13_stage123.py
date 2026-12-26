#!/usr/bin/env python3
"""Closure batch 13, track B, stages 1-3 remainder checks.

Stage 2: LSP references/rename/highlight for a member
name shared by two types, attributed by receiver type
(JSON-RPC against `yevc lsp`, declaring file + importer).
Stage 3: exact kd-tree descriptor matching (vs brute
force in YEV and an independent Python brute force),
FLAC seek table / cuesheet / picture metadata writing
and parsing (Python block parser + ffmpeg decode and
ffmpeg-written attached picture), ONNX Resize
(nearest/linear), pool ceil_mode and Pad reflect/edge
(NumPy references, hand-encoded ONNX protobuf).
Stage 1 has no code change in this batch (see
docs/closure13-stage123.md); nothing here touches the
blocked yev.net / yev.device / yev.media tracks.
"""
import json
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


PROBE = r'''
fn micro(v: Float) -> Int {
    if v >= 0.0 {
        return toInt(v * 1000000.0 + 0.5);
    }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}

fn lcg_descriptors(count: Int, dim: Int, seed: Int)
        -> List<List<Float>> {
    var state = seed;
    var out: List<List<Float>> = [];
    var i = 0;
    while i < count {
        var descriptor: List<Float> = [];
        var d = 0;
        while d < dim {
            state = (state * 1103515245 + 12345)
                % 2147483648;
            descriptor.push(
                toFloat((state / 256) % 10000) / 10000.0);
            d = d + 1;
        }
        out.push(descriptor);
        i = i + 1;
    }
    return out;
}

fn match_checksum(
        matches: &List<VisionDescriptorMatch>) -> Int {
    var sum = 0;
    var i = 0;
    while i < matches.len() {
        sum = sum + (matches[i].query + 1) * 1000003
            + (matches[i].train + 1) * 1009
            + matches[i].distance_milli * 7
            + matches[i].ratio_milli;
        i = i + 1;
    }
    return sum;
}

fn vision_mode() -> Int {
    let train = lcg_descriptors(300, 128, 1234567);
    var query = lcg_descriptors(80, 128, 7654321);
    // Plant near-copies so real matches exist.
    var i = 0;
    while i < 40 {
        var copy: List<Float> = [];
        var d = 0;
        while d < 128 {
            copy.push(train[i * 7][d] + 0.0005);
            d = d + 1;
        }
        query[i] = copy;
        i = i + 1;
    }
    let brute = vision_match_descriptor_vectors(
        &query, &train, 750, true);
    let kd = vision_match_descriptor_vectors_kdtree(
        &query, &train, 750, true);
    print("kd_cross ");
    print(brute.len()); print(" ");
    print(kd.len()); print(" ");
    print(match_checksum(&brute)); print(" ");
    println(match_checksum(&kd));
    let brute2 = vision_match_descriptor_vectors(
        &query, &train, 900, false);
    let kd2 = vision_match_descriptor_vectors_kdtree(
        &query, &train, 900, false);
    print("kd_plain ");
    print(brute2.len()); print(" ");
    print(kd2.len()); print(" ");
    print(match_checksum(&brute2)); print(" ");
    println(match_checksum(&kd2));
    // Duplicates: exact ties for best and second-best.
    var dup_train: List<List<Float>> = [
        [0.0, 0.0], [0.0, 0.0], [1.0, 0.0],
        [0.0, 1.0], [1.0, 1.0]];
    var dup_query: List<List<Float>> = [
        [0.0, 0.0], [0.9, 0.1], [0.5, 0.5]];
    let db = vision_match_descriptor_vectors(
        &dup_query, &dup_train, 990, false);
    let dk = vision_match_descriptor_vectors_kdtree(
        &dup_query, &dup_train, 990, false);
    print("kd_dup ");
    print(db.len()); print(" ");
    print(dk.len()); print(" ");
    print(match_checksum(&db)); print(" ");
    println(match_checksum(&dk));
    // Mixed dimensions fall back to brute force.
    var mixed_train: List<List<Float>> = [
        [0.0, 0.0, 0.0], [1.0, 0.0]];
    var mixed_query: List<List<Float>> = [[0.1, 0.0]];
    let mb = vision_match_descriptor_vectors(
        &mixed_query, &mixed_train, 990, false);
    let mk = vision_match_descriptor_vectors_kdtree(
        &mixed_query, &mixed_train, 990, false);
    print("kd_mixed ");
    print(mb.len()); print(" ");
    print(mk.len()); print(" ");
    print(match_checksum(&mb)); print(" ");
    println(match_checksum(&mk));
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

fn tag_mode() -> Int {
    let data = read_or_empty(&arg(2));
    var seekpoints: List<AudioFlacSeekPoint> = [
        AudioFlacSeekPoint {
            sample_number: 0, offset: 0,
            frame_samples: 4096 },
        AudioFlacSeekPoint {
            sample_number: 4096, offset: 1500,
            frame_samples: 4096 },
        AudioFlacSeekPoint {
            sample_number: 0 - 1, offset: 0,
            frame_samples: 0 }];
    var indices: List<AudioFlacCueIndex> = [
        AudioFlacCueIndex { offset: 0, number: 1 },
        AudioFlacCueIndex { offset: 22050, number: 2 }];
    var tracks: List<AudioFlacCueTrack> = [
        AudioFlacCueTrack {
            offset: 0, number: 1,
            isrc: "USRC10000001", is_audio: true,
            pre_emphasis: false, indices: indices },
        AudioFlacCueTrack {
            offset: 44100, number: 2, isrc: "",
            is_audio: true, pre_emphasis: true,
            indices: [] }];
    let sheet = AudioFlacCuesheet {
        catalog: "1234567890123", lead_in: 88200,
        is_cd: true, tracks: tracks };
    var pictures: List<AudioFlacPicture> = [
        AudioFlacPicture {
            picture_type: 3, mime: "image/png",
            description: "cover", width: 2, height: 2,
            depth: 24, colors: 0,
            data: "png-bytes-here" }];
    let tagged = audio_flac_with_metadata(
        &data, &seekpoints, Option::Some(sheet),
        &pictures);
    let written = write_file(&arg(3), &tagged);
    print("tagged ");
    print(tagged.len()); print(" ");
    println(written);
    // Invalid input refuses, never corrupts.
    let bad = audio_flac_with_metadata(
        &"not flac at all", &seekpoints,
        Option::None, &pictures);
    print("bad_tag ");
    println(bad.len());
    return 0;
}

fn inspect_mode() -> Int {
    let data = read_or_empty(&arg(2));
    let points = audio_flac_seektable(&data);
    print("seek_count ");
    println(points.len());
    var i = 0;
    while i < points.len() {
        print("seek ");
        print(points[i].sample_number); print(" ");
        print(points[i].offset); print(" ");
        println(points[i].frame_samples);
        i = i + 1;
    }
    let pictures = audio_flac_pictures(&data);
    print("pic_count ");
    println(pictures.len());
    i = 0;
    while i < pictures.len() {
        print("pic ");
        print(pictures[i].picture_type); print(" ");
        print(pictures[i].mime); print(" ");
        print(pictures[i].width); print(" ");
        print(pictures[i].height); print(" ");
        print(pictures[i].depth); print(" ");
        println(pictures[i].data.len());
        i = i + 1;
    }
    match audio_flac_cuesheet(&data) {
        Some(sheet) => {
            print("cue ");
            print(sheet.catalog); print(" ");
            print(sheet.lead_in); print(" ");
            print(sheet.is_cd); print(" ");
            println(sheet.tracks.len());
            i = 0;
            while i < sheet.tracks.len() {
                print("track ");
                print(sheet.tracks[i].offset);
                print(" ");
                print(sheet.tracks[i].number);
                print(" ");
                print(sheet.tracks[i].isrc);
                print(" ");
                print(sheet.tracks[i].pre_emphasis);
                print(" ");
                println(sheet.tracks[i].indices.len());
                i = i + 1;
            }
        },
        None => { println("cue none"); }
    };
    return 0;
}

fn onnx_mode() -> Int {
    let bytes = read_or_empty(&arg(2));
    let spec = read_or_empty(&arg(3));
    // Spec: rank dims... count values(micro)...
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
    print("data");
    i = 0;
    while i < result.data.len() {
        print(" "); print(micro(result.data[i]));
        i = i + 1;
    }
    println("");
    return 0;
}

fn main() -> Int {
    let mode = arg(1);
    if mode == "vision" {
        return vision_mode();
    }
    if mode == "tag" {
        return tag_mode();
    }
    if mode == "inspect" {
        return inspect_mode();
    }
    if mode == "onnx" {
        return onnx_mode();
    }
    println("unknown mode");
    return 1;
}
'''


def python_brute_matches(query, train, ratio, cross):
    def dist(a, b):
        return math.sqrt(sum((x - y) ** 2
                             for x, y in zip(a, b)))
    train_best = []
    for t in train:
        ds = [dist(q, t) for q in query]
        train_best.append(min(range(len(ds)),
                              key=lambda i: ds[i]))
    matches = []
    for qi, q in enumerate(query):
        order = sorted(range(len(train)),
                       key=lambda t: (dist(q, train[t]), t))
        best, second = order[0], order[1]
        bd, sd = dist(q, train[best]), dist(q, train[second])
        if sd > 0 and bd / sd < ratio:
            if not cross or train_best[best] == qi:
                matches.append((qi, best, int(bd * 1000),
                                int(bd / sd * 1000)))
    return matches


def match_checksum(matches):
    return sum((q + 1) * 1000003 + (t + 1) * 1009
               + d * 7 + r for q, t, d, r in matches)


def lcg_descriptors(count, dim, seed):
    state = seed
    out = []
    for _ in range(count):
        descriptor = []
        for _ in range(dim):
            state = (state * 1103515245 + 12345) % 2147483648
            descriptor.append(((state // 256) % 10000) / 10000.0)
        out.append(descriptor)
    return out


def vision_checks(exe):
    out = parse_kv(run(exe, "vision"))
    train = lcg_descriptors(300, 128, 1234567)
    query = lcg_descriptors(80, 128, 7654321)
    for i in range(40):
        query[i] = [v + 0.0005 for v in train[i * 7]]
    for tag, ratio, cross in (("kd_cross", 0.750, True),
                              ("kd_plain", 0.900, False)):
        brute_n, kd_n, brute_sum, kd_sum = (
            int(v) for v in out[tag][0])
        expected = python_brute_matches(
            query, train, ratio, cross)
        check(brute_n == kd_n == len(expected)
              and brute_sum == kd_sum
              == match_checksum(expected),
              f"vision: kd-tree == brute == python ({tag})",
              f"{out[tag][0]} vs {len(expected)} "
              f"{match_checksum(expected)}")
    for tag in ("kd_dup", "kd_mixed"):
        brute_n, kd_n, brute_sum, kd_sum = (
            int(v) for v in out[tag][0])
        check(brute_n == kd_n and brute_sum == kd_sum,
              f"vision: kd-tree ties/fallback ({tag})",
              str(out[tag][0]))


def flac_blocks(data):
    assert data[:4] == b"fLaC"
    pos = 4
    blocks = []
    while True:
        head = data[pos]
        kind = head & 127
        length = int.from_bytes(data[pos + 1:pos + 4], "big")
        blocks.append((kind, data[pos + 4:pos + 4 + length],
                       bool(head & 128)))
        pos += 4 + length
        if head & 128:
            return blocks, pos


def audio_checks(exe, tmp):
    wav_path = tmp / "tone.wav"
    frames = []
    for i in range(44100):
        left = int(9000 * math.sin(
            2 * math.pi * 440 * i / 44100))
        frames.append(struct.pack("<hh", left, left // 2))
    with wave.open(str(wav_path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(44100)
        wav.writeframes(b"".join(frames))
    flac_path = tmp / "tone.flac"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
         "-c:a", "flac", str(flac_path)],
        check=True, timeout=120)
    tagged_path = tmp / "tagged.flac"
    out = parse_kv(run(exe, "tag", str(flac_path),
                       str(tagged_path)))
    check(int(out["tagged"][0][0]) > flac_path.stat().st_size
          and out["tagged"][0][1] == "true",
          "audio: tagged flac written", str(out.get("tagged")))
    check(out["bad_tag"][0][0] == "0",
          "audio: invalid input refused")
    data = tagged_path.read_bytes()
    blocks, frames_at = flac_blocks(data)
    kinds = [k for k, _, _ in blocks]
    check(kinds[0] == 0 and 3 in kinds and 5 in kinds
          and 6 in kinds
          and [last for _, _, last in blocks].count(True) == 1
          and blocks[-1][2],
          "audio: block kinds + last flag", str(kinds))
    seek = next(b for k, b, _ in blocks if k == 3)
    points = []
    for i in range(len(seek) // 18):
        chunk = seek[i * 18:(i + 1) * 18]
        sample = int.from_bytes(chunk[:8], "big")
        points.append((
            -1 if sample == (1 << 64) - 1 else sample,
            int.from_bytes(chunk[8:16], "big"),
            int.from_bytes(chunk[16:18], "big")))
    check(points == [(0, 0, 4096), (4096, 1500, 4096),
                     (-1, 0, 0)],
          "audio: seek table bytes per spec", str(points))
    cue = next(b for k, b, _ in blocks if k == 5)
    check(cue[:13] == b"1234567890123"
          and cue[13:128] == b"\0" * 115
          and int.from_bytes(cue[128:136], "big") == 88200
          and cue[136] == 128 and cue[395] == 2,
          "audio: cuesheet header per spec")
    track1 = cue[396:396 + 36]
    check(int.from_bytes(track1[:8], "big") == 0
          and track1[8] == 1
          and track1[9:21] == b"USRC10000001"
          and track1[35] == 2,
          "audio: cuesheet track 1 per spec")
    pic = next(b for k, b, _ in blocks if k == 6)
    pos = 0
    ptype = int.from_bytes(pic[pos:pos + 4], "big"); pos += 4
    mime_len = int.from_bytes(pic[pos:pos + 4], "big"); pos += 4
    mime = pic[pos:pos + mime_len]; pos += mime_len
    desc_len = int.from_bytes(pic[pos:pos + 4], "big"); pos += 4
    desc = pic[pos:pos + desc_len]; pos += desc_len
    dims = [int.from_bytes(pic[pos + 4 * i:pos + 4 * i + 4],
                           "big") for i in range(4)]
    pos += 16
    data_len = int.from_bytes(pic[pos:pos + 4], "big"); pos += 4
    check(ptype == 3 and mime == b"image/png"
          and desc == b"cover" and dims == [2, 2, 24, 0]
          and pic[pos:pos + data_len] == b"png-bytes-here",
          "audio: picture block per spec")
    # ffmpeg still decodes the tagged stream sample-exact.
    decoded = tmp / "decoded.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i",
         str(tagged_path), "-c:a", "pcm_s16le",
         str(decoded)], check=True, timeout=120)
    with wave.open(str(decoded), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    check(pcm == b"".join(frames),
          "audio: ffmpeg decodes tagged flac exact")
    # YEV reads its own blocks back.
    out = parse_kv(run(exe, "inspect", str(tagged_path)))
    check(out["seek_count"][0][0] == "3"
          and out["seek"][2] == ["-1", "0", "0"]
          and out["pic_count"][0][0] == "1"
          and out["pic"][0][:2] == ["3", "image/png"]
          and out["cue"][0] == ["1234567890123", "88200",
                                 "true", "2"]
          and out["track"][0][0] == "0"
          and out["track"][1][2] == "true",  # empty ISRC collapses
          "audio: yev parses written metadata", str(out))
    # ffmpeg-written attached picture, parsed by YEV.
    png_path = tmp / "cover.png"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "color=red:size=4x3", "-frames:v", "1",
         str(png_path)], check=True, timeout=120)
    with_pic = tmp / "with_pic.flac"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
         "-i", str(png_path), "-map", "0", "-map", "1",
         "-c:a", "flac", "-c:v", "copy",
         "-disposition:v", "attached_pic",
         str(with_pic)], check=True, timeout=120)
    out = parse_kv(run(exe, "inspect", str(with_pic)))
    check(out["pic_count"][0][0] == "1"
          and out["pic"][0][1] == "image/png"
          and out["pic"][0][2] == "4"
          and out["pic"][0][3] == "3"
          and int(out["pic"][0][5]) == png_path.stat().st_size,
          "audio: yev parses ffmpeg attached picture",
          str(out.get("pic")))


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


def model(nodes, initializers):
    graph = b"".join(field_len(1, n) for n in nodes)
    graph += field_str(2, "g")
    graph += b"".join(field_len(5, t) for t in initializers)
    graph += field_len(11, field_str(1, "X"))
    graph += field_len(12, field_str(1, "Y"))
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


def resize_ref(x, out_shape, mode, ctm="half_pixel",
               nearest="round_prefer_floor"):
    coords = []
    for in_size, out_size in zip(x.shape, out_shape):
        scale = out_size / in_size
        axis = []
        for o in range(out_size):
            if ctm == "asymmetric":
                axis.append(o / scale)
            elif ctm == "align_corners":
                axis.append(o * (in_size - 1) / (out_size - 1)
                            if out_size > 1 else 0.0)
            else:
                axis.append((o + 0.5) / scale - 0.5)
        coords.append(axis)
    out = np.zeros(out_shape)
    for index in np.ndindex(*out_shape):
        if mode == "nearest":
            src = []
            for axis, o in enumerate(index):
                v = coords[axis][o]
                if nearest == "floor":
                    i = math.floor(v)
                elif nearest == "ceil":
                    i = math.ceil(v)
                elif nearest == "round_prefer_ceil":
                    i = math.floor(v + 0.5)
                else:
                    i = math.ceil(v - 0.5)
                src.append(min(max(i, 0), x.shape[axis] - 1))
            out[index] = x[tuple(src)]
        else:
            total = 0.0
            for mask in range(1 << x.ndim):
                weight = 1.0
                src = []
                for axis, o in enumerate(index):
                    v = coords[axis][o]
                    base = math.floor(v)
                    frac = v - base
                    if (mask >> (x.ndim - 1 - axis)) & 1:
                        i, w = base + 1, frac
                    else:
                        i, w = base, 1 - frac
                    i = min(max(i, 0), x.shape[axis] - 1)
                    src.append(i)
                    weight *= w
                total += weight * x[tuple(src)]
            out[index] = total
    return out


def ml_checks(exe, tmp):
    x = np.array([[1.0, 2.0], [3.0, 4.0]])
    sizes = tensor_i64("sizes", [4], [1, 1, 4, 4])
    roi = tensor_f32("roi", [8], [0.0] * 8)
    for mode in ("nearest", "linear"):
        m = model([node("Resize", ["X", "roi", "", "sizes"],
                        ["Y"], [attr_string("mode", mode)])],
                  [roi, sizes])
        ok, err, detail, shape, data = onnx_result(
            run_onnx(exe, tmp, f"resize_{mode}", m,
                     [1, 1, 2, 2], list(x.flatten())))
        expected = resize_ref(x.reshape(1, 1, 2, 2),
                              (1, 1, 4, 4), mode)
        check(ok == "true" and shape == [1, 1, 4, 4]
              and np.allclose(data, expected.flatten(),
                              atol=2e-6),
              f"ml: Resize {mode} half_pixel vs numpy",
              f"{ok} {err} {detail} {shape} {data}")
    # align_corners linear + scales/asymmetric nearest.
    m = model([node("Resize", ["X", "roi", "", "sizes"],
                    ["Y"],
                    [attr_string("mode", "linear"),
                     attr_string(
                         "coordinate_transformation_mode",
                         "align_corners")])],
              [roi, sizes])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_align", m,
                 [1, 1, 2, 2], list(x.flatten())))
    expected = resize_ref(x.reshape(1, 1, 2, 2), (1, 1, 4, 4),
                          "linear", "align_corners")
    check(ok == "true"
          and np.allclose(data, expected.flatten(), atol=2e-6),
          "ml: Resize linear align_corners", f"{ok} {err}")
    scales = tensor_f32("scales", [4], [1.0, 1.0, 1.5, 2.0])
    m = model([node("Resize", ["X", "roi", "scales"], ["Y"],
                    [attr_string("mode", "nearest"),
                     attr_string(
                         "coordinate_transformation_mode",
                         "asymmetric"),
                     attr_string("nearest_mode", "floor")])],
              [roi, scales])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_scales", m,
                 [1, 1, 2, 2], list(x.flatten())))
    expected = resize_ref(x.reshape(1, 1, 2, 2), (1, 1, 3, 4),
                          "nearest", "asymmetric", "floor")
    check(ok == "true" and shape == [1, 1, 3, 4]
          and np.allclose(data, expected.flatten(), atol=2e-6),
          "ml: Resize scales asymmetric floor",
          f"{ok} {err} {shape} {data}")
    # axes: resize only H of a 2-D tensor.
    sizes_h = tensor_i64("sizes", [1], [4])
    m = model([node("Resize", ["X", "", "", "sizes"], ["Y"],
                    [attr_string("mode", "linear"),
                     attr_ints("axes", [0])])],
              [sizes_h])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_axes", m, [2, 2],
                 list(x.flatten())))
    expected = resize_ref(x, (4, 2), "linear")
    check(ok == "true" and shape == [4, 2]
          and np.allclose(data, expected.flatten(), atol=2e-6),
          "ml: Resize axes subset", f"{ok} {err} {shape}")
    # Cubic landed in batch 14; antialias is the
    # still-refused Resize form.
    m = model([node("Resize", ["X", "roi", "", "sizes"],
                    ["Y"], [attr_string("mode", "cubic"),
                            attr_int("antialias", 1)])],
              [roi, sizes])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "resize_cubic", m,
                 [1, 1, 2, 2], list(x.flatten())))
    check(ok == "false" and err == 5 and detail == "Resize",
          "ml: Resize antialias refused by name",
          f"{ok} {err} {detail}")
    # Pad reflect / edge vs NumPy.
    xp = np.arange(6.0).reshape(2, 3)
    pads = tensor_i64("pads", [4], [1, 2, 1, 1])
    for mode in ("reflect", "edge"):
        m = model([node("Pad", ["X", "pads"], ["Y"],
                        [attr_string("mode", mode)])], [pads])
        ok, err, detail, shape, data = onnx_result(
            run_onnx(exe, tmp, f"pad_{mode}", m, [2, 3],
                     list(xp.flatten())))
        expected = np.pad(xp, ((1, 1), (2, 1)), mode=mode)
        check(ok == "true" and shape == list(expected.shape)
              and np.allclose(data, expected.flatten(),
                              atol=2e-6),
              f"ml: Pad {mode} vs numpy", f"{ok} {err} {shape}")
    # Pool ceil_mode: 5 -> windows [0,1] [2,3] [4].
    xpool = np.arange(25.0).reshape(1, 1, 5, 5)
    for op, fn in (("MaxPool", np.max),
                   ("AveragePool", np.mean)):
        m = model([node(op, ["X"], ["Y"],
                        [attr_ints("kernel_shape", [2, 2]),
                         attr_ints("strides", [2, 2]),
                         attr_int("ceil_mode", 1)])], [])
        ok, err, detail, shape, data = onnx_result(
            run_onnx(exe, tmp, f"pool_{op}", m, [1, 1, 5, 5],
                     list(xpool.flatten())))
        expected = np.zeros((3, 3))
        for oy in range(3):
            for ox in range(3):
                window = xpool[0, 0, oy * 2:oy * 2 + 2,
                               ox * 2:ox * 2 + 2]
                expected[oy, ox] = fn(window)
        check(ok == "true" and shape == [1, 1, 3, 3]
              and np.allclose(data, expected.flatten(),
                              atol=2e-6),
              f"ml: {op} ceil_mode vs numpy",
              f"{ok} {err} {shape} {data}")
    # Ceil trailing window entirely in padding is dropped:
    # in=5, k=3, s=3, pad=1 -> 2 outputs, not 3.
    m = model([node("MaxPool", ["X"], ["Y"],
                    [attr_ints("kernel_shape", [3, 3]),
                     attr_ints("strides", [3, 3]),
                     attr_ints("pads", [1, 1, 1, 1]),
                     attr_int("ceil_mode", 1)])], [])
    ok, err, detail, shape, data = onnx_result(
        run_onnx(exe, tmp, "pool_ceil_pad", m, [1, 1, 5, 5],
                 list(xpool.flatten())))
    check(ok == "true" and shape == [1, 1, 2, 2],
          "ml: ceil_mode drops all-padding window",
          f"{ok} {err} {shape}")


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


LSP_MAIN = """struct A {
    x: Int
}
struct B {
    x: Int
}
fn main() -> Int {
    let a = A { x: 1 };
    let b = B { x: 2 };
    return a.x + a.x + b.x;
}
"""

LSP_USER = """import "main.yev";
fn use_it(a: A, b: B) -> Int {
    return a.x + b.x;
}
"""


def lsp_checks(tmp):
    main_path = tmp / "main.yev"
    user_path = tmp / "user.yev"
    main_path.write_text(LSP_MAIN)
    user_path.write_text(LSP_USER)
    main_uri = main_path.as_uri()
    user_uri = user_path.as_uri()
    client = LspClient()
    try:
        client.request("initialize", {
            "processId": None,
            "rootUri": tmp.as_uri(),
            "capabilities": {}})
        client.notify("initialized", {})
        for uri, text in ((main_uri, LSP_MAIN),
                          (user_uri, LSP_USER)):
            client.notify("textDocument/didOpen", {
                "textDocument": {
                    "uri": uri, "languageId": "yev",
                    "version": 1, "text": text}})
        # Position on A.x declaration (line 1, "    x: Int").
        position = {"line": 1, "character": 4}
        refs = client.request("textDocument/references", {
            "textDocument": {"uri": main_uri},
            "position": position,
            "context": {"includeDeclaration": True}})
        locations = refs.get("result") or []
        by_uri = {}
        for loc in locations:
            by_uri.setdefault(loc["uri"], []).append(
                loc["range"]["start"]["line"])
        check(sorted(by_uri.get(main_uri, [])) == [1, 7, 9, 9]
              and by_uri.get(user_uri) == [2],
              "lsp: references A.x attributed, B.x excluded",
              str(by_uri))
        rename = client.request("textDocument/rename", {
            "textDocument": {"uri": main_uri},
            "position": position, "newName": "width"})
        changes = (rename.get("result") or {}).get(
            "changes") or {}
        counts = {uri: len(edits)
                  for uri, edits in changes.items()}
        check(counts.get(main_uri) == 4
              and counts.get(user_uri) == 1
              and all(edit["newText"] == "width"
                      for edits in changes.values()
                      for edit in edits),
              "lsp: rename A.x attributed cross-file",
              str(counts))
        # Renaming from a use site in the importer.
        # user line 2: "    return a.x + b.x;" a.x at 13.
        rename2 = client.request("textDocument/rename", {
            "textDocument": {"uri": user_uri},
            "position": {"line": 2, "character": 13},
            "newName": "width"})
        changes2 = (rename2.get("result") or {}).get(
            "changes") or {}
        counts2 = {uri: len(edits)
                   for uri, edits in changes2.items()}
        check(counts2.get(main_uri) == 4
              and counts2.get(user_uri) == 1,
              "lsp: rename A.x from importer use site",
              f"{counts2} {rename2}")
        # B.x is its own symbol: decl + literal + b.x in
        # main, b.x in user.
        refs_b = client.request("textDocument/references", {
            "textDocument": {"uri": main_uri},
            "position": {"line": 4, "character": 4},
            "context": {"includeDeclaration": True}})
        locations_b = refs_b.get("result") or []
        by_uri_b = {}
        for loc in locations_b:
            by_uri_b.setdefault(loc["uri"], []).append(
                loc["range"]["start"]["line"])
        check(sorted(by_uri_b.get(main_uri, [])) == [4, 8, 9]
              and by_uri_b.get(user_uri) == [2],
              "lsp: references B.x attributed, A.x excluded",
              str(by_uri_b))
    finally:
        client.close()


def main():
    if not YEVC.exists():
        print("yevc release binary missing; "
              "run cargo build --release first")
        return 1
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        source = (imp(tmp, "vision.yev")
                  + imp(tmp, "audio.yev")
                  + imp(tmp, "ml.yev") + PROBE)
        exe = build(source, tmp, "probe13")
        vision_checks(exe)
        audio_checks(exe, tmp)
        ml_checks(exe, tmp)
        lsp_checks(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
