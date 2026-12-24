#!/usr/bin/env python3
"""CLI completion end-to-end proof (spec chapter 22).

Exercises the real commands in a temporary directory, no mocks:
  init / run / generate / doctor / inspect / lock / update /
  remove / package / clean / sign
plus std/concurrent.yev (Mutex/Atomic/Semaphore/TaskGroup/Stream)
built and run with the real compiler, compared to its .expected.

Requires target/debug/yevc (cargo build first).
"""
import json
import os
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def run(cmd, env=None, expect=0, cwd=None):
    full_env = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_REQUIRE_SIGNATURE",
                "YEV_TRUSTED_PUBLIC_KEYS", "YEV_SIGNING_KEY_FILE",
                "YEV_CACHE", "YEV_NO_CACHE"):
        full_env.pop(var, None)
    full_env.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=full_env,
                       cwd=cwd, timeout=120)
    if expect == 0:
        assert r.returncode == 0, f"{cmd} exit {r.returncode}:\n{r.stdout}{r.stderr}"
    elif expect is not None:
        assert r.returncode == expect, (
            f"{cmd} exit {r.returncode} (expected {expect}):\n{r.stdout}{r.stderr}")
    return r


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def read(path):
    with open(path) as f:
        return f.read()


def main():
    assert os.path.isfile(YEVC), f"build first: cargo build (missing {YEVC})"
    with tempfile.TemporaryDirectory() as td:
        # ---- init: existing empty dir, new dir, refusal, --name ----
        app = os.path.join(td, "app")
        os.makedirs(app)
        out = run([YEVC, "init", app]).stdout
        assert "initialized project app" in out, out
        assert os.path.isfile(os.path.join(app, "yev.toml"))
        assert 'name = "app"' in read(os.path.join(app, "yev.toml"))
        run([YEVC, "init", app], expect=1)  # already a project
        other = os.path.join(td, "some-dir")
        out = run([YEVC, "init", other, "--name", "renamed"]).stdout
        assert "initialized project renamed" in out, out
        # init keeps an existing main.yev
        kept = os.path.join(td, "kept")
        write(os.path.join(kept, "src/main.yev"),
              'fn main() -> Int { println("mine"); return 0; }\n')
        out = run([YEVC, "init", kept]).stdout
        assert "kept existing src/main.yev" in out, out
        assert "mine" in read(os.path.join(kept, "src/main.yev"))
        print("[ok] init")

        # ---- run: project, file with args, exit-code propagation ----
        out = run([YEVC, "run", app]).stdout
        assert out == "Hello, YEV\n", repr(out)
        assert os.path.isfile(os.path.join(app, "build", "app"))
        assert os.path.isfile(os.path.join(app, "yev.lock"))
        prog = os.path.join(td, "prog.yev")
        write(prog, "fn main() -> Int {\n"
                    "    println(arg_count());\n"
                    "    println(arg(1));\n"
                    "    println(arg(2));\n"
                    "    return 3;\n}\n")
        r = run([YEVC, "run", prog, "--", "hello", "--help"], expect=3)
        assert r.stdout == "3\nhello\n--help\n", repr(r.stdout)
        run([YEVC, "run", os.path.join(td, "nope")], expect=2)
        print("[ok] run")

        # ---- generate: module/test/example, no overwrite ----
        out = run([YEVC, "generate", "module", "greet", app]).stdout
        assert "src/greet.yev" in out, out
        run([YEVC, "lint", os.path.join(app, "src/greet.yev")])  # library: no main
        run([YEVC, "generate", "module", "greet", app], expect=1)
        run([YEVC, "generate", "test", "smoke", app])
        out = run([YEVC, "test", app]).stdout
        assert "2/2 tests passed" in out, out
        run([YEVC, "generate", "example", "demo", app])
        out = run([YEVC, "run", os.path.join(app, "examples/demo.yev")]).stdout
        assert out == "demo\n", repr(out)
        run([YEVC, "generate", "bogus", "x", app], expect=2)
        print("[ok] generate")

        # ---- doctor / inspect ----
        out = run([YEVC, "doctor", app]).stdout
        assert "[ok] manifest" in out and "0 failures" in out, out
        data = json.loads(run([YEVC, "doctor", app, "--json"]).stdout)
        assert data["failures"] == 0 and len(data["checks"]) >= 8, data
        broken = os.path.join(td, "broken")
        write(os.path.join(broken, "yev.toml"),
              '[package]\nname = "broken"\nversion = "0.1.0"\n'
              'entry = "src/missing.yev"\n\n[dependencies]\n')
        r = run([YEVC, "doctor", broken], expect=1)
        assert "[fail] entry" in r.stdout, r.stdout
        out = run([YEVC, "inspect", app]).stdout
        assert "project app 0.1.0" in out and "publishable files:" in out, out
        data = json.loads(run([YEVC, "inspect", app, "--json"]).stdout)
        assert data["kind"] == "project" and data["name"] == "app", data
        assert data["lockfile"] is True, data
        out = run([YEVC, "inspect", prog]).stdout
        assert "functions: 1 (with main)" in out, out
        data = json.loads(run([YEVC, "inspect", prog, "--json"]).stdout)
        assert data["kind"] == "file" and data["functions"] == ["main"], data
        print("[ok] doctor/inspect")

        # ---- lock / update / remove over a real registry ----
        registry = os.path.join(td, "registry")
        lib = os.path.join(td, "mathx")
        write(os.path.join(lib, "yev.toml"),
              '[package]\nname = "mathx"\nversion = "1.0.0"\n'
              'entry = "src/lib.yev"\n\n[dependencies]\n')
        write(os.path.join(lib, "src/lib.yev"),
              "fn mathx_answer() -> Int { return 41; }\n")
        run([YEVC, "publish", lib, registry])
        # v2 of the same library
        write(os.path.join(lib, "yev.toml"),
              '[package]\nname = "mathx"\nversion = "2.0.0"\n'
              'entry = "src/lib.yev"\n\n[dependencies]\n')
        write(os.path.join(lib, "src/lib.yev"),
              "fn mathx_answer() -> Int { return 42; }\n")
        run([YEVC, "publish", lib, registry])
        env = {"YEV_REGISTRY": registry}
        run([YEVC, "add", app, "mathx", "1.0.0"], env=env)
        write(os.path.join(app, "src/main.yev"),
              'import "pkg:mathx";\n'
              "fn main() -> Int { println(mathx_answer()); return 0; }\n")
        out = run([YEVC, "lock", app], env=env).stdout
        assert "locked app 0.1.0 (1 dependencies)" in out, out
        assert 'dependency = "mathx 1.0.0 ' in read(os.path.join(app, "yev.lock"))
        run([YEVC, "lock", app, "--check"], env=env)
        out = run([YEVC, "run", app], env=env).stdout
        assert out == "41\n", repr(out)
        # stale lock is detected
        with open(os.path.join(app, "yev.lock"), "a") as f:
            f.write("# tampered\n")
        run([YEVC, "lock", app, "--check"], env=env, expect=1)
        # update moves to the highest published version and re-locks
        out = run([YEVC, "update", app], env=env).stdout
        assert "updated mathx 1.0.0 -> 2.0.0" in out, out
        assert 'mathx = "2.0.0"' in read(os.path.join(app, "yev.toml"))
        run([YEVC, "lock", app, "--check"], env=env)
        out = run([YEVC, "run", app], env=env).stdout
        assert out == "42\n", repr(out)
        out = run([YEVC, "update", app, "mathx"], env=env).stdout
        assert "up to date" in out, out
        run([YEVC, "update", app, "nope"], env=env, expect=1)
        # remove drops it from manifest and lockfile
        out = run([YEVC, "remove", app, "mathx"]).stdout
        assert "removed dependency mathx" in out, out
        assert "mathx" not in read(os.path.join(app, "yev.toml"))
        assert "mathx" not in read(os.path.join(app, "yev.lock"))
        run([YEVC, "remove", app, "mathx"], expect=1)
        write(os.path.join(app, "src/main.yev"),
              'fn main() -> Int { println("Hello, YEV"); return 0; }\n')
        print("[ok] lock/update/remove")

        # ---- package: deterministic tar, extract + verify ----
        key = os.path.join(td, "publisher.yevkey")
        run([YEVC, "keygen", key])
        archive = os.path.join(td, "app-0.1.0.tar")
        out = run([YEVC, "package", app, "-o", archive,
                   "--sign-key", key]).stdout
        assert "packaged app 0.1.0" in out and "signed: ed25519" in out, out
        sha1 = [l for l in out.splitlines() if l.startswith("sha256: ")][0]
        archive2 = os.path.join(td, "app-again.tar")
        out = run([YEVC, "package", app, "-o", archive2,
                   "--sign-key", key]).stdout
        sha2 = [l for l in out.splitlines() if l.startswith("sha256: ")][0]
        assert sha1 == sha2, (sha1, sha2)  # deterministic bytes
        extracted = os.path.join(td, "extracted")
        os.makedirs(extracted)
        with tarfile.open(archive) as tar:
            names = tar.getnames()
            tar.extractall(extracted)
        assert "yev-package.json" in names and "src/main.yev" in names, names
        assert not any(n.startswith("build/") for n in names), names
        out = run([YEVC, "verify", extracted]).stdout
        assert "ok: app 0.1.0" in out and "signature verified" in out, out
        out = run([YEVC, "inspect", extracted]).stdout
        assert "package app 0.1.0" in out and "signer: ed25519" in out, out
        print("[ok] package")

        # ---- sign: package dir re-sign, project in place, file ----
        key2 = os.path.join(td, "second.yevkey")
        pub2 = [l.split(": ", 1)[1].strip()
                for l in run([YEVC, "keygen", key2]).stdout.splitlines()
                if l.startswith("public key:")][0]
        out = run([YEVC, "sign", extracted, "--key", key2]).stdout
        assert "signed app 0.1.0" in out and "verified" in out, out
        meta = json.loads(read(os.path.join(extracted, "yev-package.json")))
        assert meta["signing-public-key"] == pub2, meta
        run([YEVC, "verify", extracted])
        # tampered package refuses to be signed
        with open(os.path.join(extracted, "src/main.yev"), "a") as f:
            f.write("// tampered\n")
        run([YEVC, "sign", extracted, "--key", key2], expect=1)
        # project signed in place, then verified as a package
        out = run([YEVC, "sign", other, "--key", key]).stdout
        assert "signed renamed 0.1.0" in out, out
        run([YEVC, "verify", other])
        # detached file signature
        blob = os.path.join(td, "blob.bin")
        with open(blob, "wb") as f:
            f.write(b"yev\x00binary\xff")
        out = run([YEVC, "sign", blob, "--key", key]).stdout
        assert "blob.bin.sig.json" in out, out
        sig = json.loads(read(blob + ".sig.json"))
        assert sig["format"] == "yev-file-sig 1" and len(sig["signature"]) == 128, sig
        run([YEVC, "sign", blob], expect=2)  # no key
        print("[ok] sign")

        # ---- clean: dry-run, real, idempotent, symlink refusal ----
        assert os.path.isdir(os.path.join(app, "build"))
        out = run([YEVC, "clean", app, "--dry-run"]).stdout
        assert "would remove" in out, out
        assert os.path.isdir(os.path.join(app, "build"))
        out = run([YEVC, "clean", app]).stdout
        assert "removed" in out and "files," in out, out
        assert not os.path.exists(os.path.join(app, "build"))
        out = run([YEVC, "clean", app]).stdout
        assert "nothing to clean" in out, out
        os.symlink(td, os.path.join(app, "build"))
        run([YEVC, "clean", app], expect=1)
        os.unlink(os.path.join(app, "build"))
        print("[ok] clean")

        # ---- usage errors ----
        run([YEVC, "frobnicate"], expect=2)
        run([YEVC, "lock", app, "--bogus"], expect=2)
        out = run([YEVC, "--help"]).stdout
        for cmd in ("init", "run", "remove", "update", "lock", "package",
                    "clean", "doctor", "inspect", "generate", "sign"):
            assert f"yevc {cmd}" in out, cmd
        print("[ok] usage")

    # ---- std/concurrent.yev against its expected output ----
    conc = os.path.join(ROOT, "tests", "tools2", "concurrent.yev")
    expected = read(os.path.join(ROOT, "tests", "tools2", "concurrent.expected"))
    out = run([YEVC, "run", conc]).stdout
    assert out == expected, f"concurrent output:\n{out}\nexpected:\n{expected}"
    print("[ok] std/concurrent.yev")
    print("tools2 cli_e2e: all passed")


if __name__ == "__main__":
    main()
