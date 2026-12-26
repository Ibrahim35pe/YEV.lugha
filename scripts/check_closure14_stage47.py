#!/usr/bin/env python3
"""Closure batch 14 track stages 4-7 checks.

- Stage 4 MQTT broker: several enhanced-authentication
  methods on offer at once (two configured + the legacy
  single triple), checked by a raw-socket Python MQTT 5
  peer built from the OASIS wire format: each method's
  challenge, wrong-method data refused, unknown/missing
  method refused (0x8C), re-authentication must keep the
  connection's method.
- Stage 4/6 MQTT client + bridge: the full MQTT 5 client
  over TLS (enhanced-auth callback over mqtts, ALPN
  "mqtt"), and a bridge with different credentials per
  side and TLS+mTLS on the remote side only, forwarding
  both ways between a plain local broker (local
  credentials) and a TLS remote broker requiring a client
  certificate (remote credentials). Shared bridge
  credentials are deliberately wrong, so only the
  per-side pairs can work. Half-configured TLS is refused
  by validation, never silently plain.
- Stage 4 game: CCD contact-event cap is caller-chosen;
  <= 0 removes it (many bounces in one step, body stays
  inside the walls), and the report form exposes a capped
  discrete fallback.
- Stage 7 contracts: abs/min/max terms in the static
  linear prover, cross-checked against brute-force
  evaluation over a bounded integer box in Python.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
"""
import itertools
import os
import socket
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


# ---------------------------------------------------------------- pure

PURE_YEV = r'''
__IMPORT__
fn scene() -> List<GameBody> {
    var bodies: List<GameBody> = [];
    var ball = game_body_new(0.0, 0.0, 0.5, 5.0, 1.0);
    ball.vx = 100.0;
    ball.restitution = 1.0;
    ball.friction = 0.0;
    bodies.push(ball);
    var left = game_body_new(0.0 - 2.0, 0.0, 0.5, 5.0, 1.0);
    left.immovable = true;
    left.restitution = 1.0;
    left.friction = 0.0;
    bodies.push(left);
    var right = game_body_new(2.0, 0.0, 0.5, 5.0, 1.0);
    right.immovable = true;
    right.restitution = 1.0;
    right.friction = 0.0;
    bodies.push(right);
    return bodies;
}
fn prove(h: &List<String>, g: &String) -> Unit {
    let p = contract_prove_linear(h, g);
    println("prove " + to_string(p.status) + " " + g);
}
fn main() -> Int {
    prove(&["x >= 0 - 3", "x <= 3"], &"abs(x) <= 3");
    prove(&["x >= 5"], &"abs(x) == x");
    prove(&[], &"min(x, y) <= max(x, y)");
    prove(&["x <= y"], &"min(x, y) == x");
    prove(&[], &"abs(x - y) <= abs(x) + abs(y)");
    prove(&[], &"abs(abs(x)) == abs(x)");
    prove(&["abs(x) <= 2"], &"x >= 0 - 2");
    prove(&[], &"min(x, y) >= x");
    prove(&["x >= 0"], &"abs(x) <= 0 - 1");
    prove(&["abs >= 2"], &"abs >= 1");
    prove(&[], &"abs(x, y) >= 0");
    prove(&[], &"min(x) <= x");
    prove(&[], &"max(x, y, z) >= x");

    var capped_bodies = scene();
    let capped = game_bodies_step_ccd_report(
        &mut capped_bodies, 0.5, 0.0, 8);
    println("ccd_capped events=" + to_string(capped.events)
        + " capped=" + to_string(capped.capped)
        + " fallback=" + to_string(capped.fallback_dt > 0.0));
    var legacy_bodies = scene();
    let legacy = game_bodies_step_ccd(
        &mut legacy_bodies, 0.5, 0.0);
    println("ccd_legacy contacts=" + to_string(legacy));
    var free_bodies = scene();
    let free = game_bodies_step_ccd_report(
        &mut free_bodies, 0.5, 0.0, 0);
    println("ccd_free events=" + to_string(free.events)
        + " capped=" + to_string(free.capped)
        + " inside=" + to_string(
            free_bodies[0].x >= 0.0 - 1.01
            && free_bodies[0].x <= 1.01));
    var max_bodies = scene();
    let maxed = game_bodies_step_ccd_max(
        &mut max_bodies, 0.5, 0.0, 1000);
    println("ccd_max contacts=" + to_string(maxed)
        + " inside=" + to_string(
            max_bodies[0].x >= 0.0 - 1.01
            && max_bodies[0].x <= 1.01));

    var bridge = mqtt_bridge_config(&"pure",
        &"127.0.0.1", 1883, &"127.0.0.1", 8883);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.username = "shared-user";
    bridge.password = "shared-pass";
    println("side_shared " + mqtt_bridge_side_username(
        &bridge, MQTT_BRIDGE_OUT) + " "
        + mqtt_bridge_side_username(&bridge, MQTT_BRIDGE_IN));
    bridge.has_local_credentials = true;
    bridge.local_username = "local-user";
    bridge.local_password = "local-pass";
    bridge.has_remote_credentials = true;
    bridge.remote_username = "";
    bridge.remote_password = "";
    println("side_local " + mqtt_bridge_side_username(
        &bridge, MQTT_BRIDGE_OUT) + " "
        + mqtt_bridge_side_password(&bridge, MQTT_BRIDGE_OUT));
    println("side_remote_anon ["
        + mqtt_bridge_side_username(&bridge, MQTT_BRIDGE_IN)
        + "]");
    bridge.remote_tls_ca_pem = "ca";
    println("side_tls " + to_string(mqtt_bridge_side_is_tls(
        &bridge, MQTT_BRIDGE_OUT)) + " "
        + to_string(mqtt_bridge_side_is_tls(
            &bridge, MQTT_BRIDGE_IN))
        + " validate=[" + mqtt_bridge_validate(&bridge)
        + "]");
    var half = mqtt_bridge_clone_config(&bridge);
    half.local_tls_client_cert_pem = "cert";
    println("half_cert " + mqtt_bridge_validate(&half));
    var half2 = mqtt_bridge_clone_config(&bridge);
    half2.local_tls_server_name = "localhost";
    println("half_name " + mqtt_bridge_validate(&half2));
    var half3 = mqtt_bridge_clone_config(&bridge);
    half3.remote_tls_client_key_pem = "key";
    println("half_key " + mqtt_bridge_validate(&half3));

    var broker = mqtt_broker_config();
    broker.auth_methods.push(mqtt_broker_auth_method(
        &"method-a", &"challenge-a", &"answer-a"));
    broker.auth_methods.push(mqtt_broker_auth_method(
        &"method-b", &"challenge-b", &"answer-b"));
    broker.auth_methods.push(mqtt_broker_auth_method(
        &"method-a", &"dup", &"dup"));
    broker.auth_method = "method-c";
    broker.auth_challenge = "challenge-c";
    broker.auth_expected_data = "answer-c";
    let offered = mqtt_broker_effective_auth_methods(
        &broker);
    println("offered " + to_string(offered.len()) + " "
        + offered[0].method + " " + offered[1].method
        + " " + offered[2].method + " "
        + offered[0].challenge);
    println("dead_tls " + to_string(mqtt5_conn_is_tls(
        &mqtt5_dead_conn())) + " alpn=["
        + mqtt5_conn_alpn(&mqtt5_dead_conn()) + "]");
    return 0;
}
'''


def pure_checks(tmp):
    exe = build(PURE_YEV.replace("__IMPORT__", imp(
        tmp, "contracts.yev", "game.yev", "mqtt_broker.yev")),
        tmp, "pure14")
    result = run(exe, timeout=60)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "pure exit 0", out)
    markers(out, [
        "prove 1 abs(x) <= 3",
        "prove 1 abs(x) == x",
        "prove 1 min(x, y) <= max(x, y)",
        "prove 1 min(x, y) == x",
        "prove 1 abs(x - y) <= abs(x) + abs(y)",
        "prove 1 abs(abs(x)) == abs(x)",
        "prove 1 x >= 0 - 2",
        "prove 0 min(x, y) >= x",
        "prove 0 abs(x) <= 0 - 1",
        "prove 1 abs >= 1",
        "prove -1 abs(x, y) >= 0",
        "prove -1 min(x) <= x",
        "prove -1 max(x, y, z) >= x",
        "ccd_capped events=8 capped=true fallback=true",
        "capped=false inside=true",
        "inside=true",
        "side_shared shared-user shared-user",
        "side_local local-user local-pass",
        "side_remote_anon []",
        "side_tls false true validate=[]",
        "half_cert bridge TLS client certificate and key "
        "must be set together",
        "half_name bridge local TLS settings need a CA bundle",
        "half_key bridge TLS client certificate and key "
        "must be set together",
        "offered 3 method-a method-b method-c challenge-a",
        "dead_tls false alpn=[]",
    ], "pure")
    # CCD uncapped must resolve far more than the old 8.
    for line in out.splitlines():
        if line.startswith("ccd_free events="):
            events = int(line.split("events=")[1].split()[0])
            check(events > 16, "ccd uncapped events > 16",
                  line)
        if line.startswith("ccd_max contacts="):
            contacts = int(
                line.split("contacts=")[1].split()[0])
            check(contacts > 16, "ccd max=1000 contacts > 16",
                  line)
    # Brute-force reference for the proven/not-proven
    # contract claims over a bounded box.
    cases = [
        (lambda x, y: -3 <= x <= 3, lambda x, y: abs(x) <= 3,
         True),
        (lambda x, y: x >= 5, lambda x, y: abs(x) == x, True),
        (lambda x, y: True,
         lambda x, y: min(x, y) <= max(x, y), True),
        (lambda x, y: x <= y, lambda x, y: min(x, y) == x,
         True),
        (lambda x, y: True,
         lambda x, y: abs(x - y) <= abs(x) + abs(y), True),
        (lambda x, y: abs(x) <= 2, lambda x, y: x >= -2, True),
        (lambda x, y: True, lambda x, y: min(x, y) >= x,
         False),
        (lambda x, y: x >= 0, lambda x, y: abs(x) <= -1,
         False),
    ]
    for idx, (hyp, goal, holds) in enumerate(cases):
        counterexample = any(
            hyp(x, y) and not goal(x, y)
            for x, y in itertools.product(range(-8, 9),
                                          repeat=2))
        check(counterexample != holds,
              f"contract brute-force case {idx}")


# ---------------------------------------------------------------- certs

def openssl(*args, inp=None):
    result = subprocess.run(
        ["openssl", *args], capture_output=True, text=True,
        input=inp, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(
            f"openssl {args} failed:\n"
            f"{result.stdout}{result.stderr}")


def make_certs(tmp):
    ca_key, ca = tmp / "ca.key", tmp / "ca.pem"
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(ca_key), "-out", str(ca),
            "-days", "2", "-subj", "/CN=YEV Test CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    certs = {"ca": ca}
    for name, serial, exts in [
            ("server", "2001",
             ["subjectAltName=DNS:localhost,IP:127.0.0.1",
              "extendedKeyUsage=serverAuth"]),
            ("client", "2002",
             ["extendedKeyUsage=clientAuth"])]:
        key, csr, cert = (tmp / f"{name}.key",
                          tmp / f"{name}.csr",
                          tmp / f"{name}.pem")
        openssl("req", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(csr),
                "-subj", f"/CN={name}")
        openssl("x509", "-req", "-in", str(csr), "-CA", str(ca),
                "-CAkey", str(ca_key), "-set_serial",
                f"0x{serial}", "-days", "2", "-out", str(cert),
                "-extfile", "/dev/stdin",
                inp="\n".join(exts) + "\n")
        certs[name] = cert
        certs[name + "_key"] = key
    chain = tmp / "chain.pem"
    chain.write_text(certs["server"].read_text()
                     + ca.read_text())
    certs["chain"] = chain
    return certs


# ---------------------------------------------------------------- auth broker

AUTH_BROKER_YEV = r'''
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
fn read(path: &String) -> String {
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    var config = mqtt_broker_config();
    config.sys_interval_ms = 0;
    config.auth_methods.push(mqtt_broker_auth_method(
        &"method-a", &"challenge-a", &"answer-a"));
    config.auth_methods.push(mqtt_broker_auth_method(
        &"method-b", &"challenge-b", &"answer-b"));
    config.auth_method = "method-c";
    config.auth_challenge = "challenge-c";
    config.auth_expected_data = "answer-c";
    let cert = read(&arg(3));
    let key = read(&arg(4));
    var tls_config = tls_server_config(&cert, &key, &"");
    return mqtt_broker_serve_dual(
        parse_port(&arg(1)), parse_port(&arg(2)),
        &config, &tls_config);
}
'''

AUTH_CLIENT_YEV = r'''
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
    let ca = match read_file(&arg(2)) {
        Ok(c) => c, Err(e) => ""
    };
    var config = tls_client_config(&ca, &"");
    var options = mqtt5_connect_options(&"tls-auth-client");
    options.auth_method = "method-b";
    var result = mqtt5_connect_tls_with_auth(
        &"127.0.0.1", parse_port(&arg(1)), &"localhost",
        &config, &options,
        |method: String, challenge: String| -> String {
            println("callback " + method + " " + challenge);
            if method == "method-b"
                    && challenge == "challenge-b" {
                return "answer-b";
            }
            return "wrong";
        });
    println("tls_auth ok=" + to_string(result.ok)
        + " err=" + result.error
        + " is_tls=" + to_string(mqtt5_conn_is_tls(
            &result.conn))
        + " alpn=" + mqtt5_conn_alpn(&result.conn));
    if result.ok {
        mqtt5_subscribe(&mut result.conn, &"auth/test", 1);
        mqtt5_publish_simple(&mut result.conn,
            &"auth/test", &"over-tls", 1, false);
        let got = mqtt5_recv_message(&mut result.conn);
        println("tls_echo " + got.message.topic + "="
            + got.message.payload);
        mqtt5_disconnect(&mut result.conn);
    }
    var bad_options = mqtt5_connect_options(&"tls-bad");
    bad_options.auth_method = "method-z";
    let bad = mqtt5_connect_tls_full(
        &"127.0.0.1", parse_port(&arg(1)), &"localhost",
        &ca, &bad_options);
    println("tls_bad ok=" + to_string(bad.ok)
        + " reason=" + to_string(bad.reason));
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
    # Returns (dict id -> bytes, next offset). Only the
    # property types this peer meets: utf8/binary values.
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


def connect_packet(client_id, method=None):
    props = b""
    if method is not None:
        props += bytes([21]) + utf8(method)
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


def auth_exchange(port, client_id, method, answer):
    """Returns (challenge_props, connack_reason)."""
    with socket.create_connection(("127.0.0.1", port),
                                  timeout=10) as sock:
        sock.sendall(connect_packet(client_id, method))
        header, body = read_packet(sock)
        if header is None:
            return None, None
        if header >> 4 == 2:  # CONNACK straight away
            return None, body[1]
        assert header >> 4 == 15, header
        assert body[0] == 24, body
        props, _ = parse_props(body, 1)
        sock.sendall(auth_packet(24, method, answer))
        header, body = read_packet(sock)
        if header is None or header >> 4 != 2:
            return props, None
        return props, body[1]


def auth_checks(tmp, certs):
    exe = build(AUTH_BROKER_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "authbroker14")
    plain_port, tls_port = free_port(), free_port()
    proc = subprocess.Popen(
        [str(exe), str(plain_port), str(tls_port),
         str(certs["chain"]), str(certs["server_key"])],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        check(wait_port(plain_port), "auth broker listening")
        props, reason = auth_exchange(
            plain_port, "py-a", "method-a", "answer-a")
        check(props is not None
              and props.get(21) == b"method-a"
              and props.get(22) == b"challenge-a",
              "method-a challenge", str(props))
        check(reason == 0, "method-a accepted", str(reason))
        props, reason = auth_exchange(
            plain_port, "py-b", "method-b", "answer-b")
        check(props is not None
              and props.get(22) == b"challenge-b",
              "method-b challenge", str(props))
        check(reason == 0, "method-b accepted", str(reason))
        props, reason = auth_exchange(
            plain_port, "py-c", "method-c", "answer-c")
        check(reason == 0, "legacy method-c accepted",
              str(reason))
        # Right method, another method's answer: refused.
        _, reason = auth_exchange(
            plain_port, "py-x", "method-b", "answer-a")
        check(reason == 135,
              "cross-method answer refused 135", str(reason))
        # Unknown and missing methods: 140.
        _, reason = auth_exchange(
            plain_port, "py-z", "method-z", "answer-z")
        check(reason == 140, "unknown method refused 140",
              str(reason))
        with socket.create_connection(
                ("127.0.0.1", plain_port), timeout=10) as sock:
            sock.sendall(connect_packet("py-none"))
            header, body = read_packet(sock)
            check(header is not None and header >> 4 == 2
                  and body[1] == 140,
                  "missing method refused 140",
                  f"{header} {body!r}")
        # Re-authentication must keep the method.
        with socket.create_connection(
                ("127.0.0.1", plain_port), timeout=10) as sock:
            sock.sendall(connect_packet("py-re", "method-a"))
            header, body = read_packet(sock)
            sock.sendall(auth_packet(24, "method-a",
                                     "answer-a"))
            header, body = read_packet(sock)
            check(header >> 4 == 2 and body[1] == 0,
                  "reauth setup connected")
            sock.sendall(auth_packet(25, "method-b",
                                     "answer-b"))
            header, body = read_packet(sock)
            check(header is not None and header >> 4 == 14
                  and body[0] == 140,
                  "reauth other method disconnects 140",
                  f"{header} {body!r}")
        with socket.create_connection(
                ("127.0.0.1", plain_port), timeout=10) as sock:
            sock.sendall(connect_packet("py-re2", "method-a"))
            read_packet(sock)
            sock.sendall(auth_packet(24, "method-a",
                                     "answer-a"))
            read_packet(sock)
            sock.sendall(auth_packet(25, "method-a",
                                     "answer-a"))
            header, body = read_packet(sock)
            check(header is not None and header >> 4 == 15
                  and body[0] == 0,
                  "reauth same method AUTH success",
                  f"{header} {body!r}")

        client_exe = build(AUTH_CLIENT_YEV.replace(
            "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
            tmp, "authclient14")
        result = run(client_exe, [tls_port, certs["ca"]],
                     timeout=60)
        out = result.stdout + result.stderr
        check(result.returncode == 0, "tls auth client exit",
              out)
        markers(out, [
            "callback method-b challenge-b",
            "tls_auth ok=true err= is_tls=true alpn=mqtt",
            "tls_echo auth/test=over-tls",
            "tls_bad ok=false reason=140",
        ], "tls-auth")
    finally:
        proc.kill()
        proc.wait(timeout=10)


# ---------------------------------------------------------------- bridge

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
fn read(path: &String) -> String {
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    let local_port = parse_port(&arg(1));
    let remote_port = parse_port(&arg(2));
    let ca = read(&arg(3));
    let client_cert = read(&arg(4));
    let client_key = read(&arg(5));
    let chain = read(&arg(6));
    let server_key = read(&arg(7));
    let ca2 = ca.slice(0, ca.len());
    let chain2 = chain.slice(0, chain.len());
    let server_key2 = server_key.slice(0, server_key.len());
    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        config.username = "local-user";
        config.password = "local-pass";
        return mqtt_broker_serve(local_port, &config);
    });
    spawn(|| -> Int {
        var config = mqtt_broker_config();
        config.sys_interval_ms = 0;
        config.username = "remote-user";
        config.password = "remote-pass";
        var tls_config = tls_server_config(
            &chain2, &server_key2, &"");
        tls_config.client_ca_pem = ca2;
        tls_config.require_client_cert = true;
        return mqtt_broker_serve_tls(
            remote_port, &config, &tls_config);
    });
    sleep_ms(500);
    // Wrong-side credentials on the local broker fail.
    var wrong_opts = mqtt5_connect_options(&"wrong-side");
    wrong_opts.username = "remote-user";
    wrong_opts.password = "remote-pass";
    wrong_opts.has_password = true;
    let wrong = mqtt5_connect(
        &"127.0.0.1", local_port, &wrong_opts);
    println("wrong_side ok=" + to_string(wrong.ok)
        + " reason=" + to_string(wrong.reason));
    // TLS to the remote broker without a client
    // certificate fails the handshake (mTLS required).
    var anon_opts = mqtt5_connect_options(&"anon-tls");
    anon_opts.username = "remote-user";
    anon_opts.password = "remote-pass";
    anon_opts.has_password = true;
    let anon = mqtt5_connect_tls_full(
        &"127.0.0.1", remote_port, &"localhost",
        &ca, &anon_opts);
    println("anon_tls ok=" + to_string(anon.ok));

    var bridge = mqtt_bridge_config(&"live14",
        &"127.0.0.1", local_port,
        &"127.0.0.1", remote_port);
    bridge.rules.push(mqtt_bridge_rule(
        MQTT_BRIDGE_BOTH, &"#", &"local", &"remote"));
    bridge.username = "shared-wrong";
    bridge.password = "shared-wrong";
    bridge.has_local_credentials = true;
    bridge.local_username = "local-user";
    bridge.local_password = "local-pass";
    bridge.has_remote_credentials = true;
    bridge.remote_username = "remote-user";
    bridge.remote_password = "remote-pass";
    bridge.remote_tls_ca_pem = ca.slice(0, ca.len());
    bridge.remote_tls_server_name = "localhost";
    bridge.remote_tls_client_cert_pem =
        client_cert.slice(0, client_cert.len());
    bridge.remote_tls_client_key_pem =
        client_key.slice(0, client_key.len());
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
    sleep_ms(800);
    var local_opts = mqtt5_connect_options(&"check-local");
    local_opts.username = "local-user";
    local_opts.password = "local-pass";
    local_opts.has_password = true;
    var local = mqtt5_connect(
        &"127.0.0.1", local_port, &local_opts);
    println("local_ok " + to_string(local.ok));
    mqtt5_subscribe(&mut local.conn, &"local/hum", 1);
    var remote_opts = mqtt5_connect_options(&"check-remote");
    remote_opts.username = "remote-user";
    remote_opts.password = "remote-pass";
    remote_opts.has_password = true;
    var tls_config = tls_client_config(&ca, &"");
    tls_config.client_cert_pem =
        client_cert.slice(0, client_cert.len());
    tls_config.client_key_pem =
        client_key.slice(0, client_key.len());
    var remote = mqtt5_connect_tls_config(
        &"127.0.0.1", remote_port, &"localhost",
        &tls_config, &remote_opts);
    println("remote_ok " + to_string(remote.ok)
        + " is_tls=" + to_string(mqtt5_conn_is_tls(
            &remote.conn))
        + " alpn=" + mqtt5_conn_alpn(&remote.conn));
    mqtt5_subscribe(&mut remote.conn, &"remote/temp", 1);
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


def bridge_checks(tmp, certs):
    exe = build(BRIDGE_YEV.replace(
        "__IMPORT__", imp(tmp, "mqtt_broker.yev")),
        tmp, "bridge14")
    result = run(exe, [
        free_port(), free_port(), certs["ca"],
        certs["client"], certs["client_key"],
        certs["chain"], certs["server_key"]], timeout=90)
    out = result.stdout + result.stderr
    check(result.returncode == 0, "bridge exit 0", out)
    markers(out, [
        "wrong_side ok=false",
        "anon_tls ok=false",
        "bridge_validate=[]",
        "local_ok true",
        "remote_ok true is_tls=true alpn=mqtt",
        "got_remote remote/temp=21",
        "got_local local/hum=40",
        "bridge_stats ok=true in=1 out=1 err=",
    ], "bridge")


def main():
    with tempfile.TemporaryDirectory(
            prefix="yev-closure14-", dir=tmp_parent()) as td:
        tmp = Path(td)
        certs = make_certs(tmp)
        pure_checks(tmp)
        auth_checks(tmp, certs)
        bridge_checks(tmp, certs)
        # Outside trial.
        example = ROOT / "examples" / "closure14_stage47.yev"
        exe = tmp / "trial14"
        result = subprocess.run(
            [str(YEVC), "build", str(example), "-o", str(exe)],
            capture_output=True, text=True, timeout=300)
        check(result.returncode == 0, "outside trial builds",
              result.stdout + result.stderr)
        if result.returncode == 0:
            result = run(exe, timeout=60)
            out = result.stdout + result.stderr
            check(result.returncode == 0,
                  "outside trial runs", out)
            markers(out, [
                "abs_bound status=1",
                "min_eq status=1",
                "triangle status=1",
                "ccd_capped events=8 capped=true",
                "capped=false",
                "auth_offered=3",
            ], "trial")
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
