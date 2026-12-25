#!/usr/bin/env python3
"""Auto-lang wave: pattern-matching depth in Stage 0.

New surface, all desugaring to (or extending) `match` so the
checker/YIR ownership rules apply unchanged:

- range patterns `1..=9`, `1..10`, `5..`, `..=0`, `..10`
  (Int only, empty ranges rejected, never exhaustive alone);
- `@` bindings `v @ 1..=9`, `s @ Some(v)`;
- struct patterns `Point { x, y: py, .. }` in `match`;
- `if let PAT = expr && cond && let PAT = expr { } else { }`
  (statement and value position, `else if let` chains);
- `while let PAT = expr { }` (labels included);
- `let PAT = expr else { diverge }` with bindings escaping
  into the rest of the block, and irrefutable pattern `let`
  for struct/tuple destructuring (`var` = mutable bindings).

Every valid program is compiled and RUN with the real
`yevc run`; every invalid program must be rejected by
`yevc check` with the named error code and message fragment.
Also: `yevc fmt` idempotence on the new patterns, a
`--opt` vs plain differential build, and AArch64/YIR
emission. Requires a built yevc: $YEVC, else
target/debug/yevc, else /tmp/yev-auto-lang/debug/yevc.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def find_yevc():
    candidates = [
        os.environ.get("YEVC", ""),
        os.path.join(ROOT, "target", "debug", "yevc"),
        "/tmp/yev-auto-lang/debug/yevc",
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    raise SystemExit("yevc not found; build first (cargo build) or set YEVC")


YEVC = find_yevc()
PASS = 0


def run_yev(td, name, src, expect_lines):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"{name}: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    got = r.stdout.splitlines()
    assert got == expect_lines, f"{name}: got {got}, expected {expect_lines}"
    PASS += 1
    print(f"[ok] run {name}")


def check_reject(td, name, src, code, fragment):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly accepted\n{out}"
    assert code in out, f"{name}: expected {code} in:\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] reject {name} ({code})")


VALID = [
    # ---- range patterns: every bound shape, boundaries ----
    ("range_match", """
fn classify(n: Int) -> String {
    return match n {
        ..0 => "neg",
        0 => "zero",
        1..=9 => "digit",
        10..100 => "tens",
        100.. => "big",
    };
}
fn main() -> Int {
    for n in [0 - 1, 0, 1, 9, 10, 99, 100, 5000] {
        println(classify(n));
    }
    println(match 0 - 5 { ..=-5 => "le", _ => "gt" });
    println(match 0 - 4 { ..=-5 => "le", _ => "gt" });
    return 0;
}
""", ["neg", "zero", "digit", "digit", "tens", "tens", "big", "big", "le", "gt"]),

    ("range_i64_bounds", """
fn main() -> Int {
    let big: Int = 9223372036854775807;
    println(match big { 0..=9223372036854775807 => "max-in", _ => "out" });
    println(match 0 - 9223372036854775807 { ..=-9223372036854775807 => "min-in", _ => "out" });
    println(match big { 9223372036854775807.. => "top", _ => "out" });
    return 0;
}
""", ["max-in", "min-in", "top"]),

    # ---- @ bindings and or-patterns ----
    ("at_and_or_patterns", """
fn main() -> Int {
    for n in [2, 8, 5] {
        println(match n {
            v @ 1..=3 | v @ 7..=9 => f"edge{v}",
            _ => "mid",
        });
    }
    let whole: Option<Int> = Option::Some(8);
    match whole {
        s @ Some(v) => println(v),
        None => println(0),
    };
    let pair: (Int, Int) = (3, 4);
    println(match pair {
        t @ (1..=9, y) => y,
        _ => 0,
    });
    return 0;
}
""", ["edge2", "edge8", "mid", "8", "4"]),

    # ---- struct patterns in match ----
    ("struct_pattern_match", """
struct Point { x: Int, y: Int }
fn where(p: Point) -> String {
    return match p {
        Point { x: 0, y: 0 } => "origin",
        Point { x: 0, y: _ } | Point { x: _, y: 0 } => "axis",
        Point { x, y } if x == y => "diag",
        Point { x, y } => f"({x},{y})",
    };
}
fn main() -> Int {
    println(where(Point { x: 0, y: 0 }));
    println(where(Point { x: 0, y: 5 }));
    println(where(Point { x: 3, y: 0 }));
    println(where(Point { x: 2, y: 2 }));
    println(where(Point { x: 3, y: 4 }));
    return 0;
}
""", ["origin", "axis", "axis", "diag", "(3,4)"]),

    # ---- struct destructuring in let ----
    ("struct_destructure_let", """
struct User { name: String, city: String, age: Int }
struct Inner { v: Int }
struct Outer { inner: Inner, n: Int }
struct Box<T> { value: T }
fn main() -> Int {
    let u: User = User { name: "ib", city: "cairo", age: 30 };
    let User { name, city, age } = u;
    println(name);
    println(city);
    println(age);
    let u2: User = User { name: "x", city: "y", age: 1 };
    let User { age: years, .. } = u2;
    println(years);
    let o: Outer = Outer { inner: Inner { v: 5 }, n: 6 };
    let Outer { inner: Inner { v }, n } = o;
    println(v + n);
    let b: Box<Int> = Box { value: 21 };
    let Box { value } = b;
    println(value * 2);
    let pair: (Int, Inner, (Int, Int)) = (1, Inner { v: 2 }, (3, 4));
    let (a, Inner { v: iv }, (c, d)) = pair;
    println(a + iv + c + d);
    return 0;
}
""", ["ib", "cairo", "30", "1", "11", "42", "10"]),

    # ---- if let ----
    ("if_let_basic", """
fn show(o: Option<Int>) -> Unit {
    if let Some(v) = o {
        println(v);
    } else {
        println("none");
    }
}
fn main() -> Int {
    show(Option::Some(7));
    show(Option::None);
    let r: Result<Int, Int> = Result::Err(9);
    if let Ok(n) = r {
        println(n);
    } else if let Err(e) = r {
        println(e);
    }
    return 0;
}
""", ["7", "none", "9"]),

    ("if_let_chain", """
fn first(xs: List<Int>) -> Option<Int> { return xs.get(0); }
fn main() -> Int {
    let xs: List<Int> = [9];
    if let Some(v) = xs |> first && v > 5 && let Some(w) = Option::Some(v + 1) {
        println(w);
    } else {
        println("chain-fail");
    }
    if let Some(v) = Option::Some(2) && v > 5 {
        println("big");
    } else {
        println("small");
    }
    if let 1..=9 = 5 {
        println("digit");
    }
    return 0;
}
""", ["10", "small", "digit"]),

    ("if_let_expr", """
fn main() -> Int {
    let o: Option<Int> = Option::Some(7);
    let label: Int = if let Some(v) = o { v * 2 } else { 0 };
    println(label);
    let none: Option<Int> = Option::None;
    let fallback: Int = if let Some(v) = none {
        v
    } else if let Some(v) = Option::Some(4) {
        v + 100
    } else {
        0
    };
    println(fallback);
    return 0;
}
""", ["14", "104"]),

    ("if_let_enum_and_struct", """
enum Shape { Circle(Int), Rect(Int, Int), Dot }
struct Point { x: Int, y: Int }
fn main() -> Int {
    if let Rect(w, h) = Shape::Rect(2, 9) && w < h {
        println(w * h);
    }
    let p: Point = Point { x: 0, y: 5 };
    if let Point { x: 0, y } = p {
        println(y);
    } else {
        println("not-axis");
    }
    return 0;
}
""", ["18", "5"]),

    # ---- while let ----
    ("while_let_channel", """
fn main() -> Int {
    let ch: Channel<Int> = channel(4);
    ch.send(10);
    ch.send(20);
    ch.close();
    while let Some(v) = ch.recv() {
        println(v);
    }
    println("closed");
    var xs: List<Int> = [1, 2, 3];
    while let Some(v) = xs.pop() {
        println(v);
    }
    return 0;
}
""", ["10", "20", "closed", "3", "2", "1"]),

    ("while_let_label_break_continue", """
fn main() -> Int {
    var i = 0;
    var total = 0;
    scan: while let Some(v) = Option::Some(i) && v < 6 {
        i += 1;
        if v == 2 { continue scan; }
        if v == 5 { break scan; }
        total += v;
    }
    println(total);
    println(i);
    return 0;
}
""", ["8", "6"]),

    # ---- let-else ----
    ("let_else_result", """
fn parse(s: String) -> Result<Int, String> {
    if s == "7" { return Result::Ok(7); }
    return Result::Err("bad input");
}
fn run(s: String) -> Int {
    let Ok(n) = parse(s) else { return 0 - 1; };
    return n * 6;
}
fn main() -> Int {
    println(run("7"));
    println(run("x"));
    let Some(a) = Option::Some(3) else { return 1; };
    let Some(b) = Option::Some(a + 4) else { return 2; };
    println(a + b);
    return 0;
}
""", ["42", "-1", "10"]),

    ("let_else_in_loop", """
fn main() -> Int {
    var total = 0;
    var k = 0;
    scan: while k < 5 {
        k += 1;
        let Some(v) = Option::Some(k) else { break scan; };
        if v == 3 { continue scan; }
        total += v;
    }
    println(total);
    let pair: (Int, Option<Int>) = (5, Option::Some(6));
    let (1..=9, Some(second)) = pair else { return 2; };
    println(second);
    return 0;
}
""", ["12", "6"]),

    ("var_pattern_bindings", """
struct Point { x: Int, y: Int }
fn main() -> Int {
    var Some(counter) = Option::Some(10) else { return 1; };
    counter += 5;
    println(counter);
    var Point { x: mx, .. } = Point { x: 1, y: 2 };
    mx += 41;
    println(mx);
    return 0;
}
""", ["15", "42"]),

    ("let_else_defer_and_closure", """
fn main() -> Int {
    defer { println("deferred"); }
    let Some(d) = Option::Some(3) else { return 9; };
    let f = |x: Int| -> Int { x + d };
    println(f(1));
    println(d);
    return 0;
}
""", ["4", "3", "deferred"]),

    ("let_underscore_discard", """
fn side() -> Int { println("called"); return 5; }
fn main() -> Int {
    let _ = side();
    println("done");
    return 0;
}
""", ["called", "done"]),

    # ---- borrowed scrutinees (Copy payloads) ----
    ("borrowed_patterns", """
struct Point { x: Int, y: Int }
fn main() -> Int {
    let p: Point = Point { x: 1, y: 2 };
    println(match &p { Point { x, y } => x + y });
    println(p.x);
    let n: Int = 50;
    println(match &n { 0..=9 => "small", _ => "large" });
    let o: Option<Int> = Option::Some(6);
    if let Some(v) = &o {
        println(v);
    }
    println(match o { Some(v) => v, None => 0 });
    return 0;
}
""", ["3", "1", "large", "6", "6"]),

    # ---- macros: hygiene over the new forms ----
    ("macro_hygiene", """
macro unwrap_or(o) => { let Some(v) = o else { panic(&"none") }; v };
macro classify(n) => match n { 1..=9 => "digit", _ => "other" };
fn main() -> Int {
    let v = 100;
    println(unwrap_or!(Option::Some(5)));
    println(v);
    println(classify!(3));
    println(classify!(30));
    return 0;
}
""", ["5", "100", "digit", "other"]),

    # ---- generator body with while let + yield ----
    ("generator_while_let", """
generator fn evens(n: Int) -> Int {
    var i = 0;
    while let Some(v) = Option::Some(i) && v < n {
        if v % 2 == 0 { yield v; }
        i += 1;
    }
}
fn main() -> Int {
    let xs: List<Int> = evens(7);
    for x in xs { println(x); }
    return 0;
}
""", ["0", "2", "4", "6"]),

    # ---- block-expression tail after let-else ----
    ("let_else_block_tail", """
fn main() -> Int {
    let total: Int = {
        let Some(v) = Option::Some(20) else { panic(&"none") };
        v + 22
    };
    println(total);
    return 0;
}
""", ["42"]),
]

REJECT = [
    ("range_not_exhaustive",
     'fn main() -> Int { let x: Int = match 5 { 1..=9 => 1 }; return x; }',
     "E103", "non-exhaustive match on Int"),
    ("range_coverage_gap",
     'fn main() -> Int { return match 5 { ..0 => 1, 1.. => 2 }; }',
     "E103", "non-exhaustive match on Int"),
    ("range_guarded_not_exhaustive",
     'fn main() -> Int { return match 5 { ..0 => 1, v @ 0.. if v > 0 => 2 }; }',
     "E103", "non-exhaustive match on Int"),
    ("range_on_string",
     'fn main() -> Int { return match "s" { 1..=9 => 1, _ => 0 }; }',
     "E102", "range pattern can only match an integer type or Char, found String"),
    ("range_on_float",
     'fn main() -> Int { return match 1.5 { 1..=9 => 1, _ => 0 }; }',
     "E102", "range pattern can only match an integer type or Char, found Float"),
    ("range_empty_exclusive",
     'fn main() -> Int { return match 5 { 9..1 => 1, _ => 0 }; }',
     "E102", "range pattern `9..1` is empty"),
    ("range_empty_same",
     'fn main() -> Int { return match 5 { 5..5 => 1, _ => 0 }; }',
     "E102", "range pattern `5..5` is empty"),
    ("range_bare_dotdot",
     'fn main() -> Int { return match 5 { .. => 1, _ => 0 }; }',
     "E002", "range pattern needs at least one bound"),
    ("at_duplicate",
     'fn main() -> Int { return match Option::Some(1) { v @ Some(v) => v, None => 0 }; }',
     "E101", "duplicate binding `v` in pattern"),
    ("or_binding_mismatch",
     'fn main() -> Int { return match 5 { v @ 1..=3 | 7..=9 => v, _ => 0 }; }',
     "E102", "or-pattern alternatives must bind the same names"),
    ("struct_missing_field",
     'struct P { x: Int, y: Int } fn main() -> Int { let p: P = P { x: 1, y: 2 }; let P { x } = p; return x; }',
     "E102", "struct pattern `P` is missing field(s) `y`"),
    ("struct_unknown_field",
     'struct P { x: Int } fn main() -> Int { let p: P = P { x: 1 }; let P { z, .. } = p; return 0; }',
     "E101", "`P` has no field `z`"),
    ("struct_wrong_name",
     'struct P { x: Int } struct Q { x: Int } fn main() -> Int { let q: Q = Q { x: 1 }; let P { x } = q; return x; }',
     "E102", "struct pattern `P` cannot match Q"),
    ("struct_on_int",
     'struct P { x: Int } fn main() -> Int { return match 5 { P { x } => x, _ => 0 }; }',
     "E102", "struct pattern `P` cannot match Int"),
    ("struct_duplicate_field",
     'struct P { x: Int } fn main() -> Int { let p: P = P { x: 1 }; return match p { P { x, x: y } => x + y }; }',
     "E002", "duplicate field `x` in struct pattern"),
    ("struct_rest_not_last",
     'struct P { x: Int, y: Int } fn main() -> Int { let p: P = P { x: 1, y: 2 }; return match p { P { .., x } => x }; }',
     "E002", "`..` in a struct pattern must come last"),
    ("duplicate_binding",
     'struct P { x: Int, y: Int } fn main() -> Int { let P { x: a, y: a } = P { x: 1, y: 2 }; return a; }',
     "E101", "duplicate name `a` in this scope"),
    ("let_refutable_no_else",
     'fn main() -> Int { let Some(v) = Option::Some(1); return v; }',
     "E002", "this pattern can fail to match"),
    ("let_else_falls_through",
     'fn main() -> Int { let Some(v) = Option::Some(1) else { println("x"); }; return v; }',
     "E002", "`let ... else` block must exit the scope"),
    ("let_else_irrefutable",
     'struct P { x: Int } fn main() -> Int { let P { x } = P { x: 1 } else { return 0; }; return x; }',
     "E002", "this pattern always matches"),
    ("let_else_binding_in_else",
     'fn main() -> Int { let Some(v) = Option::Some(1) else { return v; }; return v; }',
     "E101", "unknown name `v`"),
    ("if_let_plain_binding",
     'fn main() -> Int { if let v = 5 { println(v); } return 0; }',
     "E002", "`if let` needs a pattern that can fail to match"),
    ("while_let_plain_binding",
     'fn main() -> Int { while let v = 5 { println(v); } return 0; }',
     "E002", "`while let` needs a pattern that can fail to match"),
    ("if_let_binding_in_else",
     'fn main() -> Int { if let Some(v) = Option::Some(1) { println(v); } else { println(v); } return 0; }',
     "E101", "unknown name `v`"),
    ("if_let_assign_immutable",
     'fn main() -> Int { if let Some(v) = Option::Some(1) { v = 2; println(v); } return 0; }',
     "E104", "cannot assign to immutable `v`"),
    ("while_let_moved_scrutinee",
     'fn main() -> Int { let o: Option<String> = Option::Some("x"); while let Some(s) = o { println(s); } return 0; }',
     "E201", "use of moved value `o`"),
    ("borrowed_noncopy_move_out",
     'fn take(s: String) -> Int { return s.len(); } fn main() -> Int { let o: Option<String> = Option::Some("x"); if let Some(s) = &o { return take(s); } return 0; }',
     "E102", "type mismatch"),
]

FMT_SRC = """
struct Point { x: Int, y: Int }
fn main() -> Int {
    let n: Int = 5;
    println(match n { v @ 1..=9 => v, ..0 => 0, _ => 1 });
    let p: Point = Point { x: 0, y: 5 };
    println(match p { Point { x: 0, y } => y, Point { x, .. } => x });
    if let Some(v) = Option::Some(3) {
        println(v);
    }
    let Some(w) = Option::Some(4) else { return 1; };
    println(w);
    return 0;
}
"""


def extra_checks(td):
    global PASS
    # A long run of pattern lets is a diagnostic, not a stack overflow.
    deep = ["fn main() -> Int {"]
    for i in range(70):
        deep.append(f"    let Some(v{i}) = Option::Some({i}) else {{ return 1; }};")
    deep += ["    return v69;", "}"]
    check_reject(td, "let_pattern_depth", "\n".join(deep),
                 "E002", "too many nested pattern `let` bindings")
    path = os.path.join(td, "fmt_src.yev")
    with open(path, "w") as f:
        f.write(FMT_SRC)
    # fmt is idempotent and the formatted program still runs the same.
    r1 = subprocess.run([YEVC, "fmt", path], capture_output=True, text=True, timeout=60)
    assert r1.returncode == 0, f"fmt: {r1.stderr}"
    assert "v @ 1..=9" in r1.stdout, f"fmt lost range/@ pattern:\n{r1.stdout}"
    assert "Point { x: 0, y }" in r1.stdout, f"fmt lost struct pattern:\n{r1.stdout}"
    PASS += 1
    print("[ok] fmt keeps range/@/struct patterns")
    fmt_path = os.path.join(td, "fmt_out.yev")
    with open(fmt_path, "w") as f:
        f.write(r1.stdout)
    r2 = subprocess.run([YEVC, "fmt", fmt_path], capture_output=True, text=True, timeout=60)
    assert r2.returncode == 0 and r2.stdout == r1.stdout, "fmt not idempotent"
    r3 = subprocess.run([YEVC, "run", fmt_path], capture_output=True, text=True, timeout=60)
    assert r3.returncode == 0 and r3.stdout.splitlines() == ["5", "5", "3", "4"], \
        f"formatted run: {r3.stdout} {r3.stderr}"
    PASS += 1
    print("[ok] fmt idempotent + formatted program runs")

    # Differential: plain build vs --opt build vs `run`.
    src = dict((name, (s, lines)) for name, s, lines in VALID)["at_and_or_patterns"]
    opt_path = os.path.join(td, "opt_src.yev")
    with open(opt_path, "w") as f:
        f.write(src[0])
    outputs = []
    for label, extra in [("plain", []), ("opt", ["--opt"])]:
        exe = os.path.join(td, f"opt_{label}")
        rb = subprocess.run([YEVC, "build", opt_path, "-o", exe] + extra,
                            capture_output=True, text=True, timeout=60)
        assert rb.returncode == 0, f"build {label}: {rb.stderr}"
        rr = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        assert rr.returncode == 0, f"run {label}: {rr.stderr}"
        outputs.append(rr.stdout)
    assert outputs[0] == outputs[1] == "\n".join(src[1]) + "\n", \
        f"opt differential mismatch: {outputs}"
    PASS += 1
    print("[ok] --opt differential (plain == opt == expected)")

    # AArch64 + YIR emission accept the new patterns.
    for label, cmd in [("aarch64", "emit-asm-aarch64"), ("yir", "emit-yir")]:
        r = subprocess.run([YEVC, cmd, opt_path], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and len(r.stdout) > 100, f"{label}: {r.stderr}"
        PASS += 1
        print(f"[ok] emit {label}")


def main():
    with tempfile.TemporaryDirectory() as td:
        for name, src, lines in VALID:
            run_yev(td, name, src, lines)
        for name, src, code, fragment in REJECT:
            check_reject(td, name, src, code, fragment)
        extra_checks(td)
    print(f"auto_lang: {PASS} checks PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
