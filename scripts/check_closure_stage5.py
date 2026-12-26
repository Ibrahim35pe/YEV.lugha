#!/usr/bin/env python3
"""Closure stage 5 independent reference checks.

Tracks: HTTP/2 remainders (opt-in server push, HTTP/1.1
Upgrade to h2c, socket timeouts, RFC 9218 priorities +
PRIORITY_UPDATE + prioritised DATA scheduling, Alt-Svc /
coalescing, extended CONNECT), accessibility remainders
(remaining ARIA roles, APCA contrast, semantics store 2,
APG keyboard patterns, roving tabindex, live-region queue,
WCAG 2.2 audit additions), self-host remainders (u64 /
INT_MIN defects, differential corpus vs Stage 0, clear
subset rejection for langtools forms, byte-identical
fixed point).

References are independent: curl (nghttp2) as a real
HTTP/2 peer (prior knowledge and Upgrade), a raw-socket
Python HTTP/2 peer written from RFC 9113, the APCA-W3
formula recomputed in Python, base64url from Python, and
Stage 0 itself for the self-host differential.
"""
import base64
import ctypes
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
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


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=60):
    return subprocess.run([str(exe), *args],
                          capture_output=True, text=True,
                          timeout=timeout)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(
                    ("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.05)
    return False


# ---------------------------------------------------------- pure units
PURE_SRC = f"""
import "{ROOT}/std/http2.yev";
import "{ROOT}/std/accessibility.yev";
fn main() -> Int {{
    // RFC 9218 priority field table.
    let cases: List<String> = ["u=0", "u=7, i", "i",
        "u=9", "x=1, u=2", "", "u=3"];
    var i = 0;
    while i < cases.len() {{
        let p = http2_parse_priority_field(&cases[i]);
        println(to_string(p.urgency) + "/"
            + to_string(p.incremental) + "/"
            + to_string(p.present));
        i = i + 1;
    }}
    println(http2_priority_field_value(1, true));
    println(http2_priority_field_value(9, false));
    // Alt-Svc.
    let alt = http2_parse_alt_svc(
        &"h3=\\":443\\"; ma=60, h2=\\"alt.example:8443\\"; ma=3600; persist=1");
    println(to_string(alt.ok) + " " + alt.protocol
        + " " + alt.host + " " + to_string(alt.port)
        + " " + to_string(alt.max_age) + " "
        + to_string(alt.persist));
    let alt2 = http2_parse_alt_svc(&"h2=\\":8443\\"");
    println(to_string(alt2.ok) + " [" + alt2.host
        + "] " + to_string(alt2.port) + " "
        + to_string(alt2.max_age));
    println(http2_parse_alt_svc(&"h3=\\":443\\"").ok);
    println(http2_parse_alt_svc(&"h2=\\"x:99999\\"").ok);
    // Coalescing / SAN.
    var sans: List<String> = ["*.example", "a.test"];
    println(http2_san_matches(&"store.example", &sans[0]));
    println(http2_san_matches(&"a.b.example", &sans[0]));
    println(http2_san_matches(&"example", &sans[0]));
    println(http2_can_coalesce(&"store.example", 443,
        &"other.example", 443, &sans, true, false));
    println(http2_can_coalesce(&"store.example", 8443,
        &"other.example", 443, &sans, true, false));
    println(http2_can_coalesce(&"store.example", 8443,
        &"other.example", 443, &sans, true, true));
    println(http2_can_coalesce(&"store.example", 443,
        &"other.example", 443, &sans, false, true));
    // base64url of the settings payload shape.
    println(http2_base64url_encode(&"hello?"));
    println(http2_base64url_encode(&""));
    match http2_base64url_decode(&"aGVsbG8_") {{
        Ok(v) => println(v),
        Err(e) => println("err " + e)
    }};
    match http2_base64url_decode(&"a!b") {{
        Ok(v) => println("bad-ok"),
        Err(e) => println("rejected")
    }};
    // APCA table (text,bg pairs printed as Lc milli).
    let pairs: List<Int> = [0, 16777215, 16777215, 0,
        1193046, 16777215, 7777777, 16777215,
        16777215, 3368601, 8421504, 8421504];
    i = 0;
    while i < pairs.len() {{
        println(http2_clone_string(&to_string(
            a11y_apca_lc_milli(pairs[i], pairs[i + 1]))));
        i = i + 2;
    }}
    println(a11y_apca_required_lc_milli(12000, false));
    println(a11y_apca_required_lc_milli(18000, false));
    println(a11y_apca_required_lc_milli(24000, false));
    // Roles: every stage-5 role has EN + AR names.
    var named = 0;
    i = 48;
    while i <= 81 {{
        if a11y_role_name(i).len() > 0
            && a11y_role_name_ar(i).len() > 0 {{
            named = named + 1;
        }}
        i = i + 1;
    }}
    println(named);
    println(a11y_role_name(A11Y_ROLE_TABLIST));
    // APG keys.
    println(a11y_key_action(A11Y_ROLE_TAB,
        &"arrowright", false));
    println(a11y_key_action(A11Y_ROLE_TAB,
        &"arrowright", true));
    println(a11y_key_action(A11Y_ROLE_TREEITEM,
        &"arrowright", true));
    println(a11y_key_action(A11Y_ROLE_SLIDER,
        &"pageup", false));
    println(a11y_key_action(A11Y_ROLE_DIALOG,
        &"escape", false));
    println(a11y_key_action(A11Y_ROLE_LINK,
        &"space", false));
    println(a11y_key_action(A11Y_ROLE_COMBOBOX,
        &"arrowdown", false));
    // Semantics 2 + accessible name + audit.
    var tree = a11y_new();
    let label_id = a11y_add(&mut tree, 0 - 1,
        A11Y_ROLE_TEXT, &"البريد الإلكتروني");
    let field = a11y_add(&mut tree, 0 - 1,
        A11Y_ROLE_TEXTFIELD, &"");
    let link = a11y_add(&mut tree, 0 - 1,
        A11Y_ROLE_LINK, &"click here");
    let heading = a11y_add(&mut tree, 0 - 1,
        A11Y_ROLE_HEADING, &"");
    var sem = a11y_semantics_new();
    var sem2 = a11y_semantics2_new();
    a11y_set_labelled_by(&mut sem2, field, label_id);
    a11y_set_readonly(&mut sem2, field, true);
    a11y_set_current(&mut sem2, link, &"page");
    a11y_set_tabindex(&mut sem2, link, 3);
    a11y_set_aria_hidden(&mut sem2, link, true);
    println(a11y_accessible_name(&tree, &sem2, field));
    println(a11y_describe_semantic2(&tree, &sem,
        &sem2, field));
    println(a11y_set_current(&mut sem2, link, &"bogus"));
    let issues = a11y_audit_stage5(&tree, &sem2);
    i = 0;
    while i < issues.len() {{
        println(to_string(issues[i].node_id) + ":"
            + to_string(issues[i].code));
        i = i + 1;
    }}
    // Roving tabindex.
    var tabs = a11y_new();
    let list = a11y_add(&mut tabs, 0 - 1,
        A11Y_ROLE_TABLIST, &"tabs");
    let t0 = a11y_add(&mut tabs, list, A11Y_ROLE_TAB,
        &"a");
    let t1 = a11y_add(&mut tabs, list, A11Y_ROLE_TAB,
        &"b");
    let roving = a11y_roving_tabindex(&tabs, list, t1);
    println(roving.len());
    println(roving[1]);
    println(roving[3]);
    // Live queue: assertive preempts polite, dedupe.
    var queue = a11y_live_queue_new();
    a11y_live_queue_push(&mut queue, &"saved", false);
    a11y_live_queue_push(&mut queue, &"saved", false);
    a11y_live_queue_push(&mut queue,
        &"token=abc123 failed", true);
    println(queue.messages.len());
    println(a11y_live_queue_next(&mut queue));
    println(a11y_live_queue_next(&mut queue));
    // WCAG 2.2 decisions.
    println(a11y_target_meets_22(24, 24, 0));
    println(a11y_target_meets_22(20, 20, 0));
    println(a11y_target_meets_22(20, 20, 24));
    println(a11y_text_spacing_ok(1500, 2000, 120, 160));
    println(a11y_text_spacing_ok(1400, 2000, 120, 160));
    return 0;
}}
"""


def apca_lc_milli(text, bg):
    def lum(c):
        ch = [((c >> 16) & 255) / 255,
              ((c >> 8) & 255) / 255, (c & 255) / 255]
        return (0.2126729 * ch[0] ** 2.4
                + 0.7151522 * ch[1] ** 2.4
                + 0.0721750 * ch[2] ** 2.4)

    def clamp(y):
        return y + (0.022 - y) ** 1.414 if y < 0.022 else y

    txt, b = clamp(lum(text)), clamp(lum(bg))
    if abs(b - txt) < 0.0005:
        return 0
    if b > txt:
        s = (b ** 0.56 - txt ** 0.57) * 1.14
        return 0 if s < 0.1 else round((s - 0.027) * 100000)
    s = (b ** 0.65 - txt ** 0.62) * 1.14
    return 0 if s > -0.1 else round((s + 0.027) * 100000)


def pure_checks(tmp):
    exe = build(PURE_SRC, tmp, "pure")
    out = run(exe).stdout.strip().splitlines()
    expected_head = [
        "0/false/true", "7/true/true", "3/true/true",
        "3/false/false", "2/false/true", "3/false/false",
        "3/false/true", "u=1, i", "u=7",
        "true h2 alt.example 8443 3600 true",
        "true [] 8443 86400", "false", "false",
        "true", "false", "false", "true", "false",
        "true", "false",
        base64.urlsafe_b64encode(b"hello?").decode().rstrip("="),
        "", "hello?", "rejected",
    ]
    check(out[:len(expected_head)] == expected_head,
          "priority/alt-svc/coalesce/base64url table",
          f"{out[:len(expected_head)]}")
    pairs = [(0, 16777215), (16777215, 0),
             (1193046, 16777215), (7777777, 16777215),
             (16777215, 3368601), (8421504, 8421504)]
    got = [int(x) for x in out[len(expected_head):
                                len(expected_head) + 6]]
    want = [apca_lc_milli(t, b) for t, b in pairs]
    check(all(abs(g - w) <= 2 for g, w in zip(got, want)),
          "APCA Lc matches Python APCA-W3 reference",
          f"{got} vs {want}")
    rest = out[len(expected_head) + 6:]
    check(rest[:3] == ["75000", "60000", "45000"],
          "APCA guidance thresholds", f"{rest[:3]}")
    check(rest[3] == "34" and rest[4] == "tab list",
          "34 stage-5 roles named EN+AR", f"{rest[3:5]}")
    # NEXT=2 PREV=3 COLLAPSE=8 PAGE_UP=11 CLOSE=6 NONE=0 OPEN=14
    check(rest[5:12] == ["2", "3", "8", "11", "6", "0", "14"],
          "APG key actions incl. RTL flip", f"{rest[5:12]}")
    check(rest[12] == "البريد الإلكتروني",
          "accessible name via labelled-by", rest[12])
    check("read only" in rest[13],
          "semantics2 description", rest[13])
    check(rest[14] == "false",
          "aria-current token validation", rest[14])
    issues = rest[15:20]
    check(sorted(issues) == sorted(
        ["1:22", "2:16", "2:17", "2:18", "3:21"]),
        "stage-5 audit codes", f"{issues}")
    check(rest[20:23] == ["4", "-1", "0"],
          "roving tabindex", f"{rest[20:23]}")
    check(rest[23] == "1" and "abc123" not in rest[24]
          and rest[25] == "",
          "live queue preempt+dedupe+scrub",
          f"{rest[23:26]}")
    check(rest[26:31] == ["true", "false", "true",
                          "true", "false"],
          "WCAG 2.2 target/text-spacing", f"{rest[26:31]}")

# ---------------------------------------------------------- HTTP/2 peers
SERVER_SRC = f"""
import "{ROOT}/std/http2.yev";
fn parse_port(s: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < s.len() {{
        value = value * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}

fn handler(request: Http2Request) -> Http2ServerResponse {{
    if &request.path == &"/" {{
        return http2_text_response(200, &"main-page");
    }}
    return http2_text_response(404, &"nope");
}}
fn main() -> Int {{
    // arg1 mode: push | upgrade | plain ; arg2 port
    let mode = arg(1);
    let port = parse_port(&arg(2));
    var config = http2_config();
    config.timeout_ms = 15000;
    if &mode == &"upgrade" {{
        let listener: Int = tcp_listen(port);
        let fd: Int = tcp_accept(listener);
        tcp_close(listener);
        var conn = match http2_server_accept_upgrade(
                fd, config) {{
            Ok(c) => c,
            Err(e) => {{ println("accept-err " + e);
                return 1; }}
        }};
        let failure = http2_serve_connection(
            &mut conn, handler);
        http2_conn_close(&mut conn);
        println("served " + failure);
        return 0;
    }}
    let listener: Int = tcp_listen(port);
    let fd: Int = tcp_accept(listener);
    tcp_close(listener);
    var conn = match http2_server_accept(fd, config) {{
        Ok(c) => c,
        Err(e) => {{ println("accept-err " + e);
            return 1; }}
    }};
    var pushes: List<Http2PushResource> = [];
    pushes.push(Http2PushResource {{
        parent_path: "/", path: "/style.css",
        content_type: "text/css", body: "body{{}}"
    }});
    let failure = http2_serve_connection_with_pushes(
        &mut conn, handler, &pushes);
    http2_conn_close(&mut conn);
    println("served " + failure);
    return 0;
}}
"""

CLIENT_SRC = f"""
import "{ROOT}/std/http2.yev";
fn parse_port(s: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < s.len() {{
        value = value * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}

fn drain(conn: &mut Http2Conn) -> Int {{
    var steps = 0;
    while steps < 40 {{
        let event = http2_conn_next_event(conn);
        if event.kind == HTTP2_EVENT_PUSH_PROMISE {{
            println("push " + to_string(event.stream_id)
                + " parent "
                + to_string(event.parent_stream_id)
                + " " + http2_headers_get(
                    &event.headers, &":path"));
        }} else if event.kind == HTTP2_EVENT_HEADERS {{
            println("headers "
                + to_string(event.stream_id) + " "
                + http2_headers_get(&event.headers,
                    &":status"));
            if event.end_stream
                && event.stream_id % 2 == 0 {{
                println("pushed-done");
            }}
        }} else if event.kind == HTTP2_EVENT_DATA {{
            println("data " + to_string(event.stream_id)
                + " " + event.data);
            if event.end_stream
                && event.stream_id % 2 == 0 {{
                println("pushed-done");
            }}
            if event.end_stream
                && event.stream_id % 2 == 1 {{
                println("main-done");
                return 0;
            }}
        }} else if event.kind == HTTP2_EVENT_ERROR {{
            println("error " + event.error);
            return 1;
        }} else if event.kind == HTTP2_EVENT_CLOSED {{
            println("closed");
            return 0;
        }}
        steps = steps + 1;
    }}
    return 2;
}}
fn main() -> Int {{
    // arg1 mode: push | nopush | upgrade | timeout
    // arg2 port
    let mode = arg(1);
    let port = parse_port(&arg(2));
    var config = http2_config();
    config.timeout_ms = 15000;
    if &mode == &"push" {{ config.enable_push = true; }}
    if &mode == &"timeout" {{ config.timeout_ms = 400; }}
    if &mode == &"upgrade" {{
        var conn = match http2_client_connect_upgrade(
                &"127.0.0.1", port, &"/",
                &"127.0.0.1", config) {{
            Ok(c) => c,
            Err(e) => {{ println("connect-err " + e);
                return 1; }}
        }};
        let code = drain(&mut conn);
        http2_conn_close(&mut conn);
        return code;
    }}
    var conn = match http2_client_connect(
            &"127.0.0.1", port, config) {{
        Ok(c) => c,
        Err(e) => {{ println("connect-err " + e);
            return 1; }}
    }};
    if &mode == &"timeout" {{
        let event = http2_conn_next_event(&mut conn);
        println("event " + to_string(event.kind)
            + " " + event.error);
        return 0;
    }}
    var headers: List<Http2Header> = [];
    headers.push(http2_header(&":method", &"GET"));
    headers.push(http2_header(&":scheme", &"http"));
    headers.push(http2_header(&":path", &"/"));
    headers.push(http2_header(&":authority",
        &"127.0.0.1"));
    headers.push(http2_header(&"priority", &"u=1, i"));
    let opened = http2_conn_open_stream(&mut conn,
        &headers, true);
    if !opened.ok {{
        println("open-err " + opened.error);
        return 1;
    }}
    println(http2_conn_send_priority_update(
        &mut conn, opened.stream_id + 2, 0, true));
    let code = drain(&mut conn);
    http2_conn_close(&mut conn);
    return code;
}}
"""


def start_server(exe, mode, port):
    proc = subprocess.Popen(
        [str(exe), mode, str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)
    # Do not probe-connect: the server accepts exactly
    # one connection. Give it a moment to listen.
    time.sleep(0.4)
    return proc


def finish(proc, timeout=30):
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return out, err + " TIMEOUT"
    return out, err


def http2_checks(tmp):
    server = build(SERVER_SRC, tmp, "h2server")
    client = build(CLIENT_SRC, tmp, "h2client")

    # Push enabled: promised stream + response + main.
    port = free_port()
    proc = start_server(server, "push", port)
    result = run(client, ["push", str(port)], timeout=30)
    out, err = finish(proc)
    check("push 2 parent 1 /style.css" in result.stdout
          and "data 2 body{}" in result.stdout
          and "data 1 main-page" in result.stdout
          and result.returncode == 0,
          "server push end-to-end (YEV<->YEV)",
          result.stdout + result.stderr)
    check("served" in out, "push server served clean",
          out + err)

    # Push disabled client: server must skip the push
    # (peer SETTINGS_ENABLE_PUSH=0), main still works.
    port = free_port()
    proc = start_server(server, "push", port)
    result = run(client, ["nopush", str(port)], timeout=30)
    finish(proc)
    check("push " not in result.stdout
          and "data 1 main-page" in result.stdout,
          "push skipped when client disables it",
          result.stdout + result.stderr)

    # curl (nghttp2) prior knowledge against push server.
    port = free_port()
    proc = start_server(server, "push", port)
    curl = subprocess.run(
        ["curl", "-s", "--http2-prior-knowledge",
         f"http://127.0.0.1:{port}/"],
        capture_output=True, text=True, timeout=30)
    finish(proc)
    check(curl.stdout == "main-page",
          "curl/nghttp2 prior-knowledge peer",
          curl.stdout + curl.stderr)

    # h2c Upgrade: YEV client <-> YEV server.
    port = free_port()
    proc = start_server(server, "upgrade", port)
    result = run(client, ["upgrade", str(port)],
                 timeout=30)
    out, err = finish(proc)
    check("data 1 main-page" in result.stdout
          and result.returncode == 0,
          "h2c upgrade YEV<->YEV",
          result.stdout + result.stderr + out + err)

    # h2c Upgrade: curl --http2 (upgrade) -> YEV server.
    port = free_port()
    proc = start_server(server, "upgrade", port)
    curl = subprocess.run(
        ["curl", "-s", "--http2",
         f"http://127.0.0.1:{port}/"],
        capture_output=True, text=True, timeout=30)
    out, err = finish(proc)
    check(curl.stdout == "main-page",
          "curl --http2 upgrade peer",
          curl.stdout + curl.stderr + out + err)

    # Timeout: silent peer, client read is bounded.
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def silent():
        conn, _ = listener.accept()
        time.sleep(3)
        conn.close()
        listener.close()

    thread = threading.Thread(target=silent, daemon=True)
    thread.start()
    started = time.time()
    result = run(client, ["timeout", str(port)],
                 timeout=20)
    elapsed = time.time() - started
    check("timed out" in result.stdout and elapsed < 2.5,
          "socket timeout bounds a silent peer",
          f"{result.stdout} elapsed={elapsed:.2f}")

    # Raw Python peer: verify PRIORITY_UPDATE frame and
    # priority header arrive; answer with SETTINGS +
    # literal HPACK :status 200 + DATA.
    raw_priority_check(client)


def frame(ftype, flags, sid, payload):
    return (struct.pack(">I", len(payload))[1:]
            + bytes([ftype, flags])
            + struct.pack(">I", sid & 0x7fffffff)
            + payload)


def read_exact(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise ConnectionError("eof")
        data += chunk
    return data


def read_frame(conn):
    head = read_exact(conn, 9)
    length = int.from_bytes(head[:3], "big")
    payload = read_exact(conn, length) if length else b""
    return head[3], head[4], struct.unpack(
        ">I", head[5:9])[0] & 0x7fffffff, payload



class _NV(ctypes.Structure):
    _fields_ = [("name", ctypes.POINTER(ctypes.c_uint8)),
                ("value", ctypes.POINTER(ctypes.c_uint8)),
                ("namelen", ctypes.c_size_t),
                ("valuelen", ctypes.c_size_t),
                ("flags", ctypes.c_uint8)]


def hpack_decode(block):
    """Decode an HPACK block with libnghttp2 (real peer
    codec); returns list of (name, value) or None."""
    try:
        ng = ctypes.CDLL("libnghttp2.so.14")
    except OSError:
        return None
    inflater = ctypes.c_void_p()
    if ng.nghttp2_hd_inflate_new(
            ctypes.byref(inflater), 4096) != 0:
        return None
    out = []
    pos = 0
    while pos < len(block):
        nv = _NV()
        flags = ctypes.c_int(0)
        buf = (ctypes.c_uint8
               * (len(block) - pos)).from_buffer_copy(
                   block[pos:])
        n = ng.nghttp2_hd_inflate_hd2(
            inflater, ctypes.byref(nv),
            ctypes.byref(flags), buf,
            len(block) - pos, 1)
        if n < 0:
            return None
        pos += n
        if flags.value & 2:
            out.append((
                bytes(nv.name[:nv.namelen]).decode(),
                bytes(nv.value[:nv.valuelen]).decode()))
        if n == 0:
            break
    ng.nghttp2_hd_inflate_end_headers(inflater)
    ng.nghttp2_hd_inflate_del(inflater)
    return out


def raw_priority_check(client):
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    seen = {}

    def serve():
        conn, _ = listener.accept()
        conn.settimeout(10)
        preface = read_exact(conn, 24)
        seen["preface"] = preface == \
            b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
        # Our SETTINGS (empty) first.
        conn.sendall(frame(4, 0, 0, b""))
        # Read frames until PRIORITY_UPDATE (type 16).
        for _ in range(12):
            ftype, flags, sid, payload = read_frame(conn)
            if ftype == 1:  # HEADERS: HPACK block
                seen["headers_block"] = payload
            if ftype == 16:
                seen["priority_update"] = (
                    struct.unpack(">I", payload[:4])[0],
                    payload[4:].decode())
                break
        # ACK their SETTINGS, answer stream 1:
        # HPACK indexed :status 200 (0x88), then DATA.
        conn.sendall(frame(4, 1, 0, b""))
        conn.sendall(frame(1, 0x4, 1, b"\x88"))
        conn.sendall(frame(0, 0x1, 1, b"main-page"))
        time.sleep(0.5)
        conn.close()
        listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    result = run(client, ["push", str(port)], timeout=30)
    thread.join(timeout=10)
    check(seen.get("preface") is True,
          "raw peer: client preface exact", str(seen))
    check(seen.get("priority_update") == (3, "u=0, i"),
          "raw peer: PRIORITY_UPDATE frame (RFC 9218)",
          str(seen))
    decoded = hpack_decode(seen.get("headers_block", b""))
    check(decoded is not None
          and ("priority", "u=1, i") in decoded,
          "raw peer: priority header sent (nghttp2 HPACK)",
          str(decoded))
    check("data 1 main-page" in result.stdout,
          "raw peer: response consumed",
          result.stdout + result.stderr)

SCHED_SERVER = f"""
import "{ROOT}/std/http2.yev";
fn parse_port(s: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < s.len() {{
        value = value * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}

fn main() -> Int {{
    let port = parse_port(&arg(1));
    var config = http2_config();
    config.timeout_ms = 120000;
    let listener: Int = tcp_listen(port);
    let fd: Int = tcp_accept(listener);
    tcp_close(listener);
    var conn = match http2_server_accept(fd, config) {{
        Ok(c) => c,
        Err(e) => {{ println("err " + e); return 1; }}
    }};
    var steps = 0;
    var done = 0;
    while steps < 60 && done < 3 {{
        let event = http2_conn_next_event(&mut conn);
        if event.kind == HTTP2_EVENT_DATA {{
            println("data " + to_string(event.stream_id)
                + " " + to_string(event.data.len()));
            if event.end_stream {{ done = done + 1; }}
        }} else if event.kind == HTTP2_EVENT_CLOSED
            || event.kind == HTTP2_EVENT_ERROR {{
            steps = 60;
        }}
        steps = steps + 1;
    }}
    http2_conn_close(&mut conn);
    return 0;
}}
"""

SCHED_CLIENT = f"""
import "{ROOT}/std/http2.yev";
fn parse_port(s: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < s.len() {{
        value = value * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}

fn open_req(conn: &mut Http2Conn, path: &String,
        urgency: String) -> Int {{
    var headers: List<Http2Header> = [];
    headers.push(http2_header(&":method", &"POST"));
    headers.push(http2_header(&":scheme", &"http"));
    headers.push(http2_header(&":path", path));
    headers.push(http2_header(&":authority",
        &"127.0.0.1"));
    headers.push(http2_header(&"priority", &urgency));
    let opened = http2_conn_open_stream(conn,
        &headers, false);
    return opened.stream_id;
}}
fn main() -> Int {{
    let port = parse_port(&arg(1));
    var config = http2_config();
    config.timeout_ms = 120000;
    var conn = match http2_client_connect(
            &"127.0.0.1", port, config) {{
        Ok(c) => c,
        Err(e) => {{ println("err " + e); return 1; }}
    }};
    // Stream 1: urgency 5; 3: urgency 0 incremental;
    // 5: urgency 0 non-incremental.
    let s1 = open_req(&mut conn, &"/low", "u=5");
    let s3 = open_req(&mut conn, &"/inc", "u=0, i");
    let s5 = open_req(&mut conn, &"/urgent", "u=0");
    var ids: List<Int> = [s1, s3, s5];
    let order = http2_schedule_order(&conn, &ids);
    println(to_string(order[0]) + "," + to_string(order[1])
        + "," + to_string(order[2]));
    var big = "";
    var i = 0;
    while i < 40000 {{ big += "x"; i = i + 1; }}
    var chunks: List<Http2DataChunk> = [];
    chunks.push(Http2DataChunk {{
        stream_id: s1, data: "low", end_stream: true }});
    chunks.push(Http2DataChunk {{
        stream_id: s3, data: big, end_stream: true }});
    chunks.push(Http2DataChunk {{
        stream_id: s5, data: "urgent",
        end_stream: true }});
    let failure = http2_conn_send_data_prioritized(
        &mut conn, &chunks);
    println("sent [" + failure + "]");
    http2_conn_close(&mut conn);
    return 0;
}}
"""

CONNECT_CLIENT = f"""
import "{ROOT}/std/http2.yev";
fn parse_port(s: &String) -> Int {{
    var value = 0;
    var i = 0;
    while i < s.len() {{
        value = value * 10 + (s.byte_at(i) - 48);
        i = i + 1;
    }}
    return value;
}}

fn main() -> Int {{
    let port = parse_port(&arg(1));
    var config = http2_config();
    config.timeout_ms = 15000;
    var conn = match http2_client_connect(
            &"127.0.0.1", port, config) {{
        Ok(c) => c,
        Err(e) => {{ println("err " + e); return 1; }}
    }};
    var extra: List<Http2Header> = [];
    let opened = http2_conn_open_extended_connect(
        &mut conn, &"websocket", &"http", &"/ws",
        &"127.0.0.1", &extra);
    if !opened.ok {{
        println("open-err " + opened.error);
        return 1;
    }}
    println(http2_conn_send_data(&mut conn,
        opened.stream_id, &"ping", false));
    var steps = 0;
    while steps < 20 {{
        let event = http2_conn_next_event(&mut conn);
        if event.kind == HTTP2_EVENT_DATA {{
            println("data " + event.data);
            http2_conn_close(&mut conn);
            return 0;
        }}
        if event.kind == HTTP2_EVENT_ERROR
            || event.kind == HTTP2_EVENT_CLOSED {{
            println("closed " + event.error);
            return 1;
        }}
        steps = steps + 1;
    }}
    return 2;
}}
"""


def scheduler_checks(tmp):
    server = build(SCHED_SERVER, tmp, "schedserver")
    client = build(SCHED_CLIENT, tmp, "schedclient")
    port = free_port()
    proc = subprocess.Popen(
        [str(server), str(port)], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    time.sleep(0.4)
    result = run(client, [str(port)], timeout=180)
    out, err = finish(proc, timeout=180)
    check(result.stdout.strip().splitlines()[:1] == ["3,5,1"]
          or result.stdout.strip().splitlines()[:1]
          == ["5,3,1"],
          "schedule order by urgency",
          result.stdout + result.stderr)
    lines = [l for l in out.splitlines()
             if l.startswith("data ")]
    # Urgent non-incremental (5) before incremental
    # slices (3), low urgency (1) last.
    check(lines and lines[0] == "data 5 6"
          and lines[-1] == "data 1 3"
          and sum(int(l.split()[2]) for l in lines
                  if l.split()[1] == "3") == 40000,
          "prioritised DATA batch order on the wire",
          out + err)

    # Extended CONNECT against a raw peer.
    connect_client = build(CONNECT_CLIENT, tmp,
                           "connectclient")
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET,
                        socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    seen = {}

    def serve():
        conn, _ = listener.accept()
        conn.settimeout(10)
        read_exact(conn, 24)
        # SETTINGS_ENABLE_CONNECT_PROTOCOL=1 (RFC 8441):
        # the client now refuses a tunnel without it.
        conn.sendall(frame(4, 0, 0,
                           b"\x00\x08\x00\x00\x00\x01"))
        for _ in range(12):
            ftype, flags, sid, payload = read_frame(conn)
            if ftype == 1:
                seen["block"] = payload
            if ftype == 0 and payload == b"ping":
                seen["ping"] = True
                break
        conn.sendall(frame(4, 1, 0, b""))
        conn.sendall(frame(1, 0x4, 1, b"\x88"))
        conn.sendall(frame(0, 0, 1, b"pong"))
        time.sleep(0.5)
        conn.close()
        listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    result = run(connect_client, [str(port)], timeout=30)
    thread.join(timeout=10)
    decoded = hpack_decode(seen.get("block", b""))
    check(decoded is not None
          and (":protocol", "websocket") in decoded
          and (":method", "CONNECT") in decoded
          and seen.get("ping") is True
          and "data pong" in result.stdout,
          "extended CONNECT tunnel at connection layer",
          f"{seen} {result.stdout} {result.stderr}")


# ---------------------------------------------------------- self-host
VALID = {
    "u64_range": (
        "fn main() -> Int { let x: UInt64 = "
        "18446744073709551615u64; println(x); "
        "return match x { "
        "9223372036854775808u64.. => 0, _ => 1 }; }"),
    "intmin": (
        "fn main() -> Int { "
        "println(0 - 9223372036854775807 - 1); "
        "return 0; }"),
    "closures_generics": (
        "fn ident<T>(x: T) -> T { return x; }\n"
        "fn main() -> Int { let inc: fn(Int) -> Int = |x: Int| x + 1; "
        "println(inc(ident(41))); return 0; }"),
    "inheritance": None,  # examples/inheritance.yev
    # Generic classes were a subset rejection when this
    # stage was written; closure7-selfhost parity made
    # them valid in the self-host tools, so they are a
    # differential-valid case now (same output as
    # Stage 0), not a rejection expectation.
    "generic_class": (
        "class Box<T> { pub value: T }\n"
        "fn main() -> Int { let b = Box { value: 7 }; "
        "println(b.value); return 0; }"),
}
INVALID = {
    "type_error": (
        "fn main() -> Int { let x: Int = \"s\"; "
        "return x; }"),
    "unknown_name": (
        "fn main() -> Int { return missing; }"),
}
SUBSET = {
    "array": (
        "fn main() -> Int { let a: Array<Int, 3> = "
        "[10, 20, 12]; println(a[1]); return 0; }"),
    "dyn": (
        "trait Shape { fn area(self: &Self) -> Int; }\n"
        "struct Square { side: Int }\n"
        "impl Shape for Square { "
        "fn area(self: &Self) -> Int "
        "{ return self.side * self.side; } }\n"
        "fn main() -> Int { let s: dyn Shape = "
        "Square { side: 3 }; println(s.area()); "
        "return 0; }"),
    "assoc_type": (
        "trait Iter { type Item; "
        "fn first(self: &Self) -> Self::Item; }\n"
        "struct C { v: Int }\n"
        "impl Iter for C { type Item = Int; "
        "fn first(self: &Self) -> Int "
        "{ return self.v; } }\n"
        "fn main() -> Int { let c = C { v: 9 }; "
        "println(c.first()); return 0; }"),
    "companion": (
        "struct S { v: Int }\n"
        "companion S { fn make() -> S "
        "{ return S { v: 5 }; } }\n"
        "fn main() -> Int { println(S::make().v); "
        "return 0; }"),
    "multi_bound": (
        "trait A { fn a(self: &Self) -> Int; }\n"
        "trait B { fn b(self: &Self) -> Int; }\n"
        "struct S { v: Int }\n"
        "impl A for S { fn a(self: &Self) -> Int "
        "{ return self.v; } }\n"
        "impl B for S { fn b(self: &Self) -> Int "
        "{ return 2; } }\n"
        "fn total<T: A + B>(x: &T) -> Int "
        "{ return x.a() + x.b(); }\n"
        "fn main() -> Int { let s = S { v: 40 }; "
        "println(total(&s)); return 0; }"),
    "raii": (
        "struct R { v: Int }\n"
        "impl R { fn drop(self: &mut Self) -> Unit "
        "{ println(99); } }\n"
        "fn main() -> Int { let r = R { v: 1 }; "
        "println(r.v); return 0; }"),
    "float16": (
        "fn main() -> Int { let x: Float16 = 1.5f16; "
        "println(x); return 0; }"),
}


def selfhost_checks(tmp):
    tools = {}
    for name in ("parser", "checker", "compiler"):
        exe = tmp / f"self-{name}"
        result = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "selfhost" / f"{name}.yev"),
             "-o", str(exe)],
            capture_output=True, text=True, timeout=600)
        check(result.returncode == 0,
              f"selfhost {name} builds with Stage 0",
              result.stdout + result.stderr)
        tools[name] = exe

    def stage0_run(src_path, tag):
        exe = tmp / f"stage0-{tag}"
        built = subprocess.run(
            [str(YEVC), "build", str(src_path), "-o",
             str(exe)], capture_output=True, text=True,
            timeout=300)
        if built.returncode != 0:
            return None
        return run(exe, timeout=30)

    def self_run(src_path, tag):
        asm = tmp / f"self-{tag}.s"
        built = subprocess.run(
            [str(tools["compiler"]), str(src_path),
             str(asm)], capture_output=True, text=True,
            timeout=300)
        if built.returncode != 0:
            return None
        exe = tmp / f"self-{tag}"
        linked = subprocess.run(
            ["cc", "-nostdlib", "-static", str(asm),
             "-o", str(exe)], capture_output=True,
            text=True, timeout=120)
        if linked.returncode != 0:
            return None
        return run(exe, timeout=30)

    for name, source in VALID.items():
        if source is None:
            src = ROOT / "examples" / "inheritance.yev"
        else:
            src = tmp / f"valid-{name}.yev"
            src.write_text(source + "\n")
        parsed = run(tools["parser"], [str(src)],
                     timeout=60)
        checked = run(tools["checker"], [str(src)],
                      timeout=60)
        expected = stage0_run(src, name)
        got = self_run(src, name)
        check(parsed.returncode == 0
              and checked.returncode == 0
              and expected is not None and got is not None
              and got.stdout == expected.stdout
              and got.returncode == expected.returncode,
              f"differential valid: {name}",
              f"parser={parsed.returncode} "
              f"checker={checked.returncode} "
              f"stage0={expected} self={got}")

    for name, source in INVALID.items():
        src = tmp / f"invalid-{name}.yev"
        src.write_text(source + "\n")
        stage0 = subprocess.run(
            [str(YEVC), "check", str(src)],
            capture_output=True, text=True, timeout=60)
        checked = run(tools["checker"], [str(src)],
                      timeout=60)
        compiled = run(tools["compiler"],
                       [str(src), str(tmp / "x.s")],
                       timeout=60)
        check(stage0.returncode != 0
              and checked.returncode not in (0, 101)
              and compiled.returncode not in (0, 101),
              f"differential invalid rejected: {name}",
              f"{stage0.returncode} {checked.returncode} "
              f"{compiled.returncode}")

    for name, source in SUBSET.items():
        src = tmp / f"subset-{name}.yev"
        src.write_text(source + "\n")
        stage0 = subprocess.run(
            [str(YEVC), "check", str(src)],
            capture_output=True, text=True, timeout=60)
        checked = run(tools["checker"], [str(src)],
                      timeout=60)
        compiled = run(tools["compiler"],
                       [str(src), str(tmp / "x.s")],
                       timeout=60)
        check(stage0.returncode == 0
              and checked.returncode not in (0, 101)
              and compiled.returncode not in (0, 101)
              and (checked.stderr + compiled.stderr)
              .strip() != "",
              f"subset clear rejection (no crash/silent): "
              f"{name}",
              f"stage0={stage0.returncode} "
              f"checker={checked.returncode} "
              f"selfc={compiled.returncode} "
              f"{checked.stderr} {compiled.stderr}")

    # Byte-identical fixed point: gen-1 (built by
    # Stage 0) compiles compiler.yev; gen-2 recompiles
    # it to identical assembly and runs a u64 program.
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("[skip] fixed point (SKIP_FIXED_POINT=1)")
        return
    compiler_src = ROOT / "selfhost" / "compiler.yev"
    asm1 = tmp / "gen1.s"
    r1 = subprocess.run(
        [str(tools["compiler"]), str(compiler_src),
         str(asm1)], capture_output=True, text=True,
        timeout=3600)
    check(r1.returncode == 0, "gen-1 compiles compiler.yev",
          r1.stdout + r1.stderr)
    if r1.returncode != 0:
        return
    gen2 = tmp / "gen2"
    linked = subprocess.run(
        ["cc", "-nostdlib", "-static", str(asm1),
         "-o", str(gen2)], capture_output=True,
        text=True, timeout=300)
    check(linked.returncode == 0, "gen-2 links",
          linked.stdout + linked.stderr)
    if linked.returncode != 0:
        return
    asm2 = tmp / "gen2.s"
    r2 = subprocess.run(
        [str(gen2), str(compiler_src), str(asm2)],
        capture_output=True, text=True, timeout=3600)
    same = (r2.returncode == 0
            and asm1.read_bytes() == asm2.read_bytes())
    check(same,
          f"byte-identical fixed point "
          f"({asm1.stat().st_size} bytes)",
          r2.stdout + r2.stderr)
    src = tmp / "valid-u64_range.yev"
    asm3 = tmp / "gen2-u64.s"
    r3 = subprocess.run(
        [str(gen2), str(src), str(asm3)],
        capture_output=True, text=True, timeout=300)
    exe3 = tmp / "gen2-u64"
    subprocess.run(["cc", "-nostdlib", "-static",
                    str(asm3), "-o", str(exe3)],
                   capture_output=True, text=True,
                   timeout=120)
    got = run(exe3, timeout=30) if exe3.exists() else None
    check(r3.returncode == 0 and got is not None
          and got.stdout.strip()
          == "18446744073709551615"
          and got.returncode == 0,
          "gen-2 compiles and runs u64 program",
          f"{r3.stdout} {r3.stderr} {got}")


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}")
        return 1
    with tempfile.TemporaryDirectory(
            prefix="yev-stage5-", dir=_check_tmp_parent()) as td:
        tmp = Path(td)
        pure_checks(tmp)
        http2_checks(tmp)
        scheduler_checks(tmp)
        # Outside-developer trial example.
        exe = tmp / "example"
        built = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples" / "stage5_closure.yev"),
             "-o", str(exe)], capture_output=True,
            text=True, timeout=300)
        result = run(exe, timeout=30) \
            if built.returncode == 0 else None
        check(result is not None
              and "stage5 ok" in result.stdout
              and result.returncode == 0,
              "outside trial examples/stage5_closure.yev",
              built.stdout + built.stderr
              + (result.stdout if result else ""))
        selfhost_checks(tmp)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks "
          f"passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
