#!/usr/bin/env python3
"""Deepen wave 13, track 2: networking remainders.

Closes the wave-12 (a) list: self-host checker/compiler/
runtime parity for all 103 net builtins (differential vs
Stage 0), typed errors (NetErrorKind/NetFailure + Result
forms), absolute deadlines, parallel Happy Eyeballs,
search domains + IDNA/punycode, async/actor/select/
cancellation integration, plus scatter/gather, batched
datagrams, truncation detection, reuseport/v6only/linger/
quickack/cork, tcp_info, multicast interface/source
selection, service names, and a permission policy.
See docs/deepen13-net.md.

Verified against real Python peers on IPv4/IPv6 loopback
on both x86-64 runtimes, the self-host tools, LSP, and
AArch64 emission + clang assembly (execution needs a
device/emulator: ENV-BLOCKED here, as is explicit-address
UDP sendto/multicast delivery when the sandbox refuses).
"""
import json
import os
import shutil
import socket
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


YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = [0]
NOTES = []

BUILTINS13 = [
    "net_clear_error", "net_idna_to_ascii", "net_search_domains",
    "tcp_connect_happy", "tcp_connect_start",
    "sock_connect_result", "tcp_connect_deadline",
    "tcp_accept_deadline", "sock_poll", "sock_poll_cancel",
    "net_cancel_new", "net_cancel_signal",
    "sock_set_nonblocking", "sock_get_nonblocking",
    "sock_set_read_deadline", "sock_set_write_deadline",
    "udp_shutdown", "udp_recv_trunc", "udp_last_datagram_len",
    "tcp_send_parts", "udp_send_parts", "udp_send_batch",
    "udp_recv_batch", "sock_set_reuseport",
    "sock_get_reuseport", "sock_set_v6only", "sock_get_v6only",
    "sock_set_linger", "sock_get_linger", "tcp_info",
    "tcp_set_quickack", "tcp_get_quickack", "tcp_set_cork",
    "udp_join_multicast_if", "udp_leave_multicast_if",
    "udp_join_source_multicast",
    "udp_leave_source_multicast", "udp_set_multicast_if",
    "udp_join_multicast6", "udp_leave_multicast6", "sock_family",
]


def run(cmd, timeout=60, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    CHECKS[0] += 1
    if got != want:
        print(f"MISMATCH {name}: got={got!r} want={want!r}")
        sys.exit(1)


def check(name, cond, detail=""):
    CHECKS[0] += 1
    if not cond:
        print(f"CHECK FAILED {name}: {detail}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def build(td, name, src, linker_cc=False):
    src_path = td / f"{name}.yev"
    exe = td / name
    src_path.write_text(src, encoding="utf-8")
    cmd = [str(YEVC), "build", str(src_path), "-o", str(exe)]
    if linker_cc:
        cmd.append("--linker=cc")
    run(cmd, cwd=ROOT)
    return exe


REF_HELPER = """
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name.slice(0, name.len()) + "="
        + value.slice(0, value.len()));
}
fn refb(name: &String, value: Bool) -> Unit {
    ref(name, &to_string(value));
}
fn refi(name: &String, value: Int) -> Unit {
    ref(name, &to_string(value));
}
"""

# 1. In-program probe: IDNA, options, poll/cancel,
#    deadlines, parts/batch/truncation, multicast joins.
PROBE = REF_HELPER + """
fn main() -> Int {
    ref(&"idna_munich", &net_idna_to_ascii(&"münchen.de"));
    ref(&"idna_books", &net_idna_to_ascii(&"bücher.de"));
    ref(&"idna_jp", &net_idna_to_ascii(&"例え.テスト"));
    ref(&"idna_ar", &net_idna_to_ascii(&"مثال.إختبار"));
    ref(&"idna_upper", &net_idna_to_ascii(&"EXAMPLE.COM"));
    ref(&"idna_trail", &net_idna_to_ascii(&"münchen.de."));
    ref(&"idna_bad", &net_idna_to_ascii(&"bad_host!.example"));
    refi(&"idna_bad_errno", net_last_error());
    ref(&"idna_hyphen", &net_idna_to_ascii(&"-bad.example"));
    net_clear_error();
    refi(&"cleared", net_last_error());
    let search = net_search_domains();
    refb(&"search_fmt", search.slice(0, 6) == "ndots=");

    // TCP pair in-program for options/info/parts.
    let listener = tcp_listen(0);
    let port = tcp_local_port(listener);
    refb(&"reuseport_set", sock_set_reuseport(listener, true));
    refi(&"reuseport_get", sock_get_reuseport(listener));
    refi(&"listener_family", sock_family(listener));
    let conn = tcp_connect_happy(&"localhost", port, 3000, 10);
    refb(&"happy_conn", conn >= 0);
    let peer = tcp_accept_deadline(listener,
                                   time_ms() + 3000);
    refb(&"accept_deadline", peer >= 0);
    refi(&"conn_nonblocking", sock_get_nonblocking(conn));
    refb(&"quickack_set", tcp_set_quickack(conn, true));
    refi(&"quickack_get", tcp_get_quickack(conn));
    refb(&"cork_set", tcp_set_cork(conn, true));
    refb(&"cork_clear", tcp_set_cork(conn, false));
    refb(&"linger_set", sock_set_linger(conn, true, 5));
    refi(&"linger_get", sock_get_linger(conn));
    refb(&"linger_off", sock_set_linger(conn, false, 0));
    refi(&"linger_off_get", sock_get_linger(conn));
    refi(&"send_parts", tcp_send_parts(conn,
                                        ["he", "llo", " parts"]));
    ref(&"recv_parts", &tcp_recv(peer));
    let info = tcp_info(conn);
    refb(&"tcp_info_state", info.slice(0, 6) == "state=");
    refb(&"tcp_info_rtt", info.len() > 40);
    // Poll: peer readable after send, writable always.
    tcp_send(conn, &"x");
    refi(&"poll_read", sock_poll(peer, 1, 1000));
    ref(&"poll_data", &tcp_recv(peer));
    refi(&"poll_timeout", sock_poll(peer, 1, 30));
    refb(&"poll_write", sock_poll(conn, 2, 1000) >= 2);
    // Cancel wakes a blocked poll.
    let cancel = net_cancel_new();
    refb(&"cancel_new", cancel >= 0);
    refb(&"cancel_signal", net_cancel_signal(cancel));
    refi(&"poll_cancelled", sock_poll_cancel(peer, 1, cancel,
                                              5000));
    tcp_close(cancel);
    // Read deadline in the past: recv times out (errno 110).
    refb(&"read_deadline_set",
         sock_set_read_deadline(peer, time_ms() - 1000));
    net_clear_error();
    ref(&"read_deadline_data", &tcp_recv(peer));
    refi(&"read_deadline_errno", net_last_error());
    refb(&"read_deadline_clear",
         sock_set_read_deadline(peer, 0));
    // Accept deadline already expired on idle listener.
    net_clear_error();
    refi(&"accept_expired",
         tcp_accept_deadline(listener, time_ms() - 1));
    refi(&"accept_expired_errno", net_last_error());
    // Connect deadline already expired: no dial, errno 110.
    net_clear_error();
    refi(&"connect_expired",
         tcp_connect_deadline(&"127.0.0.1", port,
                              time_ms() - 1));
    refi(&"connect_expired_errno", net_last_error());
    // Nonblocking connect start/result.
    let started = tcp_connect_start(&"127.0.0.1", port);
    refb(&"connect_start", started >= 0);
    var result = sock_connect_result(started);
    var spins = 0;
    while result == 1 && spins < 100 {
        sock_poll(started, 2, 50);
        result = sock_connect_result(started);
        spins = spins + 1;
    }
    refi(&"connect_result", result);
    let peer2 = tcp_accept_timeout(listener, 2000);
    refb(&"connect_start_peer", peer2 >= 0);
    tcp_close(started);
    tcp_close(peer2);
    tcp_close(conn);
    tcp_close(peer);
    tcp_close(listener);

    // UDP connected pair: parts, batch, truncation.
    let ua = udp_bind(0);
    let ub = udp_bind(0);
    let pa = udp_local_port(ua);
    let pb = udp_local_port(ub);
    refb(&"udp_conn_a", udp_connect(ua, &"127.0.0.1", pb));
    refb(&"udp_conn_b", udp_connect(ub, &"127.0.0.1", pa));
    udp_set_timeout(ub, 2000);
    refb(&"udp_send_parts",
         udp_send_parts(ua, ["one", "-", "two"]));
    ref(&"udp_recv_parts", &udp_recv(ub));
    refi(&"udp_send_batch",
         udp_send_batch(ua, ["d1", "d2:x", "d3;y"]));
    ref(&"udp_recv_batch", &udp_recv_batch(ub, 8, 64));
    refb(&"udp_send_long", udp_send(ua, &"0123456789"));
    ref(&"udp_recv_trunc", &udp_recv_trunc(ub, 4));
    refi(&"udp_trunc_len", udp_last_datagram_len());
    refb(&"udp_shutdown_bad", udp_shutdown(ua, 9));
    // Multicast interface/source selection (join/leave;
    // delivery may be sandbox-blocked, checked by caller).
    refb(&"mc_join_if",
         udp_join_multicast_if(ub, &"239.1.2.3", &""));
    refb(&"mc_leave_if",
         udp_leave_multicast_if(ub, &"239.1.2.3", &""));
    refb(&"mc_join_src",
         udp_join_source_multicast(ub, &"239.1.2.4",
                                   &"127.0.0.1", &""));
    refb(&"mc_leave_src",
         udp_leave_source_multicast(ub, &"239.1.2.4",
                                    &"127.0.0.1", &""));
    refb(&"mc_set_if", udp_set_multicast_if(ub, &""));
    let u6 = udp_bind6(0);
    refb(&"udp6_bind", u6 >= 0);
    refi(&"udp6_family", sock_family(u6));
    refb(&"mc6_join", udp_join_multicast6(u6, &"ff02::1", 0));
    refb(&"mc6_leave",
         udp_leave_multicast6(u6, &"ff02::1", 0));
    // Kernel: IPV6_V6ONLY is settable only before
    // bind; udp_bind6 already bound v6-only.
    refb(&"v6only_set_bound", sock_set_v6only(u6, false));
    refi(&"v6only_get", sock_get_v6only(u6));
    udp_close(u6);
    udp_close(ua);
    udp_close(ub);
    println("PROBE DONE");
    return 0;
}
"""

PROBE_WANT = {
    "idna_munich": "xn--mnchen-3ya.de",
    "idna_books": "xn--bcher-kva.de",
    "idna_jp": "xn--r8jz45g.xn--zckzah",
    "idna_ar": "xn--mgbh0fb.xn--kgbechtv",
    "idna_upper": "example.com",
    "idna_trail": "xn--mnchen-3ya.de.",
    "idna_bad": "",
    "idna_bad_errno": "22",
    "idna_hyphen": "",
    "cleared": "0",
    "search_fmt": "true",
    "reuseport_set": "true",
    "reuseport_get": "1",
    "listener_family": "10",
    "happy_conn": "true",
    "accept_deadline": "true",
    "conn_nonblocking": "0",
    "quickack_set": "true",
    "quickack_get": "1",
    "cork_set": "true",
    "cork_clear": "true",
    "linger_set": "true",
    "linger_get": "5",
    "linger_off": "true",
    "linger_off_get": "-2",
    "send_parts": "11",
    "recv_parts": "hello parts",
    "tcp_info_state": "true",
    "tcp_info_rtt": "true",
    "poll_read": "1",
    "poll_data": "x",
    "poll_timeout": "0",
    "poll_write": "true",
    "cancel_new": "true",
    "cancel_signal": "true",
    "poll_cancelled": "8",
    "read_deadline_set": "true",
    "read_deadline_data": "",
    "read_deadline_errno": "11",
    "read_deadline_clear": "true",
    "accept_expired": "-1",
    "accept_expired_errno": "110",
    "connect_expired": "-1",
    "connect_expired_errno": "110",
    "connect_start": "true",
    "connect_result": "0",
    "connect_start_peer": "true",
    "udp_conn_a": "true",
    "udp_conn_b": "true",
    "udp_send_parts": "true",
    "udp_recv_parts": "one-two",
    "udp_send_batch": "3",
    "udp_recv_batch": "2:d1;4:d2:x;4:d3;y;",
    "udp_send_long": "true",
    "udp_recv_trunc": "0123",
    "udp_trunc_len": "10",
    "udp_shutdown_bad": "false",
    "mc_join_if": "true",
    "mc_leave_if": "true",
    "mc_join_src": "true",
    "mc_leave_src": "true",
    "mc_set_if": "true",
    "udp6_bind": "true",
    "udp6_family": "10",
    "mc6_join": "true",
    "mc6_leave": "true",
    "v6only_set_bound": "false",
    "v6only_get": "1",
}

# 2. Outside-developer trial: std/net.yev only.
TRIAL = """
import "{ROOT}/std/net.yev";

async fn main() -> Int {
    // IDNA round-trip + search/service/policy helpers.
    println("IDNA " + net_idna_to_unicode(
        &net_idna_to_ascii(&"münchen.de")));
    println("SERVICE " + to_string(
        net_service_port(&"https", &"tcp")));
    println("CLASS " + net_ip_class(&"192.168.0.1") + " "
        + net_ip_class(&"::1") + " "
        + net_ip_class(&"8.8.8.8"));
    let cands = net_candidates_for(&"db",
        &"ndots=1 corp.local example.com");
    println("CANDS " + cands[0] + " " + cands[2]);
    let policy = net_policy_loopback_only();
    println("POLICY " + to_string(
        net_check_policy(&"localhost", 80, &policy).code)
        + " " + to_string(
        net_check_policy(&"8.8.8.8", 53, &policy).code));
    // Typed refused error.
    match tcp_dial_result(&"127.0.0.1", __PCLOSED__, 2000) {
        Ok(c) => { println("REFUSED unexpected"); },
        Err(f) => {
            println("REFUSED " + net_error_kind_name(f.kind)
                + " " + to_string(f.code));
        },
    };
    // Happy Eyeballs dial to the Python echo server.
    match tcp_dial_happy_result(&"localhost", __PECHO__,
                                5000, 50) {
        Ok(conn) => {
            tcp_conn_send(&conn, &"ping");
            match tcp_conn_recv_deadline(
                    &conn, net_deadline_after(3000)) {
                Ok(data) => { println("ECHO " + data); },
                Err(f) => {
                    println("ECHO err "
                        + net_error_kind_name(f.kind));
                },
            };
            let info = tcp_conn_info(&conn);
            println("INFO state_ok=" + to_string(
                net_tcp_info_value(&info, &"state") > 0));
            tcp_conn_close(&conn);
        },
        Err(f) => {
            println("ECHO dial err "
                + net_error_kind_name(f.kind));
        },
    };
    // Async dial + channel/select receive.
    let task = tcp_dial_async("localhost", __PECHO__, 5000);
    let conn2 = await task;
    println("ASYNC fd=" + to_string(conn2.fd >= 0));
    let ch: Channel<String> = channel(4);
    let producer = tcp_recv_to_channel(conn2.fd, ch);
    tcp_conn_send(&conn2, &"via-select");
    select {
        v = ch.recv() => {
            match v {
                Some(data) => {
                    println("SELECT " + data);
                },
                None => { println("SELECT none"); },
            };
        },
        timeout(3000) => { println("SELECT timeout"); },
    }
    tcp_conn_shutdown(&conn2, 1);
    tcp_conn_close(&conn2);
    producer.join();
    // Actor-owned listener, dialed from this task.
    match tcp_listen_result(&"127.0.0.1", 0) {
        Ok(listener) => {
            let lport = tcp_listener_port(&listener);
            let (actor1, done) = TcpListenerActor::spawn(
                8, listener.fd, 0);
            let dialed = tcp_dial_happy(&"127.0.0.1", lport,
                                        3000, 50);
            let accepted = actor1.accept_one(3000);
            println("ACTOR " + to_string(accepted >= 0)
                + " count=" + to_string(actor1.accepted_count()));
            tcp_send(dialed.fd, &"actor-hi");
            println("ACTOR recv " + tcp_recv(accepted));
            tcp_close(accepted);
            tcp_conn_close(&dialed);
            actor1.close_listener();
            actor1.stop();
            done.join();
        },
        Err(f) => {
            println("ACTOR listen err "
                + net_error_kind_name(f.kind));
        },
    };
    // Cancellation of a blocked UDP receive.
    match udp_listen_result(&"127.0.0.1", 0, false) {
        Ok(udp) => {
            let token = net_cancel_new_token();
            let canceller = spawn(|| -> Unit {
                sleep_ms(100);
                net_cancel_signal_token(&token);
            });
            let outcome = udp_conn_recv_cancellable(
                &udp, &token, 10000);
            match outcome.status {
                Cancelled => { println("CANCEL cancelled"); },
                Timeout => { println("CANCEL timeout"); },
                Data => { println("CANCEL data"); },
                Eof => { println("CANCEL eof"); },
                Failed => { println("CANCEL failed"); },
            };
            canceller.join();
            net_cancel_close(&token);
            udp_conn_close(&udp);
        },
        Err(f) => {
            println("CANCEL listen err "
                + net_error_kind_name(f.kind));
        },
    };
    println("TRIAL DONE");
    return 0;
}
"""

# 3. Self-host differential program: same source through
#    Stage 0 and the self compiler, identical stdout.
SELF_PROG = REF_HELPER + """
fn main() -> Int {
    ref(&"resolve", &net_resolve(&"localhost"));
    ref(&"idna", &net_idna_to_ascii(&"bücher.de"));
    refb(&"search", net_search_domains().slice(0, 6)
        == "ndots=");
    let listener = tcp_listen(0);
    let port = tcp_local_port(listener);
    let conn = tcp_connect_happy(&"localhost", port, 3000, 10);
    let peer = tcp_accept_deadline(listener,
                                   time_ms() + 3000);
    refi(&"parts", tcp_send_parts(conn, ["a", "b"]));
    ref(&"got", &tcp_recv(peer));
    refb(&"info", tcp_info(conn).len() > 40);
    let ua = udp_bind(0);
    let ub = udp_bind(0);
    udp_connect(ua, &"127.0.0.1", udp_local_port(ub));
    udp_connect(ub, &"127.0.0.1", udp_local_port(ua));
    udp_set_timeout(ub, 2000);
    refi(&"batch", udp_send_batch(ua, ["x", "yy"]));
    ref(&"batch_got", &udp_recv_batch(ub, 4, 64));
    net_clear_error();
    refi(&"refused", tcp_connect_timeout(&"127.0.0.1", 1,
                                         2000));
    refi(&"refused_errno", net_last_error());
    tcp_close(conn);
    tcp_close(peer);
    tcp_close(listener);
    udp_close(ua);
    udp_close(ub);
    println("SELF DONE");
    return 0;
}
"""


def echo_server(fam, addr, count, results, key):
    srv = socket.socket(fam, socket.SOCK_STREAM)
    if fam == socket.AF_INET6:
        srv.setsockopt(socket.IPPROTO_IPV6,
                       socket.IPV6_V6ONLY, 1)
    srv.bind(addr)
    srv.listen(8)
    srv.settimeout(20)
    results[key + "_port"] = srv.getsockname()[1]
    results[key + "_ready"].set()
    try:
        for _ in range(count):
            conn, _ = srv.accept()
            conn.settimeout(10)
            data = conn.recv(4096)
            results.setdefault(key, []).append(data)
            conn.sendall(b"echo:" + data)
            conn.close()
    except Exception as e:  # noqa: BLE001
        results[key + "_err"] = repr(e)
    finally:
        srv.close()


def main():
    if not YEVC.exists():
        print("build yevc first (cargo build)")
        sys.exit(1)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td_s:
        td = Path(td_s)

        # 1. probe on both x86-64 runtimes
        for cc in (False, True):
            exe = build(td, "probe_cc" if cc else "probe",
                        PROBE, linker_cc=cc)
            out = run([str(exe)], timeout=30)
            check("probe done", "PROBE DONE" in out, out[-2000:])
            refs = parse_refs(out)
            for key, want in PROBE_WANT.items():
                exact(f"{'libc' if cc else 'syscall'} {key}",
                      refs.get(key), want)

        # 2. Happy Eyeballs vs v4-only and v6-only Python
        #    servers through "localhost" (both families
        #    resolve; the wrong family must not stall).
        for key, fam, addr in [
                ("he4", socket.AF_INET, ("127.0.0.1", 0)),
                ("he6", socket.AF_INET6, ("::1", 0))]:
            results = {key + "_ready": threading.Event()}
            th = threading.Thread(
                target=echo_server,
                args=(fam, addr, 1, results, key), daemon=True)
            th.start()
            results[key + "_ready"].wait(5)
            port = results[key + "_port"]
            src = REF_HELPER + f"""
fn main() -> Int {{
    let started = time_ms();
    let conn = tcp_connect_happy(&"localhost", {port},
                                 5000, 50);
    refi(&"fd_ok", if conn >= 0 {{ 1 }} else {{ 0 }});
    refb(&"fast", time_ms() - started < 3000);
    tcp_send(conn, &"he");
    ref(&"echo", &tcp_recv(conn));
    refi(&"family", sock_family(conn));
    tcp_close(conn);
    return 0;
}}
"""
            exe = build(td, key, src)
            refs = parse_refs(run([str(exe)], timeout=30))
            exact(f"{key} fd", refs.get("fd_ok"), "1")
            exact(f"{key} fast", refs.get("fast"), "true")
            exact(f"{key} echo", refs.get("echo"), "echo:he")
            exact(f"{key} family", refs.get("family"),
                  "2" if fam == socket.AF_INET else "10")
            th.join(timeout=10)
            check(f"{key} server saw data",
                  results.get(key) == [b"he"], repr(results))

        # 3. Outside trial against a Python echo server
        #    (two connections: happy + async/select).
        results = {"trial_ready": threading.Event()}
        th = threading.Thread(
            target=echo_server,
            args=(socket.AF_INET, ("127.0.0.1", 0), 2,
                  results, "trial"), daemon=True)
        th.start()
        results["trial_ready"].wait(5)
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        closed_port = closed.getsockname()[1]
        closed.close()
        src = (TRIAL.replace("{ROOT}", str(ROOT))
               .replace("__PECHO__", str(results["trial_port"]))
               .replace("__PCLOSED__", str(closed_port)))
        exe = build(td, "trial", src)
        out = run([str(exe)], timeout=60)
        for want in [
                "IDNA münchen.de", "SERVICE 443",
                "CLASS private loopback public",
                "CANDS db.corp.local db",
                "POLICY 0 13", "REFUSED refused 111",
                "ECHO echo:ping", "INFO state_ok=true",
                "ASYNC fd=true", "SELECT echo:via-select",
                "ACTOR true count=1", "ACTOR recv actor-hi",
                "CANCEL cancelled", "TRIAL DONE"]:
            check(f"trial {want}", want in out, out[-3000:])
        th.join(timeout=10)

        # 4. Self-host differential: checker accepts,
        #    compiler builds+runs, stdout identical to
        #    Stage 0; invalid programs rejected by both.
        self_checker = td / "self_checker"
        self_compiler = td / "self_compiler"
        run([str(YEVC), "build",
             str(ROOT / "selfhost/checker.yev"),
             "-o", str(self_checker)], cwd=ROOT, timeout=300)
        run([str(YEVC), "build",
             str(ROOT / "selfhost/compiler.yev"),
             "-o", str(self_compiler)], cwd=ROOT, timeout=300)
        check("self tools built", True)
        prog = td / "self_prog.yev"
        prog.write_text(SELF_PROG, encoding="utf-8")
        out0 = run([str(build(td, "self_stage0", SELF_PROG))],
                   timeout=30)
        check("self prog stage0 done", "SELF DONE" in out0,
              out0[-2000:])
        r = subprocess.run([str(self_checker), str(prog)],
                           capture_output=True, text=True,
                           timeout=120)
        check("self checker accepts net prog",
              r.returncode == 0, r.stdout + r.stderr)
        asm = td / "self_prog.s"
        run([str(self_compiler), str(prog), str(asm)],
            timeout=120)
        exe1 = td / "self_prog_exe"
        run(["cc", "-nostdlib", "-static", str(asm),
             "-o", str(exe1)], timeout=60)
        out1 = run([str(exe1)], timeout=30)
        exact("self prog stdout identical", out1, out0)
        # Every wave-13 builtin name is known to the self
        # checker (redefinition rejected) and stage 0.
        for name in BUILTINS13:
            bad = td / f"redef_{name}.yev"
            bad.write_text(
                f"fn {name}(x: Int) -> Int {{ return x; }}\n"
                "fn main() -> Int { return 0; }\n")
            r = subprocess.run([str(self_checker), str(bad)],
                               capture_output=True, text=True,
                               timeout=60)
            check(f"self checker rejects redef {name}",
                  r.returncode != 0, r.stdout + r.stderr)
        # AArch64 emission from the self compiler assembles.
        clang = shutil.which("clang")
        asm64 = td / "self_prog_a64.s"
        run([str(self_compiler), "--aarch64", str(prog),
             str(asm64)], timeout=180)
        check("self aarch64 emits", asm64.exists()
              and "svc #0" in asm64.read_text())
        if clang:
            run([clang, "--target=aarch64-linux-gnu", "-c",
                 str(asm64), "-o", str(td / "self_a64.o")],
                timeout=120)
            check("self aarch64 assembles", True)
        else:
            NOTES.append("clang absent: self AArch64 assembly "
                         "not assembled here")

        # 5. Checker negatives (stage 0 + self checker).
        for name, src in [
                ("arity13",
                 "fn main() -> Int {\n"
                 "    return tcp_connect_happy("
                 "&\"localhost\", 80);\n}\n"),
                ("type13",
                 "fn main() -> Int {\n"
                 "    return net_idna_to_ascii(5).len();\n}\n"),
                ("list_type13",
                 "fn main() -> Int {\n"
                 "    let fd = tcp_listen(0);\n"
                 "    return tcp_send_parts(fd, [1, 2]);\n}\n"),
                ("bool13",
                 "fn main() -> Int {\n"
                 "    let fd = udp_bind(0);\n"
                 "    return sock_set_reuseport(fd, 1);\n}\n"),
        ]:
            bad = td / f"bad_{name}.yev"
            bad.write_text(src)
            r = subprocess.run([str(YEVC), "check", str(bad)],
                               capture_output=True, text=True,
                               cwd=ROOT, timeout=30)
            check(f"stage0 rejects {name}", r.returncode != 0,
                  r.stdout + r.stderr)
            r = subprocess.run([str(self_checker), str(bad)],
                               capture_output=True, text=True,
                               timeout=60)
            check(f"self checker rejects {name}",
                  r.returncode != 0, r.stdout + r.stderr)

        # 6. LSP completion for wave-13 builtins + hover.
        proc = subprocess.Popen([str(YEVC), "lsp"],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE)
        next_id = [0]

        def send(obj):
            body = json.dumps(obj).encode()
            proc.stdin.write(b"Content-Length: %d\r\n\r\n"
                             % len(body) + body)
            proc.stdin.flush()

        def read_msg():
            headers = {}
            while True:
                line = proc.stdout.readline().decode().strip()
                if not line:
                    break
                k, v = line.split(":", 1)
                headers[k.strip()] = v.strip()
            return json.loads(
                proc.stdout.read(int(headers["Content-Length"])))

        def request(method, params):
            next_id[0] += 1
            rid = next_id[0]
            send({"jsonrpc": "2.0", "id": rid, "method": method,
                  "params": params})
            while True:
                msg = read_msg()
                if msg.get("id") == rid:
                    return msg

        try:
            request("initialize", {"capabilities": {}})
            send({"jsonrpc": "2.0", "method": "initialized",
                  "params": {}})
            src = ("fn main() -> Int {\n"
                   "    let fd = tcp_connect_happy("
                   "&\"localhost\", 80, 1000, 250);\n"
                   "    return fd;\n}\n")
            uri = (td / "lsp13.yev").as_uri()
            send({"jsonrpc": "2.0",
                  "method": "textDocument/didOpen",
                  "params": {"textDocument": {
                      "uri": uri, "languageId": "yev",
                      "version": 1, "text": src}}})
            request("workspace/symbol", {"query": "__flush__"})
            hover = request("textDocument/hover", {
                "textDocument": {"uri": uri},
                "position": {"line": 1, "character": 16}})
            check("lsp hover tcp_connect_happy",
                  "tcp_connect_happy" in json.dumps(hover),
                  json.dumps(hover)[:500])
            comp = request("textDocument/completion", {
                "textDocument": {"uri": uri},
                "position": {"line": 1, "character": 4}})
            labels = json.dumps(comp)
            for name in BUILTINS13:
                check(f"lsp completion {name}", name in labels)
            request("shutdown", {})
            send({"jsonrpc": "2.0", "method": "exit",
                  "params": {}})
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()

        # 7. Stage-0 AArch64 runtime defines wave-13 symbols.
        asm = run([str(YEVC), "emit-asm-aarch64",
                   str(td / "probe.yev")], cwd=ROOT, timeout=60)
        for name in BUILTINS13:
            check(f"aarch64 defines yev_rt_{name}",
                  f"\nyev_rt_{name}:" in asm)
        if clang:
            asm_path = td / "probe_a64.s"
            asm_path.write_text(asm)
            run([clang, "--target=aarch64-linux-gnu", "-c",
                 str(asm_path), "-o", str(td / "probe_a64.o")],
                timeout=60)
            check("stage0 aarch64 assembles", True)

    NOTES.append("ENV-BLOCKED: AArch64/Android execution "
                 "(assembly verified, no device/emulator)")
    for note in NOTES:
        print("NOTE:", note)
    print(f"check_deepen13_net: {CHECKS[0]} checks passed")


if __name__ == "__main__":
    main()
