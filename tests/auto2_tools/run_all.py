#!/usr/bin/env python3
"""Auto wave 2 / tools track tests.

Covers, end to end through the real `yevc` binary:
  * differential plain vs `--opt` execution (stdout, stderr, exit
    code must match exactly) over varied programs: algebraic
    identities, constant folding, small-function inlining (chains,
    multi-return, unit/string/float/struct/many-arg callees),
    recursion and mutual recursion (must not be inlined away),
    loops/branches/match, strings/lists/closures/generics, address
    taken locals, CSE around side effects, dead code/stores,
    and trapping programs (overflow / div-by-zero / bad shift /
    negated i64::MIN) whose trap behaviour must be preserved;
  * `--opt-stats` reporting and `emit-yir --opt` shrinking;
  * `yevc disasm` output shape and `disasm --check` round-trip
    (re-assemble + re-link, section bytes identical) on plain and
    optimized binaries, plus error handling on non-ELF input;
  * reproducible builds: same source built twice (different output
    names and directories, plain and --opt) is byte-identical.

Usage: python3 tests/auto2_tools/run_all.py
Env:   YEVC=/path/to/yevc to skip building the compiler.
"""

import hashlib
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"  ok {label}")
    else:
        FAILURES.append(label)
        print(f"  FAIL {label} {detail}")


def run(cmd, timeout=30):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def find_yevc():
    env = os.environ.get("YEVC")
    if env:
        return env
    target = os.environ.get("CARGO_TARGET_DIR", "/tmp/yev-auto2-tools")
    env2 = dict(os.environ)
    env2["PATH"] = os.path.expanduser("~/.cargo/bin") + ":" + env2.get("PATH", "")
    env2["CARGO_TARGET_DIR"] = target
    p = subprocess.run(
        ["cargo", "build", "--release"], cwd=ROOT, env=env2,
        capture_output=True, text=True,
    )
    if p.returncode != 0:
        print(p.stdout[-2000:], p.stderr[-2000:])
        raise SystemExit("cargo build failed")
    return os.path.join(target, "release", "yevc")


# (name, source, expected stdout or None, expected exit code)
PROGRAMS = [
    ("arith_identities", """
fn main() -> Int {
    var x: Int = 37;
    var y: Int = 0;
    y = x + 0;
    println(y);
    println(x * 1 + 0 - 0);
    println(x * 0);
    println(0 * x);
    println(x - x);
    println(x ^ x);
    println(x & -1);
    println(x | 0);
    println(x & 0);
    println(x | -1);
    println(x << 0);
    println(x >> 0);
    println(x % 1);
    println(x / 1);
    println(-x * -1);
    println(0 - x);
    println(x == x);
    println(x != x);
    println(x < x);
    println(x <= x);
    println(x > x);
    println(x >= x);
    let b: Bool = x > 10;
    println(b && true);
    println(b && false);
    println(b || false);
    println(b || true);
    println(b && b);
    println(!(!b));
    println(-(-x));
    return 0;
}
""", "37\n37\n0\n0\n0\n0\n37\n37\n0\n-1\n37\n37\n0\n37\n37\n-37\ntrue\nfalse\nfalse\ntrue\nfalse\ntrue\ntrue\nfalse\ntrue\ntrue\ntrue\ntrue\n37\n", 0),
    ("const_fold", """
fn main() -> Int {
    println(2 + 3 * 4 - 1);
    println((100 / 7) * 7 + 100 % 7);
    println(1 << 10);
    println(1024 >> 3);
    println(0xF0 & 0x3C);
    println(5 | 2);
    println(5 ^ 3);
    println(1.5 * 2.0 + 0.25);
    println(toFloat(toInt(9.7)) + toFloat(1) * 2.0);
    println(3 < 4 && 5 >= 5);
    if 2 + 2 == 4 { println("yes"); } else { println("no"); }
    return 0;
}
""", "13\n100\n1024\n128\n48\n7\n6\n3.25\n11\ntrue\nyes\n", 0),
    ("inline_chain", """
fn inc(x: Int) -> Int { return x + 1; }
fn inc2(x: Int) -> Int { return inc(inc(x)); }
fn inc4(x: Int) -> Int { return inc2(inc2(x)); }
fn abs(x: Int) -> Int {
    if x < 0 { return 0 - x; }
    return x;
}
fn clamp(x: Int, lo: Int, hi: Int) -> Int {
    if x < lo { return lo; }
    if x > hi { return hi; }
    return x;
}
fn greet(name: String) -> String { return "hi " + name; }
fn shout() -> Unit { println("shout"); }
fn half(x: Float) -> Float { return x / 2.0; }
fn sum8(a: Int, b: Int, c: Int, d: Int, e: Int, f: Int, g: Int, h: Int) -> Int {
    return a + b + c + d + e + f + g + h;
}
struct Point { x: Int, y: Int }
fn norm2(p: Point) -> Int { return p.x * p.x + p.y * p.y; }
fn main() -> Int {
    println(inc4(38));
    println(abs(0 - 7) + abs(7));
    println(clamp(5, 10, 20) + clamp(25, 10, 20) + clamp(15, 10, 20));
    println(greet("yev"));
    shout();
    println(half(9.0));
    println(sum8(1, 2, 3, 4, 5, 6, 7, 8));
    let p: Point = Point { x: 3, y: 4 };
    println(norm2(p));
    var s: Int = 0;
    var i: Int = 0;
    while i < 100 { s = s + inc(i); i = i + 1; }
    println(s);
    return 0;
}
""", "42\n14\n45\nhi yev\nshout\n4.5\n36\n25\n5050\n", 0),
    ("recursion", """
fn fib(n: Int) -> Int {
    if n < 2 { return n; }
    return fib(n - 1) + fib(n - 2);
}
fn is_even(n: Int) -> Bool {
    if n == 0 { return true; }
    return is_odd(n - 1);
}
fn is_odd(n: Int) -> Bool {
    if n == 0 { return false; }
    return is_even(n - 1);
}
fn countdown(n: Int, acc: Int) -> Int {
    if n == 0 { return acc; }
    return countdown(n - 1, acc + n);
}
fn main() -> Int {
    println(fib(15));
    println(is_even(100));
    println(is_odd(100));
    println(countdown(2000, 0));
    return 0;
}
""", "610\ntrue\nfalse\n2001000\n", 0),
    ("loops_branches", """
fn classify(n: Int) -> String {
    return match n {
        0 => "zero",
        1 => "one",
        _ => "many"
    };
}
fn main() -> Int {
    var sum: Int = 0;
    for i in 1..11 {
        if i == 3 { continue; }
        if i == 8 { break; }
        sum = sum + i;
    }
    println(sum);
    var n: Int = 0;
    var acc: Int = 1;
    while n < 10 {
        acc = acc * 2;
        n = n + 1;
    }
    println(acc);
    var v: Int = 0;
    if sum > 10 { v = 111; } else { v = 222; }
    println(v);
    var w: Int = 5;
    if sum > 1000 { w = 1; }
    println(w);
    println(classify(0));
    println(classify(1));
    println(classify(9));
    var grid: Int = 0;
    for i in 0..5 {
        for j in 0..5 {
            grid = grid + i * j;
        }
    }
    println(grid);
    return 0;
}
""", "25\n1024\n111\n5\nzero\none\nmany\n100\n", 0),
    ("strings_lists_closures", """
fn double(x: Int) -> Int { return x * 2; }
fn total(items: &List<Int>) -> Int {
    var sum: Int = 0;
    var i: Int = 0;
    while i < items.len() {
        sum = sum + items[i];
        i = i + 1;
    }
    return sum;
}
fn make_list(n: Int) -> List<Int> {
    var out: List<Int> = [];
    var i: Int = 0;
    while i < n { out.push(i * i); i = i + 1; }
    return out;
}
fn unused_helper(x: Int) -> Int { return x + 999; }
fn main() -> Int {
    let s: String = "YEV" + " language";
    println(s);
    println(s.len());
    println(s == "YEV language");
    var xs: List<Int> = [10, 20];
    xs.push(12);
    println(total(&xs));
    let sq: List<Int> = make_list(5);
    println(total(&sq));
    let f: fn(Int) -> Int = double;
    println(f(21));
    let inc: fn(Int) -> Int = |x| x + 1;
    println(inc(41));
    var count: Int = 0;
    let tick: fn() -> Int = || -> Int {
        count += 1;
        return count;
    };
    println(tick());
    println(tick());
    var names: List<String> = ["a", "b"];
    names.push("c");
    println(names.len());
    println(names[2]);
    return 0;
}
""", "YEV language\n12\ntrue\n42\n30\n42\n42\n1\n2\n3\nc\n", 0),
    ("float_bool_shortcircuit", """
fn side() -> Bool {
    println("side");
    return true;
}
fn side_int() -> Int {
    println("side_int");
    return 7;
}
fn main() -> Int {
    let a: Bool = false && side();
    let b: Bool = true || side();
    println(a);
    println(b);
    let x: Float = 1.5;
    println(x * 2.0 + toFloat(1));
    println(x / 0.5);
    println(x > 1.0);
    println(0.1 + 0.2);
    var v: Int = side_int();
    v = v + 1;
    println(v);
    return 0;
}
""", "false\ntrue\n4\n3\ntrue\n0.3\nside_int\n8\n", 0),
    ("dead_code_stores", """
fn early(x: Int) -> Int {
    return x + 1;
    println("unreachable");
}
fn main() -> Int {
    if false { println("dead"); } else { println("alive"); }
    if true { println("taken"); } else { println("not taken"); }
    var v: Int = 1;
    v = 2;
    v = 3;
    println(v);
    let unused: Int = 40 + 2;
    println(early(41));
    return 0;
}
""", "alive\ntaken\n3\n42\n", 0),
    ("generics_enum", """
struct Box<T> { value: T }
enum Shape { Circle(Int), Square(Int) }
fn id<T>(x: T) -> T { return x; }
fn unbox<T>(b: Box<T>) -> T { return b.value; }
fn area_hint(s: Shape) -> Int {
    return match s {
        Circle(r) => r * r * 3,
        Square(side) => side * side
    };
}
fn main() -> Int {
    println(id(41) + 1);
    println(id("yev"));
    let b: Box<Int> = Box { value: 7 };
    println(unbox(b));
    println(area_hint(Shape::Square(5)));
    println(area_hint(Shape::Circle(2)));
    return 0;
}
""", "42\nyev\n7\n25\n12\n", 0),
    ("addr_taken", """
struct Counter { n: Int }
fn bump(c: &mut Counter) -> Unit {
    c.n = c.n + 1;
}
fn read_it(x: &Int) -> Int { return x * 10; }
fn add_item(items: &mut List<Int>, value: Int) -> Unit {
    items.push(value);
}
fn main() -> Int {
    var c: Counter = Counter { n: 41 };
    bump(&mut c);
    println(c.n);
    println(read_it(&c.n));
    bump(&mut c);
    println(c.n);
    var xs: List<Int> = [1, 2];
    add_item(&mut xs, 39);
    println(xs[0] + xs[1] + xs[2]);
    return 0;
}
""", "42\n420\n43\n42\n", 0),
    ("cse_side_effects", """
fn side() -> Int {
    println("side");
    return 7;
}
fn main() -> Int {
    var a: Int = 6;
    var b: Int = 7;
    println((a + b) * (a + b));
    println((a * b) + (b * a));
    let x: Int = side();
    let y: Int = side();
    println(x * 10 + y);
    var v: Int = a + b;
    v = side();
    println(v + a + b);
    return 0;
}
""", "169\n84\nside\nside\n77\nside\n20\n", 0),
    ("primes", """
fn is_prime(n: Int) -> Bool {
    if n < 2 { return false; }
    var d: Int = 2;
    while d * d <= n {
        if n % d == 0 { return false; }
        d = d + 1;
    }
    return true;
}
fn main() -> Int {
    var count: Int = 0;
    var sum: Int = 0;
    var n: Int = 0;
    while n < 200 {
        if is_prime(n) {
            count = count + 1;
            sum = sum + n;
        }
        n = n + 1;
    }
    println(count);
    println(sum);
    return 0;
}
""", "46\n4227\n", 0),
    # Trapping programs: exit code and stderr must be preserved.
    ("trap_div_zero", """
fn main() -> Int {
    var z: Int = 0;
    println(10 / z);
    return 0;
}
""", "", 101),
    ("trap_mod_zero", """
fn main() -> Int {
    var z: Int = 3 - 3;
    println(10 % z);
    return 0;
}
""", "", 101),
    ("trap_overflow_add", """
fn main() -> Int {
    var big: Int = 9223372036854775807;
    println(big + 1);
    return 0;
}
""", "", 101),
    ("trap_overflow_inlined", """
fn mul2(x: Int) -> Int { return x * 2; }
fn main() -> Int {
    var big: Int = 4611686018427387904;
    println(mul2(big));
    return 0;
}
""", "", 101),
    ("trap_shift", """
fn main() -> Int {
    var n: Int = 64;
    println(1 << n);
    return 0;
}
""", "", 101),
    ("trap_neg_min", """
fn main() -> Int {
    var m: Int = 0 - 9223372036854775807 - 1;
    println(-m);
    return 0;
}
""", "", 101),
    ("trap_dead_branch_not_taken", """
fn main() -> Int {
    if false {
        var z: Int = 0;
        println(10 / z);
    }
    println("survived");
    return 0;
}
""", "survived\n", 0),
]


def differential(yevc, tmp):
    print("== differential plain vs --opt ==")
    built = {}
    for name, src, expected, want_exit in PROGRAMS:
        src_path = os.path.join(tmp, name + ".yev")
        with open(src_path, "w") as fh:
            fh.write(src)
        results = {}
        for mode, flags in (("plain", []), ("opt", ["--opt"])):
            out = os.path.join(tmp, f"{name}.{mode}")
            rc, so, se = run([yevc, "build", src_path, "-o", out] + flags)
            if rc != 0:
                check(False, f"{name}/{mode} builds", se.strip()[:300])
                results[mode] = None
                continue
            results[mode] = run([out], timeout=10)
            built[(name, mode)] = out
        if results.get("plain") is None or results.get("opt") is None:
            continue
        check(results["plain"] == results["opt"],
              f"{name}: plain == opt",
              f"plain={results['plain']} opt={results['opt']}")
        rc, so, _se = results["opt"]
        check(rc == want_exit, f"{name}: exit {want_exit}", f"got {rc}")
        if expected is not None:
            check(so == expected, f"{name}: expected stdout",
                  f"got {so!r} want {expected!r}")
    return built


def std_import(yevc, tmp):
    print("== std import under --opt ==")
    math_rel = os.path.relpath(os.path.join(ROOT, "std", "math.yev"), tmp)
    src = f'''
import "{math_rel}";
fn main() -> Int {{
    println(abs(0 - 5));
    println(clamp(25, 0, 10));
    println(gcd(48, 36));
    println(pow(2, 10));
    println(is_prime(97));
    var s: Int = 0;
    var i: Int = 0;
    while i < 50 {{ s = s + abs(i - 25); i = i + 1; }}
    println(s);
    return 0;
}}
'''
    src_path = os.path.join(tmp, "std_math.yev")
    with open(src_path, "w") as fh:
        fh.write(src)
    results = {}
    for mode, flags in (("plain", []), ("opt", ["--opt"])):
        out = os.path.join(tmp, f"std_math.{mode}")
        rc, so, se = run([yevc, "build", src_path, "-o", out] + flags)
        check(rc == 0, f"std_math/{mode} builds", se.strip()[:300])
        if rc == 0:
            results[mode] = run([out], timeout=10)
    if len(results) == 2:
        check(results["plain"] == results["opt"], "std_math: plain == opt",
              f"{results}")
        check(results["opt"][1] == "5\n10\n12\n1024\ntrue\n625\n",
              "std_math: expected stdout", repr(results["opt"][1]))


def opt_stats_and_yir(yevc, tmp):
    print("== --opt-stats / emit-yir --opt ==")
    src_path = os.path.join(tmp, "inline_chain.yev")
    out = os.path.join(tmp, "stats.bin")
    rc, so, se = run([yevc, "build", src_path, "-o", out, "--opt-stats"])
    check(rc == 0, "build --opt-stats succeeds", se[:200])
    check("opt: inlined=" in se and "dead_fns=" in se,
          "--opt-stats reports counts", se.strip()[:200])
    inlined = 0
    for tok in se.replace("opt:", "").split():
        if tok.startswith("inlined="):
            inlined = int(tok.split("=")[1])
    check(inlined >= 5, f"small fns actually inlined (inlined={inlined})")
    rc1, plain_yir, _ = run([yevc, "emit-yir", src_path])
    rc2, opt_yir, _ = run([yevc, "emit-yir", "--opt", src_path])
    check(rc1 == 0 and rc2 == 0, "emit-yir plain and --opt succeed")
    check(opt_yir.count("\n") < plain_yir.count("\n"),
          "optimized YIR is smaller",
          f"{opt_yir.count(chr(10))} vs {plain_yir.count(chr(10))}")
    check("call @inc" not in opt_yir, "inlined call gone from YIR")
    rc3, opt_asm, _ = run([yevc, "emit-asm", "--opt", src_path])
    check(rc3 == 0 and "main:" in opt_asm, "emit-asm --opt succeeds")
    rc4, _, se4 = run([yevc, "emit-yir", "--bogus", src_path])
    check(rc4 == 2, "emit-yir rejects unknown flag", se4[:120])


def disasm_checks(yevc, tmp, built):
    print("== disasm ==")
    for name in ("inline_chain", "strings_lists_closures", "primes"):
        for mode in ("plain", "opt"):
            exe = built.get((name, mode))
            if not exe:
                continue
            rc, so, se = run([yevc, "disasm", exe, "--check"])
            check(rc == 0, f"disasm --check {name}/{mode} round-trips",
                  se.strip()[:300])
            check("round-trip ok" in se, f"disasm --check {name}/{mode} reports",
                  se.strip()[:200])
            check("_start:" in so and "main:" in so,
                  f"disasm {name}/{mode} has symbol labels")
            check("syscall" in so, f"disasm {name}/{mode} decodes syscall")
            check(".section .rodata" in so or ".byte" in so,
                  f"disasm {name}/{mode} emits data sections")
    # Plain disasm without --check.
    exe = built.get(("inline_chain", "opt"))
    if exe:
        rc, so, se = run([yevc, "disasm", exe])
        check(rc == 0 and "call main" in so, "disasm plain output", se[:200])
    # Error handling.
    not_elf = os.path.join(tmp, "not_elf.txt")
    with open(not_elf, "w") as fh:
        fh.write("hello, not an elf\n")
    rc, _so, se = run([yevc, "disasm", not_elf])
    check(rc == 2 and "ELF" in se, "disasm rejects non-ELF", se.strip()[:200])
    rc, _so, se = run([yevc, "disasm", os.path.join(tmp, "missing.bin")])
    check(rc == 2, "disasm rejects missing file", se.strip()[:200])
    rc, _so, _se = run([yevc, "disasm"])
    check(rc == 2, "disasm requires a path")
    rc, _so, _se = run([yevc, "disasm", not_elf, "--bogus"])
    check(rc == 2, "disasm rejects unknown flag")


def reproducible(yevc, tmp):
    print("== reproducible builds ==")
    for name in ("inline_chain", "strings_lists_closures", "primes"):
        src_path = os.path.join(tmp, name + ".yev")
        for mode, flags in (("plain", []), ("opt", ["--opt"])):
            hashes = []
            for sub in ("rep_a", "rep_b"):
                d = os.path.join(tmp, sub)
                os.makedirs(d, exist_ok=True)
                out = os.path.join(d, f"{name}_{sub}.bin")
                rc, _so, se = run([yevc, "build", src_path, "-o", out] + flags)
                if rc != 0:
                    check(False, f"repro {name}/{mode} builds", se[:200])
                    break
                with open(out, "rb") as fh:
                    hashes.append(hashlib.sha256(fh.read()).hexdigest())
            if len(hashes) == 2:
                check(hashes[0] == hashes[1],
                      f"reproducible {name}/{mode} byte-identical",
                      f"{hashes[0][:12]} vs {hashes[1][:12]}")


def corpus_sweep(yevc, tmp):
    """Every pre-existing runnable program in the repo must behave
    identically plain vs --opt, match its .expected file, and
    disassemble with a verified round-trip."""
    print("== corpus sweep (existing programs) ==")
    import glob

    files = sorted(
        glob.glob(os.path.join(ROOT, "tests/runtime/*.yev"))
        + glob.glob(os.path.join(ROOT, "tests/acceptance/valid/*.yev"))
        + glob.glob(os.path.join(ROOT, "tests/deep/*.yev"))
        + glob.glob(os.path.join(ROOT, "examples/*.yev"))
    )
    for path in files:
        name = os.path.relpath(path, ROOT)
        if os.path.basename(path) in ("05_http_server.yev",) or "invalid" in name:
            continue
        results = {}
        for mode, flags in (("plain", []), ("opt", ["--opt"])):
            out = os.path.join(tmp, "corpus_" + mode)
            rc, _so, se = run([yevc, "build", path, "-o", out] + flags, timeout=60)
            if rc != 0:
                results[mode] = ("buildfail", rc, se[:200])
                continue
            try:
                results[mode] = run([out], timeout=10)
            except subprocess.TimeoutExpired:
                results[mode] = ("timeout",)
            if mode == "opt":
                drc, _dso, dse = run([yevc, "disasm", out, "--check"], timeout=60)
                check(drc == 0, f"corpus {name}: disasm round-trip",
                      dse.strip()[:200])
        check(results.get("plain") == results.get("opt"),
              f"corpus {name}: plain == opt",
              f"plain={str(results.get('plain'))[:200]} opt={str(results.get('opt'))[:200]}")
        exp_path = path.replace(".yev", ".expected")
        if os.path.exists(exp_path) and len(results.get("opt", ())) == 3:
            with open(exp_path) as fh:
                exp = fh.read()
            # .expected format: "exit: N\nstdout:\n<output>"
            if exp.startswith("exit:"):
                head, _, body = exp.partition("stdout:\n")
                want_exit = int(head.split(":")[1].strip())
                check(results["opt"][0] == want_exit
                      and results["opt"][1] == body,
                      f"corpus {name}: matches .expected",
                      f"got exit={results['opt'][0]} out={results['opt'][1]!r}")


def cli_surface(yevc, tmp):
    print("== CLI surface ==")
    rc, so, _se = run([yevc, "--help"])
    check(rc == 0 and "yevc disasm" in so and "--opt-stats" in so,
          "--help lists disasm and --opt-stats")
    src_path = os.path.join(tmp, "primes.yev")
    rc, so, se = run([yevc, "bench", src_path, "--runs", "2", "--opt"],
                     timeout=120)
    check(rc == 0, "bench --opt still works", (so + se)[:300])


def main():
    yevc = find_yevc()
    print(f"yevc: {yevc}")
    with tempfile.TemporaryDirectory(prefix="yev-auto2-tools-") as tmp:
        built = differential(yevc, tmp)
        std_import(yevc, tmp)
        opt_stats_and_yir(yevc, tmp)
        disasm_checks(yevc, tmp, built)
        reproducible(yevc, tmp)
        corpus_sweep(yevc, tmp)
        cli_surface(yevc, tmp)
    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f in FAILURES:
            print(f"  FAILED: {f}")
        return 1
    print("all auto2_tools checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
