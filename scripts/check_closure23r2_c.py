#!/usr/bin/env python3
"""Closure batch 23 round 2 track C checks.

Closes the three plain-import remainders named in
docs/closure23-c.md:

- A qualified overload reference pins its file's
  overload (`a::pick(1)` reaches a's generic even
  when b's concrete overload also matches), while
  the plain name stays the overload set.
- A names-import rename may be hyphenated
  (`{ foo as my-foo }`), usable in every position a
  plain rename is, written without spaces.
- Reflection takes a generic instantiation
  (`field_count!(Box<Int>)`), arity-checked, through
  plain, qualified, hyphenated and renamed heads.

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


def publish(tmp, env, name, version, body):
    lib = tmp / "libs" / f"{name}-{version}"
    if lib.exists():
        shutil.rmtree(lib)
    write(lib / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          'entry = "src/lib.yev"\n\n[dependencies]\n')
    write(lib / "src/lib.yev", body)
    r = run([str(YEVC), "publish", str(lib), str(tmp / "registry")],
            env=env)
    assert r.returncode == 0, f"publish {name} {version}: {r.stderr}"


def make_app(app, deps, main):
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    if (app / "build").exists():
        shutil.rmtree(app / "build")
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n' + deps)
    write(app / "src/main.yev", main)


def build_app(app, env):
    r = run([str(YEVC), "build", str(app)], env=env)
    out = None
    binary = app / "build" / "app"
    if r.returncode == 0 and binary.exists():
        out = run([str(binary)], env=env)
    return r, out


def run_file(tmp, env, name, main, files):
    case = tmp / "files" / name
    if case.exists():
        shutil.rmtree(case)
    for rel, text in files.items():
        write(case / rel, text)
    write(case / "main.yev", main)
    return run([str(YEVC), "run", str(case / "main.yev")],
               env=env, cwd=case)


GEN = {
    "a/lib.yev": "fn pick<T>(x: T) -> Int { return 1; }\n",
    "b/lib.yev": "fn pick(x: Int) -> Int { return 2; }\n",
}
CONCRETE = {
    "a/lib.yev": "fn pick(x: Int) -> Int { return 1; }\n",
    "b/lib.yev": "fn pick(x: String) -> Int { return 2; }\n",
}
LIB = {
    "lib.yev":
        "const TAG: Int = 7;\n"
        "struct Box<T> { v: T, w: Int }\n"
        "enum Mood<T> { Calm, Wild(T) }\n"
        "trait Show { fn show(self: &Self) -> Int; }\n"
        "impl Show for Box<Int> "
        "{ fn show(self: &Self) -> Int { return self.w; } }\n"
        "abstract class Base {\n"
        "    protected balance: Int = 100,\n"
        "    abstract fn withdraw(self: &mut Self, "
        "amount: Int) -> Int\n"
        "        requires amount > 0\n"
        "        ensures result >= 0;\n"
        "}\n"
        "macro twice(x) => x + x;\n"
        "fn foo(x: Int) -> Int { return x + 1; }\n"
        "fn pick<T>(x: T) -> Int { return 1; }\n"
        "fn pick(x: Int) -> Int { return 2; }\n"
        "fn make() -> Box<Int> "
        "{ return Box { v: 3, w: 4 }; }\n"
        "fn mood() -> Mood<Int> "
        "{ return Mood::Wild(5); }\n",
}


def main():
    scratch = ROOT / "target" / "check-tmp" / "closure23r2-c"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    tmp = scratch
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    app = tmp / "app"

    # ---- qualified overload pins its file ----
    for name, order in (("pin_gen_first", ("a", "b")),
                        ("pin_gen_second", ("b", "a"))):
        r = run_file(tmp, env, name,
                     f'import "{order[0]}/lib.yev";\n'
                     f'import "{order[1]}/lib.yev";\n'
                     "fn main() -> Int {\n"
                     "    println(pick(1));\n"
                     '    println(pick("s"));\n'
                     "    println(pick::<Int>(1));\n"
                     "    println(a::pick(1));\n"
                     '    println(a::pick("s"));\n'
                     "    println(a::pick::<Int>(1));\n"
                     "    println(b::pick(1));\n"
                     "    return 0;\n}\n", GEN)
        check(f"qualified generic pins its file ({name})",
              r.returncode == 0 and r.stdout == "2\n1\n1\n1\n1\n1\n2\n",
              r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_concrete",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(pick(1)); "
                 'println(pick("s")); println(a::pick(1)); '
                 'println(b::pick("s")); return 0; }\n',
                 CONCRETE)
    check("qualified concrete overloads pin their files",
          r.returncode == 0 and r.stdout == "1\n2\n1\n2\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_wrong_args",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 'fn main() -> Int { println(a::pick("s")); '
                 "return 0; }\n", CONCRETE)
    check("qualified overload refuses the other file's match",
          r.returncode != 0 and "expected Int, found String" in r.stderr
          and "pick(String)" not in r.stderr,
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_own_concrete",
                 'import "a/lib.yev";\n'
                 "fn pick(x: Int) -> Int { return 99; }\n"
                 "fn main() -> Int { println(pick(1)); "
                 'println(pick("s")); println(a::pick(1)); '
                 "return 0; }\n", GEN)
    check("qualified import pins beside own concrete overload",
          r.returncode == 0 and r.stdout == "99\n1\n1\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_own_generic",
                 'import "b/lib.yev";\n'
                 "fn pick<T>(x: T) -> Int { return 99; }\n"
                 "fn main() -> Int { println(pick(1)); "
                 'println(pick("s")); println(b::pick(1)); '
                 "return 0; }\n", GEN)
    check("qualified import pins beside own generic overload",
          r.returncode == 0 and r.stdout == "2\n99\n2\n",
          r.stdout + r.stderr)
    files = dict(GEN)
    files["mid.yev"] = ('import "a/lib.yev";\n'
                        "fn mid_val() -> Int "
                        "{ return a::pick(1); }\n")
    r = run_file(tmp, env, "pin_transitive",
                 'import "b/lib.yev";\nimport "mid.yev";\n'
                 "fn main() -> Int { println(pick(1)); "
                 "println(mid_val()); return 0; }\n", files)
    check("transitive qualified overload pins its file",
          r.returncode == 0 and r.stdout == "2\n1\n",
          r.stdout + r.stderr)
    files = dict(GEN)
    files["mid.yev"] = 'pub import "a/lib.yev";\n'
    r = run_file(tmp, env, "pin_reexport",
                 'import "b/lib.yev";\nimport "mid.yev";\n'
                 "fn main() -> Int { println(pick(1)); "
                 "println(mid::pick(1)); return 0; }\n", files)
    check("re-export qualified overload pins its file",
          r.returncode == 0 and r.stdout == "2\n1\n",
          r.stdout + r.stderr)
    # Named/default arguments resolve against the
    # pinned file's overload alone.
    named = {
        "a/lib.yev":
            "fn pick(x: Int, y: Int = 10) -> Int "
            "{ return x + y; }\n",
        "b/lib.yev":
            "fn pick(x: String, z: Int = 20) -> Int "
            "{ return z; }\n",
    }
    r = run_file(tmp, env, "pin_named",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(a::pick(1)); "
                 "println(a::pick(y: 5, x: 1)); "
                 'println(b::pick("s")); '
                 'println(b::pick(z: 3, x: "s")); '
                 "return 0; }\n", named)
    check("qualified named/default args pin their file",
          r.returncode == 0 and r.stdout == "11\n6\n20\n3\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_named_wrong",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { "
                 "println(a::pick(z: 5, x: 1)); return 0; }\n",
                 named)
    check("qualified named arg of other file refused",
          r.returncode != 0 and "z" in r.stderr,
          r.stdout + r.stderr)
    # Variadic qualified overload.
    variadic = {
        "a/lib.yev":
            "fn total(xs: ...Int) -> Int {\n"
            "    var s: Int = 0;\n"
            "    for x in xs { s = s + x; }\n"
            "    return s;\n}\n",
        "b/lib.yev":
            "fn total(x: Int) -> Int { return x + 100; }\n",
    }
    r = run_file(tmp, env, "pin_variadic",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(total(1)); "
                 "println(a::total(1, 2, 3)); "
                 "println(b::total(1)); return 0; }\n",
                 variadic)
    check("qualified variadic overload pins its file",
          r.returncode == 0 and r.stdout == "101\n6\n101\n",
          r.stdout + r.stderr)
    # Function value, pipeline, async.
    r = run_file(tmp, env, "pin_value",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int {\n"
                 "    let f: fn(Int) -> Int = a::pick;\n"
                 "    let g: fn(String) -> Int = b::pick;\n"
                 "    let h: fn(Int) -> Int = pick;\n"
                 '    println(f(1) + g("s") + h(1));\n'
                 "    println(1 |> a::pick);\n"
                 "    return 0;\n}\n", CONCRETE)
    check("qualified overload as value and pipeline target",
          r.returncode == 0 and r.stdout == "4\n1\n",
          r.stdout + r.stderr)
    async_files = {
        "a/lib.yev":
            "async fn pick<T>(x: T) -> Int { return 1; }\n",
        "b/lib.yev":
            "async fn pick(x: Int) -> Int { return 2; }\n",
    }
    r = run_file(tmp, env, "pin_async",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(pick(1).join()); "
                 "println(a::pick(1).join()); "
                 "println(b::pick(1).join()); return 0; }\n",
                 async_files)
    check("qualified async overload pins its file",
          r.returncode == 0 and r.stdout == "2\n1\n2\n",
          r.stdout + r.stderr)
    # Deprecated/must-use follow the pinned overload.
    meta = {
        "a/lib.yev":
            '@deprecated("use other")\n'
            "fn pick<T>(x: T) -> Int { return 1; }\n",
        "b/lib.yev": "fn pick(x: Int) -> Int { return 2; }\n",
    }
    r = run_file(tmp, env, "pin_deprecated",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(b::pick(1)); "
                 "println(pick(1)); return 0; }\n", meta)
    check("non-deprecated qualified/plain overload is clean",
          r.returncode == 0 and r.stdout == "2\n2\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_deprecated_plain",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 'fn main() -> Int { println(pick("s")); '
                 "return 0; }\n", meta)
    check("deprecated generic selected plainly is refused",
          r.returncode != 0 and "deprecated" in r.stderr
          and "$pin$" not in r.stderr,
          r.stdout + r.stderr)
    must = {
        "a/lib.yev":
            "@must_use\n"
            "fn pick<T>(x: T) -> Int { return 1; }\n",
        "b/lib.yev": "fn pick(x: Int) -> Int { return 2; }\n",
    }
    r = run_file(tmp, env, "pin_must_use_clean",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { b::pick(1); pick(1); "
                 "return 0; }\n", must)
    check("must-use follows the selected overload (clean)",
          r.returncode == 0, r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_must_use_hit",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { a::pick(1); "
                 "return 0; }\n", must)
    check("must-use follows the selected overload (hit)",
          r.returncode != 0 and "must_use" in r.stderr
          and "$pin$" not in r.stderr,
          r.stdout + r.stderr)
    r = run_file(tmp, env, "pin_deprecated_hit",
                 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                 "fn main() -> Int { println(a::pick(1)); "
                 "return 0; }\n", meta)
    check("deprecated qualified overload is refused by base name",
          r.returncode != 0 and "deprecated" in r.stderr
          and "$pin$" not in r.stderr,
          r.stdout + r.stderr)
    # Hyphenated package qualifier pins too.
    publish(tmp, env, "core-lib", "1.0.0",
            "fn pick<T>(x: T) -> Int { return 1; }\n")
    make_app(app, 'core-lib = "^1.0.0"\n',
             'import "pkg:core-lib";\nimport "b/lib.yev";\n'
             "fn main() -> Int { println(pick(1)); "
             "println(core-lib::pick(1)); "
             "println(core_lib::pick(1)); "
             "println(b::pick(1)); return 0; }\n")
    write(app / "src/b/lib.yev",
          "fn pick(x: Int) -> Int { return 2; }\n")
    r, out = build_app(app, env)
    check("hyphenated qualifier overload pins its package",
          out is not None and out.stdout == "2\n1\n1\n2\n",
          r.stdout + r.stderr)

    # ---- hyphenated names-import rename ----
    r = run_file(tmp, env, "rename_basic",
                 'import "lib.yev" { foo as my-foo, '
                 "TAG as MY-TAG, twice as my-twice };\n"
                 "fn main() -> Int { println(my-foo(1)); "
                 "println(MY-TAG); println(my-twice!(3)); "
                 "let f: fn(Int) -> Int = my-foo; "
                 "println(f(10)); println(1 |> my-foo); "
                 "return 0; }\n", LIB)
    check("hyphenated rename: fn, const, macro, value, pipeline",
          r.returncode == 0 and r.stdout == "2\n7\n6\n11\n2\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rename_types",
                 'import "lib.yev" { Box as My-Box, '
                 "Mood as My-Mood, make as my-make, "
                 "mood as my-mood, Show as My-Show, "
                 "Base as My-Base };\n"
                 "class Fast extends My-Base {\n"
                 "    pub fn new() -> Fast { return Fast {}; }\n"
                 "    override fn withdraw(self: &mut Self, "
                 "amount: Int) -> Int {\n"
                 "        self.balance = self.balance - amount;\n"
                 "        return self.balance;\n"
                 "    }\n"
                 "}\n"
                 "fn use_it<T: My-Show>(x: T) -> Int "
                 "{ return x.show(); }\n"
                 "fn main() -> Int {\n"
                 "    let b: My-Box<Int> = my-make();\n"
                 "    let c = My-Box { v: 1, w: 2 };\n"
                 "    println(b.v + b.w + c.w);\n"
                 "    println(match my-mood() "
                 "{ My-Mood::Wild(n) => n, _ => 0 });\n"
                 "    println(match b "
                 "{ My-Box { w: n, .. } => n });\n"
                 "    println(use_it(b));\n"
                 "    let d: dyn My-Show = b;\n"
                 "    println(d.show());\n"
                 "    println(Fast::new().withdraw(30));\n"
                 "    println(field_count!(My-Box));\n"
                 "    return 0;\n}\n", LIB)
    check("hyphenated rename: type, pattern, bound, dyn, parent",
          r.returncode == 0 and
          r.stdout == "9\n5\n4\n4\n4\n70\n2\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rename_impl",
                 'import "lib.yev" { Box as My-Box, '
                 "Show as My-Show, make as my-make };\n"
                 "extension My-Box { "
                 "fn extra(self: &Self) -> Int "
                 "{ return self.w + 10; } }\n"
                 "companion My-Box { "
                 "fn tag() -> Int { return 9; } }\n"
                 "class C implements My-Show { "
                 "pub fn new() -> C { return C {}; } }\n"
                 "impl My-Show for C { "
                 "fn show(self: &Self) -> Int { return 5; } }\n"
                 "fn main() -> Int { "
                 "println(my-make().extra()); "
                 "println(My-Box::tag()); "
                 "println(C::new().show()); return 0; }\n",
                 LIB)
    check("hyphenated rename: extension, companion, implements",
          r.returncode == 0 and r.stdout == "14\n9\n5\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rename_overload_set",
                 'import "lib.yev" { pick as my-pick };\n'
                 "fn main() -> Int { println(my-pick(1)); "
                 'println(my-pick("s")); '
                 "println(my-pick::<Int>(1)); return 0; }\n",
                 LIB)
    check("hyphenated rename of an overload set",
          r.returncode == 0 and r.stdout == "2\n1\n1\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rename_distinct",
                 'import "lib.yev" { foo as my-foo, '
                 "pick as my_foo };\n"
                 "fn main() -> Int { let my_foo_local = 100; "
                 "println(my-foo(1)); println(my_foo(1)); "
                 "println(my_foo_local); "
                 "let my = 10; let foo = 3; "
                 "println(my - foo); return 0; }\n", LIB)
    check("hyphenated rename distinct from sanitized twin",
          r.returncode == 0 and r.stdout == "2\n2\n100\n7\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "rename_subtraction",
                 'import "lib.yev" { foo as my-foo };\n'
                 "fn main() -> Int { let my = 10; "
                 "let foo = 3; println(my-foo(1)); "
                 "println(my - foo); println(my- foo); "
                 "println(my -foo); return 0; }\n", LIB)
    check("spaced subtraction beside a hyphenated rename",
          r.returncode == 0 and r.stdout == "2\n7\n7\n7\n",
          r.stdout + r.stderr)
    # A cfg-gated-off rename is not in scope: the
    # hyphenated form stays a subtraction. (The cfg
    # that is off on this host is picked by name.)
    off_cfg = "windows" if sys.platform != "win32" else "linux"
    r = run_file(tmp, env, "rename_cfg_off",
                 f'import "lib.yev" {{ foo as my-foo }} '
                 f"if {off_cfg};\n"
                 "fn main() -> Int { let my = 10; "
                 "let foo = 3; println(my-foo); return 0; }\n",
                 LIB)
    check("cfg-off hyphenated rename stays subtraction",
          r.returncode == 0 and r.stdout == "7\n",
          r.stdout + r.stderr)

    # ---- reflection generic instantiation ----
    r = run_file(tmp, env, "reflect_generic",
                 "struct Box<T> { v: T, w: Int }\n"
                 "enum Mood<T> { Calm, Wild(T) }\n"
                 "fn main() -> Int {\n"
                 "    println(field_count!(Box<Int>));\n"
                 "    println(field_names!(Box<Int>)[0]);\n"
                 '    println(has_field!(Box<Int>, "w"));\n'
                 "    println(variant_count!(Mood<Int>));\n"
                 "    println(variant_names!(Mood<Int>)[1]);\n"
                 "    println(type_name!(Box<Int>));\n"
                 "    println(type_name!(Box<List<Int>>));\n"
                 "    println(field_count!(Box));\n"
                 "    return 0;\n}\n", {})
    check("reflection generic instantiation, own types",
          r.returncode == 0 and r.stdout ==
          "2\nv\ntrue\n2\nWild\nBox<Int>\nBox<List<Int>>\n2\n",
          r.stdout + r.stderr)
    files = {
        "v1/lib.yev":
            "struct Box<T> { v: T }\n"
            "enum Mood<T> { Calm }\n",
        "v2/lib.yev":
            "struct Box<T> { v: T, w: Int }\n"
            "enum Mood<T> { Calm, Wild(T) }\n",
    }
    r = run_file(tmp, env, "reflect_generic_qualified",
                 'import "v1/lib.yev";\nimport "v2/lib.yev";\n'
                 "fn main() -> Int {\n"
                 "    println(field_count!(Box<Int>));\n"
                 "    println(field_count!(v2::Box<Int>));\n"
                 "    println(variant_count!(v2::Mood<Int>));\n"
                 "    println(type_name!(v2::Box<Int>));\n"
                 "    return 0;\n}\n", files)
    check("reflection generic instantiation, qualified",
          r.returncode == 0 and r.stdout == "1\n2\n2\nv2::Box<Int>\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflect_generic_renamed",
                 'import "lib.yev" { Box as My-Box, '
                 "Mood as My-Mood };\n"
                 "fn main() -> Int {\n"
                 "    println(field_count!(My-Box<Int>));\n"
                 "    println(variant_count!(My-Mood<Int>));\n"
                 "    println(type_name!(My-Box<Int>));\n"
                 "    return 0;\n}\n", LIB)
    check("reflection generic instantiation, hyphenated rename",
          r.returncode == 0 and r.stdout == "2\n2\nMy-Box<Int>\n",
          r.stdout + r.stderr)
    publish(tmp, env, "core-lib", "2.0.0",
            "struct Box<T> { v: T, w: Int }\n"
            "enum Mood<T> { Calm, Wild(T) }\n")
    make_app(app, 'core-lib = "^2.0.0"\n',
             'import "pkg:core-lib";\n'
             "fn main() -> Int {\n"
             "    println(field_count!(core-lib::Box<Int>));\n"
             "    println(variant_count!(core-lib::Mood<Int>));\n"
             "    println(type_name!(core-lib::Box<Int>));\n"
             "    return 0;\n}\n")
    r, out = build_app(app, env)
    check("reflection generic instantiation, hyphenated qualifier",
          out is not None and
          out.stdout == "2\n2\ncore-lib::Box<Int>\n",
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflect_generic_arity",
                 "struct Box<T> { v: T }\n"
                 "fn main() -> Int { "
                 "println(field_count!(Box<Int, Int>)); "
                 "return 0; }\n", {})
    check("reflection generic arity mismatch refused",
          r.returncode != 0 and "type argument" in r.stderr,
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflect_nongeneric",
                 "struct Box { v: Int }\n"
                 "fn main() -> Int { "
                 "println(field_count!(Box<Int>)); "
                 "return 0; }\n", {})
    check("reflection instantiation of non-generic refused",
          r.returncode != 0 and "not a generic" in r.stderr,
          r.stdout + r.stderr)
    r = run_file(tmp, env, "reflect_generic_class",
                 "class Holder<T> {\n"
                 "    pub v: T,\n"
                 "    pub w: Int = 0,\n"
                 "    pub fn new(v: T) -> Holder<T> "
                 "{ return Holder { v: v }; }\n"
                 "}\n"
                 "fn main() -> Int { "
                 "println(field_count!(Holder<Int>)); "
                 "println(type_name!(Holder<Int>)); "
                 "return 0; }\n", {})
    check("reflection generic instantiation, generic class",
          r.returncode == 0 and r.stdout == "2\nHolder<Int>\n",
          r.stdout + r.stderr)

    # Formatter keeps every new form as written.
    fmt_case = tmp / "files" / "fmt_forms"
    write(fmt_case / "lib.yev", LIB["lib.yev"])
    write(fmt_case / "main.yev",
          'import "lib.yev" { foo as my-foo };\n'
          "struct MyBox<T> { v: T, w: Int }\n"
          "fn main() -> Int {\n"
          "    println(my-foo(1));\n"
          "    println(field_count!(MyBox<Int>));\n"
          "    return 0;\n}\n")
    r = run([str(YEVC), "fmt", str(fmt_case / "main.yev")],
            env=env, cwd=fmt_case)
    check("formatter preserves hyphenated rename and reflection",
          r.returncode == 0 and "my-foo" in r.stdout
          and "field_count!(MyBox<Int>)" in r.stdout,
          r.stdout + r.stderr)

    # Example runs.
    example = ROOT / "examples" / "closure23r2_c.yev"
    r = run([str(YEVC), "run", str(example)], env=env, cwd=tmp)
    check("example closure23r2_c runs",
          r.returncode == 0 and "a::pick(1)" in r.stdout
          and "my-foo" in r.stdout
          and "field_count!(Box<Int>)" in r.stdout,
          r.stdout + r.stderr)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
