#!/usr/bin/env python3
"""Closure batch 12 stage 4 independent reference checks.

Inheritance: pattern-matching downcast (struct/variant/
or/guard/nested/borrowed/let-else forms), sealed
exhaustiveness, RTTI builtins over the dynamic class,
formatter-preserved `init` (class + impl, idempotent),
and rejection diagnostics. Game: rotating-body TOI
checked against an independent Python polygon-distance
root find, CCD bounce, multi-track binary replay
YEVREPLAY3 decoded/encoded independently in Python
(binascii CRC-32), v2 info/frame_at/merge, corruption
refusals. MQTT bridging: decision layer (mapping, QoS
cap, retain modes, loop/hop drops, validation), live
forwarding both ways between two YEV brokers including
a loop-path drop and retained state notifications, and
reconnect + bounded queue flush against an independent
Python MQTT 5.0 fake remote broker that drops the
bridge connection mid-run. Plus the outside trial
examples/closure12_stage4.yev.

Usage: python3 scripts/check_closure12_stage4.py
Uses ./target/release/yevc (build it first).
"""
import binascii
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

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


def run(exe, args=(), timeout=120):
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout)


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def markers(out, expected, label):
    for marker in expected:
        check(marker in out, f"{label} marker {marker!r}",
              out[-2000:])


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------------------------------------------------------- inheritance

INHERITANCE_YEV = r'''
trait Pet { fn speak(self: &Self) -> String; }
abstract class Animal implements Pet {
    pub name: String,
    pub abstract fn speak(self: &Self) -> String;
}
class Dog extends Animal {
    pub breed: String,
    pub init(name: String, breed: String) {
        return Dog { name: name, breed: breed };
    }
    pub override fn speak(self: &Self) -> String {
        return "woof";
    }
    pub fn fetch(self: &Self) -> Int { return 7; }
}
class Puppy extends Dog {
    pub init(name: String) {
        return Puppy { name: name, breed: "pup" };
    }
}
final class Cat extends Animal {
    pub lives: Int = 9,
    pub init(name: String) { return Cat { name: name }; }
    pub override fn speak(self: &Self) -> String {
        return "meow";
    }
}
class Rock {
    pub weight: Int = 3,
    pub init() { return Rock {}; }
}
sealed class Shape { }
class Circle extends Shape {
    pub r: Float,
    pub init(r: Float) { return Circle { r: r }; }
}
class Square extends Shape {
    pub s: Float,
    pub init(s: Float) { return Square { s: s }; }
}
fn describe(a: Animal) -> String {
    return match a {
        Dog { breed: "lab", name, .. } => "lab:" + name,
        Dog(d) if d.fetch() == 7 => "dog:" + d.breed,
        Cat { lives, .. } => "cat:" + to_string(lives),
        _ => "other"
    };
}
fn area(s: Shape) -> Float {
    return match s {
        Circle(c) => c.r * c.r,
        Square { s: side, .. } => side * side
    };
}
fn borrowed(a: &Animal) -> String {
    return match a {
        Dog(d) => "borrowed:" + d.breed,
        _ => "borrowed:other"
    };
}
fn main() -> Int {
    let a: Animal = Dog::new("rex", "lab");
    println(describe(a));
    let b: Animal = Puppy::new("pip");
    println(describe(b));
    let c: Animal = Cat::new("tom");
    println(describe(c));
    println(to_string(area(Circle::new(2.0))));
    println(to_string(area(Square::new(3.0))));
    let d: Animal = Dog::new("rex", "lab");
    println(borrowed(&d));
    // Nested + or-pattern downcast.
    let pair = (d, 5);
    let nested = match pair {
        (Dog { breed, .. }, 5) => "nested:" + breed,
        _ => "nested:other"
    };
    println(nested);
    let e: Animal = Cat::new("tom");
    let ored = match e {
        Dog { name, .. } | Cat { name, .. } => "or:" + name,
        _ => "or:other"
    };
    println(ored);
    // if-let and let-else downcast.
    let f: Animal = Dog::new("fido", "pug");
    if let Dog(dog) = f {
        println("iflet:" + dog.name);
    }
    let g: Animal = Cat::new("x");
    let Dog(dd) = g else {
        println("letelse:not-dog");
        let h: Animal = Dog::new("rex", "lab");
        println("rtti " + class_name(&h) + "|"
            + class_parent_name(&h) + "|"
            + class_ancestors(&h) + "|"
            + to_string(class_depth(&h)) + "|"
            + to_string(class_is_abstract(&h)) + "|"
            + to_string(class_is_final(&h)) + "|"
            + to_string(class_is_sealed(&h)));
        println("fields " + class_fields(&h));
        println("methods " + class_methods(&h));
        println("traits " + class_traits(&h));
        println("subclasses [" + class_subclasses(&h) + "]");
        println("metadata " + class_metadata(&h));
        let cat: Animal = Cat::new("tom");
        println("cat final "
            + to_string(class_is_final(&cat))
            + " fields " + class_fields(&cat));
        let shape: Shape = Circle::new(1.0);
        println("shape dynamic " + class_name(&shape)
            + " sealed "
            + to_string(class_is_sealed(&shape)));
        let rock = Rock::new();
        println("rock " + class_name(&rock) + " depth "
            + to_string(class_depth(&rock)) + " fields "
            + class_fields(&rock));
        return 0;
    };
    println("unreachable " + dd.name);
    return 1;
}
'''


def inheritance_checks(tmp):
    exe = build(INHERITANCE_YEV, tmp, "inheritance12")
    result = run(exe)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "inheritance exit 0", out)
    lines = result.stdout.strip().split("\n")
    expected = [
        "lab:rex", "dog:pup", "cat:9", "4", "9",
        "borrowed:lab", "nested:lab", "or:tom",
        "iflet:fido", "letelse:not-dog",
        "rtti Dog|Animal|Dog,Animal|1|false|false|false",
        "fields name:String,breed:String",
        "methods speak,new,fetch",
        "traits Pet",
        "subclasses [Puppy]",
        "metadata name=Dog;parent=Animal;depth=1;"
        "abstract=false;final=false;sealed=false;"
        "fields=name:String,breed:String;"
        "methods=speak,new,fetch;traits=Pet;"
        "subclasses=Puppy",
        "cat final true fields name:String,lives:Int",
        "shape dynamic Circle sealed false",
        "rock Rock depth 0 fields weight:Int",
    ]
    check(lines == expected, "inheritance exact output",
          str(lines))

    rejections = [
        ("unrelated class pattern", """
class Animal { pub name: String = "a", }
class Rock { pub weight: Int = 3, }
fn f(a: Animal) -> Int {
    return match a { Rock(r) => r.weight, _ => 0 };
}
fn main() -> Int { return 0; }
""", "E102", "unrelated class"),
        ("class pattern arity", """
class Animal { pub name: String = "a", }
class Dog extends Animal { }
fn f(a: Animal) -> Int {
    return match a { Dog(x, y) => 1, _ => 0 };
}
fn main() -> Int { return 0; }
""", "E102", "at most one value"),
        ("sealed non-exhaustive", """
sealed class Shape { }
class Circle extends Shape { pub r: Float = 1.0, }
class Square extends Shape { pub s: Float = 1.0, }
fn f(s: Shape) -> Float {
    return match s { Circle(c) => c.r };
}
fn main() -> Int { return 0; }
""", "E103", "non-exhaustive"),
        ("rtti on Int", """
fn main() -> Int {
    let x = 1;
    println(class_fields(&x));
    return 0;
}
""", "E102", "needs a class value"),
        ("rtti depth on String", """
fn main() -> Int {
    let s = "hi";
    println(class_depth(&s));
    return 0;
}
""", "E102", "needs a class value"),
        ("struct pattern unrelated", """
class Animal { pub name: String = "a", }
class Rock { pub weight: Int = 3, }
fn f(a: Animal) -> Int {
    return match a {
        Rock { weight, .. } => weight, _ => 0
    };
}
fn main() -> Int { return 0; }
""", "E102", "cannot match"),
    ]
    for label, src, code, fragment in rejections:
        path = tmp / "reject12.yev"
        path.write_text(src)
        result = subprocess.run(
            [str(YEVC), "check", str(path)],
            capture_output=True, text=True, timeout=120)
        check(result.returncode != 0
              and code in result.stderr
              and fragment in result.stderr,
              f"inheritance rejection: {label}",
              result.stderr[:300])

    # Formatter: init preserved in class and impl,
    # idempotent, and the formatted program still runs.
    fmt_src = """
class Animal {
    protected name: String,
    pub init(name: String) {
        return Animal { name: name };
    }
    pub fn label(self: &Self) -> String {
        return self.name.slice(0, self.name.len());
    }
}
class Dog extends Animal {
    pub init(name: String) {
        super(name);
        return Dog {};
    }
}
struct Point { x: Int, y: Int }
impl Point {
    init(x: Int, y: Int) {
        return Point { x: x, y: y };
    }
}
fn main() -> Int {
    let d = Dog::new("rex");
    let p = Point::new(3, 4);
    println(d.label() + " " + to_string(p.x + p.y));
    return 0;
}
"""
    path = tmp / "fmt_init12.yev"
    path.write_text(fmt_src)
    first = subprocess.run(
        [str(YEVC), "fmt", str(path)],
        capture_output=True, text=True, timeout=120)
    check(first.returncode == 0
          and first.stdout.count("pub init(") == 2
          and "\n    init(x: Int, y: Int)" in first.stdout
          and "fn new" not in first.stdout,
          "formatter preserves init (class + impl)",
          first.stdout + first.stderr)
    path.write_text(first.stdout)
    second = subprocess.run(
        [str(YEVC), "fmt", str(path)],
        capture_output=True, text=True, timeout=120)
    check(second.returncode == 0
          and second.stdout == first.stdout,
          "formatter init idempotent", second.stderr[:200])
    exe = build(first.stdout, tmp, "fmt_init12_run")
    check(run(exe).stdout.strip() == "rex 7",
          "formatted init program runs")


# ---------------------------------------------------------------- game

GAME_YEV = r'''
__IMPORT__
fn hex_of(data: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < data.len() {
        let b = data.byte_at(i);
        out += digits.slice(b / 16, b / 16 + 1)
            + digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    // Translating TOI: contact at t = 0.3 exactly.
    var a = game_body_new(0.0, 0.0, 1.0, 1.0, 1.0);
    a.vx = 10.0;
    var wall = game_body_new(5.0, 0.0, 1.0, 1.0, 1.0);
    wall.immovable = true;
    let hit = game_body_toi(&a, &wall, 1.0);
    println("trans " + to_string(hit.hit) + " "
        + to_string(hit.time) + " " + to_string(hit.nx)
        + " " + to_string(hit.px));
    // Rotating bar tunnelling through a small target:
    // both endpoints miss, TOI must find the contact.
    var bar = game_body_new(0.0, 0.0, 3.0, 0.2, 1.0);
    bar.ang_vel_deg = 720.0;
    var target = game_body_new(0.0, 2.5, 0.3, 0.3, 1.0);
    target.immovable = true;
    let hit2 = game_body_toi(&bar, &target, 0.5);
    println("rot " + to_string(hit2.hit) + " "
        + to_string(hit2.time));
    println("endpoints "
        + to_string(game_obb_sat(&game_body_obb(&bar),
            &game_body_obb(&target)).hit)
        + " " + to_string(game_obb_sat(
            &game_body_obb_at(&bar, 0.5),
            &game_body_obb(&target)).hit));
    // Grazing rotating contact and a clean miss.
    var graze_bar = game_body_new(0.0, 0.0, 2.0, 0.1, 1.0);
    graze_bar.ang_vel_deg = 360.0;
    var graze_target = game_body_new(0.0, 2.24, 0.25, 0.25, 1.0);
    graze_target.immovable = true;
    println("graze " + to_string(
        game_body_toi(&graze_bar, &graze_target, 0.5).hit));
    var far = game_body_new(100.0, 0.0, 1.0, 1.0, 1.0);
    println("miss " + to_string(game_body_toi(&a, &far, 1.0).hit));
    // Already overlapping: toi 0 with depth.
    var overlap = game_body_new(1.0, 0.0, 1.0, 1.0, 1.0);
    let hit3 = game_body_toi(&a, &overlap, 1.0);
    println("overlap " + to_string(hit3.hit) + " "
        + to_string(hit3.toi) + " " + to_string(hit3.depth));
    // CCD step: fast box bounces, does not tunnel.
    var bodies: List<GameBody> = [];
    var fast = game_body_new(0.0, 0.0, 0.5, 0.5, 1.0);
    fast.vx = 60.0;
    fast.restitution = 1.0;
    fast.friction = 0.0;
    bodies.push(fast);
    var w2 = game_body_new(5.0, 0.0, 0.5, 5.0, 1.0);
    w2.immovable = true;
    w2.restitution = 1.0;
    w2.friction = 0.0;
    bodies.push(w2);
    let contacts = game_bodies_step_ccd(&mut bodies, 0.2, 0.0);
    println("ccd " + to_string(contacts) + " "
        + to_string(bodies[0].x) + " "
        + to_string(bodies[0].vx));
    // Multi-track replay.
    var t0: List<GameInput> = [];
    var t1: List<GameInput> = [];
    var i = 0;
    while i < 120 {
        var in0 = game_input_new();
        in0.buttons = if i % 10 == 0 { 18 } else { 2 };
        in0.axis_x = 0.5;
        in0.axis_y = 0.0 - 0.25;
        t0.push(in0);
        var in1 = game_input_new();
        in1.buttons = if i % 7 == 0 { 1 } else { 0 };
        in1.axis_x = 0.0 - 1.0;
        t1.push(in1);
        i = i + 1;
    }
    let data = game_replay_encode_multi(&[t0, t1], 777);
    println("multi_hex " + hex_of(&data));
    let dec = game_replay_decode_multi(&data);
    println("multi_ok " + to_string(dec.ok) + " seed "
        + to_string(dec.seed) + " tracks "
        + to_string(dec.tracks.len()) + " n "
        + to_string(dec.tracks[0].len()) + " b10 "
        + to_string(dec.tracks[0][10].buttons) + " b1_7 "
        + to_string(dec.tracks[1][7].buttons));
    let info = game_replay_binary_info(&data);
    println("info " + to_string(info.ok) + " v"
        + to_string(info.version) + " frames "
        + to_string(info.frame_count) + " players "
        + to_string(info.player_count) + " seed "
        + to_string(info.seed));
    let frame = game_replay_binary_frame_at(&data, 10);
    println("frame10 " + to_string(frame.ok) + " "
        + to_string(frame.inputs[0].buttons) + ","
        + to_string(frame.inputs[1].buttons) + " "
        + to_string(frame.inputs[0].axis_x));
    println("frame_oob " + to_string(
        game_replay_binary_frame_at(&data, 120).ok));
    var flipped = data.slice(0, 20)
        + byte_string(data.byte_at(20) ^ 1)
        + data.slice(21, data.len());
    println("multi_flip_refused " + to_string(
        !game_replay_decode_multi(&flipped).ok));
    println("multi_trail_refused " + to_string(
        !game_replay_decode_multi(
            &(data + byte_string(0))).ok));
    // Python-encoded v3 from file.
    let py_data = match read_file(&arg(1)) {
        Ok(c) => c, Err(e) => ""
    };
    let py_back = game_replay_decode_multi(&py_data);
    println("py_multi_ok " + to_string(py_back.ok)
        + " seed " + to_string(py_back.seed)
        + " tracks " + to_string(py_back.tracks.len()));
    if py_back.tracks.len() == 3 {
        println("py_multi_last "
            + to_string(py_back.tracks[2][4].buttons)
            + " " + to_string(py_back.tracks[0][4].axis_y));
    }
    // v2 merge + frame_at + info.
    var f0: List<GameInput> = [
        game_input_from_buttons(2),
        game_input_from_buttons(2)];
    var f1: List<GameInput> = [
        game_input_from_buttons(16)];
    let merged = game_replay_binary_merge(
        &game_replay_encode_binary(&f0, 9),
        &game_replay_encode_binary(&f1, 9));
    let merged_info = game_replay_binary_info(&merged);
    let merged_frame = game_replay_binary_frame_at(&merged, 2);
    println("merge " + to_string(merged_info.ok)
        + " frames " + to_string(merged_info.frame_count)
        + " last " + to_string(merged_frame.inputs[0].buttons));
    println("merge_seed_mismatch " + to_string(
        game_replay_binary_merge(
            &game_replay_encode_binary(&f0, 9),
            &game_replay_encode_binary(&f1, 10)).len() == 0));
    // Encode refusals.
    var short: List<GameInput> = [game_input_new()];
    println("encode_mismatch " + to_string(
        game_replay_encode_multi(&[f0, short], 1).len() == 0));
    return 0;
}
'''


def varint_encode(value):
    out = b""
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out += bytes([byte | 0x80])
        else:
            out += bytes([byte])
            return out


def varint_decode(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def zigzag(value):
    return (value << 1) if value >= 0 else ((-value) << 1) - 1


def unzigzag(value):
    return value // 2 if value % 2 == 0 else -((value + 1) // 2)


def py_encode_multi(tracks, seed):
    frames = len(tracks[0])
    out = b"YEVR" + bytes([3, 1]) + struct.pack(
        "<II", frames, seed) + bytes([len(tracks)])
    for track in tracks:
        i = 0
        while i < frames:
            run = 1
            while i + run < frames and track[i + run] == track[i]:
                run += 1
            buttons, ax, ay = track[i]
            out += varint_encode(run) + varint_encode(buttons) \
                + varint_encode(zigzag(ax)) \
                + varint_encode(zigzag(ay))
            i += run
    out += struct.pack("<I", binascii.crc32(out) & 0xFFFFFFFF)
    return out


def corners(cx, cy, hw, hh, angle_deg):
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return [(cx + lx * c - ly * s, cy + lx * s + ly * c)
            for lx, ly in [(hw, hh), (-hw, hh),
                           (-hw, -hh), (hw, -hh)]]


def point_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    t = 0.0 if len2 == 0 else max(
        0.0, min(1.0, ((p[0] - a[0]) * dx
                       + (p[1] - a[1]) * dy) / len2))
    q = (a[0] + dx * t, a[1] + dy * t)
    return math.hypot(p[0] - q[0], p[1] - q[1])


def poly_distance(pa, pb):
    # SAT overlap check first.
    def axes(poly):
        out = []
        for i in range(2):
            a, b = poly[i], poly[(i + 1) % 4]
            ex, ey = b[0] - a[0], b[1] - a[1]
            length = math.hypot(ex, ey)
            out.append((-ey / length, ex / length))
        return out
    depth = math.inf
    for axis in axes(pa) + axes(pb):
        proj_a = [p[0] * axis[0] + p[1] * axis[1] for p in pa]
        proj_b = [p[0] * axis[0] + p[1] * axis[1] for p in pb]
        overlap = (min(max(proj_a), max(proj_b))
                   - max(min(proj_a), min(proj_b)))
        if overlap < 0:
            break
        depth = min(depth, overlap)
    else:
        return -depth
    best = math.inf
    for poly, other in [(pa, pb), (pb, pa)]:
        for p in poly:
            for i in range(4):
                best = min(best, point_segment(
                    p, other[i], other[(i + 1) % 4]))
    return best


def py_rotating_toi():
    def separation(t):
        bar = corners(0, 0, 3.0, 0.2, 720.0 * t)
        target = corners(0, 2.5, 0.3, 0.3, 0)
        return poly_distance(bar, target)
    lo, hi = 0.0, 0.5
    # Scan for the first sign change, then bisect.
    prev_t, prev_s = 0.0, separation(0.0)
    t = 0.001
    while t <= 0.5:
        s = separation(t)
        if s <= 0:
            lo, hi = prev_t, t
            break
        prev_t, prev_s = t, s
        t += 0.001
    for _ in range(80):
        mid = (lo + hi) / 2
        if separation(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return hi


def game_checks(tmp):
    py_tracks = [
        [(2, 1000, -500)] * 4 + [(18, 0, 250)],
        [(1, -1000, 0)] * 5,
        [(0, 0, 0), (32, 125, 125)] + [(32, 125, 125)] * 3,
    ]
    py_path = tmp / "py_multi.bin"
    py_path.write_bytes(py_encode_multi(py_tracks, 55))
    exe = build(GAME_YEV.replace(
        "__IMPORT__", imp(tmp, "game.yev")), tmp, "game12")
    result = run(exe, [py_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "game exit 0", out)
    markers(out, [
        "trans true 0.3 1 4",
        "endpoints false false",
        "graze true",
        "miss false",
        "overlap true 0 1",
        "ccd 1 -4 -60",
        "multi_ok true seed 777 tracks 2 n 120 b10 18 b1_7 1",
        "info true v3 frames 120 players 2 seed 777",
        "frame10 true 18,0 0.5",
        "frame_oob false",
        "multi_flip_refused true",
        "multi_trail_refused true",
        "py_multi_ok true seed 55 tracks 3",
        "py_multi_last 32 0.25",
        "merge true frames 3 last 16",
        "merge_seed_mismatch true",
        "encode_mismatch true",
    ], "game")
    rot_line = [l for l in out.split("\n")
                if l.startswith("rot ")][0]
    yev_time = float(rot_line.split()[2])
    py_time = py_rotating_toi()
    check(abs(yev_time - py_time) < 0.002,
          "rotating TOI matches Python root find",
          f"yev={yev_time} py={py_time}")
    # Independent Python decode of the YEV v3 replay.
    hex_line = [l for l in out.split("\n")
                if l.startswith("multi_hex ")][0]
    data = bytes.fromhex(hex_line.split()[1])
    check(data[:4] == b"YEVR" and data[4] == 3
          and data[5] == 1, "py multi header")
    count, seed = struct.unpack_from("<II", data, 6)
    check((count, seed, data[14]) == (120, 777, 2),
          "py multi count/seed/players")
    check(struct.unpack_from("<I", data, len(data) - 4)[0]
          == binascii.crc32(data[:-4]) & 0xFFFFFFFF,
          "py multi crc32")
    pos = 15
    tracks = []
    for _ in range(2):
        frames = []
        while len(frames) < count:
            run_len, pos = varint_decode(data, pos)
            buttons, pos = varint_decode(data, pos)
            ax, pos = varint_decode(data, pos)
            ay, pos = varint_decode(data, pos)
            frames += [(buttons, unzigzag(ax),
                        unzigzag(ay))] * run_len
        tracks.append(frames)
    check(pos == len(data) - 4, "py multi exact length")
    check(tracks[0][10] == (18, 500, -250)
          and tracks[0][11] == (2, 500, -250)
          and tracks[1][7] == (1, -1000, 0)
          and tracks[1][8] == (0, -1000, 0),
          "py multi frames match", str(tracks[0][9:12]))


# ---------------------------------------------------------------- mqtt bridge

BRIDGE_YEV = r'''
__IMPORT__
fn parse_port(text: &String, fallback: Int) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let b = text.byte_at(i);
        if b < 48 || b > 57 { return fallback; }
        value = value * 10 + (b - 48);
        i = i + 1;
    }
    if value < 1 || value > 65535 { return fallback; }
    return value;
}
fn main() -> Int {
    // Decision layer.
    var cfg = mqtt_bridge_config(&"b1", &"127.0.0.1", 1,
        &"127.0.0.1", 2);
    var rule = mqtt_bridge_rule(MQTT_BRIDGE_BOTH,
        &"sensors/#", &"local", &"remote");
    rule.qos_cap = 1;
    cfg.rules.push(rule);
    var clear_rule = mqtt_bridge_rule(MQTT_BRIDGE_OUT,
        &"alerts/+", &"local", &"remote");
    clear_rule.retain_mode = MQTT_BRIDGE_RETAIN_CLEAR;
    cfg.rules.push(clear_rule);
    println("validate [" + mqtt_bridge_validate(&cfg) + "]");
    let d1 = mqtt_bridge_decide(&cfg, MQTT_BRIDGE_OUT,
        &"local/sensors/temp", 2, true, &"");
    println("d1 " + d1.reason + " " + d1.dest_topic
        + " q" + to_string(d1.qos) + " r"
        + to_string(d1.retain) + " " + d1.origin_path);
    let d2 = mqtt_bridge_decide(&cfg, MQTT_BRIDGE_IN,
        &"remote/sensors/hum", 0, false, &"other");
    println("d2 " + d2.reason + " " + d2.dest_topic
        + " " + d2.origin_path);
    let d3 = mqtt_bridge_decide(&cfg, MQTT_BRIDGE_OUT,
        &"local/alerts/fire", 1, true, &"");
    println("d3 " + d3.reason + " " + d3.dest_topic
        + " r" + to_string(d3.retain));
    println("loop " + mqtt_bridge_decide(&cfg,
        MQTT_BRIDGE_IN, &"remote/sensors/temp", 1, false,
        &"x,b1").reason);
    cfg.max_hops = 2;
    println("hop " + mqtt_bridge_decide(&cfg,
        MQTT_BRIDGE_IN, &"remote/sensors/temp", 1, false,
        &"x,y").reason);
    cfg.max_hops = 8;
    println("norule " + mqtt_bridge_decide(&cfg,
        MQTT_BRIDGE_OUT, &"local/other", 1, false,
        &"").reason);
    println("invalid " + mqtt_bridge_decide(&cfg,
        MQTT_BRIDGE_OUT, &"local/#", 1, false, &"").reason);
    println("subfilter " + mqtt_bridge_subscription_filter(
        &cfg.rules[0], MQTT_BRIDGE_OUT) + " "
        + mqtt_bridge_subscription_filter(
            &cfg.rules[0], MQTT_BRIDGE_IN));
    var bad = mqtt_bridge_config(&"b2", &"127.0.0.1", 1,
        &"127.0.0.1", 2);
    bad.rules.push(mqtt_bridge_rule(MQTT_BRIDGE_BOTH,
        &"#", &"same", &"same"));
    println("validate_loop " + mqtt_bridge_validate(&bad));
    var dup = mqtt_bridge_config(&"b3", &"127.0.0.1", 1,
        &"127.0.0.1", 2);
    dup.rules.push(mqtt_bridge_rule(MQTT_BRIDGE_OUT,
        &"#", &"a", &"b"));
    dup.rules.push(mqtt_bridge_rule(MQTT_BRIDGE_OUT,
        &"#", &"a", &"b"));
    println("validate_dup " + mqtt_bridge_validate(&dup));
    // Fan-out: two matching rules, two decisions.
    var fan = mqtt_bridge_config(&"b4", &"127.0.0.1", 1,
        &"127.0.0.1", 2);
    fan.rules.push(mqtt_bridge_rule(MQTT_BRIDGE_OUT,
        &"#", &"local", &"remote"));
    fan.rules.push(mqtt_bridge_rule(MQTT_BRIDGE_OUT,
        &"sensors/#", &"local", &"archive"));
    let all = mqtt_bridge_decide_all(&fan, MQTT_BRIDGE_OUT,
        &"local/sensors/temp", 1, false, &"");
    println("fanout " + to_string(all.len()) + " "
        + all[0].dest_topic + " " + all[1].dest_topic);

    // Execution: two brokers, bridge, clients.
    let local_port = parse_port(&arg(1), 18893);
    let remote_port = parse_port(&arg(2), 18894);
    spawn(|| -> Int {
        return mqtt_broker_serve(
            local_port, &mqtt_broker_config());
    });
    spawn(|| -> Int {
        return mqtt_broker_serve(
            remote_port, &mqtt_broker_config());
    });
    sleep_ms(300);
    var bridge = mqtt_bridge_config(&"live",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    let bridge_cfg = mqtt_bridge_clone_config(&bridge);
    spawn(|| -> Int {
        let stats = mqtt_bridge_run_n(&bridge_cfg, 2, 15000);
        println("bridge_stats ok=" + to_string(stats.ok)
            + " in=" + to_string(stats.forwarded_in)
            + " out=" + to_string(stats.forwarded_out)
            + " loop=" + to_string(stats.dropped_loop)
            + " err=" + stats.error);
        return 0;
    });
    sleep_ms(600);
    let local_opts = mqtt5_connect_options(&"check-local");
    var local = mqtt5_connect(
        &"127.0.0.1", local_port, &local_opts);
    mqtt5_subscribe(&mut local.conn, &"local/hum", 1);
    mqtt5_subscribe(&mut local.conn,
        &"$SYS/bridge/live/state", 1);
    let remote_opts = mqtt5_connect_options(&"check-remote");
    var remote = mqtt5_connect(
        &"127.0.0.1", remote_port, &remote_opts);
    mqtt5_subscribe(&mut remote.conn, &"remote/temp", 1);
    // Loop-path message: bridge must drop it.
    var loop_options = mqtt5_publish_options(1);
    loop_options.properties.user_properties.push(
        Mqtt5UserProperty {
            key: "yev-bridge", value: "live"
        });
    mqtt5_publish(&mut local.conn, &"local/temp",
        &"loop", &loop_options);
    sleep_ms(400);
    mqtt5_publish_simple(&mut local.conn,
        &"local/temp", &"21", 1, false);
    let got_remote = mqtt5_recv_message(&mut remote.conn);
    println("got_remote " + got_remote.message.topic
        + "=" + got_remote.message.payload
        + " path=" + mqtt5_user_property(
            &got_remote.message.properties, &"yev-bridge"));
    mqtt5_publish_simple(&mut remote.conn,
        &"remote/hum", &"40", 1, false);
    var got_local = mqtt5_recv_message(&mut local.conn);
    println("got_local_first " + got_local.message.topic
        + "=" + got_local.message.payload);
    if &got_local.message.topic != &"local/hum" {
        got_local = mqtt5_recv_message(&mut local.conn);
        println("got_local " + got_local.message.topic
            + "=" + got_local.message.payload);
    }
    sleep_ms(800);
    return 0;
}
'''


def bridge_checks(tmp):
    exe = build(BRIDGE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "bridge12")
    result = run(exe, [free_port(), free_port()], timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "bridge exit 0", out)
    markers(out, [
        "validate []",
        "d1 forward remote/sensors/temp q1 rtrue b1",
        "d2 forward local/sensors/hum other,b1",
        "d3 forward remote/alerts/fire rfalse",
        "loop loop",
        "hop hop-limit",
        "norule no-rule",
        "invalid invalid",
        "subfilter local/sensors/# remote/sensors/#",
        "validate_loop bridge rule maps a prefix onto itself",
        "validate_dup duplicate bridge rule",
        "fanout 2 remote/sensors/temp archive/sensors/temp",
        "got_remote remote/temp=21 path=live",
        "got_local_first $SYS/bridge/live/state=1",
        "got_local local/hum=40",
        "bridge_stats ok=true in=1 out=1 loop=1 err=",
    ], "bridge")


# Independent Python MQTT 5.0 fake remote broker: accepts
# the bridge, then drops it; the YEV side publishes while
# it is down (queued), it accepts the reconnect and must
# receive the flushed forward.
RECONNECT_YEV = r'''
__IMPORT__
fn parse_port(text: &String, fallback: Int) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let b = text.byte_at(i);
        if b < 48 || b > 57 { return fallback; }
        value = value * 10 + (b - 48);
        i = i + 1;
    }
    if value < 1 || value > 65535 { return fallback; }
    return value;
}
fn main() -> Int {
    let local_port = parse_port(&arg(1), 18895);
    let remote_port = parse_port(&arg(2), 18896);
    spawn(|| -> Int {
        return mqtt_broker_serve(
            local_port, &mqtt_broker_config());
    });
    sleep_ms(300);
    var bridge = mqtt_bridge_config(&"recon",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_OUT, &"#", &"local", &"remote"));
    bridge.base_delay_ms = 200;
    bridge.max_delay_ms = 1000;
    let bridge_cfg = mqtt_bridge_clone_config(&bridge);
    spawn(|| -> Int {
        let stats = mqtt_bridge_run_n(&bridge_cfg, 1, 20000);
        println("recon_stats ok=" + to_string(stats.ok)
            + " out=" + to_string(stats.forwarded_out)
            + " queued=" + to_string(stats.queued)
            + " reconnects=" + to_string(stats.reconnects)
            + " err=" + stats.error);
        return 0;
    });
    sleep_ms(800);
    let opts = mqtt5_connect_options(&"recon-client");
    var local = mqtt5_connect(&"127.0.0.1", local_port, &opts);
    sleep_ms(700);
    // The fake remote drops the bridge around now; publish
    // repeatedly until the bridge has queued/flushed one.
    var i = 0;
    while i < 20 {
        mqtt5_publish_simple(&mut local.conn,
            &"local/temp", &"queued-value", 1, false);
        sleep_ms(300);
        i = i + 1;
    }
    sleep_ms(1000);
    return 0;
}
'''


def mqtt_read_packet(conn):
    first = conn.recv(1)
    if not first:
        return None, b""
    remaining = 0
    shift = 0
    while True:
        byte = conn.recv(1)
        if not byte:
            return None, b""
        remaining |= (byte[0] & 0x7F) << shift
        shift += 7
        if not byte[0] & 0x80:
            break
    body = b""
    while len(body) < remaining:
        chunk = conn.recv(remaining - len(body))
        if not chunk:
            return None, b""
        body += chunk
    return first[0], body


def mqtt_packet(header, body):
    out = bytes([header])
    remaining = len(body)
    while True:
        byte = remaining & 0x7F
        remaining >>= 7
        if remaining:
            out += bytes([byte | 0x80])
        else:
            out += bytes([byte])
            break
    return out + body


class FakeRemote(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port = port
        self.received = []
        self.connections = 0
        self.error = ""

    def serve_conn(self, conn, drop_after_subscribe):
        while True:
            header, body = mqtt_read_packet(conn)
            if header is None:
                return
            kind = header >> 4
            if kind == 1:  # CONNECT -> CONNACK v5
                conn.sendall(mqtt_packet(
                    0x20, b"\x00\x00\x00"))
            elif kind == 8:  # SUBSCRIBE -> SUBACK granted 1
                packet_id = body[:2]
                # Count filters roughly: one reason code is
                # enough for the bridge's single rule; if it
                # sent more, it would reject the SUBACK.
                conn.sendall(mqtt_packet(
                    0x90, packet_id + b"\x00\x01"))
                if drop_after_subscribe:
                    # Let the notify publish arrive, ack
                    # it, then drop ungracefully.
                    conn.settimeout(2)
                    try:
                        header2, body2 = mqtt_read_packet(conn)
                        if header2 is not None \
                                and header2 >> 4 == 3 \
                                and (header2 >> 1) & 3 == 1:
                            topic_len = struct.unpack_from(
                                ">H", body2, 0)[0]
                            packet_id = body2[
                                2 + topic_len:4 + topic_len]
                            conn.sendall(mqtt_packet(
                                0x40, packet_id + b"\x00\x00"))
                    except OSError:
                        pass
                    return
            elif kind == 3:  # PUBLISH
                topic_len = struct.unpack_from(">H", body, 0)[0]
                topic = body[2:2 + topic_len].decode()
                rest = body[2 + topic_len:]
                qos = (header >> 1) & 3
                packet_id = None
                if qos > 0:
                    packet_id = rest[:2]
                    rest = rest[2:]
                # Skip properties.
                props_len, shift, idx = 0, 0, 0
                while True:
                    byte = rest[idx]
                    idx += 1
                    props_len |= (byte & 0x7F) << shift
                    shift += 7
                    if not byte & 0x80:
                        break
                payload = rest[idx + props_len:]
                self.received.append((topic, payload))
                if qos == 1:
                    conn.sendall(mqtt_packet(
                        0x40, packet_id + b"\x00\x00"))
                elif qos == 2:
                    conn.sendall(mqtt_packet(
                        0x50, packet_id + b"\x00\x00"))
                if drop_after_subscribe:
                    # The notify publish: acked above, now
                    # drop the connection ungracefully.
                    return
            elif kind == 12:  # PINGREQ
                conn.sendall(mqtt_packet(0xD0, b""))
            elif kind == 14:  # DISCONNECT
                return
            elif kind == 6:  # PUBREL -> PUBCOMP
                conn.sendall(mqtt_packet(
                    0x70, body[:2] + b"\x00\x00"))

    def run(self):
        try:
            listener = socket.socket()
            listener.setsockopt(
                socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", self.port))
            listener.listen(4)
            listener.settimeout(25)
            # First connection: drop after subscribe.
            conn, _ = listener.accept()
            self.connections += 1
            self.serve_conn(conn, drop_after_subscribe=True)
            conn.close()
            listener.close()
            time.sleep(1.5)
            listener = socket.socket()
            listener.setsockopt(
                socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", self.port))
            listener.listen(4)
            listener.settimeout(25)
            # Reconnect: serve until the flushed publish
            # and the bridge disconnects.
            conn, _ = listener.accept()
            self.connections += 1
            conn.settimeout(20)
            self.serve_conn(conn, drop_after_subscribe=False)
            conn.close()
            listener.close()
        except OSError as exc:
            self.error = str(exc)


def reconnect_checks(tmp):
    exe = build(RECONNECT_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "bridge_recon12")
    local_port, remote_port = free_port(), free_port()
    fake = FakeRemote(remote_port)
    fake.start()
    time.sleep(0.3)
    result = run(exe, [local_port, remote_port], timeout=60)
    out = result.stdout + result.stderr
    fake.join(timeout=5)
    check(result.returncode == 0, "reconnect exit 0", out)
    markers(out, [
        "recon_stats ok=true out=1",
    ], "reconnect")
    check("queued=" in out
          and not "queued=0 " in out,
          "reconnect queued while remote down", out)
    check("reconnects=1" in out or "reconnects=2" in out,
          "reconnect counted", out)
    check(fake.connections >= 2,
          "fake remote saw reconnect",
          f"connections={fake.connections} {fake.error}")
    check(("remote/temp", b"queued-value") in fake.received,
          "flushed forward reached fake remote",
          str(fake.received))


def trial_checks(tmp):
    exe = tmp / "closure12_trial"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure12_stage4.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, "trial builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    result = run(exe, [free_port(), free_port()], timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "trial exit 0", out)
    markers(out, [
        "lab:rex", "cat:9", "circle area 1256",
        "rtti name=Dog;parent=Animal;depth=1;",
        "depth 1 final true",
        "rotating toi hit=true",
        "ccd contacts=1 x=-4 vx=-60",
        "replay v3 players=2 frame2=16,0",
        "bridge validate=[]",
        "bridged to remote: remote/temp=21",
        "bridged to local: local/hum=40",
        "bridge forwarded in=1 out=1",
    ], "trial")


def main():
    if not YEVC.exists():
        print("build first: cargo build --release")
        return 1
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        inheritance_checks(tmp)
        game_checks(tmp)
        bridge_checks(tmp)
        reconnect_checks(tmp)
        trial_checks(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
