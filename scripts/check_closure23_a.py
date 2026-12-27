#!/usr/bin/env python3
"""Closure batch 23 track A check: stage 9 formatter/LSP tails.

The closure22 remainders closed here: pattern alignment
is total (dropped trailing commas and any other token
difference align to the nearest rendered slot, never
after the whole pattern); a comment inside a generic
implemented trait's arguments stays inside them; a
comment inside a `where` bound's trait name aligns into
the type-parameter list the clause canonicalizes into.
Audit tails also closed: trait-use argument rendering
for nested generic/tuple/fn/Result/&mut arguments (was
corrupt), inline-bound and fn/abstract `where` comments,
impl/dyn/extension/companion headers, trait
type-parameter bounds, type-parameter list interiors,
keyword-to-name comments, operator-before comments,
struct-literal header/field comments, after-else/arrow
comments, the enum-variant leading comment that was
non-idempotent, and LSP FormattingOptions
(trimTrailingWhitespace / insertFinalNewline /
trimFinalNewlines) plus CRLF preservation.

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

    # FormattingOptions: insertFinalNewline /
    # trimFinalNewlines / trimTrailingWhitespace, and
    # CRLF preservation (closure23).
    def doc_fmt(uri, opts):
        r = req("textDocument/formatting", {
            "textDocument": {"uri": uri}, "options": opts})
        return r.get("result") or []

    uri = doc_fmt_uri = open_doc(
        "opt.yev", "fn main() -> Int {\n    return 0;\n}")
    edits = doc_fmt(uri, {"tabSize": 4, "insertSpaces": True,
                          "insertFinalNewline": False})
    check(edits == [], "lsp options: insertFinalNewline false", str(edits))
    edits = doc_fmt(uri, {"tabSize": 4, "insertSpaces": True,
                          "insertFinalNewline": True})
    check(len(edits) == 1 and edits[0]["newText"].endswith("}\n"),
          "lsp options: insertFinalNewline true", str(edits))
    uri = open_doc("opt2.yev", "fn main() -> Int {\n    return 0;\n}\n\n\n")
    edits = doc_fmt(uri, {"tabSize": 4, "insertSpaces": True,
                          "trimFinalNewlines": False})
    check(edits == [], "lsp options: trimFinalNewlines false keeps blanks",
          str(edits))
    edits = doc_fmt(uri, {"tabSize": 4, "insertSpaces": True,
                          "trimFinalNewlines": True})
    check(len(edits) == 1 and edits[0]["newText"].endswith("}\n")
          and not edits[0]["newText"].endswith("}\n\n"),
          "lsp options: trimFinalNewlines true", str(edits))
    # Range formatting reaching EOF edits a final-newline
    # difference the line diff cannot see.
    r = req("textDocument/rangeFormatting", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 4, "character": 0},
                  "end": {"line": 4, "character": 1}},
        "options": {"tabSize": 4, "insertSpaces": True,
                    "trimFinalNewlines": True}})
    edits = r.get("result") or []
    check(len(edits) == 1 and edits[0]["newText"] == ""
          and edits[0]["range"]["start"]["line"] == 3,
          "lsp range: final-newline deletion at EOF", str(edits))
    # CRLF document: formatting keeps CRLF, range edits
    # carry CRLF in inserted text.
    crlf = "fn a() -> Int { return 1; }\r\nfn b() -> Int { return 2; }\r\n"
    uri = open_doc("crlf.yev", crlf)
    edits = doc_fmt(uri, {"tabSize": 4, "insertSpaces": True})
    check(len(edits) == 1 and "\r\n" in edits[0]["newText"]
          and "\n" not in edits[0]["newText"].replace("\r\n", ""),
          "lsp crlf: document formatting keeps CRLF", str(edits))
    r = req("textDocument/rangeFormatting", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 1, "character": 28}},
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    check(any("\r\n" in e["newText"] for e in edits),
          "lsp crlf: range insertion carries CRLF", str(edits))

    req("shutdown", {})
    send({"jsonrpc": "2.0", "method": "exit"})
    check(proc.wait(timeout=10) == 0, "lsp exits cleanly")


def main():
    if not os.path.exists(YEVC):
        print("yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-closure23a-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, td, ignore_errors=True)
    fmt = Fmt(td)

    # ---- pattern alignment is total (closure22 remainder) ----
    fmt.case(
        "pattern trailing commas align",
        "struct Point { x: Int, y: Int }\n"
        "fn main() -> Int {\n"
        "    let p = Point { x: 3, y: 4 };\n"
        "    match p {\n"
        "        Point { x /* sx */, y /* sy */, /* sc */ } => { println(x + y); }\n"
        "    };\n"
        "    match p {\n"
        "        Point { x /* rx */, .. /* rc */, } => { println(x); }\n"
        "    };\n"
        "    let (a /* ta */, b /* tb */, /* tc */) = (1, 2);\n"
        "    println(a + b);\n"
        "    return 0;\n"
        "}\n",
        "Point { x /* sx */, y /* sy */ /* sc */ } =>",
        "Point { x /* rx */, .. /* rc */ } =>",
        "let (a /* ta */, b /* tb */ /* tc */) = (1, 2);",
        runnable=True)

    # ---- generic implemented trait arguments ----
    fmt.case(
        "implements generic trait argument comments",
        "trait Named { fn name(self: &Self) -> String; }\n"
        "trait Sized<T> { fn size(self: &Self) -> Int; }\n"
        "trait Conv<T, U> { fn conv(self: &Self) -> Int; }\n"
        "class Crate implements Named /* tail */, /* lead */ Sized<Int /* impl-arg */>, Conv</* conv-lead */ Int, String /* conv-tail */> { n: Int, fn name(self: &Self) -> String { return \"c\"; } fn size(self: &Self) -> Int { return self.n; } fn conv(self: &Self) -> Int { return self.n; } }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "implements Named /* tail */, /* lead */ Sized<Int /* impl-arg */>, "
        "Conv</* conv-lead */ Int, String /* conv-tail */> {")

    fmt.case(
        "trait argument rendering is not corrupt",
        "trait Sized<T> { fn size(self: &Self) -> Int; }\n"
        "struct Box<T> { v: T }\n"
        "class C implements Sized<Box<Int>> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "class F implements Sized<Result<Int, String>> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "class G implements Sized<(Int, String)> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "class H implements Sized<fn(Int) -> Int> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "class I implements Sized<&mut Int> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "class J implements Sized<?Int> { n: Int, fn size(self: &Self) -> Int { return self.n; } }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "class C implements Sized<Box<Int>> {",
        "class F implements Sized<Result<Int, String>> {",
        "class G implements Sized<(Int, String)> {",
        "class H implements Sized<fn(Int) -> Int> {",
        "class I implements Sized<&mut Int> {",
        "class J implements Sized<Option<Int>> {")

    # ---- where bounds: class, fn, abstract, inline ----
    fmt.case(
        "where bound comments align into type parameters",
        "trait Named { fn name(self: &Self) -> String; }\n"
        "trait Sized<T> { fn size(self: &Self) -> Int; }\n"
        "class Box<T> where T: /* where-before */ Named { value: T, }\n"
        "class Box2<T> where /* where-lead */ T /* where-mid */ : Named /* where-tail */ { value: T, }\n"
        "class Box3<T, U> where U: Named, T: Sized<Int /* where-arg */> { value: T, other: U, }\n"
        "fn pick<T>(v: T) -> Int where T: /* fn-where */ Named { return 1; }\n"
        "fn pick2<T: /* inline-before */ Named, U: Sized<Int /* inline-arg */>>(v: T, w: U) -> Int { return 2; }\n"
        "abstract class Shape {\n"
        "    abstract fn pick3<T>(v: T) -> Int where T: /* abs-where */ Named;\n"
        "}\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "class Box<T: /* where-before */ Named> {",
        "class Box2<T /* where-mid */: Named /* where-tail */> /* where-lead */ {",
        "class Box3<T: Sized<Int /* where-arg */>, U: Named> {",
        "fn pick<T: /* fn-where */ Named>(v: T) -> Int {",
        "fn pick2<T: /* inline-before */ Named, U: Sized<Int /* inline-arg */>>(v: T, w: U) -> Int {",
        "abstract fn pick3<T: /* abs-where */ Named>(v: T) -> Int;")

    # ---- impl / dyn / extension / companion / trait bound ----
    fmt.case(
        "impl dyn extension companion headers",
        "trait Named { fn name(self: &Self) -> String; }\n"
        "trait Sized<T> { fn size(self: &Self) -> Int; }\n"
        "trait Conv<T: /* trait-bound */ Named> { fn conv(self: &Self) -> Int; }\n"
        "struct Box<T> { v: T }\n"
        "impl /* impl-lead */ Sized<Box<Int /* impl-arg */>> /* impl-mid */ for /* impl-for */ Box /* impl-tail */ { fn size(self: &Self) -> Int { return 1; } }\n"
        "extension Box<T /* ext-tp */> { fn get(self: &Self) -> Int { return 1; } }\n"
        "companion Box<T> { fn make() -> Int { return 2; } }\n"
        "fn take(x: dyn /* dyn-lead */ Sized<Int /* dyn-arg */>) -> Int { return 1; }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "trait Conv<T: /* trait-bound */ Named> {",
        "impl /* impl-lead */ Sized<Box<Int /* impl-arg */>> /* impl-mid */ for /* impl-for */ Box /* impl-tail */ {",
        "impl Box<T /* ext-tp */> {",
        "companion Box<T> {",
        "dyn /* dyn-lead */ Sized<Int /* dyn-arg */>")

    # ---- keyword-to-name, operator, struct literal, else ----
    fmt.case(
        "keyword name operator struct literal else comments",
        "struct /* sp */ Point { x: Int, y: Int }\n"
        "fn /* ff */ main() -> Int {\n"
        "    let /* ll */ p = Point /* header */ { x: 1, /* field */ y: 2 };\n"
        "    let total = p.x /* before-op */ + p.y;\n"
        "    if total > 0 { println(total); } else /* else-c */ { println(0); }\n"
        "    match total {\n"
        "        3 => /* arrow-c */ { println(3); },\n"
        "        _ => { println(0); }\n"
        "    };\n"
        "    return 0;\n"
        "}\n",
        "struct /* sp */ Point {",
        "fn /* ff */ main() -> Int {",
        "let /* ll */ p = Point /* header */ { x: 1, /* field */ y: 2 };",
        "let total = p.x /* before-op */ + p.y;",
        "} else /* else-c */ {",
        "3 => /* arrow-c */ {",
        runnable=True)

    # ---- enum variant leading comment: idempotent ----
    fmt.case(
        "enum variant leading comment stays leading",
        "enum Shape { Circle(Int), /* about rect */ Rect(Int, Int), Unit }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "Circle(Int), /* about rect */\n    Rect(Int, Int),",
        runnable=True)

    # ---- type-parameter list interiors ----
    fmt.case(
        "type parameter list interior comments",
        "struct Pair</* lead */ A, B /* tail */> { a: A, b: B }\n"
        "fn swap<A /* mid */, B>(p: Pair<A, B>) -> Int { return 1; }\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "struct Pair</* lead */ A, B /* tail */> {",
        "fn swap<A /* mid */, B>(p: Pair<A, B>) -> Int {")

    fmt.case(
        "import get record union keyword comments",
        "import /* imp */ \"../std/math.yev\";\n"
        "record /* rec */ Pair { a: Int, b: Int }\n"
        "union /* uni */ Value { Num(Int), Text(String) }\n"
        "class Account {\n"
        "    pub balance: Int,\n"
        "    get /* get-n */ total() -> Int { return self.balance; }\n"
        "}\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "import /* imp */ \"../std/math.yev\";",
        "struct /* rec */ Pair {",
        "enum /* uni */ Value {",
        "get /* get-n */ total -> Int {")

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
        "trait Sized<T>{fn size(self:&Self)->Int;}\n"
        "class Crate implements Sized<Int/*arg*/>{pub n:Int,}\n"
        "impl Sized<Int> for Crate{fn size(self:&Self)->Int{return self.n;}}\n"
        "class Wrap<T> where T:/*where*/Sized<Int>{value:T,}\n"
        "fn main()->Int{let(a/*ta*/,b,/*tc*/)=(1,2);"
        "println(a+b);return 0;}\n")
    with open(messy, "w") as fh:
        fh.write(src)
    before = run([YEVC, "run", messy]).stdout
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        formatted_src = fh.read()
    check("Sized<Int /*arg*/>" in formatted_src,
          "outside trial: implemented trait argument comment exact",
          formatted_src)
    check("class Wrap<T: /*where*/ Sized<Int>>" in formatted_src,
          "outside trial: where bound comment exact", formatted_src)
    check("let (a /*ta*/, b /*tc*/) = (1, 2);" in formatted_src,
          "outside trial: trailing-comma pattern comment exact",
          formatted_src)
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
    example = os.path.join(ROOT, "examples", "closure23_a.yev")
    run([YEVC, "fmt", "--check", example])
    check(True, "example closure23_a.yev is formatted")
    out = run([YEVC, "run", example]).stdout
    check(out == "7\n30\n6\n0\n",
          "example closure23_a.yev runs with expected output", out)

    print(f"check_closure23_a: {CHECKS} checks PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
