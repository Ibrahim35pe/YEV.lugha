#!/usr/bin/env python3
"""Tools wave tests: LSP depth + formatter integrity.

End to end through the real `yevc` binary, as an outside
developer / editor would use it:

  * LSP over stdio JSON-RPC: initialize capabilities, diagnostics,
    documentSymbol (hierarchy, kinds, selection ranges),
    references (declaration in/out, strings/comments/member
    accesses excluded), prepareRename + rename (edits applied,
    result re-checked by `yevc check`; keyword/builtin/existing/
    malformed new names and local renames refused), formatting
    (edit equals `yevc fmt`, idempotent through the LSP,
    metaprogramming documents format as written, unparseable
    documents refused with an error instead of destructive
    output), semanticTokens
    full+range (delta-decoded and classified), workspace/symbol,
    hover/definition regression, unknown-method error,
    shutdown/exit.
  * Formatter sweep over EVERY `.yev` file in the repository:
    each file either formats idempotently (fmt(fmt(x)) == fmt(x)
    byte for byte) with its comments preserved -- including
    metaprogramming files (annotation/@derive/macro/reflection/
    named argument/default parameter/contract/actor), which a
    source-preserving parse keeps as written -- or does not
    parse at all (the intentional invalid fixtures). No refusal
    outcome is allowed. `fmt -w` on a metaprogramming file
    formats it in place and `--check` then passes.
  * Formatted-code semantics: runnable corpus programs are built
    and run before and after formatting; stdout and exit code
    must match exactly.

Usage: python3 tests/tools_wave/run_all.py
Env:   YEVC=/path/to/yevc to skip building the compiler.
"""

import glob
import json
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


def run(cmd, timeout=60, stdin=None):
    p = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, input=stdin)
    return p.returncode, p.stdout, p.stderr


def find_yevc():
    env = os.environ.get("YEVC")
    if env:
        return env
    target = os.environ.get("CARGO_TARGET_DIR", "/tmp/yev-tools-wave")
    env2 = dict(os.environ)
    env2["PATH"] = os.path.expanduser("~/.cargo/bin") + ":" + env2.get("PATH", "")
    env2["CARGO_TARGET_DIR"] = target
    p = subprocess.run(["cargo", "build"], cwd=ROOT, env=env2,
                       capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stdout[-2000:], p.stderr[-2000:])
        raise SystemExit("cargo build failed")
    return os.path.join(target, "debug", "yevc")


# ---------------------------------------------------------------- LSP

class Lsp:
    def __init__(self, yevc):
        self.p = subprocess.Popen([yevc, "lsp"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.next_id = 0
        self.notifications = []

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
            self.notifications.append(msg)

    def notify(self, method, params=None):
        self.send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def open_doc(self, uri, text):
        self.notifications.clear()
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": 1, "text": text}})
        # Diagnostics arrive as a notification; the next request
        # flushes it into self.notifications.
        return uri

    def diagnostics(self):
        out = []
        for n in self.notifications:
            if n.get("method") == "textDocument/publishDiagnostics":
                out.extend(n["params"]["diagnostics"])
        return out


DOC = """struct Point { x: Int, y: Int }
struct Holder { norm: Int }
enum Color { Red, Green(Int) }
const LIMIT: Int = 10;
fn norm(p: Point) -> Int { return p.x + LIMIT; }
fn main() -> Int {
    let s: String = "norm LIMIT";
    // norm in a comment
    let h: Holder = Holder { norm: 5 };
    println(h.norm);
    println(norm(Point { x: 1, y: 2 }));
    let c: Color = Color::Green(3);
    return 0;
}
"""


def pos_of(text, needle, occurrence=1):
    idx = -1
    for _ in range(occurrence):
        idx = text.index(needle, idx + 1)
    line = text[:idx].count("\n")
    col = idx - (text.rfind("\n", 0, idx) + 1)
    return {"line": line, "character": col}


def apply_edits(text, edits):
    lines = text.split("\n")
    def offset(p):
        return sum(len(l) + 1 for l in lines[:p["line"]]) + p["character"]
    spans = sorted(
        ((offset(e["range"]["start"]), offset(e["range"]["end"]), e["newText"])
         for e in edits), reverse=True)
    for start, end, new in spans:
        text = text[:start] + new + text[end:]
    return text


def lsp_tests(yevc, tmp):
    print("== LSP ==")
    lsp = Lsp(yevc)
    r = lsp.request("initialize", {"capabilities": {}})
    caps = r["result"]["capabilities"]
    for provider in ("documentSymbolProvider", "referencesProvider",
                     "documentFormattingProvider", "workspaceSymbolProvider"):
        check(caps.get(provider) is True, f"capability {provider}")
    check(caps.get("renameProvider", {}).get("prepareProvider") is True,
          "capability renameProvider.prepareProvider")
    legend = caps.get("semanticTokensProvider", {}).get("legend", {})
    check(legend.get("tokenTypes") == ["keyword", "function", "type",
                                       "variable", "property", "enumMember",
                                       "string", "number", "comment", "parameter"],
          "semantic token legend", str(legend))
    lsp.notify("initialized", {})

    uri = "file:///tmp/tools_wave_doc.yev"
    lsp.open_doc(uri, DOC)
    r = lsp.request("textDocument/documentSymbol",
                    {"textDocument": {"uri": uri}})
    check(lsp.diagnostics() == [], "clean doc: no diagnostics",
          str(lsp.diagnostics()))
    syms = r["result"]
    names = [s["name"] for s in syms]
    check(names == ["Point", "Holder", "Color", "LIMIT", "norm", "main"],
          "documentSymbol top-level names", str(names))
    kinds = {s["name"]: s["kind"] for s in syms}
    check(kinds == {"Point": 23, "Holder": 23, "Color": 10, "LIMIT": 14,
                    "norm": 12, "main": 12},
          "documentSymbol kinds", str(kinds))
    point = syms[0]
    check([c["name"] for c in point.get("children", [])] == ["x", "y"]
          and all(c["kind"] == 8 for c in point["children"]),
          "struct fields are children")
    color = syms[2]
    check([c["name"] for c in color.get("children", [])] == ["Red", "Green"]
          and color["children"][1]["detail"] == "(Int)",
          "enum variants are children with payload detail")
    norm_sym = syms[4]
    check(norm_sym["selectionRange"] == {
        "start": {"line": 4, "character": 3},
        "end": {"line": 4, "character": 7}},
        "selectionRange is the name token", str(norm_sym["selectionRange"]))
    check(norm_sym["range"]["start"]["line"] == 4
          and norm_sym["range"]["end"]["line"] == 4,
          "fn range covers its line")

    # References: declaration + one call; the string, the comment,
    # the field declaration/use and the struct-literal field named
    # `norm` must not match.
    at_call = pos_of(DOC, "norm(Point")
    r = lsp.request("textDocument/references", {
        "textDocument": {"uri": uri}, "position": at_call,
        "context": {"includeDeclaration": True}})
    refs = r["result"]
    check(len(refs) == 2, "references include declaration (2)",
          str(refs))
    check(refs[0]["range"]["start"] == {"line": 4, "character": 3},
          "first reference is the declaration")
    r = lsp.request("textDocument/references", {
        "textDocument": {"uri": uri}, "position": at_call,
        "context": {"includeDeclaration": False}})
    check(len(r["result"]) == 1, "references exclude declaration (1)")

    # prepareRename: ok on a use and on a local (wave 8), null on keyword/builtin.
    r = lsp.request("textDocument/prepareRename",
                    {"textDocument": {"uri": uri}, "position": at_call})
    check(r["result"]["placeholder"] == "norm"
          and r["result"]["range"]["start"] == at_call,
          "prepareRename on use", str(r))
    for label, needle in (("keyword", "return 0"),
                          ("builtin", "println(h")):
        p = pos_of(DOC, needle)
        r = lsp.request("textDocument/prepareRename",
                        {"textDocument": {"uri": uri}, "position": p})
        check(r["result"] is None, f"prepareRename null on {label}", str(r))

    # Rename norm -> magnitude; apply and re-check with yevc.
    r = lsp.request("textDocument/rename", {
        "textDocument": {"uri": uri}, "position": at_call,
        "newName": "magnitude"})
    edits = r["result"]["changes"][uri]
    check(len(edits) == 2, "rename produces 2 edits", str(edits))
    renamed = apply_edits(DOC, edits)
    check("fn magnitude(p: Point)" in renamed
          and "magnitude(Point" in renamed
          and '"norm LIMIT"' in renamed
          and "h.norm" in renamed and "norm: 5" in renamed,
          "rename touches only real occurrences")
    path = os.path.join(tmp, "renamed.yev")
    with open(path, "w") as fh:
        fh.write(renamed)
    rc, _so, se = run([yevc, "check", path])
    check(rc == 0, "renamed document passes yevc check", se[:200])

    for bad in ("fn", "println", "Point", "9x", "has space", ""):
        r = lsp.request("textDocument/rename", {
            "textDocument": {"uri": uri}, "position": at_call,
            "newName": bad})
        check(r.get("error", {}).get("code") == -32602,
              f"rename to {bad!r} refused", str(r))
    local_pos = pos_of(DOC, "let s")
    local_pos["character"] += 4
    r = lsp.request("textDocument/rename", {
        "textDocument": {"uri": uri}, "position": local_pos,
        "newName": "text"})
    check("result" in r and len(r["result"]["changes"][uri]) == 1,
          "rename of a local works (wave 8)", str(r))

    # Semantic tokens: delta-decode and classify.
    r = lsp.request("textDocument/semanticTokens/full",
                    {"textDocument": {"uri": uri}})
    data = r["result"]["data"]
    check(len(data) % 5 == 0 and len(data) > 0, "semantic data shape")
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
    doc_lines = DOC.split("\n")
    def text_at(tok):
        return doc_lines[tok[0]][tok[1]:tok[1] + tok[2]]
    by_text = {}
    for tok in tokens:
        by_text.setdefault(text_at(tok), []).append(tok)
    check(by_text["struct"][0][3] == 0, "keyword token type")
    check(any(t[3] == 2 and t[4] & 1 for t in by_text["Point"]),
          "type declaration token + declaration modifier")
    check(any(t[3] == 1 and t[4] & 1 for t in by_text["norm"]),
          "function declaration token")
    check(any(t[3] == 3 and t[4] & 2 for t in by_text["LIMIT"]),
          "const token is variable+readonly")
    check(any(t[3] == 6 for t in by_text.get('"norm LIMIT"', [])),
          "string token")
    check(any(t[3] == 7 for t in by_text.get("10", [])), "number token")
    check(any(t[3] == 4 for t in by_text.get("norm", [])
              if t[0] == 9), "member access is property")
    check(any(t[3] == 5 for t in by_text.get("Green", [])),
          "qualified variant is enumMember")
    r = lsp.request("textDocument/semanticTokens/range", {
        "textDocument": {"uri": uri},
        "range": {"start": {"line": 4, "character": 0},
                  "end": {"line": 4, "character": 60}}})
    rdata = r["result"]["data"]
    rlines = []
    line = 0
    for i in range(0, len(rdata), 5):
        line += rdata[i]
        rlines.append(line)
    check(rlines and all(l == 4 for l in rlines),
          "semantic range limited to requested line", str(rlines))

    # Workspace symbols over open documents.
    r = lsp.request("workspace/symbol", {"query": "norm"})
    check([s["name"] for s in r["result"]] == ["norm", "norm"],
          "workspace/symbol finds fn and field", str(r["result"]))
    check(any(s.get("containerName") == "Holder" for s in r["result"]),
          "workspace/symbol containerName for field")
    r = lsp.request("workspace/symbol", {"query": "zzz_nope"})
    check(r["result"] == [], "workspace/symbol no match is empty")

    # Hover / definition regression.
    r = lsp.request("textDocument/hover",
                    {"textDocument": {"uri": uri}, "position": at_call})
    check("fn norm" in r["result"]["contents"]["value"], "hover still works")
    r = lsp.request("textDocument/definition",
                    {"textDocument": {"uri": uri}, "position": at_call})
    check(r["result"]["range"]["start"] == {"line": 4, "character": 3},
          "definition still works")

    # Formatting through the LSP.
    messy = "fn   main( ) -> Int {\nprintln(  1 );\nreturn 0; }\n"
    muri = "file:///tmp/tools_wave_messy.yev"
    lsp.open_doc(muri, messy)
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": muri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    edits = r["result"]
    check(len(edits) == 1, "formatting returns one whole-document edit")
    formatted = apply_edits(messy, edits)
    mpath = os.path.join(tmp, "messy.yev")
    with open(mpath, "w") as fh:
        fh.write(messy)
    rc, cli_fmt, _se = run([yevc, "fmt", mpath])
    check(rc == 0 and formatted == cli_fmt,
          "LSP formatting equals `yevc fmt` output")
    lsp.notify("textDocument/didChange", {
        "textDocument": {"uri": muri, "version": 2},
        "contentChanges": [{"text": formatted}]})
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": muri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    check(r["result"] == [], "formatting an already-formatted doc is []")

    # Metaprogramming documents format as written; unparseable
    # documents are refused.
    meta = ("@derive(Debug)\nstruct User { name: String }\n"
            "fn main() -> Int { return 0; }\n")
    meta_uri = "file:///tmp/tools_wave_meta.yev"
    lsp.open_doc(meta_uri, meta)
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": meta_uri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    meta_formatted = apply_edits(meta, r.get("result") or [])
    check("@derive(Debug)" in meta_formatted
          and "struct User {\n    name: String,\n}" in meta_formatted,
          "LSP formatting formats @derive doc as written", str(r))
    bad_uri = "file:///tmp/tools_wave_bad.yev"
    lsp.open_doc(bad_uri, "fn main( -> Int { return 0; }\n")
    r = lsp.request("textDocument/formatting", {
        "textDocument": {"uri": bad_uri},
        "options": {"tabSize": 4, "insertSpaces": True}})
    check(r.get("error", {}).get("code") == -32602,
          "LSP formatting refuses unparseable doc", str(r))
    r = lsp.request("textDocument/documentSymbol",
                    {"textDocument": {"uri": bad_uri}})
    check(r["result"] == [], "documentSymbol on unparseable doc is []")

    # Arabic identifiers: UTF-16 positions, references, rename.
    arabic = ("fn جمع(a: Int, b: Int) -> Int { return a + b; }\n"
              "fn main() -> Int { println(جمع(20, 22)); return 0; }\n")
    auri = "file:///tmp/tools_wave_arabic.yev"
    lsp.open_doc(auri, arabic)
    r = lsp.request("textDocument/documentSymbol",
                    {"textDocument": {"uri": auri}})
    check([s["name"] for s in r["result"]] == ["جمع", "main"],
          "Arabic fn in documentSymbol", str(r["result"]))
    call_pos = pos_of(arabic, "جمع(20")
    r = lsp.request("textDocument/references", {
        "textDocument": {"uri": auri}, "position": call_pos,
        "context": {"includeDeclaration": True}})
    check(len(r["result"]) == 2, "Arabic references (2)", str(r["result"]))
    r = lsp.request("textDocument/rename", {
        "textDocument": {"uri": auri}, "position": call_pos,
        "newName": "حاصل"})
    edits = r["result"]["changes"][auri]
    renamed = apply_edits(arabic, edits)
    check("fn حاصل(" in renamed and "حاصل(20, 22)" in renamed,
          "Arabic rename edits apply cleanly", renamed)

    # Class (struct+methods merged), trait and impl symbols.
    shapes = ("trait Named { fn label(self: &Self) -> String; }\n"
              "class Counter { n: Int\n"
              "    fn bump(self: &mut Self) -> Unit { self.n += 1; }\n"
              "}\n"
              "struct Wrap { v: Int }\n"
              "impl Wrap { fn get(self: &Self) -> Int { return self.v; } }\n"
              "fn main() -> Int { return 0; }\n")
    suri = "file:///tmp/tools_wave_shapes.yev"
    lsp.open_doc(suri, shapes)
    r = lsp.request("textDocument/documentSymbol",
                    {"textDocument": {"uri": suri}})
    by_name = {s["name"]: s for s in r["result"]}
    check(by_name["Named"]["kind"] == 11
          and [c["name"] for c in by_name["Named"].get("children", [])]
          == ["label"],
          "trait symbol with method child", str(r["result"]))
    check([c["name"] for c in by_name["Counter"].get("children", [])]
          == ["n", "bump"],
          "class symbol merges fields and methods", str(by_name.get("Counter")))
    check("impl Wrap" in by_name
          and [c["name"] for c in by_name["impl Wrap"].get("children", [])]
          == ["get"],
          "impl symbol with method child", str(list(by_name)))

    r = lsp.request("textDocument/noSuchMethod", {})
    check(r.get("error", {}).get("code") == -32601,
          "unknown method is -32601", str(r))

    r = lsp.request("shutdown")
    check(r["result"] is None, "shutdown result null")
    lsp.notify("exit")
    check(lsp.p.wait(timeout=5) == 0, "exit after shutdown is 0")


# ---------------------------------------------------------------- fmt

def extract_comments(source):
    """Comments outside string literals, whitespace-normalized,
    mirroring the formatter's own extraction."""
    comments = []
    i, n = 0, len(source)
    while i < n:
        c = source[i]
        if c == '"' or (c == 'f' and i + 1 < n and source[i + 1] == '"'):
            if c == 'f':
                i += 1
            i += 1
            while i < n and source[i] not in '"\n':
                if source[i] == '\\':
                    i += 1
                i += 1
            i += 1
        elif source.startswith('//', i):
            j = source.find('\n', i)
            j = n if j < 0 else j
            comments.append(' '.join(source[i:j].split()))
            i = j
        elif source.startswith('/*', i):
            j = source.find('*/', i)
            j = n if j < 0 else j + 2
            comments.append(' '.join(source[i:j].split()))
            i = j
        else:
            i += 1
    return sorted(comments)


def fmt_sweep(yevc, tmp):
    print("== formatter sweep over every .yev file ==")
    files = sorted(glob.glob(os.path.join(ROOT, "**", "*.yev"),
                             recursive=True))
    formatted = meta_refused = parse_invalid = 0
    tmpfile = os.path.join(tmp, "sweep.yev")
    for path in files:
        rel = os.path.relpath(path, ROOT)
        with open(path) as fh:
            source = fh.read()
        rc, once, se = run([yevc, "fmt", path])
        if rc != 0:
            if "formatting refused" in se:
                meta_refused += 1
                check(once == "", f"{rel}: refusal prints nothing")
            else:
                parse_invalid += 1
            continue
        formatted += 1
        with open(tmpfile, "w") as fh:
            fh.write(once)
        rc2, twice, se2 = run([yevc, "fmt", tmpfile])
        check(rc2 == 0 and twice == once, f"{rel}: fmt idempotent",
              se2.strip()[:160])
        check(extract_comments(source) == extract_comments(once),
              f"{rel}: comments preserved")
    print(f"  sweep: {len(files)} files = {formatted} formatted + "
          f"{meta_refused} meta-refused + {parse_invalid} parse-invalid")
    check(formatted + meta_refused + parse_invalid == len(files),
          "sweep accounts for every file")
    check(formatted >= 178, f"most files format ({formatted})")
    check(meta_refused == 0, f"no file is refused ({meta_refused})")

    # `fmt -w` formats a metaprogramming file in place;
    # `--check` then passes and a second `-w` is a no-op.
    meta_src = os.path.join(ROOT, "tests/meta/valid/01_derive_struct.yev")
    copy = os.path.join(tmp, "meta_copy.yev")
    with open(meta_src, "rb") as fh:
        original = fh.read()
    with open(copy, "wb") as fh:
        fh.write(original)
    rc, _so, se = run([yevc, "fmt", "-w", copy])
    with open(copy, "rb") as fh:
        after = fh.read()
    check(rc == 0 and b"@derive(Debug, Eq, Clone, Default)" in after,
          "fmt -w formats meta file in place", se.strip()[:160])
    rc, _so, _se = run([yevc, "fmt", "--check", copy])
    check(rc == 0, "fmt --check passes after fmt -w on meta file")
    rc, _so, _se = run([yevc, "fmt", "-w", copy])
    with open(copy, "rb") as fh:
        check(rc == 0 and fh.read() == after,
              "second fmt -w on meta file is a no-op")


def formatted_semantics(yevc, tmp):
    print("== formatted code builds and runs identically ==")
    files = sorted(
        glob.glob(os.path.join(ROOT, "examples/*.yev"))
        + glob.glob(os.path.join(ROOT, "tests/acceptance/valid/*.yev"))
        + glob.glob(os.path.join(ROOT, "tests/deep/*.yev"))
        + glob.glob(os.path.join(ROOT, "tests/runtime/*.yev")))
    ran = 0
    for path in files:
        name = os.path.relpath(path, ROOT)
        if os.path.basename(path) in ("05_http_server.yev",
                                      "invalid_borrowed_closure_field.yev"):
            continue
        rc, formatted, _se = run([yevc, "fmt", path])
        if rc != 0:
            continue
        # Next to the original, so relative imports still resolve.
        fd, fpath = tempfile.mkstemp(
            dir=os.path.dirname(path), prefix=".tools_wave_fmt_",
            suffix=".yev")
        with os.fdopen(fd, "w") as fh:
            fh.write(formatted)
        results = {}
        for label, src in (("orig", path), ("fmt", fpath)):
            out = os.path.join(tmp, f"prog_{label}")
            rc, _so, se = run([yevc, "build", src, "-o", out])
            if rc != 0:
                results[label] = ("buildfail", se[:160])
                continue
            try:
                results[label] = run([out], timeout=10)
            except subprocess.TimeoutExpired:
                results[label] = ("timeout",)
        os.unlink(fpath)
        if results["orig"][0] == "buildfail":
            continue
        ran += 1
        check(results["orig"] == results["fmt"],
              f"{name}: formatted runs identically",
              f"orig={str(results['orig'])[:160]} fmt={str(results['fmt'])[:160]}")
    check(ran >= 15, f"formatted-semantics corpus ran ({ran} programs)")


def main():
    yevc = find_yevc()
    print(f"yevc: {yevc}")
    with tempfile.TemporaryDirectory(prefix="yev-tools-wave-") as tmp:
        lsp_tests(yevc, tmp)
        fmt_sweep(yevc, tmp)
        formatted_semantics(yevc, tmp)
    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f in FAILURES:
            print(f"  FAILED: {f}")
        return 1
    print("all tools_wave checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
