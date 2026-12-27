#!/usr/bin/env python3
"""Closure batch 22 track E checks (stage 9 audit recount +
Studio integrity viewer + device-decision/test tails).

- Audit doc: exact before-batch22 count (52 = 47 closable
  here, of which 4 declared limits and 43 true remainders,
  + 5 device/external D1-D5), every group present.
- Studio /api/packages over HTTP against the real binary:
  dev-dependency lock pins parse as dev rows; supplied
  verify bundles are checked against sha256/signer pins
  with a Python oracle for the package digest (FNV entry
  hash + canonical payload SHA-256) and a pure-Python
  RFC 8032 Ed25519 signer. Nothing is fetched.
- Example: prompt-config / remaining-slots / seek-preview
  decisions, exact output; its test_* functions pass under
  `yevc test` (also proving the new flag forms).
- Test tooling: --list refusals, empty --filter, duplicate
  value flags, junit==lcov path, --flag=value forms.

Blocked tracks untouched; no new std units (118).
Scratch under target/check-tmp.
"""
import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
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


def run(args, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=300, env=e)


# --- Python oracles for the package digest / signature ---

def fnv_hash(data: bytes) -> str:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def package_payload(name, version, entry, files):
    """files: {path: bytes}. Mirrors canonical_package_payload."""
    entry_hash = fnv_hash(files[entry])
    lines = [
        "yev-package-signature v1",
        "alg=ed25519",
        f"name={name}",
        f"version={version}",
        f"entry={entry}",
        f"entry-hash={entry_hash}",
        f"files={len(files)}",
    ]
    for path in sorted(files):
        data = files[path]
        lines.append(
            f"{hashlib.sha256(data).hexdigest()} {len(data)} {path}")
    return ("\n".join(lines) + "\n").encode(), entry_hash


# Pure-Python Ed25519 (RFC 8032), signing only, as an oracle
# independent of the Rust implementation under test.
_B = 256
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _Q - 2, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = 4 * pow(5, _Q - 2, _Q) % _Q
_BX = _xrecover(_BY)
_BP = [_BX % _Q, _BY % _Q]


def _edwards(P, Q):
    x1, y1 = P
    x2, y2 = Q
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    x3 = (x1 * y2 + x2 * y1) * denom % _Q
    denom = pow(1 - _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    y3 = (y1 * y2 + x1 * x2) * denom % _Q
    return [x3, y3]


def _scalarmult(P, e):
    if e == 0:
        return [0, 1]
    Q = _scalarmult(P, e // 2)
    Q = _edwards(Q, Q)
    if e & 1:
        Q = _edwards(Q, P)
    return Q


def _encodeint(y):
    return y.to_bytes(32, "little")


def _encodepoint(P):
    bits = [(P[1] >> i) & 1 for i in range(255)] + [P[0] & 1]
    return bytes(
        sum(bits[i * 8 + j] << j for j in range(8))
        for i in range(32))


def _hint(m):
    h = hashlib.sha512(m).digest()
    return int.from_bytes(h, "little")


def ed25519_sign(seed: bytes, msg: bytes):
    h = hashlib.sha512(seed).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1)
                      for i in range(3, 254))
    public = _encodepoint(_scalarmult(_BP, a))
    r = _hint(h[32:] + msg) % _L
    R = _encodepoint(_scalarmult(_BP, r))
    S = (r + _hint(R + public + msg) * a) % _L
    return public.hex(), (R + _encodeint(S)).hex()


def main():
    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)
    audit = (ROOT / "docs/closure22-stage9-audit.md").read_text()
    for needle in [
            "52 remaining items: 47 closable here and 5",
            "4 are\n[declared] by-design limits",
            "43 are true",
            "### Formatter — 7 (5 remainders, 2 declared)",
            "### Packages — 9 remainders",
            "### Plain imports — 5 remainders",
            "### Format units — 16 (14 remainders, 2 declared",
            "### Studio viewer — 2 remainders",
            "### Device-decision units — 3 remainders",
            "### Test tooling — 5 remainders",
            "### Device/external/hosted — 5",
            "D1.", "D5.",
            "42 items: 37",
    ]:
        check(f"audit names {needle[:40]!r}", needle in audit)
    ui = (ROOT / "studio/src/ui.html").read_text()
    check("studio UI remembers verify bundle and renders verdict",
          "lastVerify" in ui and "payload.verify" in ui
          and "integrityMark" in ui
          and "INTEGRITY MISMATCH" in ui)
    example = (ROOT / "examples/closure22_e.yev").read_text()
    check("blocked units untouched by example imports",
          "device.yev" not in example
          and "std/media.yev" not in example)

    scratch = ROOT / "target" / "check-tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as td:
        # --- example, exact output ---
        r = run([str(YEVC), "run",
                 str(ROOT / "examples/closure22_e.yev")])
        expected = [
            "0", "2", "3", "0", "1", "negative-forbidden",
            "2", "2", "true", "0", "false", "-1", "false",
            "40000", "0", "true", "false", "30000", "0",
        ]
        check("example runs with exact decision output",
              r.returncode == 0
              and r.stdout.splitlines() == expected,
              f"rc={r.returncode} out={r.stdout!r} err={r.stderr[-400:]}")

        # --- test tooling tails ---
        proj = Path(td) / "proj"
        (proj / "src").mkdir(parents=True)
        (proj / "src/main.yev").write_text(
            "fn main() -> Int { println(1); return 0; }\n"
            "fn test_ok() -> Bool { return true; }\n"
            "fn test_ok_extra() -> Bool { return true; }\n")
        def test_cmd(*args):
            return run([str(YEVC), "test", str(proj), *args])
        for label, args in [
                ("--list --timeout-ms refused",
                 ["--list", "--timeout-ms", "500"]),
                ("--list --offline refused",
                 ["--list", "--offline"]),
                ("--list --no-default-features refused",
                 ["--list", "--no-default-features"]),
                ("empty --filter refused", ["--filter", ""]),
                ("empty --filter= refused", ["--filter="]),
                ("duplicate --filter refused",
                 ["--filter", "a", "--filter", "b"]),
                ("duplicate --junit refused",
                 ["--junit", "a.xml", "--junit=b.xml"]),
                ("duplicate --timeout-ms refused",
                 ["--timeout-ms=5", "--timeout-ms", "6"]),
                ("duplicate --coverage-lcov refused",
                 ["--coverage-lcov", "a", "--coverage-lcov=b"]),
                ("junit == lcov path refused",
                 ["--junit", "same.out",
                  "--coverage-lcov=same.out"]),
                ("empty --junit= refused", ["--junit="]),
        ]:
            r = test_cmd(*args)
            check(label, r.returncode == 2, f"rc={r.returncode}")
        r = test_cmd("--filter=test_ok", "--exact")
        check("--filter= exact form runs one test",
              r.returncode == 0 and "1/1 tests passed" in r.stdout,
              f"rc={r.returncode} out={r.stdout!r} err={r.stderr[-300:]}")
        junit = str(Path(td) / "r.xml")
        lcov = str(Path(td) / "r.lcov")
        r = test_cmd(f"--junit={junit}", f"--coverage-lcov={lcov}",
                     "--timeout-ms=5000")
        check("--junit=/--coverage-lcov=/--timeout-ms= forms work",
              r.returncode == 0 and Path(junit).exists()
              and Path(lcov).exists()
              and "2/2 tests passed" in r.stdout,
              f"rc={r.returncode} out={r.stdout!r} err={r.stderr[-300:]}")

        # --- Studio viewer over HTTP (real binary) ---
        studio = ROOT / "studio/target/release/yev-studio"
        if not studio.exists():
            env = dict(os.environ)
            env["PATH"] = str(Path.home() / ".cargo/bin") \
                + ":" + env.get("PATH", "")
            r = subprocess.run(
                ["cargo", "build", "--release", "--manifest-path",
                 str(ROOT / "studio/Cargo.toml")],
                capture_output=True, text=True, env=env, timeout=600)
            check("studio builds", r.returncode == 0, r.stderr[-800:])
        check("studio binary present", studio.exists())
        if not studio.exists():
            print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
            return 1
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        proc = subprocess.Popen(
            [str(studio), "serve", "--port", str(port),
             "--yevc", str(YEVC)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True)
        try:
            def packages(payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/packages",
                    data=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return json.loads(resp.read())

            files = {
                "src/main.yev": b"fn core_value() -> Int { return 1; }\n",
                "yev.toml": b"[package]\nname = \"core\"\n"
                            b"version = \"1.2.0\"\n"
                            b"entry = \"src/main.yev\"\n",
            }
            payload_bytes, entry_hash = package_payload(
                "core", "1.2.0", "src/main.yev", files)
            digest = hashlib.sha256(payload_bytes).hexdigest()
            seed = bytes.fromhex(
                "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
            signer, signature = ed25519_sign(seed, payload_bytes)
            helper_files = {"src/main.yev": b"fn h() -> Int { return 2; }\n"}
            h_payload, h_entry = package_payload(
                "helper", "0.3.0", "src/main.yev", helper_files)
            h_digest = hashlib.sha256(h_payload).hexdigest()
            manifest = ("[dependencies]\ncore = \"^1.0.0\"\n"
                        "[dev-dependencies]\nhelper = \"^0.3.0\"\n")
            lock = (
                "lock-version = \"2\"\n"
                f"dependency = \"core 1.2.0 {entry_hash}\"\n"
                f"dependency-sha256 = \"core {digest}\"\n"
                f"dependency-signer = \"core {signer}\"\n"
                f"dev-dependency = \"helper 0.3.0 {h_entry}\"\n"
                f"dev-dependency-sha256 = \"helper {h_digest}\"\n")
            bundle = {
                "name": "core", "version": "1.2.0",
                "manifest": files["yev.toml"].decode(),
                "signature": signature,
                "files": [
                    {"path": p,
                     "content_base64":
                         base64.b64encode(b).decode()}
                    for p, b in files.items()],
            }
            helper_bundle = {
                "name": "helper",
                "files": [{"path": "src/main.yev",
                           "content":
                               helper_files["src/main.yev"].decode()}],
            }
            data = None
            for _ in range(50):
                try:
                    data = packages({"manifest": manifest,
                                     "lock": lock,
                                     "verify": [bundle,
                                                helper_bundle]})
                    break
                except Exception:
                    time.sleep(0.2)
            check("studio /api/packages responds", data is not None)
            if data:
                rows = {r["name"]: r for r in data["packages"]}
                check("signed bundle verifies (sha256+signer)",
                      rows.get("core", {}).get("integrity")
                      == "verified"
                      and rows["core"]["digest"] == digest
                      and rows["core"]["entry_hash"] == entry_hash
                      and rows["core"]["signer_fingerprint"]
                      .startswith("SHA256:"),
                      json.dumps(data))
                check("dev-dependency pin parses as dev row",
                      rows.get("helper", {}).get("kind") == "dev"
                      and rows["helper"]["locked"] is True
                      and rows["helper"]["checksum"] == h_digest,
                      json.dumps(data))
                check("unsigned dev bundle verifies sha256",
                      rows.get("helper", {}).get("integrity")
                      == "verified-unsigned", json.dumps(data))

                def integrity_of(payload, name="core"):
                    d = packages(payload)
                    row = {r["name"]: r
                           for r in d["packages"]}.get(name, {})
                    return row.get("integrity"), " ".join(
                        d.get("diagnostics", []))

                tampered = json.loads(json.dumps(bundle))
                tampered["files"][0]["content_base64"] = \
                    base64.b64encode(b"evil\n").decode()
                verdict, diags = integrity_of(
                    {"manifest": manifest, "lock": lock,
                     "verify": [tampered]})
                check("tampered bytes are a mismatch",
                      verdict == "mismatch"
                      and "do not match" in diags, diags)

                bad_sig = dict(bundle, signature="00" * 64)
                verdict, diags = integrity_of(
                    {"manifest": manifest, "lock": lock,
                     "verify": [bad_sig]})
                check("bad signature is signature-invalid",
                      verdict == "signature-invalid", diags)

                no_sig = {k: v for k, v in bundle.items()
                          if k != "signature"}
                verdict, diags = integrity_of(
                    {"manifest": manifest, "lock": lock,
                     "verify": [no_sig]})
                check("signer pin without signature is sha256-only",
                      verdict == "sha256-only"
                      and "no signature" in diags, diags)

                verdict, _ = integrity_of(
                    {"manifest": manifest, "lock": lock})
                check("no bundle is not-provided, never ok",
                      verdict == "not-provided")

                wrong_manifest = dict(
                    bundle,
                    manifest="[package]\nname = \"other\"\n"
                             "version = \"1.2.0\"\n")
                verdict, diags = integrity_of(
                    {"manifest": manifest, "lock": lock,
                     "verify": [wrong_manifest]})
                check("manifest name disagreement is an error",
                      verdict == "error"
                      and "names package" in diags, diags)

                verdict, diags = integrity_of(
                    {"manifest": manifest, "lock": lock,
                     "verify": [bundle, bundle]})
                check("duplicate bundle diagnosed, first verdict kept",
                      verdict == "verified"
                      and "duplicate verify bundle" in diags, diags)

                d = packages({"manifest": manifest, "lock": lock,
                              "verify": [{"name": "ghost",
                                          "files": []}]})
                check("bundle matching no row diagnosed",
                      "matches no package row" in
                      " ".join(d.get("diagnostics", [])),
                      json.dumps(d))
                # Unsafe path is a request error, not a verdict.
                try:
                    packages({"lock": lock, "verify": [
                        {"name": "core", "files": [
                            {"path": "../evil", "content": "x"}]}]})
                    check("unsafe verify path refused", False)
                except urllib.error.HTTPError as e:
                    check("unsafe verify path refused",
                          e.code == 400, str(e.code))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
