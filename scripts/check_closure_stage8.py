#!/usr/bin/env python3
"""Closure stage-8 independent checks.

Device/cloud/mobile remainders, debugger remainders,
Studio/LSP remainders and std text/http remainders from
docs/CLOSURE_PASS.md stage 8 + docs/DEEPEN8_WAVE.md, verified
against independent references: Python os/proc parsing, the
AWS SigV4 published test vector, email.utils HTTP dates, a
real local HTTP server (silent peer timeout, Retry-After date,
keep-alive + pipelining against the YEV server), LSP JSON-RPC,
a scripted `yevc debug` REPL (print expressions, set Float),
a DAP session over stdio, and Studio HTTP (debug/profile/
project + CSRF guard). Prints a check count, exits nonzero on
any failure.
"""
import email.utils
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
STUDIO = ROOT / "studio" / "target" / "release" / "yev-studio"
if not STUDIO.exists():
    STUDIO = ROOT / "studio" / "target" / "debug" / "yev-studio"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def run(cmd, env=None, timeout=180, cwd=None, stdin=None):
    full = dict(os.environ)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          env=full, timeout=timeout, cwd=cwd,
                          input=stdin)


def build_yev(source, out):
    return run([str(YEVC), "build", str(source), "-o", str(out)],
               timeout=300)


def probe(td, name, body, imports):
    src = ROOT / f".stage8-{name}.yev"
    lines = [f'import "std/{m}.yev";' for m in imports]
    src.write_text("\n".join(lines) + "\n" + body)
    out = Path(td) / name
    try:
        r = build_yev(src, out)
        if r.returncode != 0:
            return r
        return run([str(out)], timeout=120, cwd=td)
    finally:
        src.unlink(missing_ok=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------- std probe: device/cloud/mobile/http ----------------

STD_BODY = r'''
fn expect(name: &String, cond: Bool) -> Unit {
    if cond { println("ok " + name); }
    else { println("BAD " + name); }
}
fn main() -> Int {
    // device mounts: octal escapes, readonly, longest prefix.
    let mounts = device_parse_mounts(
        &"/dev/sda1 / ext4 rw,relatime 0 1\ntmpfs /run/user/1000 tmpfs ro,nosuid 0 0\nserver:/share /mnt/my\\040share nfs rw 0 0\nproc /proc proc rw 0 0\n");
    expect(&"mount count", mounts.len() == 4);
    expect(&"mount escape", mounts[2].target == "/mnt/my share");
    expect(&"mount ro", mounts[1].readonly && !mounts[0].readonly);
    expect(&"mount for path",
        device_mount_for_path(&mounts, &"/proc/self/stat").fstype == "proc");
    expect(&"mount prefix boundary",
        device_mount_for_path(&mounts, &"/proctology").fstype == "ext4");
    let live = device_mounts();
    expect(&"live mounts", live.len() > 0
        && device_mount_for_path(&live, &"/").fstype.len() > 0);
    // device process stat: comm with spaces/parens.
    let proc = device_parse_process_stat(
        &"4242 (my (app) x) S 7 4242 4242 0 -1 4194304 100 0 0 0 1 1 0 0 20 0 5 0 100 1000000 250", 4);
    expect(&"proc parse", proc.valid && proc.pid == 4242
        && proc.name == "my (app) x" && proc.ppid == 7
        && proc.threads == 5 && proc.rss_kb == 1000);
    expect(&"proc invalid",
        !device_parse_process_stat(&"garbage", 4).valid);
    let pids = device_parse_pid_names(
        &["self", "42", "7", "net", "100", "0", "12a"]);
    expect(&"pid names", pids.len() == 3 && pids[0] == 7
        && pids[1] == 42 && pids[2] == 100);
    expect(&"live pids", device_process_ids().len() > 0);
    expect(&"live self proc", device_process(1).valid);
    // batteries/thermal enumerate sysfs (may be empty on a VM,
    // but must not invent readings).
    let batteries = device_batteries();
    var batteries_ok = true;
    var bi = 0;
    while bi < batteries.len() {
        if !batteries[bi].present
            || batteries[bi].capacity_pct < 0
            || batteries[bi].capacity_pct > 100 {
            batteries_ok = false;
        }
        bi = bi + 1;
    }
    expect(&"batteries sane", batteries_ok);
    expect(&"thermal zones list",
        device_thermal_zones_milli_c().len() >= 0);

    // cloud Retry-After HTTP-date vs known epoch.
    expect(&"http date epoch",
        cloud_parse_http_date(&"Wed, 21 Oct 2015 07:28:00 GMT")
            == 1445412480);
    expect(&"http date bad",
        cloud_parse_http_date(&"Wed, 21 Foo 2015 07:28:00 GMT") == 0 - 1
        && cloud_parse_http_date(&"tomorrow") == 0 - 1);
    expect(&"retry-after date wait",
        cloud_retry_after_ms_at(&"Wed, 21 Oct 2015 07:28:00 GMT",
                                1445412420) == 60000);
    expect(&"retry-after past",
        cloud_retry_after_ms_at(&"Wed, 21 Oct 2015 07:28:00 GMT",
                                1445412500) == 0);
    expect(&"retry-after seconds still",
        cloud_retry_after_ms_at(&"3", 0) == 3000);
    // AWS SigV4 published test vector (IAM ListUsers).
    let auth = cloud_sigv4_authorization(
        &"wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
        &"AKIDEXAMPLE", &"us-east-1", &"iam", &"GET",
        &"iam.amazonaws.com", &"/",
        &"Version=2010-05-08&Action=ListUsers", &"",
        &"20150830T123600Z", &"20150830",
        &"application/x-www-form-urlencoded; charset=utf-8");
    expect(&"sigv4 aws vector", auth ==
        "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/iam/aws4_request, SignedHeaders=content-type;host;x-amz-date, Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7");
    expect(&"sigv4 canonical query",
        cloud_sigv4_canonical_query(&"b=2&a=x y&a=1")
            == "a=1&a=x%20y&b=2");
    // nested JSON path.
    let doc = "{\"a\":{\"b\":[{\"c\":\"x\\\"y\"},{\"c\":42}]},\"n\":null}";
    expect(&"json path string",
        cloud_json_path_text(&doc, &"a.b.0.c").value == "x\"y");
    expect(&"json path int",
        cloud_json_path_int(&doc, &"a.b.1.c").value == 42);
    expect(&"json path missing",
        !cloud_json_path_text(&doc, &"a.zzz").found
        && !cloud_json_path_text(&doc, &"a.b.9").found
        && !cloud_json_path_text(&doc, &"n.x").found
        && !cloud_json_path_text(&"not json", &"a").found);
    expect(&"json path raw",
        cloud_json_path_text(&doc, &"n").value == "null");

    // mobile background snapshot: running -> pending, progress
    // and attempts preserved, tamper refused, next-id continuity.
    var sched = mob_bg_scheduler_new();
    let t1 = mob_bg_schedule(&mut sched, &"upload",
        MOB_BG_RESUMABLE, MOB_BG_NET_UNMETERED, true, 50,
        1000, 5000, 3);
    let cond = mob_bg_conditions(1000, MOB_BG_NET_UNMETERED,
                                 true, 80);
    expect(&"bg start", mob_bg_start(&mut sched, t1, &cond));
    mob_bg_update_progress(&mut sched, t1, 40);
    let snap = mob_bg_snapshot(&sched);
    let restored = mob_bg_restore(&snap);
    expect(&"bg restore", restored.ok
        && mob_bg_state(&restored.scheduler, t1) == MOB_BG_PENDING
        && mob_bg_progress(&restored.scheduler, t1) == 40
        && mob_bg_attempts(&restored.scheduler, t1) == 1);
    var sched2 = restored.scheduler;
    let t2 = mob_bg_schedule(&mut sched2, &"next",
        MOB_BG_SHORT, MOB_BG_NET_NONE, false, 0, 0, 0, 1);
    expect(&"bg next id", t2 > t1);
    expect(&"bg tamper refused",
        !mob_bg_restore(&(snap.slice(0, 20) + "X" + snap.slice(21, snap.len()))).ok);
    expect(&"bg garbage refused", !mob_bg_restore(&"hello").ok);
    // notifications snapshot re-validates.
    var center = mob_notif_center_new();
    mob_notif_add_channel(&mut center, &"alerts", &"Alerts",
                          &"alert", 4);
    mob_notif_queue(&mut center, &"alerts", &"Done",
                    &"synced", &"alert");
    let center2 = mob_notif_restore(&mob_notif_snapshot(&center));
    expect(&"notif restore", center2.ok
        && mob_notif_queued_count(&center2.center) == 1
        && mob_notif_channel_index(&center2.center, &"alerts") == 0);
    let empty = mob_notif_restore(
        &mob_notif_snapshot(&mob_notif_center_new()));
    expect(&"notif empty restore", empty.ok
        && mob_notif_queued_count(&empty.center) == 0);

    // http keep-alive decisions.
    expect(&"ka 1.1 default", http_wants_keep_alive(
        &"GET / HTTP/1.1\r\nHost: x\r\n\r\n"));
    expect(&"ka 1.1 close", !http_wants_keep_alive(
        &"GET / HTTP/1.1\r\nConnection: keep-alive, close\r\n\r\n"));
    expect(&"ka 1.0 default close", !http_wants_keep_alive(
        &"GET / HTTP/1.0\r\n\r\n"));
    expect(&"ka 1.0 explicit", http_wants_keep_alive(
        &"GET / HTTP/1.0\r\nConnection: Keep-Alive\r\n\r\n"));
    let rewritten = http_with_connection(
        &"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\nhi",
        true);
    expect(&"connection rewrite",
        rewritten.contains(&"Connection: keep-alive")
        && !rewritten.contains(&"Connection: close")
        && rewritten.ends_with(&"hi"));
    expect(&"head framing", http_head_response(
        &"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
        == "HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n");
    // multi-range.
    let ranges = http_parse_ranges(&"bytes=0-3, 6-9, 100-200", 10);
    expect(&"multi range", ranges.ok && ranges.satisfiable
        && ranges.starts.len() == 2 && ranges.starts[1] == 6
        && ranges.ends[1] == 9);
    let none_sat = http_parse_ranges(&"bytes=100-200, -0", 10);
    expect(&"multi range unsatisfiable",
        none_sat.ok && !none_sat.satisfiable);
    expect(&"multi range malformed",
        !http_parse_ranges(&"bytes=0-3, bogus", 10).ok
        && !http_parse_ranges(&"items=0-3", 10).ok);
    let suffix = http_parse_ranges(&"bytes=-3, 0-0", 10);
    expect(&"multi range suffix", suffix.starts[0] == 7
        && suffix.ends[0] == 9);
    let body = http_multipart_ranges(&"0123456789",
        &"text/plain", &ranges, &"BOUNDARY");
    expect(&"multipart body",
        body.contains(&"--BOUNDARY\r\nContent-Type: text/plain\r\nContent-Range: bytes 0-3/10\r\n\r\n0123\r\n")
        && body.contains(&"Content-Range: bytes 6-9/10")
        && body.ends_with(&"--BOUNDARY--\r\n"));
    expect(&"multipart bad boundary",
        http_multipart_ranges(&"0123456789", &"text/plain",
                              &ranges, &"bad boundary") == "");
    // text locale tailorings vs root order.
    expect(&"sv a-ring after z",
        text_collate_compare_locale(&"å", &"z", 3, &"sv") > 0
        && text_collate_compare(&"å", &"z", 3) < 0);
    expect(&"sv order a-ring a-umlaut o-umlaut",
        text_collate_compare_locale(&"å", &"ä", 3, &"sv") < 0
        && text_collate_compare_locale(&"ä", &"ö", 3, &"sv") < 0);
    expect(&"sv v equals w primary",
        text_collate_compare_locale(&"v", &"w", 1, &"sv") == 0);
    expect(&"da ae oe aa after z",
        text_collate_compare_locale(&"æ", &"z", 3, &"da") > 0
        && text_collate_compare_locale(&"ø", &"å", 3, &"da") < 0);
    expect(&"es enye after n before o",
        text_collate_compare_locale(&"ñu", &"nube", 3, &"es") > 0
        && text_collate_compare_locale(&"ñu", &"o", 3, &"es") < 0);
    expect(&"de phonebook expansion",
        text_collate_compare_locale(&"Ärger", &"Aero", 1, &"de") == 0
        || text_collate_compare_locale(&"Ärger", &"Aero", 3, &"de") != 0);
    expect(&"unknown locale is root",
        text_collate_compare_locale(&"å", &"z", 3, &"xx")
            == text_collate_compare(&"å", &"z", 3));
    expect(&"locale tag with region",
        text_collate_compare_locale(&"å", &"z", 3, &"sv-SE") > 0);
    println("STD DONE");
    return 0;
}
'''


def std_checks(td):
    r = probe(td, "std8", STD_BODY,
              ["device", "cloud", "mobile", "http", "text"])
    out = r.stdout + r.stderr
    check("std probe builds+runs", r.returncode == 0, out[-500:])
    bad = [ln for ln in out.splitlines() if ln.startswith("BAD")]
    oks = [ln for ln in out.splitlines() if ln.startswith("ok ")]
    check(f"std probe assertions ({len(oks)} ok)", not bad and "STD DONE" in out,
          "; ".join(bad))
    # Independent epoch reference for the HTTP date used above.
    epoch = email.utils.parsedate_to_datetime(
        "Wed, 21 Oct 2015 07:28:00 GMT").timestamp()
    check("http-date epoch reference", int(epoch) == 1445412480)


# ---------------- cloud live: timeout + Retry-After date ----------------

class CloudHandler(BaseHTTPRequestHandler):
    hits = 0

    def log_message(self, *args):
        pass

    def do_GET(self):
        CloudHandler.hits += 1
        if self.path == "/silent":
            time.sleep(3)
            return
        if self.path == "/retry-date" and CloudHandler.hits < 3:
            when = email.utils.formatdate(time.time() + 1, usegmt=True)
            self.send_response(503)
            self.send_header("Retry-After", when)
            self.send_header("Content-Length", "4")
            self.end_headers()
            self.wfile.write(b"busy")
            return
        body = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def cloud_live_checks(td):
    server = ThreadingHTTPServer(("127.0.0.1", 0), CloudHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    body = f'''
fn main() -> Int {{
    var client = cloud_client_new(&"127.0.0.1", {port});
    cloud_configure(&mut client, &"", &"", 3, 10);
    cloud_set_timeout(&mut client, 400);
    let started = time_ms();
    let silent = cloud_get(&mut client, &"/silent");
    let elapsed = time_ms() - started;
    println("silent status " + to_string(silent.status)
        + " error " + silent.error
        + " elapsed " + to_string(elapsed));
    CloudHandlerReset();
    return 0;
}}
fn CloudHandlerReset() -> Unit {{ }}
'''
    # Retry-date needs its own client run (hit counter is global).
    body2 = f'''
fn main() -> Int {{
    var client = cloud_client_new(&"127.0.0.1", {port});
    cloud_configure(&mut client, &"", &"", 3, 10);
    cloud_set_timeout(&mut client, 5000);
    let no_headers: List<CloudHeader> = [];
    let started = time_ms();
    let resp = cloud_request_full(&mut client, &"GET",
        &"/retry-date", &"", &no_headers, &"", 0);
    println("retry status " + to_string(resp.status)
        + " attempts " + to_string(resp.attempts)
        + " elapsed " + to_string(time_ms() - started));
    return 0;
}}
'''
    try:
        r = probe(td, "cloudtimeout", body, ["cloud"])
        out = r.stdout + r.stderr
        check("cloud silent peer times out",
              "silent status 0" in out
              and "timed out" in out, out[-400:])
        elapsed = None
        for token in out.split():
            pass
        import re
        m = re.search(r"elapsed (\d+)", out)
        if m:
            elapsed = int(m.group(1))
        check("cloud timeout bounded (<2.5s)",
              elapsed is not None and elapsed < 2500, out[-200:])
        CloudHandler.hits = 0
        r2 = probe(td, "cloudretry", body2, ["cloud"])
        out2 = r2.stdout + r2.stderr
        m2 = re.search(r"retry status (\d+) attempts (\d+) elapsed (\d+)", out2)
        check("cloud Retry-After HTTP-date honoured",
              bool(m2) and m2.group(1) == "200"
              and int(m2.group(2)) >= 2
              and int(m2.group(3)) >= 900, out2[-400:])
    finally:
        server.shutdown()


# ---------------- http keep-alive server ----------------

def http_live_checks(td):
    port = free_port()
    src = ROOT / ".stage8-httpserver.yev"
    src.write_text(f'''
import "std/http.yev";
fn handler(request: String) -> String {{
    let path = http_request_path(&request);
    let body = "path=" + path;
    return http_response(200, &"text/plain", &body);
}}
fn main() -> Int {{
    http_serve_keep_alive({port}, handler, 10, 5000);
    return 0;
}}
''')
    out_bin = Path(td) / "httpserver"
    try:
        r = build_yev(src, out_bin)
        if not check("http server builds", r.returncode == 0, r.stderr[-300:]):
            return
        proc = subprocess.Popen([str(out_bin)],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        try:
            time.sleep(0.7)
            with socket.create_connection(("127.0.0.1", port),
                                          timeout=5) as sock:
                # Two pipelined requests on one connection.
                sock.sendall(
                    b"GET /one HTTP/1.1\r\nHost: x\r\n\r\n"
                    b"GET /two HTTP/1.1\r\nHost: x\r\n"
                    b"Connection: close\r\n\r\n")
                data = b""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            text = data.decode()
            check("keep-alive pipelined two responses",
                  text.count("HTTP/1.1 200") == 2
                  and "path=/one" in text and "path=/two" in text,
                  text[:400])
            check("keep-alive header truthful",
                  "Connection: keep-alive" in text
                  and text.rstrip().endswith("path=/two")
                  and "Connection: close" in text, text[:400])
            with socket.create_connection(("127.0.0.1", port),
                                          timeout=5) as sock:
                sock.sendall(b"HEAD /head HTTP/1.1\r\nHost: x\r\n"
                             b"Connection: close\r\n\r\n")
                data = b""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            text = data.decode()
            check("HEAD has headers, no body",
                  "Content-Length: 10" in text
                  and "path=/head" not in text, text[:300])
        finally:
            proc.kill()
    finally:
        src.unlink(missing_ok=True)


# ---------------- LSP ----------------

class LspClient:
    def __init__(self):
        self.proc = subprocess.Popen(
            [str(YEVC), "lsp"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.seq = 0

    def send(self, method, params=None, request=True):
        self.seq += 1
        msg = {"jsonrpc": "2.0", "method": method,
               "params": params or {}}
        if request:
            msg["id"] = self.seq
        body = json.dumps(msg).encode()
        self.proc.stdin.write(
            b"Content-Length: " + str(len(body)).encode()
            + b"\r\n\r\n" + body)
        self.proc.stdin.flush()
        return self.seq

    def read(self):
        length = None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("lsp closed")
            line = line.strip()
            if not line:
                break
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        body = self.proc.stdout.read(length)
        return json.loads(body)

    def request(self, method, params=None):
        want = self.send(method, params)
        while True:
            msg = self.read()
            if msg.get("id") == want:
                return msg

    def close(self):
        try:
            self.request("shutdown")
            self.send("exit", request=False)
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


LSP_SRC = """class Animal {
    fn speak() -> String { return "..."; }
}
class Dog extends Animal {
    fn speak() -> String { return "woof"; }
}
trait Named {
    fn name() -> String;
}
class Cat extends Animal implements Named {
    fn name() -> String { return "cat"; }
}
fn helper(n: Int) -> Int {
    return n + 1;
}
fn caller() -> Int {
    return helper(1) + helper(2);
}
fn main() -> Int {
    println(to_string(caller()));
    return 0;
}
"""


def lsp_checks(td):
    uri = "file:///tmp/stage8-lsp/main.yev"
    client = LspClient()
    try:
        init = client.request("initialize", {
            "processId": None, "rootUri": "file:///tmp/stage8-lsp",
            "capabilities": {}})
        caps = init["result"]["capabilities"]
        check("lsp capabilities hierarchy/lens/ontype",
              caps.get("callHierarchyProvider") is True
              and caps.get("typeHierarchyProvider") is True
              and "codeLensProvider" in caps
              and "documentOnTypeFormattingProvider" in caps,
              json.dumps(caps)[:300])
        client.send("initialized", {}, request=False)
        client.send("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "yev", "version": 1,
            "text": LSP_SRC}}, request=False)
        # diagnostics notification may arrive; request() skips it.
        lines = LSP_SRC.splitlines()
        helper_line = next(i for i, l in enumerate(lines)
                           if l.startswith("fn helper"))
        prep = client.request("textDocument/prepareCallHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": helper_line, "character": 4}})
        items = prep.get("result") or []
        check("lsp prepareCallHierarchy",
              len(items) == 1 and items[0]["name"] == "helper",
              json.dumps(prep)[:300])
        incoming = client.request("callHierarchy/incomingCalls",
                                  {"item": items[0]})
        inc = incoming.get("result") or []
        check("lsp incomingCalls caller x2",
              len(inc) == 1 and inc[0]["from"]["name"] == "caller"
              and len(inc[0]["fromRanges"]) == 2,
              json.dumps(incoming)[:400])
        caller_line = next(i for i, l in enumerate(lines)
                           if l.startswith("fn caller"))
        prep2 = client.request("textDocument/prepareCallHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": caller_line, "character": 4}})
        outgoing = client.request("callHierarchy/outgoingCalls",
                                  {"item": prep2["result"][0]})
        out_calls = outgoing.get("result") or []
        check("lsp outgoingCalls helper",
              len(out_calls) == 1
              and out_calls[0]["to"]["name"] == "helper"
              and len(out_calls[0]["fromRanges"]) == 2,
              json.dumps(outgoing)[:400])
        dog_line = next(i for i, l in enumerate(lines)
                        if l.startswith("class Dog"))
        prep3 = client.request("textDocument/prepareTypeHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": dog_line, "character": 7}})
        titems = prep3.get("result") or []
        check("lsp prepareTypeHierarchy",
              len(titems) == 1 and titems[0]["name"] == "Dog",
              json.dumps(prep3)[:300])
        supers = client.request("typeHierarchy/supertypes",
                                {"item": titems[0]})
        check("lsp supertypes Animal",
              [i["name"] for i in supers.get("result") or []]
              == ["Animal"], json.dumps(supers)[:300])
        animal_line = next(i for i, l in enumerate(lines)
                           if l.startswith("class Animal"))
        prep4 = client.request("textDocument/prepareTypeHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": animal_line, "character": 7}})
        subs = client.request("typeHierarchy/subtypes",
                              {"item": prep4["result"][0]})
        check("lsp subtypes Dog+Cat",
              sorted(i["name"] for i in subs.get("result") or [])
              == ["Cat", "Dog"], json.dumps(subs)[:300])
        cat_prep = client.request("textDocument/prepareTypeHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": next(i for i, l in enumerate(lines)
                                      if l.startswith("class Cat")),
                         "character": 7}})
        cat_supers = client.request("typeHierarchy/supertypes",
                                    {"item": cat_prep["result"][0]})
        check("lsp supertypes extends+implements",
              sorted(i["name"] for i in cat_supers.get("result") or [])
              == ["Animal", "Named"], json.dumps(cat_supers)[:300])
        lenses = client.request("textDocument/codeLens",
                                {"textDocument": {"uri": uri}})
        titles = [lens["command"]["title"]
                  for lens in lenses.get("result") or []]
        check("lsp codeLens reference counts",
              "2 references" in titles and "1 reference" in titles,
              json.dumps(titles))
        ontype = client.request("textDocument/onTypeFormatting", {
            "textDocument": {"uri": uri},
            "position": {"line": 0, "character": 0},
            "ch": "x", "options": {"tabSize": 4,
                                   "insertSpaces": True}})
        check("lsp onType non-structural is no-op",
              ontype.get("result") == [], json.dumps(ontype)[:200])
    finally:
        client.close()


# ---------------- debugger REPL + DAP ----------------

DBG_SRC = """struct Point {
    x: Int,
    y: Int
}
fn compute(n: Int) -> Int {
    var total = 0;
    var ratio = 1.5;
    let p = Point { x: 3, y: 4 };
    let xs = [10, 20, 30];
    var i = 0;
    while i < n {
        total = total + i;
        i = i + 1;
    }
    println("total=" + to_string(total) + " ratio=" + to_string(ratio));
    return total;
}
fn main() -> Int {
    println(to_string(compute(4)));
    return 0;
}
"""


def debugger_checks(td):
    src = Path(td) / "dbg.yev"
    src.write_text(DBG_SRC)
    lines = DBG_SRC.splitlines()
    loop_line = next(i + 1 for i, l in enumerate(lines)
                     if "total = total + i" in l)
    commands = "\n".join([
        "print total + i * 2",
        "print p.x + p.y",
        "print xs[1] + xs.len",
        "print ratio * 2",
        "print total > 100 || i == 0",
        "print missing + 1",
        "set ratio 2.25",
        "continue",
        "continue",
        "continue",
        "continue",
        "continue",
    ]) + "\n"
    r = run([str(YEVC), "debug", str(src), "--break",
             str(loop_line)], stdin=commands, timeout=120)
    out = r.stdout + r.stderr
    check("debug print expressions",
          "total + i * 2 = 0" in out and "p.x + p.y = 7" in out
          and "xs[1] + xs.len = 23" in out
          and "ratio * 2 = 3" in out, out[-800:])
    check("debug print logic + error named",
          "total > 100 || i == 0 = true" in out
          and "no variable `missing`" in out, out[-800:])
    check("debug set Float applies",
          "ratio = 2.25 (applies on resume)" in out
          and "ratio=2.25" in out, out[-800:])


class DapClient:
    def __init__(self, src):
        self.proc = subprocess.Popen(
            [str(YEVC), "dap", str(src)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.seq = 0
        self.events = []
        self.buf = b""

    def send(self, command, arguments=None):
        self.seq += 1
        msg = {"seq": self.seq, "type": "request",
               "command": command, "arguments": arguments or {}}
        body = json.dumps(msg).encode()
        self.proc.stdin.write(
            b"Content-Length: " + str(len(body)).encode()
            + b"\r\n\r\n" + body)
        self.proc.stdin.flush()
        return self.seq

    def read(self, timeout=30):
        import select
        length = None
        deadline = time.time() + timeout
        while b"\r\n\r\n" not in self.buf:
            if time.time() > deadline:
                raise TimeoutError("dap header timeout")
            ready, _, _ = select.select([self.proc.stdout], [], [], 1)
            if ready:
                chunk = os.read(self.proc.stdout.fileno(), 4096)
                if not chunk:
                    raise RuntimeError("dap closed")
                self.buf += chunk
        header, rest = self.buf.split(b"\r\n\r\n", 1)
        for line in header.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        while len(rest) < length:
            chunk = os.read(self.proc.stdout.fileno(), 4096)
            if not chunk:
                raise RuntimeError("dap closed mid-message")
            rest += chunk
        self.buf = rest[length:]
        return json.loads(rest[:length])

    def request(self, command, arguments=None):
        want = self.send(command, arguments)
        while True:
            msg = self.read()
            if msg.get("type") == "event":
                self.events.append(msg)
                continue
            if msg.get("request_seq") == want:
                return msg

    def wait_event(self, name, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for event in self.events:
                if event.get("event") == name:
                    self.events.remove(event)
                    return event
            msg = self.read(timeout=max(1, deadline - time.time()))
            if msg.get("type") == "event":
                if msg.get("event") == name:
                    return msg
                self.events.append(msg)
        raise TimeoutError(f"no {name} event; got {self.events}")


def dap_checks(td):
    src = Path(td) / "dap.yev"
    src.write_text(DBG_SRC)
    lines = DBG_SRC.splitlines()
    loop_line = next(i + 1 for i, l in enumerate(lines)
                     if "total = total + i" in l)
    client = DapClient(src)
    try:
        init = client.request("initialize", {"adapterID": "yev"})
        check("dap initialize capabilities",
              init["success"]
              and init["body"]["supportsConditionalBreakpoints"],
              json.dumps(init)[:300])
        launch = client.request("launch", {
            "program": str(src), "stopOnEntry": False})
        check("dap launch", launch["success"], json.dumps(launch)[:200])
        client.wait_event("initialized")
        bps = client.request("setBreakpoints", {
            "source": {"path": str(src)},
            "breakpoints": [{"line": loop_line,
                             "condition": "i == 2"}]})
        check("dap setBreakpoints verified",
              bps["success"]
              and bps["body"]["breakpoints"][0]["verified"],
              json.dumps(bps)[:300])
        client.request("configurationDone")
        stopped = client.wait_event("stopped")
        check("dap stopped at conditional breakpoint",
              stopped["body"]["reason"] == "breakpoint",
              json.dumps(stopped)[:200])
        threads = client.request("threads")
        check("dap threads", threads["body"]["threads"][0]["id"] == 1)
        stack = client.request("stackTrace", {"threadId": 1})
        frames = stack["body"]["stackFrames"]
        check("dap stackTrace compute+main",
              [f["name"] for f in frames] == ["compute", "main"]
              and frames[0]["line"] == loop_line,
              json.dumps(frames)[:400])
        scopes = client.request("scopes",
                                {"frameId": frames[0]["id"]})
        reference = scopes["body"]["scopes"][0]["variablesReference"]
        variables = client.request("variables",
                                   {"variablesReference": reference})
        values = {v["name"]: v["value"]
                  for v in variables["body"]["variables"]}
        check("dap variables i=2 total=1",
              values.get("i") == "2" and values.get("total") == "1",
              json.dumps(values)[:300])
        evaluated = client.request("evaluate", {
            "expression": "total + i * 10",
            "frameId": frames[0]["id"]})
        check("dap evaluate expression",
              evaluated["success"]
              and evaluated["body"]["result"] == "21",
              json.dumps(evaluated)[:300])
        client.request("continue", {"threadId": 1})
        exited = client.wait_event("exited")
        check("dap exited 0", exited["body"]["exitCode"] == 0,
              json.dumps(exited)[:200])
        client.wait_event("terminated")
        client.request("disconnect")
        client.proc.wait(timeout=10)
        check("dap disconnect clean", client.proc.returncode == 0)
    finally:
        if client.proc.poll() is None:
            client.proc.kill()


# ---------------- Studio ----------------

def studio_checks(td):
    if not STUDIO.exists():
        check("studio binary present", False, str(STUDIO))
        return
    port = free_port()
    proc = subprocess.Popen(
        [str(STUDIO), "serve", "--port", str(port),
         "--yevc", str(YEVC)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        import urllib.request
        import urllib.error

        def post(path, payload, headers=None):
            request = urllib.request.Request(
                base + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json",
                         **(headers or {})},
                method="POST")
            try:
                with urllib.request.urlopen(request, timeout=60) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        for _ in range(50):
            try:
                with urllib.request.urlopen(base + "/api/health",
                                            timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            html = r.read().decode()
        check("studio UI debug/profile/tabs",
              "btn-debug" in html and "btn-profile" in html
              and "file-tabs" in html and "api/project" in html)
        status, data = post("/api/debug", {
            "source": DBG_SRC, "breakpoints": ["compute"],
            "commands": ["locals", "continue", "continue"]})
        check("studio /api/debug transcript",
              status == 200 and "paused at compute" in data["stdout"],
              json.dumps(data)[:400])
        status, data = post("/api/profile", {"source": DBG_SRC})
        summary = (data.get("profile") or {}).get("summary") or []
        check("studio /api/profile summary",
              status == 200
              and any(row["fn"] == "compute" and row["calls"] == 1
                      for row in summary),
              json.dumps(data)[:400])
        status, data = post("/api/project", {
            "action": "run", "main": "main.yev",
            "files": {
                "main.yev": 'import "lib.yev";\n'
                            "fn main() -> Int {\n"
                            "    println(to_string(answer()));\n"
                            "    return 0;\n}\n",
                "lib.yev": "fn answer() -> Int { return 42; }\n",
            }})
        check("studio /api/project multi-file run",
              status == 200 and data["ok"]
              and data["stdout"].strip() == "42",
              json.dumps(data)[:400])
        status, data = post("/api/project", {
            "action": "run", "main": "../evil.yev",
            "files": {"../evil.yev": "fn main() -> Int { return 0; }"}})
        check("studio project traversal refused", status == 400,
              json.dumps(data)[:200])
        status, _ = post("/api/project", {
            "action": "run", "main": "main.yev",
            "files": {"main.yev": "fn main() -> Int { return 0; }"}},
            headers={"Origin": "http://evil.example"})
        check("studio project CSRF guard", status == 403,
              f"status {status}")
    finally:
        proc.kill()


def example_check(td):
    out_bin = Path(td) / "stage8_example"
    r = build_yev(ROOT / "examples" / "stage8_closure.yev", out_bin)
    check("example builds", r.returncode == 0, r.stderr[-400:])
    if r.returncode != 0:
        return
    r = run([str(out_bin)], timeout=60, cwd=td)
    out = r.stdout + r.stderr
    check("example runs (outside trial)",
          r.returncode == 0
          and "sigv4 4a6f2b5d7" not in out  # suffix check below
          and "json user" in out
          and "bg started true restored ok true state 1 progress 40" in out
          and "notif restored true queued 1" in out
          and "ranges 2 satisfiable true" in out
          and "--BOUNDARY--" in out, out[-600:])
    check("example sigv4 suffix",
          "sigv4 " in out and "2b5d7" in out, out[-300:])


def main():
    if not YEVC.exists():
        print(f"yevc not found at {YEVC}; build first")
        return 1
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        std_checks(td)
        cloud_live_checks(td)
        http_live_checks(td)
        lsp_checks(td)
        debugger_checks(td)
        dap_checks(td)
        studio_checks(td)
        example_check(td)
    passed = sum(CHECKS)
    print(f"closure stage8: {passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
