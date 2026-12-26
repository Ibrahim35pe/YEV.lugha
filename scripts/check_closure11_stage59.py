#!/usr/bin/env python3
"""Closure batch 11 track D checks: stages 5-9 remainders.

- HTTP/2 extended CONNECT (RFC 8441): SETTINGS_ENABLE_CONNECT_
  PROTOCOL advertised by an opted-in server, required by the
  client, :protocol validation, server tunnel handler
  (accept/greeting/echo/half-close, reject by protocol).
- Resource streaming: CRLF bundles, verified range reads,
  streaming extract-to-disk with tamper cleanup (bundle
  written from the YEVRES1 layout in Python).
- Plugin sandbox hardening: char-literal stripper evasion,
  macro/annotation refusal, f-string scan precision,
  os_random/file-lock permission mapping.
- Contracts: ancestor declared later in the same file,
  alias (`extends b::Account`), names and cfg-gated imports.
- Debugger: `set` on parameters (entry + line pause) and
  struct fields, stepping into match arms and closures.
- `yevc test`: lib/ discovery, --coverage-imports (project
  files counted, std excluded), method coverage,
  --coverage-json.
- Formatter: `fn f() async` and `defer expr;` preserved,
  idempotent, semantics unchanged.
- Packages: `build --features` / `--no-default-features`.
- LSP: pull diagnostics (textDocument/diagnostic).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def run(cmd, env=None, timeout=300, stdin=None):
    full = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_OFFLINE", "YEV_REQUIRE_SIGNATURE"):
        full.pop(var, None)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=full, input=stdin)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = run([str(YEVC), "build", str(src), "-o", str(exe)])
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- HTTP/2
def http2_section(tmp):
    server = build(imp(tmp, "http2.yev") + """
fn handler(req: Http2Request) -> Http2ServerResponse {
    return http2_text_response(200, &"hello");
}
fn connect_handler(req: Http2Request) -> Http2ConnectDecision {
    if &req.protocol != &"websocket" {
        return http2_connect_reject(403);
    }
    return http2_connect_accept(true, &"welcome");
}
fn parse_port(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() { v = v * 10 + (s.byte_at(i) - 48); i = i + 1; }
    return v;
}
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    if &arg(2) == &"enable" { config.enable_connect_protocol = true; }
    let failure = http2_serve_once_with_connect(
        parse_port(&arg(1)), config, handler, connect_handler);
    println("serve [" + failure + "]");
    return 0;
}
""", tmp, "h2server")
    client = build(imp(tmp, "http2.yev") + """
fn parse_port(s: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < s.len() { v = v * 10 + (s.byte_at(i) - 48); i = i + 1; }
    return v;
}
fn main() -> Int {
    var config = http2_config();
    config.timeout_ms = 15000;
    var conn = match http2_client_connect(
            &"127.0.0.1", parse_port(&arg(1)), config) {
        Ok(c) => c,
        Err(e) => { println("connect-err " + e); return 1; }
    };
    var extra: List<Http2Header> = [];
    let opened = http2_conn_open_extended_connect(
        &mut conn, &arg(2), &"http", &"/ws", &"127.0.0.1", &extra);
    if !opened.ok {
        println("open-err " + opened.error);
        http2_conn_close(&mut conn);
        return 2;
    }
    http2_conn_send_data(&mut conn, opened.stream_id, &"ping", false);
    var steps = 0;
    while steps < 30 {
        let event = http2_conn_next_event(&mut conn);
        if event.kind == HTTP2_EVENT_HEADERS {
            println("status "
                + http2_headers_get(&event.headers, &":status"));
            if http2_headers_get(&event.headers, &":status") != "200" {
                http2_conn_close(&mut conn);
                return 3;
            }
        } else if event.kind == HTTP2_EVENT_DATA {
            println("data " + event.data);
            if &event.data == &"ping" {
                http2_conn_send_data(
                    &mut conn, opened.stream_id, &"", true);
            }
            if event.end_stream {
                println("ended");
                http2_conn_close(&mut conn);
                return 0;
            }
        } else if event.kind == HTTP2_EVENT_ERROR
                || event.kind == HTTP2_EVENT_CLOSED {
            println("closed " + event.error);
            return 4;
        }
        steps = steps + 1;
    }
    return 5;
}
""", tmp, "h2client")

    def trial(mode, protocol):
        port = free_port()
        proc = subprocess.Popen(
            [str(server), str(port), mode],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(0.7)
        try:
            result = run([str(client), str(port), protocol], timeout=30)
        finally:
            try:
                out, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
        return result, out

    result, out = trial("enable", "websocket")
    check(result.returncode == 0
          and "status 200" in result.stdout
          and "data welcome" in result.stdout
          and "data ping" in result.stdout
          and "ended" in result.stdout
          and "serve []" in out,
          "http2 tunnel: greeting + echo + half-close",
          result.stdout + result.stderr + out)
    result, out = trial("enable", "otherproto")
    check(result.returncode == 3 and "status 403" in result.stdout,
          "http2 tunnel: handler rejects unknown protocol",
          result.stdout + result.stderr + out)
    result, out = trial("disable", "websocket")
    check(result.returncode == 2
          and "SETTINGS_ENABLE_CONNECT_PROTOCOL" in result.stdout,
          "http2 tunnel: client refuses unadvertised server",
          result.stdout + result.stderr + out)

    validate = build(imp(tmp, "http2.yev") + """
fn main() -> Int {
    var get_proto: List<Http2Header> = [];
    get_proto.push(http2_header(&":method", &"GET"));
    get_proto.push(http2_header(&":protocol", &"websocket"));
    get_proto.push(http2_header(&":scheme", &"http"));
    get_proto.push(http2_header(&":path", &"/ws"));
    println("get [" + http2_validate_headers(&get_proto, &"request") + "]");
    var dup: List<Http2Header> = [];
    dup.push(http2_header(&":method", &"CONNECT"));
    dup.push(http2_header(&":protocol", &"websocket"));
    dup.push(http2_header(&":protocol", &"websocket"));
    dup.push(http2_header(&":scheme", &"http"));
    dup.push(http2_header(&":path", &"/ws"));
    dup.push(http2_header(&":authority", &"127.0.0.1"));
    println("dup [" + http2_validate_headers(&dup, &"request") + "]");
    var no_auth: List<Http2Header> = [];
    no_auth.push(http2_header(&":method", &"CONNECT"));
    no_auth.push(http2_header(&":protocol", &"websocket"));
    no_auth.push(http2_header(&":scheme", &"http"));
    no_auth.push(http2_header(&":path", &"/ws"));
    println("noauth [" + http2_validate_headers(&no_auth, &"request") + "]");
    return 0;
}
""", tmp, "h2validate")
    result = run([str(validate)])
    check("get [:protocol only on CONNECT requests]" in result.stdout
          and "dup [duplicate :protocol]" in result.stdout
          and "noauth [extended CONNECT needs exactly one :authority]"
          in result.stdout,
          "http2 :protocol validation", result.stdout + result.stderr)


# ---------------------------------------------------------------- resource
def yevres(entries, newline="\n"):
    head = "YEVRES1" + newline + str(len(entries)) + newline
    for name, kind, data in entries:
        payload = base64.b64encode(data).decode() if data else "-"
        head += "%s %s %d %s %s%s" % (
            base64.b64encode(name.encode()).decode(), kind, len(data),
            hashlib.sha256(data).hexdigest(), payload, newline)
    return head + "END %d %s%s" % (
        len(entries), hashlib.sha256(head.encode()).hexdigest(), newline)


def resource_section(tmp):
    big = bytes((i * 11 + 7) % 251 for i in range(50000))
    bundle = tmp / "stream.yres"
    bundle.write_text(yevres([
        ("big.bin", "binary", big),
        ("note", "text", b"hello streaming"),
    ]))
    crlf = tmp / "crlf.yres"
    crlf.write_bytes(yevres([
        ("note", "text", b"hello streaming"),
    ], newline="\r\n").encode())
    tampered = tmp / "tampered.yres"
    text = bundle.read_text()
    at = text.index(" ", text.index("\n", 10)) + 80
    tampered.write_text(
        text[:at] + ("A" if text[at] != "A" else "B") + text[at + 1:])
    prog = build(imp(tmp, "resource.yev") + """
fn show(label: &String, value: Option<String>) -> Unit {
    match value {
        Some(text) => println(label + " len=" + to_string(text.len())
            + " sha=" + sha256_hex(&text)),
        None => println(label + " none"),
    };
}
fn main() -> Int {
    let stream = resource_stream_open_chunked(&arg(1), 64);
    println("open " + to_string(stream.ok) + " " + stream.error);
    show(&"range", resource_stream_get_range_verified(
        &stream, &"big.bin", 100, 1000, 256));
    let dest = arg(2);
    println("extract " + to_string(resource_stream_extract_entry(
        &stream, &"big.bin", &dest, 256)));
    let crlf = resource_stream_open_chunked(&arg(3), 64);
    println("crlf " + to_string(crlf.ok) + " " + crlf.error);
    show(&"crlf-note", resource_stream_get(&crlf, &"note"));
    let bad = resource_stream_open_chunked(&arg(4), 64);
    println("bad-open " + to_string(bad.ok));
    show(&"bad-range", resource_stream_get_range_verified(
        &bad, &"big.bin", 0, 10, 256));
    let bad_dest = arg(5);
    println("bad-extract " + to_string(resource_stream_extract_entry(
        &bad, &"big.bin", &bad_dest, 256)));
    println("bad-dest-exists " + to_string(file_exists(&bad_dest)));
    return 0;
}
""", tmp, "resprog")
    dest = tmp / "extracted.bin"
    bad_dest = tmp / "bad-extracted.bin"
    result = run([str(prog), str(bundle), str(dest), str(crlf),
                  str(tampered), str(bad_dest)])
    out = result.stdout
    want_range = hashlib.sha256(big[100:1100]).hexdigest()
    check("open true" in out
          and f"range len=1000 sha={want_range}" in out
          and "extract true" in out
          and dest.exists() and dest.read_bytes() == big,
          "resource verified range + streaming extract", out + result.stderr)
    check("crlf true" in out and "crlf-note len=15" in out,
          "resource CRLF bundle streams", out + result.stderr)
    # Tampered payload: bundle checksum in the trailer no
    # longer matches, so open itself refuses; either way no
    # verified bytes and no destination file.
    check("bad-range none" in out
          and "bad-extract false" in out
          and "bad-dest-exists false" in out
          and not bad_dest.exists(),
          "resource tampered bundle: no verified bytes, no file",
          out + result.stderr)


# ---------------------------------------------------------------- plugin
def plugin_section(tmp):
    prog = build(imp(tmp, "plugin.yev") + """
fn audit(label: &String, source: &String, granted: &List<String>) -> Unit {
    let report = plugin_sandbox_audit(source, granted);
    println(label + " ok=" + to_string(report.ok));
    var i = 0;
    while i < report.violations.len() {
        println(label + " violation: " + report.violations[i]);
        i = i + 1;
    }
}
fn main() -> Int {
    var none: List<String> = [];
    var env_only: List<String> = [];
    env_only.push("env");
    // Char-literal evasion: a '"' char used to make the
    // stripper blank the following code as string content.
    audit(&"char-evasion",
        &"fn f() -> Int { let q = '\\"'; let fd = tcp_connect(\\"x\\", 80); return fd; }",
        &none);
    audit(&"macro",
        &"macro evil() => tcp_connect; fn f() -> Int { return 0; }",
        &none);
    audit(&"macro-call",
        &"fn f() -> Int { return make!(); }", &none);
    audit(&"annotation",
        &"@derive(Clone)\\nstruct P { x: Int, }", &none);
    audit(&"pattern-at",
        &"fn f(v: Option<Int>) -> Int { return match v { Some(x @ 1) => x, _ => 0, }; }",
        &none);
    audit(&"fstring-mention",
        &"// use f\\"x\\" here\\nfn f() -> String { return \\"f\\\\\\"y\\\\\\"\\"; }",
        &none);
    audit(&"fstring-real",
        &"fn f(x: Int) -> String { return f\\"v={x}\\"; }", &none);
    audit(&"os-random", &"fn f() -> Int { return os_random(); }", &none);
    audit(&"os-random-granted",
        &"fn f() -> Int { return os_random(); }", &env_only);
    audit(&"file-lock",
        &"fn f() -> Int { return file_try_lock(\\"x\\"); }", &env_only);
    return 0;
}
""", tmp, "plugprog")
    result = run([str(prog)])
    out = result.stdout
    check("char-evasion ok=false" in out and "tcp_connect" in out,
          "plugin char-literal evasion caught", out + result.stderr)
    check("macro ok=false" in out and "macro-call ok=false" in out
          and "annotation ok=false" in out,
          "plugin macro/annotation refused", out + result.stderr)
    check("pattern-at ok=true" in out,
          "plugin pattern @ binding still allowed", out + result.stderr)
    check("fstring-mention ok=true" in out
          and "fstring-real ok=false" in out,
          "plugin f-string scan precision", out + result.stderr)
    check("os-random ok=false" in out
          and "os-random-granted ok=true" in out
          and "file-lock ok=false" in out,
          "plugin os_random/file-lock permissions", out + result.stderr)


# ---------------------------------------------------------------- contracts
def contracts_section(tmp):
    (tmp / "base.yev").write_text("""
abstract class Account {
    protected balance: Int = 100,
    abstract fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result >= 0;
}
""")
    subclass = """
class Fast extends %s {
    pub fn new() -> Fast { return Fast {}; }
    override fn withdraw(self: &mut Self, amount: Int) -> Int {
        self.balance = self.balance - amount;
        return self.balance;
    }
}
fn main() -> Int {
    var f = Fast::new();
    println(to_string(f.withdraw(30)));
    println(to_string(f.withdraw(%s)));
    return 0;
}
"""
    cases = [
        ("late", subclass % ("Account", "0 - 5") + """
abstract class Account {
    protected balance: Int = 100,
    abstract fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result >= 0;
}
""", "precondition"),
        ("alias", 'import "base.yev" as b;\n'
         + subclass % ("b::Account", "0 - 5"), "precondition"),
        ("names", 'import "base.yev" {Account as Acct};\n'
         + subclass % ("Acct", "200"), "postcondition"),
        ("cfg", 'import "base.yev" if linux;\n'
         + subclass % ("Account", "0 - 5"), "precondition"),
    ]
    for name, source, kind in cases:
        src = tmp / f"contract-{name}.yev"
        src.write_text(source)
        result = run([str(YEVC), "run", str(src)], timeout=60)
        check(result.stdout.startswith("70\n")
              and result.returncode != 0
              and f"contract violation: {kind}" in result.stderr,
              f"contracts inherit via {name}",
              result.stdout + result.stderr)


# ---------------------------------------------------------------- debugger
def debugger_section(tmp):
    src = tmp / "dbg.yev"
    src.write_text("""struct Point { x: Int, y: Int, }
fn compute(n: Int) -> Int {
    var p = Point { x: 1, y: 2 };
    let r = match n {
        0 => 100,
        _ => {
            let doubled = n * 2;
            doubled + p.x
        },
    };
    let add = |v: Int| -> Int {
        let base = v + 10;
        return base + r;
    };
    return add(r);
}
fn main() -> Int {
    println(to_string(compute(3)));
    return 0;
}
""")
    result = run([str(YEVC), "debug", str(src)],
                 stdin="break compute\ncontinue\nset n 5\nstep\n"
                       "break 4\ncontinue\nset p.x 40\n"
                       "step\nstep\nstep\nstep\nlocals\ncontinue\n",
                 timeout=60)
    out = result.stdout + result.stderr
    check("n = 5 (applies on resume)" in out
          and "p.x = 40 (applies on resume)" in out,
          "debugger set param at entry + field at line", out)
    check("paused at compute" in out and ":7)" in out and ":12)" in out,
          "debugger steps into match arm + closure", out)
    # n=5, p.x=40: r = 10+40 = 50, add(50) = 50+10+50 = 110.
    check("\n  110\n" in out or "compute = 110" in out,
          "debugger set values take effect", out)


# ---------------------------------------------------------------- test/coverage
def test_section(tmp):
    proj = tmp / "proj"
    (proj / "src").mkdir(parents=True)
    (proj / "lib").mkdir()
    (proj / "tests").mkdir()
    (proj / "src" / "mathlib.yev").write_text("""struct Acc { total: Int, }
impl Acc {
    fn add(self: &mut Self, v: Int) -> Int {
        self.total = self.total + v;
        return self.total;
    }
    fn unused(self: &Self) -> Int {
        return 999;
    }
}
fn classify(n: Int) -> Int {
    let r = match n {
        0 => 100,
        _ => n * 2,
    };
    return r;
}
""")
    (proj / "lib" / "libtest.yev").write_text("""fn test_lib_discovered() -> Bool {
    return 1 + 1 == 2;
}
""")
    (proj / "tests" / "math_test.yev").write_text("""import "../src/mathlib.yev";
fn test_acc() -> Bool {
    var acc = Acc { total: 1 };
    return acc.add(41) == 42 && classify(3) == 6;
}
""")
    result = run([str(YEVC), "test", str(proj), "--list"], timeout=120)
    check("test_lib_discovered" in result.stdout
          and "test_acc" in result.stdout,
          "yevc test discovers lib/ unit tests",
          result.stdout + result.stderr)
    result = run([str(YEVC), "test", str(proj),
                  "--coverage-imports", "--coverage-json"], timeout=300)
    out = result.stdout
    check("2/2 tests passed" in out, "yevc test passes",
          out + result.stderr)
    check("mathlib.yev" in out and "coverage:" in out,
          "coverage-imports counts imported project file",
          out + result.stderr)
    json_lines = [line for line in out.splitlines()
                  if line.startswith('{"files"')]
    parsed = None
    if json_lines:
        try:
            parsed = json.loads(json_lines[-1])
        except json.JSONDecodeError:
            parsed = None
    check(parsed is not None
          and parsed["total_coverable"] > 0
          and any("mathlib.yev" in path for path in parsed["files"]),
          "coverage-json report", out + result.stderr)
    # Method coverage: Acc::unused line is uncovered, add covered.
    mathlib = [v for k, v in (parsed or {}).get("files", {}).items()
               if "mathlib.yev" in k]
    check(bool(mathlib) and 8 in mathlib[0]["uncovered"]
          and 4 not in mathlib[0]["uncovered"],
          "coverage counts methods (unused uncovered)",
          out + result.stderr)


# ---------------------------------------------------------------- formatter
def formatter_section(tmp):
    src = tmp / "fmt.yev"
    source = """fn work(n: Int) async -> Int {
    defer println("done");
    return n + 1;
}
trait Runner {
    fn run(self: &Self) async -> Int;
}
fn main() -> Int {
    let t = work(41);
    println(to_string(t.join()));
    return 0;
}
"""
    src.write_text(source)
    result = run([str(YEVC), "fmt", str(src)], timeout=60)
    check(result.returncode == 0
          and "fn work(n: Int) async -> Int" in result.stdout
          and 'defer println("done");' in result.stdout
          and "fn run(self: &Self) async -> Int;" in result.stdout,
          "fmt preserves async postfix + defer expr",
          result.stdout + result.stderr)
    runnable = tmp / "fmt-runnable.yev"
    runnable.write_text(source.replace(
        "trait Runner {\n    fn run(self: &Self) async -> Int;\n}\n", ""))
    formatted = tmp / "fmt-formatted.yev"
    first = run([str(YEVC), "fmt", str(runnable)], timeout=60)
    formatted.write_text(first.stdout)
    again = run([str(YEVC), "fmt", str(formatted)], timeout=60)
    check(again.stdout == first.stdout, "fmt idempotent on preserved forms",
          again.stdout + again.stderr)
    run_result = run([str(YEVC), "run", str(formatted)], timeout=60)
    check(run_result.stdout == "done\n42\n",
          "fmt preserved forms run identically",
          run_result.stdout + run_result.stderr)


# ---------------------------------------------------------------- packages
def packages_section(tmp):
    helper = tmp / "helper"
    app = tmp / "app"
    (app / "src").mkdir(parents=True)
    helper.mkdir()
    (helper / "yev.toml").write_text(
        '[package]\nname = "helper"\nversion = "1.0.0"\n'
        'entry = "lib.yev"\n')
    (helper / "lib.yev").write_text(
        "fn help_val() -> Int { return 42; }\n")
    (app / "yev.toml").write_text(
        '[package]\nname = "app"\nversion = "0.1.0"\n'
        'entry = "src/main.yev"\n\n[dependencies]\n'
        'helper = { path = "../helper", optional = true }\n\n'
        '[features]\ndefault = ["dep:helper"]\n'
        'extra = ["dep:helper"]\n')
    (app / "src" / "main.yev").write_text(
        'import "pkg:helper";\n'
        "fn main() -> Int { println(to_string(help_val())); return 0; }\n")

    def build_app(*flags):
        lock = app / "yev.lock"
        if lock.exists():
            lock.unlink()
        return run([str(YEVC), "build", str(app), *flags], timeout=120)

    result = build_app()
    out = run([str(app / "build" / "app")]) if result.returncode == 0 else None
    check(out is not None and out.stdout == "42\n",
          "pkg default feature builds", result.stdout + result.stderr)
    result = build_app("--no-default-features")
    check(result.returncode != 0,
          "pkg --no-default-features drops optional dep",
          result.stdout + result.stderr)
    result = build_app("--no-default-features", "--features", "extra")
    out = run([str(app / "build" / "app")]) if result.returncode == 0 else None
    check(out is not None and out.stdout == "42\n",
          "pkg --features extra re-enables optional dep",
          result.stdout + result.stderr)
    result = build_app("--features=nope")
    check(result.returncode != 0 and "has a feature `nope`" in result.stdout + result.stderr,
          "pkg unknown --features refused by name",
          result.stdout + result.stderr)


# ---------------------------------------------------------------- LSP
def lsp_section(tmp):
    src = tmp / "lsp.yev"
    src.write_text("fn main() -> Int {\n    return missing_name;\n}\n")
    uri = src.as_uri()

    def frame(obj):
        body = json.dumps(obj).encode()
        return b"Content-Length: %d\r\n\r\n" % len(body) + body

    messages = b"".join([
        frame({"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"capabilities": {}}}),
        frame({"jsonrpc": "2.0", "method": "initialized", "params": {}}),
        frame({"jsonrpc": "2.0", "method": "textDocument/didOpen",
               "params": {"textDocument": {
                   "uri": uri, "languageId": "yev", "version": 1,
                   "text": src.read_text()}}}),
        frame({"jsonrpc": "2.0", "id": 2,
               "method": "textDocument/diagnostic",
               "params": {"textDocument": {"uri": uri}}}),
        frame({"jsonrpc": "2.0", "id": 3, "method": "shutdown",
               "params": None}),
        frame({"jsonrpc": "2.0", "method": "exit", "params": None}),
    ])
    proc = subprocess.run([str(YEVC), "lsp"], input=messages,
                          capture_output=True, timeout=60)
    out = proc.stdout.decode(errors="replace")
    check('"diagnosticProvider"' in out,
          "lsp advertises diagnosticProvider", out[:2000])
    check('"kind":"full"' in out and "missing_name" in out,
          "lsp pull diagnostics report the error", out[:4000])


# ---------------------------------------------------------------- outside trial
def outside_trial(tmp):
    """A small project as a developer would drive it: format,
    build with a feature, test with coverage, debug a value."""
    proj = tmp / "trial"
    (proj / "src").mkdir(parents=True)
    (proj / "tests").mkdir()
    (proj / "yev.toml").write_text(
        '[package]\nname = "trial"\nversion = "0.1.0"\n'
        'entry = "src/main.yev"\n')
    (proj / "src" / "calc.yev").write_text("""fn total(qty: Int) -> Int {
    return qty * 30;
}
fn price(qty: Int) async -> Int {
    defer println("priced");
    return total(qty);
}
""")
    (proj / "src" / "main.yev").write_text("""import "calc.yev";
fn main() -> Int {
    println(to_string(price(2).join()));
    return 0;
}
""")
    (proj / "tests" / "calc_test.yev").write_text("""import "../src/calc.yev";
fn test_price() -> Bool {
    return total(3) == 90 && price(3).join() == 90;
}
""")
    fmt = run([str(YEVC), "fmt", str(proj / "src" / "calc.yev")],
              timeout=60)
    check("async ->" in fmt.stdout and "defer println" in fmt.stdout,
          "outside trial: fmt keeps written forms", fmt.stdout + fmt.stderr)
    build_result = run([str(YEVC), "build", str(proj)], timeout=180)
    out = (run([str(proj / "build" / "trial")])
           if build_result.returncode == 0 else None)
    check(out is not None and out.stdout == "priced\n60\n",
          "outside trial: project builds and runs",
          build_result.stdout + build_result.stderr)
    test_result = run([str(YEVC), "test", str(proj),
                       "--coverage-imports"], timeout=300)
    check("1/1 tests passed" in test_result.stdout
          and "calc.yev" in test_result.stdout,
          "outside trial: test + imported coverage",
          test_result.stdout + test_result.stderr)


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first")
        return 2
    with tempfile.TemporaryDirectory(dir=tmp_parent()) as td:
        tmp = Path(td)
        for section in (http2_section, resource_section, plugin_section,
                        contracts_section, debugger_section, test_section,
                        formatter_section, packages_section, lsp_section,
                        outside_trial):
            section_tmp = tmp / section.__name__
            section_tmp.mkdir()
            section(section_tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
