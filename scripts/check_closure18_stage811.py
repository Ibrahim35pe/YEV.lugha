#!/usr/bin/env python3
"""Closure batch 18 track D checks (stages 8-11 remainders).

- Stage 8 cloud: ALPN http/1.1 fallback speaks HTTP/1.1
  on the already-open connection (one connection for two
  keep-alive requests, counted server-side) and the
  decline is remembered.
- Stage 8 debugger: generic/async/variadic methods
  instrument in place in trace and debug.
- Stage 9 formatter: let/for/guard binding comments stay
  with the binding, idempotent, run the output.
- Stage 9 packages: dev-dependencies (path, renamed,
  registry requirement) resolve in `yevc test` builds
  only; a normal build does not see them.
- Stage 10 regex: full case folding both directions
  against Python str.casefold.
- Stage 10 kv: rename/copy/conditional expiry/getex.
- Stages 10-11 Android: special-access decision matrix.
- Stage 11 Studio: group/ungroup ops over HTTP against
  the real Studio binary + UI buttons.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is
last. No new std units. Sequential by design; scratch
under target/ via TMPDIR when the caller sets it.
"""
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
STUDIO = ROOT / "studio" / "target" / "release" / "yev-studio"
if not STUDIO.exists():
    STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, timeout=300, stdin=None, env=None, cwd=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, input=stdin,
                          env=full_env, cwd=cwd)


def build_and_run(source, td, name, timeout=300):
    src = ROOT / f".closure18-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            return r, {}
        r = run([str(out)], timeout=timeout)
    finally:
        src.unlink(missing_ok=True)
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            got[key] = value
    return r, got


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------- formatter ----------------

FMT_SRC = """\
fn main() -> Int {
    let x /* one */ = 1;
    var y /* two */: Int = 2;
    let z: /* three */ Int = 3;
    for i /* idx */ in 0..3 { y = y + i; }
    for v in /* iter */ [10, 20] { y = y + v; }
    println(x + y + z);
    return 0;
}
"""


def check_fmt(td):
    src = Path(td) / "fmt18.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)])
    once = r.stdout
    check("fmt let-name comment stays before =",
          "let x /* one */ = 1;" in once, once + r.stderr)
    check("fmt var-name comment stays before colon",
          "var y /* two */: Int = 2;" in once, once)
    check("fmt type comment stays after colon",
          "let z: /* three */ Int = 3;" in once, once)
    check("fmt for-binding comment stays before in",
          "for i /* idx */ in 0..3" in once, once)
    check("fmt iter comment stays after in",
          "for v in /* iter */ [10, 20]" in once, once)
    src2 = Path(td) / "fmt18b.yev"
    src2.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src2)])
    check("fmt idempotent", r2.stdout == once,
          r2.stdout + r2.stderr)
    out = Path(td) / "fmt18bin"
    r3 = run([str(YEVC), "build", str(src2), "-o", str(out)])
    r4 = run([str(out)]) if r3.returncode == 0 else r3
    # x=1, y=2+0+1+2+10+20=35, z=3 -> 39
    check("fmt output runs (39)",
          r4.returncode == 0 and r4.stdout == "39\n",
          r3.stderr + r4.stdout)


# ---------------- debugger ----------------

DBG_SRC = """\
struct Box { n: Int }
impl Box {
    fn pick<T>(self: &Box, v: T, fallback: Int) -> Int {
        return fallback + self.n;
    }
    async fn fetch(self: Box, x: Int) -> Int {
        let y = x + self.n;
        return y;
    }
    fn sum(self: &Box, xs: ...Int) -> Int {
        var total = self.n;
        for v in xs { total = total + v; }
        return total;
    }
}
async fn main() -> Int {
    var b = Box { n: 10 };
    let a = b.pick(1, 5);
    let f = await b.fetch(3);
    let s = b.sum(1, 2, 3);
    println(a + f + s);
    return 0;
}
"""


def check_debugger(td):
    src = Path(td) / "dbg18.yev"
    src.write_text(DBG_SRC)
    r = run([str(YEVC), "trace", str(src)])
    out = r.stdout
    check("trace generic method enter/exit, concrete render",
          "> Box::pick(self=Box{n=10}, v=1, fallback=5)"
          in out and out.count("< Box::pick") == 1,
          out + r.stderr)
    check("trace async method enter/exit",
          "> Box::fetch(self=Box{n=10}, x=3)" in out
          and out.count("< Box::fetch") == 1, out)
    check("trace variadic method renders list",
          "> Box::sum(self=Box{n=10}, xs=[1, 2, 3])" in out
          and out.count("< Box::sum") == 1, out)
    check("trace summary counts all three, output intact",
          "Box::pick: 1 calls" in out
          and "Box::fetch: 1 calls" in out
          and "Box::sum: 1 calls" in out
          and "\n  44\n" in out, out)
    r = run([str(YEVC), "debug", str(src)],
            stdin="break Box::pick\ncontinue\n"
                  "locals\ncontinue\n")
    check("debug breakpoint in generic method",
          "paused at Box::pick" in r.stdout
          and "44" in r.stdout
          and "program exited ok" in r.stdout,
          r.stdout + r.stderr)


# ---------------- packages: dev-dependencies ----------------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check_packages(td):
    tmp = Path(td) / "pkg"
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    helper = tmp / "helper"
    write(helper / "yev.toml",
          '[package]\nname = "helper"\nversion = "1.2.0"\n'
          'entry = "src/lib.yev"\n')
    write(helper / "src/lib.yev",
          "fn helper_val() -> Int { return 42; }\n")
    app = tmp / "app"
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dev-dependencies]\n'
          'helper = { path = "../helper" }\n')
    write(app / "src/main.yev",
          "fn main() -> Int { println(1); return 0; }\n"
          "fn test_main_ok() -> Bool { return true; }\n")
    write(app / "tests/use_helper.yev",
          'import "pkg:helper";\n'
          "fn test_helper() -> Bool "
          "{ return helper_val() == 42; }\n")
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg dev path dependency resolves in test",
          r.returncode == 0 and "2/2 tests passed" in r.stdout,
          r.stdout + r.stderr)
    # Normal build must not see the dev-dependency.
    write(app / "src/main.yev",
          'import "pkg:helper";\n'
          "fn main() -> Int { println(helper_val()); "
          "return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("pkg dev dependency invisible to normal build",
          r.returncode != 0 and "helper" in r.stderr,
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          "fn main() -> Int { println(1); return 0; }\n")
    # Renamed dev-dependency, imported by alias in tests.
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dev-dependencies]\n'
          'alias = { package = "helper", '
          'path = "../helper" }\n')
    write(app / "tests/use_helper.yev",
          'import "pkg:alias";\n'
          "fn test_helper() -> Bool "
          "{ return helper_val() == 42; }\n")
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg renamed dev dependency imports by alias",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    # Registry dev-dependency: requirement picks version.
    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        lib = tmp / "lib"
        write(lib / "yev.toml",
              '[package]\nname = "lib"\n'
              f'version = "{version}"\n'
              'entry = "src/lib.yev"\n')
        write(lib / "src/lib.yev",
              f"fn lib_val() -> Int {{ return {value}; }}\n")
        r = run([str(YEVC), "publish", str(lib),
                 str(tmp / "registry")], env=env)
        assert r.returncode == 0, r.stdout + r.stderr
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dev-dependencies]\n'
          'lib = "^1.0.0"\n')
    write(app / "tests/use_helper.yev",
          'import "pkg:lib";\n'
          "fn test_lib() -> Bool { return lib_val() == 1; }\n")
    if (app / "yev.lock").exists():
        (app / "yev.lock").unlink()
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg registry dev dependency honours requirement",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)


# ---------------- cloud ALPN fallback ----------------

def make_certs(td):
    td = Path(td)

    def sh(*args):
        r = run(["openssl", *args], timeout=120)
        assert r.returncode == 0, r.stderr

    sh("req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "ca.key"), "-out",
       str(td / "ca.pem"), "-days", "2",
       "-subj", "/CN=YevTestCA")
    sh("req", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(td / "server.key"),
       "-out", str(td / "server.csr"),
       "-subj", "/CN=localhost")
    ext = td / "server.ext"
    ext.write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    sh("x509", "-req", "-in", str(td / "server.csr"),
       "-CA", str(td / "ca.pem"), "-CAkey",
       str(td / "ca.key"), "-CAcreateserial",
       "-out", str(td / "server.pem"), "-days", "2",
       "-extfile", str(ext))


CLOUD_CLIENT = r'''
import "std/cloud.yev";
fn read_pem(path: &String) -> String {
    match read_file(path) {
        Ok(content) => { return content; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let ca = read_pem(&"__TD__/ca.pem");
    let url = "https://localhost:__PORT__";
    var made = cloud_client_from_url_tls(&url, &ca);
    var client = made.client;
    client.max_retries = 0;
    cloud_set_http2(&mut client, true);
    cloud_set_keep_alive(&mut client, true);
    var first = cloud_get(&mut client, &"/one");
    var second = cloud_get(&mut client, &"/two");
    println("first=" + to_string(first.status)
        + "," + first.body);
    println("second=" + to_string(second.status)
        + "," + second.body);
    println("alpn=" + client.last_alpn);
    println("declined=" + to_string(client.h2_declined));
    println("pool_opened=" + to_string(client.pool_opened));
    println("pool_reused=" + to_string(client.pool_reused));
    cloud_close_pool(&mut client);
    return 0;
}
'''


def check_cloud(td):
    make_certs(td)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(Path(td) / "server.pem",
                        Path(td) / "server.key")
    ctx.set_alpn_protocols(["http/1.1"])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    port = listener.getsockname()[1]
    connections = []
    requests = []

    def serve_loop():
        listener.settimeout(30)
        try:
            while True:
                raw, _ = listener.accept()
                try:
                    conn = ctx.wrap_socket(raw,
                                           server_side=True)
                except Exception:  # noqa: BLE001
                    continue
                connections.append(
                    conn.selected_alpn_protocol())
                conn.settimeout(10)
                buf = b""
                try:
                    while True:
                        while b"\r\n\r\n" not in buf:
                            chunk = conn.recv(4096)
                            if not chunk:
                                raise ConnectionError
                            buf += chunk
                        head, buf = buf.split(b"\r\n\r\n", 1)
                        requests.append(
                            head.split(b"\r\n")[0])
                        body = b"hello-h1"
                        conn.sendall(
                            b"HTTP/1.1 200 OK\r\n"
                            b"Content-Length: "
                            + str(len(body)).encode()
                            + b"\r\nConnection: keep-alive"
                            b"\r\n\r\n" + body)
                except Exception:  # noqa: BLE001
                    pass
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        finally:
            listener.close()

    thread = threading.Thread(target=serve_loop, daemon=True)
    thread.start()
    client_src = (CLOUD_CLIENT.replace("__TD__", td)
                  .replace("__PORT__", str(port)))
    r, got = build_and_run(client_src, td, "cloud18fb")
    check("cloud ALPN fallback two requests succeed",
          got.get("first") == "200,hello-h1"
          and got.get("second") == "200,hello-h1"
          and got.get("alpn") == "http/1.1"
          and got.get("declined") == "true",
          str(got) + r.stderr)
    check("cloud fallback reuses the open connection",
          len(connections) == 1
          and connections[0] == "http/1.1"
          and got.get("pool_opened") == "1"
          and got.get("pool_reused") == "1",
          f"conns={connections} got={got}")
    check("cloud fallback both requests on that connection",
          requests == [b"GET /one HTTP/1.1",
                       b"GET /two HTTP/1.1"],
          str(requests))


# ---------------- regex / kv / android ----------------

PROBE = r'''
import "std/regex.yev";
import "std/kv.yev";
import "std/android_decisions.yev";
fn span_str(s: Option<(Int, Int)>) -> String {
    match s {
        Some(p) => {
            return to_string(p.0) + "," + to_string(p.1);
        },
        None => { return "none"; }
    };
}
fn show(name: &String, p: &String, t: &String) -> Unit {
    println(name + "=" + span_str(regex_search_str(p, t)));
}
fn main() -> Int {
    show(&"sharp_to_ss", &"(?i)ß", &"xSSy");
    show(&"ss_to_sharp", &"(?i)ss", &"xßy");
    show(&"ffi_to_lig", &"(?i)ffi", &"xﬃy");
    show(&"lig_to_ff", &"(?i)ﬀ", &"FF");
    show(&"st_to_lig", &"(?i)st", &"ﬅ");
    show(&"sharp_plus", &"(?i)ß+", &"ßss");
    show(&"ss_plus_no_merge", &"(?i)ss+", &"ß");
    show(&"class_single", &"(?i)[ß]", &"ss");
    show(&"case_sensitive", &"ß", &"SS");
    show(&"strasse", &"(?i)strasse", &"Die Straße ist");
    show(&"strasse_rev", &"(?i)straße", &"STRASSE");
    show(&"dotted_i", &"(?i)İ", &"i̇");
    show(&"ascii_mode", &"(?ai)ß", &"SS");

    // kv rename/copy/conditional expiry/getex.
    let path = "__KVPATH__";
    remove_file(&path);
    kv_put_ttl(&path, &"old", &"v1", 100000, 0);
    kv_put(&path, &"dest", &"keep");
    println("rename_nx_blocked=" + to_string(
        kv_rename_at(&path, &"old", &"dest", false, 1000)));
    println("rename=" + to_string(
        kv_rename_at(&path, &"old", &"new", false, 1000)));
    println("renamed=" + kv_get(&path, &"new"));
    println("source_gone=" + to_string(
        kv_has_at(&path, &"old", 1000)));
    println("ttl_moved=" + to_string(
        kv_has_at(&path, &"new", 50000))
        + "," + to_string(kv_has_at(&path, &"new", 200000)));
    println("copy=" + to_string(
        kv_copy_at(&path, &"new", &"copy", false, 1000)));
    println("copied=" + kv_get(&path, &"copy"));
    println("copy_nx_blocked=" + to_string(
        kv_copy_at(&path, &"new", &"copy", false, 1000)));
    println("rename_expired=" + to_string(
        kv_rename_at(&path, &"new", &"late", true, 200000)));
    // Conditional expiry on dest (no TTL yet).
    println("expire_xx_no_ttl=" + to_string(
        kv_expire_at_if(&path, &"dest", 5000, &"xx", 1000)));
    println("expire_nx=" + to_string(
        kv_expire_at_if(&path, &"dest", 5000, &"nx", 1000)));
    println("expire_gt_refused=" + to_string(
        kv_expire_at_if(&path, &"dest", 4000, &"gt", 1000)));
    println("expire_gt=" + to_string(
        kv_expire_at_if(&path, &"dest", 9000, &"gt", 1000)));
    println("expire_lt=" + to_string(
        kv_expire_at_if(&path, &"dest", 8000, &"lt", 1000)));
    println("expire_bad_mode=" + to_string(
        kv_expire_at_if(&path, &"dest", 8000, &"zz", 1000)));
    println("dest_alive_7000=" + to_string(
        kv_has_at(&path, &"dest", 7000)));
    println("dest_dead_8500=" + to_string(
        kv_has_at(&path, &"dest", 8500)));
    // GETEX: read + persist, then read + set TTL.
    match kv_get_and_expire_at(&path, &"copy", 0, 1000) {
        Some(v) => { println("getex_persist=" + v); },
        None => { println("getex_persist=none"); }
    };
    println("copy_persisted=" + to_string(
        kv_has_at(&path, &"copy", 200000)));
    match kv_get_and_expire_at(&path, &"copy", 100, 1000) {
        Some(v) => { println("getex_ttl=" + v); },
        None => { println("getex_ttl=none"); }
    };
    println("copy_dead_2000=" + to_string(
        kv_has_at(&path, &"copy", 2000)));
    match kv_get_and_expire_at(&path, &"copy", 100, 2000) {
        Some(v) => { println("getex_expired=" + v); },
        None => { println("getex_expired=none"); }
    };
    remove_file(&path);

    // Android special-access matrix. Actions: 0 can-use,
    // 1 must-request, 2 denied-fallback, 3 manifest
    // missing, 6 settings grant.
    println("overlay22=" + to_string(
        and11_special_access_decide(22, &"overlay",
            true, false).action));
    println("overlay34=" + to_string(
        and11_special_access_decide(34, &"overlay",
            true, false).action));
    println("overlay_granted=" + to_string(
        and11_special_access_decide(34, &"overlay",
            true, true).action));
    println("overlay_nodecl=" + to_string(
        and11_special_access_decide(34, &"overlay",
            false, true).action));
    println("overlay_perm="
        + and11_special_access_decide(34, &"overlay",
            true, false).permission);
    println("overlay_action="
        + and11_special_access_settings_action(&"overlay"));
    println("allfiles29=" + to_string(
        and11_special_access_decide(29, &"all_files",
            true, false).action) + " "
        + and11_special_access_decide(29, &"all_files",
            true, false).permission);
    println("allfiles30=" + to_string(
        and11_special_access_decide(30, &"all_files",
            true, false).action) + " "
        + and11_special_access_decide(30, &"all_files",
            true, false).permission);
    println("install25=" + to_string(
        and11_special_access_decide(25, &"install_unknown",
            true, false).action));
    println("install26=" + to_string(
        and11_special_access_decide(26, &"install_unknown",
            true, false).action));
    println("battery22=" + to_string(
        and11_special_access_decide(22,
            &"battery_optimization", true, false).action));
    println("usage20=" + to_string(
        and11_special_access_decide(20, &"usage_stats",
            true, false).action));
    println("usage21=" + to_string(
        and11_special_access_decide(21, &"usage_stats",
            true, false).action));
    println("listener_nodecl=" + to_string(
        and11_special_access_decide(34,
            &"notification_listener", false, false).action));
    println("listener=" + to_string(
        and11_special_access_decide(34,
            &"notification_listener", true, false).action));
    println("vpn_consent=" + to_string(
        and11_special_access_decide(34, &"vpn",
            false, false).action));
    println("vpn_granted=" + to_string(
        and11_special_access_decide(34, &"vpn",
            false, true).action));
    println("pip25=" + to_string(
        and11_special_access_decide(25,
            &"picture_in_picture", true, true).action));
    println("pip26=" + to_string(
        and11_special_access_decide(26,
            &"picture_in_picture", true, false).action));
    println("fsi33=" + to_string(
        and11_special_access_decide(33,
            &"full_screen_intent", true, false).action));
    println("fsi34=" + to_string(
        and11_special_access_decide(34,
            &"full_screen_intent", true, false).action));
    println("unknown_special=" + to_string(
        and11_special_access_decide(34, &"teleport",
            true, true).action));
    return 0;
}
'''


def check_probe(td):
    # Python casefold is the independent full-fold
    # reference for the regex cases.
    assert "ß".casefold() == "ss"
    assert "ﬃ".casefold() == "ffi"
    assert "ﬅ".casefold() == "st"
    assert "İ".casefold() == "i̇"
    kv_path = str(Path(td) / "probe18.kv")
    r, got = build_and_run(
        PROBE.replace("__KVPATH__", kv_path), td, "probe18")
    check("probe runs", r.returncode == 0, r.stderr[-1000:])
    expected = {
        "sharp_to_ss": "1,3",
        "ss_to_sharp": "1,3",
        "ffi_to_lig": "1,4",
        "lig_to_ff": "0,2",
        "st_to_lig": "0,3",
        "sharp_plus": "0,4",
        "ss_plus_no_merge": "none",
        "class_single": "none",
        "case_sensitive": "none",
        "strasse": "4,11",
        "strasse_rev": "0,7",
        "dotted_i": "0,3",
        "ascii_mode": "none",
        "rename_nx_blocked": "false",
        "rename": "true",
        "renamed": "v1",
        "source_gone": "false",
        "ttl_moved": "true,false",
        "copy": "true",
        "copied": "v1",
        "copy_nx_blocked": "false",
        "rename_expired": "false",
        "expire_xx_no_ttl": "false",
        "expire_nx": "true",
        "expire_gt_refused": "false",
        "expire_gt": "true",
        "expire_lt": "true",
        "expire_bad_mode": "false",
        "dest_alive_7000": "true",
        "dest_dead_8500": "false",
        "getex_persist": "v1",
        "copy_persisted": "true",
        "getex_ttl": "v1",
        "copy_dead_2000": "false",
        "getex_expired": "none",
        "overlay22": "0",
        "overlay34": "6",
        "overlay_granted": "0",
        "overlay_nodecl": "3",
        "overlay_perm": "android.permission.SYSTEM_ALERT_WINDOW",
        "overlay_action":
            "android.settings.action.MANAGE_OVERLAY_PERMISSION",
        "allfiles29":
            "1 android.permission.WRITE_EXTERNAL_STORAGE",
        "allfiles30":
            "6 android.permission.MANAGE_EXTERNAL_STORAGE",
        "install25": "0",
        "install26": "6",
        "battery22": "0",
        "usage20": "0",
        "usage21": "6",
        "listener_nodecl": "3",
        "listener": "6",
        "vpn_consent": "1",
        "vpn_granted": "0",
        "pip25": "2",
        "pip26": "6",
        "fsi33": "0",
        "fsi34": "6",
        "unknown_special": "5",
    }
    for key, want in expected.items():
        check(f"probe {key}={want}", got.get(key) == want,
              str(got))


# ---------------- studio ----------------

def check_studio(td):
    if not STUDIO.exists():
        check("studio binary present", False, str(STUDIO))
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        def post(path, payload):
            request = urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST")
            try:
                with urllib.request.urlopen(request,
                                            timeout=60) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        for _ in range(50):
            try:
                with urllib.request.urlopen(
                        base + "/api/health", timeout=2) as resp:
                    if resp.status == 200:
                        break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        with urllib.request.urlopen(base + "/",
                                    timeout=5) as resp:
            html = resp.read().decode()
        check("studio UI group/ungroup buttons served",
              "designer-group" in html
              and "designer-ungroup" in html
              and 'op: "group"' in html
              and 'op: "ungroup"' in html)
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session,
                                 "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        for name, x, y in [("a", 10, 10), ("b", 100, 40),
                           ("c", 300, 25)]:
            op({"op": "add", "widget": {
                "kind": "label", "name": name, "x": x,
                "y": y, "w": 50, "h": 20}})
        status, data = op({"op": "group",
                           "names": ["a", "b"]})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio group into bounding panel",
              status == 200
              and preview["group"]["kind"] == "panel"
              and preview["group"]["x"] == 10
              and preview["group"]["y"] == 10
              and preview["a"]["parent"] == "group"
              and preview["b"]["parent"] == "group"
              and preview["c"]["parent"] == "",
              json.dumps(data.get("preview"))[:400])
        check("studio group children rebased, abs kept",
              preview["a"]["x"] == 10
              and preview["a"]["y"] == 10
              and preview["b"]["x"] == 100
              and preview["b"]["y"] == 40,
              json.dumps(data.get("preview"))[:400])
        status, data = op({"op": "ungroup", "name": "group"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio ungroup restores siblings",
              status == 200 and "group" not in preview
              and preview["a"]["parent"] == ""
              and preview["a"]["x"] == 10
              and preview["b"]["x"] == 100
              and preview["b"]["y"] == 40,
              json.dumps(data.get("preview"))[:400])
        op({"op": "add", "widget": {
            "kind": "panel", "name": "p", "x": 0, "y": 100,
            "w": 100, "h": 100}})
        op({"op": "add", "parent": "p", "widget": {
            "kind": "label", "name": "inner", "x": 1,
            "y": 1, "w": 50, "h": 20}})
        status, _ = op({"op": "group",
                        "names": ["a", "inner"]})
        check("studio group mixed parents refused",
              status == 400, str(status))
        status, _ = op({"op": "ungroup", "name": "a"})
        check("studio ungroup non-panel refused",
              status == 400, str(status))
        status, _ = op({"op": "group", "names": ["a"]})
        check("studio group single refused",
              status == 400, str(status))
        # Undo covers group.
        op({"op": "group", "names": ["a", "b"],
            "name": "pair"})
        status, data = op({"op": "undo"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio undo covers group",
              status == 200 and "pair" not in preview
              and preview["a"]["parent"] == "",
              json.dumps(data.get("preview"))[:300])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure18_d.yev")],
            timeout=300, cwd=td)
    check("example closure18_d runs",
          r.returncode == 0
          and "fold-ss=4,11" in r.stdout
          and "rename=true" in r.stdout
          and "overlay-action=6" in r.stdout
          and "cloud-h2=true,false" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")


def main():
    units = len(list((ROOT / "std").glob("*.yev")))
    check("std units still 118", units == 118, str(units))
    tmp_root = ROOT / "target" / "check-tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp_root) as td:
        check_fmt(td)
        check_debugger(td)
        check_packages(td)
        check_cloud(td)
        check_probe(td)
        check_studio(td)
        check_example(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
