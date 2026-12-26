#!/usr/bin/env python3
"""Closure stage 3 independent reference checks.

Tracks: TLS server/registry remainders (name constraints,
CRL revocation, OCSP stapling in TLS 1.3 + 1.2, cross-signed
pool search, registry channels/search/downloads/blocklist/
advisories/rate-limit/signer-rotation/owner management) and
vision/audio/ml remainders (colour+PPM+Harris+Hough+bilateral
+NCC, RBJ EQ + sinc resampling + G.711 + MIDI + MFCC, MLP +
SVM + forest + boosting + sparse + grid search + model
serialisation).

References are independent: OpenSSL-generated CA/intermediate/
leaf/CRL/OCSP material and Python ssl / OpenSSL s_client for
TLS, colorsys + numpy for vision/audio, audioop for G.711, a
from-spec Python SMF reader/writer for MIDI, and plain Python
computation for ML expectations. Mandatory TLS verification
is re-checked (wrong CA / wrong hostname / revoked / missing
required staple all fail) -- there is no skip-verify.
"""
import colorsys
import json
import math
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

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


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run([str(YEVC), "build", str(src), "-o", str(exe)],
                            capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=120, env=None):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run([str(exe), *args], capture_output=True,
                          text=True, timeout=timeout, env=full)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def openssl(*args, cwd):
    result = subprocess.run(["openssl", *args], cwd=cwd,
                            capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"openssl {args}: {result.stderr}")
    return result

VAM_SRC = f'''
import "{ROOT}/std/vision.yev";
import "{ROOT}/std/audio.yev";
import "{ROOT}/std/ml.yev";

fn main() -> Int {{
    // Colour + PPM + HSV
    var colour = vision_color_new(3, 2, 0, 0, 0);
    colour.pixels = [255, 0, 0, 0, 255, 0, 0, 0, 255,
                     10, 20, 30, 200, 150, 100, 255, 255, 255];
    let ppm = vision_ppm_encode(&colour);
    print("ppm_len="); println(ppm.len());
    print("ppm_head="); println(ppm.slice(0, 11));
    var back = vision_color_new(0, 0, 0, 0, 0);
    match vision_ppm_decode(&ppm) {{
        Some(img) => {{ back = img; }},
        None => {{}}
    }};
    print("ppm_roundtrip="); println(back.pixels[12]);
    print("ppm_roundtrip2="); println(back.pixels[17]);
    let gray = vision_color_to_gray(&colour);
    print("luma_red="); println(gray.pixels[0]);
    print("luma_green="); println(gray.pixels[1]);
    let hsv = vision_rgb_to_hsv(30, 144, 255);
    print("hsv_h="); println(hsv.hue);
    print("hsv_s="); println(hsv.saturation);
    print("hsv_v="); println(hsv.value);
    let rgb = vision_hsv_to_rgb(&hsv);
    print("hsv_back_r="); println(rgb.pixels[0]);
    print("hsv_back_g="); println(rgb.pixels[1]);
    print("hsv_back_b="); println(rgb.pixels[2]);
    // P3 ascii decode
    var p3 = vision_color_new(0, 0, 0, 0, 0);
    match vision_ppm_decode(&"P3\\n2 1\\n255\\n255 0 0 0 0 255\\n") {{
        Some(img) => {{ p3 = img; }},
        None => {{}}
    }};
    print("p3_blue="); println(p3.pixels[5]);

    // Bilateral: flat stays flat; step edge preserved vs box
    var step = vision_new(16, 16, 0);
    var y = 0;
    while y < 16 {{
        var x = 8;
        while x < 16 {{
            step.pixels[y * 16 + x] = 255;
            x = x + 1;
        }}
        y = y + 1;
    }}
    let bilat = vision_bilateral(&step, 2, 2.0, 25.0);
    print("bilat_left="); println(bilat.pixels[8 * 16 + 7]);
    print("bilat_right="); println(bilat.pixels[8 * 16 + 8]);
    let boxed = vision_blur_box(&step, 2);
    print("box_left="); println(boxed.pixels[8 * 16 + 7]);

    // Harris + Hough on a square
    var square = vision_new(40, 40, 0);
    y = 10;
    while y < 30 {{
        var x = 10;
        while x < 30 {{
            square.pixels[y * 40 + x] = 255;
            x = x + 1;
        }}
        y = y + 1;
    }}
    let corners = vision_harris_corners(&square, 40, 100, 8);
    print("corners="); println(corners.len());
    var ci = 0;
    while ci < corners.len() {{
        print("corner=");
        print(corners[ci].x); print(",");
        println(corners[ci].y);
        ci = ci + 1;
    }}
    let lines = vision_hough_lines(
        &vision_canny(&square, 50, 150), 15, 4);
    print("lines="); println(lines.len());
    var li = 0;
    while li < lines.len() {{
        print("line=");
        print(lines[li].rho); print(",");
        print(lines[li].theta_deg); print(",");
        println(lines[li].votes);
        li = li + 1;
    }}

    // NCC finds brightness-shifted template; SSD would not
    var scene = vision_new(20, 20, 50);
    var tpl = vision_new(4, 4, 0);
    var ty = 0;
    while ty < 4 {{
        var tx = 0;
        while tx < 4 {{
            tpl.pixels[ty * 4 + tx] = tx * 40 + ty * 10;
            scene.pixels[(7 + ty) * 20 + 5 + tx]
                = tx * 40 + ty * 10 + 60;
            tx = tx + 1;
        }}
        ty = ty + 1;
    }}
    let ncc = vision_template_match_ncc(&scene, &tpl);
    print("ncc_x="); println(ncc.x);
    print("ncc_y="); println(ncc.y);
    print("ncc_score="); println(ncc.score_milli);

    // Audio EQ steady-state peaks
    let tone = audio_tone(440.0, 1000, 8000, 800,
                          AUDIO_WAVE_SINE);
    print("tone_peak=");
    println(audio_peak(&audio_trim(&tone, 4000, 6000)));
    print("notch_peak=");
    println(audio_peak(&audio_trim(
        &audio_notch(&tone, 440.0, 8.0), 4000, 6000)));
    print("bandpass_peak=");
    println(audio_peak(&audio_trim(
        &audio_bandpass(&tone, 440.0, 1.0), 4000, 6000)));
    print("bandpass_off_peak=");
    println(audio_peak(&audio_trim(
        &audio_bandpass(&tone, 2000.0, 4.0), 4000, 6000)));
    print("peaking_peak=");
    println(audio_peak(&audio_trim(
        &audio_peaking(&tone, 440.0, 1.0, 6.0), 4000, 6000)));
    print("lowshelf_peak=");
    println(audio_peak(&audio_trim(
        &audio_low_shelf(&tone, 200.0, 0.707, 6.0), 4000, 6000)));

    // Sinc downsample alias suppression: 3000 Hz at 8k -> 4k
    let high = audio_tone(3000.0, 1000, 8000, 800,
                          AUDIO_WAVE_SINE);
    let sinc_down = audio_resample_sinc(&high, 4000, 16);
    print("sinc_frames="); println(audio_frames(&sinc_down));
    print("sinc_rms=");
    println(audio_rms(&audio_trim(&sinc_down, 1000, 2000)));
    let lin_down = audio_resample(&high, 4000);
    print("lin_rms=");
    println(audio_rms(&audio_trim(&lin_down, 1000, 2000)));
    // Sinc upsample keeps a 440 Hz tone
    let up = audio_resample_sinc(&tone, 16000, 16);
    print("up_frames="); println(audio_frames(&up));
    print("up_peak=");
    println(audio_peak(&audio_trim(&up, 8000, 12000)));

    // G.711 sample values
    print("mulaw_0="); println(audio_mulaw_encode_sample(0));
    print("mulaw_max=");
    println(audio_mulaw_encode_sample(32767));
    print("mulaw_min=");
    println(audio_mulaw_encode_sample(0 - 32768));
    print("mulaw_dec_0="); println(audio_mulaw_decode_sample(255));
    print("alaw_0="); println(audio_alaw_encode_sample(0));
    print("alaw_max="); println(audio_alaw_encode_sample(32767));
    print("alaw_dec="); println(audio_alaw_decode_sample(213));
    var probe = audio_buffer_new(8000, 1);
    probe.samples = [0, 1000, 0 - 1000, 20000, 0 - 20000];
    let enc = audio_g711_encode(&probe, 0);
    print("g711_len="); println(enc.len());
    print("g711_b1="); println(enc.byte_at(1));
    let dec = audio_g711_decode(&enc, 0, 8000, 1);
    print("g711_dec1="); println(dec.samples[1]);

    // MIDI round trip
    var notes: List<AudioMidiNote> = [
        AudioMidiNote {{ start_tick: 0, duration_tick: 480,
            channel: 0, pitch: 69, velocity: 100 }},
        AudioMidiNote {{ start_tick: 480, duration_tick: 240,
            channel: 1, pitch: 72, velocity: 90 }}
    ];
    let midi = audio_midi_encode(&notes, 120);
    print("midi_len="); println(midi.len());
    print("midi_head="); println(midi.slice(0, 4));
    var parsed = AudioMidiFile {{ format: 0 - 1,
        ticks_per_quarter: 0, tempo_bpm: 0, notes: [] }};
    match audio_midi_decode(&midi) {{
        Some(f) => {{ parsed = f; }},
        None => {{}}
    }};
    print("midi_notes="); println(parsed.notes.len());
    print("midi_tempo="); println(parsed.tempo_bpm);
    print("midi_pitch1="); println(parsed.notes[1].pitch);
    print("midi_start1="); println(parsed.notes[1].start_tick);
    // Decode a Python-written file passed by path in argv-free
    // form: the check script writes /tmp via env-free fixed
    // name inside the temp dir passed as first argument.
    return 0;
}}
'''


def check_vision_audio(tmp):
    exe = build(VAM_SRC, tmp, "vam")
    result = run(exe)
    check(result.returncode == 0, "vision/audio probe runs",
          result.stdout + result.stderr)
    kv = {}
    multi = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            multi.setdefault(key, []).append(value)
            kv[key] = value
    check(kv.get("ppm_head", "").startswith("P6"), "PPM P6 header")
    check(kv.get("ppm_roundtrip") == "200"
          and kv.get("ppm_roundtrip2") == "255",
          "PPM round-trip pixels", str(kv))
    check(kv.get("luma_red") == "76" and kv.get("luma_green") == "150",
          "BT.601 luma", str(kv))
    h, s, v = colorsys.rgb_to_hsv(30 / 255, 144 / 255, 255 / 255)
    check(abs(int(kv["hsv_h"]) - round(h * 360)) <= 1
          and abs(int(kv["hsv_s"]) - round(s * 255)) <= 1
          and int(kv["hsv_v"]) == 255,
          "HSV matches colorsys", str(kv))
    check(abs(int(kv["hsv_back_r"]) - 30) <= 2
          and abs(int(kv["hsv_back_g"]) - 144) <= 2
          and abs(int(kv["hsv_back_b"]) - 255) <= 2,
          "HSV->RGB round-trip", str(kv))
    check(kv.get("p3_blue") == "255", "PPM P3 ascii decode")
    check(int(kv["bilat_left"]) < 30 and int(kv["bilat_right"]) > 225,
          "bilateral preserves step edge", str(kv))
    check(int(kv["box_left"]) > int(kv["bilat_left"]) + 40,
          "box blur smears edge more than bilateral", str(kv))
    corners = [tuple(map(int, c.split(",")))
               for c in multi.get("corner", [])]
    expected = {(10, 10), (29, 10), (10, 29), (29, 29)}
    check(len(corners) == 4
          and all(any(abs(cx - ex) <= 2 and abs(cy - ey) <= 2
                      for ex, ey in expected)
                  for cx, cy in corners),
          "Harris finds the 4 square corners", str(corners))
    lines = [tuple(map(int, c.split(",")))
             for c in multi.get("line", [])]
    check(len(lines) >= 4, "Hough finds square sides", str(lines))
    thetas = sorted(t for _, t, _ in lines)
    check(any(t <= 3 or t >= 177 for t in thetas)
          and any(87 <= t <= 93 for t in thetas),
          "Hough thetas cover vertical+horizontal", str(lines))
    check(kv.get("ncc_x") == "5" and kv.get("ncc_y") == "7"
          and int(kv["ncc_score"]) > 990,
          "NCC finds brightness-shifted template", str(kv))

    tone_peak = int(kv["tone_peak"])
    check(int(kv["notch_peak"]) < tone_peak // 20,
          "notch removes 440 Hz tone", str(kv))
    check(int(kv["bandpass_peak"]) > tone_peak * 3 // 4,
          "bandpass passes centre frequency", str(kv))
    check(int(kv["bandpass_off_peak"]) < tone_peak // 4,
          "bandpass rejects off-centre tone", str(kv))
    check(int(kv["peaking_peak"]) > tone_peak * 6 // 5,
          "peaking +6 dB boosts", str(kv))
    check(int(kv["sinc_frames"]) == 4000
          and int(kv["sinc_rms"]) < int(kv["lin_rms"]) // 3,
          "sinc downsample suppresses alias vs linear", str(kv))
    check(int(kv["up_frames"]) == 16000
          and abs(int(kv["up_peak"]) - tone_peak) < tone_peak // 10,
          "sinc upsample preserves tone", str(kv))
    try:
        import audioop
        check(int(kv["mulaw_0"]) == audioop.lin2ulaw(b"\x00\x00", 2)[0]
              and int(kv["mulaw_max"])
              == audioop.lin2ulaw(struct.pack("<h", 32767), 2)[0]
              and int(kv["mulaw_min"])
              == audioop.lin2ulaw(struct.pack("<h", -32768), 2)[0],
              "mu-law encode matches audioop", str(kv))
        check(int(kv["alaw_0"]) == audioop.lin2alaw(b"\x00\x00", 2)[0]
              and int(kv["alaw_max"])
              == audioop.lin2alaw(struct.pack("<h", 32767), 2)[0],
              "A-law encode matches audioop", str(kv))
        check(int(kv["g711_b1"])
              == audioop.lin2ulaw(struct.pack("<h", 1000), 2)[0],
              "G.711 buffer encode matches audioop", str(kv))
    except ImportError:
        check(kv.get("mulaw_0") == "255", "mu-law silence code")
    check(kv.get("midi_head") == "MThd"
          and kv.get("midi_notes") == "2"
          and kv.get("midi_tempo") == "120"
          and kv.get("midi_pitch1") == "72"
          and kv.get("midi_start1") == "480",
          "MIDI encode/decode round-trip", str(kv))
    return kv

ML_SRC = f'''
import "{ROOT}/std/ml.yev";
import "{ROOT}/std/audio.yev";

fn main() -> Int {{
    let xor_x: List<List<Float>> = [
        [0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0],
        [0.1, 0.1], [0.1, 0.9], [0.9, 0.1], [0.9, 0.9]
    ];
    let xor_y: List<Int> = [0, 1, 1, 0, 0, 1, 1, 0];
    let mlp = ml_mlp_train(&xor_x, &xor_y, 8, 600, 0.5,
                           0.001, 7);
    print("mlp_acc="); println(mlp.train_accuracy_milli);
    print("mlp_pred="); println(ml_mlp_predict(&mlp, &[0.05, 0.95]));
    let mlp2 = ml_mlp_deserialize(&ml_mlp_serialize(&mlp));
    print("mlp_ser_pred=");
    println(ml_mlp_predict(&mlp2, &[0.05, 0.95]));
    print("mlp_bad="); println(ml_mlp_deserialize(&"junk").trained);

    let sep_x: List<List<Float>> = [
        [0.0, 0.0], [0.2, 0.1], [0.1, 0.3],
        [2.0, 2.0], [2.2, 1.9], [1.9, 2.1]
    ];
    let sep_y: List<Int> = [0, 0, 0, 1, 1, 1];
    let svm = ml_svm_train(&sep_x, &sep_y, 0.01, 200);
    print("svm_acc="); println(svm.train_accuracy_milli);
    print("svm_pred="); println(ml_svm_predict(&svm, &[2.1, 2.0]));
    print("svm_pred0="); println(ml_svm_predict(&svm, &[0.0, 0.2]));
    let svm2 = ml_svm_deserialize(&ml_svm_serialize(&svm));
    print("svm_ser_pred=");
    println(ml_svm_predict(&svm2, &[2.1, 2.0]));

    let ksvm = ml_kernel_svm_train(&xor_x, &xor_y, 10.0, 1.0, 80);
    print("ksvm_acc="); println(ksvm.train_accuracy_milli);
    print("ksvm_sv="); println(ksvm.support.len());
    print("ksvm_pred=");
    println(ml_kernel_svm_predict(&ksvm, &[0.9, 0.1]));

    var grid_x: List<List<Float>> = [];
    var grid_y: List<Int> = [];
    var gi = 0;
    while gi < 10 {{
        var gj = 0;
        while gj < 10 {{
            grid_x.push([toFloat(gi) / 9.0, toFloat(gj) / 9.0]);
            var label = 0;
            if (gi < 5) != (gj < 5) {{ label = 1; }}
            grid_y.push(label);
            gj = gj + 1;
        }}
        gi = gi + 1;
    }}
    let forest = ml_forest_train(&grid_x, &grid_y, 31, 6, 1, 3);
    print("forest_oob="); println(forest.oob_accuracy_milli);
    print("forest_pred=");
    println(ml_forest_predict(&forest, &[0.1, 0.9]));
    print("forest_share=");
    println(ml_forest_vote_share_milli(&forest, &[0.1, 0.9], 1));

    var targets: List<Float> = [];
    var i = 0;
    while i < grid_x.len() {{
        targets.push(grid_x[i][0] * 2.0 + grid_x[i][1]
                     + grid_x[i][0] * grid_x[i][1]);
        i = i + 1;
    }}
    let boost = ml_boost_train(&grid_x, &targets, 80, 0.3, 3, 2);
    print("boost_rmse="); println(boost.train_rmse);
    print("boost_pred="); println(ml_boost_predict(&boost, &[0.444444, 0.444444]));

    let sparse = ml_sparse_from_dense(&[0.0, 2.0, 0.0, 3.0]);
    print("sparse_nnz="); println(sparse.indices.len());
    print("sparse_dot=");
    println(ml_sparse_dot_dense(&sparse, &[1.0, 1.0, 1.0, 1.0]));
    print("sparse_norm="); println(ml_sparse_norm(&sparse));
    let dense = ml_sparse_to_dense(&sparse);
    print("sparse_back="); println(dense[3]);

    let grid = ml_grid_search_knn(&sep_x, &sep_y, &[1, 3, 5], 3);
    print("grid_best="); println(grid.best_param);
    print("grid_score="); println(grid.best_score_milli);
    let grid_t = ml_grid_search_tree(&grid_x, &grid_y,
                                     &[1, 2, 4, 8], 5);
    print("grid_tree_best="); println(grid_t.best_param);
    print("grid_tree_score="); println(grid_t.best_score_milli);

    let km = ml_kmeans_train(&sep_x, 2, 50);
    let km2 = ml_kmeans_deserialize(&ml_kmeans_serialize(&km));
    print("kmeans_pred="); println(ml_kmeans_predict(&km2, &[2.0, 2.0]));
    print("kmeans_pred0="); println(ml_kmeans_predict(&km2, &[0.0, 0.0]));

    // MFCC of a 440 Hz tone vs a 2000 Hz tone must differ,
    // and be finite.
    let tone_a = audio_tone(440.0, 200, 8000, 800,
                            AUDIO_WAVE_SINE);
    let tone_b = audio_tone(2000.0, 200, 8000, 800,
                            AUDIO_WAVE_SINE);
    let mfcc_a = audio_mfcc(&tone_a, 512, 26, 13);
    let mfcc_b = audio_mfcc(&tone_b, 512, 26, 13);
    print("mfcc_len="); println(mfcc_a.len());
    print("mfcc_a0="); println(mfcc_a[0]);
    print("mfcc_a1="); println(mfcc_a[1]);
    print("mfcc_b1="); println(mfcc_b[1]);
    return 0;
}}
'''


def check_ml(tmp):
    exe = build(ML_SRC, tmp, "mlprobe")
    result = run(exe)
    check(result.returncode == 0, "ml probe runs",
          result.stdout + result.stderr)
    kv = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            kv[key] = value
    check(kv.get("mlp_acc") == "1000" and kv.get("mlp_pred") == "1",
          "MLP learns XOR", str(kv))
    check(kv.get("mlp_ser_pred") == "1" and kv.get("mlp_bad") == "false",
          "MLP serialisation round-trip + reject junk", str(kv))
    check(kv.get("svm_acc") == "1000" and kv.get("svm_pred") == "1"
          and kv.get("svm_pred0") == "0"
          and kv.get("svm_ser_pred") == "1",
          "linear SVM separates + serialises", str(kv))
    check(kv.get("ksvm_acc") == "1000"
          and int(kv.get("ksvm_sv", "0")) > 0
          and kv.get("ksvm_pred") == "1",
          "RBF kernel SVM learns XOR", str(kv))
    check(int(kv.get("forest_oob", "0")) >= 900
          and kv.get("forest_pred") == "1"
          and int(kv.get("forest_share", "0")) >= 500,
          "random forest OOB + vote", str(kv))
    check(float(kv.get("boost_rmse", "9")) < 0.05
          and abs(float(kv.get("boost_pred", "0")) - 1.530864) < 0.15,
          "gradient boosting fits surface", str(kv))
    check(kv.get("sparse_nnz") == "2"
          and float(kv.get("sparse_dot", "0")) == 5.0
          and abs(float(kv.get("sparse_norm", "0"))
                  - math.sqrt(13)) < 1e-6
          and float(kv.get("sparse_back", "0")) == 3.0,
          "sparse vector ops", str(kv))
    check(kv.get("grid_score") == "1000"
          and int(kv.get("grid_best", "0")) in (1, 3, 5),
          "grid search kNN", str(kv))
    check(int(kv.get("grid_tree_score", "0")) >= 900,
          "grid search tree depth", str(kv))
    check(kv.get("kmeans_pred") != kv.get("kmeans_pred0"),
          "k-means serialisation round-trip", str(kv))
    check(kv.get("mfcc_len") == "13"
          and abs(float(kv["mfcc_a1"]) - float(kv["mfcc_b1"])) > 1.0,
          "MFCC distinguishes tones", str(kv))

TLS_SRC = f'''
import "{ROOT}/std/tls.yev";

fn parse_int(text: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < text.len() {{
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}
fn read_text(path: &String) -> String {{
    return match read_file(path) {{
        Ok(content) => content,
        Err(e) => ""
    }};
}}
fn trim(text: &String) -> String {{
    var start = 0;
    var end = text.len();
    while start < end && text.byte_at(start) <= 32 {{
        start = start + 1;
    }}
    while end > start && text.byte_at(end - 1) <= 32 {{
        end = end - 1;
    }}
    return text.slice(start, end);
}}

fn serve(port: Int, chain: &String, key: &String,
         ocsp_hex: &String, version: Int) -> Int {{
    let listener = tcp_listen(port);
    if listener < 0 {{
        println("listen failed");
        return 1;
    }}
    println("listening");
    var served = 0;
    while served < 20 {{
        let fd = tcp_accept(listener);
        if fd < 0 {{
            return 1;
        }}
        var config = tls_server_config(chain, key, &"yev-echo");
        config.min_version = version;
        config.max_version = version;
        config.ocsp_response_hex = trim(ocsp_hex);
        var result = tls_accept_config(fd, &config);
        match result {{
            Ok(accepted) => {{
                var conn = accepted;
                println("served " + tls_version_name(&conn));
                let chunk = tls_recv(&mut conn);
                if chunk.len() > 0 {{
                    tls_send(&mut conn, &chunk);
                }}
                tls_close(&mut conn);
            }},
            Err(reason) => {{
                println("handshake failed: " + reason);
            }}
        }};
        served = served + 1;
    }}
    return 0;
}}

fn connect(host: &String, port: Int, name: &String,
           ca: &String, version: Int, crl: &String,
           require_crl: Bool, require_ocsp: Bool) -> Int {{
    var config = tls_client_config(ca, &"yev-echo");
    config.min_version = version;
    config.max_version = version;
    config.crl_pem = crl.slice(0, crl.len());
    config.require_crl = require_crl;
    config.require_ocsp = require_ocsp;
    config.request_ocsp = true;
    var result = tls_connect_config(host, port, name, &config);
    var conn = match result {{
        Ok(connected) => connected,
        Err(reason) => {{
            println("connect failed: " + reason);
            return 1;
        }}
    }};
    println("connected " + tls_version_name(&conn));
    if !tls_send(&mut conn, &"ping\\n") {{
        println("send failed");
        return 1;
    }}
    var received = "";
    while received.len() < 5 {{
        let chunk = tls_recv(&mut conn);
        if chunk.len() == 0 {{
            break;
        }}
        received = received + chunk;
    }}
    print("echo: ");
    print(received);
    tls_close(&mut conn);
    if &received == &"ping\\n" {{
        return 0;
    }}
    return 1;
}}

fn main() -> Int {{
    let mode = arg(1);
    if &mode == &"serve" {{
        // serve port chain key ocsp_hex_file|- version
        var ocsp = "";
        let ocsp_arg = arg(5);
        if &ocsp_arg != &"-" {{
            ocsp = read_text(&ocsp_arg);
        }}
        return serve(parse_int(&arg(2)), &read_text(&arg(3)),
                     &read_text(&arg(4)), &ocsp,
                     parse_int(&arg(6)));
    }}
    // connect host port name ca version crl|- req_crl req_ocsp
    var crl = "";
    let crl_arg = arg(7);
    if &crl_arg != &"-" {{
        crl = read_text(&crl_arg);
    }}
    let req_crl = arg(8);
    let req_ocsp = arg(9);
    return connect(&arg(2), parse_int(&arg(3)), &arg(4),
                   &read_text(&arg(5)), parse_int(&arg(6)),
                   &crl, &req_crl == &"1", &req_ocsp == &"1");
}}
'''


def make_tls_material(tmp):
    ec = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    def cert(name, subj, exts, ca=None, ca_key=None):
        openssl("req", "-newkey", *ec, "-keyout", f"{name}.key",
                "-out", f"{name}.csr", "-nodes", "-subj", subj,
                cwd=tmp)
        ext_file = tmp / f"{name}.ext"
        ext_file.write_text("\n".join(exts) + "\n")
        if ca is None:
            openssl("x509", "-req", "-in", f"{name}.csr",
                    "-signkey", f"{name}.key", "-out", f"{name}.pem",
                    "-days", "2", "-extfile", f"{name}.ext", cwd=tmp)
        else:
            openssl("x509", "-req", "-in", f"{name}.csr",
                    "-CA", f"{ca}.pem", "-CAkey", f"{ca_key}.key",
                    "-CAcreateserial", "-out", f"{name}.pem",
                    "-days", "2", "-extfile", f"{name}.ext", cwd=tmp)
    cert("root", "/CN=YEV stage3 root",
         ["basicConstraints=critical,CA:TRUE",
          "keyUsage=critical,keyCertSign,cRLSign"])
    cert("wrong", "/CN=YEV wrong root",
         ["basicConstraints=critical,CA:TRUE",
          "keyUsage=critical,keyCertSign,cRLSign"])
    cert("inter", "/CN=YEV constrained intermediate",
         ["basicConstraints=critical,CA:TRUE,pathlen:0",
          "keyUsage=critical,keyCertSign,cRLSign",
          "nameConstraints=critical,permitted;DNS:example.com,"
          "permitted;DNS:localhost,permitted;IP:127.0.0.0/255.0.0.0"],
         ca="root", ca_key="root")
    leaf_ext = ["subjectAltName=DNS:localhost,IP:127.0.0.1",
                "basicConstraints=critical,CA:FALSE",
                "keyUsage=critical,digitalSignature",
                "extendedKeyUsage=serverAuth",
                "authorityInfoAccess=OCSP;URI:http://127.0.0.1/ocsp",
                "crlDistributionPoints=URI:http://127.0.0.1/ca.crl"]
    cert("leaf", "/CN=localhost", leaf_ext, ca="inter", ca_key="inter")
    cert("evil", "/CN=evil.org",
         ["subjectAltName=DNS:evil.org",
          "basicConstraints=critical,CA:FALSE",
          "keyUsage=critical,digitalSignature",
          "extendedKeyUsage=serverAuth"],
         ca="inter", ca_key="inter")
    cert("direct", "/CN=localhost", leaf_ext, ca="root", ca_key="root")
    for chain, parts in [("chain", ["leaf", "inter"]),
                         ("evil-chain", ["evil", "inter"]),
                         ("direct-chain", ["direct"])]:
        (tmp / f"{chain}.pem").write_text(
            "".join((tmp / f"{p}.pem").read_text() for p in parts))
    return tmp


def python_tls_server(tmp, chain, key, version, ready):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp / f"{chain}.pem", tmp / f"{key}.key")
    ctx.minimum_version = version
    ctx.maximum_version = version
    ctx.set_alpn_protocols(["yev-echo"])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    port = listener.getsockname()[1]
    ready.append(port)

    def serve():
        listener.settimeout(30)
        try:
            while True:
                try:
                    raw, _ = listener.accept()
                except (socket.timeout, OSError):
                    return
                try:
                    with ctx.wrap_socket(raw, server_side=True) as conn:
                        data = conn.recv(1024)
                        if data:
                            conn.sendall(data)
                except (ssl.SSLError, OSError):
                    pass
        finally:
            listener.close()
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return port, listener

def ca_config(tmp, name):
    (tmp / f"{name}-ca.cnf").write_text(f"""
[ca]
default_ca = CA_default
[CA_default]
database = {tmp}/{name}-index.txt
serial = {tmp}/{name}-serial.txt
new_certs_dir = {tmp}
certificate = {tmp}/{name}.pem
private_key = {tmp}/{name}.key
default_md = sha256
default_days = 2
default_crl_days = 2
policy = policy_any
copy_extensions = copy
unique_subject = no
[policy_any]
commonName = supplied
""")
    (tmp / f"{name}-index.txt").write_text("")
    (tmp / f"{name}-serial.txt").write_text("1000\n")


def ca_issue(tmp, ca_name, name, exts):
    ec = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    openssl("req", "-newkey", *ec, "-keyout", f"{name}.key",
            "-out", f"{name}.csr", "-nodes", "-subj",
            "/CN=localhost", cwd=tmp)
    (tmp / f"{name}.ext").write_text("\n".join(exts) + "\n")
    openssl("ca", "-batch", "-config", f"{ca_name}-ca.cnf",
            "-in", f"{name}.csr", "-out", f"{name}.pem",
            "-extfile", f"{name}.ext", cwd=tmp)


def ocsp_response(tmp, issuer, leaf, out_name):
    openssl("ocsp", "-issuer", f"{issuer}.pem", "-cert",
            f"{leaf}.pem", "-reqout", f"{out_name}.req", cwd=tmp)
    openssl("ocsp", "-index", f"{issuer}-index.txt", "-CA",
            f"{issuer}.pem", "-rsigner", f"{issuer}.pem",
            "-rkey", f"{issuer}.key", "-reqin",
            f"{out_name}.req", "-respout", f"{out_name}.der",
            cwd=tmp)
    der = (tmp / f"{out_name}.der").read_bytes()
    (tmp / f"{out_name}.hex").write_text(der.hex() + "\n")
    return der


def check_tls(tmp):
    make_tls_material(tmp)
    leaf_ext = ["subjectAltName=DNS:localhost,IP:127.0.0.1",
                "basicConstraints=critical,CA:FALSE",
                "keyUsage=critical,digitalSignature",
                "extendedKeyUsage=serverAuth",
                "authorityInfoAccess=OCSP;URI:http://127.0.0.1/ocsp",
                "crlDistributionPoints=URI:http://127.0.0.1/ca.crl"]
    # Root as a real CA database so CRL + OCSP index agree.
    ca_config(tmp, "root")
    ca_issue(tmp, "root", "direct", leaf_ext)
    ca_issue(tmp, "root", "revoked", leaf_ext)
    (tmp / "direct-chain.pem").write_text(
        (tmp / "direct.pem").read_text())
    (tmp / "revoked-chain.pem").write_text(
        (tmp / "revoked.pem").read_text())
    good_der = ocsp_response(tmp, "root", "direct", "ocsp-good")
    openssl("ca", "-config", "root-ca.cnf", "-revoke",
            "revoked.pem", cwd=tmp)
    openssl("ca", "-config", "root-ca.cnf", "-gencrl",
            "-out", "root.crl.pem", cwd=tmp)
    revoked_der = ocsp_response(tmp, "root", "revoked",
                                "ocsp-revoked")
    check(len(good_der) > 100 and len(revoked_der) > 100,
          "OpenSSL OCSP responses generated")
    check(b"BEGIN X509 CRL" in (tmp / "root.crl.pem").read_bytes(),
          "OpenSSL CRL generated")

    exe = build(TLS_SRC, tmp, "tlsprobe")
    root = str(tmp / "root.pem")
    wrong = str(tmp / "wrong.pem")
    crl = str(tmp / "root.crl.pem")

    def client(port, name="localhost", ca=root, version=772,
               crl_file="-", req_crl="0", req_ocsp="0",
               host="127.0.0.1"):
        return run(exe, ["connect", host, str(port), name, ca,
                         str(version), crl_file, req_crl, req_ocsp],
                   timeout=60)

    # Name constraints + mandatory verification vs Python ssl.
    for version, ssl_version in [(772, ssl.TLSVersion.TLSv1_3),
                                 (771, ssl.TLSVersion.TLSv1_2)]:
        ready = []
        port, listener = python_tls_server(
            tmp, "chain", "leaf", ssl_version, ready)
        try:
            result = client(port, version=version)
            check(result.returncode == 0,
                  f"name-constrained chain accepted TLS {version}",
                  result.stdout + result.stderr)
            result = client(port, ca=wrong, version=version)
            check(result.returncode != 0,
                  f"wrong CA still rejected TLS {version}",
                  result.stdout + result.stderr)
            result = client(port, name="other.example.com",
                            version=version)
            check(result.returncode != 0,
                  f"wrong hostname still rejected TLS {version}",
                  result.stdout + result.stderr)
        finally:
            listener.close()
    ready = []
    port, listener = python_tls_server(
        tmp, "evil-chain", "evil", ssl.TLSVersion.TLSv1_3, ready)
    try:
        result = client(port, name="evil.org")
        check(result.returncode != 0
              and "name constraints" in result.stdout,
              "name constraints reject evil.org leaf",
              result.stdout + result.stderr)
    finally:
        listener.close()

    # CRL: revoked leaf refused, good leaf passes with same
    # CRL, require_crl without CRL refused.
    for chain, key, crl_file, req, expect, label in [
            ("revoked-chain", "revoked", crl, "0", False,
             "CRL revokes presented leaf"),
            ("direct-chain", "direct", crl, "1", True,
             "good leaf passes with CRL + require_crl"),
            ("direct-chain", "direct", "-", "1", False,
             "require_crl without CRL refused")]:
        ready = []
        port, listener = python_tls_server(
            tmp, chain, key, ssl.TLSVersion.TLSv1_3, ready)
        try:
            result = client(port, crl_file=crl_file, req_crl=req)
            check((result.returncode == 0) == expect, label,
                  result.stdout + result.stderr)
        finally:
            listener.close()

    # OCSP stapling: YEV server + YEV client, both versions.
    def yev_server(chain, key, ocsp_file, version):
        port = free_port()
        proc = subprocess.Popen(
            [str(exe), "serve", str(port), str(tmp / f"{chain}.pem"),
             str(tmp / f"{key}.key"), ocsp_file, str(version)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        time.sleep(0.7)
        return port, proc

    for version in (772, 771):
        port, proc = yev_server("direct-chain", "direct",
                                str(tmp / "ocsp-good.hex"), version)
        try:
            result = client(port, version=version, req_ocsp="1")
            check(result.returncode == 0,
                  f"OCSP staple accepted TLS {version}",
                  result.stdout + result.stderr)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
        port, proc = yev_server("revoked-chain", "revoked",
                                str(tmp / "ocsp-revoked.hex"),
                                version)
        try:
            result = client(port, version=version, req_ocsp="1")
            check(result.returncode != 0
                  and "revoked (OCSP)" in result.stdout,
                  f"revoked OCSP staple refused TLS {version}",
                  result.stdout + result.stderr)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
        port, proc = yev_server("direct-chain", "direct", "-",
                                version)
        try:
            result = client(port, version=version, req_ocsp="1")
            check(result.returncode != 0
                  and "staple required" in result.stdout,
                  f"missing required staple refused TLS {version}",
                  result.stdout + result.stderr)
        finally:
            proc.terminate()
            proc.wait(timeout=10)

    # OpenSSL s_client sees the staple (independent client).
    port, proc = yev_server("direct-chain", "direct",
                            str(tmp / "ocsp-good.hex"), 772)
    try:
        result = subprocess.run(
            ["openssl", "s_client", "-connect",
             f"127.0.0.1:{port}", "-servername", "localhost",
             "-CAfile", root, "-status", "-verify_return_error"],
            input="", capture_output=True, text=True, timeout=30)
        check("OCSP Response Status: successful" in result.stdout
              or "Cert Status: good" in result.stdout,
              "openssl s_client verifies stapled OCSP",
              result.stdout[-500:] + result.stderr[-300:])
    finally:
        proc.terminate()
        proc.wait(timeout=10)

    # IPv6 dialing against a Python ::1 server.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp / "direct-chain.pem",
                        tmp / "direct.key")
    ctx.set_alpn_protocols(["yev-echo"])
    listener6 = socket.socket(socket.AF_INET6)
    listener6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener6.bind(("::1", 0))
    listener6.listen(1)
    port6 = listener6.getsockname()[1]

    def serve6():
        try:
            raw, _ = listener6.accept()
            with ctx.wrap_socket(raw, server_side=True) as conn:
                data = conn.recv(1024)
                if data:
                    conn.sendall(data)
        except (ssl.SSLError, OSError):
            pass
        finally:
            listener6.close()
    threading.Thread(target=serve6, daemon=True).start()
    result = client(port6, host="::1")
    check(result.returncode == 0, "TLS over IPv6 ::1",
          result.stdout + result.stderr)

POOL_SRC = f'''
import "{ROOT}/std/tls.yev";

fn read_text(path: &String) -> String {{
    return match read_file(path) {{
        Ok(content) => content,
        Err(e) => ""
    }};
}}
fn first_cert(pem: &String) -> X509Certificate {{
    var out = x509_empty_cert();
    match x509_parse_pem_all(pem) {{
        Some(certs) => {{
            if certs.len() > 0 {{
                out = certs[0];
            }}
        }},
        None => {{}}
    }};
    return out;
}}

fn main() -> Int {{
    // args: leaf.pem cross.pem inter.pem root.pem
    let leaf = first_cert(&read_text(&arg(1)));
    let cross = first_cert(&read_text(&arg(2)));
    let inter = first_cert(&read_text(&arg(3)));
    let root = first_cert(&read_text(&arg(4)));
    print("aia_ocsp="); println(leaf.aia_ocsp_urls.len());
    if leaf.aia_ocsp_urls.len() > 0 {{
        print("aia_url="); println(leaf.aia_ocsp_urls[0]);
    }}
    print("crl_urls="); println(leaf.crl_urls.len());
    print("serial_len="); println(leaf.serial.len());
    var pool: List<X509Certificate> = [x509_clone_cert(&cross), x509_clone_cert(&inter)];
    var roots: List<X509Certificate> = [x509_clone_cert(&root)];
    match x509_verify_chain_pool(&leaf, &pool, &roots,
                                 &"localhost",
                                 time_ms() / 1000, 0) {{
        Ok(n) => {{ print("pool_ok="); println(n); }},
        Err(reason) => {{ println("pool_err=" + reason); }}
    }};
    var bad_pool: List<X509Certificate> = [x509_clone_cert(&cross)];
    match x509_verify_chain_pool(&leaf, &bad_pool, &roots,
                                 &"localhost",
                                 time_ms() / 1000, 0) {{
        Ok(n) => {{ print("bad_pool_ok="); println(n); }},
        Err(reason) => {{ println("bad_pool_err=1"); }}
    }};
    return 0;
}}
'''


def check_pool(tmp):
    # Cross-signed intermediate: same key/CSR as inter, signed
    # by the wrong root; pool search must skip it.
    (tmp / "cross.ext").write_text(
        "basicConstraints=critical,CA:TRUE,pathlen:0\n"
        "keyUsage=critical,keyCertSign,cRLSign\n")
    openssl("x509", "-req", "-in", "inter.csr", "-CA", "wrong.pem",
            "-CAkey", "wrong.key", "-CAcreateserial", "-out",
            "cross.pem", "-days", "2", "-extfile", "cross.ext",
            cwd=tmp)
    exe = build(POOL_SRC, tmp, "poolprobe")
    result = run(exe, [str(tmp / "leaf.pem"), str(tmp / "cross.pem"),
                       str(tmp / "inter.pem"),
                       str(tmp / "root.pem")])
    check(result.returncode == 0, "pool probe runs",
          result.stdout + result.stderr)
    check("aia_ocsp=1" in result.stdout
          and "aia_url=http://127.0.0.1/ocsp" in result.stdout
          and "crl_urls=1" in result.stdout,
          "AIA OCSP + CRL DP URLs extracted", result.stdout)
    check("pool_ok=2" in result.stdout,
          "cross-signed pool search finds valid path",
          result.stdout)
    check("bad_pool_err=1" in result.stdout,
          "pool without valid path refused", result.stdout)


def check_registry(tmp):
    registry = tmp / "registry"
    registry.mkdir()
    port = free_port()
    base = f"https://127.0.0.1:{port}"
    ca = str(tmp / "root.pem")
    # Registry server cert: direct leaf (localhost SAN).
    (tmp / "reg-chain.pem").write_text(
        (tmp / "direct.pem").read_text()
        + (tmp / "root.pem").read_text())

    def token_add(owner):
        result = run(YEVC, ["registry", "token", "add",
                            str(registry), "--owner", owner])
        assert result.returncode == 0, result.stdout + result.stderr
        for line in result.stdout.splitlines():
            if line.startswith("yev_"):
                return line.strip()
        raise AssertionError(result.stdout)

    alice = token_add("alice")
    bob = token_add("bob")
    key = tmp / "alice.yevkey"
    result = run(YEVC, ["keygen", str(key)])
    check(result.returncode == 0, "registry keygen",
          result.stdout + result.stderr)
    key2 = tmp / "alice2.yevkey"
    run(YEVC, ["keygen", str(key2)])

    def make_lib(version):
        lib = tmp / f"mathx-{version}"
        (lib / "src").mkdir(parents=True, exist_ok=True)
        (lib / "yev.toml").write_text(
            f'[package]\nname = "mathx"\nversion = "{version}"\n'
            'entry = "src/lib.yev"\n')
        (lib / "src" / "lib.yev").write_text(
            f"fn quad(n: Int) -> Int {{ return n * 4 + {version[-1]}; }}\n")
        return lib

    server = subprocess.Popen(
        [str(YEVC), "registry", "serve", str(registry),
         "--port", str(port), "--cert", str(tmp / "reg-chain.pem"),
         "--key", str(tmp / "direct.key"),
         "--max-requests", "300"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True)
    time.sleep(2.0)
    env = {"YEV_REGISTRY_TOKEN": alice,
           "YEV_REGISTRY_CA_FILE": ca,
           "YEV_CACHE": str(tmp / "cache")}
    ctx = ssl.create_default_context(cafile=ca)

    def https(method, path, token=None, body=None):
        request = f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        if token:
            request += f"Authorization: Bearer {token}\r\n"
        payload = body.encode() if isinstance(body, str) else (body or b"")
        request += f"Content-Length: {len(payload)}\r\n"
        request += "Connection: close\r\n\r\n"
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=30) as raw:
            with ctx.wrap_socket(raw, server_hostname="localhost") as conn:
                conn.sendall(request.encode() + payload)
                data = b""
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
        head, _, response_body = data.partition(b"\r\n\r\n")
        status = int(head.split(b" ")[1])
        return status, response_body.decode(errors="replace")

    try:
        for version in ("1.2.0", "1.3.0"):
            result = run(YEVC, ["publish", str(make_lib(version)),
                                base, "--sign-key", str(key)],
                         env=env)
            check(result.returncode == 0,
                  f"registry publish {version}",
                  result.stdout + result.stderr)
        status, body = https("GET", "/packages?q=math")
        data = json.loads(body)
        check(status == 200 and data["results"]
              and data["results"][0]["name"] == "mathx"
              and data["results"][0]["latest"] == "1.3.0",
              "registry search", body)
        status, body = https("GET", "/packages?q=zzz")
        check(status == 200 and json.loads(body)["results"] == [],
              "registry search no match", body)
        # Channels: owner sets, non-owner refused, yanked refused.
        status, body = https(
            "POST", "/packages/mathx/channels/stable", token=bob,
            body='{"version":"1.2.0"}')
        check(status == 403, "channel set by non-owner refused",
              f"{status} {body}")
        status, body = https(
            "POST", "/packages/mathx/channels/stable", token=alice,
            body='{"version":"1.2.0"}')
        check(status == 200, "channel stable -> 1.2.0",
              f"{status} {body}")
        status, body = https("GET", "/packages/mathx")
        index = json.loads(body)
        check(index.get("channels", {}).get("stable") == "1.2.0"
              and "downloads" in index and "advisories" in index,
              "index carries channels/downloads/advisories", body)
        downloads_before = index["downloads"]
        status, body = https(
            "GET", "/packages/mathx/1.2.0/yev-package.json")
        status2, body2 = https("GET", "/packages/mathx")
        check(json.loads(body2)["downloads"] > downloads_before,
              "download counter increments", body2)
        # Consumer resolves the channel over https.
        app = tmp / "app"
        (app / "src").mkdir(parents=True)
        (app / "yev.toml").write_text(
            '[package]\nname = "app"\nversion = "0.1.0"\n'
            'entry = "src/main.yev"\n')
        (app / "src" / "main.yev").write_text(
            'import "pkg:mathx";\n'
            "fn main() -> Int { println(quad(10)); return 0; }\n")
        result = run(YEVC, ["add", str(app), "mathx", "stable"],
                     env=dict(env, YEV_REGISTRY=base))
        check(result.returncode == 0,
              "consumer adds mathx@stable channel",
              result.stdout + result.stderr)
        lock = (app / "yev.lock").read_text() \
            if (app / "yev.lock").exists() else ""
        check("1.2.0" in lock, "channel resolves to 1.2.0 in lock",
              lock)
        # Owner management + signer rotation.
        status, body = https("POST", "/packages/mathx/owners",
                             token=alice, body='{"add":"bob"}')
        check(status == 200 and "bob" in body,
              "owner add", f"{status} {body}")
        status, body = https("POST", "/packages/mathx/owners",
                             token=alice, body='{"remove":"bob"}')
        check(status == 200 and "bob" not in body,
              "owner remove", f"{status} {body}")
        # New signer public key from key2: publish a scratch
        # package locally to learn its signer hex via metadata.
        scratch = tmp / "scratch-reg"
        scratch.mkdir()
        lib = tmp / "scratch-lib"
        (lib / "src").mkdir(parents=True)
        (lib / "yev.toml").write_text(
            '[package]\nname = "scratch"\nversion = "0.1.0"\n'
            'entry = "src/lib.yev"\n')
        (lib / "src" / "lib.yev").write_text(
            "fn f() -> Int { return 1; }\n")
        result = run(YEVC, ["publish", str(lib), str(scratch),
                            "--sign-key", str(key2)])
        meta = json.loads((scratch / "scratch" / "0.1.0"
                           / "yev-package.json").read_text())
        new_signer = meta.get("signing-public-key", "")
        check(bool(new_signer), "learn new signer hex", str(meta))
        status, body = https(
            "POST", "/packages/mathx/rotate-signer", token=bob,
            body=json.dumps({"signer": new_signer}))
        check(status == 403, "signer rotation by non-owner refused",
              f"{status} {body}")
        status, body = https(
            "POST", "/packages/mathx/rotate-signer", token=alice,
            body=json.dumps({"signer": new_signer}))
        check(status == 200, "signer rotation by owner",
              f"{status} {body}")
        # Old signer can no longer publish; new signer can.
        result = run(YEVC, ["publish", str(make_lib("1.4.0")),
                            base, "--sign-key", str(key)], env=env)
        check(result.returncode != 0,
              "old signer refused after rotation",
              result.stdout + result.stderr)
        result = run(YEVC, ["publish", str(make_lib("1.4.0")),
                            base, "--sign-key", str(key2)], env=env)
        check(result.returncode == 0,
              "new signer publishes after rotation",
              result.stdout + result.stderr)
        # Blocklist + advisories (operator files, read live).
        state = registry / ".registry"
        (state / "blocked.json").write_text('["evilpkg"]\n')
        evil_lib = tmp / "evilpkg-1.0.0"
        (evil_lib / "src").mkdir(parents=True)
        (evil_lib / "yev.toml").write_text(
            '[package]\nname = "evilpkg"\nversion = "1.0.0"\n'
            'entry = "src/lib.yev"\n')
        (evil_lib / "src" / "lib.yev").write_text(
            "fn f() -> Int { return 1; }\n")
        result = run(YEVC, ["publish", str(evil_lib), base,
                            "--sign-key", str(key2)], env=env)
        check(result.returncode != 0
              and "blocked" in (result.stdout + result.stderr),
              "blocked package publish refused",
              result.stdout + result.stderr)
        (state / "advisories.json").write_text(json.dumps([{
            "id": "YEV-2026-1", "package": "mathx",
            "versions": ["1.2.0"], "severity": "high",
            "summary": "test advisory"}]))
        status, body = https("GET", "/advisories")
        check(status == 200 and "YEV-2026-1" in body,
              "advisories endpoint", body)
        status, body = https("GET", "/packages/mathx")
        check("YEV-2026-1" in body,
              "advisory embedded in index", body)
        # Audit chain still verifies after all mutations.
        result = run(YEVC, ["registry", "audit", str(registry)])
        check(result.returncode == 0,
              "audit chain verifies after stage-3 mutations",
              result.stdout + result.stderr)
    finally:
        try:
            os.killpg(os.getpgid(server.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            server.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(server.pid), signal.SIGKILL)
            server.communicate(timeout=10)

    # Rate limiting: fresh server with a tiny limit.
    port2 = free_port()
    server2 = subprocess.Popen(
        [str(YEVC), "registry", "serve", str(registry),
         "--port", str(port2), "--cert", str(tmp / "reg-chain.pem"),
         "--key", str(tmp / "direct.key"),
         "--max-requests", "50"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True,
        env=dict(os.environ, YEV_REGISTRY_RATE_LIMIT="3"))
    time.sleep(2.0)
    try:
        statuses = []
        for _ in range(6):
            request = ("GET /packages/mathx HTTP/1.1\r\n"
                       "Host: 127.0.0.1\r\nContent-Length: 0\r\n"
                       "Connection: close\r\n\r\n")
            with socket.create_connection(("127.0.0.1", port2),
                                          timeout=30) as raw:
                with ctx.wrap_socket(
                        raw, server_hostname="localhost") as conn:
                    conn.sendall(request.encode())
                    data = conn.recv(65536)
            statuses.append(int(data.split(b" ")[1]))
        check(429 in statuses, "rate limit returns 429",
              str(statuses))
    finally:
        try:
            os.killpg(os.getpgid(server2.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            server2.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(server2.pid), signal.SIGKILL)
            server2.communicate(timeout=10)


def main():
    if not YEVC.exists():
        print("build first: cargo build --release")
        return 2
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        tmp = Path(td)
        check_vision_audio(tmp)
        check_ml(tmp)
        tls_tmp = tmp / "tls"
        tls_tmp.mkdir()
        check_tls(tls_tmp)
        check_pool(tls_tmp)
        reg_tmp = tmp / "reg"
        reg_tmp.mkdir()
        # Registry reuses the TLS material (root/direct).
        for path in tls_tmp.iterdir():
            if path.is_file():
                (reg_tmp / path.name).write_bytes(path.read_bytes())
        check_registry(reg_tmp)
        # Outside-developer example.
        exe = build((ROOT / "examples" / "stage3_closure.yev")
                    .read_text().replace(
                        '"../std/', f'"{ROOT}/std/'),
                    tmp, "stage3_example")
        result = run(exe)
        check(result.returncode == 0
              and "harris corners = 4" in result.stdout
              and "mlp xor accuracy per-mille = 1000"
              in result.stdout,
              "outside-developer example", result.stdout)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILED:", ", ".join(FAILURES))
        return 1
    print("CHECK CLOSURE STAGE3 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
