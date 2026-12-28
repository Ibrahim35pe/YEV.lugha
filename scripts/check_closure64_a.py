#!/usr/bin/env python3
r"""Closure64-a: alias construction, Float16 literal
correct rounding, const evaluation, Array inference,
and self-host parity for the recent batches.

Every defect below was reproduced against the base
compiler (219b411) before fixing:

1. Constructing through a type alias failed:
   `type P2 = Point; P2 { x: 3 }` drew E101 unknown
   struct `P2`; `E2::A(3)`, `Maybe::None`,
   `MyInt::MAX`, `P2::make()`, generic `Box { ... }`
   and patterns `E2::A(v)` / `P2 { x, .. }` likewise.
   An alias now names the underlying type for
   construction, qualification and patterns, a plain
   alias pins the result type, and generic alias
   bounds are checked at construction.
2. Float16 literals were rounded twice (decimal ->
   Float -> Float16): `1.00048828125000000001f16`
   (just above the midpoint) became 1.0, and
   `0.00000003f16` became 0 instead of the smallest
   subnormal. Literals now round the written decimal
   exactly, ties to even.
3. A `const` initializer that certainly traps passed
   `yevc check` and panicked at first use
   (`const X: Int = 1 / 0;`). Const initializers are
   now evaluated at compile time; overflow, division
   by zero, shift out of range and list index out of
   bounds are E102 at check time. Block/match const
   bindings (`{ let a = 3; a * 2 }`,
   `match Some(3) { Some(v) => v }`) were wrongly
   rejected as "not a const" and now work.
4. Generic inference had no Array arm:
   `fn first<T>(a: Array<T, 3>) -> T` called with
   `[7, 8, 9]` failed to infer T. Inference,
   materialization and derive parameterisation now
   walk Array types.

Self-host parity (parser/checker/compiler in
selfhost/*.yev): generic aliases with bounds/where,
destructuring `for` patterns, struct literals inside
delimiters in conditions, alias construction and
patterns, qualified/nested variant patterns, exact
Float16 literals, const block/match bindings and
const trap diagnosis now match Stage 0 on the probes
below (compiled with both compilers, outputs
compared).

Declared remainders: `@derive(Ord)`/`Hash` do not
exist (no Ord/Hash traits in core), function
parameters are not patterns, bound method values
(`let f = p.get;`) are not yet compiled by the
self-hosted compiler, and joint exhaustiveness of
nested variant patterns is approximated in the
self-hosted checker/compiler summaries.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=300, stdin=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin)


# --- structural ---
ast = (ROOT / "src" / "ast.rs").read_text()
checker = (ROOT / "src" / "checker.rs").read_text()
check("exact Float16 decimal rounding",
      "fn decimal_to_f16_bits" in ast)
check("alias construction + const evaluation",
      "fn alias_expansion_cached" in checker
      and "fn eval_const_decls" in checker
      and "initializer traps at compile time" in checker)
for tool in ("parser", "checker", "compiler"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} parity markers",
          "Closure64-a" in text and "lt_f16_exact" in text)
guide08 = (ROOT / "docs" / "guide" / "08-generics.md").read_text()
guide02 = (ROOT / "docs" / "guide" / "02-values-and-types.md").read_text()
check("guide documents alias construction + const traps",
      "P2 { x: 1, y: 2 }" in guide08
      and "traps at compile time" in guide02)
del ast, checker, guide08, guide02

YEVC = pathlib.Path(os.environ.get("YEVC", ""))
if not YEVC.is_file():
    YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.is_file():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.is_file():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure64-a structural")
    sys.exit(1 if fails else 0)
YEVC = str(YEVC)

EXPECTED_EXAMPLE = (
    "point=3\npair=7 box=hi\ncircle=5\nnone\n"
    "max=9223372036854775807\nf16=1.000977\n"
    "tiny=5.960464e-8\nconst=46\nfirst=7\n")

DIAGS = [
    ("alias bound violation at construction",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "struct Pair<T> { v: T }\n"
     "type Sorted<T: Speak> = Pair<T>;\n"
     "fn main() -> Int { let p = Sorted { v: 3 };"
     " return p.v; }\n",
     "does not implement trait `Speak`"),
    ("alias to non-struct construction",
     "type MyInt = Int;\n"
     "fn main() -> Int { let x = MyInt { v: 3 };"
     " return 0; }\n",
     "is an alias for Int, not a struct"),
    ("wrong variant through alias",
     "enum E { A(Int), B }\ntype E2 = E;\n"
     "fn main() -> Int { let e = E2::C(3); return 0; }\n",
     "C"),
    ("const division by zero",
     "const X: Int = 1 / 0;\n"
     "fn main() -> Int { return X; }\n",
     "const `X` initializer traps at compile time:"
     " division by zero"),
    ("const overflow chain",
     "const A: Int = 9223372036854775807;\n"
     "const B: Int = A + 1;\n"
     "fn main() -> Int { return B; }\n",
     "initializer traps at compile time:"
     " integer overflow"),
    ("const shift out of range",
     "const X: Int = 1 << 64;\n"
     "fn main() -> Int { return X; }\n",
     "shift amount out of range"),
    ("const list index out of bounds",
     "const X: Int = [1, 2][5];\n"
     "fn main() -> Int { return X; }\n",
     "list index out of bounds"),
    ("Float16 literal out of range",
     "fn main() -> Int { let x: Float16 = 65520f16;"
     " return 0; }\n",
     "out of range for Float16"),
    ("Array inference still rejects List value",
     "fn first<T>(a: Array<T, 3>) -> T { return a[0]; }\n"
     "fn main() -> Int { let xs: List<Int> = [1, 2, 3];"
     " return first(xs); }\n",
     "Array"),
]

# Parity probes: (name, source, expected stdout or None
# when both compilers must reject).
PARITY = [
    ("generic_alias",
     "type Box<T> = List<T>;\n"
     "fn main() -> Int { let b: Box<Int> = [1, 2];"
     " println(to_string(b[1])); return 0; }\n",
     "2\n"),
    ("generic_alias_bounds_where",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "struct Dog { n: String }\n"
     "impl Speak for Dog { fn speak(self: &Self)"
     " -> String { return self.n + \"\"; } }\n"
     "type Pack<T> = List<T> where T: Speak;\n"
     "fn main() -> Int { let p: Pack<Dog> ="
     " [Dog { n: \"rex\" }]; println(p[0].speak());"
     " return 0; }\n",
     "rex\n"),
    ("for_pattern",
     "fn main() -> Int { var t = 0;"
     " for (a, b) in [(1, 2), (3, 4)] { t += a * b; }"
     " println(to_string(t)); return 0; }\n",
     "14\n"),
    ("for_pattern_refutable",
     "fn main() -> Int {"
     " for Option::Some(v) in [Option::Some(1)]"
     " { println(to_string(v)); } return 0; }\n",
     None),
    ("delimited_struct",
     "struct P { x: Int }\n"
     "fn main() -> Int { if [P { x: 1 }].len() == 1"
     " { println(\"y\"); } return 0; }\n",
     "y\n"),
    ("alias_ctor",
     "struct P { x: Int }\ntype P2 = P;\n"
     "fn main() -> Int { let p = P2 { x: 3 };"
     " println(to_string(p.x)); return 0; }\n",
     "3\n"),
    ("alias_enum",
     "enum E { A(Int), B }\ntype E2 = E;\n"
     "fn main() -> Int { let e = E2::A(3);"
     " match e { E2::A(v) => println(to_string(v)),"
     " E2::B => println(\"b\") }; return 0; }\n",
     "3\n"),
    ("alias_more",
     "struct P { x: Int }\ntype P2 = P;\n"
     "struct Pair<T> { v: T }\n"
     "type IP = Pair<Int>;\ntype Box<T> = Pair<T>;\n"
     "type Maybe = Option<Int>;\ntype MyInt = Int;\n"
     "fn main() -> Int {\n"
     "    let a: P = P2 { x: 3 };\n"
     "    let b: Pair<Int> = IP { v: 4 };\n"
     "    let c: Pair<String> = Box { v: \"hi\" };\n"
     "    let m: Option<Int> = Maybe::None;\n"
     "    println(to_string(a.x + b.v));\n"
     "    println(c.v);\n"
     "    println(to_string(MyInt::MAX));\n"
     "    match m { Option::None => println(\"none\"),"
     " Option::Some(v) => println(to_string(v)) };\n"
     "    match a { P2 { x, .. } =>"
     " println(to_string(x)) };\n"
     "    return 0;\n}\n",
     "7\nhi\n9223372036854775807\nnone\n3\n"),
    ("nested_pat",
     "fn main() -> Int {"
     " match Option::Some(Option::Some(4)) {"
     " Option::Some(Option::Some(v)) =>"
     " println(to_string(v)), _ => println(\"n\") };"
     " return 0; }\n",
     "4\n"),
    ("f16_lit",
     "fn main() -> Int {"
     " let x: Float16 = 1.00048828125000000001f16;"
     " println(to_string(x));"
     " let y: Float16 = 0.00000003f16;"
     " println(to_string(y)); return 0; }\n",
     "1.000977\n5.960464e-8\n"),
    ("f16_out_of_range",
     "fn main() -> Int { let x: Float16 = 70000.0f16;"
     " println(to_string(x)); return 0; }\n",
     None),
    ("const_let",
     "const X: Int = { let a = 3; a * 2 };\n"
     "fn main() -> Int { println(to_string(X));"
     " return 0; }\n",
     "6\n"),
    ("const_ok",
     "const X: Int = { let a = 3; a * 2 };\n"
     "const Y: Int = match Option::Some(3) {"
     " Option::Some(v) => v + 1,"
     " Option::None => 0 };\n"
     "const Z: Bool = false && (1 / 0 == 0);\n"
     "fn main() -> Int { println(to_string(X + Y));"
     " println(to_string(Z)); return 0; }\n",
     "10\nfalse\n"),
    ("const_trap",
     "const X: Int = 1 / 0;\n"
     "fn main() -> Int { println(to_string(X));"
     " return 0; }\n",
     None),
    ("const_trap_chain",
     "const A: Int = 9223372036854775807;\n"
     "const B: Int = A + 1;\n"
     "fn main() -> Int { println(to_string(B));"
     " return 0; }\n",
     None),
    ("array_infer",
     "fn first<T>(a: Array<T, 3>) -> T { return a[0]; }\n"
     "fn main() -> Int { println(to_string("
     "first([7, 8, 9]))); return 0; }\n",
     "7\n"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    # example, plain + --opt
    example = ROOT / "examples" / "closure64_a.yev"
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("example" + label.replace("-", "_"))
        r = run([YEVC, "build", str(example), "-o", str(exe)]
                + opt)
        check(f"example builds {label}", r.returncode == 0,
              r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    # formatter round-trip on the example
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)", r2.stdout == r.stdout,
          r2.stdout + r2.stderr)
    # diagnostics
    for name, src, needle in DIAGS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([YEVC, "check", str(f)])
        out = r.stdout + r.stderr
        check(f"diagnostic ({name})",
              r.returncode != 0 and needle in out, out)
    # --- self-host parity ---
    tools = {}
    for tool in ("parser", "checker", "compiler"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)], timeout=600)
        check(f"selfhost {tool} builds", r.returncode == 0,
              r.stdout + r.stderr)
        tools[tool] = str(exe)
    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        if expected is None:
            check(f"parity {name} rejected by both",
                  r0.returncode != 0 and rc.returncode != 0,
                  r0.stdout + r0.stderr + rc.stdout
                  + rc.stderr)
            rcomp = run([tools["compiler"], str(f)])
            check(f"parity {name} compiler rejects",
                  rcomp.returncode != 0,
                  rcomp.stdout[-500:] + rcomp.stderr)
            continue
        check(f"parity {name} parser+checker accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              rp.stderr + rc.stdout + rc.stderr)
        # Stage 0 run
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout if r.returncode == 0 \
            else "<build failed>"
        # Self-hosted compiler run
        rcomp = run([tools["compiler"], str(f)])
        out_sh = "<compile failed>"
        if rcomp.returncode == 0:
            asm = tmp / f"par_{name}.s"
            asm.write_text(rcomp.stdout)
            exe_sh = tmp / f"par_{name}_sh"
            ra = run([YEVC, "assemble", str(asm),
                      "-o", str(exe_sh)])
            if ra.returncode == 0:
                out_sh = run([str(exe_sh)]).stdout
        check(f"parity {name} outputs match",
              out0 == expected and out_sh == expected,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"expected={expected!r}")

print(f"{'FAIL' if fails else 'PASS'} closure64-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
