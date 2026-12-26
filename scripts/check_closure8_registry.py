#!/usr/bin/env python3
"""Registry concurrency + HTTP/2 checks (closure batch 8).

Proves the two registry remainders closable here, end to
end over real TLS with independent peers (curl/nghttp2,
openssl s_client, Python ssl) plus the yevc client (which
now negotiates h2 itself):

- HTTP/2 transport: ALPN "h2" and "http/1.1" (and no
  ALPN) on one port, every registry route over h2
  (search/index/owners/metadata/files/SBOM/advisories/
  audit head, HEAD, yank 410/unyank, auth refusal),
  multiplexed parallel streams on one connection, a
  multi-MiB publish + download over h2, an over-16-MiB
  h2 body refused 413, wrong-CA and plain-HTTP refused.
- Concurrent serving: a silent TCP connection and a
  trickling HTTP/1.1 client held open do not block other
  clients; 24 parallel downloads count exactly 24; two
  parallel publishes of one version yield one success
  and one immutability refusal; six parallel publishes
  of different packages all land; parallel channel
  mutations leave a verifiable audit chain; the global
  rate limit still trips under parallel load; the
  operator blocklist still refuses over h2.

All pre-existing registry features are exercised on the
same registry. Prints a check count, exits nonzero on
any failure. Public hosting/accounts remain external
and are not claimed here.
"""
import concurrent.futures
import hashlib
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, env=None, timeout=180, cwd=None):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          env=full, timeout=timeout, cwd=cwd)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def openssl(*args, cwd):
    r = subprocess.run(["openssl", *args], cwd=cwd,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr


def make_certs(td):
    ec = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    openssl("req", "-x509", "-newkey", *ec, "-keyout", "ca.key",
            "-out", "ca.pem", "-days", "2", "-nodes",
            "-subj", "/CN=YEV closure8 ca",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            cwd=td)
    openssl("req", "-newkey", *ec, "-keyout", "leaf.key",
            "-out", "leaf.csr", "-nodes", "-subj", "/CN=localhost",
            cwd=td)
    Path(td, "leaf.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\n")
    openssl("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-CAcreateserial", "-out",
            "leaf.pem", "-days", "2", "-extfile", "leaf.ext",
            cwd=td)
    Path(td, "chain.pem").write_text(
        Path(td, "leaf.pem").read_text()
        + Path(td, "ca.pem").read_text())


class Server:
    def __init__(self, td, registry, port, env=None):
        full = dict(os.environ)
        full.update(env or {})
        self.port = port
        self.proc = subprocess.Popen(
            [str(YEVC), "registry", "serve", str(registry),
             "--port", str(port),
             "--cert", str(Path(td, "chain.pem")),
             "--key", str(Path(td, "leaf.key")),
             "--max-requests", "2000"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True, env=full)
        # First start compiles the https helper; poll until
        # the port answers instead of sleeping a fixed time.
        deadline = time.time() + 180
        while time.time() < deadline:
            if self.proc.poll() is not None:
                break
            try:
                with socket.create_connection(
                        ("127.0.0.1", port), timeout=2):
                    return
            except OSError:
                time.sleep(0.25)
        raise AssertionError("registry server did not start")

    def stop(self):
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            self.proc.communicate(timeout=10)


def token_add(registry, owner):
    r = run([str(YEVC), "registry", "token", "add",
             str(registry), "--owner", owner])
    assert r.returncode == 0, r.stdout + r.stderr
    for line in r.stdout.splitlines():
        if line.startswith("yev_"):
            return line.strip()
    raise AssertionError("no token: " + r.stdout)


def make_lib(td, name, version, extra=None):
    lib = Path(td, f"{name}-{version}")
    (lib / "src").mkdir(parents=True, exist_ok=True)
    (lib / "yev.toml").write_text(
        '[package]\nname = "%s"\nversion = "%s"\n'
        'description = "closure8 trial math"\nlicense = "MIT"\n'
        'entry = "src/lib.yev"\n' % (name, version))
    (lib / "src" / "lib.yev").write_text(
        "fn quad(n: Int) -> Int { return n * 4; }\n")
    for rel, content in (extra or {}).items():
        path = lib / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
    return lib


def curl(ca, url, method=None, data=None, token=None,
         http2=True, head=False, timeout=60):
    cmd = ["curl", "-sS", "-w", "\n%{http_code} %{http_version}",
           "--cacert", str(ca),
           "--http2" if http2 else "--http1.1"]
    if head:
        cmd += ["-I"]
    if method:
        cmd += ["-X", method]
    if data is not None:
        cmd += ["-H", "Content-Type: application/json",
                "--data", data]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    cmd.append(url)
    r = run(cmd, timeout=timeout)
    body, _, tail = r.stdout.rpartition("\n")
    code, _, version = tail.partition(" ")
    return int(code or 0), version.strip(), body, r


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}; run cargo build first")
        return 1
    with tempfile.TemporaryDirectory(prefix="yev-closure8-") as td:
        td = Path(td)
        make_certs(td)
        registry = td / "registry"
        registry.mkdir()
        ca = td / "ca.pem"
        alice = token_add(registry, "alice")
        key = td / "alice.yevkey"
        check("keygen", run([str(YEVC), "keygen",
                             str(key)]).returncode == 0)
        port = free_port()
        base = f"https://127.0.0.1:{port}"
        env = {"YEV_REGISTRY_TOKEN": alice,
               "YEV_REGISTRY_CA_FILE": str(ca),
               "YEV_CACHE": str(td / "cache")}
        server = Server(td, registry, port)
        try:
            # --- transport negotiation -------------------
            code, ver, body, _ = curl(ca, base + "/")
            check("curl negotiates HTTP/2 (ALPN h2)",
                  code == 200 and ver == "2"
                  and "yev-registry" in body, f"{code} {ver} {body}")
            code, ver, body, _ = curl(ca, base + "/",
                                      http2=False)
            check("curl --http1.1 still served HTTP/1.1",
                  code == 200 and ver == "1.1", f"{code} {ver}")
            for alpn, want in [("h2", "ALPN protocol: h2"),
                               ("http/1.1",
                                "ALPN protocol: http/1.1")]:
                r = subprocess.run(
                    ["openssl", "s_client", "-connect",
                     f"127.0.0.1:{port}", "-servername",
                     "localhost", "-CAfile", str(ca),
                     "-alpn", alpn],
                    input="", capture_output=True, text=True,
                    timeout=30)
                check(f"openssl s_client ALPN {alpn}",
                      want in (r.stdout + r.stderr),
                      r.stdout + r.stderr)
            r = subprocess.run(
                ["openssl", "s_client", "-connect",
                 f"127.0.0.1:{port}", "-servername", "localhost",
                 "-CAfile", str(ca), "-alpn", "spdy/3"],
                input="", capture_output=True, text=True,
                timeout=30)
            check("unknown-only ALPN refused in handshake",
                  "ALPN protocol: spdy" not in (r.stdout + r.stderr)
                  and r.returncode != 0,
                  f"rc={r.returncode} {r.stdout} {r.stderr}")

            # No-ALPN and http/1.1-only raw TLS clients.
            for label, alpns in [("no ALPN", None),
                                 ("ALPN http/1.1", ["http/1.1"])]:
                ctx = ssl.create_default_context(cafile=str(ca))
                if alpns:
                    ctx.set_alpn_protocols(alpns)
                with socket.create_connection(
                        ("127.0.0.1", port), timeout=10) as raw:
                    with ctx.wrap_socket(
                            raw, server_hostname="localhost") as s:
                        s.sendall(b"GET / HTTP/1.1\r\n"
                                  b"Host: localhost\r\n"
                                  b"Connection: close\r\n\r\n")
                        data = b""
                        while True:
                            chunk = s.recv(65536)
                            if not chunk:
                                break
                            data += chunk
                check(f"raw TLS client with {label} gets HTTP/1.1",
                      data.startswith(b"HTTP/1.1 200")
                      and b"yev-registry" in data,
                      data[:200].decode(errors="replace"))

            # Plain HTTP and wrong CA are refused; the
            # server keeps serving afterwards.
            r = run(["curl", "-sS", "--max-time", "10",
                     f"http://127.0.0.1:{port}/"], timeout=30)
            check("plain HTTP to TLS port refused",
                  r.returncode != 0, r.stdout + r.stderr)
            other_ca = td / "other-ca.pem"
            openssl("req", "-x509", "-newkey", "ec",
                    "-pkeyopt", "ec_paramgen_curve:prime256v1",
                    "-keyout", "other.key", "-out", "other-ca.pem",
                    "-days", "1", "-nodes", "-subj", "/CN=other",
                    cwd=td)
            code, ver, body, r = curl(other_ca, base + "/")
            check("wrong CA refused over h2 (no skip-verify)",
                  r.returncode != 0, r.stdout + r.stderr)
            code, ver, body, _ = curl(ca, base + "/")
            check("server still serving after refused peers",
                  code == 200 and ver == "2", f"{code} {ver}")

            # --- publish (yevc client negotiates h2) -----
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.0.0")), base,
                     "--sign-key", str(key)], env=env)
            check("yevc publish mathx 1.0.0 (h2 client)",
                  r.returncode == 0, r.stdout + r.stderr)
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.1.0")), base,
                     "--sign-key", str(key)], env=env)
            check("yevc publish mathx 1.1.0",
                  r.returncode == 0, r.stdout + r.stderr)

            # --- every route over h2 ---------------------
            routes = [
                ("search", "/search?q=mathx", "mathx"),
                ("search-packages", "/packages?q=mathx&limit=5",
                 "mathx"),
                ("index", "/packages/mathx", "1.1.0"),
                ("owners", "/packages/mathx/owners", "alice"),
                ("metadata",
                 "/packages/mathx/1.0.0/yev-package.json",
                 "mathx"),
                ("file", "/packages/mathx/1.0.0/files/src/lib.yev",
                 "quad"),
                ("sbom", "/packages/mathx/1.0.0/sbom.json",
                 "mathx"),
                ("advisories", "/advisories", "advisories"),
                ("package advisories",
                 "/packages/mathx/advisories", "advisories"),
                ("audit head", "/audit/head", "head"),
                ("channels", "/packages/mathx/channels",
                 "channels"),
            ]
            for label, path, needle in routes:
                code, ver, body, _ = curl(ca, base + path)
                check(f"h2 GET {label}",
                      code == 200 and ver == "2" and needle in body,
                      f"{code} {ver} {body[:200]}")
            code, ver, body, _ = curl(ca, base + "/packages/nope")
            check("h2 unknown package is 404",
                  code == 404 and ver == "2", f"{code} {ver}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/yev-package.json",
                head=True)
            check("h2 HEAD metadata: headers, declared length",
                  code == 200 and ver == "2"
                  and "content-length:" in body.lower(),
                  f"{code} {ver} {body[:200]}")

            # Mutations over h2: channel, advisory, yank.
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/channels/stable",
                method="POST", data='{"version":"1.1.0"}',
                token=alice)
            check("h2 set stable channel (owner)",
                  code == 200 and ver == "2", f"{code} {body}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/yank",
                method="POST", data="{}", token="yev_wrong")
            check("h2 yank with wrong token refused 401",
                  code == 401, f"{code} {body}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/yank",
                method="POST", data="{}", token=alice)
            check("h2 yank by owner", code == 200,
                  f"{code} {body}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("h2 yanked file is 410", code == 410,
                  f"{code} {body}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/unyank",
                method="POST", data="{}", token=alice)
            check("h2 unyank by owner", code == 200,
                  f"{code} {body}")
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("h2 file served again after unyank",
                  code == 200 and "quad" in body, f"{code}")

            # Consumer add/build/run over h2.
            app = td / "app"
            (app / "src").mkdir(parents=True)
            (app / "yev.toml").write_text(
                '[package]\nname = "app"\nversion = "0.1.0"\n'
                'entry = "src/main.yev"\n')
            (app / "src" / "main.yev").write_text(
                'import "pkg:mathx";\n'
                "fn main() -> Int { println(quad(10)); return 0; }\n")
            r = run([str(YEVC), "add", str(app), "mathx", "stable"],
                    env=dict(env, YEV_REGISTRY=base,
                             YEV_REQUIRE_SIGNATURE="1"))
            check("consumer add mathx stable (h2 fetch)",
                  r.returncode == 0, r.stdout + r.stderr)
            built = td / "app-bin"
            r = run([str(YEVC), "build",
                     str(app / "src" / "main.yev"),
                     "-o", str(built)],
                    env=dict(env, YEV_REGISTRY=base), cwd=app,
                    timeout=300)
            check("consumer build", r.returncode == 0,
                  r.stdout + r.stderr)
            r = run([str(built)], cwd=app, timeout=30) \
                if built.exists() else None
            check("consumer runs quad(10)=40",
                  r is not None and r.stdout.strip() == "40",
                  (r.stdout + r.stderr) if r else "no binary")

            # --- multiplexed streams, one connection -----
            urls = [base + "/packages/mathx"] * 6 + \
                   [base + "/search?q=mathx"] * 6
            cmd = ["curl", "-sS", "-Z", "--parallel-immediate",
                   "--parallel-max", "12", "--http2",
                   "--cacert", str(ca),
                   "-w", "%{http_code} %{http_version}\n"]
            for url in urls:
                cmd += ["-o", "/dev/null", url]
            r = run(cmd, timeout=60)
            lines = [ln for ln in r.stdout.splitlines() if ln]
            check("12 multiplexed h2 streams all 200",
                  r.returncode == 0 and len(lines) == 12
                  and all(ln == "200 2" for ln in lines),
                  r.stdout + r.stderr)

            # --- large package over h2 -------------------
            big = (b"yev-closure8-big-file\n" * 50000)  # ~1.1 MiB
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "bigpkg", "1.0.0",
                                  {"data/big.txt": big})),
                     base, "--sign-key", str(key)], env=env,
                    timeout=300)
            check("publish 1.1 MiB package over h2",
                  r.returncode == 0, r.stdout + r.stderr)
            for label, http2 in [("h2", True), ("http/1.1", False)]:
                out = td / ("big-h2.txt" if http2 else "big-http1.txt")
                r = run(["curl", "-sS", "--cacert", str(ca),
                         "--http2" if http2 else "--http1.1",
                         "-o", str(out),
                         base + "/packages/bigpkg/1.0.0/files/data/big.txt"],
                        timeout=120)
                digest = hashlib.sha256(
                    out.read_bytes()).hexdigest() \
                    if out.exists() else ""
                check(f"download 1.1 MiB file over {label} intact",
                      r.returncode == 0
                      and digest == hashlib.sha256(big).hexdigest(),
                      r.stdout + r.stderr)

            # Over-16-MiB h2 body: clean 413, server alive.
            huge = td / "huge.bin"
            huge.write_bytes(b"x" * (17 * 1024 * 1024))
            r = run(["curl", "-sS", "--http2", "--cacert", str(ca),
                     "-w", "\n%{http_code}",
                     "-X", "PUT",
                     "-H", f"Authorization: Bearer {alice}",
                     "--data-binary", f"@{huge}",
                     base + "/packages/mathx/9.9.9"], timeout=120)
            check("h2 body over 16 MiB refused 413",
                  r.stdout.rstrip().endswith("413"),
                  r.stdout[-200:] + r.stderr)
            code, ver, body, _ = curl(ca, base + "/packages/mathx")
            check("server alive after oversized h2 body",
                  code == 200, f"{code}")

            # A client vanishing mid-download (RST) must not
            # kill the server (SIGPIPE): the write side gets
            # EPIPE and only that connection ends.
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["http/1.1"])
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=10) as raw:
                with ctx.wrap_socket(
                        raw, server_hostname="localhost") as s:
                    s.sendall(
                        b"GET /packages/bigpkg/1.0.0/files/data/big.txt"
                        b" HTTP/1.1\r\nHost: localhost\r\n"
                        b"Connection: close\r\n\r\n")
                    s.recv(1024)
                    s.setsockopt(socket.SOL_SOCKET,
                                 socket.SO_LINGER,
                                 b"\x01\x00\x00\x00\x00\x00\x00\x00")
            time.sleep(0.5)
            code, ver, body, _ = curl(ca, base + "/packages/mathx")
            check("server survives client RST mid-download",
                  code == 200 and ver == "2", f"{code} {ver}")

            # --- concurrency: slow peers do not block ----
            silent = socket.create_connection(
                ("127.0.0.1", port), timeout=10)
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["http/1.1"])
            trickle_raw = socket.create_connection(
                ("127.0.0.1", port), timeout=10)
            trickle = ctx.wrap_socket(
                trickle_raw, server_hostname="localhost")
            trickle.sendall(b"GET /packages/mathx HTTP/1.1\r\n"
                            b"Host: localhost\r\n")  # unfinished
            try:
                started = time.time()
                with concurrent.futures.ThreadPoolExecutor(8) as pool:
                    results = list(pool.map(
                        lambda i: curl(
                            ca, base + "/packages/mathx",
                            http2=(i % 2 == 0), timeout=180),
                        range(8)))
                elapsed = time.time() - started
                check("8 clients served while silent+trickling "
                      "peers held open",
                      all(c == 200 for c, _, _, _ in results)
                      and elapsed < 120,
                      f"elapsed={elapsed:.1f} {results}")
                trickle.sendall(b"Connection: close\r\n\r\n")
                data = b""
                trickle.settimeout(15)
                while True:
                    chunk = trickle.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                check("trickling client completes normally",
                      data.startswith(b"HTTP/1.1 200"),
                      data[:120].decode(errors="replace"))
            finally:
                trickle.close()
                silent.close()

            # --- parallel downloads count exactly --------
            downloads_file = registry / ".registry" / "downloads.json"
            before = json.loads(downloads_file.read_text())[
                "downloads"].get("mathx", 0)
            with concurrent.futures.ThreadPoolExecutor(24) as pool:
                results = list(pool.map(
                    lambda i: curl(
                        ca,
                        base + "/packages/mathx/1.1.0/yev-package.json",
                        http2=(i % 2 == 0), timeout=180),
                    range(24)))
            after = json.loads(downloads_file.read_text())[
                "downloads"].get("mathx", 0)
            check("24 parallel metadata GETs all 200 (mixed h2/1.1)",
                  all(c == 200 for c, _, _, _ in results),
                  str([(c, v) for c, v, _, _ in results]))
            check("download counter exact under parallelism",
                  after == before + 24, f"{before} -> {after}")

            # --- parallel publish races ------------------
            lib2 = make_lib(td, "mathx", "2.0.0")
            def publish_same(i):
                return run([str(YEVC), "publish", str(lib2), base,
                            "--sign-key", str(key)],
                           env=dict(env,
                                    YEV_CACHE=str(td / f"cache-race-{i}")),
                           timeout=300)
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                races = list(pool.map(publish_same, range(2)))
            wins = [r for r in races if r.returncode == 0]
            losses = [r for r in races if r.returncode != 0]
            check("parallel publish of one version: exactly one wins",
                  len(wins) == 1 and len(losses) == 1
                  and "immutable" in
                  (losses[0].stdout + losses[0].stderr),
                  " | ".join(r.stdout + r.stderr for r in races))

            def publish_pkg(i):
                return run([str(YEVC), "publish",
                            str(make_lib(td, f"parpkg{i}", "1.0.0")),
                            base, "--sign-key", str(key)],
                           env=dict(env,
                                    YEV_CACHE=str(td / f"cache-par-{i}")),
                           timeout=300)
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                pubs = list(pool.map(publish_pkg, range(6)))
            check("6 parallel publishes of different packages land",
                  all(r.returncode == 0 for r in pubs),
                  " | ".join(r.stdout + r.stderr for r in pubs))
            code, ver, body, _ = curl(ca, base + "/search?q=parpkg")
            found = json.loads(body).get("results", []) \
                if code == 200 else []
            check("search finds all 6 parallel-published packages",
                  len(found) == 6, body[:300])

            # Parallel channel mutations: final state is one
            # of the writers, audit chain still verifies.
            def set_channel(i):
                version = "1.0.0" if i % 2 == 0 else "1.1.0"
                return curl(
                    ca, base + "/packages/mathx/channels/beta",
                    method="POST",
                    data=json.dumps({"version": version}),
                    token=alice, timeout=180)
            with concurrent.futures.ThreadPoolExecutor(10) as pool:
                chans = list(pool.map(set_channel, range(10)))
            check("10 parallel channel mutations all answered 200",
                  all(c == 200 for c, _, _, _ in chans),
                  str([(c, b) for c, _, b, _ in chans]))
            code, ver, body, _ = curl(
                ca, base + "/packages/mathx/channels/beta")
            check("beta channel holds a written version",
                  code == 200
                  and json.loads(body).get("version")
                  in ("1.0.0", "1.1.0"), body)
            r = run([str(YEVC), "registry", "audit",
                     str(registry)], timeout=60)
            check("audit chain verifies after parallel mutations",
                  r.returncode == 0, r.stdout + r.stderr)
            audit = (registry / ".registry" / "audit.log").read_text()
            check("audit log has no token text", alice not in audit)

            # Blocklist preserved over h2.
            r = run([str(YEVC), "registry", "block",
                     str(registry), "parpkg0"])
            check("block parpkg0 via CLI", r.returncode == 0,
                  r.stdout + r.stderr)
            code, ver, body, _ = curl(ca, base + "/packages/parpkg0")
            check("blocked package refused 403 over h2",
                  code == 403 and ver == "2", f"{code} {body}")
            r = run([str(YEVC), "registry", "unblock",
                     str(registry), "parpkg0"])
            code, ver, body, _ = curl(ca, base + "/packages/parpkg0")
            check("unblocked package served again over h2",
                  r.returncode == 0 and code == 200,
                  f"{code} {body}")
        finally:
            server.stop()

        # --- rate limit under parallel load --------------
        server = Server(td, registry, port,
                        env={"YEV_REGISTRY_RATE_LIMIT": "5"})
        try:
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                results = list(pool.map(
                    lambda i: curl(ca, base + "/packages/mathx",
                                   http2=(i % 2 == 0), timeout=180),
                    range(12)))
            codes = [c for c, _, _, _ in results]
            check("global rate limit trips under parallel load",
                  429 in codes and codes.count(200) <= 10,
                  str(codes))
        finally:
            server.stop()

    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
