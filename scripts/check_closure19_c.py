#!/usr/bin/env python3
"""Closure batch 19 track C checks (stages 8-11 remainders).

- Stage 8 cloud: plain-HTTP h2c prior knowledge (pooled,
  reused, last_alpn=h2c; client preface verified raw;
  an HTTP/1.1-only peer fails by name, no fallback).
- Stage 9 formatter: field/parameter/init name comments
  and enum variant comments stay in place, idempotent,
  run the output.
- Stage 9 packages: workspace-inherited dev-dependencies
  (path, root rename, root requirement) resolve in
  `yevc test` builds only.
- Stage 10 regex: Turkish/Azeri locale folding
  (CaseFolding status T) in literals, classes, ASCII
  mode and full folding; unknown locale refused.
- Stage 10 kv: APPEND/STRLEN/GETRANGE/SETRANGE/
  INCRBYFLOAT, expiry-aware, TTL preserved.
- Stages 10-11 Android: standby-bucket / background
  restriction decision matrix.
- Stage 11 Studio: match_size op over HTTP against the
  real Studio binary + UI button.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is
last. No new std units. Sequential by design; scratch
under target/check-tmp.
"""
import json
import os
import socket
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


def build_only(source, td, name):
    src = ROOT / f".closure19-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
    finally:
        src.unlink(missing_ok=True)
    return r, out


def build_and_run(source, td, name, timeout=300):
    r, out = build_only(source, td, name)
    if r.returncode != 0:
        return r, {}
    r = run([str(out)], timeout=timeout)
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
struct P { x /* fx */: Int, y: /* wy */ Int }
enum E { A /* va */, B(Int /* vb */), C }
const K /* kc */: Int = 3;
fn f(a /* pa */: Int, b: Int) -> Int { return a + b; }
fn main() -> Int {
    let p = P { x /* ix */: 1, y: 2 };
    println(f(p.x, K) + p.y);
    return 0;
}
"""


def check_fmt(td):
    src = Path(td) / "fmt19.yev"
    src.write_text(FMT_SRC)
    r = run([str(YEVC), "fmt", str(src)])
    once = r.stdout
    check("fmt field-name comment stays before colon",
          "x /* fx */: Int," in once, once + r.stderr)
    check("fmt after-colon comment keeps its place",
          "y: /* wy */ Int," in once, once)
    check("fmt enum variant comment before comma",
          "A /* va */," in once, once)
    check("fmt enum payload comment before comma",
          "B(Int) /* vb */," in once, once)
    check("fmt const-name comment stays",
          "const K /* kc */: Int = 3;" in once, once)
    check("fmt parameter-name comment stays",
          "fn f(a /* pa */: Int, b: Int)" in once, once)
    check("fmt struct-init field comment stays",
          "P { x /* ix */: 1, y: 2 }" in once, once)
    src.write_text(once)
    r2 = run([str(YEVC), "fmt", str(src)])
    check("fmt idempotent", r2.stdout == once, r2.stdout)
    r3 = run([str(YEVC), "run", str(src)], timeout=300)
    check("fmt output runs", r3.returncode == 0
          and r3.stdout.strip() == "6",
          f"rc={r3.returncode} out={r3.stdout} err={r3.stderr}")


# ---------------- packages ----------------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check_packages(td):
    tmp = Path(td) / "ws"
    env = {"YEV_REGISTRY": str(tmp / "registry")}
    helper = tmp / "helper"
    write(helper / "yev.toml",
          '[package]\nname = "helper"\nversion = "1.2.0"\n'
          'entry = "src/lib.yev"\n')
    write(helper / "src/lib.yev",
          "fn helper_val() -> Int { return 42; }\n")
    app = tmp / "app"
    write(app / "src/main.yev",
          "fn main() -> Int { println(1); return 0; }\n")
    write(app / "tests/use_helper.yev",
          'import "pkg:myhelper";\n'
          "fn test_helper() -> Bool "
          "{ return helper_val() == 42; }\n")
    # Member inherits a renamed path dev-dependency.
    write(tmp / "yev.toml",
          '[workspace]\nmembers = ["app"]\n\n'
          "[workspace.dependencies]\n"
          'myhelper = { package = "helper", '
          'path = "helper" }\n')
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dev-dependencies]\n'
          "myhelper = { workspace = true }\n")
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg workspace dev-dep (renamed path) in test",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    # Normal build must not see it.
    write(app / "src/main.yev",
          'import "pkg:myhelper";\n'
          "fn main() -> Int { println(helper_val()); "
          "return 0; }\n")
    r = run([str(YEVC), "build", str(app)], env=env)
    check("pkg workspace dev-dep invisible to build",
          r.returncode != 0 and "helper" in r.stderr,
          r.stdout + r.stderr)
    write(app / "src/main.yev",
          "fn main() -> Int { println(1); return 0; }\n")
    # Root requirement is inherited: ^2.0.0 against
    # helper 1.2.0 must refuse, ^1.0.0 must pass.
    write(tmp / "yev.toml",
          '[workspace]\nmembers = ["app"]\n\n'
          "[workspace.dependencies]\n"
          'myhelper = { package = "helper", '
          'version = "^2.0.0", path = "helper" }\n')
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg workspace dev-dep root requirement enforced",
          r.returncode != 0 and "^2.0.0" in r.stderr,
          r.stdout + r.stderr)
    write(tmp / "yev.toml",
          '[workspace]\nmembers = ["app"]\n\n'
          "[workspace.dependencies]\n"
          'myhelper = { package = "helper", '
          'version = "^1.0.0", path = "helper" }\n')
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg workspace dev-dep satisfied requirement",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)
    # Undeclared at the root: named refusal.
    write(tmp / "yev.toml",
          '[workspace]\nmembers = ["app"]\n\n'
          "[workspace.dependencies]\n")
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg workspace dev-dep undeclared refused",
          r.returncode != 0
          and "inherits dev-dependency `myhelper`"
          in r.stderr,
          r.stdout + r.stderr)
    # Target dev-dependency inheritance (host-matching).
    write(tmp / "yev.toml",
          '[workspace]\nmembers = ["app"]\n\n'
          "[workspace.dependencies]\n"
          'myhelper = { package = "helper", '
          'path = "helper" }\n')
    write(app / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n'
          "[target.unix.dev-dependencies]\n"
          "myhelper = { workspace = true }\n")
    r = run([str(YEVC), "test", str(app)], env=env)
    check("pkg target workspace dev-dep in test",
          r.returncode == 0 and "1/1 tests passed" in r.stdout,
          r.stdout + r.stderr)


# ---------------- cloud h2c ----------------

H2C_SERVER = r"""
import "std/http2.yev";
fn handler(request: Http2Request)
    -> Http2ServerResponse {
    return http2_text_response(200,
        &("h2c:" + request.path));
}
fn main() -> Int {
    let failure = http2_serve(__PORT__,
        http2_config(), handler);
    println("serve failed: " + failure);
    return 1;
}
"""

H2C_CLIENT = r"""
import "std/cloud.yev";
fn main() -> Int {
    var client = cloud_client_new(&"127.0.0.1", __PORT__);
    client.max_retries = 0;
    cloud_set_http2(&mut client, true);
    cloud_set_keep_alive(&mut client, true);
    var first = cloud_get(&mut client, &"/one");
    println("first_ok=" + to_string(first.ok));
    println("first_body=" + first.body);
    var second = cloud_get(&mut client, &"/two");
    println("second_ok=" + to_string(second.ok));
    println("second_body=" + second.body);
    println("alpn=" + client.last_alpn);
    println("pool_opened=" + to_string(client.pool_opened));
    println("pool_reused=" + to_string(client.pool_reused));
    cloud_close_pool(&mut client);
    return 0;
}
"""


def check_cloud(td):
    port = free_port()
    r, server_bin = build_only(
        H2C_SERVER.replace("__PORT__", str(port)),
        td, "h2csrv19")
    check("cloud h2c server builds", r.returncode == 0,
          r.stderr[-1000:])
    if r.returncode != 0:
        return
    server = subprocess.Popen(
        [str(server_bin)], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(1.0)
        r, got = build_and_run(
            H2C_CLIENT.replace("__PORT__", str(port)),
            td, "h2ccli19")
    finally:
        server.kill()
    check("cloud h2c pooled requests succeed",
          got.get("first_ok") == "true"
          and got.get("first_body") == "h2c:/one"
          and got.get("second_ok") == "true"
          and got.get("second_body") == "h2c:/two",
          str(got) + r.stderr)
    check("cloud h2c pooled reuse + label",
          got.get("alpn") == "h2c"
          and got.get("pool_opened") == "1"
          and got.get("pool_reused") == "1",
          str(got))
    # Raw peer: the first bytes must be the HTTP/2
    # client connection preface (prior knowledge, no
    # HTTP/1.1 Upgrade), and an HTTP/1.1-only answer
    # fails the request by name (no fallback: the
    # preface is already sent).
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    raw_port = listener.getsockname()[1]
    seen = []

    def serve_raw():
        conn, _ = listener.accept()
        conn.settimeout(10)
        buf = b""
        try:
            while len(buf) < 24:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
        except OSError:
            pass
        seen.append(buf)
        try:
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n"
                b"Connection: close\r\n\r\nok")
        except OSError:
            pass
        conn.close()
        listener.close()

    thread = threading.Thread(target=serve_raw, daemon=True)
    thread.start()
    r, got = build_and_run(
        H2C_CLIENT.replace("__PORT__", str(raw_port)),
        td, "h2craw19")
    thread.join(timeout=15)
    check("cloud h2c sends client preface first",
          seen and seen[0].startswith(b"PRI * HTTP/2.0"),
          str(seen)[:200])
    check("cloud h2c http1-only peer fails, no fallback",
          got.get("first_ok") == "false",
          str(got) + r.stderr)


# ---------------- regex / kv / android probe ----------------

PROBE = r"""
import "std/regex.yev";
import "std/kv.yev";
import "std/android_decisions.yev";
fn loc(pattern: &String, text: &String,
       locale: &String) -> String {
    match regex_compile_locale(pattern, true, locale) {
        Some(re) => {
            match regex_search(&re, text) {
                Some(p) => {
                    return to_string(p.0) + ","
                        + to_string(p.1);
                },
                None => { return "none"; }
            };
        },
        None => { return "refused"; }
    };
}
fn bg(sdk: Int, bucket: Int, restricted: Bool,
      exempt: Bool, initiated: Bool) -> String {
    let d = and11_background_decide(sdk, bucket,
        restricted, exempt, initiated);
    return to_string(d.action) + "/"
        + to_string(d.min_periodic_minutes) + "/"
        + to_string(d.expedited_allowed);
}
fn main() -> Int {
    // Turkish/Azeri folding (byte spans).
    println("tr_I_dotless=" + loc(&"I", &"ı", &"tr"));
    println("tr_I_i=" + loc(&"I", &"i", &"tr"));
    println("tr_i_dotted=" + loc(&"i", &"İ", &"tr"));
    println("tr_dotted_i=" + loc(&"İ", &"i", &"tr"));
    println("tr_dotted_dotless="
        + loc(&"İ", &"ı", &"tr"));
    println("tr_dotless_I=" + loc(&"ı", &"I", &"tr"));
    println("az_I_dotless=" + loc(&"I", &"ı", &"az"));
    println("tr_region=" + loc(&"I", &"ı", &"tr-TR"));
    println("root_I_i=" + loc(&"I", &"i", &"root"));
    println("empty_locale=" + loc(&"I", &"i", &""));
    println("unknown_locale=" + loc(&"I", &"i", &"de"));
    println("tr_class=" + loc(&"[I]", &"ı", &"tr"));
    println("tr_class_i=" + loc(&"[I]", &"i", &"tr"));
    println("tr_neg_class_dotless="
        + loc(&"[^I]", &"ı", &"tr"));
    println("tr_neg_class_i=" + loc(&"[^I]", &"i", &"tr"));
    println("tr_ascii_I_dotless="
        + loc(&"(?a)I", &"ı", &"tr"));
    println("tr_ascii_I_i=" + loc(&"(?a)I", &"i", &"tr"));
    println("tr_sharp_ss=" + loc(&"ß", &"SS", &"tr"));
    println("tr_dotted_seq="
        + loc(&"İ", &"i̇", &"tr"));
    println("root_dotted_seq="
        + loc(&"İ", &"i̇", &"root"));
    println("tr_other_letters="
        + loc(&"K", &"k", &"tr"));
    // kv string operations.
    let path = "__KVPATH__";
    println("append_create=" + to_string(
        kv_append_at(&path, &"greet", &"mer", 1000)));
    println("append_live=" + to_string(
        kv_append_at(&path, &"greet", &"haba", 1000)));
    println("strlen=" + to_string(
        kv_strlen_at(&path, &"greet", 1000)));
    println("strlen_absent=" + to_string(
        kv_strlen_at(&path, &"nope", 1000)));
    println("range_all=" + kv_get_range_at(
        &path, &"greet", 0, 0 - 1, 1000));
    println("range_neg=" + kv_get_range_at(
        &path, &"greet", 0 - 3, 0 - 1, 1000));
    println("range_clamp=" + kv_get_range_at(
        &path, &"greet", 2, 99, 1000));
    println("range_inverted=[" + kv_get_range_at(
        &path, &"greet", 4, 2, 1000) + "]");
    println("range_absent=[" + kv_get_range_at(
        &path, &"nope", 0, 0 - 1, 1000) + "]");
    println("setrange_pad=" + to_string(
        kv_set_range_at(&path, &"pad", 3, &"xy", 1000)));
    println("pad_len=" + to_string(
        kv_strlen_at(&path, &"pad", 1000)));
    println("pad_zeros=" + to_string(
        kv_get_range_at(&path, &"pad", 0, 2, 1000)
            == "\0\0\0"));
    println("pad_tail=" + kv_get_range_at(
        &path, &"pad", 3, 0 - 1, 1000));
    println("setrange_mid=" + to_string(
        kv_set_range_at(&path, &"greet", 3, &"HAB",
            1000)));
    println("greet_now=" + kv_get_range_at(
        &path, &"greet", 0, 0 - 1, 1000));
    println("setrange_empty_absent=" + to_string(
        kv_set_range_at(&path, &"ghost", 0, &"", 1000)));
    println("ghost_absent=" + to_string(
        kv_has_at(&path, &"ghost", 1000)));
    println("setrange_negative=" + to_string(
        kv_set_range_at(&path, &"greet", 0 - 1, &"x",
            1000)));
    // TTL preserved on live append, dropped when the
    // key had expired.
    kv_put_ttl(&path, &"ttl", &"ab", 5000, 1000);
    println("append_ttl=" + to_string(
        kv_append_at(&path, &"ttl", &"c", 2000)));
    println("ttl_alive_5000=" + to_string(
        kv_has_at(&path, &"ttl", 5999)));
    println("ttl_dead_6000=" + to_string(
        kv_has_at(&path, &"ttl", 6000)));
    println("append_expired=" + to_string(
        kv_append_at(&path, &"ttl", &"z", 7000)));
    println("expired_value=" + kv_get_range_at(
        &path, &"ttl", 0, 0 - 1, 999999));
    // INCRBYFLOAT.
    match kv_incr_by_float_at(&path, &"score", 1.5,
            1000) {
        Some(v) => {
            println("incr_absent=" + to_string(v));
        },
        None => { println("incr_absent=none"); }
    };
    match kv_incr_by_float_at(&path, &"score", 2.25,
            1000) {
        Some(v) => {
            println("incr_live=" + to_string(v));
        },
        None => { println("incr_live=none"); }
    };
    kv_put(&path, &"word", &"abc");
    match kv_incr_by_float_at(&path, &"word", 1.0,
            1000) {
        Some(v) => {
            println("incr_word=" + to_string(v));
        },
        None => { println("incr_word=none"); }
    };
    println("word_unchanged=" + kv_get(&path, &"word"));
    match kv_incr_by_float_at(&path, &"score",
            1.0 / 0.0, 1000) {
        Some(v) => {
            println("incr_inf=" + to_string(v));
        },
        None => { println("incr_inf=none"); }
    };
    println("score_unchanged="
        + kv_get(&path, &"score"));
    // Android standby/background matrix:
    // action/minutes/expedited.
    println("bg_active=" + bg(34, 10, false, false,
        false));
    println("bg_working=" + bg(34, 20, false, false,
        false));
    println("bg_frequent=" + bg(34, 30, false, false,
        false));
    println("bg_rare=" + bg(34, 40, false, false,
        false));
    println("bg_rare_exempt=" + bg(34, 40, false,
        true, false));
    println("bg_rare_initiated=" + bg(34, 40, false,
        false, true));
    println("bg_restricted=" + bg(34, 45, false,
        false, false));
    println("bg_restricted_initiated=" + bg(34, 45,
        false, true, true));
    println("bg_never=" + bg(34, 50, false, false,
        false));
    println("bg_user_restricted=" + bg(34, 10, true,
        true, false));
    println("bg_user_restricted_initiated="
        + bg(34, 10, true, false, true));
    println("bg_pre28=" + bg(27, 40, true, false,
        false));
    println("bg_unknown=" + bg(34, 99, false, false,
        false));
    return 0;
}
"""


def check_probe(td):
    # Independent reference: Python's locale-free
    # casefold is NOT Turkic; the Turkic pairs are
    # CaseFolding.txt status T (0049->0131, 0130->0069).
    assert "I".casefold() == "i"
    assert "İ".casefold() == "i̇"
    kv_path = str(Path(td) / "probe19.kv")
    r, got = build_and_run(
        PROBE.replace("__KVPATH__", kv_path), td, "probe19")
    check("probe runs", r.returncode == 0, r.stderr[-1000:])
    expected = {
        "tr_I_dotless": "0,2",
        "tr_I_i": "none",
        "tr_i_dotted": "0,2",
        "tr_dotted_i": "0,1",
        "tr_dotted_dotless": "none",
        "tr_dotless_I": "0,1",
        "az_I_dotless": "0,2",
        "tr_region": "0,2",
        "root_I_i": "0,1",
        "empty_locale": "0,1",
        "unknown_locale": "refused",
        "tr_class": "0,2",
        "tr_class_i": "none",
        "tr_neg_class_dotless": "none",
        "tr_neg_class_i": "0,1",
        "tr_ascii_I_dotless": "0,2",
        "tr_ascii_I_i": "none",
        "tr_sharp_ss": "0,2",
        "tr_dotted_seq": "0,1",
        "root_dotted_seq": "0,3",
        "tr_other_letters": "0,1",
        "append_create": "3",
        "append_live": "7",
        "strlen": "7",
        "strlen_absent": "0",
        "range_all": "merhaba",
        "range_neg": "aba",
        "range_clamp": "rhaba",
        "range_inverted": "[]",
        "range_absent": "[]",
        "setrange_pad": "5",
        "pad_len": "5",
        "pad_zeros": "true",
        "pad_tail": "xy",
        "setrange_mid": "7",
        "greet_now": "merHABa",
        "setrange_empty_absent": "0",
        "ghost_absent": "false",
        "setrange_negative": "-1",
        "append_ttl": "3",
        "ttl_alive_5000": "true",
        "ttl_dead_6000": "false",
        "append_expired": "1",
        "expired_value": "z",
        "incr_absent": "1.5",
        "incr_live": "3.75",
        "incr_word": "none",
        "word_unchanged": "abc",
        "incr_inf": "none",
        "score_unchanged": "3.75",
        "bg_active": "0/15/true",
        "bg_working": "0/240/true",
        "bg_frequent": "0/480/true",
        "bg_rare": "1/-1/false",
        "bg_rare_exempt": "0/-1/false",
        "bg_rare_initiated": "2/-1/false",
        "bg_restricted": "3/-1/false",
        "bg_restricted_initiated": "2/-1/false",
        "bg_never": "3/-1/false",
        "bg_user_restricted": "3/-1/false",
        "bg_user_restricted_initiated": "0/15/true",
        "bg_pre28": "0/15/true",
        "bg_unknown": "1/-1/false",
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
        check("studio UI match-size button served",
              "designer-match-size" in html
              and 'op: "match_size"' in html)
        session = None

        def op(payload):
            nonlocal session
            status, data = post("/api/designer",
                                {"session": session,
                                 "op": payload})
            if status == 200:
                session = data["session"]
            return status, data

        for name, x, w, h in [("a", 0, 80, 30),
                              ("b", 100, 50, 20),
                              ("c", 200, 40, 10)]:
            op({"op": "add", "widget": {
                "kind": "label", "name": name, "x": x,
                "y": 0, "w": w, "h": h}})
        status, data = op({"op": "match_size",
                           "names": ["a", "b", "c"],
                           "dimension": "width"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio match_size width",
              status == 200
              and all(preview[n]["w"] == 80
                      for n in "abc")
              and preview["b"]["h"] == 20
              and preview["b"]["x"] == 100,
              json.dumps(data.get("preview"))[:400])
        status, data = op({"op": "match_size",
                           "names": ["a", "b"],
                           "dimension": "both"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio match_size both",
              status == 200
              and (preview["b"]["w"], preview["b"]["h"])
              == (80, 30),
              json.dumps(data.get("preview"))[:400])
        status, data = op({"op": "undo"})
        preview = {row["name"]: row
                   for row in data["preview"]["widgets"]}
        check("studio undo covers match_size",
              status == 200
              and preview["b"]["h"] == 20,
              json.dumps(data.get("preview"))[:300])
        op({"op": "redo"})
        op({"op": "add", "widget": {
            "kind": "panel", "name": "p", "x": 0, "y": 100,
            "w": 100, "h": 100}})
        op({"op": "add", "parent": "p", "widget": {
            "kind": "label", "name": "inner", "x": 1,
            "y": 1, "w": 50, "h": 20}})
        status, _ = op({"op": "match_size",
                        "names": ["a", "inner"],
                        "dimension": "both"})
        check("studio match_size mixed parents refused",
              status == 400, str(status))
        status, _ = op({"op": "match_size",
                        "names": ["a"],
                        "dimension": "both"})
        check("studio match_size single refused",
              status == 400, str(status))
        status, _ = op({"op": "match_size",
                        "names": ["a", "b"],
                        "dimension": "area"})
        check("studio match_size bad dimension refused",
              status == 400, str(status))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()


def check_example(td):
    r = run([str(YEVC), "run",
             str(ROOT / "examples" / "closure19_c.yev")],
            timeout=300, cwd=td)
    check("example closure19_c runs",
          r.returncode == 0
          and "tr-I-dotless=0,2" in r.stdout
          and "tr-I-i=none" in r.stdout
          and "append2=7" in r.stdout
          and "range=aba" in r.stdout
          and "rare-action=1" in r.stdout
          and "cloud-h2c-optin=true,false" in r.stdout,
          f"rc={r.returncode} out={r.stdout} err={r.stderr}")


def main():
    units = len(list((ROOT / "std").glob("*.yev")))
    check("std units still 118", units == 118, str(units))
    tmp_root = ROOT / "target" / "check-tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp_root) as td:
        check_fmt(td)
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
