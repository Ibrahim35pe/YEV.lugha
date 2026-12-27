#!/usr/bin/env python3
"""Closure batch 23 round 2 track B checks (stage 9 packages).

- Audit P5: a dependency declared for two
  host-matching targets (or plainly and for a
  host-matching target) with incompatible
  requirements is a manifest error naming the
  alias and both sections, not two resolved
  versions and an ambiguous import. Compatible
  overlapping declarations still unify; a non-host
  target still pins its own major.
- The build-script permission scan covers plain
  file imports of a build package (and of the
  script, generated imports and f-string
  expressions), not only package entries.
- Generated-output include wiring: `[build]
  include = ["generated.yev"]` wires the generated
  file into the entry automatically, and
  `import "generated:generated.yev";` names it
  explicitly in any file of the package.
- OS-level sandbox for build scripts, as far as
  this platform provides one (Linux Landlock /
  seccomp / namespaces, probed and reported by
  name): writes confined to the output directory,
  reads confined unless `storage-read` grants the
  package trees, network denied unless declared.

Local registry fixture only; sequential; scratch
under target/check-tmp. No new std units. Blocked
tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) untouched; phone proof last.
"""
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


def make_app(app, deps, main, extra="", build_deps="",
             package_extra="", name="app", version="0.1.0"):
    if app.exists():
        shutil.rmtree(app)
    write(app / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/main.yev"\n' + package_extra
          + '\n[dependencies]\n' + deps
          + ("\n[build-dependencies]\n" + build_deps if build_deps else "")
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


GENERATE_42 = (
    'fn main() -> Int {\n'
    '    return io_write_file(&"generated.yev",\n'
    '        &"fn generated_val() -> Int { return 42; }\\n");\n'
    '}\n')


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure23r2-b"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"
    linux = sys.platform.startswith("linux")

    for version, value in (("1.0.0", 1), ("1.4.0", 14), ("2.0.0", 2)):
        publish(tmp, env, "core", version,
                f"fn core_value() -> Int {{ return {value}; }}\n")

    # ---- P5: two host-matching targets, incompatible ----
    if linux:
        make_app(app, "",
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\ncore = "^1.0.0"\n'
                       '\n[target.unix.dependencies]\ncore = "^2.0.0"\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("two host-matching targets incompatible = manifest error",
              r.returncode != 0
              and "`core`" in r.stderr
              and "[target.linux.dependencies]" in r.stderr
              and "[target.unix.dependencies]" in r.stderr
              and "incompatible requirements" in r.stderr
              and "ambiguous" not in r.stderr,
              r.stdout + r.stderr)
        r = run([str(YEVC), "build", str(app)], env=env)
        check("manifest error also on build, before resolution",
              r.returncode != 0 and "incompatible requirements" in r.stderr,
              r.stdout + r.stderr)

        # cfg(...) form of the same conflict.
        make_app(app, "",
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra="\n[target.'cfg(unix)'.dependencies]\n"
                       'core = "^1.0.0"\n'
                       '\n[target.linux.dependencies]\ncore = "^2.0.0"\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("cfg(unix) + linux incompatible = manifest error",
              r.returncode != 0
              and "cfg(unix)" in r.stderr
              and "incompatible requirements" in r.stderr,
              r.stdout + r.stderr)

        # Plain + host-matching target, incompatible.
        make_app(app, 'core = "^1.0.0"\n',
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\ncore = "^2.0.0"\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("plain + host target incompatible = manifest error",
              r.returncode != 0
              and "[dependencies]" in r.stderr
              and "[target.linux.dependencies]" in r.stderr,
              r.stdout + r.stderr)

        # Renamed alias, two host-matching targets.
        make_app(app, "",
                 'import "pkg:core1";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\n'
                       'core1 = { package = "core", version = "^1.0.0" }\n'
                       '\n[target.unix.dependencies]\n'
                       'core1 = { package = "core", version = "^2.0.0" }\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("renamed alias two host targets incompatible named",
              r.returncode != 0 and "`core1`" in r.stderr,
              r.stdout + r.stderr)

        # Two host-matching targets, different path trees.
        for tree in ("core-a", "core-b"):
            write(tmp / tree / "yev.toml",
                  '[package]\nname = "core"\nversion = "1.0.0"\n'
                  'entry = "src/lib.yev"\n')
            write(tmp / tree / "src/lib.yev",
                  "fn core_value() -> Int { return 1; }\n")
        make_app(app, "",
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\n'
                       'core = { path = "../core-a" }\n'
                       '\n[target.unix.dependencies]\n'
                       'core = { path = "../core-b" }\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("two host targets different path sources named",
              r.returncode != 0 and "different path sources" in r.stderr,
              r.stdout + r.stderr)

        # Compatible overlapping declarations unify to
        # the intersection (1.4.0 satisfies ^1 and
        # >=1.2 <1.5; 2.0.0 does not).
        make_app(app, 'core = "^1.0.0"\n',
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\n'
                       'core = ">=1.2.0 <1.5.0"\n'
                       '\n[target.unix.dependencies]\ncore = "^1.0.0"\n')
        r, out, lock = build_app(app, env)
        check("compatible host declarations unify to intersection",
              out is not None and out.stdout == "14\n"
              and 'dependency = "core 1.4.0 ' in lock
              and "core 2.0.0" not in lock,
              r.stdout + r.stderr + lock)

        # A non-host target still pins its own major.
        make_app(app, "",
                 'import "pkg:core";\n'
                 "fn main() -> Int { println(core_value()); return 0; }\n",
                 extra='\n[target.linux.dependencies]\ncore = "^1.0.0"\n'
                       '\n[target.windows.dependencies]\ncore = "^2.0.0"\n')
        r, out, lock = build_app(app, env)
        check("non-host target pins its own major, host builds",
              out is not None and out.stdout == "14\n"
              and 'dependency = "core 1.4.0 ' in lock
              and 'dependency = "core 2.0.0 ' in lock,
              r.stdout + r.stderr + lock)

        # Workspace inheritance can create the conflict:
        # linux inherits ^1 from the root, unix says ^2.
        ws = tmp / "ws"
        write(ws / "yev.toml",
              '[workspace]\nmembers = ["member"]\n\n'
              '[workspace.dependencies]\ncore = "^1.0.0"\n')
        write(ws / "member/yev.toml",
              '[package]\nname = "member"\nversion = "0.1.0"\n'
              'entry = "src/main.yev"\n\n[dependencies]\n\n'
              '[target.linux.dependencies]\n'
              'core = { workspace = true }\n\n'
              '[target.unix.dependencies]\ncore = "^2.0.0"\n')
        write(ws / "member/src/main.yev",
              'import "pkg:core";\n'
              "fn main() -> Int { println(core_value()); return 0; }\n")
        r = run([str(YEVC), "lock", str(ws / "member")], env=env)
        check("inherited + explicit host conflict named after inheritance",
              r.returncode != 0
              and "incompatible requirements" in r.stderr
              and "`core`" in r.stderr,
              r.stdout + r.stderr)

        # Dev/build classes: a second host-matching
        # declaration names its target.
        make_app(app, "",
                 "fn main() -> Int { println(0); return 0; }\n",
                 extra='\n[target.linux.dev-dependencies]\ncore = "^1.0.0"\n'
                       '\n[target.unix.dev-dependencies]\ncore = "^2.0.0"\n')
        r = run([str(YEVC), "lock", str(app)], env=env)
        check("host-matching target dev duplicate names the target",
              r.returncode != 0 and "host-matching" in r.stderr
              and "`core`" in r.stderr,
              r.stdout + r.stderr)

    # ---- generated-output include wiring ----
    make_app(app, "",
             "fn main() -> Int { println(generated_val()); return 0; }\n",
             package_extra='build = "build.yev"\n',
             extra='\n[build]\ninclude = ["generated.yev"]\n')
    write(app / "build.yev", GENERATE_42)
    r = run([str(YEVC), "build", str(app)], env=env)
    check("include app still needs build-script approval",
          r.returncode != 0 and "--allow-build-scripts" in r.stderr
          and "sandbox" in r.stderr,
          r.stdout + r.stderr)
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("[build] include wires generated file into entry",
          out is not None and out.stdout == "42\n",
          r.stdout + r.stderr)
    check("sandbox reported by name in run log",
          "sandbox" in r.stderr
          and ("landlock" in r.stderr or "none" in r.stderr),
          r.stdout + r.stderr)
    r = run([str(YEVC), "audit", str(app)], env=env)
    check("audit surfaces generated include",
          "generated.yev" in r.stdout and "sandbox" in r.stdout,
          r.stdout + r.stderr)

    # Explicit generated: import, plain and alias forms,
    # from a non-entry file too.
    make_app(app, "",
             'import "generated:generated.yev";\n'
             'import "helper.yev";\n'
             "fn main() -> Int "
             "{ println(generated_val() + helper_val()); return 0; }\n",
             package_extra='build = "build.yev"\n')
    write(app / "src/helper.yev",
          'import "generated:generated.yev" as gen;\n'
          "fn helper_val() -> Int { return gen::generated_val(); }\n")
    write(app / "build.yev", GENERATE_42)
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("explicit generated: import plain + alias forms",
          out is not None and out.stdout == "84\n",
          r.stdout + r.stderr)

    # A dependency package's own [build] include:
    # its build script runs (with approval) before
    # the consumer compiles, and its entry's
    # generated declarations are wired in there too.
    genlib = tmp / "libs" / "genlib-1.0.0"
    write(genlib / "yev.toml",
          '[package]\nname = "genlib"\nversion = "1.0.0"\n'
          'entry = "src/lib.yev"\nbuild = "build.yev"\n\n'
          '[dependencies]\n\n[build]\ninclude = ["generated.yev"]\n')
    write(genlib / "src/lib.yev",
          "fn genlib_val() -> Int { return generated_val(); }\n")
    write(genlib / "build.yev", GENERATE_42)
    # Present locally so publish can check the entry;
    # build/ itself is not published.
    write(genlib / "build/build-out/genlib-1.0.0/generated.yev",
          "fn generated_val() -> Int { return 42; }\n")
    r = run([str(YEVC), "publish", str(genlib), str(tmp / "registry")],
            env=env)
    check("package with [build] include publishes",
          r.returncode == 0, r.stdout + r.stderr)
    make_app(app, 'genlib = "^1.0.0"\n',
             'import "pkg:genlib";\n'
             "fn main() -> Int { println(genlib_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("dependency build script needs approval too",
          r.returncode != 0 and "--allow-build-scripts" in r.stderr,
          r.stdout + r.stderr)
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("dependency [build] include wired for the consumer",
          out is not None and out.stdout == "42\n",
          r.stdout + r.stderr)

    # Missing generated file / escape / bad include.
    make_app(app, "",
             'import "generated:missing.yev";\n'
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("missing generated file named with the remedy",
          r.returncode != 0 and "generated:missing.yev" in r.stderr
          and "--allow-build-scripts" in r.stderr,
          r.stdout + r.stderr)
    make_app(app, "",
             'import "generated:../secret.yev";\n'
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("generated: escape refused",
          r.returncode != 0 and "output" in r.stderr,
          r.stdout + r.stderr)
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             extra='\n[build]\ninclude = ["generated.yev"]\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("[build] include without a build script refused",
          r.returncode != 0 and "include" in r.stderr,
          r.stdout + r.stderr)
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             package_extra='build = "build.yev"\n',
             extra='\n[build]\ninclude = ["../generated.yev"]\n')
    write(app / "build.yev", GENERATE_42)
    r = run([str(YEVC), "lock", str(app)], env=env)
    check("[build] include escaping output directory refused",
          r.returncode != 0 and "include" in r.stderr,
          r.stdout + r.stderr)

    # ---- permission scan covers plain file imports ----
    # A build package whose entry plain-imports a
    # helper that uses the network: the helper is
    # scanned, not only the entry.
    tool = tmp / "buildtool"
    write(tool / "yev.toml",
          '[package]\nname = "buildtool"\nversion = "1.0.0"\n'
          'entry = "src/lib.yev"\n')
    write(tool / "src/lib.yev",
          'import "helper.yev";\n'
          "fn build_val() -> Int { return helper_val(); }\n")
    write(tool / "src/helper.yev",
          "fn helper_val() -> Int "
          "{ println(net_hostname()); return 41; }\n")
    make_app(app, "",
             "fn main() -> Int { println(generated_val()); return 0; }\n",
             package_extra='build = "build.yev"\n',
             build_deps='buildtool = { path = "../buildtool" }\n',
             extra='\n[build]\ninclude = ["generated.yev"]\n')
    write(app / "build.yev",
          'import "pkg:buildtool";\n'
          'fn main() -> Int {\n'
          '    let code = "fn generated_val() -> Int { return "\n'
          '        + to_string(build_val() + 1) + "; }\\n";\n'
          '    return io_write_file(&"generated.yev", &code);\n'
          '}\n')
    r = run([str(YEVC), "build", str(app), "--allow-build-scripts"],
            env=env)
    check("plain import of build package is permission-scanned",
          r.returncode != 0 and "network" in r.stderr
          and "helper.yev" in r.stderr,
          r.stdout + r.stderr)
    write(app / "yev.toml",
          (app / "yev.toml").read_text().replace(
              'include = ["generated.yev"]',
              'permissions = ["network"]\ninclude = ["generated.yev"]'))
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("declared network permission allows the plain import",
          out is not None and out.stdout == "42\n",
          r.stdout + r.stderr)

    # The script's own plain import, and an f-string
    # expression hiding the gated call.
    make_app(app, "",
             "fn main() -> Int { println(0); return 0; }\n",
             package_extra='build = "build.yev"\n')
    write(app / "build.yev",
          'import "sub/helper.yev";\n'
          "fn main() -> Int { return helper_val(); }\n")
    write(app / "sub/helper.yev",
          'fn helper_val() -> Int {\n'
          '    match env(&"HOME") {\n'
          '        Some(home) => { println(home); return 0; },\n'
          '        None => { return 0; }\n'
          '    };\n'
          '}\n')
    r = run([str(YEVC), "build", str(app), "--allow-build-scripts"],
            env=env)
    check("script plain import is permission-scanned",
          r.returncode != 0 and "`env`" in r.stderr
          and "helper.yev" in r.stderr,
          r.stdout + r.stderr)
    write(app / "build.yev",
          'fn main() -> Int { println(f"{net_hostname()}"); return 0; }\n')
    r = run([str(YEVC), "build", str(app), "--allow-build-scripts"],
            env=env)
    check("f-string expression is permission-scanned",
          r.returncode != 0 and "network" in r.stderr,
          r.stdout + r.stderr)

    # Bundled std imports are language library, not
    # package code: importing std/core does not trip
    # the scan on the builtins it wraps.
    make_app(app, "",
             "fn main() -> Int { println(generated_val()); return 0; }\n",
             package_extra='build = "build.yev"\n',
             extra='\n[build]\ninclude = ["generated.yev"]\n')
    std_rel = os.path.relpath(ROOT / "std" / "core.yev", app)
    write(app / "build.yev",
          f'import "{std_rel}";\n' + GENERATE_42)
    r, out, _ = build_app(app, env, "--allow-build-scripts")
    check("bundled std import in build script not scanned as package code",
          out is not None and out.stdout == "42\n",
          r.stdout + r.stderr)

    # ---- OS sandbox confinement (Linux) ----
    if linux:
        escape = tmp / "escape.txt"
        make_app(app, "",
                 "fn main() -> Int { println(generated_val()); return 0; }\n",
                 package_extra='build = "build.yev"\n',
                 extra='\n[build]\npermissions = ["env", "storage-read"]\n'
                       'include = ["generated.yev"]\n')
        write(app / "build.yev",
              'fn main() -> Int {\n'
              f'    let wrote = io_write_file(&"{escape}", &"escaped");\n'
              '    println(wrote);\n'
              '    match read_file(&"/etc/hostname") {\n'
              '        Ok(data) => { println("read-outside"); },\n'
              '        Err(message) => { println("read-denied"); }\n'
              '    };\n'
              '    match env(&"YEV_BUILD_SANDBOX") {\n'
              '        Some(sandbox) => { println(sandbox); },\n'
              '        None => { println("none"); }\n'
              '    };\n'
              '    return io_write_file(&"generated.yev",\n'
              '        &"fn generated_val() -> Int { return 42; }\\n");\n'
              '}\n')
        r, out, _ = build_app(app, env, "--allow-build-scripts")
        check("sandbox confines writes to the output directory",
              out is not None and out.stdout == "42\n"
              and not escape.exists()
              and "build script app: 0" not in r.stderr,
              r.stdout + r.stderr)
        check("sandbox confines reads despite storage-read",
              "read-denied" in r.stderr
              and "read-outside" not in r.stderr,
              r.stdout + r.stderr)
        check("script sees its sandbox layers by name",
              "landlock" in r.stderr and "seccomp" in r.stderr
              and "namespaces" in r.stderr,
              r.stdout + r.stderr)

        # Storage-read does grant the package tree.
        write(app / "data.txt", "package-data")
        write(app / "build.yev",
              'fn main() -> Int {\n'
              '    match env(&"YEV_BUILD_MANIFEST_DIR") {\n'
              '        Some(dir) => {\n'
              '            match read_file(&(dir + "/data.txt")) {\n'
              '                Ok(data) => { println(data); },\n'
              '                Err(message) => { println("read-denied"); }\n'
              '            };\n'
              '        },\n'
              '        None => { println("no-dir"); }\n'
              '    };\n'
              '    return io_write_file(&"generated.yev",\n'
              '        &"fn generated_val() -> Int { return 42; }\\n");\n'
              '}\n')
        r, out, _ = build_app(app, env, "--allow-build-scripts")
        check("storage-read grants the package tree in the sandbox",
              out is not None and "package-data" in r.stderr,
              r.stdout + r.stderr)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
