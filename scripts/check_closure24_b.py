#!/usr/bin/env python3
"""Closure batch 24 track B checks (packages/build sandbox).

- Landlock newer ABI handling: probe reports the
  known-ABI ceiling (10: ABI 7 logging flags, ABI 8
  TSYNC, ABI 9 RESOLVE_UNIX, ABI 10 quiet attribute)
  and the applied layers by name; a build script
  still runs confined and sees its sandbox layers.
- A dist-tag beside a host-matching target
  requirement is proven incompatible via the
  registry channel (even when another dependent's
  major would let the multi-version partition mask
  it), while a lock pin satisfying the sibling
  requirement is honoured and renamed aliases stay
  distinct declarations.
- Checking an entry before its build script has
  run: clear named error without approval, auto-run
  with `--allow-build-scripts` on check/lint/doc.
- macOS/Windows sandbox decision/reporting layer:
  named not-applied, Seatbelt profile and Job
  Object plan generated, audit/doctor wording.
- Audit tails: Studio viewer build-script surface,
  workspace/optional-dev kinds, requirement text,
  unknown lock keys (unit-tested in studio; the
  HTTP surface is checked here when the studio
  binary is built); `test --list
  --allow-build-scripts` refuses.

Local registry fixture only; sequential; scratch
under target/check-tmp. No new std units. Blocked
tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) untouched; phone proof last.
"""
import json
import re
import os
import shutil
import subprocess
import sys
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


def publish(tmp, env, name, version, body, deps="", registry="registry"):
    lib = tmp / "libs" / f"{name}-{version}"
    if lib.exists():
        shutil.rmtree(lib)
    write(lib / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n' + deps)
    write(lib / "src/lib.yev", body)
    r = run([str(YEVC), "publish", str(lib), str(tmp / registry)], env=env)
    assert r.returncode == 0, f"publish {name} {version}: {r.stderr}"


def make_app(app, deps, main, extra="", package_extra="", name="app"):
    if app.exists():
        shutil.rmtree(app)
    write(app / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n' + package_extra
          + '\n[dependencies]\n' + deps + extra)
    write(app / "src/main.yev", main)


GENERATE_42 = (
    'fn main() -> Int {\n'
    '    return io_write_file(&"generated.yev",\n'
    '        &"fn generated_val() -> Int { return 42; }\\n");\n'
    '}\n')
MAIN_GEN = "fn main() -> Int { println(generated_val()); return 0; }\n"
BUILD_EXTRA = '\n[build]\ninclude = ["generated.yev"]\n'


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure24-b"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    linux = sys.platform.startswith("linux")
    host_target = "linux" if linux else "unix"

    publish(tmp, env, "core", "1.4.0",
            "fn core_val() -> Int { return 14; }\n")
    publish(tmp, env, "core", "2.0.0",
            "fn core_val() -> Int { return 20; }\n")
    publish(tmp, env, "mid", "1.0.0",
            'import "pkg:core";\nfn mid_val() -> Int { return core::core_val(); }\n',
            deps='core = "^2.0.0"\n')
    app = tmp / "app"

    # ---- dist-tag proven incompatible via registry ----
    make_app(app, 'core = "latest"\nmid = "^1.0.0"\n',
             'import "pkg:core";\nimport "pkg:mid";\n'
             "fn main() -> Int { println(core::core_val() + mid::mid_val()); return 0; }\n",
             extra=f'\n[target.{host_target}.dependencies]\ncore = "^1.0.0"\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("dist-tag beside host target proven incompatible (masked case)",
          r.returncode != 0
          and "declared more than once for this host" in r.stderr
          and "channel `latest` currently resolves to 2.0.0" in r.stderr
          and "does not satisfy `^1.0.0`" in r.stderr,
          r.stdout + r.stderr)
    check("proven-incompatible error names the alias and remedy",
          "dependency `core`" in r.stderr and "rename one declaration" in r.stderr,
          r.stderr)

    # Without the masking dependent the same manifest
    # error, not a generic resolution conflict.
    make_app(app, 'core = "latest"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core::core_val()); return 0; }\n",
             extra=f'\n[target.{host_target}.dependencies]\ncore = "^1.0.0"\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("dist-tag beside host target proven incompatible (plain case)",
          r.returncode != 0 and "resolves to 2.0.0" in r.stderr,
          r.stdout + r.stderr)

    # Two channels resolving apart in one manifest.
    make_app(app, 'core = "latest"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core::core_val()); return 0; }\n",
             extra=f'\n[target.{host_target}.dependencies]\ncore = "beta"\n')
    # No beta channel published: normal resolution error,
    # not a fabricated proof.
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("unresolvable channel keeps the normal resolution error",
          r.returncode != 0 and "beta" in r.stderr
          and "declared more than once" not in r.stderr,
          r.stdout + r.stderr)

    # Compatible channel unifies.
    env1 = {"YEV_REGISTRY": str(tmp / "registry1")}
    publish(tmp, env1, "core", "1.4.0",
            "fn core_val() -> Int { return 14; }\n", registry="registry1")
    make_app(app, 'core = "latest"\n',
             'import "pkg:core";\n'
             "fn main() -> Int { println(core::core_val()); return 0; }\n",
             extra=f'\n[target.{host_target}.dependencies]\ncore = "^1.0.0"\n')
    r = run([str(YEVC), "build", str(app)], env=env1)
    out = run([str(app / "build" / "app")], env=env1) \
        if r.returncode == 0 and (app / "build" / "app").exists() else None
    check("compatible dist-tag + host target unify to the channel version",
          out is not None and out.stdout == "14\n", r.stdout + r.stderr)
    locked_text = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check("compatible dist-tag pins the channel version in the lock",
          "core 1.4.0" in locked_text, locked_text)

    # Lock proof: the same lock, against a registry
    # whose channel has moved to 2.0.0, is honoured.
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build" / "app")], env=env) \
        if r.returncode == 0 and (app / "build" / "app").exists() else None
    check("lock pin satisfying the sibling requirement is honoured",
          out is not None and out.stdout == "14\n", r.stdout + r.stderr)

    # Renamed aliases are distinct declarations.
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'core2 = { package = "core", version = "latest" }\n'
             'mid = "^1.0.0"\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             "fn main() -> Int { println(core1::core_val() + core2::core_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build" / "app")], env=env) \
        if r.returncode == 0 and (app / "build" / "app").exists() else None
    check("renamed dist-tag alias beside a ranged alias still resolves both",
          out is not None and out.stdout == "34\n", r.stdout + r.stderr)

    # ---- checking an entry before the build script ran ----
    make_app(app, "", MAIN_GEN, package_extra='build = "build.yev"\n',
             extra=BUILD_EXTRA)
    write(app / "build.yev", GENERATE_42)
    entry = str(app / "src" / "main.yev")
    r = run([str(YEVC), "check", entry], env=env)
    check("check before build script: clear named error, nothing runs",
          r.returncode != 0
          and "[build] include `generated.yev`" in r.stderr
          and "build script `build.yev`" in r.stderr
          and "--allow-build-scripts" in r.stderr
          and not (app / "build" / "build-out").exists(),
          r.stdout + r.stderr)
    r = run([str(YEVC), "check", entry, "--allow-build-scripts"], env=env)
    check("check --allow-build-scripts runs the script first",
          r.returncode == 0 and "ok:" in r.stdout
          and (app / "build" / "build-out" / "app-0.1.0"
               / "generated.yev").is_file(),
          r.stdout + r.stderr)
    r = run([str(YEVC), "check", entry], env=env)
    check("check after generation needs no approval",
          r.returncode == 0, r.stdout + r.stderr)

    shutil.rmtree(app / "build")
    r = run([str(YEVC), "lint", entry], env=env)
    check("lint before build script: clear named error",
          r.returncode != 0 and "cannot lint" in r.stderr, r.stdout + r.stderr)
    r = run([str(YEVC), "lint", entry, "--allow-build-scripts"], env=env)
    check("lint --allow-build-scripts runs the script first",
          r.returncode == 0, r.stdout + r.stderr)
    shutil.rmtree(app / "build")
    r = run([str(YEVC), "doc", entry, "--allow-build-scripts"], env=env)
    check("doc --allow-build-scripts runs the script first",
          r.returncode == 0 and "generated_val" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "check", entry, "--bogus"], env=env)
    check("check still refuses unknown flags", r.returncode == 2,
          r.stdout + r.stderr)

    # Script that does not produce the include.
    shutil.rmtree(app / "build")
    write(app / "build.yev", "fn main() -> Int { return 0; }\n")
    r = run([str(YEVC), "check", entry, "--allow-build-scripts"], env=env)
    check("check names an include the script did not produce",
          r.returncode != 0 and "did not produce" in r.stderr
          and "generated.yev" in r.stderr, r.stdout + r.stderr)

    # Explicit generated: import in a plain imported file.
    make_app(app, "",
             'import "helper.yev";\n'
             "fn main() -> Int { println(helper_val()); return 0; }\n",
             package_extra='build = "build.yev"\n')
    write(app / "src" / "helper.yev",
          'import "generated:generated.yev";\n'
          "fn helper_val() -> Int { return generated_val(); }\n")
    write(app / "build.yev", GENERATE_42)
    r = run([str(YEVC), "check", entry], env=env)
    check("explicit generated import in a plain file: clear error",
          r.returncode != 0 and "generated:" in r.stderr
          and "--allow-build-scripts" in r.stderr, r.stdout + r.stderr)
    r = run([str(YEVC), "check", entry, "--allow-build-scripts"], env=env)
    check("explicit generated import: approved check auto-runs",
          r.returncode == 0, r.stdout + r.stderr)

    # ---- sandbox probe / platform decision layer ----
    r = run([str(YEVC), "__build-sandbox-probe"], env=env)
    check("probe reports known Landlock ABI ceiling and platform",
          "landlock_known=10" in r.stdout and "platform=" in r.stdout
          and "applied=" in r.stdout, r.stdout + r.stderr)
    if linux:
        check("probe reports applied Linux layers",
              "landlock=" in r.stdout and "applied=landlock-seccomp-namespaces"
              in r.stdout, r.stdout)
    r = run([str(YEVC), "__build-sandbox-plan", "macos"], env=env)
    check("macOS decision: Seatbelt profile, named not-applied",
          "applied=none-macos-not-applied" in r.stdout
          and "not applied until macOS device-tested" in r.stdout
          and "(deny default)" in r.stdout and "(deny network*)" in r.stdout,
          r.stdout + r.stderr)
    r = run([str(YEVC), "__build-sandbox-plan", "windows"], env=env)
    check("Windows decision: Job Object plan, named not-applied",
          "applied=none-windows-not-applied" in r.stdout
          and "not applied until Windows device-tested" in r.stdout
          and "kill-on-close" in r.stdout, r.stdout + r.stderr)

    make_app(app, "", MAIN_GEN, package_extra='build = "build.yev"\n',
             extra='\n[build]\npermissions = ["env"]\ninclude = ["generated.yev"]\n')
    write(app / "build.yev",
          'fn main() -> Int {\n'
          '    match env(&"YEV_BUILD_SANDBOX") {\n'
          '        Some(sandbox) => { println(sandbox); },\n'
          '        None => { println("none"); }\n'
          '    };\n'
          '    return io_write_file(&"generated.yev",\n'
          '        &"fn generated_val() -> Int { return 42; }\\n");\n'
          '}\n')
    r = run([str(YEVC), "build", str(app), "--allow-build-scripts"], env=env)
    out = run([str(app / "build" / "app")], env=env) \
        if r.returncode == 0 and (app / "build" / "app").exists() else None
    check("build script still runs and generates under the sandbox",
          out is not None and out.stdout == "42\n", r.stdout + r.stderr)
    if linux:
        check("script sees Landlock layer by name (newer ABI handling)",
              "landlock" in r.stderr and "seccomp" in r.stderr,
              r.stdout + r.stderr)
    r = run([str(YEVC), "audit", str(app)], env=env)
    check("audit names the platform sandbox decision",
          "build script `build.yev`" in r.stdout
          and "OS sandbox:" in r.stdout
          and ("Landlock" in r.stdout or "not applied" in r.stdout),
          r.stdout + r.stderr)
    r = run([str(YEVC), "doctor", str(app)], env=env)
    check("doctor reports the build-sandbox decision",
          "build-sandbox" in r.stdout, r.stdout + r.stderr)

    # ---- test tooling tail ----
    write(app / "tests" / "smoke.yev",
          "fn main() -> Int { println(1); return 0; }\n")
    write(app / "tests" / "smoke.expected", "1\n")
    r = run([str(YEVC), "test", str(app), "--list",
             "--allow-build-scripts"], env=env)
    check("test --list refuses --allow-build-scripts",
          r.returncode == 2 and "cannot be combined" in r.stderr,
          r.stdout + r.stderr)

    # ---- Studio viewer over HTTP, when built ----
    studio = ROOT / "studio" / "target" / "release" / "yev-studio"
    if not studio.exists():
        studio = ROOT / "studio" / "target" / "debug" / "yev-studio"
    if studio.exists():
        proc = subprocess.Popen(
            [str(studio), "serve", "--port", "0", "--no-registry",
             "--yevc", str(YEVC)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            line = proc.stdout.readline()
            match = re.search(r"127\.0\.0\.1:(\d+)", line)
            port = int(match.group(1)) if match else None
            check("studio viewer starts for the packages check",
                  port is not None, line)
            if port:
                manifest = (
                    '[package]\nname = "app"\nbuild = "build.yev"\n\n'
                    '[build]\npermissions = ["env"]\n'
                    'include = ["generated.yev"]\n\n'
                    '[dependencies]\ncore = "latest"\n\n'
                    '[target.linux.dependencies]\ncore = "^1.0.0"\n\n'
                    '[workspace.dependencies]\nshared = "^2.0.0"\n')
                lock = 'lock-version = "2"\ndependency = "core 1.4.0 h1"\n'
                body = json.dumps({"manifest": manifest, "lock": lock}).encode()
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/packages", data=body,
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    payload = json.loads(resp.read())
                rows = {row["name"]: row for row in payload["packages"]}
                check("studio viewer shows build-script surface",
                      payload.get("build_script", {}).get("script") == "build.yev"
                      and payload["build_script"]["include"] == ["generated.yev"],
                      json.dumps(payload))
                check("studio viewer keeps requirement text beside the pin",
                      "latest" in rows.get("core", {}).get("requirement", "")
                      and "^1.0.0" in rows["core"]["requirement"],
                      json.dumps(payload))
                check("studio viewer shows workspace requirements",
                      rows.get("shared", {}).get("kind") == "workspace",
                      json.dumps(payload))
        finally:
            proc.terminate()
            proc.wait(timeout=30)
    else:
        print("[skip] studio binary not built; viewer unit tests cover it")

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
