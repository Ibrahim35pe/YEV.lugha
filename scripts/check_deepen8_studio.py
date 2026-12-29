#!/usr/bin/env python3
"""Wave-8 Studio/IDE + LSP completion check.

Outside-developer trial: drives `yevc lsp` over real LSP
JSON-RPC the way an editor would (lifecycle, incremental sync
with versions, diagnostics, hover/definition/type-definition/
implementation, context completion incl. in unparseable code,
signature help, symbols incl. workspace disk scan, references,
rename of top-level/locals/members with shadowing excluded,
highlight, folding, document links, inlay hints, code actions,
formatting options, semantic tokens with Arabic/emoji UTF-16
positions), then drives the Studio web IDE over HTTP (Arabic
RTL UI, check/format/build/test/run with structured
diagnostics, CSRF/token guards, every bundled example run).

Assumes target/debug/yevc and studio/target/debug/yev-studio
are built (cargo build in both crates).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


YEVC = ROOT / "target" / "debug" / "yevc"
STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"

FAILURES = []
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"  ok {label}")
    else:
        FAILURES.append(label)
        print(f"  FAIL {label} {detail}")


def utf16_col(text, idx):
    line_start = text.rfind("\n", 0, idx) + 1
    return len(text[line_start:idx].encode("utf-16-le")) // 2


def pos_of(text, needle, occurrence=1, offset=0):
    idx = -1
    for _ in range(occurrence):
        idx = text.index(needle, idx + 1)
    idx += offset
    return {"line": text[:idx].count("\n"), "character": utf16_col(text, idx)}


def apply_edits(text, edits):
    lines = text.split("\n")

    def offset(p):
        # Test documents here are BMP-only except where noted;
        # character == char index for those.
        return sum(len(l) + 1 for l in lines[:p["line"]]) + p["character"]

    spans = sorted(
        ((offset(e["range"]["start"]), offset(e["range"]["end"]), e["newText"])
         for e in edits), reverse=True)
    for start, end, new in spans:
        text = text[:start] + new + text[end:]
    return text


class Lsp:
    def __init__(self, yevc):
        self.p = subprocess.Popen([str(yevc), "lsp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.next_id = 0
        self.notes = []

    def send(self, obj):
        body = json.dumps(obj).encode()
        self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.p.stdin.flush()

    def read(self):
        headers = {}
        while True:
            line = self.p.stdout.readline().decode().strip()
            if not line:
                break
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()
        return json.loads(self.p.stdout.read(int(headers["Content-Length"])))

    def request(self, method, params=None):
        self.next_id += 1
        rid = self.next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method,
                   "params": params or {}})
        while True:
            msg = self.read()
            if msg.get("id") == rid:
                return msg
            self.notes.append(msg)

    def notify(self, method, params=None):
        self.send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def open_doc(self, uri, text, version=1):
        self.notes.clear()
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": version, "text": text}})
        self.request("workspace/symbol", {"query": "__flush__"})
        notes, self.notes = self.notes, []
        return notes

    def diagnostics(self, notes):
        out = []
        for n in notes:
            if n.get("method") == "textDocument/publishDiagnostics":
                out.append(n["params"])
        return out


MAIN = '''import "helper.yev";
// Adds one to its argument.
/// (doc comment for f)
fn f(n: Int) -> Int { return n + 1; }
async fn fetch() -> Int { return 1; }
struct Point { x: Int, y: Int }
enum Shape { Circle(Int), Square }
interface Greeter {
    fn greet(self: &Self) -> String;
}
class Counter {
    value: Int,
    fn get(self: &Self) -> Int { return self.value; }
}
impl Greeter for Counter {
    fn greet(self: &Self) -> String { return "hi"; }
}
fn add(a: Int, b: Int) -> Int { return a + b; }
fn main() -> Int {
    let p: Point = Point { x: 1, y: 2 };
    let total = add(f(2), triple(3));
    println(p.x);
    println(total);
    let s: Shape = Shape::Circle(3);
    var c: Counter = Counter { value: 9 };
    println(c.get());
    println(c.greet());
    return 0;
}
fn shadow() -> Int {
    let f: Int = 5;
    return f + 1;
}
'''


def lsp_tests(tmp):
    print("== LSP lifecycle + capabilities ==")
    ws = Path(tmp) / "ws"
    (ws / "sub").mkdir(parents=True)
    (ws / "helper.yev").write_text(
        "fn triple(n: Int) -> Int { return n * 3; }\n")
    (ws / "other.yev").write_text(
        "fn disk_only_fn() -> Int { return 7; }\n")
    (ws / "sub" / "nested.yev").write_text(
        "fn nested_fn() -> Int { return 8; }\n")
    root_uri = ws.as_uri()
    main_uri = (ws / "main.yev").as_uri()

    lsp = Lsp(YEVC)
    r = lsp.request("textDocument/hover", {
        "textDocument": {"uri": main_uri},
        "position": {"line": 0, "character": 0}})
    check(r.get("error", {}).get("code") == -32002,
          "request before initialize refused (-32002)", str(r))
    lsp.notify("textDocument/didOpen", {"textDocument": {
        "uri": main_uri, "languageId": "yev", "version": 1, "text": MAIN}})
    r = lsp.request("initialize", {
        "capabilities": {}, "rootUri": root_uri,
        "workspaceFolders": [{"uri": root_uri, "name": "ws"}]})
    caps = r["result"]["capabilities"]
    check(caps["textDocumentSync"]["change"] == 2,
          "incremental sync advertised (change=2)", str(caps["textDocumentSync"]))
    check(caps.get("positionEncoding") == "utf-16", "positionEncoding utf-16")
    for provider in ("hoverProvider", "definitionProvider", "declarationProvider",
                     "typeDefinitionProvider", "implementationProvider",
                     "documentSymbolProvider", "workspaceSymbolProvider",
                     "referencesProvider", "documentHighlightProvider",
                     "documentFormattingProvider", "foldingRangeProvider",
                     "inlayHintProvider"):
        check(caps.get(provider) is True, f"capability {provider}")
    check("signatureHelpProvider" in caps and "documentLinkProvider" in caps
          and "codeActionProvider" in caps, "signature/link/codeAction providers")
    legend = caps["semanticTokensProvider"]["legend"]["tokenTypes"]
    check(legend[:8] == ["keyword", "function", "type", "variable", "property",
                         "enumMember", "string", "number"]
          and legend[8:] == ["comment", "parameter"],
          "semantic legend extended with comment+parameter", str(legend))
    r = lsp.request("initialize", {"capabilities": {}})
    check("error" in r, "second initialize refused", str(r))
    lsp.notify("initialized", {})
    # The pre-initialize didOpen was dropped: hover finds nothing.
    r = lsp.request("textDocument/hover", {
        "textDocument": {"uri": main_uri},
        "position": pos_of(MAIN, "f(2)")})
    check(r["result"] is None, "pre-initialize didOpen dropped", str(r))

    print("== diagnostics: version, token width, UTF-16 ==")
    notes = lsp.open_doc(main_uri, MAIN)
    diags = lsp.diagnostics(notes)
    check(diags and diags[0]["diagnostics"] == [] and diags[0].get("version") == 1,
          "clean doc: no diagnostics, version published", str(diags))
    bad = 'fn main() -> Int {\n    let s: String = "\U0001f600";\n    return true;\n}\n'
    bad_uri = (ws / "bad.yev").as_uri()
    notes = lsp.open_doc(bad_uri, bad)
    diags = lsp.diagnostics(notes)[0]["diagnostics"]
    check(len(diags) == 1 and diags[0]["code"] == "E102", "one E102", str(diags))
    rng = diags[0]["range"]
    check(rng["end"]["character"] - rng["start"]["character"] == 4,
          "diagnostic underlines whole token `true`", str(rng))
    # Incremental ranged edit fixes the error.
    start = pos_of(bad, "true")
    end = {"line": start["line"], "character": start["character"] + 4}
    lsp.notes.clear()
    lsp.notify("textDocument/didChange", {
        "textDocument": {"uri": bad_uri, "version": 2},
        "contentChanges": [{"range": {"start": start, "end": end}, "text": "0"}]})
    lsp.request("workspace/symbol", {"query": "__flush__"})
    diags = lsp.diagnostics(lsp.notes)
    check(diags and diags[0]["diagnostics"] == [] and diags[0].get("version") == 2,
          "incremental didChange clears diagnostics at v2", str(diags))
    # Stale/replayed version is ignored (would re-break the doc).
    lsp.notes.clear()
    lsp.notify("textDocument/didChange", {
        "textDocument": {"uri": bad_uri, "version": 2},
        "contentChanges": [{"text": bad}]})
    lsp.request("workspace/symbol", {"query": "__flush__"})
    check(lsp.diagnostics(lsp.notes) == [],
          "stale didChange version ignored, no republish", str(lsp.notes))
    # Emoji before the error on the same line: UTF-16 column.
    emoji = 'fn main() -> Int { let s: String = "\U0001f600"; return true; }\n'
    notes = lsp.open_doc((ws / "emoji.yev").as_uri(), emoji)
    diags = lsp.diagnostics(notes)[0]["diagnostics"]
    expect = pos_of(emoji, "true")
    check(diags and diags[0]["range"]["start"] == expect,
          "diagnostic column counts emoji as 2 UTF-16 units",
          f"{diags} expect {expect}")

    def req(method, needle=None, uri=main_uri, text=MAIN, occurrence=1,
            offset=0, extra=None, position=None):
        params = {"textDocument": {"uri": uri}}
        params["position"] = position or pos_of(text, needle, occurrence, offset)
        if extra:
            params.update(extra)
        return lsp.request(method, params)

    print("== hover / definition / type / implementation ==")
    r = req("textDocument/hover", "fetch()")
    check("async fn fetch" in r["result"]["contents"]["value"],
          "hover async fn", str(r))
    r = req("textDocument/hover", "f(2)")
    check("fn f(n: Int) -> Int" in r["result"]["contents"]["value"]
          and "Adds one" in r["result"]["contents"]["value"],
          "hover shows signature + doc comment", str(r))
    check(r["result"]["range"]["start"] == pos_of(MAIN, "f(2)"),
          "hover carries word range", str(r))
    r = req("textDocument/definition", "f(2)")
    check(r["result"]["range"]["start"] == {"line": 3, "character": 3},
          "definition of short name f lands on the name, not inside `fn`", str(r))
    r = req("textDocument/hover", "p.x")
    check("let p: Point" in r["result"]["contents"]["value"],
          "hover local with type", str(r))
    r = req("textDocument/definition", "p.x")
    check(r["result"]["range"]["start"] == pos_of(MAIN, "p: Point"),
          "definition of local jumps to let", str(r))
    r = req("textDocument/typeDefinition", "p.x")
    check(r["result"]["range"]["start"] == pos_of(MAIN, "Point { x"),
          "type definition of local jumps to struct", str(r))
    r = req("textDocument/hover", "n + 1")
    check("parameter n: Int" in r["result"]["contents"]["value"],
          "hover parameter", str(r))
    r = req("textDocument/definition", ".x", offset=1)
    check(r["result"]["range"]["start"] == pos_of(MAIN, "x: Int"),
          "definition of field", str(r))
    r = req("textDocument/definition", "Circle(3)")
    check(r["result"]["range"]["start"] == pos_of(MAIN, "Circle(Int)"),
          "definition of enum variant", str(r))
    r = req("textDocument/definition", "get(self")
    check(r["result"]["range"]["start"] == pos_of(MAIN, "get(self"),
          "definition on method declaration itself", str(r))
    r = req("textDocument/definition", "c.get", offset=2)
    check(r["result"]["range"]["start"] == pos_of(MAIN, "get(self"),
          "definition of method call via receiver type", str(r))
    r = req("textDocument/hover", "Counter =")
    check("class Counter" in r["result"]["contents"]["value"]
          or "struct Counter" in r["result"]["contents"]["value"],
          "hover class", str(r))
    r = req("textDocument/definition", "triple(3)")
    check(r["result"]["uri"].endswith("/helper.yev")
          and r["result"]["range"]["start"] == {"line": 0, "character": 3},
          "definition jumps into imported file", str(r))
    r = req("textDocument/hover", "triple(3)")
    check("fn triple" in r["result"]["contents"]["value"]
          and "helper.yev" in r["result"]["contents"]["value"],
          "hover imported fn names its file", str(r))
    r = req("textDocument/hover", "println(p")
    check("println" in r["result"]["contents"]["value"],
          "hover builtin signature", str(r))
    r = req("textDocument/hover", position={"line": 3, "character": 500})
    check(r["result"] is None, "hover past end of line is null", str(r))
    r = req("textDocument/hover", position={"line": 3, "character": 2})
    check(r["result"] is None, "hover on keyword/space is null", str(r))
    r = req("textDocument/implementation", "Greeter {")
    check(len(r["result"]) == 1
          and r["result"][0]["range"]["start"] == pos_of(MAIN, "Greeter for"),
          "implementation of trait finds impl block", str(r))
    r = req("textDocument/implementation", "greet(self", occurrence=1)
    check(len(r["result"]) == 1
          and r["result"][0]["range"]["start"] == pos_of(MAIN, "greet(self", 2),
          "implementation of trait method finds impl method", str(r))

    print("== completion contexts ==")
    def completion(text, needle, occurrence=1, offset=0, uri=None):
        uri = uri or (ws / "scratch.yev").as_uri()
        lsp.open_doc(uri, text)
        r = lsp.request("textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": pos_of(text, needle, occurrence, offset)})
        result = r["result"]
        items = result["items"] if isinstance(result, dict) else result
        return {i["label"]: i for i in items}

    items = completion(MAIN, "println(total", offset=8)
    check(items.get("p", {}).get("kind") == 6, "general completion: local p (Variable)")
    check(items.get("Point", {}).get("kind") == 22,
          "general completion: Point kind Struct")
    check(items.get("Shape", {}).get("kind") == 13, "general completion: Shape kind Enum")
    check(items.get("f", {}).get("kind") == 3, "general completion: f kind Function")
    check("x" not in items, "general completion excludes members")
    # Member completion in unparseable (mid-typing) code.
    typing = MAIN.replace("println(p.x);", "println(p.);")
    items = completion(typing, "p.", offset=2)
    check(set(items) == {"x", "y"},
          "member completion after dot in broken code: fields only", str(sorted(items)))
    typing = MAIN.replace("println(c.get());", "println(c.);")
    items = completion(typing, "c.", offset=2)
    check("value" in items and "get" in items and "greet" in items
          and "fn" not in items,
          "member completion: class field+methods incl. trait impl", str(sorted(items)))
    typing = MAIN.replace("Shape::Circle(3)", "Shape::")
    items = completion(typing, "Shape::", offset=7)
    check(set(items) == {"Circle", "Square"},
          "associated completion after :: variants only", str(sorted(items)))
    items = completion('fn main() -> Int { println("hel"); return 0; }\n',
                       '"hel', offset=3)
    check(items == {}, "no completion inside string", str(items))
    items = completion("// hel\nfn main() -> Int { return 0; }\n", "hel", offset=3)
    check(items == {}, "no completion inside comment", str(items))
    items = completion('import "hel', '"hel', offset=4,
                       uri=(ws / "imp.yev").as_uri())
    check("helper.yev" in items, "import path completion lists sibling .yev",
          str(sorted(items)))
    strdoc = 'fn main() -> Int {\n    let s: String = "x";\n    println(s.);\n    return 0;\n}\n'
    items = completion(strdoc, "s.", offset=2)
    check("upper" in items and "len" in items and "fn" not in items,
          "String receiver completes builtin methods", str(sorted(items)))

    print("== signature help ==")
    lsp.open_doc(main_uri, MAIN)
    r = req("textDocument/signatureHelp", "add(f(2), ", offset=10)
    check(r["result"]["activeParameter"] == 1
          and "fn add(a: Int, b: Int)" in r["result"]["signatures"][0]["label"]
          and len(r["result"]["signatures"][0]["parameters"]) == 2,
          "signature help active parameter 1", str(r))
    r = req("textDocument/signatureHelp", "add(f(", offset=6)
    check("fn f(n: Int)" in r["result"]["signatures"][0]["label"]
          and r["result"]["activeParameter"] == 0,
          "signature help innermost call", str(r))
    typing = "fn add(a: Int, b: Int) -> Int { return a + b; }\n" \
             "fn main() -> Int { return add(1, "
    uri = (ws / "sig.yev").as_uri()
    lsp.open_doc(uri, typing)
    r = lsp.request("textDocument/signatureHelp", {
        "textDocument": {"uri": uri},
        "position": {"line": 1, "character": len(typing.split("\n")[1])}})
    check(r["result"] and r["result"]["activeParameter"] == 1,
          "signature help in unparseable code", str(r))

    print("== references / rename / highlight ==")
    lsp.open_doc(main_uri, MAIN)
    r = req("textDocument/references", "f(n", extra={
        "context": {"includeDeclaration": True}})
    starts = [x["range"]["start"] for x in r["result"]]
    check(len(starts) == 2 and pos_of(MAIN, "return f + 1", offset=7) not in starts,
          "references exclude shadowed local use", str(starts))
    r = req("textDocument/rename", "f(n", extra={"newName": "inc"})
    edits = r["result"]["changes"][main_uri]
    renamed = apply_edits(MAIN, edits)
    check("fn inc(n: Int)" in renamed and "add(inc(2)" in renamed
          and "let f: Int = 5;" in renamed and "return f + 1;" in renamed,
          "rename top-level leaves shadowing local untouched", renamed[-200:])
    r = req("textDocument/prepareRename", "total);")
    check(r["result"]["placeholder"] == "total", "prepareRename on local", str(r))
    r = req("textDocument/rename", "total);", extra={"newName": "sum"})
    edits = r["result"]["changes"][main_uri]
    renamed = apply_edits(MAIN, edits)
    check("let sum = add" in renamed and "println(sum);" in renamed,
          "rename local declaration + uses", str(edits))
    r = req("textDocument/rename", ".x", offset=1, extra={"newName": "px"})
    edits = r["result"]["changes"][main_uri]
    renamed = apply_edits(MAIN, edits)
    check("struct Point { px: Int" in renamed and "Point { px: 1" in renamed
          and "println(p.px);" in renamed,
          "rename unique field: decl + literal + access", str(edits))
    amb = ("struct A { v: Int }\nstruct B { v: Int }\n"
           "fn main() -> Int { let a: A = A { v: 1 }; return a.v; }\n")
    uri = (ws / "amb.yev").as_uri()
    lsp.open_doc(uri, amb)
    r = lsp.request("textDocument/rename", {
        "textDocument": {"uri": uri}, "position": pos_of(amb, "a.v", offset=2),
        "newName": "w"})
    # Type-resolved rename: a is A, so only A.v (decl +
    # literal + access) renames; B.v is untouched. (The
    # older server refused this as ambiguous.)
    amb_edits = r.get("result", {}).get("changes", {}).get(uri, [])
    renamed_amb = apply_edits(amb, amb_edits) if amb_edits else ""
    check("struct A { w: Int }" in renamed_amb
          and "struct B { v: Int }" in renamed_amb
          and "A { w: 1 }" in renamed_amb
          and "return a.w;" in renamed_amb,
          "rename member resolves receiver type (B untouched)",
          str(r))
    lsp.open_doc(main_uri, MAIN)
    r = req("textDocument/rename", "triple(3)", extra={"newName": "treble"})
    changes = r.get("result", {}).get("changes", {})
    check(len(changes) == 2
          and all(e["newText"] == "treble"
                  for edits in changes.values() for e in edits),
          "rename imported name edits declaring + importing files",
          str(r))
    r = req("textDocument/rename", "f(n", extra={"newName": "add"})
    check("error" in r, "rename to existing top-level refused", str(r))
    r = req("textDocument/documentHighlight", "total);")
    kinds = sorted(h["kind"] for h in r["result"])
    check(kinds == [2, 3], "highlight: declaration write + use read", str(r))

    print("== folding / links / inlay / code actions ==")
    r = lsp.request("textDocument/foldingRange",
                    {"textDocument": {"uri": main_uri}})
    folds = r["result"]
    main_line = pos_of(MAIN, "fn main")["line"]
    check(any(f["startLine"] == main_line for f in folds),
          "folding range for fn main body", str(folds))
    check(all(f["endLine"] > f["startLine"] for f in folds),
          "folding ranges span multiple lines")
    r = lsp.request("textDocument/documentLink",
                    {"textDocument": {"uri": main_uri}})
    check(len(r["result"]) == 1
          and r["result"][0]["target"].endswith("/helper.yev"),
          "document link for import", str(r))
    r = lsp.request("textDocument/inlayHint", {
        "textDocument": {"uri": main_uri},
        "range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 40, "character": 0}}})
    labels = [h["label"] for h in r["result"]]
    check("a:" in labels and "b:" in labels,
          "inlay parameter-name hints at call site", str(labels))
    check(any(h["label"] == ": Int" and h["kind"] == 1 for h in r["result"]),
          "inlay inferred-type hint for let total", str(r["result"]))
    messy = "fn main() -> Int {\nprintln(1);\nreturn 0;\n}\n"
    uri = (ws / "messy.yev").as_uri()
    lsp.open_doc(uri, messy)
    r = lsp.request("textDocument/codeAction", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 0, "character": 0},
                  "end": {"line": 0, "character": 0}},
        "context": {"diagnostics": [], "only": ["source.formatAll"]}})
    check(len(r["result"]) == 1
          and r["result"][0]["kind"] == "source.formatAll",
          "code action format-all", str(r))
    diag = {"range": {"start": {"line": 0, "character": 0},
                      "end": {"line": 0, "character": 3}},
            "severity": 1, "code": "E101", "source": "yevc",
            "message": "unknown function `ad`"}
    lsp.open_doc(main_uri, MAIN)
    r = lsp.request("textDocument/codeAction", {
        "textDocument": {"uri": main_uri},
        "range": diag["range"],
        "context": {"diagnostics": [diag], "only": ["quickfix"]}})
    titles = [a["title"] for a in r["result"]]
    check(any("`add`" in t for t in titles),
          "quick fix suggests closest known name", str(titles))

    print("== formatting options / semantic tokens ==")
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": uri},
        "options": {"tabSize": 2, "insertSpaces": True}})
    new_text = r["result"][0]["newText"]
    check("\n  println(1);" in new_text, "formatting honours tabSize 2",
          repr(new_text))
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": uri},
        "options": {"tabSize": 4, "insertSpaces": False}})
    check("\n\tprintln(1);" in r["result"][0]["newText"],
          "formatting honours insertSpaces=false (tabs)")
    sem = ("// a comment\n"
           "fn norm(p: Int) -> Int { return p + 1; }\n"
           "fn main() -> Int { println(norm(2)); return 0; }\n")
    uri = (ws / "sem.yev").as_uri()
    lsp.open_doc(uri, sem)
    r = lsp.request("textDocument/semanticTokens/full",
                    {"textDocument": {"uri": uri}})
    data = r["result"]["data"]
    tokens = []
    line = col = 0
    for i in range(0, len(data), 5):
        d_line, d_col, length, ty, mods = data[i:i + 5]
        if d_line == 0:
            col += d_col
        else:
            line += d_line
            col = d_col
        tokens.append((line, col, length, ty, mods))
    check(any(t[3] == 8 and t[0] == 0 for t in tokens),
          "semantic token: comment type", str(tokens[:4]))
    check(any(t[3] == 9 for t in tokens),
          "semantic token: parameter type", str(tokens))
    check(tokens == sorted(tokens), "semantic tokens sorted for delta encoding")

    print("== workspace symbols / Arabic / close / shutdown ==")
    r = lsp.request("workspace/symbol", {"query": "disk_only"})
    check(len(r["result"]) == 1
          and r["result"][0]["location"]["uri"].endswith("/other.yev"),
          "workspace symbol finds unopened file on disk", str(r))
    r = lsp.request("workspace/symbol", {"query": "nested_fn"})
    check(len(r["result"]) == 1, "workspace symbol scans subdirectories", str(r))
    other_uri = (ws / "other.yev").as_uri()
    lsp.open_doc(other_uri, "fn buffer_only_fn() -> Int { return 1; }\n")
    r = lsp.request("workspace/symbol", {"query": "disk_only"})
    check(r["result"] == [], "open buffer overrides disk copy", str(r))
    r = lsp.request("workspace/symbol", {"query": "buffer_only"})
    check(len(r["result"]) == 1, "workspace symbol sees buffer symbol", str(r))

    arabic = ("fn \u062d\u0627\u0635\u0644(\u0623: Int) -> Int { return \u0623; }\n"
              "fn main() -> Int { let s: String = \"\U0001f600\"; "
              "println(\u062d\u0627\u0635\u0644(1)); return 0; }\n")
    uri = (ws / "arabic.yev").as_uri()
    notes = lsp.open_doc(uri, arabic)
    check(lsp.diagnostics(notes)[0]["diagnostics"] == [],
          "Arabic identifiers + emoji string: clean diagnostics")
    r = lsp.request("textDocument/definition", {
        "textDocument": {"uri": uri},
        "position": pos_of(arabic, "\u062d\u0627\u0635\u0644(1)", offset=1)})
    check(r["result"]["range"] == {"start": {"line": 0, "character": 3},
                                   "end": {"line": 0, "character": 7}},
          "Arabic definition range in UTF-16 units", str(r))
    r = lsp.request("textDocument/rename", {
        "textDocument": {"uri": uri},
        "position": pos_of(arabic, "\u062d\u0627\u0635\u0644(\u0623"),
        "newName": "\u0645\u062c\u0645\u0648\u0639"})
    edits = r["result"]["changes"][uri]
    check(len(edits) == 2, "Arabic rename produces 2 edits", str(edits))

    lsp.notes.clear()
    lsp.notify("textDocument/didClose", {"textDocument": {"uri": bad_uri}})
    lsp.request("workspace/symbol", {"query": "__flush__"})
    closed = [n for n in lsp.notes
              if n.get("method") == "textDocument/publishDiagnostics"
              and n["params"]["uri"] == bad_uri
              and n["params"]["diagnostics"] == []]
    check(len(closed) == 1, "didClose clears diagnostics", str(lsp.notes))
    r = lsp.request("shutdown")
    check(r["result"] is None, "shutdown result null")
    r = lsp.request("textDocument/hover", {
        "textDocument": {"uri": main_uri},
        "position": {"line": 0, "character": 0}})
    check("error" in r, "request after shutdown refused", str(r))
    lsp.notify("exit")
    check(lsp.p.wait(timeout=5) == 0, "exit after shutdown is 0")

    # Exit without shutdown is an error exit.
    lsp2 = Lsp(YEVC)
    lsp2.request("initialize", {"capabilities": {}})
    lsp2.notify("exit")
    check(lsp2.p.wait(timeout=5) == 1, "exit without shutdown is 1")

    # Opt-in lint diagnostics.
    lsp3 = Lsp(YEVC)
    lsp3.request("initialize", {
        "capabilities": {},
        "initializationOptions": {"lintDiagnostics": True}})
    lint_src = ("fn unused_helper() -> Int { return 1; }\n"
                "fn main() -> Int { return 0; }\n")
    notes = lsp3.open_doc((ws / "lint.yev").as_uri(), lint_src)
    diags = lsp3.diagnostics(notes)[0]["diagnostics"]
    check(any(d["severity"] == 2 and d["source"] == "yev-lint" for d in diags),
          "opt-in lint warnings published as severity 2", str(diags))
    lsp3.request("shutdown")
    lsp3.notify("exit")
    lsp3.p.wait(timeout=5)


def studio_server(extra_args):
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", "0", "--no-registry",
         "--yevc", str(YEVC)] + extra_args,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    line = ""
    match = None
    for _ in range(20):
        line = proc.stdout.readline()
        if not line:
            break
        match = re.search(r"http://([\d.]+:\d+)/", line)
        if match:
            break
    if not match:
        proc.kill()
        raise RuntimeError(f"studio did not start: {line}")
    return proc, f"http://{match.group(1)}"


def http(base, path, payload=None, headers=None, raw=None):
    data = raw
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode()
        hdrs.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(base + path, data=data, headers=hdrs,
                                     method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def studio_tests():
    print("== Studio UI + API ==")
    proc, base = studio_server([])
    try:
        status, ui = http(base, "/")
        check(status == 200 and 'lang="ar" dir="rtl"' in ui,
              "Studio UI is Arabic RTL")
        for marker in ('id="highlight"', 'id="btn-build"', 'id="btn-test"',
                       'id="diagnostics"', 'id="expected"', "localStorage",
                       'id="btn-open"', 'id="btn-download"'):
            check(marker in ui, f"Studio UI has {marker}")
        status, body = http(base, "/api/health")
        check(status == 200 and json.loads(body)["ok"], "health ok", body)
        hello = {"source": "fn main() -> Int { println(6 * 7); return 0; }"}
        status, body = http(base, "/api/run", hello)
        data = json.loads(body)
        check(data["ok"] and data["stdout"] == "42\n" and data["diagnostics"] == [],
              "run executes real program", body)
        status, body = http(base, "/api/build", hello)
        data = json.loads(body)
        check(data["ok"] and data["phase"] == "build" and data["binary_size"] > 0,
              "build reports binary size", body)
        status, body = http(base, "/api/test",
                            {"source": hello["source"], "expected": "42\n"})
        data = json.loads(body)
        check(data["ok"] and "1/1 tests passed" in data["stdout"],
              "test passes with matching expected output", body)
        status, body = http(base, "/api/test",
                            {"source": hello["source"], "expected": "43\n"})
        data = json.loads(body)
        check(not data["ok"] and "FAIL" in data["stdout"],
              "test fails with wrong expected output", body)
        broken = {"source": "fn main() -> Int { return true; }"}
        status, body = http(base, "/api/check", broken)
        data = json.loads(body)
        check(not data["ok"] and len(data["diagnostics"]) == 1
              and data["diagnostics"][0]["code"] == "E102"
              and data["diagnostics"][0]["line"] == 1,
              "check returns structured diagnostics", body)
        status, body = http(base, "/api/run", broken)
        data = json.loads(body)
        check(not data["ok"] and data["phase"] == "build"
              and data["diagnostics"],
              "run of broken code reports build phase + diagnostics", body)
        status, body = http(base, "/api/format",
                            {"source": "fn main() -> Int {println(1);return 0;}"})
        data = json.loads(body)
        check(data["ok"] and "    println(1);" in data["formatted"],
              "format returns formatted source", body)
        echo = {"source": "fn main() -> Int { println(input()); "
                          "println(input()); return 0; }",
                "stdin": "first\nsecond\n"}
        status, body = http(base, "/api/run", echo)
        data = json.loads(body)
        check(data["ok"] and data["stdout"] == "first\nsecond\n",
              "run passes multiline stdin", body)
        status, body = http(base, "/api/nope", hello)
        check(status == 404 and "/api/build" in body and "/api/test" in body,
              "unknown route lists build/test", body)

        print("== Studio guards (CSRF) ==")
        host = base.split("://", 1)[1]
        status, _ = http(base, "/api/run", hello,
                         headers={"Origin": "https://evil.example"})
        check(status == 403, "cross-origin POST refused (403)", str(status))
        status, _ = http(base, "/api/run", hello,
                         headers={"Sec-Fetch-Site": "cross-site"})
        check(status == 403, "Sec-Fetch-Site cross-site refused", str(status))
        status, _ = http(base, "/api/run", raw=json.dumps(hello).encode(),
                         headers={"Content-Type": "text/plain"})
        check(status == 415, "non-JSON content type refused (415)", str(status))
        status, body = http(base, "/api/run", hello,
                            headers={"Origin": f"http://{host}"})
        check(status == 200 and json.loads(body)["ok"],
              "same-origin POST allowed", body)

        print("== Studio examples all run ==")
        examples = re.findall(r'(\w+|"class"): \[(.*?)\]\.join', ui, re.S)
        check(len(examples) == 5, "five bundled examples", str(len(examples)))
        for name, body_lines in examples:
            lines = re.findall(r"'((?:[^'\\]|\\.)*)'", body_lines)
            source = "\n".join(
                line.encode().decode("unicode_escape") for line in lines)
            status, body = http(base, "/api/run", {"source": source})
            data = json.loads(body)
            check(data["ok"] and data["stdout"].strip() != "",
                  f"example {name} runs with output",
                  f"{data.get('phase')} {data.get('stderr', '')[:200]}")
    finally:
        proc.kill()
        proc.wait(timeout=5)

    print("== Studio token guard ==")
    proc, base = studio_server(["--token", "wave8-secret"])
    try:
        hello = {"source": "fn main() -> Int { println(1); return 0; }"}
        status, _ = http(base, "/api/run", hello)
        check(status == 401, "token server: run without token refused", str(status))
        status, _ = http(base, "/api/health")
        check(status == 401, "token server: health without token refused", str(status))
        status, body = http(base, "/api/run", hello,
                            headers={"Authorization": "Bearer wave8-secret"})
        check(status == 200 and json.loads(body)["ok"],
              "token server: bearer token accepted", body)
        status, _ = http(base, "/api/run", hello,
                         headers={"Authorization": "Bearer wrong"})
        check(status == 401, "token server: wrong token refused", str(status))
    finally:
        proc.kill()
        proc.wait(timeout=5)


def main():
    if not YEVC.exists() or not STUDIO.exists():
        print("build first: cargo build && (cd studio && cargo build)")
        return 2
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="yev-deep8-", dir=_check_tmp_parent()) as tmp:
        lsp_tests(tmp)
    studio_tests()
    print(f"\n{CHECKS} checks, {len(FAILURES)} failures "
          f"({time.time() - started:.1f}s)")
    if FAILURES:
        print("FAILED:", "; ".join(FAILURES))
        return 1
    print("CHECK DEEPEN8 STUDIO PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
