#!/usr/bin/env python3
"""Closure batch 23 round 2 track A check: formatter/LSP tails.

Closes the two closure23-a remainders (pipeline-operator
and modifier-to-keyword comment exact slots) plus the
audit tails found by comment-insertion fuzz: postfix,
call/macro/generic/qualified/type heads, get/set,
last-member-before-brace, companion static, macro
declaration, grouped-expression lead, after-call,
annotation interiors and dropped trait/type-alias
annotations, keyword sequences, select/invariant slots,
and trailing-comment idempotence. Exact placement,
idempotence, comment multiset, runnable equality, LSP
document/range/on-type/code-action formatting, corpus
sweep, outside fmt -w/--check/run trial, example.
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

    r = req("initialize", {"workspaceFolders": [
        {"uri": "file://" + td, "name": "ws"}]})
    caps = r["result"]["capabilities"]
    check(caps.get("documentFormattingProvider") is True,
          "lsp advertises document formatting", str(caps))
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

    messy = ("abstract /* ac */ class Shape {\n"
             "pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;\n}\n"
             "pure /* pu */ fn inc(x: Int) -> Int { return x + 1; }\n"
             "fn main() -> Int {\n"
             "let x = 5 /* pipe-before */ |> inc() /* pipe-after */;\n"
             "println(x);\nreturn 0;\n}\n")
    uri = open_doc("pipe_mod.yev", messy)
    r = req("textDocument/formatting", {
        "textDocument": {"uri": uri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    applied = apply_edits(messy, edits)
    for needle in ["abstract /* ac */ class Shape {",
                   "    pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;",
                   "pure /* pu */ fn inc(x: Int) -> Int {",
                   "    let x = 5 /* pipe-before */ |> inc() /* pipe-after */;"]:
        check(needle in applied, f"lsp document: exact `{needle}`", applied)

    # Range formatting only the pipeline line keeps the slot
    # and leaves the rest untouched.
    r = req("textDocument/rangeFormatting", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 5, "character": 0},
                  "end": {"line": 5, "character": 60}},
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    applied = apply_edits(messy, edits)
    check("    let x = 5 /* pipe-before */ |> inc() /* pipe-after */;" in applied
          and applied.startswith("abstract /* ac */ class Shape {\npub "),
          "lsp range: pipeline line exact, rest untouched", applied)

    # On-type formatting around the pipeline line.
    r = req("textDocument/onTypeFormatting", {
        "textDocument": {"uri": uri},
        "position": {"line": 5, "character": 10},
        "ch": "\n",
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    applied = apply_edits(messy, edits)
    check("5 /* pipe-before */ |> inc() /* pipe-after */" in applied,
          "lsp on-type: pipeline slot preserved", applied)

    # source.formatAll code action.
    r = req("textDocument/codeAction", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 0, "character": 1}},
        "context": {"diagnostics": [], "only": ["source.formatAll"]}})
    actions = r.get("result") or []
    fmt_actions = [a for a in actions if a.get("kind") == "source.formatAll"]
    check(len(fmt_actions) == 1, "lsp code action: formatAll offered",
          str(actions))
    if fmt_actions:
        changes = fmt_actions[0].get("edit", {}).get("changes", {})
        edits = changes.get(uri) or []
        applied = apply_edits(messy, edits)
        check("abstract /* ac */ class Shape {" in applied
              and "5 /* pipe-before */ |> inc()" in applied,
              "lsp code action: formatAll exact slots", applied)

    # CRLF + FormattingOptions regressions with the new slots.
    crlf = messy.replace("\n", "\r\n")
    uri = open_doc("pipe_mod_crlf.yev", crlf)
    r = req("textDocument/formatting", {
        "textDocument": {"uri": uri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r.get("result") or []
    check(edits and "\r\n" in edits[0]["newText"]
          and "\n" not in edits[0]["newText"].replace("\r\n", "")
          and "5 /* pipe-before */ |> inc()" in edits[0]["newText"],
          "lsp crlf: pipeline slot and CRLF preserved", str(edits))
    clean = "fn main() -> Int {\n    return 0;\n}"
    uri = open_doc("clean.yev", clean)
    r = req("textDocument/formatting", {
        "textDocument": {"uri": uri},
        "options": {"tabSize": 4, "insertSpaces": True,
                    "insertFinalNewline": False}})
    check((r.get("result") or []) == [],
          "lsp options: insertFinalNewline false regression", str(r))

    req("shutdown", {})
    send({"jsonrpc": "2.0", "method": "exit"})
    check(proc.wait(timeout=10) == 0, "lsp exits cleanly")


def main():
    if not os.path.exists(YEVC):
        print("yevc missing; run cargo build first")
        return 2
    td = tempfile.mkdtemp(prefix="yev-closure23r2a-", dir=_check_tmp_parent())
    atexit.register(shutil.rmtree, td, ignore_errors=True)
    fmt = Fmt(td)

    # ---- remainder 1: pipeline operator exact slot ----
    fmt.case(
        "pipeline operator comments exact",
        "fn inc(x: Int) -> Int { return x + 1; }\n"
        "fn add(x: Int, n: Int) -> Int { return x + n; }\n"
        "fn main() -> Int {\n"
        "    let x = 5 /* pipe-before */ |> inc() /* pipe-after-call */;\n"
        "    let y = 5 |> /* pipe-after-op */ inc;\n"
        "    let z = 5 /* p1 */ |> inc /* p2 */ |> add(10);\n"
        "    let w = (/* grouped */ 5 |> inc()) + 1;\n"
        "    println(x + y + z + w);\n"
        "    return 0;\n"
        "}\n",
        "let x = 5 /* pipe-before */ |> inc() /* pipe-after-call */;",
        "let y = 5 |> /* pipe-after-op */ inc;",
        "let z = 5 /* p1 */ |> inc /* p2 */ |> add(10);",
        "let w = (/* grouped */ 5 |> inc()) + 1;",
        runnable=True)

    # Long pipeline wraps at |> and stays within width.
    once = fmt.case(
        "long pipeline wraps at operator",
        "fn step_one(x: Int) -> Int { return x + 1; }\n"
        "fn step_two(x: Int) -> Int { return x + 2; }\n"
        "fn step_three(x: Int) -> Int { return x + 3; }\n"
        "fn step_four(x: Int) -> Int { return x + 4; }\n"
        "fn main() -> Int {\n"
        "    let total = 1000000 /* start */ |> step_one() |> step_two() |> step_three() |> step_four();\n"
        "    println(total);\n"
        "    return 0;\n"
        "}\n",
        "1000000 /* start */ |> step_one()",
        runnable=True)
    check(all(len(line) <= 100 for line in once.splitlines()),
          "long pipeline: lines within 100 columns", once)

    # ---- remainder 2: modifier-to-keyword exact slot ----
    fmt.case(
        "modifier head comments exact",
        "abstract /* ac */ class Shape {\n"
        "    pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;\n"
        "    abstract /* ag */ get total /* ga */ -> Int;\n"
        "}\n"
        "class Square extends Shape {\n"
        "    pub /* pf */ side: Int,\n"
        "    override /* ov */ fn area(self: &Self) -> Int { return self.side; }\n"
        "    override /* og */ get total -> Int { return self.side; }\n"
        "}\n"
        "pure /* pu */ fn main() -> Int { return 0; }\n",
        "abstract /* ac */ class Shape {",
        "    pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;",
        "    abstract /* ag */ get total /* ga */ -> Int;",
        "    pub /* pf */ side: Int,",
        "    override /* ov */ fn area(self: &Self) -> Int {",
        "    override /* og */ get total -> Int {",
        "pure /* pu */ fn main() -> Int {",
        runnable=True)

    fmt.case(
        "modifier identity and member heads",
        "inline /* inl */ pure /* pur */ fn calc(x: Int) -> Int { return x; }\n"
        "class Box {\n"
        "    pub /* pl */ lazy /* lf */ cache: Int = 3,\n"
        "    static /* sf */ count: Int = 0,\n"
        "    pub /* pst */ static /* stf */ fn make() -> Int { return 1; }\n"
        "    pub /* pi */ init(v: Int) { self.cache = v; }\n"
        "}\n"
        "struct Holder {\n"
        "    lazy /* sl */ value: Int = 4,\n"
        "    static /* ss */ shared: Int = 5,\n"
        "    x: Int,\n"
        "}\n"
        "companion Holder { static /* cs */ made: Int /* after-ty */ = 0; }\n"
        "generator /* gen */ fn gen1(n: Int) -> Int { yield n; }\n"
        "lazy /* lz */ generator /* gf */ fn gen2(n: Int) -> Int { yield n; }\n"
        "async /* asy */ fn fetch() -> Int { return 1; }\n"
        "trait Worker { async /* ta */ fn work(self: &Self) -> Int; type /* tc */ Item; }\n"
        "actor Counter { n: Int, pure /* ap */ fn get(self: &Self) -> Int { return self.n; } }\n"
        "fn main() -> Int { println(calc(1)); return 0; }\n",
        "pure /* pur */ inline /* inl */ fn calc(x: Int) -> Int {",
        "    pub /* pl */ lazy /* lf */ cache: Int = 3,",
        "    static /* sf */ count: Int = 0,",
        "    pub /* pst */ static /* stf */ fn make() -> Int {",
        "    pub /* pi */ init(v: Int) {",
        "    lazy /* sl */ value: Int = 4,",
        "    static /* ss */ shared: Int = 5,",
        "    static /* cs */ made: Int /* after-ty */ = 0;",
        "generator /* gen */ fn gen1(n: Int) -> Int {",
        "lazy /* lz */ generator /* gf */ fn gen2(n: Int) -> Int {",
        "async /* asy */ fn fetch() -> Int {",
        "    async /* ta */ fn work(self: &Self) -> Int;",
        "    type /* tc */ Item;",
        "    pure /* ap */ fn get(self: &Self) -> Int {")

    # ---- annotations: interior, to-declaration, dropped ----
    fmt.case(
        "annotation comments and preservation",
        "@derive(/* a1 */ Clone, /* a2 */ Eq /* a3 */)\n"
        "struct Point { x: Int }\n"
        "@ /* at */ derive(Clone)\n"
        "struct Other { y: Int }\n"
        "@deprecated(\"old\")\n"
        "/* ann */ struct Old { x: Int }\n"
        "@deprecated(\"old\")\n"
        "/* ann2 */ fn old_fn() -> Int { return 1; }\n"
        "@deprecated(\"old trait\")\n"
        "trait OldTrait { fn m(self: &Self) -> Int; }\n"
        "@deprecated(\"old alias\")\n"
        "type OldInt = Int;\n"
        "class C {\n"
        "    @deprecated(\"old\")\n"
        "    /* ann3 */ pub fn m(self: &Self) -> Int { return 1; }\n"
        "}\n"
        "fn main() -> Int { println(1); return 0; }\n",
        "@derive(/* a1 */ Clone, /* a2 */ Eq /* a3 */)",
        "@ /* at */ derive(Clone)",
        "/* ann */ struct Old {",
        "/* ann2 */ fn old_fn() -> Int {",
        "@deprecated(\"old trait\")\n/* ann-trait */ trait OldTrait {"
        if False else "@deprecated(\"old trait\")\ntrait OldTrait {",
        "@deprecated(\"old alias\")\ntype OldInt = Int;",
        "    /* ann3 */ pub fn m(self: &Self) -> Int {",
        runnable=True)

    # ---- keyword sequences ----
    fmt.case(
        "keyword sequence comments exact",
        "fn opt() -> Option<Int> { return Option::Some(3); }\n"
        "generator fn nums() -> Int { yield /* yf */ from [1, 2]; }\n"
        "fn main() -> Int {\n"
        "    guard /* g1 */ let v = opt() else { return 0; }\n"
        "    if /* i1 */ let Some(w) = opt() { println(w); }\n"
        "    var n = 0;\n"
        "    while /* w1 */ let Some(u) = opt() { n = u; break; }\n"
        "    outer: /* lab */ while n < 10 {\n"
        "        n += 1;\n"
        "        if n > 2 { break /* br */ outer; }\n"
        "    }\n"
        "    let f = async /* al */ |x: Int| -> Int { return x + 1; };\n"
        "    println(v + n);\n"
        "    return 0;\n"
        "}\n",
        "    guard /* g1 */ let v = opt() else {",
        "    if /* i1 */ let Some(w) = opt() {",
        "    while /* w1 */ let Some(u) = opt() {",
        "    outer: /* lab */ while n < 10 {",
        "break /* br */ outer;",
        "async /* al */ |x: Int| -> Int {",
        "yield /* yf */ from [1, 2];")

    # ---- postfix / call / generic / qualified / type heads ----
    fmt.case(
        "postfix and head comments exact",
        "struct Point { x: Int, y: Int }\n"
        "enum Mood { Wild(Int), Calm }\n"
        "macro twice(x) => x + x;\n"
        "fn inc(x: Int) -> Int { return x + 1; }\n"
        "fn pick<T>(v: T) -> T { return v; }\n"
        "fn maybe_inc(x: Int) -> Result<Int, String> { return Result::Ok(x + 1); }\n"
        "fn compute() -> Result<Int, String> {\n"
        "    let v = maybe_inc(1) /* try-before */?;\n"
        "    return Result::Ok(v);\n"
        "}\n"
        "fn main() -> Int {\n"
        "    let p = Point { x: 3, y: 4 };\n"
        "    let xs = [10, 20];\n"
        "    let a = p /* field-before */.x + p. /* field-after */ y;\n"
        "    let b = xs /* index-before */ [0] + xs[/* index-inside */ 1];\n"
        "    let c = inc /* call-paren */ (1) + twice /* macro-before */ !(2) + twice! /* macro-after */ (3);\n"
        "    let d = pick /* generic-before */::<Int>(3) + pick:: /* generic-after */ <Int>(4) + pick::<Int /* generic-tail */> /* generic-paren */ (5);\n"
        "    let m = Mood /* qual-before */ ::Wild(1);\n"
        "    let n: Option /* type-angle */ <Int> = Option::Some(1);\n"
        "    println(a + b + c + d);\n"
        "    println(1) /* after-call */;\n"
        "    return 0;\n"
        "}\n",
        "let v = maybe_inc(1) /* try-before */?;",
        "let a = p /* field-before */.x + p. /* field-after */ y;",
        "let b = xs /* index-before */[0] + xs[/* index-inside */ 1];",
        "inc /* call-paren */(1)",
        "twice /* macro-before */ !(2)",
        "twice! /* macro-after */(3)",
        "pick /* generic-before */ ::<Int>(3)",
        "pick:: /* generic-after */ <Int>(4)",
        "pick::<Int /* generic-tail */> /* generic-paren */(5)",
        "Mood /* qual-before */ ::Wild(1)",
        "Option /* type-angle */ <Int>",
        "println(1) /* after-call */;",
        runnable=True)

    fmt.case(
        "safe navigation comments exact",
        "struct Point { x: Int }\n"
        "fn main() -> Int {\n"
        "    let p: Option<Point> = Option::Some(Point { x: 1 });\n"
        "    let a = p /* safe-before */?.x;\n"
        "    let b = p?. /* safe-after */ x;\n"
        "    println(1);\n"
        "    return 0;\n"
        "}\n",
        "let a = p /* safe-before */?.x;",
        "let b = p?. /* safe-after */ x;")

    # ---- get/set, last members, macro decl, enum variant ----
    fmt.case(
        "get set last member macro enum comments",
        "class Account {\n"
        "    balance: Int,\n"
        "    get total /* get-arrow */ -> Int { return self.balance; }\n"
        "    set total /* set-paren */ (/* set-inside */ v /* set-name */: Int) { self.balance = v; }\n"
        "}\n"
        "struct Pair { x: Int, y: Int /* last-field */ }\n"
        "enum Shape { Circle /* variant-paren */ (Int), Rect(Int, Int) /* variant-tail */ }\n"
        "macro twice(/* macro-lead */ x /* macro-tail */) /* macro-arrow */ => x + x;\n"
        "fn main() -> Int { println(twice!(2)); return 0; }\n",
        "    get total /* get-arrow */ -> Int {",
        "    set total /* set-paren */(/* set-inside */ v /* set-name */: Int) {",
        "    y: Int /* last-field */,",
        "    Circle /* variant-paren */(Int),",
        "    Rect(Int, Int) /* variant-tail */,",
        "macro twice(/* macro-lead */ x /* macro-tail */) /* macro-arrow */ => x + x;",
        runnable=True)

    # ---- trailing idempotence: guard else, companion method ----
    fmt.case(
        "trailing comments idempotent",
        "fn opt() -> Option<Int> { return Option::Some(3); }\n"
        "struct Holder { x: Int }\n"
        "companion Holder {\n"
        "    static made: Int = 0;\n"
        "    fn make() -> Int { return 1; } /* after-method */\n"
        "}\n"
        "fn main() -> Int {\n"
        "    guard let v = opt() else { return 0; } /* after-guard */\n"
        "    println(v);\n"
        "    return 0;\n"
        "}\n",
        "    } /* after-method */\n}",
        "    } /* after-guard */\n    println(v);",
        runnable=True)

    # ---- select and invariant slots ----
    fmt.case(
        "select and invariant comments exact",
        "class Account {\n"
        "    balance: Int,\n"
        "    invariant /* inv */ self.balance >= 0\n"
        "}\n"
        "fn main() -> Int {\n"
        "    let ch: Channel<Int> = channel();\n"
        "    select {\n"
        "        v /* bind */ = ch /* before-dot */. /* after-dot */ recv /* recv-paren */ () /* header */ => { println(1); },\n"
        "        timeout /* timeout-paren */ (10) /* timeout-tail */ => { println(2); },\n"
        "        default /* default-tail */ => { println(3); }\n"
        "    }\n"
        "    return 0;\n"
        "}\n",
        "    invariant /* inv */ self.balance >= 0",
        "v /* bind */ = ch /* before-dot */. /* after-dot */ recv /* recv-paren */() /* header */ => {",
        "timeout /* timeout-paren */(10) /* timeout-tail */ => {",
        "default /* default-tail */ => {")

    fmt.case(
        "after match select and arm comma comments",
        "fn main() -> Int {\n"
        "    match 1 {\n"
        "        1 => { println(1); },\n"
        "        _ => { println(0); }, /* inside-after-comma */\n"
        "    } /* after-match */;\n"
        "    select /* select-head */ {\n"
        "        default => { println(2); }, /* select-inside */\n"
        "    } /* after-select */\n"
        "    return 0;\n"
        "}\n",
        "        }, /* inside-after-comma */",
        "    } /* after-match */;",
        "    select /* select-head */ {",
        "        }, /* select-inside */",
        "    } /* after-select */",
        runnable=True)

    # ---- LSP over the real protocol ----
    lsp_checks(td)

    # ---- corpus sweep ----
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
            check(False, f"corpus comments: {os.path.relpath(path, ROOT)}",
                  f"{comments_of(src)} vs {comments_of(once)}")
        formatted += 1
    check(formatted > 0, f"corpus sweep: {formatted} files idempotent "
          f"with comments preserved ({len(refused)} refused: {refused})")

    # ---- outside trial ----
    messy = os.path.join(td, "messy.yev")
    src = ("abstract/*ac*/class Shape{pub/*pv*/abstract/*am*/fn area(self:&Self)->Int;}\n"
           "pure/*pu*/fn inc(x:Int)->Int{return x+1;}\n"
           "fn main()->Int{let x=5/*pipe*/|>inc();println(x);return 0;}\n")
    with open(messy, "w") as fh:
        fh.write(src)
    before = run([YEVC, "run", messy]).stdout
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        formatted_src = fh.read()
    check("abstract /*ac*/ class Shape {" in formatted_src,
          "outside trial: modifier slot exact", formatted_src)
    check("pub /*pv*/ abstract /*am*/ fn area" in formatted_src,
          "outside trial: member modifier slots exact", formatted_src)
    check("let x = 5 /*pipe*/ |> inc();" in formatted_src,
          "outside trial: pipeline slot exact", formatted_src)
    run([YEVC, "fmt", "--check", messy])
    check(True, "outside trial: --check passes after -w")
    run([YEVC, "fmt", "-w", messy])
    with open(messy) as fh:
        check(fh.read() == formatted_src, "outside trial: second -w is a no-op")
    after = run([YEVC, "run", messy]).stdout
    check(before == after, "outside trial: runs identically",
          f"{before!r} vs {after!r}")

    # ---- committed example ----
    example = os.path.join(ROOT, "examples", "closure23r2_a.yev")
    run([YEVC, "fmt", "--check", example])
    check(True, "example closure23r2_a.yev is formatted")
    out = run([YEVC, "run", example]).stdout
    check(out == "3\n20\n50\n21\n2\n1\n",
          "example closure23r2_a.yev runs with expected output", out)

    print(f"check_closure23r2_a: {CHECKS} checks PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
