#!/usr/bin/env python3
"""Closure batch 21 track B checks (stage 9 only).

- Dev-dependencies are written to yev.lock as
  `dev-dependency` pins (transitive dev-only packages
  included), honoured by `build/test --locked`, kept
  out of normal builds, and moved by `update`.
- Plain-importing two versions of one package no
  longer collides on declaration names: the first
  plain copy keeps the plain names, a renamed second
  copy is reached as `alias::name`, and a transitive
  second copy binds its importer's own references.
- Features can be requested on a dependency from the
  CLI: `build/test/run --features dep/feature`
  (strong and weak) and persisted with
  `add --features a,b [--dev] [--optional]`.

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


def make_app(app, deps, main, extra="", dev=""):
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    if (app / "build").exists():
        shutil.rmtree(app / "build")
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n' + deps
          + ("\n[dev-dependencies]\n" + dev if dev else "")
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
    scratch = ROOT / "target" / "check-tmp" / "closure21-b"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    # ---- fixture packages ----
    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        publish(tmp, env, "core", version,
                f"const CORE_TAG: Int = {value};\n"
                "struct CoreBox { v: Int }\n"
                f"fn core_value() -> Int {{ return {value}; }}\n"
                f"fn core_box() -> CoreBox "
                f"{{ return CoreBox {{ v: {value} }}; }}\n")
        publish(tmp, env, "wrap", version,
                'import "pkg:core";\n'
                "fn wrap_val() -> Int "
                "{ return core_value() + 10; }\n",
                deps=f'core = "^{value}.0.0"\n')
    for mid, value in (("mid1", 1), ("mid2", 2), ("mid3", 2)):
        publish(tmp, env, mid, "1.0.0",
                'import "pkg:core";\n'
                f"fn {mid}_val() -> Int "
                "{ return core_value(); }\n",
                deps=f'core = "^{value}.0.0"\n')
    publish(tmp, env, "deep", "1.0.0",
            "fn deep_val() -> Int { return 7; }\n")
    publish(tmp, env, "helper", "1.0.0",
            'import "pkg:deep";\n'
            "fn helper_val() -> Int "
            "{ return deep_val() + 3; }\n",
            deps='deep = "^1.0.0"\n')
    publish(tmp, env, "optlib", "1.0.0",
            'import "pkg:deep";\n'
            "fn opt_val() -> Int { return deep_val(); }\n",
            deps='deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["dep:deep"]\n')
    publish(tmp, env, "featlib", "1.0.0",
            'import "pkg:optlib";\n'
            "fn feat_val() -> Int { return opt_val(); }\n",
            deps='optlib = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["optlib/extra"]\n'
                  'weakonly = ["optlib?/extra"]\n')

    # ---- dev-dependencies in yev.lock ----
    make_app(app, 'core = "^1.0.0"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core_value()); "
             "return 0; }\n",
             dev='helper = "^1.0.0"\n')
    write(app / "tests/use_helper.yev",
          'import "pkg:helper";\nimport "pkg:core";\n'
          "fn test_helper() -> Bool "
          "{ return helper_val() == 10 && core_value() == 1; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("dev lock pins dev-dependency + transitive dev-only",
          r.returncode == 0
          and 'dependency = "core 1.0.0 ' in lock
          and 'dev-dependency = "helper 1.0.0 ' in lock
          and 'dev-dependency-sha256 = "helper ' in lock
          and 'dev-dependency = "deep 1.0.0 ' in lock
          and '\ndependency = "helper' not in lock
          and '\ndependency = "deep' not in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "lock", str(app), "--check"], env=env)
    check("dev lock --check up to date",
          r.returncode == 0 and "up to date" in r.stdout,
          r.stdout + r.stderr)
    r, out, lock2 = build_app(app, env, "--locked")
    check("dev build --locked honours dev pins, runs normal graph",
          out is not None and out.stdout == "1\n" and lock2 == lock,
          r.stdout + r.stderr + lock2)
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("dev test --locked uses pinned dev-dependency",
          r.returncode == 0 and "1/1 tests passed" in r.stdout
          and (app / "yev.lock").read_text() == lock,
          r.stdout + r.stderr)
    # A normal build still cannot import the dev-only package.
    write(app / "src/main.yev",
          'import "pkg:helper";\n'
          "fn main() -> Int { println(helper_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("dev-only package invisible to normal build",
          r.returncode != 0 and "helper" in r.stderr,
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { println(core_value()); return 0; }\n")

    # A newer dev version does not move a locked build/test.
    publish(tmp, env, "helper", "1.1.0",
            'import "pkg:deep";\n'
            "fn helper_val() -> Int "
            "{ return deep_val() + 4; }\n",
            deps='deep = "^1.0.0"\n')
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("dev pin honoured after newer dev version published",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "outdated", str(app)], env=env)
    check("outdated lists dev-dependency marked (dev)",
          r.returncode == 0 and "helper" in r.stdout
          and "(dev)" in r.stdout and "1.1.0" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "outdated", str(app), "--json"], env=env)
    rows = json.loads(r.stdout) if r.returncode == 0 else []
    check("outdated --json marks dev row",
          any(row["name"] == "helper" and row["dev"]
              and row["current"] == "1.0.0"
              and row["wanted"] == "1.1.0" for row in rows)
          and any(row["name"] == "core" and not row["dev"]
                  for row in rows),
          r.stdout + r.stderr)
    r = run([str(YEVC), "update", str(app), "helper"], env=env)
    lock = (app / "yev.lock").read_text()
    check("update <dev-dep> moves the dev pin only",
          r.returncode == 0
          and 'dev-dependency = "helper 1.1.0 ' in lock
          and 'dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    write(app / "tests/use_helper.yev",
          'import "pkg:helper";\nimport "pkg:core";\n'
          "fn test_helper() -> Bool "
          "{ return helper_val() == 11 && core_value() == 1; }\n")
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("dev test after update uses new dev version",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)

    # Adding a dev-dependency makes --locked stale by name.
    toml = (app / "yev.toml").read_text()
    write(app / "yev.toml", toml + 'featlib = "^1.0.0"\n')
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("build --locked stale when dev-dependency added",
          r.returncode != 0 and "stale" in r.stderr
          and "featlib" in r.stderr,
          r.stdout + r.stderr)
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("lock refresh pins new dev-dependency, not its optional",
          r.returncode == 0
          and 'dev-dependency = "featlib 1.0.0 ' in lock
          and "optlib" not in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "remove", str(app), "featlib", "--dev"],
            env=env)
    lock = (app / "yev.lock").read_text()
    check("remove --dev drops declaration and dev pin",
          r.returncode == 0 and "featlib" not in lock
          and "featlib" not in (app / "yev.toml").read_text(),
          r.stdout + r.stderr + lock)
    r, out, _ = build_app(app, env, "--locked")
    check("build --locked after remove --dev",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)

    # Vendor carries the dev graph for offline tests.
    r = run([str(YEVC), "vendor", str(app)], env=env)
    check("vendor includes dev-dependency graph",
          r.returncode == 0
          and (app / "vendor/helper/1.1.0/src/lib.yev").exists()
          and (app / "vendor/deep/1.0.0/src/lib.yev").exists()
          and (app / "vendor/core/1.0.0/src/lib.yev").exists(),
          r.stdout + r.stderr)
    shutil.rmtree(app / "vendor")

    # Workspace: member dev-dependencies pin in the shared lock.
    ws = tmp / "ws"
    write(ws / "yev.toml", '[workspace]\nmembers = ["member"]\n')
    member = ws / "member"
    write(member / "yev.toml",
          '[package]\nname = "member"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core = "^1.0.0"\n\n[dev-dependencies]\n'
          'helper = "^1.0.0"\n')
    write(member / "src/main.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { println(core_value()); return 0; }\n")
    write(member / "tests/t.yev",
          'import "pkg:helper";\n'
          "fn test_h() -> Bool { return helper_val() == 11; }\n")
    r = run([str(YEVC), "lock", str(member)], env=env)
    lock = (ws / "yev.lock").read_text() \
        if (ws / "yev.lock").exists() else ""
    check("workspace member dev-deps pin in shared lock",
          r.returncode == 0
          and 'member = "member 0.1.0"' in lock
          and 'dev-dependency = "helper 1.1.0 ' in lock
          and 'dependency = "core 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "test", str(member), "--locked"], env=env)
    check("workspace member test --locked",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)

    # ---- two versions plain-imported ----
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'core2 = { package = "core", version = "^2.0.0" }\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             "fn main() -> Int {\n"
             "    let b: core2::CoreBox = core2::core_box();\n"
             "    println(core_value());\n"
             "    println(core2::core_value());\n"
             "    println(CORE_TAG + core2::CORE_TAG);\n"
             "    println(core_box().v + b.v);\n"
             "    return 0;\n}\n")
    if (app / "tests").exists():
        shutil.rmtree(app / "tests")
    r, out, lock = build_app(app, env)
    check("plain import two versions: first plain, second alias::",
          out is not None and out.stdout == "1\n2\n3\n3\n"
          and 'dependency = "core 1.0.0 ' in lock
          and 'dependency = "core 2.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    # Reverse order: the other version keeps plain names.
    write(app / "src/main.yev",
          'import "pkg:core2";\nimport "pkg:core1";\n'
          "fn main() -> Int { println(core_value()); "
          "println(core1::core_value()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("plain import two versions reversed order",
          out is not None and out.stdout == "2\n1\n",
          r.stdout + r.stderr)
    # Transitive: each importer plain-imports its own core.
    make_app(app, 'mid1 = "^1.0.0"\nmid2 = "^1.0.0"\nmid3 = "^1.0.0"\n',
             'import "pkg:mid1";\nimport "pkg:mid2";\n'
             'import "pkg:mid3";\n'
             "fn main() -> Int { println(mid1_val()); "
             "println(mid2_val()); println(mid3_val()); "
             "return 0; }\n")
    r, out, lock = build_app(app, env)
    check("transitive plain two versions bind per importer",
          out is not None and out.stdout == "1\n2\n2\n",
          r.stdout + r.stderr + lock)
    # Renamed wrap versions whose own plain core imports collide.
    make_app(app,
             'wrap1 = { package = "wrap", version = "^1.0.0" }\n'
             'wrap2 = { package = "wrap", version = "^2.0.0" }\n',
             'import "pkg:wrap1";\nimport "pkg:wrap2";\n'
             "fn main() -> Int { println(wrap_val()); "
             "println(wrap2::wrap_val()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("plain two versions nested through renamed deps",
          out is not None and out.stdout == "11\n12\n",
          r.stdout + r.stderr)
    # Single-version behaviour unchanged (plain + alias).
    make_app(app, 'core = "^1.0.0"\n',
             'import "pkg:core";\nimport "pkg:core" as c1;\n'
             "fn main() -> Int { println(core_value()); "
             "println(c1::core_value()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("single-version plain + alias import unchanged",
          out is not None and out.stdout == "1\n1\n",
          r.stdout + r.stderr)

    # ---- CLI feature requests on a dependency ----
    make_app(app, 'featlib = "^1.0.0"\n',
             'import "pkg:featlib";\n'
             "fn main() -> Int { println(feat_val()); return 0; }\n")
    r, out, lock = build_app(app, env, "--features", "featlib/extra")
    check("build --features dep/feature",
          out is not None and out.stdout == "7\n"
          and 'dependency = "optlib 1.0.0 ' in lock
          and 'dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "run", str(app),
             "--features", "featlib/extra"], env=env)
    check("run --features dep/feature",
          r.returncode == 0 and r.stdout == "7\n",
          r.stdout + r.stderr)
    write(app / "tests/feat.yev",
          'import "pkg:featlib";\n'
          "fn test_feat() -> Bool { return feat_val() == 7; }\n")
    r = run([str(YEVC), "test", str(app),
             "--features", "featlib/extra"], env=env)
    check("test --features dep/feature",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    shutil.rmtree(app / "tests")
    # Weak CLI request alone enables nothing.
    make_app(app, 'optlib = { version = "^1.0.0", optional = true }\n',
             "fn main() -> Int { println(0); return 0; }\n",
             extra='\n[features]\ndefault = []\n')
    r, out, lock = build_app(app, env, "--features", "optlib?/extra")
    check("build --features weak dep?/feature enables nothing",
          out is not None and out.stdout == "0\n"
          and "optlib" not in lock and "deep" not in lock,
          r.stdout + r.stderr + lock)
    write(app / "src/main.yev",
          'import "pkg:optlib";\n'
          "fn main() -> Int { println(opt_val()); return 0; }\n")
    r, out, lock = build_app(app, env, "--features", "optlib/extra")
    check("build --features strong dep/feature enables optional",
          out is not None and out.stdout == "7\n"
          and 'dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "build", str(app),
             "--features", "nope/extra"], env=env)
    check("CLI dep/feature unknown dependency refused by name",
          r.returncode != 0 and "nope" in r.stderr,
          r.stdout + r.stderr)
    # Feature request on a dev-dependency from the CLI.
    make_app(app, "", "fn main() -> Int { println(0); return 0; }\n",
             dev='featlib = "^1.0.0"\n')
    write(app / "tests/feat.yev",
          'import "pkg:featlib";\n'
          "fn test_feat() -> Bool { return feat_val() == 7; }\n")
    r = run([str(YEVC), "test", str(app),
             "--features", "featlib/extra"], env=env)
    lock = (app / "yev.lock").read_text()
    check("test --features devdep/feature pins dev graph",
          r.returncode == 0 and "1/1 tests passed" in r.stdout
          and 'dev-dependency = "featlib 1.0.0 ' in lock
          and 'dev-dependency = "optlib 1.0.0 ' in lock
          and 'dev-dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    shutil.rmtree(app / "tests")

    # ---- add --features / --dev / --optional ----
    make_app(app, "",
             'import "pkg:featlib";\n'
             "fn main() -> Int { println(feat_val()); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "featlib",
             "--features", "extra"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --features persists request + pins transitive",
          r.returncode == 0
          and 'featlib = { version = "^1.0.0", '
              'features = ["extra"] }' in toml
          and 'dependency = "optlib 1.0.0 ' in lock
          and 'dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r, out, _ = build_app(app, env, "--locked")
    check("add --features build --locked runs",
          out is not None and out.stdout == "7\n",
          r.stdout + r.stderr)
    # Unknown feature refuses before writing anything.
    before_toml = (app / "yev.toml").read_text()
    before_lock = (app / "yev.lock").read_text()
    r = run([str(YEVC), "add", str(app), "core",
             "--features", "nope"], env=env)
    check("add --features unknown feature refused, files untouched",
          r.returncode != 0 and "nope" in r.stderr
          and (app / "yev.toml").read_text() == before_toml
          and (app / "yev.lock").read_text() == before_lock,
          r.stdout + r.stderr)
    # add --dev with features.
    make_app(app, "", "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "optlib", "--dev",
             "--features", "extra"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --dev --features pins dev graph",
          r.returncode == 0 and "[dev-dependencies]" in toml
          and 'features = ["extra"]' in toml
          and 'dev-dependency = "optlib 1.0.0 ' in lock
          and 'dev-dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    write(app / "tests/opt.yev",
          'import "pkg:optlib";\n'
          "fn test_opt() -> Bool { return opt_val() == 7; }\n")
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("add --dev --features test --locked",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    shutil.rmtree(app / "tests")
    # add --optional: not pinned until a feature enables it.
    make_app(app, "",
             'import "pkg:deep";\n'
             "fn main() -> Int { println(deep_val()); return 0; }\n")
    r = run([str(YEVC), "add", str(app), "deep", "--optional"],
            env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --optional not pinned while disabled",
          r.returncode == 0 and "optional = true" in toml
          and "deep" not in lock,
          r.stdout + r.stderr + toml + lock)
    r, out, lock = build_app(app, env, "--features", "deep")
    check("add --optional enabled by CLI implicit feature",
          out is not None and out.stdout == "7\n"
          and 'dependency = "deep 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)

    # Example runs.
    example = ROOT / "examples" / "closure21_b.yev"
    r = run([str(YEVC), "run", str(example)], env=env, cwd=tmp)
    check("example closure21_b runs",
          r.returncode == 0 and "dev-dependency" in r.stdout
          and "core2::core_value" in r.stdout,
          r.stdout + r.stderr)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
