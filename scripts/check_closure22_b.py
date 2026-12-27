#!/usr/bin/env python3
"""Closure batch 22 track B checks (stage 9 only).

- Optional dependencies pin in yev.lock whether or
  not a feature enables them (cargo-style, transitive
  optionals included), `lock --features` validates
  without changing the lock, and a feature build is
  `--locked`-clean before and after.
- `[workspace.dependencies]` feature /
  default-features / optional requests are inherited
  by members (normal, dev and build declarations).
- `[build-dependencies]` (plus target build-deps)
  resolve and pin build-only: invisible to normal
  and test builds, vendored, in SBOM/audit/outdated/
  update/remove.
- A registry dev-dependency (and build-dependency)
  on the root package itself is allowed.
- `add --path` / `--rename` / `--package` / `--build`.
- SBOM/audit include the dev/build/optional graph,
  marked by scope; audit counts their pins for drift.
- Resolver-v2 separation: a dev-requested feature
  does not enable an optional dependency in the
  normal graph (build-requested likewise).

Local registry fixture only; sequential; scratch
under target/check-tmp. No new std units. Blocked
tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) untouched; phone proof last.
"""
import json
import os
import shutil
import subprocess
import sys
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


def run(cmd, timeout=300, env=None, cwd=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=full_env, cwd=cwd)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def publish(tmp, env, name, version, body, deps="", extra=""):
    lib = tmp / "libs" / f"{name}-{version}"
    if lib.exists():
        shutil.rmtree(lib)
    write(lib / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n' + deps + extra)
    write(lib / "src/lib.yev", body)
    r = run([str(YEVC), "publish", str(lib), str(tmp / "registry")],
            env=env)
    assert r.returncode == 0, f"publish {name} {version}: {r.stderr}"


def make_app(app, deps, main, extra="", dev="", build="", name="app",
             version="0.1.0"):
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    if (app / "build").exists():
        shutil.rmtree(app / "build")
    if (app / "vendor").exists():
        shutil.rmtree(app / "vendor")
    if (app / "tests").exists():
        shutil.rmtree(app / "tests")
    write(app / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n' + deps
          + ("\n[dev-dependencies]\n" + dev if dev else "")
          + ("\n[build-dependencies]\n" + build if build else "")
          + extra)
    write(app / "src/main.yev", main)


def build_app(app, env, *flags):
    r = run([str(YEVC), "build", str(app), *flags], env=env)
    out = None
    binary = app / "build" / "app"
    if r.returncode == 0 and binary.exists():
        out = run([str(binary)], env=env)
    lock = (app / "yev.lock").read_text() \
        if (app / "yev.lock").exists() else ""
    return r, out, lock


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure22-b"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    # ---- fixture packages ----
    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        publish(tmp, env, "core", version,
                f"fn core_value() -> Int {{ return {value}; }}\n")
    publish(tmp, env, "deep", "1.0.0",
            "fn deep_val() -> Int { return 7; }\n")
    publish(tmp, env, "optlib", "1.0.0",
            "fn opt_val() -> Int { return 7; }\n",
            deps='deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["dep:deep"]\n')
    publish(tmp, env, "featlib", "1.0.0",
            'import "pkg:optlib";\n'
            "fn feat_val() -> Int { return opt_val(); }\n",
            deps='optlib = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["optlib/extra"]\n')
    # shared: default enables core, extra enables deep.
    publish(tmp, env, "shared", "1.0.0",
            "fn shared_val() -> Int { return 5; }\n",
            deps='core = { version = "^1.0.0", optional = true }\n'
                 'deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = ["dep:core"]\n'
                  'extra = ["dep:deep"]\n')
    publish(tmp, env, "helper", "1.0.0",
            'import "pkg:deep";\n'
            "fn helper_val() -> Int "
            "{ return deep_val() + 3; }\n",
            deps='deep = "^1.0.0"\n')
    publish(tmp, env, "buildtool", "1.0.0",
            'import "pkg:deep";\n'
            "fn build_val() -> Int { return deep_val(); }\n",
            deps='deep = "^1.0.0"\n')
    publish(tmp, env, "selfapp", "1.0.0",
            "fn self_val() -> Int { return 42; }\n")

    # ---- optional deps pinned, lock --features ----
    make_app(app,
             'optlib = { version = "^1.0.0", optional = true }\n',
             "fn main() -> Int { println(0); return 0; }\n",
             extra='\n[features]\ndefault = []\n'
                   'useopt = ["dep:optlib"]\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("optional dep + transitive optional pinned in lock",
          r.returncode == 0
          and 'optional-dependency = "optlib 1.0.0 ' in lock
          and 'optional-dependency-sha256 = "optlib ' in lock
          and 'optional-dependency = "deep 1.0.0 ' in lock
          and '\ndependency = "optlib' not in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "lock", str(app), "--features", "useopt"],
            env=env)
    check("lock --features validates, lock unchanged",
          r.returncode == 0
          and (app / "yev.lock").read_text() == lock,
          r.stdout + r.stderr)
    r = run([str(YEVC), "lock", str(app), "--features",
             "optlib/extra", "--check"], env=env)
    check("lock --features dep/feat --check up to date",
          r.returncode == 0 and "up to date" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "lock", str(app), "--features", "nosuch"],
            env=env)
    check("lock --features unknown feature refused, lock untouched",
          r.returncode != 0
          and (app / "yev.lock").read_text() == lock,
          r.stdout + r.stderr)
    r = run([str(YEVC), "lock", str(app), "--no-default-features"],
            env=env)
    check("lock --no-default-features same canonical lock",
          r.returncode == 0
          and (app / "yev.lock").read_text() == lock,
          r.stdout + r.stderr)
    r, out, lock2 = build_app(app, env, "--locked")
    check("build --locked without feature, optional pin honoured",
          out is not None and out.stdout == "0\n" and lock2 == lock,
          r.stdout + r.stderr + lock2)
    write(app / "src/main.yev",
          'import "pkg:optlib";\n'
          "fn main() -> Int { println(opt_val()); return 0; }\n")
    # Refresh only the entry hash in the lock; the
    # optional pins must not move.
    r = run([str(YEVC), "lock", str(app)], env=env)
    assert r.returncode == 0, r.stderr
    lock = (app / "yev.lock").read_text()
    assert 'optional-dependency = "optlib 1.0.0 ' in lock, lock
    r, out, lock2 = build_app(app, env, "--features", "useopt",
                              "--locked")
    check("feature build --locked uses optional pin, lock unchanged",
          out is not None and out.stdout == "7\n" and lock2 == lock,
          r.stdout + r.stderr + lock2)
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("unenabled optional invisible to normal build",
          r.returncode != 0, r.stdout + r.stderr)
    # Newer optional version must not move the locked build.
    publish(tmp, env, "optlib", "1.1.0",
            "fn opt_val() -> Int { return 8; }\n",
            deps='deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["dep:deep"]\n')
    r, out, _ = build_app(app, env, "--features", "useopt",
                          "--locked")
    check("optional pin honoured after newer version published",
          out is not None and out.stdout == "7\n",
          r.stdout + r.stderr)
    r = run([str(YEVC), "outdated", str(app), "--json"], env=env)
    rows = json.loads(r.stdout) if r.returncode == 0 else []
    check("outdated --json marks optional row with pinned current",
          any(row["name"] == "optlib" and row["optional"]
              and row["current"] == "1.0.0"
              and row["wanted"] == "1.1.0" for row in rows),
          r.stdout + r.stderr)
    r = run([str(YEVC), "update", str(app), "optlib"], env=env)
    lock = (app / "yev.lock").read_text()
    check("update moves optional pin",
          r.returncode == 0
          and 'optional-dependency = "optlib 1.1.0 ' in lock,
          r.stdout + r.stderr + lock)
    r, out, _ = build_app(app, env, "--features", "useopt",
                          "--locked")
    check("feature build after optional update uses new pin",
          out is not None and out.stdout == "8\n",
          r.stdout + r.stderr)

    # ---- resolver-v2: dev feature must not leak ----
    make_app(app,
             'shared = { version = "^1.0.0", '
             'default-features = false }\n',
             'import "pkg:shared";\n'
             "fn main() -> Int { println(shared_val()); "
             "return 0; }\n",
             dev='shared = { version = "^1.0.0", '
                 'features = ["extra"], '
                 'default-features = false }\n')
    write(app / "tests/use_deep.yev",
          'import "pkg:deep";\n'
          "fn test_deep() -> Bool "
          "{ return deep_val() == 7; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("dev-requested optional pins as dev, not normal",
          r.returncode == 0
          and 'dependency = "shared 1.0.0 ' in lock
          and 'dev-dependency = "deep 1.0.0 ' in lock
          and '\ndependency = "deep' not in lock
          and 'optional-dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r, out, _ = build_app(app, env, "--locked")
    check("normal build ok without dev-enabled optional",
          out is not None and out.stdout == "5\n",
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:deep";\n'
          "fn main() -> Int { println(deep_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("dev feature does not enable optional in normal build",
          r.returncode != 0, r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:shared";\n'
          "fn main() -> Int { println(shared_val()); "
          "return 0; }\n")
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("test build sees dev-enabled optional",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)

    # ---- build-dependencies ----
    make_app(app, 'core = "^1.0.0"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core_value()); "
             "return 0; }\n",
             build='buildtool = "1.0.0"\n',
             extra='\n[target.unix.build-dependencies]\n'
                   'deep = "^1.0.0"\n'
                   '\n[target.windows.build-dependencies]\n'
                   'ghost = "^1.0.0"\n')
    write(app / "tests/use_buildtool.yev",
          'import "pkg:buildtool";\n'
          "fn test_buildtool() -> Bool "
          "{ return build_val() == 7; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("build-deps + target build-deps pinned build-only",
          r.returncode == 0
          and 'build-dependency = "buildtool 1.0.0 ' in lock
          and 'build-dependency-sha256 = "buildtool ' in lock
          and 'build-dependency = "deep 1.0.0 ' in lock
          and "ghost" not in lock,
          r.stdout + r.stderr + lock)
    r, out, _ = build_app(app, env, "--locked")
    check("normal build with build-deps locked",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:buildtool";\n'
          "fn main() -> Int { println(build_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("build-only package invisible to normal build",
          r.returncode != 0, r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { println(core_value()); "
          "return 0; }\n")
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("build-only package invisible to test build",
          r.returncode != 0, r.stdout + r.stderr)
    (app / "tests/use_buildtool.yev").unlink()
    r = run([str(YEVC), "outdated", str(app), "--json"], env=env)
    rows = json.loads(r.stdout) if r.returncode == 0 else []
    check("outdated --json marks build row",
          any(row["name"] == "buildtool" and row["build"]
              and not row["dev"] for row in rows),
          r.stdout + r.stderr)
    publish(tmp, env, "buildtool", "1.1.0",
            'import "pkg:deep";\n'
            "fn build_val() -> Int { return deep_val() + 1; }\n",
            deps='deep = "^1.0.0"\n')
    r = run([str(YEVC), "update", str(app), "buildtool"], env=env)
    lock = (app / "yev.lock").read_text()
    toml = (app / "yev.toml").read_text()
    check("update moves exact build-dependency + build pin",
          r.returncode == 0
          and 'buildtool = "1.1.0"' in toml
          and 'build-dependency = "buildtool 1.1.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r = run([str(YEVC), "vendor", str(app)], env=env)
    check("vendor carries build graph",
          r.returncode == 0
          and (app / "vendor/buildtool/1.1.0").is_dir(),
          r.stdout + r.stderr)
    r = run([str(YEVC), "remove", str(app), "buildtool", "--build"],
            env=env)
    lock = (app / "yev.lock").read_text()
    check("remove --build drops declaration and build pin",
          r.returncode == 0 and "buildtool" not in lock
          and "buildtool" not in (app / "yev.toml").read_text(),
          r.stdout + r.stderr + lock)

    # Build-requested feature must not leak either.
    make_app(app,
             'shared = { version = "^1.0.0", '
             'default-features = false }\n',
             'import "pkg:deep";\n'
             "fn main() -> Int { println(deep_val()); return 0; }\n",
             build='shared = { version = "^1.0.0", '
                   'features = ["extra"], '
                   'default-features = false }\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("build-requested optional pins as build, not normal",
          r.returncode == 0
          and 'build-dependency = "deep 1.0.0 ' in lock
          and '\ndependency = "deep' not in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("build feature does not enable optional in normal build",
          r.returncode != 0, r.stdout + r.stderr)

    # ---- registry dev/build dep on root itself ----
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             dev='selfapp = "^1.0.0"\n',
             name="selfapp", version="0.2.0")
    write(app / "tests/use_self.yev",
          'import "pkg:selfapp";\n'
          "fn test_self() -> Bool "
          "{ return self_val() == 42; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("registry dev-dep on root itself pins dev-only",
          r.returncode == 0
          and 'dev-dependency = "selfapp 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("test imports published root package as dev-dep",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:selfapp";\n'
          "fn main() -> Int { println(self_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("dev self-dep invisible to normal build",
          r.returncode != 0, r.stdout + r.stderr)
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             build='selfapp = "^1.0.0"\n',
             name="selfapp", version="0.2.0")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("registry build-dep on root itself pins build-only",
          r.returncode == 0
          and 'build-dependency = "selfapp 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    make_app(app, 'selfapp = "^1.0.0"\n',
             "fn main() -> Int { println(0); return 0; }\n",
             name="selfapp", version="0.2.0")
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("normal dep on root itself still refused",
          r.returncode != 0 and "itself" in r.stderr,
          r.stdout + r.stderr)

    # ---- workspace.dependencies inheritance ----
    ws = tmp / "ws"
    if ws.exists():
        shutil.rmtree(ws)
    write(ws / "yev.toml",
          '[workspace]\nmembers = ["member"]\n\n'
          '[workspace.dependencies]\n'
          'shared = { version = "^1.0.0", '
          'features = ["extra"], default-features = false }\n'
          'optlib = { version = "^1.0.0", optional = true }\n'
          'helper = "^1.0.0"\n'
          'buildtool = "^1.0.0"\n')
    write(ws / "member/yev.toml",
          '[package]\nname = "member"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'shared = { workspace = true }\n'
          'optlib = { workspace = true }\n\n'
          '[dev-dependencies]\n'
          'helper = { workspace = true }\n\n'
          '[build-dependencies]\n'
          'buildtool = { workspace = true }\n')
    write(ws / "member/src/main.yev",
          'import "pkg:shared";\nimport "pkg:deep";\n'
          "fn main() -> Int "
          "{ println(shared_val() + deep_val()); return 0; }\n")
    r = run([str(YEVC), "lock", str(ws / "member")], env=env)
    lock = (ws / "yev.lock").read_text() \
        if (ws / "yev.lock").exists() else ""
    check("workspace features/default-features inherited",
          r.returncode == 0
          and 'dependency = "shared 1.0.0 ' in lock
          # root feature extra enables deep normally;
          # default-features=false keeps core optional.
          and 'dependency = "deep 1.0.0 ' in lock
          and 'optional-dependency = "core 1.0.0 ' in lock
          and '\ndependency = "core' not in lock,
          r.stdout + r.stderr + lock)
    check("workspace optional/dev/build inheritance",
          'optional-dependency = "optlib 1.1.0 ' in lock
          and 'dev-dependency = "helper 1.0.0 ' in lock
          and 'build-dependency = "buildtool 1.1.0 ' in lock,
          lock)
    r = run([str(YEVC), "build", str(ws / "member"), "--locked"],
            env=env)
    binary = ws / "member/build/member"
    out = run([str(binary)], env=env) \
        if r.returncode == 0 and binary.exists() else None
    check("workspace member builds with inherited features",
          out is not None and out.stdout == "12\n",
          r.stdout + r.stderr)

    # ---- add --path / --rename / --package / --build ----
    pathlib_src = tmp / "pathlib-src"
    write(pathlib_src / "yev.toml",
          '[package]\nname = "pathlib"\nversion = "1.0.0"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n')
    write(pathlib_src / "src/lib.yev",
          "fn path_val() -> Int { return 11; }\n")
    make_app(app, "",
             'import "pkg:pathlib";\n'
             "fn main() -> Int { println(path_val()); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "--path",
             str(pathlib_src)], env=env, cwd=str(tmp))
    toml = (app / "yev.toml").read_text()
    check("add --path infers name, stores relative path",
          r.returncode == 0
          and 'pathlib = { path = "../pathlib-src" }' in toml,
          r.stdout + r.stderr + toml)
    r, out, _ = build_app(app, env, "--locked")
    check("add --path dependency builds",
          out is not None and out.stdout == "11\n",
          r.stdout + r.stderr)
    make_app(app, "",
             'import "pkg:palias";\n'
             "fn main() -> Int { println(path_val()); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "palias", "--path",
             "../pathlib-src"], env=env, cwd=str(app))
    toml = (app / "yev.toml").read_text()
    check("add alias --path renames to path package",
          r.returncode == 0
          and 'palias = { package = "pathlib", '
              'path = "../pathlib-src" }' in toml,
          r.stdout + r.stderr + toml)
    r, out, _ = build_app(app, env, "--locked")
    check("renamed path dependency builds",
          out is not None and out.stdout == "11\n",
          r.stdout + r.stderr)
    make_app(app, "",
             'import "pkg:core1";\n'
             "fn main() -> Int { println(core_value()); "
             "return 0; }\n")
    r = run([str(YEVC), "add", str(app), "core", "^1.0.0",
             "--rename", "core1"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --rename writes package rename + real pin",
          r.returncode == 0
          and 'core1 = { version = "^1.0.0", '
              'package = "core" }' in toml
          and 'dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r, out, _ = build_app(app, env, "--locked")
    check("renamed registry dependency builds",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)
    make_app(app, "",
             'import "pkg:core2";\n'
             "fn main() -> Int { println(core_value()); "
             "return 0; }\n")
    r = run([str(YEVC), "add", str(app), "core2", "^2.0.0",
             "--package", "core"], env=env)
    toml = (app / "yev.toml").read_text()
    check("add --package form writes rename",
          r.returncode == 0
          and 'core2 = { version = "^2.0.0", '
              'package = "core" }' in toml,
          r.stdout + r.stderr + toml)
    r, out, _ = build_app(app, env, "--locked")
    check("add --package dependency builds",
          out is not None and out.stdout == "2\n",
          r.stdout + r.stderr)
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "buildtool", "--build"],
            env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --build writes section + build pin",
          r.returncode == 0
          and "[build-dependencies]" in toml
          and 'build-dependency = "buildtool 1.1.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r = run([str(YEVC), "add", str(app), "helper", "--dev",
             "--path", str(pathlib_src)], env=env)
    check("add --dev --path with mismatched name renames",
          r.returncode == 0
          and 'helper = { package = "pathlib", '
              'path = "../pathlib-src" }'
              in (app / "yev.toml").read_text(),
          r.stdout + r.stderr + (app / "yev.toml").read_text())

    # ---- SBOM / audit include dev graph marked ----
    make_app(app, 'core = "^1.0.0"\n'
                  'optlib = { version = "^1.0.0", '
                  'optional = true }\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core_value()); "
             "return 0; }\n",
             dev='helper = "^1.0.0"\n',
             build='buildtool = "^1.0.0"\n',
             extra='\n[features]\ndefault = []\n'
                   'useopt = ["dep:optlib"]\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    assert r.returncode == 0, r.stderr
    r = run([str(YEVC), "sbom", str(app)], env=env)
    sbom = json.loads(r.stdout) if r.returncode == 0 else {}
    scopes = {}
    for comp in sbom.get("components", []):
        for prop in comp.get("properties", []):
            if prop.get("name") == "yev:scope":
                scopes[comp["name"]] = prop["value"]
    check("sbom cyclonedx includes dev/build/optional marked",
          scopes.get("core") == "normal"
          and scopes.get("helper") == "dev"
          and scopes.get("buildtool") == "build"
          and scopes.get("optlib") == "optional",
          r.stdout + r.stderr)
    r = run([str(YEVC), "sbom", str(app), "--format", "spdx"],
            env=env)
    spdx = json.loads(r.stdout) if r.returncode == 0 else {}
    comments = {pkg["name"]: pkg.get("comment", "")
                for pkg in spdx.get("packages", [])}
    check("sbom spdx marks scopes",
          comments.get("helper") == "yev:scope=dev"
          and comments.get("buildtool") == "yev:scope=build"
          and comments.get("optlib") == "yev:scope=optional"
          and comments.get("core") == "yev:scope=normal",
          r.stdout + r.stderr)
    r = run([str(YEVC), "audit", str(app)], env=env)
    check("audit includes dev/build/optional marked + counts",
          r.returncode == 0
          and "1 normal, 2 dev, 1 build, 1 optional" in r.stdout
          and "dev dependency `helper" in r.stdout
          and "build dependency `buildtool" in r.stdout
          and "optional dependency `optlib" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "audit", str(app), "--json"], env=env)
    audit = json.loads(r.stdout) if r.returncode == 0 else {}
    check("audit --json per-scope counts",
          audit.get("normal") == 1 and audit.get("dev") == 2
          and audit.get("build") == 1
          and audit.get("optional") == 1,
          r.stdout + r.stderr)
    # Audit drift: dropping a dev pin is drift, not ignored.
    lock_path = app / "yev.lock"
    kept = [line for line in lock_path.read_text().splitlines()
            if not line.startswith("dev-dependency")]
    lock_path.write_text("\n".join(kept) + "\n")
    r = run([str(YEVC), "audit", str(app)], env=env)
    check("audit reports missing dev pin as drift",
          r.returncode != 0 and "lockfile-drift" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "vendor", str(app)], env=env)
    check("vendor carries dev/build/optional graph",
          r.returncode == 0
          and (app / "vendor/helper/1.0.0").is_dir()
          and (app / "vendor/buildtool/1.1.0").is_dir()
          and (app / "vendor/optlib/1.1.0").is_dir(),
          r.stdout + r.stderr)

    # ---- remove re-marks across kinds ----
    make_app(app, 'core = "^1.0.0"\n',
             "fn main() -> Int { println(0); return 0; }\n",
             dev='core = "^1.0.0"\n',
             build='core = "^1.0.0"\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    assert r.returncode == 0, r.stderr
    r = run([str(YEVC), "remove", str(app), "core"], env=env)
    lock = (app / "yev.lock").read_text()
    check("remove normal re-marks pin dev",
          r.returncode == 0
          and 'dev-dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "remove", str(app), "core", "--dev"],
            env=env)
    lock = (app / "yev.lock").read_text()
    check("remove dev re-marks pin build",
          r.returncode == 0
          and 'build-dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "remove", str(app), "core", "--build"],
            env=env)
    lock = (app / "yev.lock").read_text()
    check("remove build drops pin entirely",
          r.returncode == 0 and '"core 1.0.0' not in lock,
          r.stdout + r.stderr + lock)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
