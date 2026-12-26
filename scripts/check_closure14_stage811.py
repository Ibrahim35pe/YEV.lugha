#!/usr/bin/env python3
"""Closure batch 14 track stages 8-11 checks.

- Stage 8 cloud mTLS: live against a Python ssl server that
  requires a client certificate (openssl-generated CA /
  server / client). Pooled and one-shot paths present the
  identity; no certificate fails the handshake; an
  incomplete cert/key pair is refused by name.
- Stage 9 formatter: a comment after the last parameter
  before `)` stays inside the parameter list (fn, empty
  params, line comment, trait method, typed lambda, fn
  type); a comment after `)` stays before the return
  type. Idempotence, comment preservation, run output.
- Stages 10-11 DNS DH: shared-secret derivation against
  Python's built-in pow (small vector, leading-zero
  padding, generated 1024-bit prime with 512-bit
  exponent), plus named refusals.
- Stages 10-11 kv: atomic compare-and-swap and
  get-or-put against a Python model, including a
  contended store lock held by this process (flock).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is last.
"""
import fcntl
import os
import random
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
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


def run(cmd, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def build_and_run(source, td, name, timeout=180):
    src = ROOT / f".closure14-{name}.yev"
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


# ---------------- formatter ----------------

FMT_CASES = [
    ("last param",
     "fn add(a: Int, b: Int /* last */) -> Int "
     "{ return a + b; }\n"
     "fn main() -> Int { println(add(1, 2)); return 0; }\n",
     ["fn add(a: Int, b: Int /* last */) -> Int {"]),
    ("empty params",
     "fn zero(/* none */) -> Int { return 0; }\n"
     "fn main() -> Int { println(zero()); return 0; }\n",
     ["fn zero( /* none */) -> Int {"]),
    ("line comment",
     "fn inc(a: Int // plus\n) -> Int { return a + 1; }\n"
     "fn main() -> Int { println(inc(1)); return 0; }\n",
     ["fn inc(a: Int // plus\n) -> Int {"]),
    ("after paren stays before ret",
     "fn after(a: Int) /* ret */ -> Int { return a; }\n"
     "fn main() -> Int { println(after(1)); return 0; }\n",
     ["fn after(a: Int) -> /* ret */ Int {"]),
    ("trait method",
     "trait T { fn get(self: &Self, k: Int /* key */)"
     " -> Int; }\n"
     "fn main() -> Int { return 0; }\n",
     ["fn get(self: &Self, k: Int /* key */) -> Int;"]),
    ("fn type and lambda",
     "fn inc(a: Int) -> Int { return a + 1; }\n"
     "fn main() -> Int {\n"
     "    let g: fn(Int /* arg */) -> Int = inc;\n"
     "    let f = |x: Int /* ex */| -> Int "
     "{ return x + 1; };\n"
     "    println(g(f(1)));\n    return 0;\n}\n",
     ["fn(Int /* arg */) -> Int",
      "|x: Int /* ex */| -> Int {"]),
    ("async postfix",
     "fn work(a: Int /* job */) async -> Int "
     "{ return a; }\n"
     "fn main() -> Int { return 0; }\n",
     ["fn work(a: Int /* job */) async -> Int {"]),
]


def comments_of(text):
    return sorted(re.findall(r"/\*.*?\*/|//[^\n]*", text, re.S))


def check_fmt(td):
    for label, source, kept in FMT_CASES:
        src = Path(td) / "sample.yev"
        src.write_text(source)
        r = run([str(YEVC), "fmt", str(src)], timeout=60)
        once = r.stdout
        missing = [k for k in kept if k not in once]
        check(f"fmt {label} in place",
              r.returncode == 0 and not missing,
              f"missing={missing} out={once!r} err={r.stderr}")
        src2 = Path(td) / "again.yev"
        src2.write_text(once)
        r2 = run([str(YEVC), "fmt", str(src2)], timeout=60)
        check(f"fmt {label} idempotent", r2.stdout == once,
              f"once={once!r} twice={r2.stdout!r}")
        check(f"fmt {label} comments preserved",
              comments_of(once) == comments_of(source),
              f"{comments_of(once)} vs {comments_of(source)}")
    prog = Path(td) / "run_fmt.yev"
    prog.write_text(FMT_CASES[5][1])
    r = run([str(YEVC), "run", str(prog)], timeout=180)
    check("fmt fn-type/lambda program runs (3)",
          r.returncode == 0 and r.stdout.strip() == "3",
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr}")


# ---------------- cloud mTLS ----------------

def make_certs(td):
    td = Path(td)

    def sh(*args):
        r = run(["openssl", *args], timeout=120)
        assert r.returncode == 0, r.stderr

    sh("req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "ca.key"), "-out", str(td / "ca.pem"),
       "-days", "2", "-subj", "/CN=YevTestCA")
    for name, cn in (("server", "localhost"),
                     ("client", "yev-client")):
        sh("req", "-newkey", "rsa:2048", "-nodes",
           "-keyout", str(td / f"{name}.key"),
           "-out", str(td / f"{name}.csr"),
           "-subj", f"/CN={cn}")
        ext = td / f"{name}.ext"
        ext.write_text(
            "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
        sh("x509", "-req", "-in", str(td / f"{name}.csr"),
           "-CA", str(td / "ca.pem"), "-CAkey",
           str(td / "ca.key"), "-CAcreateserial",
           "-out", str(td / f"{name}.pem"), "-days", "2",
           "-extfile", str(ext))


class MtlsServer(threading.Thread):
    def __init__(self, td):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(Path(td) / "server.pem",
                                 Path(td) / "server.key")
        self.ctx.load_verify_locations(Path(td) / "ca.pem")
        self.ctx.verify_mode = ssl.CERT_REQUIRED
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET,
                             socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]
        self.peers = []
        self.requests = 0
        self.connections = 0
        self.stop_flag = False

    def run(self):
        while not self.stop_flag:
            try:
                raw, _ = self.sock.accept()
            except (socket.timeout, OSError):
                continue
            try:
                conn = self.ctx.wrap_socket(raw, server_side=True)
            except (ssl.SSLError, OSError):
                raw.close()
                continue
            self.connections += 1
            cert = conn.getpeercert()
            subject = dict(x[0] for x in cert.get("subject", ()))
            self.peers.append(subject.get("commonName", ""))
            conn.settimeout(5)
            buf = b""
            try:
                while True:
                    while b"\r\n\r\n" not in buf:
                        chunk = conn.recv(4096)
                        if not chunk:
                            raise ConnectionError
                        buf += chunk
                    head, buf = buf.split(b"\r\n\r\n", 1)
                    self.requests += 1
                    close = b"connection: close" in head.lower()
                    body = b"hello-mtls"
                    conn.sendall(
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Length: " + str(len(body)).encode()
                        + b"\r\nConnection: "
                        + (b"close" if close else b"keep-alive")
                        + b"\r\n\r\n" + body)
                    if close:
                        break
            except (ssl.SSLError, OSError, ConnectionError):
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass


CLOUD_PROBE = r'''
import "std/cloud.yev";
fn read_pem(path: &String) -> String {
    match read_file(path) {
        Ok(content) => { return content; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let ca = read_pem(&"__TD__/ca.pem");
    let cert = read_pem(&"__TD__/client.pem");
    let key = read_pem(&"__TD__/client.key");
    let url = "https://localhost:__PORT__";
    // Pooled mTLS: two requests, one connection.
    var made = cloud_client_from_url_mtls(
        &url, &ca, &cert, &key);
    println("made_ok=" + to_string(made.ok));
    var client = made.client;
    client.max_retries = 0;
    cloud_set_keep_alive(&mut client, true);
    var resp = cloud_get(&mut client, &"/one");
    println("mtls1=" + to_string(resp.ok) + ":"
        + to_string(resp.status) + ":" + resp.body);
    resp = cloud_get(&mut client, &"/two");
    println("mtls2=" + to_string(resp.ok) + ":"
        + to_string(resp.status) + ":" + resp.body);
    println("pool_reused=" + to_string(client.pool_reused));
    cloud_close_pool(&mut client);
    // One-shot mTLS.
    var made2 = cloud_client_from_url_mtls(
        &url, &ca, &cert, &key);
    var client2 = made2.client;
    client2.max_retries = 0;
    resp = cloud_get(&mut client2, &"/three");
    println("mtls_oneshot=" + to_string(resp.ok) + ":"
        + resp.body);
    // No client certificate: server requires one.
    var made3 = cloud_client_from_url_tls(&url, &ca);
    var client3 = made3.client;
    client3.max_retries = 0;
    resp = cloud_get(&mut client3, &"/anon");
    println("anon_ok=" + to_string(resp.ok));
    // Incomplete pair refused at configuration time.
    var client4 = cloud_client_new(&"localhost", __PORT__);
    println("half_set=" + to_string(cloud_set_mtls(
        &mut client4, &ca, &"", &cert, &"")));
    var made5 = cloud_client_from_url_mtls(
        &url, &ca, &"", &key);
    println("half_url=" + to_string(made5.ok) + ":"
        + made5.error);
    // Half pair smuggled past the setters is refused at
    // connect time by name.
    var made6 = cloud_client_from_url_mtls(
        &url, &ca, &cert, &key);
    var client6 = made6.client;
    client6.max_retries = 0;
    client6.client_key_pem = "";
    resp = cloud_get(&mut client6, &"/half");
    println("half_connect=" + to_string(resp.ok) + ":"
        + resp.error);
    return 0;
}
'''


def check_cloud(td):
    make_certs(td)
    server = MtlsServer(td)
    server.start()
    try:
        source = (CLOUD_PROBE.replace("__TD__", td)
                  .replace("__PORT__", str(server.port)))
        r, got = build_and_run(source, td, "cloud14")
    finally:
        server.stop_flag = True
        server.join(timeout=3)
    check("cloud probe runs", r.returncode == 0,
          r.stderr[-1500:])
    check("mtls client made", got.get("made_ok") == "true",
          str(got))
    check("mtls pooled request 1",
          got.get("mtls1") == "true:200:hello-mtls", str(got))
    check("mtls pooled request 2",
          got.get("mtls2") == "true:200:hello-mtls", str(got))
    check("mtls pool reused connection",
          got.get("pool_reused") == "1", str(got))
    check("mtls one-shot request",
          got.get("mtls_oneshot") == "true:hello-mtls", str(got))
    check("no client cert refused by server",
          got.get("anon_ok") == "false", str(got))
    check("half pair set_mtls refused",
          got.get("half_set") == "false", str(got))
    check("half pair from_url refused by name",
          got.get("half_url", "").startswith("false:")
          and "together" in got.get("half_url", ""), str(got))
    check("half pair connect refused by name",
          got.get("half_connect", "").startswith("false:")
          and "together" in got.get("half_connect", ""), str(got))
    check("server saw client identity on both connections",
          server.peers == ["yev-client", "yev-client"],
          str(server.peers))
    check("server request count (2 pooled + 1 one-shot)",
          server.requests == 3, str(server.requests))


# ---------------- DNS DH ----------------

def gen_prime(bits, seed):
    rng = random.Random(seed)
    small = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37]
    while True:
        cand = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if any(cand % p == 0 for p in small):
            continue
        d, s = cand - 1, 0
        while d % 2 == 0:
            d //= 2
            s += 1
        ok = True
        for a in small:
            x = pow(a, d, cand)
            if x in (1, cand - 1):
                continue
            for _ in range(s - 1):
                x = x * x % cand
                if x == cand - 1:
                    break
            else:
                ok = False
                break
        if ok:
            return cand


DH_PROBE = r'''
import "std/dns_closure11.yev";
fn hex_value(b: Int) -> Int {
    if b >= 48 && b <= 57 { return b - 48; }
    if b >= 97 && b <= 102 { return b - 87; }
    return 0;
}
fn from_hex(s: &String) -> String {
    var out = "";
    var i = 0;
    while i + 1 < s.len() {
        out += byte_string(hex_value(s.byte_at(i)) * 16
            + hex_value(s.byte_at(i + 1)));
        i = i + 2;
    }
    return out;
}
fn to_hex(s: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        out += digits.slice(b / 16, b / 16 + 1);
        out += digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let prime = from_hex(&"__PRIME__");
    let peer = from_hex(&"__PEER__");
    let priv = from_hex(&"__PRIV__");
    let shared = dns11_dh_shared_secret(
        &prime, &peer, &priv);
    println("shared_ok=" + to_string(shared.ok));
    println("shared=" + to_hex(&shared.secret));
    let own = dns11_dh_public_value(
        &prime, &from_hex(&"02"), &priv);
    println("own_pub=" + to_hex(&own.secret));
    // Leading-zero padding on a two-byte prime.
    let small = dns11_dh_shared_secret(
        &from_hex(&"__SMALL_P__"),
        &from_hex(&"__SMALL_PEER__"),
        &from_hex(&"__SMALL_PRIV__"));
    println("small=" + to_hex(&small.secret));
    // Refusals.
    let p23 = from_hex(&"17");
    println("peer_p_minus_1=" + dns11_dh_shared_secret(
        &p23, &from_hex(&"16"),
        &from_hex(&"06")).error);
    println("peer_one=" + dns11_dh_shared_secret(
        &p23, &from_hex(&"01"),
        &from_hex(&"06")).error);
    println("even_prime=" + dns11_dh_shared_secret(
        &from_hex(&"18"), &from_hex(&"05"),
        &from_hex(&"06")).error);
    println("tiny_exponent=" + dns11_dh_shared_secret(
        &p23, &from_hex(&"08"),
        &from_hex(&"01")).error);
    var big_prime = from_hex(&"ff");
    var i = 0;
    while i < 256 {
        big_prime += from_hex(&"ff");
        i = i + 1;
    }
    println("oversize=" + dns11_dh_shared_secret(
        &big_prime, &from_hex(&"02"),
        &from_hex(&"06")).error);
    return 0;
}
'''


def check_dh(td):
    prime = gen_prime(1024, 14)
    rng = random.Random(15)
    priv = rng.getrandbits(512) | (1 << 511)
    peer_priv = rng.getrandbits(512) | (1 << 511)
    peer = pow(2, peer_priv, prime)
    expected_shared = pow(peer, priv, prime)
    expected_own = pow(2, priv, prime)
    width = (prime.bit_length() + 7) // 8
    # Two-byte prime whose secret needs a leading zero.
    small_p = 1009
    found = None
    for a in range(2, 60):
        for b in range(2, 60):
            secret = pow(pow(2, b, small_p), a, small_p)
            if secret < 16:
                found = (a, b, secret)
                break
        if found:
            break
    assert found
    a, b, small_secret = found
    source = (DH_PROBE
              .replace("__PRIME__", f"{prime:0{width * 2}x}")
              .replace("__PEER__", f"{peer:0{width * 2}x}")
              .replace("__PRIV__", f"{priv:0128x}")
              .replace("__SMALL_P__", f"{small_p:04x}")
              .replace("__SMALL_PEER__",
                       f"{pow(2, b, small_p):04x}")
              .replace("__SMALL_PRIV__", f"{a:02x}"))
    r, got = build_and_run(source, td, "dh14")
    check("dh probe runs", r.returncode == 0, r.stderr[-1500:])
    check("dh 1024-bit shared matches Python pow",
          got.get("shared_ok") == "true"
          and got.get("shared") ==
          f"{expected_shared:0{width * 2}x}",
          str(got.get("shared"))[:80])
    check("dh own public matches Python pow",
          got.get("own_pub") == f"{expected_own:0{width * 2}x}",
          str(got.get("own_pub"))[:80])
    check("dh secret padded with leading zero",
          got.get("small") == f"{small_secret:04x}",
          str(got.get("small")))
    check("dh peer p-1 refused",
          "outside [2, prime - 2]" in
          got.get("peer_p_minus_1", ""), str(got))
    check("dh peer 1 refused",
          "outside [2, prime - 2]" in got.get("peer_one", ""),
          str(got))
    check("dh even prime refused",
          got.get("even_prime") == "DH prime is even", str(got))
    check("dh exponent 1 refused",
          "smaller than 2" in got.get("tiny_exponent", ""),
          str(got))
    check("dh oversize prime refused",
          "longer than 256 bytes" in got.get("oversize", ""),
          str(got))


# ---------------- kv CAS ----------------

KV_PROBE = r'''
import "std/kv.yev";
fn main() -> Int {
    let path = "__PATH__";
    kv_clear(&path);
    println("create=" + to_string(kv_compare_and_swap(
        &path, &"k", Option::None, Option::Some("v1"))));
    println("create_again=" + to_string(
        kv_compare_and_swap(
            &path, &"k", Option::None,
            Option::Some("vx"))));
    println("stale=" + to_string(kv_compare_and_swap(
        &path, &"k", Option::Some("nope"),
        Option::Some("v2"))));
    println("update=" + to_string(kv_compare_and_swap(
        &path, &"k", Option::Some("v1"),
        Option::Some("v2"))));
    println("value=" + kv_get(&path, &"k"));
    println("get_or_put_existing=" + kv_get_or_put(
        &path, &"k", &"other"));
    println("get_or_put_new=" + kv_get_or_put(
        &path, &"fresh", &"made"));
    println("delete_stale=" + to_string(
        kv_compare_and_swap(
            &path, &"k", Option::Some("v1"),
            Option::None)));
    println("delete=" + to_string(kv_compare_and_swap(
        &path, &"k", Option::Some("v2"), Option::None)));
    println("has_after_delete=" + to_string(
        kv_has(&path, &"k")));
    println("delete_absent=" + to_string(
        kv_compare_and_swap(
            &path, &"k", Option::None, Option::None)));
    println("empty_value=" + to_string(
        kv_compare_and_swap(
            &path, &"e", Option::None,
            Option::Some(""))));
    println("empty_swap=" + to_string(
        kv_compare_and_swap(
            &path, &"e", Option::Some(""),
            Option::Some("filled"))));
    return 0;
}
'''

KV_LOCK_PROBE = r'''
import "std/kv.yev";
fn main() -> Int {
    let path = "__PATH__";
    println("cas=" + to_string(kv_compare_and_swap(
        &path, &"k", Option::Some("v2"),
        Option::Some("v3"))));
    println("value=" + kv_get(&path, &"k"));
    return 0;
}
'''


def check_kv(td):
    path = str(Path(td) / "cas.kv")
    r, got = build_and_run(
        KV_PROBE.replace("__PATH__", path), td, "kv14")
    check("kv probe runs", r.returncode == 0, r.stderr[-1500:])
    expected = {
        "create": "true", "create_again": "false",
        "stale": "false", "update": "true", "value": "v2",
        "get_or_put_existing": "v2",
        "get_or_put_new": "made",
        "delete_stale": "false", "delete": "true",
        "has_after_delete": "false",
        "delete_absent": "true",
        "empty_value": "true", "empty_swap": "true",
    }
    for key, want in expected.items():
        check(f"kv {key}={want}", got.get(key) == want,
              str(got.get(key)))
    # Restore k=v2, then hold the store lock from Python:
    # CAS must fail fast and leave the value untouched.
    with open(path, "a") as fh:
        fh.write("k=v2\n")
    lock_fh = open(path + ".lock", "a+")
    fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        r, got = build_and_run(
            KV_LOCK_PROBE.replace("__PATH__", path),
            td, "kv14lock")
    finally:
        fcntl.flock(lock_fh, fcntl.LOCK_UN)
        lock_fh.close()
    check("kv CAS under contended lock fails fast",
          got.get("cas") == "false"
          and got.get("value") == "v2", str(got))
    r, got = build_and_run(
        KV_LOCK_PROBE.replace("__PATH__", path), td, "kv14free")
    check("kv CAS after lock release succeeds",
          got.get("cas") == "true"
          and got.get("value") == "v3", str(got))


def main():
    with tempfile.TemporaryDirectory() as td:
        check_fmt(td)
        check_cloud(td)
        check_dh(td)
        check_kv(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
