#!/usr/bin/env python3
"""M9 Studio foundation: LSP initialize + live diagnostics."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def main():
    p = subprocess.Popen([YEVC, "lsp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(obj):
        body = json.dumps(obj).encode()
        p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        p.stdin.flush()

    def read():
        headers = {}
        while True:
            line = p.stdout.readline().decode().strip()
            if not line:
                break
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()
        return json.loads(p.stdout.read(int(headers["Content-Length"])))

    send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    r = read()
    assert r["result"]["serverInfo"]["name"] == "yev-lsp", r
    print("[ok] LSP initialize")

    send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
        "textDocument": {"uri": "file:///tmp/x.yev", "languageId": "yev",
                         "version": 1,
                         "text": "fn main() -> Int { return true; }\n"}}})
    r = read()
    diags = r["params"]["diagnostics"]
    assert len(diags) == 1 and diags[0]["code"] == "E102", r
    print("[ok] LSP publishes real checker diagnostic E102")

    send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
        "textDocument": {"uri": "file:///tmp/y.yev", "languageId": "yev",
                         "version": 1,
                         "text": "fn main() -> Int { return 0; }\n"}}})
    r = read()
    assert r["params"]["diagnostics"] == [], r
    print("[ok] LSP clean file has no diagnostics")

    send({"jsonrpc": "2.0", "id": 2, "method": "shutdown"})
    assert read()["result"] is None
    send({"jsonrpc": "2.0", "method": "exit"})
    assert p.wait(timeout=5) == 0
    print("\nM9 CHECK PASSED (LSP foundation; full Studio UI not yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
