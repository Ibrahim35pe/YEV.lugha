#!/usr/bin/env python3
"""Closure batch 13 track D checks: stages 8-11 remainders.

- Stage 9 formatter: member-level trailing attachment is
  bounded by the next member (struct/enum/class/trait/impl/
  actor), a comment after the last sub-expression stays
  inside the brackets (call/list/struct-literal/index/
  tuple/empty call, block and line comments), and a comment
  inside a type stays inside the type. Idempotence, comment
  preservation and run-the-formatted-output are checked.
- Stage 8 cloud: SigV4 presigned URLs against an
  independent Python SigV4 reference (simple host-only and
  full form with extra query, session token, signed
  content-type and a bound payload hash), plus verification
  verdicts (ok / tampered / expired / host / signed-header
  mismatch) and invalid-input refusals.
- Stages 10-11 dns: KEY RR (RFC 2535) wire form against
  Python struct packing, RFC 2539 DH key triple validation,
  and the TKEY-DH pairing decision.
- Stages 10-11 quic: HyStart++ (RFC 9406) thresholds,
  CSS entry/exit, persistent-delay and CSS-rounds slow-start
  exit, and the CUBIC integration growth divisor.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted; phone proof is last.
"""
import calendar
import hashlib
import hmac
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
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


def run(cmd, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout)


def fmt(source, td, name="sample.yev"):
    src = Path(td) / name
    src.write_text(source)
    r = run([str(YEVC), "fmt", str(src)], timeout=60)
    return r


def comments_of(text):
    return sorted(re.findall(r"/\*.*?\*/|//[^\n]*", text, re.S))


# ---------------- formatter ----------------

FMT_CASES = [
    ("struct member",
     "struct S { x: Int, y: /* why */ Int }\n"
     "fn main() -> Int { return 0; }\n",
     ["x: Int,\n    y: /* why */ Int,"]),
    ("enum member",
     "enum E { A, B(/* payload */ Int) }\n"
     "fn main() -> Int { return 0; }\n",
     ["A,\n    B(/* payload */ Int),"]),
    ("class member",
     "class C { a: Int, b: /* bee */ Int, }\n"
     "fn main() -> Int { return 0; }\n",
     ["a: Int,\n    b: /* bee */ Int,"]),
    ("trait member",
     "trait T { fn a(self: &Self) -> Int; "
     "fn b(self: &Self, x: /* ex */ Int) -> Int; }\n"
     "fn main() -> Int { return 0; }\n",
     ["fn b(self: &Self, x: /* ex */ Int) -> Int;"]),
    ("impl member",
     "struct S { x: Int }\n"
     "impl S { fn get(self: &Self) -> Int { return self.x; } "
     "fn put(self: &mut Self, v: /* val */ Int) -> Int "
     "{ return v; } }\n"
     "fn main() -> Int { return 0; }\n",
     ["fn put(self: &mut Self, v: /* val */ Int) -> Int {"]),
    ("closing call/list/struct/index/tuple",
     "struct P { x: Int, y: Int }\n"
     "fn compute(a: Int, b: Int) -> Int { return a + b; }\n"
     "fn main() -> Int {\n"
     "    let v = compute(10, 20 /* sum */);\n"
     "    let xs = [1, 2 /* last */];\n"
     "    let p = P { x: 1, y: 2 /* point */ };\n"
     "    let t = (1, 2 /* pair */);\n"
     "    println(v + xs[1 /* idx */] + p.y + t.1);\n"
     "    return 0;\n}\n",
     ["compute(10, 20 /* sum */)", "[1, 2 /* last */]",
      "P { x: 1, y: 2 /* point */ }", "(1, 2 /* pair */)",
      "xs[1 /* idx */]"]),
    ("closing empty call and line comment",
     "fn zero() -> Int { return 0; }\n"
     "fn compute(a: Int, b: Int) -> Int { return a + b; }\n"
     "fn main() -> Int {\n"
     "    let a = compute(10, 20 // sum\n    );\n"
     "    println(a + zero(/* none */));\n"
     "    return 0;\n}\n",
     ["compute(10, 20 // sum\n", "zero( /* none */)"]),
    ("type interior",
     "fn main() -> Int {\n"
     "    let xs: List</* elem */ Int> = [1, 2];\n"
     "    let m: Result</* ok */ Int, String> = Ok(xs[0]);\n"
     "    println(xs[1]);\n    return 0;\n}\n",
     ["List</* elem */ Int>",
      "Result</* ok */ Int, String>"]),
    ("nested closing",
     "fn compute(a: Int, b: Int) -> Int { return a + b; }\n"
     "fn main() -> Int {\n"
     "    println(compute(compute(1, 2 /* inner */), 3));\n"
     "    return 0;\n}\n",
     ["compute(compute(1, 2 /* inner */), 3)"]),
]


def check_fmt(td):
    for label, source, kept in FMT_CASES:
        r = fmt(source, td)
        once = r.stdout
        missing = [k for k in kept if k not in once]
        check(f"fmt {label} in place",
              r.returncode == 0 and not missing,
              f"missing={missing} out={once!r} err={r.stderr}")
        r2 = fmt(once, td, "again.yev")
        check(f"fmt {label} idempotent",
              r2.stdout == once,
              f"once={once!r} twice={r2.stdout!r}")
        check(f"fmt {label} comments preserved",
              comments_of(once) == comments_of(source),
              f"{comments_of(once)} vs {comments_of(source)}")
    # The formatted closing-bracket case still runs.
    source = FMT_CASES[5][1]
    once = fmt(source, td).stdout
    prog = Path(td) / "run_fmt.yev"
    prog.write_text(once)
    r = run([str(YEVC), "run", str(prog)], timeout=180)
    check("fmt formatted program runs (30+2+2+2)",
          r.returncode == 0 and r.stdout.strip() == "36",
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr}")


# ---------------- SigV4 presign reference ----------------

def uri_encode(value):
    return quote(value, safe="-_.~")


def presign_reference(secret, access, region, service, method,
                      scheme, host, path, query_pairs,
                      payload_hash, amz_date, expires,
                      token, headers):
    canon = {}
    for name, value in headers:
        canon.setdefault(name.lower(), []).append(
            " ".join(value.split()))
    names = sorted(canon)
    canonical_headers = "".join(
        f"{n}:{','.join(canon[n])}\n" for n in names)
    signed = ";".join(names)
    date_stamp = amz_date[:8]
    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    pairs = list(query_pairs) + [
        ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
        ("X-Amz-Credential", f"{access}/{scope}"),
        ("X-Amz-Date", amz_date),
        ("X-Amz-Expires", str(expires)),
        ("X-Amz-SignedHeaders", signed),
    ]
    if token:
        pairs.append(("X-Amz-Security-Token", token))
    canonical_query = "&".join(sorted(
        f"{uri_encode(n)}={uri_encode(v)}" for n, v in pairs))
    canonical_path = quote(path, safe="/-_.~") or "/"
    canonical = "\n".join([
        method, canonical_path, canonical_query,
        canonical_headers, signed,
        payload_hash or "UNSIGNED-PAYLOAD"])
    sts = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical.encode()).hexdigest()])
    key = b"AWS4" + secret.encode()
    for part in (date_stamp, region, service, "aws4_request"):
        key = hmac.new(key, part.encode(),
                       hashlib.sha256).digest()
    signature = hmac.new(key, sts.encode(),
                         hashlib.sha256).hexdigest()
    return (f"{scheme}://{host}{canonical_path}"
            f"?{canonical_query}"
            f"&X-Amz-Signature={signature}")


# ---------------- YEV probe ----------------

PROBE = r'''
fn bytes_of(values: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < values.len() {
        out += byte_string(values[i]);
        i = i + 1;
    }
    return out;
}
fn byte_list(s: &String) -> String {
    var out = "";
    var i = 0;
    while i < s.len() {
        if i > 0 { out += ","; }
        out += to_string(s.byte_at(i));
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    let secret = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY";
    let url = cloud_sigv4_presigned_url_simple(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/test.txt", &"20130524T000000Z", &"20130524",
        86400);
    println("url=" + url);
    let payload_hash = sha256_hex(&"hello");
    let full = cloud_sigv4_presigned_url(
        &secret, &"AKIDEXAMPLE", &"eu-west-1", &"s3",
        &"PUT", &"https", &"bucket.example.com",
        &"/a b/key", &"b=2&a=hello%20world",
        &payload_hash, &"20260101T120000Z", &"20260101",
        3600, &"tok/en+=",
        &[cloud_header(&"Host", &"bucket.example.com"),
          cloud_header(&"Content-Type", &"text/plain")]);
    println("full=" + full);
    let issued = 1369353600;
    let host_headers = &[cloud_header(
        &"host", &"examplebucket.s3.amazonaws.com")];
    var v = cloud_sigv4_presign_verify(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/test.txt", &url, &"", issued + 60,
        host_headers);
    println("verify_ok=" + to_string(v.ok));
    v = cloud_sigv4_presign_verify(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/other.txt", &url, &"", issued + 60,
        host_headers);
    println("verify_tamper=" + to_string(v.ok)
        + ":" + v.error);
    v = cloud_sigv4_presign_verify(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/test.txt", &url, &"", issued + 86401,
        host_headers);
    println("verify_expired=" + to_string(v.ok)
        + ":" + v.error);
    v = cloud_sigv4_presign_verify(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/test.txt", &url, &"", issued + 60,
        &[cloud_header(&"host", &"evil.example.com")]);
    println("verify_host=" + to_string(v.ok)
        + ":" + v.error);
    v = cloud_sigv4_presign_verify(
        &secret, &"AKIDEXAMPLE", &"us-east-1", &"s3",
        &"GET", &"examplebucket.s3.amazonaws.com",
        &"/test.txt", &url, &"", issued + 60,
        &[cloud_header(
            &"host",
            &"examplebucket.s3.amazonaws.com"),
          cloud_header(&"x-extra", &"1")]);
    println("verify_signed=" + to_string(v.ok)
        + ":" + v.error);
    println("bad_expires0=" + to_string(
        cloud_sigv4_presigned_url_simple(
            &secret, &"AKIDEXAMPLE", &"us-east-1",
            &"s3", &"GET", &"h.example.com", &"/x",
            &"20130524T000000Z", &"20130524", 0).len()));
    println("bad_expires_big=" + to_string(
        cloud_sigv4_presigned_url_simple(
            &secret, &"AKIDEXAMPLE", &"us-east-1",
            &"s3", &"GET", &"h.example.com", &"/x",
            &"20130524T000000Z", &"20130524",
            604801).len()));
    println("bad_host_mismatch=" + to_string(
        cloud_sigv4_presigned_url(
            &secret, &"AKIDEXAMPLE", &"us-east-1",
            &"s3", &"GET", &"https", &"h.example.com",
            &"/x", &"", &"", &"20130524T000000Z",
            &"20130524", 60, &"",
            &[cloud_header(
                &"host", &"other.example.com")]).len()));

    // KEY RR + DH triple.
    let prime = bytes_of(&[23]);
    let generator = bytes_of(&[5]);
    let public_value = bytes_of(&[8]);
    let dh_field = dns11_dh_key_encode(
        &prime, &generator, &public_value);
    println("dh_field=" + byte_list(&dh_field));
    let message = dns11_key_build_message(
        4660, &"key.example.", 0,
        DNS11_KEY_PROTOCOL_DNSSEC,
        DNS11_KEY_ALGORITHM_DH, &dh_field);
    println("key_message=" + byte_list(&message));
    let key = dns11_key_parse_message(&message);
    println("key_ok=" + to_string(key.ok)
        + " owner=" + key.owner
        + " flags=" + to_string(key.flags)
        + " protocol="
        + dns11_key_protocol_name(key.protocol)
        + " algorithm="
        + dns11_key_algorithm_name(key.algorithm));
    let dh = dns11_dh_key_decode(&key.public_key);
    println("dh_ok=" + to_string(dh.ok)
        + " prime=" + byte_list(&dh.prime)
        + " gen=" + byte_list(&dh.generator)
        + " pub=" + byte_list(&dh.public_value));
    println("dh_even_prime=" + to_string(
        dns11_dh_key_encode(&bytes_of(&[24]),
            &generator, &public_value).len()));
    println("dh_pub_too_big=" + to_string(
        dns11_dh_key_encode(&prime, &generator,
            &bytes_of(&[23])).len()));
    let truncated = dns11_dh_key_decode(
        &dh_field.slice(0, dh_field.len() - 1));
    println("dh_truncated=" + to_string(truncated.ok)
        + ":" + truncated.error);
    let tkey_message = dns11_tkey_build_query(
        4660, &"key.example.", &"hmac-sha256.",
        0, 0, DNS11_TKEY_MODE_DIFFIE_HELLMAN, 0,
        &"", &"");
    let tkey = dns11_tkey_parse(&tkey_message);
    var decision = dns11_tkey_dh_decide(&tkey, &key);
    println("dh_decision=" + to_string(decision.action)
        + ":" + to_string(decision.error_code));
    let wrong_alg_message = dns11_key_build_message(
        4660, &"key.example.", 0,
        DNS11_KEY_PROTOCOL_DNSSEC, 8, &dh_field);
    let wrong_alg = dns11_key_parse_message(
        &wrong_alg_message);
    decision = dns11_tkey_dh_decide(&tkey, &wrong_alg);
    println("dh_wrong_alg=" + to_string(decision.action)
        + ":" + to_string(decision.error_code));
    let wrong_owner_message = dns11_key_build_message(
        4660, &"other.example.", 0,
        DNS11_KEY_PROTOCOL_DNSSEC,
        DNS11_KEY_ALGORITHM_DH, &dh_field);
    let wrong_owner = dns11_key_parse_message(
        &wrong_owner_message);
    decision = dns11_tkey_dh_decide(&tkey, &wrong_owner);
    println("dh_wrong_owner="
        + to_string(decision.action)
        + ":" + to_string(decision.error_code));

    // HyStart++.
    println("thresh=" + to_string(
        quic13_hystart_thresh_ms(8)) + ","
        + to_string(quic13_hystart_thresh_ms(64)) + ","
        + to_string(quic13_hystart_thresh_ms(128)) + ","
        + to_string(quic13_hystart_thresh_ms(1000)));
    var hs = quic13_hystart_new(100);
    var i = 0;
    while i < 8 {
        quic13_hystart_on_ack(&mut hs, 20, 50, 100);
        i = i + 1;
    }
    quic13_hystart_on_ack(&mut hs, 0, 101, 200);
    i = 0;
    var action = 0;
    while i < 8 {
        action = quic13_hystart_on_ack(
            &mut hs, 30, 150, 200);
        i = i + 1;
    }
    println("css_enter=" + to_string(action)
        + " divisor=" + to_string(
            quic13_hystart_growth_divisor(&hs)));
    // Delay falls back next round: CSS exits.
    quic13_hystart_on_ack(&mut hs, 0, 201, 300);
    i = 0;
    while i < 8 {
        action = quic13_hystart_on_ack(
            &mut hs, 21, 250, 300);
        i = i + 1;
    }
    println("css_exit=" + to_string(action)
        + " in_css=" + to_string(hs.in_css));
    // Persistent increase exits slow start.
    var hs2 = quic13_hystart_new(100);
    i = 0;
    while i < 8 {
        quic13_hystart_on_ack(&mut hs2, 20, 50, 100);
        i = i + 1;
    }
    quic13_hystart_on_ack(&mut hs2, 0, 101, 200);
    i = 0;
    while i < 8 {
        quic13_hystart_on_ack(&mut hs2, 30, 150, 200);
        i = i + 1;
    }
    quic13_hystart_on_ack(&mut hs2, 0, 201, 300);
    i = 0;
    while i < 8 {
        action = quic13_hystart_on_ack(
            &mut hs2, 40, 250, 300);
        i = i + 1;
    }
    println("persist_exit=" + to_string(action)
        + " exited=" + to_string(hs2.exited));
    // CSS rounds cap exits slow start.
    var hs3 = quic13_hystart_new(100);
    i = 0;
    while i < 8 {
        quic13_hystart_on_ack(&mut hs3, 20, 50, 100);
        i = i + 1;
    }
    quic13_hystart_on_ack(&mut hs3, 0, 101, 200);
    i = 0;
    while i < 8 {
        quic13_hystart_on_ack(&mut hs3, 30, 150, 200);
        i = i + 1;
    }
    var round = 0;
    action = 0;
    while round < 5 {
        action = quic13_hystart_on_ack(
            &mut hs3, 0, 201 + round * 100,
            300 + round * 100);
        round = round + 1;
    }
    println("css_rounds_exit=" + to_string(action)
        + " exited=" + to_string(hs3.exited));
    // CUBIC integration: CSS divides growth, exit pins
    // ssthresh to cwnd.
    var cc = quic11_cubic_new(1200);
    cc.cwnd = 12000;
    cc.ssthresh = 1000000;
    var hs4 = quic13_hystart_new(100);
    i = 0;
    while i < 8 {
        quic13_cubic_on_ack_hystart(
            &mut cc, &mut hs4, 0, 0, 20, 50, 100);
        i = i + 1;
    }
    quic13_hystart_on_ack(&mut hs4, 0, 101, 200);
    i = 0;
    while i < 8 {
        quic13_cubic_on_ack_hystart(
            &mut cc, &mut hs4, 0, 0, 30, 150, 200);
        i = i + 1;
    }
    let before = cc.cwnd;
    quic13_cubic_on_ack_hystart(
        &mut cc, &mut hs4, 4800, 0, 0, 150, 200);
    println("cubic_css_growth="
        + to_string(cc.cwnd - before));
    return 0;
}
'''


def check_probe(td):
    src = ROOT / ".closure13-stage811-probe.yev"
    src.write_text(
        'import "std/cloud.yev";\n'
        'import "std/dns_closure11.yev";\n'
        'import "std/quic_cc.yev";\n' + PROBE)
    out = Path(td) / "probe"
    try:
        r = run([str(YEVC), "build", str(src), "-o", str(out)])
        if r.returncode != 0:
            check("probe builds", False, r.stderr[-2000:])
            return
        r = run([str(out)], timeout=120)
    finally:
        src.unlink(missing_ok=True)
    check("probe runs", r.returncode == 0, r.stderr[-2000:])
    got = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            name, value = line.split("=", 1)
            got[name] = value

    secret = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"
    expected_url = presign_reference(
        secret, "AKIDEXAMPLE", "us-east-1", "s3", "GET",
        "https", "examplebucket.s3.amazonaws.com",
        "/test.txt", [], "", "20130524T000000Z", 86400,
        "", [("host", "examplebucket.s3.amazonaws.com")])
    check("presign simple matches Python SigV4",
          got.get("url") == expected_url,
          f"{got.get('url')} vs {expected_url}")
    expected_full = presign_reference(
        secret, "AKIDEXAMPLE", "eu-west-1", "s3", "PUT",
        "https", "bucket.example.com", "/a b/key",
        [("b", "2"), ("a", "hello world")],
        hashlib.sha256(b"hello").hexdigest(),
        "20260101T120000Z", 3600, "tok/en+=",
        [("Host", "bucket.example.com"),
         ("Content-Type", "text/plain")])
    check("presign full matches Python SigV4",
          got.get("full") == expected_full,
          f"{got.get('full')} vs {expected_full}")
    check("presign verify ok", got.get("verify_ok") == "true",
          str(got.get("verify_ok")))
    check("presign verify tampered path refused",
          got.get("verify_tamper", "").startswith("false:"),
          str(got.get("verify_tamper")))
    check("presign verify expired refused",
          got.get("verify_expired") ==
          "false:presigned URL expired",
          str(got.get("verify_expired")))
    check("presign verify host mismatch refused",
          got.get("verify_host") == "false:host mismatch",
          str(got.get("verify_host")))
    check("presign verify signed-headers mismatch refused",
          got.get("verify_signed") ==
          "false:signed headers mismatch",
          str(got.get("verify_signed")))
    for name in ("bad_expires0", "bad_expires_big",
                 "bad_host_mismatch"):
        check(f"presign {name} refused",
              got.get(name) == "0", str(got.get(name)))

    dh_field = b"".join(
        struct.pack(">H", len(x)) + x
        for x in (bytes([23]), bytes([5]), bytes([8])))
    check("dh field wire form",
          got.get("dh_field") ==
          ",".join(str(b) for b in dh_field),
          str(got.get("dh_field")))
    owner = b"\x03key\x07example\x00"
    rdata = struct.pack(">HBB", 0, 3, 2) + dh_field
    message = (
        struct.pack(">HHHHHH", 4660, 0, 1, 0, 0, 1)
        + owner + struct.pack(">HH", 25, 255)
        + owner + struct.pack(">HHIH", 25, 255, 0,
                              len(rdata)) + rdata)
    check("key message wire form",
          got.get("key_message") ==
          ",".join(str(b) for b in message),
          str(got.get("key_message")))
    check("key parse fields",
          got.get("key_ok") ==
          "true owner=key.example flags=0 "
          "protocol=dnssec algorithm=DH",
          str(got.get("key_ok")))
    check("dh decode fields",
          got.get("dh_ok") ==
          "true prime=23 gen=5 pub=8",
          str(got.get("dh_ok")))
    check("dh even prime refused",
          got.get("dh_even_prime") == "0",
          str(got.get("dh_even_prime")))
    check("dh public value >= prime refused",
          got.get("dh_pub_too_big") == "0",
          str(got.get("dh_pub_too_big")))
    check("dh truncated refused",
          got.get("dh_truncated", "").startswith("false:"),
          str(got.get("dh_truncated")))
    check("tkey dh decision ready (5:0)",
          got.get("dh_decision") == "5:0",
          str(got.get("dh_decision")))
    check("tkey dh wrong algorithm BADALG (0:21)",
          got.get("dh_wrong_alg") == "0:21",
          str(got.get("dh_wrong_alg")))
    check("tkey dh wrong owner BADNAME (0:20)",
          got.get("dh_wrong_owner") == "0:20",
          str(got.get("dh_wrong_owner")))

    def thresh(last_min):
        return max(4, min(16, last_min // 8))
    check("hystart thresholds clamp(last/8,4,16)",
          got.get("thresh") == ",".join(
              str(thresh(x)) for x in (8, 64, 128, 1000)),
          str(got.get("thresh")))
    check("hystart enters CSS, divisor 4",
          got.get("css_enter") == "1 divisor=4",
          str(got.get("css_enter")))
    check("hystart exits CSS when delay falls",
          got.get("css_exit") == "2 in_css=false",
          str(got.get("css_exit")))
    check("hystart persistent delay exits slow start",
          got.get("persist_exit") == "3 exited=true",
          str(got.get("persist_exit")))
    check("hystart CSS rounds cap exits slow start",
          got.get("css_rounds_exit") == "3 exited=true",
          str(got.get("css_rounds_exit")))
    check("cubic CSS growth divided by 4",
          got.get("cubic_css_growth") == "1200",
          str(got.get("cubic_css_growth")))


def main():
    # Sanity: the probe's issued epoch is 2013-05-24 UTC.
    assert calendar.timegm((2013, 5, 24, 0, 0, 0)) == 1369353600
    with tempfile.TemporaryDirectory() as td:
        check_fmt(td)
        check_probe(td)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
