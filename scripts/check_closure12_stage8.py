#!/usr/bin/env python3
"""Closure batch 12 track A checks: stage 8 remainders.

- statvfs builtin (`io_statvfs`) + device disk usage, verified
  against Python's os.statvfs on the live filesystem and df
  capacity arithmetic on fixtures; both x86-64 runtimes
  (syscall + libc) run it, aarch64 asm carries the symbol.
- cloud: TLS with mandatory verification (openssl CA, Python
  ssl server), keep-alive pooling plain + TLS (connection
  counts), stale-pool retry for idempotent methods only, and
  SigV4 with arbitrary signed headers (AWS published vector
  plus a Python-computed duplicate/whitespace vector).
- debugger: set on nested struct fields (parameter and local,
  inside a match arm), set on a closure parameter, stepping
  into match arm + closure, DAP setVariable.
- http: chunked request bodies in the persistent (keep-alive)
  reader -- trailers, pipelined surplus, split sends,
  100-continue, TE+CL 400, non-chunked TE 501.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import hashlib
import hmac
import json
import os
import queue
import re
import shutil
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


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, timeout=180, cwd=None, stdin=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd, input=stdin)


def probe(td, name, body, imports, args=(), extra=()):
    src = ROOT / f".closure12-{name}.yev"
    lines = [f'import "std/{m}.yev";' for m in imports]
    src.write_text("\n".join(lines) + "\n" + body)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out),
                 *extra], timeout=300)
        if r.returncode != 0:
            return r
        return run([str(out), *args], timeout=120, cwd=td)
    finally:
        src.unlink(missing_ok=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------- SigV4 Python reference ----------------

def sigv4_reference(headers):
    """Independent SigV4 for the extra-headers vector."""
    canon = {}
    for name, value in headers:
        canon.setdefault(name.lower(), []).append(
            " ".join(value.split()))
    names = sorted(canon)
    canonical_headers = "".join(
        f"{n}:{','.join(canon[n])}\n" for n in names)
    signed = ";".join(names)
    payload_hash = hashlib.sha256(b"hello").hexdigest()
    canonical = "\n".join([
        "PUT", "/bucket/key", "b=2&a=1".replace("b=2&a=1", "a=1&b=2"),
        canonical_headers, signed, payload_hash])
    scope = "20260101/eu-west-1/s3/aws4_request"
    sts = "\n".join([
        "AWS4-HMAC-SHA256", "20260101T000000Z", scope,
        hashlib.sha256(canonical.encode()).hexdigest()])
    key = b"AWS4" + b"secret-example"
    for part in ("20260101", "eu-west-1", "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, sts.encode(),
                         hashlib.sha256).hexdigest()
    return (f"AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/{scope}, "
            f"SignedHeaders={signed}, Signature={signature}")


# ---------------- std probe: device + cloud pure parts ----------------

def std_checks(td):
    headers = [
        ("Host", "s3.eu-west-1.amazonaws.com"),
        ("X-Amz-Date", "20260101T000000Z"),
        ("X-Amz-Content-Sha256",
         hashlib.sha256(b"hello").hexdigest()),
        ("X-Custom", "  spaced   value "),
        ("x-custom", "second"),
        ("Content-Type", "text/plain"),
    ]
    expected = sigv4_reference(headers)
    body = r'''
fn expect(name: &String, cond: Bool) -> Unit {
    if cond { println("ok " + name); }
    else { println("BAD " + name); }
}
fn main() -> Int {
    // Disk usage fixture: 1000 blocks of 4096, 400 free,
    // 300 available -> used 600 blocks, capacity
    // ceil(600/900*10000) = 6667 (df rounding).
    let fields: List<Int> = [0, 4096, 4096, 1000, 400, 300,
        500, 200, 200, 42, 1, 255];
    let d = device_parse_disk_usage(&fields, &"/data");
    expect(&"disk fixture valid", d.valid && d.readonly
        && d.name_max == 255);
    expect(&"disk fixture bytes", d.total_bytes == 4096000
        && d.free_bytes == 1638400
        && d.available_bytes == 1228800
        && d.used_bytes == 2457600);
    expect(&"disk fixture percent", d.used_percent_x100 == 6667);
    expect(&"disk fixture inodes", d.total_inodes == 500
        && d.free_inodes == 200);
    let err_fields: List<Int> = [2, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0];
    let bad = device_parse_disk_usage(&err_fields, &"/nope");
    expect(&"disk errno passthrough", !bad.valid
        && bad.errno == 2 && bad.used_percent_x100 == 0 - 1);
    let zero_fields: List<Int> = [0, 4096, 4096, 0, 0, 0,
        0, 0, 0, 0, 0, 255];
    let zero = device_parse_disk_usage(&zero_fields, &"/proc");
    expect(&"disk zero fs", zero.valid
        && zero.total_bytes == 0
        && zero.used_percent_x100 == 0 - 1);
    // Saturation instead of wrap on an uncountable filesystem.
    let huge: List<Int> = [0, 4096, 4096,
        9223372036854775807, 0, 0, 0, 0, 0, 0, 0, 255];
    let sat = device_parse_disk_usage(&huge, &"/huge");
    expect(&"disk saturates",
        sat.total_bytes == 9223372036854775807);
    // Live statvfs fields for Python to cross-check.
    let live = io_statvfs(&"/");
    var line = "statvfs";
    var i = 0;
    while i < live.len() {
        line += " ";
        line += to_string(live[i]);
        i = i + 1;
    }
    println(line);
    let usage = device_disk_usage(&"/");
    println("usage " + to_string(usage.total_bytes)
        + " " + to_string(usage.used_bytes)
        + " " + to_string(usage.available_bytes)
        + " " + to_string(usage.used_percent_x100));
    let missing = device_disk_usage(&"/nonexistent-yev-c12");
    expect(&"disk missing errno", !missing.valid
        && missing.errno == 2);
    expect(&"disk usages list", device_disk_usages().len() > 0);

    // SigV4 arbitrary headers: AWS published vector first.
    let aws = cloud_sigv4_authorization_headers(
        &"wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
        &"AKIDEXAMPLE", &"us-east-1", &"iam", &"GET",
        &"/", &"Version=2010-05-08&Action=ListUsers", &"",
        &"20150830T123600Z", &"20150830",
        &[cloud_header(&"Host", &"iam.amazonaws.com"),
          cloud_header(&"X-Amz-Date", &"20150830T123600Z"),
          cloud_header(&"Content-Type",
              &"application/x-www-form-urlencoded; charset=utf-8")]);
    expect(&"sigv4 headers aws vector", aws ==
        "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/iam/aws4_request, SignedHeaders=content-type;host;x-amz-date, Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7");
    let extra = cloud_sigv4_authorization_headers(
        &"secret-example", &"AKIDEXAMPLE", &"eu-west-1",
        &"s3", &"PUT", &"/bucket/key", &"b=2&a=1", &"hello",
        &"20260101T000000Z", &"20260101",
        &[cloud_header(&"Host", &"s3.eu-west-1.amazonaws.com"),
          cloud_header(&"X-Amz-Date", &"20260101T000000Z"),
          cloud_header(&"X-Amz-Content-Sha256", &"__PAYLOAD_HASH__"),
          cloud_header(&"X-Custom", &"  spaced   value "),
          cloud_header(&"x-custom", &"second"),
          cloud_header(&"Content-Type", &"text/plain")]);
    println("sigv4extra " + extra);
    expect(&"sigv4 headers missing host refused",
        cloud_sigv4_authorization_headers(
            &"s", &"AK", &"r", &"svc", &"GET", &"/", &"", &"",
            &"20260101T000000Z", &"20260101",
            &[cloud_header(&"X-Amz-Date",
                &"20260101T000000Z")]).len() == 0);
    expect(&"sigv4 headers bad value refused",
        cloud_sigv4_authorization_headers(
            &"s", &"AK", &"r", &"svc", &"GET", &"/", &"", &"",
            &"20260101T000000Z", &"20260101",
            &[cloud_header(&"Host", &"h"),
              cloud_header(&"X-Amz-Date",
                  &"20260101T000000Z"),
              cloud_header(&"X-Bad", &"a\r\nb")]).len() == 0);

    // Response framing for pooling.
    expect(&"consumed content-length",
        cloud_response_consumed(
            &"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabcXYZ",
            &"GET") == 41);
    expect(&"consumed chunked trailers",
        cloud_response_consumed(
            &"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\nX-T: 1\r\n\r\nNEXT",
            &"GET") == 68);
    expect(&"consumed head no body",
        cloud_response_consumed(
            &"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\n",
            &"HEAD") == 38);
    expect(&"consumed close-delimited",
        cloud_response_consumed(
            &"HTTP/1.1 200 OK\r\n\r\nabc", &"GET") == 0 - 2);
    expect(&"consumed incomplete",
        cloud_response_consumed(
            &"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nabc",
            &"GET") == 47);
    expect(&"keep-alive defaults",
        cloud_response_keep_alive(
            &"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        && !cloud_response_keep_alive(
            &"HTTP/1.0 200 OK\r\nContent-Length: 0\r\n\r\n")
        && !cloud_response_keep_alive(
            &"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
        && cloud_response_keep_alive(
            &"HTTP/1.0 200 OK\r\nConnection: keep-alive\r\n\r\n"));
    // https URL parses into a TLS client; no CA yet.
    let https = cloud_client_from_url(
        &"https://api.example.com:8443/v1");
    expect(&"https url client", https.ok
        && https.client.use_tls
        && https.client.port == 8443
        && https.client.server_name == "api.example.com"
        && https.client.base_path == "/v1");
    return 0;
}
'''
    body = body.replace("__PAYLOAD_HASH__",
                        hashlib.sha256(b"hello").hexdigest())
    r = probe(td, "std", body, ["device", "cloud"])
    out = r.stdout + r.stderr
    for name in ("disk fixture valid", "disk fixture bytes",
                 "disk fixture percent", "disk fixture inodes",
                 "disk errno passthrough", "disk zero fs",
                 "disk saturates", "disk missing errno",
                 "disk usages list", "sigv4 headers aws vector",
                 "sigv4 headers missing host refused",
                 "sigv4 headers bad value refused",
                 "consumed content-length",
                 "consumed chunked trailers",
                 "consumed head no body",
                 "consumed close-delimited",
                 "consumed incomplete", "keep-alive defaults",
                 "https url client"):
        check(f"std {name}", f"ok {name}" in out, out[-600:])
    m = re.search(r"statvfs((?: -?\d+)+)", out)
    fields = [int(x) for x in m.group(1).split()] if m else []
    ref = os.statvfs("/")
    check("statvfs live vs os.statvfs",
          len(fields) == 12 and fields[0] == 0
          and fields[1] == ref.f_bsize
          and fields[2] == ref.f_frsize
          and fields[3] == ref.f_blocks
          and abs(fields[4] - ref.f_bfree) < 100000
          and abs(fields[5] - ref.f_bavail) < 100000
          and fields[6] == ref.f_files
          and fields[11] == ref.f_namemax,
          f"{fields} vs {ref}")
    m = re.search(r"usage (\d+) (\d+) (\d+) (-?\d+)", out)
    total = ref.f_blocks * ref.f_frsize
    check("disk usage live totals",
          bool(m) and int(m.group(1)) == total
          and 0 <= int(m.group(4)) <= 10000, out[-400:])
    m = re.search(r"sigv4extra (.+)", out)
    check("sigv4 headers python reference",
          bool(m) and m.group(1).strip() == expected,
          f"{m.group(1) if m else out[-400:]} != {expected}")
    # libc runtime (--linker=cc) runs the builtin too.
    r2 = probe(td, "stdcc", body, ["device", "cloud"],
               extra=("--linker=cc",))
    check("statvfs libc runtime",
          "ok disk fixture bytes" in (r2.stdout + r2.stderr)
          and "statvfs 0 " in (r2.stdout + r2.stderr),
          (r2.stdout + r2.stderr)[-400:])
    # aarch64 asm carries the runtime symbol.
    src = ROOT / ".closure12-a64.yev"
    src.write_text('fn main() -> Int {\n'
                   '    let f = io_statvfs(&"/");\n'
                   '    println(to_string(f[3]));\n'
                   '    return 0;\n}\n')
    try:
        r3 = run([str(YEVC), "emit-asm-aarch64", str(src)],
                 timeout=120)
        check("statvfs aarch64 asm symbol",
              "yev_rt_io_statvfs" in r3.stdout,
              (r3.stdout + r3.stderr)[-300:])
    finally:
        src.unlink(missing_ok=True)


# ---------------- http persistent chunked ----------------

def http_checks(td):
    port = free_port()
    src = ROOT / ".closure12-httpserver.yev"
    src.write_text(f'''
import "std/http.yev";
fn handler(request: String) -> String {{
    let body = http_request_method(&request) + " "
        + http_request_path(&request) + " ["
        + http_request_body(&request) + "]";
    return http_response(200, &"text/plain", &body);
}}
fn main() -> Int {{
    http_serve_keep_alive({port}, handler, 20, 5000);
    return 0;
}}
''')
    out_bin = Path(td) / "httpserver"
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out_bin)],
                timeout=300)
        check("http server builds", r.returncode == 0,
              (r.stdout + r.stderr)[-400:])
        proc = subprocess.Popen(
            [str(out_bin)], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.time() + 10
            while True:
                try:
                    with socket.create_connection(
                            ("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    if time.time() > deadline:
                        raise
                    time.sleep(0.1)

            def read_responses(sock, count):
                data = b""
                sock.settimeout(5)
                while data.count(b"HTTP/1.1") < count:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                return data

            # Chunked POST with trailers + pipelined GET, one send.
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=5) as s:
                s.sendall(
                    b"POST /echo HTTP/1.1\r\nHost: x\r\n"
                    b"Transfer-Encoding: chunked\r\n\r\n"
                    b"5\r\nhello\r\n6;ext=1\r\n world\r\n"
                    b"0\r\nX-Trailer: yes\r\n\r\n"
                    b"GET /next HTTP/1.1\r\nHost: x\r\n"
                    b"Connection: close\r\n\r\n")
                data = read_responses(s, 2)
            check("http chunked+trailers+pipelined",
                  b"POST /echo [hello world]" in data
                  and b"GET /next []" in data
                  and data.count(b"HTTP/1.1 200") == 2,
                  repr(data[-400:]))
            # Split sends + Expect: 100-continue.
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=5) as s:
                s.sendall(
                    b"POST /split HTTP/1.1\r\nHost: x\r\n"
                    b"Transfer-Encoding: gzip, chunked\r\n"
                    b"Expect: 100-continue\r\n\r\n")
                s.settimeout(5)
                interim = s.recv(4096)
                s.sendall(b"3\r\nabc")
                time.sleep(0.2)
                s.sendall(b"\r\n0\r\n\r\n")
                data = interim + read_responses(s, 1)
            check("http chunked split + 100-continue",
                  b"100 Continue" in data
                  and b"POST /split [abc]" in data,
                  repr(data[-400:]))
            # TE + CL is smuggling-shaped: 400.
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=5) as s:
                s.sendall(
                    b"POST /bad HTTP/1.1\r\nHost: x\r\n"
                    b"Transfer-Encoding: chunked\r\n"
                    b"Content-Length: 3\r\n\r\n0\r\n\r\n")
                data = read_responses(s, 1)
            check("http TE+CL 400", b"400" in data.split(b"\r\n")[0],
                  repr(data[-200:]))
            # Non-chunked final coding: 501.
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=5) as s:
                s.sendall(
                    b"POST /gz HTTP/1.1\r\nHost: x\r\n"
                    b"Transfer-Encoding: gzip\r\n\r\n")
                data = read_responses(s, 1)
            check("http gzip TE 501",
                  b"501" in data.split(b"\r\n")[0],
                  repr(data[-200:]))
            # Malformed chunk size: 400, connection not reused
            # for a following pipelined request.
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=5) as s:
                s.sendall(
                    b"POST /bad2 HTTP/1.1\r\nHost: x\r\n"
                    b"Transfer-Encoding: chunked\r\n\r\n"
                    b"zz\r\nabc\r\n")
                data = read_responses(s, 1)
            check("http bad chunk 400",
                  b"400" in data.split(b"\r\n")[0],
                  repr(data[-200:]))
        finally:
            proc.kill()
    finally:
        src.unlink(missing_ok=True)


# ---------------- cloud pooling + TLS ----------------

class CountingServer:
    """Raw HTTP/1.1 keep-alive server counting connections."""

    def __init__(self, tls_context=None, close_after_first=False):
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET,
                                 socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(16)
        self.port = self.listener.getsockname()[1]
        self.tls_context = tls_context
        self.close_after_first = close_after_first
        self.connections = 0
        self.requests = []
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.serve,
                                       daemon=True)

    def start(self):
        self.thread.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            with self.lock:
                self.connections += 1
                number = self.connections
            threading.Thread(target=self.handle,
                             args=(conn, number),
                             daemon=True).start()

    def handle(self, conn, number):
        try:
            if self.tls_context is not None:
                conn = self.tls_context.wrap_socket(
                    conn, server_side=True)
            conn.settimeout(10)
            data = b""
            while True:
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                head, data = data.split(b"\r\n\r\n", 1)
                length = 0
                for line in head.split(b"\r\n")[1:]:
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":", 1)[1])
                while len(data) < length:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                body, data = data[:length], data[length:]
                request_line = head.split(b"\r\n")[0].decode()
                with self.lock:
                    self.requests.append(request_line)
                    count = len(self.requests)
                if count == 2 and self.tls_context is None \
                        and not self.close_after_first:
                    # Chunked response on the pooled connection.
                    conn.sendall(
                        b"HTTP/1.1 200 OK\r\n"
                        b"Transfer-Encoding: chunked\r\n"
                        b"Connection: keep-alive\r\n\r\n"
                        b"5\r\nchunk\r\n0\r\n\r\n")
                else:
                    payload = f"resp{count}".encode()
                    conn.sendall(
                        b"HTTP/1.1 200 OK\r\nContent-Length: "
                        + str(len(payload)).encode()
                        + b"\r\nConnection: keep-alive\r\n\r\n"
                        + payload)
                if self.close_after_first and number == 1:
                    # Silently drop the pooled connection.
                    time.sleep(0.1)
                    return
        except (OSError, ssl.SSLError):
            return
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def stop(self):
        self.listener.close()


def cloud_plain_checks(td):
    server = CountingServer()
    server.start()
    body = f'''
fn main() -> Int {{
    var client = cloud_client_new(&"127.0.0.1", {server.port});
    cloud_configure(&mut client, &"", &"", 0, 10);
    cloud_set_keep_alive(&mut client, true);
    let a = cloud_get(&mut client, &"/a");
    let b = cloud_get(&mut client, &"/b");
    let c = cloud_post(&mut client, &"/c", &"data");
    println("pool " + to_string(a.status) + " " + a.body
        + " " + to_string(b.status) + " " + b.body
        + " " + to_string(c.status) + " " + c.body
        + " opened " + to_string(client.pool_opened)
        + " reused " + to_string(client.pool_reused));
    cloud_close_pool(&mut client);
    let d = cloud_get(&mut client, &"/d");
    println("after-close " + to_string(d.status)
        + " opened " + to_string(client.pool_opened));
    cloud_set_keep_alive(&mut client, false);
    let e = cloud_get(&mut client, &"/e");
    let f = cloud_get(&mut client, &"/f");
    println("nopool " + to_string(e.status)
        + " " + to_string(f.status)
        + " opened " + to_string(client.pool_opened));
    return 0;
}}
'''
    try:
        r = probe(td, "cloudpool", body, ["cloud"])
        out = r.stdout + r.stderr
        check("cloud pooling reuses one connection",
              "pool 200 resp1 200 chunk 200 resp3 opened 1 reused 2"
              in out, out[-500:])
        check("cloud pool close + no-pool reopen",
              "after-close 200 opened 2" in out
              and "nopool 200 200 opened 4" in out, out[-500:])
        check("cloud server connection count",
              server.connections == 4,
              f"connections={server.connections}")
    finally:
        server.stop()

    # Stale pooled connection: idempotent GET retries fresh,
    # non-idempotent POST is not replayed.
    stale = CountingServer(close_after_first=True)
    stale.start()
    body2 = f'''
fn main() -> Int {{
    var client = cloud_client_new(&"127.0.0.1", {stale.port});
    cloud_configure(&mut client, &"", &"", 0, 10);
    cloud_set_keep_alive(&mut client, true);
    let a = cloud_get(&mut client, &"/a");
    sleep_ms(400);
    let b = cloud_get(&mut client, &"/b");
    println("stale-get " + to_string(a.status)
        + " " + to_string(b.status) + " " + b.body
        + " opened " + to_string(client.pool_opened));
    return 0;
}}
'''
    try:
        r = probe(td, "cloudstale", body2, ["cloud"])
        out = r.stdout + r.stderr
        check("cloud stale pool GET retries fresh",
              "stale-get 200 200" in out and "opened 2" in out,
              out[-500:])
    finally:
        stale.stop()

    stale2 = CountingServer(close_after_first=True)
    stale2.start()
    body3 = f'''
fn main() -> Int {{
    var client = cloud_client_new(&"127.0.0.1", {stale2.port});
    cloud_configure(&mut client, &"", &"", 0, 10);
    cloud_set_keep_alive(&mut client, true);
    let a = cloud_post(&mut client, &"/pay", &"x");
    sleep_ms(400);
    let b = cloud_post(&mut client, &"/pay", &"x");
    println("stale-post " + to_string(a.status)
        + " " + to_string(b.status) + " error " + b.error);
    return 0;
}}
'''
    try:
        r = probe(td, "cloudstalepost", body3, ["cloud"])
        out = r.stdout + r.stderr
        posts = [q for q in stale2.requests
                 if q.startswith("POST")]
        check("cloud stale pool POST not replayed",
              "stale-post 200 0" in out and len(posts) == 1,
              f"{out[-400:]} posts={posts}")
    finally:
        stale2.stop()


def cloud_tls_checks(td):
    if shutil.which("openssl") is None:
        check(False, "openssl available for cloud TLS reference")
        return
    cert_dir = Path(td) / "cloudtls"
    cert_dir.mkdir()

    def openssl(*args):
        result = subprocess.run(
            ["openssl", *args], cwd=cert_dir,
            capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(
                f"openssl {args} failed: {result.stderr}")

    for name in ("ca", "other"):
        openssl("req", "-x509", "-newkey", "rsa:2048",
                "-keyout", f"{name}.key", "-out", f"{name}.crt",
                "-days", "2", "-nodes", "-subj",
                f"/CN=YEV Test {name}")
    openssl("req", "-newkey", "rsa:2048", "-keyout", "server.key",
            "-out", "server.csr", "-nodes", "-subj",
            "/CN=localhost")
    (cert_dir / "ext.txt").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.crt",
            "-CAkey", "ca.key", "-CAcreateserial", "-out",
            "server.crt", "-days", "2", "-extfile", "ext.txt")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_dir / "server.crt",
                            cert_dir / "server.key")
    context.set_alpn_protocols(["http/1.1"])
    server = CountingServer(tls_context=context)
    server.start()
    ca_path = str(cert_dir / "ca.crt")
    other_path = str(cert_dir / "other.crt")
    body = f'''
fn read_all(path: &String) -> String {{
    match read_file(path) {{
        Ok(content) => {{ return content; }},
        Err(e) => {{ return ""; }}
    }};
    return "";
}}
fn main() -> Int {{
    let ca = read_all(&arg(1));
    var made = cloud_client_from_url_tls(
        &"https://127.0.0.1:{server.port}", &ca);
    println("made " + to_string(made.ok));
    cloud_configure(&mut made.client, &"", &"", 0, 10);
    cloud_set_tls(&mut made.client, &ca, &"localhost");
    cloud_set_keep_alive(&mut made.client, true);
    let a = cloud_get(&mut made.client, &"/a");
    let b = cloud_get(&mut made.client, &"/b");
    println("tls-pool " + to_string(a.status) + " " + a.body
        + " " + to_string(b.status) + " " + b.body
        + " opened " + to_string(made.client.pool_opened)
        + " reused " + to_string(made.client.pool_reused));
    cloud_close_pool(&mut made.client);
    // Wrong CA: verification must refuse.
    let other = read_all(&arg(2));
    cloud_set_tls(&mut made.client, &other, &"localhost");
    let bad = cloud_get(&mut made.client, &"/a");
    println("tls-wrong-ca " + to_string(bad.status)
        + " error " + bad.error);
    // No CA at all: named refusal, no downgrade.
    var bare = cloud_client_from_url(
        &"https://127.0.0.1:{server.port}");
    cloud_configure(&mut bare.client, &"", &"", 0, 10);
    let none = cloud_get(&mut bare.client, &"/a");
    println("tls-no-ca " + to_string(none.status)
        + " error " + none.error);
    return 0;
}}
'''
    try:
        r = probe(td, "cloudtlsprobe", body, ["cloud"],
                  args=(ca_path, other_path))
        out = r.stdout + r.stderr
        check("cloud TLS pooled requests",
              "made true" in out
              and "tls-pool 200 resp1 200 resp2 opened 1 reused 1"
              in out, out[-600:])
        check("cloud TLS wrong CA refused",
              "tls-wrong-ca 0" in out
              and "tls connect failed" in out, out[-600:])
        check("cloud TLS missing CA named",
              "tls-no-ca 0" in out
              and "ca_pem not configured" in out, out[-600:])
        # One pooled TLS connection for both requests, plus
        # the wrong-CA attempt's failed handshake.
        check("cloud TLS server connection count",
              server.connections == 2,
              f"connections={server.connections}")
    finally:
        server.stop()


# ---------------- debugger ----------------

DBG_SOURCE = """struct Inner { x: Int, }
struct Outer { inner: Inner, y: Int, }
fn compute(p: Outer) -> Int {
    var o = Outer { inner: Inner { x: 1 }, y: 2 };
    let r = match o.y {
        2 => {
            let doubled = o.inner.x * 10;
            doubled + p.inner.x
        },
        _ => 0,
    };
    let add = |v: Int| -> Int {
        let base = v + 1;
        return base + r;
    };
    return add(r);
}
fn main() -> Int {
    println(to_string(compute(
        Outer { inner: Inner { x: 5 }, y: 0 })));
    return 0;
}
"""


def debugger_checks(td):
    src = Path(td) / "dbg.yev"
    src.write_text(DBG_SOURCE)
    result = run(
        [str(YEVC), "debug", str(src)],
        stdin="break compute\ncontinue\nset p.inner.x 7\n"
              "break 7\ncontinue\nset o.inner.x 3\nstep\n"
              "break 13\ncontinue\nset v 100\ncontinue\n",
        timeout=120)
    out = result.stdout + result.stderr
    check("debugger set nested param field",
          "p.inner.x = 7 (applies on resume)" in out, out[-600:])
    check("debugger set nested local field in match arm",
          "o.inner.x = 3 (applies on resume)" in out
          and ":7)" in out, out[-600:])
    check("debugger set closure param + step into closure",
          "v = 100 (applies on resume)" in out
          and ":13)" in out, out[-600:])
    # r = 3*10 + 7 = 37; add(37) with v=100 -> 101 + 37 = 138.
    check("debugger set values take effect",
          "compute = 138" in out, out[-600:])

    # DAP setVariable at the compute entry pause.
    proc = subprocess.Popen(
        [str(YEVC), "dap", str(src)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT)
    messages = queue.Queue()

    def reader():
        stream = proc.stdout
        while True:
            headers = b""
            while b"\r\n\r\n" not in headers:
                byte = stream.read(1)
                if not byte:
                    messages.put(None)
                    return
                headers += byte
            length = int(re.search(rb"Content-Length: (\d+)",
                                   headers).group(1))
            body = stream.read(length)
            messages.put(json.loads(body))

    threading.Thread(target=reader, daemon=True).start()
    seq = [0]

    def send(command, arguments=None):
        seq[0] += 1
        payload = json.dumps({
            "seq": seq[0], "type": "request",
            "command": command,
            "arguments": arguments or {}}).encode()
        proc.stdin.write(
            b"Content-Length: " + str(len(payload)).encode()
            + b"\r\n\r\n" + payload)
        proc.stdin.flush()
        return seq[0]

    def wait_for(predicate, timeout=30):
        deadline = time.time() + timeout
        seen = []
        while time.time() < deadline:
            try:
                message = messages.get(
                    timeout=max(0.1, deadline - time.time()))
            except queue.Empty:
                break
            if message is None:
                break
            seen.append(message)
            if predicate(message):
                return message, seen
        return None, seen

    try:
        send("initialize", {"adapterID": "yev"})
        init, _ = wait_for(
            lambda m: m.get("command") == "initialize")
        caps = (init or {}).get("body", {})
        check("dap supportsSetVariable advertised",
              caps.get("supportsSetVariable") is True,
              str(init))
        send("launch", {"program": str(src),
                        "stopOnEntry": True})
        wait_for(lambda m: m.get("command") == "launch")
        send("setFunctionBreakpoints", {
            "breakpoints": [{"name": "compute"}]})
        wait_for(
            lambda m: m.get("command") == "setFunctionBreakpoints")
        send("configurationDone")
        # First stop is the entry pause (main); continue to the
        # compute function breakpoint.
        stopped, _ = wait_for(
            lambda m: m.get("event") == "stopped")
        send("continue", {"threadId": 1})
        stopped, _ = wait_for(
            lambda m: m.get("event") == "stopped")
        check("dap stopped at compute", stopped is not None)
        send("setVariable", {
            "variablesReference": 1, "name": "p.inner.x",
            "value": "7"})
        reply, _ = wait_for(
            lambda m: m.get("command") == "setVariable")
        check("dap setVariable nested field",
              bool(reply) and reply.get("success") is True
              and reply.get("body", {}).get("value") == "7",
              str(reply))
        send("setVariable", {
            "variablesReference": 1, "name": "nope",
            "value": "1"})
        reply2, _ = wait_for(
            lambda m: m.get("command") == "setVariable")
        check("dap setVariable unknown refused",
              bool(reply2) and reply2.get("success") is False,
              str(reply2))
        send("continue", {"threadId": 1})
        # r = 1*10 + 7 = 17; add(17) = 18 + 17 = 35.
        output, seen = wait_for(
            lambda m: m.get("event") in ("exited", "terminated"),
            timeout=30)
        text = json.dumps(seen)
        check("dap setVariable took effect (35)",
              output is not None and "35" in text, text[-600:])
        send("disconnect")
    finally:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first")
        return 2
    with tempfile.TemporaryDirectory() as td:
        std_checks(td)
        http_checks(td)
        cloud_plain_checks(td)
        cloud_tls_checks(td)
        debugger_checks(td)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
