#!/usr/bin/env python3
"""HTTPS registry end-to-end proof.

Real flow, no mocks:
  1. `yevc publish` a two-file library into a registry directory
  2. `yevc registry serve` it over TLS 1.3 (YEV std/https.yev)
  3. curl --cacert fetches the index/metadata; curl without the
     CA and a path-traversal request are refused
  4. `YEV_REGISTRY=https://... yevc add` + `yevc build` an app
     importing the package; run it and check the output
  5. wrong CA and wrong hostname (127.0.0.2 vs SAN 127.0.0.1)
     fetches fail certificate verification
  6. tampering with a published file makes the next serve fail
     its snapshot verification instead of serving bad bytes

Requires target/debug/yevc, openssl and curl.
"""
import os
import signal
import shutil
import socket
import subprocess
import sys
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
    def __init__(self, td, registry, port, max_requests=50):
        self.proc = subprocess.Popen(
            [YEVC, "registry", "serve", registry,
             "--port", str(port),
             "--cert", os.path.join(td, "chain.pem"),
             "--key", os.path.join(td, "leaf.key"),
             "--max-requests", str(max_requests)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True)
        self.port = port
        time.sleep(2.5)

    def stop(self):
        # Kill the whole group: yevc runs the YEV https helper
        # as a child, and an orphaned helper would hold the
        # stdout pipe open forever.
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


def main():
    assert os.path.isfile(YEVC), "run cargo build first"
    with tempfile.TemporaryDirectory() as td:
        make_certs(td)
        registry = os.path.join(td, "registry")
        cache = os.path.join(td, "cache")
        port = free_port()
        base = f"https://127.0.0.1:{port}"

        lib = os.path.join(td, "mathx")
        write(os.path.join(lib, "yev.toml"),
              '[package]\nname = "mathx"\nversion = "1.2.0"\n'
              'entry = "src/lib.yev"\n')
        write(os.path.join(lib, "src", "helper.yev"),
              "fn triple(n: Int) -> Int { return n * 3; }\n")
        write(os.path.join(lib, "src", "lib.yev"),
              'import "helper.yev";\n'
              "fn quad(n: Int) -> Int { return triple(n) + n; }\n")
        r = run([YEVC, "publish", lib, registry])
        check("yevc publish into registry dir", r.returncode == 0,
              r.stdout + r.stderr)

        app = os.path.join(td, "app")
        write(os.path.join(app, "yev.toml"),
              '[package]\nname = "app"\nversion = "0.1.0"\n'
              'entry = "src/main.yev"\n')
        write(os.path.join(app, "src", "main.yev"),
              'import "pkg:mathx";\n'
              "fn main() -> Int { println(quad(10)); return 0; }\n")

        server = RegistryServer(td, registry, port)
        try:
            r = run(["curl", "-sS", "--cacert",
                     os.path.join(td, "ca.pem"),
                     base + "/packages/mathx"], timeout=60)
            check("curl --cacert fetches versions index",
                  r.returncode == 0 and '"1.2.0"' in r.stdout,
                  r.stdout + r.stderr)
            r = run(["curl", "-sS", "--cacert",
                     os.path.join(td, "ca.pem"),
                     base + "/packages/mathx/1.2.0/yev-package.json"],
                    timeout=60)
            check("curl --cacert fetches metadata with hashes",
                  r.returncode == 0 and '"sha256"' in r.stdout
                  and '"entry-hash"' in r.stdout,
                  r.stdout + r.stderr)
            r = run(["curl", "-sS", base + "/packages/mathx"],
                    timeout=60)
            check("curl without CA is refused",
                  r.returncode != 0, r.stdout + r.stderr)
            r = run(["curl", "-sS", "--cacert",
                     os.path.join(td, "ca.pem"), "--path-as-is",
                     base + "/packages/../ca.key"], timeout=60)
            check("path traversal refused (404)",
                  "not found" in r.stdout, r.stdout + r.stderr)

            env = {"YEV_REGISTRY": base, "YEV_CACHE": cache,
                   "YEV_REGISTRY_CA_FILE": os.path.join(td, "ca.pem")}
            r = run([YEVC, "add", app, "mathx", "1.2.0"], env=env)
            check("yevc add over https", r.returncode == 0
                  and "added dependency mathx 1.2.0" in r.stdout,
                  r.stdout + r.stderr)
            r = run([YEVC, "build", app], env=env)
            out = subprocess.run(
                [os.path.join(app, "build", "app")],
                capture_output=True, text=True, timeout=30) \
                if r.returncode == 0 else None
            check("yevc build over https, program prints 40",
                  r.returncode == 0 and out is not None
                  and out.stdout.strip() == "40",
                  r.stdout + r.stderr
                  + (out.stdout + out.stderr if out else ""))

            # Wrong CA: fresh cache so the fetch really happens.
            shutil.rmtree(cache, ignore_errors=True)
            wrong_env = dict(env)
            wrong_env["YEV_REGISTRY_CA_FILE"] = os.path.join(
                td, "wrong-ca.pem")
            r = run([YEVC, "add", app, "mathx", "1.2.0"],
                    env=wrong_env)
            check("yevc add with wrong CA fails verification",
                  r.returncode != 0
                  and "certificate" in (r.stdout + r.stderr).lower(),
                  r.stdout + r.stderr)

            # Wrong hostname: SAN covers 127.0.0.1, not 127.0.0.2.
            shutil.rmtree(cache, ignore_errors=True)
            host_env = dict(env)
            host_env["YEV_REGISTRY"] = f"https://127.0.0.2:{port}"
            r = run([YEVC, "add", app, "mathx", "1.2.0"],
                    env=host_env)
            check("yevc add with wrong hostname fails verification",
                  r.returncode != 0
                  and "hostname" in (r.stdout + r.stderr).lower(),
                  r.stdout + r.stderr)
        finally:
            server_log = server.stop()
        print("     server log:", server_log.strip().splitlines()[-1]
              if server_log.strip() else "")

        # Tamper with the published file: the next serve must
        # fail snapshot verification, not serve bad bytes.
        write(os.path.join(registry, "mathx", "1.2.0", "src",
                           "helper.yev"),
              "fn triple(n: Int) -> Int { return 999; }\n")
        r = run([YEVC, "registry", "serve", registry,
                 "--port", str(free_port()),
                 "--cert", os.path.join(td, "chain.pem"),
                 "--key", os.path.join(td, "leaf.key"),
                 "--max-requests", "1"], timeout=120)
        check("tampered registry refused at serve time",
              r.returncode != 0, r.stdout + r.stderr)

    passed = sum(CHECKS)
    print(f"https registry checks: {passed}/{len(CHECKS)} passed")
    if passed == len(CHECKS):
        print("HTTPS REGISTRY E2E PASSED")
        return 0
    print("HTTPS REGISTRY E2E FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
