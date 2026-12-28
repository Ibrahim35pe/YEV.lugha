#!/usr/bin/env python3
r"""Closure54-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(e1d6cc4) before fixing:

1. Impl/extension/companion owner type arguments were
   parsed and discarded: `impl Tr for List<String>`
   silently applied to every `List` (callable on
   `List<Int>`), and `impl Box<Frobnicate>`,
   `impl Box<T, T>`, `impl S<Int>` (non-generic `S`),
   `impl List<List<Int>>`, `extension Box<T: Frobnicate>`
   all passed. They must now repeat the owner's
   parameters (`impl Box<T>` or plain `impl Box`), and
   extension/companion bounds are validated. An impl for
   a generic class was also "unknown type" although the
   class template is registered.
2. The formatter changed program meaning at precedence 9:
   `(a * b).abs()` formatted to `a * b.abs()` (30 -> -30
   for a=-10, b=3), `-(a * b)` to `-a * b` (and was not
   idempotent), and `(g()?).abs()` to `g()?.abs()`, which
   re-parses as safe navigation and no longer checks.
   Postfix receivers and unary operands now print one
   precedence level above `*`/`/`/`%`, and a `?` in
   postfix/unary position keeps its parentheses.
3. Lint: a function called only from a class method or a
   class field default was reported unused, a function
   that only calls itself counted as used, an unused
   local function was named `$local$1$inner`, unused
   variables inside match arms / if-let bodies / defer
   blocks / class methods were missed, unreachable arms
   after a duplicate char/tuple pattern, after
   `true`+`false`, or inside the union of earlier ranges
   were missed, a discarded `Result` from a method call
   was missed, and a statement after an if/else whose
   both branches return was not reported unreachable.
4. Diagnostics leaked the internal trait-use encoding:
   `unknown trait \`List$Int\`` in a bound, `dyn`,
   `implements` and does-not-implement errors. They now
   display `List<Int>` (nested builtin generics decode:
   `Conv<List<Int>>`).

Audited, not changed: const div-by-zero/overflow traps
at runtime in both modes (lazy const inlining), move/
borrow, pattern-binding, generic-bound and recursion
diagnostics, lexer escapes/BOM/CRLF, deep-nesting and
operator-chain limits, optimizer trap preservation, and
LSP hover/definition/rename/references/diagnostics/
incremental didChange with emoji (UTF-16 positions) all
already behaved correctly. Self-host parity for the
impl-header rule, formatter precedence and new lints is
a declared remainder.
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


# --- structural ---
parser = (ROOT / "src" / "parser.rs").read_text()
checker = (ROOT / "src" / "checker.rs").read_text()
ast = (ROOT / "src" / "ast.rs").read_text()
fmt = (ROOT / "src" / "fmt.rs").read_text()
tools = (ROOT / "src" / "tools.rs").read_text()
check("impl type_args recorded", "pub type_args: Vec<TypeExpr>" in ast)
check("impl header validation", "must repeat the type's parameters" in checker)
check("generic class impl known", "class_templates.contains_key(&im.type_name)" in checker)
check("display_trait_use", "pub fn display_trait_use" in ast)
check("bound display decodes", "display_trait_use(trait_use)" in ast)
check("fmt postfix precedence", "one above `*`/`/`/`%`" in fmt)
check("fmt try parentheses", "re-parses as safe navigation" in fmt)
check("lint walker", "fn walk_expr" in tools)
check("lint union coverage", "fn interval_covered_by_union" in tools)
check("lint terminating if/match", "fn stmt_terminates" in tools)
del parser

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure54-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
struct Box<T> { value: T }
impl Box<T> {
    fn get(self: &Self) -> T { return self.value; }
}
extension Box<T> {
    fn is_present(self: &Self) -> Bool { return true; }
}
trait Sized2 { fn size2(self: &Self) -> Int; }
impl Sized2 for List<T> {
    fn size2(self: &Self) -> Int { return self.len(); }
}
class GBox<T> {
    pub value: T,
    pub init(value: T) { return GBox { value: value }; }
}
impl GBox<T> {
    fn get(self: &Self) -> T { return self.value; }
}
fn g() -> Result<Int, String> { return Result::Ok(-5); }
fn f() -> Result<Int, String> {
    println((g()?).abs());
    return Result::Ok(0);
}
fn main() -> Int {
    let a = -10;
    let b = 3;
    println((a * b).abs());
    println(-(a * b));
    println(-(a / b));
    println(-(a % b));
    println((a / b).abs());
    let bx = Box { value: 42 };
    println(bx.get());
    println(bx.is_present());
    let xs = [1, 2, 3];
    println(xs.size2());
    let gb = GBox { value: 7 };
    println(gb.get());
    println(match f() { Ok(v) => v, Err(e) => 9 });
    return 0;
}
'''
EXPECTED = """30
30
3
1
3
42
true
3
7
5
0
"""

DIAGS = {
    "impl_unknown_arg": (
        "struct Box<T> { value: T }"
        " impl Box<Frobnicate> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "must repeat the type's parameters",
    ),
    "impl_concrete_arg": (
        "impl List<Int> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "not `List<Int>`",
    ),
    "impl_arity_arg": (
        "struct Box<T> { value: T }"
        " impl Box<T, T> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "not `Box<T, T>`",
    ),
    "impl_nongeneric_arg": (
        "struct S { x: Int }"
        " impl S<Int> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "`S` has no type parameters",
    ),
    "impl_nested_arg": (
        "impl List<List<Int>> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "not `List<List<Int>>`",
    ),
    "trait_impl_specialized": (
        "trait Tr { fn m(self: &Self) -> Int; }"
        " impl Tr for List<String> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { let xs = [42]; println(xs.m()); return 0; }",
        "not `List<String>`",
    ),
    "extension_unknown_arg": (
        "struct Box<T> { value: T }"
        " extension Box<Frobnicate> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "must repeat the type's parameters",
    ),
    "extension_unknown_bound": (
        "struct Box<T> { value: T }"
        " extension Box<T: Frobnicate> { fn m(self: &Self) -> Int { return 1; } }"
        " fn main() -> Int { println(1); return 0; }",
        "unknown trait `Frobnicate` in bound on `T`",
    ),
    "companion_unknown_arg": (
        "struct Box<T> { value: T }"
        " companion Box<Frobnicate> { fn make() -> Int { return 1; } }"
        " fn main() -> Int { println(Box::make()); return 0; }",
        "must repeat the type's parameters",
    ),
    "bound_generic_display": (
        "fn f<T: List<Int>>(v: T) -> Int { return 1; }"
        " fn main() -> Int { println(f(1)); return 0; }",
        "unknown trait `List<Int>` in bound on `T`",
    ),
    "bound_arity_display": (
        "trait Conv<T> { fn conv(self: &Self) -> T; }"
        " fn f<U: Conv<Int, Int>>(u: U) -> Int { return 1; }"
        " fn main() -> Int { println(1); return 0; }",
        "unknown trait `Conv<Int, Int>` in bound on `U`",
    ),
    "dyn_generic_display": (
        "fn f(d: dyn List<Int>) -> Int { return 1; }"
        " fn main() -> Int { println(1); return 0; }",
        "unknown trait `List<Int>` in `dyn List<Int>`",
    ),
    "implements_generic_display": (
        "class C implements List<Int> { pub x: Int,"
        " pub init(x: Int) { return C { x: x }; } }"
        " fn main() -> Int { println(1); return 0; }",
        "unknown trait/interface `List<Int>` in `implements`",
    ),
    "does_not_implement_display": (
        "trait Conv<T> { fn conv(self: &Self) -> T; }"
        " struct S { x: Int }"
        " impl Conv<Int> for S { fn conv(self: &Self) -> Int { return self.x; } }"
        " fn f<U: Conv<String>>(u: U) -> Int { return 1; }"
        " fn main() -> Int { println(f(S { x: 1 })); return 0; }",
        "does not implement trait `Conv<String>`",
    ),
}

LINT_SRC = """
fn helper() -> Int { return 7; }
fn recursive_only(n: Int) -> Int {
    if n <= 0 { return 0; }
    return recursive_only(n - 1);
}
struct S { x: Int }
impl S {
    fn go(self: &Self) -> Result<Int, String> { return Result::Ok(self.x); }
}
class C {
    pub x: Int = helper(),
    pub init() { return C {}; }
    pub fn get(self: &Self) -> Int {
        let unused_in_class = 1;
        return helper() + self.x;
    }
}
fn pick(c: Char, b: Bool, n: Int, p: (Int, Int)) -> Int {
    println(match c { 'a' => 1, 'a' => 2, _ => 3 });
    println(match b { true => 1, false => 2, _ => 3 });
    println(match n { 0..=5 => 1, 6..=10 => 2, 3..=8 => 3, _ => 4 });
    println(match p { (1, 2) => 1, (1, 2) => 2, _ => 3 });
    if b { return 1; } else { return 2; }
    println(9);
    return 3;
}
fn main() -> Int {
    fn inner_unused() -> Int { return 1; }
    let s = S { x: 1 };
    s.go();
    let c = C {};
    println(c.get());
    println(pick('a', true, 3, (1, 2)));
    if let Some(v) = Option::Some(3) {
        let unused_in_iflet = 1;
        println(v);
    }
    println(match 3 { 3 => { let unused_in_arm = 1; 10 }, _ => 0 });
    defer { let unused_in_defer = 1; println(2); }
    println(1);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    src = td / "probe.yev"
    src.write_text(PROBE)
    outputs = []
    for mode in ([], ["--opt"]):
        exe = td / ("probe_opt" if mode else "probe")
        b = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(exe)] + mode,
            capture_output=True, text=True, errors="replace", timeout=60,
        )
        check(f"probe builds {' '.join(mode) or 'plain'}", b.returncode == 0)
        if b.returncode != 0:
            print(b.stderr[:500])
            outputs.append("")
            continue
        r = subprocess.run([str(exe)], capture_output=True, text=True,
                           errors="replace", timeout=30)
        check(f"probe runs {' '.join(mode) or 'plain'}", r.returncode == 0)
        outputs.append(r.stdout)
    check("probe output exact", outputs[0] == EXPECTED)
    if outputs[0] != EXPECTED:
        print("got:\n" + outputs[0])
    check("plain and --opt identical", outputs[0] == outputs[1])

    for cmd in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
        for mode in ([], ["--opt"]):
            r = subprocess.run([str(YEVC), cmd, str(src)] + mode,
                               capture_output=True, text=True,
                               errors="replace", timeout=60)
            check(f"{cmd} {' '.join(mode) or 'plain'}",
                  r.returncode == 0 and len(r.stdout) > 0)

    # formatter round-trip: precedence parentheses survive,
    # formatting is idempotent, formatted form runs the same
    f1 = subprocess.run([str(YEVC), "fmt", str(src)], capture_output=True,
                        text=True, errors="replace", timeout=60)
    check("fmt probe", f1.returncode == 0)
    check("fmt keeps (a * b).abs()", "(a * b).abs()" in f1.stdout)
    check("fmt keeps -(a * b)", "-(a * b)" in f1.stdout)
    check("fmt keeps (g()?).abs()", "(g()?).abs()" in f1.stdout)
    fmt_src = td / "probe_fmt.yev"
    fmt_src.write_text(f1.stdout)
    c = subprocess.run([str(YEVC), "check", str(fmt_src)],
                       capture_output=True, text=True, errors="replace",
                       timeout=60)
    check("formatted probe checks", c.returncode == 0)
    f2 = subprocess.run([str(YEVC), "fmt", str(fmt_src)],
                        capture_output=True, text=True, errors="replace",
                        timeout=60)
    check("fmt idempotent", f2.returncode == 0 and f2.stdout == f1.stdout)
    exe = td / "probe_fmt"
    b = subprocess.run([str(YEVC), "build", str(fmt_src), "-o", str(exe)],
                       capture_output=True, text=True, errors="replace",
                       timeout=60)
    check("formatted probe builds", b.returncode == 0)
    if b.returncode == 0:
        r = subprocess.run([str(exe)], capture_output=True, text=True,
                           errors="replace", timeout=30)
        check("formatted probe output exact", r.stdout == EXPECTED)

    for name, (code, needle) in DIAGS.items():
        p = td / f"{name}.yev"
        p.write_text(code + "\n")
        r = subprocess.run([str(YEVC), "check", str(p)],
                           capture_output=True, text=True, errors="replace",
                           timeout=60)
        out = r.stderr + r.stdout
        check(f"diag {name}", r.returncode != 0 and needle in out)
        check(f"diag {name} once", out.count(needle) == 1)
        check(f"diag {name} no encoding leak", "$Int" not in out and "$String" not in out)

    # lint: exactly the new warnings; `helper` (called from
    # a class method and a field default) stays quiet
    p = td / "lint.yev"
    p.write_text(LINT_SRC)
    r = subprocess.run([str(YEVC), "lint", str(p)],
                       capture_output=True, text=True, errors="replace",
                       timeout=60)
    out = r.stderr + r.stdout
    check("lint warns", r.returncode != 0)
    check("lint recursive-only unused",
          out.count("unused function `recursive_only`") == 1)
    check("lint local fn written name",
          out.count("unused function `inner_unused`") == 1 and "$local$" not in out)
    check("lint helper not unused", "unused function `helper`" not in out)
    for var in ("unused_in_class", "unused_in_iflet",
                "unused_in_arm", "unused_in_defer"):
        check(f"lint unused {var}", out.count(f"unused variable `{var}`") == 1)
    check("lint unreachable arm x4", out.count("unreachable match arm") == 4)
    check("lint discarded method Result",
          out.count("unused `Result` returned by `go`") == 1)
    check("lint unreachable statement once",
          out.count("unreachable statement") == 1)

print(f"{'FAIL' if fails else 'PASS'} closure54-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
