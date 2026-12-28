#!/usr/bin/env python3
"""Closure51-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(7556928) before fixing:

1. A generic type written without a space before the
   initializer `=` did not parse: `let xs: List<Int>=[1];`
   was `expected '>', found '>='` and
   `List<List<Int>>=[[1]]` was `expected '>', found '>>='`
   (the lexer merges the closer with the `=`; `expect_gt`
   only split `>>`). Same for `Option<..>=`, `Result<..>=`,
   `Array<.., N>=`, `const XS: List<Int>=...` and triple
   nesting. Genuine `>=` comparisons and `>>=` compound
   assignment in expression position are unaffected.
2. Jointly-exhaustive product matches were rejected E103:
   `(true,_)`/`(false,_)` on `(Bool,Bool)`, all four
   Bool pairs, `P{x:true,..}`/`P{x:false,..}` on a struct,
   `(Some(_),true)`/`(Some(_),false)`/`(None,_)` on
   `(Option<Int>,Bool)`, integer-range x Bool, and the
   enum/Result/String/Char/nested-tuple forms. The
   lowering already matched them correctly once a `_`
   arm was added; only the checker's covered-set
   exhaustiveness could not see coverage across columns.
   A usefulness (Maranget) check over the unguarded arms
   now decides coverage; missing combinations and
   guarded arms still draw E103.
3. `--opt` erased the `MIN % -1` trap: constant folding
   computed the remainder in i128, where a narrower MIN
   gives 0 in range, so `Int::MIN % -1` (and Int8/Int16/
   Int32) printed 0 under `--opt` while plain aborted
   with `integer overflow` (and `checked_rem` returns
   None). Folding now refuses that case at every width.

Audited, not changed: nested variant payload patterns
(`Some(1)`, `Some(Some(n))`) are still a parse error
(pattern payloads are bindings only -- a declared
language gap, not a silent miscompile); String `slice`
is byte-indexed and can split a UTF-8 character (std
scans bytes through it); `&mut Int`/`&mut String`
parameters cannot be assigned through (borrowing a
scalar is a copy, guide ch. 5); ASCII-only
`upper`/`lower`.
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
opt = (ROOT / "src" / "opt.rs").read_text()
check("expect_gt splits Ge", "Tok::Ge => Some(Tok::Eq)" in parser)
check("expect_gt splits ShrEq", "Tok::ShrEq => Some(Tok::Ge)" in parser)
check("patterns_cover present", "fn patterns_cover" in checker)
check("cover_useful present", "fn cover_useful" in checker)
check("check_match uses patterns_cover", "self.patterns_cover(&st, &unguarded)" in checker)
check("opt rem MIN/-1 guard", "if x == min && y == -1" in opt)

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure51-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
struct P { x: Bool, y: Int, }
struct Inner { x: Bool, }
struct Outer { inner: Inner, y: Int, }
struct Box<T> { v: Bool, }
enum E { A, B, }
const XS: List<Int>=[40, 2];
type Nested=List<List<Int>>;
fn pair_code(a: Bool, b: Bool) -> Int {
    return match (a, b) {
        (true, true) => 3,
        (true, false) => 2,
        (false, true) => 1,
        (false, false) => 0
    };
}
fn main() -> Int {
    // 1. generic closers merged with the initializer `=`
    var xs: List<Int>=[1];
    println(xs[0]);
    var ys: List<List<Int>>=[[2]];
    println(ys[0][0]);
    var zs: List<List<List<Int>>>=[[[3]]];
    println(zs[0][0][0]);
    var ws: List<List<List<List<Int>>>>=[[[[4]]]];
    println(ws[0][0][0][0]);
    let o: Option<Int>=Option::Some(5);
    println(match o { Some(n) => n, None => 0 });
    let ob: Option<List<Int>>=Option::Some([6]);
    println(match ob { Some(v) => v[0], None => 0 });
    let r: Result<Int,String>=Result::Ok(7);
    println(match r { Ok(n) => n, Err(_) => 0 });
    let arr: Array<Int,3>=[1, 2, 8];
    println(arr[2]);
    println(XS[0] + XS[1]);
    let nested: Nested=[[9]];
    println(nested[0][0]);
    // genuine >= and >>= in expression position still work
    var n = 16;
    println(n >= 16);
    n >>= 2;
    println(n);
    println(16 >> 2);
    println(xs.len() >= 1);
    // 2. jointly-exhaustive product matches, every arm taken
    println(pair_code(true, true));
    println(pair_code(true, false));
    println(pair_code(false, true));
    println(pair_code(false, false));
    println(match (true, 5) { (true, _) => 1, (false, _) => 0 });
    let p = P { x: false, y: 1 };
    println(match p { P { x: true, .. } => 1, P { x: false, .. } => 0 });
    let bx: Box<Int> = Box { v: true };
    println(match bx { Box { v: true } => 1, Box { v: false } => 0 });
    println(match (Option::Some(1), false) {
        (Some(_), true) => 1, (Some(_), false) => 2, (None, _) => 3 });
    let none_opt: Option<Int> = Option::None;
    println(match (none_opt, true) {
        (Some(_), true) => 1, (Some(_), false) => 2, (None, _) => 3 });
    println(match (E::B, true) {
        (A, true) => 1, (A, false) => 2, (B, true) => 3, (B, false) => 4 });
    let res: Result<Int, String> = Result::Err("e");
    println(match (res, true) {
        (Ok(_), true) => 1, (Ok(_), false) => 2, (Err(_), _) => 3 });
    println(match (5, false) {
        (0..=9, true) => 1, (0..=9, false) => 2,
        (10.., _) => 3, (..0, _) => 4 });
    println(match (0 - 5, true) {
        (0..=9, true) => 1, (0..=9, false) => 2,
        (10.., _) => 3, (..0, _) => 4 });
    println(match ("a", false) {
        ("a", true) => 1, ("a", false) => 2, (_, _) => 3 });
    println(match ('q', true) {
        ('a'..='z', true) => 1, ('a'..='z', false) => 2, (_, _) => 3 });
    println(match ((false, false), false) {
        ((true, _), _) => 1, ((false, true), _) => 2,
        ((false, false), true) => 3, ((false, false), false) => 4 });
    println(match (2, false) {
        (1 | 2, true) => 1, (1 | 2, false) => 2, (_, _) => 3 });
    println(match (true, false) {
        (v @ true, _) => 1, (false, _) => 2 });
    let outer = Outer { inner: Inner { x: false }, y: 1 };
    println(match outer {
        Outer { inner: Inner { x: true }, .. } => 1,
        Outer { inner: Inner { x: false }, .. } => 0 });
    println(match (5i8, true) {
        (-128i8..=127i8, true) => 1, (-128i8..=127i8, false) => 2 });
    println(match (5u128, false) {
        (0u128..=340282366920938463463374607431768211455u128, true) => 1,
        (0u128..=340282366920938463463374607431768211455u128, false) => 2 });
    println(match ('a', true) {
        ('\0'..='\u{10ffff}', true) => 1,
        ('\0'..='\u{10ffff}', false) => 2 });
    // 3. remainder by -1 away from MIN, and checked_rem
    println(5 % (0 - 1));
    println((0 - 5) % (0 - 1));
    println(match Int::MIN.checked_rem(0 - 1) {
        Some(v) => v, None => 0 - 7 });
    println(match (5).checked_rem(0 - 1) {
        Some(v) => v, None => 0 - 7 });
    return 0;
}
'''

EXPECTED = """1
2
3
4
5
6
7
8
42
9
true
4
4
true
3
2
1
0
1
0
1
2
3
3
3
2
4
2
1
4
2
1
0
1
2
1
0
0
-7
0
"""

PANICS = {
    "rem_min_int": "fn main() -> Int { println(Int::MIN % (0 - 1)); return 0; }",
    "rem_min_i8": "fn main() -> Int { println(Int8::MIN % (0i8 - 1i8)); return 0; }",
    "rem_min_i16": "fn main() -> Int { println(Int16::MIN % (0i16 - 1i16)); return 0; }",
    "rem_min_i32": "fn main() -> Int { println(Int32::MIN % (0i32 - 1i32)); return 0; }",
    "rem_min_const_expr": (
        "fn main() -> Int { let x = 0 - 9223372036854775807 - 1;"
        " println(x % (0 - 1)); return 0; }"
    ),
}

DIAGS = {
    # missing one Bool pair still E103
    "nonexh_pair": (
        "fn main() -> Int { println(match (true, false) {"
        " (true, true) => 1, (true, false) => 2, (false, true) => 3 });"
        " return 0; }",
        "non-exhaustive match on (Bool, Bool)",
    ),
    # a guarded arm does not count toward coverage
    "nonexh_guarded": (
        "fn main() -> Int { println(match (true, false) {"
        " (true, _) => 1, (false, true) if false => 2,"
        " (false, false) => 3 }); return 0; }",
        "non-exhaustive match on (Bool, Bool)",
    ),
    # integer range leaving negatives uncovered in a product
    "nonexh_range_product": (
        "fn main() -> Int { println(match (5, true) {"
        " (0..=9, true) => 1, (0..=9, false) => 2, (10.., _) => 3 });"
        " return 0; }",
        "non-exhaustive match on (Int, Bool)",
    ),
    # Some x Bool missing one side
    "nonexh_option_product": (
        "fn main() -> Int { println(match (Option::Some(1), true) {"
        " (Some(_), true) => 1, (None, _) => 3 }); return 0; }",
        "non-exhaustive match on (Option<Int>, Bool)",
    ),
    # struct field Bool, one side only
    "nonexh_struct": (
        "struct P { x: Bool, y: Int, }"
        " fn main() -> Int { let p = P { x: true, y: 1 };"
        " println(match p { P { x: true, .. } => 1 }); return 0; }",
        "non-exhaustive match on P",
    ),
    # string literal product is not exhaustive without a wildcard
    "nonexh_string_product": (
        'fn main() -> Int { println(match ("a", true) {'
        ' ("a", true) => 1, ("b", _) => 2 }); return 0; }',
        "non-exhaustive match on (String, Bool)",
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
    # and formatting is idempotent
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

    for name, code in PANICS.items():
        p = td / f"{name}.yev"
        p.write_text(code + "\n")
        for mode in ([], ["--opt"]):
            exe = td / f"{name}{'_opt' if mode else ''}"
            b = subprocess.run(
                [str(YEVC), "build", str(p), "-o", str(exe)] + mode,
                capture_output=True, text=True, errors="replace", timeout=60,
            )
            if b.returncode != 0:
                check(f"{name} builds {' '.join(mode) or 'plain'}", False)
                continue
            r = subprocess.run([str(exe)], capture_output=True, text=True,
                               errors="replace", timeout=30)
            check(
                f"{name} traps {' '.join(mode) or 'plain'}",
                r.returncode == 101 and "integer overflow" in r.stderr,
            )

    for name, (code, needle) in DIAGS.items():
        p = td / f"{name}.yev"
        p.write_text(code + "\n")
        r = subprocess.run([str(YEVC), "check", str(p)],
                           capture_output=True, text=True, errors="replace",
                           timeout=60)
        check(f"diag {name}",
              r.returncode != 0 and needle in (r.stderr + r.stdout))

print(f"{'FAIL' if fails else 'PASS'} closure51-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
