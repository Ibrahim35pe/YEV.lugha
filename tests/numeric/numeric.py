#!/usr/bin/env python3
"""Numeric types wave: the full scalar family (Int8/Int16/Int32/
Int=Int64, Byte=UInt8/UInt16/UInt32/UInt64, Float32/Float=Float64,
Char) with suffixed literals, char/byte literals, checked
arithmetic, checked explicit conversions, wrapping/saturating/
checked methods, associated constants, match/for integration, and
use in structs/enums/List/generics/closures/channels.

Every valid program is compiled and RUN with the real `yevc run`
(native code through YEV's own assembler/linker); invalid programs
must be rejected by `yevc check` with the named error code and
message fragment; overflow programs must panic at runtime with the
named message. The optimizer path (`build --opt`), the disassembler
round-trip, the formatter round-trip, the cc-linker path and
AArch64 assembly emission are checked too. Requires
target/debug/yevc (cargo build first).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")

PASS = 0
TIMEOUT = 30


def run_yev(td, name, src, expect_lines):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=TIMEOUT)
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
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True, timeout=TIMEOUT)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly accepted\n{out}"
    assert code in out, f"{name}: expected {code} in:\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] reject {name} ({code})")


def run_panic(td, name, src, fragment):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=TIMEOUT)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly succeeded\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] panic {name} (exit {r.returncode})")


def main_wrap(body):
    return "fn main() -> Int {\n" + body + "\n    return 0;\n}\n"


VALID = [
    # ---- literals: every type, suffixes, radixes, underscores ----
    ("literals_all_types", main_wrap("""
    println(127i8);
    println(-128i8);
    println(32767i16);
    println(-32768i16);
    println(2147483647i32);
    println(-2147483648i32);
    println(9223372036854775807i64);
    println(-9223372036854775808);
    println(-9223372036854775808i64);
    println(255u8);
    println(65535u16);
    println(4294967295u32);
    println(18446744073709551615u64);
    println(1.5f32);
    println(2f32);
    println(1e3f32);
    println(2.5f64);
    println(0xFFu8);
    println(0b1010u32);
    println(0o17i16);
    println(0x7Fi8);
    println(1_000_000u64);
    println(1_000i32);
"""), ["127", "-128", "32767", "-32768", "2147483647", "-2147483648",
       "9223372036854775807", "-9223372036854775808", "-9223372036854775808",
       "255", "65535", "4294967295", "18446744073709551615", "1.5", "2",
       "1000", "2.5", "255", "10", "15", "127", "1000000", "1000"]),

    ("char_byte_literals", main_wrap(r"""
    println('a');
    println('é');
    println('\n' == '\u{A}');
    println('\u{1F600}');
    println('\'' );
    println('\\');
    println(b'A');
    println(b'\x41');
    println(b'\n');
    println(toInt('a'));
    println(toChar(233));
    println("Aé");
    println(f"c={'x'}");
"""), ["a", "é", "true", "\U0001F600", "'", "\\", "65", "65", "10",
       "97", "é", "Aé", "c=x"]),

    ("aliases", main_wrap("""
    let a: Int64 = 5i64;
    let b: UInt8 = 6u8;
    let c: Float64 = 1.25f64;
    let d: Byte = b;
    println(a);
    println(d);
    println(c);
    println(UInt8::MAX);
    println(Int64::MIN);
"""), ["5", "6", "1.25", "255", "-9223372036854775808"]),

    ("associated_constants", main_wrap("""
    println(Int8::MIN);
    println(Int8::MAX);
    println(Int16::MAX);
    println(Int32::MIN);
    println(Int::MAX);
    println(Byte::MIN);
    println(UInt16::MAX);
    println(UInt32::MAX);
    println(UInt64::MAX);
    println(Float32::MAX > 3.4e38f32);
    println(Float32::INFINITY);
    println(Float32::NEG_INFINITY);
    println(Float32::NAN.is_nan());
    println(Float::INFINITY);
    println(Char::MIN == '\\0');
    println(toInt(Char::MAX));
"""), ["-128", "127", "32767", "-2147483648", "9223372036854775807",
       "0", "65535", "4294967295", "18446744073709551615", "true",
       "inf", "-inf", "true", "inf", "true", "1114111"]),

    # ---- arithmetic / comparison / bitwise per width ----
    ("arithmetic_widths", main_wrap("""
    println(100i8 + 27i8);
    println(-100i16 - 27i16);
    println(1000i32 * 1000i32);
    println(200u8 - 100u8);
    println(60000u16 + 5535u16);
    println(4000000000u32 + 294967295u32);
    println(18446744073709551615u64 - 1u64);
    println(10u32 / 3u32);
    println(10u32 % 3u32);
    println(-10i32 / 3i32);
    println(-10i32 % 3i32);
    println(18446744073709551615u64 / 3u64);
    println(18446744073709551615u64 % 10u64);
    println(1.5f32 + 2.25f32);
    println(5.5f32 % 2.0f32);
    println(1.0f32 / 0.0f32);
    println(0.1f32 + 0.2f32 == 0.3f32);
"""), ["127", "-127", "1000000", "100", "65535", "4294967295",
       "18446744073709551614", "3", "1", "-3", "-1",
       "6148914691236517205", "5", "3.75", "1.5", "inf", "true"]),

    ("comparisons_bitwise_shifts", main_wrap("""
    println(3i32 < 4i32);
    println(-1i32 < 1i32);
    println(18446744073709551615u64 > 9223372036854775807u64);
    println(255u8 >= 255u8);
    println('a' < 'b');
    println('é' > 'z');
    println(0xF0u8 & 0x3Cu8);
    println(0xF0u8 | 0x0Fu8);
    println(0xFFu8 ^ 0x0Fu8);
    println(~0u8);
    println(~5i32);
    println(1u32 << 31u32);
    println(255u8 >> 4u8);
    println(-128i8 >> 2i8);
    println(64u8 << 1u8);
    println(1i8 << 6i8);
    println(Float32::NAN == Float32::NAN);
    println(Float32::NAN != Float32::NAN);
    println(Float32::NAN < 1.0f32);
"""), ["true", "true", "true", "true", "true", "true", "48", "255",
       "240", "255", "-6", "2147483648", "15", "-32", "128", "64",
       "false", "true", "false"]),

    ("compound_assignment", main_wrap("""
    var n: Int32 = 10i32;
    n *= 4i32;
    n -= 2i32;
    n += 1i32;
    println(n);
    var u: UInt64 = 18446744073709551614u64;
    u += 1u64;
    println(u);
    var f: Float32 = 1.5f32;
    f *= 2.0f32;
    println(f);
"""), ["39", "18446744073709551615", "3"]),

    # ---- explicit checked conversions ----
    ("conversions_ok", main_wrap("""
    println(toInt32(7));
    println(toInt(7i32));
    println(toByte(255));
    println(toUInt64(255u8));
    println(toInt(-5i8));
    println(toUInt32(4294967295u64));
    println(toFloat32(3));
    println(toFloat(1.5f32));
    println(toFloat32(1.5));
    println(toInt(2.9));
    println(toInt(-2.9));
    println(toByte(255.9));
    println(toInt32(2.9f32));
    println(toUInt64(18446744073709549568.0));
    println(toFloat(18446744073709551615u64));
    println(toChar(65));
    println(toInt('é'));
    println(toByte('a'));
    println(toInt32(5i32));
    println(toFloat32(16777217));
"""), ["7", "7", "255", "255", "-5", "4294967295", "3", "1.5", "1.5",
       "2", "-2", "255", "2", "18446744073709549568",
       "1.844674e19", "A", "233", "97", "5", "16777216"]),

    # ---- wrapping / saturating / checked / abs / min / max ----
    ("wrapping_saturating_checked", main_wrap("""
    println(200u8.wrapping_add(100u8));
    println(0u8.wrapping_sub(1u8));
    println(16u8.wrapping_mul(16u8));
    println(1u8.wrapping_neg());
    println(127i8.wrapping_add(1i8));
    println(200u8.saturating_add(100u8));
    println(0u8.saturating_sub(1u8));
    println((-128i8).saturating_sub(1i8));
    println(100u8.saturating_mul(3u8));
    match 100u8.checked_add(100u8) {
        Some(v) => println(v),
        None => println("none"),
    };
    match 200u8.checked_add(100u8) {
        Some(v) => println(v),
        None => println("none"),
    };
    match 5u8.checked_div(0u8) {
        Some(v) => println(v),
        None => println("none"),
    };
    match (-128i8).checked_neg() {
        Some(v) => println(v),
        None => println("none"),
    };
    match 18446744073709551615u64.checked_mul(2u64) {
        Some(v) => println(v),
        None => println("none"),
    };
    println((-5i32).abs());
    println((-1.5f32).abs());
    println(3u32.min(7u32));
    println(3u32.max(7u32));
    println(Float32::NAN.max(1.5f32));
    println(1.5f32.min(Float32::NAN));
    println('a'.max('z'));
    println(1.5f32.is_finite());
    println(Float32::INFINITY.is_infinite());
    println(Float::NAN.is_nan());
"""), ["44", "255", "0", "255", "-128", "255", "0", "-128", "255",
       "200", "none", "none", "none", "none", "5", "1.5", "3", "7",
       "1.5", "1.5", "z", "true", "true", "true"]),

    # ---- printing / to_string / f-strings ----
    ("printing", main_wrap("""
    println(18446744073709551615u64);
    print(255u8);
    print('!');
    println("");
    println(to_string(18446744073709551615u64));
    println(to_string(-128i8));
    println(to_string(1.5f32));
    println(to_string('é'));
    let s: String = f"i={40i32} u={18446744073709551615u64} f={1.5f32} c={'x'} b={true}";
    println(s);
    eprintln(18446744073709551615u64);
    println("done");
"""), ["18446744073709551615", "255!", "18446744073709551615", "-128",
       "1.5", "é", "i=40 u=18446744073709551615 f=1.5 c=x b=true", "done"]),

    # ---- integration: struct/enum/List/generics/closure/impl ----
    ("integration", """
struct Sensor {
    id: UInt32,
    temp: Float32,
    code: Char,
    raw: Byte,
}

enum Reading {
    Ok(Float32),
    Err(UInt32),
}

fn max_of<T>(a: T, b: T) -> T {
    if a > b {
        return a;
    }
    return b;
}

impl UInt32 {
    fn double(self: Self) -> UInt32 {
        return self + self;
    }
}

interface Named {
    fn label(self: Self) -> String;
}

impl Named for Char {
    fn label(self: Self) -> String {
        return to_string(self);
    }
}

@derive(Debug, Eq, Clone, Default)
struct Packet {
    seq: UInt64,
    kind: Byte,
    flag: Char,
    ratio: Float32,
    delta: Int16,
}

fn main() -> Int {
    let s: Sensor = Sensor { id: 7u32, temp: 21.5f32, code: 'x', raw: 200u8 };
    println(s.id);
    println(s.temp);
    println(s.code);
    println(s.raw);
    let r: Reading = Reading::Ok(0.5f32);
    match r {
        Ok(v) => println(v),
        Err(e) => println(e),
    };
    let xs: List<UInt64> = [1u64, 18446744073709551615u64, 3u64];
    println(xs[1]);
    println(xs.contains(3u64));
    let cs: List<Char> = ['a', 'b'];
    println(cs.contains('b'));
    println(max_of(3u64, 9u64));
    println(max_of(1.5f32, 2.5f32));
    println(max_of('a', 'z'));
    let f = |x: Int32| -> Int32 { x * 3i32 };
    println(f(14i32));
    println(21u32.double());
    println('q'.label());
    let p: Packet = Packet { seq: 5u64, kind: 2u8, flag: 'f', ratio: 0.25f32, delta: -3i16 };
    println(p.debug());
    println(p.eq(&p));
    let d: Packet = Packet::default();
    println(d.seq);
    println(d.flag == '\\0');
    let pair: (Int32, Char) = (9i32, 'p');
    println(pair.0);
    println(pair.1);
    let maybe: Option<Float32> = Option::Some(2.5f32);
    match maybe {
        Some(x) => println(x),
        None => println("none"),
    };
    return 0;
}
""", ["7", "21.5", "x", "200", "0.5", "18446744073709551615", "true",
      "true", "9", "2.5", "z", "42", "42", "q",
      "Packet { seq: 5, kind: 2, flag: f, ratio: 0.25, delta: -3 }",
      "true", "0", "true", "9", "p", "2.5"]),

    ("match_and_for", main_wrap("""
    var total: UInt32 = 0u32;
    for i in 1u32..=5u32 {
        total += i;
    }
    println(total);
    var count: Byte = 0u8;
    for i in 250u8..=255u8 {
        count += 1u8;
    }
    println(count);
    let v: Byte = 7u8;
    match v {
        0u8 => println("zero"),
        1..=10 => println("small"),
        _ => println("big"),
    };
    let w: Byte = 200u8;
    match w {
        0..=127 => println("low"),
        128..=255 => println("high"),
    };
    match 'b' {
        'a' => println("a"),
        'b' | 'c' => println("bc"),
        _ => println("other"),
    };
    match -5i32 {
        -10..=-1 => println("neg"),
        _ => println("other"),
    };
"""), ["15", "6", "small", "high", "bc", "neg"]),

    ("channels_spawn", main_wrap("""
    let ch: Channel<Float32> = channel(4);
    let task = spawn(|| -> Int {
        ch.send(6.5f32);
        return 7;
    });
    match ch.recv() {
        Some(v) => println(v),
        None => println("none"),
    };
    println(task.join());
    let big: Channel<UInt64> = channel(2);
    big.send(18446744073709551615u64);
    match big.recv() {
        Some(v) => println(v),
        None => println("none"),
    };
    let chars: Channel<Char> = channel(2);
    chars.send('z');
    match chars.recv() {
        Some(v) => println(v),
        None => println("none"),
    };
"""), ["6.5", "7", "18446744073709551615", "z"]),

    ("const_decls", """
const LIMIT: UInt32 = 100u32;
const PI32: Float32 = 3.25f32;
const CODE: Char = 'k';

fn main() -> Int {
    println(LIMIT);
    println(PI32);
    println(CODE);
    return 0;
}
""", ["100", "3.25", "k"]),

    # ---- outside-developer trial: checksum + sensor packet ----
    ("outside_developer_trial", """
struct Sample {
    seq: UInt32,
    celsius: Float32,
    tag: Char,
}

fn checksum(data: List<Byte>) -> UInt32 {
    var hash: UInt32 = 2166136261u32;
    for i in 0..data.len() {
        hash = hash ^ toUInt32(data[i]);
        hash = hash.wrapping_mul(16777619u32);
    }
    return hash;
}

fn parse_byte(text: String, at: Int) -> Option<Byte> {
    let code: Int = text.byte_at(at);
    if code < 48 || code > 57 {
        return Option::None;
    }
    return Option::Some(toByte(code - 48));
}

fn main() -> Int {
    let payload: List<Byte> = [b'Y', b'E', b'V', 0u8, 255u8];
    println(checksum(payload));
    match parse_byte("a7", 1) {
        Some(d) => println(d),
        None => println("bad"),
    };
    match parse_byte("a7", 0) {
        Some(d) => println(d),
        None => println("bad"),
    };
    let samples: List<Sample> = [
        Sample { seq: 1u32, celsius: 20.5f32, tag: 'a' },
        Sample { seq: 2u32, celsius: 22.0f32, tag: 'b' },
    ];
    var sum: Float32 = 0.0f32;
    for i in 0..samples.len() {
        sum += samples[i].celsius;
    }
    println(sum / toFloat32(samples.len()));
    match 250u8.checked_add(10u8) {
        Some(v) => println(v),
        None => println("overflow handled"),
    };
    return 0;
}
""", ["1186308230", "7", "bad", "21.25", "overflow handled"]),
]

REJECT = [
    ("implicit_narrowing", main_wrap("    let x: Int32 = 5;"),
     "E102", "expected Int32, found Int"),
    ("implicit_widening", main_wrap("    let x: Int = 5i32;"),
     "E102", "expected Int, found Int32"),
    ("mixed_add", main_wrap("    println(1i32 + 2);"),
     "E102", "no implicit numeric conversions"),
    ("mixed_cmp", main_wrap("    println(1u64 < 2);"),
     "E102", "cannot compare UInt64 with Int"),
    ("mixed_float", main_wrap("    println(1.5f32 + 1.5);"),
     "E102", "no implicit numeric conversions"),
    ("unsigned_neg", main_wrap("    println(-1u32);"),
     "E102", "cannot negate UInt32"),
    ("char_arith", main_wrap("    println('a' + 'b');"),
     "E102", "operator `+` not defined for Char"),
    ("bool_conversion", main_wrap("    println(toInt32(true));"),
     "E102", "cannot convert Bool to Int32"),
    ("string_conversion", main_wrap('    println(toInt32("5"));'),
     "E102", "cannot convert String to Int32"),
    ("char_to_float", main_wrap("    println(toFloat('a'));"),
     "E102", "cannot convert Char to Float"),
    ("suffix_range", main_wrap("    println(256u8);"),
     "E001", "out of range for Byte"),
    ("suffix_range_signed", main_wrap("    println(128i8);"),
     "E001", "out of range for Int8"),
    ("bad_suffix", main_wrap("    println(5i33);"),
     "E001", "invalid suffix `i33`"),
    ("int_suffix_on_float", main_wrap("    println(1.5i32);"),
     "E001", "integer suffix `i32` on float literal"),
    ("float_overflow_literal", main_wrap("    println(1e40f32);"),
     "E001", "out of range"),
    ("char_empty", main_wrap("    println('');"),
     "E001", "empty character literal"),
    ("char_multi", main_wrap("    println('ab');"),
     "E001", "exactly one character"),
    ("byte_non_ascii", main_wrap("    println(b'é');"),
     "E001", "byte literal must be ASCII"),
    ("char_surrogate_escape", main_wrap(r"    println('\u{D800}');"),
     "E001", "not a valid Unicode scalar"),
    ("pattern_type_mismatch", main_wrap(
        "    let v: Byte = 7u8;\n    match v { 1i32 => println(1), _ => println(2) };"),
     "E102", "pattern type Int32 does not match scrutinee Byte"),
    ("range_pattern_empty", main_wrap(
        "    let v: Int32 = 7i32;\n    match v { 10..=1 => println(1), _ => println(2) };"),
     "E102", "is empty and can never match"),
    ("assign_narrowing", main_wrap("    var x: Byte = 1u8;\n    x = 300;"),
     "E102", "expected Byte, found Int"),
    ("float_assign_int_literal", main_wrap("    let f: Float32 = 1.5;"),
     "E102", "expected Float32, found Float"),
    ("bitwise_float", main_wrap("    println(1.5f32 & 2.5f32);"),
     "E102", "needs integer operands"),
    ("shift_mixed", main_wrap("    println(1u32 << 2);"),
     "E102", "no implicit numeric conversions"),
    ("assoc_unknown", main_wrap("    println(Int32::FOO);"),
     "E101", "unknown name `Int32::FOO`"),
    ("method_wrong_receiver", main_wrap("    println(true.wrapping_add(true));"),
     "E101", "Bool has no method `wrapping_add`"),
    ("redefine_builtin_method", """
impl UInt32 {
    fn wrapping_add(self: Self, other: UInt32) -> UInt32 {
        return self;
    }
}
fn main() -> Int {
    return 0;
}
""", "E101", "cannot be redefined"),
    ("reserved_type_name", """
struct Int32 {
    x: Int,
}
fn main() -> Int {
    return 0;
}
""", "E101", "reserved type name"),
]

PANIC = [
    ("add_overflow_i32", main_wrap("    println(2147483647i32 + 1i32);"),
     "integer overflow"),
    ("add_overflow_u64", main_wrap("    println(18446744073709551615u64 + 1u64);"),
     "integer overflow"),
    ("sub_underflow_u8", main_wrap("    println(0u8 - 1u8);"),
     "integer overflow"),
    ("mul_overflow_u32", main_wrap("    println(65536u32 * 65536u32);"),
     "integer overflow"),
    ("mul_overflow_i64", main_wrap("    println(9223372036854775807 * 2);"),
     "integer overflow"),
    ("div_zero_u32", main_wrap("    println(1u32 / 0u32);"),
     "division by zero"),
    ("mod_zero_i16", main_wrap("    println(1i16 % 0i16);"),
     "division by zero"),
    ("div_min_neg_one", main_wrap("    println(-128i8 / -1i8);"),
     "integer overflow"),
    ("neg_min", main_wrap("    var x: Int8 = -128i8;\n    println(-x);"),
     "integer overflow"),
    ("shift_too_big", main_wrap("    println(1u8 << 8u8);"),
     "shift amount out of range"),
    ("shift_negative", main_wrap("    println(1i32 << -1i32);"),
     "shift amount out of range"),
    ("conv_overflow_byte", main_wrap("    println(toByte(256));"),
     "conversion overflow"),
    ("conv_negative_unsigned", main_wrap("    println(toUInt64(-1));"),
     "conversion overflow"),
    ("conv_nan_to_int", main_wrap("    println(toInt(Float::NAN));"),
     "conversion overflow"),
    ("conv_inf_to_int32", main_wrap("    println(toInt32(Float32::INFINITY));"),
     "conversion overflow"),
    ("conv_float_out_of_range", main_wrap("    println(toByte(256.0));"),
     "conversion overflow"),
    ("conv_char_surrogate", main_wrap("    println(toChar(55296));"),
     "conversion overflow"),
    ("conv_char_too_big", main_wrap("    println(toChar(1114112));"),
     "conversion overflow"),
    ("abs_min", main_wrap("    println((-128i8).abs());"),
     "integer overflow"),
]


def optimizer_and_tooling(td):
    """--opt build must not fold trapping operations away, the
    disassembler must round-trip the SS instructions, fmt must
    round-trip suffixed/char literals, the cc linker path must
    link the unsigned helpers, and AArch64 emission must contain
    the Float32/unsigned forms."""
    global PASS
    src = main_wrap("""
    var x: Int32 = 2147483647i32;
    var y: Int32 = x + 1i32;
    println(y);
""")
    path = os.path.join(td, "opt_trap.yev")
    with open(path, "w") as f:
        f.write(src)
    binary = os.path.join(td, "opt_trap_bin")
    r = subprocess.run([YEVC, "build", path, "-o", binary, "--opt"],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"opt build failed\n{r.stdout}\n{r.stderr}"
    r = subprocess.run([binary], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode != 0 and "integer overflow" in (r.stdout + r.stderr), \
        f"optimizer folded a trapping add: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    PASS += 1
    print("[ok] optimizer keeps trapping arithmetic")

    src = main_wrap("""
    println(1.5f32 + 2.25f32);
    println(18446744073709551615u64 / 3u64);
    println(toInt32(2.9f32));
    println(toFloat32(7));
""")
    path = os.path.join(td, "tooling.yev")
    with open(path, "w") as f:
        f.write(src)
    binary = os.path.join(td, "tooling_bin")
    r = subprocess.run([YEVC, "build", path, "-o", binary, "--opt"],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"tooling build failed\n{r.stdout}\n{r.stderr}"
    r = subprocess.run([binary], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.stdout.splitlines() == ["3.75", "6148914691236517205", "2", "7"], \
        f"opt binary output {r.stdout!r} {r.stderr!r}"
    PASS += 1
    print("[ok] optimizer numeric program")

    r = subprocess.run([YEVC, "disasm", binary, "--check"],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0 and "round-trip ok" in (r.stdout + r.stderr), \
        f"disasm round-trip failed\n{r.stdout[-2000:]}\n{r.stderr}"
    PASS += 1
    print("[ok] disasm round-trip (SS instructions)")

    cc_binary = os.path.join(td, "tooling_cc_bin")
    r = subprocess.run([YEVC, "build", path, "-o", cc_binary, "--linker=cc"],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"cc build failed\n{r.stdout}\n{r.stderr}"
    r = subprocess.run([cc_binary], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.stdout.splitlines() == ["3.75", "6148914691236517205", "2", "7"], \
        f"cc binary output {r.stdout!r} {r.stderr!r}"
    PASS += 1
    print("[ok] cc linker numeric program")

    r = subprocess.run([YEVC, "fmt", path], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"fmt failed\n{r.stdout}\n{r.stderr}"
    fmt_path = os.path.join(td, "tooling_fmt.yev")
    with open(fmt_path, "w") as f:
        f.write(r.stdout)
    r2 = subprocess.run([YEVC, "fmt", fmt_path], capture_output=True, text=True, timeout=TIMEOUT)
    assert r2.stdout == r.stdout, "fmt not idempotent on numeric literals"
    r3 = subprocess.run([YEVC, "run", fmt_path], capture_output=True, text=True, timeout=TIMEOUT)
    assert r3.stdout.splitlines() == ["3.75", "6148914691236517205", "2", "7"], \
        f"formatted program output {r3.stdout!r} {r3.stderr!r}"
    PASS += 1
    print("[ok] fmt round-trip numeric literals")

    r = subprocess.run([YEVC, "emit-asm-aarch64", path],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"aarch64 emit failed\n{r.stdout}\n{r.stderr}"
    for needle in ("fadd s0, s0, s1", "udiv", "fcvt"):
        assert needle in r.stdout, f"aarch64 asm missing {needle!r}"
    PASS += 1
    print("[ok] aarch64 emission (Float32/unsigned)")


def main():
    if not os.path.isfile(YEVC):
        print(f"missing {YEVC}; run `cargo build` first", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as td:
        for name, src, expected in VALID:
            run_yev(td, name, src, expected)
        for name, src, code, fragment in REJECT:
            check_reject(td, name, src, code, fragment)
        for name, src, fragment in PANIC:
            run_panic(td, name, src, fragment)
        optimizer_and_tooling(td)
    print(f"NUMERIC PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
