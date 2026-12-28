#!/usr/bin/env python3
r"""Closure58-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(9c79b0f) before fixing:

1. Annotations on a local function were a parse error
   ("expected expression, found `@`") — the remainder
   carried since closure56-a — although `@must_use` /
   `@deprecated` / `@allow(deprecated)` work on top-level
   functions and methods, and the formatter already knew
   how to print them on a local. They parse, enforce
   (including per-overload and inside `@allow(deprecated)`
   locals), and round-trip through the formatter now; an
   annotation before anything else in a block is a clean
   E205 naming the rule.
2. Sibling type inference was missing: expected-type
   propagation covered arguments/returns/fields and later
   match arms / list elements, but `x == Option::None`,
   `xs == []` (either order), `if c { Option::None } else
   { Option::Some(1) }` (either order), a first match arm
   or list element of `Option::None`/`[]`, and
   `Option::None ?? 7` all drew "cannot infer …; annotate
   the type" (plus a leaked secondary `unknown name
   $coalesce`). The checker now passes the sibling's type
   as the expected type for exactly the hint-needing
   forms, YIR mirrors it (a String payload otherwise
   printed as a pointer integer), and internal `$…` names
   never leak in diagnostics.
3. A function name was not a value without an expected
   `fn` type: `let f = inc;` drew "unknown name `inc`"
   (leaking `$local$0$inc` for a local), although
   `apply(inc, x)` and an annotated binding worked. A
   single non-generic declaration now fixes the type in
   checker and YIR; overloaded/generic names get that
   diagnostic by name.
4. `@must_use`/`@deprecated` on a trait method governed
   only `dyn`/bound dispatch; a concrete call whose
   implementation carried no annotation could discard /
   use it freely (required and default methods alike).
   Concrete calls now enforce the trait declaration's
   annotation, reporting the implementation's own when
   both are present.
5. `Option<String>` equality segfaulted in the base
   compiler: `tagged_eq` compared payloads when only the
   left tag matched, so `Some("x") == None`
   string-compared None's empty payload slot (likewise
   `Ok(..) == Err(..)`). Payloads compare only when the
   tags are equal.

Audited, not defects: evaluation order (arguments,
binary operands, index/compound assignment — each place
evaluated once, left-to-right), short-circuit and
coalesce laziness, closure loop capture, move/borrow
checking (loop/branch moves, borrow-while-mutate,
returning a borrow), match exhaustiveness and range
patterns, operator precedence, literal forms/escapes,
generic bounds, dyn dispatch, extension methods,
defer capture timing, generator early return.
Declared remainders: `Result::Ok(1) == Result::Err("e")`
still needs an annotation (neither side fixes both type
parameters); `for ch in "…"` still iterates UTF-8 bytes
as Int (changing the element type would break existing
programs); assigning through a `&mut Int`/`&mut String`
parameter is still rejected (scalar borrow is a copy by
design); self-host parity for local-function annotations,
sibling inference, fn-name values and trait-annotation
enforcement.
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
yir = (ROOT / "src" / "yir.rs").read_text()
fmt = (ROOT / "src" / "fmt.rs").read_text()
check("annotated local fn scan", "fn at_annotated_local_fn" in parser)
check("block annotation diagnostic",
      "annotations inside a block can only annotate a local function" in parser)
check("sibling hint detection", "fn expr_needs_hint" in checker)
check("fn name as value", "a function name is a value" in checker)
check("trait annotation on concrete call",
      "an annotation on the trait" in checker)
check("yir fn value without expected", "let f = inc" in yir)
check("tagged eq tag guard", "both_tags" in yir)
check("fmt keeps local annotations", "Closure58-a: annotations on a local" in fmt)
del parser, checker, yir, fmt

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure58-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
trait Greeter {
    @must_use
    fn greet(self: &Self) -> String;
    fn name(self: &Self) -> String;
    @must_use
    fn shout(self: &Self) -> String { return self.name() + "!"; }
}
struct Person { n: String }
impl Greeter for Person {
    fn greet(self: &Self) -> String { return "hi " + self.n; }
    fn name(self: &Self) -> String { return f"{self.n}"; }
}
fn inc(x: Int) -> Int { return x + 1; }
fn dec(x: Int) -> Int { return x - 1; }
fn main() -> Int {
    // annotated locals: forward call, sibling call, overloads
    println(to_string(later(1)));
    @must_use
    fn later(x: Int) -> Int { return helper(x) + 1; }
    fn helper(x: Int) -> Int { return x * 10; }
    @must_use
    pure fn pick(x: Int) -> Int { return x + 100; }
    fn pick(x: String) -> String { return x + "?"; }
    println(to_string(pick(1)));
    pick("discard-ok");
    @allow(deprecated)
    fn use_old() -> Int { return old_fn(2); }
    @deprecated("use later")
    fn old_fn(x: Int) -> Int { return x + 1; }
    println(to_string(use_old()));
    @must_use
    fn id<T>(x: T) -> T { return x; }
    println(id("generic"));
    // sibling inference, Int and String payloads
    let maybe: Option<Int> = Option::Some(3);
    println(to_string(maybe == Option::None));
    println(to_string(Option::None == maybe));
    let xs = [1, 2];
    println(to_string(xs == []));
    println(to_string([] == xs));
    let a = if true { Option::None } else { Option::Some(5) };
    println(to_string(a ?? 0));
    let b = if false { Option::Some(6) } else { Option::None };
    println(to_string(b ?? 0));
    let c = if true { [] } else { ["x"] };
    println(to_string(c.len()));
    let d = match 1 { 0 => Option::None, _ => Option::Some(7) };
    println(to_string(d ?? 0));
    let e = [Option::None, Option::Some(8)];
    println(to_string(e[1] ?? 0));
    let f = [[], [9]];
    println(to_string(f[1][0]));
    println(to_string(Option::None ?? 10));
    println(Option::None ?? "fallback");
    let g = [[Option::None], [Option::Some(11)]];
    println(to_string(g[1][0] ?? 0));
    let r: Result<Int, String> = Result::Ok(1);
    println(to_string(r == Result::Err("bad")));
    let s1 = if true { Option::None } else { Option::Some("then") };
    println(s1 ?? "s1-none");
    let s2 = match 1 { 0 => Option::None, _ => Option::Some("match") };
    println(s2 ?? "s2-none");
    let s3 = [Option::None, Option::Some("list")];
    println(s3[0] ?? "s3-none");
    println(s3[1] ?? "s3-bad");
    // Option/Result equality across variants (was a segfault)
    let some_s: Option<String> = Option::Some("eq");
    let none_s: Option<String> = Option::None;
    println(to_string(some_s == none_s));
    println(to_string(none_s == none_s));
    println(to_string(some_s == some_s));
    println(to_string(some_s != none_s));
    let ok_r: Result<String, String> = Result::Ok("v");
    let err_r: Result<String, String> = Result::Err("e");
    println(to_string(ok_r == err_r));
    println(to_string(err_r == err_r));
    // function name as a value, no annotation
    let p = inc;
    println(to_string(p(41)));
    fn local_inc(x: Int) -> Int { return x + 2; }
    let q = local_inc;
    println(to_string(q(40)));
    let fs = [inc, dec];
    println(to_string(fs[0](1)) + "," + to_string(fs[1](1)));
    // trait annotations, concrete call, result used
    let person = Person { n: "Sara" };
    println(person.greet());
    println(person.shout());
    return 0;
}
'''
EXPECTED = """11
101
3
generic
false
false
false
false
0
0
0
7
8
9
10
fallback
11
false
s1-none
match
s3-none
list
false
true
true
true
false
true
42
42
2,0
hi Sara
Sara!
"""

DIAGNOSTICS = [
    ("discard must_use local",
     "fn main() -> Int { @must_use fn f(x: Int) -> Int { return x; } "
     "f(1); return 0; }",
     "unused result of `f`, which is annotated `@must_use`", 1),
    ("deprecated local use",
     "fn main() -> Int { @deprecated(\"old\") fn f(x: Int) -> Int "
     "{ return x; } println(to_string(f(1))); return 0; }",
     "use of deprecated function `f`: old", 1),
    ("unknown annotation on local",
     "fn main() -> Int { @nope fn f(x: Int) -> Int { return x; } "
     "return f(1); }",
     "unknown annotation `@nope`", 1),
    ("derive on local fn",
     "fn main() -> Int { @derive(Clone) fn f(x: Int) -> Int "
     "{ return x; } return f(1); }",
     "`@derive` cannot annotate function `f`", 1),
    ("annotation on let in block",
     "fn main() -> Int { @must_use let f = 1; return f; }",
     "annotations inside a block can only annotate a local function", 1),
    ("discard must_use trait method, concrete",
     "trait T { @must_use fn get(self: &Self) -> Int; } "
     "struct P { x: Int } "
     "impl T for P { fn get(self: &Self) -> Int { return self.x; } } "
     "fn main() -> Int { let p = P { x: 1 }; p.get(); return 0; }",
     "unused result of `T::get`, which is annotated `@must_use`", 1),
    ("discard must_use trait default, concrete",
     "trait T { fn base(self: &Self) -> Int; "
     "@must_use fn get(self: &Self) -> Int { return self.base(); } } "
     "struct P { x: Int } "
     "impl T for P { fn base(self: &Self) -> Int { return self.x; } } "
     "fn main() -> Int { let p = P { x: 1 }; p.get(); return 0; }",
     "unused result of `T::get`, which is annotated `@must_use`", 1),
    ("deprecated trait method, concrete",
     "trait T { @deprecated(\"old\") fn get(self: &Self) -> Int; } "
     "struct P { x: Int } "
     "impl T for P { fn get(self: &Self) -> Int { return self.x; } } "
     "fn main() -> Int { let p = P { x: 1 }; "
     "println(to_string(p.get())); return 0; }",
     "use of deprecated method `T::get`: old", 1),
    ("overloaded fn as value",
     "fn f(x: Int) -> Int { return x; } "
     "fn f(x: String) -> String { return x; } "
     "fn main() -> Int { let g = f; return 0; }",
     "overloaded function `f` used as a value needs an expected fn type", 1),
    ("generic fn as value",
     "fn id<T>(x: T) -> T { return x; } "
     "fn main() -> Int { let g = id; return 0; }",
     "generic function `id` used as a value needs an expected fn type", 1),
    ("both sides need inference, no internal leak",
     "fn main() -> Int { println(to_string(Option::None == Option::None)); "
     "return 0; }",
     "cannot infer type of `Option::None`", 2),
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
            check(f"probe output {tag}",
                  r.returncode == 0 and r.stdout == EXPECTED)
            if r.stdout != EXPECTED:
                print("got:\n" + r.stdout)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
    # formatter round-trip keeps annotations and behaviour
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt probe", r.returncode == 0)
    check("fmt keeps local annotations",
          r.stdout.count("@must_use") == 5 and "@deprecated" in r.stdout
          and "@allow(deprecated)" in r.stdout)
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
    # diagnostics: exactly the named error, no internal names
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and out.count(needle) == count
              and "$local$" not in out and "$coalesce" not in out)

# the shipped example
example = ROOT / "examples" / "closure58_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure58-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
