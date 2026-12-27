#!/usr/bin/env python3
"""Closure batch 23 track C checks (plain imports / loader).

Closes every plain-import remainder named in
docs/closure22-c.md:

- A declaration colliding with the importing file's
  own declaration mangles the import (own keeps the
  plain name, the import is reached qualified),
  macros included; overload-compatible own
  declarations are unchanged.
- A generic function and a non-generic overload of
  one name across plain file imports form one
  overload set in either order, with qualified and
  explicit-generic qualified calls.
- Two workspace members declaring one package name
  are distinct graph entries; a requirement binds
  the member whose version satisfies it, and an
  ambiguous requirement is refused by name.
- A hyphenated qualifier is written as-is
  (`core-lib::name`, macro, type, parent, pattern,
  reflection), beside its sanitized form.
- Reflection forms take a qualified type
  (`field_count!(v2::Box)` and friends).
- A qualified enum-variant pattern
  (`v2::Mood::Wild(n)`) is parser syntax in every
  import form.

Audit tails closed here too: qualified struct
literals, qualified generic types and generic
calls, qualified impl/extension/companion targets,
qualified trait bounds / implements / dyn / impl
trait names, qualified class and struct patterns,
a hyphenated import alias, and qualified
references inside let-chain statement forms.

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


UTIL = {
    "v1/util.yev":
        "const UTIL_TAG: Int = 1;\n"
        "struct Box { a: Int }\n"
        "enum Mood { Calm, Wild(Int) }\n"
        "macro util_macro(x) => x + 1;\n"
        "fn util_value() -> Int { return 1; }\n"
        "fn make() -> Box { return Box { a: 1 }; }\n"
        "fn mood() -> Mood { return Mood::Wild(1); }\n",
    "v2/util.yev":
        "const UTIL_TAG: Int = 2;\n"
        "struct Box { a: Int, b: Int }\n"
        "enum Mood { Calm, Wild(Int) }\n"
        "macro util_macro(x) => x + 2;\n"
        "fn util_value() -> Int { return 2; }\n"
        "fn make() -> Box { return Box { a: 2, b: 3 }; }\n"
        "fn mood() -> Mood { return Mood::Wild(2); }\n",
}


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure23-c"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    # ---- own-declaration collision ----
    r = run_file(tmp, env, "own_fn",
                 'import "v1/util.yev";\n'
                 "fn util_value() -> Int { return 99; }\n"
                 "fn main() -> Int { println(util_value()); "
                 "println(v1::util_value()); "
                 "println(UTIL_TAG); return 0; }\n", UTIL)
    check("own fn collides: own plain, import qualified",
          r.returncode == 0 and r.stdout == "99\n1\n1\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "own_struct",
                 'import "v1/util.yev";\n'
                 "struct Box { z: Int }\n"
                 "fn main() -> Int { let b = Box { z: 9 }; "
                 "println(b.z); println(field_count!(Box)); "
                 "println(field_count!(v1::Box)); "
                 "let c: v1::Box = v1::make(); println(c.a); "
                 "return 0; }\n", UTIL)
    check("own struct collides: own plain, qualified type+reflection",
          r.returncode == 0 and r.stdout == "9\n1\n1\n1\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "own_macro",
                 'import "v1/util.yev";\n'
                 "macro util_macro(x) => x + 100;\n"
                 "fn main() -> Int { println(util_macro!(1)); "
                 "println(v1::util_macro!(1)); "
                 "println(util_value()); return 0; }\n", UTIL)
    check("own macro collides: own plain, import macro qualified",
          r.returncode == 0 and r.stdout == "101\n2\n1\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "own_const_enum",
                 'import "v1/util.yev";\n'
                 "const UTIL_TAG: Int = 99;\n"
                 "enum Mood { Calm, Wild(Int), Extra }\n"
                 "fn main() -> Int { println(UTIL_TAG); "
                 "println(v1::UTIL_TAG); "
                 "println(variant_count!(Mood)); "
                 "println(variant_count!(v1::Mood)); "
                 "println(match v1::mood() "
                 "{ v1::Mood::Wild(n) => n, _ => 0 }); "
                 "return 0; }\n", UTIL)
    check("own const+enum collide: own plain, import qualified",
          r.returncode == 0 and r.stdout == "99\n1\n3\n2\n1\n",
          r.stdout + r.stderr)
    # Own overload with different parameters is
    # unchanged: one overload set, no mangling.
    r = run_file(tmp, env, "own_overload",
                 'import "v1/util.yev";\n'
                 "fn util_value(x: Int) -> Int { return x + 90; }\n"
                 "fn main() -> Int { println(util_value()); "
                 "println(util_value(1)); return 0; }\n", UTIL)
    check("own overload-compatible fn unchanged",
          r.returncode == 0 and r.stdout == "1\n91\n",
          r.stdout + r.stderr)
    # Transitive: a mid file's own declaration wins
    # in that file; the root's plain import of the
    # same file still binds the imported copy plain.
    files = dict(UTIL)
    files["mid.yev"] = ('import "v1/util.yev";\n'
                        "fn util_value() -> Int { return 50; }\n"
                        "fn mid_val() -> Int { return util_value(); }\n"
                        "fn mid_qualified() -> Int "
                        "{ return v1::util_value(); }\n")
    r = run_file(tmp, env, "own_transitive",
                 'import "v1/util.yev";\nimport "mid.yev";\n'
                 "fn main() -> Int { println(util_value()); "
                 "println(mid_val()); println(mid_qualified()); "
                 "return 0; }\n", files)
    check("transitive own collision: per-file plain binding",
          r.returncode == 0 and r.stdout == "1\n50\n1\n",
          r.stdout + r.stderr)
    # Own generic vs imported generic: own plain,
    # imported qualified (explicit generic form too).
    r = run_file(tmp, env, "own_generic",
                 'import "a.yev";\n'
                 "fn pick<T>(x: T) -> Int { return 99; }\n"
                 "fn main() -> Int { println(pick(1)); "
                 "println(a::pick(1)); "
                 "println(a::pick::<Int>(1)); return 0; }\n",
                 {"a.yev": "fn pick<T>(x: T) -> Int { return 1; }\n"})
    check("own generic collides with imported generic",
          r.returncode == 0 and r.stdout == "99\n1\n1\n",
          r.stdout + r.stderr)

    # ---- generic + non-generic overload ----
    gen = {"a.yev": "fn pick<T>(x: T) -> Int { return 1; }\n",
           "b.yev": "fn pick(x: Int) -> Int { return 2; }\n"}
    for name, order in (("gen_first", ("a", "b")),
                        ("gen_second", ("b", "a"))):
        r = run_file(tmp, env, name,
                     f'import "{order[0]}.yev";\n'
                     f'import "{order[1]}.yev";\n'
                     "fn main() -> Int { println(pick(1)); "
                     'println(pick("s")); '
                     "println(pick::<Int>(1)); "
                     "println(a::pick::<Int>(1)); "
                     "println(b::pick(1)); return 0; }\n", gen)
        check(f"generic+non-generic overload set ({name})",
              r.returncode == 0 and r.stdout == "2\n1\n1\n1\n2\n",
              r.stdout + r.stderr)

    # ---- qualified reflection ----
    r = run_file(tmp, env, "reflection",
                 'import "v1/util.yev";\nimport "v2/util.yev";\n'
                 "fn main() -> Int {\n"
                 "    println(field_count!(Box));\n"
                 "    println(field_count!(v2::Box));\n"
                 "    println(field_names!(v2::Box)[1]);\n"
                 '    println(has_field!(v2::Box, "b"));\n'
                 '    println(has_field!(Box, "b"));\n'
                 "    println(variant_count!(v2::Mood));\n"
                 "    println(variant_names!(v2::Mood)[1]);\n"
                 "    println(type_name!(Box));\n"
                 "    println(type_name!(v2::Box));\n"
                 "    return 0;\n}\n", UTIL)
    check("qualified reflection forms reach second copy",
          r.returncode == 0 and r.stdout ==
          "1\n2\nb\ntrue\nfalse\n2\nWild\nBox\nv2::Box\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflection_alias",
                 'import "v1/util.yev";\n'
                 'import "v2/util.yev" as other;\n'
                 "fn main() -> Int { "
                 "println(field_count!(other::Box)); "
                 "println(type_name!(other::Box)); return 0; }\n",
                 UTIL)
    check("alias-qualified reflection",
          r.returncode == 0 and r.stdout == "2\nother::Box\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflection_names",
                 'import "v2/util.yev" { Box as Box2 };\n'
                 "fn main() -> Int { "
                 "println(field_count!(Box2)); return 0; }\n",
                 UTIL)
    check("names-renamed reflection",
          r.returncode == 0 and r.stdout == "2\n",
          r.stdout + r.stderr)

    # ---- qualified enum-variant patterns ----
    r = run_file(tmp, env, "pattern",
                 'import "v1/util.yev";\nimport "v2/util.yev";\n'
                 "fn main() -> Int {\n"
                 "    println(match mood() "
                 "{ Mood::Wild(n) => n, _ => 0 });\n"
                 "    println(match v2::mood() "
                 "{ v2::Mood::Wild(n) => n, "
                 "v2::Mood::Calm => 0 });\n"
                 "    println(match (v2::mood(), 7) "
                 "{ (v2::Mood::Wild(n), m) => n + m, "
                 "_ => 0 });\n"
                 "    if let v2::Mood::Wild(n) = v2::mood() "
                 "{ println(n + 10); }\n"
                 "    let v2::Mood::Wild(n) = v2::mood() "
                 "else { return 1; };\n"
                 "    println(n + 20);\n"
                 "    return 0;\n}\n", UTIL)
    check("qualified enum-variant patterns (match/tuple/if-let/let)",
          r.returncode == 0 and r.stdout == "1\n2\n9\n12\n22\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pattern_alias",
                 'import "v1/util.yev";\n'
                 'import "v2/util.yev" as other;\n'
                 "fn main() -> Int { "
                 "println(match other::mood() "
                 "{ other::Mood::Wild(n) => n, _ => 0 }); "
                 "return 0; }\n", UTIL)
    check("alias-qualified enum-variant pattern",
          r.returncode == 0 and r.stdout == "2\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pattern_wrong_owner",
                 'import "v1/util.yev";\nimport "v2/util.yev";\n'
                 "fn main() -> Int { "
                 "println(match mood() "
                 "{ v2::Mood::Wild(n) => n, _ => 0 }); "
                 "return 0; }\n", UTIL)
    check("qualified pattern wrong owner refused",
          r.returncode != 0 and "does not match" in r.stderr,
          r.stdout + r.stderr)

    # ---- audit: qualified forms ----
    r = run_file(tmp, env, "qualified_struct_lit",
                 'import "v1/util.yev";\nimport "v2/util.yev";\n'
                 "fn main() -> Int { "
                 "let b = v2::Box { a: 2, b: 3 }; "
                 "println(b.a + b.b); "
                 "println(match b { v2::Box { b: n, .. } => n }); "
                 "return 0; }\n", UTIL)
    check("qualified struct literal + struct pattern",
          r.returncode == 0 and r.stdout == "5\n3\n",
          r.stdout + r.stderr)
    audit = {
        "a.yev":
            "struct Box<T> { v: Int }\n"
            "trait Show { fn show(self: &Self) -> Int; }\n"
            "impl Show for Box<Int> "
            "{ fn show(self: &Self) -> Int { return self.v; } }\n"
            "fn make() -> Box<Int> { return Box { v: 1 }; }\n",
        "b.yev":
            "struct Box<T> { v: Int, w: Int }\n"
            "trait Show { fn show(self: &Self) -> Int; }\n"
            "impl Show for Box<Int> "
            "{ fn show(self: &Self) -> Int { return self.w; } }\n"
            "fn make() -> Box<Int> "
            "{ return Box { v: 2, w: 3 }; }\n",
    }
    r = run_file(tmp, env, "qualified_generic_type",
                 'import "a.yev";\nimport "b.yev";\n'
                 "fn main() -> Int { "
                 "let x: b::Box<Int> = b::make(); "
                 "println(x.w); return 0; }\n", audit)
    check("qualified generic type",
          r.returncode == 0 and r.stdout == "3\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "qualified_impl_trait",
                 'import "a.yev";\nimport "b.yev";\n'
                 "impl b::Box<Int> { "
                 "fn extra(self: &Self) -> Int "
                 "{ return self.w + 10; } }\n"
                 "fn use_it<T: b::Show>(x: T) -> Int "
                 "{ return x.show(); }\n"
                 "fn main() -> Int { "
                 "println(b::make().extra()); "
                 "println(use_it(b::make())); "
                 "let d: dyn b::Show = b::make(); "
                 "println(d.show()); return 0; }\n", audit)
    check("qualified impl target, trait bound, dyn trait",
          r.returncode == 0 and r.stdout == "13\n3\n3\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "qualified_extension",
                 'import "a.yev";\nimport "b.yev";\n'
                 "extension b::Box { "
                 "fn extra(self: &Self) -> Int "
                 "{ return self.w + 20; } }\n"
                 "fn main() -> Int { "
                 "println(b::make().extra()); return 0; }\n",
                 audit)
    check("qualified extension target",
          r.returncode == 0 and r.stdout == "23\n",
          r.stdout + r.stderr)

    # ---- hyphenated qualifier ----
    core_lib = (
        "struct Box { a: Int }\n"
        "enum Mood { Calm, Wild(Int) }\n"
        "macro lib_macro(x) => x + __V__;\n"
        "abstract class LibBase {\n"
        "    protected balance: Int = __BAL__,\n"
        "    invariant self.balance >= 0\n"
        "    abstract fn withdraw(self: &mut Self, "
        "amount: Int) -> Int\n"
        "        requires amount > 0\n"
        "        ensures result >= 0;\n"
        "}\n"
        "fn lib_value() -> Int { return __V__; }\n"
        "fn make() -> Box { return Box { a: __V__ }; }\n"
        "fn mood() -> Mood { return Mood::Wild(__V__); }\n")
    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        publish(tmp, env, "core-lib", version,
                core_lib.replace("__V__", str(value))
                .replace("__BAL__", str(value * 100)))
    make_app(app,
             'core-lib = "^1.0.0"\n'
             'core2 = { package = "core-lib", '
             'version = "^2.0.0" }\n',
             'import "pkg:core-lib";\nimport "pkg:core2";\n'
             "class Fast extends core-lib::LibBase {\n"
             "    pub fn new() -> Fast { return Fast {}; }\n"
             "    override fn withdraw(self: &mut Self, "
             "amount: Int) -> Int {\n"
             "        self.balance = self.balance - amount;\n"
             "        return self.balance;\n"
             "    }\n"
             "}\n"
             "fn main() -> Int {\n"
             "    println(lib_value());\n"
             "    println(core-lib::lib_value());\n"
             "    println(core_lib::lib_value());\n"
             "    println(core2::lib_value());\n"
             "    println(core-lib::lib_macro!(10));\n"
             "    let b: core-lib::Box = core-lib::make();\n"
             "    println(b.a);\n"
             "    println(field_count!(core-lib::Box));\n"
             "    println(match core-lib::mood() "
             "{ core-lib::Mood::Wild(n) => n, _ => 0 });\n"
             "    println(Fast::new().withdraw(30));\n"
             "    return 0;\n}\n")
    r, out, _ = build_app(app, env)
    check("hyphenated package qualifier in every position",
          out is not None and
          out.stdout == "1\n1\n1\n2\n11\n1\n1\n1\n70\n",
          r.stdout + r.stderr)
    # Hyphenated alias and hyphenated file directory.
    make_app(app, 'core-lib = "^2.0.0"\n',
             'import "pkg:core-lib" as my-lib;\n'
             "fn main() -> Int { "
             "println(my-lib::lib_value()); "
             "println(my_lib::lib_value()); "
             "println(my-lib::lib_macro!(10)); return 0; }\n")
    r, out, _ = build_app(app, env)
    check("hyphenated import alias",
          out is not None and out.stdout == "2\n2\n12\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "hyphen_dir",
                 'import "my-dir/util.yev";\n'
                 'import "other/util.yev";\n'
                 "fn main() -> Int { println(util_value()); "
                 "println(my-dir::util_value()); "
                 "println(my_dir::util_value()); "
                 "println(other::util_value()); return 0; }\n",
                 {"my-dir/util.yev":
                  "fn util_value() -> Int { return 1; }\n",
                  "other/util.yev":
                  "fn util_value() -> Int { return 2; }\n"})
    check("hyphenated file-directory qualifier",
          r.returncode == 0 and r.stdout == "1\n1\n1\n2\n",
          r.stdout + r.stderr)

    # ---- two workspace members, one package name ----
    ws = tmp / "ws"
    write(ws / "yev.toml",
          '[workspace]\nmembers = ["app", "corea", "coreb"]\n')
    for dirname, version, value in (("corea", "1.0.0", 1),
                                    ("coreb", "2.0.0", 2)):
        write(ws / dirname / "yev.toml",
              f'[package]\nname = "core"\nversion = "{version}"\n'
              'entry = "src/lib.yev"\n\n[dependencies]\n')
        write(ws / dirname / "src/lib.yev",
              f"macro core_macro(x) => x + {value};\n"
              f"fn core_value() -> Int {{ return {value}; }}\n")
    write(ws / "app/yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core1 = { package = "core", version = "^1.0.0" }\n'
          'core2 = { package = "core", version = "^2.0.0" }\n')
    write(ws / "app/src/main.yev",
          'import "pkg:core1";\nimport "pkg:core2";\n'
          "fn main() -> Int { println(core_value()); "
          "println(core2::core_value()); "
          "println(core2::core_macro!(10)); return 0; }\n")
    r = run([str(YEVC), "build", str(ws / "app")], env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("two workspace members one name, renamed deps",
          out is not None and out.stdout == "1\n2\n12\n",
          r.stdout + r.stderr)
    r = run([str(YEVC), "build", str(ws / "app"), "--locked"],
            env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("two workspace members one name, build --locked",
          out is not None and out.stdout == "1\n2\n12\n",
          r.stdout + r.stderr)
    # A plain dependency binds the member whose
    # version satisfies its requirement.
    write(ws / "app/yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core = "^2.0.0"\n')
    write(ws / "app/src/main.yev",
          'import "pkg:core";\n'
          "fn main() -> Int { println(core_value()); "
          "println(core::core_value()); return 0; }\n")
    if (ws / "yev.lock").exists():
        (ws / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(ws / "app")], env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("plain dep binds satisfying same-name member",
          out is not None and out.stdout == "2\n2\n",
          r.stdout + r.stderr)
    # Same version from two members: ambiguous,
    # refused by name; a path dependency picks one.
    write(ws / "coreb/yev.toml",
          '[package]\nname = "core"\nversion = "1.0.0"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n')
    write(ws / "app/yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core = "^1.0.0"\n')
    if (ws / "yev.lock").exists():
        (ws / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(ws / "app")], env=env)
    check("ambiguous same-name members refused by name",
          r.returncode != 0 and "workspace members" in
          (r.stdout + r.stderr),
          r.stdout + r.stderr)
    write(ws / "app/yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n'
          'core = { package = "core", version = "^1.0.0", '
          'path = "../coreb" }\n')
    if (ws / "yev.lock").exists():
        (ws / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(ws / "app")], env=env)
    out = run([str(ws / "app/build/app")], env=env) \
        if r.returncode == 0 else None
    check("path dependency disambiguates same-name members",
          out is not None and out.stdout == "2\n2\n",
          r.stdout + r.stderr)

    # Audit: re-export beside an own collision, and
    # qualified class/companion/implements forms.
    files = {
        "v1/inner.yev":
            "fn inner_value() -> Int { return 10; }\n",
        "v1/util.yev":
            'pub import "inner.yev";\n'
            "macro util_macro(x) => x + 1;\n"
            "fn util_value() -> Int { return 1; }\n",
        "mid.yev":
            'pub import "v1/util.yev";\n'
            "macro util_macro(x) => x + 100;\n"
            "fn util_value() -> Int { return 50; }\n",
    }
    r = run_file(tmp, env, "reexport_own",
                 'import "mid.yev";\n'
                 "fn main() -> Int { println(util_value()); "
                 "println(mid::util_value()); "
                 "println(util_macro!(1)); "
                 "println(mid::util_macro!(1)); "
                 "println(inner_value()); return 0; }\n",
                 files)
    check("re-export beside own collision: plain own, qualified import",
          r.returncode == 0 and r.stdout == "50\n1\n101\n2\n10\n",
          r.stdout + r.stderr)
    files = {
        "v2/util.yev":
            "class Animal { pub legs: Int = 4, "
            "pub fn new() -> Animal { return Animal {}; } }\n"
            "class Dog extends Animal { "
            "pub fn new() -> Dog { return Dog {}; } }\n"
            "fn dog() -> Animal { return Dog::new(); }\n"
            "trait Show { fn show(self: &Self) -> Int; }\n"
            "struct Box { v: Int }\n"
            "companion Box { fn make() -> Box "
            "{ return Box { v: 3 }; } }\n",
    }
    r = run_file(tmp, env, "qualified_class_forms",
                 'import "v2/util.yev";\n'
                 "class C implements v2::Show { "
                 "pub fn new() -> C { return C {}; } }\n"
                 "impl v2::Show for C { "
                 "fn show(self: &Self) -> Int { return 5; } }\n"
                 "companion v2::Box { "
                 "fn extra() -> Int { return 9; } }\n"
                 "fn main() -> Int { "
                 "println(match v2::dog() "
                 "{ v2::Dog(d) => d.legs, _ => 0 }); "
                 "println(C::new().show()); "
                 "println(v2::Box::make().v); "
                 "println(v2::Box::extra()); "
                 "println(field_count!(v2::Dog)); "
                 "return 0; }\n", files)
    check("qualified class pattern/implements/companion/class reflection",
          r.returncode == 0 and r.stdout == "4\n5\n3\n9\n1\n",
          r.stdout + r.stderr)
    # A subtraction whose right side is qualified
    # keeps its meaning (the hyphenated qualifier
    # form is written without spaces).
    r = run_file(tmp, env, "hyphen_subtraction",
                 'import "v1/util.yev";\n'
                 "fn main() -> Int { let core = 10; "
                 "println(core - v1::util_value()); "
                 "return 0; }\n", UTIL)
    check("subtraction before a qualified name unchanged",
          r.returncode == 0 and r.stdout == "9\n",
          r.stdout + r.stderr)

    # Audit: an own collision inside an alias/names
    # import target.
    files = dict(UTIL)
    files["richmid.yev"] = (
        'import "v1/util.yev";\n'
        "fn util_value() -> Int { return 50; }\n"
        "fn mid_val() -> Int { return util_value(); }\n"
        "fn mid_qualified() -> Int "
        "{ return v1::util_value(); }\n")
    r = run_file(tmp, env, "rich_own_alias",
                 'import "richmid.yev" as m;\n'
                 "fn main() -> Int { println(m::mid_val()); "
                 "println(m::mid_qualified()); "
                 "println(m::util_value()); return 0; }\n",
                 files)
    check("own collision inside alias import target",
          r.returncode == 0 and r.stdout == "50\n1\n50\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rich_own_names",
                 'import "richmid.yev" '
                 "{ mid_val, mid_qualified, util_value };\n"
                 "fn main() -> Int { println(mid_val()); "
                 "println(mid_qualified()); "
                 "println(util_value()); return 0; }\n",
                 files)
    check("own collision inside names import target",
          r.returncode == 0 and r.stdout == "50\n1\n50\n",
          r.stdout + r.stderr)

    # Example runs.
    example = ROOT / "examples" / "closure23_c.yev"
    r = run([str(YEVC), "run", str(example)], env=env, cwd=tmp)
    check("example closure23_c runs",
          r.returncode == 0 and "core-lib::lib_value" in r.stdout
          and "v2::Mood::Wild" in r.stdout,
          r.stdout + r.stderr)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
