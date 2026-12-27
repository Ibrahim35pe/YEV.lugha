#!/usr/bin/env python3
"""Closure batch 16 track C checks (stages 8-11 remainders).

- Stage 8 cloud HTTP/2: opt-in ALPN h2 against the real
  https_serve_dynamic server (IPC host in this script),
  HTTP/1.1 ALPN fallback against a Python ssl server.
- Stage 8 debugger/DAP: methods are debuggable (function
  breakpoint Counter::add, set on a parameter), generic and
  async free functions trace/debug, pattern bindings are
  settable; DAP setFunctionBreakpoints on a method.
- Stage 9 formatter: before-comma and pattern comments stay
  in place, long operator chains wrap to width, idempotent.
- Stage 9 packages: [target.*.dev-dependencies] parse /
  validate / host-select, CLI --features dep/feature and
  weak dep?/feature against a local registry.
- Stage 10 regex: byte-mode captures through the (?-u)
  dispatcher vs Python re on bytes.
- Stage 10 kv: conditional multi-key batch vs a Python
  model, contended-lock failure.
- Stages 10-11 Android/biometric/photo/media/mobile/sort:
  decision-layer matrix + evidence probes (device proof
  last; parallel sort reclassified by evidence).
- Stage 11 Studio: drag-reparent UI logic served, designer
  reparent op over HTTP incl. cycle refusal.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is last.
No new std units.
"""
import fcntl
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
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
STUDIO = ROOT / "studio" / "target" / "release" / "yev-studio"
if not STUDIO.exists():
    STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"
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


def run(cmd, timeout=300, stdin=None, env=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin,
                          env=full_env)


def build_and_run(source, td, name, timeout=300):
    src = ROOT / f".closure16-{name}.yev"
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
            got[key] = value
    return r, got


def build_only(source, td, name):
    src = ROOT / f".closure16-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
    finally:
        src.unlink(missing_ok=True)
    return r, out


# ---------------- formatter ----------------

FMT_SRC = """\
fn add(a: Int /* first */, b: Int) -> Int { return a + b; }
fn main() -> Int {
    let xs = [1 /* one */, 2, 3];
    let o: Option<Int> = Option::Some(4);
    var total = 0;
    total = match o {
        Some(v) /* inner */ => v,
        None => 0
    };
    if let Some(w) /* w */ = o { total = total + w; }
    var Some(z) /* z */ = o else { return 1; };
    let long_value = 111111111 + 222222222 + 333333333 + 444444444 + 555555555 + 666666666 + 777777777 + 888888888;
    println(to_string(add(10 /* ten */, xs[0]) + total + z + long_value));
    return 0;
}
"""


def check_fmt(td):
    src = Path(td) / "fmt.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)], timeout=60)
    once = r.stdout
    kept = ["fn add(a: Int /* first */, b: Int)",
            "[1 /* one */, 2, 3]",
            "add(10 /* ten */, xs[0])",
            "Some(v) /* inner */ =>",
            "if let Some(w) /* w */ = o",
            "var Some(z) /* z */ = o else"]
    missing = [k for k in kept if k not in once]
    check("fmt before-comma and pattern comments stay in place",
          r.returncode == 0 and not missing,
          f"missing={missing} out={once!r} err={r.stderr}")
    check("fmt long operator chain wraps to width",
          all(len(line) <= 100 for line in once.splitlines())
          and "\n        + " in once, once)
    src2 = Path(td) / "fmt2.yev"
    src2.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src2)], timeout=60)
    check("fmt idempotent", r2.stdout == once)
    r3 = run([str(YEVC), "run", str(src2)], timeout=180)
    check("fmt output runs identically",
          r3.returncode == 0
          and r3.stdout.strip() == "4000000019",
          f"rc={r3.returncode} out={r3.stdout!r} err={r3.stderr}")


# ---------------- debugger / DAP ----------------

DBG_SRC = """\
class Counter {
    value: Int,
    fn add(self: &mut Self, n: Int) -> Int {
        var doubled = n * 2;
        self.value = self.value + doubled;
        return self.value;
    }
}
fn identity<T>(v: T) -> T { return v; }
fn later(n: Int) async -> Int { return n + 1; }
fn main() -> Int {
    var c = Counter { value: 10 };
    let a = c.add(5);
    let b = identity(7);
    let d = later(20).join();
    let o: Option<Int> = Option::Some(4);
    var total = 0;
    total = match o {
        Some(v) => v + 1,
        None => 0
    };
    println(to_string(a + b + d + total));
    return 0;
}
"""


def check_debugger(td):
    src = Path(td) / "dbg.yev"
    src.write_text(DBG_SRC)
    r = run([str(YEVC), "trace", str(src)], timeout=180)
    check("trace generic and async functions, right result",
          r.returncode == 0 and "identity(v=7)" in r.stdout
          and "later(n=20)" in r.stdout
          and "< later = 21" in r.stdout
          and "\n  53\n" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")
    # Closure27-e: methods trace with return values and
    # generic values render concretely.
    check("trace methods with return value (closure27-e)",
          "> Counter::add(self=Counter{value=10}, n=5)"
          in r.stdout and "< Counter::add = 20" in r.stdout,
          r.stdout)
    r = run([str(YEVC), "debug", str(src),
             "--break", "Counter::add"], timeout=180,
            stdin="set n 100\ncontinue\ncontinue\n")
    check("debug method breakpoint + set parameter",
          r.returncode == 0
          and "paused at Counter::add" in r.stdout
          and "\n  243\n" in r.stdout
          and "program exited ok" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")
    r = run([str(YEVC), "debug", str(src), "--break", "19"],
            timeout=180,
            stdin="locals\nset v 40\ncontinue\ncontinue\n")
    check("debug pattern binding in locals and settable",
          r.returncode == 0 and "v=4" in r.stdout
          and "89\n" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")
    check_dap_method(src)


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


def check_dap_method(src):
    proc = subprocess.Popen(
        [str(YEVC), "dap", str(src), "--listen", "127.0.0.1:0"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stderr.readline()
        port = int(line.split("127.0.0.1:")[1].split()[0])
        sock = socket.create_connection(("127.0.0.1", port),
                                        timeout=30)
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

        def wait_event(name, timeout=60):
            nonlocal buf
            if any(e.get("event") == name for e in events):
                return True
            deadline = time.time() + timeout
            while time.time() < deadline:
                sock.settimeout(5)
                try:
                    msg, buf = dap_read(sock, buf)
                except (socket.timeout, TimeoutError):
                    continue
                if msg.get("type") == "event":
                    events.append(msg)
                    if msg.get("event") == name:
                        return True
            return False

        resp = request("initialize", {"adapterID": "yev"})
        check("dap initialize", resp.get("success") is True,
              str(resp))
        resp = request("launch", {"program": str(src)})
        check("dap launch", resp.get("success") is True, str(resp))
        resp = request("setFunctionBreakpoints", {
            "breakpoints": [{"name": "Counter::add"}]})
        check("dap setFunctionBreakpoints on method",
              resp.get("success") is True, str(resp))
        resp = request("configurationDone")
        check("dap configurationDone",
              resp.get("success") is True, str(resp))
        check("dap stopped at method breakpoint",
              wait_event("stopped"), str(events)[:500])
        resp = request("stackTrace", {"threadId": 1})
        frames = resp.get("body", {}).get("stackFrames", [])
        check("dap stackTrace shows method frame",
              resp.get("success") is True
              and any(f.get("name") == "Counter::add"
                      for f in frames),
              str(resp)[:500])
        request("continue", {"threadId": 1})
        check("dap program terminated",
              wait_event("terminated"), str(events)[-500:])
        output = "".join(
            e["body"].get("output", "") for e in events
            if e.get("event") == "output")
        check("dap program output", "53" in output, output)
        request("disconnect")
        sock.close()
        proc.wait(timeout=30)
        check("dap adapter exits clean", proc.returncode == 0,
              str(proc.returncode))
    finally:
        if proc.poll() is None:
            proc.kill()


# ---------------- packages ----------------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_lib(base, name, version, body, deps="", extra=""):
    write(base / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          f'entry = "src/lib.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/lib.yev", body)


def make_app(base, deps, main, extra=""):
    write(base / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          f'entry = "src/main.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/main.yev", main)
    if (base / "yev.lock").exists():
        (base / "yev.lock").unlink()


def check_packages(td):
    tmp = Path(td) / "pkg"
    tmp.mkdir()
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    def publish(name, version, body, deps="", extra=""):
        lib = tmp / "lib"
        make_lib(lib, name, version, body, deps=deps, extra=extra)
        r = run([str(YEVC), "publish", str(lib),
                 str(tmp / "registry")], env=env)
        assert r.returncode == 0, r.stdout + r.stderr

    publish("deep", "1.0.0",
            "fn deep_val() -> Int { return 7; }\n")
    publish("optlib", "1.0.0",
            'import "pkg:deep";\n'
            "fn opt_val() -> Int { return deep_val(); }\n",
            deps='deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["dep:deep"]\n')
    # CLI strong dep/feature enables optional dep + feature.
    make_app(app, 'optlib = { version = "^1.0.0", '
                  'optional = true }\n',
             'import "pkg:optlib";\n'
             "fn main() -> Int { println(opt_val()); "
             "return 0; }\n",
             extra='\n[features]\ndefault = []\n')
    r = run([str(YEVC), "build", str(app),
             "--features", "optlib/extra"], env=env)
    out = run([str(app / "build/app")]) if r.returncode == 0 else None
    lock = (app / "yev.lock").read_text() \
        if (app / "yev.lock").exists() else ""
    check("pkg CLI --features dep/feature enables dep+feature",
          out is not None and out.stdout == "7\n"
          and 'dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    # CLI weak dep?/feature alone enables nothing.
    make_app(app, 'optlib = { version = "^1.0.0", '
                  'optional = true }\n',
             "fn main() -> Int { println(0); return 0; }\n",
             extra='\n[features]\ndefault = []\n')
    r = run([str(YEVC), "build", str(app),
             "--features", "optlib?/extra"], env=env)
    lock = (app / "yev.lock").read_text() \
        if (app / "yev.lock").exists() else ""
    check("pkg CLI weak dep?/feature alone enables nothing",
          r.returncode == 0 and "optlib" not in lock
          and "deep" not in lock, r.stdout + r.stderr + lock)
    # Unknown dependency in CLI dep/feature refused by name.
    r = run([str(YEVC), "build", str(app),
             "--features", "nope/extra"], env=env)
    check("pkg CLI dep/feature unknown dep refused by name",
          r.returncode != 0 and "nope" in r.stderr,
          r.stdout + r.stderr)
    # [target.*.dev-dependencies]: host + non-host parse,
    # dev deps stay out of the normal build/lock.
    make_app(app, "",
             "fn main() -> Int { println(1); return 0; }\n",
             extra="\n[dev-dependencies]\n"
                   'plaindev = "^1.0.0"\n'
                   "[target.'cfg(unix)'.dev-dependencies]\n"
                   'unixdev = "^2.0.0"\n'
                   "[target.windows.dev-dependencies]\n"
                   'winedev = { version = "^3.0.0" }\n')
    r = run([str(YEVC), "build", str(app)], env=env)
    lock = (app / "yev.lock").read_text() \
        if (app / "yev.lock").exists() else ""
    check("pkg target dev-dependencies parse, excluded from build",
          r.returncode == 0 and "plaindev" not in lock
          and "unixdev" not in lock and "winedev" not in lock,
          r.stdout + r.stderr + lock)
    # Duplicate across plain + host target dev sections.
    make_app(app, "",
             "fn main() -> Int { return 0; }\n",
             extra="\n[dev-dependencies]\n"
                   'dupdev = "^1.0.0"\n'
                   "[target.'cfg(unix)'.dev-dependencies]\n"
                   'dupdev = "^2.0.0"\n')
    r = run([str(YEVC), "build", str(app)], env=env)
    check("pkg duplicate target dev-dependency refused",
          r.returncode != 0 and "dupdev" in r.stderr,
          r.stdout + r.stderr)
    # Unknown target refused by name.
    make_app(app, "",
             "fn main() -> Int { return 0; }\n",
             extra="\n[target.plan9.dev-dependencies]\n"
                   'xdev = "^1.0.0"\n')
    r = run([str(YEVC), "build", str(app)], env=env)
    check("pkg unknown target dev-dependency refused by name",
          r.returncode != 0 and "plan9" in r.stderr,
          r.stdout + r.stderr)


# ---------------- cloud HTTP/2 ----------------

def make_certs(td):
    td = Path(td)

    def sh(*args):
        r = run(["openssl", *args], timeout=120)
        assert r.returncode == 0, r.stderr

    sh("req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "ca.key"), "-out", str(td / "ca.pem"),
       "-days", "2", "-subj", "/CN=YevTestCA")
    sh("req", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "server.key"),
       "-out", str(td / "server.csr"), "-subj", "/CN=localhost")
    ext = td / "server.ext"
    ext.write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    sh("x509", "-req", "-in", str(td / "server.csr"),
       "-CA", str(td / "ca.pem"), "-CAkey", str(td / "ca.key"),
       "-CAcreateserial", "-out", str(td / "server.pem"),
       "-days", "2", "-extfile", str(ext))


CLOUD_SERVER = r'''
import "std/https.yev";
fn read_pem(path: &String) -> String {
    match read_file(path) {
        Ok(content) => { return content; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let cert = read_pem(&"__TD__/server.pem");
    let key = read_pem(&"__TD__/server.key");
    let served = https_serve_dynamic(__PORT__, &"__IPC__",
                                     &cert, &key, 1);
    match served {
        Ok(n) => { println("served=" + to_string(n)); },
        Err(e) => { println("serve_error=" + e); }
    };
    return 0;
}
'''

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
    let url = "https://localhost:__PORT__";
    var made = cloud_client_from_url_tls(&url, &ca);
    var client = made.client;
    client.max_retries = 0;
    cloud_set_http2(&mut client, true);
    cloud_set_keep_alive(&mut client, true);
    var resp = cloud_get(&mut client, &"__PATH__");
    println("ok=" + to_string(resp.ok));
    println("status=" + to_string(resp.status));
    println("body=" + resp.body);
    println("alpn=" + client.last_alpn);
    println("pool_opened=" + to_string(client.pool_opened));
    return 0;
}
'''


def ipc_host(ipc_dir, seen, stop):
    ipc = Path(ipc_dir)
    while not stop.is_set():
        for ready in sorted(ipc.glob("req-*.ready")):
            seq = ready.name[len("req-"):-len(".ready")]
            req_bin = ipc / f"req-{seq}.bin"
            try:
                raw = req_bin.read_bytes()
            except OSError:
                continue
            seen.append(raw)
            body = b"hello-h2"
            resp = (b"HTTP/1.1 200 OK\r\nContent-Length: "
                    + str(len(body)).encode()
                    + b"\r\nContent-Type: text/plain\r\n\r\n"
                    + body)
            tmp = ipc / f"resp-{seq}.bin.tmp"
            tmp.write_bytes(resp)
            tmp.rename(ipc / f"resp-{seq}.bin")
            ready_tmp = ipc / f"resp-{seq}.ready.tmp"
            ready_tmp.write_text(f"{seq} {len(resp)}")
            ready_tmp.rename(ipc / f"resp-{seq}.ready")
            ready.unlink(missing_ok=True)
            req_bin.unlink(missing_ok=True)
        time.sleep(0.02)


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def check_cloud(td):
    make_certs(td)
    ipc = Path(td) / "ipc"
    ipc.mkdir()
    port = free_port()
    server_src = (CLOUD_SERVER.replace("__TD__", td)
                  .replace("__IPC__", str(ipc))
                  .replace("__PORT__", str(port)))
    r, server_bin = build_only(server_src, td, "cloud16srv")
    check("cloud h2 server builds", r.returncode == 0,
          r.stderr[-1000:])
    if r.returncode != 0:
        return
    seen = []
    stop = threading.Event()
    host = threading.Thread(target=ipc_host,
                            args=(str(ipc), seen, stop),
                            daemon=True)
    host.start()
    server = subprocess.Popen([str(server_bin)],
                              stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(1.0)
        client_src = (CLOUD_CLIENT.replace("__TD__", td)
                      .replace("__PORT__", str(port))
                      .replace("__PATH__", "/h2"))
        r, got = build_and_run(client_src, td, "cloud16cli")
        server.wait(timeout=60)
    finally:
        stop.set()
        if server.poll() is None:
            server.kill()
    check("cloud h2 request succeeds over negotiated h2",
          got.get("ok") == "true" and got.get("status") == "200"
          and got.get("body") == "hello-h2"
          and got.get("alpn") == "h2", str(got) + r.stderr)
    # Closure27-e: pooled h2 is the multiplexing pool, so
    # the first keep-alive h2 request opens one pooled
    # connection (previously h2 never pooled).
    check("cloud h2 pools one connection (closure27-e)",
          got.get("pool_opened") == "1", str(got))
    check("cloud h2 request reached host IPC",
          len(seen) == 1 and seen[0].startswith(b"GET /h2 "),
          str(seen)[:300])

    # Fallback: Python ssl server offering only http/1.1.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(Path(td) / "server.pem",
                        Path(td) / "server.key")
    ctx.set_alpn_protocols(["http/1.1"])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    fb_port = listener.getsockname()[1]
    negotiated = []

    def serve_once():
        raw, _ = listener.accept()
        conn = ctx.wrap_socket(raw, server_side=True)
        negotiated.append(conn.selected_alpn_protocol())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf += chunk
        body = b"hello-h1"
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: "
                     + str(len(body)).encode()
                     + b"\r\nConnection: close\r\n\r\n" + body)
        conn.close()
        listener.close()

    thread = threading.Thread(target=serve_once, daemon=True)
    thread.start()
    client_src = (CLOUD_CLIENT.replace("__TD__", td)
                  .replace("__PORT__", str(fb_port))
                  .replace("__PATH__", "/h1"))
    r, got = build_and_run(client_src, td, "cloud16fb")
    thread.join(timeout=10)
    check("cloud h2 opt-in falls back to http/1.1 ALPN",
          got.get("ok") == "true" and got.get("body") == "hello-h1"
          and got.get("alpn") == "http/1.1"
          and negotiated == ["http/1.1"],
          str(got) + str(negotiated) + r.stderr)


# ---------------- regex / kv / decisions ----------------

REGEX_PROBE = r'''
import "std/regex_closure11.yev";
fn caps_str(caps: Option<List<Int>>) -> String {
    match caps {
        Some(xs) => {
            var out = "";
            var i = 0;
            while i < xs.len() {
                if i > 0 { out += ","; }
                out += to_string(xs[i]);
                i = i + 1;
            }
            return out;
        },
        None => { return "none"; }
    };
}
fn main() -> Int {
    let r1 = regex11_compile(&"(?-u)([a-z]+)-([0-9]+)");
    println("c1=" + caps_str(
        regex11_captures(&r1, &"xx abc-123 yy")));
    let r2 = regex11_compile(&"(?-u)(ab){2,3}");
    println("c2=" + caps_str(
        regex11_captures(&r2, &"zababab")));
    let r3 = regex11_compile(&"(?-u)(a)|(b)");
    println("c3=" + caps_str(regex11_captures(&r3, &"b")));
    var text = "id=";
    text += byte_string(255);
    text += "-42";
    let r4 = regex11_compile(&"(?-u)(.)-([0-9]+)");
    println("c4=" + caps_str(regex11_captures(&r4, &text)));
    let r5 = regex11_compile(&"([a-z]+)-([0-9]+)");
    println("c5=" + caps_str(
        regex11_captures(&r5, &"abc-123")));
    let r6 = regex11_compile(&"(?-u)([");
    println("c6=" + caps_str(regex11_captures(&r6, &"x")));
    println("groups=" + to_string(regex11_group_count(&r1)));
    return 0;
}
'''


def py_caps(pattern, text):
    m = re.search(pattern, text)
    if m is None:
        return "none"
    spans = []
    for i in range(m.re.groups + 1):
        spans.extend(m.span(i))
    return ",".join(str(s) for s in spans)


def check_regex(td):
    r, got = build_and_run(REGEX_PROBE, td, "regex16")
    check("regex probe runs", r.returncode == 0, r.stderr[-1000:])
    expected = {
        "c1": py_caps(rb"([a-z]+)-([0-9]+)", b"xx abc-123 yy"),
        "c2": py_caps(rb"(ab){2,3}", b"zababab"),
        "c3": py_caps(rb"(a)|(b)", b"b"),
        "c4": py_caps(rb"(.)-([0-9]+)", b"id=\xff-42"),
        "c5": py_caps(rb"([a-z]+)-([0-9]+)", b"abc-123"),
        "c6": "none",
        "groups": "2",
    }
    for key, want in expected.items():
        check(f"regex byte captures {key}={want} (Python re)",
              got.get(key) == want, str(got))


KV_PROBE = r'''
import "std/kv.yev";
fn main() -> Int {
    let path = "__PATH__";
    kv_put(&path, &"a", &"1");
    kv_put(&path, &"b", &"2");
    let expected: List<KvExpectation> = [
        KvExpectation { key: "a",
                        value: Option::Some("1") },
        KvExpectation { key: "c", value: Option::None }
    ];
    let puts: List<KvPair> = [
        KvPair { key: "a", value: "10" },
        KvPair { key: "c", value: "3" }
    ];
    println("apply=" + to_string(
        kv_apply_batch_if(&path, &expected, &puts, &["b"])));
    println("a=" + kv_get(&path, &"a"));
    println("b_has=" + to_string(kv_has(&path, &"b")));
    println("c=" + kv_get(&path, &"c"));
    // Stale expectation: nothing changes.
    println("stale=" + to_string(
        kv_apply_batch_if(&path, &expected, &puts, &[])));
    println("a_after_stale=" + kv_get(&path, &"a"));
    // Duplicate expectation key refused.
    let dup: List<KvExpectation> = [
        KvExpectation { key: "a",
                        value: Option::Some("10") },
        KvExpectation { key: "a",
                        value: Option::Some("10") }
    ];
    println("dup=" + to_string(
        kv_apply_batch_if(&path, &dup, &puts, &[])));
    // Absent-expectation failure leaves store unchanged.
    let absent: List<KvExpectation> = [
        KvExpectation { key: "a", value: Option::None }
    ];
    println("absent_fail=" + to_string(
        kv_apply_batch_if(&path, &absent, &puts, &["c"])));
    println("c_after=" + kv_get(&path, &"c"));
    return 0;
}
'''

KV_LOCK_PROBE = r'''
import "std/kv.yev";
fn main() -> Int {
    let path = "__PATH__";
    let expected: List<KvExpectation> = [
        KvExpectation { key: "a",
                        value: Option::Some("10") }
    ];
    let puts: List<KvPair> = [
        KvPair { key: "a", value: "11" }
    ];
    println("apply=" + to_string(
        kv_apply_batch_if(&path, &expected, &puts, &[])));
    println("a=" + kv_get(&path, &"a"));
    return 0;
}
'''


def check_kv(td):
    path = str(Path(td) / "batch.kv")
    r, got = build_and_run(KV_PROBE.replace("__PATH__", path),
                           td, "kv16")
    check("kv probe runs", r.returncode == 0, r.stderr[-1000:])
    expected = {"apply": "true", "a": "10", "b_has": "false",
                "c": "3", "stale": "false",
                "a_after_stale": "10", "dup": "false",
                "absent_fail": "false", "c_after": "3"}
    for key, want in expected.items():
        check(f"kv conditional batch {key}={want}",
              got.get(key) == want, str(got))
    lock_fh = open(path + ".lock", "a+")
    fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        r, got = build_and_run(
            KV_LOCK_PROBE.replace("__PATH__", path), td, "kv16lock")
    finally:
        fcntl.flock(lock_fh, fcntl.LOCK_UN)
        lock_fh.close()
    check("kv conditional batch under contended lock fails fast",
          got.get("apply") == "false" and got.get("a") == "10",
          str(got))
    r, got = build_and_run(
        KV_LOCK_PROBE.replace("__PATH__", path), td, "kv16free")
    check("kv conditional batch after lock release succeeds",
          got.get("apply") == "true" and got.get("a") == "11",
          str(got))


DECISIONS_PROBE = r'''
import "std/android_decisions.yev";
import "std/biometric.yev";
import "std/photo.yev";
import "std/media_session.yev";
import "std/mobile.yev";
import "std/sort.yev";
import "std/sort_parallel.yev";
fn main() -> Int {
    // Android notification matrix.
    println("n32=" + to_string(and11_notification_decide(
        32, false, false, true).action));
    println("n33_req=" + to_string(and11_notification_decide(
        33, true, false, true).action));
    println("n33_granted=" + to_string(
        and11_notification_decide(
            33, true, true, false).action));
    println("n34_denied=" + to_string(
        and11_notification_decide(
            34, true, false, false).action));
    println("n34_manifest=" + to_string(
        and11_notification_decide(
            34, false, false, true).action));
    // Foreground-service matrix.
    println("fgs_data=" + to_string(and11_fgs_decide(
        34, &"dataSync", &"dataSync", true,
        false, false).action));
    println("fgs_cam_no_runtime=" + to_string(
        and11_fgs_decide(34, &"camera", &"camera|microphone",
            true, false, true).action));
    println("fgs_cam_ok=" + to_string(and11_fgs_decide(
        34, &"camera", &"camera", true, true, true).action));
    println("fgs_undeclared=" + to_string(and11_fgs_decide(
        34, &"location", &"dataSync", true,
        true, true).action));
    println("fgs_no_perm=" + to_string(and11_fgs_decide(
        34, &"health", &"health", false,
        false, false).action));
    println("fgs_unknown=" + to_string(and11_fgs_decide(
        34, &"bogus", &"bogus", true, true, true).action));
    println("fgs_pre34=" + to_string(and11_fgs_decide(
        33, &"camera", &"", false, false, false).action));
    println("fgs_perm=" + and11_fgs_permission(
        &"specialUse"));
    // Media/photo matrix.
    println("m_full=" + to_string(and11_media_decide(
        34, &"images", true, false, false).access));
    println("m_partial=" + to_string(and11_media_decide(
        34, &"video", false, true, false).access));
    println("m_partial_audio=" + to_string(
        and11_media_decide(
            34, &"audio", false, true, false).access));
    println("m_picker=" + to_string(and11_media_decide(
        33, &"images", false, false, false).access));
    println("m_legacy=" + to_string(and11_media_decide(
        32, &"images", false, false, true).access));
    println("m_unknown=" + to_string(and11_media_decide(
        34, &"docs", true, true, true).access));
    // Evidence-only decision layers.
    println("bio_lockout=" + to_string(
        bio_lockout_duration(2)));
    println("photo_access=" + photo_access_name(
        PHOTO_ACCESS_LIMITED));
    var session = msess_new();
    msess_add_item(&mut session, 1, &"Song", &"Artist",
                   180000);
    msess_select(&mut session, 1);
    msess_prepare(&mut session);
    println("msess_play=" + to_string(
        msess_play(&mut session)));
    println("msess_pause=" + to_string(
        msess_pause(&mut session)));
    var app = mob_app_new(&"com.example.yev", &"Demo", 1);
    mob_app_add_screen(&mut app, &"home", &"/home", &"");
    mob_app_set_entry(&mut app, &"home");
    println("mob_valid=" + to_string(mob_app_is_valid(&app)));
    // Parallel sort exists in its own unit (reclassification
    // evidence): forced small threshold, stability via
    // argsort on duplicate keys.
    var numbers: List<Int> = [5, 1, 4, 1, 3, 9, 2, 6];
    sort_ints_parallel_ex(&mut numbers, 2, 2);
    println("par_sorted=" + to_string(
        is_sorted_ints(&numbers)));
    let keys: List<Int> = [2, 1, 2, 1];
    let order = sort_argsort_ints_parallel(&keys, 2);
    var order_str = "";
    var i = 0;
    while i < order.len() {
        if i > 0 { order_str += ","; }
        order_str += to_string(order[i]);
        i = i + 1;
    }
    println("par_argsort=" + order_str);
    return 0;
}
'''


def check_decisions(td):
    r, got = build_and_run(DECISIONS_PROBE, td, "dec16")
    check("decisions probe runs", r.returncode == 0,
          r.stderr[-1500:])
    expected = {
        "n32": "0", "n33_req": "1", "n33_granted": "0",
        "n34_denied": "2", "n34_manifest": "3",
        "fgs_data": "0", "fgs_cam_no_runtime": "4",
        "fgs_cam_ok": "0", "fgs_undeclared": "2",
        "fgs_no_perm": "3", "fgs_unknown": "1",
        "fgs_pre34": "0",
        "fgs_perm":
            "android.permission.FOREGROUND_SERVICE_SPECIAL_USE",
        "m_full": "0", "m_partial": "1",
        "m_partial_audio": "2", "m_picker": "2",
        "m_legacy": "4", "m_unknown": "3",
        "bio_lockout": "60", "photo_access": "limited",
        "msess_play": "true", "msess_pause": "true",
        "mob_valid": "true", "par_sorted": "true",
        "par_argsort": "1,3,0,2",
    }
    for key, want in expected.items():
        check(f"decision {key}={want}", got.get(key) == want,
              str(got))


# ---------------- Studio ----------------

def check_studio(td):
    if not STUDIO.exists():
        check("studio binary present", False, str(STUDIO))
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        def post(path, payload):
            request = urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST")
            try:
                with urllib.request.urlopen(request,
                                            timeout=60) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        for _ in range(50):
            try:
                with urllib.request.urlopen(
                        base + "/api/health", timeout=2) as resp:
                    if resp.status == 200:
                        break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        with urllib.request.urlopen(base + "/", timeout=5) as resp:
            html = resp.read().decode()
        check("studio UI drag-reparent logic served",
              "drag reparenting" in html
              and "excluded" in html
              and 'op: "reparent"' in html
              and "designPreview" in html)
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session, "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        op({"op": "add", "widget": {
            "kind": "panel", "name": "root", "x": 10, "y": 20,
            "w": 300, "h": 200}})
        op({"op": "add", "widget": {
            "kind": "button", "name": "buy", "text": "Buy",
            "x": 400, "y": 20, "w": 90, "h": 30}})
        status, data = op({"op": "reparent", "name": "buy",
                           "parent": "root"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer reparent into panel",
              status == 200
              and preview["buy"]["parent"] == "root"
              and preview["buy"]["depth"] == 1,
              json.dumps(data.get("preview"))[:300])
        status, data = op({"op": "set", "name": "buy",
                           "props": {"x": 12, "y": 14}})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer reparented coords are relative",
              status == 200 and preview["buy"]["x"] == 22
              and preview["buy"]["y"] == 34,
              json.dumps(data.get("preview"))[:300])
        status, _ = op({"op": "reparent", "name": "root",
                        "parent": "buy"})
        check("studio designer refuses non-panel/cycle reparent",
              status == 400, str(status))
        status, data = op({"op": "reparent", "name": "buy",
                           "parent": None})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio designer unparent to root",
              status == 200
              and preview["buy"]["parent"] in (None, "")
              and preview["buy"]["depth"] == 0,
              json.dumps(data.get("preview"))[:300])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure16_c.yev")],
            timeout=300)
    check("example closure16_c runs",
          r.returncode == 0
          and "byte-caps=3,7,3,4,5,7" in r.stdout
          and "batch-if=true" in r.stdout
          and "cloud-h2=true" in r.stdout
          and "sorted=1,5" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")


def main():
    with tempfile.TemporaryDirectory() as td:
        check_fmt(td)
        check_debugger(td)
        check_packages(td)
        check_cloud(td)
        check_regex(td)
        check_kv(td)
        check_decisions(td)
        check_studio(td)
        check_example(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
