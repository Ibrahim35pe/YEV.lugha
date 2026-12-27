#!/usr/bin/env python3
"""Closure27 track C checks (Stage 11 tails).

Runtime NSS dispatch, RFC 6724 getaddrinfo sorting,
unbound-socket V6ONLY, batched receive with senders,
Happy Eyeballs error aggregation, and self-host builtin
parity (net builtins + the RTTI family). Loopback only;
no external network. Sequential; scratch under
target/check-tmp/closure27-c.

Run: python3 scripts/check_closure27_c.py
Env: YEVC=/path/to/yevc  SKIP_SELFHOST=1
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_env_yevc = os.environ.get("YEVC")
if _env_yevc:
    YEVC = Path(_env_yevc)
elif (ROOT / "target/release/yevc").exists():
    YEVC = ROOT / "target/release/yevc"
else:
    YEVC = ROOT / "target/debug/yevc"
SCRATCH = ROOT / "target/check-tmp/closure27-c"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def run(cmd, timeout=120):
    r = subprocess.run([str(c) for c in cmd],
                       capture_output=True, text=True,
                       cwd=ROOT, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def write(name, src):
    path = SCRATCH / name
    path.write_text(src)
    return path


def run_yev(name, src, timeout=60):
    path = write(name, src)
    rc, out, err = run([YEVC, "run", path], timeout=timeout)
    check(f"{name} runs", rc == 0, (out + err)[-800:])
    return out


NET_IMPORT = 'import "%s";\n' % os.path.relpath(
    ROOT / "std/net.yev", SCRATCH)

BUILTINS_YEV = r'''
fn main() -> Int {
    println("nss " + net_nss_hosts());
    println("localhost " + net_resolve(&"localhost"));
    println("sorted " + net_sort_addresses(
        &"fd00::1 8.8.8.8 ::1 127.0.0.1 2001:4860:4860::8888 fe80::1 ::"));
    println("bad-sort [" + net_sort_addresses(&"8.8.8.8 nope")
        + "] err " + to_string(net_last_error()));
    println("bad-family " + to_string(sock_open(5, 1))
        + " err " + to_string(net_last_error()));
    println("bad-kind " + to_string(sock_open(6, 9)));
    println("bad-batch ["
        + udp_recv_batch_from(0 - 1, 4, 64) + "]");
    let fd = sock_open(6, 1);
    println("v6only-set " + to_string(sock_set_v6only(fd, true))
        + " get " + to_string(sock_get_v6only(fd)));
    println("bind " + to_string(sock_bind(fd, &"::1", 0))
        + " listen " + to_string(sock_listen(fd, 4))
        + " port>0 " + to_string(tcp_local_port(fd) > 0));
    println("close " + to_string(tcp_close(fd)));
    return 0;
}
'''

STD_YEV = NET_IMPORT + r'''
fn join_list(items: &List<String>) -> String {
    var out = "";
    var i = 0;
    while i < items.len() {
        if i > 0 { out = out + " "; }
        out = out + items[i];
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    println("modules " + join_list(&net_nss_modules()));
    println("policy " + join_list(&net_sort_addresses_policy(
        &["fd00::1", "8.8.8.8", "::1", "127.0.0.1",
          "2001:4860:4860::8888"], &"")));
    println("policy-override " + join_list(
        &net_sort_addresses_policy(
            &["8.8.8.8", "::1", "2001:4860:4860::8888"],
            &"precedence ::ffff:0:0/96 100\n")));
    let rules = net_parse_gai_conf(
        &"# comment\nlabel 2001:db8::/32 7\nprecedence ::ffff:0:0/96 100\nscopev4 169.254.0.0/16 2\nreload yes\n");
    println("rules " + to_string(rules.len())
        + " " + rules[0].kind + "=" + to_string(rules[0].value)
        + " " + rules[1].kind + "=" + to_string(rules[1].value)
        + " " + rules[2].kind + "=" + to_string(rules[2].value));
    let cls = net_address_class(&"2001:0000::1");
    println("teredo prec " + to_string(cls.precedence)
        + " label " + to_string(cls.label));
    let cls2 = net_address_class(&"2002::1");
    println("6to4 prec " + to_string(cls2.precedence)
        + " label " + to_string(cls2.label));
    let decoded = net_decode_batch_from(
        &"9:127.0.0.1 1111 5:a;b:c;3:::1 2222 4:x y;;");
    println("decoded " + to_string(decoded.len())
        + " " + decoded[0].host + ":"
        + to_string(decoded[0].port) + " [" + decoded[0].data
        + "] " + decoded[1].host + ":"
        + to_string(decoded[1].port) + " [" + decoded[1].data
        + "]");
    let bad_decoded = net_decode_batch_from(&"9:127.0.0.1");
    println("decoded-bad " + to_string(bad_decoded.len()));
    return 0;
}
'''

LIVE_YEV = NET_IMPORT + r'''
fn main() -> Int {
    // IPv6-only listener refuses IPv4, accepts IPv6.
    let listener = tcp_listen_v6only(0, true, false);
    let lport = tcp_local_port(listener.fd);
    println("v6only " + to_string(sock_get_v6only(listener.fd)));
    let c6 = tcp_connect(&"::1", lport);
    let a6 = tcp_accept_timeout(listener.fd, 2000);
    println("v6 peer " + tcp_peer_host(a6));
    let c4 = tcp_connect_timeout(&"127.0.0.1", lport, 1000);
    println("v4 refused " + to_string(c4)
        + " err " + to_string(net_last_error()));
    println("v4 attempts [" + net_connect_errors() + "]");
    tcp_close(c6); tcp_close(a6); tcp_close(listener.fd);

    // Dual-stack listener accepts IPv4 (mapped peer).
    let dual = tcp_listen_v6only(0, false, false);
    let dport = tcp_local_port(dual.fd);
    println("dual v6only " + to_string(sock_get_v6only(dual.fd)));
    let dc = tcp_connect(&"127.0.0.1", dport);
    let da = tcp_accept_timeout(dual.fd, 2000);
    println("dual peer " + tcp_peer_host(da));
    tcp_close(dc); tcp_close(da); tcp_close(dual.fd);

    // Failed bind leaves the socket usable.
    let s = sock_open(4, 1);
    println("bind-nonlocal "
        + to_string(sock_bind(s, &"192.0.2.1", 0)));
    println("bind-after-fail "
        + to_string(sock_bind(s, &"127.0.0.1", 0))
        + " listen " + to_string(sock_listen(s, 4)));
    tcp_close(s);

    // Batched receive with both senders (connected UDP:
    // explicit sendto is EPERM in some sandboxes).
    let server = udp_bind_v6only(0, false, false);
    udp_set_read_timeout(server.fd, 3000);
    let uport = udp_local_port(server.fd);
    let u1 = sock_open(4, 2);
    let u2 = sock_open(4, 2);
    sock_connect(u1, &"127.0.0.1", uport);
    sock_connect(u2, &"127.0.0.1", uport);
    udp_send(u1, &"one;two: x");
    udp_send(u2, &"second");
    let packets = udp_conn_recv_batch_from(&server, 4, 64);
    println("packets " + to_string(packets.len()));
    var i = 0;
    while i < packets.len() {
        println("packet " + packets[i].host + " "
            + to_string(packets[i].port)
            + " [" + packets[i].data + "]");
        i = i + 1;
    }
    println("sender ports " + to_string(udp_local_port(u1))
        + " " + to_string(udp_local_port(u2)));

    // Happy Eyeballs: both families refused, both reported.
    let bad = tcp_connect_happy(&"localhost", 1, 3000, 50);
    println("happy refused " + to_string(bad));
    let attempts = net_connect_attempts();
    println("happy attempts " + to_string(attempts.len()));
    i = 0;
    while i < attempts.len() {
        println("attempt " + attempts[i].host + " "
            + to_string(attempts[i].port) + " "
            + to_string(attempts[i].code));
        i = i + 1;
    }
    // Sequential dial aggregates too.
    let seq = tcp_connect_timeout(&"localhost", 1, 3000);
    println("seq refused " + to_string(seq)
        + " attempts [" + net_connect_errors() + "]");
    // Successful dial keeps the failed family attempt:
    // IPv4-only listener, Happy Eyeballs over localhost.
    let v4listener = tcp_listen_addr(&"127.0.0.1", 0);
    let v4port = tcp_local_port(v4listener);
    let winner = tcp_connect_happy(
        &"localhost", v4port, 3000, 50);
    println("winner " + to_string(winner >= 0)
        + " attempts [" + net_connect_errors() + "]");
    let accepted = tcp_accept_timeout(v4listener, 2000);
    println("winner peer " + tcp_peer_host(accepted));
    tcp_close(winner); tcp_close(accepted);
    tcp_close(v4listener);
    net_clear_error();
    println("cleared [" + net_connect_errors() + "]");
    return 0;
}
'''

RTTI_YEV = r'''
trait Pet { fn speak(self: &Self) -> String; }
abstract class Animal implements Pet {
    pub name: String,
    pub abstract fn speak(self: &Self) -> String;
}
class Dog extends Animal {
    pub breed: String,
    pub override fn speak(self: &Self) -> String {
        return "woof";
    }
    pub fn fetch(self: &Self) -> Int { return 7; }
}
class Puppy extends Dog { }
final class Cat extends Animal {
    pub lives: Int = 9,
    pub override fn speak(self: &Self) -> String {
        return "meow";
    }
}
sealed class Shape { }
class Circle extends Shape {
    pub r: Float,
}
fn main() -> Int {
    let h: Animal = Dog { name: "rex", breed: "lab" };
    println("rtti " + class_name(&h) + "|"
        + class_parent_name(&h) + "|"
        + class_ancestors(&h) + "|"
        + to_string(class_depth(&h)) + "|"
        + to_string(class_is_abstract(&h)) + "|"
        + to_string(class_is_final(&h)) + "|"
        + to_string(class_is_sealed(&h)));
    println("fields " + class_fields(&h));
    println("methods " + class_methods(&h));
    println("traits " + class_traits(&h));
    println("subclasses [" + class_subclasses(&h) + "]");
    println("metadata " + class_metadata(&h));
    let cat: Animal = Cat { name: "tom" };
    println("cat final " + to_string(class_is_final(&cat))
        + " fields " + class_fields(&cat));
    let shape: Shape = Circle { r: 1.0 };
    println("shape " + class_name(&shape) + " sealed "
        + to_string(class_is_sealed(&shape))
        + " parent " + class_parent_name(&shape));
    return 0;
}
'''

RTTI_EXPECTED = [
    "rtti Dog|Animal|Dog,Animal|1|false|false|false",
    "fields name:String,breed:String",
    "methods speak,fetch",
    "traits Pet",
    "subclasses [Puppy]",
    "metadata name=Dog;parent=Animal;depth=1;"
    "abstract=false;final=false;sealed=false;"
    "fields=name:String,breed:String;"
    "methods=speak,fetch;traits=Pet;subclasses=Puppy",
    "cat final true fields name:String,lives:Int",
    "shape Circle sealed false parent Shape",
]

NET_BUILTINS_YEV = r'''
fn main() -> Int {
    println(net_nss_hosts());
    println(net_resolve(&"localhost"));
    println(net_sort_addresses(&"fd00::1 ::1 127.0.0.1"));
    let fd = sock_open(6, 1);
    println(to_string(sock_set_v6only(fd, true)));
    println(to_string(sock_bind(fd, &"::1", 0)));
    println(to_string(sock_listen(fd, 4)));
    println(to_string(tcp_local_port(fd) > 0));
    println(to_string(tcp_close(fd)));
    let bad = tcp_connect_happy(&"localhost", 1, 3000, 50);
    println(to_string(bad));
    println(net_connect_errors());
    return 0;
}
'''


def main():
    if not YEVC.exists():
        check("yevc built", False, str(YEVC))
        return 1
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    SCRATCH.mkdir(parents=True)

    # No new std units.
    units = len(list((ROOT / "std").glob("*.yev")))
    check("std units still 118", units == 118, str(units))

    out = run_yev("builtins.yev", BUILTINS_YEV)
    lines = out.strip().split("\n")
    check("nss line reported",
          lines[0].startswith("nss ") and len(lines[0]) > 4,
          lines[0] if lines else out)
    check("localhost sorted ::1 first",
          len(lines) > 1
          and lines[1] == "localhost ::1 127.0.0.1",
          lines[1] if len(lines) > 1 else out)
    sorted_line = lines[2] if len(lines) > 2 else ""
    addrs = sorted_line.split()[1:]
    check("sort set complete",
          sorted(addrs) == sorted(
              ["fd00::1", "8.8.8.8", "::1", "127.0.0.1",
               "2001:4860:4860::8888", "fe80::1", "::"]),
          sorted_line)
    check("sort ::1 first, unspecified last",
          addrs[:1] == ["::1"] and addrs[-1:] == ["::"],
          sorted_line)
    for marker in ["bad-sort [] err 22", "bad-family -1 err 22",
                   "bad-kind -1", "bad-batch []",
                   "v6only-set true get 1",
                   "bind true listen true port>0 true",
                   "close true"]:
        check(f"builtins marker {marker!r}", marker in out, out)

    out = run_yev("std_surface.yev", STD_YEV)
    for marker in [
            "policy ::1 2001:4860:4860::8888 127.0.0.1 "
            "8.8.8.8 fd00::1",
            "policy-override 8.8.8.8 ::1 "
            "2001:4860:4860::8888",
            "rules 3 label=7 precedence=100 scopev4=2",
            "teredo prec 5 label 7",
            "6to4 prec 30 label 2",
            "decoded 2 127.0.0.1:1111 [a;b:c] ::1:2222 [x y;]",
            "decoded-bad 0"]:
        check(f"std marker {marker!r}", marker in out, out)

    out = run_yev("live.yev", LIVE_YEV)
    for marker in ["v6only 1", "v6 peer ::1",
                   "v4 refused -1 err 111",
                   "dual v6only 0", "dual peer 127.0.0.1",
                   "bind-nonlocal false",
                   "bind-after-fail true listen true",
                   "packets 2", "[one;two: x]", "[second]",
                   "happy refused -1", "happy attempts 2",
                   "attempt ::1 1 111",
                   "attempt 127.0.0.1 1 111",
                   "seq refused -1",
                   "winner true", "winner peer 127.0.0.1",
                   "cleared []"]:
        check(f"live marker {marker!r}", marker in out, out)
    # Batch sender ports match the two client sockets.
    packet_ports = []
    sender_ports = []
    for line in out.split("\n"):
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "packet":
            packet_ports.append(parts[2])
        if line.startswith("sender ports "):
            sender_ports = parts[2:4]
    check("batch sender ports match clients",
          sorted(packet_ports) == sorted(sender_ports)
          and len(packet_ports) == 2,
          f"{packet_ports} vs {sender_ports}")
    # Sequential aggregation names both families.
    seq_line = next((l for l in out.split("\n")
                     if l.startswith("seq refused")), "")
    check("sequential attempts both families",
          "::1 1 111;" in seq_line
          and "127.0.0.1 1 111;" in seq_line, seq_line)
    # Winner keeps the failed ::1 attempt.
    winner_line = next((l for l in out.split("\n")
                        if l.startswith("winner true")), "")
    check("winner keeps failed attempt",
          "::1" in winner_line and "111" in winner_line,
          winner_line)

    # Checker rejections.
    rejections = [
        ("sock_open arity",
         "fn main() -> Int { return sock_open(6); }\n"),
        ("sock_bind type",
         "fn main() -> Int { return sock_bind(1, 2, 3); }\n"),
        ("net_sort_addresses type",
         "fn main() -> Int { println(net_sort_addresses(1));"
         " return 0; }\n"),
        ("redefine sock_open",
         "fn sock_open(a: Int, b: Int) -> Int { return 0; }\n"
         "fn main() -> Int { return 0; }\n"),
        ("redefine net_nss_hosts",
         "fn net_nss_hosts() -> String { return \"\"; }\n"
         "fn main() -> Int { return 0; }\n"),
        ("rtti on Int",
         "fn main() -> Int { let x = 1;"
         " println(class_fields(&x)); return 0; }\n"),
        ("rtti depth on String",
         "fn main() -> Int { let s = \"hi\";"
         " println(class_depth(&s)); return 0; }\n"),
    ]
    for name, src in rejections:
        path = write("reject.yev", src)
        rc, o, e = run([YEVC, "check", path], timeout=30)
        check(f"checker rejects {name}", rc != 0, o + e)

    # LSP completion + hover for the new builtins.
    lsp_checks()

    # Example runs.
    rc, out, err = run(
        [YEVC, "run", ROOT / "examples/closure27_c.yev"],
        timeout=60)
    check("example runs", rc == 0, (out + err)[-800:])
    for marker in ["nss hosts:", "localhost: ::1 127.0.0.1",
                   "v6only=1", "accepted peer ::1",
                   "attempt ::1:1 errno 111",
                   "attempt 127.0.0.1:1 errno 111"]:
        check(f"example marker {marker!r}", marker in out, out)

    # AArch64 runtime assembles with the new symbols.
    rc, out, err = run(
        ["clang", "--target=aarch64-linux-gnu", "-c",
         ROOT / "runtime/yev_rt_aarch64.s",
         "-o", SCRATCH / "a64.o"], timeout=60)
    check("aarch64 runtime assembles", rc == 0, err[-800:])
    if rc == 0:
        rc, out, err = run(["nm", SCRATCH / "a64.o"], timeout=30)
        for sym in ["yev_rt_net_nss_hosts",
                    "yev_rt_net_sort_addresses",
                    "yev_rt_net_connect_errors",
                    "yev_rt_sock_open", "yev_rt_sock_bind",
                    "yev_rt_sock_listen", "yev_rt_sock_connect",
                    "yev_rt_udp_recv_batch_from"]:
            check(f"aarch64 symbol {sym}", sym in out, out[-400:])

    # Self-host differential: RTTI + net builtins.
    if os.environ.get("SKIP_SELFHOST"):
        print("SKIP selfhost differential (SKIP_SELFHOST)")
    else:
        selfhost_checks()

    passed = sum(CHECKS)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


def lsp_checks():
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
               "    let fd = sock_open(6, 1);\n"
               "    return fd;\n}\n")
        uri = (SCRATCH / "lsp.yev").as_uri()
        send({"jsonrpc": "2.0",
              "method": "textDocument/didOpen",
              "params": {"textDocument": {
                  "uri": uri, "languageId": "yev",
                  "version": 1, "text": src}}})
        request("workspace/symbol", {"query": "__flush__"})
        hover = request("textDocument/hover", {
            "textDocument": {"uri": uri},
            "position": {"line": 1, "character": 16}})
        check("lsp hover sock_open signature",
              "sock_open(family: Int, kind: Int) -> Int"
              in json.dumps(hover), json.dumps(hover)[:500])
        comp = request("textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": 1, "character": 4}})
        labels = json.dumps(comp)
        for name in ["net_nss_hosts", "net_sort_addresses",
                     "net_connect_errors", "sock_open",
                     "sock_bind", "sock_listen", "sock_connect",
                     "udp_recv_batch_from"]:
            check(f"lsp completion {name}", name in labels)
        request("shutdown", {})
        send({"jsonrpc": "2.0", "method": "exit", "params": {}})
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()


def selfhost_checks():
    tools = {}
    for tool in ("checker", "compiler"):
        out = SCRATCH / f"self-{tool}"
        rc, o, e = run(
            [YEVC, "build", ROOT / f"selfhost/{tool}.yev",
             "-o", out], timeout=600)
        check(f"selfhost {tool} builds", rc == 0,
              (o + e)[-800:])
        if rc != 0:
            return
        tools[tool] = out
    for name, src, expected in [
            ("rtti", RTTI_YEV, RTTI_EXPECTED),
            ("netbuiltins", NET_BUILTINS_YEV, None)]:
        path = write(f"self-{name}.yev", src)
        rc, o, e = run([tools["checker"], path], timeout=120)
        check(f"self checker accepts {name}", rc == 0,
              (o + e)[-500:])
        rc0, out0, err0 = run([YEVC, "run", path], timeout=60)
        asm = SCRATCH / f"self-{name}.s"
        rc, o, e = run([tools["compiler"], path, asm],
                       timeout=300)
        check(f"self compiler builds {name}", rc == 0,
              (o + e)[-500:])
        if rc != 0:
            continue
        exe = SCRATCH / f"self-{name}"
        rc, o, e = run(["cc", "-nostdlib", "-static", asm,
                        "-o", exe], timeout=120)
        check(f"self {name} links", rc == 0, (o + e)[-500:])
        if rc != 0:
            continue
        rc1, out1, err1 = run([exe], timeout=60)
        check(f"self {name} stdout identical to stage0",
              (rc1, out1) == (rc0, out0),
              f"self {(rc1, out1)!r} stage0 {(rc0, out0)!r}")
        if expected is not None:
            check(f"self {name} expected output",
                  out1.strip().split("\n") == expected, out1)
    # Self checker rejects RTTI on Int.
    path = write("self-reject.yev",
                 "fn main() -> Int { let x = 1;"
                 " println(class_fields(&x)); return 0; }\n")
    rc, o, e = run([tools["checker"], path], timeout=120)
    check("self checker rejects rtti on Int", rc != 0, o + e)


if __name__ == "__main__":
    sys.exit(main())
