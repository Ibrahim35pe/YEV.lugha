#!/usr/bin/env python3
"""Wave-6 verification: TLS 1.2 + client certificates +
PSK/session resumption in std/tls.yev, against real peers.

Both directions against OpenSSL s_server/s_client and
Python ssl: every TLS 1.2 ECDHE+AEAD suite forced, ALPN,
mTLS accept/reject (absent, wrong CA, expired, wrong EKU)
in 1.2 and 1.3, wrong-CA/hostname/expired server rejection
in 1.2, version pinning, downgrade sentinel, session-ticket
resumption (1.2 abbreviated + 1.3 PSK) with YEV, Python and
OpenSSL on each side, external PSK (TLS 1.3 and TLS 1.2
ECDHE-PSK) against OpenSSL, and YEV<->YEV for all of it.
There is no skip-verify mode to test around.

Usage: python3 tests/tls/run_tls12.py (yevc must be built)
"""
import hashlib
import hmac
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = []
PSK_HEX = "00112233445566778899aabbccddeeff" * 2
TICKET_KEY = "yev-ticket-key-0123456789abcdef"


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def openssl(*args, cwd):
    proc = subprocess.run(["openssl", *args], cwd=cwd,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"openssl {args}: {proc.stderr}")
    return proc


EC = ["ec", "-pkeyopt", "ec_paramgen_curve:P-256"]


def make_ca(tmp, name, key_spec):
    openssl("req", "-x509", "-newkey", *key_spec,
            "-keyout", f"{name}.key", "-out", f"{name}.pem",
            "-days", "3650", "-nodes", "-subj", f"/CN={name}",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign", cwd=tmp)


def make_leaf(tmp, name, key_spec, ca, eku="serverAuth",
              san=True, cn="localhost"):
    openssl("req", "-newkey", *key_spec, "-keyout",
            f"{name}.key", "-out", f"{name}.csr", "-nodes",
            "-subj", f"/CN={cn}", cwd=tmp)
    ext = ("basicConstraints=critical,CA:FALSE\n"
           "keyUsage=critical,digitalSignature\n"
           f"extendedKeyUsage={eku}\n")
    if san:
        ext += "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
    (tmp / f"{name}.ext").write_text(ext)
    openssl("x509", "-req", "-in", f"{name}.csr", "-CA",
            f"{ca}.pem", "-CAkey", f"{ca}.key",
            "-CAcreateserial", "-out", f"{name}.pem",
            "-days", "3650", "-extfile", f"{name}.ext", cwd=tmp)
    (tmp / f"{name}-chain.pem").write_text(
        (tmp / f"{name}.pem").read_text()
        + (tmp / f"{ca}.pem").read_text())


def make_expired(tmp, name, ca, eku="serverAuth", san=True):
    openssl("req", "-newkey", *EC, "-keyout", f"{name}.key",
            "-out", f"{name}.csr", "-nodes", "-subj",
            "/CN=localhost", cwd=tmp)
    ext = ("basicConstraints=critical,CA:FALSE\n"
           "keyUsage=critical,digitalSignature\n"
           f"extendedKeyUsage={eku}\n")
    if san:
        ext += "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
    (tmp / "ca.cnf").write_text(
        "[ca]\ndefault_ca=myca\n[myca]\ndatabase=ca.db\n"
        "serial=ca.srl\nnew_certs_dir=.\n"
        f"private_key={ca}.key\ncertificate={ca}.pem\n"
        "default_md=sha256\npolicy=pol\ncopy_extensions=copy\n"
        "[pol]\ncommonName=supplied\n[ext]\n" + ext)
    (tmp / "ca.db").write_text("")
    (tmp / "ca.srl").write_text("1000\n")
    openssl("ca", "-batch", "-config", "ca.cnf", "-in",
            f"{name}.csr", "-out", f"{name}.pem",
            "-startdate", "20200101000000Z", "-enddate",
            "20210101000000Z", "-extensions", "ext", cwd=tmp)
    (tmp / f"{name}-chain.pem").write_text(
        (tmp / f"{name}.pem").read_text()
        + (tmp / f"{ca}.pem").read_text())


def free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class YevServer:
    def __init__(self, binary, tmp, leaf=None, opts=()):
        self.port = free_port()
        chain = str(tmp / f"{leaf}-chain.pem") if leaf else "-"
        key = str(tmp / f"{leaf}.key") if leaf else "-"
        self.proc = subprocess.Popen(
            [str(binary), str(self.port), chain, key, *opts],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        time.sleep(0.7)

    def finish(self, timeout=60):
        try:
            out, _ = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, _ = self.proc.communicate()
            return out + "\n<TIMEOUT>"
        return out


class PythonServer(threading.Thread):
    """Echo server; serves `count` connections on one context
    (so session tickets / PSK state persist across them)."""

    def __init__(self, tmp, leaf, min_v=771, max_v=772,
                 cipher=None, alpn=None, client_ca=None,
                 require_client=False, count=1):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = (
            ssl.TLSVersion.TLSv1_2 if min_v == 771
            else ssl.TLSVersion.TLSv1_3)
        self.ctx.maximum_version = (
            ssl.TLSVersion.TLSv1_2 if max_v == 771
            else ssl.TLSVersion.TLSv1_3)
        self.ctx.load_cert_chain(
            str(tmp / f"{leaf}-chain.pem"),
            str(tmp / f"{leaf}.key"))
        if cipher:
            self.ctx.set_ciphers(cipher)
        if alpn:
            self.ctx.set_alpn_protocols([alpn])
        if client_ca:
            self.ctx.load_verify_locations(
                str(tmp / f"{client_ca}.pem"))
            self.ctx.verify_mode = (
                ssl.CERT_REQUIRED if require_client
                else ssl.CERT_OPTIONAL)
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET,
                             socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(120)
        self.port = self.sock.getsockname()[1]
        self.count = count
        self.log = []

    def run(self):
        for _ in range(self.count):
            try:
                raw, _ = self.sock.accept()
                with self.ctx.wrap_socket(
                        raw, server_side=True) as conn:
                    peer = conn.getpeercert()
                    self.log.append(
                        f"{conn.version()} {conn.cipher()[0]} "
                        f"alpn={conn.selected_alpn_protocol()} "
                        f"peer={peer.get('subject') if peer else None}")
                    conn.settimeout(60)
                    while True:
                        data = conn.recv(65536)
                        if not data:
                            break
                        conn.sendall(data)
            except Exception as exc:
                self.log.append(
                    f"FAILED {type(exc).__name__}: {exc}")
        self.sock.close()


def yev_client(binary, port, tmp, ca="ec-ca", name="localhost",
               opts=(), timeout=90):
    ca_path = str(tmp / f"{ca}.pem") if ca else "-"
    proc = subprocess.run(
        [str(binary), str(port), name, ca_path, *opts],
        capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout + proc.stderr


def python_client(port, tmp, ca="ec-ca", min_v=771, max_v=772,
                  cipher=None, alpn=None, cert=None,
                  payload=b"ping-from-python\n", session=None,
                  ctx=None):
    if ctx is not None:
        pass
    else:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if session is None:
        ctx.load_verify_locations(str(tmp / f"{ca}.pem"))
    ctx.minimum_version = (ssl.TLSVersion.TLSv1_2
                           if min_v == 771
                           else ssl.TLSVersion.TLSv1_3)
    ctx.maximum_version = (ssl.TLSVersion.TLSv1_2
                           if max_v == 771
                           else ssl.TLSVersion.TLSv1_3)
    if cipher:
        ctx.set_ciphers(cipher)
    if alpn:
        ctx.set_alpn_protocols([alpn])
    if cert:
        ctx.load_cert_chain(str(tmp / f"{cert}-chain.pem"),
                            str(tmp / f"{cert}.key"))
    echoed = b""
    info = {}
    error = ""
    try:
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=30) as raw:
            with ctx.wrap_socket(raw,
                                 server_hostname="localhost",
                                 session=session) as conn:
                info = {"version": conn.version(),
                        "cipher": conn.cipher()[0],
                        "alpn": conn.selected_alpn_protocol(),
                        "reused": conn.session_reused}
                conn.sendall(payload)
                while len(echoed) < len(payload):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    echoed += chunk
                info["session"] = conn.session
                info["ctx"] = ctx
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    return echoed, info, error


def openssl_client(port, tmp, ca="ec-ca", args=(),
                   payload="ping-from-openssl\n", delay=0):
    feed = payload
    proc = subprocess.Popen(
        ["openssl", "s_client", "-connect",
         f"127.0.0.1:{port}", "-CAfile",
         str(tmp / f"{ca}.pem"), "-servername", "localhost",
         *args],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    try:
        if delay:
            proc.stdin.write(feed)
            proc.stdin.flush()
            time.sleep(delay)
            proc.stdin.close()
            out = proc.stdout.read()
            proc.wait(timeout=30)
        else:
            out, _ = proc.communicate(feed, timeout=60)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        out += "\n<TIMEOUT>"
    return out


SUITES12 = [
    ("ec-leaf", "ec-ca", "ECDHE-ECDSA-AES128-GCM-SHA256"),
    ("ec-leaf", "ec-ca", "ECDHE-ECDSA-AES256-GCM-SHA384"),
    ("ec-leaf", "ec-ca", "ECDHE-ECDSA-CHACHA20-POLY1305"),
    ("rsa-leaf", "rsa-ca", "ECDHE-RSA-AES128-GCM-SHA256"),
    ("rsa-leaf", "rsa-ca", "ECDHE-RSA-AES256-GCM-SHA384"),
    ("rsa-leaf", "rsa-ca", "ECDHE-RSA-CHACHA20-POLY1305"),
]


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC}")
        return 1
    # Independent PRF / binder references for the vectors.
    def prf(secret, label, seed, n, fn):
        out, a = b"", label + seed
        while len(out) < n:
            a = hmac.new(secret, a, fn).digest()
            out += hmac.new(secret, a + label + seed,
                            fn).digest()
        return out[:n]
    check("ref prf sha256",
          prf(bytes(range(48)), b"master secret",
              bytes(range(64)), 48, hashlib.sha256).hex()
          == "2b7cccb6d48adb8692df640b9252502fb000fd68fb2dc"
             "4b6a8cd67d870492f38e4c5dd509ba7c4863c003c07d2"
             "3f9a3b")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        binaries = {}
        for name in ["tls12_client", "tls12_server",
                     "03_tls12_vectors"]:
            out = tmp / name
            proc = subprocess.run(
                [str(YEVC), "build",
                 str(ROOT / "tests" / "tls" / f"{name}.yev"),
                 "-o", str(out)],
                capture_output=True, text=True, timeout=300)
            if proc.returncode != 0:
                print(proc.stdout, proc.stderr)
                return 1
            binaries[name] = out
        proc = subprocess.run([str(binaries["03_tls12_vectors"])],
                              capture_output=True, text=True,
                              timeout=120)
        check("tls12 vectors (PRF/P-256/binder/ticket/session)",
              proc.returncode == 0
              and "failed=0" in proc.stdout, proc.stdout)

        make_ca(tmp, "ec-ca", EC)
        make_ca(tmp, "rsa-ca", ["rsa:2048"])
        make_ca(tmp, "wrong-ca", EC)
        make_ca(tmp, "client-ca", EC)
        make_leaf(tmp, "ec-leaf", EC, "ec-ca")
        make_leaf(tmp, "rsa-leaf", ["rsa:2048"], "rsa-ca")
        make_leaf(tmp, "client1", EC, "client-ca",
                  eku="clientAuth", san=False, cn="client-one")
        make_leaf(tmp, "client-rsa", ["rsa:2048"], "client-ca",
                  eku="clientAuth", san=False, cn="client-rsa")
        make_leaf(tmp, "client-wrong", EC, "wrong-ca",
                  eku="clientAuth", san=False, cn="client-wrong")
        make_leaf(tmp, "client-serverauth", EC, "client-ca",
                  eku="serverAuth", san=False, cn="client-sa")
        make_expired(tmp, "exp-leaf", "ec-ca")
        make_expired(tmp, "client-expired", "client-ca",
                     eku="clientAuth", san=False)
        client = binaries["tls12_client"]
        server = binaries["tls12_server"]

        # ---- YEV client -> Python server, TLS 1.2 suites ----
        for leaf, ca, suite in SUITES12:
            srv = PythonServer(tmp, leaf, min_v=771, max_v=771,
                               cipher=suite)
            srv.start()
            rc, out = yev_client(client, srv.port, tmp, ca=ca,
                                 opts=["max=771"])
            srv.join(timeout=30)
            check(f"yev client -> python 1.2 {suite}",
                  rc == 0 and "TLS CLIENT OK" in out
                  and f"suite={suite}" in out
                  and "version=TLSv1.2" in out,
                  f"rc={rc} out={out!r} log={srv.log}")
        # ALPN + default version negotiation (1.3-capable
        # client against 1.2-only server, no sentinel).
        srv = PythonServer(tmp, "ec-leaf", min_v=771, max_v=771,
                           alpn="yev-echo")
        srv.start()
        rc, out = yev_client(client, srv.port, tmp,
                             opts=["alpn=yev-echo"])
        srv.join(timeout=30)
        check("yev client -> python 1.2 ALPN (default range)",
              rc == 0 and "alpn=yev-echo" in out
              and "version=TLSv1.2" in out, out)
        # Rejections in 1.2.
        for name, leaf, ca, cname in [
                ("wrong CA", "ec-leaf", "wrong-ca", "localhost"),
                ("wrong hostname", "ec-leaf", "ec-ca",
                 "other.example"),
                ("expired", "exp-leaf", "ec-ca", "localhost")]:
            srv = PythonServer(tmp, leaf, min_v=771, max_v=771)
            srv.start()
            rc, out = yev_client(client, srv.port, tmp, ca=ca,
                                 name=cname, opts=["max=771"])
            srv.join(timeout=30)
            check(f"yev client 1.2 rejects {name}",
                  rc != 0 and "TLS FAILED" in out, out)
        # Pinned min 1.3 against 1.2-only server.
        srv = PythonServer(tmp, "ec-leaf", min_v=771, max_v=771)
        srv.start()
        rc, out = yev_client(client, srv.port, tmp,
                             opts=["min=772"])
        srv.join(timeout=30)
        check("yev client min=1.3 rejects 1.2-only server",
              rc != 0 and "TLS FAILED" in out, out)

        # ---- YEV server <- OpenSSL, TLS 1.2 suites ----
        for leaf, ca, suite in SUITES12:
            srv = YevServer(server, tmp, leaf, opts=["max=771"])
            out = openssl_client(
                srv.port, tmp, ca=ca,
                args=["-tls1_2", "-cipher", suite], delay=1)
            log = srv.finish()
            check(f"yev server <- openssl 1.2 {suite}",
                  "Verify return code: 0 (ok)" in out
                  and suite in out
                  and "ping-from-openssl" in out
                  and f"suite={suite}" in log
                  and "TLS SERVER OK" in log,
                  f"out={out[-300:]!r} log={log!r}")
        # Python client, ALPN + 200KiB, pinned-min rejection.
        srv = YevServer(server, tmp, "ec-leaf",
                        opts=["max=771", "alpn=yev-echo"])
        echoed, info, err = python_client(
            srv.port, tmp, min_v=771, max_v=771,
            alpn="yev-echo", payload=b"x" * 200000 + b"\n")
        log = srv.finish()
        check("yev server 1.2 <- python ALPN 200KiB",
              echoed == b"x" * 200000 + b"\n"
              and info.get("alpn") == "yev-echo"
              and "TLS SERVER OK" in log,
              f"err={err} info={info} log={log!r}")
        srv = YevServer(server, tmp, "ec-leaf", opts=["min=772"])
        echoed, info, err = python_client(srv.port, tmp,
                                          min_v=771, max_v=771)
        log = srv.finish()
        check("yev server min=1.3 rejects 1.2 client",
              bool(err) and echoed == b""
              and "TLS SERVER FAILED" in log,
              f"err={err} log={log!r}")

        # ---- mTLS: YEV client -> Python required ----
        for version, opts in [(771, ["max=771"]),
                              (772, ["min=772"])]:
            for cert in ["client1", "client-rsa"]:
                srv = PythonServer(
                    tmp, "ec-leaf", min_v=version,
                    max_v=version, client_ca="client-ca",
                    require_client=True)
                srv.start()
                rc, out = yev_client(
                    client, srv.port, tmp,
                    opts=opts + [
                        f"client_cert={tmp}/{cert}-chain.pem",
                        f"client_key={tmp}/{cert}.key"])
                srv.join(timeout=30)
                check(f"mtls yev client -> python {version} "
                      f"{cert}",
                      rc == 0 and "TLS CLIENT OK" in out
                      and "client-" in str(srv.log),
                      f"out={out!r} log={srv.log}")
            srv = PythonServer(
                tmp, "ec-leaf", min_v=version, max_v=version,
                client_ca="client-ca", require_client=True)
            srv.start()
            rc, out = yev_client(client, srv.port, tmp,
                                 opts=opts)
            srv.join(timeout=30)
            check(f"mtls yev client no cert rejected {version}",
                  rc != 0, f"out={out!r} log={srv.log}")
            srv = PythonServer(
                tmp, "ec-leaf", min_v=version, max_v=version,
                client_ca="client-ca", require_client=True)
            srv.start()
            rc, out = yev_client(
                client, srv.port, tmp,
                opts=opts + [
                    f"client_cert={tmp}/client-wrong-chain.pem",
                    f"client_key={tmp}/client-wrong.key"])
            srv.join(timeout=30)
            check(f"mtls yev client wrong-CA cert rejected "
                  f"{version}", rc != 0,
                  f"out={out!r} log={srv.log}")

        # ---- mTLS: YEV server required <- Python/OpenSSL ----
        for version in [771, 772]:
            opts = [f"min={version}", f"max={version}",
                    f"client_ca={tmp}/client-ca.pem",
                    "require_client=1"]
            srv = YevServer(server, tmp, "ec-leaf", opts=opts)
            echoed, info, err = python_client(
                srv.port, tmp, min_v=version, max_v=version,
                cert="client1")
            log = srv.finish()
            check(f"mtls yev server <- python cert {version}",
                  echoed == b"ping-from-python\n"
                  and "identity=30" in log
                  and "TLS SERVER OK" in log,
                  f"err={err} log={log!r}")
            srv = YevServer(server, tmp, "ec-leaf", opts=opts)
            echoed, info, err = python_client(
                srv.port, tmp, min_v=version, max_v=version)
            log = srv.finish()
            check(f"mtls yev server no cert rejected {version}",
                  bool(err) and echoed == b""
                  and "client certificate required" in log,
                  f"err={err} log={log!r}")
            for cert, label in [
                    ("client-wrong", "wrong CA"),
                    ("client-expired", "expired"),
                    ("client-serverauth", "serverAuth-only EKU")]:
                srv = YevServer(server, tmp, "ec-leaf",
                                opts=opts)
                echoed, info, err = python_client(
                    srv.port, tmp, min_v=version,
                    max_v=version, cert=cert)
                log = srv.finish()
                check(f"mtls yev server {label} cert rejected "
                      f"{version}",
                      bool(err) and echoed == b""
                      and "TLS SERVER FAILED" in log,
                      f"err={err} log={log!r}")

        # ---- Resumption: YEV client -> Python (1.2 + 1.3) ----
        for version, opts in [(771, ["max=771"]),
                              (772, ["min=772"])]:
            srv = PythonServer(tmp, "rsa-leaf", min_v=version,
                               max_v=version, count=2)
            srv.start()
            sess_file = tmp / f"sess{version}.txt"
            rc1, out1 = yev_client(
                client, srv.port, tmp, ca="rsa-ca",
                opts=opts + [f"session_out={sess_file}"])
            rc2, out2 = yev_client(
                client, srv.port, tmp, ca="rsa-ca",
                opts=opts + [f"session_in={sess_file}"])
            srv.join(timeout=30)
            check(f"resumption yev client -> python {version}",
                  rc1 == 0 and rc2 == 0
                  and "resumed=false" in out1
                  and "resumed=true" in out2,
                  f"out1={out1!r} out2={out2!r} log={srv.log}")
        # ---- Resumption: Python/OpenSSL -> YEV server ----
        for version in [771, 772]:
            srv = YevServer(
                server, tmp, "ec-leaf",
                opts=[f"min={version}", f"max={version}",
                      f"ticket_key={TICKET_KEY}", "count=2"])
            echoed1, info1, err1 = python_client(
                srv.port, tmp, min_v=version, max_v=version)
            echoed2, info2, err2 = python_client(
                srv.port, tmp, min_v=version, max_v=version,
                session=info1.get("session"),
                ctx=info1.get("ctx"))
            log = srv.finish()
            check(f"resumption python -> yev server {version}",
                  echoed1 and echoed2
                  and info2.get("reused") is True
                  and "resumed=true" in log,
                  f"err={err1}/{err2} info={info1}/{info2} "
                  f"log={log!r}")
            srv = YevServer(
                server, tmp, "ec-leaf",
                opts=[f"min={version}", f"max={version}",
                      f"ticket_key={TICKET_KEY}", "count=2"])
            sess_pem = tmp / f"ossess{version}.pem"
            out1 = openssl_client(
                srv.port, tmp,
                args=[f"-tls1_{'2' if version == 771 else '3'}",
                      "-sess_out", str(sess_pem)],
                payload="ping1\n", delay=2)
            out2 = openssl_client(
                srv.port, tmp,
                args=[f"-tls1_{'2' if version == 771 else '3'}",
                      "-sess_in", str(sess_pem)],
                payload="ping2\n", delay=1)
            log = srv.finish()
            check(f"resumption openssl -> yev server {version}",
                  "New," in out1 and "Reused," in out2
                  and "resumed=true" in log,
                  f"out2={out2[-300:]!r} log={log!r}")
        # ---- Resumption: YEV <-> YEV + tamper fallback ----
        for version, opts in [(771, ["max=771"]),
                              (772, ["min=772"])]:
            srv = YevServer(
                server, tmp, "ec-leaf",
                opts=[f"min={version}", f"max={version}",
                      f"ticket_key={TICKET_KEY}", "count=3",
                      f"client_ca={tmp}/client-ca.pem",
                      "require_client=1"])
            sess_file = tmp / f"yevsess{version}.txt"
            cert_opts = [
                f"client_cert={tmp}/client1-chain.pem",
                f"client_key={tmp}/client1.key"]
            rc1, out1 = yev_client(
                client, srv.port, tmp,
                opts=opts + cert_opts
                + [f"session_out={sess_file}"])
            rc2, out2 = yev_client(
                client, srv.port, tmp,
                opts=opts + [f"session_in={sess_file}"])
            # Tamper one ticket byte inside the exported
            # session: server must decline and do a full
            # (verified, mTLS) handshake instead.
            raw = bytearray(bytes.fromhex(
                sess_file.read_text().strip()))
            # Session format v2 inserts a kind byte after
            # the version byte (v1 layout shifted by one).
            base = 19 if raw[0] == 2 else 18
            secret_len = int.from_bytes(
                raw[base:base + 2], "big")
            ticket_at = base + 2 + secret_len + 2
            raw[ticket_at + 20] ^= 1
            tampered = tmp / f"tampered{version}.txt"
            tampered.write_text(raw.hex())
            rc3, out3 = yev_client(
                client, srv.port, tmp,
                opts=opts + cert_opts
                + [f"session_in={tampered}"])
            log = srv.finish()
            check(f"resumption yev<->yev mtls {version} "
                  f"+ tamper fallback",
                  rc1 == 0 and rc2 == 0 and rc3 == 0
                  and "resumed=true" in out2
                  and "resumed=false" in out3
                  and log.count("identity=30") >= 2,
                  f"out2={out2!r} out3={out3!r} log={log!r}")

        # ---- External PSK ----
        # YEV server <- OpenSSL, TLS 1.2 ECDHE-PSK suites.
        # OpenSSL implements only the CHACHA ECDHE-PSK
        # suite; the AES-GCM ones are YEV<->YEV below.
        for suite in ["ECDHE-PSK-CHACHA20-POLY1305"]:
            srv = YevServer(
                server, tmp, None,
                opts=["max=771", "psk_identity=yev-psk",
                      f"psk_key_hex={PSK_HEX}"])
            out = openssl_client(
                srv.port, tmp, ca="ec-ca",
                args=["-tls1_2", "-cipher", suite,
                      "-psk", PSK_HEX,
                      "-psk_identity", "yev-psk"], delay=1)
            log = srv.finish()
            check(f"psk yev server <- openssl 1.2 {suite}",
                  suite in out
                  and "ping-from-openssl" in out
                  and "identity=psk:yev-psk" in log,
                  f"out={out[-300:]!r} log={log!r}")
        # Wrong PSK key must fail.
        srv = YevServer(
            server, tmp, None,
            opts=["max=771", "psk_identity=yev-psk",
                  f"psk_key_hex={PSK_HEX}"])
        out = openssl_client(
            srv.port, tmp, ca="ec-ca",
            args=["-tls1_2", "-cipher",
                  "ECDHE-PSK-CHACHA20-POLY1305",
                  "-psk", "ff" * 32,
                  "-psk_identity", "yev-psk"])
        log = srv.finish()
        check("psk wrong key rejected (1.2)",
              "ping-from-openssl" not in out.split(
                  "Verify return code")[-1]
              and "TLS SERVER FAILED" in log,
              f"log={log!r}")
        # YEV server <- OpenSSL, TLS 1.3 external PSK.
        srv = YevServer(
            server, tmp, None,
            opts=["min=772", "psk_identity=yev-psk",
                  f"psk_key_hex={PSK_HEX}"])
        out = openssl_client(
            srv.port, tmp, ca="ec-ca",
            args=["-tls1_3", "-psk", PSK_HEX,
                  "-psk_identity", "yev-psk"], delay=1)
        log = srv.finish()
        check("psk yev server <- openssl 1.3",
              "Reused, TLSv1.3" in out
              and "ping-from-openssl" in out
              and "identity=psk:yev-psk" in log,
              f"out={out[-300:]!r} log={log!r}")
        # YEV client -> OpenSSL s_server -rev (echo reversed).
        for version, cipher_args, opts in [
                (771, ["-tls1_2", "-cipher",
                       "ECDHE-PSK-CHACHA20-POLY1305"],
                 ["max=771"]),
                (772, ["-tls1_3"], ["min=772"])]:
            port = free_port()
            proc = subprocess.Popen(
                ["openssl", "s_server", "-accept", str(port),
                 "-rev", "-nocert", "-psk", PSK_HEX,
                 "-psk_identity", "yev-psk", *cipher_args],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            time.sleep(1)
            rc, out = yev_client(
                client, port, tmp, ca=None,
                opts=opts + ["psk_identity=yev-psk",
                             f"psk_key_hex={PSK_HEX}",
                             "expect_reverse=1"])
            proc.kill()
            check(f"psk yev client -> openssl {version}",
                  rc == 0 and "TLS CLIENT OK" in out
                  and "identity=psk:yev-psk" in out, out)
        # YEV <-> YEV PSK both versions.
        for version, opts in [(771, ["max=771"]),
                              (772, ["min=772"])]:
            srv = YevServer(
                server, tmp, None,
                opts=opts + ["psk_identity=yev-psk",
                             f"psk_key_hex={PSK_HEX}"])
            rc, out = yev_client(
                client, srv.port, tmp, ca=None,
                opts=opts + ["psk_identity=yev-psk",
                             f"psk_key_hex={PSK_HEX}"])
            log = srv.finish()
            check(f"psk yev<->yev {version}",
                  rc == 0 and "TLS CLIENT OK" in out
                  and "identity=psk:yev-psk" in log,
                  f"out={out!r} log={log!r}")

        for suite_id, suite_name in [
                (53249, "ECDHE-PSK-AES128-GCM-SHA256"),
                (53250, "ECDHE-PSK-AES256-GCM-SHA384")]:
            srv = YevServer(
                server, tmp, None,
                opts=["max=771", f"suite={suite_id}",
                      "psk_identity=yev-psk",
                      f"psk_key_hex={PSK_HEX}"])
            rc, out = yev_client(
                client, srv.port, tmp, ca=None,
                opts=["max=771", f"suite={suite_id}",
                      "psk_identity=yev-psk",
                      f"psk_key_hex={PSK_HEX}"])
            log = srv.finish()
            check(f"psk yev<->yev {suite_name}",
                  rc == 0 and f"suite={suite_name}" in out
                  and "TLS SERVER OK" in log,
                  f"out={out!r} log={log!r}")

        # ---- Downgrade sentinel (raw peer) ----
        # A server that claims TLS 1.3 support (sentinel in
        # random) but negotiates 1.2 must be refused by a
        # client that offered 1.3.
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET,
                            socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]

        def sentinel_server():
            raw, _ = listener.accept()
            data = raw.recv(65536)
            # ClientHello session id echo not needed for 1.2.
            random = b"\x42" * 24 + bytes.fromhex(
                "444f574e47524401")
            body = (b"\x03\x03" + random + b"\x00"
                    + b"\xc0\x2f" + b"\x00")
            hello = b"\x02" + len(body).to_bytes(3, "big") \
                + body
            record = b"\x16\x03\x03" \
                + len(hello).to_bytes(2, "big") + hello
            raw.sendall(record)
            time.sleep(1)
            raw.close()
            listener.close()

        thread = threading.Thread(target=sentinel_server,
                                  daemon=True)
        thread.start()
        rc, out = yev_client(client, port, tmp)
        thread.join(timeout=10)
        check("downgrade sentinel rejected",
              rc != 0 and "downgrade sentinel" in out, out)

    passed = sum(CHECKS)
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    if passed != len(CHECKS):
        print("CHECK TLS12 FAILED")
        return 1
    print("CHECK TLS12 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
