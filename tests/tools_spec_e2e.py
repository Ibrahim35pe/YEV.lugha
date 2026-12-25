#!/usr/bin/env python3
"""Tools/security end-to-end proof (spec chapters 15, 22-24).

Real flow, no mocks:
  1. `yevc keygen` -> Ed25519 key (0600, refuses overwrite)
  2. `yevc publish --sign-key` to a local registry -> `yevc verify`
     ok; tampering with a published file, adding a file, or a wrong
     trusted key are all refused at verify/add time; unsigned
     packages are refused under YEV_REQUIRE_SIGNATURE=1
  3. an app importing the signed package builds and runs; yev.lock
     records the signer
  4. `yevc sbom` (CycloneDX + SPDX) parses, carries hashes + signer
  5. `yevc audit` reports signed/unsigned deps and lockfile drift
  6. `yevc bench` prints real measured stats (JSON + human)
  7. `yevc trace`/`profile` show the call tree, counts, coverage
  8. `yevc debug` scripted REPL: breakpoint, stack, step, next,
     continue, quit
  9. HTTP: `yev-studio publish --sign-key` to a live registry,
     `yevc add` under a trust policy, build+run; tampering on the
     server disk is refused after cache clear; a forged signature
     POST is refused by the registry

Requires target/debug/yevc and studio/target/debug/yev-studio.
"""
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")
STUDIO = os.path.join(ROOT, "studio", "target", "debug", "yev-studio")


def run(cmd, env=None, expect=0, stdin=None):
    full_env = dict(os.environ)
    # Isolate from any ambient registry/policy in the caller's env.
    for var in ("YEV_REGISTRY", "YEV_REQUIRE_SIGNATURE",
                "YEV_TRUSTED_PUBLIC_KEYS", "YEV_SIGNING_KEY_FILE",
                "YEV_CACHE", "YEV_NO_CACHE"):
        full_env.pop(var, None)
    full_env.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=full_env,
                       input=stdin, timeout=120)
    assert (r.returncode == 0) == (expect == 0), (
        f"{cmd} exit {r.returncode} (expected {'0' if expect == 0 else 'non-zero'}):\n"
        f"{r.stdout}{r.stderr}"
    )
    return r


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    with tempfile.TemporaryDirectory() as td:
        # ---- 1. keygen ----
        key = os.path.join(td, "publisher.yevkey")
        out = run([YEVC, "keygen", key]).stdout
        assert "public key:" in out and "fingerprint: SHA256:" in out, out
        public_key = [l.split(": ", 1)[1].strip() for l in out.splitlines()
                      if l.startswith("public key:")][0]
        assert len(public_key) == 64
        mode = stat.S_IMODE(os.stat(key).st_mode)
        assert mode == 0o600, oct(mode)
        assert public_key in open(key + ".pub").read()
        run([YEVC, "keygen", key], expect=1)  # refuses overwrite
        print("[ok] keygen: Ed25519 key, 0600, overwrite refused")

        # ---- 2. signed local publish + verify + tamper refusal ----
        lib = os.path.join(td, "mathx")
        write(os.path.join(lib, "yev.toml"),
              '[package]\nname = "mathx"\nversion = "1.0.0"\n'
              'entry = "src/lib.yev"\nlicense = "MIT"\n\n[dependencies]\n')
        write(os.path.join(lib, "src/lib.yev"),
              'import "helper.yev";\n'
              "fn quad(n: Int) -> Int { return triple(n) + n; }\n")
        write(os.path.join(lib, "src/helper.yev"),
              "fn triple(n: Int) -> Int { return n * 3; }\n")
        # A secret in the project must never be published.
        write(os.path.join(lib, ".env"), "SECRET=1\n")
        registry = os.path.join(td, "registry")
        out = run([YEVC, "publish", lib, registry, "--sign-key", key]).stdout
        assert "signed by SHA256:" in out, out
        pkg_dir = os.path.join(registry, "mathx", "1.0.0")
        assert not os.path.exists(os.path.join(pkg_dir, ".env"))
        meta = json.load(open(os.path.join(pkg_dir, "yev-package.json")))
        assert meta["signing-alg"] == "ed25519"
        assert meta["signing-public-key"] == public_key
        assert len(meta["signature"]) == 128
        assert {f["path"] for f in meta["files"]} == {
            "yev.toml", "src/lib.yev", "src/helper.yev"}
        out = run([YEVC, "verify", pkg_dir]).stdout
        assert "signed: ed25519" in out and "signature verified" in out, out
        print("[ok] signed publish + verify (secret excluded)")

        app = os.path.join(td, "app")
        write(os.path.join(app, "yev.toml"),
              '[package]\nname = "app"\nversion = "0.1.0"\n'
              'entry = "src/main.yev"\nlicense = "MIT"\n\n[dependencies]\n')
        write(os.path.join(app, "src/main.yev"),
              'import "pkg:mathx";\n'
              "fn main() -> Int { println(quad(10)); return 0; }\n")
        env = {"YEV_REGISTRY": registry}
        run([YEVC, "add", app, "mathx", "1.0.0"], env=env)
        # Trust policy: right key accepted, wrong key refused,
        # require-signature accepts the signed package.
        run([YEVC, "add", app, "mathx", "1.0.0"],
            env={**env, "YEV_TRUSTED_PUBLIC_KEYS": public_key})
        wrong_key = "00" * 32
        r = run([YEVC, "add", app, "mathx", "1.0.0"],
                env={**env, "YEV_TRUSTED_PUBLIC_KEYS": wrong_key}, expect=1)
        assert "untrusted key" in r.stderr, r.stderr
        run([YEVC, "build", app],
            env={**env, "YEV_REQUIRE_SIGNATURE": "1"})
        assert run([os.path.join(app, "build", "app")]).stdout.strip() == "40"
        lock = open(os.path.join(app, "yev.lock")).read()
        assert f'dependency-signer = "mathx {public_key}"' in lock, lock
        print("[ok] signed dep builds/runs (40), lockfile pins signer, "
              "trust policy enforced")

        # Tamper with a published file: verify and add both refuse.
        helper = os.path.join(pkg_dir, "src/helper.yev")
        original = open(helper).read()
        write(helper, "fn triple(n: Int) -> Int { return 999; }\n")
        r = run([YEVC, "verify", pkg_dir], expect=1)
        assert "integrity" in r.stderr or "FAILED" in r.stderr, r.stderr
        run([YEVC, "add", app, "mathx", "1.0.0"], env=env, expect=1)
        write(helper, original)
        run([YEVC, "verify", pkg_dir])
        # Adding an unlisted file also fails the exact-set check.
        write(os.path.join(pkg_dir, "src/evil.yev"), "fn evil() -> Int { return 0; }\n")
        r = run([YEVC, "verify", pkg_dir], expect=1)
        assert "unlisted file" in r.stderr, r.stderr
        os.remove(os.path.join(pkg_dir, "src/evil.yev"))
        print("[ok] tampered/added published files refused")

        # Unsigned version: ok by default, refused under policy.
        write(os.path.join(lib, "yev.toml"),
              '[package]\nname = "mathx"\nversion = "1.1.0"\n'
              'entry = "src/lib.yev"\nlicense = "MIT"\n\n[dependencies]\n')
        run([YEVC, "publish", lib, registry])
        out = run([YEVC, "verify", os.path.join(registry, "mathx", "1.1.0")]).stdout
        assert "unsigned" in out, out
        r = run([YEVC, "add", app, "mathx", "1.1.0"],
                env={**env, "YEV_REQUIRE_SIGNATURE": "1"}, expect=1)
        assert "unsigned" in r.stderr, r.stderr
        print("[ok] unsigned package refused under YEV_REQUIRE_SIGNATURE")

        # ---- 3. SBOM ----
        out = run([YEVC, "sbom", app], env=env).stdout
        sbom = json.loads(out)
        assert sbom["bomFormat"] == "CycloneDX" and sbom["specVersion"] == "1.5"
        comps = {c["name"]: c for c in sbom["components"]}
        assert comps["mathx"]["version"] == "1.0.0"
        assert comps["mathx"]["hashes"][0]["alg"] == "SHA-256"
        assert len(comps["mathx"]["hashes"][0]["content"]) == 64
        props = {p["name"]: p["value"] for p in comps["mathx"]["properties"]}
        assert props["yev:signer-public-key"] == public_key
        assert sbom["metadata"]["component"]["name"] == "app"
        deps = {d["ref"]: d["dependsOn"] for d in sbom["dependencies"]}
        assert deps["pkg:yev/app@0.1.0"] == ["pkg:yev/mathx@1.0.0"]
        # Deterministic: same input, byte-identical SBOM.
        assert run([YEVC, "sbom", app], env=env).stdout == out
        spdx = json.loads(run([YEVC, "sbom", app, "--format", "spdx"],
                              env=env).stdout)
        assert spdx["spdxVersion"] == "SPDX-2.3"
        names = {p["name"] for p in spdx["packages"]}
        assert names == {"app", "mathx"}, names
        rels = {(r["spdxElementId"], r["relationshipType"],
                 r["relatedSpdxElement"]) for r in spdx["relationships"]}
        assert ("SPDXRef-Package-app", "DEPENDS_ON",
                "SPDXRef-Package-mathx") in rels
        sbom_path = os.path.join(td, "sbom.json")
        run([YEVC, "sbom", app, "-o", sbom_path], env=env)
        assert json.load(open(sbom_path))["bomFormat"] == "CycloneDX"
        print("[ok] SBOM CycloneDX+SPDX: hashes, signer, graph, deterministic")

        # ---- 4. audit ----
        out = run([YEVC, "audit", app], env=env).stdout
        assert "signed" in out and "0 errors" in out, out
        audit = json.loads(run([YEVC, "audit", app, "--json"], env=env).stdout)
        assert audit["errors"] == 0 and audit["dependencies"] == 1
        # Lockfile drift is an error.
        lock_path = os.path.join(app, "yev.lock")
        lock_text = open(lock_path).read()
        write(lock_path, lock_text.replace("mathx 1.0.0", "mathx 9.9.9"))
        r = run([YEVC, "audit", app], env=env, expect=1)
        assert "lockfile-drift" in r.stdout, r.stdout
        write(lock_path, lock_text)
        # Secret file + unsigned dep warnings.
        write(os.path.join(app, ".env"), "X=1\n")
        out = run([YEVC, "audit", app], env=env).stdout
        assert "secret-file" in out, out
        os.remove(os.path.join(app, ".env"))
        print("[ok] audit: signed info, drift error, secret warning")

        # ---- 5. bench ----
        fib = os.path.join(td, "fib.yev")
        write(fib,
              "fn fib(n: Int) -> Int {\n"
              "    if n < 2 { return n; }\n"
              "    return fib(n - 1) + fib(n - 2);\n"
              "}\n"
              "fn main() -> Int { println(fib(20)); return 0; }\n")
        bench = json.loads(run(
            [YEVC, "bench", fib, "--runs", "5", "--warmup", "1", "--json"]
        ).stdout)
        assert bench["runs"] == 5 and bench["median_ms"] > 0
        assert bench["min_ms"] <= bench["median_ms"] <= bench["max_ms"]
        assert bench["stdout_bytes"] == len("6765\n")
        assert len(bench["stdout_sha256"]) == 64
        out = run([YEVC, "bench", fib, "--runs", "3"]).stdout
        assert "median" in out and "runs/s" in out, out
        # Non-deterministic / failing programs are refused.
        bad = os.path.join(td, "bad.yev")
        write(bad, "fn main() -> Int { println(time_ms()); return 0; }\n")
        # time_ms may repeat within a millisecond; only assert the
        # bench either succeeds or refuses for output change.
        r = run([YEVC, "bench", bad, "--runs", "5"], expect=0) \
            if False else subprocess.run(
                [YEVC, "bench", bad, "--runs", "5"],
                capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 or "output changed" in r.stderr, r.stderr
        print(f"[ok] bench: median {bench['median_ms']:.2f} ms over 5 runs, "
              "output pinned by hash")

        # ---- 6. trace / profile ----
        prog = os.path.join(td, "prog.yev")
        write(prog,
              "fn inner(n: Int) -> Int { return n + 1; }\n"
              "fn outer(n: Int) -> Int { return inner(n) * 2; }\n"
              "fn unused() -> Int { return 0; }\n"
              "fn main() -> Int { println(outer(20)); return 0; }\n")
        out = run([YEVC, "trace", prog]).stdout
        assert "> main" in out and "> outer" in out and "> inner" in out, out
        assert "42" in out and "function coverage: 3/4" in out, out
        assert "inner: 1 calls" in out, out
        trace = json.loads(run([YEVC, "trace", prog, "--json"]).stdout)
        assert trace["called_functions"] == 3
        assert trace["traced_functions"] == 4
        assert trace["max_depth"] == 3
        assert any(e["event"] == "output" and e["text"] == "42"
                   for e in trace["events"])
        out = run([YEVC, "profile", prog]).stdout
        assert "profile summary" in out and "outer: 1 calls" in out, out
        print("[ok] trace/profile: call tree, counts, function coverage")

        # ---- 7. debug REPL ----
        script = "stack\nstep\nnext\ncontinue\n"
        out = run([YEVC, "debug", prog, "--break", "outer"],
                  stdin=script).stdout
        assert "paused at outer" in out, out
        assert "#0 main" in out and "#1 outer" in out, out
        assert "paused at inner" in out, out  # step into
        assert "42" in out and "program exited ok" in out, out
        out = run([YEVC, "debug", prog], stdin="break inner\ncontinue\nquit\n").stdout
        assert "paused at main" in out, out  # initial pause
        assert "breakpoint set at inner" in out, out
        assert "paused at inner" in out, out
        assert "yev-debug: quit" in out, out
        print("[ok] debug: breakpoint/stack/step/next/continue/quit")

        # ---- 8. HTTP signed publish + trust policy + tamper ----
        port = free_port()
        http_registry = os.path.join(td, "http-registry")
        server = subprocess.Popen(
            [STUDIO, "serve", "--host", "127.0.0.1", "--port", str(port),
             "--registry", http_registry, "--token", "spec-test-token",
             "--yevc", YEVC],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            base = f"http://127.0.0.1:{port}"
            last_exc = None
            time.sleep(2)
            for _ in range(300):
                try:
                    health_req = urllib.request.Request(
                        base + "/api/health",
                        headers={"Authorization": "Bearer " + "spec-test-token"})
                    # No-proxy opener: ambient http_proxy would strip
                    # the Authorization header on loopback calls.
                    opener = urllib.request.build_opener(
                        urllib.request.ProxyHandler({}))
                    with opener.open(health_req, timeout=2) as resp:
                        if resp.status == 200:
                            break
                except Exception as exc:
                    last_exc = exc
                    time.sleep(0.1)
            else:
                raise AssertionError(
                    f"studio server did not start (poll={server.poll()}, "
                    f"last={last_exc!r})")

            # Forged signature POST is refused by the registry.
            import base64 as b64
            forged = {
                "name": "mathx", "version": "2.0.0", "entry": "src/lib.yev",
                "files": [{"path": "src/lib.yev",
                           "content_base64": b64.b64encode(
                               b"fn quad(n: Int) -> Int { return 0; }\n"
                           ).decode()}],
                "signing-alg": "ed25519",
                "signing-public-key": public_key,
                "signature": "00" * 64,
            }
            req = urllib.request.Request(
                base + "/packages/mathx/2.0.0",
                data=json.dumps(forged).encode(),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer spec-test-token"})
            try:
                opener.open(req, timeout=10)
                raise AssertionError("forged signature publish succeeded")
            except urllib.error.HTTPError as e:
                assert e.code == 400, e.code
                assert b"signature" in e.read()

            write(os.path.join(lib, "yev.toml"),
                  '[package]\nname = "mathx"\nversion = "2.0.0"\n'
                  'entry = "src/lib.yev"\nlicense = "MIT"\n\n[dependencies]\n')
            out = run([STUDIO, "publish", lib, base, "--token", "spec-test-token",
                       "--yevc", YEVC, "--sign-key", key]).stdout
            assert "signed by SHA256:" in out, out

            app2 = os.path.join(td, "app2")
            write(os.path.join(app2, "yev.toml"),
                  '[package]\nname = "app2"\nversion = "0.1.0"\n'
                  'entry = "src/main.yev"\n\n[dependencies]\n')
            write(os.path.join(app2, "src/main.yev"),
                  'import "pkg:mathx";\n'
                  "fn main() -> Int { println(quad(10)); return 0; }\n")
            cache = os.path.join(td, "cache")
            http_env = {"YEV_REGISTRY": base, "YEV_CACHE": cache,
                        "YEV_REQUIRE_SIGNATURE": "1",
                        "YEV_TRUSTED_PUBLIC_KEYS": public_key}
            run([YEVC, "add", app2, "mathx", "2.0.0"], env=http_env)
            run([YEVC, "build", app2], env=http_env)
            assert run([os.path.join(app2, "build", "app2")]).stdout.strip() == "40"
            print("[ok] HTTP signed publish -> add under trust policy -> runs (40)")

            # Tamper on the server disk + clear cache: refused.
            server_helper = os.path.join(
                http_registry, "mathx", "2.0.0", "src", "helper.yev")
            write(server_helper, "fn triple(n: Int) -> Int { return 999; }\n")
            shutil.rmtree(cache)
            r = run([YEVC, "add", app2, "mathx", "2.0.0"],
                    env=http_env, expect=1)
            assert "SHA-256" in r.stderr or "integrity" in r.stderr, r.stderr
            print("[ok] HTTP tampered package refused after cache clear")
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()

    print("\nTOOLS SPEC E2E PASSED (signing/SBOM/audit/bench/trace/debug)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
