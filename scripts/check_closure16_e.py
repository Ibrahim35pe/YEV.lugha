#!/usr/bin/env python3
"""Closure batch 16 track E: language/compiler/chapters audit.

Closes the smallest chapter 5/14 remainders closable here:
variadic macros (`macro m(a, rest...) => ...`), macro export
across imports (plain / names / alias `lib::m!(...)` /
transitive plain), `@deprecated` on types, struct fields and
enum variants, and the alias-import deprecation-loss bug.
No new std units. Blocked tracks untouched: yev.net runtime
(UTS #46/DNSSEC), yev.device/media.

Differential: the same macro program reached through plain,
alias, names and transitive imports must print identical
output; variadic-macro results are compared against the
hand-written list/spread equivalents computed in Python.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_yevc(args, cwd):
    return subprocess.run(
        [str(YEVC)] + args, cwd=cwd, capture_output=True, text=True, timeout=120
    )


def build_run(tmp, name, src, files=None):
    for fname, content in (files or {}).items():
        (tmp / fname).write_text(content)
    (tmp / f"{name}.yev").write_text(src)
    r = run_yevc(["build", f"{name}.yev", "-o", f"{name}.bin"], tmp)
    if r.returncode != 0:
        return None, r.stdout + r.stderr
    r = subprocess.run(
        [str(tmp / f"{name}.bin")], capture_output=True, text=True, timeout=30
    )
    return r.stdout, r.stderr


def check_src(tmp, name, src, files=None):
    for fname, content in (files or {}).items():
        (tmp / fname).write_text(content)
    (tmp / f"{name}.yev").write_text(src)
    r = run_yevc(["check", f"{name}.yev"], tmp)
    return r.returncode, r.stdout + r.stderr


LIB = """
macro triple(x) => x * 3;
macro twice(x) => triple!(x) + triple!(x) - x * 3;
fn helper(n: Int) -> Int { return n + 100; }
macro with_helper(x) => helper(x);
macro sum_all(xs...) => xs;
@deprecated("use New")
struct Old { v: Int }
struct New { v: Int }
@deprecated("use new_fn")
fn old_fn() -> Int { return 1; }
"""


def main():
    if not YEVC.exists():
        print(f"yevc not built: {YEVC}")
        return 1
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # --- variadic macros ---
        out, err = build_run(tmp, "variadic", """
fn total(xs: ...Int) -> Int { var s = 0; for x in xs { s = s + x; } return s; }
macro via_spread(xs...) => total(...xs);
macro head_tail(first, rest...) => first + rest.len();
macro collect(xs...) => xs;
fn main() -> Int {
    println(via_spread!(10, 20, 12));
    println(via_spread!());
    println(head_tail!(100, 1, 2, 3));
    let xs = collect!(4, 5, 6);
    println(xs[0] + xs[1] + xs[2]);
    let empty: List<Int> = collect!();
    println(empty.len());
    return 0;
}
""")
        expect = "\n".join(str(x) for x in [42, 0, 103, 15, 0]) + "\n"
        check(out == expect, "variadic macro: spread/list/empty", f"{out!r} {err}")

        rc, err = check_src(tmp, "var_not_last", """
macro m(xs..., y) => xs;
fn main() -> Int { return 0; }
""")
        check(rc != 0 and "must be the last parameter" in err,
              "variadic macro parameter must be last", err)
        rc, err = check_src(tmp, "var_too_few", """
macro m(a, xs...) => a;
fn main() -> Int { println(m!()); return 0; }
""")
        check(rc != 0 and "at least 1 argument" in err,
              "variadic macro arity floor", err)

        # --- macro export across imports (differential) ---
        body = "println(triple!(7)); println(twice!(5)); println(with_helper!(1));"
        out_plain, err = build_run(
            tmp, "imp_plain",
            f'import "lib.yev";\nfn main() -> Int {{ {body} return 0; }}',
            {"lib.yev": LIB})
        out_alias, err2 = build_run(
            tmp, "imp_alias",
            'import "lib.yev" as lib;\nfn main() -> Int {'
            ' println(lib::triple!(7)); println(lib::with_helper!(1)); return 0; }',
            {"lib.yev": LIB})
        out_names, err3 = build_run(
            tmp, "imp_names",
            'import "lib.yev" { triple as thrice };\n'
            'fn main() -> Int { println(thrice!(7)); return 0; }',
            {"lib.yev": LIB})
        out_trans, err4 = build_run(
            tmp, "imp_trans",
            'import "mid.yev";\nfn main() -> Int { println(triple!(7)); return 0; }',
            {"lib.yev": LIB,
             "mid.yev": 'import "lib.yev";\nfn mid_fn() -> Int { return 1; }'})
        check(out_plain == "21\n15\n101\n",
              "plain import: macro + sibling macro + helper fn", f"{out_plain!r} {err}")
        check(out_alias == "21\n101\n",
              "alias import: lib::macro! with renamed body refs", f"{out_alias!r} {err2}")
        check(out_names == "21\n", "names import: renamed macro", f"{out_names!r} {err3}")
        check(out_trans == "21\n", "transitive plain import re-exports macro",
              f"{out_trans!r} {err4}")

        # diamond: same definition twice dedupes
        out, err = build_run(
            tmp, "imp_diamond",
            'import "mid.yev";\nimport "lib.yev";\n'
            'fn main() -> Int { println(triple!(3)); return 0; }',
            {"lib.yev": LIB,
             "mid.yev": 'import "lib.yev";\nfn mid_fn() -> Int { return 1; }'})
        check(out == "9\n", "diamond import of one macro dedupes", f"{out!r} {err}")

        rc, err = check_src(
            tmp, "imp_dup",
            'import "lib.yev";\nimport "libb.yev";\n'
            'fn main() -> Int { println(triple!(2)); return 0; }',
            {"lib.yev": LIB, "libb.yev": "macro triple(x) => x + x + x;"})
        check(rc != 0 and "exported by more than one import" in err,
              "two imports exporting same macro name rejected", err)
        rc, err = check_src(
            tmp, "imp_collide",
            'import "lib.yev";\nfn triple(x: Int) -> Int { return x; }\n'
            'fn main() -> Int { return triple(1); }',
            {"lib.yev": LIB})
        check(rc != 0 and "collides" in err,
              "imported macro vs local declaration collision", err)
        rc, err = check_src(
            tmp, "imp_unknown",
            'fn main() -> Int { println(nope!(1)); return 0; }')
        check(rc != 0 and "unknown macro" in err, "unknown macro still E205", err)

        # --- @deprecated on types / fields / variants ---
        cases = [
            ("dep_type", """
@deprecated("use New") struct Old { v: Int }
fn main() -> Int { let o = Old { v: 1 }; return o.v; }
""", "deprecated type `Old`"),
            ("dep_type_sig", """
@deprecated("use New") struct Old { v: Int }
fn make() -> Old { return Old { v: 1 }; }
fn main() -> Int { return 0; }
""", "deprecated type `Old`"),
            ("dep_field_lit", """
struct S { v: Int, @deprecated("use v") old_v: Int }
fn main() -> Int { let s = S { v: 1, old_v: 2 }; return s.v; }
""", "deprecated field `old_v`"),
            ("dep_field_read", """
struct S { v: Int, @deprecated("use v") old_v: Int }
@allow(deprecated) fn make() -> S { return S { v: 1, old_v: 2 }; }
fn main() -> Int { println(make().old_v); return 0; }
""", "deprecated field `old_v`"),
            ("dep_variant", """
enum E { A, @deprecated("use A") B }
fn main() -> Int { let e = E::B; return 0; }
""", "deprecated variant `E::B`"),
            ("dep_variant_pat", """
enum E { A, @deprecated("use A") B }
fn f(e: E) -> Int { match e { A => 1, B => 2 } }
fn main() -> Int { println(f(E::A)); return 0; }
""", "deprecated variant `E::B`"),
            ("dep_alias_type", """
@deprecated("gone") type Alias = Int;
fn main() -> Int { let x: Alias = 3; return x; }
""", "deprecated type `Alias`"),
            ("dep_class", """
@deprecated("old class") class Old { v: Int }
fn main() -> Int { let o = Old { v: 1 }; return o.v; }
""", "deprecated type `Old`"),
            ("dep_trait_impl", """
@deprecated("old trait") trait T { fn f(self: &Self) -> Int; }
struct S { v: Int }
impl T for S { fn f(self: &S) -> Int { return self.v; } }
fn main() -> Int { return 0; }
""", "deprecated type `T`"),
            ("dep_imported_type", """
import "lib.yev";
fn main() -> Int { let o = Old { v: 1 }; return o.v; }
""", "deprecated type `Old`"),
            ("dep_alias_fn", """
import "lib.yev" as lib;
fn main() -> Int { println(lib::old_fn()); return 0; }
""", "deprecated function `lib::old_fn`"),
        ]
        for name, src, needle in cases:
            rc, err = check_src(tmp, name, src, {"lib.yev": LIB})
            check(rc != 0 and needle in err, f"@deprecated enforced: {name}", err)

        out, err = build_run(tmp, "dep_allow", """
@derive(Debug)
@deprecated("use New")
struct Old { v: Int, kids: List<Old> }
impl Old { fn get(self: &Old) -> Int { return self.v; } }
@allow(deprecated)
fn main() -> Int {
    let o = Old { v: 5, kids: [] };
    println(o.get());
    println(o.debug());
    return 0;
}
""")
        check(out is not None and out.startswith("5\n"),
              "@allow(deprecated) + owner methods + derive exempt", f"{out!r} {err}")

        # --- formatter keeps the new forms ---
        (tmp / "fmt1.yev").write_text("""
macro sum_all(first, rest...) => rest;
@deprecated("use New")
struct Old { v: Int, @deprecated("x") w: Int }
enum E { A, @deprecated("y") B }
fn main() -> Int { println(sum_all!(1, 2, 3).len()); return 0; }
""")
        r = run_yevc(["fmt", "fmt1.yev"], tmp)
        formatted = r.stdout
        check("macro sum_all(first, rest...) => rest;" in formatted,
              "fmt: variadic macro parameter", formatted)
        check('@deprecated("x")' in formatted and '@deprecated("y")' in formatted,
              "fmt: field/variant annotations preserved", formatted)
        (tmp / "fmt2.yev").write_text(formatted)
        r2 = run_yevc(["fmt", "fmt2.yev"], tmp)
        check(r2.stdout == formatted, "fmt: idempotent on new forms", r2.stdout)

        # --- regression: a std-importing program still builds ---
        rel = os.path.relpath(ROOT / "std" / "collections.yev", tmp)
        out, err = build_run(tmp, "std_regress", f"""
import "{rel}";
fn main() -> Int {{ println(42); return 0; }}
""")
        check(out == "42\n", "regression: std import builds/runs", f"{out!r} {err}")

    # --- audit documents ---
    grammar = (ROOT / "docs" / "GRAMMAR.ebnf").read_text()
    check("rest..." in grammar and "lib::" in grammar,
          "GRAMMAR.ebnf documents variadic + alias macros")
    coverage = (ROOT / "docs" / "SPEC_COVERAGE.md").read_text()
    check("closure16-e" in coverage, "SPEC_COVERAGE records batch16-e audit")

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
