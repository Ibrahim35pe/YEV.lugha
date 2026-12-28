#!/usr/bin/env python3
r"""Closure63-a: generic type aliases, destructuring
`for` patterns, and two defects found beside them.

Every item below was reproduced against the base
compiler (426234e) before fixing:

1. Generic type aliases (closure61-a remainder) were a
   parse error: `type Box<T> = List<T>;` drew
   "expected `=`, found `<`". Aliases now take type
   parameters with bounds/`where` exactly like generic
   functions, expand transparently at each use
   (`Box<Int>` is `List<Int>` in every later check),
   and diagnose arity, bare use, unknown body/bound
   names, duplicate parameters and cycles.
2. `for (a, b) in pairs` (closure61-a remainder) was a
   parse error ("expected identifier, found `(`"), as
   was `for _ in xs`. A `for` head may now be any
   pattern; it binds like a one-arm match over each
   element (tuple/struct/nested/`@`/wildcard/single-
   variant/or patterns, generators and arrays too)
   and must be exhaustive over the element type, so
   `for Some(v) in opts` is E103, never a silent skip.
3. `subst_type` had no `Array` arm, so a generic
   struct field `a: Array<T, 3>` kept the bare
   parameter after instantiation: `B<Int>` rejected
   Int elements with "expected T, found Int".
4. A struct literal inside delimiters in a condition
   was a parse error: `for p in [P { x: 1 }] { ... }`
   and `if [P { x: 1 }].len() == 1 { ... }` drew
   "expected `]`, found `{`", although the literal is
   unambiguous inside `[]`/`()`/call arguments/an
   index. The no-struct-literal condition context now
   ends at the opening delimiter and resumes after it.

Declared remainders: constructing through an alias
(`Box { ... }` / `Alias::Variant(...)`) still names
the underlying type, `@derive(Ord)`/`Hash` still do
not exist, and the self-hosted compiler does not yet
implement generic aliases or `for` patterns (parity).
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
parser = (ROOT / "src" / "parser.rs").read_text()
checker = (ROOT / "src" / "checker.rs").read_text()
check("parser generic alias + for pattern",
      "fn parse_type_alias" in parser
      and "parse_type_params" in parser
      and "fn for_pattern_ahead" in parser)
check("checker alias expansion + Array subst",
      "fn expand_alias" in checker
      and "Type::Array(t, n) => Type::Array(Box::new(subst_type(t, subst)), *n)"
      in checker
      and "`for` pattern can fail to match" in checker)
check("guide documents both forms",
      "for (name, score) in" in
      (ROOT / "docs" / "guide" / "04-control-flow.md").read_text()
      and "type Box<T> = List<T>;" in
      (ROOT / "docs" / "guide" / "08-generics.md").read_text())
del parser, checker

YEVC = pathlib.Path(os.environ.get("YEVC", ""))
if not YEVC.is_file():
    YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.is_file():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.is_file():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure63-a structural")
    sys.exit(1 if fails else 0)
YEVC = str(YEVC)

PROBE = r'''
type Box<T> = List<T>;
type Pairs<T> = Box<(T, T)>;
type Maybe<T> = Option<T>;
type Vec3<T> = Array<T, 3>;
struct Point { x: Int, y: Int }
struct Holder<T> { a: Array<T, 3> }
trait Speak { fn speak(self: &Self) -> String; }
struct Dog { n: String }
impl Speak for Dog {
    fn speak(self: &Self) -> String { return self.n + "!"; }
}
type Speakers<T: Speak> = List<T>;
fn first<T>(xs: &Box<T>) -> Maybe<T> {
    if xs.len() == 0 { return Option::None; }
    return Option::Some(xs[0]);
}
generator fn gen_pairs(n: Int) -> (Int, Int) {
    var i = 0;
    while i < n { yield (i, i * 10); i += 1; }
}
fn main() -> Int {
    var pairs: Pairs<Int> = [(1, 2), (3, 4)];
    var total = 0;
    for (a, b) in pairs invariant a >= 0 { total += a * b; }
    println("pairs=" + to_string(total));
    var points: Box<Point> = [Point { x: 1, y: 2 }, Point { x: 3, y: 4 }];
    var area = 0;
    for Point { x, y } in points { area += x * y; }
    println("area=" + to_string(area));
    println("first=" + to_string(first(&[7, 8]) ?? 0));
    var v: Vec3<Int> = [1, 2, 3];
    println("vec=" + to_string(v[0] + v[2]));
    let h: Holder<Int> = Holder { a: [4, 5, 6] };
    println("holder=" + to_string(h.a[0] + h.a[2]));
    var dogs: Speakers<Dog> = [Dog { n: "rex" }];
    println("speak=" + dogs[0].speak());
    var gen_total = 0;
    for (a, b) in gen_pairs(3) { gen_total += a + b; }
    println("gen=" + to_string(gen_total));
    var count = 0;
    for _ in pairs { count += 1; }
    println("count=" + to_string(count));
    // struct literals inside delimiters in conditions
    var delim = 0;
    if [Point { x: 1, y: 2 }].len() == 1 { delim += 1; }
    if (Point { x: 2, y: 0 }).x == 2 { delim += 2; }
    for p in [Point { x: 5, y: 0 }, Point { x: 6, y: 0 }] {
        delim += p.x;
    }
    println("delim=" + to_string(delim));
    return 0;
}
'''
EXPECTED = ("pairs=14\narea=14\nfirst=7\nvec=4\nholder=10\n"
            "speak=rex!\ngen=33\ncount=2\ndelim=14\n")

DIAGS = [
    ("alias arity",
     "type Box<T> = List<T>;\nfn main() -> Int {\n"
     "    var b: Box<Int, String> = [1];\n    return 0;\n}\n",
     "`Box` takes 1 type argument(s), found 2"),
    ("alias bare",
     "type Box<T> = List<T>;\nfn main() -> Int {\n"
     "    var b: Box = [1];\n    return 0;\n}\n",
     "generic type `Box` needs type arguments"),
    ("plain alias with args",
     "type A = Int;\nfn main() -> Int {\n"
     "    var b: A<Int> = 1;\n    return 0;\n}\n",
     "`A` takes 0 type argument(s), found 1"),
    ("alias bound violation",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "struct Rock { }\ntype Speakers<T: Speak> = List<T>;\n"
     "fn main() -> Int {\n"
     "    var xs: Speakers<Rock> = [Rock {}];\n    return 0;\n}\n",
     "Rock does not implement trait `Speak` (bound on `T`)"),
    ("alias cycle",
     "type A<T> = B<T>;\ntype B<T> = A<T>;\n"
     "fn main() -> Int { return 0; }\n",
     "cyclic type alias involving"),
    ("alias unknown body type",
     "type A<T> = List<Nope>;\nfn main() -> Int { return 0; }\n",
     "unknown type `Nope`"),
    ("for refutable pattern",
     "fn main() -> Int {\n"
     "    var xs: List<Option<Int>> = [Option::Some(1)];\n"
     "    for Some(v) in xs { println(to_string(v)); }\n"
     "    return 0;\n}\n",
     "`for` pattern can fail to match an element of type Option<Int>"),
    ("for pattern over range",
     "fn main() -> Int {\n"
     "    for (a, b) in 0..3 { println(to_string(a)); }\n"
     "    return 0;\n}\n",
     "a `for` pattern destructures collection elements"),
    ("for duplicate binding",
     "fn main() -> Int {\n"
     "    for (a, a) in [(1, 2)] { println(to_string(a)); }\n"
     "    return 0;\n}\n",
     "duplicate name `a` in this scope"),
]

DEBUG_SRC = r'''
fn show() -> Int {
    var total = 0;
    for (name, n) in [("a", 1), ("b", 2)] {
        total += n;
        println(name);
    }
    return total;
}
fn main() -> Int {
    println(to_string(show()));
    return 0;
}
'''

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("probe" + label.replace("-", "_"))
        r = run([YEVC, "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {label}", r.returncode == 0,
              r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"probe output {label}",
                  r.returncode == 0 and r.stdout == EXPECTED,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
        r = run([YEVC, emit, str(probe)])
        check(f"{emit} probe", r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    # formatter: idempotent, comments stay in the pattern,
    # formatted form runs identically
    fmt_src = tmp / "fmt_src.yev"
    fmt_src.write_text(
        "type Box<T> = List<T>;\n"
        "fn main() -> Int {\n"
        "    var t = 0;\n"
        "    for (a, /* c */ b) in [(1, 2)] { t += a + b; }\n"
        "    println(to_string(t));\n"
        "    return 0;\n"
        "}\n")
    r = run([YEVC, "fmt", str(fmt_src)])
    check("fmt probe", r.returncode == 0 and "/* c */" in r.stdout,
          r.stdout + r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (probe)", r2.stdout == r.stdout,
          r2.stdout + r2.stderr)
    exe = tmp / "fmt_exe"
    r3 = run([YEVC, "build", str(formatted), "-o", str(exe)])
    if r3.returncode == 0:
        r3 = run([str(exe)])
    check("formatted probe runs", r3.returncode == 0
          and r3.stdout == "3\n", r3.stdout + r3.stderr)
    # example file
    example = ROOT / "examples" / "closure63_a.yev"
    exe = tmp / "example"
    r = run([YEVC, "build", str(example), "-o", str(exe)])
    check("example builds", r.returncode == 0, r.stdout + r.stderr)
    if r.returncode == 0:
        r = run([str(exe)])
        check("example output", r.returncode == 0 and r.stdout ==
              "pairs=14\narea=14\nmaybe=7\ncount=2\n",
              r.stdout + r.stderr)
    # diagnostics: clean, no internal name leaking
    for name, src, needle in DIAGS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([YEVC, "build", str(f), "-o", str(tmp / "diag")])
        out = r.stdout + r.stderr
        check(f"diagnostic ({name})",
              r.returncode != 0 and needle in out
              and "$for_item" not in out and "$" not in out,
              out)
    # generic alias across an import
    lib = tmp / "lib.yev"
    lib.write_text("type Box<T> = List<T>;\n")
    main = tmp / "main.yev"
    main.write_text(
        'import "lib.yev";\n'
        "fn main() -> Int {\n"
        "    var b: Box<Int> = [1, 2];\n"
        "    var t = 0;\n"
        "    for (a, c) in [(1, 2)] { t += a + c; }\n"
        "    println(to_string(b.len() + t));\n"
        "    return 0;\n"
        "}\n")
    exe = tmp / "import_exe"
    r = run([YEVC, "build", str(main), "-o", str(exe)])
    check("imported generic alias builds", r.returncode == 0,
          r.stdout + r.stderr)
    if r.returncode == 0:
        r = run([str(exe)])
        check("imported generic alias runs",
              r.returncode == 0 and r.stdout == "5\n",
              r.stdout + r.stderr)
    # debugger snapshot of pattern bindings
    dbg = tmp / "dbg.yev"
    dbg.write_text(DEBUG_SRC)
    r = run([YEVC, "debug", str(dbg), "--break", "show"],
            stdin="step\nstep\nstep\nstep\nlocals\ncontinue\n")
    check("debug pattern locals snapshot",
          r.returncode == 0 and 'name="a"' in r.stdout
          and "n=1" in r.stdout
          and "program exited ok" in r.stdout,
          r.stdout + r.stderr)

print(f"{'FAIL' if fails else 'PASS'} closure63-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
