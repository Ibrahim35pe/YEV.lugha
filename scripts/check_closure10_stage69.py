#!/usr/bin/env python3
"""Closure batch 10 track E checks: stages 6-9 remainders.

Stage 6: TLS/X.509 P-521 + Ed448 certificates (OpenSSL is the
independent reference: it generates the chains, serves as the
TLS peer in both directions, and its chains must verify).
Stage 7: resource true disk streaming (bundle written from
the YEVRES1 layout in Python, opened with 64-byte chunks),
plugin source sandbox, contracts across files, `yevc test`
discovery + --list/--filter/--coverage.
Stage 9: formatter preservation (if let / while let /
let-else / interpolation / interface, idempotent), package
manager multiple versions, target dependencies and feature
unification (local registry fixtures).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import base64
import hashlib
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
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
        raise RuntimeError(f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- TLS
def openssl_chain(tmp, kind):
    """CA + leaf (SAN localhost) of the given key kind."""
    ca_key, ca_crt = tmp / f"{kind}-ca.key", tmp / f"{kind}-ca.crt"
    leaf_key, leaf_csr, leaf_crt = (tmp / f"{kind}.key", tmp / f"{kind}.csr",
                                    tmp / f"{kind}.crt")
    if kind == "p521":
        keygen = ["openssl", "ecparam", "-genkey", "-name", "secp521r1",
                  "-noout", "-out"]
    else:
        keygen = ["openssl", "genpkey", "-algorithm", "ED448", "-out"]
    for cmd in (
        keygen + [str(ca_key)],
        ["openssl", "req", "-new", "-x509", "-key", str(ca_key),
         "-out", str(ca_crt), "-days", "2", "-subj", f"/CN=YEV {kind} CA",
         "-addext", "basicConstraints=critical,CA:TRUE"],
        keygen + [str(leaf_key)],
        ["openssl", "req", "-new", "-key", str(leaf_key),
         "-out", str(leaf_csr), "-subj", "/CN=localhost"],
        ["openssl", "x509", "-req", "-in", str(leaf_csr),
         "-CA", str(ca_crt), "-CAkey", str(ca_key), "-CAcreateserial",
         "-out", str(leaf_crt), "-days", "2",
         "-extfile", "/dev/stdin"],
    ):
        stdin = "subjectAltName=DNS:localhost\n" if cmd[-1] == "/dev/stdin" else None
        r = run(cmd, stdin=stdin)
        if r.returncode != 0:
            raise RuntimeError(f"{cmd} failed: {r.stderr}")
    chain = tmp / f"{kind}-chain.pem"
    chain.write_text(leaf_crt.read_text() + ca_crt.read_text())
    return ca_crt, chain, leaf_key


def tls_section(tmp):
    if shutil.which("openssl") is None:
        check(False, "openssl available for TLS reference")
        return
    probe = build((ROOT / "tests/tls/x509_probe.yev").read_text()
                  .replace('"../../std/x509.yev"',
                           '"' + os.path.relpath(ROOT / "std/x509.yev", tmp) + '"'),
                  tmp, "x509_probe")
    client = build((ROOT / "tests/tls/tls_client.yev").read_text()
                   .replace('"../../std/tls.yev"',
                            '"' + os.path.relpath(ROOT / "std/tls.yev", tmp) + '"'),
                   tmp, "tls_client")
    server = build((ROOT / "tests/tls/tls_server.yev").read_text()
                   .replace('"../../std/tls.yev"',
                            '"' + os.path.relpath(ROOT / "std/tls.yev", tmp) + '"'),
                   tmp, "tls_server")
    chains = {}
    for kind in ("p521", "ed448"):
        ca, chain, key = openssl_chain(tmp, kind)
        chains[kind] = (ca, chain, key)
        r = run([str(probe), str(chain), str(ca), "localhost",
                 str(int(time.time()) + 60)])
        check(r.returncode == 0 and "X509 OK" in r.stdout,
              f"X.509 {kind} chain verifies (OpenSSL-generated)",
              r.stdout + r.stderr)
    # Cross-kind trust anchor must reject.
    r = run([str(probe), str(chains["ed448"][1]), str(chains["p521"][0]),
             "localhost", str(int(time.time()) + 60)])
    check(r.returncode != 0 and "REJECTED" in r.stdout,
          "Ed448 chain rejected under P-521 anchor", r.stdout)
    for kind in ("p521", "ed448"):
        ca, chain, key = chains[kind]
        # YEV client -> Python/OpenSSL TLS 1.3 echo server.
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(str(chain), str(key))
        port = free_port()
        errors = []

        def serve():
            try:
                with socket.socket() as ls:
                    ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    ls.bind(("127.0.0.1", port))
                    ls.listen(1)
                    ls.settimeout(30)
                    conn, _ = ls.accept()
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        data = tls.recv(4096)
                        tls.sendall(data)
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        time.sleep(0.3)
        r = run([str(client), str(port), "localhost", str(ca)], timeout=60)
        thread.join(timeout=10)
        check(r.returncode == 0 and "ping-from-yev" in r.stdout,
              f"YEV TLS client vs OpenSSL server, {kind} leaf",
              r.stdout + r.stderr + "; ".join(errors))
        # OpenSSL s_client -> YEV TLS server.
        port = free_port()
        proc = subprocess.Popen(
            [str(server), str(port), str(chain), str(key)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        r = None
        for _attempt in range(50):
            r = run(["openssl", "s_client", "-connect", f"127.0.0.1:{port}",
                     "-CAfile", str(ca), "-verify_hostname", "localhost",
                     "-brief"],
                    stdin="ping-from-openssl\n", timeout=60)
            if "Connection refused" not in r.stderr:
                break
            time.sleep(0.2)
        try:
            out, _ = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
        check("Verification: OK" in (r.stdout + r.stderr)
              and "TLS SERVER OK" in out
              and proc.returncode == 0,
              f"OpenSSL s_client vs YEV TLS server, {kind} leaf",
              f"server rc={proc.returncode} " + r.stdout[-300:] + r.stderr[-500:] + out)


# ------------------------------------------------------------- resource
def yevres(entries):
    """YEVRES1 bundle from the documented layout (Python)."""
    head = "YEVRES1\n%d\n" % len(entries)
    for name, kind, data in entries:
        payload = base64.b64encode(data).decode() if data else "-"
        head += "%s %s %d %s %s\n" % (
            base64.b64encode(name.encode()).decode(), kind, len(data),
            hashlib.sha256(data).hexdigest(), payload)
    return head + "END %d %s\n" % (
        len(entries), hashlib.sha256(head.encode()).hexdigest())


def resource_section(tmp):
    big = bytes((i * 7 + 13) % 251 for i in range(80000))
    bundle = tmp / "stream.yres"
    bundle.write_text(yevres([
        ("big.bin", "binary", big),
        ("note", "text", "hello streaming".encode()),
        ("empty", "text", b""),
    ]))
    tampered = tmp / "tampered.yres"
    text = bundle.read_text()
    at = text.index(" ") + 30
    tampered.write_text(text[:at] + ("A" if text[at] != "A" else "B") + text[at + 1:])
    src = imp(tmp, "resource.yev") + f'''
fn show_opt(value: Option<String>) -> String {{
    return match value {{
        Some(text) => text,
        None => "<none>"
    }};
}}
fn main() -> Int {{
    let stream = resource_stream_open_chunked(&"{bundle}", 64);
    println(stream.ok);
    println(stream.entries.len());
    println(stream.peak_buffer_bytes < 4096);
    println(resource_stream_verify_entry(&stream, &"big.bin", 64));
    println(show_opt(resource_stream_get(&stream, &"note")));
    let slice = show_opt(resource_stream_get_range(&stream, &"big.bin", 79990, 10));
    println(slice.len());
    println(slice.byte_at(0));
    println(slice.byte_at(9));
    let bad = resource_stream_open_chunked(&"{tampered}", 64);
    println(bad.ok);
    return 0;
}}
'''
    exe = build(src, tmp, "resource_stream")
    r = run([str(exe)])
    expect = ["true", "3", "true", "true", "hello streaming", "10",
              str(big[79990]), str(big[79999]), "false"]
    check(r.stdout.splitlines() == expect,
          "resource disk streaming: 80KB entry, 64B chunks, bounded buffer, "
          "range slice, tamper rejected",
          r.stdout + r.stderr)


# --------------------------------------------------------------- plugin
def plugin_section(tmp):
    src = imp(tmp, "plugin.yev") + '''
fn main() -> Int {
    let good = "// @plugin name=greeter version=1.0.0\\n"
        + "// @capability greet\\n// @permission log\\n"
        + "// @entry greet_main\\n"
        + "fn greet_main(x: String) -> String { println(\\"read_file is only a string here\\"); return x; }\\n";
    let evil = "// @plugin name=evil version=1.0.0\\n"
        + "// @capability steal\\n// @permission log\\n"
        + "// @entry evil_main\\n"
        + "fn evil_main(x: String) -> String { return match read_file(&\\"/etc/passwd\\") { Ok(c) => c, Err(e) => \\"\\" }; }\\n";
    let importer = "// @plugin name=imp version=1.0.0\\n"
        + "// @capability imp\\n// @entry imp_main\\n"
        + "import \\"std/io.yev\\";\\n"
        + "fn imp_main(x: String) -> String { return x; }\\n";
    var reg = plugin_registry_new_sandboxed(&["log"], 100);
    println(plugin_load(&mut reg, &good).ok);
    let refused = plugin_load(&mut reg, &evil);
    println(refused.ok);
    println(refused.error);
    println(plugin_load(&mut reg, &importer).ok);
    let report = plugin_sandbox_audit(&evil, &["log", "storage-read"]);
    println(report.ok);
    println(report.used.len());
    var open_reg = plugin_registry_new(&["log"], 100);
    println(plugin_load(&mut open_reg, &evil).ok);
    return 0;
}
'''
    exe = build(src, tmp, "plugin_sandbox")
    r = run([str(exe)])
    lines = r.stdout.splitlines()
    check(len(lines) == 7 and lines[0] == "true" and lines[1] == "false"
          and "storage-read" in lines[2] and lines[3] == "false"
          and lines[4] == "true" and lines[5] == "1" and lines[6] == "true",
          "plugin sandbox: good loads, ungranted read refused by name, "
          "import refused, audit ok when granted, open registry unchanged",
          r.stdout + r.stderr)


# ------------------------------------------------------------ contracts
def contracts_section(tmp):
    (tmp / "base.yev").write_text('''
class Account {
    pub balance: Int,
    invariant self.balance >= 0
    pub fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result == old(self.balance) - amount
    {
        self.balance = self.balance - amount;
        return self.balance;
    }
}
''')
    main = '''
import "base.yev";
class Savings extends Account {
    pub bonus: Int,
    invariant self.bonus >= 0
    override pub fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount >= 0
        ensures result >= -1000
    {
        self.balance = self.balance - amount;
        return self.balance;
    }
}
fn main() -> Int {
    var s = Savings { balance: 100, bonus: 5 };
    println(s.withdraw(30));
    println(s.withdraw(CALL));
    return 0;
}
'''
    cases = [
        ("0", 0, "70\n70\n", "weakened precondition (OR) across files"),
        ("-5", 101, None, "precondition violation across files"),
        ("200", 101, None, "parent invariant chained across files"),
    ]
    for call, rc, out, label in cases:
        exe = build(main.replace("CALL", call), tmp, f"ctr_{call.replace('-', 'm')}")
        r = run([str(exe)])
        ok = r.returncode == rc and (out is None or r.stdout == out)
        if rc == 101:
            ok = ok and "contract violation" in r.stderr
        check(ok, f"contracts: {label}", r.stdout + r.stderr)
    # Strengthened postcondition: own ensures holds, parent's fails.
    bad = main.replace("CALL", "10").replace(
        "return self.balance;\n    }\n}\nfn main",
        "return self.balance + 1;\n    }\n}\nfn main")
    exe = build(bad, tmp, "ctr_post")
    r = run([str(exe)])
    check(r.returncode == 101 and "postcondition #1" in r.stderr,
          "contracts: parent postcondition (AND) across files",
          r.stdout + r.stderr)


# ------------------------------------------------------------- yevc test
def test_section(tmp):
    proj = tmp / "proj"
    (proj / "src").mkdir(parents=True)
    (proj / "tests").mkdir()
    (proj / "yev.toml").write_text(
        '[package]\nname = "proj"\nversion = "0.1.0"\n'
        'entry = "src/main.yev"\n\n[dependencies]\n')
    (proj / "src/main.yev").write_text('''
fn classify(n: Int) -> String {
    if n < 0 {
        return "neg";
    }
    if n == 0 {
        return "zero";
    }
    return "pos";
}
fn test_classify_pos() -> Bool {
    return classify(3) == "pos";
}
fn test_classify_zero() -> Bool {
    return classify(0) == "zero";
}
fn main() -> Int {
    println(classify(-1));
    return 0;
}
''')
    (proj / "tests/hello.yev").write_text(
        'fn main() -> Int { println("hello"); return 0; }\n')
    (proj / "tests/hello.expected").write_text("hello\n")
    (proj / "tests/unit.yev").write_text(
        "fn test_arith() -> Bool { return 1 + 1 == 2; }\n")
    r = run([str(YEVC), "test", str(proj), "--list"])
    check(r.returncode == 0 and "4 tests discovered" in r.stdout
          and "test_classify_pos" in r.stdout,
          "yevc test --list discovers program + unit tests", r.stdout + r.stderr)
    r = run([str(YEVC), "test", str(proj), "--coverage"])
    check(r.returncode == 0 and "4/4 tests passed" in r.stdout
          and "coverage:" in r.stdout and "uncovered:" in r.stdout,
          "yevc test runs all + reports real coverage with uncovered lines",
          r.stdout + r.stderr)
    r = run([str(YEVC), "test", str(proj), "--filter", "classify_zero"])
    check(r.returncode == 0 and "1/1 tests passed" in r.stdout,
          "yevc test --filter runs one unit test", r.stdout + r.stderr)
    (proj / "tests/unit.yev").write_text(
        "fn test_arith() -> Bool { return 1 + 1 == 3; }\n")
    r = run([str(YEVC), "test", str(proj), "--filter", "test_arith"])
    check(r.returncode == 1 and "FAIL" in r.stdout,
          "yevc test failing unit test fails the run", r.stdout + r.stderr)


# ------------------------------------------------------------- formatter
def fmt_section(tmp):
    src = tmp / "fmt_sample.yev"
    src.write_text('''
interface Greeter {
    fn greet(self: Self) -> String;
}
fn pick(x: Option<Int>) -> Int {
    if let Some(v) = x && v > 0 {
        return v;
    } else if let Some(v) = x {
        return -v;
    } else {
        return 0;
    }
    return 0;
}
fn main() -> Int {
    var total = 0;
    var cur: Option<Int> = Option::Some(3);
    while let Some(v) = cur {
        total = total + v;
        cur = Option::None;
    }
    let Some(w) = Option::Some(4) else {
        return 1;
    };
    let y = if let Some(v) = cur { v } else { 9 };
    let name = "yev";
    println(f"hello {name} total={total + w + y} {{literal}}");
    println(pick(Option::Some(-2)));
    return 0;
}
''')
    r = run([str(YEVC), "fmt", "-w", str(src)])
    formatted = src.read_text()
    kept = all(text in formatted for text in (
        "interface Greeter", "if let Some(v) = x && v > 0",
        "else if let Some(v) = x", "while let Some(v) = cur",
        "let Some(w) = Option::Some(4) else",
        "if let Some(v) = cur", 'f"hello {name} total={total + w + y} {{literal}}"'))
    check(r.returncode == 0 and kept,
          "fmt preserves if let/while let/let-else/interpolation/interface",
          formatted + r.stderr)
    copy = tmp / "fmt_copy.yev"
    copy.write_text(formatted)
    run([str(YEVC), "fmt", "-w", str(copy)])
    check(copy.read_text() == formatted, "fmt preservation is idempotent")
    exe = tmp / "fmt_sample"
    r = run([str(YEVC), "build", str(src), "-o", str(exe)])
    out = run([str(exe)]) if r.returncode == 0 else None
    check(out is not None and out.stdout == "hello yev total=16 {literal}\n2\n",
          "formatted sample still builds and runs identically",
          (out.stdout if out else r.stdout + r.stderr))


# -------------------------------------------------------- package manager
def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_lib(base, name, version, body, deps="", extra=""):
    write(base / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          f'entry = "src/lib.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/lib.yev", body)


def make_app(base, deps, main, extra=""):
    write(base / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          f'entry = "src/main.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/main.yev", main)


def pkg_section(tmp):
    registry = tmp / "registry"
    env = {"YEV_REGISTRY": str(registry)}
    lib = tmp / "lib"
    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        make_lib(lib, "helper", version,
                 f"fn helper_val() -> Int {{ return {value}; }}\n")
        run([str(YEVC), "publish", str(lib), str(registry)], env=env)
    top = tmp / "top"
    make_lib(top, "top", "1.0.0",
             'import "pkg:helper";\n'
             "fn top_val() -> Int { return 40 + helper_val(); }\n",
             deps='helper = "^1.0.0"\n')
    run([str(YEVC), "publish", str(top), str(registry)], env=env)

    # Multiple versions: top needs helper ^1, app needs ^2.
    app = tmp / "app"
    make_app(app, 'top = "1.0.0"\nhelper = "^2.0.0"\n',
             'import "pkg:top";\nimport "pkg:helper" as h2;\n'
             "fn main() -> Int { println(top_val()); "
             "println(h2::helper_val()); return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) if r.returncode == 0 else None
    check(out is not None and out.stdout == "41\n2\n",
          "pkg multiple versions: helper 1.x (via top) and 2.x (direct) "
          "in one build", r.stdout + r.stderr)
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check('dependency = "helper 1.0.0 ' in lock
          and 'dependency = "helper 2.0.0 ' in lock
          and 'dependency-sha256 = "helper@1.0.0 ' in lock
          and 'dependency-sha256 = "helper@2.0.0 ' in lock,
          "pkg lockfile pins both versions with name@version keys", lock)
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check(r.returncode == 0, "pkg --locked build with two versions",
          r.stdout + r.stderr)

    # Feature unification: featlib's optional optlib joins only
    # when a dependent enables the feature.
    make_lib(lib, "optlib", "1.0.0",
             "fn opt_val() -> Int { return 7; }\n")
    run([str(YEVC), "publish", str(lib), str(registry)], env=env)
    feat = tmp / "feat"
    make_lib(feat, "featlib", "1.0.0",
             'import "pkg:optlib";\n'
             "fn feat_val() -> Int { return opt_val(); }\n",
             deps='optlib = { version = "^1.0.0", optional = true }\n',
             extra='\n[features]\ndefault = []\nextra = ["dep:optlib"]\n')
    run([str(YEVC), "publish", str(feat), str(registry)], env=env)
    make_app(app, 'featlib = { version = "^1.0.0", features = ["extra"] }\n',
             'import "pkg:featlib";\n'
             "fn main() -> Int { println(feat_val()); return 0; }\n")
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) if r.returncode == 0 else None
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check(out is not None and out.stdout == "7\n"
          and 'dependency = "optlib 1.0.0 ' in lock,
          "pkg feature unification: dependent enables optional dep",
          r.stdout + r.stderr + lock)
    make_app(app, 'featlib = { version = "^1.0.0", default-features = false }\n',
             'fn main() -> Int { println(0); return 0; }\n')
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check(r.returncode == 0 and "optlib" not in lock,
          "pkg feature off: optional dep stays out of the graph",
          r.stdout + r.stderr + lock)
    make_app(app, 'featlib = { version = "^1.0.0", features = ["nope"] }\n',
             'fn main() -> Int { println(0); return 0; }\n')
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "lock", str(app)], env=env)
    check(r.returncode != 0 and "no feature" in r.stderr,
          "pkg unknown feature refused by name", r.stdout + r.stderr)

    # Target dependencies: host-matching joins, other ignored.
    host = "linux" if sys.platform.startswith("linux") else "macos"
    other = "windows" if host != "windows" else "linux"
    make_app(app, "",
             'import "pkg:helper";\n'
             "fn main() -> Int { println(helper_val()); return 0; }\n",
             extra=f'\n[target.{host}.dependencies]\nhelper = "^1.0.0"\n'
                   f'\n[target.{other}.dependencies]\nnosuchpkg = "^1.0.0"\n')
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "build", str(app)], env=env)
    out = run([str(app / "build/app")]) if r.returncode == 0 else None
    check(out is not None and out.stdout == "1\n",
          f"pkg target deps: {host} dep resolves, {other} dep ignored",
          r.stdout + r.stderr)
    make_app(app, "", "fn main() -> Int { return 0; }\n",
             extra='\n[target.plan9.dependencies]\nhelper = "^1.0.0"\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    check(r.returncode != 0 and "unknown target" in r.stderr,
          "pkg unknown target refused by name", r.stdout + r.stderr)


def main():
    if not YEVC.exists():
        print("target/release/yevc missing; run cargo build --release first")
        return 2
    with tempfile.TemporaryDirectory(prefix="yev-closure10-",
                                     dir=tmp_parent()) as td:
        tmp = Path(td)
        for section in (tls_section, resource_section, plugin_section,
                        contracts_section, test_section, fmt_section,
                        pkg_section):
            section(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", "; ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
