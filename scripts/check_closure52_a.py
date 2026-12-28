#!/usr/bin/env python3
"""Closure52-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(754d670) before fixing:

1. Mutating a const aggregate was accepted and silently
   lost: `const XS: List<Int> = [1,2,3]; XS.push(4);
   XS.len()` printed 3, `XS[0] = 99; XS[0]` printed 1,
   `Q.x = 2` on a const struct read back 1, and
   `f(&mut XS)` mutated a fresh copy. A const root is in
   no scope, so `check_mutable_base` and the `&mut` borrow
   check returned silently. Both now draw E104, exactly
   like a `let`.
2. Mutating a collection while iterating it compiled:
   `for x in xs { xs.push(x); }` looped forever (the
   lowering re-reads the live length) and `xs.remove(0)`
   in the body silently skipped elements. Iteration now
   borrows the collection for the body (E202 on mutate /
   move / assign / `&mut` borrow), like any other borrow.
3. A trailing `if .. { v } else { w }` was not the
   block's value while a trailing `match` was:
   `fn f() -> Int { if c { 1 } else { 2 } }` drew "may
   finish without returning", an if-expression branch
   ending in an if-else drew "expected Unit, found Int",
   and trailing `if let` / `else if` chains failed the
   same way; a plain if-expression also rejected
   `else if` outright and an `if let` expression
   allowed only one chain link. Value-producing trailing ifs now become the
   block tail (statement ifs and formatter preserve mode
   unchanged).
4. A borrow conflict inside a loop body was printed
   twice, identically: the two-pass loop check kept the
   second pass's E201/E202 without deduplicating against
   the first pass. Exact duplicates are now dropped at
   all three loop sites (while / for / for-each).

Audited, not changed: `remove` out of bounds returns
`None` (its Option return is the contract, unlike
trapping `insert`/index); closure captures are copies;
string iteration yields bytes and `slice` is byte-indexed
(std scans bytes through it, closure51-a); float display
is the short form (`0.1 + 0.2` prints `0.3`); numeric
literal underscores are lax (`1__2`, `1_`); no bare
block statement; self-host parity for the three checker
rules and the trailing-if tail is a declared remainder.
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
check("if_stmt_tail present", "fn if_stmt_tail" in parser)
check("trailing if becomes tail", "Self::if_stmt_tail(stmt)" in parser)
check("const mutation E104", "cannot {what} on const" in checker)
check("const &mut borrow E104", "cannot borrow const" in checker)
check("iter_borrows tracked", "iter_borrows" in checker)
check("loop diag dedup", "fn extend_loop_pass_errors" in checker)

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure52-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
const XS: List<Int> = [1, 2, 3];
struct P { xs: List<Int>, }
const Q: P = P { xs: [4, 5] };
fn pick(c: Bool) -> Int {
    if c { 1 } else { 2 }
}
fn grade(n: Int) -> Int {
    if n > 2 { 3 } else if n > 1 { 2 } else { 1 }
}
fn unwrap_or_zero(o: Option<Int>) -> Int {
    if let Some(v) = o { v } else { 0 }
}
fn main() -> Int {
    // 1. const reads still work; copy to var to mutate
    println(XS.len());
    println(XS[2]);
    println(Q.xs[1]);
    var ys = XS;
    ys.push(4);
    println(ys.len());
    println(XS.len());
    // 2. iterating borrows; other collections may mutate,
    //    the iterated one may be read and mutated after
    var acc: List<Int> = [];
    var total = 0;
    for x in ys {
        acc.push(x * 2);
        total += x + ys.len();
    }
    println(acc.len());
    println(acc[3]);
    println(total);
    ys.push(5);
    println(ys.len());
    var nested = 0;
    for a in XS {
        for b in XS {
            nested += a * b;
        }
    }
    println(nested);
    // index loops keep full control (live length)
    var zs = [1, 2, 3];
    var i = 0;
    while i < zs.len() {
        if zs[i] == 2 {
            zs.push(9);
        }
        i += 1;
    }
    println(zs.len());
    // 3. trailing if / else-if / if-let are block values
    println(pick(true));
    println(pick(false));
    println(grade(3));
    println(grade(2));
    println(grade(0));
    println(unwrap_or_zero(Option::Some(7)));
    println(unwrap_or_zero(Option::None));
    let v = if true { if false { 1 } else { 2 } } else { 3 };
    println(v);
    let w = if false { 1 } else if false { 2 } else if true { 3 } else { 4 };
    println(w);
    // statement ifs unchanged
    if true {
        println(10);
    } else {
        println(20);
    }
    if false {
        println(30);
    }
    return 0;
}
'''

EXPECTED = """3
3
5
4
3
4
8
26
5
36
4
1
2
3
2
1
7
0
2
3
10
"""

DIAGS = {
    # 1. const mutation, every form
    "const_push": (
        "const XS: List<Int> = [1,2,3]; fn main() -> Int {"
        " XS.push(4); println(XS.len()); return 0; }",
        "cannot push on const `XS`",
    ),
    "const_pop": (
        "const XS: List<Int> = [1,2,3]; fn main() -> Int {"
        " println(match XS.pop() { Some(v) => v, None => 0 });"
        " return 0; }",
        "cannot pop on const `XS`",
    ),
    "const_index_assign": (
        "const XS: List<Int> = [1,2,3]; fn main() -> Int {"
        " XS[0] = 99; println(XS[0]); return 0; }",
        "cannot assign to an element on const `XS`",
    ),
    "const_compound_index": (
        "const XS: List<Int> = [1,2,3]; fn main() -> Int {"
        " XS[0] += 10; println(XS[0]); return 0; }",
        "cannot assign to an element on const `XS`",
    ),
    "const_field_assign": (
        "struct P { x: Int, } const Q: P = P { x: 1 };"
        " fn main() -> Int { Q.x = 2; println(Q.x); return 0; }",
        "cannot assign to a field on const `Q`",
    ),
    "const_nested_push": (
        "struct P { xs: List<Int>, } const Q: P = P { xs: [1,2] };"
        " fn main() -> Int { Q.xs.push(3); println(Q.xs.len());"
        " return 0; }",
        "cannot push on const `Q`",
    ),
    "const_borrow_mut": (
        "const XS: List<Int> = [1,2,3];"
        " fn f(v: &mut List<Int>) -> Int { v.push(9); return v.len(); }"
        " fn main() -> Int { println(f(&mut XS)); return 0; }",
        "cannot borrow const `XS` as mutable",
    ),
    # 2. mutation while iterating
    "iter_push": (
        "fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { xs.push(x); } println(xs.len()); return 0; }",
        "cannot push on `xs` while it is borrowed by `for loop over xs`",
    ),
    "iter_remove": (
        "fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { println(x); xs.remove(0); } return 0; }",
        "cannot remove from on `xs` while it is borrowed",
    ),
    "iter_assign": (
        "fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { xs = [9]; println(x); } return 0; }",
        "cannot assign to `xs` while it is borrowed",
    ),
    "iter_move": (
        "fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { var ys = xs; println(ys.len()); } return 0; }",
        "cannot move `xs` while it is borrowed",
    ),
    "iter_borrow_mut": (
        "fn f(v: &mut List<Int>) -> Int { v.push(9); return v.len(); }"
        " fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { println(f(&mut xs)); } return 0; }",
        "cannot borrow `xs` as mutable because it is already borrowed"
        " by `for loop over xs`",
    ),
    "iter_index_assign": (
        "fn main() -> Int { var xs = [1,2,3];"
        " for x in xs { xs[0] = 9; println(x); } return 0; }",
        "cannot assign to an element on `xs` while it is borrowed",
    ),
    "iter_field_push": (
        "struct P { xs: List<Int>, } fn main() -> Int {"
        " var p = P { xs: [1,2,3] };"
        " for x in p.xs { p.xs.push(x); } return 0; }",
        "cannot push on `p` while it is borrowed by `for loop over p`",
    ),
    "iter_string_assign": (
        'fn main() -> Int { var s = "abc";'
        ' for c in s { s += "x"; println(c); } return 0; }',
        "cannot assign to `s` while it is borrowed",
    ),
}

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

    # formatter round-trip: formatted probe still checks,
    # formatting is idempotent, and the formatted form
    # (statement-if source form) still runs identically
    f1 = subprocess.run([str(YEVC), "fmt", str(src)], capture_output=True,
                        text=True, errors="replace", timeout=60)
    check("fmt probe", f1.returncode == 0)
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
        # 4. the diagnostic is reported exactly once
        check(f"diag {name} once", out.count(needle) == 1)

    # 4. pre-existing duplicate: borrow conflict in a while body
    p = td / "dup_while.yev"
    p.write_text(
        "fn main() -> Int { var xs = [1,2]; let r = &xs; var i = 0;"
        " while i < 2 { xs.push(3); i += 1; } println(r.len());"
        " return 0; }\n"
    )
    r = subprocess.run([str(YEVC), "check", str(p)], capture_output=True,
                       text=True, errors="replace", timeout=60)
    out = r.stderr + r.stdout
    needle = "cannot push on `xs` while it is borrowed by `r`"
    check("diag dup_while once",
          r.returncode != 0 and out.count(needle) == 1)

print(f"{'FAIL' if fails else 'PASS'} closure52-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
