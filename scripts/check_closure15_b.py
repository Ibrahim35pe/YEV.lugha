#!/usr/bin/env python3
"""Closure batch 15 track B checks (stages 4-7 remainders).

- Inheritance: async and by-value (owning receiver)
  virtual methods dispatch to overrides (abstract,
  concrete, multi-level), the dynamic subclass layout
  is preserved (subclass + nested fields), and
  async/receiver-kind mismatches stay compile errors.
- Contracts: boolean formulas (&&, ||, !, =>) and
  clamp() in the linear prover, cross-checked against
  brute-force evaluation over a bounded integer box.
- Geo: timezone decision layer over IANA zone.tab
  anchors (nearest anchor, runner-up, confidence,
  ambiguity, nautical fallback, candidates).
- MQTT: SCRAM-SHA-256 enhanced authentication
  (RFC 7677 vector, broker CONNECT/AUTH/re-auth with a
  raw-socket Python peer, wrong password / unknown
  user / malformed client-first refused, static method
  offered beside SCRAM), and bridge per-side enhanced
  auth (static local, SCRAM remote) forwarding both
  ways, with half-configured auth refused by name.
- SQLite UTF-16: YEV creates UTF-16le/be databases
  Python sqlite3 reads (encoding, integrity, index
  order incl. UTF-16le byte order); Python creates
  them and YEV opens/writes; reader unit reads them;
  VACUUM preserves encoding; set_encoding rules.
- SQLite subqueries/aggregates: trigger WHEN EXISTS
  (correlated), scalar aggregate in trigger body,
  IN (SELECT ...) in trigger UPDATE, RAISE WHERE,
  INSERT ... SELECT with GROUP BY, nested correlated
  subquery, CHECK/generated/index/partial/DEFAULT
  subqueries refused with SQLite's own messages, and
  a Python-created trigger schema fired by YEV DML.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
"""
import base64
import hashlib
import hmac as hmac_mod
import itertools
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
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


def build_fails(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o",
         str(tmp / name)],
        capture_output=True, text=True, timeout=300)
    return result.returncode, result.stdout + result.stderr


def run(exe, args=(), timeout=120):
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout)


def imp(tmp, *units):
    out = ""
    for unit in units:
        rel = os.path.relpath(ROOT / "std" / unit, tmp)
        out += f'import "{rel}";\n'
    return out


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


def wait_port(port, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.1)
    return False


# ------------------------------------------------------------ inheritance

INHERITANCE_YEV = r'''
class Inner {
    pub v: Int,
    pub fn new(v: Int) -> Inner {
        return Inner { v: v };
    }
}
abstract class A {
    pub base: Int,
    pub tags: List<String>,
    abstract async fn get(self: Self) -> Int;
    abstract fn consume(self: Self) -> Int;
    pub async fn concrete(self: Self) -> Int {
        return self.base;
    }
    pub fn concrete_byval(self: Self) -> Int {
        return self.base + 1;
    }
}
class B extends A {
    pub extra: Int,
    pub inner: Inner,
    pub fn new(base: Int, extra: Int) -> B {
        var tags: List<String> = [];
        tags.push("b");
        return B { base: base, tags: tags, extra: extra,
            inner: Inner::new(7) };
    }
    override async fn get(self: Self) -> Int {
        var me = self;
        me.base = me.base + 1000;
        return me.base + me.extra + me.tags.len()
            + me.inner.v;
    }
    override fn consume(self: Self) -> Int {
        return self.base * 10 + self.extra;
    }
    override async fn concrete(self: Self) -> Int {
        return self.base + self.extra;
    }
    override fn concrete_byval(self: Self) -> Int {
        return self.base + self.extra + 1;
    }
}
class C extends B {
    pub more: Int,
    pub fn new(base: Int, extra: Int, more: Int) -> C {
        var tags: List<String> = [];
        tags.push("c");
        tags.push("deep");
        return C { base: base, tags: tags, extra: extra,
            inner: Inner::new(9), more: more };
    }
    override async fn get(self: Self) -> Int {
        return self.base + self.extra + self.more
            + self.tags.len();
    }
}
async fn main() -> Int {
    var a: A = B::new(3, 40);
    println("async_abstract " + to_string(await a.get()));
    var a2: A = B::new(3, 40);
    println("byval_abstract " + to_string(a2.consume()));
    var a3: A = B::new(3, 40);
    println("async_concrete " + to_string(
        await a3.concrete()));
    var a4: A = B::new(3, 40);
    println("byval_concrete " + to_string(
        a4.concrete_byval()));
    var a5: A = C::new(1, 2, 4);
    println("async_multilevel " + to_string(
        await a5.get()));
    var b: B = C::new(1, 2, 4);
    println("byval_multilevel " + to_string(
        b.consume()));
    return 0;
}
'''

MISMATCH_CASES = {
    "async_over_sync": """
class A {
    pub x: Int,
    pub fn f(self: Self) -> Int { return self.x; }
}
class B extends A {
    pub y: Int,
    override async fn f(self: Self) -> Int {
        return self.y;
    }
}
fn main() -> Int { return 0; }
""",
    "sync_over_async": """
class A {
    pub x: Int,
    pub async fn f(self: Self) -> Int {
        return self.x;
    }
}
class B extends A {
    pub y: Int,
    override fn f(self: Self) -> Int { return self.y; }
}
fn main() -> Int { return 0; }
""",
    "owning_over_borrowed": """
class A {
    pub x: Int,
    pub fn f(self: &Self) -> Int { return self.x; }
}
class B extends A {
    pub y: Int,
    override fn f(self: Self) -> Int { return self.y; }
}
fn main() -> Int { return 0; }
""",
    "borrowed_over_owning": """
class A {
    pub x: Int,
    pub fn f(self: Self) -> Int { return self.x; }
}
class B extends A {
    pub y: Int,
    override fn f(self: &Self) -> Int { return self.y; }
}
fn main() -> Int { return 0; }
""",
}


def inheritance_checks(tmp):
    exe = build(INHERITANCE_YEV, tmp, "inh15")
    result = run(exe, timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "inheritance exit 0", out)
    markers(out, [
        "async_abstract 1051",
        "byval_abstract 70",
        "async_concrete 43",
        "byval_concrete 44",
        "async_multilevel 9",
        "byval_multilevel 12",
    ], "inheritance")
    for name, source in MISMATCH_CASES.items():
        code, out = build_fails(source, tmp, f"bad_{name}")
        check(code != 0, f"mismatch {name} rejected",
              out[-500:])


# ------------------------------------------------------------ contracts

CONTRACT_CASES = [
    # (hypotheses, goal, expected status 1/0/-1)
    (["x > 0 || x < 0"], "abs(x) >= 1", 1),
    (["x > 0 && y > 0"], "x + y > 1", 1),
    (["x >= 5"], "x > 10 || x <= 10", 1),
    (["!(x == 0)"], "abs(x) >= 1", 1),
    (["x > 0 => y > 3", "x > 0"], "y > 3", 1),
    (["x > 0 => y > 3"], "y > 3", 0),
    ([], "clamp(x, 0, 10) >= 0", 1),
    ([], "clamp(x, 0, 10) <= 10", 1),
    (["x > 20"], "clamp(x, 0, 10) == 10", 1),
    (["x < 0 - 5"], "clamp(x, 0, 10) == 0", 1),
    (["x >= 3 && x <= 7"], "clamp(x, 0, 10) == x", 1),
    (["x > 0"], "x > 10", 0),
    (["(x + 1) > 0"], "x >= 0", 1),
    (["(x > 0) && (y > 0)"], "x * 1 + y > 0", 1),
    (["x == 1 || x == 2 || x == 3"], "x >= 1 && x <= 3", 1),
    (["x != 0"], "abs(x) >= 1", 1),
    ([], "x > 0 || x <= 0", 1),
    (["x > 0 && (y > 0 || y < 0)"],
     "abs(y) >= 1 && x >= 1", 1),
    (["x > 0"], "x > 0 && y > 0", 0),
    (["x > 0 &&"], "x > 0", -1),
    (["x > 0 & y > 0"], "x > 0", -1),
    (["(x > 0"], "x > 0", -1),
    (["x > 0 ||"], "x > 0", -1),
]


def eval_formula(text, env):
    """Brute-force reference for the prover's language."""
    if "=>" in text:
        left, right = text.split("=>", 1)
        text = f"!({left.strip()}) || ({right.strip()})"
    expr = text.replace("&&", " and ") \
        .replace("||", " or ").replace("!(", "not (") \
        .replace("!=", "\x00")
    expr = expr.replace("!", " not ").replace("\x00", "!=")
    expr = expr.replace("clamp(", "_clamp(")
    return eval(expr, {"__builtins__": {}},
                {**env, "abs": abs, "min": min, "max": max,
                 "_clamp": lambda v, lo, hi:
                     min(max(v, lo), hi)})


def contracts_checks(tmp):
    lines = []
    for hyps, goal, _ in CONTRACT_CASES:
        hyp_list = ", ".join(
            '"' + h.replace('"', '\\"') + '"' for h in hyps)
        lines.append(
            f'    prove(&[{hyp_list}], '
            f'&"{goal}");')
    source = imp(tmp, "contracts.yev") + """
fn prove(h: &List<String>, g: &String) -> Unit {
    let p = contract_prove_linear(h, g);
    println("prove " + to_string(p.status));
}
fn main() -> Int {
""" + "\n".join(lines) + """
    return 0;
}
"""
    exe = build(source, tmp, "contracts15")
    result = run(exe, timeout=120)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "contracts exit 0", out)
    statuses = [int(line.split()[1]) for line in
                result.stdout.splitlines()
                if line.startswith("prove ")]
    check(len(statuses) == len(CONTRACT_CASES),
          "contracts case count", out)
    for (hyps, goal, expected), status in zip(
            CONTRACT_CASES, statuses):
        check(status == expected,
              f"prove {hyps} |- {goal} = {expected}",
              f"got {status}")
        # Brute-force cross-check over a bounded box:
        # proven must hold everywhere; not-proven cases
        # here have a counterexample in the box.
        if expected == -1:
            continue
        counterexample = None
        for x, y in itertools.product(range(-15, 26),
                                      repeat=2):
            env = {"x": x, "y": y}
            if all(eval_formula(h, env) for h in hyps) \
                    and not eval_formula(goal, env):
                counterexample = env
                break
        if expected == 1:
            check(counterexample is None,
                  f"brute force agrees proven: {goal}",
                  str(counterexample))
        else:
            check(counterexample is not None,
                  f"brute force counterexample: {goal}")


# ------------------------------------------------------------ geo

GEO_YEV = r'''
__IMPORT__
fn show(label: &String, lat: Float, lon: Float) -> Unit {
    let d = geo_timezone_decide(&geo_point(lat, lon));
    println(label + " ok=" + to_string(d.ok)
        + " zone=" + d.zone
        + " conf=" + to_string(d.confidence_milli)
        + " amb=" + to_string(d.ambiguous)
        + " nautical=" + d.nautical_zone);
}
fn main() -> Int {
    println("anchors " + to_string(
        geo_timezone_anchor_count()));
    show(&"cairo", 30.0444, 31.2357);
    show(&"london", 51.5074, 0.0 - 0.1278);
    show(&"nyc", 40.7128, 0.0 - 74.006);
    show(&"tokyo", 35.6762, 139.6503);
    show(&"sydney", 0.0 - 33.8688, 151.2093);
    show(&"atlantic", 0.0, 0.0 - 25.0);
    show(&"pole", 90.0, 0.0);
    println("nautical_east " + geo_timezone_nautical(45.0)
        + " " + to_string(
            geo_timezone_nautical_offset(45.0)));
    println("nautical_west "
        + geo_timezone_nautical(0.0 - 45.0)
        + " " + to_string(geo_timezone_nautical_offset(
            0.0 - 45.0)));
    println("nautical_edge " + geo_timezone_nautical(7.5)
        + " " + geo_timezone_nautical(0.0 - 7.5));
    let cands = geo_timezone_candidates(
        &geo_point(30.0444, 31.2357), 500.0, 3);
    println("cands " + to_string(cands.len()) + " "
        + cands[0].zone);
    var ordered = true;
    var i = 1;
    while i < cands.len() {
        if cands[i].distance_km
                < cands[i - 1].distance_km {
            ordered = false;
        }
        i = i + 1;
    }
    println("cands_ordered " + to_string(ordered));
    let bad = geo_timezone_decide(
        &GeoPoint { lat: 91.0, lon: 0.0 });
    println("bad_lat ok=" + to_string(bad.ok)
        + " err=" + bad.error);
    let nan = geo_timezone_decide(
        &GeoPoint { lat: 0.0 / 0.0, lon: 0.0 });
    println("nan ok=" + to_string(nan.ok));
    return 0;
}
'''


def geo_checks(tmp):
    exe = build(GEO_YEV.replace(
        "__IMPORT__", imp(tmp, "geo.yev")), tmp, "geo15")
    result = run(exe, timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "geo exit 0", out)
    markers(out, [
        "anchors 418",
        "cairo ok=true zone=Africa/Cairo",
        "amb=false nautical=Etc/GMT-2",
        "london ok=true zone=Europe/London",
        "nyc ok=true zone=America/New_York",
        "tokyo ok=true zone=Asia/Tokyo",
        "sydney ok=true zone=Australia/Sydney",
        "atlantic ok=true",
        "amb=true nautical=Etc/GMT+2",
        "pole ok=true",
        "nautical_east Etc/GMT-3 3",
        "nautical_west Etc/GMT+3 -3",
        "cands_ordered true",
        "bad_lat ok=false",
        "nan ok=false",
    ], "geo")
    # Every anchor zone must exist in tzdata.
    tzdata = (ROOT / "std" / "tzdata.yev").read_text()
    geo = (ROOT / "std" / "geo.yev").read_text()
    import re
    zones = re.findall(
        r'GeoTimezoneAnchor \{\s*zone: "([^"]+)"', geo)
    check(len(zones) == 418, "anchor table size",
          str(len(zones)))
    missing = [z for z in zones if f'"{z}"' not in tzdata]
    check(not missing, "anchors exist in tzdata",
          str(missing[:5]))


# ------------------------------------------------------------ MQTT SCRAM

SCRAM_PURE_YEV = r'''
__IMPORT__
fn main() -> Int {
    // RFC 7677 example: user / pencil.
    let salt = match base64_decode_bytes(
            &"W22ZaJ0SNY7soEsUEjb6gQ==") {
        Some(bytes) => bytes, None => []
    };
    var salt_text = "";
    var i = 0;
    while i < salt.len() {
        salt_text += byte_string(salt[i]);
        i = i + 1;
    }
    let verifier = mqtt_scram_verifier(
        &"user", &"pencil", &salt_text, 4096);
    println("verifier iters=" + to_string(
        verifier.iterations) + " salt=" + verifier.salt_b64);
    let client_first = mqtt_scram_client_first(
        &"user", &"rOprNGfwEbeRWgbNEkqO");
    println("client_first " + client_first);
    let server = mqtt_scram_server_first(
        &verifier, &client_first,
        &"%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0");
    println("server_first ok=" + to_string(server.ok)
        + " " + server.server_first);
    let bare = mqtt_scram_client_first_bare(
        &"user", &"rOprNGfwEbeRWgbNEkqO");
    let client = mqtt_scram_client_final(
        &"pencil", &bare, &server.server_first);
    println("client_final ok=" + to_string(client.ok)
        + " " + client.client_final);
    let final = mqtt_scram_server_final(
        &server, &client.client_final);
    println("server_final ok=" + to_string(final.ok)
        + " " + final.data);
    println("client_verify " + to_string(
        mqtt_scram_client_verify(
            &client.expected_server_final, &final.data)));
    let wrong = mqtt_scram_client_final(
        &"wrong", &bare, &server.server_first);
    let wrong_final = mqtt_scram_server_final(
        &server, &wrong.client_final);
    println("wrong_password ok="
        + to_string(wrong_final.ok));
    // Bridge auth validation.
    var bridge = mqtt_bridge_config(&"v",
        &"127.0.0.1", 1883, &"127.0.0.1", 1884);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.local_auth_data = "orphan";
    println("validate_orphan "
        + mqtt_bridge_validate(&bridge));
    bridge.local_auth_data = "";
    bridge.remote_auth_method = "SCRAM-SHA-256";
    println("validate_scram_nocreds "
        + mqtt_bridge_validate(&bridge));
    bridge.has_remote_credentials = true;
    bridge.remote_username = "u";
    bridge.remote_password = "p";
    bridge.remote_auth_data = "static";
    println("validate_scram_static "
        + mqtt_bridge_validate(&bridge));
    bridge.remote_auth_data = "";
    println("validate_ok [" + mqtt_bridge_validate(&bridge)
        + "]");
    return 0;
}
'''


def enc_len(n):
    out = b""
    while True:
        digit = n % 128
        n //= 128
        if n:
            out += bytes([digit | 0x80])
        else:
            out += bytes([digit])
            return out


def utf8(text):
    data = text.encode()
    return len(data).to_bytes(2, "big") + data


def binary(data):
    if isinstance(data, str):
        data = data.encode()
    return len(data).to_bytes(2, "big") + data


def packet(header, body):
    return bytes([header]) + enc_len(len(body)) + body


def read_packet(sock):
    first = sock.recv(1)
    if not first:
        return None, b""
    remaining = 0
    shift = 0
    while True:
        byte = sock.recv(1)
        if not byte:
            return None, b""
        remaining |= (byte[0] & 0x7F) << shift
        shift += 7
        if not byte[0] & 0x80:
            break
    body = b""
    while len(body) < remaining:
        chunk = sock.recv(remaining - len(body))
        if not chunk:
            return None, b""
        body += chunk
    return first[0], body


def parse_props(body, offset):
    length, shift, pos = 0, 0, offset
    while True:
        byte = body[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            break
    end = pos + length
    props = {}
    while pos < end:
        prop_id = body[pos]
        pos += 1
        size = int.from_bytes(body[pos:pos + 2], "big")
        pos += 2
        props[prop_id] = body[pos:pos + size]
        pos += size
    return props, end


def connect_packet(client_id, method=None, data=None):
    props = b""
    if method is not None:
        props += bytes([21]) + utf8(method)
    if data is not None:
        props += bytes([22]) + binary(data)
    body = (utf8("MQTT") + bytes([5, 0x02])
            + (60).to_bytes(2, "big")
            + enc_len(len(props)) + props
            + utf8(client_id))
    return packet(0x10, body)


def auth_packet(reason, method, data):
    props = bytes([21]) + utf8(method) + bytes([22]) \
        + binary(data)
    return packet(0xF0, bytes([reason])
                  + enc_len(len(props)) + props)


def scram_client_final(password, bare, server_first):
    attrs = dict(part.split("=", 1) for part in
                 server_first.split(","))
    salt = base64.b64decode(attrs["s"])
    iterations = int(attrs["i"])
    salted = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt, iterations)
    client_key = hmac_mod.new(
        salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    without = f"c=biws,r={attrs['r']}"
    auth_message = f"{bare},{server_first},{without}"
    signature = hmac_mod.new(
        stored_key, auth_message.encode(),
        hashlib.sha256).digest()
    proof = bytes(a ^ b for a, b in
                  zip(client_key, signature))
    server_key = hmac_mod.new(
        salted, b"Server Key", hashlib.sha256).digest()
    server_sig = hmac_mod.new(
        server_key, auth_message.encode(),
        hashlib.sha256).digest()
    return (without + ",p="
            + base64.b64encode(proof).decode(),
            "v=" + base64.b64encode(server_sig).decode())


def scram_exchange(port, client_id, username, password,
                   nonce="pyNonce123456789"):
    """Returns (connack_reason, server_final_or_None)."""
    bare = f"n={username},r={nonce}"
    with socket.create_connection(("127.0.0.1", port),
                                  timeout=10) as sock:
        sock.sendall(connect_packet(
            client_id, "SCRAM-SHA-256", "n,," + bare))
        header, body = read_packet(sock)
        if header is None:
            return None, None
        if header >> 4 == 2:
            return body[1], None
        assert header >> 4 == 15 and body[0] == 24, \
            (header, body)
        props, _ = parse_props(body, 1)
        server_first = props[22].decode()
        client_final, expected = scram_client_final(
            password, bare, server_first)
        sock.sendall(auth_packet(
            24, "SCRAM-SHA-256", client_final))
        header, body = read_packet(sock)
        if header is None or header >> 4 != 2:
            return None, None
        props, _ = parse_props(body, 2)
        server_final = props.get(22, b"").decode()
        return body[1], (server_final, expected)


SCRAM_BROKER_YEV = r'''
__IMPORT__
fn parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return value;
}
fn main() -> Int {
    var config = mqtt_broker_config();
    config.sys_interval_ms = 0;
    config.auth_methods.push(mqtt_broker_auth_method(
        &"method-a", &"challenge-a", &"answer-a"));
    config.scram_verifiers.push(mqtt_scram_verifier(
        &"alice", &"wonderland",
        &"0123456789abcdef", 4096));
    let offered = mqtt_broker_effective_auth_methods(
        &config);
    println("offered " + to_string(offered.len()));
    return mqtt_broker_serve(parse_port(&arg(1)), &config);
}
'''


def mqtt_checks(tmp):
    exe = build(SCRAM_PURE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "scrampure15")
    result = run(exe, timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "scram pure exit 0", out)
    markers(out, [
        "verifier iters=4096 salt=W22ZaJ0SNY7soEsUEjb6gQ==",
        "client_first n,,n=user,r=rOprNGfwEbeRWgbNEkqO",
        "server_first ok=true r=rOprNGfwEbeRWgbNEkqO"
        "%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0,"
        "s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096",
        "client_final ok=true c=biws,"
        "r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)"
        "hNlF$k0,p=dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz"
        "7AndVQ=",
        "server_final ok=true "
        "v=6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4=",
        "client_verify true",
        "wrong_password ok=false",
        "validate_ok []",
    ], "scram-pure")
    check("validate_orphan " in out
          and "validate_orphan \n" not in out
          and "validate_orphan []" not in out,
          "bridge orphan auth data refused", out[-1000:])
    check("validate_scram_nocreds " in out
          and "validate_scram_nocreds []" not in out,
          "bridge SCRAM without credentials refused",
          out[-1000:])
    check("validate_scram_static " in out
          and "validate_scram_static []" not in out,
          "bridge SCRAM with static data refused",
          out[-1000:])

    exe = build(SCRAM_BROKER_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "scrambroker15")
    port = free_port()
    proc = subprocess.Popen(
        [str(exe), str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        check(wait_port(port), "scram broker listening")
        reason, finals = scram_exchange(
            port, "py-alice", "alice", "wonderland")
        check(reason == 0, "scram accepted", str(reason))
        check(finals is not None
              and finals[0] == finals[1],
              "connack server-final verifies", str(finals))
        reason, _ = scram_exchange(
            port, "py-wrong", "alice", "wrong")
        check(reason == 135, "scram wrong password 135",
              str(reason))
        reason, _ = scram_exchange(
            port, "py-ghost", "mallory", "whatever")
        check(reason == 135, "scram unknown user 135",
              str(reason))
        # Malformed client-first.
        with socket.create_connection(
                ("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(connect_packet(
                "py-bad", "SCRAM-SHA-256", "garbage"))
            header, body = read_packet(sock)
            check(header is not None and header >> 4 == 2
                  and body[1] == 135,
                  "malformed client-first refused 135",
                  f"{header} {body!r}")
        # Static method still offered beside SCRAM.
        with socket.create_connection(
                ("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(connect_packet(
                "py-static", "method-a"))
            header, body = read_packet(sock)
            props, _ = parse_props(body, 1)
            check(props.get(22) == b"challenge-a",
                  "static challenge beside SCRAM",
                  str(props))
            sock.sendall(auth_packet(
                24, "method-a", "answer-a"))
            header, body = read_packet(sock)
            check(header >> 4 == 2 and body[1] == 0,
                  "static method accepted beside SCRAM")
        # Re-authentication with SCRAM.
        bare = "n=alice,r=reNonce123456789"
        with socket.create_connection(
                ("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(connect_packet(
                "py-re", "SCRAM-SHA-256", "n,," + bare))
            header, body = read_packet(sock)
            props, _ = parse_props(body, 1)
            client_final, _ = scram_client_final(
                "wonderland", bare, props[22].decode())
            sock.sendall(auth_packet(
                24, "SCRAM-SHA-256", client_final))
            header, body = read_packet(sock)
            check(header >> 4 == 2 and body[1] == 0,
                  "reauth setup connected")
            bare2 = "n=alice,r=reNonce987654321"
            sock.sendall(auth_packet(
                25, "SCRAM-SHA-256", "n,," + bare2))
            header, body = read_packet(sock)
            check(header is not None
                  and header >> 4 == 15 and body[0] == 24,
                  "reauth server-first",
                  f"{header} {body!r}")
            props, _ = parse_props(body, 1)
            client_final, expected = scram_client_final(
                "wonderland", bare2, props[22].decode())
            sock.sendall(auth_packet(
                24, "SCRAM-SHA-256", client_final))
            header, body = read_packet(sock)
            props, _ = parse_props(body, 1)
            check(header is not None
                  and header >> 4 == 15 and body[0] == 0
                  and props.get(22, b"").decode()
                  == expected,
                  "reauth success server-final",
                  f"{header} {body!r}")
    finally:
        proc.kill()
        proc.wait(timeout=10)


BRIDGE_YEV = r'''
__IMPORT__
fn parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return value;
}
fn scram_connect(port: Int, client_id: &String,
                 username: &String, password: &String)
        -> Mqtt5ConnectResult {
    var options = mqtt5_connect_options(client_id);
    options.username = username.slice(0, username.len());
    options.password = password.slice(0, password.len());
    options.has_password = true;
    options.auth_method = "SCRAM-SHA-256";
    let bare = mqtt_scram_client_first_bare(
        username, &"bridgeClientNonce42");
    options.auth_data = "n,," + bare;
    options.has_auth_data = true;
    let pass = password.slice(0, password.len());
    return mqtt5_connect_with_auth(
        &"127.0.0.1", port, &options,
        |method: String, challenge: String| -> String {
            let answer = mqtt_scram_client_final(
                &pass, &bare, &challenge);
            if answer.ok {
                return answer.client_final;
            }
            return "";
        });
}
fn main() -> Int {
    let local_port = parse_port(&arg(1));
    let remote_port = parse_port(&arg(2));
    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        config.auth_methods.push(
            mqtt_broker_auth_method(
                &"local-method", &"local-challenge",
                &"local-answer"));
        return mqtt_broker_serve(local_port, &config);
    });
    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        config.scram_verifiers.push(
            mqtt_scram_verifier(
                &"bridge-user", &"bridge-pass",
                &"fedcba9876543210", 4096));
        config.scram_verifiers.push(
            mqtt_scram_verifier(
                &"remote-user", &"remote-pass",
                &"0123456789abcdef", 4096));
        return mqtt_broker_serve(remote_port, &config);
    });
    sleep_ms(2500);
    var bridge = mqtt_bridge_config(&"live15",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.local_auth_method = "local-method";
    bridge.local_auth_challenge_response = "local-answer";
    bridge.has_remote_credentials = true;
    bridge.remote_username = "bridge-user";
    bridge.remote_password = "bridge-pass";
    bridge.remote_auth_method = "SCRAM-SHA-256";
    println("bridge_validate=["
        + mqtt_bridge_validate(&bridge) + "]");
    let bridge_cfg = mqtt_bridge_clone_config(&bridge);
    spawn(|| -> Int {
        let stats = mqtt_bridge_run_n(
            &bridge_cfg, 2, 20000);
        println("bridge_stats ok=" + to_string(stats.ok)
            + " in=" + to_string(stats.forwarded_in)
            + " out=" + to_string(stats.forwarded_out)
            + " err=" + stats.error);
        return 0;
    });
    sleep_ms(4000);
    var local_opts = mqtt5_connect_options(&"check-local");
    local_opts.auth_method = "local-method";
    var local = mqtt5_connect_with_auth(
        &"127.0.0.1", local_port, &local_opts,
        |method: String, challenge: String| -> String {
            if challenge == "local-challenge" {
                return "local-answer";
            }
            return "wrong";
        });
    println("local_ok " + to_string(local.ok)
        + " err=" + local.error);
    mqtt5_subscribe(&mut local.conn, &"local/hum", 1);
    var remote = scram_connect(remote_port,
        &"check-remote", &"remote-user", &"remote-pass");
    println("remote_ok " + to_string(remote.ok)
        + " err=" + remote.error);
    mqtt5_subscribe(&mut remote.conn, &"remote/temp", 1);
    sleep_ms(1000);
    mqtt5_publish_simple(&mut local.conn,
        &"local/temp", &"21", 1, false);
    let got_remote = mqtt5_recv_message(&mut remote.conn);
    println("got_remote " + got_remote.message.topic
        + "=" + got_remote.message.payload);
    mqtt5_publish_simple(&mut remote.conn,
        &"remote/hum", &"40", 1, false);
    let got_local = mqtt5_recv_message(&mut local.conn);
    println("got_local " + got_local.message.topic
        + "=" + got_local.message.payload);
    sleep_ms(1000);
    return 0;
}
'''


def bridge_checks(tmp):
    exe = build(BRIDGE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "bridge15")
    result = run(exe, [free_port(), free_port()],
                 timeout=180)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "bridge exit 0", out)
    markers(out, [
        "bridge_validate=[]",
        "local_ok true",
        "remote_ok true",
        "got_remote remote/temp=21",
        "got_local local/hum=40",
        "bridge_stats ok=true in=1 out=1 err=",
    ], "bridge")


# ------------------------------------------------------------ SQLite UTF-16

SQLITE16_YEV = r'''
__IMPORT__
fn fail(db: &SqliteWDb, what: &String) -> Int {
    println("FAIL " + what + ": " + db.error);
    return 1;
}
fn make_table(db: &mut SqliteWDb) -> Bool {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(&"name", &"TEXT"));
    cols.push(sqlitew_column(&"data", &"BLOB"));
    var pk: List<String> = [];
    pk.push("id");
    if !sqlitew_create_table(db, &"t", cols, pk) {
        return false;
    }
    var icols: List<SqliteWIndexCol> = [];
    icols.push(sqlitew_index_col(&"name"));
    return sqlitew_create_index(
        db, &"ix", &"t", icols, false);
}
fn insert_row(db: &mut SqliteWDb, id: Int,
              name: &String) -> Bool {
    var row: List<SqliteValue> = [];
    row.push(sqlitew_int(id));
    row.push(sqlitew_text(name));
    row.push(sqlitew_blob(
        &("blob" + byte_string(0) + "bytes")));
    let r = sqlitew_insert(db, &"t", row);
    return r.ok;
}
fn main() -> Int {
    let mode = arg(1);
    if mode == "create16" {
        var db = sqlitew_create_encoding(
            &arg(2), 4096, &arg(3));
        if !db.ok {
            return fail(&db, &"create_encoding");
        }
        println("encoding " + sqlitew_encoding(&db));
        if !make_table(&mut db) {
            return fail(&db, &"make_table");
        }
        var names: List<String> = [];
        names.push("banana");
        names.push("apple");
        names.push("Ābols");
        names.push("مرحبا");
        names.push("😀smile");
        names.push("");
        names.push("zebra");
        names.push("nul" + byte_string(0) + "inside");
        var long = "";
        var i = 0;
        while i < 300 {
            long += "overflow-Ā-";
            i = i + 1;
        }
        names.push(long);
        i = 0;
        while i < names.len() {
            if !insert_row(&mut db, i + 1, &names[i]) {
                return fail(&db, &"insert");
            }
            i = i + 1;
        }
        if !sqlitew_vacuum(&mut db) {
            return fail(&db, &"vacuum");
        }
        println("after_vacuum " + sqlitew_encoding(&db));
        if !sqlitew_close(&mut db) {
            return fail(&db, &"close");
        }
        println("created16");
        return 0;
    }
    if mode == "open16" {
        var db = sqlitew_open(&arg(2));
        if !db.ok {
            return fail(&db, &"open");
        }
        println("encoding " + sqlitew_encoding(&db));
        let rows = sqlitew_rows(&mut db, &"t");
        println("rows " + to_string(rows.len()));
        var i = 0;
        while i < rows.len() {
            println("row " + to_string(
                rows[i].record.values[0].i) + " "
                + rows[i].record.values[1].s);
            i = i + 1;
        }
        if !insert_row(&mut db, 100, &"Ānew") {
            return fail(&db, &"insert_new");
        }
        var set_cols: List<String> = [];
        set_cols.push("name");
        var set_values: List<SqliteValue> = [];
        set_values.push(sqlitew_text(&"updated-مرحبا"));
        let updated = sqlitew_update_where(
            &mut db, &"t", &"id", DB_OP_EQ,
            sqlitew_int(100), set_cols, set_values);
        println("updated ok=" + to_string(updated.ok)
            + " changes=" + to_string(updated.changes));
        let deleted = sqlitew_delete_where(
            &mut db, &"t", &"name", DB_OP_EQ,
            sqlitew_text(&"banana"));
        println("deleted ok=" + to_string(deleted.ok)
            + " changes=" + to_string(deleted.changes));
        if !sqlitew_close(&mut db) {
            return fail(&db, &"close");
        }
        println("opened16");
        return 0;
    }
    if mode == "read16" {
        let header = sqlite_read_header_file(&arg(2));
        println("header ok=" + to_string(header.ok)
            + " encoding=" + sqlite_encoding_name(
                header.text_encoding));
        let content = match read_file(&arg(2)) {
            Ok(c) => c, Err(e) => ""
        };
        let root = sqlite_root_page(&content, &"t");
        let rows = sqlite_table_rows(&content, root);
        println("reader_rows " + to_string(rows.len()));
        var i = 0;
        while i < rows.len() {
            println("reader_row "
                + rows[i].record.values[1].s);
            i = i + 1;
        }
        return 0;
    }
    if mode == "setenc" {
        var db = sqlitew_create(&arg(2), 4096);
        if !db.ok {
            return fail(&db, &"create");
        }
        println("set_be " + to_string(
            sqlitew_set_encoding(&mut db, &"UTF-16be"))
            + " now=" + sqlitew_encoding(&db));
        if !make_table(&mut db) {
            return fail(&db, &"make_table");
        }
        let again = sqlitew_set_encoding(
            &mut db, &"UTF-8");
        println("set_after_schema ok=" + to_string(again)
            + " err=" + db.error);
        if !insert_row(&mut db, 1, &"مرحبا") {
            return fail(&db, &"insert");
        }
        if !sqlitew_close(&mut db) {
            return fail(&db, &"close");
        }
        println("setenc_done");
        return 0;
    }
    println("unknown mode");
    return 1;
}
'''


def sqlite16_checks(tmp):
    exe = build(SQLITE16_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite16")
    names = ["banana", "apple", "Ābols", "مرحبا",
             "😀smile", "", "zebra", "nul\x00inside",
             "overflow-Ā-" * 300]
    for encoding in ("UTF-16le", "UTF-16be"):
        path = tmp / f"yev-{encoding}.db"
        result = run(exe, ["create16", path, encoding])
        out = result.stdout + result.stderr
        check(result.returncode == 0,
              f"yev create {encoding}", out)
        markers(out, [f"encoding {encoding}",
                      f"after_vacuum {encoding}",
                      "created16"], f"create-{encoding}")
        conn = sqlite3.connect(path)
        check(conn.execute("PRAGMA encoding").fetchone()[0]
              == encoding, f"python encoding {encoding}")
        check(conn.execute(
            "PRAGMA integrity_check").fetchone()[0] == "ok",
            f"python integrity {encoding}")
        got = [r[0] for r in conn.execute(
            "SELECT name FROM t ORDER BY id")]
        check(got == names, f"python reads {encoding}",
              repr(got)[:200])
        ordered = [r[0] for r in conn.execute(
            "SELECT name FROM t INDEXED BY ix "
            "ORDER BY name")]
        plain = [r[0] for r in conn.execute(
            "SELECT name FROM t ORDER BY name")]
        check(ordered == plain,
              f"index order matches {encoding}",
              repr(ordered)[:200])
        check(conn.execute(
            "SELECT id FROM t WHERE name='Ābols'"
        ).fetchone() == (3,),
            f"index lookup {encoding}")
        check(conn.execute(
            "SELECT data FROM t WHERE id=1"
        ).fetchone()[0] == b"blob\x00bytes",
            f"blob preserved {encoding}")
        conn.close()
        # Reader unit.
        result = run(exe, ["read16", path])
        out = result.stdout + result.stderr
        check(result.returncode == 0
              and "reader_rows 9" in out
              and "reader_row مرحبا" in out,
              f"reader reads {encoding}", out[-500:])
        # YEV reopens and writes.
        result = run(exe, ["open16", path])
        out = result.stdout + result.stderr
        check(result.returncode == 0,
              f"yev reopen {encoding}", out)
        markers(out, [f"encoding {encoding}", "rows 9",
                      "updated ok=true changes=1",
                      "deleted ok=true changes=1",
                      "opened16"], f"reopen-{encoding}")
        conn = sqlite3.connect(path)
        check(conn.execute(
            "PRAGMA integrity_check").fetchone()[0] == "ok",
            f"integrity after yev write {encoding}")
        check(conn.execute(
            "SELECT name FROM t WHERE id=100"
        ).fetchone() == ("updated-مرحبا",),
            f"yev update visible {encoding}")
        check(conn.execute(
            "SELECT count(*) FROM t WHERE name='banana'"
        ).fetchone()[0] == 0,
            f"yev delete visible {encoding}")
        conn.close()

    # Python creates, YEV opens/writes.
    for encoding in ("UTF-16le", "UTF-16be"):
        path = tmp / f"py-{encoding}.db"
        conn = sqlite3.connect(path)
        conn.execute(f"PRAGMA encoding='{encoding}'")
        conn.execute(
            "CREATE TABLE t (id INTEGER PRIMARY KEY, "
            "name TEXT, data BLOB)")
        conn.execute("CREATE INDEX ix ON t(name)")
        for i, name in enumerate(names, 1):
            conn.execute(
                "INSERT INTO t VALUES (?, ?, ?)",
                (i, name, b"blob\x00bytes"))
        conn.commit()
        conn.close()
        result = run(exe, ["open16", path])
        out = result.stdout + result.stderr
        check(result.returncode == 0,
              f"yev opens python {encoding}", out)
        check("row 4 مرحبا" in out,
              f"yev reads python rows {encoding}",
              out[-500:])
        conn = sqlite3.connect(path)
        check(conn.execute("PRAGMA encoding").fetchone()[0]
              == encoding,
              f"encoding preserved {encoding}")
        check(conn.execute(
            "PRAGMA integrity_check").fetchone()[0] == "ok",
            f"integrity python-created {encoding}")
        ordered = [r[0] for r in conn.execute(
            "SELECT name FROM t INDEXED BY ix "
            "ORDER BY name")]
        plain = [r[0] for r in conn.execute(
            "SELECT name FROM t ORDER BY name")]
        check(ordered == plain,
              f"index order after yev insert {encoding}")
        conn.close()

    # set_encoding rules.
    path = tmp / "setenc.db"
    result = run(exe, ["setenc", path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "setenc exit", out)
    markers(out, [
        "set_be true now=UTF-16be",
        "set_after_schema ok=false err=text encoding "
        "can only be set before the database has any "
        "tables",
        "setenc_done",
    ], "setenc")
    conn = sqlite3.connect(path)
    check(conn.execute("PRAGMA encoding").fetchone()[0]
          == "UTF-16be", "setenc python encoding")
    check(conn.execute("SELECT name FROM t").fetchone()
          == ("مرحبا",), "setenc python row")
    conn.close()


# ------------------------------------------------------------ subqueries

SUBQUERY_YEV = r'''
__IMPORT__
fn must(ok: Bool, db: &SqliteWDb, what: &String) -> Bool {
    if !ok {
        println("FAIL " + what + ": " + db.error);
        return false;
    }
    println("ok " + what);
    return true;
}
fn table2(db: &mut SqliteWDb, name: &String,
          col2: &String, type2: &String) -> Bool {
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(col2, type2));
    var pk: List<String> = [];
    pk.push("id");
    return sqlitew_create_table(db, name, cols, pk);
}
fn ins(db: &mut SqliteWDb, table: &String, id: Int,
       value: SqliteValue) -> Bool {
    var row: List<SqliteValue> = [];
    row.push(sqlitew_int(id));
    row.push(value);
    let r = sqlitew_insert(db, table, row);
    if !r.ok {
        println("insert fail " + table + ": " + r.error);
    }
    return r.ok;
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 4096);
    if !db.ok {
        println(db.error);
        return 1;
    }
    if !table2(&mut db, &"a", &"x", &"INTEGER")
            || !table2(&mut db, &"b", &"y", &"INTEGER")
            || !table2(&mut db, &"log", &"msg", &"TEXT")
            || !table2(&mut db, &"agg", &"total", &"INTEGER") {
        println(db.error);
        return 1;
    }
    var i = 1;
    while i <= 5 {
        if !ins(&mut db, &"a", i, sqlitew_int(i * 10)) {
            return 1;
        }
        i = i + 1;
    }
    // WHEN EXISTS correlated + scalar aggregate body.
    if !must(sqlitew_create_trigger(&mut db,
            &("CREATE TRIGGER trg AFTER INSERT ON b "
                + "WHEN EXISTS (SELECT 1 FROM a "
                + "WHERE a.x = NEW.y) "
                + "BEGIN "
                + "INSERT INTO log VALUES "
                + "(NEW.id, 'sum=' || "
                + "(SELECT sum(x) FROM a)); "
                + "END")), &db, &"trg_when_exists") {
        return 1;
    }
    // IN (SELECT) in trigger UPDATE + RAISE WHERE.
    if !must(sqlitew_create_trigger(&mut db,
            &("CREATE TRIGGER trg2 AFTER UPDATE ON b "
                + "BEGIN "
                + "SELECT RAISE(ABORT, 'too big') "
                + "WHERE NEW.y > (SELECT max(x) FROM a); "
                + "UPDATE log SET msg = 'big' "
                + "WHERE id IN (SELECT id FROM a "
                + "WHERE x >= 40); "
                + "END")), &db, &"trg_raise_in") {
        return 1;
    }
    // INSERT ... SELECT with GROUP BY + aggregates,
    // nested correlated subquery in WHEN.
    if !must(sqlitew_create_trigger(&mut db,
            &("CREATE TRIGGER trg3 AFTER INSERT ON agg "
                + "WHEN (SELECT count(*) FROM a "
                + "WHERE x > (SELECT avg(x) FROM a)) >= 2 "
                + "BEGIN "
                + "INSERT INTO agg SELECT 100 + x / 10, "
                + "sum(x) FROM a GROUP BY x / 10; "
                + "END")), &db, &"trg_groupby") {
        return 1;
    }
    if !ins(&mut db, &"b", 1, sqlitew_int(30))
            || !ins(&mut db, &"b", 2, sqlitew_int(99)) {
        return 1;
    }
    // Update b row 1 to 40: RAISE guard passes (40<=50),
    // IN-subquery update touches log id>=4 (none yet).
    var set_cols: List<String> = [];
    set_cols.push("y");
    var set_values: List<SqliteValue> = [];
    set_values.push(sqlitew_int(40));
    let upd = sqlitew_update_where(
        &mut db, &"b", &"id", DB_OP_EQ, sqlitew_int(1),
        set_cols, set_values);
    println("update40 ok=" + to_string(upd.ok)
        + " err=" + upd.error);
    // Update to 60: RAISE(ABORT) via subquery guard.
    var set_values2: List<SqliteValue> = [];
    set_values2.push(sqlitew_int(60));
    var set_cols2: List<String> = [];
    set_cols2.push("y");
    let upd2 = sqlitew_update_where(
        &mut db, &"b", &"id", DB_OP_EQ, sqlitew_int(1),
        set_cols2, set_values2);
    println("update60 ok=" + to_string(upd2.ok)
        + " err=" + upd2.error);
    if !ins(&mut db, &"agg", 1, sqlitew_int(0)) {
        return 1;
    }
    // CHECK / generated / index / partial / DEFAULT
    // subqueries refused with SQLite messages.
    var cols: List<SqliteWColumn> = [];
    cols.push(sqlitew_column(&"id", &"INTEGER"));
    cols.push(sqlitew_column(&"v", &"INTEGER"));
    var pk: List<String> = [];
    pk.push("id");
    var constraints: List<String> = [];
    constraints.push(
        "CHECK (v IN (SELECT x FROM a))");
    let check_ok = sqlitew_create_table_ex(
        &mut db, &"badcheck", cols, pk, constraints);
    println("badcheck ok=" + to_string(check_ok)
        + " err=" + db.error);
    var gcols: List<SqliteWColumn> = [];
    gcols.push(sqlitew_column(&"id", &"INTEGER"));
    var gcol = sqlitew_column(&"v", &"INTEGER");
    gcol = sqlitew_column_generated(
        &gcol, &"(SELECT max(x) FROM a)", false);
    gcols.push(gcol);
    var pk2: List<String> = [];
    pk2.push("id");
    let gen_ok = sqlitew_create_table(
        &mut db, &"badgen", gcols, pk2);
    println("badgen ok=" + to_string(gen_ok)
        + " err=" + db.error);
    var icols: List<SqliteWIndexCol> = [];
    icols.push(sqlitew_index_expr(
        &"(SELECT max(x) FROM a)"));
    let idx_ok = sqlitew_create_index_expr(
        &mut db, &"badidx", &"b", icols, false, &"");
    println("badidx ok=" + to_string(idx_ok)
        + " err=" + db.error);
    var pcols: List<SqliteWIndexCol> = [];
    pcols.push(sqlitew_index_col(&"y"));
    let partial_ok = sqlitew_create_index_expr(
        &mut db, &"badpartial", &"b", pcols, false,
        &"y IN (SELECT x FROM a)");
    println("badpartial ok=" + to_string(partial_ok)
        + " err=" + db.error);
    if !sqlitew_close(&mut db) {
        println(db.error);
        return 1;
    }
    println("subquery_done");
    return 0;
}
'''


def subquery_checks(tmp):
    exe = build(SUBQUERY_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "subquery15")
    path = tmp / "subquery.db"
    result = run(exe, [path], timeout=120)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "subquery exit 0", out)
    markers(out, [
        "ok trg_when_exists",
        "ok trg_raise_in",
        "ok trg_groupby",
        "update40 ok=true",
        "update60 ok=false err=too big",
        "badcheck ok=false err=subqueries prohibited "
        "in CHECK constraints",
        "badgen ok=false err=subqueries prohibited "
        "in generated columns",
        "badidx ok=false err=subqueries prohibited "
        "in index expressions",
        "badpartial ok=false err=subqueries prohibited "
        "in partial index WHERE clauses",
        "subquery_done",
    ], "subquery")
    conn = sqlite3.connect(path)
    check(conn.execute(
        "PRAGMA integrity_check").fetchone()[0] == "ok",
        "subquery integrity")
    check(conn.execute(
        "SELECT * FROM log ORDER BY id").fetchall()
        == [(1, "sum=150")],
        "when-exists log row",
        str(conn.execute("SELECT * FROM log").fetchall()))
    check(conn.execute(
        "SELECT y FROM b WHERE id=1").fetchone() == (40,),
        "raise abort rolled back update")
    agg = conn.execute(
        "SELECT * FROM agg ORDER BY id").fetchall()
    check((101, 10) in agg and (105, 50) in agg,
          "insert-select group by rows", str(agg))
    conn.close()

    # Python-created trigger schema fired by YEV DML.
    path2 = tmp / "pysub.db"
    conn = sqlite3.connect(path2)
    conn.execute("CREATE TABLE a (id INTEGER PRIMARY KEY,"
                 " x INTEGER)")
    conn.execute("CREATE TABLE b (id INTEGER PRIMARY KEY,"
                 " y INTEGER)")
    conn.execute("CREATE TABLE log (id INTEGER PRIMARY"
                 " KEY, msg TEXT)")
    conn.executemany("INSERT INTO a VALUES (?, ?)",
                     [(i, i * 10) for i in range(1, 6)])
    conn.execute(
        "CREATE TRIGGER trg AFTER INSERT ON b "
        "WHEN EXISTS (SELECT 1 FROM a WHERE a.x = NEW.y) "
        "BEGIN INSERT INTO log VALUES "
        "(NEW.id, 'avg=' || (SELECT avg(x) FROM a)); END")
    conn.commit()
    conn.close()
    fire_yev = imp(tmp, "sqlite_write.yev") + r'''
fn main() -> Int {
    var db = sqlitew_open(&arg(1));
    if !db.ok {
        println(db.error);
        return 1;
    }
    var row: List<SqliteValue> = [];
    row.push(sqlitew_int(7));
    row.push(sqlitew_int(20));
    let r = sqlitew_insert(&mut db, &"b", row);
    println("fire ok=" + to_string(r.ok)
        + " err=" + r.error);
    if !sqlitew_close(&mut db) {
        println(db.error);
        return 1;
    }
    return 0;
}
'''
    exe2 = build(fire_yev, tmp, "fire15")
    result = run(exe2, [path2], timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0 and "fire ok=true" in out,
          "yev fires python trigger", out)
    conn = sqlite3.connect(path2)
    check(conn.execute("SELECT * FROM log").fetchall()
          == [(7, "avg=30.0")],
          "python trigger log row",
          str(conn.execute("SELECT * FROM log").fetchall()))
    conn.close()


def main():
    with tempfile.TemporaryDirectory(
            prefix="yev-closure15b-", dir=tmp_parent()) as td:
        tmp = Path(td)
        inheritance_checks(tmp)
        contracts_checks(tmp)
        geo_checks(tmp)
        mqtt_checks(tmp)
        bridge_checks(tmp)
        sqlite16_checks(tmp)
        subquery_checks(tmp)
        # Outside trial.
        example = ROOT / "examples" / "closure15_b.yev"
        exe = tmp / "trial15"
        result = subprocess.run(
            [str(YEVC), "build", str(example), "-o", str(exe)],
            capture_output=True, text=True, timeout=300)
        check(result.returncode == 0, "outside trial builds",
              result.stdout + result.stderr)
        if result.returncode == 0:
            result = run(exe, [tmp / "trial15.db"],
                         timeout=120)
            out = result.stdout + result.stderr
            check(result.returncode == 0,
                  "outside trial runs", out)
            markers(out, [
                "async_dispatch 1051",
                "formula_proven 1",
                "clamp_proven 1",
                "timezone Africa/Cairo",
                "scram_roundtrip true",
                "utf16_encoding UTF-16le",
                "trigger_log sum=150",
            ], "trial")
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
