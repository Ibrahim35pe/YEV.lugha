#!/usr/bin/env python3
# Closure batch 21 track D checks (stage 9 only):
# biometric/photo/media_session decision logic plus the
# Studio lockfile/package viewer tails. Independent Python
# oracles: next-action/access-action/export tables, eviction
# by sorted taken_at, supported-action bit arithmetic,
# queue progress by integer division. Studio is exercised
# over HTTP against the real binary built from this tree.
# Asserts no new std units (118). Sequential; scratch under
# target/check-tmp unless TMPDIR is set.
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
YEVC = next((c for c in (ROOT / "target/release/yevc",
                         ROOT.parent / "yev/target/release/yevc")
             if c.exists()), None)
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def evict_oracle(photos, quota):
    # photos: (id, bytes, taken_at); oldest first, stable.
    if quota < 0 or sum(b for _, b, _ in photos) <= quota:
        return ""
    remaining = sum(b for _, b, _ in photos)
    plan = []
    for pid, size, _ in sorted(photos, key=lambda p: p[2]):
        if remaining <= quota:
            break
        plan.append(pid)
        remaining -= size
    return ",".join(plan)


def export_oracle(fmt, target, allow_lossy):
    # 1 jpeg 2 png 3 heic 4 raw 5 webp
    if fmt not in range(1, 6) or target not in range(1, 6):
        return "3"
    if fmt == target:
        return "0"
    if target == 4:
        return "3"
    if target != 2:
        return "2" if allow_lossy else "3"
    return "1"


def main():
    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)
    ui = (ROOT / "studio/src/ui.html").read_text()
    check("studio UI sends remembered manifest+lock merged",
          "lastManifest" in ui and "lastLock" in ui
          and "manifest: lastManifest, lock: lastLock" in ui
          and "p.alias" in ui)
    check("blocked units untouched by example imports",
          "device.yev" not in
          (ROOT / "examples/closure21_d.yev").read_text()
          and "std/media.yev" not in
          (ROOT / "examples/closure21_d.yev").read_text())
    if YEVC is None:
        check("yevc found", False)
        return 1
    parent = os.environ.get("TMPDIR") or str(
        ROOT / "target/check-tmp")
    Path(parent).mkdir(parents=True, exist_ok=True)
    photos = [("a", 300, 10), ("b", 200, 30),
              ("c", 400, 20), ("d", 100, 40)]
    # Supported actions: stop|seek|forward|back base.
    base = 4 | 8 | 64 | 128
    expected = [
        "0", "0", "enroll", "3", "5", "true", "false",
        "1", "4",
        str(2 | 4), "-1", "1", "-1",          # policy masks
        "0", "1120", "false", "true", "0", "0",
        "2", "3", str(25 * 1000),              # lockout wait
        "0", "3", "2", "1", "4", "-1",
        "open-settings",
        "2", "2", "1", "b,d", "-1", "2",       # retain/prune
        evict_oracle(photos, 600),
        evict_oracle(photos, 1000),
        evict_oracle(photos, -1),
        export_oracle(1, 1, False), export_oracle(4, 2, False),
        export_oracle(2, 1, False), export_oracle(2, 1, True),
        export_oracle(1, 4, True), export_oracle(3, 2, False),
        export_oracle(99, 2, True),
        "0",                                   # idle actions
        str(base | 1 | 16),                    # prepared
        "true", "false", "false", "0",         # can_command
        str(base | 2 | 16),                    # playing
        "true", "false",                       # audible/muted
        "22,33", "22,33,11,22,33", "11",       # upcoming
        "180000", str(30000 * 1000 // 180000),
        str(75000 * 1000 // 180000),
        "", "0", "false",                      # error state
    ]
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td) / "prog")
        r = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples/closure21_d.yev"),
             "-o", exe], capture_output=True, text=True)
        check("example builds", r.returncode == 0,
              r.stderr[-800:])
        if r.returncode:
            return 1
        out = subprocess.run([exe], capture_output=True,
                             text=True).stdout.splitlines()
        check("example line count", len(out) == len(expected),
              f"{len(out)} != {len(expected)}: {out}")
        for i, (got, want) in enumerate(zip(out, expected)):
            check(f"line {i + 1} == {want!r}", got == want,
                  f"got {got!r}")

    # Studio package viewer over HTTP (real binary, this tree).
    studio = ROOT / "studio/target/release/yev-studio"
    if not studio.exists():
        env = dict(os.environ)
        env["PATH"] = str(Path.home() / ".cargo/bin") \
            + ":" + env.get("PATH", "")
        r = subprocess.run(
            ["cargo", "build", "--release",
             "--manifest-path", str(ROOT / "studio/Cargo.toml")],
            capture_output=True, text=True, env=env)
        check("studio builds", r.returncode == 0,
              r.stderr[-800:])
    check("studio binary present", studio.exists())
    if not studio.exists():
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
        manifest = (
            "[dependencies]\n"
            "alias = { package = \"real\", version = \"^1.0.0\" }\n"
            "[build-dependencies]\ncodegen = \"^0.2.0\"\n"
            "[target.'cfg(unix)'.dev-dependencies] # unix\n"
            "unixonly = \"^3.0.0\"\n")
        lock = (
            "lock-version = \"2\"\n"
            "dependency-sha256 = \"real aaaa1111\"\n"
            "dependency = \"real 1.4.0 h1\"\n"
            "dependency = \"real 1.4.0 h1\"\n"
            "dependency-sha256 = \"ghost cccc3333\"\n"
            "dependency = \"codegen 0.2.1 h2\"\n")
        data = None
        for _ in range(50):
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/packages",
                    data=json.dumps(
                        {"manifest": manifest,
                         "lock": lock}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read())
                break
            except Exception:
                time.sleep(0.2)
        check("studio /api/packages responds", data is not None)
        if data:
            rows = {r["name"]: r for r in data["packages"]}
            check("renamed dep annotates real lock row",
                  rows.get("real", {}).get("alias") == "alias"
                  and rows["real"]["locked"] is True
                  and rows["real"]["kind"] == "direct",
                  json.dumps(data))
            check("pin before dependency line applies",
                  rows.get("real", {}).get("checksum")
                  == "aaaa1111", json.dumps(data))
            check("build kind labelled",
                  rows.get("codegen", {}).get("kind") == "build",
                  json.dumps(data))
            check("target-dev labelled and unlocked",
                  rows.get("unixonly", {}).get("kind")
                  == "target-dev"
                  and rows["unixonly"]["locked"] is False,
                  json.dumps(data))
            diags = " ".join(data.get("diagnostics", []))
            check("duplicate pin diagnosed",
                  "duplicate dependency pin" in diags, diags)
            check("orphan pin diagnosed",
                  "pin for ghost has no dependency pin" in diags,
                  diags)
            check("no phantom alias row",
                  "alias" not in rows
                  and len(rows) == 3, json.dumps(data))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
