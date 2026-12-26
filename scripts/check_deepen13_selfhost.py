"""Self-host wave 13 track 4 check: self-host HTTPS/Ed25519.

(1) HTTPS registry fetching in the YEV-written compiler (and
checker) through std/https.yev, imported into
selfhost/compiler.yev and selfhost/checker.yev: mandatory
certificate-chain and hostname verification against
$YEV_REGISTRY_CA_FILE or the system CA bundle, no skip-verify
mode anywhere. Verified against a local Python HTTPS registry
peer with openssl-generated certificates: signed-package
fetch, offline verified-cache reuse, wrong-hostname and
untrusted-CA rejection, https->http downgrade-redirect
refusal, and a missing CA file diagnostic. Stage 0 fetches
the same registry for comparison. No public network is used.

(2) Ed25519 package signature verification (RFC 8032, strict:
canonical encodings, small-order rejection, S < L) in the
self compiler and checker, over Stage 0's canonical payload.
Packages are signed here with a pure-Python RFC 8032 signer
(checked against the RFC test vector): valid signatures
accepted by Stage 0, self compiler and self checker; forged,
partial, unsupported-algorithm, malformed-hex, small-order-key
and S >= L signatures rejected by all three; signature policy
(YEV_REQUIRE_SIGNATURE / YEV_TRUSTED_PUBLIC_KEYS) honoured.

(3) `pkg:` resolution in the self checker: the resolver copied
from the compiler, so path/workspace/registry/yanked/cycle/
missing/tamper cases that Stage 0 and the self compiler
reject are now rejected by the checker too (E101), instead of
the wave-12 gradual acceptance.

(4) Match exhaustiveness in the self compiler (E103), mirroring
checker.yev's pattern summaries: Option/Result/enum/Bool,
integer/Char interval coverage (incl. the surrogate gap and
UInt64), struct/tuple catchall, guarded arms never covering.
The wave-12 named gap (self compiler alone accepting a
non-exhaustive match) is closed.

Enabling fixes, differentially tested below: pairwise
meta_join (import inlining was quadratic and OOMed on the
https import graph), f-string holes under hygiene renaming
(any import broke f"{x}"), and the os_random /
tcp_connect_timeout builtins in the self tools (std/crypto
and std/http need them), with AArch64 syscall translation
(getrandom, poll->ppoll, fcntl, getsockopt).

Byte-identical fixed point (the compiler now inlines the
std https graph when compiling itself); gen-2 fetches a
signed package over HTTPS, rejects a non-exhaustive match,
and emits AArch64.

Run:  python3 scripts/check_deepen13_selfhost.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import hashlib
import http.server
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))
FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=180, env=None, cwd=None):
    full_env = {k: v for k, v in os.environ.items()
                if not k.startswith("YEV_")}
    if env:
        full_env.update(env)
    try:
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True,
                           timeout=timeout, env=full_env,
                           cwd=cwd)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) \
            else (e.stderr or "")
        return "timeout", out, err


def fnv_hash(data: bytes) -> str:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


# ---- pure-Python Ed25519 signing (RFC 8032) ----
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _Q - 2, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _inv(x):
    return pow(x, _Q - 2, _Q)


_BY = 4 * _inv(5) % _Q
_BX = pow((_BY * _BY - 1) * _inv(_D * _BY * _BY + 1),
          (_Q + 3) // 8, _Q)
if (_BX * _BX - (_BY * _BY - 1) * _inv(_D * _BY * _BY + 1)) % _Q:
    _BX = _BX * _I % _Q
if _BX % 2:
    _BX = _Q - _BX
_B = [_BX, _BY]


def _edwards(P, Q):
    x1, y1 = P
    x2, y2 = Q
    return [(x1 * y2 + x2 * y1) * _inv(1 + _D * x1 * x2 * y1 * y2) % _Q,
            (y1 * y2 + x1 * x2) * _inv(1 - _D * x1 * x2 * y1 * y2) % _Q]


def _scalarmult(P, e):
    if e == 0:
        return [0, 1]
    Q = _scalarmult(P, e // 2)
    Q = _edwards(Q, Q)
    if e & 1:
        Q = _edwards(Q, P)
    return Q


def _encodepoint(P):
    x, y = P
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _secret_scalar(seed):
    h = hashlib.sha512(seed).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1)
                     for i in range(3, 254))
    return a, h


def ed25519_public_key(seed):
    a, _ = _secret_scalar(seed)
    return _encodepoint(_scalarmult(_B, a))


def ed25519_sign(seed, message):
    a, h = _secret_scalar(seed)
    pk = ed25519_public_key(seed)
    r = int.from_bytes(
        hashlib.sha512(h[32:64] + message).digest(),
        "little") % _L
    R = _scalarmult(_B, r)
    S = (r + int.from_bytes(
        hashlib.sha512(_encodepoint(R) + pk + message).digest(),
        "little") * a) % _L
    return _encodepoint(R) + S.to_bytes(32, "little")


SEED = bytes.fromhex(
    "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac0"
    "31cae7f60")
PUBLIC_KEY = ed25519_public_key(SEED)
assert PUBLIC_KEY.hex() == (
    "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a"
    "68f707511a")
assert ed25519_sign(SEED, b"").hex() == (
    "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0"
    "65224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595b"
    "be24655141438e7a100b")


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build",
                              ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def build_self(self, path, env=None, compiler=None):
        self.n += 1
        asm = self.tmp / f"build{self.n}.s"
        rc, _, err = run([compiler or self.tools["compiler"],
                          path, asm], env=env)
        if rc != 0:
            return None, err
        exe = self.tmp / f"build{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        if rc != 0:
            return None, err
        return exe, ""

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path,
                            "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")

    def invalid(self, name, text, code=None):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects"
              + (f" {code}" if code else ""), ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def pkg_valid(self, name, app_main, expected_out,
                  env=None):
        self.n += 1
        exe0 = self.tmp / f"pkg{self.n}_stage0"
        rc, _, err = run([YEVC, "build", app_main, "-o", exe0],
                         env=env)
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15, env=env)
        exe1, err = self.build_self(app_main, env=env)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15, env=env)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")
        rc, out, err = run([self.tools["checker"], app_main],
                           env=env)
        check(f"{name}: self checker accepts",
              rc == 0, (out + err).strip()[:300])

    def pkg_invalid(self, name, app_main, env=None,
                    needle="E101"):
        rc, out, err = run([YEVC, "build", app_main, "-o",
                            self.tmp / "pkg_bad_stage0"],
                           env=env)
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        self.n += 1
        rc, _, err = run([self.tools["compiler"], app_main,
                          self.tmp / f"pkg{self.n}.s"], env=env)
        check(f"{name}: self compiler rejects",
              rc != 0 and needle in err,
              err.strip()[:300])
        rc, out, err = run([self.tools["checker"], app_main],
                           env=env)
        check(f"{name}: self checker rejects",
              rc != 0 and needle in err,
              (out + err).strip()[:300])


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def manifest(name, version="0.1.0", entry="src/main.yev",
             deps=None, members=None):
    text = (f'[package]\nname = "{name}"\n'
            f'version = "{version}"\nentry = "{entry}"\n')
    if deps:
        text += "\n[dependencies]\n" + deps + "\n"
    if members:
        text += ('\n[workspace]\nmembers = ['
                 + ", ".join(f'"{m}"' for m in members)
                 + "]\n")
    return text


def publish(registry, name, version, files, entry="src/lib.yev",
            signature=None, sign=False, forge=False,
            tamper_file=False):
    """Write a published package dir with yev-package.json.

    sign=True signs with the RFC 8032 test seed; forge flips a
    signature byte after signing."""
    pkg_dir = registry / name / version
    listed = []
    for rel, text in sorted(files.items()):
        data = text.encode()
        write(pkg_dir / rel, text)
        listed.append({
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        })
    entry_hash = fnv_hash(files[entry].encode())
    meta = {"name": name, "version": version, "entry": entry,
            "entry-hash": entry_hash, "files": listed}
    if sign:
        payload = (
            "yev-package-signature v1\nalg=ed25519\n"
            f"name={name}\nversion={version}\nentry={entry}\n"
            f"entry-hash={entry_hash}\nfiles={len(listed)}\n")
        for f in sorted(listed, key=lambda f: f["path"]):
            payload += f"{f['sha256']} {f['size']} {f['path']}\n"
        sig = ed25519_sign(SEED, payload.encode())
        if forge:
            sig = bytes([sig[0] ^ 1]) + sig[1:]
        meta.update({
            "signing-alg": "ed25519",
            "signing-public-key": PUBLIC_KEY.hex(),
            "signature": sig.hex(),
        })
    if signature:
        meta.update(signature)
    write(pkg_dir / "yev-package.json",
          json.dumps(meta, separators=(",", ":")) + "\n")
    if tamper_file:
        write(pkg_dir / entry,
              files[entry] + "// tampered\n")
    return pkg_dir


def legacy_pkg(registry, name, version, body):
    return write(registry / name / version / "src/lib.yev",
                 body)


def make_certs(base):
    """CA + localhost server cert + wrong-host cert + other CA."""
    def sh(*cmd):
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"{cmd}: {r.stderr}")
    for ca in ("ca", "other-ca"):
        sh("openssl", "req", "-x509", "-newkey", "rsa:2048",
           "-keyout", base / f"{ca}.key", "-out", base / f"{ca}.pem",
           "-days", "2", "-nodes", "-subj", f"/CN=YEV {ca}",
           "-addext", "basicConstraints=critical,CA:TRUE")
    for name, san in (("srv", "DNS:localhost,IP:127.0.0.1"),
                      ("badhost", "DNS:other.example")):
        write(base / f"{name}.cnf",
              f"subjectAltName={san}\n")
        sh("openssl", "req", "-newkey", "rsa:2048",
           "-keyout", base / f"{name}.key",
           "-out", base / f"{name}.csr", "-nodes",
           "-subj", "/CN=localhost")
        sh("openssl", "x509", "-req", "-in", base / f"{name}.csr",
           "-CA", base / "ca.pem", "-CAkey", base / "ca.key",
           "-CAcreateserial", "-out", base / f"{name}.pem",
           "-days", "2", "-extfile", base / f"{name}.cnf")


class RegistryHandler(http.server.BaseHTTPRequestHandler):
    registry = None
    redirect_mode = None  # None | "downgrade" | "relative"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.redirect_mode == "downgrade" \
                and self.path.startswith("/packages/"):
            self.send_response(302)
            self.send_header(
                "Location",
                "http://127.0.0.1:9" + self.path)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.redirect_mode == "relative" \
                and self.path.startswith("/redir/"):
            self.send_response(302)
            self.send_header(
                "Location", self.path[len("/redir"):])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path = self.path.split("?")[0]
        parts = [p for p in path.split("/") if p]
        body = None
        if len(parts) == 2 and parts[0] == "packages":
            versions = sorted(
                d.name for d in
                (self.registry / parts[1]).iterdir()
                if d.is_dir())
            body = json.dumps(
                {"versions": versions, "yanked": []}).encode()
        elif len(parts) >= 4 and parts[0] == "packages":
            name, version = parts[1], parts[2]
            if parts[3] == "yev-package.json":
                f = self.registry / name / version \
                    / "yev-package.json"
                body = f.read_bytes() if f.exists() else None
            elif parts[3] == "files":
                rel = "/".join(parts[4:])
                f = self.registry / name / version / rel
                body = f.read_bytes() if f.exists() else None
        if body is None:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def serve_https(base, registry, cert="srv", redirect_mode=None):
    handler = type("H", (RegistryHandler,),
                   {"registry": registry,
                    "redirect_mode": redirect_mode})
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(base / f"{cert}.pem"),
                        str(base / f"{cert}.key"))
    server.socket = ctx.wrap_socket(server.socket,
                                    server_side=True)
    threading.Thread(target=server.serve_forever,
                     daemon=True).start()
    return server, server.server_address[1]


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        h = Harness(tmp)
        base = Path(tmp)

        # ---- os_random / tcp_connect_timeout builtins ----
        h.valid("os-random-builtin",
                "fn main() -> Int {"
                " println(os_random(32).len());"
                " println(os_random(1).len());"
                " println(os_random(0).len());"
                " println(os_random(0 - 5).len());"
                " println(os_random(1048577).len());"
                " return 0; }",
                "32\n1\n0\n0\n0\n")
        h.valid("tcp-connect-timeout-builtin",
                "fn main() -> Int {"
                " println(tcp_connect_timeout("
                "&\"127.0.0.1\", 1, 500));"
                " println(tcp_connect_timeout("
                "&\"localhost\", 1, 0));"
                " println(tcp_connect_timeout("
                "&\"127.0.0.1\", 70000, 10));"
                " println(tcp_connect_timeout("
                "&\"127.0.0.1\", 80, 0 - 1));"
                " return 0; }",
                "-1\n-1\n-1\n-1\n")
        h.invalid("os-random-arity",
                  "fn main() -> Int {"
                  " println(os_random()); return 0; }",
                  "E102")
        h.invalid("os-random-arg-type",
                  "fn main() -> Int {"
                  " println(os_random(\"x\")); return 0; }",
                  "E102")
        h.invalid("tcp-connect-timeout-arity",
                  "fn main() -> Int {"
                  " println(tcp_connect_timeout("
                  "&\"localhost\", 80)); return 0; }",
                  "E102")
        h.invalid("os-random-redefine",
                  "fn os_random(n: Int) -> String { \"x\" }"
                  "fn main() -> Int { return 0; }")

        # ---- f-string holes under hygiene renaming ----
        write(base / "fstr_helper.yev",
              "fn fstr_helper() -> Int { return 1; }\n")
        h.valid("fstring-with-import",
                'import "fstr_helper.yev";\n'
                "fn enc(cp: Int) -> String {"
                " let c: Char = toChar(cp);"
                " return f\"{c}\"; }"
                "fn main() -> Int {"
                " let x: Int = 41;"
                " println(f\"{x + fstr_helper()}\");"
                " println(enc(65));"
                " return 0; }",
                "42\nA\n")

        # ---- match exhaustiveness in the self compiler ----
        h.valid("exhaustive-option-result-enum",
                "enum Shape { Dot, Box(Int), Named(String) }"
                "fn main() -> Int {"
                " let o: Option<Int> = Option::Some(3);"
                " println(match o {"
                "   Some(v) => v, None => 0 });"
                " let r: Result<Int, String> ="
                "   Result::Err(\"no\");"
                " println(match r {"
                "   Ok(v) => v, Err(e) => e.len() });"
                " let s: Shape = Shape::Box(9);"
                " println(match s {"
                "   Dot => 0, Box(v) => v,"
                "   Named(n) => n.len() });"
                " return 0; }",
                "3\n2\n9\n")
        h.valid("exhaustive-bool-int-char-ranges",
                "fn main() -> Int {"
                " println(match true {"
                "   true => 1, false => 0 });"
                " let x: Int = 0 - 5;"
                " println(match x {"
                "   ..0 => 1, 0 => 2, 1.. => 3 });"
                " let b: Byte = 200u8;"
                " println(match b {"
                "   0..=127 => 1, 128..=255 => 2 });"
                " let c: Char = 'q';"
                " println(match c {"
                "   ..='\\u{D7FF}' => 5,"
                "   '\\u{E000}'.. => 6 });"
                " return 0; }",
                "1\n1\n2\n5\n")
        h.valid("exhaustive-uint64-struct-tuple-or-at",
                "struct P { x: Int, y: Int }"
                "fn main() -> Int {"
                " let u: UInt64 = 18446744073709551615u64;"
                " println(match u {"
                "   0..=100u64 => 1, 101u64.. => 2 });"
                " let p: P = P { x: 1, y: 2 };"
                " println(match p {"
                "   P { x: a, y: b } => a + b });"
                " let t = (true, 4);"
                " println(match t {"
                "   (flag, n) => if flag { n } else { 0 } });"
                " let x: Int = 7;"
                " println(match x {"
                "   1 | 2 => 10, v @ 3..=9 => v, _ => 0 });"
                " return 0; }",
                "2\n3\n4\n7\n")
        h.invalid("nonexhaustive-option",
                  "fn main() -> Int {"
                  " let o: Option<Int> = Option::Some(3);"
                  " return match o { Some(v) => v }; }",
                  "E103")
        h.invalid("nonexhaustive-result",
                  "fn main() -> Int {"
                  " let r: Result<Int, String> ="
                  "   Result::Ok(1);"
                  " return match r { Ok(v) => v }; }",
                  "E103")
        h.invalid("nonexhaustive-enum",
                  "enum Shape { Dot, Box(Int) }"
                  "fn main() -> Int {"
                  " let s: Shape = Shape::Dot;"
                  " return match s { Dot => 0 }; }",
                  "E103")
        h.invalid("nonexhaustive-bool",
                  "fn main() -> Int {"
                  " return match true { true => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-int-range-gap",
                  "fn main() -> Int { let x: Int = 5;"
                  " return match x {"
                  "   ..0 => 1, 1.. => 2 }; }",
                  "E103")
        h.invalid("nonexhaustive-char-gap",
                  "fn main() -> Int { let c: Char = 'b';"
                  " return match c { 'a'..='c' => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-byte-range",
                  "fn main() -> Int { let b: Byte = 3u8;"
                  " return match b { 0..=127 => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-struct-refutable",
                  "struct P { x: Int, y: Int }"
                  "fn main() -> Int {"
                  " let p: P = P { x: 1, y: 2 };"
                  " return match p {"
                  "   P { x: 1, .. } => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-tuple-refutable",
                  "fn main() -> Int {"
                  " let t = (true, 1);"
                  " return match t { (true, _) => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-string",
                  "fn main() -> Int { let s: String = \"a\";"
                  " return match s { \"a\" => 1 }; }",
                  "E103")
        h.invalid("nonexhaustive-guarded-arm",
                  "fn main() -> Int {"
                  " let o: Option<Int> = Option::None;"
                  " return match o {"
                  "   Some(v) => v,"
                  "   None if true => 0 }; }",
                  "E103")
        h.invalid("nonexhaustive-or-pattern",
                  "enum Shape { Dot, Box(Int), Named(String) }"
                  "fn main() -> Int {"
                  " let s: Shape = Shape::Dot;"
                  " return match s {"
                  "   Dot | Box(_) => 1 }; }",
                  "E103")

        # ---- pkg: resolution in the self checker ----
        proj = base / "pathdep"
        write(proj / "libfoo/yev.toml",
              manifest("foo", "1.2.3", "src/lib.yev"))
        write(proj / "libfoo/src/lib.yev",
              "fn foo_answer() -> Int { return 42; }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = { path = "../libfoo" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_answer()); return 0; }\n")
        h.pkg_valid("pkg-checker-path-dep", app_main, "42\n")

        # Checker sees package declarations: unknown name from
        # the package is now an error there too.
        bad_main = write(proj / "app/src/bad.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_missing()); return 0; }\n")
        rc, out, err = run([h.tools["checker"], bad_main])
        check("pkg-checker-unknown-name: checker rejects",
              rc != 0, (out + err).strip()[:300])

        proj = base / "missing"
        write(proj / "app/yev.toml", manifest("app"))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:nosuchpkg";\n'
                         "fn main() -> Int { return 0; }\n")
        h.pkg_invalid("pkg-checker-missing", app_main)

        proj = base / "cycle"
        write(proj / "liba/yev.toml",
              manifest("aaa", "1.0.0", "src/lib.yev",
                       deps='bbb = { path = "../libb" }'))
        write(proj / "liba/src/lib.yev",
              'import "pkg:bbb";\n'
              "fn aaa_value() -> Int { return bbb_value(); }\n")
        write(proj / "libb/yev.toml",
              manifest("bbb", "1.0.0", "src/lib.yev",
                       deps='aaa = { path = "../liba" }'))
        write(proj / "libb/src/lib.yev",
              'import "pkg:aaa";\n'
              "fn bbb_value() -> Int { return aaa_value(); }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='aaa = { path = "../liba" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:aaa";\n'
                         "fn main() -> Int {"
                         " println(aaa_value()); return 0; }\n")
        h.pkg_invalid("pkg-checker-cycle", app_main)

        # Registry range + yanked through the checker.
        proj = base / "registry"
        registry = proj / "app/yev-registry"
        for version, value in (("1.0.0", 10), ("1.2.0", 12)):
            publish(registry, "foo", version, {
                "src/lib.yev":
                    f"fn foo_value() -> Int {{ return {value}; }}\n",
                "yev.toml": manifest("foo", version,
                                     "src/lib.yev"),
            })
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")
        h.pkg_valid("pkg-checker-registry-range", app_main,
                    "12\n")
        write(registry / ".registry/yanked.json",
              json.dumps({"yanked": {"foo": ["1.2.0"]}}))
        h.pkg_valid("pkg-checker-yanked-excluded", app_main,
                    "10\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "1.2.0"'))
        h.pkg_invalid("pkg-checker-yanked-exact", app_main)
        (registry / ".registry/yanked.json").unlink()
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))

        # Tampered published package: checker rejects too.
        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, tamper_file=True)
        h.pkg_invalid("pkg-checker-file-tamper", app_main)

        # ---- Ed25519 signed packages (local registry) ----
        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, sign=True)
        h.pkg_valid("pkg-signed-valid", app_main, "12\n")
        # Signature policy: trusted key accepted, wrong key and
        # require-signature on unsigned rejected.
        h.pkg_valid("pkg-signed-trusted-key", app_main, "12\n",
                    env={"YEV_TRUSTED_PUBLIC_KEYS":
                         PUBLIC_KEY.hex()})
        h.pkg_invalid(
            "pkg-signed-untrusted-key", app_main,
            env={"YEV_TRUSTED_PUBLIC_KEYS": "ab" * 32},
            needle="E101")
        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        })
        h.pkg_invalid(
            "pkg-unsigned-require-signature", app_main,
            env={"YEV_REQUIRE_SIGNATURE": "1"}, needle="E101")

        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, sign=True, forge=True)
        h.pkg_invalid("pkg-signed-forged", app_main,
                      needle="signature verification FAILED")

        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, signature={"signing-alg": "ed25519",
                      "signing-public-key": PUBLIC_KEY.hex()})
        h.pkg_invalid("pkg-signed-partial", app_main,
                      needle="partial signature")

        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, signature={"signing-alg": "rsa",
                      "signing-public-key": PUBLIC_KEY.hex(),
                      "signature": "cd" * 64})
        h.pkg_invalid("pkg-signed-unsupported-alg", app_main,
                      needle="unsupported package signing")

        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, signature={"signing-alg": "ed25519",
                      "signing-public-key": "zz" * 32,
                      "signature": "cd" * 64})
        h.pkg_invalid("pkg-signed-malformed-key", app_main,
                      needle="not 32 bytes of hex")

        # Small-order public key (identity encoding) must not
        # verify, whatever the signature bytes are.
        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, signature={
            "signing-alg": "ed25519",
            "signing-public-key": "01" + "00" * 31,
            "signature": "01" + "00" * 63})
        h.pkg_invalid("pkg-signed-small-order-key", app_main,
                      needle="signature verification FAILED")

        # S >= L must not verify.
        s_big = (_L).to_bytes(32, "little").hex()
        publish(registry, "foo", "1.2.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.2.0", "src/lib.yev"),
        }, signature={
            "signing-alg": "ed25519",
            "signing-public-key": PUBLIC_KEY.hex(),
            "signature": PUBLIC_KEY.hex() + s_big})
        h.pkg_invalid("pkg-signed-s-too-big", app_main,
                      needle="signature verification FAILED")

        # ---- HTTPS registry fetch (local peer, openssl) ----
        openssl = shutil.which("openssl")
        check("openssl available for https peer",
              openssl is not None)
        https_proj = base / "https"
        https_registry = https_proj / "registry"
        publish(https_registry, "foo", "1.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 11; }\n",
            "yev.toml": manifest("foo", "1.0.0", "src/lib.yev"),
        }, sign=True)
        publish(https_registry, "foo", "1.1.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.1.0", "src/lib.yev"),
        }, sign=True)
        write(https_proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))
        https_main = write(
            https_proj / "app/src/main.yev",
            'import "pkg:foo";\n'
            "fn main() -> Int {"
            " println(foo_value()); return 0; }\n")
        https_env = {}
        if openssl:
            make_certs(https_proj)
            server, port = serve_https(https_proj,
                                       https_registry)
            try:
                https_env = {
                    "YEV_REGISTRY":
                        f"https://localhost:{port}",
                    "YEV_CACHE": str(https_proj / "cache-self"),
                    "YEV_REGISTRY_CA_FILE":
                        str(https_proj / "ca.pem"),
                }
                exe1, err = h.build_self(https_main,
                                         env=https_env)
                check("pkg-https-fetch: self compiler "
                      "builds+links", exe1 is not None,
                      err.strip()[:300])
                if exe1 is not None:
                    rc, out, err = run([exe1], timeout=15)
                    check("pkg-https-fetch: stdout",
                          (rc, out) == (0, "12\n"),
                          f"rc={rc} out={out!r} err={err!r}")
                rc, out, err = run(
                    [h.tools["checker"], https_main],
                    env=dict(https_env,
                             YEV_CACHE=str(
                                 https_proj / "cache-checker")))
                check("pkg-https-fetch: self checker accepts",
                      rc == 0, (out + err).strip()[:300])
                exe0 = https_proj / "https_stage0"
                rc, _, err = run(
                    [YEVC, "build", https_main, "-o", exe0],
                    env=dict(https_env,
                             YEV_CACHE=str(
                                 https_proj / "cache-stage0")))
                check("pkg-https-fetch: stage0 builds",
                      rc == 0, err.strip()[:300])
                if rc == 0:
                    rc, out, err = run([exe0], timeout=15)
                    check("pkg-https-fetch: stage0 stdout",
                          (rc, out) == (0, "12\n"),
                          f"rc={rc} out={out!r}")
                # Offline: verified cache only.
                exe1, err = h.build_self(
                    https_main,
                    env=dict(https_env, YEV_OFFLINE="1"))
                check("pkg-https-offline-cache: builds+links",
                      exe1 is not None, err.strip()[:300])
                if exe1 is not None:
                    rc, out, err = run([exe1], timeout=15)
                    check("pkg-https-offline-cache: stdout",
                          (rc, out) == (0, "12\n"),
                          f"rc={rc} out={out!r}")
                # IP-literal authority with IP SAN.
                exe1, err = h.build_self(
                    https_main,
                    env=dict(
                        https_env,
                        YEV_REGISTRY=
                        f"https://127.0.0.1:{port}",
                        YEV_CACHE=str(
                            https_proj / "cache-ip")))
                check("pkg-https-ip-literal: builds+links",
                      exe1 is not None, err.strip()[:300])
                # Untrusted CA: verification must fail.
                h.n += 1
                rc, _, err = run(
                    [h.tools["compiler"], https_main,
                     h.tmp / f"pkg{h.n}.s"],
                    env=dict(
                        https_env,
                        YEV_CACHE=str(
                            https_proj / "cache-untrusted"),
                        YEV_REGISTRY_CA_FILE=str(
                            https_proj / "other-ca.pem")))
                check("pkg-https-untrusted-ca: self rejects",
                      rc != 0 and "certificate" in err,
                      err.strip()[:300])
                rc, out, err = run(
                    [h.tools["checker"], https_main],
                    env=dict(
                        https_env,
                        YEV_CACHE=str(
                            https_proj / "cache-untrusted2"),
                        YEV_REGISTRY_CA_FILE=str(
                            https_proj / "other-ca.pem")))
                check("pkg-https-untrusted-ca: checker rejects",
                      rc != 0 and "certificate" in err,
                      (out + err).strip()[:300])
                # Missing CA file: clear diagnostic.
                h.n += 1
                rc, _, err = run(
                    [h.tools["compiler"], https_main,
                     h.tmp / f"pkg{h.n}.s"],
                    env=dict(
                        https_env,
                        YEV_CACHE=str(
                            https_proj / "cache-noca"),
                        YEV_REGISTRY_CA_FILE=str(
                            https_proj / "no-such-ca.pem")))
                check("pkg-https-missing-ca-file: diagnostic",
                      rc != 0
                      and "YEV_REGISTRY_CA_FILE" in err,
                      err.strip()[:300])
            finally:
                server.shutdown()

            # Wrong-hostname certificate must be rejected.
            server, port = serve_https(https_proj,
                                       https_registry,
                                       cert="badhost")
            try:
                h.n += 1
                rc, _, err = run(
                    [h.tools["compiler"], https_main,
                     h.tmp / f"pkg{h.n}.s"],
                    env={
                        "YEV_REGISTRY":
                            f"https://localhost:{port}",
                        "YEV_CACHE": str(
                            https_proj / "cache-badhost"),
                        "YEV_REGISTRY_CA_FILE":
                            str(https_proj / "ca.pem"),
                    })
                check("pkg-https-wrong-host: self rejects",
                      rc != 0 and "hostname" in err,
                      err.strip()[:300])
            finally:
                server.shutdown()

            # https -> http downgrade redirect refused;
            # relative redirect followed.
            server, port = serve_https(
                https_proj, https_registry,
                redirect_mode="downgrade")
            try:
                h.n += 1
                rc, _, err = run(
                    [h.tools["compiler"], https_main,
                     h.tmp / f"pkg{h.n}.s"],
                    env={
                        "YEV_REGISTRY":
                            f"https://localhost:{port}",
                        "YEV_CACHE": str(
                            https_proj / "cache-downgrade"),
                        "YEV_REGISTRY_CA_FILE":
                            str(https_proj / "ca.pem"),
                    })
                check("pkg-https-downgrade-redirect: refused",
                      rc != 0 and "downgrade" in err,
                      err.strip()[:300])
            finally:
                server.shutdown()
            server, port = serve_https(
                https_proj, https_registry,
                redirect_mode="relative")
            try:
                exe1, err = h.build_self(
                    https_main,
                    env={
                        "YEV_REGISTRY":
                            f"https://localhost:{port}/redir",
                        "YEV_CACHE": str(
                            https_proj / "cache-redir"),
                        "YEV_REGISTRY_CA_FILE":
                            str(https_proj / "ca.pem"),
                    })
                check("pkg-https-relative-redirect: builds",
                      exe1 is not None, err.strip()[:300])
                if exe1 is not None:
                    rc, out, err = run([exe1], timeout=15)
                    check("pkg-https-relative-redirect: stdout",
                          (rc, out) == (0, "12\n"),
                          f"rc={rc} out={out!r}")
            finally:
                server.shutdown()

            # Forged signature served over HTTPS: rejected
            # before caching.
            publish(https_registry, "foo", "1.1.0", {
                "src/lib.yev":
                    "fn foo_value() -> Int { return 12; }\n",
                "yev.toml": manifest("foo", "1.1.0",
                                     "src/lib.yev"),
            }, sign=True, forge=True)
            server, port = serve_https(https_proj,
                                       https_registry)
            try:
                h.n += 1
                rc, _, err = run(
                    [h.tools["compiler"], https_main,
                     h.tmp / f"pkg{h.n}.s"],
                    env={
                        "YEV_REGISTRY":
                            f"https://localhost:{port}",
                        "YEV_CACHE": str(
                            https_proj / "cache-forged"),
                        "YEV_REGISTRY_CA_FILE":
                            str(https_proj / "ca.pem"),
                    })
                check("pkg-https-forged-signature: refused",
                      rc != 0
                      and "signature verification FAILED"
                      in err,
                      err.strip()[:300])
            finally:
                server.shutdown()
            publish(https_registry, "foo", "1.1.0", {
                "src/lib.yev":
                    "fn foo_value() -> Int { return 12; }\n",
                "yev.toml": manifest("foo", "1.1.0",
                                     "src/lib.yev"),
            }, sign=True)

        # ---- AArch64 emission for the new builtins ----
        clang = shutil.which("clang")
        a64_src = h.src(
            "fn main() -> Int {"
            " println(os_random(8).len());"
            " println(tcp_connect_timeout("
            "&\"127.0.0.1\", 1, 10));"
            " return 0; }")
        asm = base / "builtins_a64.s"
        rc, _, err = run([h.tools["compiler"], "--aarch64",
                          a64_src, asm])
        check("aarch64-builtins: self emits", rc == 0,
              err.strip()[:300])
        if rc == 0 and clang:
            rc, _, err = run(
                [clang, "--target=aarch64-linux-gnu",
                 "-c", asm, "-o", base / "builtins_a64.o"])
            check("aarch64-builtins: clang assembles",
                  rc == 0, err.strip()[:300])
        elif rc == 0:
            print("aarch64-builtins: clang unavailable, "
                  "assembly check skipped (named limit)")

        # ---- fixed point ----
        if os.environ.get("SKIP_FIXED_POINT") == "1":
            print("fixed point skipped (SKIP_FIXED_POINT=1)")
        else:
            comp_src = ROOT / "selfhost/compiler.yev"
            asm_a = base / "gen1.s"
            rc, _, err = run([h.tools["compiler"], comp_src,
                              asm_a], timeout=900)
            check("fixed point: gen-1 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            gen2 = base / "compiler_gen2"
            if rc == 0 and asm_a.exists():
                rc, _, err = run(["cc", "-nostdlib", "-static",
                                  asm_a, "-o", gen2],
                                 timeout=180)
            else:
                rc, err = 1, "gen-1 output missing"
            check("fixed point: gen-2 links", rc == 0,
                  err.strip()[:300])
            asm_b = base / "gen2.s"
            if rc == 0 and gen2.exists():
                rc, _, err = run([gen2, comp_src, asm_b],
                                 timeout=900)
            else:
                rc, err = 1, "gen-2 compiler missing"
            check("fixed point: gen-2 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            a = asm_a.read_bytes() if asm_a.exists() else b""
            b = asm_b.read_bytes() if asm_b.exists() else b""
            check(f"fixed point: byte-identical ({len(a)} "
                  f"bytes)", a == b and len(a) > 0,
                  f"gen1 {len(a)} gen2 {len(b)}")
            print(f"FIXED_POINT_BYTES={len(a)}")
            if gen2.exists():
                # Gen-2 rejects a non-exhaustive match.
                bad = h.src(
                    "fn main() -> Int {"
                    " let o: Option<Int> = Option::None;"
                    " return match o { Some(v) => v }; }")
                rc, _, err = run([gen2, bad, base / "gen2bad.s"],
                                 timeout=120)
                check("gen-2 rejects non-exhaustive match",
                      rc != 0 and "non-exhaustive" in err,
                      err.strip()[:300])
                # Gen-2 fetches a signed package over HTTPS.
                if openssl and https_env:
                    server, port = serve_https(
                        https_proj, https_registry)
                    try:
                        exe, err = h.build_self(
                            https_main,
                            env={
                                "YEV_REGISTRY":
                                    f"https://localhost:{port}",
                                "YEV_CACHE": str(
                                    https_proj / "cache-gen2"),
                                "YEV_REGISTRY_CA_FILE": str(
                                    https_proj / "ca.pem"),
                            },
                            compiler=gen2)
                        check("gen-2 https signed fetch builds",
                              exe is not None,
                              err.strip()[:300])
                        if exe is not None:
                            rc, out, err = run([exe],
                                               timeout=15)
                            check("gen-2 https signed fetch "
                                  "runs",
                                  (rc, out) == (0, "12\n"),
                                  f"rc={rc} out={out!r}")
                    finally:
                        server.shutdown()
                asm = base / "gen2_a64.s"
                rc, _, err = run(
                    [gen2, "--aarch64",
                     ROOT / "examples/fibonacci.yev", asm],
                    timeout=180)
                check("gen-2 emits aarch64", rc == 0,
                      err.strip()[:300])
                if rc == 0 and clang:
                    rc, _, err = run(
                        [clang, "--target=aarch64-linux-gnu",
                         "-c", asm, "-o", base / "gen2_a64.o"])
                    check("gen-2 aarch64 assembles", rc == 0,
                          err.strip()[:300])

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN13 SELFHOST PASSED")


if __name__ == "__main__":
    main()
