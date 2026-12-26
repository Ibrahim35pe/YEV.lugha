#!/usr/bin/env python3
"""Closure batch 12 track D checks: stages 5-7 remainders.

- HTTP/2 extended CONNECT stream-callback handler
  (on_data consumes chunks, transforms, closes) beside
  the batch-11 echo/greeting decision API, and a
  background reader thread (events delivered without the
  caller pumping; sends through the shared connection;
  PING ACK and tunnel DATA arrive while the caller only
  waits; server-side background reader too).
- TLS AIA caIssuers fetch over https (verified against
  the caller's roots, nested handshake does not recurse,
  wrong-CA https endpoint refused, no-roots https
  refused) completing a leaf-only chain from a Python
  ssl peer; OCSP request building (SHA-256 + nonce,
  multi-cert, bad inputs) proven against the OpenSSL
  OCSP responder, and live OCSP fetch over http/https
  validated like a staple (good and revoked).
- Contracts on actor handlers (ask/tell, old(self.x),
  generic actor, violation panics naming Actor::handler,
  no message generated for the contract inner) and on
  lazy generator fn (requires in the caller before
  spawn, ensures per yielded element incl. yield-from,
  old(...) snapshots, --contracts=off, fmt round-trip).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
"""
import datetime
import http.server
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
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


def run(cmd, env=None, timeout=300, stdin=None):
    full = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_OFFLINE",
                "YEV_REQUIRE_SIGNATURE"):
        full.pop(var, None)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=full, input=stdin)


def build(source, tmp, name, extra=None):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = run([str(YEVC), "build", str(src), "-o", str(exe)]
                 + (extra or []))
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- contracts
def contracts_section(tmp):
    good = build("""
actor Counter {
    n: Int,
    fn add(self: &mut Self, by: Int) -> Int
        requires by > 0
        ensures result == old(self.n) + by
    {
        self.n = self.n + by;
        return self.n;
    }
    fn reset(self: &mut Self) -> Unit
        requires self.n >= 0
        ensures self.n == 0
    {
        self.n = 0;
    }
    fn get(self: &Self) -> Int
        ensures result == self.n
    {
        return self.n;
    }
}
actor Store<T> {
    value: T,
    fn put(self: &mut Self, v: T) -> Int
        ensures result == 1
    {
        self.value = v;
        return 1;
    }
}
lazy generator fn squares(n: Int) -> Int
    requires n >= 0
    ensures result >= 0
    ensures result <= old(n) * old(n)
{
    var i = 0;
    while i < n {
        yield i * i;
        i = i + 1;
    }
}
lazy generator fn squares_plus(n: Int) -> Int
    requires n >= 0
    ensures result >= 0
{
    yield from squares(n);
    yield 100;
}
class Seq {
    base: Int,
    lazy generator fn from_base(self: Self, count: Int) -> Int
        requires count >= 0
        ensures result >= old(self.base)
    {
        var i = 0;
        while i < count {
            yield self.base + i;
            i = i + 1;
        }
    }
}
fn main() -> Int {
    let (counter, task) = Counter::spawn(8, 10);
    println(counter.add(5));
    println(counter.get());
    counter.reset();
    println(counter.get());
    counter.stop();
    println(task.join().n);
    let (store, store_task) = Store::spawn(8, 0);
    println(store.put(7));
    store.stop();
    println(store_task.join().value);
    var total = 0;
    for v in squares(4) { total = total + v; }
    println(total);
    total = 0;
    for v in squares_plus(3) { total = total + v; }
    println(total);
    let seq = Seq { base: 40 };
    total = 0;
    for v in seq.from_base(3) { total = total + v; }
    println(total);
    return 0;
}
""", tmp, "contracts_good")
    result = run([str(good)], timeout=60)
    check(result.returncode == 0
          and result.stdout.split() == ["15", "15", "0", "0",
                                        "1", "7", "14",
                                        "105", "123"],
          "actor ask/tell + generic actor + lazy (free, "
          "yield-from, method) contracts hold",
          result.stdout + result.stderr)

    # The contract inner is not a message: no handle method
    # for it, and the generated try_/timeout variants still
    # route through the checking wrapper.
    inner = tmp / "contracts_inner.yev"
    inner.write_text("""
actor C {
    n: Int,
    fn add(self: &mut Self, by: Int) -> Int
        requires by > 0
    {
        self.n = self.n + by;
        return self.n;
    }
}
fn main() -> Int {
    let (c, t) = C::spawn(8, 0);
    println(c.add(1));
    return 0;
}
""")
    result = run([str(YEVC), "check", str(inner)], timeout=60)
    check(result.returncode == 0,
          "actor contract handler type-checks", result.stderr)
    fmt = run([str(YEVC), "fmt", str(inner)], timeout=60)
    check("requires by > 0" in fmt.stdout
          and "$contract$" not in fmt.stdout,
          "fmt keeps actor contract, hides inner", fmt.stdout)
    fmt2_src = tmp / "contracts_fmt.yev"
    fmt2_src.write_text(fmt.stdout)
    fmt2 = run([str(YEVC), "fmt", str(fmt2_src)], timeout=60)
    check(fmt2.stdout == fmt.stdout,
          "fmt actor contract idempotent")

    bad_actor = build("""
actor C {
    n: Int,
    fn add(self: &mut Self, by: Int) -> Int
        requires by > 0
        ensures result > self.n
    {
        self.n = self.n + by;
        return self.n;
    }
}
fn main() -> Int {
    let (c, t) = C::spawn(8, 0);
    println(c.add(0 - 1));
    return 0;
}
""", tmp, "contracts_bad_actor")
    result = run([str(bad_actor)], timeout=60)
    check(result.returncode == 101
          and "precondition #1 of `C::add`" in result.stderr,
          "actor requires violation panics naming handler",
          result.stdout + result.stderr)

    bad_ensures = build("""
actor C {
    n: Int,
    fn add(self: &mut Self, by: Int) -> Int
        ensures result == old(self.n) + by + 1
    {
        self.n = self.n + by;
        return self.n;
    }
}
fn main() -> Int {
    let (c, t) = C::spawn(8, 0);
    println(c.add(1));
    return 0;
}
""", tmp, "contracts_bad_ensures")
    result = run([str(bad_ensures)], timeout=60)
    check(result.returncode == 101
          and "postcondition #1 of `C::add`" in result.stderr,
          "actor ensures violation panics", result.stderr)

    lazy_requires = build("""
lazy generator fn gen(n: Int) -> Int
    requires n > 0
{
    println("producer ran");
    yield n;
}
fn main() -> Int {
    println("before");
    let g = gen(0);
    println("after");
    return 0;
}
""", tmp, "contracts_lazy_requires")
    result = run([str(lazy_requires)], timeout=60)
    check(result.returncode == 101
          and "before" in result.stdout
          and "after" not in result.stdout
          and "producer ran" not in result.stdout
          and "precondition #1 of `gen`" in result.stderr,
          "lazy requires checked in caller before spawn",
          result.stdout + result.stderr)

    lazy_ensures = build("""
lazy generator fn gen(n: Int) -> Int
    ensures result < 3
{
    yield 1;
    sleep_ms(500);
    yield 5;
    yield 2;
}
fn main() -> Int {
    var g = gen(0);
    match g.next() {
        Some(v) => println(v),
        None => println("none"),
    };
    match g.next() {
        Some(v) => println(v),
        None => println("none"),
    };
    println("done");
    return 0;
}
""", tmp, "contracts_lazy_ensures")
    result = run([str(lazy_ensures)], timeout=60)
    check(result.returncode == 101
          and result.stdout.split() == ["1"]
          and "postcondition #1 of `gen`" in result.stderr,
          "lazy ensures checked per element, bad element "
          "never delivered", result.stdout + result.stderr)

    off = build("""
actor C {
    n: Int,
    fn add(self: &mut Self, by: Int) -> Int
        requires by > 0
    {
        self.n = self.n + by;
        return self.n;
    }
}
lazy generator fn gen(n: Int) -> Int
    requires n > 0
    ensures result > 100
{
    yield n;
}
fn main() -> Int {
    let (c, t) = C::spawn(8, 0);
    println(c.add(0 - 5));
    c.stop();
    println(t.join().n);
    for v in gen(0 - 1) { println(v); }
    return 0;
}
""", tmp, "contracts_off", extra=["--contracts=off"])
    result = run([str(off)], timeout=60)
    check(result.returncode == 0
          and result.stdout.split() == ["-5", "-5", "-1"],
          "--contracts=off disables actor/lazy clauses",
          result.stdout + result.stderr)


# ---------------------------------------------------------------- HTTP/2
H2_COMMON = """
fn parse_port(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
"""


def http2_section(tmp):
    server = build(imp(tmp, "http2.yev") + H2_COMMON + """
fn handler(req: Http2Request) -> Http2ServerResponse {
    return http2_text_response(200, &"hello-http2");
}
fn upper(data: &String) -> String {
    var out = "";
    var i = 0;
    while i < data.len() {
        var b = data.byte_at(i);
        if b >= 97 && b <= 122 { b = b - 32; }
        out = out + byte_string(b);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    config.enable_connect_protocol = true;
    let counter = atomic_int_new(0);
    let tunnel_handler = |req: Http2Request|
            -> Http2TunnelDecision {
        if &req.protocol != &"websocket" {
            return http2_tunnel_reject(403);
        }
        let on_data = |treq: Http2Request, data: String,
                end_stream: Bool| -> Http2TunnelReply {
            if &data == &"quit" {
                return http2_tunnel_reply_close(&"BYE");
            }
            if end_stream {
                return http2_tunnel_reply(&"EOF");
            }
            let n = atomic_int_fetch_add(counter, 1) + 1;
            return http2_tunnel_reply(
                &(upper(&data) + to_string(n)));
        };
        return http2_tunnel_accept(&"welcome", on_data);
    };
    var failure = "";
    if arg_count() > 3 {
        let cert = match read_file(&arg(2)) {
            Ok(c) => c, Err(e) => ""
        };
        let key = match read_file(&arg(3)) {
            Ok(c) => c, Err(e) => ""
        };
        failure = http2_serve_once_tls_with_tunnel(
            parse_port(&arg(1)), &cert, &key, config,
            handler, tunnel_handler);
    } else {
        failure = http2_serve_once_with_tunnel(
            parse_port(&arg(1)), config, handler,
            tunnel_handler);
    }
    println("serve [" + failure + "]");
    return 0;
}
""", tmp, "h2tunnel_server")
    client = build(imp(tmp, "http2.yev") + H2_COMMON + """
fn collect(bg: &Http2Background, want: &String)
        -> String {
    var seen = "";
    var steps = 0;
    while steps < 60 {
        let event = http2_background_next(bg);
        if event.kind == HTTP2_EVENT_HEADERS {
            seen = seen + "status="
                + http2_headers_get(&event.headers,
                    &":status") + ";";
        } else if event.kind == HTTP2_EVENT_DATA {
            seen = seen + "data=" + event.data + ";";
            if &event.data == want {
                return seen.slice(0, seen.len());
            }
        } else if event.kind == HTTP2_EVENT_PING_ACK {
            seen = seen + "pingack;";
            if &want == &"pingack" {
                return seen.slice(0, seen.len());
            }
        } else if event.kind == HTTP2_EVENT_ERROR
                || event.kind == HTTP2_EVENT_CLOSED {
            seen = seen + "closed=" + event.error + ";";
            return seen.slice(0, seen.len());
        }
        steps = steps + 1;
    }
    return seen.slice(0, seen.len()) + "timeout;";
}
fn session(conn: Http2Conn) -> Int {
    var bg = http2_background_start(conn, 20, 64);
    if &arg(2) == &"idle" {
        println(collect(&bg, &"never"));
        println("closed=" + to_string(
            http2_background_is_closed(&bg)));
        return 0;
    }
    var extra: List<Http2Header> = [];
    let opened = http2_background_open_extended_connect(
        &bg, &arg(2), &"http", &"/ws", &"127.0.0.1",
        &extra);
    if !opened.ok {
        println("open-err " + opened.error);
        return 2;
    }
    println(collect(&bg, &"welcome"));
    if &arg(2) != &"websocket" {
        return 0;
    }
    println("send1=" + http2_background_send_data(
        &bg, opened.stream_id, &"abc", false));
    println(collect(&bg, &"ABC1"));
    println("send2=" + http2_background_send_data(
        &bg, opened.stream_id, &"de", false));
    println(collect(&bg, &"DE2"));
    // PING ACK must arrive via the reader while the caller
    // only waits on the event channel.
    println("ping=" + http2_background_send_ping(
        &bg, &"12345678"));
    println(collect(&bg, &"pingack"));
    // Ordinary request multiplexed on the same connection.
    var headers: List<Http2Header> = [];
    headers.push(http2_header(&":method", &"GET"));
    headers.push(http2_header(&":scheme", &"http"));
    headers.push(http2_header(&":path", &"/hello"));
    headers.push(http2_header(&":authority",
        &"127.0.0.1"));
    let req = http2_background_open_stream(&bg, &headers,
        true);
    println("req-ok=" + to_string(req.ok));
    println(collect(&bg, &"hello-http2"));
    // Callback close: server ends our side after BYE.
    println("send3=" + http2_background_send_data(
        &bg, opened.stream_id, &"quit", false));
    println(collect(&bg, &"BYE"));
    sleep_ms(200);
    // Server END_STREAM half-closes its side only: the
    // stream is half-closed-remote and a late client DATA
    // is still legal (the server drains it).
    println("state-after-bye=" + to_string(
        http2_background_stream_state(&bg,
            opened.stream_id)));
    let after = http2_background_send_data(
        &bg, opened.stream_id, &"late", true);
    println("after-close-send=[" + after + "]");
    let frames = http2_background_close(bg);
    println("frames-positive=" + to_string(frames > 0));
    return 0;
}
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    if &arg(2) == &"idle" {
        config.timeout_ms = 400;
    }
    if arg_count() > 3 {
        let ca = match read_file(&arg(3)) {
            Ok(c) => c, Err(e) => ""
        };
        var conn = match http2_client_connect_tls(
                &"127.0.0.1", parse_port(&arg(1)),
                &"localhost", &ca, config) {
            Ok(c) => c,
            Err(e) => {
                println("tls-connect-err " + e);
                return 1;
            }
        };
        return session(conn);
    }
    var conn = match http2_client_connect(
            &"127.0.0.1", parse_port(&arg(1)), config) {
        Ok(c) => c,
        Err(e) => { println("connect-err " + e); return 1; }
    };
    return session(conn);
}
""", tmp, "h2bg_client")

    def trial(protocol, server_args=(), client_args=()):
        port = free_port()
        proc = subprocess.Popen(
            [str(server), str(port)] + list(server_args),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        time.sleep(0.7)
        try:
            result = run([str(client), str(port), protocol]
                         + list(client_args), timeout=60)
        finally:
            try:
                out, _ = proc.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
        return result, out

    result, out = trial("websocket")
    check(result.returncode == 0
          and "status=200;data=welcome;" in result.stdout
          and "data=ABC1;" in result.stdout
          and "data=DE2;" in result.stdout,
          "tunnel callback transforms chunks with state, "
          "background reader delivers",
          result.stdout + result.stderr + out)
    check("pingack;" in result.stdout
          and "data=hello-http2;" in result.stdout,
          "background reader: PING ACK + multiplexed "
          "request without caller pumping",
          result.stdout + result.stderr)
    check("data=BYE;" in result.stdout
          and "state-after-bye=3" in result.stdout
          and "after-close-send=[]" in result.stdout
          and "frames-positive=true" in result.stdout
          and "serve []" in out,
          "tunnel callback close ends stream; background "
          "close joins reader",
          result.stdout + result.stderr + out)

    result, out = trial("mqtt")
    check("status=403;" in result.stdout,
          "tunnel callback handler rejects by protocol",
          result.stdout + result.stderr + out)

    # Idle timeout: reader fails the connection itself and
    # delivers the ERROR event.
    result, out = trial("idle")
    check("closed=" in result.stdout
          and "timed out" in result.stdout,
          "background reader enforces idle timeout",
          result.stdout + result.stderr + out)

    # Tunnel + background reader over TLS (poll timeouts
    # must not kill the TLS record layer).
    tls_ca, tls_ca_key = make_ca(tmp, "h2ca", "h2ca")
    tls_leaf, tls_leaf_key = make_leaf(
        tmp, "h2leaf", tls_ca, tls_ca_key, "localhost",
        ["subjectAltName=DNS:localhost,IP:127.0.0.1"])
    tls_chain = tmp / "h2chain.pem"
    tls_chain.write_text(tls_leaf.read_text()
                         + tls_ca.read_text())
    result, out = trial(
        "websocket",
        server_args=(str(tls_chain), str(tls_leaf_key)),
        client_args=(str(tls_ca),))
    check(result.returncode == 0
          and "data=ABC1;" in result.stdout
          and "data=BYE;" in result.stdout
          and "serve []" in out,
          "tunnel callback + background reader over TLS",
          result.stdout + result.stderr + out)

    # Server-side background reader: accept, hand the conn
    # to the reader, answer from events.
    bg_server = build(imp(tmp, "http2.yev") + H2_COMMON + """
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    var conn = match http2_server_listen_accept(
            parse_port(&arg(1)), config) {
        Ok(c) => c,
        Err(e) => { println("accept-err " + e); return 1; }
    };
    var bg = http2_background_start(conn, 20, 64);
    var steps = 0;
    var done = false;
    while steps < 60 && !done {
        let event = http2_background_next(&bg);
        if event.kind == HTTP2_EVENT_HEADERS
                && event.end_stream {
            var head: List<Http2Header> = [];
            head.push(http2_header(&":status", &"200"));
            println("head=" + http2_background_send_headers(
                &bg, event.stream_id, &head, false));
            println("body=" + http2_background_send_data(
                &bg, event.stream_id, &"bg-server", true));
            done = true;
        } else if event.kind == HTTP2_EVENT_CLOSED
                || event.kind == HTTP2_EVENT_ERROR {
            done = true;
        }
        steps = steps + 1;
    }
    sleep_ms(300);
    let frames = http2_background_close(bg);
    println("frames-positive=" + to_string(frames > 0));
    return 0;
}
""", tmp, "h2bg_server")
    fg_client = build(imp(tmp, "http2.yev") + H2_COMMON + """
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    var conn = match http2_client_connect(&"127.0.0.1",
            parse_port(&arg(1)), config) {
        Ok(c) => c,
        Err(e) => { println("connect-err " + e); return 1; }
    };
    match http2_client_get(&mut conn, &"/x",
            &"127.0.0.1") {
        Ok(response) => {
            println("status=" + to_string(response.status)
                + " body=" + response.body);
        },
        Err(e) => println("get-err " + e),
    };
    http2_conn_close(&mut conn);
    return 0;
}
""", tmp, "h2fg_client")
    port = free_port()
    proc = subprocess.Popen(
        [str(bg_server), str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    time.sleep(0.7)
    try:
        result = run([str(fg_client), str(port)], timeout=60)
    finally:
        try:
            out, _ = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
    check("status=200 body=bg-server" in result.stdout
          and "frames-positive=true" in out,
          "server-side background reader answers request",
          result.stdout + result.stderr + out)


# ---------------------------------------------------------------- TLS / OCSP
def openssl(*args, inp=None):
    result = subprocess.run(["openssl"] + list(args),
                            capture_output=True, text=True,
                            input=inp, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(
            f"openssl {args} failed:\n{result.stdout}"
            f"{result.stderr}")
    return result


def make_ca(tmp, name, cn):
    key = tmp / f"{name}.key"
    cert = tmp / f"{name}.pem"
    openssl("req", "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-keyout", str(key), "-out", str(cert),
            "-days", "3", "-nodes", "-subj", f"/CN={cn}",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign")
    return cert, key


def make_leaf(tmp, name, ca, ca_key, cn, ext_lines,
              serial=None):
    key = tmp / f"{name}.key"
    csr = tmp / f"{name}.csr"
    cert = tmp / f"{name}.pem"
    openssl("req", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-keyout", str(key), "-out", str(csr),
            "-nodes", "-subj", f"/CN={cn}")
    args = ["x509", "-req", "-in", str(csr), "-CA", str(ca),
            "-CAkey", str(ca_key), "-out", str(cert),
            "-days", "2", "-sha256"]
    if serial is not None:
        args += ["-set_serial", str(serial)]
    else:
        args += ["-CAcreateserial"]
    if ext_lines:
        args += ["-extfile", "/dev/stdin"]
    openssl(*args, inp="\n".join(ext_lines) + "\n"
            if ext_lines else None)
    return cert, key


def cert_serial_hex(cert):
    out = openssl("x509", "-in", str(cert), "-noout",
                  "-serial").stdout.strip()
    return out.split("=", 1)[1]


def cert_expiry_index(cert):
    out = openssl("x509", "-in", str(cert), "-noout",
                  "-enddate").stdout.strip().split("=", 1)[1]
    when = datetime.datetime.strptime(
        out, "%b %d %H:%M:%S %Y %Z")
    return when.strftime("%y%m%d%H%M%SZ")


class QuietHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass


def tls_section(tmp):
    root, root_key = make_ca(tmp, "root", "root")
    other, other_key = make_ca(tmp, "other", "other")
    # Intermediate signed by root.
    inter, inter_key = make_leaf(
        tmp, "inter", root, root_key, "inter",
        ["basicConstraints=critical,CA:TRUE,pathlen:0",
         "keyUsage=critical,keyCertSign,cRLSign"])
    inter_der = tmp / "inter.der"
    openssl("x509", "-in", str(inter), "-outform", "DER",
            "-out", str(inter_der))
    aia_port = free_port()
    leaf, leaf_key = make_leaf(
        tmp, "leaf", inter, inter_key, "localhost",
        ["subjectAltName=DNS:localhost,IP:127.0.0.1",
         "authorityInfoAccess=caIssuers;"
         f"URI:https://127.0.0.1:{aia_port}/inter.der"])
    # https AIA endpoint cert: signed by root directly.
    aia_cert, aia_key = make_leaf(
        tmp, "aiasrv", root, root_key, "localhost",
        ["subjectAltName=DNS:localhost,IP:127.0.0.1"])
    bad_aia_cert, bad_aia_key = make_leaf(
        tmp, "badaiasrv", other, other_key, "localhost",
        ["subjectAltName=DNS:localhost,IP:127.0.0.1"])
    # OCSP leaf signed by root, known serial.
    ocsp_leaf, _ = make_leaf(
        tmp, "ocspleaf", root, root_key, "ocsp-leaf",
        ["subjectAltName=DNS:localhost"], serial=0x1234)
    ocsp_leaf2, _ = make_leaf(
        tmp, "ocspleaf2", root, root_key, "ocsp-leaf2",
        ["subjectAltName=DNS:localhost"], serial=0x1235)

    prog = build(imp(tmp, "tls.yev") + """
fn read_pem(path: &String) -> String {
    return match read_file(path) {
        Ok(content) => content,
        Err(e) => ""
    };
}
fn parse_port(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() {
        v = v * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn first_cert(path: &String) -> X509Certificate {
    match x509_parse_pem_all(&read_pem(path)) {
        Some(certs) => {
            if certs.len() > 0 {
                return certs[0];
            }
            return x509_empty_cert();
        },
        None => {
            return x509_empty_cert();
        },
    };
}
fn main() -> Int {
    let mode = arg(1);
    if &mode == &"connect" {
        // connect port ca.pem fetch_aia(0/1)
        var config = tls_client_config(
            &read_pem(&arg(3)), &"");
        config.fetch_aia = &arg(4) == &"1";
        config.request_ocsp = false;
        config.request_ocsp_staple = false;
        var conn = match tls_connect_config(
                &"127.0.0.1", parse_port(&arg(2)),
                &"localhost", &config) {
            Ok(c) => c,
            Err(e) => {
                println("connect-err " + e);
                return 1;
            }
        };
        println("connected");
        tls_send(&mut conn, &"ping");
        println("echo=" + tls_recv(&mut conn));
        tls_close(&mut conn);
        return 0;
    }
    if &mode == &"aia" {
        // aia uri ca.pem|-
        var ca = "";
        if &arg(3) != &"-" {
            ca = read_pem(&arg(3));
        }
        let certs = tls_fetch_aia_certificates_with_roots(
            &arg(2), &ca);
        println("certs=" + to_string(certs.len()));
        if certs.len() > 0 {
            println("is-ca=" + to_string(certs[0].is_ca));
        }
        return 0;
    }
    if &mode == &"ocsp-build" {
        // ocsp-build leaf.pem issuer.pem leaf2.pem|-
        let leaf = first_cert(&arg(2));
        let issuer = first_cert(&arg(3));
        var nonce: List<Int> = [1, 2, 3, 4, 5, 6, 7, 8];
        if &arg(4) == &"-" {
            let request = x509_ocsp_build_request_sha256(
                &leaf, &issuer, &nonce);
            println("request=" + crypto_hex(&request));
            let sha1_request = x509_ocsp_build_request(
                &leaf, &issuer, &"1.3.14.3.2.26", &[]);
            println("sha1-len="
                + to_string(sha1_request.len()));
            let bad_hash = x509_ocsp_build_request(
                &leaf, &issuer, &"1.2.3.4", &nonce);
            println("bad-hash-len="
                + to_string(bad_hash.len()));
            let wrong_issuer = x509_ocsp_build_request(
                &leaf, &leaf, &"2.16.840.1.101.3.4.2.1",
                &nonce);
            println("wrong-issuer-len="
                + to_string(wrong_issuer.len()));
            let oid = x509_der_encode_oid(
                &"1.3.6.1.5.5.7.48.1.2");
            println("oid=" + crypto_hex(&oid));
            let bad_oid = x509_der_encode_oid(&"3.40.1");
            println("bad-oid-len="
                + to_string(bad_oid.len()));
        } else {
            let leaf2 = first_cert(&arg(4));
            var leaves: List<X509Certificate> = [];
            var issuers: List<X509Certificate> = [];
            leaves.push(leaf);
            leaves.push(leaf2);
            issuers.push(x509_clone_cert(&issuer));
            issuers.push(issuer);
            let request = x509_ocsp_build_request_multi(
                &leaves, &issuers,
                &"2.16.840.1.101.3.4.2.1", &nonce);
            println("request=" + crypto_hex(&request));
        }
        return 0;
    }
    if &mode == &"ocsp-fetch" {
        // ocsp-fetch uri leaf.pem issuer.pem ca.pem|-
        let leaf = first_cert(&arg(3));
        let issuer = first_cert(&arg(4));
        var ca = "";
        if &arg(5) != &"-" {
            ca = read_pem(&arg(5));
        }
        var nonce: List<Int> = [9, 8, 7, 6];
        let result = tls_ocsp_fetch(&arg(2), &leaf,
            &issuer, &nonce, &ca, time_ms() / 1000);
        println("status=" + to_string(result.status)
            + " error=" + result.error);
        return 0;
    }
    println("unknown mode");
    return 2;
}
""", tmp, "tlsprog")

    # --- OCSP request building vs OpenSSL responder ---
    index = tmp / "index.txt"
    lines = []
    for cert, cn in ((ocsp_leaf, "ocsp-leaf"),
                     (ocsp_leaf2, "ocsp-leaf2")):
        lines.append(
            f"V\t{cert_expiry_index(cert)}\t\t"
            f"{cert_serial_hex(cert)}\tunknown\t/CN={cn}\n")
    index.write_text("".join(lines))

    def openssl_ocsp_response(request_der, index_path=index):
        req = tmp / "ocsp-req.der"
        resp = tmp / "ocsp-resp.der"
        req.write_bytes(request_der)
        openssl("ocsp", "-index", str(index_path),
                "-CA", str(root), "-rsigner", str(root),
                "-rkey", str(root_key),
                "-reqin", str(req), "-respout", str(resp))
        return resp.read_bytes()

    result = run([str(prog), "ocsp-build", str(ocsp_leaf),
                  str(root), "-"], timeout=60)
    request_hex = ""
    for line in result.stdout.splitlines():
        if line.startswith("request="):
            request_hex = line.split("=", 1)[1]
    check(len(request_hex) > 40
          and "sha1-len=" in result.stdout
          and "bad-hash-len=0" in result.stdout
          and "wrong-issuer-len=0" in result.stdout
          and "oid=2b0601050507300102" in result.stdout
          and "bad-oid-len=0" in result.stdout,
          "OCSP request built (sha256+nonce, sha1, bad "
          "inputs refused, OID encoding)",
          result.stdout + result.stderr)
    request_der = bytes.fromhex(request_hex)
    # OpenSSL parses and answers it; text form names serial.
    req_path = tmp / "ocsp-req.der"
    req_path.write_bytes(request_der)
    text = openssl("ocsp", "-reqin", str(req_path),
                   "-req_text").stdout
    check("1234" in text.replace(" ", "").lower()
          or "4660" in text,
          "OpenSSL parses YEV OCSP request (serial)",
          text)
    response_der = openssl_ocsp_response(request_der)
    check(len(response_der) > 100,
          "OpenSSL responder answers YEV OCSP request")

    result = run([str(prog), "ocsp-build", str(ocsp_leaf),
                  str(root), str(ocsp_leaf2)], timeout=60)
    multi_hex = ""
    for line in result.stdout.splitlines():
        if line.startswith("request="):
            multi_hex = line.split("=", 1)[1]
    multi_resp = openssl_ocsp_response(bytes.fromhex(multi_hex))
    check(len(multi_resp) > len(response_der),
          "multi-cert OCSP request answered for both",
          result.stdout + result.stderr)

    # --- live OCSP fetch over http (Python -> OpenSSL) ---
    class OcspHandler(QuietHandler):
        def do_POST(self):
            length = int(self.headers.get(
                "Content-Length", "0"))
            body = self.rfile.read(length)
            ctype = self.headers.get("Content-Type", "")
            if "application/ocsp-request" not in ctype:
                self.send_response(415)
                self.end_headers()
                return
            try:
                resp = openssl_ocsp_response(
                    body, self.server.index_path)
            except Exception:
                self.send_response(500)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type",
                             "application/ocsp-response")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    ocsp_http_port = free_port()
    ocsp_httpd = http.server.HTTPServer(
        ("127.0.0.1", ocsp_http_port), OcspHandler)
    ocsp_httpd.index_path = index
    threading.Thread(target=ocsp_httpd.serve_forever,
                     daemon=True).start()
    try:
        result = run([str(prog), "ocsp-fetch",
                      f"http://127.0.0.1:{ocsp_http_port}/ocsp",
                      str(ocsp_leaf), str(root), "-"],
                     timeout=60)
        check("status=0" in result.stdout,
              "live OCSP fetch http: good",
              result.stdout + result.stderr)
        # Revoked: index marks the serial revoked.
        revoked_index = tmp / "index-revoked.txt"
        revoked_index.write_text(
            f"R\t{cert_expiry_index(ocsp_leaf)}\t"
            f"{cert_expiry_index(ocsp_leaf)}\t"
            f"{cert_serial_hex(ocsp_leaf)}\tunknown\t"
            "/CN=ocsp-leaf\n")
        ocsp_httpd.index_path = revoked_index
        result = run([str(prog), "ocsp-fetch",
                      f"http://127.0.0.1:{ocsp_http_port}/ocsp",
                      str(ocsp_leaf), str(root), "-"],
                     timeout=60)
        check("status=1" in result.stdout,
              "live OCSP fetch http: revoked",
              result.stdout + result.stderr)
        ocsp_httpd.index_path = index
    finally:
        ocsp_httpd.shutdown()

    # --- https servers: AIA endpoint + OCSP responder ---
    class AiaHandler(QuietHandler):
        def do_GET(self):
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "/inter.der")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/chunked":
                body = inter_der.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type",
                                 "application/pkix-cert")
                self.send_header("Transfer-Encoding",
                                 "chunked")
                self.end_headers()
                half = len(body) // 2
                for part in (body[:half], body[half:]):
                    self.wfile.write(
                        b"%x\r\n" % len(part) + part
                        + b"\r\n")
                self.wfile.write(b"0\r\n\r\n")
                return
            if self.path == "/downgrade":
                self.send_response(302)
                self.send_header(
                    "Location",
                    f"http://127.0.0.1:{aia_port}/inter.der")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = inter_der.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type",
                             "application/pkix-cert")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def serve_https(port, cert, key, handler):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        ctx.set_alpn_protocols(["http/1.1"])
        httpd = http.server.HTTPServer(("127.0.0.1", port),
                                       handler)
        httpd.socket = ctx.wrap_socket(httpd.socket,
                                       server_side=True)
        thread = threading.Thread(target=httpd.serve_forever,
                                  daemon=True)
        thread.start()
        return httpd

    aia_httpd = serve_https(aia_port, aia_cert, aia_key,
                            AiaHandler)
    try:
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/inter.der",
                      str(root)], timeout=60)
        check("certs=1" in result.stdout
              and "is-ca=true" in result.stdout,
              "AIA https fetch verified against roots",
              result.stdout + result.stderr)
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/redir",
                      str(root)], timeout=60)
        check("certs=1" in result.stdout,
              "AIA https redirect followed",
              result.stdout + result.stderr)
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/chunked",
                      str(root)], timeout=60)
        check("certs=1" in result.stdout,
              "AIA https chunked body decoded",
              result.stdout + result.stderr)
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/downgrade",
                      str(root)], timeout=60)
        check("certs=0" in result.stdout,
              "https->http redirect downgrade refused",
              result.stdout + result.stderr)
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/inter.der",
                      "-"], timeout=60)
        check("certs=0" in result.stdout,
              "AIA https without roots refused (no "
              "skip-verify)", result.stdout + result.stderr)
        result = run([str(prog), "aia",
                      f"https://127.0.0.1:{aia_port}/inter.der",
                      str(other)], timeout=60)
        check("certs=0" in result.stdout,
              "AIA https wrong-CA roots refused",
              result.stdout + result.stderr)
    finally:
        aia_httpd.shutdown()
        aia_httpd.server_close()

    # OCSP over https (same endpoint cert, POST handler).
    ocsp_https_port = free_port()
    ocsp_httpsd = serve_https(ocsp_https_port, aia_cert,
                              aia_key, OcspHandler)
    ocsp_httpsd.index_path = index
    try:
        result = run([str(prog), "ocsp-fetch",
                      f"https://127.0.0.1:{ocsp_https_port}/ocsp",
                      str(ocsp_leaf), str(root), str(root)],
                     timeout=60)
        check("status=0" in result.stdout,
              "live OCSP fetch https: good",
              result.stdout + result.stderr)
    finally:
        ocsp_httpsd.shutdown()
        ocsp_httpsd.server_close()

    # --- leaf-only chain completed by https AIA fetch ---
    def py_tls_echo_once(cert, key):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET,
                            socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        state = {}

        def serve():
            try:
                conn, _ = listener.accept()
                with ctx.wrap_socket(conn,
                                     server_side=True) as tls:
                    data = tls.recv(1024)
                    if data:
                        tls.sendall(data)
                    state["ok"] = True
            except Exception as exc:  # handshake failure path
                state["error"] = str(exc)
            finally:
                listener.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        return port, thread, state

    # Restart the https AIA endpoint (leaf points at it).
    aia_httpd = serve_https(aia_port, aia_cert, aia_key,
                            AiaHandler)
    try:
        port, thread, state = py_tls_echo_once(leaf, leaf_key)
        result = run([str(prog), "connect", str(port),
                      str(root), "1"], timeout=90)
        thread.join(15)
        check("connected" in result.stdout
              and "echo=ping" in result.stdout,
              "leaf-only chain completed by https AIA "
              "fetch inside verification",
              result.stdout + result.stderr + str(state))
        port, thread, state = py_tls_echo_once(leaf, leaf_key)
        result = run([str(prog), "connect", str(port),
                      str(root), "0"], timeout=90)
        thread.join(15)
        check(result.returncode != 0
              and "connect-err" in result.stdout,
              "leaf-only chain without AIA fetch rejected",
              result.stdout + result.stderr)
    finally:
        aia_httpd.shutdown()
        aia_httpd.server_close()

    # Same leaf, but the https AIA endpoint now presents a
    # certificate from another CA: fetch must fail closed.
    bad_httpd = serve_https(aia_port, bad_aia_cert,
                            bad_aia_key, AiaHandler)
    try:
        port, thread, state = py_tls_echo_once(leaf, leaf_key)
        result = run([str(prog), "connect", str(port),
                      str(root), "1"], timeout=90)
        thread.join(15)
        check(result.returncode != 0
              and "connect-err" in result.stdout,
              "https AIA endpoint with wrong CA fails "
              "closed inside verification",
              result.stdout + result.stderr)
    finally:
        bad_httpd.shutdown()
        bad_httpd.server_close()


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first",
              file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        contracts_section(tmp)
        http2_section(tmp)
        tls_section(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", "; ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
