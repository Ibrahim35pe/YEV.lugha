#!/usr/bin/env python3
r"""Closure61-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(d26c812) before fixing:

1. `String.slice` cut at arbitrary byte bounds, so
   `"héllo".slice(0, 2)` manufactured an invalid UTF-8
   string (printed as raw bytes h\xc3), although the guide
   says strings are UTF-8. A bound inside a multi-byte
   character now traps with "string slice is not on a
   UTF-8 character boundary"; bounds on character
   boundaries keep their exact byte meaning. Out-of-range
   `slice`/`byte_at` also said "list index out of bounds";
   they now say "string index out of bounds".
2. Debug rendering printed String/Char content raw:
   `@derive(Debug)` rendered a field as `s: a"b<newline>c`
   (unquoted, unescaped, empty string indistinguishable
   from a missing field) while `debug_render` quoted
   strings but still printed quote/backslash/newline raw,
   and a Char rendered as the bare character. Both paths
   now render quoted and escaped (`"a\"b\nc"`, `'\n'`,
   `'\''`, control bytes as `\u{XX}`), via a shared
   runtime escape used by `debug_render` and by the
   derive (which now renders String/Char through
   `debug_render`).
3. An out-of-range integer literal gained the internal
   default suffix in its diagnostic:
   `9223372036854775808` was reported as
   `` `9223372036854775808i64` ``. The message now shows
   the literal as written (an explicit suffix still
   shows).
4. The formatter was not idempotent after a statement
   with a multi-line trailing block comment: the second
   format invented a blank line after it, because the
   previous-end tracking stopped at the statement's own
   end line instead of the comment's.
5. `@derive(Serialize)`/`Deserialize` without importing
   std/data.yev surfaced the generated names as bare
   "unknown type `Json`" / "unknown type `DataSchema`"
   errors. The diagnostic now names where they come from
   and that the derive needs that import.

Declared remainders: `String.upper`/`lower`/`trim` stay
ASCII-only (full case folding/trimming is std/text);
float `to_string` stays `%g`-style lossy; deep recursion
with large frames can still exhaust the 8 MiB stack
before the 60000 call-depth guard (segfault instead of
the clean stack-overflow message); self-host parity for
the slice boundary trap, debug escaping, the literal
diagnostic, the formatter fix and the derive hint.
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
yir = (ROOT / "src" / "yir.rs").read_text()
checker = (ROOT / "src" / "checker.rs").read_text()
fmt = (ROOT / "src" / "fmt.rs").read_text()
check("derive debug renders String/Char via debug_render",
      'call_ex(name_ex("debug_render", span), vec![value], span)' in parser)
check("literal diagnostic hides default suffix",
      "fn int_mag_text" in parser)
check("render escapes debug content",
      "yev_rt_string_escape_debug" in yir)
check("derive import hint", "std/data.yev" in checker)
check("fmt trailing comment end tracked", "trailing_end" in fmt)
for rt in ("yev_rt.s", "yev_rt_syscall.s", "yev_rt_aarch64.s"):
    text = (ROOT / "runtime" / rt).read_text()
    check(f"{rt} slice boundary + escape",
          "yev_rt_string_escape_debug" in text
          and "string slice is not on a UTF-8 character boundary" in text
          and "string index out of bounds" in text)
del parser, yir, checker, fmt

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure61-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
@derive(Debug, Clone, Eq, Default)
struct Note { title: String, mark: Char, tags: List<String> }
@derive(Debug)
enum Event { Text(String), Mark(Char), Pair(String, Int) }
fn main() -> Int {
    // slice bounds on character boundaries keep byte meaning
    let text = "héllo";
    println(text.slice(0, 1));
    println(text.slice(1, 3));
    println(text.slice(3, 6));
    println("[" + text.slice(6, 6) + "]");
    println("[" + "abc".slice(0, 3) + "]");
    println(to_string("abc".byte_at(1)));
    // derive Debug quotes and escapes String/Char
    let note = Note { title: "a\"b\nc", mark: '\n', tags: ["x\\y", ""] };
    println(note.debug());
    println(Note::default().debug());
    println(Event::Text("hi \"there\"").debug());
    println(Event::Mark('\'').debug());
    println(Event::Pair("p", 5).debug());
    // debug_render escapes too, nested and Char
    println(debug_render("x\\y\tz"));
    println(debug_render(['a', '\'', '\n', '\\']));
    println(debug_render(Option::Some("a\"b")));
    println(debug_render(("s\n", 'q')));
    println(debug_render("ctl\u{1}\u{1f}\u{7f}end"));
    println(debug_render("héllo"));
    println("done"); /* a trailing
       multi-line comment */
    return 0;
}
'''

EXPECTED = (
    "h\n"
    "é\n"
    "llo\n"
    "[]\n"
    "[abc]\n"
    "98\n"
    'Note { title: "a\\"b\\nc", mark: \'\\n\', tags: ["x\\\\y", ""] }\n'
    'Note { title: "", mark: \'\\0\', tags: [] }\n'
    'Text("hi \\"there\\"")\n'
    "Mark('\\'')\n"
    'Pair("p", 5)\n'
    '"x\\\\y\\tz"\n'
    "['a', '\\'', '\\n', '\\\\']\n"
    'Some("a\\"b")\n'
    '("s\\n", \'q\')\n'
    '"ctl\\u{1}\\u{1f}\\u{7f}end"\n'
    '"héllo"\n'
    "done\n"
)

# Runtime traps: (name, source, stderr needle)
TRAPS = [
    ("slice inside character (end)",
     'fn main() -> Int { println("héllo".slice(0, 2)); return 0; }',
     "yev: string slice is not on a UTF-8 character boundary"),
    ("slice inside character (start)",
     'fn main() -> Int { println("héllo".slice(2, 6)); return 0; }',
     "yev: string slice is not on a UTF-8 character boundary"),
    ("slice out of range",
     'fn main() -> Int { println("abc".slice(0, 9)); return 0; }',
     "yev: string index out of bounds"),
    ("slice reversed",
     'fn main() -> Int { println("abc".slice(2, 1)); return 0; }',
     "yev: string index out of bounds"),
    ("byte_at out of range",
     'fn main() -> Int { println(to_string("ab".byte_at(5))); return 0; }',
     "yev: string index out of bounds"),
]

DIAGNOSTICS = [
    ("literal out of range, no invented suffix",
     "fn main() -> Int { println(to_string(9223372036854775808)); return 0; }",
     "integer literal `9223372036854775808` is out of range for Int"),
    ("pattern literal out of range, no invented suffix",
     "fn main() -> Int { println(to_string(match 1 { "
     "9223372036854775808 => 1, _ => 2 })); return 0; }",
     "integer pattern `9223372036854775808` is out of range for Int"),
    ("serialize derive names its import",
     "@derive(Serialize) struct P { x: Int } "
     "fn main() -> Int { return 0; }",
     "unknown type `Json`; it comes from `std/data.yev`"),
    ("deserialize derive names its import",
     "@derive(Deserialize) struct P { x: Int } "
     "fn main() -> Int { return 0; }",
     "unknown type `DataSchema`; it comes from `std/data.yev`"),
]

# An explicit suffix still shows in the diagnostic, and the
# signed minimum still parses.
CLEAN = [
    ("signed minimum literal",
     "fn main() -> Int { let x = -9223372036854775808; "
     "println(to_string(x)); return 0; }"),
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          errors="replace", timeout=120, **kw)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"probe_{tag}"
        r = run([str(YEVC), "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {tag}", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout + r.stderr)
        else:
            r = run([str(exe)])
            check(f"probe output {tag}",
                  r.returncode == 0 and r.stdout == EXPECTED)
            if r.stdout != EXPECTED:
                print("got:\n" + r.stdout)
                print("want:\n" + EXPECTED)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
            if emit == "emit-asm-aarch64":
                check("aarch64 escape emitted",
                      "yev_rt_string_escape_debug" in r.stdout)
    # formatter: probe round-trip + the multi-line trailing
    # comment case that used to gain a blank line
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt probe", r.returncode == 0)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(formatted)])
    check("fmt idempotent (probe)", r2.stdout == r.stdout)
    exe = tmp / "probe_fmt"
    r = run([str(YEVC), "build", str(formatted), "-o", str(exe)])
    check("formatted builds", r.returncode == 0)
    if r.returncode == 0:
        r = run([str(exe)])
        check("formatted output", r.stdout == EXPECTED)
    comment_src = (
        "// lead\n"
        "fn main() -> Int { // inline\n"
        "    /* block */ println(\"x\"); /* multi\n"
        "line */ return 0;\n"
        "}\n"
    )
    cf = tmp / "comment.yev"
    cf.write_text(comment_src)
    r = run([str(YEVC), "fmt", str(cf)])
    check("fmt comment case", r.returncode == 0)
    cf2 = tmp / "comment_fmt.yev"
    cf2.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(cf2)])
    check("fmt idempotent (trailing multi-line comment)",
          r2.stdout == r.stdout)
    if r2.stdout != r.stdout:
        print("first:\n" + r.stdout + "second:\n" + r2.stdout)
    for name, src, needle in TRAPS:
        f = tmp / "trap.yev"
        f.write_text(src)
        exe = tmp / "trap"
        r = run([str(YEVC), "build", str(f), "-o", str(exe)])
        check(f"trap builds: {name}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"trap: {name}",
                  r.returncode == 101 and needle in r.stderr)
            if needle not in r.stderr:
                print("stderr: " + r.stderr)
    for name, src, needle in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and needle in out
              and "9223372036854775808i64" not in out
              and "$bound" not in out and "$local$" not in out)
        if needle not in out:
            print(out)
    # explicit suffix still shows
    f = tmp / "diag.yev"
    f.write_text("fn main() -> Int { let x = 128i8; return 0; }")
    r = run([str(YEVC), "check", str(f)])
    check("diagnostic: explicit suffix kept",
          r.returncode != 0
          and "integer literal `128i8` is out of range for Int8"
          in (r.stderr + r.stdout))
    for name, src in CLEAN:
        f = tmp / "clean.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        check(f"clean: {name}", r.returncode == 0)

example = ROOT / "examples" / "closure61_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure61-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
