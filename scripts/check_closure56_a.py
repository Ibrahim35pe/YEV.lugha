#!/usr/bin/env python3
r"""Closure56-a: language/compiler quality — local functions.

Every defect below was reproduced against the base compiler
(1fe6223) before fixing. The guide has always said "Local
named functions are hoisted and can recurse", but only
self-recursion worked:

1. A sibling local could not call an earlier one
   (`fn f...; fn g { return f(x); }` -> unknown function
   `f`), mutual recursion was impossible, a forward
   reference in the block was unknown, a nested local
   could not call an enclosing local, and a sibling call
   to a name that also exists at top level silently
   resolved to the top-level function. Local declarations
   are now registered in a per-block frame; uses before
   and after the declaration are renamed through the
   visible frame chain, and bodies are renamed at the end
   of the parse when every frame is complete.
2. Local overloads silently collapsed: the last
   declaration won every call (`f(1)` after `fn f(Int)` and
   `fn f(String)` demanded a String), and a duplicate
   signature silently replaced the first. Overloads in one
   block now share the mangled name, resolve by parameter
   types like top-level overloads, and a duplicate is
   diagnosed under the written name.
3. Modifiers were parse errors on locals (`pure fn`,
   `inline fn`, `tailrec fn`, `generator fn` inside a
   block). They are recognised now, in the formatter too.
4. A binding shadowing a local function broke the program:
   a match/for/for-each/let-pattern/let-tuple binding named
   like the local had its uses renamed to the mangled
   function name (`unknown name $local$1$f`). The rename
   walker now respects every binding form, select arms,
   loop invariants/variants and spread/named/safe-nav
   expressions.
5. Two same-named contract-carrying locals in different
   blocks collided on the synthetic `$contract$f` inner
   and leaked the internal name; companions are now named
   after the mangled local, and diagnostics display local
   functions under their written name.

Audited, not changed: narrow/wide numeric types
(Int128/UInt128/Float16 arithmetic, printing, conversions,
checked/wrapping forms, traps plain vs --opt), trait-impl
signature matching, duplicate impls/methods, struct/enum/
tuple literal checks, assignment/argument/return type
checks, class abstract/final/visibility rules, pure
enforcement, operator-overload result types, defer on
break/continue, match forms, overload exact-vs-subtype,
short-circuiting, and formatter round-trip of 35
constructs. Declared remainders: annotations on a local
function (`@must_use fn` in a block) are still a parse
error; self-host parity for local-function hoisting.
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
check("local frames", "local_frames: Vec<Vec<(String, String)>>" in parser)
check("deferred body renames", "local_fn_renames" in parser)
check("modifier locals", "at_fn_modifier_decl()" in parser)
check("binding-aware rename", "rename_map_without" in parser)
check("display decodes local", '"$contract$$local$"' in checker)
del parser, checker

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure56-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
fn helper(x: Int) -> Int { return x + 1000; }
fn main() -> Int {
    // forward reference + local shadows top-level
    println(to_string(helper(1)));
    pure fn helper(x: Int) -> Int { return x + 1; }
    // mutual recursion
    fn even(n: Int) -> Bool {
        if n == 0 { return true; }
        return odd(n - 1);
    }
    fn odd(n: Int) -> Bool {
        if n == 0 { return false; }
        return even(n - 1);
    }
    println(to_string(even(10)));
    println(to_string(odd(7)));
    // overloads, called directly and from a sibling
    fn describe(x: Int) -> String { return "int " + to_string(x); }
    fn describe(x: String) -> String { return "text " + x; }
    fn both() -> String { return describe(7) + "/" + describe("yev"); }
    println(both());
    // modifiers, generic, named/default, variadic siblings
    pure fn doubled(x: Int) -> Int { return helper(x) * 2 - 2; }
    println(to_string(doubled(20)));
    fn id<T>(x: T) -> T { return x; }
    fn use_id() -> Int { return id::<Int>(5); }
    println(to_string(use_id()));
    fn greet(name: String, greeting: String = "local") -> String {
        return greeting + " " + name;
    }
    fn shout() -> String { return greet(name: "yev"); }
    println(shout());
    fn sum(xs: ...Int) -> Int {
        var t = 0;
        for x in xs { t += x; }
        return t;
    }
    fn go() -> Int {
        let ys = [1, 2, 3];
        return sum(...ys);
    }
    println(to_string(go()));
    generator fn squares(n: Int) -> Int {
        var i = 0;
        while i < n {
            yield i * i;
            i += 1;
        }
    }
    println(to_string(squares(4).len()));
    // nested local calling an enclosing local; enclosing
    // local declared after the nested block
    if true {
        fn inner(x: Int) -> Int { return later(x) + helper(x); }
        println(to_string(inner(1)));
    }
    fn later(x: Int) -> Int { return x + 10; }
    // contract-carrying locals, same name in two blocks
    if true {
        fn checked(x: Int) -> Int requires x > 0 { return x + 1; }
        println(to_string(checked(1)));
    }
    if true {
        fn checked(x: Int) -> Int requires x > 0 { return x + 2; }
        println(to_string(checked(1)));
    }
    // bindings shadow the local function in their scope
    let o: Option<Int> = Option::Some(10);
    match o {
        Some(helper) => println(to_string(helper)),
        None => println("none")
    };
    for helper in 0..2 {
        println(to_string(helper));
    }
    let (helper, other) = (30, 12);
    println(to_string(helper + other));
    return 0;
}
'''
EXPECTED = """2
true
true
int 7/text yev
40
5
local yev
6
4
13
2
3
10
0
1
42
"""

DIAGNOSTICS = [
    ("duplicate local signature",
     "fn main() -> Int { fn f(x: Int) -> Int { return x + 1; } "
     "fn f(x: Int) -> Int { return x + 2; } println(to_string(f(1))); return 0; }",
     "duplicate overload of `f` with the same parameter types (Int)", 1),
    ("pure local calls impure sibling",
     "fn main() -> Int { fn f(x: Int) -> Int { println(\"f\"); return x; } "
     "pure fn g(x: Int) -> Int { return f(x); } println(to_string(g(1))); return 0; }",
     "`pure fn g` cannot call `f`, which is not declared `pure`", 1),
    ("static local",
     "fn main() -> Int { static fn f(x: Int) -> Int { return x; } return f(1); }",
     "`static` applies to a class/impl method", 1),
    ("local does not capture",
     "fn main() -> Int { let y = 10; fn f(x: Int) -> Int { return x + y; } "
     "println(to_string(f(1))); return 0; }",
     "unknown name `y`", 1),
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"probe_{tag}"
        r = run([str(YEVC), "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {tag}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"probe output {tag}", r.returncode == 0 and r.stdout == EXPECTED)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
    # formatter: modifiers and mutual locals round-trip
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt keeps pure local", r.returncode == 0 and "pure fn doubled" in r.stdout)
    check("fmt keeps generator local", "generator fn squares" in r.stdout)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(formatted)])
    check("fmt idempotent", r2.stdout == r.stdout)
    exe = tmp / "probe_fmt"
    r = run([str(YEVC), "build", str(formatted), "-o", str(exe)])
    check("formatted builds", r.returncode == 0)
    if r.returncode == 0:
        r = run([str(exe)])
        check("formatted output", r.stdout == EXPECTED)
    # lint: used locals are not dead code, no mangled names
    r = run([str(YEVC), "lint", str(probe)])
    check("lint no mangled names", r.returncode == 0 and "$local" not in (r.stdout + r.stderr))
    # cross-file: locals inside an imported function
    (tmp / "lib.yev").write_text(
        "fn compute(x: Int) -> Int {\n"
        "    fn even(n: Int) -> Bool {\n"
        "        if n == 0 { return true; }\n"
        "        return odd(n - 1);\n"
        "    }\n"
        "    fn odd(n: Int) -> Bool {\n"
        "        if n == 0 { return false; }\n"
        "        return even(n - 1);\n"
        "    }\n"
        "    if even(x) { return x; }\n"
        "    return x + 1;\n"
        "}\n")
    (tmp / "main.yev").write_text(
        "import \"lib.yev\";\n"
        "fn main() -> Int { println(to_string(compute(41))); return 0; }\n")
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"xfile_{tag}"
        r = run([str(YEVC), "build", str(tmp / "main.yev"), "-o", str(exe)] + opt)
        check(f"cross-file builds {tag}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"cross-file output {tag}", r.stdout == "42\n")
    # diagnostics
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and out.count(needle) == count and "$local" not in out)

# the shipped example
example = ROOT / "examples" / "closure56_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure56-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
