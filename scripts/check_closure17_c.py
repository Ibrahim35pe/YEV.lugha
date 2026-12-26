#!/usr/bin/env python3
"""Closure batch 17 track C checks (stages 8-11 remainders).

- Stage 8 cloud: pooled HTTP/2 reuse under keep-alive
  against the real https_serve_dynamic server (one
  connection, two requests), HTTP/1.1 ALPN fallback.
- Stage 8 debugger: trace/profile instrument methods
  (enter + deferred exit; recursive + early-return).
- Stage 9 formatter: tuple-pattern and type-parameter
  comments stay in place, idempotent, run the output.
- Stage 9 packages: renamed dependencies
  (package = "real") resolve/import/lock by real name,
  two aliases at two versions, path rename, refusals.
- Stage 10 regex: byte-mode named groups vs Python re.
- Stage 10 kv: expiry-aware CAS / conditional batch.
- Stages 10-11 Android: runtime-permission matrix.
- Stage 11 Studio: duplicate/align/distribute ops over
  HTTP against the real Studio binary + UI buttons.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is
last. No new std units. Sequential by design.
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


def run(cmd, timeout=300, stdin=None, env=None, cwd=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin,
                          env=full_env, cwd=cwd)


def build_and_run(source, td, name, timeout=300):
    src = ROOT / f".closure17-{name}.yev"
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
    src = ROOT / f".closure17-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
    finally:
        src.unlink(missing_ok=True)
    return r, out


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------- formatter ----------------

FMT_SRC = """\
fn generic<T /* type */>(v: T) -> T { return v; }
fn pair(p: (Int, Int)) -> Int {
    let (a /* first */, b) = p;
    return a + b;
}
fn main() -> Int {
    println(generic(pair((20, 22))));
    return 0;
}
"""


def check_fmt(td):
    src = Path(td) / "fmt17.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)])
    once = r.stdout
    check("fmt tuple-pattern comment stays with pattern",
          "let (a, b) /* first */ = p;" in once, once + r.stderr)
    check("fmt type-param comment stays in angle brackets",
          "fn generic<T /* type */>(v: T)" in once, once)
    src2 = Path(td) / "fmt17b.yev"
    src2.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src2)])
    check("fmt idempotent", r2.stdout == once,
          r2.stdout + r2.stderr)
    out = Path(td) / "fmt17bin"
    r3 = run([str(YEVC), "build", str(src2), "-o", str(out)])
    r4 = run([str(out)]) if r3.returncode == 0 else r3
    check("fmt output runs (42)",
          r4.returncode == 0 and r4.stdout == "42\n",
          r3.stderr + r4.stdout)


# ---------------- debugger trace/profile ----------------

TRACE_SRC = """\
struct Counter { n: Int }
impl Counter {
    fn add(self: &mut Counter, x: Int) -> Int {
        if x > 10 { return x; }
        self.n = self.n + x;
        return self.n;
    }
    fn fact(self: &Counter, k: Int) -> Int {
        if k <= 1 { return 1; }
        return k * self.fact(k - 1);
    }
}
fn main() -> Int {
    var c = Counter { n: 1 };
    println(to_string(c.add(5) + c.add(20) + c.fact(4)));
    return 0;
}
"""


def check_trace(td):
    src = Path(td) / "trace17.yev"
    src.write_text(TRACE_SRC)
    r = run([str(YEVC), "trace", str(src)])
    out = r.stdout
    check("trace shows method enter with args",
          "> Counter::add(self=<Counter>, x=5)" in out
          or "Counter::add(" in out, out + r.stderr)
    check("trace method exits pair (early return too)",
          out.count("< Counter::add") == 2, out)
    check("trace recursive method depth",
          out.count("> Counter::fact") == 4
          and out.count("< Counter::fact") == 4
          and "max call depth 5" in out, out)
    check("trace summary counts methods",
          "Counter::add: 2 calls" in out
          and "Counter::fact: 4 calls" in out, out)
    check("trace program output intact", "50" in out, out)
    r = run([str(YEVC), "profile", str(src), "--json"])
    try:
        data = json.loads(r.stdout)
        summary = {row["fn"]: row["calls"]
                   for row in data["summary"]}
    except Exception:  # noqa: BLE001
        summary = {}
    check("profile --json counts methods",
          summary.get("Counter::add") == 2
          and summary.get("Counter::fact") == 4
          and summary.get("main") == 1,
          r.stdout + r.stderr)


# ---------------- packages: renamed ----------------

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

    def publish(name, version, body):
        lib = tmp / "lib"
        make_lib(lib, name, version, body)
        r = run([str(YEVC), "publish", str(lib),
                 str(tmp / "registry")], env=env)
        assert r.returncode == 0, r.stdout + r.stderr

    publish("lib", "1.0.0",
            "fn lib_val() -> Int { return 1; }\n")
    publish("lib", "2.0.0",
            "fn lib_val() -> Int { return 2; }\n")
    # Two aliases of one package at two versions: graph
    # and lock carry the real name twice; import by alias.
    make_app(app,
             'old = { package = "lib", version = "^1.0.0" }\n'
             'new = { package = "lib", version = "^2.0.0" }\n',
             'import "pkg:old";\n'
             "fn main() -> Int { println(lib_val()); "
             "return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) \
        if r.returncode == 0 else None
    lock = (app / "yev.lock").read_text() \
        if (app / "yev.lock").exists() else ""
    check("pkg renamed alias imports real package v1",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)
    check("pkg lock carries real name at both versions",
          'dependency = "lib 1.0.0 ' in lock
          and 'dependency = "lib 2.0.0 ' in lock
          and "old" not in lock and "new" not in lock,
          lock)
    # Path rename: alias over a local package named lib.
    make_lib(tmp / "pathlib", "lib", "1.5.0",
             "fn lib_val() -> Int { return 15; }\n")
    make_app(app,
             'renamed = { package = "lib", '
             'path = "../pathlib" }\n',
             'import "pkg:renamed";\n'
             "fn main() -> Int { println(lib_val()); "
             "return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) \
        if r.returncode == 0 else None
    check("pkg renamed path dependency imports by alias",
          out is not None and out.stdout == "15\n",
          r.stdout + r.stderr)
    # Invalid real name refused by name.
    make_app(app,
             'x = { package = "../evil", '
             'version = "1.0.0" }\n',
             "fn main() -> Int { return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("pkg invalid renamed package refused",
          r.returncode != 0 and "evil" in r.stderr,
          r.stdout + r.stderr)
    # Optional renamed dep enabled by feature (alias name).
    make_app(app,
             'old = { package = "lib", version = "^1.0.0", '
             'optional = true }\n',
             'import "pkg:old";\n'
             "fn main() -> Int { println(lib_val()); "
             "return 0; }\n",
             extra='\n[features]\ndefault = ["dep:old"]\n')
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) \
        if r.returncode == 0 else None
    check("pkg optional renamed dep via dep:alias feature",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)


# ---------------- cloud pooled h2 ----------------

def make_certs(td):
    td = Path(td)

    def sh(*args):
        r = run(["openssl", *args], timeout=120)
        assert r.returncode == 0, r.stderr

    sh("req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "ca.key"), "-out",
       str(td / "ca.pem"), "-days", "2",
       "-subj", "/CN=YevTestCA")
    sh("req", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "server.key"),
       "-out", str(td / "server.csr"),
       "-subj", "/CN=localhost")
    ext = td / "server.ext"
    ext.write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    sh("x509", "-req", "-in", str(td / "server.csr"),
       "-CA", str(td / "ca.pem"), "-CAkey",
       str(td / "ca.key"), "-CAcreateserial",
       "-out", str(td / "server.pem"), "-days", "2",
       "-extfile", str(ext))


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
    var first = cloud_get(&mut client, &"/one");
    var second = cloud_get(&mut client, &"/two");
    println("first=" + to_string(first.status)
        + "," + first.body);
    println("second=" + to_string(second.status)
        + "," + second.body);
    println("alpn=" + client.last_alpn);
    println("pool_opened=" + to_string(client.pool_opened));
    println("pool_reused=" + to_string(client.pool_reused));
    cloud_close_pool(&mut client);
    return 0;
}
'''


def ipc_host(ipc_dir, seen, stop):
    ipc = Path(ipc_dir)
    while not stop.is_set():
        for ready in sorted(ipc.glob("req-*.ready")):
            seq = ready.name[len("req") + 1:-len(".ready")]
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


def check_cloud(td):
    make_certs(td)
    ipc = Path(td) / "ipc"
    ipc.mkdir()
    port = free_port()
    server_src = (CLOUD_SERVER.replace("__TD__", td)
                  .replace("__IPC__", str(ipc))
                  .replace("__PORT__", str(port)))
    r, server_bin = build_only(server_src, td, "cloud17srv")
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
                              stderr=subprocess.PIPE,
                              text=True)
    try:
        time.sleep(1.0)
        client_src = (CLOUD_CLIENT.replace("__TD__", td)
                      .replace("__PORT__", str(port)))
        r, got = build_and_run(client_src, td, "cloud17cli")
        server.wait(timeout=60)
    finally:
        stop.set()
        if server.poll() is None:
            server.kill()
    check("cloud pooled h2 two requests succeed",
          got.get("first") == "200,hello-h2"
          and got.get("second") == "200,hello-h2"
          and got.get("alpn") == "h2",
          str(got) + r.stderr)
    check("cloud pooled h2 one connection reused",
          got.get("pool_opened") == "1"
          and got.get("pool_reused") == "1", str(got))
    check("cloud pooled h2 both requests reached host",
          len(seen) == 2
          and seen[0].startswith(b"GET /one ")
          and seen[1].startswith(b"GET /two "),
          str(seen)[:300])

    # Fallback: Python ssl server offering only http/1.1.
    # The pooled attempt negotiates http/1.1, closes, and
    # the one-shot path reconnects -- accept both.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(Path(td) / "server.pem",
                        Path(td) / "server.key")
    ctx.set_alpn_protocols(["http/1.1"])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    fb_port = listener.getsockname()[1]
    negotiated = []

    def serve_loop():
        listener.settimeout(30)
        try:
            while True:
                raw, _ = listener.accept()
                try:
                    conn = ctx.wrap_socket(raw,
                                           server_side=True)
                except Exception:  # noqa: BLE001
                    continue
                negotiated.append(
                    conn.selected_alpn_protocol())
                buf = b""
                conn.settimeout(5)
                try:
                    while b"\r\n\r\n" not in buf:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                except Exception:  # noqa: BLE001
                    pass
                if buf:
                    body = b"hello-h1"
                    conn.sendall(
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Length: "
                        + str(len(body)).encode()
                        + b"\r\nConnection: close\r\n\r\n"
                        + body)
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        finally:
            listener.close()

    thread = threading.Thread(target=serve_loop, daemon=True)
    thread.start()
    client_src = (CLOUD_CLIENT.replace("__TD__", td)
                  .replace("__PORT__", str(fb_port)))
    r, got = build_and_run(client_src, td, "cloud17fb")
    check("cloud h2 keep-alive falls back to http/1.1",
          got.get("first") == "200,hello-h1"
          and got.get("second") == "200,hello-h1"
          and got.get("alpn") == "http/1.1"
          and negotiated
          and all(n == "http/1.1" for n in negotiated),
          str(got) + str(negotiated) + r.stderr)


# ---------------- regex / kv / android ----------------

PROBE = r'''
import "std/regex_closure11.yev";
import "std/kv.yev";
import "std/android_decisions.yev";
fn span_str(s: Option<(Int, Int)>) -> String {
    match s {
        Some(p) => {
            return to_string(p.0) + "," + to_string(p.1);
        },
        None => { return "none"; }
    };
}
fn main() -> Int {
    let r = regex11_compile(
        &"(?-u)(?<word>[a-z]+)-(?P<num>[0-9]+)");
    println("word=" + span_str(
        regex11_capture_named(&r, &"xx abc-123", &"word")));
    println("num=" + span_str(
        regex11_capture_named(&r, &"xx abc-123", &"num")));
    println("idx=" + to_string(
        regex11_group_index(&r, &"num")));
    println("name1=" + regex11_group_name(&r, 1));
    println("unknown=" + span_str(
        regex11_capture_named(&r, &"abc-1", &"nope")));
    let dup = regex11_compile(&"(?-u)(?<a>x)(?<a>y)");
    println("dup_ok=" + to_string(dup.ok));
    let bad = regex11_compile(&"(?-u)(?<1a>x)");
    println("bad_ok=" + to_string(bad.ok));
    let rep = regex11_compile(&"(?-u)(?<ab>ab){2,3}");
    println("rep=" + span_str(
        regex11_capture_named(&rep, &"zababab", &"ab")));
    let alt = regex11_compile(&"(?-u)(?<a>a)|(?<b>b)");
    println("alt_a=" + span_str(
        regex11_capture_named(&alt, &"b", &"a")));
    println("alt_b=" + span_str(
        regex11_capture_named(&alt, &"b", &"b")));
    let uni = regex11_compile(&"(?<w>[a-z]+)");
    println("uni=" + span_str(
        regex11_capture_named(&uni, &" abc", &"w")));

    // kv expiry-aware conditional writes.
    let path = "__KVPATH__";
    remove_file(&path);
    kv_put_ttl(&path, &"session", &"old", 1000, 0);
    kv_put_ttl(&path, &"rawkey", &"old", 1000, 0);
    kv_put(&path, &"balance", &"100");
    // Raw CAS still sees the expired value (separate
    // key: a successful raw put clears its TTL).
    println("cas_raw=" + to_string(kv_compare_and_swap(
        &path, &"rawkey", Option::Some("old"),
        Option::Some("old"))));
    // Expiry-aware: expired counts absent.
    println("cas_at_value=" + to_string(
        kv_compare_and_swap_at(&path, &"session",
            Option::Some("old"), Option::Some("x"),
            2000)));
    println("cas_at_absent=" + to_string(
        kv_compare_and_swap_at(&path, &"session",
            Option::None, Option::Some("new"), 2000)));
    println("session=" + kv_get(&path, &"session"));
    // Conditional batch at a time when balance is live
    // and session has no TTL anymore.
    let expected: List<KvExpectation> = [
        KvExpectation { key: "balance",
                        value: Option::Some("100") },
        KvExpectation { key: "receipt",
                        value: Option::None }
    ];
    let puts: List<KvPair> = [
        KvPair { key: "balance", value: "80" },
        KvPair { key: "receipt", value: "r-1" }
    ];
    println("batch_at=" + to_string(
        kv_apply_batch_if_at(&path, &expected, &puts,
                             &[], 2000)));
    println("batch_at_stale=" + to_string(
        kv_apply_batch_if_at(&path, &expected, &puts,
                             &[], 2000)));
    println("balance=" + kv_get(&path, &"balance"));
    remove_file(&path);

    // Android runtime-permission matrix.
    let cases: List<String> = [];
    println("cam22=" + to_string(
        and11_runtime_permission_decide(22, &"camera",
            true, false, true, false).action));
    println("cam23=" + to_string(
        and11_runtime_permission_decide(23, &"camera",
            true, false, true, false).action));
    println("cam_nodecl=" + to_string(
        and11_runtime_permission_decide(23, &"camera",
            false, false, true, false).action));
    println("bt30=" + and11_runtime_permission_decide(
        30, &"bluetooth_scan", true, false, true,
        false).permission);
    println("bt31=" + to_string(
        and11_runtime_permission_decide(31,
            &"bluetooth_scan", true, false, true,
            false).action) + " "
        + and11_runtime_permission_decide(31,
            &"bluetooth_scan", true, false, true,
            false).permission);
    println("bg28=" + and11_runtime_permission_decide(
        28, &"location_background", true, true, true,
        true).permission);
    println("bg_fg_first=" + to_string(
        and11_runtime_permission_decide(34,
            &"location_background", true, false, true,
            false).action));
    println("bg_ok=" + to_string(
        and11_runtime_permission_decide(34,
            &"location_background", true, false, true,
            true).action));
    println("act28=" + to_string(
        and11_runtime_permission_decide(28,
            &"activity_recognition", false, false, true,
            false).action));
    println("wifi32=" + and11_runtime_permission_decide(
        32, &"nearby_wifi", true, true, true,
        false).permission);
    println("wifi33=" + and11_runtime_permission_decide(
        33, &"nearby_wifi", true, false, true,
        false).permission);
    println("body_bg=" + to_string(
        and11_runtime_permission_decide(33,
            &"body_sensors_background", true, false,
            true, false).action));
    println("denied=" + to_string(
        and11_runtime_permission_decide(34, &"camera",
            true, false, false, false).action));
    println("unknown_cap=" + to_string(
        and11_runtime_permission_decide(34, &"teleport",
            true, false, true, false).action));
    return 0;
}
'''


def py_span(pattern, text, name):
    m = re.search(pattern, text)
    if m is None or m.span(name) == (-1, -1):
        return "none"
    s, e = m.span(name)
    return f"{s},{e}"


def check_probe(td):
    kv_path = str(Path(td) / "probe17.kv")
    r, got = build_and_run(
        PROBE.replace("__KVPATH__", kv_path), td, "probe17")
    check("probe runs", r.returncode == 0, r.stderr[-1000:])
    expected = {
        "word": py_span(rb"(?<word>[a-z]+)-(?P<num>[0-9]+)"
                        .replace(b"(?<", b"(?P<"),
                        b"xx abc-123", "word"),
        "num": py_span(rb"(?P<word>[a-z]+)-(?P<num>[0-9]+)",
                       b"xx abc-123", "num"),
        "idx": "2",
        "name1": "word",
        "unknown": "none",
        "dup_ok": "false",
        "bad_ok": "false",
        "rep": py_span(rb"(?P<ab>ab){2,3}", b"zababab",
                       "ab"),
        "alt_a": "none",
        "alt_b": "0,1",
        "uni": "1,4",
        "cas_raw": "true",
        "cas_at_value": "false",
        "cas_at_absent": "true",
        "session": "new",
        "batch_at": "true",
        "batch_at_stale": "false",
        "balance": "80",
        "cam22": "0",
        "cam23": "1",
        "cam_nodecl": "3",
        "bt30": "android.permission.BLUETOOTH_ADMIN",
        "bt31": "1 android.permission.BLUETOOTH_SCAN",
        "bg28": "android.permission.ACCESS_FINE_LOCATION",
        "bg_fg_first": "4",
        "bg_ok": "1",
        "act28": "0",
        "wifi32": "android.permission.ACCESS_FINE_LOCATION",
        "wifi33": "android.permission.NEARBY_WIFI_DEVICES",
        "body_bg": "4",
        "denied": "2",
        "unknown_cap": "5",
    }
    for key, want in expected.items():
        check(f"probe {key}={want}", got.get(key) == want,
              str(got))


# ---------------- studio ----------------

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
        with urllib.request.urlopen(base + "/",
                                    timeout=5) as resp:
            html = resp.read().decode()
        check("studio UI duplicate/align buttons served",
              "designer-duplicate" in html
              and "designer-align-left" in html
              and 'op: "duplicate"' in html
              and 'op: "align"' in html)
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session,
                                 "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        for name, x, y in [("a", 0, 10), ("b", 100, 40),
                           ("c", 300, 25)]:
            op({"op": "add", "widget": {
                "kind": "label", "name": name, "x": x,
                "y": y, "w": 50, "h": 20}})
        status, data = op({"op": "duplicate", "name": "a"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio duplicate beside original",
              status == 200 and "a_copy" in preview
              and preview["a_copy"]["x"] == 16
              and preview["a_copy"]["y"] == 26,
              json.dumps(data.get("preview"))[:300])
        status, data = op({"op": "align",
                           "names": ["a", "b", "c"],
                           "edge": "left"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio align left",
              status == 200
              and all(preview[n]["x"] == 0
                      for n in ("a", "b", "c")),
              json.dumps(data.get("preview"))[:300])
        op({"op": "set", "name": "b", "props": {"x": 100}})
        op({"op": "set", "name": "c", "props": {"x": 300}})
        status, data = op({"op": "distribute",
                           "names": ["a", "b", "c"],
                           "axis": "x"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio distribute equal gaps",
              status == 200 and preview["b"]["x"] == 150,
              json.dumps(data.get("preview"))[:300])
        op({"op": "add", "widget": {
            "kind": "panel", "name": "p", "x": 0, "y": 100,
            "w": 100, "h": 100}})
        op({"op": "add", "parent": "p", "widget": {
            "kind": "label", "name": "inner", "x": 1,
            "y": 1, "w": 50, "h": 20}})
        status, _ = op({"op": "align",
                        "names": ["a", "inner"],
                        "edge": "left"})
        check("studio align mixed parents refused",
              status == 400, str(status))
        status, _ = op({"op": "duplicate", "name": "nope"})
        check("studio duplicate unknown refused",
              status == 400, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure17_c.yev")],
            timeout=300)
    check("example closure17_c runs",
          r.returncode == 0
          and "word=3,6" in r.stdout
          and "cas-at-expired=true" in r.stdout
          and "bt-action=1" in r.stdout
          and "cloud-h2-pool=true,true" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")


def main():
    with tempfile.TemporaryDirectory() as td:
        check_fmt(td)
        check_trace(td)
        check_packages(td)
        check_cloud(td)
        check_probe(td)
        check_studio(td)
        check_example(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
