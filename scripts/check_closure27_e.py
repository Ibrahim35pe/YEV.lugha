#!/usr/bin/env python3
"""Closure27 track E checks (Stage 8 remainders).

- Cloud pooled concurrent multiplexing + live mTLS+h2:
  a raw Python TLS server requiring a client certificate
  and speaking just enough HTTP/2 to prove three request
  streams arrive before any response is sent, then
  answers in reverse stream order.
- Debugger generator methods (lazy producer + eager),
  per-thread event identity (trace JSON + DAP threads),
  self/reference-parameter `set`, trace method-exit
  return values (early/tail/`?`/generic), generic
  return-only type parameters, and concrete generic
  value rendering (no `<T>`).

Blocked tracks (yev.net UTS #46/DNSSEC, yev.device/media)
are not attempted; device/phone proof stays last.
No new std units. Sequential by design.
"""
import json
import os
import re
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


def run(cmd, timeout=300, stdin=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin)


def build_and_run(source, td, name, timeout=300):
    src = ROOT / f".closure27-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r, {}
        r = run([str(out)], timeout=timeout)
    finally:
        src.unlink(missing_ok=True)
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            got[key.strip()] = value.strip()
    return r, got


def write_src(td, name, source):
    src = Path(td) / name
    src.write_text(source)
    return src


# ---------------- example + debug_render ----------------

def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure27_e.yev")],
            timeout=300)
    out = r.stdout
    main_tid = re.search(r"main_thread=(\d+)", out)
    worker_tid = re.search(r"worker_thread=(\d+)", out)
    check("example runs", r.returncode == 0,
          out + r.stderr)
    check("example generic rendering concrete",
          "show_int=42" in out
          and 'show_string="hi"' in out
          and 'show_point=Point{x=3, label="a"}' in out
          and "show_list=[1, 2, 3]" in out
          and "show_option=Some(7)" in out
          and 'show_shape=Box(9, "z")' in out
          and "<T>" not in out, out)
    check("example return-only generics + generators",
          "make_len=0" in out and "empty_none=none" in out
          and "lazy_total=33" in out
          and "eager=[20, 22, 24]" in out
          and "describe=gen:15" in out, out)
    check("example per-thread identity differs",
          bool(main_tid and worker_tid)
          and main_tid.group(1) != worker_tid.group(1)
          and "worker_result=36" in out
          and "batch_requests=2" in out, out)


RENDER_SRC = r"""
struct Inner { v: Int }
struct Outer { inner: Inner, name: String }
enum Wrap<T> { Full(T), Empty }
fn show<T>(v: T) -> String { return debug_render(v); }
fn main() -> Int {
    println("nested=" + show(Outer {
        inner: Inner { v: 5 }, name: "n" }));
    println("wrap=" + show(Wrap::Full(9)));
    let empty_wrap: Wrap<Int> = Wrap::Empty;
    println("empty=" + show(empty_wrap));
    let ok_result: Result<Int, String> = Result::Ok(3);
    println("result=" + debug_render(ok_result));
    println("tuple=" + debug_render((1, "two", true)));
    println("list_struct=" + show([Inner { v: 1 },
        Inner { v: 2 }]));
    var xs = [1, 2, 3];
    println("borrowed=" + debug_render(xs));
    println("still_usable=" + to_string(xs.len()));
    return 0;
}
"""


def check_render(td):
    r, got = build_and_run(RENDER_SRC, td, "render27")
    check("debug_render nested/enum/result/tuple/list",
          r.returncode == 0
          and got.get("nested") == 'Outer{inner=Inner{v=5}, name="n"}'
          and got.get("wrap") == "Full(9)"
          and got.get("empty") == "Empty"
          and got.get("result") == "Ok(3)"
          and got.get("tuple") == '(1, "two", true)'
          and got.get("list_struct") == "[Inner{v=1}, Inner{v=2}]",
          str(got) + r.stderr)
    check("debug_render borrows (value still usable)",
          got.get("borrowed") == "[1, 2, 3]"
          and got.get("still_usable") == "3", str(got))


# ---------------- trace: returns/generics/threads ----------------

TRACE_SRC = r"""
struct Counter { n: Int }
impl Counter {
    fn add(self: &mut Counter, x: Int) -> Int {
        if x > 10 { return x; }
        self.n = self.n + x;
        return self.n;
    }
    fn label(self: &Counter) -> String {
        "counter:" + to_string(self.n)
    }
    fn pick<T>(self: &Counter, v: T) -> T { return v; }
    fn checked(self: &Counter, ok: Bool)
        -> Result<Int, String> {
        let v = self.maybe(ok)?;
        return Result::Ok(v + 1);
    }
    fn maybe(self: &Counter, ok: Bool)
        -> Result<Int, String> {
        if ok { return Result::Ok(self.n); }
        return Result::Err("nope");
    }
    lazy generator fn count(self: Counter, n: Int) -> Int {
        var i = 0;
        while i < n {
            yield self.n + i;
            i = i + 1;
        }
        return;
    }
    generator fn doubled(self: &Counter, n: Int) -> Int {
        var i = 0;
        while i < n {
            yield (self.n + i) * 2;
            i = i + 1;
        }
        return;
    }
}
fn identity<T>(v: T) -> T { return v; }
fn make<T>() -> List<T> { return []; }
fn empty<T>() -> Option<T> { return Option::None; }
lazy generator fn ticks(n: Int) -> Int {
    var i = 0;
    while i < n {
        yield i;
        i = i + 1;
    }
    return;
}
fn work(n: Int) -> Int { return n * n; }
fn main() -> Int {
    var c = Counter { n: 1 };
    var total = c.add(5);
    total = total + c.add(20);
    println(c.label());
    println(to_string(c.pick(7)));
    println(c.pick("seven"));
    match c.checked(true) {
        Ok(v) => { total = total + v; },
        Err(e) => { println(e); }
    };
    match c.checked(false) {
        Ok(v) => { total = total + v; },
        Err(e) => { println("err=" + e); }
    };
    println(to_string(identity(42)));
    let xs: List<Int> = make();
    let ys = make::<String>();
    let none: Option<Int> = empty();
    total = total + xs.len() + ys.len();
    match none {
        Some(v) => { total = total + v; },
        None => { total = total + 1; }
    };
    for v in c.count(3) { total = total + v; }
    total = total + c.doubled(2).len();
    for v in ticks(2) { total = total + v; }
    let task = spawn(|| -> Int { return work(6); });
    total = total + task.join();
    println("total=" + to_string(total));
    return 0;
}
"""


def check_trace(td):
    src = write_src(td, "trace27.yev", TRACE_SRC)
    r = run([str(YEVC), "trace", str(src)], timeout=300)
    out = r.stdout
    check("trace runs, result intact",
          r.returncode == 0 and "total=94" in out,
          out + r.stderr)
    check("trace method exit return (early + normal)",
          "< Counter::add = 6" in out
          and "< Counter::add = 20" in out, out)
    check("trace method exit return (tail expression)",
          '< Counter::label = "counter:6"' in out, out)
    check("trace method exit return (? propagation)",
          "< Counter::checked = Ok(7)" in out
          and '< Counter::checked = Err("nope")' in out, out)
    check("trace generic values concrete, no <T>",
          "> identity(v=42)" in out
          and "Counter::pick(self=Counter{n=6}, v=7)" in out
          and 'v="seven"' in out
          and "<T>" not in out, out)
    check("trace return-only generic functions wrap",
          "> make(" in out and "< make = []" in out
          and "> empty(" in out and "< empty = None" in out
          and "not traced" not in out, out)
    check("trace generator methods (lazy producer + eager)",
          out.count("> Counter::count") == 1
          and out.count("< Counter::count") == 1
          and "> Counter::doubled" in out
          and "< Counter::doubled = [12, 14]" in out, out)
    check("trace free lazy generator producer",
          out.count("> ticks") == 1
          and out.count("< ticks") == 1, out)
    # Class generator methods: the class lazy form keeps
    # the eager List body (no producer thread), and the
    # eager form returns a List; both trace with returns.
    class_src = write_src(td, "genclass27.yev", r"""
class Gen {
    start: Int,
    lazy generator fn count(self: Gen, n: Int) -> Int {
        var i = 0;
        while i < n {
            yield self.start + i;
            i = i + 1;
        }
        return;
    }
    generator fn doubled(self: Gen, n: Int) -> Int {
        var i = 0;
        while i < n {
            yield (self.start + i) * 2;
            i = i + 1;
        }
        return;
    }
}
fn main() -> Int {
    let g = Gen { start: 10 };
    var total = 0;
    for v in g.count(3) { total = total + v; }
    println("total=" + to_string(total));
    println(debug_render(g.doubled(2)));
    return 0;
}
""")
    r = run([str(YEVC), "trace", str(class_src)], timeout=300)
    check("trace class generator methods (lazy + eager)",
          r.returncode == 0
          and "> Gen::count(self=Gen{start=10}, n=3)" in r.stdout
          and "< Gen::count = [10, 11, 12]" in r.stdout
          and "< Gen::doubled = [20, 22]" in r.stdout
          and "total=33" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "profile", str(src), "--json"],
            timeout=300)
    try:
        data = json.loads(r.stdout)
        events = data["events"]
    except Exception:  # noqa: BLE001
        events = []
    enters = [e for e in events if e.get("event") == "enter"]
    main_tids = {e["thread_id"] for e in enters
                  if e["fn"] == "main"}
    work_tids = {e["thread_id"] for e in enters
                 if e["fn"] == "work"}
    check("trace JSON per-thread identity",
          len(main_tids) == 1 and len(work_tids) == 1
          and main_tids != work_tids
          and all("thread_id" in e for e in events
                  if e.get("event") in ("enter", "exit")),
          r.stdout[-1000:] + r.stderr)
    exits = {(e["fn"], e.get("return")) for e in events
             if e.get("event") == "exit"}
    check("trace JSON method returns",
          ("Counter::add", "20") in exits
          and ("Counter::checked", 'Err("nope")') in exits,
          str(exits))


# ---------------- debug set: self / reference params ----------------

SET_SRC = r"""
struct Counter { n: Int, name: String }
impl Counter {
    fn bump(self: &mut Counter, x: Int) -> Int {
        self.n = self.n + x;
        return self.n;
    }
    fn total(self: Counter) -> Int { return self.n + 1; }
    fn peek(self: &Counter) -> Int { return self.n; }
}
fn add_to(p: &mut Counter, x: Int) -> Int {
    p.n = p.n + x;
    return p.n;
}
fn bump_ref(x: &mut Int) -> Int {
    var y = x + 1;
    return y;
}
fn main() -> Int {
    var c = Counter { n: 1, name: "c" };
    println("bump=" + to_string(c.bump(1)));
    println("after_bump=" + to_string(c.n));
    println("total=" + to_string(
        Counter { n: 1, name: "c2" }.total()));
    println("add_to=" + to_string(add_to(&mut c, 1)));
    println("after_add=" + to_string(c.n));
    var v = 1;
    println("bump_ref=" + to_string(bump_ref(&mut v)));
    println("caller_v=" + to_string(v));
    println("peek=" + to_string(c.peek()));
    return 0;
}
"""


def debug_session(td, name, source, break_spec, stdin):
    src = write_src(td, name, source)
    return run([str(YEVC), "debug", str(src),
                "--break", break_spec],
               timeout=300, stdin=stdin)


def check_debug_set(td):
    r = debug_session(td, "set27.yev", SET_SRC,
                      "Counter::bump",
                      "set self.n 100\ncontinue\ncontinue\n")
    check("debug set self.n through &mut self writes through",
          r.returncode == 0 and "bump=101" in r.stdout
          and "after_bump=101" in r.stdout
          and "program exited ok" in r.stdout,
          r.stdout + r.stderr)
    r = debug_session(td, "set27.yev", SET_SRC,
                      "Counter::total",
                      "set self.n 41\ncontinue\ncontinue\n")
    check("debug set self.n on owned self (shadow)",
          r.returncode == 0 and "total=42" in r.stdout,
          r.stdout + r.stderr)
    r = debug_session(td, "set27.yev", SET_SRC, "add_to",
                      "set p.n 100\ncontinue\ncontinue\n")
    check("debug set p.n through &mut struct param",
          r.returncode == 0 and "add_to=101" in r.stdout
          and "after_add=101" in r.stdout,
          r.stdout + r.stderr)
    r = debug_session(td, "set27.yev", SET_SRC, "bump_ref",
                      "set x 41\ncontinue\ncontinue\n")
    check("debug set scalar &mut param (shadow, caller intact)",
          r.returncode == 0 and "bump_ref=42" in r.stdout
          and "caller_v=1" in r.stdout,
          r.stdout + r.stderr)
    r = debug_session(td, "set27.yev", SET_SRC,
                      "Counter::peek",
                      "set self.n 999\ncontinue\ncontinue\n")
    check("debug shared &self field stays unsettable",
          r.returncode == 0
          and "is not a mutable" in r.stdout
          and "peek=3" in r.stdout,
          r.stdout + r.stderr)
    # Generator method breakpoint + threads command.
    gen_src = r"""
struct Gen { start: Int }
impl Gen {
    lazy generator fn count(self: Gen, n: Int) -> Int {
        var i = 0;
        while i < n {
            yield self.start + i;
            i = i + 1;
        }
        return;
    }
}
fn work(n: Int) -> Int { return n * n; }
fn main() -> Int {
    let task = spawn(|| -> Int { return work(3); });
    var total = task.join();
    let g = Gen { start: 10 };
    for v in g.count(3) { total = total + v; }
    println("total=" + to_string(total));
    return 0;
}
"""
    r = debug_session(td, "gen27.yev", gen_src, "Gen::count",
                      "threads\nstack\ncontinue\ncontinue\n")
    check("debug breakpoint in lazy generator method",
          r.returncode == 0
          and "paused at Gen::count" in r.stdout
          and "thread " in r.stdout
          and "total=42" in r.stdout
          and "program exited ok" in r.stdout,
          r.stdout + r.stderr)


# ---------------- DAP per-thread ----------------

def dap_send(sock, seq, command, arguments=None):
    body = json.dumps({"seq": seq, "type": "request",
                       "command": command,
                       "arguments": arguments or {}}).encode()
    sock.sendall(b"Content-Length: %d\r\n\r\n" % len(body) + body)


def dap_read(sock, buf):
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("dap socket closed")
        buf += chunk
    head, buf = buf.split(b"\r\n\r\n", 1)
    length = int(head.split(b":")[1].strip())
    while len(buf) < length:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("dap socket closed")
        buf += chunk
    return json.loads(buf[:length]), buf[length:]


def check_dap(td):
    source = (
        "fn work(n: Int) -> Int {\n"
        "    var doubled = n * 2;\n"
        "    return doubled;\n"
        "}\n"
        "fn main() -> Int {\n"
        "    let a = spawn(|| -> Int { return work(21); });\n"
        "    println(to_string(a.join()));\n"
        "    return 0;\n"
        "}\n")
    src = write_src(td, "dap27.yev", source)
    proc = subprocess.Popen(
        [str(YEVC), "dap", str(src), "--listen", "127.0.0.1:0"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)
    try:
        line = proc.stderr.readline()
        check("dap listen announces loopback port",
              "listening on 127.0.0.1:" in line, line)
        port = int(line.split("127.0.0.1:")[1].split()[0])
        sock = socket.create_connection(("127.0.0.1", port),
                                        timeout=60)
        buf = b""
        seq = 0
        events = []

        def request(command, arguments=None):
            nonlocal buf, seq
            seq += 1
            dap_send(sock, seq, command, arguments)
            while True:
                msg, buf = dap_read(sock, buf)
                if msg.get("type") == "event":
                    events.append(msg)
                    continue
                return msg

        def collect_until(names, deadline_s=60):
            nonlocal buf
            deadline = time.time() + deadline_s
            while time.time() < deadline:
                if any(e.get("event") in names for e in events):
                    return True
                sock.settimeout(5)
                try:
                    msg, buf = dap_read(sock, buf)
                except (socket.timeout, TimeoutError):
                    continue
                if msg.get("type") == "event":
                    events.append(msg)
            return any(e.get("event") in names for e in events)

        resp = request("initialize", {"adapterID": "yev"})
        check("dap initialize", resp.get("success") is True,
              str(resp))
        resp = request("launch", {"program": str(src)})
        check("dap launch", resp.get("success") is True,
              str(resp))
        resp = request("setBreakpoints", {
            "source": {"path": str(src)},
            "breakpoints": [{"line": 2}]})
        check("dap setBreakpoints",
              resp.get("success") is True, str(resp))
        resp = request("configurationDone")
        check("dap configurationDone",
              resp.get("success") is True, str(resp))
        stopped = collect_until({"stopped", "terminated"})
        stopped_events = [e for e in events
                          if e.get("event") == "stopped"]
        check("dap stopped on spawned thread",
              stopped and bool(stopped_events)
              and stopped_events[0]["body"]["threadId"] > 1,
              str(events))
        if not stopped_events:
            return
        tid = stopped_events[0]["body"]["threadId"]
        resp = request("threads")
        threads = resp.get("body", {}).get("threads", [])
        check("dap threads lists main + spawned",
              len(threads) >= 2
              and any(t["id"] == tid for t in threads)
              and threads[0]["name"] == "main",
              str(resp))
        resp = request("stackTrace", {"threadId": tid})
        frames = resp.get("body", {}).get("stackFrames", [])
        check("dap stackTrace for spawned thread",
              bool(frames) and frames[0]["name"] == "work",
              str(resp))
        resp = request("continue", {"threadId": tid})
        check("dap continue", resp.get("success") is True,
              str(resp))
        done = collect_until({"terminated"}, deadline_s=60)
        continued = [e for e in events
                     if e.get("event") == "continued"]
        check("dap continued carries thread id + terminated",
              done and bool(continued)
              and continued[0]["body"]["threadId"] == tid,
              str(events))
        request("disconnect")
        sock.close()
    finally:
        if proc.poll() is None:
            proc.kill()


# ---------------- cloud mTLS + h2 multiplexing ----------------

def make_certs(td):
    td = Path(td)

    def sh(*args):
        r = run(["openssl", *args], timeout=120)
        assert r.returncode == 0, r.stderr

    sh("req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "ca.key"), "-out",
       str(td / "ca.pem"), "-days", "2",
       "-subj", "/CN=YevTestCA27")
    for name, subj in (("server", "/CN=localhost"),
                       ("client", "/CN=yev-client27")):
        sh("req", "-newkey", "rsa:2048", "-nodes",
           "-keyout", str(td / f"{name}.key"),
           "-out", str(td / f"{name}.csr"),
           "-subj", subj)
        ext = td / f"{name}.ext"
        ext.write_text(
            "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
            if name == "server" else
            "extendedKeyUsage=clientAuth\n")
        sh("x509", "-req", "-in", str(td / f"{name}.csr"),
           "-CA", str(td / "ca.pem"), "-CAkey",
           str(td / "ca.key"), "-CAcreateserial",
           "-out", str(td / f"{name}.pem"), "-days", "2",
           "-extfile", str(ext))


CLOUD_CLIENT = r'''
import "std/cloud.yev";
fn read_pem(path: &String) -> String {
    match read_file(path) {
        Ok(content) => { return content; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let ca = read_pem(&"__TD__/ca.pem");
    var client = cloud_client_new(&"localhost", __PORT__);
    client.max_retries = 0;
    client.timeout_ms = 15000;
    var configured = true;
    if __MTLS__ {
        let cert = read_pem(&"__TD__/client.pem");
        let key = read_pem(&"__TD__/client.key");
        configured = cloud_set_mtls(&mut client, &ca,
            &"localhost", &cert, &key);
    } else {
        cloud_set_tls(&mut client, &ca, &"localhost");
    }
    println("configured=" + to_string(configured));
    cloud_set_http2(&mut client, true);
    cloud_set_keep_alive(&mut client, true);
    var requests: List<CloudBatchRequest> = [];
    requests.push(cloud_batch_request(&"GET", &"/one", &""));
    requests.push(cloud_batch_request(&"POST", &"/two",
        &"payload"));
    requests.push(cloud_batch_request(&"GET", &"/three",
        &""));
    requests.push(cloud_batch_request(&"BAD METHOD",
        &"/nope", &""));
    var responses = cloud_request_batch(&mut client,
        &requests);
    var i = 0;
    while i < responses.len() {
        println("resp" + to_string(i) + "="
            + to_string(responses[i].status) + ","
            + responses[i].body + "," + responses[i].error);
        i = i + 1;
    }
    println("alpn=" + client.last_alpn);
    println("pool_opened=" + to_string(client.pool_opened));
    println("pool_reused=" + to_string(client.pool_reused));
    println("requests=" + to_string(client.requests));
    cloud_close_pool(&mut client);
    return 0;
}
'''


def h2_frame(payload, frame_type, flags, stream_id):
    return (len(payload).to_bytes(3, "big")
            + bytes([frame_type, flags])
            + stream_id.to_bytes(4, "big") + payload)


class MtlsH2Server(threading.Thread):
    """Raw TLS+h2 peer: requires a client certificate,
    waits until HEADERS for 3 streams have arrived (a
    sequential client would deadlock into the timeout),
    then answers in reverse stream order."""

    def __init__(self, td):
        super().__init__(daemon=True)
        self.td = Path(td)
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET,
                                 socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(5)
        self.port = self.listener.getsockname()[1]
        self.peer_subject = ""
        self.alpn = None
        self.header_streams = []
        self.data_streams = []
        self.connections = 0
        self.error = ""

    def run(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.td / "server.pem",
                            self.td / "server.key")
        ctx.load_verify_locations(cafile=self.td / "ca.pem")
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.set_alpn_protocols(["h2"])
        self.listener.settimeout(60)
        try:
            while True:
                raw, _ = self.listener.accept()
                self.connections += 1
                try:
                    conn = ctx.wrap_socket(raw,
                                           server_side=True)
                except Exception as exc:  # noqa: BLE001
                    # No-cert client: handshake refused.
                    self.error = f"handshake refused: {exc}"
                    raw.close()
                    continue
                self.alpn = conn.selected_alpn_protocol()
                cert = conn.getpeercert()
                self.peer_subject = str(cert.get("subject", ""))
                self.serve_h2(conn)
                conn.close()
        except Exception as exc:  # noqa: BLE001
            if not self.error:
                self.error = str(exc)
        finally:
            self.listener.close()

    def serve_h2(self, conn):
        conn.settimeout(20)
        buf = b""
        # Client preface.
        while len(buf) < 24:
            chunk = conn.recv(65536)
            if not chunk:
                return
            buf += chunk
        assert buf[:24] == b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n", buf[:24]
        buf = buf[24:]
        # Server SETTINGS (empty).
        conn.sendall(h2_frame(b"", 0x4, 0x0, 0))
        streams = []
        deadline = time.time() + 15
        # Closure33-b: batch heads all open before any
        # body is fed (interleaved DATA), so wait for
        # the POST DATA as well as the three HEADERS.
        while (len(streams) < 3
               or not self.data_streams) \
                and time.time() < deadline:
            while len(buf) < 9:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            length = int.from_bytes(buf[:3], "big")
            frame_type = buf[3]
            stream_id = int.from_bytes(buf[5:9], "big") \
                & 0x7fffffff
            while len(buf) < 9 + length:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            payload = buf[9:9 + length]
            buf = buf[9 + length:]
            if frame_type == 0x1:  # HEADERS
                streams.append(stream_id)
                self.header_streams.append(stream_id)
            elif frame_type == 0x0:  # DATA
                self.data_streams.append(
                    (stream_id, payload))
            elif frame_type == 0x4 and not (buf and False):
                pass
            elif frame_type == 0x6:  # PING -> ACK
                conn.sendall(h2_frame(payload, 0x6, 0x1, 0))
        if len(streams) < 3:
            self.error = f"only {len(streams)} streams opened"
            return
        # Answer in reverse stream order: :status 200 is
        # HPACK indexed field 0x88; DATA identifies stream.
        for stream_id in reversed(streams):
            body = f"stream-{stream_id}".encode()
            conn.sendall(h2_frame(b"\x88", 0x1, 0x4,
                                  stream_id))
            conn.sendall(h2_frame(body, 0x0, 0x1, stream_id))
        # Drain until client closes / GOAWAY.
        try:
            while conn.recv(65536):
                pass
        except Exception:  # noqa: BLE001
            pass


def check_cloud(td):
    make_certs(td)
    server = MtlsH2Server(td)
    server.start()
    src = (CLOUD_CLIENT.replace("__TD__", td)
           .replace("__PORT__", str(server.port))
           .replace("__MTLS__", "true"))
    r, got = build_and_run(src, td, "cloud27cli",
                           timeout=120)
    check("cloud mTLS+h2 batch responses in request order",
          got.get("configured") == "true"
          and got.get("resp0") == "200,stream-1,"
          and got.get("resp1") == "200,stream-3,"
          and got.get("resp2") == "200,stream-5,",
          str(got) + r.stderr + server.error)
    check("cloud batch invalid entry fails in its slot",
          got.get("resp3", "").startswith("0,,invalid method")
          and got.get("requests") == "3", str(got))
    check("cloud mTLS+h2 one pooled connection, alpn h2",
          got.get("alpn") == "h2"
          and got.get("pool_opened") == "1"
          and server.alpn == "h2"
          and server.connections == 1,
          str(got) + f" server_alpn={server.alpn} "
          f"conns={server.connections}")
    check("cloud multiplexing: 3 streams before responses",
          server.header_streams == [1, 3, 5]
          and any(sid == 3 and b"payload" in payload
                  for sid, payload in server.data_streams),
          f"headers={server.header_streams} "
          f"data={server.data_streams} err={server.error}")
    check("cloud mTLS client certificate verified by peer",
          "yev-client27" in server.peer_subject,
          server.peer_subject)
    # Negative: no client certificate -> handshake refused,
    # every valid entry fails, nothing is answered.
    src = (CLOUD_CLIENT.replace("__TD__", td)
           .replace("__PORT__", str(server.port))
           .replace("__MTLS__", "false"))
    r, got = build_and_run(src, td, "cloud27nocert",
                           timeout=120)
    check("cloud mTLS without client cert fails",
          got.get("resp0", "200").startswith("0,,")
          and "stream-" not in str(got),
          str(got) + r.stderr)


def main():
    with tempfile.TemporaryDirectory(
            prefix="closure27e-") as td:
        check_example(td)
        check_render(td)
        check_trace(td)
        check_debug_set(td)
        check_dap(td)
        check_cloud(td)
    print(f"closure27-e: {CHECKS - len(FAILURES)}/{CHECKS} "
          f"checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
