#!/usr/bin/env python3
"""Closure batch 24 track A checks (plain imports/loader).

Closes the named tails from docs/closure23r2-c.md
"Remaining":

- A plain reference resolves among exactly the
  free-function providers visible in its file
  (own declarations plus plainly visible import
  providers, transitively), in defining and
  importing files, macro bodies and contract
  clauses included.
- A macro body expands in its defining scope:
  qualified/alias declarations, sibling and
  imported macro invocations, unselected
  declarations under names-only imports, and
  reflection lookups all bind the defining file.
- `pub import "x" { foo as bar }` re-exports under
  the renamed name: function, type, macro and
  reflection, plain and qualified.
- Annotations (`@deprecated`, `@must_use`,
  `@allow(deprecated)`) attach to the exact
  overload declaration, same-file included.
- Purity is judged on the overload actually
  selected at each call site.
- Reflection type arguments are type-checked.
- `yevc fmt` validates with the file's imports
  (imported macro/reflection forms format).

Plain file fixtures only; sequential; scratch
under target/check-tmp. No new std units. Blocked
tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) untouched; phone proof last.
"""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure24-a"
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


def run_fixture(name, files, main="main.yev", cmd="run"):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run([str(YEVC), cmd, str(d / main)],
                          capture_output=True, text=True,
                          timeout=300, env=env)


def expect_run(name, files, want, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode == 0 and r.stdout.strip() == want,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")


def expect_err(name, files, needle, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode != 0 and needle in (r.stdout + r.stderr),
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")


def expect_fmt(name, files, main="main.yev"):
    r = run_fixture(name, files, main, cmd="fmt")
    check(name, r.returncode == 0 and "fn main" in r.stdout
          or r.returncode == 0 and "pub import" in r.stdout,
          f"rc={r.returncode} out={r.stdout[:200]!r} err={r.stderr[:300]!r}")
    if r.returncode == 0:
        # Formatting is idempotent on the fixture.
        d = TMP / name
        (d / main).write_text(r.stdout)
        env = dict(os.environ)
        env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
        r2 = subprocess.run([str(YEVC), "fmt", str(d / main)],
                            capture_output=True, text=True,
                            timeout=300, env=env)
        check(name + " (idempotent)",
              r2.returncode == 0 and r2.stdout == r.stdout,
              f"rc={r2.returncode} err={r2.stderr[:300]!r}")


GENERIC_A = "fn pick<T>(x: T) -> Int { return 1; }\n"
CONCRETE_B = "fn pick(x: Int) -> Int { return 2; }\n"

# --- plain reference scope -----------------------

expect_run("plain ref in defining file binds own providers", {
    "a/lib.yev": GENERIC_A + "fn helper() -> Int { return pick(1); }\n",
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { println(helper()); println(pick(1)); return 0; }\n",
}, "1\n2")

expect_run("plain ref in importing file binds its imports", {
    "a/lib.yev": GENERIC_A,
    "b/lib.yev": CONCRETE_B,
    "mid.yev": 'import "a/lib.yev";\nfn mid_val() -> Int { return pick(1); }\n',
    "main.yev": 'import "b/lib.yev";\nimport "mid.yev";\n'
                "fn main() -> Int { println(mid_val()); println(pick(1)); return 0; }\n",
}, "1\n2")

expect_run("plain ref: own overload set vs other file", {
    "a/lib.yev": GENERIC_A + 'fn pick(x: String) -> Int { return 3; }\n'
                 'fn helper() -> Int { return pick(1) * 10 + pick("s"); }\n',
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { println(helper()); println(pick(1)); return 0; }\n",
}, "13\n2")

expect_run("plain ref: fn value, pipeline, explicit generic", {
    "a/lib.yev": GENERIC_A
                 + 'fn pick(x: String) -> Int { return 3; }\n'
                 + 'fn via_value() -> Int { let f: fn(String) -> Int = pick; return f("s"); }\n'
                 + "fn via_pipe() -> Int { return 1 |> pick; }\n"
                 + "fn via_generic() -> Int { return pick::<Int>(1); }\n",
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { println(via_value()); println(via_pipe()); "
                "println(via_generic()); return 0; }\n",
}, "3\n1\n1")

expect_run("plain ref shadowed by parameter stays local", {
    "a/lib.yev": GENERIC_A + "fn helper(pick: Int) -> Int { return pick; }\n",
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { println(helper(42)); return 0; }\n",
}, "42")

expect_run("plain ref in macro body binds defining file", {
    "a/lib.yev": GENERIC_A + "macro getpick() => pick(1);\n",
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { println(getpick!()); println(a::getpick!()); "
                "println(pick(1)); return 0; }\n",
}, "1\n1\n2")

expect_run("plain ref in contract clause binds defining file", {
    "a/lib.yev": GENERIC_A
                 + "class C { fn guarded(self: &Self, x: Int) -> Int "
                   "requires pick(x) == 1 { return x; } }\n",
    "b/lib.yev": CONCRETE_B,
    "main.yev": 'import "a/lib.yev";\nimport "b/lib.yev";\n'
                "fn main() -> Int { let c = C {}; println(c.guarded(5)); return 0; }\n",
}, "5")

expect_run("diamond: each file binds its own providers", {
    "base/lib.yev": GENERIC_A + "fn helper() -> Int { return pick(1); }\n",
    "left.yev": 'import "base/lib.yev";\nfn left() -> Int { return helper(); }\n',
    "right.yev": 'import "base/lib.yev";\n' + CONCRETE_B
                 + "fn right() -> Int { return pick(1); }\n",
    "main.yev": 'import "left.yev";\nimport "right.yev";\n'
                "fn main() -> Int { println(left()); println(right()); "
                "println(pick(1)); return 0; }\n",
}, "1\n2\n2")

expect_run("own declaration wins plain name over colliding import", {
    "v1/util.yev": "fn util_value() -> Int { return 1; }\n",
    "main.yev": 'import "v1/util.yev";\n'
                "fn util_value() -> Int { return 99; }\n"
                "fn main() -> Int { println(util_value()); "
                "println(v1::util_value()); return 0; }\n",
}, "99\n1")

# --- macro defining scope ------------------------

expect_run("macro body qualified declaration", {
    "helper/lib.yev": "fn pick(x: Int) -> Int { return 7; }\n",
    "lib.yev": 'import "helper/lib.yev";\nmacro getpick() => helper::pick(1);\n',
    "main.yev": 'import "lib.yev";\n'
                "fn main() -> Int { println(getpick!()); return 0; }\n",
}, "7")

expect_run("macro body alias declaration", {
    "helper/lib.yev": "fn pick(x: Int) -> Int { return 7; }\n",
    "lib.yev": 'import "helper/lib.yev" as h;\nmacro getpick() => h::pick(1);\n',
    "main.yev": 'import "lib.yev";\n'
                "fn main() -> Int { println(getpick!()); return 0; }\n",
}, "7")

expect_run("macro body qualified macro invocation", {
    "helper/lib.yev": "macro inner() => 40;\n",
    "lib.yev": 'import "helper/lib.yev";\nmacro outer() => helper::inner!() + 2;\n',
    "main.yev": 'import "lib.yev";\n'
                "fn main() -> Int { println(outer!()); return 0; }\n",
}, "42")

expect_run("names-only macro keeps sibling macro", {
    "lib.yev": "macro inner() => 40;\nmacro outer() => inner!() + 2;\n",
    "main.yev": 'import "lib.yev" { outer as myouter };\n'
                "fn main() -> Int { println(myouter!()); return 0; }\n",
}, "42")

expect_run("names-only macro keeps unselected declaration", {
    "lib.yev": "fn helper() -> Int { return 41; }\nmacro getit() => helper() + 1;\n",
    "main.yev": 'import "lib.yev" { getit as g };\n'
                "fn main() -> Int { println(g!()); return 0; }\n",
}, "42")

expect_run("macro body reflection, names-only", {
    "lib.yev": "struct Box<T> { v: T, w: Int }\n"
               "macro count() => field_count!(Box<Int>);\n",
    "main.yev": 'import "lib.yev" { count as c };\n'
                "fn main() -> Int { println(c!()); return 0; }\n",
}, "2")

expect_run("macro body qualified reflection", {
    "helper/lib.yev": "struct Box<T> { v: T, w: Int }\n",
    "lib.yev": 'import "helper/lib.yev";\n'
               "macro count() => field_count!(helper::Box<Int>);\n",
    "main.yev": 'import "lib.yev";\n'
                "fn main() -> Int { println(count!()); return 0; }\n",
}, "2")

# --- renamed re-export ---------------------------

expect_run("pub names re-export: fn, type, macro, reflection", {
    "lib.yev": "fn foo(x: Int) -> Int { return x + 1; }\n"
               "struct Box<T> { v: T }\nmacro twice(x) => x + x;\n",
    "mid.yev": 'pub import "lib.yev" { foo as bar, Box as Crate, twice as dbl };\n',
    "main.yev": 'import "mid.yev";\n'
                "fn main() -> Int { println(bar(1)); println(mid::bar(2)); "
                "println(dbl!(3)); println(field_count!(Crate<Int>)); return 0; }\n",
}, "2\n3\n6\n1")

expect_run("pub names re-export collides like an own declaration", {
    "lib.yev": "fn foo(x: Int) -> Int { return 1; }\n",
    "mid.yev": 'pub import "lib.yev" { foo as bar };\n'
               "fn bar(x: String) -> Int { return 2; }\n",
    "main.yev": 'import "mid.yev";\n'
                'fn main() -> Int { println(bar(1)); println(bar("s")); '
                "println(mid::bar(1)); return 0; }\n",
}, "1\n2\n1")

# --- annotations exact ---------------------------

ANNOT = ('@deprecated("use other")\nfn pick(x: Int) -> Int { return 1; }\n'
         'fn pick(x: String) -> Int { return 2; }\n')
expect_run("deprecated same-file overload: clean sibling", {
    "main.yev": ANNOT + 'fn main() -> Int { println(pick("s")); return 0; }\n',
}, "2")
expect_err("deprecated same-file overload: annotated one refused", {
    "main.yev": ANNOT + "fn main() -> Int { println(pick(1)); return 0; }\n",
}, "use of deprecated function `pick`: use other")

GEN_ANNOT = ('@deprecated("old")\nfn pick<T>(x: T) -> Int { return 1; }\n'
             "fn pick(x: Int) -> Int { return 2; }\n")
expect_run("deprecated generic: concrete sibling clean", {
    "main.yev": GEN_ANNOT + "fn main() -> Int { println(pick(1)); return 0; }\n",
}, "2")
expect_err("deprecated generic: generic call refused", {
    "main.yev": GEN_ANNOT + 'fn main() -> Int { println(pick("s")); return 0; }\n',
}, "use of deprecated function `pick`: old")

METHOD_ANNOT = ('class S { @deprecated("old") fn get(self: &Self, x: Int) -> Int '
                "{ return 1; } fn get(self: &Self, x: String) -> Int { return 2; } }\n")
expect_run("deprecated method overload: clean sibling", {
    "main.yev": METHOD_ANNOT
                + 'fn main() -> Int { let s = S {}; println(s.get("x")); return 0; }\n',
}, "2")
expect_err("deprecated method overload: annotated one refused", {
    "main.yev": METHOD_ANNOT
                + "fn main() -> Int { let s = S {}; println(s.get(1)); return 0; }\n",
}, "use of deprecated method `S::get`: old")

MUST_USE = ("@must_use\nfn pick(x: Int) -> Int { return 1; }\n"
            "fn pick(x: String) -> Int { return 2; }\n")
expect_run("must_use same-file overload: clean sibling discarded", {
    "main.yev": MUST_USE
                + 'fn main() -> Int { pick("s"); println(pick(1)); return 0; }\n',
}, "1")
expect_err("must_use same-file overload: annotated one discarded", {
    "main.yev": MUST_USE
                + 'fn main() -> Int { pick(1); println(pick("s")); return 0; }\n',
}, "unused result of `pick`")

expect_run("allow(deprecated) attaches to the exact caller", {
    "main.yev": '@deprecated("old")\nfn old() -> Int { return 1; }\n'
                "@allow(deprecated)\nfn caller(x: Int) -> Int { return old(); }\n"
                "fn caller(x: String) -> Int { return 2; }\n"
                "fn main() -> Int { println(caller(1)); return 0; }\n",
}, "1")
expect_err("allow(deprecated) does not cover the sibling caller", {
    "main.yev": '@deprecated("old")\nfn old() -> Int { return 1; }\n'
                "@allow(deprecated)\nfn caller(x: Int) -> Int { return 2; }\n"
                "fn caller(x: String) -> Int { return old(); }\n"
                'fn main() -> Int { println(caller("s")); return 0; }\n',
}, "use of deprecated function `old`: old")

# --- purity post-selection -----------------------

PURE_GEN = ("pure fn pick<T>(x: T) -> Int { return 1; }\n"
            "fn pick(x: Int) -> Int { println(9); return 2; }\n")
expect_err("purity: impure concrete selected over pure generic", {
    "main.yev": PURE_GEN
                + "pure fn caller() -> Int { return pick(1); }\n"
                + "fn main() -> Int { println(caller()); return 0; }\n",
}, "`pure fn caller` cannot call `pick`")
expect_run("purity: pure generic selected", {
    "main.yev": PURE_GEN
                + 'pure fn caller() -> Int { return pick("s"); }\n'
                + "fn main() -> Int { println(caller()); return 0; }\n",
}, "1")
expect_run("purity: explicit generic selects pure template", {
    "main.yev": PURE_GEN
                + "pure fn caller() -> Int { return pick::<Int>(1); }\n"
                + "fn main() -> Int { println(caller()); return 0; }\n",
}, "1")

PURE_METHOD = ("class S { pure fn get(self: &Self, x: Int) -> Int { return 1; } "
               "fn get(self: &Self, x: String) -> Int { println(9); return 2; } }\n")
expect_err("purity: impure method overload selected", {
    "main.yev": PURE_METHOD
                + 'pure fn caller(s: &S) -> Int { return s.get("x"); }\n'
                + "fn main() -> Int { let s = S {}; println(caller(&s)); return 0; }\n",
}, "`pure fn caller` cannot call method `get`")
expect_run("purity: pure method overload selected", {
    "main.yev": PURE_METHOD
                + "pure fn caller(s: &S) -> Int { return s.get(1); }\n"
                + "fn main() -> Int { let s = S {}; println(caller(&s)); return 0; }\n",
}, "1")

expect_err("purity: impure function taken as value", {
    "main.yev": "fn impure(x: Int) -> Int { println(9); return x; }\n"
                "fn impure(x: String) -> Int { return 2; }\n"
                "pure fn caller() -> Int { let f: fn(Int) -> Int = impure; return 1; }\n"
                "fn main() -> Int { println(caller()); return 0; }\n",
}, "cannot take `impure` as a value")

# --- reflection type arguments -------------------

REFL = "struct Box<T> { v: T }\nstruct Pair<A, B> { a: A, b: B }\n"
expect_err("reflection type argument unknown", {
    "main.yev": REFL + "fn main() -> Int { println(field_count!(Box<NoSuchType>)); return 0; }\n",
}, "unknown type `NoSuchType`")
expect_err("reflection nested type argument unknown", {
    "main.yev": REFL + "fn main() -> Int { println(type_name!(Box<List<NoSuch>>)); return 0; }\n",
}, "unknown type `NoSuch`")
expect_err("reflection nested arity wrong", {
    "main.yev": REFL + "fn main() -> Int { println(field_count!(Box<Pair<Int>>)); return 0; }\n",
}, "`Pair` takes 2 type argument(s), found 1")
expect_run("reflection type arguments valid, generic param, const", {
    "main.yev": REFL
                + "fn f<U>(x: U) -> Int { return field_count!(Box<U>); }\n"
                + "const N: Int = field_count!(Box<Int>);\n"
                + "fn main() -> Int { println(f(1)); println(N); "
                  "println(type_name!(Box<Pair<Int, String>>)); return 0; }\n",
}, "1\n1\nBox<Pair<Int, String>>")
expect_err("reflection qualified nested arity wrong", {
    "lib.yev": "struct Pair<A, B> { a: A, b: B }\n",
    "main.yev": 'import "lib.yev";\nstruct Box<T> { v: T }\n'
                "fn main() -> Int { println(field_count!(Box<lib::Pair<Int>>)); return 0; }\n",
}, "`Pair` takes 2 type argument(s), found 1")

# --- formatter with imports ----------------------

FMT_LIB = "macro twice(x) => x + x;\nstruct Box<T> { v: T }\n"
expect_fmt("formatter: imported macro and reflection", {
    "lib.yev": FMT_LIB,
    "main.yev": 'import "lib.yev";\nfn main() -> Int { println(twice!(21)); '
                "println(field_count!(Box<Int>)); return 0; }\n",
})
expect_fmt("formatter: names-imported macro and reflection", {
    "lib.yev": FMT_LIB,
    "main.yev": 'import "lib.yev" { twice as dbl, Box as Crate };\n'
                "fn main() -> Int { println(dbl!(21)); "
                "println(field_count!(Crate<Int>)); return 0; }\n",
})
expect_fmt("formatter: qualified imported macro and reflection", {
    "lib.yev": FMT_LIB,
    "main.yev": 'import "lib.yev";\nfn main() -> Int { println(lib::twice!(21)); '
                "println(field_count!(lib::Box<Int>)); return 0; }\n",
})
expect_fmt("formatter: alias imported macro and reflection", {
    "lib.yev": FMT_LIB,
    "main.yev": 'import "lib.yev" as l;\nfn main() -> Int { println(l::twice!(21)); '
                "println(field_count!(l::Box<Int>)); return 0; }\n",
})
expect_fmt("formatter: pub names re-export preserved", {
    "lib.yev": "fn foo(x: Int) -> Int { return x + 1; }\n",
    "mid.yev": 'pub import "lib.yev" { foo as bar };\n'
               "fn main() -> Int { println(bar(1)); return 0; }\n",
}, main="mid.yev")
expect_fmt("formatter: unresolved import still formats", {
    "main.yev": 'import "nope.yev";\nfn main() -> Int { println(1); return 0; }\n',
})

# --- example -------------------------------------

env = dict(os.environ)
env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
r = subprocess.run([str(YEVC), "run", str(ROOT / "examples" / "closure24_a.yev")],
                   capture_output=True, text=True, timeout=300, env=env)
check("example closure24_a runs",
      r.returncode == 0 and r.stdout.strip() == "2\n1\n2\nBox<List<String>>",
      f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    print("failures:", ", ".join(FAILURES))
    raise SystemExit(1)
