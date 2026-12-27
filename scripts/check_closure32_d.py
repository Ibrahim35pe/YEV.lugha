#!/usr/bin/env python3
"""Closure batch 32 track D checks: server tails.

Live loopback proof for the closable remainders named in
docs/closure31-d.md, closed in std/server.yev: graceful
shutdown + statistics for TLS/concurrent variants, total
per-request deadline (slow-drip 408), streaming over
TLS/HTTP/2 and streaming static bodies, per-peer rate
limiting in the router path, automatic Date emission,
plus WebSocket permessage-deflate negotiation in the
server loop. HTTP/3 router/gRPC are not document-named
(QUIC transport exists separately); not attempted.
Sequential; scratch under target/check-tmp.
"""
import base64
import os
import socket
import ssl
import subprocess
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure32-d"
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


def build(source, name):
    src = TMP / f"{name}.yev"
    src.write_text(source)
    exe = TMP / name
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900, env=env)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def imp(*units):
    out = ""
    for unit in units:
        rel = os.path.relpath(ROOT / "std" / unit, TMP)
        out += f'import "{rel}";\n'
    return out


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


YEV_SRC = r'''
fn parse_port(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn hello(req: ServerRequest) -> ServerResponse {
    return server_text(200, &"hello");
}
fn make_server() -> Server {
    var srv = server_new();
    server_get(&mut srv, &"/hello", hello);
    return srv;
}
fn yn(b: Bool) -> String {
    if b { return "1"; }
    return "0";
}
fn count_sub(hay: &String, needle: &String) -> Int {
    var n = 0;
    var from = 0;
    var found = server_find_substring(hay, needle, from);
    while found >= 0 {
        n = n + 1;
        from = found + needle.len();
        found = server_find_substring(hay, needle, from);
    }
    return n;
}
fn req_with(path: &String) -> ServerRequest {
    return ServerRequest {
        method: "GET",
        path: path.slice(0, path.len()), query: "",
        body: "", headers_raw: "Host: a\r\n",
        param_names: [], param_values: []
    };
}
fn unit() -> Unit {
    let wire = server_format_response(
        &server_text(200, &"hi"));
    println("date_auto=" + to_string(
        count_sub(&wire, &"Date: ")));
    println("date_gmt=" + yn(server_find_substring(
        &wire, &" GMT\r\n", 0) >= 0));
    var dated = server_text(200, &"hi");
    server_response_header(&mut dated, &"Date",
        &"Sun, 06 Nov 1994 08:49:37 GMT");
    let wire2 = server_format_response_conn(
        &dated, false, false);
    println("date_handler_count=" + to_string(
        count_sub(&wire2, &"Date: ")));
    println("date_handler_kept=" + yn(
        server_find_substring(&wire2,
            &"06 Nov 1994", 0) >= 0));
    let wire3 = server_format_response_chunked(
        &server_text(200, &"hi"));
    println("date_chunked=" + to_string(
        count_sub(&wire3, &"Date: ")));
    var lim = server_peer_limiter(1, 0, 2);
    println("peer_a1=" + yn(server_peer_rate_allow(
        &mut lim, &"1.1.1.1", 1000)));
    println("peer_a2=" + yn(server_peer_rate_allow(
        &mut lim, &"1.1.1.1", 1000)));
    println("peer_b1=" + yn(server_peer_rate_allow(
        &mut lim, &"2.2.2.2", 1500)));
    println("peer_c1=" + yn(server_peer_rate_allow(
        &mut lim, &"3.3.3.3", 2000)));
    println("peer_count=" + to_string(
        server_peer_count(&lim)));
    println("peer_a_evicted=" + yn(
        server_peer_rate_allow(&mut lim, &"1.1.1.1",
            3000)));
    var srv = make_server();
    var lim2 = server_peer_limiter(1, 1, 8);
    let first = server_dispatch_peer_rate_limited(
        &srv, req_with(&"/hello"), &"9.9.9.9",
        &mut lim2, 5000);
    let second = server_dispatch_peer_rate_limited(
        &srv, req_with(&"/hello"), &"9.9.9.9",
        &mut lim2, 5000);
    let other = server_dispatch_peer_rate_limited(
        &srv, req_with(&"/hello"), &"8.8.8.8",
        &mut lim2, 5000);
    println("peer_dispatch=" + to_string(first.status)
        + "," + to_string(second.status) + ","
        + to_string(other.status));
    let payload = "hello hello hello hello hello";
    let comp = server_ws_pmd_compress(&payload);
    println("pmd_shrinks=" + yn(
        comp.len() > 0 && comp.len() < payload.len()));
    match server_ws_pmd_decompress(&comp) {
        Some(back) => {
            println("pmd_roundtrip=" + yn(
                &back == &payload));
        },
        None => { println("pmd_roundtrip=0"); }
    };
    match server_ws_pmd_decompress(&"not deflate!!") {
        Some(_x) => { println("pmd_garbage=1"); },
        None => { println("pmd_garbage=0"); }
    };
    let offers = req_with(&"/ws");
    var offers2 = req_with(&"/ws");
    offers2.headers_raw =
        "Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover\r\n";
    println("ws_offer=" + yn(
        server_ws_offers_deflate(&offers2)));
    println("ws_no_offer=" + yn(
        server_ws_offers_deflate(&offers)));
}
fn print_stats(tag: &String, stats: &ServerStats)
        -> Unit {
    println(tag.slice(0, tag.len()) + "_conn="
        + to_string(stats.connections));
    println(tag.slice(0, tag.len()) + "_req="
        + to_string(stats.requests));
    println(tag.slice(0, tag.len()) + "_err="
        + to_string(stats.errors));
    println(tag.slice(0, tag.len()) + "_bytes_pos="
        + yn(stats.bytes_sent > 0));
}
fn tls_config() -> TlsServerConfig {
    let cert = match read_file(&arg(3)) {
        Ok(text) => text,
        Err(_e) => ""
    };
    let key = match read_file(&arg(4)) {
        Ok(text) => text,
        Err(_e) => ""
    };
    return tls_server_config(&cert, &key, &"");
}
fn stream_h(req: ServerRequest,
            stream: &mut ServerStream) -> Unit {
    server_stream_static_file(stream, &arg(3), &req, 4);
}
fn tls_stream_h(req: ServerRequest,
                stream: &mut ServerTlsStream) -> Unit {
    server_tls_stream_begin(stream, 200, &"text/plain");
    server_tls_stream_write(stream, &"tls-chunk-one-");
    server_tls_stream_write(stream, &"tls-chunk-two");
    server_tls_stream_end(stream);
}
fn h2_stream_h(req: ServerRequest,
               stream: &mut ServerH2Stream) -> Unit {
    if &req.path == &"/hello.txt" {
        server_h2_stream_static_file(stream, &arg(5),
            &req, 4);
        return;
    }
    server_h2_stream_begin(stream, 200, &"text/plain");
    server_h2_stream_write(stream, &"h2-chunk-one-");
    server_h2_stream_write(stream, &"h2-chunk-two");
    server_h2_stream_end(stream);
}
fn ws_h(msg: &String) -> Option<String> {
    return Option::Some(
        "echo:" + msg.slice(0, msg.len())
        + " echo echo echo echo");
}
fn stop_after(stop: Channel<Int>, ms: Int) -> Unit {
    let tx: Channel<Int> = stop;
    spawn(|| -> Int {
        sleep_ms(ms);
        tx.send(1);
        return 1;
    });
}
fn main() -> Int {
    let mode = arg(1);
    if &mode == &"unit" {
        unit();
        return 0;
    }
    let port = parse_port(&arg(2));
    var srv = make_server();
    var options = server_options();
    if &mode == &"deadline" {
        options.read_timeout_ms = 5000;
        let stats = server_serve_deadline_n(
            &srv, port, 1, &options, 400);
        print_stats(&"deadline", &stats);
        return 0;
    }
    if &mode == &"peer" {
        var limiter = server_peer_limiter(1, 0, 16);
        let stats = server_serve_peer_limited_n(
            &srv, port, 2, &options, 0, &mut limiter);
        print_stats(&"peer", &stats);
        println("peer_tracked=" + to_string(
            server_peer_count(&limiter)));
        return 0;
    }
    if &mode == &"conc_stats" {
        let stats = server_serve_concurrent_stats_n(
            &srv, port, 4, &options, 0);
        print_stats(&"conc", &stats);
        return 0;
    }
    if &mode == &"conc_until" {
        let stop: Channel<Int> = channel(1);
        stop_after(stop, 2500);
        let stats = server_serve_concurrent_until(
            &srv, port, &options, 0, stop);
        print_stats(&"cuntil", &stats);
        return 0;
    }
    if &mode == &"static_stream" {
        let stats = server_serve_streaming_n(stream_h,
            port, 1, &options);
        print_stats(&"static", &stats);
        return 0;
    }
    if &mode == &"ws" {
        let handled = server_serve_websocket_deflate_n(
            port, 1, 5000, ws_h);
        println("ws_handled=" + to_string(handled));
        return 0;
    }
    if &mode == &"tls_stats" {
        var config = tls_config();
        let stats = server_serve_tls_stats_n(
            &srv, port, &config, 1, &options, 0);
        print_stats(&"tls", &stats);
        return 0;
    }
    if &mode == &"tls_peer" {
        var config = tls_config();
        var limiter = server_peer_limiter(1, 0, 16);
        let stats = server_serve_tls_peer_limited_n(
            &srv, port, &config, 2, &options, 0,
            &mut limiter);
        print_stats(&"tlspeer", &stats);
        return 0;
    }
    if &mode == &"tls_until" {
        var config = tls_config();
        let stop: Channel<Int> = channel(1);
        stop_after(stop, 2500);
        let stats = server_serve_tls_until(
            &srv, port, &config, &options, 0, stop);
        print_stats(&"tlsuntil", &stats);
        return 0;
    }
    if &mode == &"tls_conc_stats" {
        var config = tls_config();
        let stats = server_serve_tls_concurrent_stats_n(
            &srv, port, &config, 2, &options, 0);
        print_stats(&"tlsconc", &stats);
        return 0;
    }
    if &mode == &"tls_conc_until" {
        var config = tls_config();
        let stop: Channel<Int> = channel(1);
        stop_after(stop, 2500);
        let stats = server_serve_tls_concurrent_until(
            &srv, port, &config, &options, 0, stop);
        print_stats(&"tlsconcuntil", &stats);
        return 0;
    }
    if &mode == &"tls_stream" {
        var config = tls_config();
        let stats = server_serve_streaming_tls_n(
            tls_stream_h, port, &config, 1, &options, 0);
        print_stats(&"tlsstream", &stats);
        return 0;
    }
    if &mode == &"h2_stream" {
        var config = tls_config();
        let stats = server_serve_streaming_h2_n(
            h2_stream_h, port, &config, 1, &options);
        print_stats(&"h2stream", &stats);
        return 0;
    }
    if &mode == &"h2_stats" {
        var config = tls_config();
        let stats = server_serve_tls_stats_n(
            &srv, port, &config, 1, &options, 0);
        print_stats(&"h2stats", &stats);
        return 0;
    }
    println("unknown_mode");
    return 1;
}
'''


def run_mode(exe, args):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.Popen(
        [str(exe), *[str(a) for a in args]],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=env)


def connect_retry(port, timeout=10):
    deadline = time.time() + 10
    while True:
        try:
            return socket.create_connection(
                ("127.0.0.1", port), timeout=timeout)
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.05)


def raw_exchange(port, payload, timeout=10):
    sock = connect_retry(port, timeout)
    sock.sendall(payload)
    data = b""
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    except socket.timeout:
        pass
    sock.close()
    return data


def status_of(data):
    try:
        return int(data.split(b" ", 2)[1])
    except Exception:
        return -1


def tls_exchange(port, payload, alpn="http/1.1"):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols([alpn])
    raw = connect_retry(port)
    with ctx.wrap_socket(
            raw, server_hostname="localhost") as tls:
        tls.sendall(payload)
        data = b""
        tls.settimeout(10)
        try:
            while True:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                data += chunk
        except (socket.timeout, ssl.SSLError):
            pass
        return data


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    exe = build(imp("server.yev") + YEV_SRC, "closure32d")

    proc = run_mode(exe, ["unit"])
    out, _ = proc.communicate(timeout=120)
    kv = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    expect = {
        "date_auto": "1", "date_gmt": "1",
        "date_handler_count": "1", "date_handler_kept": "1",
        "date_chunked": "1",
        "peer_a1": "1", "peer_a2": "0", "peer_b1": "1",
        "peer_c1": "1", "peer_count": "2",
        "peer_a_evicted": "1",
        "peer_dispatch": "200,429,200",
        "pmd_shrinks": "1", "pmd_roundtrip": "1",
        "pmd_garbage": "0",
        "ws_offer": "1", "ws_no_offer": "0",
    }
    for key, want in expect.items():
        check(kv.get(key) == want, f"unit {key}={want}",
              f"got {kv.get(key)!r} out={out[:400]}")

    # Slow-drip deadline: byte every 100ms, per-recv 5s,
    # total deadline 400ms -> 408, counted as error.
    port = free_port()
    proc = run_mode(exe, ["deadline", port])
    sock = connect_retry(port)
    started = time.time()
    sock.sendall(b"GET /hello HTTP/1.1\r\nHost: a\r\n")
    data = b""
    sock.settimeout(5)
    try:
        while time.time() - started < 4:
            sock.sendall(b"X")
            time.sleep(0.1)
            sock.settimeout(0.05)
            try:
                chunk = sock.recv(65536)
                if chunk:
                    data += chunk
                    break
            except socket.timeout:
                pass
    except OSError:
        pass
    if not data:
        sock.settimeout(5)
        try:
            data = sock.recv(65536)
        except OSError:
            pass
    elapsed = time.time() - started
    sock.close()
    check(status_of(data) == 408,
          "live slow-drip 408", data[:200])
    check(elapsed < 3.0, "live slow-drip cut promptly",
          f"{elapsed:.2f}s")
    out, _ = proc.communicate(timeout=60)
    check("deadline_req=1" in out
          and "deadline_err=1" in out,
          "live deadline stats", out)

    # Per-peer limiting in router path: same peer twice.
    port = free_port()
    proc = run_mode(exe, ["peer", port])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200 and b"Date: " in data,
          "live peer first 200 + Date", data[:300])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 429,
          "live peer second 429", data[:300])
    out, _ = proc.communicate(timeout=60)
    check("peer_req=2" in out and "peer_err=1" in out
          and "peer_tracked=1" in out,
          "live peer stats", out)

    # Concurrent stats: 4 requests.
    port = free_port()
    proc = run_mode(exe, ["conc_stats", port])
    for _ in range(4):
        data = raw_exchange(
            port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
        assert status_of(data) == 200, data[:200]
    out, _ = proc.communicate(timeout=60)
    check("conc_req=4" in out and "conc_conn=4" in out
          and "conc_err=0" in out
          and "conc_bytes_pos=1" in out,
          "live concurrent stats", out)

    # Concurrent graceful shutdown.
    port = free_port()
    proc = run_mode(exe, ["conc_until", port])
    for _ in range(2):
        data = raw_exchange(
            port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
        assert status_of(data) == 200, data[:200]
    out, _ = proc.communicate(timeout=60)
    check("cuntil_req=2" in out,
          "live concurrent shutdown stats", out)

    # Streaming static file (chunked pieces of 4).
    www = TMP / "www"
    www.mkdir(exist_ok=True)
    (www / "hello.txt").write_text(
        "static-stream-body-0123456789")
    port = free_port()
    proc = run_mode(exe, ["static_stream", port, www])
    data = raw_exchange(
        port,
        b"GET /hello.txt HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200
          and b"Transfer-Encoding: chunked" in data
          and b"Date: " in data
          and b"static-stream-body-0123456789"
          not in data.split(b"\r\n\r\n", 1)[1]
          and b"stat" in data and b"5678" in data,
          "live static streaming chunked", data[:400])
    out, _ = proc.communicate(timeout=60)
    check("static_req=1" in out and "static_err=0" in out,
          "live static streaming stats", out)

    # WebSocket permessage-deflate live with zlib peer.
    port = free_port()
    proc = run_mode(exe, ["ws", port])
    sock = connect_retry(port)
    key = base64.b64encode(b"0123456789abcdef").decode()
    sock.sendall((
        "GET /ws HTTP/1.1\r\nHost: a\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "Sec-WebSocket-Extensions: permessage-deflate; "
        "client_no_context_takeover\r\n\r\n").encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(65536)
    check(b"101" in head.split(b"\r\n")[0]
          and b"permessage-deflate" in head,
          "live ws deflate negotiated", head[:300])
    message = b"hello hello hello hello hello"
    comp = zlib.compressobj(6, zlib.DEFLATED, -15)
    payload = comp.compress(message) + comp.flush(
        zlib.Z_SYNC_FLUSH)
    assert payload.endswith(b"\x00\x00\xff\xff")
    payload = payload[:-4]
    mask = b"\x01\x02\x03\x04"
    masked = bytes(b ^ mask[i % 4]
                   for i, b in enumerate(payload))
    frame = bytes([0xC1, 0x80 | len(payload)]) + mask \
        + masked
    sock.sendall(frame)
    reply = b""
    sock.settimeout(10)
    while len(reply) < 2:
        reply += sock.recv(65536)
    rsv1 = bool(reply[0] & 0x40)
    length = reply[1] & 0x7F
    while len(reply) < 2 + length:
        reply += sock.recv(65536)
    body = reply[2:2 + length]
    if rsv1:
        decomp = zlib.decompressobj(-15)
        plain = decomp.decompress(
            body + b"\x00\x00\xff\xff")
        plain += decomp.flush()
    else:
        plain = body
    check(rsv1, "live ws reply RSV1", reply[:100])
    check(plain.startswith(b"echo:hello hello"),
          "live ws deflate round-trip", plain[:100])
    sock.close()
    out, _ = proc.communicate(timeout=60)
    check("ws_handled=1" in out, "live ws handled", out)

    # TLS variants with self-signed cert.
    cert_dir = TMP / "tls"
    cert_dir.mkdir(exist_ok=True)
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048",
         "-keyout", "server.key", "-out", "server.crt",
         "-days", "1", "-nodes", "-subj", "/CN=localhost"],
        cwd=cert_dir, capture_output=True, timeout=120,
        check=True)
    crt = cert_dir / "server.crt"
    keyf = cert_dir / "server.key"
    get = b"GET /hello HTTP/1.1\r\nHost: localhost\r\n\r\n"

    port = free_port()
    proc = run_mode(exe, ["tls_stats", port, crt, keyf])
    data = tls_exchange(port, get)
    check(status_of(data) == 200 and b"hello" in data
          and b"Date: " in data,
          "live TLS stats serve + Date", data[:300])
    out, _ = proc.communicate(timeout=60)
    check("tls_req=1" in out and "tls_conn=1" in out
          and "tls_err=0" in out
          and "tls_bytes_pos=1" in out,
          "live TLS stats", out)

    port = free_port()
    proc = run_mode(exe, ["tls_peer", port, crt, keyf])
    data = tls_exchange(port, get)
    check(status_of(data) == 200,
          "live TLS peer first 200", data[:200])
    data = tls_exchange(port, get)
    check(status_of(data) == 429,
          "live TLS peer second 429", data[:200])
    out, _ = proc.communicate(timeout=60)
    check("tlspeer_req=2" in out
          and "tlspeer_err=1" in out,
          "live TLS peer stats", out)

    port = free_port()
    proc = run_mode(exe, ["tls_until", port, crt, keyf])
    data = tls_exchange(port, get)
    check(status_of(data) == 200,
          "live TLS until req", data[:200])
    out, _ = proc.communicate(timeout=60)
    check("tlsuntil_req=1" in out,
          "live TLS graceful shutdown", out)

    port = free_port()
    proc = run_mode(
        exe, ["tls_conc_stats", port, crt, keyf])
    for _ in range(2):
        data = tls_exchange(port, get)
        assert status_of(data) == 200, data[:200]
    out, _ = proc.communicate(timeout=60)
    check("tlsconc_req=2" in out
          and "tlsconc_conn=2" in out
          and "tlsconc_err=0" in out,
          "live TLS concurrent stats", out)

    port = free_port()
    proc = run_mode(
        exe, ["tls_conc_until", port, crt, keyf])
    data = tls_exchange(port, get)
    check(status_of(data) == 200,
          "live TLS concurrent until req", data[:200])
    out, _ = proc.communicate(timeout=60)
    check("tlsconcuntil_req=1" in out,
          "live TLS concurrent shutdown", out)

    port = free_port()
    proc = run_mode(exe, ["tls_stream", port, crt, keyf])
    data = tls_exchange(port, get)
    check(status_of(data) == 200
          and b"Transfer-Encoding: chunked" in data
          and b"tls-chunk-one-" in data
          and b"tls-chunk-two" in data
          and b"Date: " in data,
          "live TLS streaming chunked", data[:400])
    out, _ = proc.communicate(timeout=60)
    check("tlsstream_req=1" in out
          and "tlsstream_err=0" in out,
          "live TLS streaming stats", out)

    # HTTP/2 streaming + h2 stats via curl (independent).
    for mode, path, want_body, tag in [
            ("h2_stream", "/", b"h2-chunk-one-h2-chunk-two",
             "h2stream"),
            ("h2_stream", "/hello.txt",
             b"static-stream-body-0123456789", "h2stream"),
            ("h2_stats", "/hello", b"hello", "h2stats")]:
        port = free_port()
        proc = run_mode(
            exe, [mode, port, crt, keyf, www])
        result = None
        for _attempt in range(20):
            result = subprocess.run(
                ["curl", "-sS", "--http2", "-k", "-i",
                 f"https://127.0.0.1:{port}{path}"],
                capture_output=True, timeout=30)
            if result.returncode == 0 and result.stdout:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        out, _ = proc.communicate(timeout=60)
        check(result is not None
              and b"HTTP/2 200" in result.stdout
              and want_body in result.stdout
              and b"date:" in result.stdout.lower(),
              f"live {mode} {path} via curl",
              (result.stdout[:300] if result else b""))
        check(f"{tag}_req=1" in out
              and f"{tag}_err=0" in out,
              f"live {mode} {path} stats", out)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
