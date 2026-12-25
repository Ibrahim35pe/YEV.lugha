#!/usr/bin/env python3
"""Wave-2 self-hosting tests: range/@/struct patterns, if-let,
while-let, let-else and loop labels in the self-written lexer,
parser, checker and compiler under selfhost/.

Everything is differential against Stage 0 (target/debug/yevc):
valid programs must check/build/run identically, invalid ones
must be rejected by both. The final section verifies the fixed
point: the self compiler compiles its own source, and the
resulting compiler produces byte-identical assembly for it.

Run:  python3 tests/auto2_selfhost/test_auto2_selfhost.py
Env:  YEVC=/path/to/yevc  (default target/debug/yevc)
      SKIP_FIXED_POINT=1  (skip the ~15s fixed-point section)
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))

FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=120):
    r = subprocess.run([str(c) for c in cmd], capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("lexer", "parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build", ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def stage0_check(self, path):
        rc, out, err = run([YEVC, "check", path])
        return rc == 0, out + err

    def self_check(self, path):
        rc, out, err = run([self.tools["checker"], path])
        return rc == 0, out + err

    def differential_check(self, name, text, valid):
        path = self.src(text)
        s_ok, s_msg = self.stage0_check(path)
        c_ok, c_msg = self.self_check(path)
        check(f"checker {name}: stage0 {'accepts' if valid else 'rejects'}",
              s_ok == valid, s_msg.strip()[:200])
        check(f"checker {name}: self checker agrees", c_ok == valid,
              c_msg.strip()[:200])

    def parse(self, name, text, needles):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path])
        check(f"parser {name}: parses", rc == 0, err.strip()[:200])
        for needle in needles:
            check(f"parser {name}: AST has {needle}", needle in out)

    def parse_reject(self, name, text):
        path = self.src(text)
        s_ok, _ = self.stage0_check(path)
        rc, _, _ = run([self.tools["parser"], path])
        check(f"parser {name}: stage0 rejects", not s_ok)
        check(f"parser {name}: self parser rejects", rc != 0)

    def compile_run_both(self, name, text, expected_out, expected_rc=0):
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"compiler {name}: stage0 builds", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc0, out0, _ = run([exe0])
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"compiler {name}: self compiler builds", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["gcc", "-nostdlib", "-static", asm, "-o", exe1])
        check(f"compiler {name}: assembly links", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, _ = run([exe1])
        check(f"compiler {name}: stdout matches expected",
              out1 == expected_out, f"got {out1!r} want {expected_out!r}")
        check(f"compiler {name}: stdout matches stage0", out1 == out0,
              f"self {out1!r} stage0 {out0!r}")
        check(f"compiler {name}: exit code matches",
              rc1 == expected_rc == rc0, f"self {rc1} stage0 {rc0}")

    def compile_reject(self, name, text):
        path = self.src(text)
        s_ok, _ = self.stage0_check(path)
        rc, _, _ = run([self.tools["compiler"], path,
                         self.tmp / f"case{self.n}.s"])
        check(f"compiler {name}: stage0 rejects", not s_ok)
        check(f"compiler {name}: self compiler rejects", rc != 0)

    def compile_subset_reject(self, name, text):
        # Stage 0 accepts; the self compiler's subset rejects.
        path = self.src(text)
        s_ok, s_msg = self.stage0_check(path)
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"compiler {name}: stage0 accepts (subset limit)",
              s_ok, s_msg.strip()[:200])
        check(f"compiler {name}: self compiler subset-rejects",
              rc != 0, err.strip()[:200])


POINT = "struct Point { x: Int, y: Int }\n"


def lexer_tests(h):
    path = h.src("fn main() -> Int { let a: Int = match 5 "
                 "{ v @ 1..=9 => v, ..0 => 0, _ => 1 }; return a; }\n")
    rc, out, err = run([h.tools["lexer"], path])
    check("lexer: lexes range/@ program", rc == 0, err.strip()[:200])
    check("lexer: emits @ symbol", "symbol:@" in out)
    check("lexer: emits ..= symbol", "symbol:..=" in out)
    check("lexer: emits .. symbol", "symbol:.." in out)


def parser_tests(h):
    h.parse("range/@/struct/if-let/let-else", POINT + """
fn main() -> Int {
    let p: Point = Point { x: 0, y: 5 };
    let a: Int = match 5 { v @ 1..=9 => v, ..0 => 0, _ => 1 };
    println(match p { Point { x: 0, y } => y, Point { x, .. } => x });
    let o: Option<Int> = Option::Some(3);
    if let Some(v) = o { println(v); }
    let o2: Option<Int> = Option::Some(4);
    let Some(w) = o2 else { return 1; };
    println(a + w);
    return 0;
}
""", ["(at v (range 1 9 inclusive))", "(range _ 0 exclusive)",
      "(struct-pat Point", "(rest)", "(if-let", "(chain",
      "(let-pat-else"])
    h.parse("while-let chain + label", """
fn main() -> Int {
    scan: while let Some(v) = next() && v > 0 {
        if v == 2 { continue scan; }
        break scan;
    }
    return 0;
}
""", ["(label scan", "(while-let", "(chain", "(cond",
      "(continue scan)", "(break scan)"])
    h.parse("var struct destructure + @ let-else", POINT + """
fn main() -> Int {
    var Point { x, y: py } = make();
    let q @ Point { x: 0, .. } = make() else { return 1; };
    return x + py + q.x;
}
""", ["(var-pat", "(field y (binding py))",
      "(let-pat-else", "(at q (struct-pat Point"])
    h.parse("if-let expr else-if-let", """
fn main() -> Int {
    let a: Int = if let Some(v) = opt() { v }
                 else if let Some(w) = opt() { w } else { 0 };
    return a;
}
""", ["(if-let-expr", "(chain"])
    h.parse("open/exclusive ranges", """
fn main() -> Int {
    return match 5 { 5.. => 1, ..=0 => 2, 1..10 => 3, _ => 4 };
}
""", ["(range 5 _ exclusive)", "(range _ 0 inclusive)",
      "(range 1 10 exclusive)"])
    # Old AST forms stay stable.
    h.parse("old forms unchanged", """
fn main() -> Int {
    let xs: List<Int> = [1, 2];
    var total: Int = 0;
    for x in xs { total = total + x; }
    while total < 10 { total = total + 1; }
    return match total { 10 => total, _ => 0 };
}
""", ["(let xs", "(for-each x", "(while", "(match"])
    for name, text in [
        ("refutable let without else",
         "fn main() -> Int { let o: Option<Int> = Option::Some(1);"
         " let Some(v) = o; return v; }"),
        ("bare .. range",
         "fn main() -> Int { return match 5 { .. => 1, _ => 2 }; }"),
        ("if let plain binding",
         "fn main() -> Int { if let v = 1 { println(v); } return 0; }"),
        ("irrefutable let with else", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " let Point { x, .. } = p else { return 1; }; return x; }"),
        ("non-diverging else",
         "fn main() -> Int { let o: Option<Int> = Option::Some(1);"
         " let Some(v) = o else { println(0); }; return v; }"),
        ("while let plain binding",
         "fn main() -> Int { while let v = 1 { println(v); } return 0; }"),
        ("label on if",
         "fn main() -> Int { x: if true { println(1); } return 0; }"),
        ("range missing bound after ..=",
         "fn main() -> Int { return match 5 { 5..= => 1, _ => 2 }; }"),
        ("struct pattern rest not last", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " return match p { Point { .., x } => x }; }"),
    ]:
        h.parse_reject(name, text)


def checker_tests(h):
    valid = [
        ("range exhaustive", """
fn f(x: Int) -> Int { return match x { ..0 => 1, 0 => 2, 1..=9 => 3, 10.. => 4 }; }
fn main() -> Int { return f(5); }"""),
        ("@ struct binding", POINT + """
fn main() -> Int { let p: Point = Point { x: 0, y: 5 };
    return match p { q @ Point { x: 0, y } => q.y + y, Point { x, .. } => x }; }"""),
        ("if-let chain bindings flow", """
fn main() -> Int { let o: Option<Int> = Option::Some(3);
    let o2: Option<Int> = Option::Some(4);
    if let Some(v) = o && v > 1 && let Some(w) = o2 { println(v + w); }
    return 0; }"""),
        ("while-let label", """
fn main() -> Int { var xs: List<Int> = [3, 2, 1];
    scan: while let Some(v) = xs.pop() {
        if v == 2 { continue scan; } println(v); }
    return 0; }"""),
        ("let-else if/else diverge", """
fn f(o: Option<Int>, flag: Bool) -> Int {
    let Some(v) = o else { if flag { return 1; } else { return 2; } };
    return v; }
fn main() -> Int { let o: Option<Int> = Option::Some(2);
    return f(o, true); }"""),
        ("struct destructure + var mutate", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    var Point { x, y } = p; x = x + 10; return x + y; }"""),
        ("borrowed Copy binding", POINT + """
fn main() -> Int { let p: Point = Point { x: 4, y: 5 };
    return match &p { Point { x, .. } => x }; }"""),
        ("or-pattern same bindings", """
enum E { A(Int), B(Int) }
fn main() -> Int { let e: E = E::B(7);
    return match e { A(v) | B(v) => v }; }"""),
        ("generic struct pattern", """
struct Box<T> { value: T, tag: Int }
fn main() -> Int { let b: Box<Int> = Box { value: 9, tag: 1 };
    return match b { Box { value, .. } => value }; }"""),
        ("let-else break in loop", """
fn main() -> Int { var xs: List<Int> = [1];
    var total: Int = 0;
    while true { let Some(v) = xs.pop() else { break; };
        total = total + v; }
    return total; }"""),
        ("nested labels", """
fn main() -> Int { var n: Int = 0;
    outer: for i in 0..5 { for j in 0..5 {
        if j == 2 { continue outer; }
        if i == 3 { break outer; }
        n = n + 1; } }
    return n; }"""),
        ("tuple pattern let", POINT + """
fn main() -> Int { let pair: (Int, Point) =
        (3, Point { x: 4, y: 5 });
    let (a, Point { x, .. }) = pair; return a + x; }"""),
    ]
    invalid = [
        ("range gap not exhaustive", """
fn f(x: Int) -> Int { return match x { ..0 => 1, 1..=9 => 3, 10.. => 4 }; }
fn main() -> Int { return f(5); }"""),
        ("range on String", """
fn main() -> Int { return match "a" { 1..=9 => 1, _ => 2 }; }"""),
        ("empty range", """
fn main() -> Int { return match 5 { 9..1 => 1, _ => 2 }; }"""),
        ("@ duplicate binding", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { x: v @ 0, y: v } => v, _ => 0 }; }"""),
        ("duplicate binding in one pattern", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { x: v, y: v } => v }; }"""),
        ("or-pattern binding mismatch", """
enum E { A(Int), B(Int) }
fn main() -> Int { let e: E = E::B(7);
    return match e { A(v) | B(w) => v }; }"""),
        ("struct missing field", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { x } => x }; }"""),
        ("struct wrong scrutinee", POINT + """
fn main() -> Int { return match 5 { Point { x, .. } => x, _ => 0 }; }"""),
        ("struct unknown field", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { z, .. } => z, _ => 0 }; }"""),
        ("struct duplicate field", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { x, x, .. } => x }; }"""),
        ("let-else binding in else", """
fn main() -> Int { let o: Option<Int> = Option::Some(1);
    let Some(v) = o else { println(v); return 0; }; return v; }"""),
        ("let-else fallthrough", """
fn main() -> Int { let o: Option<Int> = Option::Some(1);
    let Some(v) = o else { println(0); }; return v; }"""),
        ("if-let binding in else", """
fn main() -> Int { let o: Option<Int> = Option::Some(1);
    if let Some(v) = o { println(v); } else { println(v); }
    return 0; }"""),
        ("mutate if-let binding", """
fn main() -> Int { let o: Option<Int> = Option::Some(1);
    if let Some(v) = o { v = v + 1; println(v); } return 0; }"""),
        ("while-let moves scrutinee", """
fn main() -> Int { let o: Option<String> = Option::Some("x");
    while let Some(s) = o { println(s); } return 0; }"""),
        ("borrowed non-Copy binding", """
struct Holder { name: String, n: Int }
fn main() -> Int { let h: Holder = Holder { name: "a", n: 1 };
    return match &h { Holder { name, .. } => name.len() }; }"""),
        ("unknown label", """
fn main() -> Int { while true { break nowhere; } return 0; }"""),
        ("duplicate label", """
fn main() -> Int { a: while true { a: while true { break a; } }
    return 0; }"""),
        ("if-let expr without else", """
fn main() -> Int { let o: Option<Int> = Option::Some(1);
    let x: Int = if let Some(v) = o { v }; return x; }"""),
        ("tuple pattern on Int", """
fn main() -> Int { return match 5 { (a, b) => a, _ => 0 }; }"""),
    ]
    for name, text in valid:
        h.differential_check(name, text, True)
    for name, text in invalid:
        h.differential_check(name, text, False)
    # Chain segment cap (32) and pattern-let cap (64).
    segs = " && ".join(f"let Some(a{i}) = o" for i in range(33))
    h.differential_check("chain over 32 segments", f"""
fn main() -> Int {{ let o: Option<Int> = Option::Some(1);
    if {segs} {{ println(a0); }} return 0; }}""", False)
    lets = "\n".join(
        f"    let Point {{ x: x{i}, .. }} = p;" for i in range(65))
    h.differential_check("over 64 pattern lets", POINT + f"""
fn main() -> Int {{ let p: Point = Point {{ x: 1, y: 2 }};
{lets}
    return x0; }}""", False)


def compiler_tests(h):
    h.compile_run_both("patterns basic", POINT + """
fn main() -> Int {
    let p: Point = Point { x: 0, y: 5 };
    let a: Int = match 5 { v @ 1..=9 => v, ..0 => 0, _ => 1 };
    println(match p { Point { x: 0, y } => y, Point { x, .. } => x });
    let o: Option<Int> = Option::Some(3);
    if let Some(v) = o { println(v); }
    let o2: Option<Int> = Option::Some(4);
    let Some(w) = o2 else { return 1; };
    println(a + w);
    return 0;
}
""", "5\n3\n9\n")
    h.compile_run_both("range boundaries", """
fn classify(x: Int) -> Int {
    return match x { ..0 => 1, 0 => 2, 1..=9 => 3, 10..20 => 4, 20.. => 5 };
}
fn main() -> Int {
    println(classify(0 - 5)); println(classify(0));
    println(classify(1)); println(classify(9));
    println(classify(10)); println(classify(19));
    println(classify(20)); println(classify(100));
    return 0;
}
""", "1\n2\n3\n3\n4\n4\n5\n5\n")
    h.compile_run_both("negative and large range bounds", """
fn main() -> Int {
    println(match 0 - 3 { ..-5 => 1, _ => 2 });
    println(match 0 - 3 { v @ -5..=-1 => v, _ => 0 });
    let big: Int = 9223372036854775800;
    println(match big { 9223372036854775800.. => 1, _ => 0 });
    println(match big { ..9223372036854775800 => 1, _ => 0 });
    return 0;
}
""", "2\n-3\n1\n0\n")
    h.compile_run_both("@ struct and guard", POINT + """
fn main() -> Int {
    let p: Point = Point { x: 0, y: 5 };
    println(match p { q @ Point { x: 0, y } => q.y + y,
                      Point { x, .. } => x });
    println(match 7 { v @ 1..=9 if v > 5 => v * 10, v => v });
    println(match 3 { v @ 1..=9 if v > 5 => v * 10, v => v });
    return 0;
}
""", "10\n70\n3\n")
    h.compile_run_both("nested struct pattern", """
struct Inner { v: Int }
struct Outer { inner: Inner, n: Int }
fn main() -> Int {
    let a: Outer = Outer { inner: Inner { v: 0 }, n: 7 };
    let b: Outer = Outer { inner: Inner { v: 9 }, n: 1 };
    println(match a { Outer { inner: Inner { v: 0 }, n } => n,
                      Outer { inner, .. } => inner.v });
    println(match b { Outer { inner: Inner { v: 0 }, n } => n,
                      Outer { inner, .. } => inner.v });
    return 0;
}
""", "7\n9\n")
    h.compile_run_both("struct or-pattern with ranges", POINT + """
fn f(p: Point) -> Int {
    return match p {
        Point { x: px @ 0..=5, y } | Point { x: px @ 10..=15, y }
            if px > 2 => px + y,
        Point { x, y } => x - y
    };
}
fn main() -> Int {
    println(f(Point { x: 4, y: 1 }));
    println(f(Point { x: 12, y: 1 }));
    println(f(Point { x: 1, y: 1 }));
    println(f(Point { x: 8, y: 1 }));
    return 0;
}
""", "5\n13\n0\n7\n")
    h.compile_run_both("enum or-pattern", """
enum E { A(Int), B(Int) }
fn main() -> Int {
    let a: E = E::A(3);
    let b: E = E::B(7);
    println(match a { A(v) | B(v) => v });
    println(match b { A(v) | B(v) => v });
    return 0;
}
""", "3\n7\n")
    h.compile_run_both("if-let chain", """
fn main() -> Int {
    let o: Option<Int> = Option::Some(3);
    let o2: Option<Int> = Option::Some(4);
    let none: Option<Int> = Option::None;
    if let Some(v) = o && v > 1 && let Some(w) = o2 {
        println(v + w);
    } else { println(0); }
    if let Some(v) = o && v > 10 { println(v); }
    else { println(1); }
    if let Some(v) = none && true { println(v); }
    else { println(2); }
    return 0;
}
""", "7\n1\n2\n")
    h.compile_run_both("if-let expression else-if-let", """
fn pick(o: Option<Int>, o2: Option<Int>) -> Int {
    return if let Some(v) = o { v }
           else if let Some(w) = o2 { w } else { 0 };
}
fn main() -> Int {
    let some: Option<Int> = Option::Some(5);
    let none: Option<Int> = Option::None;
    println(pick(some, none));
    println(pick(none, some));
    println(pick(none, none));
    return 0;
}
""", "5\n5\n0\n")
    h.compile_run_both("if-let range pattern and shadowing", """
fn main() -> Int {
    let v: Int = 100;
    if let v @ 1..=9 = 5 { println(v); } else { println(0); }
    if let v @ 1..=9 = 50 { println(v); } else { println(1); }
    println(v);
    return 0;
}
""", "5\n1\n100\n")
    h.compile_run_both("while-let pop with label", """
fn main() -> Int {
    var xs: List<Int> = [3, 2, 1];
    scan: while let Some(v) = xs.pop() {
        if v == 2 { continue scan; }
        println(v);
    }
    var ys: List<Int> = [9, 8, 7];
    while let Some(v) = ys.pop() {
        if v == 8 { break; }
        println(v);
    }
    return 0;
}
""", "1\n3\n7\n")
    h.compile_run_both("let-else both paths", """
fn get(o: Option<Int>) -> Int {
    let Some(v) = o else { return 99; };
    return v;
}
fn main() -> Int {
    let some: Option<Int> = Option::Some(6);
    let none: Option<Int> = Option::None;
    println(get(some));
    println(get(none));
    return 0;
}
""", "6\n99\n")
    h.compile_run_both("let-else diverging if/match else", """
fn get(o: Option<Int>, flag: Bool) -> Int {
    let Some(v) = o else {
        if flag { return 1; } else { return 0; }
    };
    return v;
}
fn get2(o: Option<Int>) -> Int {
    let Some(v) = o else {
        { return 2; }
    };
    return v;
}
fn main() -> Int {
    let some: Option<Int> = Option::Some(6);
    let none: Option<Int> = Option::None;
    println(get(some, true));
    println(get(none, true));
    println(get2(none));
    return 0;
}
""", "6\n1\n2\n")
    h.compile_run_both("pattern let struct/var/@", POINT + """
fn main() -> Int {
    let p: Point = Point { x: 1, y: 2 };
    var Point { x, y } = p;
    x = x + 10;
    println(x + y);
    let q @ Point { x: px, .. } = p;
    println(q.x + px);
    let Point { x: 1, y: py } = p else { return 7; };
    println(py);
    return 0;
}
""", "13\n2\n2\n")
    h.compile_run_both("labels nested loops", """
fn main() -> Int {
    outer: for i in 0..5 {
        for j in 0..5 {
            if j == 2 { continue outer; }
            if i == 3 { break outer; }
            println(i * 10 + j);
        }
    }
    var n: Int = 0;
    done: while true {
        loop {
            n = n + 1;
            if n >= 3 { break done; }
        }
    }
    println(n);
    return 0;
}
""", "0\n1\n10\n11\n20\n21\n3\n")
    h.compile_run_both("borrowed struct match", POINT + """
fn main() -> Int {
    let p: Point = Point { x: 4, y: 5 };
    println(match &p { Point { x, .. } => x });
    return 0;
}
""", "4\n")
    # Non-exhaustive match: Stage 0 rejects it; the self
    # compiler does not check exhaustiveness and panics at
    # runtime instead (documented limit).
    path = h.src("""
fn main() -> Int {
    println(match 5 { 1..=3 => 1, 10.. => 2 });
    return 0;
}
""")
    s_ok, _ = h.stage0_check(path)
    check("compiler match no arm: stage0 rejects non-exhaustive",
          not s_ok)
    asm = h.tmp / "no_arm.s"
    rc, _, err = run([h.tools["compiler"], path, asm])
    check("compiler match no arm: self compiler builds", rc == 0,
          err.strip()[:200])
    if rc == 0:
        exe = h.tmp / "no_arm"
        run(["gcc", "-nostdlib", "-static", asm, "-o", exe])
        rc, out, _ = run([exe])
        check("compiler match no arm: runtime panic 101",
              rc == 101 and out == "", f"rc {rc} out {out!r}")
    # 32-segment chain compiles and runs.
    segs = " && ".join(f"let Some(a{i}) = o" for i in range(32))
    h.compile_run_both("32-segment chain", f"""
fn main() -> Int {{ let o: Option<Int> = Option::Some(1);
    if {segs} {{ println(a31); }} else {{ println(0); }}
    return 0; }}""", "1\n")

    for name, text in [
        ("empty range",
         "fn main() -> Int { return match 5 { 9..1 => 1, _ => 2 }; }"),
        ("range on String",
         'fn main() -> Int { return match "a" { 1..=9 => 1, _ => 2 }; }'),
        ("struct missing field", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " return match p { Point { x } => x }; }"),
        ("struct unknown field", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " return match p { Point { z, .. } => z, _ => 0 }; }"),
        ("struct wrong scrutinee", POINT +
         "fn main() -> Int { return match 5"
         " { Point { x, .. } => x, _ => 0 }; }"),
        ("duplicate binding", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " return match p { Point { x: v, y: v } => v }; }"),
        ("or binding mismatch", """
enum E { A(Int), B(Int) }
fn main() -> Int { let e: E = E::B(7);
    return match e { A(v) | B(w) => v }; }"""),
        ("refutable let without else",
         "fn main() -> Int { let o: Option<Int> = Option::Some(1);"
         " let Some(v) = o; return v; }"),
        ("irrefutable let with else", POINT +
         "fn main() -> Int { let p: Point = Point { x: 1, y: 2 };"
         " let Point { x, .. } = p else { return 1; }; return x; }"),
        ("non-diverging else",
         "fn main() -> Int { let o: Option<Int> = Option::Some(1);"
         " let Some(v) = o else { println(0); }; return v; }"),
        ("if-let plain binding",
         "fn main() -> Int { if let v = 1 { println(v); } return 0; }"),
        ("unknown label",
         "fn main() -> Int { while true { break nowhere; } return 0; }"),
        ("duplicate label",
         "fn main() -> Int { a: while true { a: while true"
         " { break a; } } return 0; }"),
    ]:
        h.compile_reject(name, text)
    h.compile_subset_reject("or-pattern different paths", POINT + """
fn main() -> Int { let p: Point = Point { x: 1, y: 2 };
    return match p { Point { x: v, y: _ } | Point { x: _, y: v } => v }; }""")
    # Wave 9: tuples landed in the self compiler; this former subset
    # limit is now a valid differential case (exit code 3 + 4).
    h.compile_run_both("tuple pattern let", POINT + """
fn main() -> Int { let pair: (Int, Point) = (3, Point { x: 4, y: 5 });
    let (a, Point { x, .. }) = pair; return a + x; }""", "", 7)


def regression_tests(h):
    for tool in ("lexer", "parser", "checker", "compiler"):
        path = ROOT / f"selfhost/{tool}.yev"
        rc, _, err = run([h.tools["parser"], path])
        check(f"regression: self parser parses {tool}.yev", rc == 0,
              err.strip()[:200])
        rc, _, err = run([h.tools["checker"], path])
        check(f"regression: self checker accepts {tool}.yev", rc == 0,
              err.strip()[:200])
    for example in ("hello", "fibonacci"):
        text = (ROOT / f"examples/{example}.yev").read_text()
        path = h.src(text)
        exe0 = h.tmp / f"{example}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"regression: stage0 builds {example}", rc == 0,
              err.strip()[:200])
        rc0, out0, _ = run([exe0])
        asm = h.tmp / f"{example}.s"
        rc, _, err = run([h.tools["compiler"], path, asm])
        check(f"regression: self compiler builds {example}", rc == 0,
              err.strip()[:200])
        exe1 = h.tmp / f"{example}_self"
        run(["gcc", "-nostdlib", "-static", asm, "-o", exe1])
        rc1, out1, _ = run([exe1])
        check(f"regression: {example} output matches stage0",
              out1 == out0 and rc1 == rc0, f"self {out1!r} stage0 {out0!r}")


def fixed_point_tests(h):
    if os.environ.get("SKIP_FIXED_POINT"):
        print("skip - fixed point (SKIP_FIXED_POINT set)")
        return
    src = ROOT / "selfhost/compiler.yev"
    asm_a = h.tmp / "compiler_a.s"
    rc, _, err = run([h.tools["compiler"], src, asm_a], timeout=300)
    check("fixed point: self compiler compiles its own source",
          rc == 0, err.strip()[:200])
    if rc != 0:
        return
    compiler_b = h.tmp / "compiler_b"
    rc, _, err = run(["gcc", "-nostdlib", "-static", asm_a,
                      "-o", compiler_b])
    check("fixed point: assembly links", rc == 0, err.strip()[:200])
    if rc != 0:
        return
    asm_b = h.tmp / "compiler_b.s"
    rc, _, err = run([compiler_b, src, asm_b], timeout=300)
    check("fixed point: second-generation compiler compiles source",
          rc == 0, err.strip()[:200])
    if rc != 0:
        return
    a_bytes = asm_a.read_bytes()
    b_bytes = asm_b.read_bytes()
    check(f"fixed point: assembly byte-identical ({len(a_bytes)} bytes)",
          a_bytes == b_bytes)
    # The second-generation compiler also handles the new syntax.
    path = h.src(POINT + """
fn main() -> Int {
    let p: Point = Point { x: 0, y: 5 };
    let o: Option<Int> = Option::Some(3);
    if let Some(v) = o && v > 1 {
        println(match p { Point { x: 0, y } => y + v,
                          Point { x, .. } => x });
    }
    return 0;
}
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([compiler_b, path, asm])
    check("fixed point: gen-2 compiler compiles new patterns",
          rc == 0, err.strip()[:200])
    if rc == 0:
        exe = h.tmp / "gen2_probe"
        run(["gcc", "-nostdlib", "-static", asm, "-o", exe])
        rc, out, _ = run([exe])
        check("fixed point: gen-2 program output", out == "8\n" and rc == 0,
              f"got {out!r} rc {rc}")


def main():
    if not YEVC.exists():
        print(f"Stage 0 binary not found: {YEVC} "
              "(build it or set YEVC)")
        return 1
    with tempfile.TemporaryDirectory(prefix="auto2_selfhost_") as tmp:
        h = Harness(tmp)
        lexer_tests(h)
        parser_tests(h)
        checker_tests(h)
        compiler_tests(h)
        regression_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
