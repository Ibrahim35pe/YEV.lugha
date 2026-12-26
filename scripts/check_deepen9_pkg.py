#!/usr/bin/env python3
"""Deepen wave 9 (package manager) end-to-end check.

Real flows in temp dirs, no mocks, against docs/deepen9-pkg.md:
  1. semver requirements (^, ~, >=/<, exact, prerelease rules),
     transitive unification and conflict errors
  2. lockfile v2 integrity: pins honoured (no drift), tampered
     lock/package refused, --locked/--frozen, v1 lock upgrade
  3. outdated + update (exact bump, ranged lock-only move,
     prereleases never chosen as latest)
  4. vendor: offline build with the registry gone and an
     unreachable https registry, vendored tamper refused,
     non-vendor directory never replaced
  5. workspaces: shared lock, sibling resolution, build-all,
     member build, vendor from a member
  6. path dependencies, publish refusal for path-only deps
  7. safety: symlinked registry version dir refused, traversal
     package name refused, duplicate dependency refused,
     undeclared import refused at project build

Requires target/debug/yevc (cargo build first).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


YEVC = os.path.join(ROOT, "target", "debug", "yevc")

CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def run(cmd, env=None, expect=0, cwd=None):
    full_env = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_REQUIRE_SIGNATURE",
                "YEV_TRUSTED_PUBLIC_KEYS", "YEV_SIGNING_KEY_FILE",
                "YEV_CACHE", "YEV_NO_CACHE", "YEV_VENDOR",
                "YEV_OFFLINE", "YEV_ALLOW_YANKED"):
        full_env.pop(var, None)
    full_env.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True,
                       env=full_env, cwd=cwd)
    if expect is not None and r.returncode != expect:
        raise AssertionError(
            f"{cmd} -> rc={r.returncode} (expected {expect})\n"
            f"stdout: {r.stdout}\nstderr: {r.stderr}")
    return r


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def read(path):
    with open(path) as f:
        return f.read()


def make_lib(base, name, version, body, deps=""):
    write(os.path.join(base, "yev.toml"),
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          f'entry = "src/lib.yev"\n\n[dependencies]\n{deps}')
    write(os.path.join(base, "src/lib.yev"), body)


def publish(lib, registry, env=None):
    run([YEVC, "publish", lib, registry], env=env)


def make_app(base, deps, main):
    write(os.path.join(base, "yev.toml"),
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          f'entry = "src/main.yev"\n\n[dependencies]\n{deps}')
    write(os.path.join(base, "src/main.yev"), main)


MAIN = 'import "pkg:mathx";\nfn main() -> Int { println(answer()); return 0; }\n'


def build_and_run(app, env, expect_out, extra=()):
    run([YEVC, "build", app, *extra], env=env)
    out = run([os.path.join(app, "build/app")]).stdout.strip()
    check(out == expect_out, f"app prints {expect_out}", f"got {out!r}")


def main():
    if not os.path.exists(YEVC):
        print("target/debug/yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-pkg9-", dir=_check_tmp_parent())
    try:
        registry = os.path.join(td, "registry")
        lib = os.path.join(td, "lib")
        env = {"YEV_REGISTRY": registry}

        # ---- publish a version spread incl. prereleases ----
        for version, value in [("1.0.0", 40), ("1.2.0", 42),
                               ("1.3.0-beta.1", 43), ("2.0.0", 44),
                               ("2.1.0-alpha", 45)]:
            make_lib(lib, "mathx", version,
                     f"fn answer() -> Int {{ return {value}; }}\n")
            publish(lib, registry)
        check(True, "published mathx 1.0.0/1.2.0/1.3.0-beta.1/2.0.0/2.1.0-alpha")

        # ---- requirements ----
        app = os.path.join(td, "app")
        make_app(app, "", MAIN)
        r = run([YEVC, "add", app, "mathx"], env=env)
        check("^2.0.0" in read(os.path.join(app, "yev.toml")),
              "bare add records ^latest-stable (not 2.1.0-alpha)", r.stdout)
        build_and_run(app, env, "44")
        lock = read(os.path.join(app, "yev.lock"))
        check('lock-version = "2"' in lock and "dependency-sha256" in lock
              and 'dependency = "mathx 2.0.0 ' in lock,
              "lockfile v2 pins version + SHA-256 digest")

        for req, expect in [("^1.0.0", "42"), ("~1.0.0", "40"),
                            (">=1.0.0, <1.2.0", "40"), ("1.2", "42"),
                            ("1.x", "42"), ("=1.0.0", "40"),
                            ("1.0.0", "40"), ("*", "44"),
                            ("^1.3.0-beta.1", "43")]:
            make_app(app, f'mathx = "{req}"\n', MAIN)
            if os.path.exists(os.path.join(app, "yev.lock")):
                os.remove(os.path.join(app, "yev.lock"))
            build_and_run(app, env, expect)
        check(True, "requirement forms resolve to the right version")

        r = run([YEVC, "add", app, "mathx", "^9.0.0"], env=env, expect=1)
        check("satisfies" in r.stderr, "unsatisfiable add refused", r.stderr)
        check('mathx = "^1.3.0-beta.1"' in read(os.path.join(app, "yev.toml")),
              "failed add leaves yev.toml unchanged")

        # ---- lock pins honoured, no drift ----
        make_app(app, 'mathx = "^1.0.0"\n', MAIN)
        run([YEVC, "lock", app], env=env)  # pins 1.2.0
        make_lib(lib, "mathx", "1.4.0", "fn answer() -> Int { return 46; }\n")
        publish(lib, registry)
        build_and_run(app, env, "42")  # still the pin, not 1.4.0
        check(True, "build honours the lock pin instead of drifting")

        # ---- outdated / update ----
        r = run([YEVC, "outdated", app], env=env)
        check("1.2.0" in r.stdout and "1.4.0" in r.stdout
              and "2.0.0" in r.stdout,
              "outdated shows current/wanted/latest", r.stdout)
        r = run([YEVC, "outdated", app, "--json"], env=env)
        rows = json.loads(r.stdout)
        check(rows[0]["current"] == "1.2.0" and rows[0]["wanted"] == "1.4.0"
              and rows[0]["latest"] == "2.0.0" and rows[0]["outdated"],
              "outdated --json is exact", r.stdout)
        r = run([YEVC, "update", app], env=env)
        check("updated mathx 1.2.0 -> 1.4.0" in r.stdout,
              "ranged update moves the lock pin", r.stdout)
        check('mathx = "^1.0.0"' in read(os.path.join(app, "yev.toml")),
              "ranged update keeps the requirement")
        build_and_run(app, env, "46")

        # exact dependency: update bumps the manifest, never to a
        # prerelease (2.1.0-alpha exists, latest stable is 2.0.0)
        make_app(app, 'mathx = "1.0.0"\n', MAIN)
        os.remove(os.path.join(app, "yev.lock"))
        r = run([YEVC, "update", app, "mathx"], env=env)
        check("updated mathx 1.0.0 -> 2.0.0" in r.stdout,
              "exact update bumps to latest stable", r.stdout)
        check('mathx = "2.0.0"' in read(os.path.join(app, "yev.toml")),
              "exact update rewrites yev.toml")

        # ---- lockfile tampering ----
        lock_path = os.path.join(app, "yev.lock")
        good_lock = read(lock_path)
        idx = good_lock.index('dependency-sha256 = "mathx ') + len(
            'dependency-sha256 = "mathx ')
        ch = good_lock[idx]
        tampered = (good_lock[:idx] + ("0" if ch != "0" else "1")
                    + good_lock[idx + 1:])
        write(lock_path, tampered)
        r = run([YEVC, "build", app], env=env, expect=1)
        check("integrity failure" in r.stderr,
              "tampered lock digest fails the build", r.stderr)
        check(read(lock_path) != good_lock,
              "tampered lock is not silently rewritten")
        r = run([YEVC, "lock", app, "--check"], env=env, expect=1)
        check("integrity failure" in r.stderr,
              "lock --check reports tampering, not just staleness", r.stderr)
        write(lock_path, good_lock)

        # --locked: stale lock refused, current lock accepted
        make_app(app, 'mathx = "^1.0.0"\n', MAIN)
        r = run([YEVC, "build", app, "--locked"], env=env, expect=1)
        check("stale" in r.stderr, "--locked refuses a stale lock", r.stderr)
        run([YEVC, "lock", app], env=env)
        build_and_run(app, env, "46", extra=("--locked",))
        check(True, "--locked accepts a current lock")

        # v1 lock: verified on FNV pins, upgraded on build
        write(lock_path,
              '# yev.lock - generated by yevc\nname = "app"\n'
              'version = "0.1.0"\nentry-hash = "x"\n'
              'dependency = "mathx 1.4.0 0000000000000000"\n')
        r = run([YEVC, "build", app], env=env, expect=None)
        check(r.returncode == 1 and "integrity failure" in r.stderr,
              "v1 lock with wrong entry hash is refused", r.stderr)
        os.remove(lock_path)
        run([YEVC, "build", app], env=env)
        check('lock-version = "2"' in read(lock_path),
              "fresh build writes a v2 lock")

        # ---- transitive unification + conflict ----
        helper = os.path.join(td, "helper")
        make_lib(helper, "helper", "1.0.0",
                 "fn helper_val() -> Int { return 1; }\n")
        publish(helper, registry)
        make_lib(helper, "helper", "1.5.0",
                 "fn helper_val() -> Int { return 5; }\n")
        publish(helper, registry)
        top = os.path.join(td, "top")
        make_lib(top, "top", "1.0.0",
                 'import "pkg:helper";\n'
                 "fn answer() -> Int { return 40 + helper_val(); }\n",
                 deps='helper = "^1.0.0"\n')
        publish(top, registry, env=env)
        make_app(app, 'top = "1.0.0"\nhelper = "<1.2.0"\n',
                 'import "pkg:top";\n'
                 "fn main() -> Int { println(answer()); return 0; }\n")
        os.remove(lock_path)
        build_and_run(app, env, "41")  # helper unified to 1.0.0
        check('dependency = "helper 1.0.0 ' in read(lock_path),
              "transitive requirement unifies to one version")
        make_app(app, 'top = "1.0.0"\nhelper = "^2.0.0"\n',
                 'import "pkg:top";\n'
                 "fn main() -> Int { println(answer()); return 0; }\n")
        os.remove(lock_path)
        r = run([YEVC, "build", app], env=env, expect=1)
        check("helper" in r.stderr and "required by" in r.stderr,
              "conflicting requirements name both sides", r.stderr)

        # ---- vendor + offline ----
        make_app(app, 'mathx = "^1.0.0"\n', MAIN)
        if os.path.exists(lock_path):
            os.remove(lock_path)
        run([YEVC, "lock", app], env=env)
        r = run([YEVC, "vendor", app], env=env)
        check("vendored mathx 1.4.0" in r.stdout, "vendor copies the graph",
              r.stdout)
        manifest = json.loads(read(os.path.join(app, "vendor/.yev-vendor.json")))
        check(manifest["packages"][0]["name"] == "mathx"
              and len(manifest["packages"][0]["sha256"]) == 64,
              "vendor manifest records SHA-256 digests")
        shutil.rmtree(registry)
        dead = {"YEV_REGISTRY": "https://127.0.0.1:9/registry"}
        build_and_run(app, dead, "46", extra=("--frozen",))
        check(True, "offline frozen build from vendor, registry gone")
        # tampered vendored file: refused, no network fallthrough
        vendored_entry = os.path.join(
            app, "vendor/mathx/1.4.0/src/lib.yev")
        write(vendored_entry, "fn answer() -> Int { return 99; }\n")
        r = run([YEVC, "build", app, "--offline"], env=dead, expect=1)
        check("integrity" in r.stderr or "vendored" in r.stderr,
              "tampered vendored package refused", r.stderr)
        # vendor refuses to replace a non-vendor directory
        precious = os.path.join(td, "precious")
        write(os.path.join(precious, "keep.txt"), "keep\n")
        r = run([YEVC, "vendor", app, "--out", precious], env=env, expect=1)
        check(os.path.exists(os.path.join(precious, "keep.txt")),
              "vendor never deletes a non-vendor directory", r.stderr)

        # ---- workspaces ----
        ws = os.path.join(td, "ws")
        write(os.path.join(ws, "yev.toml"),
              '[workspace]\nmembers = [\n  "crates/mathx",\n'
              '  "crates/app",\n]\n')
        make_lib(os.path.join(ws, "crates/mathx"), "mathx", "0.3.0",
                 "fn answer() -> Int { return 42; }\n")
        make_app(os.path.join(ws, "crates/app"), 'mathx = "^0.3.0"\n', MAIN)
        run([YEVC, "build", ws], env={})
        out = run([os.path.join(ws, "crates/app/build/app")]).stdout.strip()
        check(out == "42", "workspace build-all builds the app member")
        ws_lock = read(os.path.join(ws, "yev.lock"))
        check('member = "mathx 0.3.0"' in ws_lock
              and 'member = "app 0.1.0"' in ws_lock,
              "shared workspace lock lists members")
        check(not os.path.exists(os.path.join(ws, "crates/app/yev.lock")),
              "member build writes no member lock")
        run([YEVC, "build", os.path.join(ws, "crates/app")], env={})
        check(True, "member build uses sibling + shared lock")
        r = run([YEVC, "outdated", os.path.join(ws, "crates/app")], env={})
        check("(local)" in r.stdout, "outdated marks workspace deps local",
              r.stdout)
        # member version not satisfying the requirement
        make_app(os.path.join(ws, "crates/app"), 'mathx = "^0.4.0"\n', MAIN)
        r = run([YEVC, "build", ws], env={}, expect=1)
        check("does not satisfy" in r.stderr,
              "sibling version must satisfy the requirement", r.stderr)
        make_app(os.path.join(ws, "crates/app"), 'mathx = "^0.3.0"\n', MAIN)
        # nested workspace / escaping member refused
        write(os.path.join(ws, "yev.toml"),
              '[workspace]\nmembers = ["../outside"]\n')
        r = run([YEVC, "build", ws], env={}, expect=1)
        check("inside the workspace root" in r.stderr,
              "escaping workspace member refused", r.stderr)
        write(os.path.join(ws, "yev.toml"),
              '[workspace]\nmembers = ["crates/mathx", "crates/app"]\n')

        # ---- path dependencies ----
        proj = os.path.join(td, "proj")
        make_app(proj, 'mathx = { path = "../ws/crates/mathx" }\n', MAIN)
        build_and_run(proj, {}, "42")
        check(True, "path dependency resolves from the local tree")
        r = run([YEVC, "publish", proj, os.path.join(td, "reg2")],
                env={}, expect=2)
        check("path-only" in r.stderr,
              "publishing a path-only dependency is refused", r.stderr)

        # ---- safety probes ----
        registry2 = os.path.join(td, "registry2")
        os.makedirs(os.path.join(registry2, "evil"))
        outside = os.path.join(td, "outside")
        make_lib(outside, "evil", "9.9.9",
                 "fn answer() -> Int { return 99; }\n")
        os.symlink(outside, os.path.join(registry2, "evil/9.9.9"))
        make_app(app, 'evil = "9.9.9"\n',
                 'import "pkg:evil";\n'
                 "fn main() -> Int { println(answer()); return 0; }\n")
        if os.path.exists(lock_path):
            os.remove(lock_path)
        if os.path.isdir(os.path.join(app, "vendor")):
            shutil.rmtree(os.path.join(app, "vendor"))
        r = run([YEVC, "build", app], env={"YEV_REGISTRY": registry2},
                expect=1)
        check("symlink" in r.stderr,
              "symlinked registry version dir refused", r.stderr)
        r = run([YEVC, "add", app, "../evil", "1.0.0"], env={}, expect=2)
        check("invalid package name" in r.stderr,
              "traversal package name refused", r.stderr)
        make_app(app, 'mathx = "1.0.0"\nmathx = "2.0.0"\n', MAIN)
        r = run([YEVC, "build", app], env={}, expect=1)
        check("duplicate dependency" in r.stderr,
              "duplicate dependency key refused", r.stderr)
        make_lib(lib, "mathx", "1.0.0", "fn answer() -> Int { return 40; }\n")
        publish(lib, registry2)
        make_app(app, "", MAIN)
        r = run([YEVC, "build", app],
                env={"YEV_REGISTRY": registry2}, expect=1)
        check("not declared" in r.stderr,
              "undeclared pkg: import refused at project build", r.stderr)

        print(f"CHECK DEEPEN9 PKG PASSED ({CHECKS} checks)")
        return 0
    finally:
        shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
