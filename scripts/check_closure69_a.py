#!/usr/bin/env python3
r"""Closure69-a: raw string literals end to end.

Base gap (verified): `r"a\nb"` did not parse (E002);
the only string forms were plain "..." (escapes, one
line), f"...{expr}..." interpolation, and char/byte
literals. This batch adds Rust-style raw strings:

  r"..."        every character literal, no escapes,
                no interpolation; newlines allowed
  r#"..."#      `#` delimiters so content may contain
  r##"..."##    quotes (and `"#` with two hashes, ...)

The literal ends at the first `"` followed by exactly
the opening number of `#`s; CRLF normalizes to LF.
Type is plain String everywhere a string literal is
allowed (expression, pattern, const, default argument,
annotation argument, import path) because Stage 0 lexes
it to Tok::Str and the self-hosted tools to K_STRING.
Raw interpolated strings (rf"..." / fr"...") are NOT
supported and are diagnosed E001 with guidance, as are
unterminated/mismatched delimiters and `r#` / `f#`
without a following quote. The formatter preserves the
raw form of expression/pattern literals and never wraps
or reindents raw content lines.

Probes: Stage 0 vs self-hosted parser/checker/compiler
identical stdout (Arabic, backslashes, embedded quotes,
Windows paths, regex, multiline, f-string holes holding
raw literals, macro/meta content, CRLF), negatives
rejected by all four tools, formatter round-trip +
idempotence, import/annotation raw arguments, and the
standalone self-hosted lexer. Sequential only.
Stale-yevc gate as in check_closure68_a.py. Honest
remainders are in docs/closure69-a.md.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=900, inp=None):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          input=inp)


for tool in ("parser", "checker", "compiler", "lexer"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} Closure69-a markers",
          text.count("Closure69-a") >= 3
          and "fn raw_string_hashes(" in text
          and "fn raw_string_end(" in text)

# ---- stale-yevc gate ---------------------------------
YEVC = os.environ.get("YEVC", "")
if not YEVC or not pathlib.Path(YEVC).is_file():
    cand = ROOT / "target" / "release" / "yevc"
    stale = not cand.is_file()
    if not stale:
        built = cand.stat().st_mtime
        sources = list((ROOT / "src").rglob("*.rs"))
        sources.append(ROOT / "Cargo.toml")
        stale = any(p.stat().st_mtime > built
                    for p in sources)
    if stale:
        cargo = shutil.which("cargo") or str(
            pathlib.Path.home() / ".cargo" / "bin"
            / "cargo")
        print("building fresh release yevc "
              "(stale-yevc gate)")
        env = dict(os.environ, CARGO_BUILD_JOBS="2")
        r = subprocess.run(
            [cargo, "build", "--release"],
            capture_output=True, text=True,
            timeout=1800, env=env, cwd=ROOT)
        check("fresh release yevc builds",
              r.returncode == 0, r.stdout + r.stderr)
    YEVC = str(cand)
if not pathlib.Path(YEVC).is_file():
    print("FAIL - yevc not built")
    sys.exit(1)

EXPECTED_EXAMPLE = (
    "C:\\Users\\ibrahim\\Documents\\file.txt\n"
    "^\\d{3}-\\w+$\n"
    'she said "سلام" \\o/\n'
    'hash "# inside\n'
    "line one\n"
    "line two \\n is not an escape here\n"
    "interp } done\n"
    "4\n"
    "true\n"
    "pattern matched\n"
    "hi yev!\n"
    "7\n")

# Parity probes: Stage 0 stdout == self-host-compiled
# stdout == expected where given.
PARITY = [
    ("basic_backslash", r'''fn main() -> Int {
    let s: String = r"a\nb";
    println(s);
    println(s.len());
    println(s == "a\\nb");
    println(r"C:\Users\ibrahim\file.txt");
    println(r"^\d{3}-\w+$");
    println(r"trailing\");
    println(r"trailing\".len());
    println(r"");
    println(r"".len());
    println(r"\u{41}\t\{x\}");
    return 0; }
''', "a\\nb\n4\ntrue\nC:\\Users\\ibrahim\\file.txt\n"
     "^\\d{3}-\\w+$\ntrailing\\\n9\n\n0\n"
     "\\u{41}\\t\\{x\\}\n"),
    ("hashes_quotes", r'''fn main() -> Int {
    println(r#"she said "hi""#);
    println(r##"contains "# inside"##);
    println(r###"a "## b "###);
    println(r#"""#);
    println(r#""#);
    println(r####"deep "### still inside"####);
    return 0; }
''', 'she said "hi"\ncontains "# inside\n'
     'a "## b \n"\n\ndeep "### still inside\n'),
    ("multiline_arabic", '''fn main() -> Int {
    let text: String = r"السلام عليكم
سطر ثانٍ \\n ليس هروبًا {قوس} // ليس تعليقًا
/* ولا هذا */ ; نهاية";
    println(text);
    println(text == "السلام عليكم\\nسطر ثانٍ \\\\n ليس هروبًا {قوس} // ليس تعليقًا\\n/* ولا هذا */ ; نهاية");
    return 0; }
''', "السلام عليكم\n"
     "سطر ثانٍ \\n ليس هروبًا {قوس} // ليس تعليقًا\n"
     "/* ولا هذا */ ; نهاية\ntrue\n"),
    ("fstring_holes", r'''macro twice(x) => x + x;
fn main() -> Int {
    println(f"brace {r#"}"#} done");
    println(f"path {r"C:\tmp"} end");
    println(f"{{literal}} {r"a\b"}");
    let n: Int = 42;
    println(r"value=" + to_string(n));
    println(f"{r#"quoted "x" inside"#}");
    println(f"{r#"twice!(9)"#}");
    println(twice!(2));
    return 0; }
''', "brace } done\npath C:\\tmp end\n"
     "{literal} a\\b\nvalue=42\n"
     'quoted "x" inside\ntwice!(9)\n4\n'),
    ("positions", r'''const PATTERN: String = r"\d+\.\d+";
fn greet(name: String, punct: String = r"!") -> String {
    return "hi " + name + punct;
}
struct Cfg { path: String, sep: String }
fn main() -> Int {
    println(PATTERN);
    println(greet("yev"));
    println(greet("yev", r"?!"));
    let cfg = Cfg { path: r"C:\data", sep: r"\" };
    println(cfg.path + cfg.sep + "x");
    var xs: List<String> = [r"a\b", r#"c"d"#, "plain"];
    println(xs[0] + "|" + xs[1] + "|" + xs[2]);
    let first: String = xs[0];
    match first {
        r"a\b" => println("arm raw"),
        _ => println("arm other")
    };
    if xs[1] == r#"c"d"# { println("eq raw"); }
    let r: String = r"r is still a name";
    println(r);
    return 0; }
''', None),
    ("meta_content", r'''macro twice(x) => x + x;
@derive(Eq)
struct P { x: Int }
fn main() -> Int {
    let s: String = r#"@derive(Eq) twice!(9) "quoted" \path"#;
    println(s);
    println(twice!(21));
    println(P { x: 1 }.eq(&P { x: 1 }));
    return 0; }
''', '@derive(Eq) twice!(9) "quoted" \\path\n42\ntrue\n'),
    ("contract_raw", r'''fn f(s: String) -> Int
    requires s.len() > 0
    ensures result >= 0 {
    return s.len();
}
fn main() -> Int {
    println(f(r"a;b}c"));
    return 0; }
''', "5\n"),
]

NEGATIVE = [
    ("unterminated_plain", 'fn main() -> Int {\n'
     '    let s = r"abc;\n    return 0; }\n',
     "unterminated raw string"),
    ("unterminated_hash", 'fn main() -> Int {\n'
     '    let s = r#"abc";\n    return 0; }\n',
     "unterminated raw string"),
    ("mismatched_hashes", 'fn main() -> Int {\n'
     '    let s = r##"abc"#;\n    return 0; }\n',
     "unterminated raw string"),
    ("unterminated_multiline", 'fn main() -> Int {\n'
     '    let s = r"abc\ndef;\n    return 0; }\n',
     "unterminated raw string"),
    ("delimiter_no_quote", 'fn main() -> Int {\n'
     '    let s = r#x;\n    return 0; }\n',
     "raw string delimiter"),
    ("raw_fstring_rf", 'fn main() -> Int {\n'
     '    let x = 1;\n'
     '    println(rf"a{x}");\n    return 0; }\n',
     "raw interpolated strings"),
    ("raw_fstring_fr", 'fn main() -> Int {\n'
     '    let x = 1;\n'
     '    println(fr"a{x}");\n    return 0; }\n',
     "raw interpolated strings"),
    ("fstring_hashes", 'fn main() -> Int {\n'
     '    println(f#"a"#);\n    return 0; }\n',
     "do not take `#` delimiters"),
    ("stray_hash", 'fn main() -> Int {\n'
     '    let s = r#"a"##;\n    return 0; }\n',
     "E001"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    example = ROOT / "examples" / "closure69_a.yev"
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("example" + label.replace("-", "_"))
        r = run([YEVC, "build", str(example),
                 "-o", str(exe)] + opt)
        check(f"example builds {label}",
              r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm",
                 "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)

    # Formatter: raw form preserved, content lines
    # verbatim, idempotent, semantics unchanged.
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    check("fmt preserves raw forms",
          'r"C:\\Users\\ibrahim\\Documents\\file.txt"'
          in r.stdout
          and 'r#"she said "سلام" \\o/"#' in r.stdout
          and "line two \\n is not an escape here"
          in r.stdout
          and 'r"a\\nb" => println' in r.stdout,
          r.stdout)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)",
          r2.stdout == r.stdout, r2.stdout + r2.stderr)
    exe = tmp / "fmt_example"
    r3 = run([YEVC, "build", str(formatted),
              "-o", str(exe)])
    out = run([str(exe)]).stdout \
        if r3.returncode == 0 else "<build failed>"
    check("fmt example output unchanged",
          out == EXPECTED_EXAMPLE, out + r3.stderr)

    # Long line: operators/commas/dots/comment markers
    # inside raw content must not become wrap points.
    long_src = (
        "fn main() -> Int {\n"
        "    println(r#\"alpha + beta, gamma.delta // x "
        "/* y */ (one, two) | pipe {brace} and more text "
        "to pass one hundred columns for sure\"#);\n"
        "    let multi: String = r\"first line with "
        "trailing spaces   \n"
        "second + line, with.dots // markers\n"
        "third\";\n"
        "    println(multi);\n"
        "    return 0;\n}\n")
    long_f = tmp / "long_raw.yev"
    long_f.write_text(long_src)
    r0 = run([YEVC, "run", str(long_f)])
    rf = run([YEVC, "fmt", str(long_f)])
    fmt_f = tmp / "long_raw_fmt.yev"
    fmt_f.write_text(rf.stdout)
    rf2 = run([YEVC, "fmt", str(fmt_f)])
    r1 = run([YEVC, "run", str(fmt_f)])
    check("fmt long/multiline raw round-trip",
          rf.returncode == 0 and rf2.stdout == rf.stdout
          and r0.stdout == r1.stdout
          and "second + line, with.dots // markers"
          in rf.stdout
          and "first line with trailing spaces   \n"
          in rf.stdout,
          rf.stdout + rf.stderr + r0.stdout + r1.stdout)

    # Macro-body raw + trailing comment after a
    # multiline raw literal.
    macro_src = (
        "macro shout() => r\"hi\\there\";\n"
        "fn main() -> Int {\n"
        "    let s: String = r\"one\n"
        "two\"; // trailing\n"
        "    println(shout!());\n"
        "    println(s);\n"
        "    return 0;\n}\n")
    macro_f = tmp / "macro_raw.yev"
    macro_f.write_text(macro_src)
    r0 = run([YEVC, "run", str(macro_f)])
    rf = run([YEVC, "fmt", str(macro_f)])
    fmt_f = tmp / "macro_raw_fmt.yev"
    fmt_f.write_text(rf.stdout)
    rf2 = run([YEVC, "fmt", str(fmt_f)])
    r1 = run([YEVC, "run", str(fmt_f)])
    check("fmt macro-body/multiline raw + comment",
          rf.returncode == 0 and rf2.stdout == rf.stdout
          and r0.stdout == r1.stdout
          and r0.stdout == "hi\\there\none\ntwo\n"
          and "// trailing" in rf.stdout,
          rf.stdout + rf.stderr + r0.stdout + r1.stdout)

    # Self-hosted tools, built sequentially.
    tools = {}
    for tool in ("parser", "checker", "compiler",
                 "lexer"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds",
              r.returncode == 0, r.stdout + r.stderr)
        tools[tool] = str(exe)

    def selfhost_run(f):
        rcomp = run([tools["compiler"], str(f)])
        if rcomp.returncode != 0:
            return "<compile failed>", rcomp.stderr
        asm = tmp / (f.stem + ".s")
        asm.write_text(rcomp.stdout)
        exe = tmp / (f.stem + "_sh")
        ra = run([YEVC, "assemble", str(asm),
                  "-o", str(exe)])
        if ra.returncode != 0:
            return "<assemble failed>", ra.stderr
        return run([str(exe)]).stdout, ""

    rp = run([tools["parser"], str(example), "--compact"])
    rc = run([tools["checker"], str(example)])
    check("example parser+checker accept",
          rp.returncode == 0 and rc.returncode == 0,
          rp.stderr + rc.stdout + rc.stderr)
    out_sh, err = selfhost_run(example)
    check("example selfhost output matches",
          out_sh == EXPECTED_EXAMPLE,
          f"selfhost={out_sh!r} err={err[-500:]!r}")
    rl = run([tools["lexer"], str(example)])
    check("example standalone lexer raw tokens",
          rl.returncode == 0
          and 'string:r"C:\\Users\\ibrahim\\Documents'
              '\\file.txt"' in rl.stdout
          and 'string:r#"she said "سلام" \\o/"#'
              in rl.stdout,
          rl.stdout + rl.stderr)

    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        check(f"parity {name} accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr)
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        out_sh, err = selfhost_run(f)
        ok = out0 == out_sh and out0 != "<build failed>"
        if expected is not None:
            ok = ok and out0 == expected
        check(f"parity {name} outputs match",
              ok,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"err={err[-500:]!r}")

    # CRLF source: raw content CRLF normalizes to LF in
    # both compilers; output has no CR.
    crlf = tmp / "crlf_raw.yev"
    crlf.write_bytes(
        b'fn main() -> Int {\r\n'
        b'    let s: String = r"one\r\ntwo\\nthree";\r\n'
        b'    println(s);\r\n'
        b'    println(s.len());\r\n'
        b'    return 0;\r\n}\r\n')
    exe0 = tmp / "crlf_stage0"
    r = run([YEVC, "build", str(crlf), "-o", str(exe0)])
    out0 = run([str(exe0)]).stdout \
        if r.returncode == 0 else "<build failed>"
    out_sh, err = selfhost_run(crlf)
    check("CRLF raw normalizes to LF (both compilers)",
          out0 == "one\ntwo\\nthree\n14\n"
          and out_sh == out0,
          f"stage0={out0!r} selfhost={out_sh!r} "
          f"err={err[-500:]!r}")

    # Raw import path + raw annotation argument.
    (tmp / "rawmod.yev").write_text(
        'fn value() -> String { return r"from\\mod"; }\n')
    imp = tmp / "raw_import.yev"
    imp.write_text(
        'import r"rawmod.yev";\n'
        '@deprecated(r"use \\new instead")\n'
        'struct Old { x: Int }\n'
        'fn main() -> Int {\n'
        '    println(value());\n'
        '    return 0;\n}\n')
    r0 = run([YEVC, "check", str(imp)])
    rp = run([tools["parser"], str(imp), "--compact"])
    rc = run([tools["checker"], str(imp)])
    exe0 = tmp / "raw_import_stage0"
    r = run([YEVC, "build", str(imp), "-o", str(exe0)])
    out0 = run([str(exe0)]).stdout \
        if r.returncode == 0 else "<build failed>"
    out_sh, err = selfhost_run(imp)
    check("raw import path + annotation argument",
          r0.returncode == 0 and rp.returncode == 0
          and rc.returncode == 0
          and out0 == "from\\mod\n" and out_sh == out0,
          r0.stdout + r0.stderr + rp.stderr
          + rc.stdout + rc.stderr
          + f" stage0={out0!r} selfhost={out_sh!r} "
            f"err={err[-500:]!r}")

    for name, src, needle in NEGATIVE:
        f = tmp / f"neg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        rl = run([tools["lexer"], str(f)])
        check(f"negative {name} rejected by all",
              r0.returncode != 0 and rp.returncode != 0
              and rc.returncode != 0
              and rcomp.returncode != 0
              and rl.returncode != 0
              and "E001" in (r0.stdout + r0.stderr)
              and needle in (r0.stdout + r0.stderr),
              f"stage0={r0.returncode} "
              f"parser={rp.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode} "
              f"lexer={rl.returncode}\n"
              + r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr
              + rcomp.stderr[-500:] + rl.stderr)

print(f"{'FAIL' if fails else 'PASS'} closure69-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
