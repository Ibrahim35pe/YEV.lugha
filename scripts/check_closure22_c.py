#!/usr/bin/env python3
"""Closure batch 22 track C checks (stage 9 only).

Plain-import / loader tails left by closure21-b:

- Colliding plain *file* imports (non-`pkg:`) mangle
  like package copies: the first copy keeps the plain
  names, the later copy is reached qualified by its
  directory (`v2::name`), and a transitive importer
  binds its own copy. Overload-compatible file
  imports are unchanged.
- Macros and contract declarations of a second
  version are mangled/separately reachable:
  `core2::macro!(...)`, `extends core2::Base`
  inheriting the second version's contract and
  invariant, plain names still binding the first.
- A `pub import` re-export of a second version is
  plainly re-exported: with no earlier provider the
  plain name binds the re-exported copy, otherwise
  `reexporter::name` reaches it.
- A third distinct entry under the same alias gets
  a disambiguated mangled prefix (no duplicate
  mangled names) and binds its importer's plain
  references and macros.
- Two path/workspace sources of one package coexist
  as distinct graph entries (different versions,
  one version from two trees, path beside workspace
  member), through build and `--locked`.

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
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=full_env, cwd=cwd)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def publish(tmp, env, name, version, body, deps=""):
    lib = tmp / "libs" / f"{name}-{version}"
    if lib.exists():
        shutil.rmtree(lib)
    write(lib / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n' + deps)
    write(lib / "src/lib.yev", body)
    r = run([str(YEVC), "publish", str(lib), str(tmp / "registry")],
            env=env)
    assert r.returncode == 0, f"publish {name} {version}: {r.stderr}"


def make_app(app, deps, main, dev=""):
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    if (app / "build").exists():
        shutil.rmtree(app / "build")
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n' + deps
          + ("\n[dev-dependencies]\n" + dev if dev else ""))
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


def run_file(tmp, env, name, main, files):
    case = tmp / "files" / name
    if case.exists():
        shutil.rmtree(case)
    for rel, text in files.items():
        write(case / rel, text)
    write(case / "main.yev", main)
    return run([str(YEVC), "run", str(case / "main.yev")],
               env=env, cwd=case)


CORE = """
macro core_macro(x) => x + {v};
macro core_twice(x) => core_macro!(x) + core_value();
const CORE_TAG: Int = {v};
struct CoreBox {{ v: Int }}
abstract class CoreBase {{
    protected balance: Int = {bal},
    invariant self.balance >= 0
    abstract fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result >= 0;
}}
fn core_value() -> Int {{ return {v}; }}
fn core_box() -> CoreBox {{ return CoreBox {{ v: {v} }}; }}
"""


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure22-c"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    # ---- colliding plain file imports ----
    util = {
        "v1/util.yev":
            "const UTIL_TAG: Int = 1;\n"
            "struct UtilBox { v: Int }\n"
            "macro util_macro(x) => x + 1;\n"
            "fn util_value() -> Int { return 1; }\n"
            "fn only_first() -> Int { return 10; }\n"
            "fn util_box() -> UtilBox { return UtilBox { v: 1 }; }\n",
        "v2/util.yev":
            "const UTIL_TAG: Int = 2;\n"
            "struct UtilBox { v: Int }\n"
            "macro util_macro(x) => x + 2;\n"
            "fn util_value() -> Int { return 2; }\n"
            "fn only_second() -> Int { return 20; }\n"
            "fn util_box() -> UtilBox { return UtilBox { v: 2 }; }\n",
    }
    r = run_file(tmp, env, "file_direct",
                 'import "v1/util.yev";\nimport "v2/util.yev";\n'
                 "fn main() -> Int {\n"
                 "    let b: v2::UtilBox = v2::util_box();\n"
                 "    println(util_value());\n"
                 "    println(v2::util_value());\n"
                 "    println(UTIL_TAG + v2::UTIL_TAG);\n"
                 "    println(only_first() + v2::only_second());\n"
                 "    println(util_macro!(10));\n"
                 "    println(v2::util_macro!(10));\n"
                 "    println(b.v);\n"
                 "    return 0;\n}\n", util)
    check("plain file imports collide: first plain, second dir::",
          r.returncode == 0 and r.stdout == "1\n2\n3\n30\n11\n12\n2\n",
          r.stdout + r.stderr)
    # Reverse order swaps which copy is plain.
    r = run_file(tmp, env, "file_reverse",
                 'import "v2/util.yev";\nimport "v1/util.yev";\n'
                 "fn main() -> Int { println(util_value()); "
                 "println(v1::util_value()); return 0; }\n", util)
    check("plain file imports reversed order",
          r.returncode == 0 and r.stdout == "2\n1\n",
          r.stdout + r.stderr)
    # Transitive: each importer binds its own copy,
    # macros included.
    files = dict(util)
    files["mid1.yev"] = ('import "v1/util.yev";\n'
                         "fn mid1_val() -> Int "
                         "{ return util_value() * 10 + util_macro!(0); }\n")
    files["mid2.yev"] = ('import "v2/util.yev";\n'
                         "fn mid2_val() -> Int "
                         "{ return util_value() * 10 + util_macro!(0); }\n")
    r = run_file(tmp, env, "file_transitive",
                 'import "mid1.yev";\nimport "mid2.yev";\n'
                 "fn main() -> Int { println(mid1_val()); "
                 "println(mid2_val()); return 0; }\n", files)
    check("transitive plain file imports bind per importer",
          r.returncode == 0 and r.stdout == "11\n22\n",
          r.stdout + r.stderr)
    # Overload-compatible file imports stay one
    # overload set (no mangling, no qualifier needed).
    r = run_file(tmp, env, "file_overload",
                 'import "a.yev";\nimport "b.yev";\n'
                 "fn main() -> Int { println(pick(1)); "
                 'println(pick("x")); return 0; }\n',
                 {"a.yev": "fn pick(n: Int) -> Int { return n + 1; }\n",
                  "b.yev": "fn pick(s: String) -> Int "
                           "{ return s.len() + 10; }\n"})
    check("overload-compatible plain file imports unchanged",
          r.returncode == 0 and r.stdout == "2\n11\n",
          r.stdout + r.stderr)
    # Same directory name from two trees: the second
    # qualifier is disambiguated, names never duplicate.
    files = {
        "v1/util.yev": "fn util_value() -> Int { return 1; }\n",
        "x/v2/util.yev": "fn util_value() -> Int { return 2; }\n",
        "y/v2/util.yev": "fn util_value() -> Int { return 3; }\n",
    }
    r = run_file(tmp, env, "file_disambiguate",
                 'import "v1/util.yev";\n'
                 'import "x/v2/util.yev";\n'
                 'import "y/v2/util.yev";\n'
                 "fn main() -> Int { println(util_value()); "
                 "println(v2::util_value()); "
                 "println(v2_2::util_value()); return 0; }\n", files)
    check("third plain file copy: disambiguated qualifier",
          r.returncode == 0 and r.stdout == "1\n2\n3\n",
          r.stdout + r.stderr)

    # ---- second-version macros + contracts ----
    for version, value in (("1.0.0", 1), ("2.0.0", 2), ("3.0.0", 3)):
        publish(tmp, env, "core", version,
                CORE.format(v=value, bal=value * 100))
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'core2 = { package = "core", version = "^2.0.0" }\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             "fn main() -> Int {\n"
             "    println(core_value());\n"
             "    println(core2::core_value());\n"
             "    println(core_macro!(10));\n"
             "    println(core2::core_macro!(10));\n"
             "    println(core_twice!(10));\n"
             "    println(core2::core_twice!(10));\n"
             "    return 0;\n}\n")
    r, out, _ = build_app(app, env)
    check("second-version macros qualified, sibling macro binds own copy",
          out is not None and out.stdout == "1\n2\n11\n12\n12\n14\n",
          r.stdout + r.stderr)
    # Contract + invariant of the second version,
    # reached through a qualified parent; the plain
    # parent still binds the first version.
    subclass = """
class Fast{tag} extends {parent} {{
    pub fn new() -> Fast{tag} {{ return Fast{tag} {{}}; }}
    override fn withdraw(self: &mut Self, amount: Int) -> Int {{
        self.balance = self.balance - amount;
        return self.balance;
    }}
}}
"""
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'core2 = { package = "core", version = "^2.0.0" }\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             + subclass.format(tag="1", parent="CoreBase")
             + subclass.format(tag="2", parent="core2::CoreBase")
             + "fn main() -> Int {\n"
               "    var a = Fast1::new();\n"
               "    var b = Fast2::new();\n"
               "    println(a.withdraw(30));\n"
               "    println(b.withdraw(30));\n"
               "    return 0;\n}\n")
    r, out, _ = build_app(app, env)
    check("second-version contract parent qualified, balances per version",
          out is not None and out.stdout == "70\n170\n",
          r.stdout + r.stderr)
    # The second version's precondition is enforced
    # on the qualified subclass (not the first's).
    write(app / "src/main.yev",
          'import "pkg:core1";\nimport "pkg:core2";\n'
          + subclass.format(tag="2", parent="core2::CoreBase")
          + "fn main() -> Int { var b = Fast2::new(); "
            "println(b.withdraw(0 - 5)); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("second-version precondition enforced via qualified parent",
          r.returncode == 0 and out is not None
          and out.returncode != 0
          and "contract violation: precondition" in out.stderr,
          r.stdout + r.stderr
          + (out.stdout + out.stderr if out else ""))
    # Invariant of the second version chains: a
    # withdrawal past its (larger) balance violates
    # the parent invariant, not the first version's.
    write(app / "src/main.yev",
          'import "pkg:core1";\nimport "pkg:core2";\n'
          + subclass.format(tag="2", parent="core2::CoreBase")
          + "fn main() -> Int { var b = Fast2::new(); "
            "println(b.withdraw(250)); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("second-version invariant chained via qualified parent",
          r.returncode == 0 and out is not None
          and out.returncode != 0
          and "contract violation" in out.stderr,
          r.stdout + r.stderr
          + (out.stdout + out.stderr if out else ""))

    # ---- third distinct entry under the same alias ----
    publish(tmp, env, "mid3", "1.0.0",
            'import "pkg:core2";\n'
            "fn mid3_val() -> Int "
            "{ return core_value() * 10 + core_macro!(0); }\n"
            "fn mid3_qualified() -> Int "
            "{ return core2::core_value(); }\n",
            deps='core2 = { package = "core", version = "^3.0.0" }\n')
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'core2 = { package = "core", version = "^2.0.0" }\n'
             'mid3 = "^1.0.0"\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             'import "pkg:mid3";\n'
             "fn main() -> Int {\n"
             "    println(core_value());\n"
             "    println(core2::core_value());\n"
             "    println(mid3_val());\n"
             "    println(mid3_qualified());\n"
             "    println(core2::core_macro!(10));\n"
             "    return 0;\n}\n")
    r, out, lock = build_app(app, env)
    check("third entry same alias: distinct mangled copy, own binding",
          out is not None and out.stdout == "1\n2\n33\n3\n12\n"
          and 'dependency = "core 3.0.0 ' in lock,
          r.stdout + r.stderr + lock)

    # ---- pub import re-export of a second version ----
    publish(tmp, env, "reexp", "1.0.0",
            'pub import "pkg:core";\n'
            "fn reexp_val() -> Int { return core_value(); }\n",
            deps='core = "^2.0.0"\n')
    make_app(app, 'core = "^1.0.0"\nreexp = "^1.0.0"\n',
             'import "pkg:core";\nimport "pkg:reexp";\n'
             "fn main() -> Int {\n"
             "    println(core_value());\n"
             "    println(reexp_val());\n"
             "    println(reexp::core_value());\n"
             "    println(core_macro!(10));\n"
             "    println(reexp::core_macro!(10));\n"
             "    return 0;\n}\n")
    r, out, _ = build_app(app, env)
    check("re-exported second version reached as reexporter::name",
          out is not None and out.stdout == "1\n2\n2\n11\n12\n",
          r.stdout + r.stderr)
    # With no earlier provider, the re-export is
    # plain: plain names bind the re-exported copy.
    make_app(app, 'reexp = "^1.0.0"\n',
             'import "pkg:reexp";\n'
             "fn main() -> Int {\n"
             "    println(core_value());\n"
             "    println(core_macro!(10));\n"
             "    println(CORE_TAG);\n"
             "    return 0;\n}\n")
    r, out, _ = build_app(app, env)
    check("re-exported second version plainly re-exported alone",
          out is not None and out.stdout == "2\n12\n2\n",
          r.stdout + r.stderr)
    # Re-export first, then the first version renamed:
    # plain binds the re-export, qualified the other.
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0" }\n'
             'reexp = "^1.0.0"\n',
             'import "pkg:reexp";\nimport "pkg:core1";\n'
             "fn main() -> Int { println(core_value()); "
             "println(core1::core_value()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("re-export first binds plain, later version qualified",
          out is not None and out.stdout == "2\n1\n",
          r.stdout + r.stderr)
    # Alias import of the re-exporter reaches the
    # re-exported declarations too.
    make_app(app, 'core = "^1.0.0"\nreexp = "^1.0.0"\n',
             'import "pkg:core";\nimport "pkg:reexp" as r;\n'
             "fn main() -> Int { println(core_value()); "
             "println(r::core_value()); "
             "println(r::reexp_val()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("alias import of re-exporter reaches re-exported decls",
          out is not None and out.stdout == "1\n2\n2\n",
          r.stdout + r.stderr)

    # ---- two path/workspace sources of one package ----
    for dirname, version, value in (("pa", "1.0.0", 1),
                                    ("pb", "2.0.0", 2),
                                    ("pc", "1.0.0", 3)):
        write(tmp / dirname / "yev.toml",
              f'[package]\nname = "core"\nversion = "{version}"\n'
              'entry = "src/lib.yev"\n\n[dependencies]\n')
        write(tmp / dirname / "src/lib.yev",
              f"macro core_macro(x) => x + {value};\n"
              f"fn core_value() -> Int {{ return {value}; }}\n")
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0", '
             'path = "../pa" }\n'
             'core2 = { package = "core", version = "^2.0.0", '
             'path = "../pb" }\n',
             'import "pkg:core1";\nimport "pkg:core2";\n'
             "fn main() -> Int { println(core_value()); "
             "println(core2::core_value()); "
             "println(core2::core_macro!(10)); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("two path sources, two versions, coexist",
          out is not None and out.stdout == "1\n2\n12\n",
          r.stdout + r.stderr)
    r, out, _ = build_app(app, env, "--locked")
    check("two path sources build --locked",
          out is not None and out.stdout == "1\n2\n12\n",
          r.stdout + r.stderr)
    # One version from two trees.
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0", '
             'path = "../pa" }\n'
             'core3 = { package = "core", version = "^1.0.0", '
             'path = "../pc" }\n',
             'import "pkg:core1";\nimport "pkg:core3";\n'
             "fn main() -> Int { println(core_value()); "
             "println(core3::core_value()); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("two path sources, one version, distinct entries",
          out is not None and out.stdout == "1\n3\n",
          r.stdout + r.stderr)
    # Path source beside a workspace member.
    ws = tmp / "ws"
    write(ws / "yev.toml", '[workspace]\nmembers = ["app", "corew"]\n')
    write(ws / "corew/yev.toml",
          '[package]\nname = "core"\nversion = "1.0.0"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n')
    write(ws / "corew/src/lib.yev",
          "fn core_value() -> Int { return 1; }\n")
    write(ws / "app/yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core = "^1.0.0"\n'
          'core2 = { package = "core", version = "^2.0.0", '
          'path = "../../pb" }\n')
    write(ws / "app/src/main.yev",
          'import "pkg:core";\nimport "pkg:core2";\n'
          "fn main() -> Int { println(core_value()); "
          "println(core2::core_value()); return 0; }\n")
    r = run([str(YEVC), "build", str(ws / "app")], env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("path source beside workspace member coexists",
          out is not None and out.stdout == "1\n2\n",
          r.stdout + r.stderr)
    r = run([str(YEVC), "build", str(ws / "app"), "--locked"],
            env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("path + workspace build --locked",
          out is not None and out.stdout == "1\n2\n",
          r.stdout + r.stderr)
    # A dev-only path source does not mark the normal
    # path source of the same name+version dev-only.
    make_app(app,
             'core1 = { package = "core", version = "^1.0.0", '
             'path = "../pa" }\n',
             'import "pkg:core1";\n'
             "fn main() -> Int { println(core_value()); return 0; }\n",
             dev='core3 = { package = "core", version = "^1.0.0", '
                 'path = "../pc" }\n')
    write(app / "tests/dev_core.yev",
          'import "pkg:core3";\n'
          "fn test_dev_core() -> Bool "
          "{ return core3::core_value() == 3; }\n")
    r, out, _ = build_app(app, env)
    check("dev path source beside normal path source builds",
          out is not None and out.stdout == "1\n",
          r.stdout + r.stderr)
    r = run([str(YEVC), "test", str(app), "--locked"], env=env)
    check("dev path source test --locked binds its tree",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    if (app / "tests").exists():
        shutil.rmtree(app / "tests")

    # Example runs.
    example = ROOT / "examples" / "closure22_c.yev"
    r = run([str(YEVC), "run", str(example)], env=env, cwd=tmp)
    check("example closure22_c runs",
          r.returncode == 0 and "v2::util_value" in r.stdout
          and "reexp::core_value" in r.stdout,
          r.stdout + r.stderr)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
