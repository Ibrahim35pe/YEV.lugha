#!/usr/bin/env python3
r"""Closure55-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(ca71e94) before fixing:

1. Trait default methods did not exist: the guide claims
   traits declare behaviour "with default methods", but
   `fn greet(...) -> String { ... }` in a trait was a parse
   error (`expected ';', found '{'`). A default body is now
   synthesized as an ordinary impl method into every
   `impl Trait for Type` that does not provide the method
   (an impl method wins), so concrete, `dyn`, bound,
   supertrait, associated-type, generic-trait (type
   parameters substituted from the impl header),
   generic-method, `pure`, `async` and contract-carrying
   defaults all go through the existing checking/dispatch/
   codegen. The formatter prints the body, `yevc doc`
   marks it `(default)`, and a trait/impl pair split
   across files works (merged-program synthesis).
2. The `self` parameter type was barely checked: any named
   or scalar type passed, so `impl S { fn f(self: Int) }`
   compiled and reinterpreted the receiver pointer as an
   `Int` (garbage, different plain vs `--opt`),
   `self: String` segfaulted, and `self: &Box<Int>` in
   `impl Box` did the same on a `Box<String>` receiver.
   `self` must now resolve to the owner type (`Self`,
   `&Self`, `&mut Self`; the owner name `&S`/`&Box<T>`
   resolves to the same type and stays accepted) in
   traits, impls/extensions and classes. Actors already
   validated this.

Audited, not changed: float identities under `--opt`
(NaN, -0.0), div/mod strength reduction on negatives,
shift traps, float-to-int conversion traps, named/default/
variadic arguments, overload resolution, `tailrec`,
generators, closure capture-by-value, defer order,
or-patterns, `??`/`?.`/guard-let, compound assignment
(single evaluation), operator overloads, records,
generic methods, bound violations, macros, derive
(unknown names named), class abstract/final/private
rules, contracts, arrays, `?T`, `?` propagation,
extensions on primitives, supertrait requirements,
associated types, literals and escapes, short-circuit
side effects, move/borrow/invariance/override/abstract/
duplicate/exhaustiveness/infinite-size/const-cycle
diagnostics, optimizer trap preservation (LICM, dead
trapping code, inlining), formatter round-trip fuzz
(40 generated programs, idempotent, identical output)
and every guide example (21/23; the 2 failures are
import paths relative to the guide, not the compiler).
Declared remainders: a default body is checked at each
impl against the concrete `Self`, so a trait that is
never implemented does not have its default body
type-checked; self-host parity for both fixes.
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
main = (ROOT / "src" / "main.rs").read_text()
check("trait default body in AST", "pub body: Option<Block>" in ast)
check("impl trait_args recorded", "pub trait_args: Vec<TypeExpr>" in ast)
check("default synthesis", "pub fn synthesize_trait_defaults" in parser)
check("merged synthesis", "synthesize_trait_defaults(&mut items, path)" in main)
check("fmt prints default body", "a default method" in fmt)
check("doc marks default", '" (default)"' in tools)
check("self type owner check", "`self` must be the owner type" in checker)
del parser, checker, ast, fmt, tools, main

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure55-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
trait Greeter {
    fn name(self: &Self) -> String;
    fn greet(self: &Self) -> String { return "hi " + self.name(); }
    fn greet_twice(self: &Self) -> String { return self.greet() + "/" + self.greet(); }
}
struct Person { n: String }
impl Greeter for Person {
    fn name(self: &Self) -> String { return f"{self.n}"; }
}
struct Robot { id: Int }
impl Greeter for Robot {
    fn name(self: &Self) -> String { return "bot" + to_string(self.id); }
    fn greet(self: &Self) -> String { return "beep " + self.name(); }
}
trait Shape {
    fn area(self: &Self) -> Int;
    fn describe(self: &Self) -> String { return "area=" + to_string(self.area()); }
}
struct Sq { s: Int }
impl Shape for Sq { fn area(self: &Self) -> Int { return self.s * self.s; } }
fn shout<T: Greeter>(v: &T) -> String { return v.greet() + "!"; }
trait Conv<T> {
    fn convert(self: &Self, x: T) -> Int;
    fn twice(self: &Self, x: T) -> Int {
        let held: T = x;
        return self.convert(held) * 2;
    }
}
struct Len { }
impl Conv<String> for Len {
    fn convert(self: &Self, x: String) -> Int { return x.len(); }
}
trait Counter {
    fn bump(self: &mut Self) -> Unit;
    fn bump_twice(self: &mut Self) -> Unit { self.bump(); self.bump(); }
}
struct C { n: Int }
impl Counter for C { fn bump(self: &mut Self) -> Unit { self.n += 1; } }
struct S { x: Int }
impl S { fn value(self: &S) -> Int { return self.x; } }
fn main() -> Int {
    let p = Person { n: "Sara" };
    let r = Robot { id: 7 };
    println(p.greet());
    println(p.greet_twice());
    println(r.greet());
    println(shout(&p));
    let shape: dyn Shape = Sq { s: 3 };
    println(shape.describe());
    let l = Len { };
    println(to_string(l.twice("hello")));
    var c = C { n: 40 };
    c.bump_twice();
    println(to_string(c.n));
    let s = S { x: 42 };
    println(to_string(s.value()));
    return 0;
}
'''
EXPECTED = """hi Sara
hi Sara/hi Sara
beep bot7
hi Sara!
area=9
10
42
42
"""

CONTRACT_PROBE = r'''
trait Bounded {
    fn value(self: &Self) -> Int;
    fn checked(self: &Self) -> Int requires self.value() > 0 ensures result > 0 {
        return self.value();
    }
}
struct S { v: Int }
impl Bounded for S { fn value(self: &Self) -> Int { return self.v; } }
fn main() -> Int { let s = S { v: 0 - 5 }; println(to_string(s.checked())); return 0; }
'''

DIAGNOSTICS = [
    # (name, source, expected substring, expected count)
    ("self Int in impl",
     "struct S { x: Int }\nimpl S { fn f(self: Int) -> Int { return self; } }\n"
     "fn main() -> Int { let s = S { x: 1 }; return s.f(); }",
     "`self` must have type `Self`, `&Self` or `&mut Self` (here `Self` is `S`), found `Int`", 1),
    ("self String in impl",
     "struct S { x: Int }\nimpl S { fn f(self: String) -> Int { return self.len(); } }\n"
     "fn main() -> Int { let s = S { x: 1 }; return s.f(); }",
     "found `String`", 1),
    ("self concrete generic",
     "struct Box<T> { v: T }\nimpl Box { fn get(self: &Box<Int>) -> Int { return self.v; } }\n"
     "fn main() -> Int { let b = Box { v: \"x\" }; return b.get(); }",
     "`self` must have type", 1),
    ("self Int in class",
     "class C { pub x: Int, pub fn f(self: Int) -> Int { return self; } }\n"
     "fn main() -> Int { return 0; }",
     "`self` must have type", 1),
    ("self Int in trait",
     "trait T { fn f(self: Int) -> Int; }\nfn main() -> Int { return 0; }",
     "`self` must have type", 1),
    ("self Option<Self>",
     "struct S { x: Int }\nimpl S { fn f(self: Option<Self>) -> Int { return 1; } }\n"
     "fn main() -> Int { let s = S { x: 1 }; return s.f(); }",
     "`self` must have type", 1),
    ("missing required beside default",
     "trait T { fn req(self: &Self) -> Int; fn dflt(self: &Self) -> Int { return 1; } }\n"
     "struct S { v: Int }\nimpl T for S { }\nfn main() -> Int { return 0; }",
     "impl T for S is missing method `req`", 1),
    ("default body type error",
     "trait T { fn req(self: &Self) -> Int; fn dflt(self: &Self) -> Int { return \"no\"; } }\n"
     "struct S { v: Int }\nimpl T for S { fn req(self: &Self) -> Int { return self.v; } }\n"
     "fn main() -> Int { let s = S { v: 1 }; return s.dflt(); }",
     "type mismatch in return value: expected Int, found String", 1),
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
    # formatter: body kept, idempotent, formatted form runs the same
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt keeps default body", r.returncode == 0 and "fn greet(self: &Self) -> String {" in r.stdout)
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
    # doc marks the default
    r = run([str(YEVC), "doc", str(probe)])
    check("doc marks default", "(default)" in r.stdout)
    # contract on a default is enforced
    cprobe = tmp / "contract.yev"
    cprobe.write_text(CONTRACT_PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"contract_{tag}"
        r = run([str(YEVC), "build", str(cprobe), "-o", str(exe)] + opt)
        check(f"contract probe builds {tag}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"contract enforced {tag}",
                  r.returncode == 101 and "contract violation" in r.stderr)
    # cross-file trait/impl
    (tmp / "lib.yev").write_text(
        "trait Greeter {\n"
        "    fn name(self: &Self) -> String;\n"
        "    fn greet(self: &Self) -> String { return \"hi \" + self.name(); }\n"
        "}\n")
    (tmp / "main.yev").write_text(
        "import \"lib.yev\";\n"
        "struct P { n: String }\n"
        "impl Greeter for P { fn name(self: &Self) -> String { return f\"{self.n}\"; } }\n"
        "fn main() -> Int { let p = P { n: \"cross\" }; println(p.greet()); return 0; }\n")
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"xfile_{tag}"
        r = run([str(YEVC), "build", str(tmp / "main.yev"), "-o", str(exe)] + opt)
        check(f"cross-file builds {tag}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"cross-file output {tag}", r.stdout == "hi cross\n")
    # diagnostics
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and out.count(needle) == count)

# the shipped example
example = ROOT / "examples" / "closure55_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure55-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
