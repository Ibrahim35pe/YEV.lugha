#!/usr/bin/env python3
"""Closure batch 33 track C checks: Game enumeration audit.

Verifies docs/closure33-c.md claims: the enumeration table,
the counter classification, the pre-existing surfaces it
credits, and the additions made in this batch (TURN IPv6
peer addresses, ECS get/despawn-from/join3/without,
multi-track replay merge, fixed-timestep accumulator,
world-state checksum, input release edge + deadzone)
against analytic expectations computed here, including a
from-spec Python TURN server on loopback that independently
decodes the IPv6 XOR-PEER-ADDRESS the client sends.
Sequential; scratch under target/check-tmp.
"""
import hashlib
import hmac
import ipaddress
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure33-c"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_program(name, src, args=()):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    main = d / "main.yev"
    main.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run(
        [str(YEVC), "run", str(main), "--",
         *[str(a) for a in args]],
        capture_output=True, text=True, timeout=600, env=env)


def expect_lines(name, src, want, args=()):
    r = run_program(name, src, args)
    got = r.stdout.strip().splitlines()
    check(name, r.returncode == 0 and got == want,
          f"rc={r.returncode} got={got} want={want} "
          f"err={r.stderr[:800]!r}")
    return r


IMP = f'import "{ROOT}/std/game.yev";\n'

# ---- static / document claims ----
doc = (ROOT / "docs" / "closure33-c.md").read_text()
rows = [ln for ln in doc.splitlines()
        if ln.startswith("| M") and ln[3:5].strip().isdigit()]
check("enumeration rows >= 30", len(rows) >= 30, str(len(rows)))
for needle in ["118 std units", "5 libraries",
               "31 complete except deferred device proof",
               "0/31", "20.17", "proven need",
               "no standalone game engine",
               "matchmaking", "ICE",
               "(3) partial"]:
    check(f"doc states {needle!r}", needle in doc)
audit32 = (ROOT / "docs" / "closure32-audit.md").read_text()
check("closure32 game candidate cited accurately",
      "Game" in audit32 and "20.17" in audit32)
game = (ROOT / "std" / "game.yev").read_text()
for sym in ["game_world_new", "game_step", "game_astar",
            "game_obb_sat", "game_body_toi",
            "game_bodies_step_ccd", "game_ecs_join",
            "game_replay_encode_multi",
            "game_net_session_new", "game_net_udp_bind",
            "game_stun_query", "game_turn_allocate",
            "game_hole_punch",
            # this batch
            "game_parse_ipv6_groups", "game_turn_xor_ipv6",
            "game_turn_xor_address", "game_ecs_get",
            "game_ecs_despawn_from", "game_ecs_join3",
            "game_ecs_without",
            "game_replay_binary_merge_multi",
            "game_fixed_step_new", "game_fixed_step_advance",
            "game_world_checksum",
            "game_input_just_released",
            "game_input_axis_deadzone",
            "game_input_apply_deadzone"]:
    check(f"symbol {sym}",
          re.search(rf"^fn {sym}[<(]", game, re.M)
          is not None)
units = list((ROOT / "std").glob("*.yev"))
check("118 std units, none added", len(units) == 118,
      str(len(units)))
fn_count = len(re.findall(r"^fn \w+", game, re.M))
page = (ROOT / "docs" / "std" / "game.md").read_text()
check("docs/std/game.md function count current",
      f"{fn_count} top-level functions" in page,
      f"src={fn_count}")

# ---- IPv6 parsing + XOR encoding, analytic ----
def xor_ipv6(host, port, tid):
    addr = ipaddress.IPv6Address(host).packed
    mask = struct.pack(">I", 0x2112A442) + tid
    xored = bytes(a ^ b for a, b in zip(addr, mask))
    return (b"\x00\x02"
            + struct.pack(">H", port ^ 0x2112) + xored)


TID = b"turntid12345"
expect_xor = xor_ipv6("2001:db8::1", 3478, TID).hex()
src = IMP + r'''
fn hex_of(s: &String) -> String {
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        let hi = b / 16;
        let lo = b % 16;
        out += if hi < 10 { to_string(hi) }
            else { byte_string(87 + hi) };
        out += if lo < 10 { to_string(lo) }
            else { byte_string(87 + lo) };
        i = i + 1;
    }
    return out;
}
fn groups_text(host: &String) -> String {
    let g = game_parse_ipv6_groups(host);
    var out = to_string(g.len());
    var i = 0;
    while i < g.len() {
        out += "," + to_string(g[i]);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    println(groups_text(&"2001:db8::1"));
    println(groups_text(&"::"));
    println(groups_text(&"::ffff:127.0.0.1"));
    println(groups_text(&"1:2:3:4:5:6:7:8"));
    println(groups_text(&"1::2::3"));
    println(groups_text(&"12345::"));
    println(groups_text(&"fe80::1%eth0"));
    println(groups_text(&"1:2:3:4:5:6:7:8:9"));
    println(groups_text(&":1:2:3:4:5:6:7"));
    println(groups_text(&"::ffff:999.0.0.1"));
    println(hex_of(&game_turn_xor_ipv6(
        &"2001:db8::1", 3478, &"turntid12345")));
    println(to_string(game_turn_xor_address(
        &"127.0.0.1", 3478, &"turntid12345").len()));
    println(to_string(game_turn_xor_ipv6(
        &"::1", 3478, &"short").len()));
    return 0;
}
'''
expect_lines("ipv6 parse + xor", src, [
    "8,8193,3512,0,0,0,0,0,1",
    "8,0,0,0,0,0,0,0,0",
    "8,0,0,0,0,0,65535,32512,1",
    "8,1,2,3,4,5,6,7,8",
    "0", "0", "0", "0", "0", "0",
    expect_xor, "8", "0",
])

# ---- ECS, fixed step, checksum, input, replay merge ----
def fnv1a32(data):
    h = 2166136261
    for b in data:
        h ^= b
        h = (h * 16777619) % 4294967296
    return h


serialized = (
    "YEVGAME1\n"
    "world 100.000000000 100.000000000 2 0 0 "
    "0.000000000 1 1.000000000 1 -7046029254386353131\n"
    "entity 1 0 1.000000000 2.000000000 0.000000000 "
    "0.000000000 4.000000000 4.000000000 3 1 0\n"
    "end\n")
expect_checksum = str(fnv1a32(serialized.encode()))

src = IMP + r'''
fn main() -> Int {
    var world = game_ecs_world_new();
    let e1 = game_ecs_spawn(&mut world);
    let e2 = game_ecs_spawn(&mut world);
    var pos: GameEcsStore<Int> = game_ecs_store_new();
    var vel: GameEcsStore<Int> = game_ecs_store_new();
    var hp: GameEcsStore<Int> = game_ecs_store_new();
    game_ecs_set(&mut pos, e1, 10);
    game_ecs_set(&mut pos, e2, 20);
    game_ecs_set(&mut vel, e1, 1);
    game_ecs_set(&mut hp, e1, 3);
    game_ecs_set(&mut hp, e2, 4);
    match game_ecs_get(&pos, e2) {
        Some(v) => { println("get=" + to_string(v)); },
        None => { println("get=none"); },
    };
    match game_ecs_get(&vel, e2) {
        Some(v) => { println("get2=" + to_string(v)); },
        None => { println("get2=none"); },
    };
    println("join3=" + to_string(
        game_ecs_join3(&pos, &vel, &hp).len()));
    let without = game_ecs_without(&pos, &vel);
    println("without=" + to_string(without.len())
        + "," + to_string(without[0] == e2));
    println("despawn=" + to_string(
        game_ecs_despawn_from(&mut world, &mut pos, e1)));
    println("alive1=" + to_string(
        game_ecs_alive(&world, e1)));
    println("despawn_vel=" + to_string(
        game_ecs_despawn_from(&mut world, &mut vel, e1)));
    println("despawn_hp=" + to_string(
        game_ecs_despawn_from(&mut world, &mut hp, e1)));
    println("despawn_again=" + to_string(
        game_ecs_despawn_from(&mut world, &mut hp, e1)));
    println("count=" + to_string(game_ecs_count(&world)));

    var clock = game_fixed_step_new(0.25, 2);
    var adv = game_fixed_step_advance(&mut clock, 0.375);
    println("adv1=" + to_string(adv.steps) + ","
        + to_string(adv.alpha));
    adv = game_fixed_step_advance(&mut clock, 0.125);
    println("adv2=" + to_string(adv.steps) + ","
        + to_string(adv.alpha));
    adv = game_fixed_step_advance(&mut clock, 2.0);
    println("adv3=" + to_string(adv.steps) + ","
        + to_string(adv.dropped) + ","
        + to_string(clock.total_steps) + ","
        + to_string(clock.dropped_time));
    adv = game_fixed_step_advance(&mut clock, 0.0 - 1.0);
    println("adv4=" + to_string(adv.steps));

    var w = game_world_new(100.0, 100.0);
    let id = game_spawn(&mut w, 0, 1.0, 2.0, 0.0, 0.0,
        4.0, 4.0, 3);
    println("checksum=" + to_string(game_world_checksum(&w)));
    let loaded = game_world_deserialize(
        &game_world_serialize(&w));
    println("checksum_roundtrip=" + to_string(
        loaded.ok
        && game_world_checksum(&loaded.world)
            == game_world_checksum(&w)));
    game_teleport(&mut w, id, 5.0, 2.0);
    println("checksum_changed=" + to_string(
        game_world_checksum(&w) != game_world_checksum(
            &loaded.world)));

    let before = game_input_from_buttons(16);
    let now = game_input_new();
    println("released=" + to_string(
        game_input_just_released(&now, &before, 16)));
    println("released_no=" + to_string(
        game_input_just_released(&before, &before, 16)));
    println("dz_in=" + to_string(
        game_input_axis_deadzone(0.2, 0.25)));
    println("dz_mid=" + to_string(
        game_input_axis_deadzone(0.5, 0.25)));
    println("dz_full=" + to_string(
        game_input_axis_deadzone(0.0 - 1.0, 0.25)));
    let applied = game_input_apply_deadzone(
        &GameInput { buttons: 7, axis_x: 0.1,
                     axis_y: 1.0 }, 0.25);
    println("dz_apply=" + to_string(applied.buttons)
        + "," + to_string(applied.axis_x) + ","
        + to_string(applied.axis_y));

    var track_a1: List<GameInput> = [
        game_input_from_buttons(1),
        game_input_from_buttons(1)];
    var track_a2: List<GameInput> = [
        game_input_from_buttons(2),
        game_input_from_buttons(0)];
    var tracks_a: List<List<GameInput>> = [];
    tracks_a.push(track_a1);
    tracks_a.push(track_a2);
    var track_b1: List<GameInput> = [
        game_input_from_buttons(4)];
    var track_b2: List<GameInput> = [
        game_input_from_buttons(8)];
    var tracks_b: List<List<GameInput>> = [];
    tracks_b.push(track_b1);
    tracks_b.push(track_b2);
    let log_a = game_replay_encode_multi(&tracks_a, 42);
    let log_b = game_replay_encode_multi(&tracks_b, 42);
    let merged = game_replay_binary_merge_multi(
        &log_a, &log_b);
    let decoded = game_replay_decode_multi(&merged);
    println("merge_ok=" + to_string(decoded.ok)
        + "," + to_string(decoded.seed) + ","
        + to_string(decoded.tracks.len()) + ","
        + to_string(decoded.tracks[0].len()) + ","
        + to_string(decoded.tracks[0][2].buttons) + ","
        + to_string(decoded.tracks[1][2].buttons));
    let log_c = game_replay_encode_multi(&tracks_b, 43);
    println("merge_seed_mismatch=" + to_string(
        game_replay_binary_merge_multi(&log_a, &log_c)
            .len()));
    var track_one: List<GameInput> = [
        game_input_from_buttons(4)];
    var tracks_one: List<List<GameInput>> = [];
    tracks_one.push(track_one);
    let log_one = game_replay_encode_multi(
        &tracks_one, 42);
    println("merge_players_mismatch=" + to_string(
        game_replay_binary_merge_multi(&log_a, &log_one)
            .len()));
    println("merge_corrupt=" + to_string(
        game_replay_binary_merge_multi(&log_a, &"junk")
            .len()));
    return 0;
}
'''
expect_lines("ecs/fixed/checksum/input/replay-merge", src, [
    "get=20", "get2=none", "join3=1", "without=1,true",
    "despawn=true", "alive1=false", "despawn_vel=true",
    "despawn_hp=true", "despawn_again=false", "count=1",
    "adv1=1,0.5", "adv2=1,0", "adv3=2,1.5,4,1.5",
    "adv4=0",
    f"checksum={expect_checksum}",
    "checksum_roundtrip=true", "checksum_changed=true",
    "released=true", "released_no=false",
    "dz_in=0", "dz_mid=0.333333", "dz_full=-1",
    "dz_apply=7,0,1",
    "merge_ok=true,42,2,3,4,8",
    "merge_seed_mismatch=0", "merge_players_mismatch=0",
    "merge_corrupt=0",
])

# ---- TURN IPv6 peer, live against a Python server ----
def turn_msg_type(method, msg_class):
    return ((method & 15) + ((msg_class & 1) << 4)
            + ((method & 112) << 1)
            + ((msg_class & 2) << 7)
            + ((method & 3968) << 2))


def turn_attr(attr_type, value):
    pad = (-len(value)) % 4
    return (struct.pack(">HH", attr_type, len(value))
            + value + b"\0" * pad)


def turn_xor_addr4(host, port):
    ip = struct.unpack(">I", socket.inet_aton(host))[0]
    return (b"\0\x01" + struct.pack(">H", port ^ 0x2112)
            + struct.pack(">I", ip ^ 0x2112A442))


def turn_build(method, msg_class, tid, attrs, key=None):
    body = b"".join(attrs)
    if key is not None:
        header = struct.pack(
            ">HHI", turn_msg_type(method, msg_class),
            len(body) + 24, 0x2112A442) + tid
        mac = hmac.new(key, header + body,
                       hashlib.sha1).digest()
        body += turn_attr(8, mac)
    header = struct.pack(
        ">HHI", turn_msg_type(method, msg_class),
        len(body) + 8, 0x2112A442) + tid
    import binascii
    crc = (binascii.crc32(header + body) & 0xFFFFFFFF) \
        ^ 0x5354554E
    body += turn_attr(0x8028, struct.pack(">I", crc))
    return header + body


def turn_parse(data):
    msg_type, length, cookie = struct.unpack_from(
        ">HHI", data, 0)
    tid = data[8:20]
    attrs = {}
    pos = 20
    end = 20 + length
    while pos + 4 <= end:
        attr_type, attr_len = struct.unpack_from(
            ">HH", data, pos)
        attrs.setdefault(attr_type, []).append(
            (pos, data[pos + 4:pos + 4 + attr_len]))
        pos += 4 + ((attr_len + 3) // 4) * 4
    method = (msg_type & 15) + ((msg_type >> 1) & 112) \
        + ((msg_type >> 2) & 3968)
    msg_class = ((msg_type >> 4) & 1) + ((msg_type >> 7) & 2)
    return method, msg_class, tid, attrs


def unxor_peer(value, tid):
    family = value[1]
    port = struct.unpack_from(">H", value, 2)[0] ^ 0x2112
    if family == 1:
        ip = struct.unpack_from(">I", value, 4)[0] \
            ^ 0x2112A442
        return socket.inet_ntoa(struct.pack(">I", ip)), port
    mask = struct.pack(">I", 0x2112A442) + tid
    addr = bytes(a ^ b for a, b in zip(value[4:20], mask))
    return str(ipaddress.IPv6Address(addr)), port


class Turn6Server(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET,
                                  socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.key = hashlib.md5(
            b"turn-user:yev.test:turn-pass").digest()
        self.seen = []
        self.mi_ok = []
        self.client = None
        self.stop_flag = False

    def verify_mi(self, data, attrs):
        if 8 not in attrs:
            return False
        pos, mac = attrs[8][0]
        header = bytearray(data[:20])
        struct.pack_into(">H", header, 2, pos - 20 + 24)
        want = hmac.new(self.key,
                        bytes(header) + data[20:pos],
                        hashlib.sha1).digest()
        return hmac.compare_digest(mac, want)

    def run(self):
        self.sock.settimeout(0.2)
        while not self.stop_flag:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            if len(data) >= 4 and 16384 <= struct.unpack_from(
                    ">H", data, 0)[0] <= 32767:
                continue
            method, msg_class, tid, attrs = turn_parse(data)
            if self.client is None:
                self.client = addr
                self.sock.connect(addr)
            authed = 6 in attrs
            if authed:
                self.mi_ok.append(self.verify_mi(data, attrs))
            if method == 3 and not authed:
                error = b"\0\0\x04\x01Unauthorized"
                self.sock.send(turn_build(3, 3, tid, [
                    turn_attr(9, error),
                    turn_attr(20, b"yev.test"),
                    turn_attr(21, b"nonce123")]))
            elif method == 3:
                self.sock.send(turn_build(3, 2, tid, [
                    turn_attr(22, turn_xor_addr4(
                        "127.0.0.1", 50000)),
                    turn_attr(32, turn_xor_addr4(
                        addr[0], addr[1])),
                    turn_attr(13, struct.pack(">I", 600))],
                    key=self.key))
            elif method in (8, 9):
                host, port = unxor_peer(attrs[18][0][1], tid)
                self.seen.append((method, host, port))
                self.sock.send(turn_build(
                    method, 2, tid, [], key=self.key))
            elif method == 6:
                host, port = unxor_peer(attrs[18][0][1], tid)
                self.seen.append(
                    (method, host, port, attrs[19][0][1]))


turn_src = IMP + r'''
fn parse_num33(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn main() -> Int {
    let port = parse_num33(&arg(1));
    var transport = game_net_udp_bind(0);
    let alloc = game_turn_allocate(&mut transport,
        &"127.0.0.1", port, &"turn-user", &"turn-pass",
        600, &"turntid12345", 2000, 3);
    println("alloc_ok=" + to_string(alloc.ok));
    if !alloc.ok {
        println("alloc_error=" + alloc.error);
        return 1;
    }
    var r = game_turn_create_permission(&transport,
        &alloc, &"turn-pass", &"2001:db8::1", 9999,
        &"turntid12346", 2000, 3);
    println("permission6_ok=" + to_string(r.ok));
    println("permission6_error=" + r.error);
    r = game_turn_channel_bind(&transport, &alloc,
        &"turn-pass", 16384, &"::ffff:127.0.0.1", 8888,
        &"turntid12347", 2000, 3);
    println("bind6_ok=" + to_string(r.ok));
    println("bind6_error=" + r.error);
    println("send6=" + to_string(
        game_turn_send_indication(&transport,
            &"2001:db8::2", 7777, &"hello-v6",
            &"turntid12348")));
    r = game_turn_create_permission(&transport,
        &alloc, &"turn-pass", &"127.0.0.1", 9998,
        &"turntid12350", 2000, 3);
    println("permission4_ok=" + to_string(r.ok));
    println("send_bad=" + to_string(
        game_turn_send_indication(&transport,
            &"2001:::2", 7777, &"x", &"turntid12349")));
    return 0;
}
'''
server = Turn6Server()
server.start()
r = run_program("turn-ipv6", turn_src, [server.port])
server.stop_flag = True
out = dict(line.split("=", 1)
           for line in r.stdout.strip().splitlines()
           if "=" in line)
check("turn ipv6 client flow",
      r.returncode == 0
      and out.get("alloc_ok") == "true"
      and out.get("permission6_ok") == "true"
      and out.get("bind6_ok") == "true"
      and out.get("permission4_ok") == "true"
      and out.get("send6") == "true"
      and out.get("send_bad") == "false",
      r.stdout + r.stderr[:500])
check("turn server decoded ipv6 peers independently",
      (8, "2001:db8::1", 9999) in server.seen
      and (9, "::ffff:7f00:1", 8888) in server.seen
      and (6, "2001:db8::2", 7777, b"hello-v6")
      in server.seen
      and (8, "127.0.0.1", 9998) in server.seen,
      repr(server.seen))
check("turn ipv6 MESSAGE-INTEGRITY verified by server",
      bool(server.mi_ok) and all(server.mi_ok),
      repr(server.mi_ok))

# ---- existing example still runs ----
env = dict(os.environ)
env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
r = subprocess.run(
    [str(YEVC), "run",
     str(ROOT / "examples" / "std" / "game.yev")],
    capture_output=True, text=True, timeout=600, env=env)
check("examples/std/game.yev output",
      r.returncode == 0
      and r.stdout.strip().splitlines()
      == ["alive=true", "roll=2"],
      r.stdout + r.stderr[:500])

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} passed")
if FAILURES:
    print("FAILURES:", FAILURES)
    raise SystemExit(1)
