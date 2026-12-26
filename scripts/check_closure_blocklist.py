#!/usr/bin/env python3
"""Registry blocklist re-addition checks (closure batch 7).

The stage-3 operator blocklist (.registry/blocked.json) was
lost in the stage-7 merge; this proves the re-added feature
end to end as an outside operator/developer, over real TLS
(openssl CA + curl + yevc CLI) plus the local-directory paths:

publish -> block -> publish/search/index/metadata/files/SBOM
refused, consumer `yevc add` refused (https and local),
advisories still visible, download counter untouched, corrupt
blocklist fails closed -> unblock -> everything restored and
the consumer builds and runs. Stage-7 features (search,
download counts, owners, channels, advisories, SBOM, audit
head, rate limit) are spot-checked on the same registry.
Prints a check count, exits nonzero on any failure.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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
            "-subj", "/CN=YEV blocklist ca",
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
        self.proc = subprocess.Popen(
            [str(YEVC), "registry", "serve", str(registry),
             "--port", str(port),
             "--cert", str(Path(td, "chain.pem")),
             "--key", str(Path(td, "leaf.key")),
             "--max-requests", "400"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True, env=full)
        time.sleep(2.5)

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


def make_lib(td, name, version):
    lib = Path(td, f"{name}-{version}")
    (lib / "src").mkdir(parents=True, exist_ok=True)
    (lib / "yev.toml").write_text(
        '[package]\nname = "%s"\nversion = "%s"\n'
        'description = "blocklist trial math"\nlicense = "MIT"\n'
        'entry = "src/lib.yev"\n' % (name, version))
    (lib / "src" / "lib.yev").write_text(
        "fn quad(n: Int) -> Int { return n * 4; }\n")
    return lib


def make_app(td, name):
    app = Path(td, name)
    (app / "src").mkdir(parents=True, exist_ok=True)
    (app / "yev.toml").write_text(
        '[package]\nname = "%s"\nversion = "0.1.0"\n'
        'entry = "src/main.yev"\n' % name)
    (app / "src" / "main.yev").write_text(
        'import "pkg:mathx";\n'
        "fn main() -> Int { println(quad(10)); return 0; }\n")
    return app


def curl(ca, url, method=None, data=None, token=None):
    cmd = ["curl", "-sS", "-w", "\n%{http_code}",
           "--cacert", str(ca)]
    if method:
        cmd += ["-X", method]
    if data is not None:
        cmd += ["-H", "Content-Type: application/json",
                "--data", data]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    cmd.append(url)
    r = run(cmd, timeout=60)
    body, _, code = r.stdout.rpartition("\n")
    return int(code or 0), body


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}; run cargo build first")
        return 1
    with tempfile.TemporaryDirectory(prefix="yev-blocklist-", dir=_check_tmp_parent()) as td:
        td = Path(td)
        make_certs(td)
        registry = td / "registry"
        registry.mkdir()
        ca = td / "ca.pem"
        alice = token_add(registry, "alice")
        key = td / "alice.yevkey"
        check("keygen", run([str(YEVC), "keygen", str(key)]).returncode == 0)
        port = free_port()
        base = f"https://127.0.0.1:{port}"
        env = {"YEV_REGISTRY_TOKEN": alice,
               "YEV_REGISTRY_CA_FILE": str(ca),
               "YEV_CACHE": str(td / "cache")}
        server = Server(td, registry, port)
        try:
            # Baseline: publish, search, download, stage-7 extras.
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.0.0")), base,
                     "--sign-key", str(key)], env=env)
            check("publish mathx 1.0.0", r.returncode == 0,
                  r.stdout + r.stderr)
            code, body = curl(ca, base + "/search?q=mathx")
            check("search finds mathx before block",
                  code == 200 and "mathx" in body, body)
            code, body = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("file download before block",
                  code == 200 and "quad" in body, body)
            r = run([str(YEVC), "registry", "channel", base,
                     "mathx", "1.0.0", "stable"], env=env)
            check("channel set (stage-7 preserved)",
                  r.returncode == 0, r.stdout + r.stderr)
            code, body = curl(ca, base + "/packages/mathx/owners")
            check("owners endpoint (stage-7 preserved)",
                  code == 200 and "alice" in body, body)
            code, body = curl(ca, base + "/audit/head")
            check("audit head (stage-7 preserved)",
                  code == 200
                  and len(json.loads(body).get("head", "")) == 64, body)
            downloads_file = registry / ".registry" / "downloads.json"
            downloads_before = json.loads(
                downloads_file.read_text())["downloads"].get("mathx", 0)
            check("download counted before block",
                  downloads_before >= 1, str(downloads_before))

            # Operator blocks mathx (live, no server restart) and a
            # never-published name pre-emptively.
            r = run([str(YEVC), "registry", "blocked", str(registry)])
            check("blocked list empty at first",
                  r.returncode == 0 and "no blocked" in r.stdout,
                  r.stdout + r.stderr)
            r = run([str(YEVC), "registry", "block",
                     str(registry), "mathx"])
            check("block mathx via CLI", r.returncode == 0
                  and "blocked mathx" in r.stdout, r.stdout + r.stderr)
            r = run([str(YEVC), "registry", "block",
                     str(registry), "mathx"])
            check("block again idempotent", r.returncode == 0
                  and "already in that state" in r.stdout,
                  r.stdout + r.stderr)
            r = run([str(YEVC), "registry", "block",
                     str(registry), "evilpkg"])
            check("pre-emptive block of unpublished name",
                  r.returncode == 0, r.stdout + r.stderr)
            r = run([str(YEVC), "registry", "blocked", str(registry)])
            check("blocked list shows both, sorted",
                  r.stdout.split() == ["evilpkg", "mathx"], r.stdout)
            blocked_json = json.loads(
                (registry / ".registry" / "blocked.json").read_text())
            check("blocked.json is a JSON array of names",
                  blocked_json == ["evilpkg", "mathx"],
                  str(blocked_json))
            r = run([str(YEVC), "registry", "block", base, "mathx"],
                    env=env)
            check("block over https refused (operator-local)",
                  r.returncode != 0, r.stdout + r.stderr)

            # Everything a consumer/publisher touches is refused.
            code, body = curl(ca, base + "/search?q=mathx")
            check("search hides blocked package",
                  code == 200
                  and json.loads(body)["results"] == [], body)
            r = run([str(YEVC), "registry", "search",
                     str(registry), "mathx"])
            check("local search hides blocked package",
                  r.returncode == 0 and "mathx" not in r.stdout,
                  r.stdout + r.stderr)
            for label, path in [
                    ("index", "/packages/mathx"),
                    ("metadata",
                     "/packages/mathx/1.0.0/yev-package.json"),
                    ("files (download)",
                     "/packages/mathx/1.0.0/files/src/lib.yev"),
                    ("SBOM", "/packages/mathx/1.0.0/sbom.json")]:
                code, body = curl(ca, base + path)
                check(f"{label} refused 403 while blocked",
                      code == 403 and "blocked" in body,
                      f"{code} {body}")
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.1.0")), base,
                     "--sign-key", str(key)], env=env)
            check("https publish of blocked name refused",
                  r.returncode != 0
                  and "blocked" in (r.stdout + r.stderr),
                  r.stdout + r.stderr)
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "evilpkg", "1.0.0")), base,
                     "--sign-key", str(key)], env=env)
            check("https publish of pre-emptively blocked name refused",
                  r.returncode != 0
                  and "blocked" in (r.stdout + r.stderr),
                  r.stdout + r.stderr)
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "2.0.0")),
                     str(registry), "--sign-key", str(key)])
            check("local publish of blocked name refused",
                  r.returncode != 0
                  and "blocked" in (r.stdout + r.stderr),
                  r.stdout + r.stderr)
            check("refused downloads not counted",
                  json.loads(downloads_file.read_text())
                  ["downloads"].get("mathx", 0) == downloads_before)

            # Outside consumer cannot add it, https or local dir.
            app = make_app(td, "app-blocked")
            r = run([str(YEVC), "add", str(app), "mathx", "1.0.0"],
                    env=dict(env, YEV_REGISTRY=base,
                             YEV_CACHE=str(td / "cache-blocked")))
            check("consumer add over https refused while blocked",
                  r.returncode != 0, r.stdout + r.stderr)
            app2 = make_app(td, "app-blocked-local")
            r = run([str(YEVC), "add", str(app2), "mathx", "1.0.0"],
                    env={"YEV_REGISTRY": str(registry),
                         "YEV_CACHE": str(td / "cache-blocked-local")})
            check("consumer add from local registry refused",
                  r.returncode != 0
                  and "blocked" in (r.stdout + r.stderr),
                  r.stdout + r.stderr)

            # Advisories stay visible; audit records the refusal.
            r = run([str(YEVC), "registry", "advisory", base,
                     "mathx", "1.0.0", "YEV-2026-9", "high",
                     "blocked for abuse"], env=env)
            check("advisory add while blocked (stage-7 preserved)",
                  r.returncode == 0, r.stdout + r.stderr)
            code, body = curl(ca, base + "/packages/mathx/advisories")
            check("advisories visible while blocked",
                  code == 200 and "YEV-2026-9" in body, body)
            audit = (registry / ".registry" / "audit.log").read_text()
            check("audit records block + refused publish",
                  '"action":"block"' in audit
                  and "blocked by registry policy" in audit)
            check("audit log has no token text", alice not in audit)

            # Corrupt blocklist fails closed, never unblocks.
            blocked_path = registry / ".registry" / "blocked.json"
            good = blocked_path.read_text()
            blocked_path.write_text("not json\n")
            code, body = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("corrupt blocked.json fails closed (500)",
                  code == 500, f"{code} {body}")
            r = run([str(YEVC), "registry", "blocked", str(registry)])
            check("corrupt blocked.json errors in CLI",
                  r.returncode != 0, r.stdout + r.stderr)
            blocked_path.write_text(good)

            # Unblock restores publish/search/download/consumer.
            r = run([str(YEVC), "registry", "unblock",
                     str(registry), "mathx"])
            check("unblock mathx via CLI", r.returncode == 0
                  and "unblocked mathx" in r.stdout,
                  r.stdout + r.stderr)
            code, body = curl(ca, base + "/search?q=mathx")
            results = json.loads(body)["results"] if code == 200 else []
            check("search finds mathx again with downloads+channels",
                  len(results) == 1
                  and results[0]["downloads"] == downloads_before
                  and results[0]["channels"].get("stable") == "1.0.0",
                  body)
            code, body = curl(
                ca, base + "/packages/mathx/1.0.0/files/src/lib.yev")
            check("download works again after unblock",
                  code == 200 and "quad" in body, body)
            code, body = curl(ca, base + "/packages/mathx/1.0.0/sbom.json")
            check("SBOM works again after unblock",
                  code == 200
                  and json.loads(body).get("bomFormat") == "CycloneDX",
                  body)
            r = run([str(YEVC), "publish",
                     str(make_lib(td, "mathx", "1.1.0")), base,
                     "--sign-key", str(key)], env=env)
            check("publish works again after unblock",
                  r.returncode == 0, r.stdout + r.stderr)

            # Outside developer: add, build, run.
            app3 = make_app(td, "app-ok")
            r = run([str(YEVC), "add", str(app3), "mathx", "1.0.0"],
                    env=dict(env, YEV_REGISTRY=base,
                             YEV_CACHE=str(td / "cache-ok")))
            check("consumer adds mathx after unblock",
                  r.returncode == 0, r.stdout + r.stderr)
            out = td / "app-ok-bin"
            r = run([str(YEVC), "build", str(app3 / "src" / "main.yev"),
                     "-o", str(out)],
                    env=dict(env, YEV_REGISTRY=base,
                             YEV_CACHE=str(td / "cache-ok")),
                    cwd=app3, timeout=300)
            check("consumer app builds", r.returncode == 0,
                  r.stdout + r.stderr)
            if r.returncode == 0:
                r = run([str(out)], cwd=app3)
                check("consumer app runs (quad(10)=40)",
                      r.returncode == 0 and r.stdout.strip() == "40",
                      r.stdout + r.stderr)
            else:
                check("consumer app runs (quad(10)=40)", False,
                      "build failed")
        finally:
            server.stop()

        r = run([str(YEVC), "registry", "audit", str(registry)])
        check("audit chain verifies after block/unblock cycle",
              r.returncode == 0, r.stdout + r.stderr)
        r = run([str(YEVC), "registry", "blocked", str(registry)])
        check("evilpkg still blocked at the end",
              r.stdout.split() == ["evilpkg"], r.stdout)

    passed = sum(CHECKS)
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
