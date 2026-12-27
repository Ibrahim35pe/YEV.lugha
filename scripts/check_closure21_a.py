#!/usr/bin/env python3
"""Closure batch 21 track A check: stage 9 formatter.

Exact comment placement inside patterns, after the last
sub-expression, inside types, and after a lambda's closing
pipe; long-expression wrapping beyond bracket wrapping
(brace lists, generic angle lists, dot chains, lambda
parameter lists, trailing line comments); block comments
never corrupted by wrapping.

Every crafted case asserts the exact formatted placement,
idempotence, and comment-multiset preservation; runnable
cases also assert the formatted program runs identically.
A corpus sweep over examples/, std/ and selfhost/ asserts
idempotence + comment preservation for every file that
formats. An outside trial runs fmt -w / --check / run.
"""
import atexit
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _check_tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.join(ROOT, "target", "debug", "yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label}\n{detail}")
    print(f"  ok {CHECKS}: {label}")


def run(cmd, expect=0):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if expect is not None and r.returncode != expect:
        raise AssertionError(
            f"{cmd} -> rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def comments_of(src):
    """Comment texts in source order, skipping strings,
    char literals and interpolation text (holes are code).
    Independent-enough scanner for multiset comparison."""
    out = []
    i = 0
    n = len(src)

    def scan_string(i, interp):
        i += 1  # opening quote
        while i < n:
            c = src[i]
            if c == "\\":
                i += 2
                continue
            if c == '"':
                return i + 1
            if interp and c == "{":
                if src[i + 1:i + 2] == "{":
                    i += 2
                    continue
                i = scan_code(i + 1, in_hole=True)
                continue
            if interp and c == "}" and src[i + 1:i + 2] == "}":
                i += 2
                continue
            if c == "\n":
                return i
            i += 1
        return i

    def scan_code(i, in_hole=False):
        depth = 0
        while i < n:
            c = src[i]
            if in_hole and c == "}" and depth == 0:
                return i + 1
            if c == '"' or (c == "f" and src[i + 1:i + 2] == '"'):
                i = scan_string(i + (1 if c == "f" else 0), c == "f")
                continue
            if c == "'" and (src[i + 2:i + 3] == "'"
                             or (src[i + 1:i + 2] == "\\"
                                 and src[i + 3:i + 4] == "'")):
                i += 4 if src[i + 1:i + 2] == "\\" else 3
                continue
            if src.startswith("//", i):
                j = src.find("\n", i)
                if j == -1:
                    j = n
                out.append(src[i:j].rstrip())
                i = j
                continue
            if src.startswith("/*", i):
                j = src.find("*/", i + 2)
                j = n if j == -1 else j + 2
                out.append(src[i:j].rstrip())
                i = j
                continue
            if in_hole:
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
            i += 1
        return i

    scan_code(0)
    # Interior block-comment indentation is reindented by
    # the formatter (pre-existing canonicalization); the
    # multiset compares comment text line by line stripped.
    return ["\n".join(line.strip() for line in c.splitlines())
            for c in out]


class Fmt:
    def __init__(self, td):
        self.td = td
        self.n = 0

    def fmt(self, src):
        self.n += 1
        path = os.path.join(self.td, f"case{self.n}.yev")
        with open(path, "w") as f:
            f.write(src)
        return run([YEVC, "fmt", path]).stdout

    def case(self, label, src, *needles, runnable=False):
        once = self.fmt(src)
        for needle in needles:
            check(needle in once, f"{label}: exact `{needle}`", once)
        twice = self.fmt(once)
        check(twice == once, f"{label}: idempotent",
              f"once:\n{once}\ntwice:\n{twice}")
        check(Counter(comments_of(src)) == Counter(comments_of(once)),
              f"{label}: comment multiset preserved",
              f"{comments_of(src)} vs {comments_of(once)}\n{once}")
        if runnable:
            self.n += 1
            a = os.path.join(self.td, f"run{self.n}a.yev")
            b = os.path.join(self.td, f"run{self.n}b.yev")
            with open(a, "w") as f:
                f.write(src)
            with open(b, "w") as f:
                f.write(once)
            out_a = run([YEVC, "run", a]).stdout
            out_b = run([YEVC, "run", b]).stdout
            check(out_a == out_b, f"{label}: runs identically",
                  f"{out_a!r} vs {out_b!r}")
        return once


def main():
    if not os.path.exists(YEVC):
        print("yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-closure21a-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, td, ignore_errors=True)
    fmt = Fmt(td)
    collections = os.path.join(ROOT, "std", "collections.yev")

    # ---- comment inside a pattern: exact placement ----
    fmt.case(
        "pattern variant/struct/tuple/or/range/at",
        "struct Point { x: Int, y: Int }\n"
        "enum Shape { Circle(Int), Rect(Int, Int), Unit }\n"
        "fn classify(s: Shape) -> Int {\n"
        "    match s {\n"
        "        Circle(/* r-in */ r) => { return r; },\n"
        "        Rect(w /* w-after */, h) => { return w + h; },\n"
        "        Unit => { return 0; }\n"
        "    };\n"
        "    return 0;\n"
        "}\n"
        "fn main() -> Int {\n"
        "    let p = Point { x: 1, y: 2 };\n"
        "    match p {\n"
        "        Point { x: /* px-in */ px, y: py } => { println(px + py); }\n"
        "    };\n"
        "    let (a /* a-after */, b) = (10, 20);\n"
        "    println(a + b);\n"
        "    match 5 {\n"
        "        1 /* one */ | 2 | 3 => { println(1); },\n"
        "        4 /* lo */ ..= 9 => { println(2); },\n"
        "        m /* at */ @ 10..=20 => { println(m); },\n"
        "        _ => { println(9); }\n"
        "    };\n"
        "    println(classify(Shape::Rect(3, 4)));\n"
        "    return 0;\n"
        "}\n",
        "Circle(/* r-in */ r) =>",
        "Rect(w /* w-after */, h) =>",
        "Point { x: /* px-in */ px, y: py } =>",
        "let (a /* a-after */, b) = (10, 20);",
        "1 /* one */ | 2 | 3 =>",
        "4 /* lo */ ..=9 =>",
        "m /* at */ @ 10..=20 =>",
        runnable=True)

    fmt.case(
        "pattern let/if-let/while-let/guard",
        f'import "{collections}";\n'
        "fn main() -> Int {\n"
        "    var m: Map<String, Int> = gmap_new();\n"
        "    gmap_put(&mut m, \"k\", 7);\n"
        "    if let Some(/* iflet */ v) = gmap_get(&m, &\"k\") { println(v); }\n"
        "    let Some(w /* w-after */) = gmap_get(&m, &\"k\") else { return 1; };\n"
        "    println(w);\n"
        "    match gmap_get(&m, &\"k\") {\n"
        "        Some(v) if v > 0 /* guard-tail */ => { println(v); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    return 0;\n"
        "}\n",
        "if let Some(/* iflet */ v) =",
        "let Some(w /* w-after */) =",
        "if v > 0 /* guard-tail */ =>",
        runnable=True)

    fmt.case(
        "pattern line comment and shorthand fallback",
        "struct Point { x: Int, y: Int }\n"
        "fn main() -> Int {\n"
        "    let p = Point { x: 1, y: 2 };\n"
        "    match p {\n"
        "        Point { x: x /* shorthand */, y } => { println(x + y); }\n"
        "    };\n"
        "    match 3 {\n"
        "        1 | // two-next\n"
        "        2 => { println(2); },\n"
        "        _ => { println(3); }\n"
        "    };\n"
        "    return 0;\n"
        "}\n",
        # Shorthand canonicalization: comment kept with the
        # pattern as a whole, never lost or moved to the body.
        "/* shorthand */",
        "// two-next",
        runnable=True)

    # ---- comment inside a type: tails and interiors ----
    fmt.case(
        "type tails",
        f'import "{collections}";\n'
        "fn takes(f: fn(Int /* fnty */) -> Int) -> Int { return f(1); }\n"
        "fn main() -> Int {\n"
        "    let a: List<Int /* list-last */> = [1];\n"
        "    let b: Result<Int /* ok-last */, String /* err-last */> = Result::Ok(2);\n"
        "    let c: (Int, String /* tup-last */) = (3, \"x\");\n"
        "    let d: & /* ref-in */ Int = &a[0];\n"
        "    var e: Map<String, List<Int /* nested-last */>> = gmap_new();\n"
        "    let f: Array<Int /* arr-elem */, /* arr-len */ 3> = [1, 2, 3];\n"
        "    let g: Int /* after-type */ = 9;\n"
        "    println(a[0] + c.0 + f[0] + g);\n"
        "    println(takes(|v: Int| -> Int v + 1));\n"
        "    match b { Ok(v) => { println(v); }, Err(s) => { println(s); } };\n"
        "    return 0;\n"
        "}\n",
        "fn(Int /* fnty */) -> Int",
        "List<Int /* list-last */>",
        "Result<Int /* ok-last */, String /* err-last */>",
        "(Int, String /* tup-last */)",
        "& /* ref-in */ Int",
        "Map<String, List<Int /* nested-last */>>",
        "Array<Int /* arr-elem */, /* arr-len */ 3>",
        "let g: Int /* after-type */ = 9;",
        runnable=True)

    # ---- comment after a lambda closing pipe ----
    fmt.case(
        "lambda pipe",
        "fn apply(f: fn(Int) -> Int) -> Int { return f(1); }\n"
        "fn main() -> Int {\n"
        "    let a = |x: Int| -> Int /* pipe-expr */ x + 1;\n"
        "    let b = |x: Int| /* pipe-block */ -> Int { return x + 2; };\n"
        "    let c = |x: Int| /* pipe-ret */ -> Int { return x + 3; };\n"
        "    let d = |x: Int| -> Int /* ret-block */ { return x + 4; };\n"
        "    println(a(1) + b(1) + c(1) + d(1));\n"
        "    println(apply(|v: Int| -> Int /* arg-pipe */ v + 5));\n"
        "    return 0;\n"
        "}\n",
        "|x: Int| -> Int /* pipe-expr */ x + 1",
        "|x: Int| /* pipe-block */ -> Int {",
        "|x: Int| /* pipe-ret */ -> Int {",
        "|x: Int| -> Int /* ret-block */ {",
        "/* arg-pipe */ v + 5",
        runnable=True)

    fmt.case(
        "lambda pipe unannotated block (format only)",
        "fn main() -> Int {\n"
        "    let b = |x: Int| /* pipe-block */ { return x + 2; };\n"
        "    let g = || /* empty-pipe */ 42;\n"
        "    println(b(1) + g());\n"
        "    return 0;\n"
        "}\n",
        "|x: Int| /* pipe-block */ {",
        "|| /* empty-pipe */ 42")

    # ---- comment after the last sub-expression ----
    fmt.case(
        "last sub-expression",
        "fn id(v: Int) -> Int { return v; }\n"
        "fn main() -> Int {\n"
        "    let total = 1 + 2 /* bin-last */;\n"
        "    let neg = -total /* unary-last */;\n"
        "    let call = id(3) /* call-last */;\n"
        "    var counter = 0;\n"
        "    counter /* assign-target */ = call;\n"
        "    if total > 0 /* cond-last */ { println(total); } /* else-tail */ else { println(0); }\n"
        "    match total /* scrut-last */ {\n"
        "        3 => println(3) /* arm-tail */,\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    while counter < 0 /* while-last */ { println(9); }\n"
        "    println(neg + counter);\n"
        "    return 0 /* return-last */;\n"
        "}\n"
        "fn sig() -> Int /* sig-tail */ { return 1; }\n",
        "let total = 1 + 2 /* bin-last */;",
        "let neg = -total /* unary-last */;",
        "let call = id(3) /* call-last */;",
        "counter /* assign-target */ = call;",
        "if total > 0 /* cond-last */ {",
        "} /* else-tail */ else {",
        "match total /* scrut-last */ {",
        "println(3) /* arm-tail */,",
        "while counter < 0 /* while-last */ {",
        "return 0 /* return-last */;",
        "fn sig() -> Int /* sig-tail */ {",
        runnable=True)

    # ---- long-expression wrapping beyond brackets ----
    once = fmt.case(
        "wrap struct literal",
        "struct Config { alpha_value: Int, beta_value: Int, gamma_value: Int, delta_value: Int, epsilon_value: Int }\n"
        "fn main() -> Int {\n"
        "    let config = Config { alpha_value: 100000, beta_value: 200000, gamma_value: 300000, delta_value: 400000, epsilon_value: 500000 };\n"
        "    println(config.alpha_value + config.epsilon_value);\n"
        "    return 0;\n"
        "}\n",
        "let config = Config {\n        alpha_value: 100000,",
        "        epsilon_value: 500000\n    };",
        runnable=True)
    check(all(len(line) <= 100 for line in once.splitlines()),
          "wrap struct literal: within width", once)

    once = fmt.case(
        "wrap dot chain",
        "struct Builder { total: Int }\n"
        "impl Builder {\n"
        "    fn add(self: &Self, amount: Int) -> Builder { return Builder { total: self.total + amount }; }\n"
        "}\n"
        "fn main() -> Int {\n"
        "    let built = Builder { total: 0 }.add(1000).add(2000).add(3000).add(4000).add(5000).add(6000).add(7000).add(8000);\n"
        "    println(built.total);\n"
        "    return 0;\n"
        "}\n",
        "\n        .add(",
        runnable=True)
    check(all(len(line) <= 100 for line in once.splitlines()),
          "wrap dot chain: within width", once)

    once = fmt.case(
        "wrap lambda params and trailing comment",
        "fn main() -> Int {\n"
        "    let handler = |alpha_parameter: Int, beta_parameter: Int, gamma_parameter: Int, delta_parameter: Int| -> Int alpha_parameter + beta_parameter;\n"
        "    let total = alpha_value + beta_value + gamma_value + delta_value + epsilon_value + zeta_value + eta_value; // sum of all values\n"
        "    println(handler(1, 2, 3, 4) + total);\n"
        "    return 0;\n"
        "}\n",
        "let handler = |\n        alpha_parameter: Int,",
        "// sum of all values",
        runnable=False)
    check(all(len(line) <= 100 for line in once.splitlines()),
          "wrap lambda/trailing: within width", once)

    once = fmt.case(
        "wrap generic angle list",
        f'import "{collections}";\n'
        "fn lookup_registry_entries(registry_entries: Map<String, Map<String, List<Map<String, List<Map<String, Int>>>>>>) -> Int { return 0; }\n"
        "type RegistryEntries = Map<String, Map<String, List<Map<String, List<Map<String, List<Int>>>>>>>;\n"
        "fn main() -> Int { return lookup_registry_entries(gmap_new()); }\n",
        "Map<\n",
        runnable=True)
    check(all(len(line) <= 100 for line in once.splitlines()),
          "wrap angle list: within width", once)

    once = fmt.case(
        "block comment never wrapped",
        "fn main() -> Int {\n"
        "    /* A very long block comment mentioning compute(alpha_value, beta_value, gamma_value, delta_value) and more text here to pass the width limit */\n"
        "    /* first line of a long block comment with compute(alpha, beta, gamma, delta)\n"
        "       second line also mentioning compute(alpha_value, beta_value, gamma_value, delta_value) at length */\n"
        "    println(1);\n"
        "    return 0;\n"
        "}\n",
        "compute(alpha_value, beta_value, gamma_value, delta_value) and more text here to pass the width limit */",
        "second line also mentioning compute(alpha_value, beta_value, gamma_value, delta_value) at length */",
        runnable=True)

    # ---- corpus sweep: idempotence + comment multiset ----
    files = sorted(
        glob.glob(os.path.join(ROOT, "examples", "*.yev"))
        + glob.glob(os.path.join(ROOT, "std", "*.yev"))
        + glob.glob(os.path.join(ROOT, "selfhost", "*.yev")))
    formatted = 0
    refused = []
    for path in files:
        with open(path) as f:
            src = f.read()
        r = run([YEVC, "fmt", path], expect=None)
        if r.returncode != 0:
            refused.append(os.path.relpath(path, ROOT))
            continue
        once = r.stdout
        twice = fmt.fmt(once)
        if twice != once:
            check(False, f"corpus idempotent: {os.path.relpath(path, ROOT)}",
                  f"once:\n{once}\ntwice:\n{twice}")
        if Counter(comments_of(src)) != Counter(comments_of(once)):
            check(False,
                  f"corpus comments: {os.path.relpath(path, ROOT)}",
                  f"{comments_of(src)} vs {comments_of(once)}")
        formatted += 1
    check(formatted > 0, f"corpus sweep: {formatted} files idempotent "
          f"with comments preserved ({len(refused)} refused: {refused})")

    # ---- outside trial: fmt -w, --check, run ----
    messy = os.path.join(td, "messy.yev")
    src = (
        "struct Point{x:Int,y:Int}\n"
        "fn main()->Int{let p=Point{x:3,y:4};"
        "match p{Point{x:/*px*/px,y:py}=>{println(px+py);}};"
        "let f=|x:Int|->Int/*pipe*/x+1;println(f(41));"
        "let total=1+2/*sum*/;println(total);return 0;}\n")
    with open(messy, "w") as fh:
        fh.write(src)
    before = run([YEVC, "run", messy]).stdout
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        formatted_src = fh.read()
    check("Point { x: /*px*/ px, y: py }" in formatted_src,
          "outside trial: pattern comment exact", formatted_src)
    check("/*pipe*/ x + 1" in formatted_src,
          "outside trial: pipe comment exact", formatted_src)
    check("1 + 2 /*sum*/;" in formatted_src,
          "outside trial: last-sub-expression comment exact",
          formatted_src)
    run([YEVC, "fmt", "--check", messy])
    check(True, "outside trial: --check passes after -w")
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        check(fh.read() == formatted_src,
              "outside trial: second -w is a no-op")
    after = run([YEVC, "run", messy]).stdout
    check(before == after, "outside trial: runs identically",
          f"{before!r} vs {after!r}")

    # ---- the committed example ----
    example = os.path.join(ROOT, "examples", "closure21_a.yev")
    run([YEVC, "fmt", "--check", example])
    check(True, "example closure21_a.yev is formatted")
    out = run([YEVC, "run", example]).stdout
    check(out == "7\n35\n44\n30\n13\n600000\n36000\n10\n",
          "example closure21_a.yev runs with expected output", out)

    print(f"check_closure21_a: {CHECKS} checks PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
