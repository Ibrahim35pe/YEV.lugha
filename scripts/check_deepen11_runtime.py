#!/usr/bin/env python3
"""Deepen wave 11, track 1: runtime primitives.

UDP (bind/connect/send/send_to/recv/recv_from/peer/local
port/close), receive/send timeouts for TCP+UDP, rename,
fsync file+directory, advisory file locking -- plus the
std/kv crash-atomic rewrite + locking and std/sqlite_write
fsync/lock ordering built on them. See
docs/deepen11-runtime.md for the requirement enumeration.

Verified against: a real Python UDP loopback peer (binary
datagrams incl. embedded NUL, empty datagram, 40 KB
datagram, peer/local ports), wall-clock timeout bounds,
cross-process flock contention in both directions (Python
holds / YEV holds), a Python dict model for kv, Python
sqlite3 reading the databases YEV wrote, checker negative
tests, an LSP hover/completion probe, and AArch64 assembly
emission (+ clang assembly when available; AArch64 execution
is external to this host).

Environment note: some sandboxes refuse UDP sendto() with an
explicit destination address (EPERM) while connected-socket
send() works. The script probes for that: when present, the
udp_send_to data path is reported ENV-BLOCKED (the call must
still fail cleanly with false) and every other UDP path is
verified over connected sockets; elsewhere udp_send_to is
verified end to end against the peer.
"""
import fcntl
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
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


HEX_HELPER = """
fn hex_of(s: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < s.len() {
        let b = s.byte_at(i);
        out += digits.slice(b / 16, b / 16 + 1);
        out += digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name.slice(0, name.len()) + "="
        + value.slice(0, value.len()));
}
"""

# ---------------------------------------------------------------
# 1. Invalid arguments + local semantics (no peer needed)
# ---------------------------------------------------------------
PROBE = HEX_HELPER + """
fn main() -> Int {
    ref(&"bind_neg", &to_string(udp_bind(0 - 1)));
    ref(&"bind_big", &to_string(udp_bind(65536)));
    let a = udp_bind(0);
    ref(&"bind_ok", &to_string(a >= 0));
    let port_a = udp_local_port(a);
    ref(&"local_port_pos", &to_string(port_a > 0));
    ref(&"bind_same_port", &to_string(udp_bind(port_a)));
    ref(&"peer_host_none", &udp_peer_host(a));
    ref(&"peer_port_none", &to_string(udp_peer_port(a)));
    ref(&"send_unconnected", &to_string(udp_send(a, &"x")));
    ref(&"connect_bad1",
        &to_string(udp_connect(a, &"999.1.1.1", 53)));
    // Wave 12: hostnames resolve (DNS/hosts); only invalid
    // syntax fails here (udp_bind stays IPv4, wave-11 shape).
    ref(&"connect_bad2",
        &to_string(udp_connect(a, &"bad_host!.example", 53)));
    ref(&"connect_bad3",
        &to_string(udp_connect(a, &"1.2.3", 53)));
    ref(&"connect_bad4",
        &to_string(udp_connect(a, &"1.2.3.4.5", 53)));
    ref(&"connect_bad5", &to_string(udp_connect(a, &"", 53)));
    ref(&"connect_bad6",
        &to_string(udp_connect(a, &"::1", 53)));
    ref(&"connect_badport",
        &to_string(udp_connect(a, &"127.0.0.1", 65536)));
    ref(&"connect_negport",
        &to_string(udp_connect(a, &"127.0.0.1", 0 - 1)));
    ref(&"connect_localhost",
        &to_string(udp_connect(a, &"localhost", 9)));
    ref(&"peer_host_conn", &udp_peer_host(a));
    ref(&"peer_port_conn", &to_string(udp_peer_port(a)));
    ref(&"send_to_badhost",
        &to_string(udp_send_to(a, &"nope", 9, &"x")));
    ref(&"send_to_badport",
        &to_string(udp_send_to(a, &"127.0.0.1", 70000, &"x")));
    ref(&"send_to_badfd",
        &to_string(udp_send_to(0 - 1, &"127.0.0.1", 9, &"x")));
    let big = "x".repeat(70000);
    ref(&"send_oversize", &to_string(udp_send(a, &big)));
    ref(&"timeout_neg", &to_string(udp_set_timeout(a, 0 - 5)));
    ref(&"timeout_zero", &to_string(udp_set_timeout(a, 0)));
    ref(&"timeout_set", &to_string(udp_set_timeout(a, 100)));
    ref(&"tcp_timeout_badfd",
        &to_string(tcp_set_timeout(0 - 1, 100)));
    ref(&"tcp_timeout_neg",
        &to_string(tcp_set_timeout(a, 0 - 1)));
    ref(&"close_ok", &to_string(udp_close(a)));
    ref(&"close_twice", &to_string(udp_close(a)));
    ref(&"recv_closed_len", &to_string(udp_recv(a).len()));
    ref(&"recv_badfd_len", &to_string(udp_recv(0 - 1).len()));
    ref(&"peer_port_badfd", &to_string(udp_peer_port(0 - 1)));
    ref(&"peer_host_badfd", &udp_peer_host(0 - 1));
    ref(&"local_port_badfd",
        &to_string(udp_local_port(0 - 1)));
    ref(&"close_badfd", &to_string(udp_close(0 - 1)));

    let dir = "__DIR__";
    ref(&"rename_missing", &to_string(rename_file(
        &(dir + "/nope.txt"), &(dir + "/x.txt"))));
    ref(&"rename_empty_old",
        &to_string(rename_file(&"", &(dir + "/x.txt"))));
    ref(&"rename_empty_new", &to_string(rename_file(
        &(dir + "/nope.txt"), &"")));
    ref(&"fsync_file_missing",
        &to_string(fsync_file(&(dir + "/nope.txt"))));
    ref(&"fsync_file_dir", &to_string(fsync_file(&dir)));
    ref(&"fsync_file_empty", &to_string(fsync_file(&"")));
    ref(&"fsync_dir_ok", &to_string(fsync_dir(&dir)));
    ref(&"fsync_dir_missing",
        &to_string(fsync_dir(&(dir + "/nope"))));
    ref(&"fsync_dir_empty", &to_string(fsync_dir(&"")));
    write_file(&(dir + "/f.txt"), &"data");
    ref(&"fsync_file_ok",
        &to_string(fsync_file(&(dir + "/f.txt"))));
    ref(&"fsync_dir_on_file",
        &to_string(fsync_dir(&(dir + "/f.txt"))));
    ref(&"rename_ok", &to_string(rename_file(
        &(dir + "/f.txt"), &(dir + "/g.txt"))));
    ref(&"rename_gone", &to_string(file_exists(&(dir + "/f.txt"))));
    match read_file(&(dir + "/g.txt")) {
        Ok(c) => ref(&"renamed_content", &c),
        Err(e) => ref(&"renamed_content", &"ERR")
    };
    write_file(&(dir + "/h.txt"), &"new");
    ref(&"rename_replace", &to_string(rename_file(
        &(dir + "/h.txt"), &(dir + "/g.txt"))));
    match read_file(&(dir + "/g.txt")) {
        Ok(c) => ref(&"replaced_content", &c),
        Err(e) => ref(&"replaced_content", &"ERR")
    };
    ref(&"lock_empty", &to_string(file_try_lock(&"")));
    ref(&"lock_dir", &to_string(file_try_lock(&dir)));
    ref(&"lock_missing_dir", &to_string(file_try_lock(
        &(dir + "/nope/lock"))));
    ref(&"unlock_neg", &to_string(file_unlock(0 - 1)));
    ref(&"unlock_bogus", &to_string(file_unlock(9999)));
    let h = file_try_lock(&(dir + "/probe.lock"));
    ref(&"lock_ok", &to_string(h >= 0));
    ref(&"lock_created",
        &to_string(file_exists(&(dir + "/probe.lock"))));
    ref(&"lock_contended_same_process",
        &to_string(file_try_lock(&(dir + "/probe.lock"))));
    ref(&"unlock_ok", &to_string(file_unlock(h)));
    ref(&"unlock_twice", &to_string(file_unlock(h)));
    let h2 = file_try_lock(&(dir + "/probe.lock"));
    ref(&"relock_ok", &to_string(h2 >= 0));
    ref(&"unlock2_ok", &to_string(file_unlock(h2)));
    println("PROBE DONE");
    return 0;
}
"""

PROBE_WANT = {
    "bind_neg": "-1", "bind_big": "-1", "bind_ok": "true",
    "local_port_pos": "true", "bind_same_port": "-1",
    "peer_host_none": "", "peer_port_none": "-1",
    "send_unconnected": "false",
    "connect_bad1": "false", "connect_bad2": "false",
    "connect_bad3": "false", "connect_bad4": "false",
    "connect_bad5": "false", "connect_bad6": "false",
    "connect_badport": "false", "connect_negport": "false",
    "connect_localhost": "true", "peer_host_conn": "127.0.0.1",
    "peer_port_conn": "9",
    "send_to_badhost": "false", "send_to_badport": "false",
    "send_to_badfd": "false", "send_oversize": "false",
    "timeout_neg": "false", "timeout_zero": "true",
    "timeout_set": "true", "tcp_timeout_badfd": "false",
    "tcp_timeout_neg": "false",
    "close_ok": "true", "close_twice": "false",
    "recv_closed_len": "0", "recv_badfd_len": "0",
    "peer_port_badfd": "-1", "peer_host_badfd": "",
    "local_port_badfd": "-1", "close_badfd": "false",
    "rename_missing": "false", "rename_empty_old": "false",
    "rename_empty_new": "false", "fsync_file_missing": "false",
    "fsync_file_dir": "false", "fsync_file_empty": "false",
    "fsync_dir_ok": "true", "fsync_dir_missing": "false",
    "fsync_dir_empty": "false", "fsync_file_ok": "true",
    "fsync_dir_on_file": "false", "rename_ok": "true",
    "rename_gone": "false", "renamed_content": "data",
    "rename_replace": "true", "replaced_content": "new",
    "lock_empty": "-1", "lock_dir": "-1",
    "lock_missing_dir": "-1", "unlock_neg": "false",
    "unlock_bogus": "false", "lock_ok": "true",
    "lock_created": "true", "lock_contended_same_process": "-1",
    "unlock_ok": "true", "unlock_twice": "false",
    "relock_ok": "true", "unlock2_ok": "true",
}

# ---------------------------------------------------------------
# 2. UDP loopback peer (connected path) + send_to path
# ---------------------------------------------------------------
CLIENT = HEX_HELPER + """
fn main() -> Int {
    let fd = udp_bind(0);
    ref(&"local_port", &to_string(udp_local_port(fd)));
    ref(&"connect", &to_string(
        udp_connect(fd, &"127.0.0.1", __PEER_PORT__)));
    ref(&"timeout", &to_string(udp_set_timeout(fd, 5000)));
    var payload = byte_string(0) + byte_string(1)
        + byte_string(2) + byte_string(255) + byte_string(10)
        + byte_string(0) + "yev";
    ref(&"send_binary", &to_string(udp_send(fd, &payload)));
    let reply = udp_recv_from(fd);
    ref(&"reply_hex", &hex_of(&reply));
    ref(&"peer_host", &udp_peer_host(fd));
    ref(&"peer_port", &to_string(udp_peer_port(fd)));
    ref(&"send_empty", &to_string(udp_send(fd, &"")));
    let reply2 = udp_recv(fd);
    ref(&"reply2", &reply2);
    let big = "abcd".repeat(10000);
    ref(&"send_big", &to_string(udp_send(fd, &big)));
    let reply3 = udp_recv_from(fd);
    ref(&"reply3_len", &to_string(reply3.len()));
    var sum = 0;
    var i = 0;
    while i < reply3.len() {
        sum = sum + reply3.byte_at(i);
        i = i + 1;
    }
    ref(&"reply3_sum", &to_string(sum));
    ref(&"close", &to_string(udp_close(fd)));
    println("CLIENT DONE");
    return 0;
}
"""

SEND_TO = HEX_HELPER + """
fn main() -> Int {
    let fd = udp_bind(0);
    ref(&"local_port", &to_string(udp_local_port(fd)));
    ref(&"timeout", &to_string(udp_set_timeout(fd, 2000)));
    ref(&"send_to", &to_string(udp_send_to(
        fd, &"127.0.0.1", __PEER_PORT__, &"via-send-to")));
    let reply = udp_recv_from(fd);
    ref(&"reply", &reply);
    ref(&"peer_host", &udp_peer_host(fd));
    ref(&"peer_port", &to_string(udp_peer_port(fd)));
    ref(&"close", &to_string(udp_close(fd)));
    println("SENDTO DONE");
    return 0;
}
"""


def sendto_blocked():
    """True when this sandbox refuses explicit-address UDP
    sendto (EPERM) -- connected send still works there."""
    a = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        b.bind(("127.0.0.1", 0))
        a.sendto(b"probe", b.getsockname())
        return False
    except PermissionError:
        return True
    finally:
        a.close()
        b.close()


def udp_peer_trial(td):
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(10)
    peer_port = peer.getsockname()[1]
    exe = build(td, "udp_client",
                CLIENT.replace("__PEER_PORT__", str(peer_port)))
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            text=True)
    try:
        data, addr = peer.recvfrom(65536)
        exact("peer got binary payload", data,
              b"\x00\x01\x02\xff\n\x00yev")
        exact("peer sees loopback sender", addr[0], "127.0.0.1")
        yev_port = addr[1]
        # Reply over a connected socket (works even where
        # explicit-address sendto is refused).
        peer.connect(addr)
        peer.send(b"\x00\xffhello\x00")
        data2, _ = peer.recvfrom(65536)
        exact("peer got empty datagram", data2, b"")
        peer.send(b"second")
        data3, _ = peer.recvfrom(65536)
        exact("peer got 40k datagram", data3, b"abcd" * 10000)
        reply3 = bytes((i * 7) % 256 for i in range(40000))
        peer.send(reply3)
        out, _ = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
        peer.close()
    check("client done", "CLIENT DONE" in out, out[-2000:])
    refs = parse_refs(out)
    exact("client local_port matches sender",
          refs["local_port"], str(yev_port))
    exact("client connect", refs["connect"], "true")
    exact("client timeout set", refs["timeout"], "true")
    exact("client send_binary", refs["send_binary"], "true")
    exact("client reply binary hex", refs["reply_hex"],
          b"\x00\xffhello\x00".hex())
    exact("client peer_host", refs["peer_host"], "127.0.0.1")
    exact("client peer_port", refs["peer_port"], str(peer_port))
    exact("client send_empty", refs["send_empty"], "true")
    exact("client reply2", refs["reply2"], "second")
    exact("client send_big", refs["send_big"], "true")
    exact("client reply3_len", refs["reply3_len"], "40000")
    exact("client reply3_sum", refs["reply3_sum"],
          str(sum(reply3)))
    exact("client close", refs["close"], "true")

    # udp_send_to data path (environment permitting).
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(10)
    peer_port = peer.getsockname()[1]
    exe = build(td, "udp_sendto",
                SEND_TO.replace("__PEER_PORT__", str(peer_port)))
    blocked = sendto_blocked()
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            text=True)
    try:
        if not blocked:
            data, addr = peer.recvfrom(65536)
            exact("send_to payload", data, b"via-send-to")
            peer.sendto(b"ack", addr)
            yev_port = addr[1]
        out, _ = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
        peer.close()
    check("sendto done", "SENDTO DONE" in out, out[-2000:])
    refs = parse_refs(out)
    if blocked:
        NOTES.append("udp_send_to data path ENV-BLOCKED here "
                     "(explicit-address sendto EPERM); call "
                     "failed cleanly, connected path verified")
        exact("send_to refused cleanly", refs["send_to"], "false")
        exact("send_to no reply", refs["reply"], "")
        exact("send_to peer none", refs["peer_port"], "-1")
    else:
        exact("send_to ok", refs["send_to"], "true")
        exact("send_to reply", refs["reply"], "ack")
        exact("send_to peer_host", refs["peer_host"], "127.0.0.1")
        exact("send_to peer_port", refs["peer_port"],
              str(peer_port))
        exact("send_to local_port", refs["local_port"],
              str(yev_port))
    exact("send_to close", refs["close"], "true")


# ---------------------------------------------------------------
# 3. Timeout timing bounds (UDP + TCP, clear restores blocking)
# ---------------------------------------------------------------
TIMEOUTS = HEX_HELPER + """
fn main() -> Int {
    let a = udp_bind(0);
    let b = udp_bind(0);
    udp_connect(a, &"127.0.0.1", udp_local_port(b));
    ref(&"udp_timeout_set",
        &to_string(udp_set_timeout(b, 150)));
    var t0 = time_ms();
    let none = udp_recv(b);
    ref(&"udp_timeout_len", &to_string(none.len()));
    ref(&"udp_timeout_ms", &to_string(time_ms() - t0));
    ref(&"udp_timeout_clear",
        &to_string(udp_set_timeout(b, 0)));
    udp_send(a, &"after-clear");
    ref(&"udp_after_clear", &udp_recv(b));
    udp_close(a);
    udp_close(b);

    let listener = tcp_listen(0);
    ref(&"listener_ok", &to_string(listener >= 0));
    let lport = udp_local_port(listener);
    ref(&"listener_port", &to_string(lport > 0));
    let client = tcp_connect(&"127.0.0.1", lport);
    ref(&"tcp_connect_ok", &to_string(client >= 0));
    let server = tcp_accept(listener);
    ref(&"tcp_accept_ok", &to_string(server >= 0));
    ref(&"tcp_timeout_set",
        &to_string(tcp_set_timeout(server, 150)));
    t0 = time_ms();
    let none2 = tcp_recv(server);
    ref(&"tcp_timeout_len", &to_string(none2.len()));
    ref(&"tcp_timeout_ms", &to_string(time_ms() - t0));
    ref(&"tcp_send", &to_string(tcp_send(client, &"ping")));
    ref(&"tcp_after_timeout", &tcp_recv(server));
    ref(&"tcp_timeout_clear",
        &to_string(tcp_set_timeout(server, 0)));
    tcp_close(client);
    tcp_close(server);
    tcp_close(listener);
    println("TIMEOUTS DONE");
    return 0;
}
"""


def timeout_trial(td):
    exe = build(td, "timeouts", TIMEOUTS)
    out = run([str(exe)], timeout=20)
    check("timeouts done", "TIMEOUTS DONE" in out, out[-2000:])
    refs = parse_refs(out)
    for key in ("udp_timeout_set", "udp_timeout_clear",
                "listener_ok", "listener_port", "tcp_connect_ok",
                "tcp_accept_ok", "tcp_timeout_set", "tcp_send",
                "tcp_timeout_clear"):
        exact(key, refs[key], "true")
    exact("udp_timeout_len", refs["udp_timeout_len"], "0")
    exact("udp_after_clear", refs["udp_after_clear"],
          "after-clear")
    exact("tcp_timeout_len", refs["tcp_timeout_len"], "0")
    exact("tcp_after_timeout", refs["tcp_after_timeout"], "ping")
    for key in ("udp_timeout_ms", "tcp_timeout_ms"):
        elapsed = int(refs[key])
        check(f"{key} bounds", 100 <= elapsed <= 3000,
              f"{elapsed} ms for a 150 ms timeout")


# ---------------------------------------------------------------
# 4. Cross-process locking + kv + sqlite durability surface
# ---------------------------------------------------------------
HOLDER = """
fn main() -> Int {
    let h = file_try_lock(&"__LOCK__");
    println("HOLDER " + to_string(h >= 0));
    sleep_ms(2500);
    println("RELEASED " + to_string(file_unlock(h)));
    return 0;
}
"""

TRY_LOCK = HEX_HELPER + """
fn main() -> Int {
    let h = file_try_lock(&"__LOCK__");
    ref(&"try_lock", &to_string(h));
    if h >= 0 {
        ref(&"unlock", &to_string(file_unlock(h)));
    }
    return 0;
}
"""

KV_TRIAL = HEX_HELPER + """
import "__ROOT__/std/kv.yev";
fn main() -> Int {
    let path = "__DIR__/prefs.db";
    ref(&"put1", &to_string(kv_put(&path, &"name", &"lina")));
    ref(&"put2", &to_string(kv_put(&path, &"name", &"omar")));
    ref(&"put3", &to_string(kv_put_int(&path, &"launches", 1)));
    ref(&"inc", &to_string(kv_increment(&path, &"launches", 1)));
    ref(&"get_name", &kv_get(&path, &"name"));
    ref(&"get_launches", &kv_get(&path, &"launches"));
    ref(&"put_if_absent_existing", &to_string(
        kv_put_if_absent(&path, &"name", &"x")));
    ref(&"put_if_absent_new", &to_string(
        kv_put_if_absent(&path, &"city", &"cairo")));
    var batch: List<KvPair> = [
        KvPair { key: "a", value: "1" },
        KvPair { key: "b", value: "2" }
    ];
    ref(&"put_many", &to_string(kv_put_many(&path, &batch)));
    ref(&"count", &to_string(kv_count(&path)));
    ref(&"delete", &to_string(kv_delete(&path, &"a")));
    ref(&"delete_missing",
        &to_string(kv_delete(&path, &"zzz")));
    match kv_pop(&path, &"b") {
        Some(v) => ref(&"pop", &v),
        None => ref(&"pop", &"NONE")
    };
    ref(&"compact", &to_string(kv_compact(&path)));
    ref(&"get_name2", &kv_get(&path, &"name"));
    ref(&"count2", &to_string(kv_count(&path)));
    println("KV DONE");
    return 0;
}
"""

KV_PUT = HEX_HELPER + """
import "__ROOT__/std/kv.yev";
fn main() -> Int {
    let path = "__DIR__/prefs.db";
    ref(&"kv_put", &to_string(
        kv_put(&path, &"contended", &"yes")));
    return 0;
}
"""

SQLITE_TRIAL = HEX_HELPER + """
import "__ROOT__/std/sqlite_write.yev";
fn main() -> Int {
    let path = "__DIR__/app.db";
    var db = sqlitew_create(&path, 4096);
    ref(&"create_ok", &to_string(db.ok));
    var id = sqlitew_column(&"id", &"INTEGER");
    id.primary_key = true;
    let name = sqlitew_column(&"name", &"TEXT");
    ref(&"create_table", &to_string(sqlitew_create_table(
        &mut db, &"users", [id, name], [])));
    var r = sqlitew_insert(&mut db, &"users",
        [sqlitew_int(1), sqlitew_text(&"alice")]);
    ref(&"insert1", &to_string(r.ok));
    ref(&"wal_mode", &to_string(
        sqlitew_set_journal_mode(&mut db, &"wal")));
    r = sqlitew_insert(&mut db, &"users",
        [sqlitew_int(2), sqlitew_text(&"bob")]);
    ref(&"insert2", &to_string(r.ok));
    ref(&"checkpoint", &to_string(sqlitew_wal_checkpoint(&mut db)));
    ref(&"close", &to_string(sqlitew_close(&mut db)));
    println("SQLITE DONE");
    return 0;
}
"""

SQLITE_CONTENDED = HEX_HELPER + """
import "__ROOT__/std/sqlite_write.yev";
fn main() -> Int {
    let path = "__DIR__/app.db";
    var db = sqlitew_open(&path);
    ref(&"open_ok", &to_string(db.ok));
    ref(&"open_error", &db.error);
    if db.ok {
        let r = sqlitew_insert(&mut db, &"users",
            [sqlitew_int(3), sqlitew_text(&"carol")]);
        ref(&"insert_ok", &to_string(r.ok));
        ref(&"insert_error", &r.error);
        sqlitew_close(&mut db);
    }
    return 0;
}
"""


def lock_and_store_trials(td):
    lock_path = td / "shared.lock"
    # Python holds -> YEV refused; released -> YEV acquires.
    exe = build(td, "try_lock",
                TRY_LOCK.replace("__LOCK__", str(lock_path)))
    with open(lock_path, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refs = parse_refs(run([str(exe)], timeout=15))
        exact("yev lock refused while python holds",
              refs["try_lock"], "-1")
        fcntl.flock(fh, fcntl.LOCK_UN)
    refs = parse_refs(run([str(exe)], timeout=15))
    check("yev lock acquired after release",
          int(refs["try_lock"]) >= 0, str(refs))
    exact("yev unlock", refs["unlock"], "true")

    # YEV holds -> Python refused; kv writer fails fast too.
    holder = build(td, "holder",
                   HOLDER.replace("__LOCK__", str(lock_path)))
    proc = subprocess.Popen([str(holder)], stdout=subprocess.PIPE,
                            text=True)
    try:
        line = proc.stdout.readline().strip()
        exact("holder acquired", line, "HOLDER true")
        with open(lock_path, "w") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
            except BlockingIOError:
                got = False
        exact("python refused while yev holds", got, False)
        out, _ = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    check("holder released", "RELEASED true" in out, out)

    # kv: full trial, then contention via the store lock file.
    kv_exe = build(td, "kv_trial", KV_TRIAL
                   .replace("__ROOT__", str(ROOT))
                   .replace("__DIR__", str(td)))
    out = run([str(kv_exe)], timeout=30)
    check("kv done", "KV DONE" in out, out[-2000:])
    refs = parse_refs(out)
    for key in ("put1", "put2", "put3", "inc",
                "put_if_absent_new", "put_many", "delete",
                "delete_missing"):
        want = "false" if key in ("delete_missing",) else "true"
        exact(f"kv {key}", refs[key], want)
    exact("kv put_if_absent_existing",
          refs["put_if_absent_existing"], "false")
    exact("kv get_name", refs["get_name"], "omar")
    exact("kv get_launches", refs["get_launches"], "2")
    exact("kv count", refs["count"], "5")
    exact("kv pop", refs["pop"], "2")
    exact("kv compact count", refs["compact"], "3")
    exact("kv get_name2", refs["get_name2"], "omar")
    exact("kv count2", refs["count2"], "3")
    check("kv no tmp left", not (td / "prefs.db.tmp").exists())
    check("kv lock sidecar exists",
          (td / "prefs.db.lock").exists())
    model = {}
    for line in (td / "prefs.db").read_text().splitlines():
        k, _, v = line.partition("=")
        model[k] = v
    exact("kv file model", model,
          {"name": "omar", "launches": "2", "city": "cairo"})

    kv_put_exe = build(td, "kv_put", KV_PUT
                       .replace("__ROOT__", str(ROOT))
                       .replace("__DIR__", str(td)))
    with open(td / "prefs.db.lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refs = parse_refs(run([str(kv_put_exe)], timeout=15))
        exact("kv_put fails fast under contention",
              refs["kv_put"], "false")
        fcntl.flock(fh, fcntl.LOCK_UN)
    refs = parse_refs(run([str(kv_put_exe)], timeout=15))
    exact("kv_put after release", refs["kv_put"], "true")

    # sqlite: journal + WAL commits, Python reads the result;
    # writer lock contention fails the commit by name.
    sq_exe = build(td, "sqlite_trial", SQLITE_TRIAL
                   .replace("__ROOT__", str(ROOT))
                   .replace("__DIR__", str(td)))
    out = run([str(sq_exe)], timeout=30)
    check("sqlite done", "SQLITE DONE" in out, out[-2000:])
    refs = parse_refs(out)
    for key in ("create_ok", "create_table", "insert1",
                "wal_mode", "insert2", "close"):
        exact(f"sqlite {key}", refs[key], "true")
    check("sqlite checkpoint frames",
          int(refs["checkpoint"]) >= 0, str(refs))
    con = sqlite3.connect(str(td / "app.db"))
    rows = con.execute(
        "SELECT id, name FROM users ORDER BY id").fetchall()
    exact("sqlite rows via python", rows,
          [(1, "alice"), (2, "bob")])
    exact("sqlite integrity",
          con.execute("PRAGMA integrity_check").fetchone()[0],
          "ok")
    con.close()
    check("sqlite lock sidecar exists",
          (td / "app.db-yevlock").exists())

    sq_cont = build(td, "sqlite_contended", SQLITE_CONTENDED
                    .replace("__ROOT__", str(ROOT))
                    .replace("__DIR__", str(td)))
    with open(td / "app.db-yevlock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refs = parse_refs(run([str(sq_cont)], timeout=15))
        fcntl.flock(fh, fcntl.LOCK_UN)
    # Open itself recovers under the lock, so a held lock
    # refuses the open; either way no silent write happens.
    check("sqlite contended open/insert refused",
          refs.get("open_ok") == "false"
          or refs.get("insert_ok") == "false", str(refs))
    con = sqlite3.connect(str(td / "app.db"))
    rows = con.execute(
        "SELECT id, name FROM users ORDER BY id").fetchall()
    exact("sqlite rows unchanged under contention", rows,
          [(1, "alice"), (2, "bob")])
    con.close()
    refs = parse_refs(run([str(sq_cont)], timeout=15))
    exact("sqlite insert after release", refs["insert_ok"],
          "true")
    con = sqlite3.connect(str(td / "app.db"))
    rows = con.execute(
        "SELECT id, name FROM users ORDER BY id").fetchall()
    exact("sqlite rows after release", rows,
          [(1, "alice"), (2, "bob"), (3, "carol")])
    con.close()


# ---------------------------------------------------------------
# 5. Checker negatives + LSP + AArch64 emission + libc runtime
# ---------------------------------------------------------------
NEGATIVES = [
    ("arity udp_send",
     "fn main() -> Int { let fd = udp_bind(0);"
     " udp_send(fd); return 0; }"),
    ("type udp_bind",
     'fn main() -> Int { return udp_bind("x"); }'),
    ("arity rename_file",
     'fn main() -> Int { rename_file(&"a"); return 0; }'),
    ("type file_try_lock",
     "fn main() -> Int { return file_try_lock(1); }"),
    ("arity udp_send_to",
     'fn main() -> Int { udp_send_to(1, &"127.0.0.1", 9);'
     " return 0; }"),
    ("redefine builtin",
     "fn udp_bind(port: Int) -> Int { return port; }"
     " fn main() -> Int { return 0; }"),
    ("type fsync_dir",
     "fn main() -> Int { fsync_dir(3); return 0; }"),
]

BUILTINS = [
    "udp_bind", "udp_connect", "udp_send", "udp_send_to",
    "udp_recv", "udp_recv_from", "udp_peer_host",
    "udp_peer_port", "udp_close", "udp_local_port",
    "tcp_set_timeout", "udp_set_timeout", "rename_file",
    "fsync_file", "fsync_dir", "file_try_lock", "file_unlock",
]


def checker_and_lsp_trials(td):
    for name, src in NEGATIVES:
        path = td / "neg.yev"
        path.write_text(src)
        r = subprocess.run([str(YEVC), "check", str(path)],
                           capture_output=True, text=True,
                           cwd=ROOT, timeout=30)
        check(f"checker rejects {name}", r.returncode != 0,
              r.stdout + r.stderr)

    # LSP hover + completion know the new builtins.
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
               "    let fd = udp_bind(0);\n"
               "    rename_file(&\"a\", &\"b\");\n"
               "    return fd;\n}\n")
        uri = (td / "lsp.yev").as_uri()
        send({"jsonrpc": "2.0",
              "method": "textDocument/didOpen",
              "params": {"textDocument": {
                  "uri": uri, "languageId": "yev",
                  "version": 1, "text": src}}})
        request("workspace/symbol", {"query": "__flush__"})
        hover = request("textDocument/hover", {
            "textDocument": {"uri": uri},
            "position": {"line": 1, "character": 16}})
        check("lsp hover udp_bind signature",
              "udp_bind(port: Int) -> Int" in json.dumps(hover),
              json.dumps(hover)[:500])
        hover2 = request("textDocument/hover", {
            "textDocument": {"uri": uri},
            "position": {"line": 2, "character": 6}})
        check("lsp hover rename_file signature",
              "rename_file(old_path: String, new_path: String)"
              in json.dumps(hover2), json.dumps(hover2)[:500])
        comp = request("textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": 1, "character": 4}})
        labels = json.dumps(comp)
        for name in BUILTINS:
            check(f"lsp completion {name}", name in labels)
        request("shutdown", {})
        send({"jsonrpc": "2.0", "method": "exit", "params": {}})
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()

    # AArch64: emission defines every runtime symbol; assemble
    # with clang when available (execution is external).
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

    # x86-64 libc runtime (--linker=cc) runs the same probe.
    exe = build(td, "probe_cc",
                PROBE.replace("__DIR__", str(td)),
                linker_cc=True)
    out = run([str(exe)], timeout=20)
    check("libc probe done", "PROBE DONE" in out, out[-2000:])
    refs = parse_refs(out)
    for key, want in PROBE_WANT.items():
        exact(f"libc probe {key}", refs.get(key), want)



# ---------------------------------------------------------------
# 6. Outside-developer trial: a small session client that
# talks UDP to a server, remembers the result in kv
# preferences, and exports a report atomically.
# ---------------------------------------------------------------
TRIAL = """
import "__ROOT__/std/kv.yev";
fn main() -> Int {
    let prefs = "__DIR__/trial_prefs.db";
    let sock = udp_bind(0);
    if sock < 0 { println("TRIAL bind failed"); return 1; }
    udp_set_timeout(sock, 3000);
    if !udp_connect(sock, &"localhost", __PEER_PORT__) {
        println("TRIAL connect failed");
        return 1;
    }
    udp_send(sock, &"ping");
    let reply = udp_recv_from(sock);
    println("TRIAL reply=" + reply + " from "
        + udp_peer_host(sock) + ":"
        + to_string(udp_peer_port(sock)));
    udp_close(sock);
    kv_put(&prefs, &"last_reply", &reply);
    kv_increment(&prefs, &"sessions", 1);
    let tmp = "__DIR__/report.txt.tmp";
    let report = "__DIR__/report.txt";
    write_file(&tmp, &("reply=" + reply + "\\n"));
    fsync_file(&tmp);
    rename_file(&tmp, &report);
    fsync_dir(&"__DIR__");
    println("TRIAL sessions=" + kv_get(&prefs, &"sessions"));
    return 0;
}
"""


def developer_trial(td):
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(10)
    port = peer.getsockname()[1]
    exe = build(td, "trial", TRIAL
                .replace("__ROOT__", str(ROOT))
                .replace("__DIR__", str(td))
                .replace("__PEER_PORT__", str(port)))
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE,
                            text=True)
    try:
        data, addr = peer.recvfrom(65536)
        exact("trial ping", data, b"ping")
        peer.connect(addr)
        peer.send(b"pong")
        out, _ = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
        peer.close()
    check("trial reply line",
          f"TRIAL reply=pong from 127.0.0.1:{port}" in out, out)
    check("trial sessions line", "TRIAL sessions=1" in out, out)
    exact("trial report file",
          (td / "report.txt").read_text(), "reply=pong" + chr(10))
    check("trial report tmp gone",
          not (td / "report.txt.tmp").exists())


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env, timeout=600)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        # 1. probe on the syscall runtime (own assembler)
        exe = build(td, "probe", PROBE.replace("__DIR__", str(td)))
        (td / "probe.yev").write_text(
            PROBE.replace("__DIR__", str(td)))
        out = run([str(exe)], timeout=20)
        check("probe done", "PROBE DONE" in out, out[-2000:])
        refs = parse_refs(out)
        for key, want in PROBE_WANT.items():
            exact(f"probe {key}", refs.get(key), want)
        # 2-5. peers, timing, locks/stores, checker/LSP/a64
        udp_peer_trial(td)
        timeout_trial(td)
        lock_and_store_trials(td)
        checker_and_lsp_trials(td)
        developer_trial(td)
    for note in NOTES:
        print("NOTE:", note)
    print(f"check_deepen11_runtime PASSED ({CHECKS[0]} checks)")


if __name__ == "__main__":
    main()
