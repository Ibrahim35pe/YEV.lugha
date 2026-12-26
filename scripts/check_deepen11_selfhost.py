"""Self-host wave 11 track 3 check: @derive, annotations,
hygienic macros, compile-time reflection, compiler imports,
the numeric family (Float/Float32/Int8/Int16/Int32/Byte/
UInt16/UInt32/UInt64/Char) and the udp_*/timeout/file-lock
builtins in the YEV-written parser/checker/compiler,
differentially against Stage 0 where Stage 0 in this tree
implements the surface (docs/deepen11-selfhost.md).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(frozen code) and self compiler. Char range patterns and
Char for-ranges were a named divergence in wave 11 (Stage 0
rejected them); wave 12 implemented them in Stage 0, so they
are ordinary valid differential cases now. The new
runtime builtins have no Stage 0 counterpart in this tree
(parallel track), so they are exercised self-only against
their stated signatures/semantics; udp_send_to may return
false where the sandbox forbids unconnected sendto (EPERM),
which is asserted as an environment limit, not success.
Byte-identical fixed point; gen-2 compiles and runs a
derive+macro+reflection+annotation+numeric program.

Run:  python3 scripts/check_deepen11_selfhost.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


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
    try:
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) \
            else (e.stderr or "")
        return "timeout", out, err


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build",
                              ROOT / f"selfhost/{tool}.yev",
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

    def build_self(self, path):
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        if rc != 0:
            return None, err
        exe = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        if rc != 0:
            return None, err
        return exe, ""

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path,
                            "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")

    def concurrent(self, name, text, expected_out, bound_s):
        # Two sleeping tasks must overlap: elapsed wall time
        # for the self-compiled program stays well under the
        # sequential bound (proof of real threads, not eager
        # or synchronous execution).
        path = self.src(text)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        t0 = time.monotonic()
        rc1, out1, err1 = run([exe1], timeout=15)
        elapsed = time.monotonic() - t0
        check(f"{name}: stdout expected",
              (rc1, out1) == (0, expected_out),
              f"rc={rc1} out={out1!r} err={err1!r}")
        check(f"{name}: tasks overlap ({elapsed:.2f}s "
              f"< {bound_s}s)", elapsed < bound_s)

    def invalid(self, name, text, code=None):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects"
              + (f" {code}" if code else ""), ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def subset(self, name, text, needle):
        # Stage 0 and self checker accept; self compiler
        # subset-rejects clearly.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])

    def subset_all(self, name, text):
        # Stage 0 accepts; self checker and self compiler
        # both reject clearly (feature outside the self-host
        # subset in both tools).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (subset limit)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects (subset limit)",
              rc != 0, err.strip()[:300])

    def gap(self, name, text):
        # Named gap: Stage 0 and self checker reject; the
        # self compiler alone accepts (ownership is checker
        # territory; defaults compile at literal sites only).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (named gap)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (named gap)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler accepts (named gap)",
              rc == 0, err.strip()[:200])


    def self_valid(self, name, text, expected_out):
        # Self-only valid (no Stage 0 counterpart in this
        # tree): parser+checker accept, self compiler
        # builds/links/runs with expected stdout, exit 0.
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path,
                            "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected",
              (rc1, out1, err1) == (0, expected_out, ""),
              f"rc={rc1} out={out1!r} err={err1!r}")

    def divergence(self, name, text, expected_out):
        # Named divergence: task requires it, self tools
        # implement it, Stage 0 in this tree rejects it.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (divergence)",
              rc != 0, (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (divergence)",
              rc == 0, (out + err).strip()[:300])
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds (divergence)",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: self runs (divergence)",
              (rc1, out1) == (0, expected_out),
              f"rc={rc1} out={out1!r} err={err1!r}")

    def stage0_defect(self, name, text, want_rc, want_out,
                      want_err="", stage0_build_fails=False):
        # Named Stage 0 defect, not copied: Stage 0 hangs in
        # join or loses the exit code; the self compiler
        # exits promptly with the correct code/output.
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, out, err = run([YEVC, "build", path, "-o", exe0])
        if stage0_build_fails:
            check(f"{name}: stage0 build crashes (defect)",
                  rc != 0, (out + err).strip()[:200])
            rc = -1
        else:
            check(f"{name}: stage0 builds (defect)", rc == 0,
                  (out + err).strip()[:200])
        if rc == 0:
            rc0, out0, err0 = run([exe0], timeout=3)
            check(f"{name}: stage0 hangs/loses exit (defect)",
                  (rc0, out0, err0) != (want_rc, want_out,
                                         want_err),
                  f"stage0 {(rc0, out0, err0)!r}")
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (defect)",
              rc == 0, (out + err).strip()[:300])
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links (defect)",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=5)
        check(f"{name}: self exits correctly (defect)",
              (rc1, out1, err1) == (want_rc, want_out,
                                     want_err),
              f"self {(rc1, out1, err1)!r}")


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        h = Harness(tmp)

        # ---- parser S-expression forms ----
        path = h.src(
            "@derive(Debug) struct S { x: Int32 }\n"
            "macro twice(v) => v + v;\n"
            "fn main() -> Int {\n"
            "    let a: Int64 = 18446744073709551615u64;\n"
            "    let b: UInt8 = b'A';\n"
            "    let c: Float64 = 1.5f32;\n"
            "    println(twice!(21));\n"
            "    println(field_count!(S));\n"
            "    match 'b' { 'a'..='c' => println(1),"
            " _ => println(0) };\n"
            "    return 0;\n"
            "}\n")
        rc, out, err = run([h.tools["parser"], path,
                            "--compact"])
        for frag in ("(struct S (field x Int32))",
                     "(impl S",
                     "(int UInt64 -1)",
                     "(int Byte 65)",
                     "(float32 1.5f32)",
                     "(range char:97 char:99 inclusive)"):
            check(f"parser form {frag}",
                  rc == 0 and frag in out,
                  (out + err).strip()[:300])

        # ---- derive ----
        h.valid("derive-struct",
            "@derive(Debug, Eq, Clone, Default)"
            " struct User { name: String, age: Int,"
            " tags: List<String>, score: Option<Int> }"
            " fn main() -> Int {"
            " let u: User = User { name: \"ib\", age: 30,"
            " tags: [\"a\", \"b\"], score: Option::Some(9) };"
            " println(u.debug());"
            " let v: User = u.clone();"
            " println(v.age); println(v.tags.len());"
            " println(u.eq(&v));"
            " println(User::default().debug());"
            " return 0; }",
            "User { name: ib, age: 30, tags: [a, b],"
            " score: Some(9) }\n30\n2\ntrue\n"
            "User { name: , age: 0, tags: [],"
            " score: None }\n")
        h.valid("derive-enum-class",
            "@derive(Debug, Eq, Clone, Default)"
            " enum Shape { Circle(Int), Square }"
            " @derive(Debug, Default)"
            " class Counter { value: Int }"
            " fn main() -> Int {"
            " println(Shape::Circle(5).debug());"
            " println(Shape::Square.debug());"
            " println(Shape::default().debug());"
            " println(Shape::Circle(5)"
            ".eq(&Shape::Circle(5)));"
            " println(Counter::default().debug());"
            " return 0; }",
            "Circle(5)\nSquare\nCircle(0)\ntrue\n"
            "Counter { value: 0 }\n")
        h.valid("derive-numeric-fields",
            "@derive(Debug, Eq, Clone, Default)"
            " struct Reading { raw: Int32, ratio: Float32,"
            " unit: Char, flags: Byte }"
            " fn main() -> Int {"
            " let r: Reading = Reading { raw: 7i32,"
            " ratio: 1.5f32, unit: 'm', flags: 3u8 };"
            " println(r.debug());"
            " println(Reading::default().debug());"
            " println(r.clone().eq(&r)); return 0; }",
            "Reading { raw: 7, ratio: 1.5, unit: m,"
            " flags: 3 }\n"
            "Reading { raw: 0, ratio: 0, unit: \x00,"
            " flags: 0 }\ntrue\n")

        # ---- annotations ----
        h.valid("annotations-valid",
            "@deprecated(\"use new_fn\")"
            " fn old_fn() -> Int { 1 }"
            " @allow(deprecated)"
            " fn legacy() -> Int { old_fn() }"
            " @must_use fn compute() -> Int { 42 }"
            " fn main() -> Int {"
            " println(legacy());"
            " println(compute());"
            " let x: Int = compute() + 1;"
            " println(x); return 0; }",
            "1\n42\n43\n")
        h.valid("annotations-method-property",
            "class C { pub x: Int,"
            " @deprecated pub fn old(self: &Self) -> Int { 1 }"
            " @allow(deprecated)"
            " pub fn get(self: &Self) -> Int { self.old() } }"
            " fn main() -> Int {"
            " let c: C = C { x: 3 };"
            " println(c.get()); return 0; }",
            "1\n")
        h.invalid("deprecated-use",
            "@deprecated(\"use new_fn\")"
            " fn old_fn() -> Int { 1 }"
            " fn main() -> Int { println(old_fn());"
            " return 0; }", "E205")
        h.invalid("deprecated-ident-message",
            "@deprecated(message)"
            " fn old_fn() -> Int { 1 }"
            " fn main() -> Int { return 0; }", "E205")
        h.invalid("must-use-discarded",
            "@must_use fn compute() -> Int { 42 }"
            " fn main() -> Int { compute(); return 0; }",
            "E205")
        h.invalid("must-use-defer",
            "@must_use fn compute() -> Int { 42 }"
            " fn main() -> Int { defer compute();"
            " return 0; }", "E205")
        h.invalid("unknown-annotation",
            "@frobnicate fn f() -> Int { 1 }"
            " fn main() -> Int { return 0; }", "E205")
        h.invalid("derive-unknown",
            "@derive(Hash) struct S { x: Int }"
            " fn main() -> Int { return 0; }", "E205")
        h.invalid("derive-generic",
            "@derive(Debug) struct Wrap<T> { value: T }"
            " fn main() -> Int { return 0; }", "E205")
        h.invalid("pub-annotation",
            "@deprecated pub fn old_fn() -> Int { 1 }"
            " fn main() -> Int { return 0; }", "E002")

        # ---- macros + reflection ----
        h.valid("macros-hygiene",
            "macro twice(x) => x + x;"
            " macro with_temp(v) => {"
            " let temp: Int = v; temp + temp };"
            " macro greet(name) => \"hi \" + name;"
            " fn main() -> Int {"
            " let temp: Int = 100;"
            " println(twice!(21));"
            " println(with_temp!(temp));"
            " println(temp);"
            " println(greet!(\"yev\"));"
            " return 0; }",
            "42\n200\n100\nhi yev\n")
        h.valid("reflection",
            "struct Point { x: Int, y: Int }"
            " enum Color { Red, Green, Blue }"
            " fn main() -> Int {"
            " println(field_count!(Point));"
            " let names: List<String> = field_names!(Point);"
            " println(names[0]); println(names[1]);"
            " println(has_field!(Point, \"x\"));"
            " println(has_field!(Point, \"z\"));"
            " println(variant_count!(Color));"
            " println(variant_names!(Color)[2]);"
            " println(type_name!(Point));"
            " println(type_name!(Color)); return 0; }",
            "2\nx\ny\ntrue\nfalse\n3\nBlue\nPoint\nColor\n")
        h.invalid("macro-unknown",
            "fn main() -> Int { println(nope!(1));"
            " return 0; }", "E205")
        h.invalid("macro-recursive",
            "macro spin(x) => spin!(x);"
            " fn main() -> Int { println(spin!(1));"
            " return 0; }", "E205")
        h.invalid("reflection-unknown",
            "fn main() -> Int {"
            " println(field_count!(Nope)); return 0; }",
            "E205")

        # ---- imports (cross-file derive/annotations) ----
        (Path(tmp) / "lib11.yev").write_text(
            "@derive(Debug, Default)"
            " struct Widget { size: Int }\n"
            "@deprecated(\"use widget_size\")"
            " fn old_size() -> Int { 0 }\n"
            "@allow(deprecated)"
            " fn widget_size() -> Int { old_size() }\n")
        h.valid("import-cross-file",
            "import \"lib11.yev\";"
            " fn main() -> Int {"
            " println(Widget::default().debug());"
            " println(widget_size()); return 0; }",
            "Widget { size: 0 }\n0\n")
        h.invalid("import-cross-file-deprecated",
            "import \"lib11.yev\";"
            " fn main() -> Int { println(old_size());"
            " return 0; }", "E205")

        # ---- numeric family ----
        h.valid("numeric-literals-types",
            "fn main() -> Int {"
            " println(40i32 + 2i32);"
            " println(18446744073709551615u64);"
            " println(0xFFu8); println(0b1010u32);"
            " println(0o17i16); println(-128i8);"
            " println(-9223372036854775808);"
            " println(1_000i32);"
            " let a: Int64 = 5; println(a);"
            " let b: UInt8 = 6u8; println(b);"
            " let c: Float64 = 1.5; println(c);"
            " println('é'); println(b'A');"
            " println('\\u{1F600}'); return 0; }",
            "42\n18446744073709551615\n255\n10\n15\n-128\n"
            "-9223372036854775808\n1000\n5\n6\n1.5\né\n65\n"
            "\U0001F600\n")
        h.valid("numeric-arithmetic",
            "fn main() -> Int {"
            " println(64u8 << 1u8);"
            " println(1i8 << 7i8);"
            " println(255u8 >> 1u8);"
            " println(-128i8 >> 1i8);"
            " println(7i32 / 2i32); println(-7i32 % 2i32);"
            " println(5u8 & 3u8); println(5u8 | 3u8);"
            " println(5u8 ^ 3u8); println(~0u8);"
            " var x: Int32 = 1i32; x = x << 3i32;"
            " println(x); x = x & 6i32; println(x);"
            " println(1.5f32 + 2.5f32);"
            " println(5.5 % 2.0);"
            " println(2.0 % Float::INFINITY);"
            " println(Float::NAN == Float::NAN);"
            " println(Float::NAN != Float::NAN);"
            " println('a' < 'b'); return 0; }",
            "128\n-128\n127\n-64\n3\n-1\n1\n7\n6\n255\n"
            "8\n0\n4\n1.5\nNaN\nfalse\ntrue\ntrue\n")
        h.valid("numeric-methods-consts",
            "fn main() -> Int {"
            " println(Int32::MAX); println(Int8::MIN);"
            " println(UInt64::MAX); println(Char::MAX);"
            " println(Float::EPSILON);"
            " println(Float32::MAX);"
            " println(200u8.wrapping_add(100u8));"
            " println(200u8.saturating_add(100u8));"
            " println(0u8.saturating_sub(1u8));"
            " match 200u8.checked_add(100u8) {"
            " Some(v) => println(v), None => println(0) };"
            " match 6u8.checked_div(2u8) {"
            " Some(v) => println(v), None => println(0) };"
            " match 6u8.checked_div(0u8) {"
            " Some(v) => println(v), None => println(0) };"
            " println((-5i32).abs());"
            " println(1.5f32.min(2.5f32));"
            " println((0.0 / 0.0).is_nan());"
            " println(Float::INFINITY.is_infinite());"
            " println(1.5.is_finite()); return 0; }",
            "2147483647\n-128\n18446744073709551615\n"
            "\U0010FFFF\n2.220446e-16\n3.402823e38\n44\n"
            "255\n0\n0\n3\n0\n5\n1.5\ntrue\ntrue\ntrue\n")
        h.valid("numeric-conversions-print",
            "fn main() -> Int {"
            " println(toInt32(41.9));"
            " println(toInt(-1.99));"
            " println(toFloat32(1e300));"
            " println(toChar(97)); println(toInt('a'));"
            " println(toUInt64(255u8));"
            " println(0.1); println(1e16);"
            " println(0.0001); println(0.00001);"
            " println(-0.0); println(1234567.891);"
            " println(f\"{1.5f32} {'x'} {255u8}\");"
            " println(to_string(42i16));"
            " let xs: List<Float> = [1.5, 2.5];"
            " println(xs.contains(2.5));"
            " println(xs.contains(Float::NAN));"
            " return 0; }",
            "41\n-1\ninf\na\n97\n255\n0.1\n1e16\n0.0001\n"
            "1e-5\n-0\n1234567.891\n1.5 x 255\n42\n"
            "true\nfalse\n")
        h.valid("numeric-patterns-for",
            "fn main() -> Int {"
            " match 200u8 { 0..=99 => println(1),"
            " 100..=255 => println(2), _ => println(0) };"
            " match -5i32 { -10i32..=0i32 => println(3),"
            " _ => println(0) };"
            " for i in 250u8..=255u8 { println(i); }"
            " for i in 1i16..4i16 { println(i); }"
            " return 0; }",
            "2\n3\n250\n251\n252\n253\n254\n255\n1\n2\n3\n")
        h.valid("char-range-pattern",
            "fn main() -> Int {"
            " match 'b' { 'a'..='c' => println(1),"
            " _ => println(0) }; return 0; }", "1\n")
        h.valid("char-for-range",
            "fn main() -> Int {"
            " for c in 'a'..='c' { println(c); }"
            " return 0; }", "a\nb\nc\n")
        h.valid("numeric-panic-overflow",
            "fn main() -> Int {"
            " println(18446744073709551615u64 + 1u64);"
            " return 0; }", "")
        h.valid("numeric-panic-conversion",
            "fn main() -> Int {"
            " println(toUInt64(-1)); return 0; }", "")
        h.invalid("numeric-mixed",
            "fn main() -> Int {"
            " println(1i32 + 1); return 0; }", "E102")
        h.invalid("numeric-no-contextual",
            "fn main() -> Int {"
            " let x: Int32 = 5; println(x); return 0; }",
            "E102")
        h.invalid("numeric-suffix-range",
            "fn main() -> Int {"
            " println(128i8); return 0; }", "E001")
        h.invalid("numeric-bad-suffix",
            "fn main() -> Int {"
            " println(5i33); return 0; }", "E001")
        h.invalid("numeric-float-overflow-lit",
            "fn main() -> Int {"
            " println(1e999); return 0; }", "E001")
        h.invalid("char-multi",
            "fn main() -> Int {"
            " println('ab'); return 0; }", "E001")
        h.invalid("char-arith",
            "fn main() -> Int {"
            " println('a' + 'b'); return 0; }", "E102")
        h.invalid("unsigned-neg",
            "fn main() -> Int {"
            " let x: UInt32 = 1u32; println(-x);"
            " return 0; }", "E102")
        h.invalid("unknown-assoc-const",
            "fn main() -> Int {"
            " println(Int32::NOPE); return 0; }", "E101")
        h.invalid("reserved-type-name",
            "struct Int32 { x: Int }"
            " fn main() -> Int { return 0; }", "E101")
        h.invalid("redefine-conversion",
            "fn toInt32(x: Int) -> Int { x }"
            " fn main() -> Int { return 0; }", "E101")

        # ---- new runtime builtins (self-only; parallel
        # Stage 0 track not in this tree) ----
        udp_src = (
            "fn main() -> Int {"
            " let a: Int = udp_bind(0);"
            " let b: Int = udp_bind(0);"
            " println(a >= 0); println(b >= 0);"
            " let pa: Int = udp_local_port(a);"
            " let pb: Int = udp_local_port(b);"
            " println(pa > 0); println(pb > 0);"
            " println(udp_set_timeout(a, 1000));"
            " let sent: Bool ="
            " udp_send_to(b, \"127.0.0.1\", pa, \"hello\");"
            " if sent {"
            " println(udp_recv_from(a));"
            " println(udp_peer_host(a));"
            " println(udp_peer_port(a) == pb);"
            " } else {"
            " println(\"sendto-blocked\");"
            " println(\"127.0.0.1\"); println(true); }"
            " println(udp_connect(b, \"localhost\", pa));"
            " println(udp_send(b, \"again\"));"
            " println(udp_recv(a));"
            " println(tcp_set_timeout(a, 10));"
            " println(udp_close(a));"
            " println(udp_close(b));"
            " return 0; }")
        # udp_send_to success depends on the sandbox
        # permitting unconnected sendto; accept either the
        # real datagram path or the named blocked path.
        path = h.src(udp_src)
        rc, out, err = run([h.tools["checker"], path])
        check("udp-builtins: self checker accepts",
              rc == 0, (out + err).strip()[:300])
        exe1, err = h.build_self(path)
        check("udp-builtins: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is not None:
            rc1, out1, err1 = run([exe1], timeout=15)
            want_a = ("true\ntrue\ntrue\ntrue\ntrue\n"
                      "hello\n127.0.0.1\ntrue\ntrue\ntrue\n"
                      "again\ntrue\ntrue\ntrue\n")
            want_b = ("true\ntrue\ntrue\ntrue\ntrue\n"
                      "sendto-blocked\n127.0.0.1\ntrue\n"
                      "true\ntrue\nagain\ntrue\ntrue\ntrue\n")
            check("udp-builtins: runs (sendto may be "
                  "sandbox-blocked)",
                  rc1 == 0 and out1 in (want_a, want_b),
                  f"rc={rc1} out={out1!r} err={err1!r}")
        h.self_valid("file-builtins",
            "fn main() -> Int {"
            " println(write_file(\"" + tmp + "/r-a.txt\","
            " \"x\"));"
            " println(rename_file(\"" + tmp + "/r-a.txt\","
            " \"" + tmp + "/r-b.txt\"));"
            " println(fsync_file(\"" + tmp + "/r-b.txt\"));"
            " println(fsync_dir(\"" + tmp + "\"));"
            " let h: Int = file_try_lock(\"" + tmp
            + "/lock.txt\");"
            " println(h >= 0);"
            " println(file_try_lock(\"" + tmp
            + "/lock.txt\"));"
            " println(file_unlock(h));"
            " let h2: Int = file_try_lock(\"" + tmp
            + "/lock.txt\");"
            " println(h2 >= 0);"
            " println(file_unlock(h2)); return 0; }",
            "true\ntrue\ntrue\ntrue\ntrue\n-1\ntrue\n"
            "true\ntrue\n")
        h.invalid("udp-builtin-arity",
            "fn main() -> Int {"
            " println(udp_bind(1, 2)); return 0; }", "E102")

        # ---- fixed point ----
        if os.environ.get("SKIP_FIXED_POINT") == "1":
            print("fixed point skipped (SKIP_FIXED_POINT=1)")
        else:
            comp_src = ROOT / "selfhost/compiler.yev"
            asm_a = Path(tmp) / "gen1.s"
            rc, _, err = run([h.tools["compiler"], comp_src,
                              asm_a], timeout=300)
            check("fixed point: gen-1 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            gen2 = Path(tmp) / "compiler_gen2"
            if rc == 0 and asm_a.exists():
                rc, _, err = run(["cc", "-nostdlib", "-static",
                                  asm_a, "-o", gen2], timeout=120)
            else:
                rc, err = 1, "gen-1 output missing"
            check("fixed point: gen-2 links", rc == 0,
                  err.strip()[:300])
            asm_b = Path(tmp) / "gen2.s"
            if rc == 0 and gen2.exists():
                rc, _, err = run([gen2, comp_src, asm_b],
                                  timeout=300)
            else:
                rc, err = 1, "gen-2 compiler missing"
            check("fixed point: gen-2 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            a = asm_a.read_bytes() if asm_a.exists() else b""
            b = asm_b.read_bytes() if asm_b.exists() else b""
            check(f"fixed point: byte-identical ({len(a)} "
                  f"bytes)", a == b and len(a) > 0,
                  f"gen1 {len(a)} gen2 {len(b)}")
            print(f"FIXED_POINT_BYTES={len(a)}")
            path = h.src(
                "@derive(Debug, Default)"
                " struct Reading { raw: Int32,"
                " ratio: Float32 }"
                " macro twice(v) => v + v;"
                " @must_use fn compute() -> Int { 21 }"
                " fn main() -> Int {"
                " println(Reading::default().debug());"
                " println(field_count!(Reading));"
                " println(twice!(compute()));"
                " println(200u8.wrapping_add(100u8));"
                " println(1.5f32 + 2.5f32);"
                " for c in 'a'..='b' { println(c); }"
                " return 0; }")
            asm = Path(tmp) / "gen2_wave11.s"
            if gen2.exists():
                rc, _, err = run([gen2, path, asm], timeout=60)
            else:
                rc, err = 1, "gen-2 compiler missing"
            check("gen-2 compiles wave11 program", rc == 0,
                  err.strip()[:300])
            exe = Path(tmp) / "gen2_wave11"
            if rc == 0 and asm.exists():
                rc, _, err = run(["cc", "-nostdlib", "-static",
                                  asm, "-o", exe], timeout=60)
            else:
                rc, err = 1, "gen-2 wave11 asm missing"
            check("gen-2 wave11 program links", rc == 0,
                  err.strip()[:300])
            if rc == 0 and exe.exists():
                rc, out, err = run([exe], timeout=15)
            else:
                rc, out, err = 1, "", "gen-2 wave11 exe missing"
            check("gen-2 wave11 program runs",
                  (rc, out) == (0, "Reading { raw: 0,"
                  " ratio: 0 }\n2\n42\n44\n4\na\nb\n"),
                  f"rc={rc} out={out!r} err={err!r}")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN11 SELFHOST PASSED")


if __name__ == "__main__":
    main()
