#!/usr/bin/env python3
"""Closure batch 33 track B: Cloud enumeration audit
(docs/closure33-b.md).

Live loopback proofs for the three closable tails the
batch-32 audit named, plus the ch.18 decision/state
layer:

- batch retries + redirects round-by-round
  (cloud_request_batch_full) against a threaded
  HTTP/1.1 server: a 500-then-200 entry, same-host
  302/303 redirects, a cross-host redirect refused,
  an invalid entry unsent, a finished entry hit once;
- HTTP/1.1 batch concurrency over several connections
  (cloud_set_batch_parallel) against a barrier server
  that answers nothing until all three requests have
  arrived -- a sequential batch cannot pass;
- interleaved DATA frames for two 100000-byte bodies
  on one pooled h2c connection against a raw frame
  server that replenishes flow-control windows and
  records the DATA stream order: frames must
  interleave streams, neither body may finish before
  the other starts, and both bodies arrive intact;
- content-addressed cache key/path, verified cache
  put/get/miss/corruption-refusal against a dict
  store, build-job transitions with a retry cap, and
  CI verdict aggregation.

No real cloud account, hosted worker, enterprise
cache, or CI service is contacted or claimed.
Blocked tracks (yev.net UTS #46/DNSSEC,
yev.device/yev.media) are not attempted.
"""
import hashlib
import os
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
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


def run_yev(name, source, timeout=180):
    src = ROOT / f".closure33-{name}.yev"
    src.write_text(source)
    try:
        r = subprocess.run(
            [str(YEVC), "run", str(src)],
            capture_output=True, text=True,
            timeout=timeout)
    finally:
        src.unlink(missing_ok=True)
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            got[key.strip()] = value.strip()
    return r, got


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                  handler)
    thread = threading.Thread(
        target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


# ---------- batch_full: retries + redirects ----------

HITS = {}
HITS_LOCK = threading.Lock()


def hit(path):
    with HITS_LOCK:
        HITS[path] = HITS.get(path, 0) + 1
        return HITS[path]


class FullHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length",
                         str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def handle_req(self):
        length = int(self.headers.get(
            "Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        n = hit(self.path)
        if self.path == "/ok":
            self.reply(200, b"ok")
        elif self.path == "/flaky":
            if n == 1:
                self.reply(500, b"boom")
            else:
                self.reply(200, b"recovered")
        elif self.path == "/redir":
            self.reply(302, b"",
                       [("Location", "/target")])
        elif self.path == "/post-redir":
            self.reply(303, b"",
                       [("Location", "/target")])
        elif self.path == "/target":
            self.reply(200, self.command.encode()
                       + b":" + body)
        elif self.path == "/cross":
            self.reply(302, b"", [(
                "Location",
                "http://example.com/elsewhere")])
        else:
            self.reply(404, b"nope")

    do_GET = handle_req
    do_POST = handle_req


FULL_SRC = r'''
import "std/cloud.yev";
fn main() -> Int {
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    cloud_configure(&mut client, &"", &"", 2, 1);
    client.timeout_ms = 10000;
    cloud_set_keep_alive(&mut client, true);
    var requests: List<CloudBatchRequest> = [];
    requests.push(cloud_batch_request(&"GET", &"/ok", &""));
    requests.push(cloud_batch_request(&"GET", &"/flaky", &""));
    requests.push(cloud_batch_request(&"GET", &"/redir", &""));
    requests.push(cloud_batch_request(&"POST",
        &"/post-redir", &"payload"));
    requests.push(cloud_batch_request(&"GET", &"/cross", &""));
    requests.push(cloud_batch_request(&"BAD METHOD",
        &"/nope", &""));
    var responses = cloud_request_batch_full(
        &mut client, &requests, 5);
    var i = 0;
    while i < responses.len() {
        println("resp" + to_string(i) + "="
            + to_string(responses[i].status) + ","
            + responses[i].body + ","
            + to_string(responses[i].attempts) + ","
            + to_string(responses[i].redirects) + ","
            + responses[i].final_path + ","
            + responses[i].error);
        i = i + 1;
    }
    println("requests=" + to_string(client.requests));
    println("retries=" + to_string(client.retries));
    cloud_close_pool(&mut client);
    return 0;
}
'''


def check_batch_full():
    server, port = serve(FullHandler)
    try:
        r, got = run_yev(
            "full", FULL_SRC.replace("__PORT__",
                                     str(port)))
    finally:
        server.shutdown()
    check("batch_full runs", r.returncode == 0,
          r.stdout + r.stderr)
    check("batch_full finished entry once",
          got.get("resp0") == "200,ok,1,0,/ok,"
          and HITS.get("/ok") == 1, str(got))
    check("batch_full retry round recovers 500",
          got.get("resp1")
          == "200,recovered,2,0,/flaky,"
          and HITS.get("/flaky") == 2, str(got))
    check("batch_full follows same-host 302",
          got.get("resp2")
          == "200,GET:,2,1,/target,", str(got))
    check("batch_full 303 turns POST into GET, "
          "body dropped",
          got.get("resp3")
          == "200,GET:,2,1,/target,", str(got))
    check("batch_full refuses cross-host redirect",
          (got.get("resp4") or "").startswith(
              "302,,1,0,/cross,redirect refused"),
          str(got))
    check("batch_full invalid entry unsent",
          got.get("resp5")
          == "0,,0,0,/nope,invalid method"
          and "/nope" not in HITS, str(got))
    check("batch_full counts entries once, retries",
          got.get("requests") == "5"
          and got.get("retries") == "1", str(got))


# ---------- parallel HTTP/1.1 batch ----------

BARRIER = threading.Barrier(3)


class BarrierHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        try:
            BARRIER.wait(timeout=20)
            status, body = 200, b"together"
        except threading.BrokenBarrierError:
            status, body = 500, b"alone"
        self.send_response(status)
        self.send_header("Content-Length",
                         str(len(body)))
        self.end_headers()
        self.wfile.write(body)


PARALLEL_SRC = r'''
import "std/cloud.yev";
fn main() -> Int {
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    client.max_retries = 0;
    client.timeout_ms = 25000;
    cloud_set_keep_alive(&mut client, true);
    cloud_set_batch_parallel(&mut client, 3);
    var requests: List<CloudBatchRequest> = [];
    requests.push(cloud_batch_request(&"GET", &"/a", &""));
    requests.push(cloud_batch_request(&"GET", &"/b", &""));
    requests.push(cloud_batch_request(&"GET", &"/c", &""));
    var responses = cloud_request_batch(
        &mut client, &requests);
    var i = 0;
    while i < responses.len() {
        println("resp" + to_string(i) + "="
            + to_string(responses[i].status) + ","
            + responses[i].body);
        i = i + 1;
    }
    println("pool_opened="
        + to_string(client.pool_opened));
    cloud_close_pool(&mut client);
    return 0;
}
'''


def check_parallel():
    server, port = serve(BarrierHandler)
    try:
        r, got = run_yev(
            "parallel",
            PARALLEL_SRC.replace("__PORT__", str(port)))
    finally:
        server.shutdown()
    check("parallel HTTP/1.1 batch passes barrier",
          r.returncode == 0
          and got.get("resp0") == "200,together"
          and got.get("resp1") == "200,together"
          and got.get("resp2") == "200,together",
          r.stdout + r.stderr)
    check("parallel batch opened worker connections",
          int(got.get("pool_opened", "0")) >= 3,
          str(got))


# ---------- interleaved h2c DATA ----------

def h2_frame(payload, frame_type, flags, stream_id):
    return (len(payload).to_bytes(3, "big")
            + bytes([frame_type, flags])
            + stream_id.to_bytes(4, "big") + payload)


class H2cServer(threading.Thread):
    """Raw h2c peer: records DATA order, replenishes
    windows per DATA frame, answers each stream when
    its END_STREAM arrives."""

    def __init__(self):
        super().__init__(daemon=True)
        self.listener = socket.socket()
        self.listener.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(5)
        self.port = self.listener.getsockname()[1]
        self.data_order = []
        self.bodies = {}
        self.head_streams = []
        self.error = ""

    def run(self):
        try:
            conn, _ = self.listener.accept()
            conn.settimeout(30)
            buf = b""
            while len(buf) < 24:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            assert buf[:24] == \
                b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
            buf = buf[24:]
            conn.sendall(h2_frame(b"", 0x4, 0x0, 0))
            done = set()
            while len(done) < 2:
                while len(buf) < 9:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                length = int.from_bytes(buf[:3], "big")
                ftype, flags = buf[3], buf[4]
                sid = int.from_bytes(buf[5:9], "big") \
                    & 0x7fffffff
                while len(buf) < 9 + length:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                payload = buf[9:9 + length]
                buf = buf[9 + length:]
                if ftype == 0x1:  # HEADERS
                    self.head_streams.append(sid)
                    if flags & 0x1:
                        done.add(sid)
                elif ftype == 0x0:  # DATA
                    self.data_order.append(sid)
                    self.bodies[sid] = \
                        self.bodies.get(sid, b"") + payload
                    inc = len(payload).to_bytes(4, "big")
                    conn.sendall(h2_frame(inc, 0x8, 0, 0))
                    conn.sendall(h2_frame(inc, 0x8, 0, sid))
                    if flags & 0x1:
                        done.add(sid)
                        body = f"done{sid}".encode()
                        # :status 200 = indexed field 8.
                        conn.sendall(h2_frame(
                            b"\x88", 0x1, 0x4, sid))
                        conn.sendall(h2_frame(
                            body, 0x0, 0x1, sid))
                elif ftype == 0x4 and not flags & 0x1:
                    conn.sendall(h2_frame(b"", 0x4, 0x1, 0))
                elif ftype == 0x6 and not flags & 0x1:
                    conn.sendall(h2_frame(
                        payload, 0x6, 0x1, 0))
            conn.close()
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
        finally:
            self.listener.close()


INTERLEAVE_SRC = r'''
import "std/cloud.yev";
fn body_of(ch: &String, n: Int) -> String {
    var out = "";
    var i = 0;
    while i < n {
        out += ch;
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    client.max_retries = 0;
    client.timeout_ms = 25000;
    cloud_set_http2(&mut client, true);
    cloud_set_keep_alive(&mut client, true);
    var requests: List<CloudBatchRequest> = [];
    requests.push(cloud_batch_request(&"POST",
        &"/big-a", &body_of(&"a", 100000)));
    requests.push(cloud_batch_request(&"POST",
        &"/big-b", &body_of(&"b", 100000)));
    var responses = cloud_request_batch(
        &mut client, &requests);
    var i = 0;
    while i < responses.len() {
        println("resp" + to_string(i) + "="
            + to_string(responses[i].status) + ","
            + responses[i].body + ","
            + responses[i].error);
        i = i + 1;
    }
    println("alpn=" + client.last_alpn);
    cloud_close_pool(&mut client);
    return 0;
}
'''


def check_interleave():
    server = H2cServer()
    server.start()
    r, got = run_yev(
        "interleave",
        INTERLEAVE_SRC.replace("__PORT__",
                               str(server.port)))
    server.join(timeout=10)
    check("interleaved batch responses",
          r.returncode == 0
          and got.get("resp0") == "200,done1,"
          and got.get("resp1") == "200,done3,"
          and got.get("alpn") == "h2c",
          r.stdout + r.stderr + server.error)
    order = server.data_order
    max_run = 0
    run_len = 0
    prev = None
    for sid in order:
        run_len = run_len + 1 if sid == prev else 1
        prev = sid
        max_run = max(max_run, run_len)
    # Chunk-by-chunk interleaving: both streams feed
    # from the start and neither monopolises the
    # connection (strict frame alternation would mean
    # waiting for a window grant after every frame).
    check("DATA frames interleave streams",
          len(order) >= 8
          and set(order[:4]) == {1, 3}
          and max_run <= 3
          and order.count(1) >= 4
          and order.count(3) >= 4,
          str(order))
    check("both large bodies arrive intact",
          server.bodies.get(1) == b"a" * 100000
          and server.bodies.get(3) == b"b" * 100000,
          str({k: len(v)
               for k, v in server.bodies.items()}))
    check("both heads precede DATA completion",
          server.head_streams[:2] == [1, 3],
          str(server.head_streams))


# ---------- cache / job / CI ----------

STORE = {}
STORE_LOCK = threading.Lock()


class StoreHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Length",
                         str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_PUT(self):
        length = int(self.headers.get(
            "Content-Length") or 0)
        body = self.rfile.read(length)
        with STORE_LOCK:
            STORE[self.path] = body
        self.reply(201)

    def do_GET(self):
        with STORE_LOCK:
            body = STORE.get(self.path)
        if body is None:
            self.reply(404, b"miss")
        else:
            self.reply(200, body)


LOGIC_SRC = r'''
import "std/cloud.yev";
fn main() -> Int {
    let da = sha256_hex(&"source-a");
    let db = sha256_hex(&"source-b");
    let key1 = cloud_cache_key(&"yevc-1", &"app",
        &["b.yev", "a.yev"],
        &[db.slice(0, 64), da.slice(0, 64)]);
    let key2 = cloud_cache_key(&"yevc-1", &"app",
        &["a.yev", "b.yev"],
        &[da.slice(0, 64), db.slice(0, 64)]);
    let key3 = cloud_cache_key(&"yevc-2", &"app",
        &["a.yev", "b.yev"],
        &[da.slice(0, 64), db.slice(0, 64)]);
    println("key_invariant="
        + to_string(key1 == key2 && key1.len() == 64));
    println("key_tool_sensitive="
        + to_string(key1 != key3));
    println("key_dup_refused=" + to_string(
        cloud_cache_key(&"t", &"app",
            &["a.yev", "a.yev"],
            &[da.slice(0, 64), da.slice(0, 64)])
            .len() == 0));
    println("key_bad_digest_refused=" + to_string(
        cloud_cache_key(&"t", &"app", &["a.yev"],
            &["xyz"]).len() == 0));
    println("path_bad_prefix=" + to_string(
        cloud_cache_object_path(&"cache", &key1)
            .len() == 0));
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    client.max_retries = 0;
    client.timeout_ms = 10000;
    let put = cloud_cache_put(&mut client, &"/cache",
        &key1, &"artifact-bytes");
    println("put_ok=" + to_string(put.ok));
    println("put_digest=" + put.digest);
    let got = cloud_cache_get(&mut client, &"/cache",
        &key1, &put.digest);
    println("get_hit=" + to_string(got.ok && got.hit
        && got.body == "artifact-bytes"));
    let miss = cloud_cache_get(&mut client, &"/cache",
        &key3, &"");
    println("get_miss=" + to_string(miss.ok
        && !miss.hit && miss.status == 404));
    let wrong = cloud_cache_get(&mut client, &"/cache",
        &key1, &da);
    println("get_corrupt_refused=" + to_string(
        !wrong.ok && wrong.body.len() == 0));
    var job = cloud_build_job_new(&"app", &key1, 1);
    println("job_id_len=" + to_string(job.id.len()));
    println("job_illegal_skip=" + to_string(
        !cloud_build_job_transition(&mut job,
            CLOUD_JOB_SUCCEEDED)));
    println("job_run=" + to_string(
        cloud_build_job_transition(&mut job,
            CLOUD_JOB_RUNNING)
        && job.attempt == 1));
    println("job_fail=" + to_string(
        cloud_build_job_transition(&mut job,
            CLOUD_JOB_FAILED)));
    println("job_retry_cap=" + to_string(
        !cloud_build_job_retryable(&job)
        && !cloud_build_job_transition(&mut job,
            CLOUD_JOB_QUEUED)));
    println("ci_passed=" + cloud_ci_verdict(
        &[CLOUD_JOB_SUCCEEDED, CLOUD_JOB_FAILED],
        &[true, false]));
    println("ci_failed=" + cloud_ci_verdict(
        &[CLOUD_JOB_SUCCEEDED, CLOUD_JOB_FAILED],
        &[true, true]));
    println("ci_pending=" + cloud_ci_verdict(
        &[CLOUD_JOB_SUCCEEDED, CLOUD_JOB_RUNNING],
        &[true, true]));
    println("ci_cancelled=" + cloud_ci_verdict(
        &[CLOUD_JOB_CANCELLED], &[true]));
    println("ci_invalid=" + cloud_ci_verdict(
        &[99], &[true]));
    return 0;
}
'''


def check_logic():
    server, port = serve(StoreHandler)
    try:
        r, got = run_yev(
            "logic",
            LOGIC_SRC.replace("__PORT__", str(port)))
    finally:
        server.shutdown()
    check("cache/job/CI program runs",
          r.returncode == 0, r.stdout + r.stderr)
    for key in ("key_invariant", "key_tool_sensitive",
                "key_dup_refused",
                "key_bad_digest_refused",
                "path_bad_prefix", "put_ok", "get_hit",
                "get_miss", "get_corrupt_refused",
                "job_illegal_skip", "job_run", "job_fail",
                "job_retry_cap"):
        check(f"logic {key}", got.get(key) == "true",
              str(got))
    check("cache put digest is sha256 of body",
          got.get("put_digest") == hashlib.sha256(
              b"artifact-bytes").hexdigest(), str(got))
    check("job id present", got.get("job_id_len")
          == "32", str(got))
    check("CI verdicts",
          got.get("ci_passed") == "passed"
          and got.get("ci_failed") == "failed"
          and got.get("ci_pending") == "pending"
          and got.get("ci_cancelled") == "cancelled"
          and got.get("ci_invalid") == "invalid",
          str(got))
    stored = list(STORE.values())
    check("store holds the put object",
          stored == [b"artifact-bytes"], str(STORE))


def check_static():
    units = list((ROOT / "std").glob("*.yev"))
    check("118 std units, none added",
          len(units) == 118, str(len(units)))
    cloud = (ROOT / "std" / "cloud.yev").read_text()
    http2 = (ROOT / "std" / "http2.yev").read_text()
    for name in ("cloud_request_batch_full",
                 "cloud_set_batch_parallel",
                 "cloud_cache_key", "cloud_cache_get",
                 "cloud_cache_put",
                 "cloud_build_job_transition",
                 "cloud_ci_verdict"):
        check(f"cloud surface {name}",
              f"fn {name}" in cloud)
    for name in ("http2_client_open_request_head",
                 "http2_client_try_send_body",
                 "http2_client_pump"):
        check(f"http2 surface {name}",
              f"fn {name}" in http2)
    doc = ROOT / "docs" / "closure33-b.md"
    check("closure33-b doc exists", doc.exists())
    if doc.exists():
        text = doc.read_text()
        check("doc recommends counter (3) partial",
              "(3) partial" in text)
        check("doc names no hosted claim",
              "No hosted" in text
              or "no hosted" in text)


def check_example():
    r = subprocess.run(
        [str(YEVC), "run",
         str(ROOT / "examples" / "closure33_b.yev")],
        capture_output=True, text=True, timeout=180)
    check("example runs as documented",
          r.returncode == 0
          and "key_order_invariant=true" in r.stdout
          and "ci_verdict=passed" in r.stdout,
          r.stdout + r.stderr)


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; "
              "cargo build --release first")
        return 1
    check_static()
    check_example()
    check_batch_full()
    check_parallel()
    check_interleave()
    check_logic()
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
