#!/usr/bin/env python3
"""Closure53-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(6293eb3) before fixing:

1. Mutating a temporary value was accepted and silently
   lost: `make().x = 9`, `make_list()[0] = 9`,
   `[1, 2].push(3)`, `P { x: 1 }.x = 9`,
   `make().xs.push(3)`, compound forms and tuple-element
   assignment all compiled and did nothing observable --
   the same lost-mutation shape closure52-a closed for
   consts and computed properties, one root further out.
   Assignment and the Unit-returning list mutators
   (push/insert/resize/clear) on a provably-temporary
   place now draw E104. Places rooted in a variable,
   places crossing a class reference (`holder.get().x = 9`
   mutates the shared object), `if`/`match` places that
   can yield a real place, `&mut self` methods and
   `pop`/`remove` on a temporary (observable through the
   return value) are unchanged.
2. Block comments did not nest: commenting out a region
   containing a block comment ended at the inner `*/`
   and then failed on the trailing `*/`. The lexer, the
   f-string hole scanner, every formatter comment scanner
   and the LSP comment scanners now count nesting, so a
   nested comment also survives `yevc fmt` (idempotent,
   runs identically) instead of being truncated into an
   unterminated comment.
3. `yevc lint` reported "ok: no warnings" for an
   unreachable match arm (after a catch-all, a duplicate
   literal/variant, or a literal inside an earlier range),
   a pure expression statement (`a == 2;`), and a
   discarded `Result` from a same-file function. All
   three now warn; guarded arms cover nothing, a call
   statement and a handled `Result` stay quiet.
4. The formatter dropped the parentheses around a
   block-like or lambda expression in postfix position:
   `(if c { a } else { b }).x = 9` formatted to code that
   no longer parsed and `(|v| v + 1)(41)` to `|v| v +
   1(41)`, calling the body instead. Postfix position now
   re-parenthesises if/match/block/lambda/await, and an
   assignment's effective start is its place's start, so
   formatting a multi-line place is idempotent.

Audited, not changed: unsuffixed literals are Int/Float
with no literal type inference (GRAMMAR.ebnf), so
`var x: Int8 = -1` needs `-1i8` exactly like `1`;
closure captures are copies; `pop`/`remove` out of
bounds return `None`; differential arithmetic/control
fuzzing (60 generated programs, plain vs `--opt`)
matched; self-host parity for the temporary-mutation
rule, nested comments and the new lints is a declared
remainder.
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
lexer = (ROOT / "src" / "lexer.rs").read_text()
fmt = (ROOT / "src" / "fmt.rs").read_text()
tools = (ROOT / "src" / "tools.rs").read_text()
check("temp_mutation_lost present", "fn temp_mutation_lost" in checker)
check("temporary E104", "on a temporary value; the change would be lost" in checker)
check("lexer nested comments", "block comments nest" in lexer)
check("fmt nested comments", "fn skip_block_comment" in fmt)
check("lint unreachable arm", "unreachable match arm" in tools)
check("lint pure statement", "expression statement has no effect" in tools)
check("lint discarded Result", "unused `Result` returned by" in tools)
del parser

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure53-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
/* outer /* inner */ still comment */
class C { x: Int, }
struct S { c: C, }
class Holder {
    c: C,
    fn get(self: &Self) -> C { return self.c; }
    fn wrap(self: &Self) -> S { return S { c: self.c }; }
}
struct P { x: Int, xs: List<Int>, }
struct Q { x: Int, }
impl P {
    fn bump(self: &mut Self) -> Int { self.x += 1; return self.x; }
}
fn make() -> P { return P { x: 1, xs: [1, 2] }; }
fn makelist() -> List<Int> { return [1, 2, 3]; }
fn main() -> Int {
    /* commenting out code with a comment inside:
       /* println(99); */
       println(98); */
    println(1);
    println(f"{1 /* } /* } */ } */ + 2}");
    // 1. observable places still mutate
    var h = Holder { c: C { x: 1 } };
    h.get().x = 9;
    println(h.c.x);
    h.wrap().c.x = 7;
    println(h.c.x);
    var a = Q { x: 1 };
    var b = Q { x: 2 };
    (if true { a } else { b }).x = 9;
    println(a.x);
    println(b.x);
    var xs = makelist();
    xs.push(4);
    xs[0] = 9;
    println(xs.len());
    println(xs[0]);
    var p = make();
    p.xs.push(3);
    println(p.xs.len());
    // &mut method / pop / remove on a temporary are
    // observable through the return value
    println(make().bump());
    println(match makelist().pop() { Some(v) => v, None => 0 });
    println(match makelist().remove(0) { Some(v) => v, None => 0 });
    // formatter keeps postfix parentheses (closure53-a)
    println((|v: Int| -> Int v + 1)(41));
    println((match 2 { _ => "hi" }).len());
    println((if true { [10, 20] } else { [30] })[1]);
    return 0;
}
'''

EXPECTED = """1
3
9
7
9
2
4
9
3
2
3
1
42
2
20
"""

DIAGS = {
    "temp_field_assign": (
        "struct P { x: Int, } fn make() -> P { return P { x: 1 }; }"
        " fn main() -> Int { make().x = 9; println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "temp_field_compound": (
        "struct P { x: Int, } fn make() -> P { return P { x: 1 }; }"
        " fn main() -> Int { make().x += 9; println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "temp_index_assign": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make()[0] = 9; println(1); return 0; }",
        "cannot assign to an element on a temporary value",
    ),
    "temp_index_compound": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make()[0] += 9; println(1); return 0; }",
        "cannot assign to an element on a temporary value",
    ),
    "temp_push_call": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make().push(3); println(1); return 0; }",
        "cannot push on a temporary value",
    ),
    "temp_push_literal": (
        "fn main() -> Int { [1,2].push(3); println(1); return 0; }",
        "cannot push on a temporary value",
    ),
    "temp_push_nested_field": (
        "struct P { xs: List<Int>, }"
        " fn make() -> P { return P { xs: [1] }; }"
        " fn main() -> Int { make().xs.push(3); println(1); return 0; }",
        "cannot push on a temporary value",
    ),
    "temp_struct_literal_field": (
        "struct P { x: Int, }"
        " fn main() -> Int { P { x: 1 }.x = 9; println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "temp_tuple_element": (
        "fn make() -> (Int, Int) { return (1, 2); }"
        " fn main() -> Int { make().0 = 9; println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "temp_clear": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make().clear(); println(1); return 0; }",
        "cannot clear on a temporary value",
    ),
    "temp_insert": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make().insert(0, 9); println(1); return 0; }",
        "cannot insert into on a temporary value",
    ),
    "temp_resize": (
        "fn make() -> List<Int> { return [1,2]; }"
        " fn main() -> Int { make().resize(5, 0); println(1); return 0; }",
        "cannot resize on a temporary value",
    ),
    "temp_closure_call": (
        "struct P { x: Int, }"
        " fn main() -> Int { let mk = || -> P P { x: 1 };"
        " mk().x = 9; println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "temp_match_place": (
        "struct P { x: Int, } fn make() -> P { return P { x: 1 }; }"
        " fn main() -> Int { (match 1 { _ => make() }).x = 9;"
        " println(1); return 0; }",
        "cannot assign to a field on a temporary value",
    ),
    "unterminated_nested_comment": (
        "fn main() -> Int { /* outer /* inner */ println(1);"
        " return 0; }",
        "unterminated block comment",
    ),
}

LINT_SRC = """
fn f() -> Result<Int, String> { return Result::Err("bad"); }
fn g() -> Int { return 1; }
fn main() -> Int {
    f();
    g();
    var a = 1;
    a == 2;
    a + 1;
    println(a);
    println(match a { _ => 10, 1 => 20 });
    println(match a { 1 => 10, 1 => 20, _ => 30 });
    println(match a { 0..=5 => 10, 3 => 20, _ => 30 });
    println(match a { 1 if a > 0 => 10, 1 => 20, _ => 30 });
    let r = f();
    println(match r { Ok(v) => v, Err(e) => 0 });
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

    # formatter round-trip: the nested comments survive,
    # formatting is idempotent, formatted form runs the same
    f1 = subprocess.run([str(YEVC), "fmt", str(src)], capture_output=True,
                        text=True, errors="replace", timeout=60)
    check("fmt probe", f1.returncode == 0)
    check("fmt keeps nested comment",
          "/* outer /* inner */ still comment */" in f1.stdout)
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

    # lint: exactly the five new warnings, nothing for the
    # call statement, the guarded arm or the handled Result
    p = td / "lint.yev"
    p.write_text(LINT_SRC)
    r = subprocess.run([str(YEVC), "lint", str(p)],
                       capture_output=True, text=True, errors="replace",
                       timeout=60)
    out = r.stderr + r.stdout
    check("lint warns", r.returncode != 0)
    check("lint discarded Result once",
          out.count("unused `Result` returned by `f`") == 1)
    check("lint pure statement twice",
          out.count("expression statement has no effect") == 2)
    check("lint unreachable arm thrice",
          out.count("unreachable match arm") == 3)

print(f"{'FAIL' if fails else 'PASS'} closure53-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
