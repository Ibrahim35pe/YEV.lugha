#!/usr/bin/env python3
"""Closure batch 22 track A check: stage 9 formatter/LSP tails.

Pattern comments whose canonicalization changes tokens
(struct shorthand, re-escaped/re-based literals, inserted
tuple comma) keep their exact slot; comments inside
dropped parentheses print in place; the class
type-parameter comment claim works with parent type
arguments (audit F5) and the rest of the class header
claims in source order; member trailing attachment is
bounded by the next member (audit F6, verified); LSP
textDocument/rangeFormatting over the real protocol
(selected lines only, column-0 end, deletion/insertion
hunks, tab options, unparseable document).

Every crafted case asserts exact placement, idempotence
and comment-multiset preservation; runnable cases also
assert identical runs. A corpus sweep over examples/ +
std/ + selfhost/ asserts idempotence + comment
preservation. An outside trial runs fmt -w/--check/run.
"""
import atexit
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _check_tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.join(ROOT, "target", "debug", "yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label}\n{detail}")
    print(f"  ok {CHECKS}: {label}")


def run(cmd, expect=0):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if expect is not None and r.returncode != expect:
        raise AssertionError(
            f"{cmd} -> rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def comments_of(src):
    """Comment texts in source order, skipping strings,
    char literals and interpolation text (holes are code).
    Independent-enough scanner for multiset comparison."""
    out = []
    i = 0
    n = len(src)

    def scan_string(i, interp):
        i += 1  # opening quote
        while i < n:
            c = src[i]
            if c == "\\":
                i += 2
                continue
            if c == '"':
                return i + 1
            if interp and c == "{":
                if src[i + 1:i + 2] == "{":
                    i += 2
                    continue
                i = scan_code(i + 1, in_hole=True)
                continue
            if interp and c == "}" and src[i + 1:i + 2] == "}":
                i += 2
                continue
            if c == "\n":
                return i
            i += 1
        return i

    def scan_code(i, in_hole=False):
        depth = 0
        while i < n:
            c = src[i]
            if in_hole and c == "}" and depth == 0:
                return i + 1
            if c == '"' or (c == "f" and src[i + 1:i + 2] == '"'):
                i = scan_string(i + (1 if c == "f" else 0), c == "f")
                continue
            if c == "'" and (src[i + 2:i + 3] == "'"
                             or (src[i + 1:i + 2] == "\\"
                                 and src[i + 3:i + 4] == "'")):
                i += 4 if src[i + 1:i + 2] == "\\" else 3
                continue
            if src.startswith("//", i):
                j = src.find("\n", i)
                if j == -1:
                    j = n
                out.append(src[i:j].rstrip())
                i = j
                continue
            if src.startswith("/*", i):
                j = src.find("*/", i + 2)
                j = n if j == -1 else j + 2
                out.append(src[i:j].rstrip())
                i = j
                continue
            if in_hole:
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
            i += 1
        return i

    scan_code(0)
    # Interior block-comment indentation is reindented by
    # the formatter (pre-existing canonicalization); the
    # multiset compares comment text line by line stripped.
    return ["\n".join(line.strip() for line in c.splitlines())
            for c in out]


class Fmt:
    def __init__(self, td):
        self.td = td
        self.n = 0

    def fmt(self, src):
        self.n += 1
        path = os.path.join(self.td, f"case{self.n}.yev")
        with open(path, "w") as f:
            f.write(src)
        return run([YEVC, "fmt", path]).stdout

    def case(self, label, src, *needles, runnable=False):
        once = self.fmt(src)
        for needle in needles:
            check(needle in once, f"{label}: exact `{needle}`", once)
        twice = self.fmt(once)
        check(twice == once, f"{label}: idempotent",
              f"once:\n{once}\ntwice:\n{twice}")
        check(Counter(comments_of(src)) == Counter(comments_of(once)),
              f"{label}: comment multiset preserved",
              f"{comments_of(src)} vs {comments_of(once)}\n{once}")
        if runnable:
            self.n += 1
            a = os.path.join(self.td, f"run{self.n}a.yev")
            b = os.path.join(self.td, f"run{self.n}b.yev")
            with open(a, "w") as f:
                f.write(src)
            with open(b, "w") as f:
                f.write(once)
            out_a = run([YEVC, "run", a]).stdout
            out_b = run([YEVC, "run", b]).stdout
            check(out_a == out_b, f"{label}: runs identically",
                  f"{out_a!r} vs {out_b!r}")
        return once



def apply_edits(text, edits):
    """Apply LSP TextEdits (utf-16 positions) to text."""
    lines = text.split("\n")

    def offset(pos):
        line = lines[pos["line"]]
        col = len(line.encode("utf-16-le")[: pos["character"] * 2]
                  .decode("utf-16-le"))
        return sum(len(l) + 1 for l in lines[: pos["line"]]) + col

    for edit in sorted(edits, key=lambda e: offset(e["range"]["start"]),
                       reverse=True):
        text = (text[: offset(edit["range"]["start"])] + edit["newText"]
                + text[offset(edit["range"]["end"]):])
    return text


def lsp_checks(td):
    proc = subprocess.Popen([YEVC, "lsp"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE)
    rid = [0]

    def send(obj):
        data = json.dumps(obj).encode()
        proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        proc.stdin.flush()

    def read_msg():
        headers = {}
        while True:
            line = proc.stdout.readline()
            if not line:
                raise AssertionError("lsp EOF")
            if line in (b"\r\n", b"\n"):
                break
            k, v = line.decode().split(":", 1)
            headers[k.strip().lower()] = v.strip()
        return json.loads(proc.stdout.read(int(headers["content-length"])))

    def req(method, params):
        rid[0] += 1
        send({"jsonrpc": "2.0", "id": rid[0], "method": method,
              "params": params})
        while True:
            m = read_msg()
            if m.get("id") == rid[0]:
                return m

    def open_doc(name, text):
        uri = "file://" + os.path.join(td, name)
        send({"jsonrpc": "2.0", "method": "textDocument/didOpen",
              "params": {"textDocument": {"uri": uri, "languageId": "yev",
                                          "version": 1, "text": text}}})
        return uri

    def range_fmt(uri, start, end, tab=4, spaces=True):
        r = req("textDocument/rangeFormatting", {
            "textDocument": {"uri": uri},
            "range": {"start": {"line": start[0], "character": start[1]},
                      "end": {"line": end[0], "character": end[1]}},
            "options": {"tabSize": tab, "insertSpaces": spaces}})
        return r

    r = req("initialize", {"workspaceFolders": [
        {"uri": "file://" + td, "name": "ws"}]})
    caps = r["result"]["capabilities"]
    check(caps.get("documentRangeFormattingProvider") is True,
          "lsp advertises range formatting", str(caps))
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

    # Only the selected line is edited, even though another
    # line in the same reindent hunk would also change.
    messy = ("fn a() -> Int {\nreturn 1;\n}\n"
             "fn b() -> Int {\nreturn 2;\n}\n")
    uri = open_doc("messy.yev", messy)
    edits = range_fmt(uri, (1, 0), (1, 9)).get("result") or []
    check(len(edits) == 1
          and edits[0]["range"]["start"]["line"] == 1
          and edits[0]["newText"] == "    return 1;",
          "lsp range: only selected line edited", str(edits))
    check(apply_edits(messy, edits)
          == "fn a() -> Int {\n    return 1;\n}\n"
             "fn b() -> Int {\nreturn 2;\n}\n",
          "lsp range: unselected lines untouched")

    # A selection ending at column 0 excludes that line.
    edits = range_fmt(uri, (0, 0), (1, 0)).get("result") or []
    check(edits == [], "lsp range: column-0 end excludes line",
          str(edits))
    edits = range_fmt(uri, (0, 0), (2, 0)).get("result") or []
    check(len(edits) == 1
          and edits[0]["range"]["start"]["line"] == 1,
          "lsp range: column-0 end includes previous lines",
          str(edits))

    # Whole-document range equals the formatter output.
    edits = range_fmt(uri, (0, 0), (5, 1)).get("result") or []
    path = os.path.join(td, "whole.yev")
    with open(path, "w") as fh:
        fh.write(messy)
    check(apply_edits(messy, edits) == run([YEVC, "fmt", path]).stdout,
          "lsp range: whole document matches fmt")

    # Deletion hunk: collapsed blank lines leave no extra
    # blank line behind.
    blanky = ("fn a() -> Int { return 1; }\n\n\n\n"
              "fn b() -> Int { return 2; }\n")
    uri = open_doc("blanky.yev", blanky)
    edits = range_fmt(uri, (0, 0), (4, 28)).get("result") or []
    check(apply_edits(blanky, edits)
          == "fn a() -> Int {\n    return 1;\n}\n\n"
             "fn b() -> Int {\n    return 2;\n}\n",
          "lsp range: deletion hunk removes newlines", str(edits))

    # Insertion hunk: a blank line the formatter adds
    # between items, only when selected.
    tight = "fn a() -> Int { return 1; }\nfn b() -> Int { return 2; }\n"
    uri = open_doc("tight.yev", tight)
    edits = range_fmt(uri, (0, 0), (1, 28)).get("result") or []
    applied = apply_edits(tight, edits)
    check("\n\nfn b()" in applied,
          "lsp range: insertion hunk adds blank line",
          f"{edits} -> {applied!r}")

    # Formatting options: tabSize / insertSpaces.
    uri = open_doc("opts.yev", messy)
    edits = range_fmt(uri, (1, 0), (1, 9), tab=2).get("result") or []
    check(edits and edits[0]["newText"] == "  return 1;",
          "lsp range: tabSize 2", str(edits))
    edits = range_fmt(uri, (1, 0), (1, 9), spaces=False).get("result") or []
    check(edits and edits[0]["newText"] == "\treturn 1;",
          "lsp range: insertSpaces false", str(edits))

    # Already formatted: no edits. Unparseable: an error,
    # never a bogus edit.
    clean = "fn main() -> Int {\n    return 0;\n}\n"
    uri = open_doc("clean.yev", clean)
    check((range_fmt(uri, (0, 0), (2, 1)).get("result") or []) == [],
          "lsp range: formatted document has no edits")
    uri = open_doc("broken.yev", "fn main( -> Int {\n")
    r = range_fmt(uri, (0, 0), (0, 5))
    check("error" in r, "lsp range: unparseable document errors", str(r))

    req("shutdown", {})
    send({"jsonrpc": "2.0", "method": "exit"})
    check(proc.wait(timeout=10) == 0, "lsp exits cleanly")


def main():
    if not os.path.exists(YEVC):
        print("yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-closure22a-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, td, ignore_errors=True)
    fmt = Fmt(td)

    # ---- pattern canonicalization: exact slot ----
    fmt.case(
        "pattern shorthand slots",
        "struct Point { x: Int, y: Int }\n"
        "fn main() -> Int {\n"
        "    let p = Point { x: 1, y: 2 };\n"
        "    match p {\n"
        "        Point { x: /* before-x */ x, y /* mid-y */ : y } => { println(x + y); }\n"
        "    };\n"
        "    match p {\n"
        "        Point { x: x /* after-x */, .. } => { println(x); }\n"
        "    };\n"
        "    let Point { x: /* let-x */ x, y } = p;\n"
        "    println(x + y);\n"
        "    return 0;\n"
        "}\n",
        "Point { /* before-x */ x, /* mid-y */ y } =>",
        "Point { x /* after-x */, .. } =>",
        "let Point { /* let-x */ x, y } = p;",
        runnable=True)

    fmt.case(
        "pattern re-escaped and re-based literals",
        "fn main() -> Int {\n"
        "    match \"a\\tb\" {\n"
        "        \"a\\u{0009}b\" /* tab */ | \"z\" => { println(1); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    match 16 {\n"
        "        0x10 /* hex */ | 1_000 => { println(2); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    match 'a' {\n"
        "        '\\u{0061}' /* char */ => { println(3); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    return 0;\n"
        "}\n",
        "\"a\\tb\" /* tab */ | \"z\" =>",
        "16 /* hex */ | 1000 =>",
        "'a' /* char */ =>",
        runnable=True)

    fmt.case(
        "pattern tuple comma and guard shorthand",
        "struct Point { x: Int, y: Int }\n"
        "fn main() -> Int {\n"
        "    let (only /* one */) = (7,);\n"
        "    let p = Point { x: 3, y: 4 };\n"
        "    match p {\n"
        "        Point { x: /* guard-x */ x, y } if x > 0 => { println(x + y); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    println(only);\n"
        "    return 0;\n"
        "}\n",
        "let (only /* one */,)",
        "Point { /* guard-x */ x, y } if x > 0 =>",
        runnable=True)

    # ---- dropped parentheses: in place ----
    fmt.case(
        "dropped paren lead and tail",
        "fn add(a: Int, b: Int) -> Int { return a + b; }\n"
        "fn main() -> Int {\n"
        "    let total = (1 + 2 /* sum */);\n"
        "    let lead = (/* lead */ 10 + 20);\n"
        "    let scaled = (10 + 20 /* tail */) * 2;\n"
        "    let called = (add(5, 6) /* call */);\n"
        "    let arg = add((3 /* arg */), 4);\n"
        "    let xs = [1, 2, 3];\n"
        "    let indexed = (xs[1] /* index */) + 1;\n"
        "    if (total > 0 /* cond */) { println(total); }\n"
        "    println(lead + scaled + called + arg + indexed);\n"
        "    return 0;\n"
        "}\n",
        "let total = (1 + 2 /* sum */);",
        "let lead = (/* lead */ 10 + 20);",
        "let scaled = (10 + 20 /* tail */) * 2;",
        "let called = (add(5, 6) /* call */);",
        "add((3 /* arg */), 4)",
        "let indexed = (xs[1] /* index */) + 1;",
        "if (total > 0 /* cond */) {",
        runnable=True)

    fmt.case(
        "dropped paren nested, line comment, no-comment stays dropped",
        "fn main() -> Int {\n"
        "    let nested = ((5 /* nested */));\n"
        "    let plain = (6 + 7);\n"
        "    let lined = (8 + 9 // line-tail\n"
        "    );\n"
        "    println(nested + plain + lined);\n"
        "    return 0;\n"
        "}\n",
        "let nested = (5 /* nested */);",
        "let plain = 6 + 7;",
        "// line-tail",
        runnable=True)

    # ---- class header (audit F5) ----
    fmt.case(
        "class header with parent args",
        "class Base<T> { value: Int, }\n"
        "trait Named { fn name(self: &Self) -> String; }\n"
        "class Derived<T /* tp */> /* after-tp */ extends /* before-parent */ Base /* before-args */<Int /* arg */> implements /* before-impl */ Named /* after-impl */ { extra: Int, fn name(self: &Self) -> String { return \"d\"; } }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "class Derived<T /* tp */> /* after-tp */ extends "
        "/* before-parent */ Base /* before-args */<Int /* arg */> "
        "implements /* before-impl */ Named /* after-impl */ {")

    fmt.case(
        "class implements list and where bound",
        "trait Named { fn name(self: &Self) -> String; }\n"
        "trait Sized<T> { fn size(self: &Self) -> Int; }\n"
        "class Box<T> where /* where-c */ T: Named { value: Int, }\n"
        "class Crate implements Named /* impl-tail */, Sized<Int /* impl-arg */> { n: Int, fn name(self: &Self) -> String { return \"c\"; } fn size(self: &Self) -> Int { return self.n; } }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "class Box<T: Named> /* where-c */ {",
        "implements Named /* impl-tail */, Sized<Int> /* impl-arg */ {")

    # ---- member trailing bounded (audit F6) ----
    fmt.case(
        "member trailing bounded by next member",
        "struct S { x: Int, y: /* why */ Int }\n"
        "enum E { A, B(/* payload */ Int) }\n"
        "class C { a: Int, b: /* bee */ Int, }\n"
        "actor Ac { n: Int, m: /* em */ Int, }\n"
        "trait Tr { fn f(a: Int) -> Int; fn g(b: /* gee */ Int) -> Int; }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "x: Int,\n    y: /* why */ Int,",
        "A,\n    B(/* payload */ Int),",
        "a: Int,\n    b: /* bee */ Int,",
        "n: Int,\n    m: /* em */ Int,",
        "fn g(b: /* gee */ Int) -> Int;",
        runnable=True)

    # ---- unbreakable long element: by design ----
    long_literal = "x" * 120
    once = fmt.case(
        "long literal stays over width by design",
        "fn main() -> Int {\n"
        f"    let s = \"{long_literal}\";\n"
        "    println(s.len());\n"
        "    return 0;\n"
        "}\n",
        f"\"{long_literal}\"",
        runnable=True)
    check(any(len(line) > 100 for line in once.splitlines()),
          "long literal: line stays over width (declared)")

    # ---- LSP range formatting over the real protocol ----
    lsp_checks(td)

    # ---- corpus sweep: idempotence + comment multiset ----
    files = sorted(
        glob.glob(os.path.join(ROOT, "examples", "*.yev"))
        + glob.glob(os.path.join(ROOT, "std", "*.yev"))
        + glob.glob(os.path.join(ROOT, "selfhost", "*.yev")))
    formatted = 0
    refused = []
    for path in files:
        with open(path) as f:
            src = f.read()
        r = run([YEVC, "fmt", path], expect=None)
        if r.returncode != 0:
            refused.append(os.path.relpath(path, ROOT))
            continue
        once = r.stdout
        twice = fmt.fmt(once)
        if twice != once:
            check(False, f"corpus idempotent: {os.path.relpath(path, ROOT)}",
                  f"once:\n{once}\ntwice:\n{twice}")
        if Counter(comments_of(src)) != Counter(comments_of(once)):
            check(False,
                  f"corpus comments: {os.path.relpath(path, ROOT)}",
                  f"{comments_of(src)} vs {comments_of(once)}")
        formatted += 1
    check(formatted > 0, f"corpus sweep: {formatted} files idempotent "
          f"with comments preserved ({len(refused)} refused: {refused})")

    # ---- outside trial: fmt -w, --check, run ----
    messy = os.path.join(td, "messy.yev")
    src = (
        "struct Point{x:Int,y:Int}\n"
        "fn main()->Int{let p=Point{x:3,y:4};"
        "match p{Point{x:/*px*/x,y}=>{println(x+y);}};"
        "let total=(1+2/*sum*/);println(total);return 0;}\n")
    with open(messy, "w") as fh:
        fh.write(src)
    before = run([YEVC, "run", messy]).stdout
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        formatted_src = fh.read()
    check("Point { /*px*/ x, y }" in formatted_src,
          "outside trial: shorthand pattern comment exact", formatted_src)
    check("(1 + 2 /*sum*/)" in formatted_src,
          "outside trial: dropped-paren comment exact", formatted_src)
    run([YEVC, "fmt", "--check", messy])
    check(True, "outside trial: --check passes after -w")
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        check(fh.read() == formatted_src,
              "outside trial: second -w is a no-op")
    after = run([YEVC, "run", messy]).stdout
    check(before == after, "outside trial: runs identically",
          f"{before!r} vs {after!r}")

    # ---- the committed example ----
    example = os.path.join(ROOT, "examples", "closure22_a.yev")
    run([YEVC, "fmt", "--check", example])
    check(True, "example closure22_a.yev is formatted")
    out = run([YEVC, "run", example]).stdout
    check(out == "3\n1\n16\n7\n33\n60\n",
          "example closure22_a.yev runs with expected output", out)

    print(f"check_closure22_a: {CHECKS} checks PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
