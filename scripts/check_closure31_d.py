#!/usr/bin/env python3
"""Closure batch 31 track D checks: server enumeration audit.

Unit-level (in-YEV) plus live loopback proof for the gaps
closed in std/server.yev: request-line version, header-line
and Host validation; exact Transfer-Encoding token; Expect
417; response framing (no-body statuses, duplicate framing
headers dropped); gzip q-value negotiation, no double
encode; weak/list ETag; multi-range multipart/byteranges;
bind-address/IPv6 serving; sequential timeouts; serving
statistics; graceful shutdown; secret-safe access log;
CORS preflight; token-bucket rate limiting. TLS bind-address
serving is exercised live with an openssl self-signed cert.

Blocked tracks (yev.net UTS #46/DNSSEC, yev.device/media,
self-host) are not attempted. Sequential; scratch under
target/check-tmp.
"""
import os
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure31-d"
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
fn range_h(req: ServerRequest) -> ServerResponse {
    return server_range_response(&req, &"text/plain",
        &"0123456789abcdef");
}
fn dup_h(req: ServerRequest) -> ServerResponse {
    var resp = server_text(200, &"body");
    server_response_header(&mut resp, &"Content-Length",
        &"999");
    server_response_header(&mut resp, &"X-Test", &"1");
    return resp;
}
fn nm_h(req: ServerRequest) -> ServerResponse {
    return server_text(304, &"should-not-send");
}
fn make_server() -> Server {
    var srv = server_new();
    server_get(&mut srv, &"/hello", hello);
    server_get(&mut srv, &"/range", range_h);
    server_get(&mut srv, &"/dup", dup_h);
    server_get(&mut srv, &"/nm", nm_h);
    return srv;
}
fn parse_ok(raw: &String) -> Bool {
    match server_parse_request(raw) {
        Some(_r) => { return true; },
        None => { return false; }
    };
}
fn req_with(headers: &String) -> ServerRequest {
    return ServerRequest {
        method: "GET", path: "/x", query: "token=secret",
        body: "", headers_raw: server_copy_string(headers),
        param_names: [], param_values: []
    };
}
fn yn(b: Bool) -> String {
    if b { return "1"; }
    return "0";
}
fn unit() -> Unit {
    println("good=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost: a\r\n\r\n")));
    println("good10=" + yn(parse_ok(
        &"GET /x HTTP/1.0\r\n\r\n")));
    println("badver=" + yn(parse_ok(
        &"GET /x HTTP/9.9\r\nHost: a\r\n\r\n")));
    println("nover=" + yn(parse_ok(
        &"GET /x\r\nHost: a\r\n\r\n")));
    println("garbagever=" + yn(parse_ok(
        &"GET /x GARBAGE\r\nHost: a\r\n\r\n")));
    println("trailspace=" + yn(parse_ok(
        &"GET /x HTTP/1.1 \r\nHost: a\r\n\r\n")));
    println("nohost=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nX-A: 1\r\n\r\n")));
    println("host_ok_missing=" + yn(
        server_request_host_ok(
            &"GET /x HTTP/1.1\r\nX-A: 1\r\n\r\n")));
    println("host_ok_present=" + yn(
        server_request_host_ok(
            &"GET /x HTTP/1.1\r\nHost: a\r\n\r\n")));
    println("host_ok_http10=" + yn(
        server_request_host_ok(
            &"GET /x HTTP/1.0\r\n\r\n")));
    println("duphost=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n")));
    println("emptyhost=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost:\r\n\r\n")));
    println("obsfold=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost: a\r\n folded\r\n\r\n")));
    println("spacecolon=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost : a\r\n\r\n")));
    println("nocolon=" + yn(parse_ok(
        &"GET /x HTTP/1.1\r\nHost: a\r\nBadLine\r\n\r\n")));
    println("ctrlhdr=" + yn(parse_ok(
        &("GET /x HTTP/1.1\r\nHost: a\r\nX-A: b"
            + byte_string(1) + "\r\n\r\n"))));
    println("tabtarget=" + yn(parse_ok(
        &("GET /\t HTTP/1.1\r\nHost: a\r\n\r\n"))));
    let te1 = req_with(&"Transfer-Encoding: chunked\r\n");
    let te2 = req_with(
        &"Transfer-Encoding: gzip, chunked\r\n");
    let te3 = req_with(&"Transfer-Encoding: chunkedx\r\n");
    let te4 = req_with(&("Transfer-Encoding: chunked\r\n"
        + "Transfer-Encoding: gzip\r\n"));
    println("te_chunked=" + yn(server_te_chunked_only(&te1)));
    println("te_gzip=" + yn(server_te_chunked_only(&te2)));
    println("te_x=" + yn(server_te_chunked_only(&te3)));
    println("te_dup=" + yn(server_te_chunked_only(&te4)));
    println("hdr_all=" + to_string(server_header_all(
        &te4, &"transfer-encoding").len()));
    let gz = |v: &String| -> String {
        return yn(server_accepts_gzip(
            &req_with(&("Accept-Encoding: "
                + v.slice(0, v.len()) + "\r\n"))));
    };
    println("gz_plain=" + gz(&"gzip"));
    println("gz_q0=" + gz(&"gzip;q=0"));
    println("gz_q05=" + gz(&"br, gzip;q=0.5"));
    println("gz_x=" + gz(&"xgzip"));
    println("gz_star=" + gz(&"*"));
    println("gz_star_refused=" + gz(&"gzip;q=0, *;q=1"));
    println("gz_none=" + gz(&"identity"));
    let tag = server_etag(&"abc");
    let inm1 = req_with(&("If-None-Match: \"other\", "
        + tag.slice(0, tag.len()) + "\r\n"));
    let inm2 = req_with(&("If-None-Match: W/"
        + tag.slice(0, tag.len()) + "\r\n"));
    let inm3 = req_with(&"If-None-Match: \"nope\"\r\n");
    println("etag_list=" + yn(server_etag_matches(
        &inm1, &tag)));
    println("etag_weak=" + yn(server_etag_matches(
        &inm2, &tag)));
    println("etag_miss=" + yn(server_etag_matches(
        &inm3, &tag)));
    let mr = req_with(&"Range: bytes=0-1, 4-5, 100-200\r\n");
    let ranges = server_ranges_parse(&mr, 16);
    println("mr_valid=" + yn(ranges.valid));
    println("mr_count=" + to_string(ranges.starts.len()));
    let mresp = server_range_response(&mr, &"text/plain",
        &"0123456789abcdef");
    println("mr_status=" + to_string(mresp.status));
    println("mr_ctype=" + mresp.content_type);
    println("mr_body_has01=" + yn(server_find_substring(
        &mresp.body, &"01", 0) >= 0));
    println("mr_body_has45=" + yn(server_find_substring(
        &mresp.body, &"45", 0) >= 0));
    let mr416 = req_with(&"Range: bytes=100-200, 300-\r\n");
    println("mr_416=" + to_string(server_range_response(
        &mr416, &"text/plain",
        &"0123456789abcdef").status));
    let mrbad = req_with(&"Range: bytes=0-1, junk\r\n");
    println("mr_bad_status=" + to_string(
        server_range_response(&mrbad, &"text/plain",
            &"0123456789abcdef").status));
    var dup = server_text(200, &"body");
    server_response_header(&mut dup, &"Content-Length",
        &"999");
    server_response_header(&mut dup, &"Connection",
        &"keep-alive");
    let wire = server_format_response_conn(&dup, false,
        false);
    println("wire_cl_count=" + to_string(
        count_sub(&wire, &"Content-Length")));
    println("wire_conn_count=" + to_string(
        count_sub(&wire, &"Connection:")));
    let nm = server_format_response_conn(
        &server_text(304, &"should-not-send"), true, false);
    println("wire_304_nobody=" + yn(server_find_substring(
        &nm, &"should-not-send", 0) < 0));
    let nc = server_format_response(
        &server_text(204, &"nope"));
    println("wire_204_nobody=" + yn(server_find_substring(
        &nc, &"nope", 0) < 0));
    println("wire_204_cl0=" + yn(server_find_substring(
        &nc, &"Content-Length: 0", 0) >= 0));
    var big_body = "";
    var bi = 0;
    while bi < 200 {
        big_body = big_body + "x";
        bi = bi + 1;
    }
    let gzreq = req_with(&"Accept-Encoding: gzip\r\n");
    let once = server_gzip_response(&gzreq,
        &server_text(200, &big_body));
    let twice = server_gzip_response(&gzreq, &once);
    println("gz_once_shrinks=" + yn(
        once.body.len() < big_body.len()));
    println("gz_twice_same=" + yn(
        twice.body.len() == once.body.len()));
    let gz304 = server_gzip_response(&gzreq,
        &server_text(304, &big_body));
    println("gz_304_identity=" + yn(
        gz304.body.len() == big_body.len()));
    var pre = req_with(&("Origin: https://a.example\r\n"
        + "Access-Control-Request-Method: POST\r\n"));
    pre.method = "OPTIONS";
    match server_cors_preflight(&pre,
            &"https://a.example", &"GET, POST",
            &"Content-Type", 600) {
        Some(resp) => {
            println("cors_status=" + to_string(resp.status));
            println("cors_headers=" + to_string(
                resp.extra_headers.len()));
        },
        None => { println("cors_status=0"); }
    };
    let notpre = req_with(&"Origin: https://a.example\r\n");
    match server_cors_preflight(&notpre,
            &"https://a.example", &"GET", &"", 0 - 1) {
        Some(_r) => { println("cors_notpre=1"); },
        None => { println("cors_notpre=0"); }
    };
    var limiter = server_rate_limiter(2, 10);
    println("rate1=" + yn(server_rate_allow(
        &mut limiter, 1000)));
    println("rate2=" + yn(server_rate_allow(
        &mut limiter, 1000)));
    println("rate3=" + yn(server_rate_allow(
        &mut limiter, 1000)));
    println("rate_refill=" + yn(server_rate_allow(
        &mut limiter, 1100)));
    var srv = make_server();
    var lim2 = server_rate_limiter(1, 1);
    let first = server_dispatch_rate_limited(&srv,
        req_with(&"Host: a\r\n"), &mut lim2, 5000);
    var hello_req = req_with(&"Host: a\r\n");
    hello_req.path = "/hello";
    var lim3 = server_rate_limiter(1, 1);
    let ok_first = server_dispatch_rate_limited(&srv,
        hello_req, &mut lim3, 5000);
    var hello_req2 = req_with(&"Host: a\r\n");
    hello_req2.path = "/hello";
    let limited = server_dispatch_rate_limited(&srv,
        hello_req2, &mut lim3, 5000);
    println("rate_dispatch_ok=" + to_string(
        ok_first.status));
    println("rate_dispatch_429=" + to_string(
        limited.status));
    println("http_date=" + server_http_date(784111777000));
    println("http_date_epoch=" + server_http_date(0));
    println("access_log=" + server_access_log_line(
        &req_with(&"Host: a\r\n"), 200, 123));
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
fn stream_h(req: ServerRequest,
            stream: &mut ServerStream) -> Unit {
    server_stream_begin(stream, 200, &"text/plain");
    server_stream_write(stream, &"chunk-one-");
    server_stream_write(stream, &"chunk-two");
    server_stream_end(stream);
}
fn main() -> Int {
    let mode = arg(1);
    if &mode == &"unit" {
        unit();
        return 0;
    }
    let port = parse_port(&arg(2));
    var srv = make_server();
    if &mode == &"stats" {
        let stats = server_serve_stats_n(&srv, port, 3,
            &server_options());
        println("stats_conn=" + to_string(
            stats.connections));
        println("stats_req=" + to_string(stats.requests));
        println("stats_err=" + to_string(stats.errors));
        println("stats_bytes_pos=" + yn(
            stats.bytes_sent > 0));
        return 0;
    }
    if &mode == &"addr" {
        println("addr_ok=" + yn(server_serve_addr_n(
            &srv, &"127.0.0.1", port, 1)));
        return 0;
    }
    if &mode == &"serve6" {
        println("serve6_ok=" + yn(server_serve6_n(
            &srv, port, 1)));
        return 0;
    }
    if &mode == &"opts" {
        var options = server_options();
        options.read_timeout_ms = 300;
        println("opts_ok=" + yn(server_serve_opts_n(
            &srv, port, 1, &options)));
        return 0;
    }
    if &mode == &"until" {
        let stop: Channel<Int> = channel(1);
        let stop_tx: Channel<Int> = stop;
        spawn(|| -> Int {
            sleep_ms(2500);
            stop_tx.send(1);
            return 1;
        });
        let stats = server_serve_until(&srv, port,
            &server_options(), stop);
        println("until_req=" + to_string(stats.requests));
        return 0;
    }
    if &mode == &"tlsaddr" {
        let cert = match read_file(&arg(3)) {
            Ok(text) => text,
            Err(_e) => ""
        };
        let key = match read_file(&arg(4)) {
            Ok(text) => text,
            Err(_e) => ""
        };
        var config = tls_server_config(&cert, &key, &"");
        println("tlsaddr_ok=" + yn(server_serve_tls_addr_n(
            &srv, &"127.0.0.1", port, &config, 1)));
        return 0;
    }
    if &mode == &"stream" {
        let stats = server_serve_streaming_n(stream_h,
            port, 1, &server_options());
        println("stream_req=" + to_string(stats.requests));
        println("stream_err=" + to_string(stats.errors));
        return 0;
    }
    println("unknown_mode");
    return 1;
}
'''


def run_mode(exe, args, timeout=60):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.Popen(
        [str(exe), *[str(a) for a in args]],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, env=env)


def raw_exchange(port, payload, timeout=10, host="127.0.0.1",
                 family=socket.AF_INET):
    deadline = time.time() + 10
    while True:
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect((host, port))
            break
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.05)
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


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    exe = build(imp("server.yev") + YEV_SRC, "closure31d")

    proc = run_mode(exe, ["unit"])
    out, _ = proc.communicate(timeout=120)
    kv = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    expect = {
        "good": "1", "good10": "1", "badver": "0",
        "nover": "0", "garbagever": "0", "trailspace": "0",
        "nohost": "1", "host_ok_missing": "0",
        "host_ok_present": "1", "host_ok_http10": "1", "duphost": "0", "emptyhost": "0",
        "obsfold": "0", "spacecolon": "0", "nocolon": "0",
        "ctrlhdr": "0", "tabtarget": "0",
        "te_chunked": "1", "te_gzip": "0", "te_x": "0",
        "te_dup": "0", "hdr_all": "2",
        "gz_plain": "1", "gz_q0": "0", "gz_q05": "1",
        "gz_x": "0", "gz_star": "1",
        "gz_star_refused": "0", "gz_none": "0",
        "etag_list": "1", "etag_weak": "1",
        "etag_miss": "0",
        "mr_valid": "1", "mr_count": "2",
        "mr_status": "206", "mr_body_has01": "1",
        "mr_body_has45": "1", "mr_416": "416",
        "mr_bad_status": "200",
        "wire_cl_count": "1", "wire_conn_count": "1",
        "wire_304_nobody": "1", "wire_204_nobody": "1",
        "wire_204_cl0": "1",
        "gz_once_shrinks": "1", "gz_twice_same": "1",
        "gz_304_identity": "1",
        "cors_status": "204", "cors_headers": "5",
        "cors_notpre": "0",
        "rate1": "1", "rate2": "1", "rate3": "0",
        "rate_refill": "1",
        "rate_dispatch_ok": "200",
        "rate_dispatch_429": "429",
        "access_log": "GET /x 200 123",
        "http_date": "Sun, 06 Nov 1994 08:49:37 GMT",
        "http_date_epoch": "Thu, 01 Jan 1970 00:00:00 GMT",
    }
    for key, want in expect.items():
        check(kv.get(key) == want, f"unit {key}={want}",
              f"got {kv.get(key)!r} out={out[:400]}")
    check(kv.get("mr_ctype", "").startswith(
        "multipart/byteranges; boundary="),
        "unit mr content-type", kv.get("mr_ctype", ""))

    # Live: stats server, 3 requests incl. protocol errors.
    port = free_port()
    proc = run_mode(exe, ["stats", port])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200 and b"hello" in data,
          "live hello 200", data[:120])
    data = raw_exchange(
        port, b"GET /hello HTTP/9.9\r\nHost: a\r\n\r\n")
    check(status_of(data) == 400,
          "live bad version 400", data[:120])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nX-A: 1\r\n\r\n")
    check(status_of(data) == 400,
          "live missing Host 400", data[:120])
    out, _ = proc.communicate(timeout=60)
    check("stats_req=3" in out, "live stats requests=3", out)
    check("stats_err=2" in out, "live stats errors=2", out)
    check("stats_conn=3" in out,
          "live stats connections=3", out)
    check("stats_bytes_pos=1" in out,
          "live stats bytes>0", out)

    # Live: addr-bound server + protocol refusals need 1 req
    # each, so use stats-style single-request modes via addr
    # for the happy path and opts for the silent client.
    port = free_port()
    proc = run_mode(exe, ["addr", port])
    data = raw_exchange(
        port, b"GET /range HTTP/1.1\r\nHost: a\r\n"
              b"Range: bytes=0-1, 4-5\r\n\r\n")
    check(status_of(data) == 206
          and b"multipart/byteranges" in data
          and b"Content-Range: bytes 0-1/16" in data
          and b"Content-Range: bytes 4-5/16" in data,
          "live multi-range 206 multipart", data[:300])
    out, _ = proc.communicate(timeout=60)
    check("addr_ok=1" in out, "live addr serve ok", out)

    # Expect / TE refusals + dup framing + 304 keep-alive:
    # one stats server serving 5 requests.
    port = free_port()
    proc = run_mode(exe, ["stats", port])
    # stats mode serves exactly 3; use it for 3 refusals.
    data = raw_exchange(
        port, b"POST /hello HTTP/1.1\r\nHost: a\r\n"
              b"Expect: magic\r\nContent-Length: 0\r\n\r\n")
    check(status_of(data) == 417,
          "live Expect unknown 417", data[:120])
    data = raw_exchange(
        port, b"POST /hello HTTP/1.1\r\nHost: a\r\n"
              b"Transfer-Encoding: gzip, chunked\r\n\r\n"
              b"0\r\n\r\n")
    check(status_of(data) == 501,
          "live TE gzip,chunked 501", data[:120])
    data = raw_exchange(
        port, b"GET /dup HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200
          and data.count(b"Content-Length") == 1
          and b"Content-Length: 4" in data
          and b"X-Test: 1" in data,
          "live duplicate CL dropped", data[:300])
    out, _ = proc.communicate(timeout=60)
    check("stats_req=3" in out,
          "live refusal stats requests=3", out)

    # 304 with handler body: keep-alive second request must
    # parse cleanly (no stray body bytes).
    port = free_port()
    proc = run_mode(exe, ["stats", port])
    sock = socket.create_connection(("127.0.0.1", port),
                                    timeout=10)
    sock.sendall(b"GET /nm HTTP/1.1\r\nHost: a\r\n"
                 b"Connection: keep-alive\r\n\r\n")
    first = b""
    while b"\r\n\r\n" not in first:
        first += sock.recv(65536)
    check(status_of(first) == 304
          and b"should-not-send" not in first,
          "live 304 no body", first[:200])
    sock.sendall(b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    rest = b""
    sock.settimeout(10)
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            rest += chunk
    except socket.timeout:
        pass
    sock.close()
    check(status_of(rest) == 200 and b"hello" in rest,
          "live keep-alive after 304", rest[:200])
    # third request to finish stats server
    raw_exchange(port, b"GET /hello HTTP/1.1\r\n"
                       b"Host: a\r\n\r\n")
    out, _ = proc.communicate(timeout=60)
    check("stats_req=3" in out,
          "live 304 stats requests=3", out)

    # Sequential timeout: silent client dropped, then the
    # one counted request is served to a real client.
    port = free_port()
    proc = run_mode(exe, ["opts", port])
    deadline = time.time() + 10
    silent = None
    while silent is None:
        try:
            silent = socket.create_connection(
                ("127.0.0.1", port), timeout=10)
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.05)
    time.sleep(0.8)  # past the 300ms read timeout
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200,
          "live opts silent client timed out", data[:120])
    silent.close()
    out, _ = proc.communicate(timeout=60)
    check("opts_ok=1" in out, "live opts serve ok", out)

    # Graceful shutdown: serve 2, stop signal ends it.
    port = free_port()
    proc = run_mode(exe, ["until", port])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200, "live until req1",
          data[:120])
    data = raw_exchange(
        port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200, "live until req2",
          data[:120])
    out, _ = proc.communicate(timeout=60)
    check("until_req=2" in out,
          "live graceful shutdown stats", out)

    # IPv6 when the host supports it.
    try:
        probe = socket.socket(socket.AF_INET6)
        probe.bind(("::1", 0))
        probe.close()
        have6 = True
    except OSError:
        have6 = False
    if have6:
        port = free_port()
        proc = run_mode(exe, ["serve6", port])
        data = raw_exchange(
            port, b"GET /hello HTTP/1.1\r\nHost: a\r\n\r\n",
            host="::1", family=socket.AF_INET6)
        check(status_of(data) == 200 and b"hello" in data,
              "live IPv6 serve", data[:120])
        out, _ = proc.communicate(timeout=60)
        check("serve6_ok=1" in out, "live IPv6 ok", out)
    else:
        print("[skip] IPv6 unavailable on this host")

    # Streaming response: chunked pieces reassemble.
    port = free_port()
    proc = run_mode(exe, ["stream", port])
    data = raw_exchange(
        port, b"GET /anything HTTP/1.1\r\nHost: a\r\n\r\n")
    check(status_of(data) == 200
          and b"Transfer-Encoding: chunked" in data
          and b"chunk-one-" in data
          and b"chunk-two" in data
          and data.rstrip().endswith(b"0"),
          "live streaming chunked", data[:300])
    out, _ = proc.communicate(timeout=60)
    check("stream_req=1" in out and "stream_err=0" in out,
          "live streaming stats", out)

    # TLS bind-address live (self-signed; client does not
    # verify -- server-side serving is what is under test).
    cert_dir = TMP / "tls"
    cert_dir.mkdir(exist_ok=True)
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048",
         "-keyout", "server.key", "-out", "server.crt",
         "-days", "1", "-nodes", "-subj", "/CN=localhost"],
        cwd=cert_dir, capture_output=True, timeout=120,
        check=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["http/1.1"])
    data = b""
    out = ""
    for _attempt in range(3):
        port = free_port()
        proc = run_mode(exe, ["tlsaddr", port,
                              cert_dir / "server.crt",
                              cert_dir / "server.key"])
        deadline = time.time() + 15
        data = b""
        while True:
            try:
                with socket.create_connection(
                        ("127.0.0.1", port),
                        timeout=10) as raw:
                    with ctx.wrap_socket(
                            raw,
                            server_hostname="localhost") as tls:
                        tls.sendall(
                            b"GET /hello HTTP/1.1\r\n"
                            b"Host: localhost\r\n\r\n")
                        while True:
                            chunk = tls.recv(65536)
                            if not chunk:
                                break
                            data += chunk
                break
            except OSError:
                if proc.poll() is not None:
                    break
                if time.time() > deadline:
                    break
                time.sleep(0.1)
        out, _ = proc.communicate(timeout=60)
        if status_of(data) == 200:
            break
    check(status_of(data) == 200 and b"hello" in data,
          "live TLS addr serve", data[:200])
    check("tlsaddr_ok=1" in out, "live TLS addr ok", out)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
