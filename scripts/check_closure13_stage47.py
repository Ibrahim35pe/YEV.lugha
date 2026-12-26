#!/usr/bin/env python3
"""Closure batch 13 track C checks: stages 4-7 remainders.

- Stage 4 server: WebSocket-over-TLS serving loop with
  subprotocol negotiation (Python ssl + raw masked RFC 6455
  frames as the peer: text, fragmented binary, ping/pong,
  close echo, non-upgrade 400), and the router-integrated
  variant (plain HTTPS request and wss upgrade on the same
  listener).
- Stages 4-5: HTTP/2 server push from the router. A
  handler's Link: rel=preload headers are promised on the
  h2 connection with bodies dispatched through the router
  (YEV h2 client with push enabled collects PUSH_PROMISE +
  pushed DATA; a push-disabled client gets none; a
  non-200 preload target is not pushed).
- Stage 6: live OCSP responder. OpenSSL `ocsp` client
  queries the YEV responder (delegated responder cert,
  good/revoked/unknown serials, nonce), the YEV client
  fetch+validate path checks it, GET base64url form works,
  malformed and foreign-issuer requests get OCSP error
  responses, and an EC P-256 issuer signing directly also
  answers OpenSSL.
- Stage 7: contracts static linear prover (proven /
  not-proven / invalid cases, incl. != branching and
  integer strictness; a proven clause records, an
  unproven one does not).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted. No phone proof.
"""
import base64
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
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


def run(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = run([str(YEVC), "build", str(src), "-o", str(exe)],
                 timeout=300)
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


PROGRAM = r'''
fn parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let b = text.byte_at(i);
        if b < 48 || b > 57 { return 0; }
        value = value * 10 + (b - 48);
        i = i + 1;
    }
    return value;
}
fn read_text(path: &String) -> String {
    return match read_file(path) {
        Ok(text) => text,
        Err(e) => ""
    };
}
fn hex_bytes(text: &String) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i + 1 < text.len() {
        var value = 0;
        var k = 0;
        while k < 2 {
            let b = text.byte_at(i + k);
            value = value * 16;
            if b >= 48 && b <= 57 {
                value = value + b - 48;
            } else if b >= 97 && b <= 102 {
                value = value + b - 87;
            } else if b >= 65 && b <= 70 {
                value = value + b - 55;
            }
            k = k + 1;
        }
        out.push(value);
        i = i + 2;
    }
    return out;
}
fn first_cert(pem: &String) -> X509Certificate {
    var out = x509_empty_cert();
    match x509_parse_pem_all(pem) {
        Some(certs) => {
            if certs.len() > 0 {
                out = x509_clone_cert(&certs[0]);
            }
        },
        None => {},
    };
    return out;
}
fn show_proof(h: List<String>, g: &String) -> Unit {
    let p = contract_prove_linear(&h, g);
    println("proof " + to_string(p.status));
}
fn prove_mode() -> Int {
    show_proof(["x >= 0", "x <= 10"], &"x + 1 <= 11");
    show_proof(["x >= 0"], &"x <= 10");
    show_proof(["x > 5", "y == x + 1"], &"y >= 7");
    show_proof(["x != 3", "x >= 3"], &"x >= 4");
    show_proof(["result == old + by", "by > 0"],
        &"result > old");
    show_proof(["x <= 5"], &"x != 6");
    show_proof(["x == 5"], &"x == 6");
    show_proof(["a + b <= 10", "a >= 3"], &"b <= 7");
    show_proof(["3*(x - 1) >= 6"], &"x >= 3");
    show_proof(["x * y >= 0"], &"x >= 0");
    show_proof(["x / 2 >= 1"], &"x >= 2");
    show_proof(["x >= 0", "x <= 0"], &"x == 0");
    var c = contract_new(&"demo");
    contract_declare(&mut c, &"bounded", CONTRACT_POST);
    let good = contract_prove_and_record(&mut c,
        &"bounded", CONTRACT_POST,
        &["x >= 0", "x <= 10"], &"x <= 10");
    println("recorded-proven=" + to_string(good.status)
        + " proven=" + to_string(contract_is_proven(&c)));
    var c2 = contract_new(&"demo2");
    contract_declare(&mut c2, &"bounded", CONTRACT_POST);
    let bad = contract_prove_and_record(&mut c2,
        &"bounded", CONTRACT_POST,
        &["x >= 0"], &"x <= 10");
    println("recorded-unproven=" + to_string(bad.status)
        + " proven=" + to_string(contract_is_proven(&c2))
        + " unproven=" + to_string(
            contract_unproven_count(&c2)));
    return 0;
}
fn router() -> Server {
    var srv = server_new();
    server_get(&mut srv, &"/",
        |req: ServerRequest| -> ServerResponse {
            var r = server_text(200, &"home");
            r.extra_headers.push(
                "Link: </a.css>; rel=preload; as=style, "
                + "</b.js>; rel=\"preload\", "
                + "</missing>; rel=preload, "
                + "<https://other.example/x>; rel=preload, "
                + "</a.css>; rel=preload");
            return r;
        });
    server_get(&mut srv, &"/a.css",
        |req: ServerRequest| -> ServerResponse {
            var r = server_text(200, &"css-body");
            r.content_type = "text/css";
            return r;
        });
    server_get(&mut srv, &"/b.js",
        |req: ServerRequest| -> ServerResponse {
            return server_text(200, &"js-body");
        });
    server_get(&mut srv, &"/hello",
        |req: ServerRequest| -> ServerResponse {
            return server_text(200, &"hello-router");
        });
    return srv;
}
fn main() -> Int {
    let mode = arg(1);
    if &mode == &"prove" {
        return prove_mode();
    }
    if &mode == &"ws-tls" {
        let config = tls_server_config(
            &read_text(&arg(3)), &read_text(&arg(4)), &"");
        var supported: List<String> = ["chat", "super"];
        let handled = server_serve_websocket_tls_subprotocol_n(
            parse_port(&arg(2)), &config, 3, 10000,
            &supported,
            |msg: &String| -> Option<String> {
                return Option::Some("echo:" + msg.slice(
                    0, msg.len()));
            });
        println("ws-handled=" + to_string(handled));
        return 0;
    }
    if &mode == &"ws-router" {
        let config = tls_server_config(
            &read_text(&arg(3)), &read_text(&arg(4)), &"");
        var srv = router();
        var supported: List<String> = ["chat"];
        let ok = server_serve_tls_websocket_n(
            &srv, parse_port(&arg(2)), &config, 2, 2, 10000,
            &supported,
            |msg: &String| -> Option<String> {
                return Option::Some("ws:" + msg.slice(
                    0, msg.len()));
            });
        println("ws-router-ok=" + to_string(ok));
        return 0;
    }
    if &mode == &"push-serve" {
        let config = tls_server_config(
            &read_text(&arg(3)), &read_text(&arg(4)), &"");
        var srv = router();
        let ok = server_serve_tls_push_n(
            &srv, parse_port(&arg(2)), &config, 1);
        println("push-serve-ok=" + to_string(ok));
        return 0;
    }
    if &mode == &"push-client" {
        var config = http2_config();
        config.timeout_ms = 10000;
        config.enable_push = &arg(4) == &"1";
        var conn = match http2_client_connect_tls(
                &"127.0.0.1", parse_port(&arg(2)),
                &"localhost", &read_text(&arg(3)),
                config) {
            Ok(c) => c,
            Err(e) => {
                println("connect-err " + e);
                return 1;
            }
        };
        var headers: List<Http2Header> = [];
        headers.push(http2_header(&":method", &"GET"));
        headers.push(http2_header(&":scheme", &"https"));
        headers.push(http2_header(&":path", &"/"));
        headers.push(http2_header(
            &":authority", &"localhost"));
        let opened = http2_conn_open_stream(
            &mut conn, &headers, true);
        println("opened=" + to_string(opened.ok)
            + " stream=" + to_string(opened.stream_id));
        var steps = 0;
        var done = false;
        while steps < 40 && !done {
            let event = http2_conn_next_event(&mut conn);
            if event.kind == HTTP2_EVENT_PUSH_PROMISE {
                println("push-promise stream="
                    + to_string(event.stream_id)
                    + " parent="
                    + to_string(event.parent_stream_id)
                    + " path=" + http2_headers_get(
                        &event.headers, &":path"));
            } else if event.kind == HTTP2_EVENT_HEADERS {
                println("headers stream="
                    + to_string(event.stream_id)
                    + " status=" + http2_headers_get(
                        &event.headers, &":status"));
            } else if event.kind == HTTP2_EVENT_DATA {
                println("data stream="
                    + to_string(event.stream_id)
                    + " body=" + event.data);
                if event.stream_id == opened.stream_id
                        && event.end_stream {
                    done = true;
                }
            } else if event.kind == HTTP2_EVENT_CLOSED
                    || event.kind == HTTP2_EVENT_ERROR {
                println("closed kind="
                    + to_string(event.kind)
                    + " error=" + event.error);
                done = true;
            }
            steps = steps + 1;
        }
        http2_conn_close(&mut conn);
        return 0;
    }
    if &mode == &"ocsp-serve" {
        // args: port issuer_pem responder_pem|- key_pem
        //       good_serial_hex revoked_serial_hex count
        let issuer = first_cert(&read_text(&arg(3)));
        var responder = x509_empty_cert();
        if &arg(4) != &"-" {
            responder = first_cert(&read_text(&arg(4)));
        }
        let key = match x509_parse_private_key_pem(
                &read_text(&arg(5))) {
            Some(k) => k,
            None => {
                println("key-parse-failed");
                return 1;
            }
        };
        var statuses: List<X509OcspStatusEntry> = [];
        statuses.push(x509_ocsp_status_entry(
            &hex_bytes(&arg(6)), 0));
        var revoked = x509_ocsp_status_entry(
            &hex_bytes(&arg(7)), 1);
        revoked.revocation_time = time_ms() / 1000 - 3600;
        revoked.reason = 1;
        statuses.push(revoked);
        let handled = x509_ocsp_serve_n(
            parse_port(&arg(2)), &issuer, &responder, &key,
            &statuses, parse_port(&arg(8)), 10000, 3600);
        println("ocsp-handled=" + to_string(handled));
        return 0;
    }
    if &mode == &"ocsp-fetch" {
        // args: url leaf_pem issuer_pem
        let leaf = first_cert(&read_text(&arg(3)));
        let issuer = first_cert(&read_text(&arg(4)));
        var nonce: List<Int> = [1, 2, 3, 4, 5, 6, 7, 8];
        let result = tls_ocsp_fetch(&arg(2), &leaf,
            &issuer, &nonce, &"", time_ms() / 1000);
        println("ocsp-status=" + to_string(result.status)
            + " error=" + result.error);
        return 0;
    }
    println("unknown mode");
    return 2;
}
'''


def openssl(*args, inp=None, **kw):
    result = subprocess.run(
        ["openssl", *args], capture_output=True, text=True,
        input=inp, timeout=kw.get("timeout", 120))
    if result.returncode != 0:
        raise RuntimeError(
            f"openssl {args} failed:\n{result.stdout}{result.stderr}")
    return result


def make_certs(tmp):
    ca_key, ca = tmp / "ca.key", tmp / "ca.pem"
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(ca_key), "-out", str(ca),
            "-days", "2", "-subj", "/CN=YEV Test CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    certs = {"ca": ca, "ca_key": ca_key}
    for name, serial, exts in [
            ("leaf", "1001",
             ["subjectAltName=DNS:localhost,IP:127.0.0.1"]),
            ("revoked", "1002",
             ["subjectAltName=DNS:localhost"]),
            ("unknown", "1003",
             ["subjectAltName=DNS:localhost"]),
            ("responder", "1004",
             ["extendedKeyUsage=OCSPSigning",
              "basicConstraints=critical,CA:FALSE"])]:
        key, csr, cert = (tmp / f"{name}.key", tmp / f"{name}.csr",
                          tmp / f"{name}.pem")
        openssl("req", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(csr),
                "-subj", f"/CN={name}")
        args = ["x509", "-req", "-in", str(csr), "-CA", str(ca),
                "-CAkey", str(ca_key), "-set_serial",
                f"0x{serial}", "-days", "2", "-out", str(cert),
                "-extfile", "/dev/stdin"]
        openssl(*args, inp="\n".join(exts) + "\n")
        certs[name] = cert
        certs[name + "_key"] = key
    chain = tmp / "chain.pem"
    chain.write_text(certs["leaf"].read_text() + ca.read_text())
    certs["chain"] = chain
    # EC P-256 CA + leaf, issuer signs OCSP directly.
    ec_ca_key, ec_ca = tmp / "ec-ca.key", tmp / "ec-ca.pem"
    openssl("req", "-x509", "-newkey", "ec", "-pkeyopt",
            "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", str(ec_ca_key), "-out", str(ec_ca),
            "-days", "2", "-subj", "/CN=YEV EC CA",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    ec_key, ec_csr, ec_leaf = (tmp / "ec-leaf.key",
                               tmp / "ec-leaf.csr",
                               tmp / "ec-leaf.pem")
    openssl("req", "-newkey", "ec", "-pkeyopt",
            "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", str(ec_key), "-out", str(ec_csr),
            "-subj", "/CN=ec-leaf")
    openssl("x509", "-req", "-in", str(ec_csr), "-CA",
            str(ec_ca), "-CAkey", str(ec_ca_key),
            "-set_serial", "0x2001", "-days", "2",
            "-out", str(ec_leaf))
    certs.update(ec_ca=ec_ca, ec_ca_key=ec_ca_key,
                 ec_leaf=ec_leaf)
    return certs


def spawn(exe, args):
    return subprocess.Popen(
        [str(exe)] + [str(a) for a in args],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)


def finish(proc, timeout=20):
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        out += "\n<TIMEOUT>"
    return out


def tls_connect(port, alpn=None):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if alpn:
        ctx.set_alpn_protocols(alpn)
    raw = socket.create_connection(("127.0.0.1", port),
                                   timeout=10)
    return ctx.wrap_socket(raw, server_hostname="localhost")


def ws_frame(opcode, payload, fin=True):
    mask = b"\x01\x02\x03\x04"
    head = bytes([(0x80 if fin else 0) | opcode])
    if len(payload) < 126:
        head += bytes([0x80 | len(payload)])
    elif len(payload) < 65536:
        head += bytes([0x80 | 126]) + struct.pack(
            ">H", len(payload))
    else:
        head += bytes([0x80 | 127]) + struct.pack(
            ">Q", len(payload))
    masked = bytes(b ^ mask[i % 4]
                   for i, b in enumerate(payload))
    return head + mask + masked


def ws_read_frame(sock):
    head = sock.recv(2)
    if len(head) < 2:
        return None, b""
    opcode = head[0] & 0x0F
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack(">H", sock.recv(2))[0]
    elif length == 127:
        length = struct.unpack(">Q", sock.recv(8))[0]
    payload = b""
    while len(payload) < length:
        chunk = sock.recv(length - len(payload))
        if not chunk:
            break
        payload += chunk
    return opcode, payload


def ws_handshake(sock, path="/chat", protocols="super, chat"):
    key = base64.b64encode(b"0123456789abcdef").decode()
    sock.sendall((
        f"GET {path} HTTP/1.1\r\nHost: localhost\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        f"Sec-WebSocket-Protocol: {protocols}\r\n\r\n"
    ).encode())
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data.decode("latin1")


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        tmp = Path(td)
        certs = make_certs(tmp)
        exe = build(
            imp(tmp, "server.yev") + imp(tmp, "contracts.yev")
            + PROGRAM, tmp, "c13")

        # --- stage 7: contracts prover
        result = run([str(exe), "prove"])
        statuses = [line.split()[1] for line in
                    result.stdout.splitlines()
                    if line.startswith("proof ")]
        check(statuses == ["1", "0", "1", "1", "1", "1",
                           "0", "1", "1", "-1", "-1", "1"],
              "contracts linear prover verdicts",
              result.stdout + result.stderr)
        check("recorded-proven=1 proven=true" in result.stdout
              and "recorded-unproven=0 proven=false"
              in result.stdout
              and "unproven=1" in result.stdout,
              "proven clause records, unproven stays unproven",
              result.stdout)

        # --- stage 4: WebSocket over TLS
        port = free_port()
        proc = spawn(exe, ["ws-tls", port, certs["chain"],
                           certs["leaf_key"]])
        time.sleep(0.8)
        sock = tls_connect(port)
        head = ws_handshake(sock)
        check("101" in head.splitlines()[0]
              and "Sec-WebSocket-Protocol: super" in head
              and "Sec-WebSocket-Accept:" in head,
              "wss handshake + subprotocol negotiation", head)
        sock.sendall(ws_frame(1, b"hello"))
        check(ws_read_frame(sock) == (1, b"echo:hello"),
              "wss text echo")
        sock.sendall(ws_frame(2, b"ab", fin=False)
                     + ws_frame(0, b"cd"))
        check(ws_read_frame(sock) == (2, b"echo:abcd"),
              "wss fragmented binary reassembly")
        sock.sendall(ws_frame(9, b"pingdata"))
        check(ws_read_frame(sock) == (10, b"pingdata"),
              "wss ping answered with pong")
        sock.sendall(ws_frame(1, b"third"))
        check(ws_read_frame(sock) == (1, b"echo:third"),
              "wss third message")
        sock.close()
        out = finish(proc)
        check("ws-handled=3" in out, "wss handler count", out)

        # Non-upgrade request over TLS gets 400.
        port = free_port()
        proc = spawn(exe, ["ws-tls", port, certs["chain"],
                           certs["leaf_key"]])
        time.sleep(0.8)
        sock = tls_connect(port)
        sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n"
                     b"Connection: close\r\n\r\n")
        data = sock.recv(4096).decode("latin1")
        sock.close()
        out = finish(proc)
        check("400" in data.splitlines()[0]
              and "ws-handled=-1" in out,
              "wss non-upgrade refused with 400", data + out)

        # --- router-integrated wss + HTTPS
        port = free_port()
        proc = spawn(exe, ["ws-router", port, certs["chain"],
                           certs["leaf_key"]])
        time.sleep(0.8)
        sock = tls_connect(port)
        sock.sendall(b"GET /hello HTTP/1.1\r\nHost: x\r\n"
                     b"Connection: close\r\n\r\n")
        data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        sock.close()
        check(b"hello-router" in data,
              "router HTTPS beside wss",
              data.decode("latin1", "replace"))
        sock = tls_connect(port)
        head = ws_handshake(sock, protocols="chat")
        sock.sendall(ws_frame(1, b"yo"))
        reply = ws_read_frame(sock)
        sock.sendall(ws_frame(8, b"\x03\xe8"))
        close_reply = ws_read_frame(sock)
        sock.close()
        out = finish(proc)
        check("101" in head.splitlines()[0]
              and reply == (1, b"ws:yo")
              and close_reply[0] == 8
              and "ws-router-ok=true" in out,
              "router wss upgrade + close echo",
              head + str(reply) + out)

        # --- stages 4-5: HTTP/2 push from the router
        for enable, label in [(1, "push enabled"),
                              (0, "push disabled")]:
            port = free_port()
            proc = spawn(exe, ["push-serve", port,
                               certs["chain"],
                               certs["leaf_key"]])
            time.sleep(0.8)
            result = run([str(exe), "push-client", str(port),
                          str(certs["ca"]), str(enable)],
                         timeout=60)
            out = finish(proc)
            if enable:
                check("push-promise" in result.stdout
                      and "path=/a.css" in result.stdout
                      and "path=/b.js" in result.stdout
                      and "body=css-body" in result.stdout
                      and "body=js-body" in result.stdout
                      and "body=home" in result.stdout,
                      "router Link preload pushed via h2",
                      result.stdout + result.stderr + out)
                check("/missing" not in result.stdout
                      and "other.example" not in result.stdout
                      and result.stdout.count(
                          "push-promise") == 2,
                      "non-200/cross-origin/duplicate preloads "
                      "not pushed", result.stdout)
            else:
                check("push-promise" not in result.stdout
                      and "body=home" in result.stdout,
                      "push-disabled client gets no push",
                      result.stdout + result.stderr + out)
            check("push-serve-ok=true" in out,
                  f"push server completes ({label})", out)

        # --- stage 6: OCSP responder (delegated, RSA)
        # Requests: openssl good, openssl revoked, openssl
        # unknown, YEV fetch good, GET form, malformed,
        # foreign issuer (EC leaf against RSA responder).
        port = free_port()
        proc = spawn(exe, ["ocsp-serve", port, certs["ca"],
                           certs["responder"],
                           certs["responder_key"],
                           "1001", "1002", "7"])
        time.sleep(0.8)
        url = f"http://127.0.0.1:{port}/"
        for name, expect in [("leaf", "good"),
                             ("revoked", "revoked"),
                             ("unknown", "unknown")]:
            result = run(["openssl", "ocsp", "-issuer",
                          str(certs["ca"]), "-cert",
                          str(certs[name]), "-url", url,
                          "-resp_text"], timeout=60)
            text = result.stdout + result.stderr
            check(expect in text.lower()
                  and "responder" in text.lower(),
                  f"openssl ocsp {name} -> {expect}",
                  text[-2000:])
        result = run([str(exe), "ocsp-fetch", url,
                      str(certs["leaf"]), str(certs["ca"])],
                     timeout=60)
        check("ocsp-status=0" in result.stdout,
              "YEV OCSP fetch+validate against responder",
              result.stdout + result.stderr)
        # GET base64url form, request built by openssl.
        req_file = tmp / "ocsp.req"
        openssl("ocsp", "-issuer", str(certs["ca"]), "-cert",
                str(certs["leaf"]), "-reqout", str(req_file))
        encoded = base64.urlsafe_b64encode(
            req_file.read_bytes()).decode().rstrip("=")
        with urllib.request.urlopen(
                url + encoded, timeout=10) as resp:
            body = resp.read()
            ctype = resp.headers.get_content_type()
        check(ctype == "application/ocsp-response"
              and len(body) > 100,
              "OCSP GET base64url form answered",
              f"{ctype} {len(body)}")
        # Malformed DER -> malformedRequest (status 1).
        req = urllib.request.Request(
            url, data=b"\x30\x03\x02\x01\x05",
            headers={"Content-Type":
                     "application/ocsp-request"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
        check(body == bytes([0x30, 0x03, 0x0A, 0x01, 0x01]),
              "malformed OCSP request -> malformedRequest",
              body.hex())
        # Foreign issuer -> unauthorized (status 6).
        req_file2 = tmp / "ocsp2.req"
        openssl("ocsp", "-issuer", str(certs["ec_ca"]),
                "-cert", str(certs["ec_leaf"]), "-reqout",
                str(req_file2))
        req = urllib.request.Request(
            url, data=req_file2.read_bytes(),
            headers={"Content-Type":
                     "application/ocsp-request"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
        check(body == bytes([0x30, 0x03, 0x0A, 0x01, 0x06]),
              "foreign issuer -> unauthorized", body.hex())
        out = finish(proc)
        check("ocsp-handled=7" in out,
              "OCSP responder handled count", out)

        # EC P-256 issuer signing directly.
        port = free_port()
        proc = spawn(exe, ["ocsp-serve", port, certs["ec_ca"],
                           "-", certs["ec_ca_key"],
                           "2001", "2002", "1"])
        time.sleep(0.8)
        result = run(["openssl", "ocsp", "-issuer",
                      str(certs["ec_ca"]), "-cert",
                      str(certs["ec_leaf"]), "-url",
                      f"http://127.0.0.1:{port}/",
                      "-resp_text"], timeout=60)
        text = result.stdout + result.stderr
        out = finish(proc)
        check("good" in text.lower()
              and "ocsp-handled=1" in out,
              "EC issuer-signed OCSP response verifies in "
              "openssl", text[-2000:] + out)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
