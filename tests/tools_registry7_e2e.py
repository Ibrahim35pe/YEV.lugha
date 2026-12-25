#!/usr/bin/env python3
"""Public registry end-to-end proof (wave 7).

Real flow, no mocks, real TLS sockets (YEV std/https.yev):
  1. operator creates owner tokens (hashes only on disk)
  2. publisher `yevc publish <project> https://...` with
     YEV_REGISTRY_TOKEN + signing key; wrong token, non-owner,
     unsigned and tampered uploads are refused
  3. outside developer: fresh project, `yevc add` + `yevc build`
     over https with YEV_REQUIRE_SIGNATURE=1, program runs
  4. yank over https: index excludes it, fresh installs are
     refused, YEV_ALLOW_YANKED=1 reproduces it, unyank restores
  5. wrong-CA publish fails certificate verification, plain
     http publish is refused client-side, revoked token fails
  6. audit log verifies (hash chain), contains no token, and
     tampering with a copy is detected

Requires target/debug/yevc, openssl and curl.
"""
import os
import signal
import socket
import subprocess
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(cmd, env=None, timeout=180):
    full_env = dict(os.environ)
    full_env.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          env=full_env, timeout=timeout)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def openssl(*args, cwd):
    proc = subprocess.run(["openssl", *args], cwd=cwd,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr


def make_certs(td):
    ec = ["ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    for name in ("ca", "wrong-ca"):
        openssl("req", "-x509", "-newkey", *ec, "-keyout",
                f"{name}.key", "-out", f"{name}.pem", "-days", "2",
                "-nodes", "-subj", f"/CN=YEV {name}",
                "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                cwd=td)
    openssl("req", "-newkey", *ec, "-keyout", "leaf.key", "-out",
            "leaf.csr", "-nodes", "-subj", "/CN=localhost", cwd=td)
    write(os.path.join(td, "leaf.ext"),
          "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
          "basicConstraints=critical,CA:FALSE\n"
          "keyUsage=critical,digitalSignature\n"
          "extendedKeyUsage=serverAuth\n")
    openssl("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-CAcreateserial", "-out",
            "leaf.pem", "-days", "2", "-extfile", "leaf.ext",
            cwd=td)
    with open(os.path.join(td, "chain.pem"), "w") as out:
        out.write(open(os.path.join(td, "leaf.pem")).read())
        out.write(open(os.path.join(td, "ca.pem")).read())


class RegistryServer:
    def __init__(self, td, registry, port):
        self.proc = subprocess.Popen(
            [YEVC, "registry", "serve", registry,
             "--port", str(port),
             "--cert", os.path.join(td, "chain.pem"),
             "--key", os.path.join(td, "leaf.key"),
             "--max-requests", "300"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True)
        self.port = port
        time.sleep(2.5)

    def stop(self):
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            out, _ = self.proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            out, _ = self.proc.communicate(timeout=10)
        return out


def token_add(registry, owner):
    r = run([YEVC, "registry", "token", "add", registry,
             "--owner", owner])
    assert r.returncode == 0, r.stdout + r.stderr
    for line in r.stdout.splitlines():
        if line.startswith("yev_"):
            return line.strip()
    raise AssertionError("no token in output: " + r.stdout)


def make_lib(td, version):
    lib = os.path.join(td, f"mathx-{version}")
    write(os.path.join(lib, "yev.toml"),
          '[package]\nname = "mathx"\nversion = "%s"\n'
          'entry = "src/lib.yev"\n' % version)
    write(os.path.join(lib, "src", "helper.yev"),
          "fn triple(n: Int) -> Int { return n * 3; }\n")
    write(os.path.join(lib, "src", "lib.yev"),
          'import "helper.yev";\n'
          "fn quad(n: Int) -> Int { return triple(n) + n; }\n")
    return lib


def make_app(td, name):
    app = os.path.join(td, name)
    write(os.path.join(app, "yev.toml"),
          '[package]\nname = "%s"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n' % name)
    write(os.path.join(app, "src", "main.yev"),
          'import "pkg:mathx";\n'
          "fn main() -> Int { println(quad(10)); return 0; }\n")
    return app


def main():
    assert os.path.isfile(YEVC), "run cargo build first"
    with tempfile.TemporaryDirectory() as td:
        make_certs(td)
        registry = os.path.join(td, "registry")
        os.makedirs(registry)
        port = free_port()
        base = f"https://127.0.0.1:{port}"
        ca = os.path.join(td, "ca.pem")

        alice_token = token_add(registry, "alice")
        bob_token = token_add(registry, "bob")
        r = run([YEVC, "registry", "token", "list", registry])
        check("token list shows owners, never token text",
              r.returncode == 0 and "alice" in r.stdout
              and alice_token not in r.stdout
              and bob_token not in r.stdout, r.stdout + r.stderr)
        stored = open(os.path.join(
            registry, ".registry", "tokens.json")).read()
        check("only token hashes stored on disk",
              alice_token not in stored and bob_token not in stored)

        key = os.path.join(td, "alice.yevkey")
        r = run([YEVC, "keygen", key])
        check("yevc keygen", r.returncode == 0, r.stdout + r.stderr)

        lib120 = make_lib(td, "1.2.0")
        lib130 = make_lib(td, "1.3.0")
        server = RegistryServer(td, registry, port)
        try:
            env = {"YEV_REGISTRY_TOKEN": alice_token,
                   "YEV_REGISTRY_CA_FILE": ca,
                   "YEV_CACHE": os.path.join(td, "cache-pub")}
            r = run([YEVC, "publish", lib120, base,
                     "--sign-key", key], env=env)
            check("publish over TLS (token + signature)",
                  r.returncode == 0 and "published" in r.stdout,
                  r.stdout + r.stderr)

            r = run(["curl", "-sS", "--cacert", ca,
                     base + "/packages/mathx"], timeout=60)
            check("curl index lists 1.2.0, no yanked",
                  r.returncode == 0 and '"1.2.0"' in r.stdout
                  and '"yanked":[]' in r.stdout,
                  r.stdout + r.stderr)
            r = run(["curl", "-sS", "--cacert", ca,
                     base + "/packages/mathx/owners"], timeout=60)
            check("owners endpoint shows alice + signer",
                  r.returncode == 0 and "alice" in r.stdout
                  and "SHA256:" in r.stdout, r.stdout + r.stderr)

            # Negative publishes.
            bad_env = dict(env, YEV_REGISTRY_TOKEN="yev_wrong")
            r = run([YEVC, "publish", lib130, base,
                     "--sign-key", key], env=bad_env)
            check("wrong token publish refused (401)",
                  r.returncode != 0 and "401" in r.stderr,
                  r.stdout + r.stderr)
            bob_env = dict(env, YEV_REGISTRY_TOKEN=bob_token)
            r = run([YEVC, "publish", lib130, base,
                     "--sign-key", key], env=bob_env)
            check("non-owner publish refused (403)",
                  r.returncode != 0 and "403" in r.stderr
                  and "owned by alice" in r.stderr,
                  r.stdout + r.stderr)
            r = run([YEVC, "publish", lib130, base], env=env)
            check("unsigned https publish refused client-side",
                  r.returncode != 0
                  and "signing key" in r.stderr,
                  r.stdout + r.stderr)

            # Unsigned + tampered tarballs straight over TLS.
            unsigned_tar = os.path.join(td, "unsigned.tar")
            r = run([YEVC, "package", lib130, "-o", unsigned_tar])
            assert r.returncode == 0, r.stdout + r.stderr
            r = run(["curl", "-sS", "--cacert", ca, "-X", "PUT",
                     "-H", f"Authorization: Bearer {alice_token}",
                     "--data-binary", "@" + unsigned_tar,
                     base + "/packages/mathx/1.3.0"], timeout=60)
            check("unsigned tarball refused by server (400)",
                  "unsigned" in r.stdout, r.stdout + r.stderr)

            signed_tar = os.path.join(td, "signed.tar")
            r = run([YEVC, "package", lib130, "-o", signed_tar,
                     "--sign-key", key])
            assert r.returncode == 0, r.stdout + r.stderr
            data = bytearray(open(signed_tar, "rb").read())
            at = data.find(b"return n * 3")
            assert at > 0
            data[at:at + 12] = b"return n * 9"
            tampered_tar = os.path.join(td, "tampered.tar")
            open(tampered_tar, "wb").write(data)
            r = run(["curl", "-sS", "--cacert", ca, "-X", "PUT",
                     "-H", f"Authorization: Bearer {alice_token}",
                     "--data-binary", "@" + tampered_tar,
                     base + "/packages/mathx/1.3.0"], timeout=60)
            check("tampered tarball refused (422 integrity)",
                  "integrity" in r.stdout, r.stdout + r.stderr)
            r = run(["curl", "-sS", "--cacert", ca, "-X", "PUT",
                     "--data-binary", "@" + signed_tar,
                     base + "/packages/mathx/1.3.0"], timeout=60)
            check("publish without token refused (401)",
                  "authentication required" in r.stdout,
                  r.stdout + r.stderr)

            # Outside developer: fresh project over https.
            app = make_app(td, "app")
            consumer_env = {
                "YEV_REGISTRY": base,
                "YEV_CACHE": os.path.join(td, "cache-app"),
                "YEV_REGISTRY_CA_FILE": ca,
                "YEV_REQUIRE_SIGNATURE": "1",
            }
            r = run([YEVC, "add", app, "mathx", "1.2.0"],
                    env=consumer_env)
            check("fresh project add over https "
                  "(signature required)",
                  r.returncode == 0
                  and "added dependency mathx 1.2.0" in r.stdout,
                  r.stdout + r.stderr)
            r = run([YEVC, "build", app], env=consumer_env)
            out = subprocess.run(
                [os.path.join(app, "build", "app")],
                capture_output=True, text=True, timeout=30) \
                if r.returncode == 0 else None
            check("build + run prints 40",
                  r.returncode == 0 and out is not None
                  and out.stdout.strip() == "40",
                  r.stdout + r.stderr
                  + (out.stdout + out.stderr if out else ""))

            # Publish 1.3.0 (no restart: dynamic registry),
            # then yank it.
            r = run([YEVC, "publish", lib130, base,
                     "--sign-key", key], env=env)
            check("second publish without server restart",
                  r.returncode == 0, r.stdout + r.stderr)
            r = run([YEVC, "publish", lib130, base,
                     "--sign-key", key], env=env)
            check("duplicate version refused (409 immutable)",
                  r.returncode != 0 and "409" in r.stderr,
                  r.stdout + r.stderr)
            r = run([YEVC, "yank", "mathx", "1.3.0", base],
                    env=bob_env)
            check("non-owner yank refused (403)",
                  r.returncode != 0 and "403" in r.stderr,
                  r.stdout + r.stderr)
            r = run([YEVC, "yank", "mathx", "1.3.0", base],
                    env=env)
            check("owner yank over https", r.returncode == 0
                  and "yanked" in r.stdout, r.stdout + r.stderr)
            r = run(["curl", "-sS", "--cacert", ca,
                     base + "/packages/mathx"], timeout=60)
            check("index excludes yanked, lists it separately",
                  '"versions":["1.2.0"]' in r.stdout
                  and '"yanked":["1.3.0"]' in r.stdout,
                  r.stdout + r.stderr)

            app2 = make_app(td, "app2")
            env2 = dict(consumer_env,
                        YEV_CACHE=os.path.join(td, "cache-app2"))
            r = run([YEVC, "add", app2, "mathx", "1.3.0"],
                    env=env2)
            check("fresh install of yanked version refused",
                  r.returncode != 0 and "yanked" in
                  (r.stdout + r.stderr), r.stdout + r.stderr)
            env2_allow = dict(env2, YEV_ALLOW_YANKED="1")
            r = run([YEVC, "add", app2, "mathx", "1.3.0"],
                    env=env2_allow)
            check("YEV_ALLOW_YANKED=1 reproduces yanked version",
                  r.returncode == 0, r.stdout + r.stderr)

            r = run([YEVC, "unyank", "mathx", "1.3.0", base],
                    env=env)
            check("unyank over https", r.returncode == 0,
                  r.stdout + r.stderr)
            app3 = make_app(td, "app3")
            env3 = dict(consumer_env,
                        YEV_CACHE=os.path.join(td, "cache-app3"))
            r = run([YEVC, "add", app3, "mathx", "1.3.0"],
                    env=env3)
            check("install after unyank works",
                  r.returncode == 0, r.stdout + r.stderr)

            # Wrong CA + plain http + revoked token.
            wrong_ca_env = dict(
                env, YEV_REGISTRY_CA_FILE=os.path.join(
                    td, "wrong-ca.pem"))
            lib140 = make_lib(td, "1.4.0")
            r = run([YEVC, "publish", lib140, base,
                     "--sign-key", key], env=wrong_ca_env)
            check("publish with wrong CA fails verification",
                  r.returncode != 0
                  and "certificate" in (r.stdout + r.stderr).lower(),
                  r.stdout + r.stderr)
            r = run([YEVC, "publish", lib140,
                     f"http://127.0.0.1:{port}",
                     "--sign-key", key], env=env)
            check("plain http publish refused client-side",
                  r.returncode != 0 and "plain http" in r.stderr,
                  r.stdout + r.stderr)
            r = run([YEVC, "registry", "token", "revoke",
                     registry, "--owner", "bob"])
            check("token revoke", r.returncode == 0
                  and "revoked 1" in r.stdout, r.stdout + r.stderr)
            r = run([YEVC, "yank", "mathx", "1.2.0", base],
                    env=bob_env)
            check("revoked token refused (401)",
                  r.returncode != 0 and "401" in r.stderr,
                  r.stdout + r.stderr)
        finally:
            server_log = server.stop()
        print("     server log:",
              server_log.strip().splitlines()[-1]
              if server_log.strip() else "")

        # Audit log: verifies, records the mutations, holds no
        # token; tampering with a copy is detected.
        r = run([YEVC, "registry", "audit", registry])
        check("audit log verifies (hash chain)",
              r.returncode == 0 and "hash chain verified" in r.stdout
              and "publish mathx 1.2.0" in r.stdout
              and "yank mathx 1.3.0" in r.stdout,
              r.stdout + r.stderr)
        log = open(os.path.join(
            registry, ".registry", "audit.log")).read()
        check("audit log contains no token material",
              alice_token not in log and bob_token not in log)
        import shutil
        copy = os.path.join(td, "registry-copy")
        shutil.copytree(registry, copy)
        log_path = os.path.join(copy, ".registry", "audit.log")
        text = open(log_path).read().replace(
            '"owner":"alice"', '"owner":"mallory"', 1)
        open(log_path, "w").write(text)
        r = run([YEVC, "registry", "audit", copy])
        check("tampered audit log detected",
              r.returncode != 0, r.stdout + r.stderr)

        # Local yank still works on the directory.
        r = run([YEVC, "yank", "mathx", "1.2.0", registry])
        check("local yank", r.returncode == 0
              and "yanked mathx 1.2.0" in r.stdout,
              r.stdout + r.stderr)
        r = run([YEVC, "unyank", "mathx", "1.2.0", registry])
        check("local unyank", r.returncode == 0,
              r.stdout + r.stderr)

    passed = sum(CHECKS)
    print(f"registry7 checks: {passed}/{len(CHECKS)} passed")
    if passed == len(CHECKS):
        print("REGISTRY7 E2E PASSED")
        return 0
    print("REGISTRY7 E2E FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
