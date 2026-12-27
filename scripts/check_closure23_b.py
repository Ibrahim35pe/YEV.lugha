#!/usr/bin/env python3
"""Closure batch 23 track B checks (stage 9 only).

- Non-host target dependencies (normal/dev/build,
  optional or not, root and transitive) pin in
  yev.lock for all platforms, cargo-style, and stay
  invisible to builds/tests on this host; vendor /
  SBOM / audit / outdated / update / remove / add
  cover them.
- Build scripts (spec §15.2 scripts/plugins, §14.2,
  §15.3): `[package] build` / `[build] script` /
  `[scripts] build` is a YEV program importing
  `[build-dependencies]`; it runs only with explicit
  approval, cleared environment, output directory,
  timeout, and declared `[build] permissions`.
- A workspace-inherited optional dependency can be
  named by a member `[features]` entry without the
  member declaring it optional; naming a
  root-non-optional inherited dependency refuses.
  Target-section `{ workspace = true }` inherits too.
- SBOM dependency edges are keyed by resolved
  (name, version, scope), not by name alone.
- Dev-dependencies of non-root packages never
  participate (cargo's rule, declared).

Local registry fixture only; sequential; scratch
under target/check-tmp. No new std units. Blocked
tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) untouched; phone proof last.
"""
import json
import os
import socket
import time
import urllib.request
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
    full_env.pop("YEV_ALLOW_BUILD_SCRIPTS", None)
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


def make_app(app, deps, main, extra="", dev="", build="",
             name="app", version="0.1.0", package_extra=""):
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    for sub in ("build", "vendor", "tests"):
        if (app / sub).exists():
            shutil.rmtree(app / sub)
    if (app / "build.yev").exists():
        (app / "build.yev").unlink()
    write(app / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/main.yev"\n' + package_extra
          + '\n[dependencies]\n' + deps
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
    scratch = ROOT / "target" / "check-tmp" / "closure23-b"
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
    publish(tmp, env, "winlib", "1.0.0",
            'import "pkg:deep";\n'
            "fn win_val() -> Int { return deep_val(); }\n",
            deps='deep = "^1.0.0"\n')
    publish(tmp, env, "windev", "1.0.0",
            "fn windev_val() -> Int { return 3; }\n")
    publish(tmp, env, "winbuild", "1.0.0",
            "fn winbuild_val() -> Int { return 4; }\n")
    publish(tmp, env, "optwin", "1.0.0",
            "fn optwin_val() -> Int { return 5; }\n")
    publish(tmp, env, "ghost", "1.0.0",
            "fn ghost_val() -> Int { return 6; }\n")
    publish(tmp, env, "optlib", "1.0.0",
            "fn opt_val() -> Int { return 7; }\n")
    publish(tmp, env, "helper", "1.0.0",
            "fn helper_val() -> Int { return 9; }\n")
    publish(tmp, env, "buildtool", "1.0.0",
            "fn build_val() -> Int { return 41; }\n")
    # platlib: non-host target dep + a dev-dep that
    # must never participate for consumers.
    publish(tmp, env, "platlib", "1.0.0",
            "fn plat_val() -> Int { return 10; }\n",
            extra='\n[target.windows.dependencies]\n'
                  'winlib = "^1.0.0"\n'
                  '\n[dev-dependencies]\n'
                  'windev = "^1.0.0"\n'
                  '\n[target.windows.build-dependencies]\n'
                  'winbuild = "^1.0.0"\n')
    publish(tmp, env, "usescore1", "1.0.0",
            'import "pkg:core";\n'
            "fn uses1_val() -> Int { return core_value(); }\n",
            deps='core = "^1.0.0"\n')
    publish(tmp, env, "usescore2", "1.0.0",
            'import "pkg:core";\n'
            "fn uses2_val() -> Int { return core_value(); }\n",
            deps='core = "^2.0.0"\n')

    # ---- non-host target deps pin for all platforms ----
    make_app(app, 'core = "^1.0.0"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core_value()); return 0; }\n",
             extra='\n[target.windows.dependencies]\n'
                   'winlib = "1.0.0"\n'
                   'optwin = { version = "^1.0.0", optional = true }\n'
                   '\n[target.windows.dev-dependencies]\n'
                   'windev = "^1.0.0"\n'
                   '\n[target.windows.build-dependencies]\n'
                   'winbuild = "^1.0.0"\n'
                   '\n[features]\ndefault = []\n'
                   'usewin = ["dep:optwin"]\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("non-host target normal/dev/build/optional pinned",
          r.returncode == 0
          and 'dependency = "winlib 1.0.0 ' in lock
          and 'dependency = "deep 1.0.0 ' in lock
          and 'dev-dependency = "windev 1.0.0 ' in lock
          and 'build-dependency = "winbuild 1.0.0 ' in lock
          and 'optional-dependency = "optwin 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    r, out, lock2 = build_app(app, env, "--locked")
    check("host build --locked with target pins, lock unchanged",
          out is not None and out.stdout == "1\n" and lock2 == lock,
          r.stdout + r.stderr + lock2)
    write(app / "src/main.yev",
          'import "pkg:winlib";\n'
          "fn main() -> Int { println(win_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check("non-host target package invisible to host build",
          r.returncode != 0, r.stdout + r.stderr)
    write(app / "src/main.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { println(core_value()); return 0; }\n")
    write(app / "tests/use_windev.yev",
          'import "pkg:windev";\n'
          "fn test_windev() -> Bool { return windev_val() == 3; }\n")
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("non-host target dev package invisible to host test",
          r.returncode != 0, r.stdout + r.stderr)
    (app / "tests/use_windev.yev").unlink()
    r = run([str(YEVC), "vendor", str(app)], env=env)
    check("vendor carries non-host target graph",
          r.returncode == 0
          and (app / "vendor/winlib/1.0.0").is_dir()
          and (app / "vendor/windev/1.0.0").is_dir()
          and (app / "vendor/winbuild/1.0.0").is_dir()
          and (app / "vendor/optwin/1.0.0").is_dir(),
          r.stdout + r.stderr)
    r = run([str(YEVC), "sbom", str(app)], env=env)
    sbom = json.loads(r.stdout) if r.returncode == 0 else {}
    scopes = {}
    for comp in sbom.get("components", []):
        for prop in comp.get("properties", []):
            if prop.get("name") == "yev:scope":
                scopes[comp["name"]] = prop["value"]
    check("sbom marks target scopes",
          scopes.get("winlib") == "target-normal"
          and scopes.get("windev") == "target-dev"
          and scopes.get("winbuild") == "target-build"
          and scopes.get("optwin") == "target-optional"
          and scopes.get("core") == "normal",
          r.stdout + r.stderr)
    r = run([str(YEVC), "audit", str(app), "--json"], env=env)
    audit = json.loads(r.stdout) if r.returncode == 0 else {}
    check("audit counts target-only pins",
          audit.get("target", 0) >= 4
          and any("target-normal dependency `winlib" in f["message"]
                  for f in audit.get("findings", [])),
          r.stdout + r.stderr)
    r = run([str(YEVC), "outdated", str(app), "--json"], env=env)
    rows = json.loads(r.stdout) if r.returncode == 0 else []
    check("outdated marks target rows with pinned current",
          any(row["name"] == "winlib" and row["target"]
              and row["current"] == "1.0.0" for row in rows)
          and any(row["name"] == "windev" and row["target"]
                  and row["dev"] for row in rows),
          r.stdout + r.stderr)
    # Vendor is an offline source replacement: it
    # shadows the registry for update/outdated, so
    # remove it before checking update against the
    # registry (cargo behaves the same with vendored
    # sources configured).
    shutil.rmtree(app / "vendor")
    publish(tmp, env, "winlib", "1.1.0",
            'import "pkg:deep";\n'
            "fn win_val() -> Int { return deep_val() + 1; }\n",
            deps='deep = "^1.0.0"\n')
    r = run([str(YEVC), "update", str(app), "winlib"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("update rewrites exact target declaration + pin",
          r.returncode == 0
          and 'winlib = "1.1.0"' in toml
          and "[target.windows.dependencies]" in toml
          and 'dependency = "winlib 1.1.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r = run([str(YEVC), "remove", str(app), "windev"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("remove target-only dev declaration + pin",
          r.returncode == 0 and "windev" not in toml
          and "windev" not in lock,
          r.stdout + r.stderr + toml + lock)
    r = run([str(YEVC), "add", str(app), "ghost", "--target",
             "windows"], env=env)
    toml = (app / "yev.toml").read_text()
    lock = (app / "yev.lock").read_text()
    check("add --target writes target section + pin",
          r.returncode == 0
          and 'ghost = "^1.0.0"' in toml
          and 'dependency = "ghost 1.0.0 ' in lock,
          r.stdout + r.stderr + toml + lock)
    r = run([str(YEVC), "add", str(app), "ghost", "--target",
             "plan9"], env=env)
    check("add --target unknown target refused",
          r.returncode != 0, r.stdout + r.stderr)
    r = run([str(YEVC), "add", str(app), "winbuild", "--dev",
             "--target", "cfg(windows)"], env=env)
    toml = (app / "yev.toml").read_text()
    check("add --dev --target cfg(...) writes quoted section",
          r.returncode == 0
          and "[target.'cfg(windows)'.dev-dependencies]" in toml,
          r.stdout + r.stderr + toml)

    # Transitive non-host target deps pin; non-root
    # dev-deps never participate (cargo's rule).
    make_app(app, 'platlib = "^1.0.0"\n',
             'import "pkg:platlib";\n'
             "fn main() -> Int { println(plat_val()); return 0; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text()
    check("transitive target normal/build pinned",
          r.returncode == 0
          and 'dependency = "winlib 1.1.0 ' in lock
          and 'build-dependency = "winbuild 1.0.0 ' in lock,
          r.stdout + r.stderr + lock)
    check("non-root dev-deps never participate (cargo rule)",
          "windev" not in lock, lock)
    r, out, _ = build_app(app, env, "--locked")
    check("host build with transitive target pins",
          out is not None and out.stdout == "10\n",
          r.stdout + r.stderr)

    # ---- SBOM edges version/scope-keyed ----
    make_app(app, 'usescore1 = "^1.0.0"\nusescore2 = "^1.0.0"\n',
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    assert r.returncode == 0, r.stderr
    r = run([str(YEVC), "sbom", str(app)], env=env)
    sbom = json.loads(r.stdout) if r.returncode == 0 else {}
    deps_map = {entry["ref"]: entry.get("dependsOn", [])
                for entry in sbom.get("dependencies", [])}
    check("sbom cyclonedx edges point at resolved versions",
          deps_map.get("pkg:yev/usescore1@1.0.0")
          == ["pkg:yev/core@1.0.0"]
          and deps_map.get("pkg:yev/usescore2@1.0.0")
          == ["pkg:yev/core@2.0.0"],
          r.stdout + r.stderr)
    r = run([str(YEVC), "sbom", str(app), "--format", "spdx"],
            env=env)
    spdx = json.loads(r.stdout) if r.returncode == 0 else {}
    rels = {(rel["spdxElementId"], rel["relatedSpdxElement"])
            for rel in spdx.get("relationships", [])}
    check("sbom spdx edges point at resolved versions",
          ("SPDXRef-Package-usescore1",
           "SPDXRef-Package-core-1-0-0-normal") in rels
          and ("SPDXRef-Package-usescore2",
               "SPDXRef-Package-core-2-0-0-normal") in rels,
          r.stdout + r.stderr)

    # ---- workspace-inherited optional named by feature ----
    ws = tmp / "ws"
    if ws.exists():
        shutil.rmtree(ws)
    write(ws / "yev.toml",
          '[workspace]\nmembers = ["member"]\n\n'
          '[workspace.dependencies]\n'
          'optlib = { version = "^1.0.0", optional = true }\n'
          'winlib = "^1.0.0"\n')
    write(ws / "member/yev.toml",
          '[package]\nname = "member"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'optlib = { workspace = true }\n\n'
          '[target.windows.dependencies]\n'
          'winlib = { workspace = true }\n\n'
          '[features]\ndefault = []\n'
          'useopt = ["dep:optlib"]\n')
    write(ws / "member/src/main.yev",
          'import "pkg:optlib";\n'
          "fn main() -> Int { println(opt_val()); return 0; }\n")
    r = run([str(YEVC), "lock", str(ws / "member")], env=env)
    lock = (ws / "yev.lock").read_text() \
        if (ws / "yev.lock").exists() else ""
    check("member feature names inherited optional; target inherits",
          r.returncode == 0
          and 'optional-dependency = "optlib 1.0.0 ' in lock
          and 'dependency = "winlib 1.1.0 ' in lock,
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "build", str(ws / "member"),
             "--features", "useopt", "--locked"], env=env)
    binary = ws / "member/build/member"
    out = run([str(binary)], env=env) \
        if r.returncode == 0 and binary.exists() else None
    check("feature build imports inherited optional",
          out is not None and out.stdout == "7\n",
          r.stdout + r.stderr)
    r = run([str(YEVC), "build", str(ws / "member"), "--locked"],
            env=env)
    check("inherited optional invisible without feature",
          r.returncode != 0, r.stdout + r.stderr)
    # Feature naming a root-non-optional inherited dep refuses.
    write(ws / "yev.toml",
          '[workspace]\nmembers = ["member"]\n\n'
          '[workspace.dependencies]\n'
          'helper = "^1.0.0"\n')
    write(ws / "member/yev.toml",
          '[package]\nname = "member"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'helper = { workspace = true }\n\n'
          '[features]\ndefault = []\nbad = ["helper"]\n')
    write(ws / "member/src/main.yev",
          "fn main() -> Int { println(0); return 0; }\n")
    if (ws / "yev.lock").exists():
        (ws / "yev.lock").unlink()
    r = run([str(YEVC), "lock", str(ws / "member")], env=env)
    check("feature naming root-non-optional inherited dep refused",
          r.returncode != 0 and "helper" in r.stderr,
          r.stdout + r.stderr)
    # workspace = true outside a workspace refuses.
    make_app(app, 'optlib = { workspace = true }\n',
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("workspace=true outside workspace refused by name",
          r.returncode != 0 and "workspace" in r.stderr,
          r.stdout + r.stderr)

    # Publishing a workspace member rewrites inherited
    # declarations explicit in the published copy.
    ws2 = tmp / "ws2"
    if ws2.exists():
        shutil.rmtree(ws2)
    write(ws2 / "yev.toml",
          '[workspace]\nmembers = ["member"]\n\n'
          '[workspace.dependencies]\n'
          'optlib = { version = "^1.0.0", optional = true }\n')
    write(ws2 / "member/yev.toml",
          '[package]\nname = "memberlib"\nversion = "0.1.0"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n'
          'optlib = { workspace = true }\n\n'
          '[features]\ndefault = []\n'
          'useopt = ["dep:optlib"]\n')
    write(ws2 / "member/src/lib.yev",
          "fn member_val() -> Int { return 1; }\n")
    r = run([str(YEVC), "publish", str(ws2 / "member"),
             str(tmp / "registry")], env=env)
    published = tmp / "registry/memberlib/0.1.0/yev.toml"
    published_text = published.read_text() if published.exists() else ""
    check("publish member rewrites inherited optional explicit",
          r.returncode == 0
          and "workspace" not in published_text
          and 'optlib = { version = "^1.0.0", optional = true }'
          in published_text,
          r.stdout + r.stderr + published_text)

    # ---- build scripts ----
    make_app(app, "",
             'import "../build/build-out/app-0.1.0/generated.yev";\n'
             "fn main() -> Int "
             "{ println(generated_val()); return 0; }\n",
             build='buildtool = "^1.0.0"\n',
             package_extra='build = "build.yev"\n',
             extra='\n[build]\npermissions = ["env"]\n')
    write(app / "build.yev",
          'import "pkg:buildtool";\n'
          "fn main() -> Int {\n"
          '    match env(&"YEV_BUILD_OUT_DIR") {\n'
          "        Some(out) => {\n"
          '            var value = build_val();\n'
          '            match env(&"SECRET_TOKEN") {\n'
          "                Some(secret) => { value = 999; },\n"
          "                None => { value = value + 1; }\n"
          "            };\n"
          '            let code = "fn generated_val() -> Int "'
          ' + "{ return " + to_string(value) + "; }\\n";\n'
          '            return io_write_file('
          '&(out + "/generated.yev"), &code);\n'
          "        },\n"
          "        None => { return 3; }\n"
          "    };\n"
          "}\n")
    secret_env = dict(env, SECRET_TOKEN="hunter2")
    r = run([str(YEVC), "build", str(app)], env=secret_env)
    check("build script refused without explicit approval",
          r.returncode != 0
          and "--allow-build-scripts" in r.stderr
          and not (app / "build/build-out").exists(),
          r.stdout + r.stderr)
    r, out, lock = build_app(app, secret_env,
                             "--allow-build-scripts")
    check("approved build script imports build-dep, generates code",
          out is not None and out.stdout == "42\n",
          r.stdout + r.stderr)
    check("build script env cleared (secret not visible)",
          out is not None and out.stdout != "999\n",
          r.stdout + r.stderr)
    check("build script output in build/build-out/<name>-<version>",
          (app / "build/build-out/app-0.1.0/generated.yev").is_file()
          and 'build-dependency = "buildtool 1.0.0 ' in lock,
          lock)
    r = run([str(YEVC), "audit", str(app)], env=env)
    check("audit surfaces build script + permissions",
          "build-script" in r.stdout and "env" in r.stdout,
          r.stdout + r.stderr)
    # Normal/dev packages are not visible to the script.
    write(app / "build.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { return core_value(); }\n")
    make_app_keep = (app / "yev.toml").read_text()
    write(app / "yev.toml", make_app_keep.replace(
        "[dependencies]\n", '[dependencies]\ncore = "^1.0.0"\n'))
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(app),
             "--allow-build-scripts"], env=env)
    check("normal package invisible to build script",
          r.returncode != 0, r.stdout + r.stderr)
    # Undeclared network permission refuses.
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             package_extra='build = "build.yev"\n')
    write(app / "build.yev",
          "fn main() -> Int "
          "{ println(net_hostname()); return 0; }\n")
    r = run([str(YEVC), "build", str(app),
             "--allow-build-scripts"], env=env)
    check("undeclared network permission refused",
          r.returncode != 0 and "network" in r.stderr,
          r.stdout + r.stderr)
    write(app / "yev.toml",
          (app / "yev.toml").read_text()
          + '\n[build]\npermissions = ["network"]\n')
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("declared network permission allows script",
          out is not None and out.stdout == "0\n",
          r.stdout + r.stderr)
    # Unknown permission refused at parse time.
    write(app / "yev.toml",
          (app / "yev.toml").read_text().replace(
              '"network"', '"teleport"'))
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("unknown build permission refused",
          r.returncode != 0 and "teleport" in r.stderr,
          r.stdout + r.stderr)
    # Failing / timing-out scripts fail the build.
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             extra='\n[scripts]\nbuild = "build.yev"\n')
    write(app / "build.yev",
          "fn main() -> Int { return 5; }\n")
    r = run([str(YEVC), "build", str(app),
             "--allow-build-scripts"], env=env)
    check("failing build script fails build ([scripts] form)",
          r.returncode != 0 and "build script" in r.stderr,
          r.stdout + r.stderr)
    write(app / "build.yev",
          "fn main() -> Int { while true { } return 0; }\n")
    timeout_env = dict(env, YEV_BUILD_SCRIPT_TIMEOUT_MS="300")
    r = run([str(YEVC), "build", str(app),
             "--allow-build-scripts"], env=timeout_env)
    check("build script timeout kills and fails build",
          r.returncode != 0 and "timed out" in r.stderr,
          r.stdout + r.stderr)

    # ---- Studio lock viewer: build/optional pins ----
    studio = ROOT / "studio/target/release/yev-studio"
    if True:  # always rebuild: a stale binary must not pass
        build_env = dict(os.environ)
        build_env["PATH"] = str(Path.home() / ".cargo/bin") \
            + ":" + build_env.get("PATH", "")
        r = subprocess.run(
            ["cargo", "build", "--release", "--manifest-path",
             str(ROOT / "studio/Cargo.toml")],
            capture_output=True, text=True, env=build_env,
            timeout=900)
        check("studio builds for lock viewer check",
              r.returncode == 0, r.stderr[-800:])
    if studio.exists():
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

            manifest = (
                "[dependencies]\n"
                'optlib = { version = "^1.0.0", optional = true }\n'
                "[build-dependencies]\n"
                'buildtool = "^1.0.0"\n')
            lock = (
                'lock-version = "2"\n'
                'build-dependency = "buildtool 1.0.0 hb"\n'
                'build-dependency-sha256 = "buildtool cafebabe"\n'
                'build-dependency-signer = "buildtool buildsigner"\n'
                'optional-dependency = "optlib 1.0.0 ho"\n'
                'optional-dependency-sha256 = "optlib 0123abcd"\n'
                'optional-dependency-signer = "optlib optsigner"\n')
            data = None
            for _ in range(50):
                try:
                    data = packages({"manifest": manifest,
                                     "lock": lock})
                    break
                except Exception:
                    time.sleep(0.2)
            rows = {row["name"]: row
                    for row in (data or {}).get("packages", [])}
            check("studio viewer parses build-dependency pin",
                  rows.get("buildtool", {}).get("kind") == "build"
                  and rows["buildtool"]["locked"] is True
                  and rows["buildtool"]["checksum"] == "cafebabe"
                  and rows["buildtool"]["signer"] == "buildsigner",
                  json.dumps(data))
            check("studio viewer parses optional-dependency pin",
                  rows.get("optlib", {}).get("kind") == "optional"
                  and rows["optlib"]["locked"] is True
                  and rows["optlib"]["checksum"] == "0123abcd"
                  and rows["optlib"]["signer"] == "optsigner",
                  json.dumps(data))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
