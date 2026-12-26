#!/usr/bin/env python3
"""Registry remainders (closure batch 9) end-to-end checks.

Proves the five closable-here registry remainders over real
TLS with independent peers (curl, Python ssl/http.client,
openssl for Ed25519 verification) plus the yevc client:

- self-service accounts: signup (operator opt-in), email
  verification via the mail spool, login, token
  create/list/revoke, TOTP enroll/confirm/login/replay/
  disable, password reset revoking tokens, CLI signup/login;
- transparency witnessing: signed Merkle checkpoint
  (openssl verifies the Ed25519 signature), inclusion
  proofs folded independently in Python, an external
  witness cosigning through the CLI, forked-head refusal;
- per-IP rate limits: one source IP trips, another does
  not, spoofed forwarding headers are ignored until the
  operator trusts a proxy, account routes have a default
  limit, 429 carries Retry-After;
- compression/chunked bodies: gzip/deflate responses
  (curl --compressed, raw Python, HEAD length), gzip +
  chunked publish, chunked JSON, TE+CL smuggling refusal,
  unsupported coding 415, decompression-bomb 413;
- HTTP/1.1 keep-alive: curl connection reuse, pipelined
  requests on one Python TLS connection, HTTP/1.0
  keep-alive, Connection: close honoured.

Preserved features are re-exercised on the same registry
(publish/search/channels/advisories/yank/blocklist/SBOM/
owners/audit/HTTP-2/concurrent downloads, consumer
add/build/run). A hosted public instance is deployment,
external, and is not claimed here.
"""
import base64
import concurrent.futures
import gzip
import hashlib
import hmac
import http.client
import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import zlib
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
            "-subj", "/CN=YEV closure9 ca",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            cwd=td)
    openssl("req", "-newkey", *ec, "-keyout", "leaf.key",
            "-out", "leaf.csr", "-nodes", "-subj", "/CN=localhost",
            cwd=td)
    Path(td, "leaf.ext").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:127.0.0.2\n"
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
        full["YEV_CACHE"] = str(Path(td, "cache"))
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
        'description = "closure9 trial math"\nlicense = "MIT"\n'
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
         http2=True, head=False, headers=None, timeout=60,
         extra=None):
    cmd = ["curl", "-sS", "-D", "-",
           "-w", "\n%{http_code} %{http_version}",
           "--cacert", str(ca),
           "--http2" if http2 else "--http1.1"]
    if head:
        cmd += ["-I"]
    if method:
        cmd += ["-X", method]
    if data is not None:
        if isinstance(data, (dict, list)):
            data = json.dumps(data)
        cmd += ["-H", "Content-Type: application/json",
                "--data", data]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    for header in headers or []:
        cmd += ["-H", header]
    cmd += extra or []
    cmd.append(url)
    r = run(cmd, timeout=timeout)
    head_text, _, rest = r.stdout.partition("\r\n\r\n")
    if not rest:
        head_text, _, rest = r.stdout.partition("\n\n")
    body, _, tail = rest.rpartition("\n")
    code, _, version = tail.partition(" ")
    return int(code or 0), version.strip(), body, head_text, r


def raw_tls(ca, port, payload, read_all=True):
    ctx = ssl.create_default_context(cafile=str(ca))
    ctx.set_alpn_protocols(["http/1.1"])
    with socket.create_connection(("127.0.0.1", port),
                                  timeout=15) as raw:
        with ctx.wrap_socket(raw, server_hostname="localhost") as s:
            s.sendall(payload)
            data = b""
            if read_all:
                while True:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            return data


def split_response(data):
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split()[1])
    headers = {}
    for line in head.split(b"\r\n")[1:]:
        if b":" in line:
            k, v = line.split(b":", 1)
            headers[k.strip().lower().decode()] = v.strip().decode()
    return status, headers, body


def spool_token(registry, kind):
    lines = (registry / ".registry" / "mail-outbox.jsonl") \
        .read_text().splitlines()
    for line in reversed(lines):
        entry = json.loads(line)
        if entry["kind"] == kind:
            return entry["token"]
    raise AssertionError(f"no {kind} mail in spool")


def totp_code(secret_base32, when=None):
    secret = base64.b32decode(secret_base32)
    counter = int((when or time.time()) // 30)
    mac = hmac.new(secret, struct.pack(">Q", counter),
                   hashlib.sha256).digest()
    offset = mac[-1] & 0x0f
    value = struct.unpack(">I", mac[offset:offset + 4])[0] \
        & 0x7fffffff
    return f"{value % 1_000_000:06d}"


def ed25519_verify_openssl(td, public_hex, message, sig_hex):
    der = bytes.fromhex("302a300506032b6570032100") \
        + bytes.fromhex(public_hex)
    pub = Path(td, "verify-pub.der")
    pub.write_bytes(der)
    msg = Path(td, "verify-msg.bin")
    msg.write_bytes(message)
    sig = Path(td, "verify-sig.bin")
    sig.write_bytes(bytes.fromhex(sig_hex))
    r = subprocess.run(
        ["openssl", "pkeyutl", "-verify", "-pubin",
         "-inkey", str(pub), "-keyform", "DER", "-rawin",
         "-in", str(msg), "-sigfile", str(sig)],
        capture_output=True, text=True, timeout=30)
    return r.returncode == 0


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}; run cargo build first")
        return 1
    # Scratch on disk, not the small shared tmpfs, unless the
    # caller chose TMPDIR (closure batch 8 lesson).
    tmp_parent = None
    if not os.environ.get("TMPDIR"):
        tmp_parent = ROOT / "target" / "check-tmp"
        tmp_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
            prefix="yev-closure9-", dir=tmp_parent) as td:
        td = Path(td)
        make_certs(td)
        registry = td / "registry"
        registry.mkdir()
        ca = td / "ca.pem"
        alice = token_add(registry, "alice")
        alice_key = td / "alice.yevkey"
        carol_key = td / "carol.yevkey"
        witness_key = td / "witness.yevkey"
        for key in (alice_key, carol_key, witness_key):
            check(f"keygen {key.name}",
                  run([str(YEVC), "keygen", str(key)]).returncode == 0)
        r = run([str(YEVC), "registry", "witness-init", str(registry)])
        check("witness-init creates checkpoint key",
              r.returncode == 0 and "checkpoint signer:" in r.stdout,
              r.stdout + r.stderr)
        r = run([str(YEVC), "registry", "witness-init", str(registry)])
        check("witness-init refuses to overwrite",
              r.returncode != 0, r.stdout + r.stderr)
        port = free_port()
        base = f"https://127.0.0.1:{port}"
        env = {"YEV_REGISTRY_TOKEN": alice,
               "YEV_REGISTRY_CA_FILE": str(ca),
               "YEV_CACHE": str(td / "cache")}
        big = (b"yev-closure9-compressible\n" * 4000)  # ~104 KiB
        server = Server(td, registry, port, env={
            "YEV_REGISTRY_SIGNUP": "1",
            "YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN": "1000"})
        try:
            # --- preserved: publish + routes over h2 -----
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.0.0",
                                  {"data/big.txt": big})),
                     base, "--sign-key", str(alice_key)], env=env)
            check("yevc publish mathx 1.0.0 (h2, gzip-accepting client)",
                  r.returncode == 0, r.stdout + r.stderr)
            code, ver, body, _, _ = curl(ca, base + "/search?q=mathx")
            check("h2 search preserved",
                  code == 200 and ver == "2" and "mathx" in body,
                  f"{code} {ver} {body[:200]}")

            # --- self-service accounts -------------------
            code, _, body, _, _ = curl(
                ca, base + "/accounts/signup", method="POST",
                data={"username": "carol",
                      "email": "carol@example.com",
                      "password": "correct horse battery"})
            check("signup carol 201, no token in response",
                  code == 201 and "yev_verify_" not in body,
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/signup", method="POST",
                data={"username": "carol",
                      "email": "other@example.com",
                      "password": "correct horse battery"})
            check("duplicate signup 409", code == 409, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/signup", method="POST",
                data={"username": "alice",
                      "email": "alice2@example.com",
                      "password": "correct horse battery"})
            check("signup cannot impersonate operator owner",
                  code == 409, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/signup", method="POST",
                data={"username": "dave",
                      "email": "dave@example.com",
                      "password": "short"})
            check("weak password 400", code == 400, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "correct horse battery"})
            check("login before verification 401",
                  code == 401, f"{code} {body}")
            verify_token = spool_token(registry, "verify")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/verify", method="POST",
                data={"username": "carol", "token": "yev_verify_nope"})
            check("wrong verification token 400",
                  code == 400, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/verify", method="POST",
                data={"username": "carol", "token": verify_token})
            carol_token = json.loads(body).get("token", "") \
                if code == 200 else ""
            check("verify issues a bearer token once",
                  code == 200 and carol_token.startswith("yev_"),
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/verify", method="POST",
                data={"username": "carol", "token": verify_token})
            check("verification token is single-use / already verified",
                  code in (400, 409), f"{code} {body}")
            # Carol publishes with her self-service token.
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "carolpkg", "1.0.0")), base,
                     "--sign-key", str(carol_key)],
                    env=dict(env, YEV_REGISTRY_TOKEN=carol_token))
            check("self-service account publishes a package",
                  r.returncode == 0, r.stdout + r.stderr)
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "wrong password here"})
            check("wrong password 401 generic",
                  code == 401 and "invalid username or password" in body,
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "correct horse battery"})
            login_token = json.loads(body).get("token", "") \
                if code == 200 else ""
            check("login issues a token",
                  code == 200 and login_token.startswith("yev_"),
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/me", token=login_token)
            check("GET /accounts/me",
                  code == 200
                  and json.loads(body)["email"] == "carol@example.com",
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/tokens", method="POST",
                data={"label": "ci"}, token=login_token)
            ci_token = json.loads(body).get("token", "") \
                if code == 201 else ""
            check("create labelled token",
                  code == 201 and ci_token.startswith("yev_"),
                  f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/tokens", token=login_token)
            tokens = json.loads(body).get("tokens", []) \
                if code == 200 else []
            ci = [t for t in tokens if t.get("label") == "ci"]
            check("list own tokens with labels, no secrets",
                  code == 200 and len(ci) == 1
                  and ci_token not in body, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/tokens/revoke", method="POST",
                data={"id": ci[0]["id"] if ci else "x" * 12},
                token=login_token)
            check("revoke own token", code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/me", token=ci_token)
            check("revoked token refused", code == 401, f"{code} {body}")
            # CLI account flow for a second user.
            cli_env = dict(env, YEV_REGISTRY_PASSWORD="cli password 12345")
            r = run([str(YEVC), "registry", "account", "signup",
                     base, "erin", "erin@example.com"], env=cli_env)
            check("CLI account signup",
                  r.returncode == 0, r.stdout + r.stderr)
            erin_verify = spool_token(registry, "verify")
            r = run([str(YEVC), "registry", "account", "verify",
                     base, "erin"],
                    env=dict(cli_env,
                             YEV_REGISTRY_ACCOUNT_TOKEN=erin_verify))
            check("CLI account verify",
                  r.returncode == 0 and "yev_" in r.stdout,
                  r.stdout + r.stderr)
            r = run([str(YEVC), "registry", "account", "login",
                     base, "erin"], env=cli_env)
            check("CLI account login",
                  r.returncode == 0 and "yev_" in r.stdout,
                  r.stdout + r.stderr)

            # --- TOTP -------------------------------------
            code, _, body, _, _ = curl(
                ca, base + "/accounts/totp/enroll", method="POST",
                data={}, token=login_token)
            secret = json.loads(body).get("secret", "") \
                if code == 200 else ""
            check("totp enroll returns secret + otpauth URI",
                  code == 200 and len(secret) == 32
                  and "algorithm=SHA256" in body, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/totp/confirm", method="POST",
                data={"code": totp_code(secret)}, token=login_token)
            check("totp confirm with independent HMAC-SHA256 code",
                  code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "correct horse battery"})
            check("login without totp refused",
                  code == 401 and "totp" in body, f"{code} {body}")
            good_code = totp_code(secret, time.time() + 30)  # next step: confirm consumed current
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "correct horse battery",
                      "totp": good_code})
            check("login with totp", code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "correct horse battery",
                      "totp": good_code})
            check("totp code cannot be replayed",
                  code == 401, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/totp/disable", method="POST",
                data={"password": "correct horse battery",
                      "code": totp_code(secret)},
                token=login_token)
            check("totp disable with password + code",
                  code == 200, f"{code} {body}")

            # --- password reset ---------------------------
            code, _, body, _, _ = curl(
                ca, base + "/accounts/password-reset", method="POST",
                data={"username": "carol"})
            check("password reset request 202",
                  code == 202, f"{code} {body}")
            code2, _, body2, _, _ = curl(
                ca, base + "/accounts/password-reset", method="POST",
                data={"username": "nobody-here"})
            check("reset for unknown user answers identically",
                  code2 == 202 and body2 == body, f"{code2} {body2}")
            reset_token = spool_token(registry, "password-reset")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/password-reset/confirm",
                method="POST",
                data={"username": "carol", "token": reset_token,
                      "password": "a brand new password"})
            check("password reset confirm", code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/me", token=login_token)
            check("reset revoked previous tokens",
                  code == 401, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "a brand new password"})
            carol_token = json.loads(body).get("token", "") \
                if code == 200 else ""
            check("login with reset password",
                  code == 200 and carol_token.startswith("yev_"),
                  f"{code} {body}")
            accounts_text = (registry / ".registry" / "accounts.json") \
                .read_text()
            check("accounts file holds no clear password/token",
                  "correct horse" not in accounts_text
                  and "a brand new" not in accounts_text
                  and carol_token not in accounts_text)
            audit_text = (registry / ".registry" / "audit.log") \
                .read_text()
            check("audit log holds no password/token material",
                  "correct horse" not in audit_text
                  and carol_token not in audit_text
                  and verify_token not in audit_text)

            # --- transparency witnessing ------------------
            code, _, body, _, _ = curl(
                ca, base + "/transparency/checkpoint")
            checkpoint = json.loads(body) if code == 200 else {}
            check("signed checkpoint served",
                  code == 200 and checkpoint.get("signed") is True
                  and checkpoint.get("entries", 0) > 5,
                  f"{code} {body[:300]}")
            message = (
                "yev-registry-checkpoint v1\n"
                f"entries={checkpoint.get('entries')}\n"
                f"head={checkpoint.get('head')}\n"
                f"root={checkpoint.get('root')}\n"
                f"ts={checkpoint.get('ts')}\n").encode()
            check("openssl verifies checkpoint Ed25519 signature",
                  ed25519_verify_openssl(
                      td, checkpoint.get("signer", ""), message,
                      checkpoint.get("signature", "")))
            # Inclusion proofs fold to the root in Python.
            entries = checkpoint["entries"]
            proofs_ok = True
            for seq in (1, entries // 2, entries):
                code, _, body, _, _ = curl(
                    ca, base + f"/transparency/proof/{seq}")
                proof = json.loads(body) if code == 200 else {}
                current = hashlib.sha256(
                    b"\x00" + bytes.fromhex(
                        proof.get("entry_hash", ""))).hexdigest()
                for step in proof.get("proof", []):
                    if step["side"] == "left":
                        current = hashlib.sha256(
                            b"\x01" + bytes.fromhex(step["hash"])
                            + bytes.fromhex(current)).hexdigest()
                    else:
                        current = hashlib.sha256(
                            b"\x01" + bytes.fromhex(current)
                            + bytes.fromhex(step["hash"])).hexdigest()
                proofs_ok = proofs_ok and code == 200 \
                    and current == checkpoint["root"] \
                    and proof.get("leaf_hash") == hashlib.sha256(
                        b"\x00" + bytes.fromhex(
                            proof["entry_hash"])).hexdigest()
            check("Merkle inclusion proofs fold to checkpoint root",
                  proofs_ok)
            code, _, body, _, _ = curl(
                ca, base + "/transparency/log?limit=3")
            check("transparency log page",
                  code == 200
                  and len(json.loads(body)["log"]) == 3,
                  f"{code} {body[:200]}")
            # External witness cosigns through the CLI.
            r = run([str(YEVC), "registry", "witness", base,
                     "--key", str(witness_key),
                     "--name", "closure9-witness"], env=env)
            check("witness CLI verifies + cosigns checkpoint",
                  r.returncode == 0 and "witnessed" in r.stdout,
                  r.stdout + r.stderr)
            witness_pub = Path(str(witness_key) + ".pub") \
                .read_text().splitlines()[-1].strip()
            code, _, body, _, _ = curl(
                ca, base + "/transparency/checkpoint")
            checkpoint2 = json.loads(body) if code == 200 else {}
            cosigs = checkpoint2.get("cosignatures", [])
            check("checkpoint carries the witness cosignature",
                  any(c.get("witness") == witness_pub for c in cosigs),
                  body[:400])
            if cosigs:
                cosig = [c for c in cosigs
                         if c.get("witness") == witness_pub][0]
                cosig_message = (
                    "yev-registry-checkpoint v1\n"
                    f"entries={cosig['entries']}\n"
                    f"head={cosig['head']}\n"
                    f"root={cosig['root']}\n"
                    f"ts={cosig['ts']}\n").encode()
                check("openssl verifies witness cosignature",
                      ed25519_verify_openssl(
                          td, witness_pub, cosig_message,
                          cosig["signature"]))
            # Forked head cosignature refused: sign a root the
            # registry does not have (via a second witness key
            # would need signing in Python; instead replay the
            # real cosignature against a tampered root).
            if cosigs:
                forged = dict(cosigs[0])
                forged["root"] = hashlib.sha256(b"fork").hexdigest()
                code, _, body, _, _ = curl(
                    ca, base + "/transparency/witness",
                    method="POST", data=forged)
                check("forked-head cosignature refused 422",
                      code == 422, f"{code} {body}")

            # --- compression ------------------------------
            big_url = base + "/packages/mathx/1.0.0/files/data/big.txt"
            out = td / "big-curl.txt"
            r = run(["curl", "-sS", "--http1.1", "--compressed",
                     "--cacert", str(ca), "-o", str(out), big_url])
            check("curl --compressed http/1.1 download intact",
                  r.returncode == 0
                  and hashlib.sha256(out.read_bytes()).hexdigest()
                  == hashlib.sha256(big).hexdigest(),
                  r.stdout + r.stderr)
            out2 = td / "big-curl-h2.txt"
            r = run(["curl", "-sS", "--http2", "--compressed",
                     "--cacert", str(ca), "-o", str(out2), big_url])
            check("curl --compressed h2 download intact",
                  r.returncode == 0
                  and out2.read_bytes() == big, r.stdout + r.stderr)
            # Raw Python: gzip on the wire, smaller, inflates.
            data = raw_tls(
                ca, port,
                b"GET /packages/mathx/1.0.0/files/data/big.txt HTTP/1.1\r\n"
                b"Host: localhost\r\nAccept-Encoding: gzip\r\n"
                b"Connection: close\r\n\r\n")
            status, headers, body = split_response(data)
            check("gzip response coding + Vary + smaller on wire",
                  status == 200
                  and headers.get("content-encoding") == "gzip"
                  and "accept-encoding" in headers.get("vary", "").lower()
                  and len(body) < len(big) // 4
                  and gzip.decompress(body) == big,
                  f"{status} {headers} {len(body)}")
            gzip_len = len(body)
            data = raw_tls(
                ca, port,
                b"GET /packages/mathx/1.0.0/files/data/big.txt HTTP/1.1\r\n"
                b"Host: localhost\r\nAccept-Encoding: deflate\r\n"
                b"Connection: close\r\n\r\n")
            status, headers, body = split_response(data)
            check("deflate response coding inflates",
                  status == 200
                  and headers.get("content-encoding") == "deflate"
                  and zlib.decompress(body) == big,
                  f"{status} {headers}")
            data = raw_tls(
                ca, port,
                b"GET /packages/mathx/1.0.0/files/data/big.txt HTTP/1.1\r\n"
                b"Host: localhost\r\nAccept-Encoding: gzip;q=0\r\n"
                b"Connection: close\r\n\r\n")
            status, headers, body = split_response(data)
            check("gzip;q=0 gets identity",
                  status == 200
                  and "content-encoding" not in headers
                  and body == big, f"{status} {headers}")
            data = raw_tls(
                ca, port,
                b"HEAD /packages/mathx/1.0.0/files/data/big.txt HTTP/1.1\r\n"
                b"Host: localhost\r\nAccept-Encoding: gzip\r\n"
                b"Connection: close\r\n\r\n")
            status, headers, body = split_response(data)
            check("HEAD gzip Content-Length matches GET, no body",
                  status == 200 and body == b""
                  and int(headers.get("content-length", "0"))
                  == gzip_len, f"{status} {headers} {len(body)}")

            # --- chunked + compressed request bodies ------
            tar_path = td / "mathx-1.1.0.tar"
            r = run([str(YEVC), "package",
                     str(make_lib(td, "mathx", "1.1.0")),
                     "-o", str(tar_path),
                     "--sign-key", str(alice_key)], env=env)
            check("yevc package signed tar for chunked publish",
                  r.returncode == 0 and tar_path.exists(),
                  r.stdout + r.stderr)
            tar_gz = td / "mathx-1.1.0.tar.gz"
            tar_gz.write_bytes(gzip.compress(tar_path.read_bytes()))
            r = run(["curl", "-sS", "--http1.1", "--cacert", str(ca),
                     "-w", "\n%{http_code}", "-X", "PUT",
                     "-H", f"Authorization: Bearer {alice}",
                     "-H", "Content-Encoding: gzip",
                     "-H", "Transfer-Encoding: chunked",
                     "--data-binary", f"@{tar_gz}",
                     base + "/packages/mathx/1.1.0"])
            check("curl chunked+gzip publish 201",
                  r.stdout.rstrip().endswith("201"),
                  r.stdout + r.stderr)
            # Chunked JSON with extensions + trailers (raw).
            payload = json.dumps({"version": "1.1.0"}).encode()
            half = len(payload) // 2
            chunked = (
                f"{half:x};ext=1\r\n".encode() + payload[:half]
                + b"\r\n"
                + f"{len(payload) - half:x}\r\n".encode()
                + payload[half:]
                + b"\r\n0\r\nX-Trailer: done\r\n\r\n")
            data = raw_tls(
                ca, port,
                b"POST /packages/mathx/channels/stable HTTP/1.1\r\n"
                b"Host: localhost\r\n"
                + f"Authorization: Bearer {alice}\r\n".encode()
                + b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n"
                b"Connection: close\r\n\r\n" + chunked)
            status, _, body = split_response(data)
            check("raw chunked JSON (extensions+trailers) accepted",
                  status == 200, f"{status} {body[:200]}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/channels/stable")
            check("channel set by chunked request is visible",
                  code == 200
                  and json.loads(body)["version"] == "1.1.0",
                  f"{code} {body}")
            # Smuggling shape and bad codings.
            data = raw_tls(
                ca, port,
                b"POST /packages/mathx/channels/stable HTTP/1.1\r\n"
                b"Host: localhost\r\nContent-Length: 3\r\n"
                b"Transfer-Encoding: chunked\r\n"
                b"Connection: close\r\n\r\n0\r\n\r\nabc")
            status, _, _ = split_response(data)
            check("TE+CL together refused 400", status == 400,
                  f"{status}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/1.1.0/yank",
                method="POST", data="{}", token=alice,
                headers=["Content-Encoding: br"])
            check("unsupported Content-Encoding 415",
                  code == 415, f"{code} {body}")
            bomb = td / "bomb.gz"
            bomb.write_bytes(gzip.compress(b"\0" * (17 * 1024 * 1024)))
            r = run(["curl", "-sS", "--http1.1", "--cacert", str(ca),
                     "-w", "\n%{http_code}", "-X", "PUT",
                     "-H", f"Authorization: Bearer {alice}",
                     "-H", "Content-Encoding: gzip",
                     "--data-binary", f"@{bomb}",
                     base + "/packages/mathx/9.9.9"])
            check("decompression bomb over cap refused 413",
                  r.stdout.rstrip().endswith("413"),
                  r.stdout[-200:] + r.stderr)

            # --- HTTP/1.1 keep-alive ----------------------
            r = run(["curl", "-sS", "--http1.1", "--cacert", str(ca),
                     "-o", "/dev/null", "-o", "/dev/null",
                     "-w", "%{http_code} %{num_connects}\n",
                     base + "/packages/mathx",
                     base + "/search?q=mathx"])
            lines = [ln for ln in r.stdout.splitlines() if ln]
            check("curl reuses one http/1.1 connection",
                  lines == ["200 1", "200 0"],
                  r.stdout + r.stderr)
            # Pipelined: two requests in one write, two
            # responses read by Content-Length framing.
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["http/1.1"])
            with socket.create_connection(("127.0.0.1", port),
                                          timeout=15) as raw_sock:
                with ctx.wrap_socket(
                        raw_sock, server_hostname="localhost") as s:
                    s.sendall(
                        b"GET /packages/mathx HTTP/1.1\r\n"
                        b"Host: localhost\r\n\r\n"
                        b"GET /search?q=mathx HTTP/1.1\r\n"
                        b"Host: localhost\r\n"
                        b"Connection: close\r\n\r\n")
                    buf = b""
                    responses = []
                    while len(responses) < 2:
                        while b"\r\n\r\n" not in buf:
                            chunk = s.recv(65536)
                            assert chunk, "closed mid-pipeline"
                            buf += chunk
                        head, _, rest = buf.partition(b"\r\n\r\n")
                        length = 0
                        for line in head.split(b"\r\n")[1:]:
                            if line.lower().startswith(
                                    b"content-length:"):
                                length = int(line.split(b":")[1])
                        while len(rest) < length:
                            chunk = s.recv(65536)
                            assert chunk, "closed mid-body"
                            rest += chunk
                        responses.append(
                            (head, rest[:length]))
                        buf = rest[length:]
                    check("pipelined requests answered in order",
                          b"200" in responses[0][0].split(b"\r\n")[0]
                          and b"mathx" in responses[0][1]
                          and b"mathx" in responses[1][1]
                          and b"keep-alive"
                          in responses[0][0].lower()
                          and b"close" in responses[1][0].lower(),
                          str(responses)[:300])
                    check("Connection: close then closes",
                          s.recv(1024) == b"")
            # http.client over TLS, two requests, one socket.
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["http/1.1"])
            conn = http.client.HTTPSConnection(
                "127.0.0.1", port, context=ctx, timeout=15)
            conn.request("GET", "/packages/mathx",
                         headers={"Host": "localhost"})
            resp1 = conn.getresponse()
            body1 = resp1.read()
            conn.request("GET", "/packages/carolpkg",
                         headers={"Host": "localhost",
                                  "Connection": "close"})
            resp2 = conn.getresponse()
            body2 = resp2.read()
            conn.close()
            check("http.client keep-alive two requests",
                  resp1.status == 200 and b"mathx" in body1
                  and resp2.status == 200 and b"carolpkg" in body2,
                  f"{resp1.status} {resp2.status}")
            # HTTP/1.0 with keep-alive (dedicated socket).
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["http/1.1"])
            with socket.create_connection(("127.0.0.1", port),
                                          timeout=15) as raw_sock:
                with ctx.wrap_socket(
                        raw_sock, server_hostname="localhost") as s:
                    s.sendall(
                        b"GET /packages/mathx HTTP/1.0\r\n"
                        b"Host: localhost\r\n"
                        b"Connection: keep-alive\r\n\r\n")
                    buf = b""
                    while b"\r\n\r\n" not in buf:
                        buf += s.recv(65536)
                    head, _, rest = buf.partition(b"\r\n\r\n")
                    length = int([ln.split(b":")[1]
                                  for ln in head.split(b"\r\n")
                                  if ln.lower().startswith(
                                      b"content-length:")][0])
                    while len(rest) < length:
                        rest += s.recv(65536)
                    s.sendall(
                        b"GET /search?q=carolpkg HTTP/1.0\r\n"
                        b"Host: localhost\r\n\r\n")
                    buf2 = rest[length:]
                    while b"\r\n\r\n" not in buf2:
                        chunk = s.recv(65536)
                        if not chunk:
                            break
                        buf2 += chunk
                    check("HTTP/1.0 keep-alive serves a second request",
                          b"keep-alive" in head.lower()
                          and b"200" in buf2.split(b"\r\n")[0],
                          f"{head[:200]} {buf2[:200]}")

            # --- preserved features spot checks -----------
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/1.0.0/sbom.json")
            check("SBOM preserved",
                  code == 200 and "CycloneDX" in body, f"{code}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/owners")
            check("owners preserved",
                  code == 200 and "alice" in body, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/1.0.0/yank",
                method="POST", data={}, token=alice)
            check("yank preserved", code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("yanked file 410", code == 410, f"{code}")
            code, _, body, _, _ = curl(
                ca, base + "/packages/mathx/1.0.0/unyank",
                method="POST", data={}, token=alice)
            check("unyank preserved", code == 200, f"{code} {body}")
            r = run([str(YEVC), "registry", "block",
                     str(registry), "carolpkg"])
            code, _, body, _, _ = curl(ca, base + "/packages/carolpkg")
            check("blocklist preserved over https",
                  r.returncode == 0 and code == 403, f"{code} {body}")
            r = run([str(YEVC), "registry", "unblock",
                     str(registry), "carolpkg"])
            code, _, body, _, _ = curl(ca, base + "/packages/carolpkg")
            check("unblock restores package",
                  r.returncode == 0 and code == 200, f"{code}")
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                results = list(pool.map(
                    lambda i: curl(
                        ca, base + "/packages/mathx/1.1.0/yev-package.json",
                        http2=(i % 2 == 0), timeout=120),
                    range(12)))
            check("12 concurrent downloads (mixed h2/1.1)",
                  all(c == 200 for c, _, _, _, _ in results),
                  str([(c, v) for c, v, _, _, _ in results]))
            # Consumer add/build/run (client decodes gzip).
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
            check("consumer add mathx stable",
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
            r = run([str(YEVC), "registry", "audit", str(registry)])
            check("audit chain verifies after all mutations",
                  r.returncode == 0, r.stdout + r.stderr)
        finally:
            server.stop()

        # --- per-IP rate limit ------------------------------
        (registry / ".registry" / "rate-ip.json").unlink(
            missing_ok=True)
        server = Server(td, registry, port, env={
            "YEV_REGISTRY_SIGNUP": "1",
            "YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN": "5"})
        try:
            codes = []
            retry_after = ""
            for _ in range(7):
                code, _, _, head, _ = curl(
                    ca, base + "/packages/mathx", http2=False)
                codes.append(code)
                if "retry-after:" in head.lower():
                    retry_after = head.lower()
            check("per-IP limit trips after 5 requests/min",
                  codes[:5] == [200] * 5 and 429 in codes[5:],
                  str(codes))
            check("429 carries Retry-After",
                  "retry-after:" in retry_after, retry_after[:200])
            code, _, _, _, _ = curl(
                ca, base + "/packages/mathx", http2=False,
                headers=["X-Forwarded-For: 1.2.3.4",
                         "x-yev-internal-peer: 1.2.3.4"])
            check("spoofed forwarding headers do not evade per-IP limit",
                  code == 429, f"{code}")
            code, _, body, _, r = curl(
                ca, base + "/packages/mathx",
                http2=False, extra=["--interface", "127.0.0.2"])
            check("a different source IP is not limited",
                  code == 200 and "mathx" in body,
                  f"{code} {body[:120]} {r.stderr}")
        finally:
            server.stop()

        # --- trusted proxy mode -----------------------------
        (registry / ".registry" / "rate-ip.json").unlink(
            missing_ok=True)
        server = Server(td, registry, port, env={
            "YEV_REGISTRY_SIGNUP": "1",
            "YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN": "5",
            "YEV_REGISTRY_TRUST_PROXY": "1"})
        try:
            codes = []
            for _ in range(6):
                code, _, _, _, _ = curl(
                    ca, base + "/packages/mathx", http2=False,
                    headers=["X-Forwarded-For: 1.2.3.4"])
                codes.append(code)
            check("trusted proxy: X-Forwarded-For client is limited",
                  codes[:5] == [200] * 5 and codes[5] == 429,
                  str(codes))
            code, _, _, _, _ = curl(
                ca, base + "/packages/mathx", http2=False,
                headers=["X-Forwarded-For: 5.6.7.8"])
            check("trusted proxy: other forwarded client passes",
                  code == 200, f"{code}")
        finally:
            server.stop()

        # --- account-route default per-IP limit -------------
        (registry / ".registry" / "rate-ip.json").unlink(
            missing_ok=True)
        server = Server(td, registry, port, env={
            "YEV_REGISTRY_SIGNUP": "1"})
        try:
            codes = []
            for _ in range(31):
                code, _, _, _, _ = curl(
                    ca, base + "/accounts/signup", method="POST",
                    http2=False,
                    data={"username": "carol",
                          "email": "carol@example.com",
                          "password": "correct horse battery"})
                codes.append(code)
            check("account routes default to 30/min/IP",
                  all(c == 409 for c in codes[:30])
                  and codes[30] == 429, str(codes))
            code, _, _, _, _ = curl(
                ca, base + "/packages/mathx", http2=False)
            check("non-account routes unlimited by default",
                  code == 200, f"{code}")
        finally:
            server.stop()

        # --- signup disabled: previous posture --------------
        (registry / ".registry" / "rate-ip.json").unlink(
            missing_ok=True)
        server = Server(td, registry, port, env={})
        try:
            code, _, body, _, _ = curl(
                ca, base + "/accounts/signup", method="POST",
                data={"username": "frank",
                      "email": "frank@example.com",
                      "password": "correct horse battery"})
            check("signup refused when operator did not enable it",
                  code == 403, f"{code} {body}")
            code, _, body, _, _ = curl(
                ca, base + "/accounts/login", method="POST",
                data={"username": "carol",
                      "password": "a brand new password"})
            check("existing account still logs in",
                  code == 200, f"{code} {body}")
            code, _, body, _, _ = curl(ca, base + "/packages/mathx")
            check("registry still serves packages",
                  code == 200 and "mathx" in body, f"{code}")
        finally:
            server.stop()

    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
