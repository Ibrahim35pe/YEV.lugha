#!/usr/bin/env python3
"""HTTP registry + YEV Studio end-to-end proof.

Real flow, no mocks:
  1. start `yev-studio serve` (Studio UI + registry) with a token
  2. `yev-studio publish` a two-file library package over HTTP
     (wrong token refused, repeat publish refused as immutable)
  3. `YEV_REGISTRY=http://... yevc add` + `yevc build` an app that
     imports the package; run it and check the output
  4. stop the server: the verified cache still builds offline
  5. tamper with the published file on the server disk and clear the
     cache: the build must fail its SHA-256 integrity check
  6. Studio API: health, run, check (real diagnostic), format

Requires target/debug/yevc and studio/target/debug/yev-studio
(build with `cargo build` in both directories).
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")
STUDIO = os.path.join(ROOT, "studio", "target", "debug", "yev-studio")
TOKEN = "e2e-token"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(cmd, env=None, expect=0):
    full_env = dict(os.environ)
    full_env.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=full_env, timeout=60)
    assert (r.returncode == 0) == (expect == 0), (
        f"{cmd} exit {r.returncode} (expected {'0' if expect == 0 else 'non-zero'}):\n"
        f"{r.stdout}{r.stderr}"
    )
    return r


def http_json(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {TOKEN}"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode())


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def main():
    for binary in (YEVC, STUDIO):
        assert os.path.isfile(binary), f"missing {binary}; run cargo build first"

    with tempfile.TemporaryDirectory() as td:
        registry = os.path.join(td, "registry")
        cache = os.path.join(td, "cache")
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [STUDIO, "serve", "--port", str(port), "--registry", registry,
             "--token", TOKEN, "--yevc", YEVC],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            deadline = time.time() + 10
            while True:
                try:
                    status, health = http_json(base + "/api/health")
                    break
                except Exception:
                    assert time.time() < deadline, "studio server did not start"
                    time.sleep(0.1)
            assert status == 200 and health["ok"], health
            print("[ok] studio health:", health["yevc_version"])

            # A two-file library package (entry imports a helper).
            lib = os.path.join(td, "mathx")
            write(os.path.join(lib, "yev.toml"),
                  '[package]\nname = "mathx"\nversion = "1.2.0"\nentry = "src/lib.yev"\n')
            write(os.path.join(lib, "src", "helper.yev"),
                  "fn triple(n: Int) -> Int { return n * 3; }\n")
            write(os.path.join(lib, "src", "lib.yev"),
                  'import "helper.yev";\n'
                  "fn quad(n: Int) -> Int { return triple(n) + n; }\n")
            write(os.path.join(lib, ".env"), "SECRET=must-not-publish\n")

            r = run([STUDIO, "publish", lib, base, "--token", "wrong"], expect=1)
            assert "401" in r.stderr, r.stderr
            print("[ok] publish with wrong token refused (401)")

            r = run([STUDIO, "publish", lib, base, "--token", TOKEN])
            assert "published mathx 1.2.0" in r.stdout, r.stdout
            print("[ok]", r.stdout.strip())
            assert not os.path.exists(os.path.join(registry, "mathx", "1.2.0", ".env"))

            r = run([STUDIO, "publish", lib, base, "--token", TOKEN], expect=1)
            assert "409" in r.stderr, r.stderr
            print("[ok] republish refused (409, versions immutable)")

            # App that consumes the package over HTTP.
            app = os.path.join(td, "app")
            write(os.path.join(app, "yev.toml"),
                  '[package]\nname = "app"\nversion = "0.1.0"\nentry = "src/main.yev"\n')
            write(os.path.join(app, "src", "main.yev"),
                  'import "pkg:mathx";\n'
                  "fn main() -> Int { println(quad(10)); return 0; }\n")
            env = {"YEV_REGISTRY": base, "YEV_CACHE": cache}
            r = run([YEVC, "add", app, "mathx", "1.2.0"], env=env)
            assert "added dependency mathx 1.2.0" in r.stdout, r.stdout
            run([YEVC, "build", app], env=env)
            out = subprocess.run([os.path.join(app, "build", "app")],
                                 capture_output=True, text=True, timeout=10)
            assert out.stdout.strip() == "40", out
            lock = open(os.path.join(app, "yev.lock")).read()
            assert "mathx 1.2.0" in lock, lock
            print("[ok] yevc add + build over HTTP, program prints 40, lockfile written")

            # Studio API: run / check / format with the real compiler.
            _, data = http_json(base + "/api/run",
                                {"source": "fn main() -> Int { println(6 * 7); return 0; }"})
            assert data["ok"] and data["stdout"].strip() == "42", data
            _, data = http_json(base + "/api/check",
                                {"source": 'fn main() -> Int { let x: Int = "t"; return x; }'})
            assert not data["ok"] and "main.yev" in data["stderr"], data
            _, data = http_json(base + "/api/format",
                                {"source": "fn main() -> Int {println(1);return 0;}"})
            assert data["ok"] and "println(1);" in data["formatted"], data
            print("[ok] Studio API run/check/format via real yevc")
        finally:
            server.terminate()
            server.wait(timeout=10)

        # Server down: the SHA-256-verified cache still resolves.
        run([YEVC, "build", app], env=env)
        print("[ok] offline rebuild from verified cache")

        # Tamper with the published helper on the server disk, clear
        # the cache, restart: integrity check must reject the build.
        write(os.path.join(registry, "mathx", "1.2.0", "src", "helper.yev"),
              "fn triple(n: Int) -> Int { return 999; }\n")
        shutil.rmtree(cache)
        server = subprocess.Popen(
            [STUDIO, "serve", "--port", str(port), "--registry", registry,
             "--token", TOKEN, "--yevc", YEVC],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            deadline = time.time() + 10
            while True:
                try:
                    http_json(base + "/api/health")
                    break
                except Exception:
                    assert time.time() < deadline, "studio server did not restart"
                    time.sleep(0.1)
            r = run([YEVC, "build", app], env=env, expect=1)
            assert "SHA-256" in r.stderr, r.stderr
            print("[ok] tampered server file rejected by SHA-256 check")
        finally:
            server.terminate()
            server.wait(timeout=10)

    print("all HTTP registry / Studio end-to-end checks passed")


if __name__ == "__main__":
    sys.exit(main())
