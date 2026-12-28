#!/usr/bin/env python3
"""Closure50-a: language/compiler quality -- wide numerics
(Int128/UInt128/Float16) completeness and f-string holes.

Every defect below was reproduced against the base compiler
(2e0812f) before fixing:

1. Checked conversions from 128 bits silently wrapped:
   `toInt(2^64i128)` was 0, `toByte(2^64 + 5)` was 5,
   `toUInt64(-1i128)` was u64::MAX, `toChar(2^64 + 65)` was
   'A'. Now `conversion overflow`, like every other width.
2. `toFloat(-1i128)` was 0.0 (hi*2^64 + lo cancellation in
   Float) and `toFloat16(2^70i128)` was 0 (low word only).
3. Numeric methods on Int128/UInt128 failed to assemble
   (`cmp rax, <i128::MAX>`); on Float16 `abs()` panicked the
   compiler and `is_nan()` compared bit patterns (false for
   NaN). A surrounding operator also mis-compiled
   (`a.wrapping_add(0i128) == a` was false: guess_ty had no
   wide owner, so the comparison was a pointer compare).
4. `Float16::MAX` (and MIN/MIN_POSITIVE/EPSILON/INFINITY/
   NEG_INFINITY/NAN) did not exist.
5. Match literal/range patterns on 128-bit scrutinees never
   matched (box pointer compared to the bound); a UInt128
   bound above i128::MAX was rejected as out of range; a
   full-cover Int128 match was non-exhaustive (end + 1
   overflowed at i128::MAX).
6. `for i in 1i128..=4i128` failed to assemble.
7. `@derive(Debug, Eq, Clone, Default)` on a struct/enum with
   Int128/UInt128/Float16 fields generated calls to
   nonexistent `eq`/`debug`/`clone`/`default` on those types.
8. Wide types were missing from the reserved-type, builtin
   function, impl-owner, method-collision, self-type,
   type-owner and LSP registries: `struct Int128 {}` and
   `fn toInt128(...)` were accepted (the user function was
   silently shadowed by the builtin), and user
   `impl Int128` methods were unreachable.
9. `--opt` folded an `Int` constant reused as a `UInt64`
   word by its signed value, miscompiling
   `0i128 - 18446744073709551611i128` to 5.
10. An f-string hole containing a character literal or comment
   with a brace (`f"{'}'}"`, `f"{x /* } */}"`) died as
   "unterminated interpolated string".

Established semantics kept: Int128<->UInt128 and negative
float -> UInt128 conversions still wrap modulo 2^128
(closure26/28/29 tests), float patterns are still rejected.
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
src = {n: (ROOT / "src" / f"{n}.rs").read_text()
       for n in ("checker", "parser", "lexer", "yir", "fmt", "lsp")}
check("wide_to_float present", "fn wide_to_float" in src["yir"])
check("num_method_128 present", "fn num_method_128" in src["yir"])
check("num_method_f16 present", "fn num_method_f16" in src["yir"])
check("Float16 assoc consts", 'Type::Float16, "MAX"' in src["checker"]
      and 'Type::Float16, "EPSILON"' in src["checker"])
check("reserved wide types", '"Int128",\n            "UInt128",' in src["checker"])
check("reserved wide builtins", '"toInt128",\n            "toUInt128",' in src["checker"])
check("impl owners wide", '"Int128",\n            "UInt128",' in src["checker"])
check("type_owner_name wide", 'Type::Int128 => Some("Int128".into())' in src["checker"])
check("guess_ty wide owner", 'Type::Int128 => "Int128".to_string()' in src["yir"])
check("dispatch wide owner", 'Type::Int128 => Some("Int128".to_string())' in src["yir"])
check("lexer hole char/comment scan", "in_char" in src["lexer"]
      and "in_block_comment" in src["lexer"])
check("derive primitive wide", '"Int128", "UInt128", "Float", "Float16"' in src["parser"])
check("derive default wide", '"Int128" => Ok(ex(ExprKind::Num(NumValue::Int128(0))' in src["parser"])
check("fmt u128 bound render", "b.value as u128" in src["fmt"])
check("lsp wide types", '"Int128",\n    "UInt128",' in src["lsp"]
      and '"toInt128",' in src["lsp"])
check("exhaustiveness no end+1 overflow", "if end >= max {" in src["checker"])

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure50-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
@derive(Eq, Debug, Default, Clone)
struct W { a: Int128, u: UInt128, f: Float16, o: Option<Int128> }
@derive(Eq, Debug, Clone)
struct R { r: Result<Int128, Float16> }
@derive(Eq, Debug, Clone)
enum E { V(Int128), F(Float16), N }
impl Int128 { fn double(self: Self) -> Int128 { return self + self; } }
impl Float16 { fn twice(self: Self) -> Float16 { return self + self; } }
fn show128(v: Option<Int128>) -> String {
    return match v { Some(x) => to_string(x), None => "none" };
}
fn showu128(v: Option<UInt128>) -> String {
    return match v { Some(x) => to_string(x), None => "none" };
}
fn main() -> Int {
    // conversions: valid values, exact signs
    println(toInt(5i128));
    println(toInt(0i128 - 5i128));
    println(toUInt64(18446744073709551615u128));
    println(toByte(255u128));
    println(toInt8(0i128 - 128i128));
    println(toChar(65u128));
    println(toFloat(0i128 - 1i128) == 0.0 - 1.0);
    println(toFloat(0i128 - 5i128) == 0.0 - 5.0);
    println(toFloat(Int128::MIN) == 0.0 - 170141183460469231731687303715884105728.0);
    println(toFloat(UInt128::MAX) == 340282366920938463463374607431768211456.0);
    println(toFloat32(0i128 - 5i128) == 0.0f32 - 5.0f32);
    println(toFloat16(0i128 - 1i128) == 0.0f16 - 1.0f16);
    println(toFloat16(1180591620717411303424i128).is_infinite());
    println(toFloat16(60000i128) == 60000.0f16);
    // established wrapping conversions kept
    println(toUInt128(0 - 1) == UInt128::MAX);
    println(toInt128(UInt128::MAX) == 0i128 - 1i128);
    // 128 numeric methods
    println(Int128::MAX.wrapping_add(1i128) == Int128::MIN);
    println(Int128::MIN.wrapping_neg() == Int128::MIN);
    println(Int128::MAX.wrapping_mul(2i128));
    println(UInt128::MAX.wrapping_add(1u128));
    println(show128(Int128::MAX.checked_add(1i128)));
    println(show128((5i128).checked_add(6i128)));
    println(show128(Int128::MIN.checked_sub(1i128)));
    println(show128((0i128 - 1i128).checked_mul(Int128::MIN)));
    println(show128(Int128::MIN.checked_mul(0i128 - 1i128)));
    println(show128((7i128).checked_div(0i128)));
    println(show128(Int128::MIN.checked_div(0i128 - 1i128)));
    println(show128(Int128::MIN.checked_rem(0i128 - 1i128)));
    println(show128((7i128).checked_rem(3i128)));
    println(show128(Int128::MIN.checked_neg()));
    println(showu128((0u128).checked_neg()));
    println(showu128((5u128).checked_neg()));
    println(showu128(UInt128::MAX.checked_mul(2u128)));
    println(Int128::MAX.saturating_add(1i128) == Int128::MAX);
    println(Int128::MIN.saturating_sub(1i128) == Int128::MIN);
    println((0i128 - 5i128).saturating_mul(Int128::MAX) == Int128::MIN);
    println(UInt128::MAX.saturating_add(1u128) == UInt128::MAX);
    println((3u128).saturating_sub(5u128));
    println((5i128).min(3i128));
    println((5u128).max(9u128));
    println((0i128 - 5i128).abs());
    println((21i128).double());
    // optimizer: an Int constant reused as a UInt64 word
    // must fold by bit pattern, not signed value
    println(0i128 - 18446744073709551611i128);
    let a: Int128 = 5i128;
    println(a.wrapping_add(0i128) == a);
    println(a.saturating_add(0i128) == a);
    // Float16 methods and associated constants
    let f: Float16 = 0.0f16 - 1.5f16;
    println(f.abs());
    println(f.min(1.0f16));
    println(f.max(1.0f16));
    println(f.is_finite());
    println(f.is_nan());
    println(f.is_infinite());
    println(Float16::NAN.is_nan());
    println(Float16::INFINITY.is_infinite());
    println(Float16::NAN.max(1.5f16));
    println((1.5f16).min(Float16::NAN));
    println((0.0f16 - 0.0f16).abs() == 0.0f16);
    println(1.0f16 / (0.0f16 - 0.0f16).abs());
    println(Float16::MAX == 65504.0f16);
    println(Float16::MIN == 0.0f16 - Float16::MAX);
    println(Float16::EPSILON == 0.0009765625f16);
    println(Float16::MIN_POSITIVE == 0.00006103515625f16);
    println(Float16::NEG_INFINITY < Float16::MIN);
    println((1.5f16).twice());
    // match literal/range/or/tuple patterns on 128 bits
    println(match 5i128 { 5i128 => "five", _ => "other" });
    println(match 0i128 - 5i128 { -5i128 => "neg", _ => "other" });
    println(match UInt128::MAX {
        340282366920938463463374607431768211455u128 => "max", _ => "other" });
    println(match 5i128 { 1i128..=10i128 => "in", _ => "out" });
    println(match 5u128 {
        0u128..=340282366920938463463374607431768211455u128 => "in",
        _ => "out" });
    println(match 5i128 { 1i128 | 5i128 => "hit", _ => "miss" });
    println(match (5i128, 2) { (5i128, _) => "pair", _ => "other" });
    // full-cover exhaustiveness without a wildcard
    println(match 5i128 {
        0i128..=170141183460469231731687303715884105727i128 => "nonneg",
        -170141183460469231731687303715884105728i128..=-1i128 => "neg" });
    println(match UInt128::MAX {
        0u128..=340282366920938463463374607431768211455u128 => "all" });
    // for ranges over 128 bits, including the inclusive top
    var s: Int128 = 0i128;
    for i in 1i128..=4i128 { s += i; }
    println(s);
    var t: UInt128 = 0u128;
    for i in 1u128..4u128 { t += i; }
    println(t);
    var count = 0;
    for i in Int128::MAX - 1i128..=Int128::MAX { count += 1; }
    println(count);
    // derive over wide fields/payloads
    let w = W { a: 5i128, u: 6u128, f: 1.5f16, o: Option::Some(7i128) };
    let r = R { r: Result::Ok(8i128) };
    println(r.eq(&r.clone()));
    println(r.debug());
    println(w.eq(&w.clone()));
    println(w.debug());
    println(W::default().debug());
    println(E::V(5i128).debug());
    println(E::V(5i128).eq(&E::V(5i128)));
    println(E::F(1.5f16).clone().debug());
    println(E::V(9i128).clone().debug());
    // f-string holes: char/byte literals and comments with braces
    let x = 3;
    println(f"{'}'}");
    println(f"{'"'}");
    println(f"{'\u{7d}'}");
    println(f"{b'}'}");
    println(f"{x /* } */ + 1}");
    println(f"{f"{x}"}");
    println(f"{f"{{"}");
    return 0;
}
'''
EXPECTED = [
    "5", "-5", "18446744073709551615", "255", "-128", "A",
    "true", "true", "true", "true", "true", "true", "true", "true",
    "true", "true",
    "true", "true", "-2", "0",
    "none", "11", "none", "none", "none", "none", "none", "none",
    "1", "none", "0", "none", "none",
    "true", "true", "true", "true", "0",
    "3", "9", "5", "42", "-18446744073709551611", "true", "true",
    "1.5", "-1.5", "1", "true", "false", "false", "true", "true",
    "1.5", "1.5", "true", "inf",
    "true", "true", "true", "true", "true", "3",
    "five", "neg", "max", "in", "in", "hit", "pair",
    "nonneg", "all",
    "10", "6", "2",
    "true", "R { r: Ok(8) }", "true",
    "W { a: 5, u: 6, f: 1.5, o: Some(7) }",
    "W { a: 0, u: 0, f: 0, o: None }",
    "V(5)", "true", "F(1.5)", "V(9)",
    "}", '"', "}", "125", "4", "3", "{",
]

PANIC_CASES = [
    ("toInt_2pow64", "println(toInt(18446744073709551616i128));"),
    ("toInt_umax", "println(toInt(UInt128::MAX));"),
    ("toInt_2pow63u", "println(toInt(9223372036854775808u128));"),
    ("toUInt64_neg", "println(toUInt64(0i128 - 1i128));"),
    ("toByte_wrap", "println(toByte(18446744073709551621i128));"),
    ("toInt8_wrap", "println(toInt8(0i128 - 18446744073709551611i128));"),
    ("toChar_wrap", "println(toChar(18446744073709551681i128));"),
    ("toChar_surrogate128", "println(toChar(55296u128));"),
    ("abs_min128", "println(Int128::MIN.abs());"),
]

DIAG_CASES = [
    ("reserved_struct_f16",
     "struct Float16 { x: Int }\nfn main() -> Int { return 0; }\n",
     ["`Float16` is a reserved type name"], 1),
    ("reserved_struct_u128",
     "struct UInt128 { x: Int }\nfn main() -> Int { return 0; }\n",
     ["`UInt128` is a reserved type name"], 1),
    ("redefine_toFloat16",
     "fn toFloat16(x: Int) -> Int { return x; }\n"
     "fn main() -> Int { return 0; }\n",
     ["`toFloat16` is a builtin and cannot be redefined"], 1),
    ("impl_collide_u128",
     "impl UInt128 { fn wrapping_add(self: Self, o: UInt128) -> UInt128 "
     "{ return self; } }\nfn main() -> Int { return 0; }\n",
     ["method `wrapping_add` is a builtin of `UInt128`"], 1),
    ("impl_collide_f16",
     "impl Float16 { fn abs(self: Self) -> Float16 { return self; } }\n"
     "fn main() -> Int { return 0; }\n",
     ["method `abs` is a builtin of `Float16`"], 1),
    ("empty_range_u128",
     "fn main() -> Int { println(match 5u128 { "
     "340282366920938463463374607431768211455u128..=0u128 => \"x\", "
     "_ => \"y\" }); return 0; }\n",
     ["is empty and can never match"], 1),
]

with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    probe = td / "probe.yev"
    probe.write_text(PROBE)
    outputs = {}
    for label, extra in (("plain", []), ("opt", ["--opt"])):
        exe = td / f"probe_{label}"
        r = subprocess.run([str(YEVC), "build", str(probe), "-o", str(exe)]
                           + extra, capture_output=True, text=True, timeout=180)
        check(f"probe builds ({label})", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            continue
        r = subprocess.run([str(exe)], capture_output=True, text=True,
                           timeout=60)
        check(f"probe runs ({label})", r.returncode == 0)
        outputs[label] = r.stdout
        got = r.stdout.splitlines()
        check(f"probe output lines ({label}) {len(got)} == {len(EXPECTED)}",
              len(got) == len(EXPECTED))
        for i, (g, e) in enumerate(zip(got, EXPECTED)):
            check(f"probe line {i} ({label}) {g!r} == {e!r}", g == e)
    if len(outputs) == 2:
        check("opt output == plain output",
              outputs["plain"] == outputs["opt"])
    for cmd in ("emit-asm-aarch64", "emit-asm", "emit-yir"):
        r = subprocess.run([str(YEVC), cmd, str(probe)],
                           capture_output=True, text=True, timeout=180)
        check(f"{cmd} wide probe",
              r.returncode == 0 and "internal error" not in r.stderr
              and "panicked" not in r.stderr)

    for name, body in PANIC_CASES:
        f = td / f"{name}.yev"
        f.write_text(f"fn main() -> Int {{ {body} return 0; }}\n")
        for label, extra in (("plain", []), ("opt", ["--opt"])):
            exe = td / f"{name}_{label}"
            r = subprocess.run([str(YEVC), "build", str(f), "-o", str(exe)]
                               + extra, capture_output=True, text=True,
                               timeout=180)
            check(f"panic {name} builds ({label})", r.returncode == 0)
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                continue
            r = subprocess.run([str(exe)], capture_output=True, text=True,
                               timeout=60)
            want = ("integer overflow" if name == "abs_min128"
                    else "conversion overflow")
            check(f"panic {name} traps ({label})",
                  r.returncode != 0 and want in (r.stdout + r.stderr))

    for name, src_text, must, lines in DIAG_CASES:
        f = td / f"{name}.yev"
        f.write_text(src_text)
        r = subprocess.run([str(YEVC), "check", str(f)],
                           capture_output=True, text=True, timeout=60)
        out = r.stdout + r.stderr
        check(f"diag {name} rejected", r.returncode != 0)
        for m in must:
            check(f"diag {name} contains {m!r}", m in out)
        errs = [ln for ln in out.splitlines() if "error[" in ln]
        check(f"diag {name} has {lines} error line(s)", len(errs) == lines)

    # formatter: f-string hole with a brace char + trailing
    # comment survives, and formatting is idempotent.
    fmt_src = td / "fmt_probe.yev"
    fmt_src.write_text(
        'fn main() -> Int {\n'
        '    println(f"{\'}\'}"); // keep me\n'
        '    println(f"{1 /* } */ + 2}");\n'
        '    return 0;\n'
        '}\n')
    r = subprocess.run([str(YEVC), "fmt", str(fmt_src)],
                       capture_output=True, text=True, timeout=60)
    check("fmt f-string hole ok", r.returncode == 0)
    check("fmt keeps trailing comment", "keep me" in r.stdout)
    check("fmt keeps hole char", "'}'" in r.stdout)
    fmt2 = td / "fmt_probe2.yev"
    fmt2.write_text(r.stdout)
    r2 = subprocess.run([str(YEVC), "fmt", str(fmt2)],
                        capture_output=True, text=True, timeout=60)
    check("fmt idempotent", r2.returncode == 0 and r2.stdout == r.stdout)

print(f"{'FAIL' if fails else 'PASS'} closure50-a "
      f"({len(fails)} failures)")
sys.exit(1 if fails else 0)
