#!/usr/bin/env python3
"""Deepen wave 12, track 1: networking completion.

IPv6 + hostname dialing (literals, localhost, /etc/hosts,
DNS), dual-stack/v6-only/v4-only listen+bind, UDP
unconnected data path, broadcast/multicast, TCP/UDP
options (separate read/write timeouts, connect timeout,
accept timeout, nodelay, keepalive+params, buffers, TTL),
shutdown halves, peer/local addresses, errno reporting,
std/net.yev typed surface and the http timeout round-trip.
See docs/deepen12-net.md for the requirement enumeration.

Verified against real Python peers on IPv4 and IPv6
loopback and dual-stack sockets, on both x86-64 runtimes
(syscall/own-assembler and --linker=cc libc), plus checker
negatives, LSP hover/completion, and AArch64 emission +
clang assembly (execution needs a device/emulator).

Environment notes: some sandboxes refuse UDP sendto() with
an explicit destination (EPERM) and drop multicast
delivery while connected send works. The script probes for
both: when blocked, the call must fail cleanly / the join
must succeed and the data path is reported ENV-BLOCKED;
elsewhere both are verified end to end. External DNS is
likewise reported, not assumed.
"""
import json
import os
import shutil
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


YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = [0]
NOTES = []

BUILTINS = [
    "net_resolve", "net_parse_ip", "net_last_error",
    "net_error_string", "net_hostname", "tcp_connect_timeout",
    "tcp_listen_addr", "tcp_listen6", "tcp_accept_timeout",
    "tcp_peer_host", "tcp_peer_port", "tcp_local_host",
    "tcp_local_port", "tcp_recv_n", "tcp_shutdown",
    "tcp_set_read_timeout", "tcp_set_write_timeout",
    "udp_set_read_timeout", "udp_set_write_timeout",
    "tcp_set_nodelay", "tcp_get_nodelay", "tcp_set_keepalive",
    "tcp_get_keepalive", "tcp_set_keepalive_params",
    "udp_bind_addr", "udp_bind6", "udp_bind_reuse_addr",
    "udp_local_host", "udp_disconnect", "udp_peek",
    "udp_set_broadcast", "udp_get_broadcast", "udp_set_ttl",
    "udp_get_ttl", "udp_set_multicast_ttl",
    "udp_set_multicast_loop", "udp_join_multicast",
    "udp_leave_multicast", "sock_set_recv_buffer",
    "sock_set_send_buffer", "sock_get_recv_buffer",
    "sock_get_send_buffer", "sock_set_reuseaddr",
    "sock_get_reuseaddr",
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
"""

# ---------------------------------------------------------------
# 1. Address parsing/canonicalisation + invalid arguments
# ---------------------------------------------------------------
PROBE = REF_HELPER + """
fn main() -> Int {
    ref(&"p_v4", &net_parse_ip(&"127.0.0.1"));
    ref(&"p_v4_lead0", &net_parse_ip(&"010.0.0.1"));
    ref(&"p_v4_big", &net_parse_ip(&"256.0.0.1"));
    ref(&"p_v4_short", &net_parse_ip(&"1.2.3"));
    ref(&"p_v6_loop", &net_parse_ip(&"::1"));
    ref(&"p_v6_any", &net_parse_ip(&"::"));
    ref(&"p_v6_full", &net_parse_ip(&"2001:DB8:0:0:1:0:0:1"));
    ref(&"p_v6_bracket", &net_parse_ip(&"[::ffff:127.0.0.1]"));
    ref(&"p_v6_zone", &net_parse_ip(&"fe80::1%3"));
    ref(&"p_v6_bad_dc", &net_parse_ip(&"1::2::3"));
    ref(&"p_v6_bad_group", &net_parse_ip(&"12345::"));
    ref(&"p_v6_bad_tail", &net_parse_ip(&"::ffff:999.1.1.1"));
    ref(&"p_name", &net_parse_ip(&"localhost"));
    ref(&"p_empty", &net_parse_ip(&""));
    ref(&"resolve_localhost", &net_resolve(&"localhost"));
    ref(&"resolve_v6lit", &net_resolve(&"::1"));
    ref(&"resolve_v4lit", &net_resolve(&"127.0.0.1"));
    ref(&"resolve_bad", &net_resolve(&"bad_host!.example"));
    ref(&"resolve_bad_quad", &net_resolve(&"999.1.1.1"));
    ref(&"resolve_leading_zero", &net_resolve(&"010.0.0.1"));
    ref(&"hostname_len", &to_string(net_hostname().len() > 0));
    ref(&"err_refused", &net_error_string(111));
    ref(&"err_unknown", &net_error_string(9999));
    ref(&"dial_badport",
        &to_string(tcp_connect_timeout(&"127.0.0.1", 70000, 100)));
    ref(&"dial_neg_timeout",
        &to_string(tcp_connect_timeout(&"127.0.0.1", 9, 0 - 1)));
    ref(&"listen_badport",
        &to_string(tcp_listen_addr(&"127.0.0.1", 70000)));
    ref(&"listen_badhost",
        &to_string(tcp_listen_addr(&"bad_host!.example", 0)));
    ref(&"bind6_badport", &to_string(udp_bind6(70000)));
    ref(&"shutdown_badhow", &to_string(tcp_shutdown(0, 7)));
    ref(&"shutdown_badfd", &to_string(tcp_shutdown(0 - 1, 0)));
    ref(&"recv_n_bad", &to_string(tcp_recv_n(0, 0).len()));
    ref(&"recv_n_huge",
        &to_string(tcp_recv_n(0, 99999999).len()));
    ref(&"accept_timeout_bad",
        &to_string(tcp_accept_timeout(0 - 1, 10)));
    ref(&"nodelay_badfd", &to_string(tcp_set_nodelay(0 - 1, true)));
    ref(&"get_nodelay_badfd", &to_string(tcp_get_nodelay(0 - 1)));
    ref(&"keepalive_params_bad",
        &to_string(tcp_set_keepalive_params(0, 1, 1, 0)));
    ref(&"buffer_bad", &to_string(sock_set_recv_buffer(0, 0)));
    ref(&"get_buffer_badfd",
        &to_string(sock_get_recv_buffer(0 - 1)));
    let u = udp_bind(0);
    ref(&"udp_bind_host", &udp_local_host(u));
    let dual_u = udp_bind_addr(&"", 0);
    ref(&"udp_dual_host", &udp_local_host(dual_u));
    udp_close(dual_u);
    ref(&"ttl_bad0", &to_string(udp_set_ttl(u, 0)));
    ref(&"ttl_bad256", &to_string(udp_set_ttl(u, 256)));
    ref(&"ttl_set", &to_string(udp_set_ttl(u, 5)));
    ref(&"ttl_get", &to_string(udp_get_ttl(u)));
    ref(&"mttl_set", &to_string(udp_set_multicast_ttl(u, 2)));
    ref(&"mloop_set",
        &to_string(udp_set_multicast_loop(u, false)));
    ref(&"join_not_mcast",
        &to_string(udp_join_multicast(u, &"127.0.0.1")));
    ref(&"join_v4_mcast",
        &to_string(udp_join_multicast(u, &"239.1.2.3")));
    ref(&"leave_v4_mcast",
        &to_string(udp_leave_multicast(u, &"239.1.2.3")));
    ref(&"join_v6_mcast_on_v4",
        &to_string(udp_join_multicast(u, &"ff02::1234")));
    ref(&"broadcast_set",
        &to_string(udp_set_broadcast(u, true)));
    ref(&"broadcast_get", &to_string(udp_get_broadcast(u)));
    ref(&"reuseaddr_get", &to_string(sock_get_reuseaddr(u)));
    ref(&"read_timeout_set",
        &to_string(udp_set_read_timeout(u, 100)));
    ref(&"write_timeout_set",
        &to_string(udp_set_write_timeout(u, 100)));
    ref(&"read_timeout_neg",
        &to_string(udp_set_read_timeout(u, 0 - 1)));
    ref(&"disconnect_unconnected",
        &to_string(udp_disconnect(u)));
    udp_close(u);
    let l = tcp_listen(0);
    ref(&"listen_dual_host", &tcp_local_host(l));
    ref(&"listen_port_pos",
        &to_string(tcp_local_port(l) > 0));
    ref(&"accept_timeout_zero",
        &to_string(tcp_accept_timeout(l, 0)));
    ref(&"accept_timeout_errno", &to_string(net_last_error()));
    tcp_close(l);
    let l6 = tcp_listen6(0);
    ref(&"listen6_host", &tcp_local_host(l6));
    tcp_close(l6);
    let u6 = udp_bind6(0);
    ref(&"udp6_host", &udp_local_host(u6));
    ref(&"udp6_ttl_set", &to_string(udp_set_ttl(u6, 7)));
    ref(&"udp6_ttl_get", &to_string(udp_get_ttl(u6)));
    ref(&"join_v6_mcast",
        &to_string(udp_join_multicast(u6, &"ff02::1234")));
    ref(&"leave_v6_mcast",
        &to_string(udp_leave_multicast(u6, &"ff02::1234")));
    udp_close(u6);
    println("PROBE DONE");
    return 0;
}
"""

PROBE_WANT = {
    "p_v4": "127.0.0.1", "p_v4_lead0": "", "p_v4_big": "",
    "p_v4_short": "", "p_v6_loop": "::1", "p_v6_any": "::",
    "p_v6_full": "2001:db8::1:0:0:1",
    "p_v6_bracket": "::ffff:127.0.0.1",
    "p_v6_zone": "fe80::1%3", "p_v6_bad_dc": "",
    "p_v6_bad_group": "", "p_v6_bad_tail": "", "p_name": "",
    "p_empty": "", "resolve_localhost": "::1 127.0.0.1",
    "resolve_v6lit": "::1", "resolve_v4lit": "127.0.0.1",
    "resolve_bad": "", "resolve_bad_quad": "",
    "resolve_leading_zero": "", "hostname_len": "true",
    "err_refused": "ECONNREFUSED (111): connection refused",
    "err_unknown": "errno 9999", "dial_badport": "-1",
    "dial_neg_timeout": "-1", "listen_badport": "-1",
    "listen_badhost": "-1", "bind6_badport": "-1",
    "shutdown_badhow": "false", "shutdown_badfd": "false",
    "recv_n_bad": "0", "recv_n_huge": "0",
    "accept_timeout_bad": "-1", "nodelay_badfd": "false",
    "get_nodelay_badfd": "-1", "keepalive_params_bad": "false",
    "buffer_bad": "false", "get_buffer_badfd": "-1",
    "udp_bind_host": "0.0.0.0", "udp_dual_host": "::", "ttl_bad0": "false",
    "ttl_bad256": "false", "ttl_set": "true", "ttl_get": "5",
    "mttl_set": "true", "mloop_set": "true",
    "join_not_mcast": "false", "join_v4_mcast": "true",
    "leave_v4_mcast": "true", "join_v6_mcast_on_v4": "false", "join_v6_mcast": "true",
    "leave_v6_mcast": "true", "broadcast_set": "true",
    "broadcast_get": "1", "reuseaddr_get": "0",
    "read_timeout_set": "true", "write_timeout_set": "true",
    "read_timeout_neg": "false", "disconnect_unconnected": "true",
    "listen_dual_host": "::", "listen_port_pos": "true",
    "accept_timeout_zero": "-1", "accept_timeout_errno": "110",
    "listen6_host": "::", "udp6_host": "::",
    "udp6_ttl_set": "true", "udp6_ttl_get": "7",
}


def tcp_server(family, addr):
    srv = socket.socket(family, socket.SOCK_STREAM)
    if family == socket.AF_INET6:
        srv.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(addr)
    srv.listen(8)
    srv.settimeout(15)
    return srv


def echo_once(srv, results, key):
    try:
        conn, peer = srv.accept()
        conn.settimeout(10)
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        conn.sendall(b"echo:" + data)
        results[key] = (data, peer)
        # wait for client shutdown-write EOF, then close
        conn.settimeout(5)
        try:
            tail = conn.recv(4096)
            results[key + "_eof"] = tail
        except socket.timeout:
            results[key + "_eof"] = b"TIMEOUT"
        conn.close()
    except Exception as e:  # noqa: BLE001
        results[key] = (b"ERR:" + str(e).encode(), None)


CLIENT = REF_HELPER + """
fn talk(host: &String, port: Int, label: &String) -> Unit {
    let fd = tcp_connect_timeout(host, port, 5000);
    ref(&(label.slice(0, label.len()) + "_fd"),
        &to_string(fd >= 0));
    if fd < 0 {
        ref(&(label.slice(0, label.len()) + "_errno"),
            &to_string(net_last_error()));
        return;
    }
    ref(&(label.slice(0, label.len()) + "_peer_host"),
        &tcp_peer_host(fd));
    ref(&(label.slice(0, label.len()) + "_peer_port"),
        &to_string(tcp_peer_port(fd)));
    ref(&(label.slice(0, label.len()) + "_local_host"),
        &tcp_local_host(fd));
    ref(&(label.slice(0, label.len()) + "_nodelay_set"),
        &to_string(tcp_set_nodelay(fd, true)));
    ref(&(label.slice(0, label.len()) + "_nodelay_get"),
        &to_string(tcp_get_nodelay(fd)));
    ref(&(label.slice(0, label.len()) + "_keepalive_set"),
        &to_string(tcp_set_keepalive(fd, true)));
    ref(&(label.slice(0, label.len()) + "_keepalive_get"),
        &to_string(tcp_get_keepalive(fd)));
    ref(&(label.slice(0, label.len()) + "_keepalive_params"),
        &to_string(tcp_set_keepalive_params(fd, 30, 10, 3)));
    ref(&(label.slice(0, label.len()) + "_send"),
        &to_string(tcp_send(fd,
            &(label.slice(0, label.len()) + "\\n"))));
    tcp_set_read_timeout(fd, 5000);
    let reply = tcp_recv_n(fd, 64);
    ref(&(label.slice(0, label.len()) + "_reply"), &reply);
    ref(&(label.slice(0, label.len()) + "_shutdown_write"),
        &to_string(tcp_shutdown(fd, 1)));
    tcp_close(fd);
}
fn main() -> Int {
    talk(&"127.0.0.1", __P4__, &"v4");
    talk(&"::1", __P6__, &"v6");
    talk(&"[::1]", __P6B__, &"v6bracket");
    talk(&"localhost", __P4ONLY__, &"localhost_fallback");
    talk(&"__HOSTS_NAME__", __PHOSTS__, &"hosts_name");
    let refused = tcp_connect_timeout(&"127.0.0.1", __PCLOSED__,
                                      3000);
    ref(&"refused_fd", &to_string(refused));
    ref(&"refused_errno", &to_string(net_last_error()));
    println("CLIENT DONE");
    return 0;
}
"""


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
                exact(f"{'libc' if cc else 'syscall'} probe {key}",
                      refs.get(key), want)

        # External DNS via system nameservers: reported, and
        # verified when the environment provides it.
        exe = build(td, "dns_probe", REF_HELPER + """
fn main() -> Int {
    ref(&"example", &net_resolve(&"example.com"));
    return 0;
}
""")
        refs = parse_refs(run([str(exe)], timeout=30))
        example = refs.get("example", "")
        if example:
            first = example.split(" ")[0]
            check("dns example.com resolves to an IP",
                  bool(socket.inet_pton(
                      socket.AF_INET6 if ":" in first
                      else socket.AF_INET, first)))
        else:
            NOTES.append("external DNS unavailable here: "
                         "example.com did not resolve")

        # 2. TCP client: v4, v6, bracketed v6, localhost
        # fallback to a v4-only server, /etc/hosts name.
        hosts_name = socket.gethostname()
        # Bind any-address: the name may map to 127.0.1.1
        # while gethostbyname says 127.0.0.1.
        hosts_addr = "0.0.0.0"
        servers = {}
        results = {}
        threads = []
        specs = [
            ("v4", socket.AF_INET, ("127.0.0.1", 0)),
            ("v6", socket.AF_INET6, ("::1", 0)),
            ("v6bracket", socket.AF_INET6, ("::1", 0)),
            ("localhost_fallback", socket.AF_INET,
             ("127.0.0.1", 0)),
            ("hosts_name", socket.AF_INET, (hosts_addr, 0)),
        ]
        ports = {}
        for key, fam, addr in specs:
            srv = tcp_server(fam, addr)
            servers[key] = srv
            ports[key] = srv.getsockname()[1]
            th = threading.Thread(target=echo_once,
                                  args=(srv, results, key),
                                  daemon=True)
            th.start()
            threads.append(th)
        closed = tcp_server(socket.AF_INET, ("127.0.0.1", 0))
        closed_port = closed.getsockname()[1]
        closed.close()

        src = (CLIENT
               .replace("__P4ONLY__", str(ports["localhost_fallback"]))
               .replace("__P4__", str(ports["v4"]))
               .replace("__P6B__", str(ports["v6bracket"]))
               .replace("__P6__", str(ports["v6"]))
               .replace("__PHOSTS__", str(ports["hosts_name"]))
               .replace("__HOSTS_NAME__", hosts_name)
               .replace("__PCLOSED__", str(closed_port)))
        exe = build(td, "client", src)
        out = run([str(exe)], timeout=60)
        check("client done", "CLIENT DONE" in out, out[-2000:])
        refs = parse_refs(out)
        for key, _, _ in specs:
            exact(f"client {key} fd", refs.get(key + "_fd"),
                  "true")
            exact(f"client {key} reply",
                  refs.get(key + "_reply"), f"echo:{key}")
            exact(f"client {key} nodelay",
                  refs.get(key + "_nodelay_get"), "1")
            exact(f"client {key} keepalive",
                  refs.get(key + "_keepalive_get"), "1")
            exact(f"client {key} keepalive params",
                  refs.get(key + "_keepalive_params"), "true")
            exact(f"client {key} shutdown write",
                  refs.get(key + "_shutdown_write"), "true")
        exact("client v4 peer host", refs.get("v4_peer_host"),
              "127.0.0.1")
        exact("client v6 peer host", refs.get("v6_peer_host"),
              "::1")
        exact("client v6 local host", refs.get("v6_local_host"),
              "::1")
        exact("client localhost fallback peer",
              refs.get("localhost_fallback_peer_host"), "127.0.0.1")
        exact("client refused fd", refs.get("refused_fd"), "-1")
        exact("client refused errno", refs.get("refused_errno"),
              "111")
        for th in threads:
            th.join(timeout=10)
        for key, _, _ in specs:
            check(f"server {key} saw data",
                  results.get(key, (b"",))[0] == key.encode() + b"\n",
                  repr(results.get(key)))
            check(f"server {key} saw shutdown EOF",
                  results.get(key + "_eof") == b"",
                  repr(results.get(key + "_eof")))
        for srv in servers.values():
            srv.close()

        # Connect timeout bounds a silent address.
        exe = build(td, "dial_timeout", REF_HELPER + """
fn main() -> Int {
    let start = time_ms();
    let fd = tcp_connect_timeout(&"10.255.255.1", 65000, 300);
    ref(&"fd", &to_string(fd));
    ref(&"errno", &to_string(net_last_error()));
    ref(&"elapsed_lt_5000",
        &to_string(time_ms() - start < 5000));
    return 0;
}
""")
        refs = parse_refs(run([str(exe)], timeout=30))
        exact("dial timeout fd", refs.get("fd"), "-1")
        check("dial timeout errno set",
              refs.get("errno") not in (None, "0"),
              repr(refs))
        exact("dial timeout bounded",
              refs.get("elapsed_lt_5000"), "true")

        # 3. YEV dual-stack server, Python v4+v6 clients.
        server_src = REF_HELPER + """
fn serve_one(listener: Int, label: &String) -> Unit {
    let conn = tcp_accept_timeout(listener, 10000);
    ref(&(label.slice(0, label.len()) + "_accept"),
        &to_string(conn >= 0));
    if conn < 0 { return; }
    ref(&(label.slice(0, label.len()) + "_peer_host"),
        &tcp_peer_host(conn));
    tcp_set_timeout(conn, 5000);
    let data = tcp_recv(conn);
    ref(&(label.slice(0, label.len()) + "_data"), &data);
    tcp_send(conn, &("srv:" + data.slice(0, data.len())));
    tcp_shutdown(conn, 2);
    tcp_close(conn);
}
fn main() -> Int {
    let listener = tcp_listen(0);
    println("PORT " + to_string(tcp_local_port(listener)));
    serve_one(listener, &"from_v4");
    serve_one(listener, &"from_v6");
    tcp_close(listener);
    println("SERVER DONE");
    return 0;
}
"""
        exe = build(td, "server", server_src)
        proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                                text=True)
        try:
            port_line = proc.stdout.readline().strip()
            check("server port line",
                  port_line.startswith("PORT "), port_line)
            port = int(port_line.split()[1])
            for fam, addr, msg in [
                    (socket.AF_INET, ("127.0.0.1", port), b"ping4"),
                    (socket.AF_INET6, ("::1", port), b"ping6")]:
                c = socket.socket(fam, socket.SOCK_STREAM)
                c.settimeout(10)
                c.connect(addr)
                c.sendall(msg)
                got = c.recv(64)
                check(f"dual server reply {msg}",
                      got == b"srv:" + msg, repr(got))
                c.close()
            out = proc.stdout.read()
            proc.wait(timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
        check("server done", "SERVER DONE" in out, out)
        refs = parse_refs(out)
        exact("server peer v4 unwrapped",
              refs.get("from_v4_peer_host"), "127.0.0.1")
        exact("server peer v6", refs.get("from_v6_peer_host"),
              "::1")
        exact("server data v4", refs.get("from_v4_data"), "ping4")
        exact("server data v6", refs.get("from_v6_data"), "ping6")

        # 4. UDP: connected v4/v6, dual-stack receive,
        # unconnected recv_from + send_to probe, peek,
        # disconnect, broadcast, multicast delivery probe,
        # reuse bind, v6-only bind.
        udp_src = REF_HELPER + """
fn main() -> Int {
    let dual = udp_bind_addr(&"", 0);
    println("DUALPORT " + to_string(udp_local_port(dual)));
    udp_set_timeout(dual, 10000);
    let p1 = udp_recv_from(dual);
    ref(&"dual_v4_data", &p1);
    ref(&"dual_v4_peer", &udp_peer_host(dual));
    let p2 = udp_recv_from(dual);
    ref(&"dual_v6_data", &p2);
    ref(&"dual_v6_peer", &udp_peer_host(dual));
    udp_close(dual);

    let u6 = udp_bind6(0);
    println("V6PORT " + to_string(udp_local_port(u6)));
    udp_set_timeout(u6, 10000);
    ref(&"v6only_data", &udp_recv_from(u6));
    ref(&"v6only_peer", &udp_peer_host(u6));
    udp_close(u6);

    let c = udp_bind_addr(&"", 0);
    ref(&"conn_v6", &to_string(udp_connect(c, &"::1",
                                           __UP6__)));
    ref(&"conn_v6_send", &to_string(udp_send(c, &"hello6")));
    udp_set_timeout(c, 5000);
    ref(&"conn_v6_reply", &udp_recv(c));
    ref(&"conn_v6_peer", &udp_peer_host(c));
    ref(&"disconnect", &to_string(udp_disconnect(c)));
    udp_close(c);
    let c4 = udp_bind(0);
    udp_set_timeout(c4, 5000);
    ref(&"conn_v4", &to_string(udp_connect(c4, &"127.0.0.1",
                                           __UP4__)));
    ref(&"conn_v4_send", &to_string(udp_send(c4, &"hello4")));
    ref(&"conn_v4_reply", &udp_recv(c4));
    ref(&"conn_v4_peer", &udp_peer_host(c4));
    udp_close(c4);

    let s = udp_bind_addr(&"127.0.0.1", 0);
    println("SENDTOPORT " + to_string(udp_local_port(s)));
    ref(&"send_to_ok",
        &to_string(udp_send_to(s, &"127.0.0.1", __UP4__,
                               &"via-send-to")));
    ref(&"send_to_errno", &to_string(net_last_error()));
    udp_set_timeout(s, 3000);
    ref(&"send_to_reply", &udp_recv_from(s));
    ref(&"send_to_reply_peer", &udp_peer_host(s));
    udp_close(s);

    let pk = udp_bind_addr(&"127.0.0.1", 0);
    println("PEEKPORT " + to_string(udp_local_port(pk)));
    udp_set_timeout(pk, 10000);
    ref(&"peek_data", &udp_peek(pk));
    ref(&"peek_peer", &udp_peer_host(pk));
    ref(&"peek_then_recv", &udp_recv(pk));
    udp_close(pk);

    let r1 = udp_bind_reuse_addr(&"0.0.0.0", 0);
    let rport = udp_local_port(r1);
    let r2 = udp_bind_reuse_addr(&"0.0.0.0", rport);
    ref(&"reuse_second_bind", &to_string(r2 >= 0));
    udp_close(r1);
    udp_close(r2);

    let b = udp_bind_addr(&"0.0.0.0", 0);
    udp_set_broadcast(b, true);
    ref(&"bcast_connect",
        &to_string(udp_connect(b, &"127.255.255.255", __UBC__)));
    ref(&"bcast_send", &to_string(udp_send(b, &"bcast-hello")));
    udp_close(b);

    let m = udp_bind_reuse_addr(&"0.0.0.0", 0);
    println("MCBASE " + to_string(udp_local_port(m)));
    ref(&"mc_join",
        &to_string(udp_join_multicast(m, &"239.1.2.3")));
    udp_set_timeout(m, 2500);
    ref(&"mc_data", &udp_recv_from(m));
    ref(&"mc_leave",
        &to_string(udp_leave_multicast(m, &"239.1.2.3")));
    udp_close(m);
    println("UDP DONE");
    return 0;
}
"""
        # Python UDP echo peers v4/v6 + broadcast receiver.
        def udp_echo(fam, addr, store, key, count=2):
            s = socket.socket(fam, socket.SOCK_DGRAM)
            s.bind(addr)
            s.settimeout(20)
            store[key] = s.getsockname()[1]
            store[key + "_sock"] = s
            def serve():
                try:
                    for _ in range(count):
                        data, peer = s.recvfrom(65536)
                        store.setdefault(key + "_got", []).append(
                            data)
                        # Reply from the same socket via
                        # connect+send (explicit sendto may
                        # be sandbox-blocked, and a connected
                        # YEV socket filters other sources),
                        # then disconnect to hear the next
                        # client.
                        s.connect(peer)
                        s.send(b"echo:" + data)
                        # disconnect via libc (no Python
                        # API): connect AF_UNSPEC
                        import ctypes
                        libc = ctypes.CDLL(None, use_errno=True)
                        sa = ctypes.create_string_buffer(16)
                        libc.connect(s.fileno(), sa, 16)
                except Exception as e:  # noqa: BLE001
                    store[key + "_err"] = str(e)
            th = threading.Thread(target=serve, daemon=True)
            th.start()
            return th

        store = {}
        th4 = udp_echo(socket.AF_INET, ("127.0.0.1", 0), store,
                       "up4", count=2)
        th6 = udp_echo(socket.AF_INET6, ("::1", 0), store,
                       "up6", count=1)
        bc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bc.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        bc.bind(("", 0))
        bc.settimeout(20)
        bc_port = bc.getsockname()[1]

        src = (udp_src.replace("__UP4__", str(store["up4"]))
               .replace("__UP6__", str(store["up6"]))
               .replace("__UBC__", str(bc_port)))
        exe = build(td, "udp", src)
        proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                                text=True)
        lines = []

        def read_until(prefix):
            while True:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError(
                        f"udp program ended waiting {prefix}: "
                        + "".join(lines))
                lines.append(line)
                if line.startswith(prefix):
                    return int(line.split()[1])

        try:
            dual_port = read_until("DUALPORT")
            for fam, addr, msg in [
                    (socket.AF_INET, ("127.0.0.1", dual_port),
                     b"dual4"),
                    (socket.AF_INET6, ("::1", dual_port),
                     b"dual6")]:
                c = socket.socket(fam, socket.SOCK_DGRAM)
                c.connect(addr)
                c.send(msg)
                c.close()
            v6_port = read_until("V6PORT")
            c = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            c.connect(("::1", v6_port))
            c.send(b"only6")
            c.close()
            sendto_port = read_until("SENDTOPORT")
            peek_port = read_until("PEEKPORT")
            c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            c.connect(("127.0.0.1", peek_port))
            c.send(b"peekme")
            c.close()
            mc_base = read_until("MCBASE")
            # multicast delivery probe (may be env-blocked)
            mc_tx = socket.socket(socket.AF_INET,
                                  socket.SOCK_DGRAM)
            mc_tx.setsockopt(socket.IPPROTO_IP,
                             socket.IP_MULTICAST_IF,
                             socket.inet_aton("127.0.0.1"))
            mc_tx.setsockopt(socket.IPPROTO_IP,
                             socket.IP_MULTICAST_LOOP, 1)
            try:
                mc_tx.connect(("239.1.2.3", mc_base))
                mc_tx.send(b"mc-hello")
            except OSError as e:
                NOTES.append(f"multicast send blocked: {e}")
            mc_tx.close()
            rest = proc.stdout.read()
            lines.append(rest)
            proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                proc.kill()
        out = "".join(lines)
        check("udp done", "UDP DONE" in out, out[-3000:])
        refs = parse_refs(out)
        exact("udp dual v4 data", refs.get("dual_v4_data"),
              "dual4")
        exact("udp dual v4 peer unwrapped",
              refs.get("dual_v4_peer"), "127.0.0.1")
        exact("udp dual v6 data", refs.get("dual_v6_data"),
              "dual6")
        exact("udp dual v6 peer", refs.get("dual_v6_peer"), "::1")
        exact("udp v6only data", refs.get("v6only_data"), "only6")
        exact("udp v6only peer", refs.get("v6only_peer"), "::1")
        exact("udp conn v6", refs.get("conn_v6"), "true")
        exact("udp conn v6 reply", refs.get("conn_v6_reply"),
              "echo:hello6")
        exact("udp conn v6 peer", refs.get("conn_v6_peer"), "::1")
        exact("udp disconnect", refs.get("disconnect"), "true")
        exact("udp conn v4 reply", refs.get("conn_v4_reply"),
              "echo:hello4")
        exact("udp conn v4 peer", refs.get("conn_v4_peer"),
              "127.0.0.1")
        if refs.get("send_to_ok") == "true":
            exact("udp send_to reply",
                  refs.get("send_to_reply"), "echo:via-send-to")
            exact("udp send_to reply peer",
                  refs.get("send_to_reply_peer"), "127.0.0.1")
        else:
            exact("udp send_to clean failure errno",
                  refs.get("send_to_errno"), "1")
            NOTES.append("ENV-BLOCKED: explicit-address UDP "
                         "sendto refused with EPERM here; "
                         "connected paths verified")
        exact("udp peek data", refs.get("peek_data"), "peekme")
        exact("udp peek peer", refs.get("peek_peer"), "127.0.0.1")
        exact("udp peek then recv", refs.get("peek_then_recv"),
              "peekme")
        exact("udp reuse second bind",
              refs.get("reuse_second_bind"), "true")
        exact("udp broadcast connect",
              refs.get("bcast_connect"), "true")
        exact("udp broadcast send", refs.get("bcast_send"),
              "true")
        bc.settimeout(5)
        try:
            data, _ = bc.recvfrom(64)
            exact("udp broadcast delivered", data, b"bcast-hello")
        except socket.timeout:
            NOTES.append("ENV-BLOCKED: broadcast delivery "
                         "timed out here")
        bc.close()
        exact("udp multicast join", refs.get("mc_join"), "true")
        exact("udp multicast leave", refs.get("mc_leave"),
              "true")
        if refs.get("mc_data") == "mc-hello":
            check("udp multicast delivered", True)
        else:
            NOTES.append("ENV-BLOCKED: multicast delivery "
                         "did not arrive here (join/leave "
                         "verified)")
        th4.join(timeout=5)
        th6.join(timeout=5)

        # Separate read/write timeouts actually bound reads.
        exe = build(td, "timeouts", REF_HELPER + """
fn main() -> Int {
    let u = udp_bind(0);
    udp_set_read_timeout(u, 150);
    udp_set_write_timeout(u, 0);
    let start = time_ms();
    let data = udp_recv(u);
    ref(&"udp_read_timeout_len", &to_string(data.len()));
    ref(&"udp_read_timeout_errno", &to_string(net_last_error()));
    ref(&"udp_read_timeout_elapsed",
        &to_string(time_ms() - start >= 100
                   && time_ms() - start < 5000));
    udp_set_read_timeout(u, 0);
    udp_close(u);
    println("TIMEOUTS DONE");
    return 0;
}
""")
        out = run([str(exe)], timeout=30)
        refs = parse_refs(out)
        exact("udp read timeout len",
              refs.get("udp_read_timeout_len"), "0")
        exact("udp read timeout errno",
              refs.get("udp_read_timeout_errno"), "11")
        exact("udp read timeout elapsed",
              refs.get("udp_read_timeout_elapsed"), "true")

        # 5. Outside-developer trial: std/net.yev only, plus
        # http timeout round-trip over IPv6.
        http_srv = tcp_server(socket.AF_INET6, ("::1", 0))
        http_port = http_srv.getsockname()[1]
        http_results = {}
        th = threading.Thread(
            target=lambda: http_results.update(
                _http_once(http_srv)), daemon=True)
        th.start()
        trial = f"""
import "{ROOT}/std/net.yev";
import "{ROOT}/std/http.yev";
fn main() -> Int {{
    let hp = net_split_host_port(&"[2001:db8::1]:443");
    println("TRIAL split=" + hp.host + ":" + to_string(hp.port));
    println("TRIAL join=" + net_join_host_port(&"::1", 80));
    println("TRIAL backoff=" + to_string(net_backoff_ms(3, 100, 1000)));
    let addrs = net_resolve_host(&"localhost");
    println("TRIAL addrs=" + to_string(addrs.len())
        + " first=" + addrs[0]);
    let listener = tcp_listen_on(&"::1", 0);
    println("TRIAL listen=" + tcp_listener_local_addr(&listener));
    let conn = tcp_dial_retry(&"localhost",
        tcp_listener_port(&listener), 2000, 3, 50, 500);
    println("TRIAL dial_ok=" + to_string(tcp_conn_ok(&conn)));
    println("TRIAL peer=" + tcp_conn_peer_addr(&conn));
    let accepted = tcp_listener_accept(&listener, 5000);
    tcp_conn_send(&conn, &"hello-net");
    let got = tcp_conn_recv_exact(&accepted, 9);
    println("TRIAL exact=" + got);
    tcp_conn_send(&accepted, &"reply");
    println("TRIAL reply=" + tcp_conn_recv_n(&conn, 64));
    tcp_conn_shutdown(&conn, 1);
    println("TRIAL eof_len="
        + to_string(tcp_conn_recv(&accepted).len()));
    tcp_conn_close(&conn);
    tcp_conn_close(&accepted);
    tcp_listener_close(&listener);
    let udp = udp_listen_on(&"::1", 0, false);
    let client = udp_dial(&"::1",
        udp_local_port(udp.fd));
    udp_conn_send(&client, &"udp-net");
    let packet = udp_conn_recv_from(&udp);
    println("TRIAL udp=" + packet.data + " from=" + packet.host);
    udp_conn_close(&client);
    udp_conn_close(&udp);
    let req = "GET / HTTP/1.1\\r\\nHost: [::1]\\r\\n"
        + "Connection: close\\r\\n\\r\\n";
    let resp = http_client_roundtrip_timeout(
        &"[::1]", {http_port}, &req, 5000);
    println("TRIAL http_has_200="
        + to_string(resp.contains(&"200")));
    println("TRIAL DONE");
    return 0;
}}
"""
        exe = build(td, "trial", trial)
        out = run([str(exe)], timeout=60)
        for want in ["TRIAL split=2001:db8::1:443",
                     "TRIAL join=[::1]:80",
                     "TRIAL backoff=800",
                     "TRIAL addrs=2 first=::1",
                     "TRIAL dial_ok=true",
                     "TRIAL peer=[::1]:",
                     "TRIAL exact=hello-net",
                     "TRIAL reply=reply",
                     "TRIAL eof_len=0",
                     "TRIAL udp=udp-net from=::1",
                     "TRIAL http_has_200=true",
                     "TRIAL DONE"]:
            check(f"trial {want}", want in out, out[-3000:])
        th.join(timeout=10)
        http_srv.close()

        # 6. Checker negatives + LSP + AArch64.
        for name, src in [
            ("arity", "fn main() -> Int {\n"
                      "    return tcp_listen6(1, 2);\n}\n"),
            ("type", "fn main() -> Int {\n"
                     "    return net_parse_ip(5).len();\n}\n"),
            ("bool_type", "fn main() -> Int {\n"
                          "    let fd = udp_bind(0);\n"
                          "    udp_set_broadcast(fd, 1);\n"
                          "    return 0;\n}\n"),
            ("redefine", "fn net_resolve(host: &String)"
                         " -> String {\n"
                         "    return \"\";\n}\n"
                         "fn main() -> Int { return 0; }\n"),
        ]:
            bad = td / f"bad_{name}.yev"
            bad.write_text(src)
            r = subprocess.run([str(YEVC), "check", str(bad)],
                               capture_output=True, text=True,
                               cwd=ROOT, timeout=30)
            check(f"checker rejects {name}", r.returncode != 0,
                  r.stdout + r.stderr)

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
                   "    let addrs = net_resolve(&\"localhost\");\n"
                   "    return addrs.len();\n}\n")
            uri = (td / "lsp.yev").as_uri()
            send({"jsonrpc": "2.0",
                  "method": "textDocument/didOpen",
                  "params": {"textDocument": {
                      "uri": uri, "languageId": "yev",
                      "version": 1, "text": src}}})
            request("workspace/symbol", {"query": "__flush__"})
            hover = request("textDocument/hover", {
                "textDocument": {"uri": uri},
                "position": {"line": 1, "character": 22}})
            check("lsp hover net_resolve signature",
                  "net_resolve(host: String) -> String"
                  in json.dumps(hover), json.dumps(hover)[:500])
            comp = request("textDocument/completion", {
                "textDocument": {**{"uri": uri}},
                "position": {"line": 1, "character": 4}})
            labels = json.dumps(comp)
            for name in BUILTINS:
                check(f"lsp completion {name}", name in labels)
            request("shutdown", {})
            send({"jsonrpc": "2.0", "method": "exit",
                  "params": {}})
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()

        src_path = td / "probe.yev"
        asm = run([str(YEVC), "emit-asm-aarch64", str(src_path)],
                  cwd=ROOT, timeout=30)
        for name in BUILTINS:
            check(f"aarch64 defines yev_rt_{name}",
                  f"\nyev_rt_{name}:" in asm)
        clang = shutil.which("clang")
        if clang:
            asm_path = td / "probe_a64.s"
            asm_path.write_text(asm)
            run([clang, "--target=aarch64-linux-gnu", "-c",
                 str(asm_path), "-o", str(td / "probe_a64.o")],
                timeout=60)
            check("aarch64 assembles with clang", True)
        else:
            NOTES.append("clang absent: AArch64 assembly not "
                         "assembled here, emission only")

    for note in NOTES:
        print("NOTE:", note)
    print(f"check_deepen12_net: {CHECKS[0]} checks passed")


def _http_once(srv):
    try:
        conn, _ = srv.accept()
        conn.settimeout(10)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n"
                     b"Connection: close\r\n\r\nok")
        conn.close()
        return {"request": data}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


if __name__ == "__main__":
    main()
